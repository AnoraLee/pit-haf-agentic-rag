"""Bounded third-feed queries, arithmetic diagnostics, unresolved cases and immutable replay."""

import copy
import gzip
import json
import subprocess
import sys
from decimal import Context, Decimal, localcontext

import pytest
from test_corporate_actions import reseal
from test_trade_prices import dependencies as trade_dependencies
from test_trade_prices import frames

from pit_haf.data.hub import file_sha
from pit_haf.data.price_conflicts import (
    CAFEF_FIELDS,
    PAGE_URL,
    Plan,
    Source,
    cafef,
    context,
    dossiers,
    labels,
)
from pit_haf.llm.ollama import write_json
from pit_haf.research import price_conflicts as runner
from pit_haf.research import trade_prices


def spec():
    return Source.model_validate(
        {
            "id": "aaa_prices",
            "role": "prices",
            "symbol": "AAA",
            "start": "2024-01-01",
            "end": "2024-01-12",
            "url": "https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/PriceHistory.ashx?ExchangeType=HOSE&Symbol=AAA&StartDate=01%2F01%2F2024&EndDate=01%2F12%2F2024&PageIndex=1&PageSize=40",
        }
    )


def settings():
    return Plan.model_validate(
        {
            "protocol": "price_conflict_sources_v0.1",
            "sources": [
                {"id": "cafef_history_page", "role": "field_labels", "url": PAGE_URL},
                spec().model_dump(),
            ],
        }
    )


def html():
    return (
        "<p>Giá (nghìn VNĐ) Mở cửa Cao nhất Thấp nhất GD khớp lệnh</p>"
        + "<script>PriceHistory.ashx "
        + " ".join(CAFEF_FIELDS.values())
        + "</script>"
    ).encode()


def row(**updates):
    return {
        "Symbol": "AAA",
        "Ngay": "02/01/2024",
        "GiaMoCua": 0.01,
        "GiaCaoNhat": 0.011,
        "GiaThapNhat": 0.009,
        "GiaDongCua": 0.01,
        "GiaDieuChinh": 0.007,
        "KhoiLuongKhopLenh": 100,
        **updates,
    }


def payload(rows=None):
    rows = [row()] if rows is None else rows
    return {"Success": True, "Data": {"TotalCount": len(rows), "Data": rows}}


def parsed(data):
    return cafef(json.dumps(data).encode(), spec(), "identity")


def diagnostic(field="open", value="11"):
    f = frames()[0]
    a = context(f, 0, {"priceChanged": "0"}, {})
    f["vendor"] = "VNDIRECT"
    b = context(f, 0, {"change": Decimal("0")}, {})
    return {
        "kind": "real_dual_trade_price_diagnostic",
        "eligible_for_execution": False,
        "field_disagreements": [
            {
                "symbol": "AAA",
                "session_date": "2024-01-02",
                "field": field,
                "SSI": value,
                "VNDIRECT": "10",
            }
        ],
    }, [a, b]


def test_cafef_units_raw_adjusted_and_empty_response_are_explicit():
    with localcontext(Context(prec=3)):
        result = parsed(payload())[0]
    assert result["open"] == "10" and result["adjusted_close"] == "7"
    assert result["volume"] == 100 and result["available_at"] is None
    assert parsed(payload([])) == []
    labels(html(), "identity")


@pytest.mark.parametrize(
    "change",
    [
        "total_bool",
        "incomplete",
        "over_budget",
        "duplicate",
        "identity",
        "outside",
        "date",
        "numeric_string",
        "bool",
        "fractional_volume",
        "missing_raw",
        "failed",
    ],
)
def test_ambiguous_cafef_payloads_fail_closed(change):
    data = payload()
    r = data["Data"]["Data"][0]
    if change == "total_bool":
        data["Data"]["TotalCount"] = True
    elif change == "incomplete":
        data["Data"]["TotalCount"] = 2
    elif change == "over_budget":
        data["Data"]["TotalCount"] = 41
    elif change == "duplicate":
        data = payload([row(), row()])
    elif change == "identity":
        r["Symbol"] = "BBB"
    elif change == "outside":
        r["Ngay"] = "13/01/2024"
    elif change == "date":
        r["Ngay"] = "2/1/2024"
    elif change == "numeric_string":
        r["GiaMoCua"] = "0.01"
    elif change == "bool":
        r["GiaMoCua"] = True
    elif change == "fractional_volume":
        r["KhoiLuongKhopLenh"] = 1.5
    elif change == "missing_raw":
        del r["GiaMoCua"]
    else:
        data["Success"] = False
    with pytest.raises((ValueError, KeyError)):
        parsed(data)


@pytest.mark.parametrize(
    "change",
    [
        "host",
        "exchange",
        "oversized_window",
        "missing_date",
        "labels_query",
        "duplicate",
        "overlap",
    ],
)
def test_source_plan_rejects_redirected_unbounded_or_ambiguous_queries(change):
    data = settings().model_dump()
    q = data["sources"][1]
    if change == "host":
        q["url"] = q["url"].replace("cafef.vn", "example.com")
    elif change == "exchange":
        q["url"] = q["url"].replace("ExchangeType=HOSE&", "")
    elif change == "oversized_window":
        q["end"] = "2024-03-01"
    elif change == "missing_date":
        q["start"] = None
    elif change == "labels_query":
        data["sources"][0]["url"] += "?x=1"
    elif change == "duplicate":
        data["sources"].append(copy.deepcopy(q))
    else:
        extra = copy.deepcopy(q)
        extra["id"] = "overlap"
        data["sources"].append(extra)
    with pytest.raises(ValueError):
        Plan.model_validate(data)


def test_own_change_and_lag_diagnostics_never_repair_or_assign_cause():
    f = frames()[0]
    f["bars"][1]["reference"] = "9"
    c = context(f, 1, {"priceChanged": "0"}, {"raw_sha256": "a" * 64})
    assert c["close_minus_reported_change"] == "10"
    assert c["reference_matches_own_close_change"] is False
    assert c["reference_matches_previous_close"] is False
    assert c["previous_observed_session"] == "2024-01-02"
    assert c["reported_reference"] == "9" and not c["causal_explanation_verified"]
    assert context(f, 0, {}, {})["reference_matches_own_close_change"] is None
    assert context(f, 0, {"priceChanged": "NaN"}, {})["arithmetic_status"].startswith("unavailable")


@pytest.mark.parametrize(
    "value,status", [(10, "agrees_VNDIRECT"), (11, "agrees_SSI"), (9, "agrees_neither")]
)
def test_third_feed_agreement_does_not_resolve_or_select_vendor(value, status):
    trade, contexts = diagnostic()
    extra = parsed(payload([row(GiaMoCua=value / 1000)]))
    result = dossiers(trade, contexts, extra, [], labels_validated=True)
    assert result["cases"][0]["support_status"] == status
    assert result["cases"][0]["resolution_status"] == "unresolved"
    assert result["automatic_price_repairs"] == result["automatic_disagreement_resolutions"] == 0
    assert not result["independent_gold"] and not result["eligible_for_execution"]


def test_missing_label_context_bad_ohlc_and_unprovided_fields_cannot_corroborate():
    trade, contexts = diagnostic()
    extra = parsed(payload())
    assert (
        dossiers(trade, contexts, extra, [], labels_validated=False)["cases"][0]["support_status"]
        == "not_available"
    )
    extra[0]["ohlc_order_valid"] = False
    assert (
        dossiers(trade, contexts, extra, [], labels_validated=True)["cases"][0]["support_status"]
        == "not_available"
    )
    trade, contexts = diagnostic("reference")
    assert (
        dossiers(trade, contexts, extra, [], labels_validated=True)["cases"][0]["support_status"]
        == "field_not_provided"
    )
    with pytest.raises(ValueError):
        dossiers(trade, contexts[:1], [], [], labels_validated=True)
    with pytest.raises(ValueError):
        dossiers(trade, contexts + contexts, [], [], labels_validated=True)
    with pytest.raises(ValueError):
        dossiers(trade, contexts, extra + extra, [], labels_validated=True)


def dependencies(root):
    source, witness = trade_dependencies(root)
    meta_path = source / "AAA_SSI_001.json"
    meta = json.loads(meta_path.read_bytes())
    data = json.loads(gzip.decompress((source / "AAA_SSI_001.raw").read_bytes()))
    data["data"][0]["openRaw"] = "11"
    for r in data["data"]:
        r["priceChanged"] = "0"
    raw = gzip.compress(json.dumps(data).encode())
    (source / "AAA_SSI_001.raw").write_bytes(raw)
    meta.update(sha256=file_sha(source / "AAA_SSI_001.raw"), bytes=len(raw))
    write_json(meta_path, meta)
    manifest = json.loads((source / "manifest.json").read_bytes())
    manifest["sources"][0] = meta
    write_json(source / "manifest.json", manifest)
    reseal(source)
    trade, _ = trade_prices.run(root, sources_run=source.name, witness_run=witness.name)
    folder = root / "outputs/price-conflict-sources/20261109T000000Z-abcdef12"
    folder.mkdir(parents=True)
    metas = []
    for q, raw in zip(settings().sources, [html(), json.dumps(payload()).encode()]):
        (folder / (q.id + ".raw")).write_bytes(raw)
        metas.append(
            {
                "id": q.id,
                "url": q.url,
                "status": "captured",
                "http_status": 200,
                "captured_at": "2026-11-09T00:00:00Z",
                "sha256": file_sha(folder / (q.id + ".raw")),
                "bytes": len(raw),
                "content_type": "text/html" if q.role == "field_labels" else "text/plain",
                "content_encoding": "identity",
                "authentication_used": False,
                "certificate_verification_disabled": False,
                "automatic_retries": 0,
            }
        )
    write_json(folder / "source_plan.json", settings().model_dump())
    write_json(
        folder / "manifest.json",
        {
            "protocol": settings().protocol,
            "research_result": False,
            "no_retries": True,
            "sources": metas,
        },
    )
    (folder / "capture-price-conflicts.ps1").write_bytes(b"# synthetic fixture; no network\n")
    reseal(folder)
    return folder, trade


def test_full_dependency_replay_and_case_export_preserve_unresolved_state(tmp_path):
    source, trade = dependencies(tmp_path)
    folder, result = runner.run(tmp_path, sources_run=source.name, trade_run=trade.name)
    assert runner.replay(tmp_path, folder) == result
    assert result["counts"]["conflicts"] == result["counts"]["unresolved"] == 1
    assert result["cases"][0]["support_status"] == "agrees_VNDIRECT"
    assert len((folder / "contexts.csv").read_text().splitlines()) == 3
    assert not (tmp_path / "outputs/table-reviews").exists()


@pytest.mark.parametrize(
    "change", ["result", "csv", "source", "trade", "code", "provenance", "extra"]
)
def test_resealed_tampering_cannot_replay(tmp_path, change):
    source, trade = dependencies(tmp_path)
    folder, _ = runner.run(tmp_path, sources_run=source.name, trade_run=trade.name)
    if change == "result":
        (folder / "result.json").write_bytes(b"{}")
    elif change == "csv":
        (folder / "cases.csv").write_bytes(b"forged\n")
    elif change == "source":
        (source / "aaa_prices.raw").write_bytes(b"{}")
        reseal(source)
    elif change == "trade":
        (trade / "result.json").write_bytes(b"{}")
        reseal(trade)
    elif change == "code":
        (folder / "price_conflicts.py").write_bytes(b"changed")
    elif change == "provenance":
        manifest = json.loads((folder / "manifest.json").read_bytes())
        manifest["independent_gold"] = True
        write_json(folder / "manifest.json", manifest)
    else:
        (folder / "extra.txt").write_bytes(b"extra")
    reseal(folder)
    with pytest.raises((ValueError, KeyError)):
        runner.replay(tmp_path, folder)


@pytest.mark.parametrize("mode", ["transport", "malformed", "labels"])
def test_failed_or_invalid_support_never_silently_confirms_a_case(tmp_path, mode):
    source, trade = dependencies(tmp_path)
    manifest = json.loads((source / "manifest.json").read_bytes())
    target = manifest["sources"][0 if mode == "labels" else 1]
    path = source / (target["id"] + ".raw")
    if mode == "transport":
        target.update(status="failed", error="fixture timeout")
        path.unlink()
    else:
        path.write_bytes(b"{}")
        target.update(sha256=file_sha(path), bytes=path.stat().st_size)
    write_json(source / "manifest.json", manifest)
    reseal(source)
    folder, result = runner.run(tmp_path, sources_run=source.name, trade_run=trade.name)
    assert result["support_failures"]
    assert result["cases"][0]["support_status"] == "not_available"
    assert runner.replay(tmp_path, folder) == result


def test_cli_build_replay_and_saved_dependency_override_rejection(tmp_path):
    source, trade = dependencies(tmp_path)
    command = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "pit_haf.research.price_conflicts",
        "--root",
        str(tmp_path),
    ]
    built = json.loads(
        subprocess.check_output(
            [*command, "--build", "--sources-run", source.name, "--trade-run", trade.name]
        )
    )
    replayed = json.loads(subprocess.check_output([*command, "--replay", built["path"]]))
    assert replayed == built
    rejected = subprocess.run(
        [*command, "--replay", built["path"], "--trade-run", "override"], capture_output=True
    )
    assert rejected.returncode == 2 and b"omit overrides" in rejected.stderr
