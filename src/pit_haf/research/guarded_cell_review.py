"""Offline reliability review of replayed order trials; never calls a model or creates gold."""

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
from pit_haf.data import panel_caption_pages
from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import sha256, write_json
from pit_haf.research import cell_order_diagnostic as source
from pit_haf.research import structured_coverage as archive
from pit_haf.research import table_context
from pit_haf.research.calendar_audit import decode, output_base
from pit_haf.verification import cell_reliability as guard

PROTOCOL = "guarded_cell_review_v0.1"
PROFILE = "configs/guarded_cell_review_v0_1.json"
METADATA = "data/development/cell-order-v0.1/manifest.json"
NAMESPACE = "guarded-cell-reviews"


class Config(Contract):
    protocol: Literal["guarded_cell_review_v0.1"]
    status: Literal["development_not_frozen"]
    order_metadata_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    policy_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    max_cases_per_mode: Literal[24]
    max_generation_calls: Literal[0]


def code_paths():
    return {
        **source.code_paths(),
        "reliability_guard.py": Path(guard.__file__),
        "guarded_review.py": Path(__file__),
    }


def inputs(root, raw, test_fixture):
    config = Config.model_validate_json(raw)
    if (
        file_sha(root / METADATA) != config.order_metadata_sha256
        or file_sha(root / guard.PROFILE) != config.policy_sha256
    ):
        raise ValueError("Guarded review metadata/policy differs")
    policy = guard.load_policy(root)
    meta = decode((root / METADATA).read_bytes())
    parent = archive.local_path(root, meta["run"]["path"])
    if (
        meta["protocol"] != source.PROTOCOL
        or file_sha(parent / "integrity.json") != meta["run"]["integrity_sha256"]
    ):
        raise ValueError("Guarded review source binding differs")
    source.replay(root, parent, test_fixture=test_fixture)
    selection = archive.local_path(
        root, decode((parent / "manifest.json").read_bytes())["source_selection"]["path"]
    )
    prepared = archive.local_path(
        root, decode((selection / "manifest.json").read_bytes())["source_preparation"]["path"]
    )
    rows = [decode(f.read_bytes()) for f in sorted(parent.glob("case-*/source.json"))]
    for mode in ["exploratory_current", "strict_point_in_time"]:
        group = [r for r in rows if r["query"]["mode"] == mode]
        if not 1 <= len(group) <= config.max_cases_per_mode or (
            not test_fixture and len(group) != config.max_cases_per_mode
        ):
            raise ValueError("Guarded review source case count differs")
    return config, policy, parent, selection, prepared, rows


def evaluate(root, parent, selection, prepared, rows, destination, policy):
    outcomes = []
    caption_policy = panel_caption_pages.load_policy(root)
    context_policy = table_context.load_policy(root)
    for row in rows:
        name = f"case-{row['row_id']:03d}"
        query = workflow.Query.model_validate(row["query"])
        context = decode((parent / name / "control/context.json").read_bytes())
        baseline = decode((selection / name / "result.json").read_bytes())
        trials = {
            arm: decode((parent / name / arm / "result.json").read_bytes()) for arm in source.ARMS
        }
        bundles = (
            [decode(f.read_bytes()) for f in sorted((prepared / name).glob("table-*.json"))]
            if context
            else []
        )
        if len(bundles) > 3:
            raise ValueError("Guarded review page budget differs")
        result = guard.review(
            query, context, baseline, trials, bundles, policy, caption_policy, context_policy
        )
        outcome = {
            "row_id": row["row_id"],
            "case_id": row["case_id"],
            "source_status": row["status"],
            **result,
        }
        folder = destination / name
        folder.mkdir(parents=True)
        write_json(folder / "result.json", outcome)
        outcomes.append(outcome)
    groups = []
    for mode in ["exploratory_current", "strict_point_in_time"]:
        group = [r for r in outcomes if r["query"]["mode"] == mode]
        groups.append(
            {
                "mode": mode,
                "cases": len(group),
                "statuses": dict(sorted(Counter(r["status"] for r in group).items())),
                "automatic_check_reasons": dict(
                    sorted(
                        Counter(
                            reason for r in group for reason in r["automatic_check_reasons"]
                        ).items()
                    )
                ),
                "review_candidates": sum(len(r["review_candidates"]) for r in group),
            }
        )
    return {
        "protocol": PROTOCOL,
        "rows": len(outcomes),
        "groups": groups,
        "generation_calls": 0,
        "verified_facts": [],
        "prediction": "ABSTAIN",
        "independent_gold": False,
        "semantic_accuracy": None,
        "research_result": False,
        "historical_availability_validated": False,
    }


def manifest_for(root, parent, config, raw, test_fixture):
    return {
        "protocol": PROTOCOL,
        "run_kind": "test_fixture" if test_fixture else "development_automatic_review",
        "source_order": {
            "path": parent.relative_to(root).as_posix(),
            "integrity_sha256": file_sha(parent / "integrity.json"),
        },
        "config_sha256": sha256(raw),
        "order_metadata_sha256": config.order_metadata_sha256,
        "policy_sha256": config.policy_sha256,
        "context_policy_sha256": file_sha(root / table_context.POLICY),
        "code_hashes": {n: file_sha(p) for n, p in code_paths().items()},
        "generation_calls": 0,
        "independent_gold": False,
        "research_result": False,
    }


def run(root, raw=None, *, test_fixture=False):
    root = root.resolve()
    raw = raw if raw is not None else (root / PROFILE).read_bytes()
    config, policy, parent, selection, prepared, rows = inputs(root, raw, test_fixture)
    folder = output_base(root, NAMESPACE) / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    (folder / "config.json").write_bytes(raw)
    (folder / "policy.json").write_bytes((root / guard.PROFILE).read_bytes())
    result = evaluate(root, parent, selection, prepared, rows, folder, policy)
    write_json(folder / "result.json", result)
    for n, p in code_paths().items():
        (folder / n).write_bytes(p.read_bytes())
    write_json(folder / "manifest.json", manifest_for(root, parent, config, raw, test_fixture))
    archive.seal(folder)
    return folder, result


def validate_saved(root, folder, *, test_fixture=False):
    """Integrity/code/policy bindings only; source raw replay belongs to run/replay."""
    root, folder = root.resolve(), Path(folder).absolute()
    if (
        folder.parent != output_base(root, NAMESPACE)
        or folder.resolve() != folder
        or not re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{8}", folder.name)
    ):
        raise ValueError("Invalid guarded review archive locator")
    recorded = decode((folder / "integrity.json").read_bytes())["files"]
    if recorded != archive.files(folder):
        raise ValueError("Guarded review archive hash differs")
    raw = (folder / "config.json").read_bytes()
    config = Config.model_validate_json(raw)
    meta = decode((root / METADATA).read_bytes())
    parent = archive.local_path(root, meta["run"]["path"])
    if (
        file_sha(root / METADATA) != config.order_metadata_sha256
        or file_sha(root / guard.PROFILE) != config.policy_sha256
    ):
        raise ValueError("Guarded review saved policy/metadata differs")
    expected = manifest_for(root, parent, config, raw, test_fixture)
    if (
        decode((folder / "manifest.json").read_bytes()) != expected
        or any(file_sha(folder / n) != h for n, h in expected["code_hashes"].items())
        or (folder / "policy.json").read_bytes() != (root / guard.PROFILE).read_bytes()
    ):
        raise ValueError("Guarded review code/config/source binding differs")
    if file_sha(parent / "integrity.json") != meta["run"]["integrity_sha256"]:
        raise ValueError("Guarded review source seal differs")
    return config, parent, recorded


def replay(root, folder, *, test_fixture=False):
    root, folder = root.resolve(), Path(folder).absolute()
    config, parent, recorded = validate_saved(root, folder, test_fixture=test_fixture)
    _, policy, verified_parent, selection, prepared, rows = inputs(
        root, (folder / "config.json").read_bytes(), test_fixture
    )
    if verified_parent != parent:
        raise ValueError("Guarded review source changed")
    temp = output_base(root, NAMESPACE + "-replay-tmp")
    temp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp) as temporary:
        scratch = Path(temporary)
        result = evaluate(root, parent, selection, prepared, rows, scratch, policy)
        rebuilt = archive.files(scratch)
        if (
            result != decode((folder / "result.json").read_bytes())
            or any(recorded.get(n) != h for n, h in rebuilt.items())
            or set(recorded)
            != {
                "config.json",
                "policy.json",
                "manifest.json",
                "result.json",
                *code_paths(),
                *rebuilt,
            }
        ):
            raise ValueError("Recomputed guarded review differs")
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
