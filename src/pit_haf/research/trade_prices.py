"""Offline dual-vendor reported trade price audit, full pagination provenance and replay."""

import argparse
import csv
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pit_haf.backtest.contracts import instant
from pit_haf.data import trade_prices
from pit_haf.data.hub import file_sha
from pit_haf.data.market_prices import CapturePlan
from pit_haf.llm.ollama import write_json
from pit_haf.research import calendar_audit, price_witnesses
from pit_haf.research.calendar_audit import decode, dependency, output_base, verify_flat

SOURCES = {
    "trade_prices.py": trade_prices,
    "price_witness_runner.py": price_witnesses,
    "calendar_audit.py": calendar_audit,
}
FIELDS = {
    "bars.csv": "symbol vendor session_date open high low close adjusted_open adjusted_high adjusted_low adjusted_close reference ceiling floor volume ohlc_order_valid source_page source_row source_time_label available_at".split(),
    "differences.csv": "symbol session_date field SSI VNDIRECT".split(),
    "anchors.csv": "witness_id symbol vendor previous_session adjustment_date close unadjusted_reference_claim ex_reference adjusted_reference_claim checks agreement_on_selected_fields independent_gold eligible_for_execution".split(),
}


def source_frames(root, sources_run):
    folder = dependency(root, "trade-price-sources", sources_run)
    verify_flat(folder)
    plan = trade_prices.Plan.model_validate(decode((folder / "source_plan.json").read_bytes()))
    manifest = decode((folder / "manifest.json").read_bytes())
    sources = manifest["sources"]
    if (
        manifest["protocol"] != plan.protocol
        or manifest["research_result"] is not False
        or manifest["no_retries"] is not True
        or not 2 * len(plan.symbols) <= len(sources) <= 26 * len(plan.symbols)
    ):
        raise ValueError("Trade source manifest differs or exceeds budget")
    required = {"manifest.json", "source_plan.json", "capture-trade-prices.ps1"}
    grouped = {}
    failures = []
    keys = []
    for saved in sources:
        symbol, vendor, page = saved["symbol"], saved["vendor"], saved["page"]
        url = trade_prices.source_url(plan, symbol, vendor, page)
        key = (plan.symbols.index(symbol), 0 if vendor == "SSI" else 1, page)
        keys.append(key)
        identifier = f"{symbol}_{vendor}_{page:03d}"
        required.add(identifier + ".json")
        meta = decode((folder / (identifier + ".json")).read_bytes())
        if (
            meta != saved
            or meta["id"] != identifier
            or meta["url"] != url
            or meta["authentication_used"] is not False
            or meta["certificate_verification_disabled"] is not False
            or meta["automatic_retries"] != 0
        ):
            raise ValueError("Trade transport identity differs")
        instant(meta["captured_at"])
        if meta["status"] == "captured":
            required.add(identifier + ".raw")
            raw = (folder / (identifier + ".raw")).read_bytes()
            if (
                meta["http_status"] != 200
                or meta["bytes"] != len(raw)
                or meta["sha256"] != file_sha(folder / (identifier + ".raw"))
                or meta["content_type"].split(";")[0].strip().lower() != "application/json"
            ):
                raise ValueError("Trade captured body transport differs")
            grouped.setdefault((symbol, vendor), []).append((page, raw, meta["content_encoding"]))
        elif meta["status"] == "failed" and isinstance(meta.get("error"), str) and meta["error"]:
            failures.append(
                {
                    "symbol": symbol,
                    "vendor": vendor,
                    "page": page,
                    "kind": "transport",
                    "error": meta["error"],
                }
            )
        else:
            raise ValueError("Unknown trade source outcome")
    if keys != sorted(set(keys)) or any(
        (i, v, 1) not in keys for i in range(len(plan.symbols)) for v in [0, 1]
    ):
        raise ValueError("Missing, duplicated or unordered trade request identities")
    verify_flat(folder, required)
    frames = []
    for symbol in plan.symbols:
        for vendor in ["SSI", "VNDIRECT"]:
            captured = grouped.get((symbol, vendor), [])
            if not captured:
                continue
            try:
                pages = [
                    trade_prices.decode_page(raw, plan, symbol, vendor, page, encoding=encoding)
                    for page, raw, encoding in captured
                ]
                frames.append(trade_prices.combine(plan, symbol, vendor, pages))
            except (ValueError, TypeError, KeyError) as exc:
                failures.append(
                    {
                        "symbol": symbol,
                        "vendor": vendor,
                        "kind": "decode_or_pagination",
                        "error": str(exc),
                    }
                )
    for item in manifest.get("pagination_errors", []):
        failures.append({"kind": "capture_pagination", "error": item})
    return plan, frames, failures, file_sha(folder / "integrity.json")


def derive(root, sources_run, witness_run):
    plan, frames, failures, source_seal = source_frames(root, sources_run)
    witness = dependency(root, "price-witness-audits", witness_run)
    reference = price_witnesses.replay(root, witness)
    manifest = decode((witness / "manifest.json").read_bytes())
    profile = decode((witness / "profile.json").read_bytes())
    if (profile["start"], profile["end"]) != (plan.start, plan.end):
        raise ValueError("Trade and witness windows differ")
    market = dependency(root, "market-snapshots", manifest["dependency_binding"]["market_run"])
    market_plan = CapturePlan.model_validate(decode((market / "config.json").read_bytes()))
    if (market_plan.start, market_plan.end) != (plan.start, plan.end):
        raise ValueError("Trade and legacy market windows differ")
    report = trade_prices.compare(
        plan, frames, failures, reference, decode((market / "normalized.json").read_bytes())
    )
    return report, {
        "sources_run": sources_run,
        "sources_seal_sha256": source_seal,
        "witness_run": witness_run,
        "witness_seal_sha256": file_sha(witness / "integrity.json"),
    }


def exports(result):
    return {
        "bars.csv": [
            {"symbol": f["symbol"], "vendor": f["vendor"], **bar}
            for f in result["frames"]
            for bar in f["bars"]
        ],
        "differences.csv": result["field_disagreements"],
        "anchors.csv": result["anchor_comparisons"],
    }


def csv_bytes(rows, fields):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                k: json.dumps(v, ensure_ascii=False, sort_keys=True)
                if isinstance(v, (list, dict))
                else v
                for k, v in row.items()
            }
        )
    return out.getvalue().encode()


def run(root, *, sources_run, witness_run):
    root = root.resolve()
    result, binding = derive(root, sources_run, witness_run)
    folder = output_base(root, "trade-price-audits") / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    write_json(folder / "result.json", result)
    for name, rows in exports(result).items():
        (folder / name).write_bytes(csv_bytes(rows, FIELDS[name]))
    for name, module in SOURCES.items():
        (folder / name).write_bytes(Path(module.__file__).read_bytes())
    (folder / "trade_price_runner.py").write_bytes(Path(__file__).read_bytes())
    write_json(
        folder / "manifest.json",
        {
            "protocol": trade_prices.PROTOCOL,
            "kind": result["kind"],
            "research_result": False,
            "eligible_for_execution": False,
            "historical_availability_validated": False,
            "independent_gold": False,
            "new_llm_calls": 0,
            "new_data_downloads": 0,
            "dependency_binding": binding,
            "code_hashes": {
                name: file_sha(folder / name) for name in [*SOURCES, "trade_price_runner.py"]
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
        or folder.resolve().parent != output_base(root, "trade-price-audits")
        or folder.parent != output_base(root, "trade-price-audits")
    ):
        raise ValueError("Replay must select a project trade price audit")
    verify_flat(
        folder, {"result.json", "manifest.json", *FIELDS, *SOURCES, "trade_price_runner.py"}
    )
    manifest = decode((folder / "manifest.json").read_bytes())
    binding = manifest["dependency_binding"]
    result, actual = derive(root, binding["sources_run"], binding["witness_run"])
    if (
        actual != binding
        or manifest["protocol"] != trade_prices.PROTOCOL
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
        or manifest["code_hashes"]
        != {name: file_sha(folder / name) for name in [*SOURCES, "trade_price_runner.py"]}
    ):
        raise ValueError("Trade audit provenance or dependencies differ")
    if result != decode((folder / "result.json").read_bytes()):
        raise ValueError("Recomputed trade audit differs")
    for name, rows in exports(result).items():
        if csv_bytes(rows, FIELDS[name]) != (folder / name).read_bytes():
            raise ValueError("Recomputed trade CSV differs")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--sources-run")
    parser.add_argument("--witness-run")
    args = parser.parse_args()
    if args.replay:
        if args.sources_run or args.witness_run:
            parser.error("Replay uses saved dependencies; omit overrides")
        folder, result = args.replay, replay(args.root, args.replay)
    else:
        if not args.sources_run or not args.witness_run:
            parser.error("Build requires --sources-run and --witness-run")
        folder, result = run(args.root, sources_run=args.sources_run, witness_run=args.witness_run)
    print(
        json.dumps(
            {
                "path": str(folder),
                "kind": result["kind"],
                "counts": result["counts"],
                "research_result": False,
            }
        )
    )


if __name__ == "__main__":
    main()
