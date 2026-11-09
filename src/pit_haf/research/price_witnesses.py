"""Offline price-basis witness audit and replay, preserving all price sources unchanged."""

import argparse
import csv
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pit_haf.backtest.contracts import instant
from pit_haf.data import price_witnesses
from pit_haf.data.hub import file_sha
from pit_haf.data.market_prices import CapturePlan
from pit_haf.llm.ollama import write_json
from pit_haf.research import calendar_audit, event_catalog, market_snapshot
from pit_haf.research.calendar_audit import decode, dependency, output_base, verify_flat

FIELDS = "witness_id symbol adjustment_date source_role source_pdf_id pdf_page reference_bbox_10000 unadjusted_reference_claim adjusted_reference_claim previous_observed_session snapshot_previous_close snapshot_minus_unadjusted_reference observed_snapshot_to_anchor_ratio witness_reference_ratio formula_reference_before_rounding reported_minus_formula_reference formula_basis event_catalog_matches_claimed_distribution matched_provider_ids reference_record_date_statuses status snapshot_adjustment_status available_at independent_gold eligible_for_execution".split()
SOURCES = {
    "price_witnesses.py": price_witnesses,
    "event_catalog_runner.py": event_catalog,
    "market_snapshot.py": market_snapshot,
    "calendar_audit.py": calendar_audit,
}


def source_payloads(root, profile, sources_run):
    folder = dependency(root, "price-witness-sources", sources_run)
    verify_flat(folder)
    plan = decode((folder / "source_plan.json").read_bytes())
    manifest = decode((folder / "manifest.json").read_bytes())
    expected = {
        "protocol": "price_witness_source_capture_v0.1",
        "sources": [{"id": s.id, "url": s.url} for s in profile.sources],
    }
    if (
        plan != expected
        or manifest["protocol"] != plan["protocol"]
        or manifest["research_result"] is not False
        or manifest["no_retries"] is not True
        or len(manifest["sources"]) != len(profile.sources)
    ):
        raise ValueError("Price witness capture plan or manifest differs")
    payloads = {}
    required = {"source_plan.json", "manifest.json", "capture-price-witnesses.ps1"}
    for source, saved in zip(profile.sources, manifest["sources"]):
        required |= {source.id + ".raw", source.id + ".json"}
        meta = decode((folder / (source.id + ".json")).read_bytes())
        raw = (folder / (source.id + ".raw")).read_bytes()
        content_type = "application/pdf" if source.url.endswith(".pdf") else "text/html"
        if (
            meta != saved
            or meta["id"] != source.id
            or meta["url"] != source.url
            or meta["status"] != "captured"
            or meta["http_status"] != 200
            or meta["authentication_used"] is not False
            or meta["certificate_verification_disabled"] is not False
            or meta["automatic_retries"] != 0
            or meta["sha256"] != source.sha256
            or meta["bytes"] != len(raw)
            or meta["content_type"].split(";")[0].strip().lower() != content_type
        ):
            raise ValueError("Price witness transport differs or failed")
        instant(meta["captured_at"])
        payloads[source.id] = raw
    verify_flat(folder, required)
    return payloads, file_sha(folder / "integrity.json")


def derive(root, profile_bytes, sources_run, market_run, catalog_run):
    profile = price_witnesses.Profile.model_validate(decode(profile_bytes))
    raw, source_seal = source_payloads(root, profile, sources_run)
    market = dependency(root, "market-snapshots", market_run)
    market_snapshot.replay(root, market)
    market_plan = CapturePlan.model_validate(decode((market / "config.json").read_bytes()))
    catalog_folder = dependency(root, "event-catalogs", catalog_run)
    catalog = event_catalog.replay(root, catalog_folder)
    catalog_binding = decode((catalog_folder / "manifest.json").read_bytes())["dependency_binding"]
    catalog_source = dependency(root, "event-catalog-sources", catalog_binding["sources_run"])
    catalog_plan = decode((catalog_source / "source_plan.json").read_bytes())
    corporate = dependency(root, "corporate-actions", catalog_binding["corporate_run"])
    reference_market = decode((corporate / "manifest.json").read_bytes())["binding"][
        "market_run"
    ]
    if (
        (market_plan.start, market_plan.end) != (profile.start, profile.end)
        or (catalog_plan["start"], catalog_plan["end"]) != (profile.start, profile.end)
        or reference_market != market_run
    ):
        raise ValueError("Price witness window or reference market binding differs")
    result = price_witnesses.audit(
        profile, raw, decode((market / "normalized.json").read_bytes()), catalog
    )
    return result, {
        "sources_run": sources_run,
        "sources_seal_sha256": source_seal,
        "market_run": market_run,
        "market_seal_sha256": file_sha(market / "integrity.json"),
        "catalog_run": catalog_run,
        "catalog_seal_sha256": file_sha(catalog_folder / "integrity.json"),
    }


def csv_bytes(rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator="\n")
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


def run(root, profile_bytes, *, sources_run, market_run, catalog_run):
    root = root.resolve()
    result, binding = derive(root, profile_bytes, sources_run, market_run, catalog_run)
    folder = output_base(root, "price-witness-audits") / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    (folder / "profile.json").write_bytes(profile_bytes)
    write_json(folder / "result.json", result)
    (folder / "witnesses.csv").write_bytes(csv_bytes(result["witnesses"]))
    for name, module in SOURCES.items():
        (folder / name).write_bytes(Path(module.__file__).read_bytes())
    (folder / "price_witness_runner.py").write_bytes(Path(__file__).read_bytes())
    write_json(
        folder / "manifest.json",
        {
            "protocol": price_witnesses.PROTOCOL,
            "kind": result["kind"],
            "research_result": False,
            "eligible_for_execution": False,
            "historical_availability_validated": False,
            "independent_gold": False,
            "new_data_downloads": 0,
            "new_llm_calls": 0,
            "profile_sha256": file_sha(folder / "profile.json"),
            "dependency_binding": binding,
            "code_hashes": {
                name: file_sha(folder / name) for name in [*SOURCES, "price_witness_runner.py"]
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
        or folder.resolve().parent != output_base(root, "price-witness-audits")
        or folder.parent != output_base(root, "price-witness-audits")
    ):
        raise ValueError("Replay must select a project price witness run")
    verify_flat(
        folder,
        {
            "profile.json",
            "result.json",
            "witnesses.csv",
            "manifest.json",
            *SOURCES,
            "price_witness_runner.py",
        },
    )
    manifest = decode((folder / "manifest.json").read_bytes())
    binding = manifest["dependency_binding"]
    result, actual = derive(
        root,
        (folder / "profile.json").read_bytes(),
        binding["sources_run"],
        binding["market_run"],
        binding["catalog_run"],
    )
    if (
        actual != binding
        or manifest["protocol"] != price_witnesses.PROTOCOL
        or manifest["kind"] != result["kind"]
        or manifest["profile_sha256"] != file_sha(folder / "profile.json")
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
        != {name: file_sha(folder / name) for name in [*SOURCES, "price_witness_runner.py"]}
    ):
        raise ValueError("Price witness provenance or dependencies differ")
    if (
        result != decode((folder / "result.json").read_bytes())
        or csv_bytes(result["witnesses"]) != (folder / "witnesses.csv").read_bytes()
    ):
        raise ValueError("Recomputed price witness result or CSV differs")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--sources-run")
    parser.add_argument("--market-run")
    parser.add_argument("--catalog-run")
    args = parser.parse_args()
    if args.replay:
        if args.profile or args.sources_run or args.market_run or args.catalog_run:
            parser.error("Replay uses saved dependencies; omit overrides")
        folder, result = args.replay, replay(args.root, args.replay)
    else:
        if not args.sources_run or not args.market_run or not args.catalog_run:
            parser.error("Build requires --sources-run, --market-run and --catalog-run")
        profile = (args.profile or args.root / "configs/price_witnesses_v0_1.json").read_bytes()
        folder, result = run(
            args.root,
            profile,
            sources_run=args.sources_run,
            market_run=args.market_run,
            catalog_run=args.catalog_run,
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
