"""Synthetic readability and source-isolation checks; never financial gold labels."""

import io
import json
import sqlite3
from pathlib import Path

import pytest
from pypdf import PdfWriter
from test_table_evidence import synthetic_pdf

from pit_haf.data import readable_documents as d
from pit_haf.data.retrieval_scope import resolve_scope
from pit_haf.llm.ollama import sha256
from pit_haf.ui.workspace import Corpus

ROOT = Path(__file__).resolve().parents[1]


def policy():
    return d.Policy.model_validate_json((ROOT / d.PROFILE).read_bytes())


def blank_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=600, height=800)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("count", [1, 2, 4, 5, 40, 400])
def test_evenly_spaced_samples_cover_edges_without_query_or_page_hints(count):
    pages = d.sample_pages(count)
    assert pages[0] == 1 and pages[-1] == count
    assert len(pages) == min(count, 5) and pages == sorted(set(pages))
    assert all(1 <= p <= count for p in pages)


@pytest.mark.parametrize("count", [0, 401, True])
def test_sample_page_budget_rejects_invalid_physical_counts(count):
    with pytest.raises(ValueError):
        d.sample_pages(count)


def test_raw_probe_counts_readable_samples_and_does_not_invent_ocr_text():
    raw = synthetic_pdf(rows=3)
    result = d.probe_bytes(raw, sha256(raw), 1, policy())
    assert result["readable"] and result["required_readable_samples"] == 1
    assert result["samples"][0]["alphanumeric_characters"] >= 80
    raw = blank_pdf()
    empty = d.probe_bytes(raw, sha256(raw), 1, policy())
    assert not empty["readable"] and empty["samples"][0]["alphanumeric_characters"] == 0
    assert empty["ocr_performed"] is False


@pytest.mark.parametrize("change", ["hash", "page_count"])
def test_probe_requires_raw_hash_and_exact_catalog_page_count(change):
    raw = synthetic_pdf(rows=3)
    with pytest.raises(ValueError):
        d.probe_bytes(
            raw,
            "a" * 64 if change == "hash" else sha256(raw),
            2 if change == "page_count" else 1,
            policy(),
        )


class FakeCatalog:
    def __init__(self, root, items):
        self.path = root / "catalog.sqlite3"
        self.store = object()
        with sqlite3.connect(self.path) as db:
            db.execute(
                "CREATE TABLE documents(version_id TEXT,pages INTEGER,metadata_json TEXT,ticker TEXT,kind TEXT,scope TEXT)"
            )
            for version, ticker, year, pages in items:
                metadata = {
                    "title": "Báo cáo tài chính",
                    "media_type": "application/pdf",
                    "reporting_period": year,
                    "document_type": "financial_statement",
                    "content_hash": version,
                }
                db.execute(
                    "INSERT INTO documents VALUES (?,?,?,?,?,?)",
                    (
                        version,
                        pages,
                        json.dumps(metadata),
                        ticker,
                        "financial_statement",
                        "unknown",
                    ),
                )

    def connect(self):
        return sqlite3.connect(self.path)


class FakeCache:
    def __init__(self, readable=(), fail=False):
        self.readable, self.fail, self.calls = readable, fail, []

    def probe(self, store, digest, pages, policy):
        self.calls.append(digest)
        if self.fail:
            raise ValueError("synthetic raw checksum mismatch")
        return {
            "content_hash": digest,
            "readable": digest in self.readable,
            "samples": [{"page": p} for p in d.sample_pages(pages)],
        }


def test_scope_and_allowlist_exclude_other_issuer_period_and_future_before_probing(tmp_path):
    cat = FakeCatalog(
        tmp_path,
        [
            ("wrong-issuer", "HPG", "2024", 40),
            ("wrong-period", "FPT", "2023", 40),
            ("future", "FPT", "2024", 40),
            ("allowed", "FPT", "2024", 40),
        ],
    )
    cache = FakeCache(["allowed"])
    scope, trace = d.choose_scope(
        cat,
        resolve_scope("Lợi nhuận 2024", "FPT"),
        {"allowed", "wrong-issuer", "wrong-period"},
        policy(),
        cache,
    )
    assert scope.version_id == "allowed" and cache.calls == ["allowed"]
    assert trace["probe_page_reads"] == 5


def test_first_readable_candidate_stops_without_scoring_answers_or_changing_metadata_order(
    tmp_path,
):
    cat = FakeCatalog(
        tmp_path, [("a", "FPT", "2024", 40), ("b", "FPT", "2024", 40), ("c", "FPT", "2024", 40)]
    )
    cache = FakeCache(["b", "c"])
    scope, trace = d.choose_scope(
        cat, resolve_scope("Doanh thu 2024", "FPT"), None, policy(), cache
    )
    assert scope.version_id == "b" and cache.calls == ["a", "b"]
    again = FakeCache(["b", "c"])
    other, other_trace = d.choose_scope(
        cat, resolve_scope("Tài sản 2024", "FPT"), None, policy(), again
    )
    assert other == scope and other_trace == trace


def test_document_and_probe_budgets_stop_before_fourth_candidate(tmp_path):
    cat = FakeCatalog(tmp_path, [(x, "FPT", "2024", 40) for x in "abcd"])
    cache = FakeCache(["d"])
    scope, trace = d.choose_scope(
        cat, resolve_scope("Lợi nhuận 2024", "FPT"), None, policy(), cache
    )
    assert scope is None and cache.calls == ["a", "b", "c"]
    assert (
        trace["probe_page_reads"] == 15 and trace["stop_reason"] == "no_readable_sampled_document"
    )


def test_over_budget_pdf_and_empty_gateway_are_never_probed(tmp_path, monkeypatch):
    cat = FakeCatalog(tmp_path, [("too-big", "FPT", "2024", 401)])
    cache = FakeCache(["too-big"])
    scope, trace = d.choose_scope(
        cat, resolve_scope("Lợi nhuận 2024", "FPT"), None, policy(), cache
    )
    assert scope is None and not cache.calls and trace["excluded_invalid_or_over_budget"] == 1
    monkeypatch.setattr(cat, "connect", lambda: pytest.fail("Empty gateway opened catalog"))
    scope, trace = d.choose_scope(
        cat, resolve_scope("Lợi nhuận 2024", "FPT"), set(), policy(), cache
    )
    assert scope is None and trace["stop_reason"] == "empty_gateway_allowlist"


def test_integrity_error_is_not_used_as_an_excuse_to_try_other_pdf(tmp_path):
    cat = FakeCatalog(tmp_path, [("a", "FPT", "2024", 40), ("b", "FPT", "2024", 40)])
    cache = FakeCache(["b"], fail=True)
    with pytest.raises(ValueError, match="checksum"):
        d.choose_scope(cat, resolve_scope("Lợi nhuận 2024", "FPT"), None, policy(), cache)
    assert cache.calls == ["a"]


def test_probe_cache_rechecks_blob_on_hits_and_does_not_expose_mutable_state():
    raw = synthetic_pdf(rows=3)

    class Store:
        reads = 0

        def read_blob(self, digest):
            self.reads += 1
            if self.reads == 3:
                raise ValueError("synthetic changed raw blob")
            assert digest == sha256(raw)
            return raw

    store, cache = Store(), d.ProbeCache()
    first = cache.probe(store, sha256(raw), 1, policy())
    first["samples"].clear()
    assert cache.probe(store, sha256(raw), 1, policy())["samples"]
    with pytest.raises(ValueError, match="changed raw"):
        cache.probe(store, sha256(raw), 1, policy())


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_documents_probed", 4),
        ("min_alphanumeric_characters", 1),
        ("max_cached_probes", 100),
        ("ocr_performed", True),
    ],
)
def test_policy_thresholds_and_budgets_require_a_new_version(field, value):
    value_dict = policy().model_dump()
    value_dict[field] = value
    with pytest.raises(ValueError):
        d.Policy.model_validate(value_dict)


def test_empty_downstream_context_does_not_trigger_another_document_attempt(tmp_path, monkeypatch):
    from test_agent_workflow import config, query

    cat = FakeCatalog(tmp_path, [("a", "FPT", "2024", 40), ("b", "FPT", "2024", 40)])
    cache = FakeCache(["a", "b"])
    monkeypatch.setattr(
        d.pdf_text,
        "search_annual_pdf_text",
        lambda *a, **kw: (Corpus(snapshot="synthetic"), [], {"stop_reason": "synthetic_no_hits"}),
    )
    entity = d.legacy.load_policy((ROOT / d.legacy.PROFILE).read_bytes())
    provider = d.Retriever(
        tmp_path, query(), config(), tmp_path, entity, None, cat, {}, policy(), cache
    )
    assert provider("fundamental").packets == []
    assert cache.calls == ["a"]
    trace = json.loads((tmp_path / "ranking-fundamental-evaluator-only.json").read_bytes())
    assert trace["document_selection"]["selected"]["version_id"] == "a"


def test_probe_cache_evicts_oldest_entry_at_nine_counts_only(monkeypatch):
    class Store:
        def read_blob(self, digest):
            return digest.encode()

    calls = []

    def probe(raw, digest, pages, policy):
        calls.append(digest)
        return {"content_hash": digest, "samples": []}

    monkeypatch.setattr(d, "probe_bytes", probe)
    cache = d.ProbeCache()
    for i in range(10):
        cache.probe(Store(), str(i), 1, policy())
    assert len(cache.rows) == 9
    cache.probe(Store(), "0", 1, policy())
    assert len(calls) == 11 and len(cache.rows) == 9
