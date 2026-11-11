"""Versioned readability-first development comparison; baseline and old workers stay intact."""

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

from pit_haf.agents import workflow
from pit_haf.backtest.contracts import Contract
from pit_haf.data import catalog
from pit_haf.data import readable_documents as documents
from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import write_json
from pit_haf.research import structured_coverage as base
from pit_haf.research.calendar_audit import output_base

PROFILE = "configs/readable_coverage_v0_1.json"
NAMESPACE = "readable-coverage"


class Config(Contract):
    protocol: Literal["readable_preparation_comparison_v0.1"]
    status: Literal["development_not_frozen"]
    baseline_metadata: Literal["data/development/structured-coverage-v0.1/manifest.json"]
    baseline_metadata_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    document_policy: Literal["configs/readable_document_policy_v0_3.json"]
    document_policy_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    max_generation_calls: Literal[0]


def code_paths():
    return {
        **base.code_paths(),
        "readable_documents.py": Path(documents.__file__),
        "readable_runner.py": Path(__file__),
    }


def baseline(root, config, *, test_fixture=False):
    metadata = root / config.baseline_metadata
    if file_sha(metadata) != config.baseline_metadata_sha256:
        raise ValueError("Pinned baseline metadata checksum differs")
    info = json.loads(metadata.read_bytes())
    if info["protocol"] != "structured_preparation_coverage_v0.1":
        raise ValueError("Unknown baseline preparation protocol")
    folder = base.local_path(root, info["run"]["path"])
    if (
        folder.parent != output_base(root, base.NAMESPACE)
        or not re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{8}", folder.name)
        or file_sha(folder / "integrity.json") != info["run"]["integrity_sha256"]
        or json.loads((folder / "integrity.json").read_bytes())["files"] != base.files(folder)
    ):
        raise ValueError("Pinned baseline archive identity/hash differs")
    manifest = json.loads((folder / "manifest.json").read_bytes())
    expected_kind = "test_fixture" if test_fixture else "development_preparation_only"
    if (
        manifest["run_kind"] != expected_kind
        or manifest["code_hashes"] != {n: file_sha(p) for n, p in base.code_paths().items()}
        or manifest["dependencies"] != {p: file_sha(root / p) for p in base.DEPENDENCIES}
        or manifest["registry_sha256"] != file_sha(root / "data/cache/evidence/registry.sqlite3")
        or manifest["generation_calls"] != 0
        or manifest["references_consumed"] is not False
        or manifest["independent_gold"] is not False
    ):
        raise ValueError("Baseline code/config/registry/provenance differs")
    old_config = base.config_from((folder / "config.json").read_bytes())
    if file_sha(root / old_config.case_index) != old_config.case_index_sha256:
        raise ValueError("Baseline case index differs")
    cases = base.cases_from(json.loads((root / old_config.case_index).read_bytes()), 24)
    rows = [
        json.loads((folder / f"case-{i:03d}/result.json").read_bytes())
        for i in range(1, len(cases) * 4 + 1)
    ]
    expected_queries = [
        (case, form, mode)
        for mode in old_config.modes
        for form in old_config.query_forms
        for case in cases
    ]
    for number, (row, (case, form, mode)) in enumerate(zip(rows, expected_queries, strict=True), 1):
        q = base.query_for(case, form, mode, old_config, test_fixture=test_fixture)
        if (
            row["row_id"] != number
            or row["case_id"] != case["case_id"]
            or row["query_form"] != form
            or row["query"] != q.model_dump()
            or row["generation_calls"] != 0
            or row["verified_facts"]
        ):
            raise ValueError("Baseline case/query/provenance differs")
    if base.summary(rows) != json.loads((folder / "result.json").read_bytes()):
        raise ValueError("Baseline aggregate differs")
    return folder, manifest, rows


def inputs(root, raw, *, test_fixture=False):
    config = Config.model_validate_json(raw)
    if file_sha(root / config.document_policy) != config.document_policy_sha256:
        raise ValueError("Pinned document readability policy differs")
    policy = documents.Policy.model_validate_json((root / config.document_policy).read_bytes())
    old_folder, old_manifest, old_rows = baseline(root, config, test_fixture=test_fixture)
    return config, policy, old_folder, old_manifest, old_rows


def comparison(old_rows, rows):
    current = base.summary(rows)
    transitions = []
    for old, new in zip(old_rows, rows, strict=True):
        if any(old[k] != new[k] for k in ["row_id", "case_id", "query_form", "query"]):
            raise ValueError("Comparison cannot mix case identities, input variants or cutoffs")
        transitions.append(
            {
                "row_id": old["row_id"],
                "case_id": old["case_id"],
                "query_form": old["query_form"],
                "mode": old["query"]["mode"],
                "before": old["status"],
                "after": new["status"],
                "before_context_cells": old["context_cells"],
                "after_context_cells": new["context_cells"],
            }
        )
    current.update(
        baseline_groups=base.summary(old_rows)["groups"],
        transitions=transitions,
        status_transitions=dict(Counter(t["before"] + " -> " + t["after"] for t in transitions)),
        comparison_type="development; extra readability probe budget; not final ablation",
    )
    return current


def evaluate(root, destination, config, policy, old_folder, old_manifest, old_rows):
    entity = base.workflow_retrieval.load_policy(
        (root / base.workflow_retrieval.PROFILE).read_bytes()
    )
    parent_config = base.structured_worker.parent.workflow.Config.model_validate_json(
        (root / "configs/qualified_workflow_v0_1.json").read_bytes()
    )
    worker_config = base.structured_worker.core.Config.model_validate_json(
        (root / base.structured_worker.PROFILE).read_bytes()
    )
    cache = documents.ProbeCache()
    rows, allowed, pinned, active_mode = [], None, None, None
    binding = old_manifest["catalog_binding"]
    for old in old_rows:
        q = workflow.Query.model_validate(old["query"])
        if q.mode != active_mode:
            allowed, audit = base.reports.retrieval_access(root, q.mode, q.decision_at)
            gate = {"allowed": sorted(allowed) if allowed is not None else None, "audit": audit}
            if gate != json.loads((old_folder / f"gateway-{q.mode}.json").read_bytes()):
                raise ValueError("Readable comparison gateway cohort differs from baseline")
            write_json(destination / f"gateway-{q.mode}.json", gate)
            if allowed != set():
                pinned = catalog.Catalog(root, base.local_path(root, binding["snapshot"]))
                if (
                    file_sha(pinned.summary_path) != binding["summary_sha256"]
                    or file_sha(pinned.path) != binding["catalog_sha256"]
                ):
                    raise ValueError("Readable comparison catalog binding differs")
            active_mode = q.mode
        folder = destination / f"case-{old['row_id']:03d}"
        folder.mkdir()
        provider = documents.Retriever(
            root, q, parent_config, folder, entity, allowed, pinned, binding, policy, cache
        )
        row = base.prepare_one(
            root,
            folder,
            q,
            entity,
            parent_config,
            worker_config,
            allowed,
            pinned,
            binding,
            retrieve=provider,
        )
        row.update({k: old[k] for k in ["row_id", "case_id", "query_form"]})
        write_json(folder / "result.json", row)
        rows.append(row)
    if file_sha(root / "data/cache/evidence/registry.sqlite3") != old_manifest["registry_sha256"]:
        raise ValueError("Registry changed during readable comparison")
    return comparison(old_rows, rows)


@base.with_pdf_cache
def build(root, config_bytes=None, *, test_fixture=False):
    root = root.resolve()
    raw = config_bytes if config_bytes is not None else (root / PROFILE).read_bytes()
    config, policy, old_folder, old_manifest, old_rows = inputs(
        root, raw, test_fixture=test_fixture
    )
    folder = output_base(root, NAMESPACE) / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    (folder / "config.json").write_bytes(raw)
    (folder / "document-policy.json").write_bytes((root / config.document_policy).read_bytes())
    result = evaluate(root, folder, config, policy, old_folder, old_manifest, old_rows)
    write_json(folder / "result.json", result)
    for name, path in code_paths().items():
        (folder / name).write_bytes(path.read_bytes())
    write_json(
        folder / "manifest.json",
        {
            "protocol": config.protocol,
            "run_kind": "test_fixture" if test_fixture else "development_preparation_only",
            "config_sha256": file_sha(folder / "config.json"),
            "document_policy_sha256": file_sha(folder / "document-policy.json"),
            "baseline_metadata_sha256": config.baseline_metadata_sha256,
            "baseline_path": old_folder.relative_to(root).as_posix(),
            "baseline_integrity_sha256": file_sha(old_folder / "integrity.json"),
            "code_hashes": {n: file_sha(p) for n, p in code_paths().items()},
            "generation_calls": 0,
            "independent_gold": False,
            "references_consumed": False,
        },
    )
    base.seal(folder)
    return folder, result


@base.with_pdf_cache
def replay(root, folder, *, test_fixture=False):
    root, folder = root.resolve(), Path(folder).absolute()
    if (
        folder.parent != output_base(root, NAMESPACE)
        or folder.resolve() != folder
        or not re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{8}", folder.name)
    ):
        raise ValueError("Replay must select a project readability comparison")
    recorded = json.loads((folder / "integrity.json").read_bytes())["files"]
    if recorded != base.files(folder):
        raise ValueError("Readability comparison file set/hash differs")
    config, policy, old_folder, old_manifest, old_rows = inputs(
        root, (folder / "config.json").read_bytes(), test_fixture=test_fixture
    )
    manifest = json.loads((folder / "manifest.json").read_bytes())
    if (
        manifest["protocol"] != config.protocol
        or manifest["run_kind"]
        != ("test_fixture" if test_fixture else "development_preparation_only")
        or manifest["config_sha256"] != file_sha(folder / "config.json")
        or manifest["document_policy_sha256"] != file_sha(folder / "document-policy.json")
        or (folder / "document-policy.json").read_bytes()
        != (root / config.document_policy).read_bytes()
        or manifest["baseline_metadata_sha256"] != config.baseline_metadata_sha256
        or manifest["baseline_path"] != old_folder.relative_to(root).as_posix()
        or manifest["baseline_integrity_sha256"] != file_sha(old_folder / "integrity.json")
        or manifest["code_hashes"] != {n: file_sha(p) for n, p in code_paths().items()}
        or any(file_sha(folder / n) != h for n, h in manifest["code_hashes"].items())
        or manifest["generation_calls"] != 0
        or manifest["independent_gold"] is not False
        or manifest["references_consumed"] is not False
    ):
        raise ValueError("Readability comparison code/config/provenance differs")
    temp = output_base(root, "readable-coverage-replay-tmp")
    temp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp) as scratch:
        scratch = Path(scratch)
        expected = evaluate(root, scratch, config, policy, old_folder, old_manifest, old_rows)
        if expected != json.loads((folder / "result.json").read_bytes()):
            raise ValueError("Recomputed readability comparison differs")
        expected_files = base.files(scratch)
        if any(recorded.get(p) != h for p, h in expected_files.items()):
            raise ValueError("Recomputed readability ranking/table/context differs")
        allowed = {
            "config.json",
            "document-policy.json",
            "result.json",
            "manifest.json",
            *code_paths(),
            *expected_files,
        }
        if set(recorded) != allowed:
            raise ValueError("Unknown readability comparison artifact path")
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    path, result = (
        (args.replay, replay(args.root, args.replay)) if args.replay else build(args.root)
    )
    print(
        json.dumps(
            {
                "path": str(path),
                "groups": result["groups"],
                "status_transitions": result["status_transitions"],
                "generation_calls": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
