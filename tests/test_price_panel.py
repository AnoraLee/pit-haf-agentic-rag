"""Fixed feed, exact field copying, quarantine, past-only windows and source-bound replay."""

import copy
import json
import subprocess
import sys

import pytest
from test_corporate_actions import reseal
from test_price_conflicts import dependencies as conflict_dependencies
from test_trade_prices import frames

from pit_haf.backtest.contracts import Scenario
from pit_haf.data.price_panel import (
    EXECUTION_BLOCKERS,
    Panel,
    Policy,
    WindowRequest,
    build,
    report,
    require_execution,
    window,
)
from pit_haf.llm.ollama import write_json
from pit_haf.research import price_conflicts
from pit_haf.research import price_panel as runner


def policy():
    return Policy.model_validate(
        {
            "protocol": "observed_price_panel_policy_v0.1",
            "primary_vendor": "VNDIRECT",
            "selection_basis": "retrospective_development_choice_not_independent_gold",
            "price_basis": "provider_reported_raw_ohlcv",
            "fallback": "forbidden",
            "ohlcv_conflicts": "quarantine_entire_bar",
            "other_conflicts": "retain_in_ledger_exclude_fields",
            "missing_sessions": "reject_panel",
            "max_window_sessions": 60,
            "windows": [{"symbol": "AAA", "decision_session": "2024-01-10", "lookback": 1}],
        }
    )


def inputs(field="open"):
    data = frames()
    data[0]["bars"][0][field] = "11"
    diff = {
        "symbol": "AAA",
        "session_date": "2024-01-02",
        "field": field,
        "SSI": "11",
        "VNDIRECT": "10",
    }
    trade = {
        "kind": "real_dual_trade_price_diagnostic",
        "eligible_for_execution": False,
        "frames": data,
        "failures": [],
        "field_disagreements": [diff],
        "symbols": [
            {
                "symbol": "AAA",
                "both_provider_pages_complete": True,
                "dates_match_legacy_snapshot": True,
                "raw_OHLC_valid": True,
            }
        ],
    }
    conflict = {
        "kind": "retrospective_price_conflict_diagnostic",
        "eligible_for_execution": False,
        "cases": [
            {
                "case_id": f"AAA_2024-01-02_{field}",
                **diff,
                "support_status": "agrees_VNDIRECT",
                "resolution_status": "unresolved",
            }
        ],
    }
    return trade, conflict, {("AAA", 1): "a" * 64}


def panel(field="open"):
    return build(policy(), *inputs(field))


def request(day="2024-01-10", lookback=1):
    return WindowRequest(symbol="AAA", decision_session=day, lookback=lookback)


def test_primary_fields_are_copied_verbatim_and_conflicts_are_not_resolved():
    trade, conflict, hashes = inputs()
    original = copy.deepcopy((trade, conflict))
    data = build(policy(), trade, conflict, hashes)
    assert (trade, conflict) == original
    assert data.bars[0].open == "10" and data.bars[0].vendor == "VNDIRECT"
    assert data.bars[0].quarantine_case_ids == ["AAA_2024-01-02_open"]
    assert data.issues[0].resolution_status == "unresolved"
    assert not data.eligible_for_execution and data.bars[0].available_at is None
    for b in data.model_dump()["bars"]:
        assert not any(
            k.startswith("adjusted_") or k in {"reference", "ceiling", "floor"} for k in b
        )
    assert report(policy(), data)["counts"]["retrospective_candidate_bars"] == 1


def test_reference_issues_remain_in_ledger_without_becoming_ohlcv_fields():
    data = panel("reference")
    assert not any(b.quarantine_case_ids for b in data.bars)
    assert data.issues[0].field == "reference"
    assert report(policy(), data)["counts"]["excluded_non_OHLCV_cases"] == 1
    assert not window(data, request())["eligible_for_execution"]


@pytest.mark.parametrize(
    "key,value",
    [
        ("primary_vendor", "SSI"),
        ("fallback", "SSI"),
        ("missing_sessions", "forward_fill"),
        ("ohlcv_conflicts", "prefer_majority"),
        ("selection_basis", "independent_gold"),
        ("max_window_sessions", 61),
        ("price_basis", "adjusted_close"),
    ],
)
def test_policy_cannot_silently_switch_vendor_mix_fields_fill_or_promote(key, value):
    data = policy().model_dump()
    data[key] = value
    with pytest.raises(ValueError):
        Policy.model_validate(data)


@pytest.mark.parametrize(
    "change",
    [
        "missing_primary",
        "duplicate_primary",
        "incomplete",
        "unit",
        "missing_bar",
        "duplicate_bar",
        "invalid_ohlc",
        "conflict_value",
        "resolved",
        "decode_failure",
        "wrong_source_page",
    ],
)
def test_incomplete_or_inconsistent_sources_do_not_get_a_panel(change):
    trade, conflict, hashes = inputs()
    primary = trade["frames"][1]
    if change == "missing_primary":
        trade["frames"].pop()
    elif change == "duplicate_primary":
        trade["frames"].append(copy.deepcopy(primary))
    elif change == "incomplete":
        primary["provider_pagination_complete"] = False
    elif change == "unit":
        primary["price_unit"] = "thousand_VND"
    elif change == "missing_bar":
        primary["bars"].pop()
    elif change == "duplicate_bar":
        primary["bars"].append(copy.deepcopy(primary["bars"][0]))
    elif change == "invalid_ohlc":
        primary["bars"][0]["high"] = "1"
    elif change == "conflict_value":
        primary["bars"][0]["open"] = "9"
    elif change == "resolved":
        conflict["cases"][0]["resolution_status"] = "resolved"
    elif change == "decode_failure":
        trade["failures"].append({"error": "fixture"})
    else:
        primary["bars"][0]["source_page"] = 2
    with pytest.raises((ValueError, KeyError)):
        build(policy(), trade, conflict, hashes)


@pytest.mark.parametrize(
    "change",
    [
        "quarantine",
        "availability",
        "eligibility",
        "missing",
        "bad_issue",
        "source_row",
        "source_hash",
    ],
)
def test_mutated_nested_models_are_revalidated_before_window_use(change):
    data = panel().model_dump()
    if change == "quarantine":
        data["bars"][0]["quarantine_case_ids"] = []
    elif change == "availability":
        data["bars"][0]["available_at"] = "2024-01-02T15:00:00+07:00"
    elif change == "eligibility":
        data["eligible_for_execution"] = True
    elif change == "missing":
        data["bars"].pop()
    elif change == "source_row":
        data["bars"][1]["source_row"] = data["bars"][0]["source_row"]
    elif change == "source_hash":
        data["bars"][1]["source_raw_sha256"] = "b" * 64
    else:
        data["issues"][0]["SSI"] = "NaN"
    with pytest.raises(ValueError):
        Panel.model_validate(data)


def test_quarantine_and_missing_history_are_visible_and_not_forward_filled():
    data = panel()
    early = window(data, request("2024-01-02", 20))
    assert early["observed_bars"] == 1
    assert early["inspection_blockers"] == [
        "insufficient_observed_history",
        "unresolved_OHLCV_conflicts_in_window",
    ]
    full = window(data, request(lookback=2))
    assert full["observed_bars"] == 2 and len(full["quarantine_case_ids"]) == 1
    clean = window(data, request())
    assert clean["retrospective_inspection_ready"] and not clean["eligible_for_execution"]
    assert clean["execution_blockers"] == EXECUTION_BLOCKERS
    with pytest.raises(ValueError, match="Real execution input blocked"):
        require_execution(data, request())
    with pytest.raises(ValueError):
        Scenario.model_validate(data.model_dump())


def test_future_bars_and_conflicts_do_not_change_a_past_observed_window():
    data = panel()
    before = window(data, request())
    future = data.model_dump()
    future["sessions"].append("2024-01-11")
    extra = copy.deepcopy(future["bars"][-1])
    extra.update(
        session="2024-01-11",
        source_row=2,
        open="20",
        close="20",
        high="21",
        low="19",
        quarantine_case_ids=["AAA_2024-01-11_open"],
    )
    future["bars"].append(extra)
    issue = copy.deepcopy(future["issues"][0])
    issue.update(case_id="AAA_2024-01-11_open", session_date="2024-01-11", SSI="21", VNDIRECT="20")
    future["issues"].append(issue)
    assert window(Panel.model_validate(future), request()) == before
    with pytest.raises(ValueError):
        window(data, request("2024-01-03"))
    with pytest.raises(ValueError):
        request(lookback=61)
    with pytest.raises(ValueError):
        request(lookback=True)


def dependencies(root):
    source, trade = conflict_dependencies(root)
    conflict, _ = price_conflicts.run(root, sources_run=source.name, trade_run=trade.name)
    return conflict


def test_offline_panel_and_csv_replay_preserve_values_quarantine_and_source_lineage(tmp_path):
    conflict = dependencies(tmp_path)
    folder, result = runner.run(
        tmp_path, policy().model_dump_json().encode(), conflict_run=conflict.name
    )
    assert runner.replay(tmp_path, folder) == result
    assert result["counts"]["selected_vendor_bars"] == 2
    assert result["counts"]["quarantined_bars"] == 1
    assert result["counts"]["execution_windows_ready"] == 0
    assert len((folder / "bars.csv").read_text().splitlines()) == 3
    assert not (tmp_path / "outputs/table-reviews").exists()


@pytest.mark.parametrize(
    "change", ["panel", "result", "csv", "policy", "conflict", "code", "provenance", "extra"]
)
def test_resealed_output_or_dependency_tampering_cannot_replay(tmp_path, change):
    conflict = dependencies(tmp_path)
    folder, _ = runner.run(
        tmp_path, policy().model_dump_json().encode(), conflict_run=conflict.name
    )
    if change == "panel":
        data = json.loads((folder / "panel.json").read_bytes())
        data["bars"][0]["quarantine_case_ids"] = []
        write_json(folder / "panel.json", data)
    elif change == "result":
        (folder / "result.json").write_bytes(b"{}")
    elif change == "csv":
        (folder / "bars.csv").write_bytes(b"forged\n")
    elif change == "policy":
        data = policy().model_dump()
        data["primary_vendor"] = "SSI"
        write_json(folder / "policy.json", data)
    elif change == "conflict":
        (conflict / "result.json").write_bytes(b"{}")
        reseal(conflict)
    elif change == "code":
        (folder / "price_panel.py").write_bytes(b"changed")
    elif change == "provenance":
        data = json.loads((folder / "manifest.json").read_bytes())
        data["eligible_for_execution"] = True
        write_json(folder / "manifest.json", data)
    else:
        (folder / "extra.txt").write_bytes(b"extra")
    reseal(folder)
    with pytest.raises((ValueError, KeyError)):
        runner.replay(tmp_path, folder)


def test_cli_build_replay_and_policy_override_rejection(tmp_path):
    conflict = dependencies(tmp_path)
    policy_path = tmp_path / "input_policy.json"
    write_json(policy_path, policy().model_dump())
    command = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "pit_haf.research.price_panel",
        "--root",
        str(tmp_path),
    ]
    saved = json.loads(
        subprocess.check_output(
            [*command, "--build", "--conflict-run", conflict.name, "--policy", str(policy_path)]
        )
    )
    assert json.loads(subprocess.check_output([*command, "--replay", saved["path"]])) == saved
    rejected = subprocess.run(
        [*command, "--replay", saved["path"], "--policy", str(policy_path)], capture_output=True
    )
    assert rejected.returncode == 2 and b"omit overrides" in rejected.stderr
