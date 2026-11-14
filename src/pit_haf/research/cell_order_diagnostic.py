"""Controlled order/ID probes over frozen unreviewed cells; not a semantic-accuracy test."""

import argparse
import copy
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
from pit_haf.research import prepared_cell_selection as parent
from pit_haf.research import structured_coverage as archive
from pit_haf.research.calendar_audit import decode, output_base

PROTOCOL = "cell_order_diagnostic_v0.1"
PROFILE = "configs/cell_order_diagnostic_v0_1.json"
METADATA = "data/development/prepared-selection-v0.1/manifest.json"
NAMESPACE = "cell-order-diagnostics"
ARMS = ("control", "reverse_keep_ids", "reverse_relabel")
TRIAL_FILES = {
    "context.json",
    "mapping.json",
    "decision.json",
    "worker-fundamental.json",
    "result.json",
}


class Config(Contract):
    protocol: Literal["cell_order_diagnostic_v0.1"]
    status: Literal["development_not_frozen"]
    selection_metadata_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    max_cases_per_mode: Literal[24]
    max_generation_calls: Literal[72]
    arm_policy: Literal["control_reverse_ids_and_reverse_relabel_v0.1"]
    skip_single_candidate_probes: Literal[True]
    stop_on_runtime_failure: Literal[True]


def code_paths():
    return {**parent.code_paths(), "order_diagnostic.py": Path(__file__)}


def inputs(root, raw, test_fixture):
    config = Config.model_validate_json(raw)
    if file_sha(root / METADATA) != config.selection_metadata_sha256:
        raise ValueError("Order diagnostic selection metadata differs")
    meta = decode((root / METADATA).read_bytes())
    source = archive.local_path(root, meta["run"]["path"])
    if (
        meta["protocol"] != parent.PROTOCOL
        or file_sha(source / "integrity.json") != meta["run"]["integrity_sha256"]
    ):
        raise ValueError("Order diagnostic source protocol/hash differs")
    parent.replay(root, source, test_fixture=test_fixture)
    wc = core.Config.model_validate_json((source / "worker-config.json").read_bytes())
    rows = [decode(f.read_bytes()) for f in sorted(source.glob("case-*/source.json"))]
    for mode in ["exploratory_current", "strict_point_in_time"]:
        group = [r for r in rows if r["query"]["mode"] == mode]
        if not 1 <= len(group) <= config.max_cases_per_mode or (
            not test_fixture and len(group) != config.max_cases_per_mode
        ):
            raise ValueError("Order diagnostic case budget differs")
    return config, wc, source, rows


def presentation(context, arm):
    if arm not in ARMS or len(context) > 8:
        raise ValueError("Unknown order arm or candidate budget")
    identities = [(c["version_id"], c["cell_id"]) for c in context]
    if len(set(identities)) != len(identities) or [c["model_cell_id"] for c in context] != [
        f"C{i + 1}" for i in range(len(context))
    ]:
        raise ValueError("Order source candidate identity differs")
    originals = {key: c for key, c in zip(identities, context)}
    shown = copy.deepcopy(context if arm == "control" else context[::-1])
    mapping = []
    for index, candidate in enumerate(shown):
        original = originals[(candidate["version_id"], candidate["cell_id"])]
        if arm == "reverse_relabel":
            candidate["model_cell_id"] = f"C{index + 1}"
        mapping.append(
            {
                "position": index + 1,
                "shown_id": candidate["model_cell_id"],
                "original_id": original["model_cell_id"],
                "candidate_id": original["candidate_id"],
                "version_id": original["version_id"],
                "cell_id": original["cell_id"],
            }
        )
        if {k: v for k, v in candidate.items() if k != "model_cell_id"} != {
            k: v for k, v in original.items() if k != "model_cell_id"
        }:
            raise ValueError("Order presentation changed evidence")
    return shown, mapping


def identity(result):
    values = result["worker"]["selected_candidates"]
    return (values[0]["version_id"], values[0]["cell_id"]) if values else None


def summarize(outcomes, rows, source, used, halted):
    comparisons = []
    for row in rows:
        trials = {o["arm"]: o for o in outcomes if o["row_id"] == row["row_id"]}
        baseline = decode((source / f"case-{row['row_id']:03d}/result.json").read_bytes())
        control = identity(trials["control"])
        for arm in ARMS:
            value = trials[arm]
            candidate = identity(value)
            reference = identity(baseline) if arm == "control" else control
            comparisons.append(
                {
                    "row_id": row["row_id"],
                    "case_id": row["case_id"],
                    "mode": row["query"]["mode"],
                    "arm": arm,
                    "status": value["status"],
                    "context_cells": value["context_cells"],
                    "paired_selected": candidate is not None and reference is not None,
                    "same_canonical_cell": candidate == reference
                    if candidate is not None and reference is not None
                    else None,
                    "selected_id": value["selected_id"],
                    "selected_position": value["selected_position"],
                    "comparison_reference": "previous_saved_selection"
                    if arm == "control"
                    else "same_run_control",
                }
            )
    groups = []
    for mode in ["exploratory_current", "strict_point_in_time"]:
        for arm in ARMS:
            group = [v for v in outcomes if v["mode"] == mode and v["arm"] == arm]
            pairs = [
                v
                for v in comparisons
                if v["mode"] == mode and v["arm"] == arm and v["paired_selected"]
            ]
            groups.append(
                {
                    "mode": mode,
                    "arm": arm,
                    "cases": len(group),
                    "statuses": dict(sorted(Counter(v["status"] for v in group).items())),
                    "generation_calls": sum(v["worker"]["generation_calls"] for v in group),
                    "selected": sum(identity(v) is not None for v in group),
                    "selected_first_position": sum(v["selected_position"] == 1 for v in group),
                    "selected_id_C1": sum(v["selected_id"] == "C1" for v in group),
                    "paired_selected": len(pairs),
                    "same_canonical_cell": sum(v["same_canonical_cell"] for v in pairs),
                    "changed_canonical_cell": sum(not v["same_canonical_cell"] for v in pairs),
                }
            )
    return {
        "protocol": PROTOCOL,
        "source_cases": len(rows),
        "trials": len(outcomes),
        "groups": groups,
        "comparisons": comparisons,
        "generation_calls": used,
        "max_generation_calls": 72,
        "runtime_stopped": halted,
        "verified_facts": [],
        "prediction": "ABSTAIN",
        "independent_gold": False,
        "semantic_accuracy": None,
        "research_result": False,
        "final_ablation": False,
    }


def evaluate(source, rows, destination, config, wc, attempt_provider):
    outcomes, used, halted = [], 0, False
    for row in rows:
        case = f"case-{row['row_id']:03d}"
        context = parent.context_for(source, row, wc)
        query = workflow.Query.model_validate(row["query"])
        (destination / case).mkdir(parents=True)
        write_json(destination / case / "source.json", row)
        for arm in ARMS:
            folder = destination / case / arm
            folder.mkdir()
            shown, mapping = presentation(context, arm)
            reason = (
                "no_prepared_candidates"
                if not shown
                else "single_candidate_no_order_variation"
                if arm != "control" and len(shown) == 1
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
                    attempt_provider(folder, query, shown).model_dump()
                )
                used += int(attempt.generation_called)
                halted = (
                    attempt.halt_generation
                    or attempt.before_digest != wc.expected_model_digest
                    or (
                        attempt.generation_called
                        and attempt.after_digest != wc.expected_model_digest
                    )
                )
            worker_result = core.finish(query, wc, shown, attempt)
            selected = worker_result["selected_candidates"]
            outcome = {
                "row_id": row["row_id"],
                "case_id": row["case_id"],
                "mode": query.mode,
                "arm": arm,
                "status": worker_result["status"] if reason == "invoke" else reason,
                "context_cells": len(shown),
                "selected_id": selected[0]["model_cell_id"] if selected else None,
                "selected_position": next(
                    (
                        m["position"]
                        for m in mapping
                        if selected and m["shown_id"] == selected[0]["model_cell_id"]
                    ),
                    None,
                ),
                "worker": worker_result,
            }
            for name, value in [
                ("context.json", shown),
                ("mapping.json", mapping),
                ("worker-fundamental.json", attempt.model_dump()),
                (
                    "decision.json",
                    {
                        "reason": reason,
                        "generation_calls_before": before,
                        "generation_calls_after": used,
                        "runtime_stopped_before": was_halted,
                        "runtime_stopped_after": halted,
                    },
                ),
                ("result.json", outcome),
            ]:
                write_json(folder / name, value)
            outcomes.append(outcome)
    return summarize(outcomes, rows, source, used, halted)


def manifest_for(root, source, config, raw, test_fixture):
    return {
        "protocol": PROTOCOL,
        "run_kind": "test_fixture" if test_fixture else "development_order_diagnostic",
        "source_selection": {
            "path": source.relative_to(root).as_posix(),
            "integrity_sha256": file_sha(source / "integrity.json"),
        },
        "config_sha256": sha256(raw),
        "selection_metadata_sha256": config.selection_metadata_sha256,
        "llm_config": parent.worker.LLM.model_dump(),
        "code_hashes": {n: file_sha(p) for n, p in code_paths().items()},
        "independent_gold": False,
        "research_result": False,
    }


def run(root, raw=None, *, adapter=None, test_fixture=False):
    if adapter is not None and not test_fixture:
        raise ValueError("Injected order adapter requires test_fixture")
    root = root.resolve()
    raw = raw if raw is not None else (root / PROFILE).read_bytes()
    config, wc, source, rows = inputs(root, raw, test_fixture)
    if adapter is not None and adapter.config.model_dump() != parent.worker.LLM.model_dump():
        raise ValueError("Order adapter config differs")
    folder = output_base(root, NAMESPACE) / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    (folder / "config.json").write_bytes(raw)
    client = adapter

    def generate(destination, query, context):
        nonlocal client
        client = client or OllamaAdapter(parent.worker.LLM)
        return parent.worker.local_attempt(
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
        raise ValueError("Invalid order archive locator")
    recorded = decode((folder / "integrity.json").read_bytes())["files"]
    if recorded != archive.files(folder):
        raise ValueError("Order archive file set/hash differs")
    raw = (folder / "config.json").read_bytes()
    config, wc, source, rows = inputs(root, raw, test_fixture)
    manifest = manifest_for(root, source, config, raw, test_fixture)
    if decode((folder / "manifest.json").read_bytes()) != manifest or any(
        file_sha(folder / n) != h for n, h in manifest["code_hashes"].items()
    ):
        raise ValueError("Order code/config/source provenance differs")
    model_files = set()
    for row in rows:
        for arm in ARMS:
            prefix = f"case-{row['row_id']:03d}/{arm}/"
            invoked = decode((folder / prefix / "decision.json").read_bytes())["reason"] == "invoke"
            for name in recorded:
                if name.startswith(prefix) and name[len(prefix) :] not in TRIAL_FILES:
                    if not invoked or not parent.MODEL_PATH.fullmatch(name[len(prefix) :]):
                        raise ValueError("Unexpected order model activity/artifact")
                    model_files.add(name)
    temp = output_base(root, NAMESPACE + "-replay-tmp")
    temp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp) as temporary:
        scratch = Path(temporary)

        def attempt(destination, query, context):
            saved = folder / destination.relative_to(scratch)
            return parent.worker.recorded_attempt(
                saved, "fundamental", core.messages(query, context), wc.expected_model_digest
            )

        result = evaluate(source, rows, scratch, config, wc, attempt)
        rebuilt = archive.files(scratch)
        if (
            result != decode((folder / "result.json").read_bytes())
            or any(recorded.get(n) != h for n, h in rebuilt.items())
            or set(recorded)
            != {
                "config.json",
                "manifest.json",
                "result.json",
                *code_paths(),
                *rebuilt,
                *model_files,
            }
        ):
            raise ValueError("Recomputed order context/mapping/request/result differs")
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
    print(
        json.dumps({"path": str(folder), **{k: v for k, v in result.items() if k != "comparisons"}})
    )


if __name__ == "__main__":
    main()
