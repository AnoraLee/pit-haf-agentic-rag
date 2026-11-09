"""Offline source-bound dossiers for every unresolved dual-vendor price discrepancy."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pit_haf.backtest.contracts import instant
from pit_haf.data import price_conflicts
from pit_haf.data.hub import file_sha
from pit_haf.data.trade_prices import json_payload
from pit_haf.llm.ollama import write_json
from pit_haf.research import calendar_audit, trade_prices
from pit_haf.research.calendar_audit import decode, dependency, output_base, verify_flat

SOURCES = {
    "price_conflicts.py": price_conflicts,
    "trade_price_runner.py": trade_prices,
    "calendar_audit.py": calendar_audit,
}
FIELDS = {
    "cases.csv": "case_id symbol session_date field SSI VNDIRECT support_status support_value support_provenance resolution_status independent_gold eligible_for_execution".split(),
    "contexts.csv": "symbol vendor session_date reported_close reported_reference reported_change_VND close_minus_reported_change arithmetic_status reference_matches_own_close_change previous_observed_session previous_observed_close reference_matches_previous_close two_sessions_back_date two_sessions_back_close reference_matches_two_sessions_back_close OHLC_inside_reported_limits raw_auxiliary_fields provenance independent_gold causal_explanation_verified".split(),
}


def read_sources(root, sources_run):
    folder = dependency(root, "price-conflict-sources", sources_run)
    verify_flat(folder)
    plan = price_conflicts.Plan.model_validate(decode((folder / "source_plan.json").read_bytes()))
    manifest = decode((folder / "manifest.json").read_bytes())
    if (
        manifest["protocol"] != plan.protocol
        or manifest["research_result"] is not False
        or manifest["no_retries"] is not True
        or len(manifest["sources"]) != len(plan.sources)
    ):
        raise ValueError("Conflict capture manifest differs")
    required = {"source_plan.json", "manifest.json", "capture-price-conflicts.ps1"}
    support, failures, labels_validated = [], [], False
    for spec, saved in zip(plan.sources, manifest["sources"]):
        meta = saved
        if (
            meta["id"] != spec.id
            or meta["url"] != spec.url
            or meta["authentication_used"] is not False
            or meta["certificate_verification_disabled"] is not False
            or meta["automatic_retries"] != 0
        ):
            raise ValueError("Conflict source identity/provenance differs")
        instant(meta["captured_at"])
        if meta["status"] == "failed" and isinstance(meta.get("error"), str) and meta["error"]:
            failures.append({"source_id": spec.id, "kind": "transport", "error": meta["error"]})
            continue
        if meta["status"] != "captured":
            raise ValueError("Unknown conflict source outcome")
        required.add(spec.id + ".raw")
        raw = (folder / (spec.id + ".raw")).read_bytes()
        expected = (
            {"text/html"} if spec.role == "field_labels" else {"text/plain", "application/json"}
        )
        if (
            meta["http_status"] != 200
            or meta["sha256"] != file_sha(folder / (spec.id + ".raw"))
            or meta["bytes"] != len(raw)
            or meta["content_type"].split(";")[0].strip().lower() not in expected
        ):
            raise ValueError("Conflict source HTTP/body differs")
        try:
            if spec.role == "field_labels":
                price_conflicts.labels(raw, meta["content_encoding"])
                labels_validated = True
            else:
                support.extend(price_conflicts.cafef(raw, spec, meta["content_encoding"]))
        except (ValueError, TypeError, KeyError) as exc:
            failures.append({"source_id": spec.id, "kind": "schema_or_labels", "error": str(exc)})
    verify_flat(folder, required)
    return plan, support, failures, labels_validated, file_sha(folder / "integrity.json")


def contexts(root, trade, sources_run):
    source = dependency(root, "trade-price-sources", sources_run)
    # The caller has already replayed the entire trade audit and its source archive.
    selected = {(d["symbol"], d["session_date"]) for d in trade["field_disagreements"]}
    cache, result = {}, []
    for frame in trade["frames"]:
        for index, bar in enumerate(frame["bars"]):
            if (frame["symbol"], bar["session_date"]) not in selected:
                continue
            identifier = f"{frame['symbol']}_{frame['vendor']}_{bar['source_page']:03d}"
            if identifier not in cache:
                meta = decode((source / (identifier + ".json")).read_bytes())
                cache[identifier] = (
                    json_payload(
                        (source / (identifier + ".raw")).read_bytes(), meta["content_encoding"]
                    )["data"],
                    meta["sha256"],
                )
            rows, digest = cache[identifier]
            result.append(
                price_conflicts.context(
                    frame,
                    index,
                    rows[bar["source_row"]],
                    {
                        "sources_run": sources_run,
                        "source_id": identifier,
                        "source_row": bar["source_row"],
                        "raw_sha256": digest,
                    },
                )
            )
    return sorted(result, key=lambda c: (c["symbol"], c["session_date"], c["vendor"]))


def derive(root, sources_run, trade_run):
    plan, support, failures, label_context, seal = read_sources(root, sources_run)
    folder = dependency(root, "trade-price-audits", trade_run)
    trade = trade_prices.replay(root, folder)
    manifest = decode((folder / "manifest.json").read_bytes())
    binding = manifest["dependency_binding"]
    trade_source = dependency(root, "trade-price-sources", binding["sources_run"])
    trade_plan = decode((trade_source / "source_plan.json").read_bytes())
    if any(
        spec.symbol not in trade_plan["symbols"]
        or not trade_plan["start"] <= spec.start <= spec.end <= trade_plan["end"]
        for spec in plan.sources[1:]
    ):
        raise ValueError("Supporting query is outside the pinned trade universe/window")
    result = price_conflicts.dossiers(
        trade,
        contexts(root, trade, binding["sources_run"]),
        support,
        failures,
        labels_validated=label_context,
    )
    return result, {
        "sources_run": sources_run,
        "sources_seal_sha256": seal,
        "trade_run": trade_run,
        "trade_seal_sha256": file_sha(folder / "integrity.json"),
    }


def exports(result):
    return {
        "cases.csv": [{k: c[k] for k in FIELDS["cases.csv"]} for c in result["cases"]],
        "contexts.csv": result["session_contexts"],
    }


def run(root, *, sources_run, trade_run):
    root = root.resolve()
    result, binding = derive(root, sources_run, trade_run)
    folder = output_base(root, "price-conflict-audits") / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    write_json(folder / "result.json", result)
    for name, rows in exports(result).items():
        (folder / name).write_bytes(trade_prices.csv_bytes(rows, FIELDS[name]))
    for name, module in SOURCES.items():
        (folder / name).write_bytes(Path(module.__file__).read_bytes())
    (folder / "price_conflict_runner.py").write_bytes(Path(__file__).read_bytes())
    write_json(
        folder / "manifest.json",
        {
            "protocol": price_conflicts.PROTOCOL,
            "kind": result["kind"],
            "research_result": False,
            "eligible_for_execution": False,
            "independent_gold": False,
            "historical_availability_validated": False,
            "new_llm_calls": 0,
            "new_data_downloads": 0,
            "dependency_binding": binding,
            "code_hashes": {
                name: file_sha(folder / name) for name in [*SOURCES, "price_conflict_runner.py"]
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
        or folder.parent != output_base(root, "price-conflict-audits")
        or folder.resolve().parent != folder.parent
    ):
        raise ValueError("Replay must select a project conflict audit")
    verify_flat(
        folder, {"result.json", "manifest.json", *FIELDS, *SOURCES, "price_conflict_runner.py"}
    )
    manifest = decode((folder / "manifest.json").read_bytes())
    binding = manifest["dependency_binding"]
    result, actual = derive(root, binding["sources_run"], binding["trade_run"])
    if (
        binding != actual
        or manifest["protocol"] != price_conflicts.PROTOCOL
        or manifest["kind"] != result["kind"]
        or any(
            manifest[k] is not False
            for k in [
                "research_result",
                "eligible_for_execution",
                "independent_gold",
                "historical_availability_validated",
            ]
        )
        or manifest["new_llm_calls"] != 0
        or manifest["new_data_downloads"] != 0
        or manifest["code_hashes"]
        != {name: file_sha(folder / name) for name in [*SOURCES, "price_conflict_runner.py"]}
        or result != decode((folder / "result.json").read_bytes())
    ):
        raise ValueError("Recomputed conflict audit or provenance differs")
    for name, rows in exports(result).items():
        if (folder / name).read_bytes() != trade_prices.csv_bytes(rows, FIELDS[name]):
            raise ValueError("Recomputed conflict CSV differs")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--sources-run")
    parser.add_argument("--trade-run")
    args = parser.parse_args()
    if args.replay:
        if args.sources_run or args.trade_run:
            parser.error("Replay uses saved dependencies; omit overrides")
        folder, result = args.replay, replay(args.root, args.replay)
    else:
        if not args.sources_run or not args.trade_run:
            parser.error("Build requires --sources-run and --trade-run")
        folder, result = run(args.root, sources_run=args.sources_run, trade_run=args.trade_run)
    print(json.dumps({"path": str(folder), "counts": result["counts"], "research_result": False}))


if __name__ == "__main__":
    main()
