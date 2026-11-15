"""Automatic checks are conservative predicates, not independently reviewed semantic gold."""

import copy
import json
from pathlib import Path

import pytest
from test_agent_workflow import query
from test_panel_caption_pages import words
from test_scoped_agent_workflow import reply
from test_structured_worker import config

from pit_haf.agents import structured_worker as worker
from pit_haf.data import panel_caption_pages, pdf_tables_v11
from pit_haf.research import cell_order_diagnostic as order
from pit_haf.research import table_context
from pit_haf.verification import cell_reliability as g

ROOT = Path(__file__).resolve().parents[1]


def bundle(kind="income_statement", label="Loi nhuan", neighbour=False):
    ws = words()
    titles = {
        "income_statement": ("BAO CAO KET QUA", "KINH DOANH HOP NHAT"),
        "cash_flow": ("BAO CAO LUU CHUYEN", "TIEN TE HOP NHAT"),
        "balance_sheet": ("BAO CAO TINH HINH", "TAI CHINH HOP NHAT"),
    }
    for w in ws:
        if w["text"].startswith("BAO CAO"):
            w["text"] = titles[kind][0]
        elif w["text"].startswith("TAI CHINH"):
            w["text"] = titles[kind][1]
        elif w["text"] == "Loi nhuan":
            w["text"] = label
    if neighbour:
        for w in ws:
            w["top"] += 130
            w["bottom"] += 130
        right = words(x=650)
        for w in right:
            if w["text"].startswith("BAO CAO"):
                w["text"] = titles["income_statement"][0]
            elif w["text"].startswith("TAI CHINH"):
                w["text"] = titles["income_statement"][1]
        ws.extend(right)
        ws = [w for w in ws if w["text"] not in {"Trieu", "VND"}]
        for x, y in [(280, 202), (380, 202), (930, 72), (1030, 72)]:
            ws.append({"text": "VND", "x0": x, "x1": x + 20, "top": y, "bottom": y + 10})
    expanded = []
    for w in ws:
        if w["text"].startswith(("BAO CAO", "KINH DOANH", "TIEN TE", "TAI CHINH")):
            parts = w["text"].split()
            step = (w["x1"] - w["x0"]) / len(parts)
            expanded.extend(
                {**w, "text": part, "x0": w["x0"] + i * step, "x1": w["x0"] + (i + 1) * step}
                for i, part in enumerate(parts)
            )
        else:
            expanded.append(w)
    ws = expanded
    for i, w in enumerate(ws):
        w["id"] = i
    source = reply().packets[0].source.model_dump(mode="json")
    table = pdf_tables_v11.bind_words(
        ws,
        width=1300 if neighbour else 600,
        height=800,
        content_hash=source["content_hash"],
        page_number=1,
    )
    return {"source": source, "table": table}


def context(b):
    cells = [
        c
        for c in b["table"]["cells"]
        if c["year"] == "2024" and c["fields"]["value"]["bbox"][0] < 600
    ]
    out = []
    for c in cells:
        f = c["fields"]
        out.append(
            {
                "model_cell_id": f"C{len(out) + 1}",
                "candidate_id": c["cell_id"],
                "cell_id": c["cell_id"],
                "version_id": b["source"]["version_id"],
                "content_hash": b["source"]["content_hash"],
                "page": 1,
                "label": f["label"]["text"],
                "value": f["value"]["text"],
                "year": c["year"],
                "unit": f["unit"]["source"]["text"],
                "observed_statement_scope": f["statement_scope"]["value"],
                "human_reviewed": False,
                "citations": {k: f[k] for k in worker.FIELDS},
            }
        )
    return out


def trials(cs, q=None, changed=False):
    q = q or query(question="Lợi nhuận năm 2024")
    outcomes = {}
    for arm in order.ARMS:
        shown, _ = order.presentation(cs, arm)
        candidate = next(c for c in shown if c["cell_id"] == cs[0]["cell_id"])
        if changed and arm == "reverse_relabel":
            candidate = shown[0]
        attempt = worker.Attempt(
            generation_called=True,
            before_digest="a" * 64,
            after_digest="a" * 64,
            draft=worker.Selection(
                selected_cell_ids=[candidate["model_cell_id"]],
                insufficient_evidence=False,
                missing_information=[],
            ),
        )
        w = worker.finish(q, config(), shown, attempt)
        outcomes[arm] = {"worker": w, "status": w["status"]}
    return outcomes["control"], outcomes


def review(b=None, q=None, changed=False, single=False):
    b = b or bundle()
    q = q or query(question="Lợi nhuận năm 2024")
    cs = context(b)
    if single:
        cs = cs[:1]
    baseline, arms = trials(cs, q, changed)
    return g.review(
        q,
        cs,
        baseline,
        arms,
        [b],
        g.load_policy(ROOT),
        panel_caption_pages.load_policy(ROOT),
        table_context.load_policy(ROOT),
    )


def test_consistent_selection_and_matching_own_caption_still_require_independent_review():
    r = review()
    assert (
        r["status"] == "candidate_checks_passed_needs_review" and len(r["review_candidates"]) == 1
    )
    assert r["statement_check"]["observed_type"] == "income_statement"
    assert r["verified_facts"] == [] and r["prediction"] == "ABSTAIN"
    assert (
        r["fact_gate_reasons"] == ["independent_source_review_missing"]
        and r["semantic_accuracy"] is None
    )


def test_changed_canonical_cell_is_blocked_even_with_valid_citations():
    r = review(changed=True)
    assert r["status"] == "blocked_candidate_checks" and not r["review_candidates"]
    assert (
        "selection_depends_on_order" in r["automatic_check_reasons"]
        and r["blocked_candidate"]["citations"]
    )


def test_single_candidate_is_not_mislabeled_order_consistent():
    r = review(single=True)
    assert r["order_check"]["status"] == "unassessed"
    assert "order_not_testable_single_candidate" in r["automatic_check_reasons"]


def test_cash_flow_movement_does_not_answer_asset_liability_balance_question():
    r = review(
        bundle("cash_flow", "Bien dong no phai tra"),
        query(question="Tài sản và nghĩa vụ nợ năm 2024"),
    )
    assert "statement_type_mismatch" in r["automatic_check_reasons"]
    assert "asset_and_liability_question_requires_more_evidence" in r["automatic_check_reasons"]
    assert r["statement_check"]["observed_type"] == "cash_flow"


def test_caption_from_another_panel_cannot_qualify_selected_cell():
    r = review(bundle("cash_flow", neighbour=True))
    assert r["statement_check"]["observed_type"] == "cash_flow"
    assert "statement_type_mismatch" in r["automatic_check_reasons"]


@pytest.mark.parametrize(
    "label,reason",
    [
        ("Luu chuyen tien thuan trong nam", "operating_cash_flow_not_identified"),
        (
            "Luu chuyen tien tu hoat dong kinh doanh truoc nhung thay doi ve tai",
            "intermediate_operating_cash_flow_requires_review",
        ),
    ],
)
def test_operating_cash_scope_and_subtotals_are_not_conflated(label, reason):
    r = review(bundle("cash_flow", label), query(question="Dòng tiền hoạt động năm 2024"))
    assert reason in r["automatic_check_reasons"]
    if label.endswith("tai"):
        assert "truncated_label_requires_review" in r["automatic_check_reasons"]


def test_total_assets_question_rejects_single_asset_component():
    r = review(
        bundle("balance_sheet", "Tai san co dinh vo hinh"), query(question="Tổng tài sản năm 2024")
    )
    assert "total_assets_label_mismatch" in r["automatic_check_reasons"]


def test_profit_label_cannot_satisfy_revenue_question_on_the_same_statement():
    r = review(bundle(), query(question="Doanh thu năm 2024"))
    assert "selected_label_not_relevant_to_question" in r["automatic_check_reasons"]
    assert not r["review_candidates"]


def test_explicit_statement_question_overrides_incidental_metric_words():
    policy = g.load_policy(ROOT)
    assert g.statement_intent("Lợi nhuận trước thuế trong báo cáo lưu chuyển tiền tệ", policy)[
        "required_types"
    ] == ["cash_flow"]
    assert len(g.statement_intent("Lợi nhuận và tài sản", policy)["required_types"]) == 2


@pytest.mark.parametrize("field", worker.FIELDS)
def test_self_rewritten_context_citations_cannot_replace_source_geometry(field):
    b = bundle()
    cs = context(b)
    value = cs[0]["citations"][field]
    if field in {"unit", "statement_scope"}:
        value = value["source"]
    value["bbox"] = list(value["bbox"])
    value["bbox"][0] += 1
    baseline, arms = trials(cs)
    with pytest.raises(ValueError):
        g.review(
            query(),
            cs,
            baseline,
            arms,
            [b],
            g.load_policy(ROOT),
            panel_caption_pages.load_policy(ROOT),
            table_context.load_policy(ROOT),
        )


def test_empty_context_never_needs_a_table_or_selected_model_output():
    q = query()
    w = worker.finish(q, config(), [], worker.Attempt(generation_called=False))
    base = {"worker": w, "status": "no_prepared_candidates"}
    arms = {k: copy.deepcopy(base) for k in order.ARMS}
    r = g.review(
        q,
        [],
        base,
        arms,
        [],
        g.load_policy(ROOT),
        panel_caption_pages.load_policy(ROOT),
        table_context.load_policy(ROOT),
    )
    assert r["status"] == "no_prepared_candidates" and r["verified_facts"] == []


@pytest.mark.parametrize(
    "key,value",
    [
        ("independent_source_review_required", False),
        ("require_same_panel_caption", False),
        ("allow_numeric_rescaling", True),
    ],
)
def test_guard_rules_cannot_be_disabled_without_new_version(tmp_path, key, value):
    p = g.load_policy(ROOT)
    p[key] = value
    f = tmp_path / g.PROFILE
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps(p), encoding="utf-8")
    with pytest.raises(ValueError):
        g.load_policy(tmp_path)
