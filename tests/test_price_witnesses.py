"""Hand arithmetic, source locators and fail-closed price-basis witness replay."""

import copy
import hashlib
import json
import subprocess
import sys
from decimal import Context, localcontext
from io import BytesIO

import pytest
from pypdf import PdfWriter
from test_corporate_actions import reseal
from test_event_catalog import catalog_dependencies

from pit_haf.data.price_witnesses import Profile, audit
from pit_haf.llm.ollama import write_json
from pit_haf.research import event_catalog
from pit_haf.research import price_witnesses as runner


def fixture_profile():
    writer = PdfWriter()
    for _ in range(4):
        writer.add_blank_page(width=595, height=842)
    buffer = BytesIO()
    writer.write(buffer)
    page_url = (
        "https://www.ssi.com.vn/quan-he-nha-dau-tu/cong-bo-thong-tin/chi-tiet/synthetic-fixture"
    )
    pdf_url = "https://www.ssi.com.vn/upload/files/IR/synthetic-fixture.pdf"
    payloads = {
        "fixture_page": ('<a href="' + pdf_url + '">fixture</a>').encode(),
        "fixture_pdf": buffer.getvalue(),
    }
    profile = Profile.model_validate(
        {
            "protocol": "price_basis_witness_diagnostic_v0.1",
            "start": "2024-01-01",
            "end": "2024-01-12",
            "curation": "assistant_visual_transcription_not_independent_gold",
            "sources": [
                {"id": key, "url": url, "sha256": hashlib.sha256(payloads[key]).hexdigest()}
                for key, url in [("fixture_page", page_url), ("fixture_pdf", pdf_url)]
            ],
            "witnesses": [
                {
                    "id": "fixture_witness",
                    "symbol": "AAA",
                    "warrant": "CAAA2401",
                    "page_source_id": "fixture_page",
                    "pdf_source_id": "fixture_pdf",
                    "pdf_page": 3,
                    "context_bbox_10000": [1000, 3000, 9500, 9500],
                    "reference_bbox_10000": [1200, 6800, 9300, 9100],
                    "adjustment_date": "2024-01-10",
                    "unadjusted_reference": "116",
                    "adjusted_reference": "100",
                    "reference_unit": "VND",
                    "cash_per_share": "1",
                    "ratio_old": 20,
                    "ratio_new": 3,
                    "source_role": "primary_warrant_issuer_document; not_exchange_notice",
                    "independent_confirmation": False,
                }
            ],
        }
    )
    return profile, payloads


def observations(close="80"):
    return [
        {
            "symbol": "AAA",
            "normalized": {
                "symbol": "AAA",
                "asset_type": "equity",
                "price_unit": "VND",
                "adjustment_status": "unknown",
                "bars": [
                    {"session_date": "2024-01-09", "close": close},
                    {"session_date": "2024-01-10", "close": "999"},
                ],
            },
        }
    ]


def catalog():
    return {
        "kind": "real_event_catalog_source_diagnostic",
        "eligible_for_execution": False,
        "catalogs": [
            {
                "events": [
                    {
                        "provider_id": "fixture_stock",
                        "symbol": "AAA",
                        "classification": "stock_distribution",
                        "observed_ex_date": "2024-01-10",
                        "diagnostic_candidate": True,
                        "stock_ratio_new": 3,
                        "stock_ratio_old": 20,
                    },
                    {
                        "provider_id": "fixture_cash",
                        "symbol": "AAA",
                        "classification": "cash_dividend",
                        "observed_ex_date": "2024-01-10",
                        "diagnostic_candidate": True,
                        "cash_per_share": "1",
                    },
                ]
            }
        ],
        "reference_comparisons": [
            {
                "symbol": "AAA",
                "observed_provider_ex_date": "2024-01-10",
                "prior_record_date_status": "unresolved_disagreement",
            }
        ],
    }


def test_mismatch_uses_preceding_close_not_ex_close_and_never_repairs_prices():
    profile, raw = fixture_profile()
    prices, events = observations(), catalog()
    original_prices, original_events = copy.deepcopy(prices), copy.deepcopy(events)
    result = audit(profile, raw, prices, events)
    row = result["witnesses"][0]
    assert (
        row["snapshot_previous_close"] == "80" and row["previous_observed_session"] == "2024-01-09"
    )
    assert row["snapshot_minus_unadjusted_reference"] == "-36"
    assert (
        row["formula_reference_before_rounding"] == "100"
        and row["reported_minus_formula_reference"] == "0"
    )
    assert (
        result["counts"]["anchor_mismatches"] == 1
        and row["status"] == "selected_unadjusted_anchor_mismatch"
    )
    assert row["reference_record_date_statuses"] == ["unresolved_disagreement"]
    assert result["automatic_price_repairs"] == result["automatic_disagreement_resolutions"] == 0
    assert not result["prices_rescaled"] and not result["eligible_for_execution"]
    assert prices == original_prices and events == original_events
    with localcontext(Context(prec=2)):
        assert audit(profile, raw, prices, events) == result


def test_exact_anchor_agreement_does_not_enable_execution_or_prove_adjustment_recipe():
    profile, raw = fixture_profile()
    result = audit(profile, raw, observations("116"), catalog())
    row = result["witnesses"][0]
    assert (
        row["status"] == "selected_unadjusted_anchor_match"
        and row["observed_snapshot_to_anchor_ratio"] == "1"
    )
    assert row["snapshot_adjustment_status"] == "unknown" and row["available_at"] is None
    assert not result["eligible_for_execution"] and not result["independent_gold"]


@pytest.mark.parametrize("change", ["cash", "stock", "duplicate", "unsupported"])
def test_missing_ambiguous_or_inconsistent_event_catalog_cannot_validate_anchor_pairing(change):
    profile, raw = fixture_profile()
    events = catalog()
    rows = events["catalogs"][0]["events"]
    if change == "cash":
        rows[1]["cash_per_share"] = "2"
    elif change == "stock":
        rows[0]["stock_ratio_new"] = 4
    elif change == "duplicate":
        rows.append(copy.deepcopy(rows[0]))
    else:
        rows.append(
            {
                "provider_id": "extra",
                "symbol": "AAA",
                "observed_ex_date": "2024-01-10",
                "classification": "unsupported_issue",
                "diagnostic_candidate": False,
            }
        )
    result = audit(profile, raw, observations(), events)
    assert result["witnesses"][0]["status"] == "event_catalog_disagreement"
    assert result["counts"]["catalog_disagreements"] == 1 and not result["eligible_for_execution"]


def test_missing_or_unavailable_preceding_session_is_not_fabricated():
    profile, raw = fixture_profile()
    prices = observations()
    prices[0]["normalized"]["bars"] = prices[0]["normalized"]["bars"][1:]
    result = audit(profile, raw, prices, catalog())
    assert result["witnesses"][0]["status"] == "unavailable_preceding_observation"
    assert result["witnesses"][0]["snapshot_previous_close"] is None
    prices[0]["normalized"]["bars"] = []
    assert (
        audit(profile, raw, prices, catalog())["witnesses"][0]["status"]
        == "unavailable_preceding_observation"
    )


@pytest.mark.parametrize("change", ["duplicate", "unit", "index", "missing"])
def test_price_identity_unit_and_duplicate_sessions_fail_closed(change):
    profile, raw = fixture_profile()
    prices = observations()
    asset = prices[0]["normalized"]
    if change == "duplicate":
        asset["bars"].append(asset["bars"][0])
    elif change == "unit":
        asset["price_unit"] = "thousand_VND"
    elif change == "index":
        asset["asset_type"] = "index"
    else:
        prices = []
    with pytest.raises(ValueError):
        audit(profile, raw, prices, catalog())


@pytest.mark.parametrize(
    "change", ["link", "hash", "page", "bbox", "symbol", "role", "future", "unused"]
)
def test_source_pairing_and_curated_locator_constraints_fail_closed(change):
    profile, raw = fixture_profile()
    data = profile.model_dump()
    if change == "link":
        raw["fixture_page"] = b'<a href="/other.pdf">wrong</a>'
        data["sources"][0]["sha256"] = hashlib.sha256(raw["fixture_page"]).hexdigest()
    elif change == "hash":
        raw["fixture_pdf"] = b"changed"
    elif change == "page":
        data["witnesses"][0]["pdf_page"] = 5
    elif change == "bbox":
        data["witnesses"][0]["reference_bbox_10000"] = [0, 0, 10000, 10000]
    elif change == "symbol":
        data["witnesses"][0]["warrant"] = "CBBB2401"
    elif change == "role":
        data["witnesses"][0]["source_role"] = "verified_exchange"
    elif change == "future":
        data["witnesses"][0]["adjustment_date"] = "2025-01-01"
    else:
        data["sources"].append(
            {
                "id": "unused",
                "url": "https://www.ssi.com.vn/upload/files/IR/unused.pdf",
                "sha256": "a" * 64,
            }
        )
    with pytest.raises(ValueError):
        audit(Profile.model_validate(data), raw, observations(), catalog())


def dependencies(root):
    event_source, corporate, _ = catalog_dependencies(root)
    catalog_folder, _ = event_catalog.run(
        root, sources_run=event_source.name, corporate_run=corporate.name
    )
    binding = json.loads((corporate / "manifest.json").read_bytes())["binding"]
    profile, raw = fixture_profile()
    data = profile.model_dump()
    w = data["witnesses"][0]
    w.update(
        adjustment_date="2024-01-01",
        unadjusted_reference="10000",
        adjusted_reference="7825",
        cash_per_share="1000",
    )
    profile = Profile.model_validate(data)
    source = root / "outputs/price-witness-sources/20261109T000000Z-abcdef12"
    source.mkdir(parents=True)
    metadata = []
    for s in profile.sources:
        (source / (s.id + ".raw")).write_bytes(raw[s.id])
        meta = {
            "id": s.id,
            "url": s.url,
            "status": "captured",
            "http_status": 200,
            "authentication_used": False,
            "certificate_verification_disabled": False,
            "automatic_retries": 0,
            "captured_at": "2026-11-09T00:00:00Z",
            "sha256": s.sha256,
            "bytes": len(raw[s.id]),
            "content_type": "application/pdf" if s.url.endswith(".pdf") else "text/html",
        }
        write_json(source / (s.id + ".json"), meta)
        metadata.append(meta)
    write_json(
        source / "source_plan.json",
        {
            "protocol": "price_witness_source_capture_v0.1",
            "sources": [{"id": s.id, "url": s.url} for s in profile.sources],
        },
    )
    write_json(
        source / "manifest.json",
        {
            "protocol": "price_witness_source_capture_v0.1",
            "research_result": False,
            "no_retries": True,
            "sources": metadata,
        },
    )
    (source / "capture-price-witnesses.ps1").write_bytes(b"# synthetic fixture; not executed\n")
    reseal(source)
    return profile, source, binding["market_run"], catalog_folder


def test_offline_snapshot_replays_json_csv_exact_profile_and_dependency_seals(tmp_path):
    profile, source, market, catalog_folder = dependencies(tmp_path)
    raw = b" \n" + profile.model_dump_json().encode()
    folder, result = runner.run(
        tmp_path, raw, sources_run=source.name, market_run=market, catalog_run=catalog_folder.name
    )
    assert (
        runner.replay(tmp_path, folder) == result and (folder / "profile.json").read_bytes() == raw
    )
    assert result["witnesses"][0]["status"] == "unavailable_preceding_observation"
    assert b"fixture_witness" in (folder / "witnesses.csv").read_bytes()
    assert not (tmp_path / "outputs/table-reviews").exists()
    with pytest.raises(ValueError):
        runner.replay(tmp_path, tmp_path)


@pytest.mark.parametrize(
    "change",
    [
        "result",
        "csv",
        "source",
        "source_resealed",
        "catalog",
        "profile",
        "provenance",
        "code",
        "extra",
    ],
)
def test_resealed_tampering_cannot_replay(tmp_path, change):
    profile, source, market, catalog_folder = dependencies(tmp_path)
    folder, _ = runner.run(
        tmp_path,
        profile.model_dump_json().encode(),
        sources_run=source.name,
        market_run=market,
        catalog_run=catalog_folder.name,
    )
    if change == "result":
        data = json.loads((folder / "result.json").read_bytes())
        data["automatic_price_repairs"] = 1
        write_json(folder / "result.json", data)
    elif change == "csv":
        (folder / "witnesses.csv").write_bytes(b"forged\n")
    elif change.startswith("source"):
        (source / "fixture_pdf.raw").write_bytes(b"changed")
        if change == "source_resealed":
            reseal(source)
    elif change == "catalog":
        (catalog_folder / "result.json").write_bytes(b"{}")
    elif change == "profile":
        data = profile.model_dump()
        data["witnesses"][0]["unadjusted_reference"] = "11000"
        write_json(folder / "profile.json", data)
    elif change == "provenance":
        data = json.loads((folder / "manifest.json").read_bytes())
        data["independent_gold"] = True
        write_json(folder / "manifest.json", data)
    elif change == "code":
        (folder / "price_witnesses.py").write_bytes(b"changed")
    else:
        (folder / "extra.txt").write_bytes(b"extra")
    reseal(folder)
    with pytest.raises(ValueError):
        runner.replay(tmp_path, folder)


def test_failed_transport_does_not_write_an_audit(tmp_path):
    profile, source, market, catalog_folder = dependencies(tmp_path)
    meta = json.loads((source / "fixture_pdf.json").read_bytes())
    meta["authentication_used"] = True
    write_json(source / "fixture_pdf.json", meta)
    data = json.loads((source / "manifest.json").read_bytes())
    data["sources"][1] = meta
    write_json(source / "manifest.json", data)
    reseal(source)
    with pytest.raises(ValueError):
        runner.run(
            tmp_path,
            profile.model_dump_json().encode(),
            sources_run=source.name,
            market_run=market,
            catalog_run=catalog_folder.name,
        )
    assert not (tmp_path / "outputs/price-witness-audits").exists()


def test_cli_build_replay_rejects_dependency_overrides(tmp_path):
    profile, source, market, catalog_folder = dependencies(tmp_path)
    profile_path = tmp_path / "profile.json"
    write_json(profile_path, profile.model_dump())
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "pit_haf.research.price_witnesses",
        "--root",
        str(tmp_path),
    ]
    built = subprocess.run(
        [
            *cmd,
            "--build",
            "--profile",
            str(profile_path),
            "--sources-run",
            source.name,
            "--market-run",
            market,
            "--catalog-run",
            catalog_folder.name,
        ],
        capture_output=True,
        check=True,
    )
    saved = json.loads(built.stdout)
    replayed = subprocess.run([*cmd, "--replay", saved["path"]], capture_output=True, check=True)
    assert json.loads(replayed.stdout) == saved
    refused = subprocess.run(
        [*cmd, "--replay", saved["path"], "--market-run", "override"], capture_output=True
    )
    assert refused.returncode == 2 and b"omit overrides" in refused.stderr
