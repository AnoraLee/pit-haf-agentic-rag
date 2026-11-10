"""Replay-bound single-vendor price panel, quarantine and observed-window preflight."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pit_haf.data import price_panel
from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import write_json
from pit_haf.research import calendar_audit, price_conflicts, trade_prices
from pit_haf.research.calendar_audit import decode, dependency, output_base, verify_flat

SOURCES = {
    "price_panel.py": price_panel,
    "price_conflict_runner.py": price_conflicts,
    "trade_price_runner.py": trade_prices,
    "calendar_audit.py": calendar_audit,
}
FIELDS = {
    "bars.csv": list(price_panel.PanelBar.model_fields),
    "issues.csv": list(price_panel.Issue.model_fields),
    "windows.csv": "symbol decision_session lookback observed_bars quarantine_case_ids inspection_blockers retrospective_inspection_ready execution_blockers eligible_for_execution historical_availability_validated research_result".split(),
}


def derive(root, policy_bytes, conflict_run):
    policy = price_panel.Policy.model_validate(decode(policy_bytes))
    conflict_folder = dependency(root, "price-conflict-audits", conflict_run)
    conflicts = price_conflicts.replay(root, conflict_folder)
    conflict_manifest = decode((conflict_folder / "manifest.json").read_bytes())
    trade_run = conflict_manifest["dependency_binding"]["trade_run"]
    trade_folder = dependency(root, "trade-price-audits", trade_run)
    # Conflict replay above already verified and rederived the entire trade/source chain.
    trade = decode((trade_folder / "result.json").read_bytes())
    trade_manifest = decode((trade_folder / "manifest.json").read_bytes())
    sources_run = trade_manifest["dependency_binding"]["sources_run"]
    source = dependency(root, "trade-price-sources", sources_run)
    source_hashes = {}
    for frame in trade["frames"]:
        if frame["vendor"] != policy.primary_vendor:
            continue
        identifier = frame["symbol"] + "_VNDIRECT_001"
        meta = decode((source / (identifier + ".json")).read_bytes())
        source_hashes[(frame["symbol"], 1)] = meta["sha256"]
    panel = price_panel.build(policy, trade, conflicts, source_hashes)
    return price_panel.report(policy, panel), {
        "conflict_run": conflict_run,
        "conflict_seal_sha256": file_sha(conflict_folder / "integrity.json"),
        "trade_run": trade_run,
        "trade_seal_sha256": file_sha(trade_folder / "integrity.json"),
        "sources_run": sources_run,
        "sources_seal_sha256": file_sha(source / "integrity.json"),
    }


def exports(result):
    return {
        "bars.csv": result["panel"]["bars"],
        "issues.csv": result["panel"]["issues"],
        "windows.csv": [{k: w[k] for k in FIELDS["windows.csv"]} for w in result["windows"]],
    }


def run(root, policy_bytes, *, conflict_run):
    root = root.resolve()
    result, binding = derive(root, policy_bytes, conflict_run)
    folder = output_base(root, "price-panels") / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    (folder / "policy.json").write_bytes(policy_bytes)
    write_json(folder / "result.json", result)
    write_json(folder / "panel.json", result["panel"])
    for name, rows in exports(result).items():
        (folder / name).write_bytes(trade_prices.csv_bytes(rows, FIELDS[name]))
    for name, module in SOURCES.items():
        (folder / name).write_bytes(Path(module.__file__).read_bytes())
    (folder / "price_panel_runner.py").write_bytes(Path(__file__).read_bytes())
    write_json(
        folder / "manifest.json",
        {
            "protocol": price_panel.PROTOCOL,
            "kind": result["kind"],
            "research_result": False,
            "eligible_for_execution": False,
            "historical_availability_validated": False,
            "independent_gold": False,
            "new_llm_calls": 0,
            "new_data_downloads": 0,
            "policy_sha256": file_sha(folder / "policy.json"),
            "dependency_binding": binding,
            "code_hashes": {
                name: file_sha(folder / name) for name in [*SOURCES, "price_panel_runner.py"]
            },
        },
    )
    write_json(
        folder / "integrity.json", {"files": {p.name: file_sha(p) for p in folder.iterdir()}}
    )
    return folder, result


def replay(root, folder):
    root, folder = root.resolve(), Path(folder).absolute()
    if (
        folder.is_symlink()
        or folder.parent != output_base(root, "price-panels")
        or folder.resolve().parent != folder.parent
    ):
        raise ValueError("Replay must select a project price panel")
    verify_flat(
        folder,
        {
            "policy.json",
            "result.json",
            "panel.json",
            "manifest.json",
            *FIELDS,
            *SOURCES,
            "price_panel_runner.py",
        },
    )
    manifest = decode((folder / "manifest.json").read_bytes())
    result, binding = derive(
        root, (folder / "policy.json").read_bytes(), manifest["dependency_binding"]["conflict_run"]
    )
    if (
        binding != manifest["dependency_binding"]
        or manifest["protocol"] != price_panel.PROTOCOL
        or manifest["kind"] != result["kind"]
        or any(
            manifest[k] is not False
            for k in [
                "research_result",
                "eligible_for_execution",
                "historical_availability_validated",
                "independent_gold",
            ]
        )
        or manifest["new_llm_calls"] != 0
        or manifest["new_data_downloads"] != 0
        or manifest["policy_sha256"] != file_sha(folder / "policy.json")
        or manifest["code_hashes"]
        != {name: file_sha(folder / name) for name in [*SOURCES, "price_panel_runner.py"]}
        or result != decode((folder / "result.json").read_bytes())
        or result["panel"] != decode((folder / "panel.json").read_bytes())
    ):
        raise ValueError("Recomputed panel, policy or provenance differs")
    for name, rows in exports(result).items():
        if (folder / name).read_bytes() != trade_prices.csv_bytes(rows, FIELDS[name]):
            raise ValueError("Recomputed panel CSV differs")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--conflict-run")
    parser.add_argument("--policy", type=Path)
    args = parser.parse_args()
    if args.replay:
        if args.conflict_run or args.policy:
            parser.error("Replay uses saved dependencies and policy; omit overrides")
        folder, result = args.replay, replay(args.root, args.replay)
    else:
        if not args.conflict_run:
            parser.error("Build requires --conflict-run")
        profile = args.policy or args.root / "configs/price_panel_v0_1.json"
        folder, result = run(args.root, profile.read_bytes(), conflict_run=args.conflict_run)
    print(
        json.dumps(
            {"path": str(folder), "counts": result["counts"], "eligible_for_execution": False}
        )
    )


if __name__ == "__main__":
    main()
