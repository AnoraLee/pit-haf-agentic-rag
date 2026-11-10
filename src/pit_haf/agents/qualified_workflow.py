"""Annual VND claims with self-contained literal year/unit qualifiers; no semantic gold."""

import json
import re
import unicodedata
from typing import Literal

from pit_haf.agents import workflow as legacy
from pit_haf.data.financial_sections import contains, normalized
from pit_haf.data.retrieval_scope import resolve_scope
from pit_haf.research import reports

PROTOCOL = "qualified_evidence_workflow_v0.1"
Query, Retrieval, Attempt = legacy.Query, legacy.Retrieval, legacy.Attempt
SUPPORTED, digest, validate_context = legacy.SUPPORTED, legacy.digest, legacy.validate_context


class Config(legacy.Config):
    protocol: Literal["qualified_evidence_workflow_v0.1"]
    financial_claim_limit: Literal[1]
    financial_qualification: Literal["annual_vnd_literal_v0.1"]


def annual_year(query):
    period = resolve_scope(query.question, query.ticker).reporting_period
    return period if period and re.fullmatch(r"(?:19|20)\d{2}", period) else None


def units(text):
    """Recognize a limited set of written VND scales; never convert the amount."""
    body = normalized(text)
    # Keep accents for currency words: 'đông' in 'cổ đông' is not the unit 'đồng'.
    original = unicodedata.normalize("NFC", text).casefold()
    scales = {"": 1, "nghin": 1000, "ngan": 1000, "trieu": 1000000, "ty": 1000000000, "ti": 1000000000}
    found = {scales[normalized(scale)] for scale in re.findall(
        r"\b(?:(tỷ|tỉ|triệu|nghìn|ngàn|ty|trieu|nghin|ngan)\s+)?(?:vnd|vnđ|đồng)\b", original)}
    # Other currencies or percentages make this monetary-only profile inapplicable.
    unsupported = bool(re.search(r"\b(?:usd|eur|jpy|krw|cny)\b", body) or "%" in text
                       or contains(body, "phần trăm"))
    return sorted(found), unsupported


def scopes(text):
    body = normalized(text)
    found = set()
    if contains(body, "hợp nhất"):
        found.add("consolidated")
    if any(contains(body, p) for p in ("công ty mẹ", "báo cáo tài chính riêng",
                                      "báo cáo kết quả hoạt động kinh doanh riêng")):
        found.add("parent")
    return sorted(found)


def qualifiers(query, statement, quote):
    year = annual_year(query)
    quote_units, quote_unsupported = units(quote)
    statement_units, statement_unsupported = units(statement)
    reasons = []
    if year is None:
        reasons.append("single_annual_period_required")
    elif not re.search(r"(?<!\w)" + year + r"(?!\w)", quote):
        reasons.append("requested_year_missing_from_quote")
    if quote_unsupported or statement_unsupported:
        reasons.append("unsupported_currency_or_percent")
    if len(quote_units) != 1:
        reasons.append("missing_or_ambiguous_quote_unit")
    if len(statement_units) != 1 or statement_units != quote_units:
        reasons.append("statement_unit_not_supported_by_quote")
    quote_scopes = scopes(quote)
    required_scopes = sorted(set(scopes(query.question) + scopes(statement)))
    if len(quote_scopes) > 1 or len(required_scopes) > 1 or any(s not in quote_scopes for s in required_scopes):
        reasons.append("statement_scope_not_supported_by_quote")
    return reasons, {"profile": "annual_vnd_literal_v0.1", "requested_year": year,
                     "quote_vnd_scales": quote_units, "statement_vnd_scales": statement_units,
                     "quote_scopes": quote_scopes, "required_scopes": required_scopes,
                     "year_column_amount_alignment": "not_assessed", "semantic_support": "not_assessed"}


def verify_claims(draft, selected, stable, *, query, role, entity_review_labels=()):
    accepted, rejected = reports.verify_claims(draft, selected, stable, entity_review_labels=entity_review_labels)
    if role != "fundamental":
        return accepted, rejected
    passing, blocked = [], []
    for row, was_accepted in [(r, True) for r in accepted] + [(r, False) for r in rejected]:
        quote = row["verification"]["literal_quote"]["source_quote"] or ""
        reasons, detail = qualifiers(query, row["statement"], quote)
        if len(draft.claims) > 1:
            reasons.append("financial_claim_budget_exceeded")
        row["verification"]["block_reasons"].extend(reasons)
        row["verification"]["financial_qualifiers"] = detail
        if was_accepted and not reasons:
            passing.append(row)
        else:
            row.pop("citation", None)
            blocked.append(row)
    return passing, blocked


def worker_messages(query, role, reply):
    messages = legacy.worker_messages(query, role, reply)
    if role != "fundamental":
        return messages
    messages[0]["content"] += (
        " Với vai trò tài chính: chỉ trả tối đa MỘT claim trực tiếp trả lời câu hỏi. "
        "Profile này chỉ nhận chỉ tiêu tiền tệ VND trong một năm. Quote phải là MỘT đoạn LIỀN MẠCH "
        "nguyên văn, tối đa 400 ký tự trong cùng evidence_id, chứa tiêu đề năm được hỏi, đơn vị "
        "và dòng chỉ tiêu/số tiền. Giữ nguyên thứ tự năm/cột, tên chỉ tiêu và thang đơn vị "
        "đồng/nghìn/triệu/tỷ; không đổi đơn vị hoặc làm tròn. Mọi số nêu trong statement, kể cả "
        "năm, phải xuất hiện trong quote. Nếu statement nêu hợp nhất/công ty mẹ thì quote cũng "
        "phải ghi rõ phạm vi đó. Không chắp nối header và dòng số, không dùng metadata thay quote. "
        "Chỉ lấy số trong cột năm được hỏi; phân biệt doanh thu và doanh thu thuần. "
        "Không đủ đoạn liền mạch tự chứa thông tin: claims=[] và insufficient_evidence=true."
    )
    body = json.loads(messages[1]["content"])
    body["financial_constraints"] = {"profile": "annual_vnd_literal_v0.1", "max_claims": 1,
                                     "requested_year": annual_year(query), "max_quote_characters": 400}
    messages[1]["content"] = json.dumps(body, ensure_ascii=False)
    return messages


def execute(query, config, retrieve, generate):
    query = Query.model_validate(query.model_dump())
    config = Config.model_validate(config.model_dump())
    events, memos = [], []
    halted = False
    used = {
        "retrieval_calls": 0,
        "worker_calls": 0,
        "generation_calls": 0,
        "unverified_worker_results": 0,
    }

    def emit(kind, **payload):
        row = {
            "sequence": len(events) + 1,
            "event": kind,
            "payload": payload,
            "previous_sha256": events[-1]["sha256"] if events else "0" * 64,
        }
        row["sha256"] = digest(row)
        events.append(row)

    emit(
        "started",
        query_sha256=digest(query.model_dump()),
        config_sha256=digest(config.model_dump()),
    )
    for role in config.roles:
        memo = {
            "role": role,
            "status": "unavailable",
            "reason": None,
            "context_sha256": None,
            "claims": [],
            "rejected_claims": [],
        }
        memos.append(memo)
        if role not in SUPPORTED:
            memo["reason"] = "role_backend_not_implemented"
            emit("role_unavailable", role=role)
            continue
        if halted:
            memo.update(status="skipped_runtime", reason="previous_worker_runtime_unresolved")
            emit("runtime_halted", role=role)
            continue
        if used["retrieval_calls"] >= config.max_retrieval_calls:
            memo.update(status="skipped_budget", reason="retrieval_budget_exhausted")
            emit("budget_exhausted", role=role, resource="retrieval")
            continue
        used["retrieval_calls"] += 1
        emit("retrieval_started", role=role, used=used["retrieval_calls"])
        try:
            reply = Retrieval.model_validate(retrieve(role).model_dump())
            validate_context(query, config, role, reply)
        except (ValueError, KeyError, OSError) as exc:
            memo.update(status="failed", reason="retrieval_or_context_invalid: " + str(exc))
            emit("retrieval_failed", role=role, reason=memo["reason"])
            continue
        memo["context_sha256"] = digest(reply.model_dump(mode="json"))
        emit(
            "context_checked",
            role=role,
            context_sha256=memo["context_sha256"],
            passages=len(reply.packets),
        )
        if not reply.packets:
            memo.update(status="abstained", reason="no_eligible_role_evidence")
            emit("role_abstained", role=role, reason=memo["reason"])
            continue
        if used["worker_calls"] >= config.max_worker_calls:
            memo.update(status="skipped_budget", reason="worker_budget_exhausted")
            emit("budget_exhausted", role=role, resource="worker")
            continue
        used["worker_calls"] += 1
        emit("worker_started", role=role, used=used["worker_calls"])
        try:
            attempt = Attempt.model_validate(
                generate(role, worker_messages(query, role, reply)).model_dump()
            )
        except (ValueError, KeyError, OSError) as exc:
            used["unverified_worker_results"] += 1
            halted = True
            memo.update(
                status="failed",
                reason="invalid_worker_result: " + str(exc),
                model_digest_stable=False,
            )
            emit("worker_failed", role=role, reason=memo["reason"])
            continue
        used["generation_calls"] += int(attempt.generation_called)
        halted = attempt.halt_generation
        stable = attempt.before_digest == attempt.after_digest == config.expected_model_digest
        memo.update(model_digest_stable=stable, failure=attempt.failure)
        if attempt.draft is None:
            memo.update(status="failed", reason=attempt.failure or "no_valid_model_draft")
        else:
            accepted, rejected = verify_claims(
                attempt.draft,
                [p.selected() for p in reply.packets],
                stable,
                query=query, role=role, entity_review_labels=reply.entity_review_labels,
            )
            memo.update(
                claims=accepted,
                rejected_claims=rejected,
                status="citation_checked" if accepted else "abstained",
                reason=None if accepted else "no_claim_passed_literal_checks",
            )
        emit(
            "worker_checked",
            role=role,
            status=memo["status"],
            accepted=len(memo["claims"]),
            rejected=len(memo["rejected_claims"]),
            digest_stable=stable,
        )
    # Any unverified model version blocks aggregation across all role outputs.
    digest_ok = all(m.get("model_digest_stable", True) for m in memos)
    claims = (
        [
            {"claim_id": f"{m['role']}.C{i + 1}", "role": m["role"], **c}
            for m in memos
            for i, c in enumerate(m["claims"])
        ]
        if digest_ok
        else []
    )
    emit("aggregated", claim_count=len(claims), digest_consistent=digest_ok)
    return {
        "protocol": PROTOCOL,
        "run_kind": query.run_kind,
        "query": query.model_dump(),
        "status": "citation_checked" if claims else "abstained",
        "claims": claims,
        "memos": memos,
        "used_budget": used,
        "events": events,
        "trace_sha256": events[-1]["sha256"],
        "aggregation_blockers": [] if digest_ok else ["model_digest_unverified_in_workflow"],
        "semantic_support": "not_assessed",
        "prediction": "ABSTAIN",
        "prediction_reason": "return_prediction_not_implemented",
        "research_result": False,
        "historical_availability_validated": False,
        "independent_gold": False,
        "limitations": [
            "Sequential role workflow is not full hierarchy, adaptive agentic search, peer/technical agents, graph or memory",
            "Literal/numeric/year/unit checks do not establish year-column-amount alignment, semantic correctness or investment performance",
            "A shared local model is not independent agreement between models",
        ],
    }
