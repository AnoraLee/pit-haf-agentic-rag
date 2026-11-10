"""Regression coverage for scoped retrieval, observed-name rejection and offline replay."""

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_agent_workflow import Transport, attempt, config, draft, packet, query
from test_pdf_text import pdf_catalog  # noqa: F401
from test_table_evidence import runtime, synthetic_pdf  # noqa: F401

from pit_haf.agents import workflow as w
from pit_haf.data import workflow_retrieval as r
from pit_haf.llm.ollama import OllamaAdapter, sha256
from pit_haf.research import scoped_agent_workflow as runner
from pit_haf.ui.workspace import Corpus, Passage

ROOT = Path(__file__).resolve().parents[1]


def policy():
    return r.load_policy((ROOT / r.PROFILE).read_bytes())


def resources(root):
    for name in [r.PROFILE, *r.DEPENDENCIES]:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())


def reply(role="fundamental", **source_updates):
    item = packet(role)
    identity = {k: v for k, v in source_updates.items() if k in {"ticker", "related_tickers"}}
    item = item.model_copy(update={
        "source": item.source.model_copy(update={"title": "FPT fixture", "reporting_period": "2024", **source_updates}),
        "page": item.page.model_copy(update=identity),
        "passage": item.passage.model_copy(update={k: v for k, v in identity.items() if k == "ticker"}),
    })
    return w.Retrieval(packets=[item], entity_review_labels=r.labels(policy(), "FPT"))


@pytest.mark.parametrize("name", ["FPT Retail", "FPT Shop", "FRT", "Long Châu", "LONG CHAU"])
def test_known_related_entity_in_title_or_span_is_blocked(name):
    source = reply("news").packets[0].source
    assert r.entity_check(policy(), "FPT", "news", source, "Tin về " + name) == "observed_entity_requires_review"
    source = source.model_copy(update={"title": name + " tăng trưởng"})
    assert r.entity_check(policy(), "FPT", "news", source, "Doanh thu năm 2024") == "observed_entity_requires_review"


@pytest.mark.parametrize("ticker,title,expected", [
    ("FPT", "LPBank tài trợ giải bóng đá", "requested_entity_name_missing"),
    ("FRT", "FPT tăng doanh thu", "primary_ticker_mismatch"),
    ("FPT", "FPT Retail", "observed_entity_requires_review"),
    ("FPT", "FPT tăng trưởng", None),
    ("FPT", "AFPT tăng trưởng", "requested_entity_name_missing"),
])
def test_related_ticker_and_partial_alias_are_not_positive_subject_proof(ticker, title, expected):
    source = reply("news", ticker=ticker, title=title).packets[0].source
    assert r.entity_check(policy(), "FPT", "news", source, "Doanh thu doanh nghiệp") == expected


def test_existing_vcb_observed_names_remain_blocked_and_unknown_issuer_has_no_fallback():
    source = reply("news", ticker="VCB", title="VCBS công bố kết quả").packets[0].source
    assert r.entity_check(policy(), "VCB", "news", source, "Vietcombank") == "observed_entity_requires_review"
    source = source.model_copy(update={"ticker": "ABC"})
    assert r.entity_check(policy(), "ABC", "news", source, "ABC") == "entity_profile_missing"


def test_news_scope_filters_primary_issuer_and_kind_before_search():
    scope = r.NewsScope(ticker="FPT", source_policy="all_linked")
    where, params = scope.sql()
    assert "d.ticker=?" in where and "d.kind IN" in where and params.count("FPT") == 2
    assert scope.matches(reply("news").packets[0].source)
    assert not scope.matches(reply("news", ticker="FRT", related_tickers=("FPT",)).packets[0].source)
    assert not scope.matches(reply().packets[0].source)


def test_review_labels_cannot_be_removed_before_worker_and_claim_text_is_checked():
    item = reply()
    with pytest.raises(ValueError, match="captured policy"):
        r.guard_reply(query(), "fundamental", item.model_copy(update={"entity_review_labels": []}), policy())
    checked = r.guard_reply(query(), "fundamental", item, policy())
    result = w.execute(query(), config(roles=["fundamental"]), lambda role: checked,
                       lambda *args: attempt(draft=draft(statement="FPT Retail đạt 100 tỷ đồng.")))
    assert not result["claims"]
    assert "named_entity_requires_review" in result["memos"][0]["rejected_claims"][0]["verification"]["block_reasons"]


def test_wrong_reporting_year_is_rejected_before_worker():
    with pytest.raises(ValueError, match="issuer/period"):
        r.guard_reply(query(), "fundamental", reply(reporting_period="2023"), policy())


@pytest.mark.parametrize("strict,unknown", [(True, False), (False, True)])
def test_empty_gateway_or_unknown_entity_never_opens_catalog_or_model(tmp_path, monkeypatch, strict, unknown):
    q = query(**({"ticker": "ABC"} if unknown else {}))
    monkeypatch.setattr(r.reports, "retrieval_access", lambda *args: (set() if strict else None, {}))
    monkeypatch.setattr(r.catalog, "Catalog", lambda *args: pytest.fail("Must not open catalog"))
    provider = r.Retriever(tmp_path, q, config(), tmp_path, policy())
    result = w.execute(q, config(), provider, lambda *args: pytest.fail("Must not call model"))
    assert result["used_budget"]["generation_calls"] == 0 and not result["claims"]
    assert provider.binding is None


def test_financial_uses_year_gated_pdf_backend_and_news_exclusions_precede_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(r.reports, "retrieval_access", lambda *args: (None, {}))
    provider = r.Retriever(tmp_path, query(), config(), tmp_path, policy())
    item = reply().packets[0]
    hit = Passage(**item.passage.model_dump())
    data = Corpus(snapshot="fixture", versions=(item.source,), pages=(item.page,))
    calls = []

    def financial(catalog, question, *, scope, allowed_versions):
        assert scope.reporting_period == "2024" and scope.source_policy == "issuer_reports"
        calls.append("year_gated_pdf")
        return data, [hit], {"fixture": True}

    def select(data, hits, ticker, **kwargs):
        return [{"evidence_id": "S1", "source": item.source.model_dump(mode="json"), "passage": asdict(h)} for h in hits]

    provider.catalog = SimpleNamespace(search=lambda *args, **kwargs: pytest.fail("No lexical financial fallback"))
    monkeypatch.setattr(r, "choose_financial_scope", lambda catalog, scope, allowed: (scope, {"fixture": True}))
    monkeypatch.setattr(r.pdf_text, "search_annual_pdf_text", financial)
    monkeypatch.setattr(r.reports, "select_context", select)
    assert len(provider("fundamental").packets) == 1 and calls == ["year_gated_pdf"]
    excluded = reply("news", title="FPT Retail tăng trưởng").packets[0]
    news_data = Corpus(snapshot="fixture", versions=(excluded.source,), pages=(excluded.page,))
    provider.catalog = SimpleNamespace(search=lambda *args, **kwargs: (news_data, [Passage(**excluded.passage.model_dump())]))
    assert not provider("news").packets
    trace = json.loads((tmp_path / "ranking-news-evaluator-only.json").read_bytes())
    assert trace["excluded"][0]["reason"] == "observed_entity_requires_review"


def fixture_run(root, retriever=reply):
    resources(root)
    return runner.run(root, query(), config().model_dump_json().encode(), retriever=retriever,
                      adapter=OllamaAdapter(runner.LLM, transport=Transport()))


def test_saved_two_worker_output_replays_offline_with_policy_and_source_snapshots(tmp_path):
    folder, result = fixture_run(tmp_path)
    assert result["used_budget"]["generation_calls"] == 2
    assert runner.replay(tmp_path, folder) == result
    assert (folder / "pdf_text.py").exists() and (folder / "workflow_retrieval.py").exists()
    assert not (tmp_path / "outputs/table-reviews/reviews.sqlite3").exists()


def test_related_company_packet_is_rejected_before_model_and_failure_replays(tmp_path):
    folder, result = fixture_run(tmp_path, lambda role: reply(role, title="FPT Retail"))
    assert result["used_budget"]["generation_calls"] == 0 and not result["claims"]
    assert all(m["status"] == "failed" for m in result["memos"][:2])
    assert runner.replay(tmp_path, folder) == result


@pytest.mark.parametrize("name", r.DEPENDENCIES)
def test_changed_retrieval_dependency_refuses_replay(tmp_path, name):
    folder, _ = fixture_run(tmp_path)
    (tmp_path / name).write_bytes((tmp_path / name).read_bytes() + b"\n")
    with pytest.raises(ValueError, match="dependency/code"):
        runner.replay(tmp_path, folder)


def test_raw_generation_tamper_is_detected_even_after_outer_reseal(tmp_path):
    folder, _ = fixture_run(tmp_path)
    raw = folder / "generation-news/attempt-01/response.raw"
    raw.write_bytes(raw.read_bytes().replace(b"100", b"999"))
    runner.seal(folder)
    with pytest.raises(ValueError):
        runner.replay(tmp_path, folder)


@pytest.mark.parametrize("change", ["none", "forged_text", "news_role", "wrong_year"])
def test_derived_pdf_packet_rechecks_raw_bytes_and_annual_scope(pdf_catalog, change):  # noqa: F811
    q = query(ticker="AAA", question="Lợi nhuận 2024")
    data, hits, _ = r.pdf_text.search_annual_pdf_text(
        pdf_catalog, q.question, scope=r.retrieval_scope.resolve_scope(q.question, q.ticker))
    assert hits
    hit = hits[0]
    page = next(p for p in data.pages if (p.version_id, p.page) == (hit.version_id, hit.page))
    source = next(v for v in data.versions if v.version_id == hit.version_id)
    item = w.Packet(evidence_id="S1", source=source, page=page, passage=w.Span(**asdict(hit)))
    role = "fundamental"
    if change == "forged_text":
        text = page.text + " forged suffix"
        digest = sha256(text.encode())
        item = w.Packet(evidence_id="S1", source=source,
                        page=page.model_copy(update={"text": text, "text_hash": digest}),
                        passage=item.passage.model_copy(update={"page_text_hash": digest}))
    elif change == "news_role":
        role = "news"
    elif change == "wrong_year":
        q = query(ticker="AAA", question="Lợi nhuận 2023")
    if change == "none":
        runner.verify_packet_source(pdf_catalog.root, q, role, item, pdf_catalog)
    else:
        with pytest.raises(ValueError, match="differs from raw|role/year"):
            runner.verify_packet_source(pdf_catalog.root, q, role, item, pdf_catalog)


@pytest.mark.parametrize("updates", [
    {"financial_backend": "lexical"}, {"news_policy": "all_linked"},
    {"financial_document_policy": "unbounded"},
    {"profile_id": "unknown"}, {"unknown": True},
])
def test_profile_rejects_weakened_or_unknown_options(updates):
    with pytest.raises(ValueError):
        r.load_policy(json.dumps({**policy(), **updates}))


@pytest.mark.parametrize("allowed,selected", [(None, "vi"), ({"en"}, "en"), ({"missing"}, None), (set(), None)])
def test_document_budget_selection_is_metadata_only_and_after_period_allowlist(tmp_path, allowed, selected):
    db_path = tmp_path / "metadata.sqlite3"
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE documents(version_id TEXT,pages INTEGER,metadata_json TEXT,ticker TEXT,kind TEXT)")
        for version, title, period in [("en", "FPT annual report", "2024"),
                                       ("vi", "FPT bao cao thuong nien Vietnamese", "2024"),
                                       ("past", "FPT Vietnamese", "2023")]:
            metadata = {"title": title, "media_type": "application/pdf", "reporting_period": period,
                        "document_type": "annual_report"}
            db.execute("INSERT INTO documents VALUES (?,?,?,?,?)", (version, 213, json.dumps(metadata), "FPT", "annual_report"))
    catalog = SimpleNamespace(connect=lambda: sqlite3.connect(db_path))
    scope = r.retrieval_scope.resolve_scope("Doanh thu 2024", "FPT")
    chosen, trace = r.choose_financial_scope(catalog, scope, allowed)
    assert (chosen.version_id if chosen else None) == selected
    assert trace["max_documents"] == 1 and trace["max_pages"] == 400
    if chosen:
        assert chosen.reporting_period == "2024" and trace["selected"]["pages"] == 213
    with pytest.raises(ValueError, match="one explicit"):
        r.choose_financial_scope(catalog, r.retrieval_scope.resolve_scope("Doanh thu", "FPT"), None)
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE documents SET pages=401")
    with pytest.raises(ValueError, match="400-page"):
        r.choose_financial_scope(catalog, scope, None)
