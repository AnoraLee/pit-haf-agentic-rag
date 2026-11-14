"""Select unreviewed cells from a replayed preparation archive; no new retrieval or facts."""

import argparse
import json
import re
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import Field

from pit_haf.agents import structured_worker as core
from pit_haf.agents import workflow
from pit_haf.backtest.contracts import Contract
from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import OllamaAdapter, sha256, write_json
from pit_haf.research import panel_caption_coverage as preparation
from pit_haf.research import preparation_comparison as comparison
from pit_haf.research import structured_coverage as archive
from pit_haf.research import structured_worker as worker
from pit_haf.research.calendar_audit import decode, output_base

PROTOCOL = "prepared_cell_selection_v0.1"
PROFILE = "configs/prepared_cell_selection_v0_1.json"
METADATA = "data/development/panel-captions-v0.1/manifest.json"
NAMESPACE = "prepared-cell-selections"
CASE_FILES = {
    "source.json",
    "context.json",
    "worker-fundamental.json",
    "decision.json",
    "result.json",
}
MODEL_PATH = re.compile(
    r"(?:model-fundamental-(?:before|after)/(?:inspection\.json|failure\.json|"
    r"(?:version|tags|ps|show)\.(?:request\.json|response\.raw|http\.json))|"
    r"generation-fundamental/(?:result\.json|attempt-01/(?:request\.json|response\.raw|"
    r"response\.partial\.raw|attempt\.json|content\.txt)))"
)


class Config(Contract):
    protocol: Literal["prepared_cell_selection_v0.1"]
    status: Literal["development_not_frozen"]
    preparation_metadata_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    worker_profile_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    query_form: Literal["explicit_pack_period"]
    max_cases_per_mode: Literal[24]
    max_generation_calls: Literal[24]
    stop_on_runtime_failure: Literal[True]


def code_paths():
    return {
        **comparison.code_paths(preparation.VARIANT),
        **{n: Path(m.__file__) for n, m in worker.SOURCES.items()},
        "selection_transport.py": Path(worker.__file__),
        "selection_batch.py": Path(__file__),
    }


def inputs(root, raw, test_fixture):
    config = Config.model_validate_json(raw)
    if (
        file_sha(root / METADATA) != config.preparation_metadata_sha256
        or file_sha(root / worker.PROFILE) != config.worker_profile_sha256
    ):
        raise ValueError("Selection preparation metadata/worker policy differs")
    wc = core.Config.model_validate_json((root / worker.PROFILE).read_bytes())
    meta = decode((root / METADATA).read_bytes())
    if meta["protocol"] != preparation.VARIANT.protocol:
        raise ValueError("Unknown selection preparation protocol")
    source = archive.local_path(root, meta["run"]["path"])
    if (
        source.parent != output_base(root, preparation.VARIANT.namespace)
        or not re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{8}", source.name)
        or file_sha(source / "integrity.json") != meta["run"]["integrity_sha256"]
    ):
        raise ValueError("Selection source preparation locator/hash differs")
    preparation.replay(root, source, test_fixture=test_fixture)
    rows = [decode(f.read_bytes()) for f in sorted(source.glob("case-*/result.json"))]
    rows = [r for r in rows if r["query_form"] == config.query_form]
    sets = []
    for mode in ["exploratory_current", "strict_point_in_time"]:
        group = [r for r in rows if r["query"]["mode"] == mode]
        case_ids = {r["case_id"] for r in group}
        if (
            not 1 <= len(group) <= config.max_cases_per_mode
            or (not test_fixture and len(group) != config.max_cases_per_mode)
            or len(case_ids) != len(group)
        ):
            raise ValueError("Selection case count/identity differs")
        sets.append(case_ids)
    if sets[0] != sets[1] or len({r["row_id"] for r in rows}) != len(rows):
        raise ValueError("Selection modes/row identities differ")
    for row in rows:
        query = workflow.Query.model_validate(row["query"])
        if query.run_kind != ("test_fixture" if test_fixture else "development_evidence_workflow"):
            raise ValueError("Selection source provenance differs")
        if row["status"] not in {"candidates_prepared", "no_structured_candidates", "no_passages"}:
            raise ValueError("Selection source preparation is incomplete or unsupported")
    return config, wc, source, rows


def context_for(source, row, config):
    context = decode((source / f"case-{row['row_id']:03d}/context.json").read_bytes())
    if (
        len(context) != row["context_cells"]
        or bool(context) != (row["status"] == "candidates_prepared")
        or len(context) > config.max_candidates
        or len(json.dumps(core.compact(context), ensure_ascii=False))
        > config.max_model_context_characters
        or any(c["human_reviewed"] is not False for c in context)
        or [c["model_cell_id"] for c in context] != [f"C{i + 1}" for i in range(len(context))]
    ):
        raise ValueError("Selection prepared context identity/budget differs")
    return context


def evaluate(source, rows, destination, config, wc, attempt_provider):
    """Inputs must already be replayed; stop state is shared across both modes."""
    used, halted, outcomes = 0, False, []
    for row in rows:
        folder = destination / f"case-{row['row_id']:03d}"
        folder.mkdir(parents=True)
        query = workflow.Query.model_validate(row["query"])
        context = context_for(source, row, wc)
        reason = (
            "no_prepared_candidates"
            if not context
            else "skipped_after_runtime_stop"
            if halted
            else "generation_budget_exhausted"
            if used >= config.max_generation_calls
            else "invoke"
        )
        before, was_halted = used, halted
        attempt = core.Attempt(generation_called=False)
        if reason == "invoke":
            attempt = core.Attempt.model_validate(
                attempt_provider(folder, query, context).model_dump()
            )
            used += int(attempt.generation_called)
            halted = (
                attempt.halt_generation
                or attempt.before_digest != wc.expected_model_digest
                or (attempt.generation_called and attempt.after_digest != wc.expected_model_digest)
            )
        nested = core.finish(query, wc, context, attempt)
        outcome = {
            "row_id": row["row_id"],
            "case_id": row["case_id"],
            "source_status": row["status"],
            "query_form": row["query_form"],
            "status": nested["status"] if reason == "invoke" else reason,
            "context_cells": len(context),
            "worker": nested,
        }
        decision = {
            "reason": reason,
            "generation_calls_before": before,
            "generation_calls_after": used,
            "runtime_stopped_before": was_halted,
            "runtime_stopped_after": halted,
        }
        for name, value in [
            ("source.json", row),
            ("context.json", context),
            ("worker-fundamental.json", attempt.model_dump()),
            ("decision.json", decision),
            ("result.json", outcome),
        ]:
            write_json(folder / name, value)
        outcomes.append(outcome)
    groups = []
    for mode in ["exploratory_current", "strict_point_in_time"]:
        group = [r for r in outcomes if r["worker"]["query"]["mode"] == mode]
        groups.append(
            {
                "mode": mode,
                "cases": len(group),
                "statuses": dict(sorted(Counter(r["status"] for r in group).items())),
                "prepared_cases": sum(bool(r["context_cells"]) for r in group),
                "generation_calls": sum(r["worker"]["generation_calls"] for r in group),
                "selected_candidates": sum(len(r["worker"]["selected_candidates"]) for r in group),
            }
        )
    return {
        "protocol": PROTOCOL,
        "query_form": config.query_form,
        "rows": len(outcomes),
        "groups": groups,
        "generation_calls": used,
        "max_generation_calls": config.max_generation_calls,
        "runtime_stopped": halted,
        "verified_facts": [],
        "prediction": "ABSTAIN",
        "independent_gold": False,
        "semantic_accuracy": None,
        "research_result": False,
        "historical_availability_validated": False,
    }


def manifest_for(root, source, config, raw, test_fixture):
    return {
        "protocol": PROTOCOL,
        "run_kind": "test_fixture" if test_fixture else "development_selection_only",
        "source_preparation": {
            "path": source.relative_to(root).as_posix(),
            "integrity_sha256": file_sha(source / "integrity.json"),
        },
        "config_sha256": sha256(raw),
        "preparation_metadata_sha256": config.preparation_metadata_sha256,
        "worker_profile_sha256": config.worker_profile_sha256,
        "llm_config": worker.LLM.model_dump(),
        "code_hashes": {name: file_sha(path) for name, path in code_paths().items()},
        "independent_gold": False,
        "research_result": False,
    }


def run(root, raw=None, *, adapter=None, test_fixture=False):
    if adapter is not None and not test_fixture:
        raise ValueError("Injected selection adapter requires an explicit test fixture")
    root = root.resolve()
    raw = raw if raw is not None else (root / PROFILE).read_bytes()
    config, wc, source, rows = inputs(root, raw, test_fixture)
    if adapter is not None and adapter.config.model_dump() != worker.LLM.model_dump():
        raise ValueError("Selection adapter config differs")
    folder = output_base(root, NAMESPACE) / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    (folder / "config.json").write_bytes(raw)
    (folder / "worker-config.json").write_bytes((root / worker.PROFILE).read_bytes())
    client = adapter

    def generate(destination, query, context):
        nonlocal client
        client = client or OllamaAdapter(worker.LLM)
        return worker.local_attempt(
            client,
            destination,
            "fundamental",
            core.messages(query, context),
            wc.expected_model_digest,
        )

    result = evaluate(source, rows, folder, config, wc, generate)
    write_json(folder / "result.json", result)
    for name, path in code_paths().items():
        (folder / name).write_bytes(path.read_bytes())
    write_json(folder / "manifest.json", manifest_for(root, source, config, raw, test_fixture))
    archive.seal(folder)
    return folder, result


def replay(root, folder, *, test_fixture=False):
    root, folder = root.resolve(), Path(folder).absolute()
    if (
        folder.parent != output_base(root, NAMESPACE)
        or folder.resolve() != folder
        or not re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{8}", folder.name)
    ):
        raise ValueError("Invalid selection archive locator")
    recorded = decode((folder / "integrity.json").read_bytes())["files"]
    if recorded != archive.files(folder):
        raise ValueError("Selection archive file set/hash differs")
    raw = (folder / "config.json").read_bytes()
    config, wc, source, rows = inputs(root, raw, test_fixture)
    manifest = manifest_for(root, source, config, raw, test_fixture)
    if (
        decode((folder / "manifest.json").read_bytes()) != manifest
        or (folder / "worker-config.json").read_bytes() != (root / worker.PROFILE).read_bytes()
        or any(
            file_sha(folder / name) != digest for name, digest in manifest["code_hashes"].items()
        )
    ):
        raise ValueError("Selection code/config/source provenance differs")
    model_files = set()
    for row in rows:
        case = f"case-{row['row_id']:03d}"
        invoked = decode((folder / case / "decision.json").read_bytes())["reason"] == "invoke"
        for name in recorded:
            if name.startswith(case + "/") and name[len(case) + 1 :] not in CASE_FILES:
                if not invoked or not MODEL_PATH.fullmatch(name[len(case) + 1 :]):
                    raise ValueError("Unexpected selection model activity/artifact")
                model_files.add(name)
    temp = output_base(root, NAMESPACE + "-replay-tmp")
    temp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp) as temporary:
        scratch = Path(temporary)

        def recorded_attempt(destination, query, context):
            return worker.recorded_attempt(
                folder / destination.name,
                "fundamental",
                core.messages(query, context),
                wc.expected_model_digest,
            )

        result = evaluate(source, rows, scratch, config, wc, recorded_attempt)
        rebuilt = archive.files(scratch)
        if (
            result != decode((folder / "result.json").read_bytes())
            or any(recorded.get(n) != h for n, h in rebuilt.items())
            or set(recorded)
            != {
                "config.json",
                "worker-config.json",
                "manifest.json",
                "result.json",
                *code_paths(),
                *rebuilt,
                *model_files,
            }
        ):
            raise ValueError("Recomputed selection request/context/result differs")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    folder, result = (
        (args.replay, replay(args.root, args.replay)) if args.replay else run(args.root)
    )
    print(json.dumps({"path": str(folder), **result}))


if __name__ == "__main__":
    main()
