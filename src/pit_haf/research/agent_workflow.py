"""Bounded evidence-role runs with saved context, raw local generations and offline replay."""

import argparse
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pit_haf.agents import workflow
from pit_haf.data import catalog, evidence, gateway, retrieval_scope
from pit_haf.data.hub import file_sha
from pit_haf.llm import ollama
from pit_haf.llm.ollama import ModelInspectionError, OllamaAdapter, OllamaConfig, write_json
from pit_haf.research import reports
from pit_haf.research.calendar_audit import decode, output_base
from pit_haf.verification import quotes

SOURCES = {
    "workflow_core.py": workflow,
    "reports.py": reports,
    "ollama.py": ollama,
    "evidence.py": evidence,
    "gateway.py": gateway,
    "catalog.py": catalog,
    "retrieval_scope.py": retrieval_scope,
    "quotes.py": quotes,
}
LLM = OllamaConfig(num_ctx=4096, num_predict=512, max_retries=0)


class NewsScope(retrieval_scope.ReportScope):
    def sql(self):
        where, params = super().sql()
        kinds = sorted(workflow.NEWS_KINDS)
        return where + " AND d.kind IN (" + ",".join("?" for _ in kinds) + ")", [*params, *kinds]

    def matches(self, version):
        return super().matches(version) and version.document_type in workflow.NEWS_KINDS


class Retriever:
    def __init__(self, root, query, config, folder, policy):
        self.root, self.query, self.config, self.folder, self.policy = (
            root,
            query,
            config,
            folder,
            policy,
        )
        self.catalog = None
        self.binding = None
        self.allowed, audit = reports.retrieval_access(root, query.mode, query.decision_at)
        write_json(folder / "gateway-audit-evaluator-only.json", audit)

    def __call__(self, role):
        labels = self.policy.get("observed_labels_requiring_entity_review", {}).get(
            self.query.ticker, []
        )
        if self.allowed == set():
            return workflow.Retrieval(packets=[], entity_review_labels=labels)
        if self.catalog is None:
            candidates = sorted(
                self.root.glob("outputs/milestone-1/data-pilot/*/summary.json"),
                key=lambda p: p.stat().st_mtime_ns,
                reverse=True,
            )
            if not candidates:
                raise ValueError("No active local document catalog")
            self.catalog = catalog.Catalog(self.root, candidates[0])
            self.binding = {
                "snapshot": self.catalog.snapshot,
                "summary_sha256": file_sha(candidates[0]),
                "catalog_sha256": file_sha(self.catalog.path),
            }
        q = self.query
        scope = (
            retrieval_scope.resolve_scope(q.question, q.ticker)
            if role == "fundamental"
            else NewsScope(ticker=q.ticker, source_policy="all_linked")
        )
        data, hits = self.catalog.search(
            q.question, ticker=q.ticker, allowed_versions=self.allowed, limit=12, scope=scope
        )
        selected = reports.select_context(
            data,
            hits,
            q.ticker,
            mode=q.mode,
            decision_at=q.decision_at,
            allowed_versions=self.allowed,
            scope=scope,
        )
        packets, used = [], 0
        for item in selected:
            if len(packets) >= self.config.max_passages_per_role:
                break
            item = json.loads(json.dumps(item, ensure_ascii=False))
            span = item["passage"]
            size = min(len(span["text"]), self.config.max_context_characters - used)
            if size < 12:
                break
            span.update(text=span["text"][:size], end=span["start"] + size)
            item["evidence_id"] = f"S{len(packets) + 1}"
            page = next(
                p
                for p in data.pages
                if p.version_id == span["version_id"] and p.page == span["page"]
            )
            packets.append(
                workflow.Packet.model_validate({**item, "page": page.model_dump(mode="json")})
            )
            used += size
        return workflow.Retrieval(packets=packets, entity_review_labels=labels)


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
            return workflow.Attempt(
                generation_called=False,
                halt_generation=True,
                before_digest=before,
                failure="configured_model_digest_differs",
            )
        called = True
        generation = adapter.extract(
            messages, folder / f"generation-{role}", schema=reports.ReportDraft
        )
        halted = any(a.get("failure") in {"timeout", "oom"} for a in generation["attempts"])
        if generation["output"] is not None:
            draft = reports.ReportDraft.model_validate(generation["output"])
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
    return workflow.Attempt(
        generation_called=called,
        halt_generation=halted,
        before_digest=before,
        after_digest=after,
        draft=draft,
        failure=failure,
    )


def file_map(folder):
    result = {}
    for parent, dirs, files in os.walk(folder, followlinks=False):
        for name in [*dirs, *files]:
            p = Path(parent) / name
            if (
                p.is_symlink()
                or (hasattr(p, "is_junction") and p.is_junction())
                or not p.resolve().is_relative_to(folder.resolve())
            ):
                raise ValueError("Workflow artifact path was redirected")
        for name in files:
            p = Path(parent) / name
            relative = p.relative_to(folder).as_posix()
            if relative == "integrity.json":
                continue
            if p.stat().st_size > 32 * 1024 * 1024 or len(result) >= 256:
                raise ValueError("Workflow archive exceeds file budgets")
            result[relative] = file_sha(p)
    return result


def seal(folder):
    write_json(folder / "integrity.json", {"files": file_map(folder)})


def markdown(result):
    lines = [
        "# Báo cáo bằng chứng theo vai trò",
        "",
        result["query"]["question"],
        "",
        f"Trạng thái: {result['status']}. Kiểm tra ngữ nghĩa: chưa thực hiện.",
        "",
    ]
    for memo in result["memos"]:
        lines.append(
            f"- {memo['role']}: {memo['status']}"
            + (f" — {memo['reason']}" if memo["reason"] else "")
        )
    lines.append("")
    for claim in result["claims"]:
        cite = claim["citation"]
        lines.extend(
            [
                f"- [{claim['role']}] {claim['statement']}",
                f"  Nguồn: {cite['source_url']} — trang {cite['page']}, ký tự {cite['start']}–{cite['end']}.",
            ]
        )
    return "\n".join(lines) + "\n"


def run(root, query, config_bytes, *, adapter=None, retriever=None):
    root = root.resolve()
    query = workflow.Query.model_validate(query.model_dump())
    config = workflow.Config.model_validate(decode(config_bytes))
    if retriever is not None and query.run_kind != "test_fixture":
        raise ValueError("Injected retrieval is restricted to explicit test fixtures")
    folder = output_base(root, "agent-workflows") / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    (folder / "config.json").write_bytes(config_bytes)
    write_json(folder / "query.json", query.model_dump())
    policy_path = root / reports.RETRIEVAL_POLICY
    policy_bytes = policy_path.read_bytes() if policy_path.exists() else b"{}"
    if not policy_path.exists() and query.run_kind != "test_fixture":
        raise ValueError("Missing entity review policy")
    (folder / "entity-policy.json").write_bytes(policy_bytes)
    provider = retriever or Retriever(root, query, config, folder, decode(policy_bytes))

    def get(role):
        try:
            reply = workflow.Retrieval.model_validate(provider(role).model_dump())
        except (ValueError, KeyError, OSError) as exc:
            write_json(folder / f"retrieval-{role}.json", {"status": "failed", "error": str(exc)})
            raise
        write_json(
            folder / f"retrieval-{role}.json",
            {"status": "returned", "reply": reply.model_dump(mode="json")},
        )
        return reply

    client = adapter or OllamaAdapter(LLM)
    if client.config.model_dump() != LLM.model_dump():
        raise ValueError("Workflow requires the bounded local adapter configuration")

    def generate(role, messages):
        reply = local_attempt(client, folder, role, messages, config.expected_model_digest)
        write_json(folder / f"worker-{role}.json", reply.model_dump())
        return reply

    result = workflow.execute(query, config, get, generate)
    write_json(folder / "result.json", result)
    (folder / "report.md").write_text(markdown(result), encoding="utf-8")
    (folder / "events.jsonl").write_bytes(
        b"".join(
            (json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n").encode()
            for e in result["events"]
        )
    )
    for name, module in SOURCES.items():
        (folder / name).write_bytes(Path(module.__file__).read_bytes())
    (folder / "workflow_runner.py").write_bytes(Path(__file__).read_bytes())
    write_json(
        folder / "manifest.json",
        {
            "protocol": workflow.PROTOCOL,
            "run_kind": query.run_kind,
            "research_result": False,
            "historical_availability_validated": False,
            "independent_gold": False,
            "config_sha256": file_sha(folder / "config.json"),
            "query_sha256": file_sha(folder / "query.json"),
            "entity_policy_sha256": file_sha(folder / "entity-policy.json"),
            "catalog_binding": provider.binding if isinstance(provider, Retriever) else None,
            "llm_config": LLM.model_dump(),
            "code_hashes": {
                name: file_sha(folder / name) for name in [*SOURCES, "workflow_runner.py"]
            },
        },
    )
    seal(folder)
    return folder, result


def model_digest(folder):
    if not (folder / "inspection.json").exists():
        if not (folder / "failure.json").exists():
            raise ValueError("Missing captured model inspection")
        return None
    saved = decode((folder / "inspection.json").read_bytes())
    replies = {}
    for name in ["version", "tags", "ps", "show"]:
        if decode((folder / (name + ".http.json")).read_bytes())["status"] != 200:
            raise ValueError("Model inspection HTTP outcome differs")
        replies[name] = decode((folder / (name + ".response.raw")).read_bytes())
    candidates = [
        m
        for m in replies["tags"]["models"]
        if m.get("name") == LLM.model or m.get("model") == LLM.model
    ]
    if (
        len(candidates) != 1
        or replies["show"].get("remote_host")
        or replies["show"].get("remote_model")
        or candidates[0]["digest"] != saved["digest"]
        or saved["model"] != LLM.model
        or saved["server_version"] != replies["version"]["version"]
    ):
        raise ValueError("Captured model identity differs")
    return saved["digest"].removeprefix("sha256:").lower()


def recorded_attempt(folder, role, messages, expected_digest):
    saved = workflow.Attempt.model_validate(decode((folder / f"worker-{role}.json").read_bytes()))
    before = model_digest(folder / f"model-{role}-before")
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
            or request["format"] != reports.ReportDraft.model_json_schema()
            or request["stream"] is not False
            or request["think"] is not False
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
                        output = reports.ReportDraft.model_validate(
                            decode(raw["message"]["content"].encode())
                        ).model_dump()
                except (ValueError, KeyError, TypeError, AttributeError):
                    output = None
        if (
            generation["output"] != output
            or (saved.draft.model_dump() if saved.draft else None) != output
        ):
            raise ValueError("Worker draft differs from raw model output")
        if model_digest(folder / f"model-{role}-after") != saved.after_digest:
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


def replay(root, folder):
    root, folder = root.resolve(), Path(folder).absolute()
    if (
        folder.is_symlink()
        or folder.parent != output_base(root, "agent-workflows")
        or folder.resolve().parent != folder.parent
    ):
        raise ValueError("Replay must select a project workflow")
    seal_files = decode((folder / "integrity.json").read_bytes())["files"]
    if seal_files != file_map(folder):
        raise ValueError("Workflow file set or hashes differ")
    top = {
        "config.json",
        "query.json",
        "entity-policy.json",
        "manifest.json",
        "result.json",
        "report.md",
        "events.jsonl",
        "gateway-audit-evaluator-only.json",
        *SOURCES,
        "workflow_runner.py",
    }
    for name in seal_files:
        if (
            name in top
            or re.fullmatch(r"(?:retrieval|worker)-(?:fundamental|news)\.json", name)
            or re.fullmatch(
                r"model-(?:fundamental|news)-(?:before|after)/(?:inspection\.json|failure\.json|(?:version|tags|ps|show)\.(?:request\.json|response\.raw|http\.json))",
                name,
            )
            or re.fullmatch(
                r"generation-(?:fundamental|news)/(?:result\.json|attempt-01/(?:request\.json|response\.raw|response\.partial\.raw|attempt\.json|content\.txt))",
                name,
            )
        ):
            continue
        raise ValueError("Unknown workflow artifact path")
    manifest = decode((folder / "manifest.json").read_bytes())
    query = workflow.Query.model_validate(decode((folder / "query.json").read_bytes()))
    config = workflow.Config.model_validate(decode((folder / "config.json").read_bytes()))
    if (
        manifest["protocol"] != workflow.PROTOCOL
        or manifest["run_kind"] != query.run_kind
        or any(
            manifest[k] is not False
            for k in ["research_result", "historical_availability_validated", "independent_gold"]
        )
        or manifest["llm_config"] != LLM.model_dump()
        or any(
            manifest[k + "_sha256"] != file_sha(folder / n)
            for k, n in [
                ("config", "config.json"),
                ("query", "query.json"),
                ("entity_policy", "entity-policy.json"),
            ]
        )
        or manifest["code_hashes"]
        != {name: file_sha(folder / name) for name in [*SOURCES, "workflow_runner.py"]}
    ):
        raise ValueError("Workflow manifest/config provenance differs")
    binding = manifest["catalog_binding"]
    pinned_catalog = None
    if binding:
        relative = Path(binding["snapshot"])
        if (
            relative.parts[:3] != ("outputs", "milestone-1", "data-pilot")
            or len(relative.parts) != 5
            or relative.name != "summary.json"
            or not (root / relative).resolve().is_relative_to(root)
        ):
            raise ValueError("Catalog dependency path differs")
        pinned_catalog = catalog.Catalog(root, root / relative)
        if (
            file_sha(root / relative) != binding["summary_sha256"]
            or file_sha(pinned_catalog.path) != binding["catalog_sha256"]
        ):
            raise ValueError("Workflow catalog binding differs")
    if (
        query.run_kind != "test_fixture"
        and file_sha(root / reports.RETRIEVAL_POLICY) != manifest["entity_policy_sha256"]
    ):
        raise ValueError("Entity review policy changed")

    def retrieve(role):
        saved = decode((folder / f"retrieval-{role}.json").read_bytes())
        if saved["status"] == "failed":
            raise ValueError(saved["error"])
        reply = workflow.Retrieval.model_validate(saved["reply"])
        for packet in reply.packets:
            if query.run_kind != "test_fixture":
                if pinned_catalog is None:
                    raise ValueError("Real packets require a pinned source catalog")
                version, page, _ = pinned_catalog.page(packet.source.version_id, packet.page.page)
                if packet.source != version or packet.page != page:
                    raise ValueError("Workflow packet differs from source catalog/raw lineage")
        return reply

    result = workflow.execute(
        query,
        config,
        retrieve,
        lambda role, messages: recorded_attempt(
            folder, role, messages, config.expected_model_digest
        ),
    )
    if (
        result != decode((folder / "result.json").read_bytes())
        or (folder / "report.md").read_text(encoding="utf-8") != markdown(result)
        or (folder / "events.jsonl").read_bytes()
        != b"".join(
            (json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n").encode()
            for e in result["events"]
        )
    ):
        raise ValueError("Recomputed workflow/trace/report differs")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--ticker")
    parser.add_argument("--query")
    parser.add_argument("--mode", choices=["exploratory_current", "strict_point_in_time"])
    parser.add_argument("--decision-at")
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    if args.replay:
        if args.ticker or args.query or args.mode or args.decision_at or args.config:
            parser.error("Replay uses saved inputs; omit overrides")
        folder, result = args.replay, replay(args.root, args.replay)
    else:
        if not args.ticker or not args.query:
            parser.error("Build requires --ticker and --query")
        query = workflow.Query(
            ticker=args.ticker,
            question=args.query,
            mode=args.mode or "exploratory_current",
            decision_at=args.decision_at,
        )
        config_path = args.config or args.root / "configs/evidence_workflow_v0_1.json"
        folder, result = run(args.root, query, config_path.read_bytes())
    print(
        json.dumps(
            {
                "path": str(folder),
                "status": result["status"],
                "claims": len(result["claims"]),
                "used_budget": result["used_budget"],
            }
        )
    )


if __name__ == "__main__":
    main()
