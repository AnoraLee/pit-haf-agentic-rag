"""Scaled-unit ownership regressions: same spelling on another panel is insufficient."""

import copy
import json
from pathlib import Path

import pytest

from pit_haf.data import pdf_tables_v10 as old
from pit_haf.data import pdf_tables_v11 as new

ROOT = Path(__file__).resolve().parents[1]


def inputs():
    counter = 0

    def word(text, x0, x1, top):
        nonlocal counter
        value = {"id": counter, "text": text, "x0": x0, "x1": x1, "top": top, "bottom": top + 10}
        counter += 1
        return value

    cols = [word("2024", 280, 300, 100), word("2023", 380, 400, 100)]
    distant = [word("Trieu", 650, 675, 20), word("VND", 677, 700, 20)]
    local = [
        word("Trieu", 255, 275, 112),
        word("VND", 277, 300, 112),
        word("Trieu", 355, 375, 112),
        word("VND", 377, 400, 112),
    ]
    header = {"columns": cols, "top": 100, "bottom": 110}
    return [distant, local], header


def test_equal_unit_on_distant_panel_is_replaced_by_each_aligned_column_source():
    rows, header = inputs()
    before = copy.deepcopy(rows)
    legacy, _ = old.resolve_units(rows, header, 0, 1000)
    result, trace = new.resolve_units(rows, header, 0, 1000)
    assert legacy[header["columns"][0]["id"]]["source"]["bbox"][0] > 600
    for col in header["columns"]:
        ref = result[col["id"]]
        assert ref["source"]["bbox"][0] < 500 and ref["source"]["bbox"][1] == 112
        assert (
            ref["value"] == legacy[col["id"]]["value"]
            and ref["binding_basis"] == "scaled_aligned_year_column"
        )
    assert (
        result[header["columns"][0]["id"]]["source"] != result[header["columns"][1]["id"]]["source"]
    )
    assert rows == before and trace["scaled_unit_policy"] == new.RULES["protocol"]


@pytest.mark.parametrize(
    "change", ["missing_column", "duplicate_column", "conflict", "distant_only", "foreign_column"]
)
def test_partial_ambiguous_conflicting_or_distant_units_stop_binding(change):
    rows, header = inputs()
    if change == "missing_column":
        rows[1] = rows[1][:2]
    elif change == "duplicate_column":
        extra = copy.deepcopy(rows[1][:2])
        for w in extra:
            w["id"] += 100
            w["top"] += 12
            w["bottom"] += 12
        rows.append(extra)
    elif change == "conflict":
        rows[1][2]["text"] = "Ty"
        rows[1][3]["text"] = "dong"
    elif change == "foreign_column":
        rows[1][2]["text"] = "USD"
        rows[1][3]["text"] = "USD"
    else:
        rows = rows[:1]
    assert new.resolve_units(rows, header, 0, 1000)[0] == {}


@pytest.mark.parametrize("prose", [False, True])
def test_only_single_explicit_global_declaration_can_apply_to_all_columns(prose):
    rows, header = inputs()
    local = rows[1][:2]
    for w in local:
        w["x0"] -= 215
        w["x1"] -= 215
        w["top"] -= 32
        w["bottom"] -= 32
    if prose:
        local.insert(0, {"id": 1000, "text": "Prose", "x0": 0, "x1": 30, "top": 80, "bottom": 90})
    result, _ = new.resolve_units([local], header, 0, 1000)
    assert bool(result) is (not prose)


def test_plain_vnd_column_binding_is_not_reinterpreted():
    rows, header = inputs()
    local = [rows[1][1], rows[1][3]]
    for w, col in zip(local, header["columns"]):
        w["x0"] = col["x0"]
        w["x1"] = col["x1"]
    assert new.resolve_units([local], header, 0, 1000) == old.resolve_units(
        [local], header, 0, 1000
    )


@pytest.mark.parametrize(
    "field,value", [("allow_conflict_override", True), ("allow_numeric_rescaling", True)]
)
def test_policy_cannot_silently_allow_conflicts_or_rescaling(tmp_path, field, value):
    policy = json.loads((ROOT / new.POLICY).read_bytes())
    policy[field] = value
    path = tmp_path / new.POLICY
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(policy), encoding="utf-8")
    with pytest.raises(ValueError):
        new.load_policy(tmp_path)
