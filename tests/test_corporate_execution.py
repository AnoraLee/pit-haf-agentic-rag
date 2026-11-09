"""Hand accounting for integrated synthetic ex-open, delivery, lots and replay."""

import json
import subprocess
import sys
from decimal import ROUND_UP, Context, Decimal, localcontext
from pathlib import Path

import pytest

from pit_haf.backtest.corporate_engine import simulate
from pit_haf.backtest.corporate_execution_contracts import (
    CorporateConfig,
    CorporateScenario,
    schedule,
)
from pit_haf.backtest.corporate_execution_runner import demo, replay, run
from pit_haf.backtest.timed_contracts import TimedConfig, TimedScenario
from pit_haf.backtest.timed_engine import simulate as prior_simulate
from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import write_json

DATES = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08", "2024-01-09"]


def config(**updates):
    return CorporateConfig.model_validate(
        {
            "protocol": "synthetic_corporate_execution_v0.1",
            "initial_cash": "2320",
            "lot_size": 1,
            "buy_fee_bps": 0,
            "sell_fee_bps": 0,
            "slippage_bps": 0,
            "participation_bps": 10000,
            "share_lag_days": 2,
            "sale_cash_lag_days": 2,
            **updates,
        }
    )


def altered(edit):
    data = demo().model_dump()
    edit(data)
    return CorporateScenario.model_validate(data)


def targets(data, items):
    data["market"]["targets"] = [
        {"session": DATES[i], "weights": {"SYN_A": weight}} for i, weight in items
    ]


def assert_nav_identity(result):
    with localcontext(Context(prec=50)):
        for row in result["equity_curve"]:
            assert Decimal(row["equity"]) == (
                Decimal(row["available_cash"])
                + Decimal(row["unsettled_sale_cash"])
                + Decimal(row["corporate_pending_value"])
                + sum(Decimal(p["market_value"]) for p in row["positions"])
            )
    assert all(Decimal(r["cash_after"]) >= 0 for r in result["cash_ledger"])


def test_integrated_demo_derives_inventory_before_ex_open_and_conserves_value():
    result = simulate(demo(), config())
    assert {r["equity"] for r in result["equity_curve"]} == {"2320"}
    assert [(o["side"], o["status"], o["filled_quantity"]) for o in result["orders"]] == [
        ("buy", "filled", 20),
        ("sell", "unfilled", 0),
        ("sell", "filled", 23),
    ]
    snapshot = result["corporate_entitlement_snapshots"][0]
    assert (
        snapshot["eligible_quantity"],
        snapshot["settled_quantity"],
        snapshot["unsettled_quantity"],
    ) == (20, 0, 20)
    ex = result["equity_curve"][2]
    assert ex["available_cash"] == "0" and ex["corporate_pending_value"] == "320"
    assert result["corporate_receipts_applied"] == len(result["corporate_ledger"]["receipts"]) == 2
    assert result["ending_lots"] == [] and result["ending_available_cash"] == "20"
    assert result["ending_receivables"][0]["amount"] == "2300"
    assert result["metrics"]["net_return"] == "0" and result["research_result"] is False
    assert_nav_identity(result)


def test_ex_open_buyer_and_unfilled_cum_ex_order_do_not_receive_rights():
    bought_ex = simulate(altered(lambda d: targets(d, [(1, "1")])), config())
    assert bought_ex["corporate_entitlement_snapshots"][0]["eligible_quantity"] == 0
    assert bought_ex["trades"][0]["session"] == DATES[2]
    assert bought_ex["corporate_ledger"]["receipts"] == []

    def no_fill(d):
        d["market"]["bars"][1]["volume"] = 0

    unfilled = simulate(altered(no_fill), config())
    assert unfilled["corporate_entitlement_snapshots"][0]["eligible_quantity"] == 0
    assert unfilled["corporate_ledger"]["pending"] == []
    assert unfilled["metrics"]["ending_equity"] == "2320"


def test_ex_open_seller_retains_rights_after_original_stock_is_sold():
    data = altered(lambda d: targets(d, [(0, "1"), (1, "0")]))
    result = simulate(data, config(share_lag_days=0, sale_cash_lag_days=0))
    assert [(t["side"], t["quantity"]) for t in result["trades"]] == [("buy", 20), ("sell", 20)]
    assert result["equity_curve"][2]["positions"][0]["quantity"] == 0
    assert result["equity_curve"][2]["corporate_pending_value"] == "320"
    assert result["ending_lots"][0]["quantity"] == 3
    assert result["ending_available_cash"] == "2020"
    assert result["metrics"]["ending_equity"] == "2320"
    assert_nav_identity(result)


def test_corporate_tax_is_a_single_expense_not_trading_fee():
    data = altered(lambda d: d["actions"][0].update(cash_tax_bps=500))
    result = simulate(data, config())
    assert result["metrics"]["ending_equity"] == "2319"
    assert result["metrics"]["corporate_cash_tax_recognized"] == "1"
    assert result["metrics"]["fees_paid"] == "0"
    assert (
        next(r for r in result["cash_ledger"] if r["event"] == "corporate_cash_credit")["amount"]
        == "19"
    )
    assert_nav_identity(result)


@pytest.mark.parametrize(
    "available,first_buy_index", [("09:00:00", 3), ("09:00:00.000001", 4), ("13:00:00", 4)]
)
def test_corporate_cash_funds_a_different_symbol_only_when_available_at_open(
    available, first_buy_index
):
    def edit(d):
        d["actions"][0]["cash_available_at"] = DATES[3] + "T" + available + "+07:00"
        d["market"]["symbols"] = ["SYN_A", "SYN_B"]
        d["market"]["bars"] += [
            {
                "session": day,
                "symbol": "SYN_B",
                "open": "10",
                "close": "10",
                "high": "11",
                "low": "9",
                "volume": 100000,
            }
            for day in DATES
        ]
        d["market"]["targets"] = [
            {"session": DATES[i], "weights": {"SYN_A": a, "SYN_B": b}}
            for i, a, b in [(0, "1", "0"), (2, "0", "1"), (3, "0", "1")]
        ]

    result = simulate(altered(edit), config(share_lag_days=0))
    buys = [t for t in result["trades"] if t["symbol"] == "SYN_B"]
    assert buys[0]["session"] == DATES[first_buy_index] and buys[0]["quantity"] == 2
    assert_nav_identity(result)


@pytest.mark.parametrize("post_close", [False, True])
def test_sizing_counts_pending_or_just_delivered_bonus_without_double_buying(post_close):
    def edit(d):
        targets(d, [(0, "0.5"), (2, "1")])
        if post_close:
            d["actions"][0]["shares_available_at"] = DATES[2] + "T15:30:00+07:00"

    result = simulate(altered(edit), config(initial_cash="4640"))
    buy = result["orders"][1]
    assert buy["requested_quantity"] == 23 and buy["sizing_exposure_quantity"] == 23
    assert buy["sizing_inventory_quantity"] == (23 if post_close else 20)
    assert buy["sizing_pending_corporate_quantity"] == (0 if post_close else 3)
    ex = result["equity_curve"][2]
    assert ex["positions"][0]["quantity"] == 20 and ex["corporate_pending_stock_value"] == "300"
    assert_nav_identity(result)


def test_odd_lot_bonus_stays_marked_and_only_whole_lots_are_requested_or_filled():
    result = simulate(demo(), config(lot_size=10, sale_cash_lag_days=0))
    assert all(o["requested_quantity"] % 10 == 0 for o in result["orders"])
    assert all(t["quantity"] % 10 == 0 for t in result["trades"])
    assert result["ending_lots"][0]["quantity"] == 3
    assert result["ending_lots"][0]["buy_order_id"] is None
    assert result["metrics"]["ending_equity"] == "2320"
    assert_nav_identity(result)


def test_settled_odd_bonus_cannot_fill_a_board_lot_order_while_original_buy_is_unsettled():
    def edit(d):
        d["settlement_days"] += [
            {"date": day, "shares_at": day + "T13:00:00+07:00", "cash_at": day + "T13:00:00+07:00"}
            for day in ["2024-01-12", "2024-01-15", "2024-01-16"]
        ]

    result = simulate(altered(edit), config(lot_size=10, share_lag_days=5))
    assert result["equity_curve"][4]["positions"][0]["settled_quantity"] == 3
    assert all(t["side"] == "buy" for t in result["trades"])
    assert result["orders"][-1]["filled_quantity"] == 0
    assert result["orders"][-1]["reasons"] == ["settled_shares"]


def test_corporate_and_sale_cash_releases_are_applied_in_actual_time_order():
    def edit(d):
        targets(d, [(0, "1"), (1, "0")])
        d["actions"][0]["cash_available_at"] = DATES[3] + "T10:00:00+07:00"

    result = simulate(altered(edit), config(share_lag_days=0, sale_cash_lag_days=1))
    releases = [r for r in result["cash_ledger"] if r["session"] == DATES[3]]
    assert [(r["event"], r["cash_after"]) for r in releases] == [
        ("corporate_cash_credit", "20"),
        ("sale_cash_released", "2020"),
    ]
    assert releases[0]["at"] < releases[1]["at"]


def test_pending_rights_after_final_session_are_marked_without_forced_delivery():
    def edit(d):
        targets(d, [(0, "1")])
        d["actions"][0]["cash_available_at"] = "2024-01-20T13:00:00+07:00"
        d["actions"][0]["shares_available_at"] = "2024-01-22T09:00:00+07:00"

    result = simulate(altered(edit), config())
    assert result["equity_curve"][-1]["corporate_pending_value"] == "320"
    assert (
        len(result["corporate_ledger"]["pending"]) == 2
        and result["corporate_receipts_applied"] == 0
    )
    assert result["metrics"]["ending_equity"] == "2320"


def test_no_action_behavior_matches_timed_v0_1_accounting():
    new = altered(lambda d: d.update(actions=[]))
    data = new.model_dump()
    market = data["market"] | {"adjustment_status": "synthetic_no_corporate_actions"}
    old = TimedScenario.model_validate(
        {
            "market": market,
            "settlement_basis": data["settlement_basis"],
            "settlement_days": data["settlement_days"],
        }
    )
    old_config = TimedConfig.model_validate(
        config().model_dump() | {"protocol": "synthetic_timed_execution_v0.1"}
    )
    actual, prior = simulate(new, config()), prior_simulate(old, old_config)
    assert actual["trades"] == prior["trades"]
    assert all(actual["metrics"][k] == v for k, v in prior["metrics"].items())
    assert [r["equity"] for r in actual["equity_curve"]] == [
        r["equity"] for r in prior["equity_curve"]
    ]


def test_q0_q1_and_future_action_changes_do_not_use_future_distribution_values():
    original = schedule(demo(), "Q1", 1)
    result = simulate(original, config())
    assert len(result["orders"]) == 1 and result["ending_lots"][-1]["quantity"] == 3
    changed = original.model_dump()
    changed["actions"][0].update(
        economic_at=DATES[-1] + "T09:00:00+07:00",
        cash_available_at="2024-01-20T13:00:00+07:00",
        shares_available_at="2024-01-22T09:00:00+07:00",
    )
    early = CorporateScenario.model_validate(changed)
    changed["actions"][0]["cash_per_share"] = "50"
    later = CorporateScenario.model_validate(changed)
    a, b = simulate(early, config()), simulate(later, config())
    assert a["equity_curve"][:-1] == b["equity_curve"][:-1]
    assert schedule(early, "Q0").market.targets == schedule(later, "Q0").market.targets
    with localcontext(Context(prec=4, rounding=ROUND_UP)):
        assert simulate(original, config()) == result


@pytest.mark.parametrize(
    "change",
    [
        "basis",
        "real_status",
        "unknown_symbol",
        "not_open",
        "duplicate_id",
        "duplicate_key",
        "unsorted",
        "overlap",
        "missing_tail",
        "extra_field",
    ],
)
def test_ambiguous_or_unsupported_corporate_scenarios_fail_before_outputs(tmp_path, change):
    data = demo().model_dump()
    if change == "basis":
        data["price_basis"] = "vendor_back_adjusted"
    elif change == "real_status":
        data["market"]["adjustment_status"] = "verified_unadjusted"
    elif change == "unknown_symbol":
        data["actions"][0]["symbol"] = "SYN_B"
    elif change == "not_open":
        data["actions"][0]["economic_at"] = DATES[2] + "T09:00:00.000001+07:00"
    elif change == "duplicate_id":
        data["actions"].append(data["actions"][0] | {"economic_at": DATES[4] + "T09:00:00+07:00"})
    elif change == "duplicate_key":
        data["actions"].append(data["actions"][0] | {"event_id": "another"})
    elif change in {"overlap", "unsorted"}:
        second = data["actions"][0] | {
            "event_id": "second",
            "economic_at": DATES[3] + "T09:00:00+07:00",
        }
        data["actions"].append(second)
        if change == "unsorted":
            data["actions"].reverse()
    elif change == "missing_tail":
        data["settlement_days"] = data["settlement_days"][:-2]
    else:
        data["actions"][0]["source_record_date"] = "2024-01-04"
    with pytest.raises(ValueError):
        run(tmp_path, json.dumps(data).encode(), config().model_dump_json().encode())
    assert not (tmp_path / "outputs").exists()


@pytest.mark.parametrize("baseline,interval", [("Q2", None), ("Q1", None), ("Q1", True), ("Q0", 2)])
def test_unknown_or_ambiguous_baseline_is_rejected(baseline, interval):
    with pytest.raises(ValueError):
        schedule(demo(), baseline, interval)


def test_mutated_nested_actions_are_revalidated():
    data = demo()
    data.actions.append(data.actions[0])
    with pytest.raises(ValueError):
        simulate(data, config())


def reseal(folder):
    write_json(
        folder / "integrity.json",
        {"files": {p.name: file_sha(p) for p in folder.iterdir() if p.name != "integrity.json"}},
    )


def test_snapshot_replays_json_and_all_corporate_csvs_with_original_bytes(tmp_path):
    raw = b" \n" + demo().model_dump_json().encode()
    folder, result = run(tmp_path, raw, config().model_dump_json().encode(), baseline="Q0")
    assert replay(tmp_path, folder) == result and (folder / "original.json").read_bytes() == raw
    assert (
        (folder / "corporate_eligibility.csv")
        .read_text()
        .startswith("event_id,symbol,at,eligible_quantity")
    )
    assert (folder / "corporate_receipts.csv").read_text().count("synthetic_distribution") == 2
    assert not (tmp_path / "data").exists()


def test_cash_only_or_no_action_snapshot_exports_corporate_headers(tmp_path):
    data = altered(lambda d: d.update(actions=[]))
    folder, result = run(
        tmp_path, data.model_dump_json().encode(), config().model_dump_json().encode()
    )
    assert replay(tmp_path, folder) == result
    for name in ["corporate_journal.csv", "corporate_receipts.csv", "corporate_eligibility.csv"]:
        assert len((folder / name).read_text().splitlines()) == 1


@pytest.mark.parametrize(
    "change",
    ["result", "receipts_csv", "eligibility_csv", "scenario", "provenance", "raw", "extra"],
)
def test_resealed_tampering_cannot_replay(tmp_path, change):
    folder, _ = run(
        tmp_path, demo().model_dump_json().encode(), config().model_dump_json().encode()
    )
    if change == "result":
        data = json.loads((folder / "result.json").read_bytes())
        data["corporate_receipts_applied"] = 999
        write_json(folder / "result.json", data)
    elif change in {"receipts_csv", "eligibility_csv"}:
        (
            folder
            / (
                "corporate_receipts.csv"
                if change == "receipts_csv"
                else "corporate_eligibility.csv"
            )
        ).write_bytes(b"forged\n")
    elif change == "scenario":
        data = json.loads((folder / "scenario.json").read_bytes())
        data["actions"] = []
        write_json(folder / "scenario.json", data)
        meta = json.loads((folder / "manifest.json").read_bytes())
        meta["scenario_sha256"] = file_sha(folder / "scenario.json")
        write_json(folder / "manifest.json", meta)
    elif change == "provenance":
        meta = json.loads((folder / "manifest.json").read_bytes())
        meta["eligible_for_execution"] = True
        write_json(folder / "manifest.json", meta)
    elif change == "raw":
        (folder / "original.json").write_bytes(b"{}")
    else:
        (folder / "extra.txt").write_bytes(b"extra")
    reseal(folder)
    with pytest.raises(ValueError, match="differ|Incomplete|validation"):
        replay(tmp_path, folder)


def test_cli_demo_replay_and_override_rejection(tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(config().model_dump_json(), encoding="utf-8")
    command = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "pit_haf.backtest.corporate_execution_runner",
        "--root",
        str(tmp_path),
    ]
    built = subprocess.run(
        [*command, "--demo", "--config", str(cfg), "--baseline", "Q1", "--rebalance-every", "2"],
        capture_output=True,
        check=True,
    )
    saved = json.loads(built.stdout)
    assert saved["research_result"] is False and Path(saved["path"]).is_dir()
    repeated = subprocess.run(
        [*command, "--replay", saved["path"]], capture_output=True, check=True
    )
    assert json.loads(repeated.stdout) == saved
    rejected = subprocess.run(
        [*command, "--replay", saved["path"], "--config", str(cfg)], capture_output=True
    )
    assert rejected.returncode == 2 and b"omit overrides" in rejected.stderr
