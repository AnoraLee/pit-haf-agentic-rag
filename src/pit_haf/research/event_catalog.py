"""Offline event catalog/source reconciliation and replay; no executable event promotion."""

import argparse
import csv
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pit_haf.backtest.contracts import instant
from pit_haf.data import event_catalog
from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import write_json
from pit_haf.research import calendar_audit, corporate_runner
from pit_haf.research.calendar_audit import decode, dependency, output_base, verify_flat

FIELDS = {
    "events.csv": "provider_id symbol row_index json_pointer event_code title classification provider_public_date record_date observed_ex_date provider_payout_date provider_listing_date provider_display_date cash_per_share provider_exercise_ratio stock_ratio_old stock_ratio_new diagnostic_candidate issues available_at broker_credit_at eligible_for_execution historical_availability_validated".split(),
    "comparisons.csv": "event_id symbol component record_date candidate_count provider_id observed_provider_ex_date checks agreement_on_compared_fields prior_record_date_status independent_gold eligible_for_execution".split(),
}
SOURCES = {
    "event_catalog.py": event_catalog,
    "calendar_audit.py": calendar_audit,
    "corporate_runner.py": corporate_runner,
}


def source_payloads(root, sources_run):
    folder = dependency(root, "event-catalog-sources", sources_run)
    verify_flat(folder)
    plan = event_catalog.Plan.model_validate(decode((folder / "source_plan.json").read_bytes()))
    manifest = decode((folder / "manifest.json").read_bytes())
    if (
        manifest["protocol"] != plan.protocol
        or manifest["research_result"] is not False
        or manifest["no_retries"] is not True
        or len(manifest["sources"]) != len(plan.symbols)
    ):
        raise ValueError("Event source manifest differs")
    required = {"source_plan.json", "manifest.json", "capture-event-catalog.ps1"}
    catalogs = []
    for symbol, saved in zip(plan.symbols, manifest["sources"]):
        required |= {symbol + ".raw", symbol + ".json"}
        raw = (folder / (symbol + ".raw")).read_bytes()
        meta = decode((folder / (symbol + ".json")).read_bytes())
        if (
            meta != saved
            or meta["symbol"] != symbol
            or meta["url"] != event_catalog.source_url(plan, symbol)
            or meta["status"] != "captured"
            or meta["http_status"] != 200
            or meta["authentication_used"] is not False
            or meta["certificate_verification_disabled"] is not False
            or meta["automatic_retries"] != 0
            or meta["sha256"] != file_sha(folder / (symbol + ".raw"))
            or meta["bytes"] != len(raw)
            or meta["content_type"].split(";")[0].strip().lower() != "application/json"
        ):
            raise ValueError("Event source transport differs or failed")
        instant(meta["captured_at"])
        catalog = event_catalog.decode(raw, plan, symbol, encoding=meta["content_encoding"])
        catalogs.append(
            catalog
            | {
                "captured_at": meta["captured_at"],
                "raw_sha256": meta["sha256"],
                "historical_available_at": None,
            }
        )
    verify_flat(folder, required)
    return catalogs, plan, file_sha(folder / "integrity.json")


def derive(root, sources_run, corporate_run):
    catalogs, plan, source_seal = source_payloads(root, sources_run)
    reference = dependency(root, "corporate-actions", corporate_run)
    result = corporate_runner.replay(root, reference)
    book = decode((reference / "book.json").read_bytes())
    if not isinstance(book, dict) or (book["audit_start"], book["audit_end"]) != (
        plan.start,
        plan.end,
    ):
        raise ValueError("Event catalog and reference audit windows differ")
    if not {e["symbol"] for e in result["events"]} <= set(plan.symbols):
        raise ValueError("Catalog must include each reference symbol")
    return event_catalog.compare(catalogs, result), {
        "sources_run": sources_run,
        "sources_seal_sha256": source_seal,
        "corporate_run": corporate_run,
        "corporate_seal_sha256": file_sha(reference / "integrity.json"),
    }


def exports(result):
    return {
        "events.csv": [r for c in result["catalogs"] for r in c["events"]],
        "comparisons.csv": result["reference_comparisons"],
    }


def csv_bytes(rows, fields):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                k: json.dumps(v, ensure_ascii=False, sort_keys=True)
                if isinstance(v, (dict, list))
                else v
                for k, v in row.items()
            }
        )
    return out.getvalue().encode()


def run(root, *, sources_run, corporate_run):
    root = root.resolve()
    result, binding = derive(root, sources_run, corporate_run)
    folder = output_base(root, "event-catalogs") / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    write_json(folder / "result.json", result)
    for name, rows in exports(result).items():
        (folder / name).write_bytes(csv_bytes(rows, FIELDS[name]))
    for name, module in SOURCES.items():
        (folder / name).write_bytes(Path(module.__file__).read_bytes())
    (folder / "event_catalog_runner.py").write_bytes(Path(__file__).read_bytes())
    write_json(
        folder / "manifest.json",
        {
            "protocol": event_catalog.PROTOCOL,
            "kind": result["kind"],
            "research_result": False,
            "eligible_for_execution": False,
            "independent_gold": False,
            "historical_availability_validated": False,
            "new_llm_calls": 0,
            "new_data_downloads": 0,
            "dependency_binding": binding,
            "code_hashes": {
                name: file_sha(folder / name) for name in [*SOURCES, "event_catalog_runner.py"]
            },
        },
    )
    write_json(
        folder / "integrity.json", {"files": {p.name: file_sha(p) for p in folder.iterdir()}}
    )
    return folder, result


def replay(root, folder):
    root = root.resolve()
    folder = Path(folder).absolute()
    if (
        folder.is_symlink()
        or folder.resolve().parent != output_base(root, "event-catalogs")
        or folder.parent != output_base(root, "event-catalogs")
    ):
        raise ValueError("Replay must select a project event catalog run")
    verify_flat(
        folder, {"result.json", "manifest.json", *FIELDS, *SOURCES, "event_catalog_runner.py"}
    )
    manifest = decode((folder / "manifest.json").read_bytes())
    binding = manifest["dependency_binding"]
    result, actual = derive(root, binding["sources_run"], binding["corporate_run"])
    if (
        actual != binding
        or manifest["protocol"] != event_catalog.PROTOCOL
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
        != {name: file_sha(folder / name) for name in [*SOURCES, "event_catalog_runner.py"]}
    ):
        raise ValueError("Event catalog provenance or dependencies differ")
    if result != decode((folder / "result.json").read_bytes()):
        raise ValueError("Recomputed event catalog differs")
    for name, rows in exports(result).items():
        if csv_bytes(rows, FIELDS[name]) != (folder / name).read_bytes():
            raise ValueError("Recomputed event CSV differs")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--sources-run")
    parser.add_argument("--corporate-run")
    args = parser.parse_args()
    if args.replay:
        if args.sources_run or args.corporate_run:
            parser.error("Replay uses saved dependencies; omit overrides")
        folder, result = args.replay, replay(args.root, args.replay)
    else:
        if not args.sources_run or not args.corporate_run:
            parser.error("Build requires --sources-run and --corporate-run")
        folder, result = run(
            args.root, sources_run=args.sources_run, corporate_run=args.corporate_run
        )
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
