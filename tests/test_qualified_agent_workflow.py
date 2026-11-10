"""Literal annual/VND qualifiers and regression tests; no independent financial gold."""

import json

import pytest
from test_agent_workflow import Transport as BaseTransport
from test_agent_workflow import query
from test_scoped_agent_workflow import reply as base_reply
from test_scoped_agent_workflow import resources

from pit_haf.agents import qualified_workflow as w
from pit_haf.agents import workflow as legacy
from pit_haf.llm.ollama import HttpReply, OllamaAdapter, sha256
from pit_haf.research import qualified_agent_workflow as runner
from pit_haf.research.reports import ReportDraft

QUOTE = "Năm 2024\nĐơn vị VND\nDoanh thu 100 VND."
STATEMENT = "Doanh thu năm 2024 đạt 100 VND."


def config(**updates):
    return w.Config.model_validate({
        "protocol": w.PROTOCOL, "roles": ["fundamental", "news", "technical", "peer"],
        "max_retrieval_calls": 2, "max_worker_calls": 2, "max_passages_per_role": 3,
        "max_context_characters": 2100, "expected_model_digest": "a" * 64,
        "financial_claim_limit": 1, "financial_qualification": "annual_vnd_literal_v0.1", **updates,
    })


def draft(statement=STATEMENT, quote=QUOTE, **updates):
    return ReportDraft.model_validate({
        "claims": [{"evidence_id": "S1", "statement": statement, "quote": quote,
                    "extracted_numbers": ["100"]}],
        "insufficient_evidence": False, "missing_information": [], **updates,
    })


def reply(role="fundamental", text=QUOTE):
    base = base_reply(role)
    item = base.packets[0]
    prefix = "Synthetic fixture. "
    full = prefix + text + " EVALUATOR-ONLY-OUTSIDE-SPAN"
    digest = sha256(full.encode())
    item = legacy.Packet(source=item.source, evidence_id="S1",
                         page=item.page.model_copy(update={"text": full, "text_hash": digest}),
                         passage=item.passage.model_copy(update={"start": len(prefix), "end": len(prefix) + len(text),
                                                                "text": text, "page_text_hash": digest}))
    return legacy.Retrieval(packets=[item], entity_review_labels=base.entity_review_labels)


def verify(value, *, q=None, stable=True, role="fundamental", context=QUOTE):
    return w.verify_claims(value, [p.selected() for p in reply(role, context).packets], stable,
                           query=q or query(), role=role, entity_review_labels=[])


def test_contiguous_header_year_unit_and_amount_keep_exact_citation_offsets():
    accepted, rejected = verify(draft())
    assert len(accepted) == 1 and not rejected
    citation = accepted[0]["citation"]
    page = reply().packets[0].page
    assert page.text[citation["start"]:citation["end"]] == QUOTE
    assert citation["page_text_hash"] == page.text_hash
    assert accepted[0]["verification"]["financial_qualifiers"]["year_column_amount_alignment"] == "not_assessed"


@pytest.mark.parametrize("quote,statement,reason", [
    ("Đơn vị VND\nDoanh thu 100 VND.", "Doanh thu đạt 100 VND.", "requested_year_missing_from_quote"),
    ("Năm 2023\nĐơn vị VND\nDoanh thu 100 VND.", "Doanh thu năm 2023 đạt 100 VND.", "requested_year_missing_from_quote"),
    ("Năm 2024\nDoanh thu 100.", "Doanh thu năm 2024 đạt 100.", "missing_or_ambiguous_quote_unit"),
    ("Năm 2024\nĐơn vị triệu VND\nDoanh thu 100.", STATEMENT, "statement_unit_not_supported_by_quote"),
    (QUOTE, "Doanh thu năm 2024 đạt 100 triệu VND.", "statement_unit_not_supported_by_quote"),
    ("Năm 2024 VND và triệu VND\nDoanh thu 100.", STATEMENT, "missing_or_ambiguous_quote_unit"),
    ("Năm 2024\nDoanh thu 100 USD.", "Doanh thu năm 2024 đạt 100 USD.", "unsupported_currency_or_percent"),
    ("Năm 2024\nTăng trưởng 100%.", "Tăng trưởng năm 2024 đạt 100%.", "unsupported_currency_or_percent"),
    (QUOTE, "Doanh thu hợp nhất năm 2024 đạt 100 VND.", "statement_scope_not_supported_by_quote"),
    ("Hợp nhất và công ty mẹ\n" + QUOTE, STATEMENT, "statement_scope_not_supported_by_quote"),
    ("Năm 2024\nCổ đông nhận 100 cổ phiếu.", STATEMENT, "missing_or_ambiguous_quote_unit"),
    ("Mã A2024\nDoanh thu 100 VND.", "Doanh thu đạt 100 VND.", "requested_year_missing_from_quote"),
])
def test_missing_or_conflicting_qualifiers_block_otherwise_literal_claims(quote, statement, reason):
    accepted, rejected = verify(draft(statement, quote), context=quote)
    assert not accepted and reason in rejected[0]["verification"]["block_reasons"]


@pytest.mark.parametrize("unit", ["VND", "đồng", "nghìn VND", "triệu đồng", "tỷ VND", "tỉ đồng"])
def test_supported_scales_are_preserved_without_conversion(unit):
    quote = f"Năm 2024\nĐơn vị {unit}\nDoanh thu 100 {unit}."
    statement = f"Doanh thu năm 2024 đạt 100 {unit}."
    accepted, rejected = verify(draft(statement, quote), context=quote)
    assert accepted and not rejected
    assert accepted[0]["statement"] == statement


@pytest.mark.parametrize("question", ["Doanh thu", "Doanh thu 2023 và 2024", "Doanh thu quý I 2024"])
def test_nonannual_or_ambiguous_question_is_not_silently_assigned_a_year(question):
    accepted, rejected = verify(draft(), q=query(question=question))
    assert not accepted and "single_annual_period_required" in rejected[0]["verification"]["block_reasons"]


@pytest.mark.parametrize("change,reason", [
    ({"statement": "Doanh thu năm 2024 đạt 999 VND."}, "numbers_not_supported_by_quote"),
    ({"quote": "Năm 2024 Đơn vị VND Doanh thu 999 VND."}, "quote_not_found"),
    ({"insufficient_evidence": True}, "model_abstained"),
    ({"stable": False}, "model_digest_changed"),
])
def test_qualified_prompt_never_weakens_original_verifier(change, reason):
    change = dict(change)
    stable = change.pop("stable", True)
    accepted, rejected = verify(draft(**change), stable=stable)
    assert not accepted and reason in rejected[0]["verification"]["block_reasons"]


def test_financial_multiple_claims_are_blocked_without_retry_or_best_claim_selection():
    value = draft()
    value = value.model_copy(update={"claims": [*value.claims, *value.claims]})
    accepted, rejected = verify(value)
    assert not accepted and len(rejected) == 2
    assert all("financial_claim_budget_exceeded" in r["verification"]["block_reasons"] for r in rejected)


def test_prompt_is_role_scoped_and_does_not_leak_outside_selected_span():
    messages = w.worker_messages(query(), "fundamental", reply())
    assert "EVALUATOR-ONLY" not in json.dumps(messages)
    assert json.loads(messages[1]["content"])["financial_constraints"]["requested_year"] == "2024"
    assert "LIỀN MẠCH" in messages[0]["content"]
    assert w.worker_messages(query(), "news", reply("news")) == legacy.worker_messages(query(), "news", reply("news"))


def test_news_uses_unchanged_verifier_without_fabricating_monetary_qualifiers():
    value = draft(statement="FPT có thông tin mới.", quote="FPT có thông tin mới.",
                  claims=[{"evidence_id": "S1", "statement": "FPT có thông tin mới.",
                           "quote": "FPT có thông tin mới.", "extracted_numbers": []}])
    accepted, _ = verify(value, role="news", context="FPT có thông tin mới.")
    assert accepted and "financial_qualifiers" not in accepted[0]["verification"]


class Transport(BaseTransport):
    def __call__(self, url, payload, timeout):
        if url.endswith("/chat"):
            value = {"done": True, "done_reason": "stop", "message": {"content": draft().model_dump_json()}}
            return HttpReply(200, json.dumps(value).encode(), {})
        return super().__call__(url, payload, timeout)


def fixture_run(root, *, transport=None, retriever=reply, q=None):
    resources(root)
    return runner.run(root, q or query(), config().model_dump_json().encode(), retriever=retriever,
                      adapter=OllamaAdapter(runner.LLM, transport=transport or Transport()))


def test_new_core_executes_qualifier_checks_and_saved_raw_output_replays(tmp_path):
    folder, result = fixture_run(tmp_path)
    assert len(result["claims"]) == 2 and result["protocol"] == w.PROTOCOL
    assert runner.replay(tmp_path, folder) == result
    request = json.loads((folder / "generation-fundamental/attempt-01/request.json").read_bytes())
    assert "financial_constraints" in request["messages"][1]["content"]
    assert result["semantic_support"] == "not_assessed" and not result["research_result"]


def test_strict_empty_evidence_never_calls_adapter_and_replays(tmp_path):
    def empty(role):
        return legacy.Retrieval(packets=[], entity_review_labels=reply().entity_review_labels)
    folder, result = fixture_run(tmp_path, q=query(mode="strict_point_in_time", decision_at="2024-12-31T23:59:59+07:00"),
                                 retriever=empty)
    assert result["used_budget"]["generation_calls"] == 0 and not result["claims"]
    assert runner.replay(tmp_path, folder) == result


def test_timeout_halts_following_worker_without_retry_and_replays(tmp_path):
    class Timeout(Transport):
        def __call__(self, url, payload, timeout):
            if url.endswith("/chat"):
                raise TimeoutError("synthetic worker timeout")
            return super().__call__(url, payload, timeout)
    folder, result = fixture_run(tmp_path, transport=Timeout())
    assert result["used_budget"]["generation_calls"] == 1 and result["memos"][1]["status"] == "skipped_runtime"
    assert runner.replay(tmp_path, folder) == result


@pytest.mark.parametrize("name", ["generation-fundamental/attempt-01/response.raw", "workflow_core.py"])
def test_resealed_raw_or_code_tamper_is_refused(tmp_path, name):
    folder, _ = fixture_run(tmp_path)
    path = folder / name
    path.write_bytes(path.read_bytes().replace(b"100", b"999") + b" ")
    runner.seal(folder)
    with pytest.raises(ValueError):
        runner.replay(tmp_path, folder)


def test_config_cannot_weaken_claim_limit_or_qualification_policy():
    with pytest.raises(ValueError):
        config(financial_claim_limit=3)
    with pytest.raises(ValueError):
        config(financial_qualification="metadata_fallback")


def test_query_scope_requires_matching_quote_scope():
    accepted, rejected = verify(draft(), q=query(question="Doanh thu hợp nhất 2024"))
    assert not accepted and "statement_scope_not_supported_by_quote" in rejected[0]["verification"]["block_reasons"]
    quote = "Hợp nhất\n" + QUOTE
    assert verify(draft(quote=quote), q=query(question="Doanh thu hợp nhất 2024"), context=quote)[0]
