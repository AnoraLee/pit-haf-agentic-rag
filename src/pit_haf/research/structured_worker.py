"""Bounded PDF-cell worker branching from a sealed qualified workflow; no verified facts."""

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pit_haf.agents import structured_worker as core
from pit_haf.agents import workflow as legacy
from pit_haf.data import pdf_tables, pdf_tables_v05, pdf_tables_v09, snapshots
from pit_haf.data.hub import file_sha
from pit_haf.data.snapshots import SnapshotStore
from pit_haf.llm.ollama import ModelInspectionError, OllamaAdapter, OllamaConfig, write_json
from pit_haf.research import qualified_agent_workflow as parent
from pit_haf.research import scoped_agent_workflow as base
from pit_haf.research import table_context
from pit_haf.research.calendar_audit import decode, output_base

PROFILE = "configs/structured_worker_v0_1.json"
DEPENDENCIES = (
    *parent.retrieval.DEPENDENCIES,
    parent.retrieval.PROFILE,
    pdf_tables_v09.POLICY,
    table_context.POLICY,
)
LLM = OllamaConfig(num_ctx=4096, num_predict=256, max_retries=0)
SOURCES = {
    **parent.SOURCES,
    "qualified_runner.py": parent,
    "structured_core.py": core,
    "pdf_tables.py": pdf_tables,
    "pdf_tables_v05.py": pdf_tables_v05,
    "pdf_tables_v09.py": pdf_tables_v09,
    "table_context.py": table_context,
    "snapshots.py": snapshots,
}


def local_attempt(adapter, folder, role, messages, expected_digest):
    before, after, draft, called = None, None, None, False
    halted = False
    failure = None
    try:
        before = (
            adapter.inspect(folder / f"model-{role}-before")["digest"]
            .removeprefix("sha256:")
            .lower()
        )
        if before != expected_digest:
            return core.Attempt(
                generation_called=False,
                halt_generation=True,
                before_digest=before,
                failure="configured_model_digest_differs",
            )
        called = True
        generation = adapter.extract(messages, folder / f"generation-{role}", schema=core.Selection)
        halted = any(a.get("failure") in {"timeout", "oom"} for a in generation["attempts"])
        if generation["output"] is not None:
            draft = core.Selection.model_validate(generation["output"])
        else:
            failure = "model_returned_no_valid_draft"
        after = (
            adapter.inspect(folder / f"model-{role}-after")["digest"]
            .removeprefix("sha256:")
            .lower()
        )
    except (ModelInspectionError, OSError, ValueError) as exc:
        failure = str(exc)[:1000]
        halted = True
    return core.Attempt(
        generation_called=called,
        halt_generation=halted,
        before_digest=before,
        after_digest=after,
        draft=draft,
        failure=failure,
    )


def recorded_attempt(folder, role, messages, expected_digest):
    saved = core.Attempt.model_validate(decode((folder / f"worker-{role}.json").read_bytes()))
    before = base.model_digest(folder / f"model-{role}-before")
    if before != saved.before_digest:
        raise ValueError("Worker before-model identity differs")
    generation_folder = folder / f"generation-{role}"
    if saved.generation_called:
        generation = decode((generation_folder / "result.json").read_bytes())
        request_path = generation_folder / "attempt-01/request.json"
        request = decode(request_path.read_bytes())
        if (
            generation["attempt_count"] != 1
            or len(generation["attempts"]) != 1
            or generation["request_sha256"] != file_sha(request_path)
            or request["messages"] != messages
            or request["model"] != LLM.model
            or request["format"] != core.Selection.model_json_schema()
            or request["stream"] is not False
            or request["think"] is not False
            or request.get("keep_alive") != LLM.keep_alive
            or set(request)
            != {"model", "messages", "format", "stream", "think", "keep_alive", "options"}
            or request["options"]
            != {
                "num_ctx": LLM.num_ctx,
                "num_predict": LLM.num_predict,
                "temperature": LLM.temperature,
                "seed": LLM.seed,
            }
        ):
            raise ValueError("Captured generation request/config differs")
        attempt = generation["attempts"][0]
        raw_path = generation_folder / "attempt-01/response.raw"
        output = None
        if raw_path.exists():
            if attempt.get("response_sha256") != file_sha(raw_path):
                raise ValueError("Generation raw response hash differs")
            if attempt.get("http_status") == 200:
                try:
                    raw = decode(raw_path.read_bytes())
                    if (
                        raw.get("done") is True
                        and raw.get("done_reason") != "length"
                        and not raw.get("error")
                    ):
                        output = core.Selection.model_validate(
                            decode(raw["message"]["content"].encode())
                        ).model_dump()
                except (ValueError, KeyError, TypeError, AttributeError):
                    output = None
        if (
            generation["output"] != output
            or (saved.draft.model_dump() if saved.draft else None) != output
        ):
            raise ValueError("Worker draft differs from raw model output")
        if base.model_digest(folder / f"model-{role}-after") != saved.after_digest:
            raise ValueError("Worker after-model identity differs")
        expected_halt = (
            any(a.get("failure") in {"timeout", "oom"} for a in generation["attempts"])
            or saved.after_digest is None
        )
        if saved.halt_generation != expected_halt:
            raise ValueError("Worker runtime-stop flag differs from captured failures")
    elif generation_folder.exists() or saved.draft is not None:
        raise ValueError("Uncalled worker contains a generation")
    elif before == expected_digest or not saved.halt_generation:
        raise ValueError("Uncalled worker lacks a captured blocking model state")
    return saved


def inputs(root, source_folder, query, config):
    saved = decode((source_folder / "retrieval-fundamental.json").read_bytes())
    if saved["status"] != "returned":
        raise ValueError("Source fundamental retrieval failed")
    reply = legacy.Retrieval.model_validate(saved["reply"])
    parent_config = parent.workflow.Config.model_validate(
        decode((source_folder / "config.json").read_bytes())
    )
    legacy.validate_context(query, parent_config, "fundamental", reply)
    policy = parent.retrieval.load_policy((source_folder / "entity-policy.json").read_bytes())
    parent.retrieval.guard_reply(query, "fundamental", reply, policy)
    pdf_tables_v09.load_policy(root)
    bundles, seen = [], set()
    store = SnapshotStore(root / "data/cache/evidence") if reply.packets else None
    for packet in reply.packets:
        key = (packet.source.version_id, packet.passage.page)
        if key in seen:
            continue
        if len(seen) >= config.max_pdf_pages:
            raise ValueError("Structured source page budget exceeded")
        seen.add(key)
        raw = store.read_blob(packet.source.content_hash)
        table = pdf_tables_v09.extract_page(raw, packet.source.content_hash, packet.passage.page)
        bundles.append({"source": packet.source.model_dump(mode="json"), "table": table})
    context, audit = core.prepare(
        query, config, bundles, context_policy=table_context.load_policy(root), entity_policy=policy
    )
    return {"retrieval": saved, "bundles": bundles, "context": context, "audit": audit}


def document(result):
    lines = [
        "# Ứng viên ô PDF cần đối chiếu",
        "",
        result["query"]["question"],
        "",
        f"Trạng thái: {result['status']}. Fact được xác nhận: 0.",
        "",
        "Các trường dưới đây được ghép để hiển thị; không phải một quote liền mạch.",
    ]
    for row in result["selected_candidates"]:
        lines += [
            "",
            f"- {row['label']}: {row['value']} {row['unit']}; năm {row['year']}; "
            f"phạm vi {row['observed_statement_scope']}.",
            f"  Nguồn: {row['source_url']} — trang {row['page']}. Chưa duyệt độc lập.",
        ]
    return "\n".join(lines) + "\n"


def run(root, source_folder, config_bytes, *, adapter=None):
    root, source_folder = root.resolve(), Path(source_folder).absolute()
    source_result = parent.replay(root, source_folder)
    query = legacy.Query.model_validate(source_result["query"])
    config = core.Config.model_validate(decode(config_bytes))
    if adapter is not None and query.run_kind != "test_fixture":
        raise ValueError("Injected structured adapter requires an explicit test fixture")
    folder = output_base(root, "structured-workers") / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    (folder / "config.json").write_bytes(config_bytes)
    binding = {
        "path": source_folder.relative_to(root).as_posix(),
        "integrity_sha256": file_sha(source_folder / "integrity.json"),
    }
    dependency_hashes = {p: file_sha(root / p) for p in DEPENDENCIES}
    write_json(folder / "dependencies.json", dependency_hashes)
    preparation_error = None
    try:
        prepared = inputs(root, source_folder, query, config)
    except (OSError, ValueError, KeyError) as exc:
        preparation_error = str(exc)
        prepared = {
            "retrieval": None,
            "bundles": [],
            "context": [],
            "audit": {"error": preparation_error},
        }
    for i, bundle in enumerate(prepared["bundles"], 1):
        write_json(folder / f"table-{i:02d}.json", bundle)
    for key in ["retrieval", "context", "audit"]:
        write_json(folder / f"{key}.json", prepared[key])
    write_json(folder / "preparation.json", {"error": preparation_error})
    attempt = core.Attempt(generation_called=False, failure=preparation_error)
    if prepared["context"]:
        client = adapter or OllamaAdapter(LLM)
        if client.config.model_dump() != LLM.model_dump():
            raise ValueError("Structured worker adapter config differs")
        attempt = local_attempt(
            client,
            folder,
            "fundamental",
            core.messages(query, prepared["context"]),
            config.expected_model_digest,
        )
    write_json(folder / "worker-fundamental.json", attempt.model_dump())
    result = core.finish(query, config, prepared["context"], attempt)
    if preparation_error:
        result.update(status="failed_preparation")
        result["result_sha256"] = legacy.digest(
            {k: v for k, v in result.items() if k != "result_sha256"}
        )
    write_json(folder / "result.json", result)
    (folder / "report.md").write_text(document(result), encoding="utf-8")
    for name, module in SOURCES.items():
        (folder / name).write_bytes(Path(module.__file__).read_bytes())
    (folder / "worker_runner.py").write_bytes(Path(__file__).read_bytes())
    write_json(
        folder / "manifest.json",
        {
            "protocol": core.PROTOCOL,
            "run_kind": query.run_kind,
            "source_workflow": binding,
            "config_sha256": file_sha(folder / "config.json"),
            "dependencies": dependency_hashes,
            "llm_config": LLM.model_dump(),
            "code_hashes": {
                name: file_sha(folder / name) for name in [*SOURCES, "worker_runner.py"]
            },
            "research_result": False,
            "independent_gold": False,
            "historical_availability_validated": False,
        },
    )
    base.seal(folder)
    return folder, result


def replay(root, folder):
    root, folder = root.resolve(), Path(folder).absolute()
    if (
        folder.is_symlink()
        or folder.parent != output_base(root, "structured-workers")
        or folder.resolve().parent != folder.parent
    ):
        raise ValueError("Replay must select a project structured worker")
    files = decode((folder / "integrity.json").read_bytes())["files"]
    if files != base.file_map(folder):
        raise ValueError("Structured worker file set or hashes differ")
    top = {
        "config.json",
        "dependencies.json",
        "retrieval.json",
        "context.json",
        "audit.json",
        "preparation.json",
        "worker-fundamental.json",
        "result.json",
        "report.md",
        "manifest.json",
        "worker_runner.py",
        *SOURCES,
    }
    for name in files:
        if (
            name in top
            or re.fullmatch(r"table-0[1-3]\.json", name)
            or re.fullmatch(
                r"model-fundamental-(?:before|after)/(?:inspection\.json|failure\.json|(?:version|tags|ps|show)\.(?:request\.json|response\.raw|http\.json))",
                name,
            )
            or re.fullmatch(
                r"generation-fundamental/(?:result\.json|attempt-01/(?:request\.json|response\.raw|response\.partial\.raw|attempt\.json|content\.txt))",
                name,
            )
        ):
            continue
        raise ValueError("Unknown structured worker artifact path")
    manifest = decode((folder / "manifest.json").read_bytes())
    config = core.Config.model_validate(decode((folder / "config.json").read_bytes()))
    if (
        manifest["protocol"] != core.PROTOCOL
        or manifest["config_sha256"] != file_sha(folder / "config.json")
        or manifest["llm_config"] != LLM.model_dump()
        or manifest["dependencies"] != {p: file_sha(root / p) for p in DEPENDENCIES}
        or decode((folder / "dependencies.json").read_bytes()) != manifest["dependencies"]
        or manifest["code_hashes"]
        != {name: file_sha(folder / name) for name in [*SOURCES, "worker_runner.py"]}
        or any(
            file_sha(Path(module.__file__)) != manifest["code_hashes"][name]
            for name, module in SOURCES.items()
        )
        or file_sha(Path(__file__)) != manifest["code_hashes"]["worker_runner.py"]
        or any(
            manifest[k] is not False
            for k in ["research_result", "independent_gold", "historical_availability_validated"]
        )
    ):
        raise ValueError("Structured worker code/config/dependencies differ")
    relative = Path(manifest["source_workflow"]["path"])
    if relative.is_absolute() or not (root / relative).resolve().is_relative_to(root):
        raise ValueError("Invalid source workflow dependency path")
    source_folder = root / relative
    if (
        file_sha(source_folder / "integrity.json")
        != manifest["source_workflow"]["integrity_sha256"]
    ):
        raise ValueError("Source workflow seal differs")
    source_result = parent.replay(root, source_folder)
    query = legacy.Query.model_validate(source_result["query"])
    if manifest["run_kind"] != query.run_kind:
        raise ValueError("Structured worker provenance differs")
    error = None
    try:
        prepared = inputs(root, source_folder, query, config)
    except (OSError, ValueError, KeyError) as exc:
        error = str(exc)
        prepared = {"retrieval": None, "bundles": [], "context": [], "audit": {"error": error}}
    expected_tables = {f"table-{i:02d}.json" for i in range(1, len(prepared["bundles"]) + 1)}
    if expected_tables != {p for p in files if re.fullmatch(r"table-0[1-3]\.json", p)}:
        raise ValueError("Structured source table file set differs")
    for i, bundle in enumerate(prepared["bundles"], 1):
        if decode((folder / f"table-{i:02d}.json").read_bytes()) != bundle:
            raise ValueError("Structured bundle differs from raw PDF extraction")
    if decode((folder / "preparation.json").read_bytes()) != {"error": error} or any(
        decode((folder / f"{key}.json").read_bytes()) != prepared[key]
        for key in ["retrieval", "context", "audit"]
    ):
        raise ValueError("Recomputed structured context differs")
    if prepared["context"]:
        attempt = recorded_attempt(
            folder,
            "fundamental",
            core.messages(query, prepared["context"]),
            config.expected_model_digest,
        )
    else:
        attempt = core.Attempt(generation_called=False, failure=error)
        if (folder / "generation-fundamental").exists() or any(
            p.startswith("model-fundamental-") for p in files
        ):
            raise ValueError("Empty context contains model activity")
    if decode((folder / "worker-fundamental.json").read_bytes()) != attempt.model_dump():
        raise ValueError("Saved structured attempt differs")
    result = core.finish(query, config, prepared["context"], attempt)
    if error:
        result["status"] = "failed_preparation"
        result["result_sha256"] = legacy.digest(
            {k: v for k, v in result.items() if k != "result_sha256"}
        )
    if result != decode((folder / "result.json").read_bytes()) or document(result) != (
        folder / "report.md"
    ).read_text(encoding="utf-8"):
        raise ValueError("Recomputed structured result/report differs")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--source-workflow", type=Path)
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    if args.replay:
        if args.source_workflow or args.config:
            parser.error("Replay uses saved inputs; omit overrides")
        folder, result = args.replay, replay(args.root, args.replay)
    else:
        if args.source_workflow is None:
            parser.error("Build requires a sealed qualified --source-workflow")
        folder, result = run(
            args.root, args.source_workflow, (args.config or args.root / PROFILE).read_bytes()
        )
    print(
        json.dumps(
            {
                "path": str(folder),
                "status": result["status"],
                "candidates": len(result["selected_candidates"]),
                "verified_facts": 0,
                "generation_calls": result["generation_calls"],
            }
        )
    )


if __name__ == "__main__":
    main()
