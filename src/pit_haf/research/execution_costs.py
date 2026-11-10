"""Replay-pinned transaction-cost component probes against observed price panels."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pit_haf.backtest import execution_costs
from pit_haf.backtest.contracts import instant
from pit_haf.data.hub import file_sha
from pit_haf.data.price_panel import Panel
from pit_haf.llm.ollama import write_json
from pit_haf.research import calendar_audit, price_panel, trade_prices
from pit_haf.research.calendar_audit import decode, dependency, output_base, verify_flat

SOURCES = {
    "execution_costs.py": execution_costs,
    "price_panel_runner.py": price_panel,
    "trade_price_runner.py": trade_prices,
    "calendar_audit.py": calendar_audit,
}
FIELDS = "id symbol session side filled_quantity share_origin dividend_obligation assumed_fill_price fill_price_basis source_id source_row source_raw_sha256 component_blockers components_computed notional broker_commission sale_transfer_tax known_components_total cash_effect_before_unmodeled_costs all_in_cost eligible_for_execution historical_availability_validated research_result".split()


def source_payloads(root, profile, sources_run):
    folder = dependency(root, "execution-cost-sources", sources_run)
    verify_flat(folder)
    expected = {
        "protocol": "execution_cost_source_capture_v0.1",
        "sources": [{"id": s.id, "url": s.url} for s in profile.sources],
    }
    if decode((folder / "source_plan.json").read_bytes()) != expected:
        raise ValueError("Execution cost source plan differs")
    manifest = decode((folder / "manifest.json").read_bytes())
    if (
        manifest["protocol"] != expected["protocol"]
        or manifest["research_result"] is not False
        or manifest["no_retries"] is not True
        or len(manifest["sources"]) != len(profile.sources)
    ):
        raise ValueError("Execution cost source capture manifest differs")
    required = {"source_plan.json", "manifest.json", "capture-execution-costs.ps1"}
    payloads = {}
    for spec, meta in zip(profile.sources, manifest["sources"]):
        if (
            meta["id"] != spec.id
            or meta["url"] != spec.url
            or meta["status"] != "captured"
            or meta["authentication_used"] is not False
            or meta["certificate_verification_disabled"] is not False
            or meta["automatic_retries"] != 0
        ):
            raise ValueError("Execution cost source identity or transport outcome differs")
        instant(meta["captured_at"])
        required.add(spec.id + ".raw")
        raw = (folder / (spec.id + ".raw")).read_bytes()
        if (
            meta["http_status"] != 200
            or meta["bytes"] != len(raw)
            or meta["sha256"] != spec.raw_sha256
            or file_sha(folder / (spec.id + ".raw")) != spec.raw_sha256
            or meta["content_type"].split(";")[0].strip().lower() != "text/html"
        ):
            raise ValueError("Execution cost source body/HTTP metadata differs")
        payloads[spec.id] = (raw, meta["content_encoding"])
    verify_flat(folder, required)
    execution_costs.validate_evidence(profile, payloads)
    return file_sha(folder / "integrity.json")


def derive(root, profile_bytes, sources_run, panel_run):
    profile = execution_costs.Profile.model_validate(decode(profile_bytes))
    source_seal = source_payloads(root, profile, sources_run)
    folder = dependency(root, "price-panels", panel_run)
    panel_result = price_panel.replay(root, folder)
    result = execution_costs.evaluate(profile, Panel.model_validate(panel_result["panel"]))
    return result, {
        "sources_run": sources_run,
        "sources_seal_sha256": source_seal,
        "panel_run": panel_run,
        "panel_seal_sha256": file_sha(folder / "integrity.json"),
    }


def run(root, profile_bytes, *, sources_run, panel_run):
    root = root.resolve()
    result, binding = derive(root, profile_bytes, sources_run, panel_run)
    folder = output_base(root, "execution-cost-audits") / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    (folder / "profile.json").write_bytes(profile_bytes)
    write_json(folder / "result.json", result)
    (folder / "quotes.csv").write_bytes(trade_prices.csv_bytes(result["quotes"], FIELDS))
    for name, module in SOURCES.items():
        (folder / name).write_bytes(Path(module.__file__).read_bytes())
    (folder / "execution_cost_runner.py").write_bytes(Path(__file__).read_bytes())
    write_json(
        folder / "manifest.json",
        {
            "protocol": execution_costs.PROTOCOL,
            "kind": result["kind"],
            "research_result": False,
            "eligible_for_execution": False,
            "historical_availability_validated": False,
            "independent_gold": False,
            "new_llm_calls": 0,
            "new_data_downloads": 0,
            "profile_sha256": file_sha(folder / "profile.json"),
            "dependency_binding": binding,
            "code_hashes": {
                name: file_sha(folder / name) for name in [*SOURCES, "execution_cost_runner.py"]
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
        or folder.parent != output_base(root, "execution-cost-audits")
        or folder.resolve().parent != folder.parent
    ):
        raise ValueError("Replay must select a project cost audit")
    verify_flat(
        folder,
        {
            "profile.json",
            "result.json",
            "quotes.csv",
            "manifest.json",
            *SOURCES,
            "execution_cost_runner.py",
        },
    )
    manifest = decode((folder / "manifest.json").read_bytes())
    saved = manifest["dependency_binding"]
    result, binding = derive(
        root, (folder / "profile.json").read_bytes(), saved["sources_run"], saved["panel_run"]
    )
    if (
        binding != saved
        or manifest["protocol"] != execution_costs.PROTOCOL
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
        or manifest["profile_sha256"] != file_sha(folder / "profile.json")
        or manifest["code_hashes"]
        != {name: file_sha(folder / name) for name in [*SOURCES, "execution_cost_runner.py"]}
        or result != decode((folder / "result.json").read_bytes())
    ):
        raise ValueError("Recomputed cost audit or provenance differs")
    if (folder / "quotes.csv").read_bytes() != trade_prices.csv_bytes(result["quotes"], FIELDS):
        raise ValueError("Recomputed cost CSV differs")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--sources-run")
    parser.add_argument("--panel-run")
    parser.add_argument("--profile", type=Path)
    args = parser.parse_args()
    if args.replay:
        if args.sources_run or args.panel_run or args.profile:
            parser.error("Replay uses saved profile and dependencies; omit overrides")
        folder, result = args.replay, replay(args.root, args.replay)
    else:
        if not args.sources_run or not args.panel_run:
            parser.error("Build requires --sources-run and --panel-run")
        profile = args.profile or args.root / "configs/execution_costs_v0_1.json"
        folder, result = run(
            args.root, profile.read_bytes(), sources_run=args.sources_run, panel_run=args.panel_run
        )
    print(
        json.dumps(
            {"path": str(folder), "counts": result["counts"], "eligible_for_execution": False}
        )
    )


if __name__ == "__main__":
    main()
