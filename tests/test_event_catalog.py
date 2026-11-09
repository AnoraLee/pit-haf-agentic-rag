"""Catalog decoding, pagination, unsupported issues and dependency-bound replay."""

import copy
import gzip
import json
import subprocess
import sys
from decimal import Context, localcontext

import pytest
from test_corporate_actions import dependencies, reseal

from pit_haf.data.event_catalog import Plan, compare, decode, json_payload, source_url
from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import write_json
from pit_haf.research import corporate_runner
from pit_haf.research import event_catalog as runner


def plan():
    return Plan(
        protocol="event_catalog_capture_v0.1", start="2024-01-01", end="2024-01-12", symbols=["AAA"]
    )


def row(**updates):
    return {
        "id": "fixture_stock",
        "ticker": "AAA",
        "organCode": "AAA",
        "eventCode": "ISS",
        "eventTitleEn": "Share Issue - Stock dividend ratio 15.0%",
        "exerciseRatio": 0.15,
        "recordDate": "2024-01-02T00:00:00",
        "exrightDate": "2024-01-01T00:00:00",
        "publicDate": "2023-12-28T00:00:00",
        "displayDate1": "2024-01-01T00:00:00",
        "listingDate": "2024-01-10T00:00:00",
        **updates,
    }


def cash_row(**updates):
    data = row(
        id="fixture_cash",
        eventCode="DIV",
        eventTitleEn="Cash Dividend - Year 2023 - 1,000 VND",
        exerciseRatio=0.1,
        valuePerShare=1000.0,
        payoutDate="2024-01-05T00:00:00",
    )
    data.update(updates)
    data.pop("listingDate", None)
    return data


def payload(rows=None):
    rows = [row(), cash_row()] if rows is None else rows
    count = len(rows)
    return {
        "status": 200,
        "successful": True,
        "code": 0,
        "data": {
            "content": rows,
            "totalElements": count,
            "totalPages": 1 if count else 0,
            "numberOfElements": count,
            "size": 50,
            "number": 0,
            "first": True,
            "last": True,
        },
    }


def parsed(data=None):
    return decode(
        json.dumps(payload() if data is None else data).encode(), plan(), "AAA", encoding="identity"
    )


def test_cash_ratio_does_not_become_stock_bonus_and_15_percent_is_exact():
    catalog = parsed()
    stock, cash = catalog["events"]
    assert (stock["stock_ratio_old"], stock["stock_ratio_new"]) == (20, 3)
    assert cash["cash_per_share"] == "1000" and cash["stock_ratio_new"] is None
    assert stock["observed_ex_date"] == "2024-01-01" and stock["record_date"] == "2024-01-02"
    assert (
        stock["json_pointer"] == "/data/content/0" and stock["provider_public_date"] == "2023-12-28"
    )
    assert stock["available_at"] is stock["broker_credit_at"] is None
    assert not stock["eligible_for_execution"] and not stock["historical_availability_validated"]
    assert catalog["provider_page_complete"] and not catalog["historical_history_complete"]
    with localcontext(Context(prec=2)):
        assert parsed() == catalog


def test_esop_and_private_issue_with_zero_ratio_remain_quarantined_and_preserved():
    data = payload(
        [
            row(
                id="esop",
                eventTitleEn="Share Issue - ESOP",
                exerciseRatio=0,
                listingDate="2034-01-10T00:00:00",
            ),
            row(id="private", eventTitleEn="Share Issue - Private Placements", exerciseRatio=0),
        ]
    )
    events = parsed(data)["events"]
    assert len(events) == 2 and all(r["classification"] == "unsupported_issue" for r in events)
    assert all(not r["diagnostic_candidate"] and r["stock_ratio_new"] is None for r in events)
    assert events[0]["provider_listing_date"] == "2034-01-10"


@pytest.mark.parametrize(
    "updates",
    [
        {"exerciseRatio": 0.2},
        {"exerciseRatio": 0},
        {"recordDate": None},
        {"exrightDate": "2024-01-02T00:00:00"},
        {"listingDate": "2024-01-01T00:00:00"},
        {"listingDate": None},
        {"eventTitleEn": "Share Issue - Bonus Issue ratio wrong"},
    ],
)
def test_incomplete_or_conflicting_stock_claims_cannot_be_diagnostic_candidates(updates):
    event = parsed(payload([row(**updates)]))["events"][0]
    assert event["issues"] and not event["diagnostic_candidate"]


@pytest.mark.parametrize("updates", [{"valuePerShare": 0}, {"payoutDate": None}])
def test_cash_requires_positive_amount_and_payment_date(updates):
    event = parsed(payload([cash_row(**updates)]))["events"][0]
    assert not event["diagnostic_candidate"] and event["issues"]


def test_partial_pagination_does_not_claim_complete_history_or_hide_captured_rows():
    data = payload()
    data["data"].update(totalElements=60, totalPages=2, last=False)
    catalog = parsed(data)
    assert len(catalog["events"]) == 2 and not catalog["provider_page_complete"]
    assert catalog["provider_total_elements"] == 60 and not catalog["historical_history_complete"]
    assert parsed(payload([]))["events"] == []


@pytest.mark.parametrize(
    "change",
    [
        "status",
        "code",
        "count",
        "page",
        "last",
        "total_bool",
        "symbol",
        "duplicate",
        "event_code",
        "outside",
        "aware",
        "bool",
        "string",
    ],
)
def test_bad_identity_json_numbers_dates_or_pagination_fail_closed(change):
    data = payload()
    rows = data["data"]["content"]
    if change == "status":
        data["status"] = True
    elif change == "code":
        data["code"] = False
    elif change == "count":
        data["data"]["numberOfElements"] = 3
    elif change == "page":
        data["data"]["number"] = 1
    elif change == "last":
        data["data"]["last"] = False
    elif change == "total_bool":
        data["data"]["total"] = True
    elif change == "symbol":
        rows[0]["ticker"] = "BBB"
    elif change == "duplicate":
        rows[1]["id"] = rows[0]["id"]
    elif change == "event_code":
        rows[0]["eventCode"] = "OTHER"
    elif change == "outside":
        rows[0]["displayDate1"] = "2023-12-31T00:00:00"
    elif change == "aware":
        rows[0]["publicDate"] = "2023-12-28T00:00:00+07:00"
    elif change == "bool":
        rows[0]["exerciseRatio"] = True
    else:
        rows[0]["exerciseRatio"] = "0.15"
    with pytest.raises(ValueError):
        parsed(data)


def test_gzip_is_bounded_and_exact_and_duplicate_json_fields_are_rejected(monkeypatch):
    raw = json.dumps(payload()).encode()
    compressed = gzip.compress(raw)
    assert decode(compressed, plan(), "AAA", encoding="gzip") == parsed()
    for data, encoding in [
        (compressed[:-2], "gzip"),
        (compressed + compressed, "gzip"),
        (raw, "br"),
        (b'{"x":1,"x":2}', "identity"),
        (b'{"x":NaN}', "identity"),
    ]:
        with pytest.raises(ValueError):
            json_payload(data, encoding)
    monkeypatch.setattr("pit_haf.data.event_catalog.BUDGET", 100)
    with pytest.raises(ValueError):
        json_payload(gzip.compress(b" " * 1000), "gzip")
    with pytest.raises(ValueError):
        json_payload(b" " * 101, "identity")


def catalog_dependencies(root):
    book, source, market = dependencies(root)
    corporate, reference = corporate_runner.run(
        root,
        mode="audit",
        book_bytes=book.model_dump_json().encode(),
        sources_run=source.name,
        market_run=market.name,
    )
    folder = root / "outputs/event-catalog-sources/20261109T000000Z-abcdef12"
    folder.mkdir(parents=True)
    raw = gzip.compress(json.dumps(payload()).encode())
    (folder / "AAA.raw").write_bytes(raw)
    meta = {
        "symbol": "AAA",
        "url": source_url(plan(), "AAA"),
        "status": "captured",
        "http_status": 200,
        "captured_at": "2026-11-09T00:00:00Z",
        "certificate_verification_disabled": False,
        "authentication_used": False,
        "automatic_retries": 0,
        "sha256": file_sha(folder / "AAA.raw"),
        "bytes": len(raw),
        "content_type": "application/json",
        "content_encoding": "gzip",
    }
    write_json(folder / "AAA.json", meta)
    write_json(folder / "source_plan.json", plan().model_dump())
    (folder / "capture-event-catalog.ps1").write_bytes(b"# fixture only; no network\n")
    write_json(
        folder / "manifest.json",
        {
            "protocol": plan().protocol,
            "research_result": False,
            "no_retries": True,
            "sources": [meta],
        },
    )
    reseal(folder)
    return folder, corporate, reference


def test_reconciliation_preserves_input_conflict_and_never_promotes_provider_dates(tmp_path):
    _, _, reference = catalog_dependencies(tmp_path)
    before = copy.deepcopy(reference)
    reference["events"][0]["record_date_status"] = "unresolved_disagreement"
    result = compare([parsed()], reference)
    assert all(r["agreement_on_compared_fields"] for r in result["reference_comparisons"])
    assert all(
        r["prior_record_date_status"] == "unresolved_disagreement"
        for r in result["reference_comparisons"]
    )
    assert (
        result["automatic_disagreement_resolutions"] == 0
        and result["eligible_for_execution"] is False
    )
    assert result["provider_upstream_independence_established"] is False
    assert before["events"][0]["ex_date"] is reference["events"][0]["ex_date"] is None
    reference["events"][0]["ratio_new"] = 4
    result = compare([parsed()], reference)
    assert not result["reference_comparisons"][0]["agreement_on_compared_fields"]
    assert compare([], reference)["reference_comparisons"][0]["candidate_count"] == 0
    with pytest.raises(ValueError):
        compare([], {"kind": "synthetic"})


def test_offline_run_and_replay_emit_all_rows_and_csvs_with_bound_dependencies(tmp_path):
    source, corporate, _ = catalog_dependencies(tmp_path)
    folder, result = runner.run(tmp_path, sources_run=source.name, corporate_run=corporate.name)
    assert runner.replay(tmp_path, folder) == result
    assert (
        result["counts"]["provider_records"] == 2 and result["counts"]["diagnostic_candidates"] == 2
    )
    assert (folder / "events.csv").read_bytes().count(b"fixture_") == 2
    assert (folder / "comparisons.csv").read_bytes().count(b"fixture_distribution") == 2
    assert not (tmp_path / "outputs/table-reviews").exists()
    with pytest.raises(ValueError):
        runner.replay(tmp_path, tmp_path)


@pytest.mark.parametrize(
    "change",
    ["result", "csv", "provenance", "code", "source", "source_resealed", "reference", "extra"],
)
def test_resealed_tampering_of_payloads_provenance_and_dependencies_cannot_replay(tmp_path, change):
    source, corporate, _ = catalog_dependencies(tmp_path)
    folder, _ = runner.run(tmp_path, sources_run=source.name, corporate_run=corporate.name)
    if change == "result":
        data = json.loads((folder / "result.json").read_bytes())
        data["counts"]["provider_records"] = 0
        write_json(folder / "result.json", data)
    elif change == "csv":
        (folder / "events.csv").write_bytes(b"forged\n")
    elif change == "provenance":
        data = json.loads((folder / "manifest.json").read_bytes())
        data["eligible_for_execution"] = True
        write_json(folder / "manifest.json", data)
    elif change == "code":
        (folder / "event_catalog.py").write_bytes(b"changed")
    elif change.startswith("source"):
        (source / "AAA.raw").write_bytes(b"changed")
        if change == "source_resealed":
            reseal(source)
    elif change == "reference":
        (corporate / "result.json").write_bytes(b"{}")
    else:
        (folder / "extra.txt").write_bytes(b"extra")
    reseal(folder)
    with pytest.raises(ValueError):
        runner.replay(tmp_path, folder)


def test_failed_transport_cannot_generate_a_catalog(tmp_path):
    source, corporate, _ = catalog_dependencies(tmp_path)
    meta = json.loads((source / "AAA.json").read_bytes())
    meta["authentication_used"] = True
    write_json(source / "AAA.json", meta)
    saved = json.loads((source / "manifest.json").read_bytes())
    saved["sources"] = [meta]
    write_json(source / "manifest.json", saved)
    reseal(source)
    with pytest.raises(ValueError):
        runner.run(tmp_path, sources_run=source.name, corporate_run=corporate.name)
    assert not (tmp_path / "outputs/event-catalogs").exists()


def test_cli_build_replay_and_override_rejection(tmp_path):
    source, corporate, _ = catalog_dependencies(tmp_path)
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "pit_haf.research.event_catalog",
        "--root",
        str(tmp_path),
    ]
    built = subprocess.run(
        [*cmd, "--build", "--sources-run", source.name, "--corporate-run", corporate.name],
        capture_output=True,
        check=True,
    )
    saved = json.loads(built.stdout)
    replayed = subprocess.run([*cmd, "--replay", saved["path"]], capture_output=True, check=True)
    assert saved == json.loads(replayed.stdout)
    refused = subprocess.run(
        [*cmd, "--replay", saved["path"], "--sources-run", "override"], capture_output=True
    )
    assert refused.returncode == 2 and b"omit overrides" in refused.stderr


@pytest.mark.parametrize(
    "updates",
    [
        {"symbols": ["AAA", "AAA"]},
        {"symbols": ["aaA"]},
        {"end": "2020-01-01"},
        {"end": "2030-01-01"},
    ],
)
def test_invalid_capture_plan_is_rejected(updates):
    with pytest.raises(ValueError):
        Plan.model_validate(plan().model_dump() | updates)
