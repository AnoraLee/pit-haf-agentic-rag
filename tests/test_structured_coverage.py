"""Coverage diagnostics must not invent questions, human labels or model calls."""

import copy
import json
from pathlib import Path

import pytest
from test_structured_worker import source_run

from pit_haf.agents import workflow
from pit_haf.data import pdf_text
from pit_haf.data.catalog import build_catalog
from pit_haf.data.hub import file_sha
from pit_haf.data.snapshots import SnapshotStore
from pit_haf.llm.ollama import OllamaAdapter, write_json
from pit_haf.research import structured_coverage as coverage
from pit_haf.research import structured_worker

ROOT = Path(__file__).resolve().parents[1]


def case(question="Lợi nhuận sau thuế năm 2024", **changes):
    return {
        "case_id": "dev01-FPT-income",
        "ticker": "FPT",
        "question": question,
        "pack_reporting_period": "2024",
        **changes,
    }


def index_for(rows):
    return {
        "cases": len(rows),
        "index": [
            {
                **c,
                "retrieval_scope": {
                    "ticker": c["ticker"],
                    "reporting_period": c["pack_reporting_period"],
                },
                "references": [{"answer": "THIS MUST NEVER ENTER THE RETRIEVER"}],
                "query": "DIFFERENT FIXED SEARCH QUERY, NOT THE USER QUESTION",
            }
            for c in rows
        ],
        "snapshot": "outputs/milestone-1/data-pilot/fixture/summary.json",
        "summary_sha256": "b" * 64,
        "catalog_sha256": "c" * 64,
    }


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    source = source_run(tmp_path)
    reply = workflow.Retrieval.model_validate(
        json.loads((source / "retrieval-fundamental.json").read_bytes())["reply"]
    )
    for p in coverage.DEPENDENCIES:
        (tmp_path / p).write_bytes((ROOT / p).read_bytes())
    index = index_for([case(), case("Nguồn nêu tài sản gì?", case_id="dev01-FPT-assets")])
    index_path = tmp_path / "data/development/v0.2/case_index.json"
    index_path.parent.mkdir(parents=True)
    write_json(index_path, index)
    config = json.loads((ROOT / coverage.PROFILE).read_bytes())
    config["case_index_sha256"] = file_sha(index_path)
    config_path = tmp_path / coverage.PROFILE
    write_json(config_path, config)
    monkeypatch.setattr(
        OllamaAdapter, "extract", lambda *a, **k: pytest.fail("Coverage called LLM")
    )
    seen = []

    def factory(query):
        def retrieve(role):
            seen.append(query.model_dump())
            assert role == "fundamental" and "THIS MUST NEVER" not in query.question
            return (
                workflow.Retrieval(packets=[], entity_review_labels=reply.entity_review_labels)
                if query.mode == "strict_point_in_time"
                else reply
            )

        return retrieve

    return tmp_path, factory, seen


def test_case_projection_excludes_references_query_answers_and_keeps_original_wording():
    rows = [case()]
    index = index_for(rows)
    assert coverage.cases_from(index, 24) == rows
    index["index"][0]["references"] = object()
    index["index"][0]["query"] = object()
    assert coverage.cases_from(index, 24) == rows


@pytest.mark.parametrize("change", ["duplicate", "count", "over_budget", "period", "ticker"])
def test_invalid_case_metadata_rejected_before_retrieval(change):
    index = index_for([case()])
    if change == "duplicate":
        index["index"] *= 2
        index["cases"] = 2
    elif change == "count":
        index["cases"] = 2
    elif change == "over_budget":
        index["index"] *= 25
        index["cases"] = 25
    elif change == "period":
        index["index"][0]["retrieval_scope"]["reporting_period"] = "2024-Q1"
    else:
        index["index"][0]["retrieval_scope"]["ticker"] = "HPG"
    with pytest.raises(ValueError):
        coverage.cases_from(index, 24)


def test_query_forms_are_explicit_and_cutoff_is_timezone_aware():
    config = coverage.config_from((ROOT / coverage.PROFILE).read_bytes())
    c = case("Nguồn nêu kế hoạch gì?")
    original = coverage.query_for(c, "original", "exploratory_current", config)
    augmented = coverage.query_for(c, "explicit_pack_period", "strict_point_in_time", config)
    assert original.question == c["question"] and original.decision_at is None
    assert augmented.question == c["question"] + "\nPhạm vi tài liệu: báo cáo năm 2024."
    assert workflow.instant(augmented.decision_at).isoformat() == "2024-12-31T16:59:59+00:00"
    assert c["question"] == "Nguồn nêu kế hoạch gì?"


def test_prepare_and_full_raw_ranking_context_replay_without_model_or_gold(runtime):
    root, factory, seen = runtime
    before = file_sha(root / "data/cache/evidence/registry.sqlite3")
    path, result = coverage.build(root, test_fixture=True, retrieve=factory)
    assert result["rows"] == 8 and result["generation_calls"] == 0
    assert result["verified_facts"] == [] and result["semantic_accuracy"] is None
    assert result["selection_performed"] is False and result["independent_gold"] is False
    assert result["groups"][0]["statuses"]["unsupported_question"] == 1
    assert result["groups"][1]["statuses"] == {"no_passages": 1, "unsupported_question": 1}
    assert (path / "case-001/retrieval.json").exists()
    assert not (path / "case-002/retrieval.json").exists()
    assert (path / "case-001/table-01.json").exists()
    archive_before = coverage.files(path)
    assert coverage.replay(root, path, retrieve=factory) == result
    assert archive_before == coverage.files(path)
    assert file_sha(root / "data/cache/evidence/registry.sqlite3") == before
    assert all("THIS MUST NEVER" not in r["question"] for r in seen)
    assert not (root / "outputs/table-reviews").exists()
    assert not (root / "outputs/ocr-reviews").exists()


@pytest.mark.parametrize("target", ["result", "context", "retrieval", "extra", "query"])
def test_self_resealed_tampering_cannot_change_coverage(runtime, target):
    root, factory, _ = runtime
    path, _ = coverage.build(root, test_fixture=True, retrieve=factory)
    if target == "extra":
        write_json(path / "generation-fundamental.json", {"fake": True})
    elif target == "result":
        value = json.loads((path / "result.json").read_bytes())
        value["verified_facts"] = [{"invented": True}]
        write_json(path / "result.json", value)
    elif target == "query":
        value = json.loads((path / "case-001/result.json").read_bytes())
        value["query"]["question"] = "Doanh thu 2024"
        write_json(path / "case-001/result.json", value)
    elif target == "context":
        value = json.loads((path / "case-001/context.json").read_bytes())
        value.append({"fake": True})
        write_json(path / "case-001/context.json", value)
    else:
        value = json.loads((path / "case-001/retrieval.json").read_bytes())
        value["packets"][0]["source"]["title"] = "Forged source"
        write_json(path / "case-001/retrieval.json", value)
    coverage.seal(path)
    with pytest.raises(ValueError, match="differs|artifact"):
        coverage.replay(root, path, retrieve=factory)


def test_failure_is_counted_and_retained_instead_of_dropped_or_retried(runtime):
    root, _, seen = runtime

    def factory(query):
        def retrieve(role):
            seen.append(query.question)
            raise OSError("synthetic retrieval failure")

        return retrieve

    path, result = coverage.build(root, test_fixture=True, retrieve=factory)
    assert len(seen) == 6
    assert result["groups"][0]["statuses"] == {"failed_retrieval": 1, "unsupported_question": 1}
    assert (
        json.loads((path / "case-001/result.json").read_bytes())["error"]
        == "synthetic retrieval failure"
    )
    assert coverage.replay(root, path, retrieve=factory) == result


def test_production_rejects_test_injection_and_changed_case_index_before_output(runtime):
    root, factory, _ = runtime
    with pytest.raises(ValueError, match="test fixture"):
        coverage.build(root, retrieve=factory)
    with (root / "data/development/v0.2/case_index.json").open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="checksum"):
        coverage.build(root, test_fixture=True, retrieve=factory)
    assert not (root / "outputs/structured-coverage").exists()


def test_strict_allowlist_cannot_be_bypassed_by_injected_packets(runtime):
    root, factory, _ = runtime
    config = coverage.config_from((root / coverage.PROFILE).read_bytes())
    q = coverage.query_for(case(), "original", "strict_point_in_time", config, test_fixture=True)
    provider = factory(q.model_copy(update={"mode": "exploratory_current", "decision_at": None}))
    reply = provider("fundamental")
    q = q.model_copy(update={"mode": "exploratory_current", "decision_at": None})
    folder = root / "outputs/allowlist-probe"
    folder.mkdir()
    row = coverage.prepare_one(
        root,
        folder,
        q,
        coverage.workflow_retrieval.load_policy(
            (root / coverage.workflow_retrieval.PROFILE).read_bytes()
        ),
        structured_worker.parent.workflow.Config.model_validate_json(
            (root / "configs/qualified_workflow_v0_1.json").read_bytes()
        ),
        structured_worker.core.Config.model_validate_json(
            (root / structured_worker.PROFILE).read_bytes()
        ),
        set(),
        None,
        {},
        retrieve=lambda role: reply,
    )
    assert row["status"] == "failed_retrieval" and "allowlist" in row["error"]
    assert not (folder / "retrieval.json").exists()


@pytest.mark.parametrize("relative", ["../outside", "C:/outside", "/outside", "outputs/../outside"])
def test_dependencies_stay_within_workspace(tmp_path, relative):
    with pytest.raises(ValueError):
        coverage.local_path(tmp_path.resolve(), relative)


def test_fixed_budgets_and_both_query_forms_cannot_be_silently_changed():
    raw = json.loads((ROOT / coverage.PROFILE).read_bytes())
    for key, value in [
        ("max_generation_calls", 1),
        ("max_cases", 25),
        ("query_forms", ["explicit_pack_period"]),
        ("modes", ["exploratory_current"]),
    ]:
        changed = copy.deepcopy(raw)
        changed[key] = value
        with pytest.raises(ValueError):
            coverage.config_from(json.dumps(changed).encode())


def test_pinned_production_retriever_replays_ranking_and_raw_pdf_without_latest_selection(runtime):
    root, factory, _ = runtime
    config_path = root / coverage.PROFILE
    config = json.loads(config_path.read_bytes())
    index_path = root / config["case_index"]
    index = json.loads(index_path.read_bytes())
    q = coverage.query_for(
        case(),
        "original",
        "exploratory_current",
        coverage.config_from(config_path.read_bytes()),
        test_fixture=True,
    )
    packet = factory(q)("fundamental").packets[0]
    # The catalog contract requires this tag; this isolated synthetic run stays test_fixture.
    packet = packet.model_copy(
        update={
            "source": packet.source.model_copy(update={"data_kind": "real_document"}),
            "page": packet.page.model_copy(update={"data_kind": "real_document"}),
        }
    )
    store = SnapshotStore(root / "data/cache/evidence")
    store.register(packet.source)
    folder = root / "outputs/milestone-1/data-pilot/fixture"
    folder.mkdir(parents=True)
    (folder / "pages.jsonl").write_text(packet.page.model_dump_json() + "\n", encoding="utf-8")
    write_json(
        folder / "summary.json",
        {
            "documents": [
                {
                    "version_id": packet.source.version_id,
                    "record_id": packet.source.record_id,
                    "status": "extracted",
                    "pages": 1,
                    "text_pages": 1,
                }
            ],
            "page_count": 1,
            "pages_sha256": file_sha(folder / "pages.jsonl"),
        },
    )
    write_json(
        folder / "catalog.json",
        build_catalog(folder / "summary.json", store=store, output=folder / "catalog.sqlite3"),
    )
    index["summary_sha256"] = file_sha(folder / "summary.json")
    index["catalog_sha256"] = file_sha(folder / "catalog.sqlite3")
    write_json(index_path, index)
    config["case_index_sha256"] = file_sha(index_path)
    write_json(config_path, config)
    # A newer, invalid catalog is deliberately present. Selection must use the pinned pack.
    newer = root / "outputs/milestone-1/data-pilot/newer"
    newer.mkdir()
    write_json(newer / "summary.json", {"invalid": True})
    path, result = coverage.build(root, test_fixture=True)
    ranking = path / "case-001/ranking-fundamental-evaluator-only.json"
    assert ranking.exists()
    assert result["groups"][0]["statuses"] == {"candidates_prepared": 1, "unsupported_question": 1}
    assert coverage.replay(root, path) == result
    trace = json.loads(ranking.read_bytes())
    trace["document_selection"]["selected"]["pages"] = 300
    write_json(ranking, trace)
    coverage.seal(path)
    with pytest.raises(ValueError, match="Recomputed"):
        coverage.replay(root, path)


def test_cache_uses_raw_bytes_and_page_selection_and_returns_fresh_lists(monkeypatch):
    original = pdf_text.extract_text_pages
    calls = []

    def parse(payload, digest, *, max_pages, numbers):
        calls.append((payload, digest, max_pages, numbers))
        return [(1, "synthetic")]

    monkeypatch.setattr(pdf_text, "extract_text_pages", parse)
    with coverage.bounded_pdf_cache():
        a = pdf_text.extract_text_pages(b"one", "hash", max_pages=400)
        a.clear()
        assert pdf_text.extract_text_pages(b"one", "hash", max_pages=400) == [(1, "synthetic")]
        pdf_text.extract_text_pages(b"different bytes", "hash", max_pages=400)
        pdf_text.extract_text_pages(b"one", "hash", max_pages=400, numbers=[2])
        assert len(calls) == 3
        with pytest.raises(ValueError, match="400-page"):
            pdf_text.extract_text_pages(b"one", "hash", max_pages=401)
    assert pdf_text.extract_text_pages is parse
    monkeypatch.setattr(pdf_text, "extract_text_pages", original)


def test_cache_restores_function_and_lock_after_failure():
    original = pdf_text.extract_text_pages
    with pytest.raises(OSError):
        with coverage.bounded_pdf_cache():
            with pytest.raises(RuntimeError, match="already active"):
                with coverage.bounded_pdf_cache():
                    pytest.fail("Nested cache allowed")
            raise OSError("synthetic failure")
    assert pdf_text.extract_text_pages is original
    with coverage.bounded_pdf_cache():
        assert pdf_text.extract_text_pages is not original
    assert pdf_text.extract_text_pages is original
