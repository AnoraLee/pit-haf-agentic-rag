"""Source locators, exact fee/tax components, scope failures and immutable offline replay."""

import copy
import hashlib
import json
import subprocess
import sys
from decimal import Context, localcontext

import pytest
from test_corporate_actions import reseal
from test_price_panel import dependencies as panel_dependencies
from test_price_panel import panel, policy

from pit_haf.backtest.execution_costs import (
    URLS,
    Probe,
    Profile,
    evaluate,
    percent_bps,
    quote,
    source_text,
    validate_evidence,
)
from pit_haf.data.price_panel import PanelBar
from pit_haf.llm.ollama import write_json
from pit_haf.research import execution_costs as runner
from pit_haf.research import price_panel


def fixture():
    tokens = {
        "fee_date": "từ ngày 10/1/2024",
        "fee_scope": "khách hàng mở mới tài khoản và đầu tư chủ động.",
        "fee_rate": "0,15%",
        "tax_rate": "Cá nhân chuyển nhượng chứng khoán nộp thuế theo thuế suất 0,1% trên giá chuyển nhượng chứng khoán từng lần.",
        "dividend_warning": "Sau khi nhận cổ tức bằng cổ phiếu",
    }
    raw = {
        key: (
            "<p>SYNTHETIC TEST FIXTURE "
            + " ".join(tokens[r] for r in tokens if r.startswith("fee_") == key.startswith("ssi"))
            + "</p>"
        ).encode()
        for key in URLS
    }
    bodies = {k: source_text(v, "identity") for k, v in raw.items()}
    proofs = []
    for role, token in tokens.items():
        source = "ssi_fee_20210906" if role.startswith("fee_") else "gov_transfer_tax_20230405"
        proofs.append(
            {
                "role": role,
                "source_id": source,
                "start": bodies[source].index(token),
                "token": token,
            }
        )
    profile = Profile.model_validate(
        {
            "protocol": "execution_cost_components_v0.1",
            "currency": "VND",
            "account_scope": "hypothetical_new_SSI_self_directed_launch_cohort",
            "investor_scope": "individual_ordinary_equity_transfer",
            "fee_claimed_from": "2024-01-10",
            "diagnostic_day": "2024-01-10",
            "fee_continuity_verified": False,
            "application": "symmetric_flat_per_fill_diagnostic_assumption",
            "rounding": "unrounded_decimal_not_verified_broker_billing",
            "source_curation": "assistant_text_locators_not_independent_gold",
            "commission_bps": 15,
            "sale_transfer_tax_bps": 10,
            "sources": [
                {
                    "id": k,
                    "url": URLS[k],
                    "raw_sha256": hashlib.sha256(v).hexdigest(),
                    "body_sha256": hashlib.sha256(bodies[k].encode()).hexdigest(),
                }
                for k, v in raw.items()
            ],
            "proofs": proofs,
            "probes": [
                {
                    "id": side + "_probe",
                    "symbol": "AAA",
                    "session": "2024-01-10",
                    "side": side,
                    "filled_quantity": 100,
                    "share_origin": "ordinary_purchase",
                    "dividend_obligation": "none_assumed",
                }
                for side in ["buy", "sell"]
            ],
        }
    )
    return profile, {k: (v, "identity") for k, v in raw.items()}


def bar(price="15000"):
    data = panel().bars[-1].model_dump()
    data.update(open=price, high=price, low=price, close=price)
    return PanelBar.model_validate(data)


def test_hand_calculated_buy_and_sell_split_commission_tax_and_cash_signs():
    profile, payloads = fixture()
    validate_evidence(profile, payloads)
    with localcontext(Context(prec=3)):
        buy = quote(profile, profile.probes[0], bar())
        sell = quote(profile, profile.probes[1], bar())
    assert buy["notional"] == sell["notional"] == "1500000"
    assert buy["broker_commission"] == sell["broker_commission"] == "2250"
    assert buy["sale_transfer_tax"] == "0" and sell["sale_transfer_tax"] == "1500"
    assert buy["cash_effect_before_unmodeled_costs"] == "-1502250"
    assert sell["cash_effect_before_unmodeled_costs"] == "1496250"
    assert sell["known_components_total"] == "3750" and sell["all_in_cost"] is None
    assert not buy["eligible_for_execution"] and not sell["historical_availability_validated"]


def test_partial_and_zero_fills_charge_only_supplied_filled_notional_without_rounding():
    profile, _ = fixture()
    data = profile.probes[0].model_dump()
    data["filled_quantity"] = 17
    result = quote(profile, Probe.model_validate(data), bar("10"))
    assert result["notional"] == "170" and result["broker_commission"] == "0.255"
    data["filled_quantity"] = 0
    result = quote(profile, Probe.model_validate(data), bar())
    assert result["known_components_total"] == "0" and result["all_in_cost"] is None


@pytest.mark.parametrize(
    "mode,reason",
    [
        ("before", "before_selected_fee_launch"),
        ("after", "fee_continuity_outside_selected_day_unverified"),
        ("dividend", "dividend_income_tax_and_inventory_basis_not_modeled"),
        ("quarantine", "quarantined_price_bar"),
        ("ordinary_with_dividend", "dividend_income_tax_and_inventory_basis_not_modeled"),
        ("ordinary_unknown_dividend", "dividend_income_tax_and_inventory_basis_not_modeled"),
    ],
)
def test_unknown_scope_produces_no_charge_quote_instead_of_silently_assuming_zero(mode, reason):
    profile, _ = fixture()
    p = profile.probes[1].model_dump()
    b = bar().model_dump()
    if mode in {"before", "after"}:
        p["session"] = b["session"] = "2024-01-09" if mode == "before" else "2024-01-11"
    elif mode == "dividend":
        p["share_origin"] = "stock_dividend"
        p["dividend_obligation"] = "present"
    elif mode == "ordinary_with_dividend":
        p["dividend_obligation"] = "present"
    elif mode == "ordinary_unknown_dividend":
        p["dividend_obligation"] = "unknown"
    else:
        b["quarantine_case_ids"] = ["AAA_2024-01-10_open"]
    result = quote(profile, Probe.model_validate(p), PanelBar.model_validate(b))
    assert reason in result["component_blockers"] and not result["components_computed"]
    assert (
        result["broker_commission"]
        is result["sale_transfer_tax"]
        is result["known_components_total"]
        is None
    )


@pytest.mark.parametrize(
    "change", ["rate", "day", "account", "rounding", "continuity", "role", "duplicate"]
)
def test_profile_cannot_expand_dates_account_scope_or_rates_beyond_its_evidence(change):
    profile, _ = fixture()
    data = profile.model_dump()
    if change == "rate":
        data["commission_bps"] = 25
    elif change == "day":
        data["diagnostic_day"] = "2024-01-11"
    elif change == "account":
        data["account_scope"] = "all_accounts"
    elif change == "rounding":
        data["rounding"] = "floor_VND"
    elif change == "continuity":
        data["fee_continuity_verified"] = True
    elif change == "role":
        data["proofs"][0]["source_id"] = "gov_transfer_tax_20230405"
    else:
        data["proofs"][0] = copy.deepcopy(data["proofs"][1])
    with pytest.raises(ValueError):
        Profile.model_validate(data)


@pytest.mark.parametrize(
    "key,value",
    [
        ("filled_quantity", -1),
        ("filled_quantity", 1.5),
        ("filled_quantity", True),
        ("side", "short"),
        ("session", "2024-1-10"),
        ("share_origin", "stock_dividend"),
        ("dividend_obligation", "cleared"),
    ],
)
def test_invalid_fills_fail_closed(key, value):
    profile, _ = fixture()
    data = profile.probes[0].model_dump()
    data[key] = value
    with pytest.raises(ValueError):
        Probe.model_validate(data)


@pytest.mark.parametrize("token", ["-0,15%", "+0,15%", "0,1% or 0,2%", "NaN%", "0.15%", "0,001%"])
def test_percentage_parser_rejects_ambiguous_signed_or_fractional_bps(token):
    with pytest.raises(ValueError):
        percent_bps(token)


@pytest.mark.parametrize("change", ["raw", "body", "locator", "missing"])
def test_source_raw_hash_normalized_text_and_offsets_are_bound(change):
    profile, payloads = fixture()
    data = profile.model_dump()
    if change == "raw":
        raw, encoding = payloads["ssi_fee_20210906"]
        payloads["ssi_fee_20210906"] = (raw + b" ", encoding)
    elif change == "body":
        data["sources"][0]["body_sha256"] = "a" * 64
    elif change == "locator":
        data["proofs"][0]["start"] += 1
    else:
        payloads.pop("ssi_fee_20210906")
    with pytest.raises(ValueError):
        validate_evidence(Profile.model_validate(data), payloads)


def test_probes_cannot_invent_a_bar_or_combine_different_dates():
    profile, _ = fixture()
    data = bar().model_dump()
    data["session"] = "2024-01-11"
    with pytest.raises(ValueError):
        quote(profile, profile.probes[0], PanelBar.model_validate(data))
    data = profile.model_dump()
    data["probes"][0]["session"] = "2024-01-11"
    with pytest.raises(ValueError):
        evaluate(Profile.model_validate(data), panel())


def dependencies(root):
    conflict = panel_dependencies(root)
    folder, _ = price_panel.run(
        root, policy().model_dump_json().encode(), conflict_run=conflict.name
    )
    profile, payloads = fixture()
    source = root / "outputs/execution-cost-sources/20261110T000000Z-abcdef12"
    source.mkdir(parents=True)
    meta = []
    for s in profile.sources:
        raw, encoding = payloads[s.id]
        (source / (s.id + ".raw")).write_bytes(raw)
        meta.append(
            {
                "id": s.id,
                "url": s.url,
                "status": "captured",
                "http_status": 200,
                "bytes": len(raw),
                "sha256": s.raw_sha256,
                "content_type": "text/html; charset=utf-8",
                "content_encoding": encoding,
                "captured_at": "2026-11-10T00:00:00Z",
                "authentication_used": False,
                "certificate_verification_disabled": False,
                "automatic_retries": 0,
            }
        )
    plan = {
        "protocol": "execution_cost_source_capture_v0.1",
        "sources": [{"id": s.id, "url": s.url} for s in profile.sources],
    }
    write_json(source / "source_plan.json", plan)
    write_json(
        source / "manifest.json",
        {
            "protocol": plan["protocol"],
            "sources": meta,
            "research_result": False,
            "no_retries": True,
        },
    )
    (source / "capture-execution-costs.ps1").write_bytes(b"# synthetic test fixture; no network\n")
    reseal(source)
    return profile, source, folder


def test_offline_cost_run_and_csv_replay_bind_panel_sources_and_component_values(tmp_path):
    profile, source, panel_run = dependencies(tmp_path)
    folder, result = runner.run(
        tmp_path,
        profile.model_dump_json().encode(),
        sources_run=source.name,
        panel_run=panel_run.name,
    )
    assert runner.replay(tmp_path, folder) == result
    assert (
        result["counts"]["known_components_computed"] == 2
        and result["counts"]["execution_ready_probes"] == 0
    )
    assert len((folder / "quotes.csv").read_text().splitlines()) == 3
    assert not (tmp_path / "outputs/table-reviews").exists()


@pytest.mark.parametrize(
    "change", ["result", "csv", "profile", "source", "panel", "code", "provenance", "extra"]
)
def test_resealed_artifact_or_dependency_tampering_cannot_replay(tmp_path, change):
    profile, source, panel_run = dependencies(tmp_path)
    folder, _ = runner.run(
        tmp_path,
        profile.model_dump_json().encode(),
        sources_run=source.name,
        panel_run=panel_run.name,
    )
    if change == "result":
        (folder / "result.json").write_bytes(b"{}")
    elif change == "csv":
        (folder / "quotes.csv").write_bytes(b"forged\n")
    elif change == "profile":
        data = profile.model_dump()
        data["commission_bps"] = 0
        write_json(folder / "profile.json", data)
    elif change == "source":
        (source / "ssi_fee_20210906.raw").write_bytes(b"changed")
        reseal(source)
    elif change == "panel":
        (panel_run / "result.json").write_bytes(b"{}")
        reseal(panel_run)
    elif change == "code":
        (folder / "execution_costs.py").write_bytes(b"changed")
    elif change == "provenance":
        data = json.loads((folder / "manifest.json").read_bytes())
        data["eligible_for_execution"] = True
        write_json(folder / "manifest.json", data)
    else:
        (folder / "extra.txt").write_bytes(b"extra")
    reseal(folder)
    with pytest.raises((ValueError, KeyError)):
        runner.replay(tmp_path, folder)


def test_cli_build_replay_and_override_rejection(tmp_path):
    profile, source, panel_run = dependencies(tmp_path)
    profile_path = tmp_path / "profile.json"
    write_json(profile_path, profile.model_dump())
    command = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "pit_haf.research.execution_costs",
        "--root",
        str(tmp_path),
    ]
    saved = json.loads(
        subprocess.check_output(
            [
                *command,
                "--build",
                "--profile",
                str(profile_path),
                "--sources-run",
                source.name,
                "--panel-run",
                panel_run.name,
            ]
        )
    )
    assert json.loads(subprocess.check_output([*command, "--replay", saved["path"]])) == saved
    rejected = subprocess.run(
        [*command, "--replay", saved["path"], "--profile", str(profile_path)], capture_output=True
    )
    assert rejected.returncode == 2 and b"omit overrides" in rejected.stderr
