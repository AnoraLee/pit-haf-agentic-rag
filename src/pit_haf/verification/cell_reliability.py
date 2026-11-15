"""Conservative order and statement checks; passing never creates an independently reviewed fact."""

import json

from pit_haf.agents import structured_worker as core
from pit_haf.data import panel_caption_pages as captions
from pit_haf.data import pdf_tables_v10 as geometry
from pit_haf.data import pdf_tables_v11 as parser
from pit_haf.data.financial_sections import contains, normalized
from pit_haf.research import cell_order_diagnostic as order
from pit_haf.research import table_context

PROFILE = "configs/cell_reliability_v0_1.json"
RULES = {
    "protocol": "cell_reliability_v0.1",
    "status": "development_not_frozen",
    "caption_types": {
        "balance_sheet": ["bảng cân đối kế toán", "báo cáo tình hình tài chính"],
        "income_statement": ["báo cáo kết quả", "báo cáo thu nhập"],
        "cash_flow": ["báo cáo lưu chuyển"],
        "notes": ["thuyết minh báo cáo tài chính"],
    },
    "question_types": {
        "balance_sheet": ["tài sản", "nợ phải trả", "nghĩa vụ nợ", "vốn chủ sở hữu", "dư nợ"],
        "income_statement": [
            "lợi nhuận",
            "doanh thu",
            "thu nhập",
            "lntt",
            "lnst",
            "ebit",
            "ebitda",
        ],
        "cash_flow": ["dòng tiền", "lưu chuyển", "tiền thuần"],
    },
    "total_assets_queries": ["tổng tài sản", "tổng cộng tài sản"],
    "total_assets_labels": ["tổng tài sản", "tổng cộng tài sản", "tổng tài sản có"],
    "operating_cash_queries": [
        "dòng tiền hoạt động",
        "dòng tiền từ hoạt động kinh doanh",
        "lưu chuyển tiền từ hoạt động kinh doanh",
    ],
    "operating_cash_labels": ["hoạt động kinh doanh"],
    "intermediate_cash_labels": ["trước những thay đổi", "trước thay đổi"],
    "asset_aspect": ["tài sản"],
    "liability_aspect": ["nợ phải trả", "nghĩa vụ nợ"],
    "trailing_fragments": ["và", "của", "về", "tài"],
    "require_all_order_arms": True,
    "require_control_repeat_agreement": True,
    "require_same_panel_caption": True,
    "independent_source_review_required": True,
    "allow_numeric_rescaling": False,
}


def load_policy(root):
    value = json.loads((root / PROFILE).read_bytes())
    if value != RULES:
        raise ValueError("Unknown cell reliability policy")
    return value


def matches(text, phrases):
    return any(contains(normalized(text), phrase) for phrase in phrases)


def statement_intent(question, policy):
    explicit = [k for k, phrases in policy["caption_types"].items() if matches(question, phrases)]
    required = explicit or [
        k for k, phrases in policy["question_types"].items() if matches(question, phrases)
    ]
    return {
        "required_types": required,
        "intent_basis": "explicit_statement" if explicit else "generic_question_phrases",
    }


def order_check(context, baseline, trials):
    if set(trials) != set(order.ARMS):
        raise ValueError("Reliability requires the fixed three order arms")
    lookup = {(c["version_id"], c["cell_id"]): c for c in context}
    for trial in [baseline, *trials.values()]:
        worker = trial["worker"]
        if worker["verified_facts"] or worker["independent_gold"] is not False:
            raise ValueError("Reliability input was promoted to a verified fact")
        for candidate in worker["selected_candidates"]:
            key = candidate["version_id"], candidate["cell_id"]
            if key not in lookup or any(
                candidate.get(k) != v for k, v in lookup[key].items() if k != "model_cell_id"
            ):
                raise ValueError("Selected candidate differs from prepared evidence")
    selected = trials["control"]["worker"]["selected_candidates"]
    candidate = selected[0] if selected else None
    identities = {arm: order.identity(trial) for arm, trial in trials.items()}
    detail = {"selected_cells": {k: list(v) if v else None for k, v in identities.items()}}
    if not context:
        return None, {**detail, "status": "not_applicable"}, []
    if candidate is None:
        return None, {**detail, "status": "incomplete"}, ["control_has_no_selected_candidate"]
    reasons = []
    if len(context) == 1:
        reasons.append("order_not_testable_single_candidate")
    elif any(
        t["status"] != "candidate_selected_needs_review"
        or not t["worker"]["generation_calls"]
        or not t["worker"]["model_digest_stable"]
        for t in trials.values()
    ) or any(v is None for v in identities.values()):
        reasons.append("order_checks_incomplete")
    elif len(set(identities.values())) != 1:
        reasons.append("selection_depends_on_order")
    if order.identity(baseline) != identities["control"]:
        reasons.append("control_repeat_changed")
    if not trials["control"]["worker"]["model_digest_stable"]:
        reasons.append("control_model_identity_unstable")
    status = (
        "consistent" if not reasons else "unassessed" if len(context) == 1 else "not_consistent"
    )
    return candidate, {**detail, "status": status}, reasons


def statement_check(query, candidate, bundles, policy, caption_policy, context_policy):
    intent = statement_intent(query.question, policy)
    selected = []
    for bundle in bundles:
        table, source = bundle["table"], bundle["source"]
        if source["version_id"] != candidate["version_id"] or table["page"] != candidate["page"]:
            continue
        if (
            table["extractor"] != parser.EXTRACTOR
            or table["content_hash"] != source["content_hash"]
            or source["content_hash"] != candidate["content_hash"]
        ):
            raise ValueError("Reliability table/source identity differs")
        rebuilt = parser.bind_words(
            table["words"],
            width=table["width"],
            height=table["height"],
            content_hash=table["content_hash"],
            page_number=table["page"],
        )
        if rebuilt != {k: v for k, v in table.items() if k != "excluded_outside_or_rotated_words"}:
            raise ValueError("Reliability table differs from its word geometry")
        cell = next((c for c in table["cells"] if c["cell_id"] == candidate["cell_id"]), None)
        if cell is None or any(cell["fields"][k] != candidate["citations"][k] for k in core.FIELDS):
            raise ValueError("Reliability citation binding differs")
        old = geometry.bind_words(
            table["words"],
            width=table["width"],
            height=table["height"],
            content_hash=table["content_hash"],
            page_number=table["page"],
        )
        proof = captions.inspect_panels(old, candidate["year"], caption_policy)
        for panel in proof["panels"] if proof["eligible"] else []:
            if panel["header_index"] != cell["header_index"]:
                continue
            if not set(cell["fields"]["period"]["word_ids"]).issubset(panel["header_word_ids"]):
                continue
            left, right = panel["panel_x"]
            if any(
                not left <= cell["fields"][k]["bbox"][0] < cell["fields"][k]["bbox"][2] <= right
                for k in ["label", "value"]
            ):
                continue
            selected.append(panel)
    if len(selected) != 1:
        return {**intent, "observed_type": None, "caption": None}, [
            "missing_or_ambiguous_own_panel_caption"
        ]
    panel = selected[0]
    observed = [
        kind
        for kind, phrases in policy["caption_types"].items()
        if matches(panel["caption"]["text"], phrases)
    ]
    reasons = []
    if len(intent["required_types"]) != 1:
        reasons.append("unsupported_or_multi_statement_question")
    elif len(observed) != 1 or observed[0] != intent["required_types"][0]:
        reasons.append("statement_type_mismatch")
    label, question = candidate["label"], query.question
    relevant, _, _ = table_context.relevance(question, label, context_policy)
    if not relevant:
        reasons.append("selected_label_not_relevant_to_question")
    if matches(question, policy["total_assets_queries"]) and not matches(
        label, policy["total_assets_labels"]
    ):
        reasons.append("total_assets_label_mismatch")
    if matches(question, policy["operating_cash_queries"]):
        if not matches(label, policy["operating_cash_labels"]):
            reasons.append("operating_cash_flow_not_identified")
        if matches(label, policy["intermediate_cash_labels"]):
            reasons.append("intermediate_operating_cash_flow_requires_review")
    if (
        matches(question, policy["asset_aspect"])
        and matches(question, policy["liability_aspect"])
        and contains(normalized(question), "và")
    ):
        reasons.append("asset_and_liability_question_requires_more_evidence")
    if normalized(label).split()[-1] in {normalized(p) for p in policy["trailing_fragments"]}:
        reasons.append("truncated_label_requires_review")
    return {
        **intent,
        "observed_type": observed[0] if len(observed) == 1 else None,
        "caption": panel["caption"],
        "header_word_ids": panel["header_word_ids"],
        "header_index": panel["header_index"],
        "basis": "scoped_own_panel_caption_heuristic",
    }, reasons


def review(query, context, baseline, trials, bundles, policy, caption_policy, context_policy):
    candidate, stability, reasons = order_check(context, baseline, trials)
    statement = {"observed_type": None, "caption": None}
    if candidate:
        statement, extra = statement_check(
            query, candidate, bundles, policy, caption_policy, context_policy
        )
        reasons.extend(extra)
    passed = bool(candidate) and not reasons
    return {
        "query": query.model_dump(),
        "status": "no_prepared_candidates"
        if not context
        else "candidate_checks_passed_needs_review"
        if passed
        else "blocked_candidate_checks",
        "context_cells": len(context),
        "automatic_check_reasons": reasons,
        "order_check": stability,
        "statement_check": statement,
        "review_candidates": [candidate] if passed else [],
        "blocked_candidate": candidate if candidate and not passed else None,
        "verified_facts": [],
        "human_reviewed_facts": 0,
        "prediction": "ABSTAIN",
        "fact_gate_reasons": [*reasons, "independent_source_review_missing"]
        if context
        else ["no_prepared_candidates"],
        "semantic_support": "not_assessed",
        "independent_gold": False,
        "semantic_accuracy": None,
        "research_result": False,
    }
