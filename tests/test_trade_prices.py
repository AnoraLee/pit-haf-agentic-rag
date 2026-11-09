"""Raw/adjusted mapping, pagination completeness, mismatch retention and offline replay."""

import copy
import gzip
import json
import subprocess
import sys
from datetime import date, timedelta
from decimal import Context, localcontext

import pytest
from test_corporate_actions import reseal
from test_price_witnesses import dependencies as witness_dependencies

from pit_haf.data.hub import file_sha
from pit_haf.data.trade_prices import Plan, combine, compare, decode_page, source_url
from pit_haf.llm.ollama import write_json
from pit_haf.research import price_witnesses
from pit_haf.research import trade_prices as runner


def plan(**updates):
    return Plan.model_validate(
        {
            "protocol": "dual_trade_price_capture_v0.1",
            "start": "2024-01-01",
            "end": "2024-01-12",
            "symbols": ["AAA"],
            "ssi_page_size": 40,
            "max_ssi_pages": 25,
            "vndirect_page_size": 1000,
            **updates,
        }
    )


def ssi(day="2024-01-02", **updates):
    return {
        "symbol": "AAA",
        "tradingDate": date.fromisoformat(day).strftime("%d/%m/%Y"),
        "openRaw": "10",
        "highRaw": "11",
        "lowRaw": "9",
        "closeRaw": "10",
        "open": "7.2",
        "high": "7.4",
        "low": "7",
        "close": "7.25",
        "closePriceAdjusted": "7.25",
        "refPrice": "10",
        "ceilingPrice": "11",
        "floorPrice": "9",
        "totalMatchVol": "100",
        **updates,
    }


def vnd(day="2024-01-02", **updates):
    return {
        "code": "AAA",
        "date": day,
        "time": "15:06:08",
        "type": "STOCK",
        "floor": "HOSE",
        "open": 0.01,
        "high": 0.011,
        "low": 0.009,
        "close": 0.01,
        "adOpen": 0.0072,
        "adHigh": 0.0074,
        "adLow": 0.007,
        "adClose": 0.00725,
        "basicPrice": 0.01,
        "ceilingPrice": 0.011,
        "floorPrice": 0.009,
        "nmVolume": 100,
        **updates,
    }


def payload(vendor, rows=None, page=1, total=None):
    rows = (
        ([ssi(), ssi("2024-01-10")] if vendor == "SSI" else [vnd(), vnd("2024-01-10")])
        if rows is None
        else rows
    )
    total = len(rows) if total is None else total
    if vendor == "SSI":
        return {
            "code": "SUCCESS",
            "status": "ok",
            "data": rows,
            "paging": {"total": total, "page": page, "pageSize": 40},
        }
    return {
        "data": rows,
        "currentPage": 1,
        "size": 1000,
        "totalElements": total,
        "totalPages": (total + 999) // 1000,
    }


def decoded(vendor, data=None, *, page=1, settings=None):
    return decode_page(
        json.dumps(payload(vendor) if data is None else data).encode(),
        settings or plan(),
        "AAA",
        vendor,
        page,
        encoding="identity",
    )


def frames():
    return [combine(plan(), "AAA", v, [decoded(v)]) for v in ["SSI", "VNDIRECT"]]


def reference():
    return {
        "kind": "real_price_basis_witness_diagnostic",
        "eligible_for_execution": False,
        "witnesses": [
            {
                "witness_id": "fixture",
                "symbol": "AAA",
                "previous_observed_session": "2024-01-02",
                "adjustment_date": "2024-01-10",
                "unadjusted_reference_claim": "10",
                "adjusted_reference_claim": "10",
            }
        ],
    }


def legacy():
    return [
        {
            "symbol": "AAA",
            "normalized": {"bars": [{"session_date": d} for d in ["2024-01-02", "2024-01-10"]]},
        }
    ]


def test_explicit_raw_fields_never_alias_adjusted_and_vndirect_units_are_exact():
    left, right = frames()
    assert left["bars"][0]["close"] == right["bars"][0]["close"] == "10"
    assert left["bars"][0]["adjusted_close"] == right["bars"][0]["adjusted_close"] == "7.25"
    assert left["bars"][0]["volume"] == right["bars"][0]["volume"] == 100
    assert left["source_price_multiplier"] == "1" and right["source_price_multiplier"] == "1000"
    assert left["bars"][0]["available_at"] is None and not left["eligible_for_execution"]
    before = copy.deepcopy((left, right))
    report = compare(plan(), [left, right], [], reference(), legacy())
    assert (
        report["counts"]["normalized_vendor_bars"] == 4
        and report["counts"]["common_symbol_sessions"] == 2
    )
    assert report["counts"]["anchor_vendor_pairs_agree"] == 2 and not report["field_disagreements"]
    assert (
        report["symbols"][0]["reported_trade_fields_candidate"]
        and not report["eligible_for_execution"]
    )
    assert (
        not report["upstream_source_independence_established"]
        and not report["raw_prices_reconstructed_from_factors"]
    )
    assert (left, right) == before
    with localcontext(Context(prec=2)):
        assert frames() == [left, right]


def test_all_field_disagreements_are_preserved_without_vendor_selection():
    data = frames()
    data[1]["bars"][0]["open"] = "10.5"
    data[1]["bars"][1]["volume"] = 101
    report = compare(plan(), data, [], reference(), legacy())
    assert report["counts"]["raw_field_disagreements"] == 2
    assert report["counts"]["disagreements_by_field"] == {"open": 1, "volume": 1}
    assert report["counts"]["disagreement_symbol_sessions"] == 2
    assert (
        len(report["frames"]) == 2 and not report["symbols"][0]["reported_trade_fields_candidate"]
    )
    assert (
        report["field_disagreements"][0]["SSI"] == "10"
        and report["field_disagreements"][0]["VNDIRECT"] == "10.5"
    )


def test_incomplete_pagination_cannot_be_promoted_and_empty_series_retains_headers():
    settings = plan(end="2024-03-01")
    rows = [ssi((date(2024, 1, 1) + timedelta(days=i)).isoformat()) for i in range(40)]
    first = decoded("SSI", payload("SSI", rows, total=41), settings=settings)
    partial = combine(settings, "AAA", "SSI", [first])
    assert len(partial["bars"]) == 40 and not partial["provider_pagination_complete"]
    last = decoded(
        "SSI", payload("SSI", [ssi("2024-02-10")], page=2, total=41), page=2, settings=settings
    )
    full = combine(settings, "AAA", "SSI", [first, last])
    assert full["provider_pagination_complete"] and len(full["bars"]) == 41
    empty = combine(plan(), "AAA", "SSI", [decoded("SSI", payload("SSI", []))])
    assert empty["provider_pagination_complete"] and empty["bars"] == []


@pytest.mark.parametrize(
    "change", ["duplicate", "missing_page", "changed_total", "bad_size", "bool_total"]
)
def test_ambiguous_or_inconsistent_pagination_fails_closed(change):
    if change == "duplicate":
        page = decoded("SSI", payload("SSI", [ssi(), ssi()]))
        with pytest.raises(ValueError):
            combine(plan(), "AAA", "SSI", [page])
    elif change == "missing_page":
        page = decoded("SSI")
        page["page"] = 2
        with pytest.raises(ValueError):
            combine(plan(), "AAA", "SSI", [page])
    elif change == "changed_total":
        first = decoded("SSI")
        second = copy.deepcopy(first)
        second.update(page=2, total=3)
        with pytest.raises(ValueError):
            combine(plan(), "AAA", "SSI", [first, second])
    else:
        data = payload("SSI")
        data["paging"]["pageSize" if change == "bad_size" else "total"] = (
            1000 if change == "bad_size" else True
        )
        with pytest.raises(ValueError):
            decoded("SSI", data)


@pytest.mark.parametrize(
    "vendor,change",
    [
        ("SSI", "missing_raw"),
        ("SSI", "wrong_symbol"),
        ("SSI", "outside"),
        ("SSI", "number"),
        ("SSI", "zero"),
        ("VNDIRECT", "bool"),
        ("VNDIRECT", "string"),
        ("VNDIRECT", "volume"),
        ("VNDIRECT", "market"),
        ("VNDIRECT", "page"),
    ],
)
def test_wrong_identity_units_types_or_missing_raw_fields_do_not_fallback(vendor, change):
    data = payload(vendor)
    row = data["data"][0]
    if change == "missing_raw":
        row.pop("closeRaw")
    elif change == "wrong_symbol":
        row["symbol"] = "BBB"
    elif change == "outside":
        row["tradingDate"] = "31/12/2023"
    elif change == "number":
        row["openRaw"] = 10
    elif change == "zero":
        row["openRaw"] = "0"
    elif change == "bool":
        row["open"] = True
    elif change == "string":
        row["open"] = "0.01"
    elif change == "volume":
        row["nmVolume"] = 100.5
    elif change == "market":
        row["floor"] = "UPCOM"
    else:
        data["currentPage"] = 2
    with pytest.raises((ValueError, KeyError)):
        decoded(vendor, data)


def test_raw_ohlc_issue_remains_visible_and_blocks_candidate_instead_of_being_fixed():
    data = payload("SSI")
    data["data"][0]["lowRaw"] = "12"
    left = combine(plan(), "AAA", "SSI", [decoded("SSI", data)])
    assert left["ohlc_issue_dates"] == ["2024-01-02"] and left["bars"][0]["low"] == "12"
    report = compare(plan(), [left, frames()[1]], [], reference(), legacy())
    assert not report["symbols"][0]["reported_trade_fields_candidate"]


def test_missing_vendor_date_or_witness_anchor_cannot_be_promoted():
    data = frames()
    data[1]["bars"].pop()
    report = compare(plan(), data, [], reference(), legacy())
    assert report["symbols"][0]["SSI_only"] == ["2024-01-10"]
    assert not report["symbols"][0]["reported_trade_fields_candidate"]
    r = reference()
    r["witnesses"][0]["unadjusted_reference_claim"] = "11"
    report = compare(plan(), frames(), [], r, legacy())
    assert (
        report["counts"]["anchor_vendor_pairs_agree"] == 0
        and not report["symbols"][0]["reported_trade_fields_candidate"]
    )
    report = compare(plan(), frames(), [], reference(), [])
    assert not report["symbols"][0]["dates_match_legacy_snapshot"]


def dependencies(root):
    profile, witness_source, market, catalog = witness_dependencies(root)
    witness, _ = price_witnesses.run(
        root,
        profile.model_dump_json().encode(),
        sources_run=witness_source.name,
        market_run=market,
        catalog_run=catalog.name,
    )
    folder = root / "outputs/trade-price-sources/20261109T000000Z-abcdef12"
    folder.mkdir(parents=True)
    metas = []
    for vendor in ["SSI", "VNDIRECT"]:
        identifier = "AAA_" + vendor + "_001"
        raw = gzip.compress(json.dumps(payload(vendor)).encode())
        (folder / (identifier + ".raw")).write_bytes(raw)
        meta = {
            "id": identifier,
            "symbol": "AAA",
            "vendor": vendor,
            "page": 1,
            "url": source_url(plan(), "AAA", vendor, 1),
            "status": "captured",
            "http_status": 200,
            "authentication_used": False,
            "certificate_verification_disabled": False,
            "automatic_retries": 0,
            "captured_at": "2026-11-09T00:00:00Z",
            "sha256": file_sha(folder / (identifier + ".raw")),
            "bytes": len(raw),
            "content_type": "application/json",
            "content_encoding": "gzip",
        }
        metas.append(meta)
        write_json(folder / (identifier + ".json"), meta)
    write_json(folder / "source_plan.json", plan().model_dump())
    write_json(
        folder / "manifest.json",
        {
            "protocol": plan().protocol,
            "research_result": False,
            "no_retries": True,
            "sources": metas,
            "pagination_errors": [],
        },
    )
    (folder / "capture-trade-prices.ps1").write_bytes(b"# synthetic fixture; no network\n")
    reseal(folder)
    return folder, witness


def test_offline_run_replay_keeps_all_vendor_rows_and_exports(tmp_path):
    source, witness = dependencies(tmp_path)
    folder, result = runner.run(tmp_path, sources_run=source.name, witness_run=witness.name)
    assert runner.replay(tmp_path, folder) == result
    assert result["counts"]["normalized_vendor_bars"] == 4 and not result["eligible_for_execution"]
    assert len((folder / "bars.csv").read_text().splitlines()) == 5
    assert len((folder / "differences.csv").read_text().splitlines()) == 1
    assert not (tmp_path / "outputs/table-reviews").exists()
    with pytest.raises(ValueError):
        runner.replay(tmp_path, tmp_path)


@pytest.mark.parametrize(
    "change",
    ["result", "csv", "source", "source_resealed", "witness", "provenance", "code", "extra"],
)
def test_resealed_artifact_or_dependency_tampering_cannot_replay(tmp_path, change):
    source, witness = dependencies(tmp_path)
    folder, _ = runner.run(tmp_path, sources_run=source.name, witness_run=witness.name)
    if change == "result":
        data = json.loads((folder / "result.json").read_bytes())
        data["field_disagreements"] = [{"forged": True}]
        write_json(folder / "result.json", data)
    elif change == "csv":
        (folder / "bars.csv").write_bytes(b"forged\n")
    elif change.startswith("source"):
        (source / "AAA_SSI_001.raw").write_bytes(b"changed")
        if change == "source_resealed":
            reseal(source)
    elif change == "witness":
        (witness / "result.json").write_bytes(b"{}")
    elif change == "provenance":
        data = json.loads((folder / "manifest.json").read_bytes())
        data["eligible_for_execution"] = True
        write_json(folder / "manifest.json", data)
    elif change == "code":
        (folder / "trade_prices.py").write_bytes(b"changed")
    else:
        (folder / "extra.txt").write_bytes(b"extra")
    reseal(folder)
    with pytest.raises(ValueError):
        runner.replay(tmp_path, folder)


@pytest.mark.parametrize("mode", ["transport", "malformed"])
def test_failed_transport_and_malformed_payload_are_retained_as_failures(tmp_path, mode):
    source, witness = dependencies(tmp_path)
    meta = json.loads((source / "AAA_SSI_001.json").read_bytes())
    if mode == "transport":
        meta.update(status="failed", error="fixture timeout")
        (source / "AAA_SSI_001.raw").unlink()
    else:
        raw = gzip.compress(b'{"unexpected":"schema"}')
        (source / "AAA_SSI_001.raw").write_bytes(raw)
        meta.update(sha256=file_sha(source / "AAA_SSI_001.raw"), bytes=len(raw))
    write_json(source / "AAA_SSI_001.json", meta)
    manifest = json.loads((source / "manifest.json").read_bytes())
    manifest["sources"][0] = meta
    write_json(source / "manifest.json", manifest)
    reseal(source)
    folder, result = runner.run(tmp_path, sources_run=source.name, witness_run=witness.name)
    assert result["failures"][0]["kind"] == (
        "transport" if mode == "transport" else "decode_or_pagination"
    )
    assert len(result["frames"]) == 1
    assert (
        not result["symbols"][0]["reported_trade_fields_candidate"]
        and runner.replay(tmp_path, folder) == result
    )


def test_cli_build_replay_and_dependency_override_rejection(tmp_path):
    source, witness = dependencies(tmp_path)
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "pit_haf.research.trade_prices",
        "--root",
        str(tmp_path),
    ]
    built = subprocess.run(
        [*cmd, "--build", "--sources-run", source.name, "--witness-run", witness.name],
        capture_output=True,
        check=True,
    )
    saved = json.loads(built.stdout)
    replayed = subprocess.run([*cmd, "--replay", saved["path"]], capture_output=True, check=True)
    assert saved == json.loads(replayed.stdout)
    rejected = subprocess.run(
        [*cmd, "--replay", saved["path"], "--sources-run", "override"], capture_output=True
    )
    assert rejected.returncode == 2 and b"omit overrides" in rejected.stderr


@pytest.mark.parametrize(
    "symbol,vendor,page",
    [
        ("BBB", "SSI", 1),
        ("AAA", "OTHER", 1),
        ("AAA", "SSI", 26),
        ("AAA", "VNDIRECT", 2),
        ("AAA", "SSI", True),
    ],
)
def test_request_shapes_are_bounded_and_vendor_urls_are_not_arbitrary(symbol, vendor, page):
    with pytest.raises(ValueError):
        source_url(plan(), symbol, vendor, page)
