"""Synthetic source views and orchestration/HTTP boundaries; no real model calls."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_structured_worker import fixture_run, source_run

from pit_haf.agents.workflow import Query
from pit_haf.research import structured_analysis as views
from pit_haf.research.structured_worker import base
from pit_haf.ui.api import create_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def saved(tmp_path):
    child, result = fixture_run(tmp_path)
    return tmp_path, child, result


def pipeline_configs(root):
    for name in ["configs/qualified_workflow_v0_1.json", "configs/structured_worker_v0_1.json"]:
        value = json.loads((ROOT / name).read_bytes())
        value["expected_model_digest"] = "a" * 64
        (root / name).write_text(json.dumps(value), encoding="utf-8")


def test_empty_history_does_not_create_output_or_review_storage(tmp_path):
    assert views.history(tmp_path) == []
    assert not (tmp_path / "outputs").exists()


def test_saved_worker_history_detail_five_fields_and_read_only_fact_gate(saved):
    root, child, result = saved
    before = base.file_map(child)
    rows = views.history(root, "FPT")
    assert rows[0]["run_id"] == child.name and rows[0]["kind"] == "worker"
    assert views.history(root, "VCB") == []
    view = views.detail(root, child.name)
    assert view["selected_count"] == 1 and not view["verified_facts"]
    assert view["replay"] == "passed" and view["cells"][0]["model_selected"]
    assert len(view["cells"][0]["citations"]) == 5 and view["sources"][0]["image_url"].startswith(
        "/api/"
    )
    assert before == base.file_map(child)
    assert not (root / "outputs/table-reviews/reviews.sqlite3").exists()
    assert not (root / "outputs/ocr-reviews/reviews.sqlite3").exists()


def test_source_page_image_is_bound_to_replayed_pdf_and_bounds(saved):
    root, child, _ = saved
    assert views.page_image(root, child.name, 1).startswith(b"\x89PNG\r\n\x1a\n")
    for index in [0, 4, -1]:
        with pytest.raises(KeyError):
            views.page_image(root, child.name, index)


@pytest.mark.parametrize("run_id", ["../outside", "bad-id", "20261111T010000Z-zzzzzzzz"])
def test_untrusted_run_ids_never_resolve_files_outside_outputs(tmp_path, run_id):
    with pytest.raises(ValueError):
        views.folder(tmp_path, "worker", run_id)


def test_history_marks_broken_runs_and_detail_refuses_self_resealed_facts(saved):
    root, child, _ = saved
    path = child / "result.json"
    value = json.loads(path.read_bytes())
    value["verified_facts"] = [{"fake": True}]
    path.write_text(json.dumps(value), encoding="utf-8")
    assert views.history(root)[0]["status"] == "integrity_failed"
    base.seal(child)
    with pytest.raises(ValueError):
        views.detail(root, child.name)


def test_complete_pipeline_keeps_source_child_and_total_generation_budget(saved, monkeypatch):
    root, child, result = saved
    pipeline_configs(root)
    source = root / json.loads((child / "manifest.json").read_bytes())["source_workflow"]["path"]
    source_result = json.loads((source / "result.json").read_bytes())
    q = Query.model_validate(source_result["query"])
    monkeypatch.setattr(views.parent, "run", lambda *args: (source, source_result))
    monkeypatch.setattr(views.worker, "run", lambda *args: (child, result))
    journal = views.run(root, q)
    state = views.sealed(journal)
    assert state["generation_calls"] == source_result["used_budget"]["generation_calls"] + 1
    assert state["max_generation_calls"] == 3 and state["status"] == "completed"
    view = views.detail(root, journal.name, "pipeline")
    assert view["selected_count"] == 1 and view["pipeline"]["worker_run_id"] == child.name
    assert len(views.history(root, "FPT")) == 1
    state["query"]["question"] = "Câu hỏi bị đổi năm 2024"
    (journal / "result.json").write_text(json.dumps(state), encoding="utf-8")
    base.seal(journal)
    with pytest.raises(ValueError, match="questions differ"):
        views.detail(root, journal.name, "pipeline")


@pytest.mark.parametrize("unresolved", ["halt_generation", "unverified_results"])
def test_unresolved_parent_stops_before_new_worker_call(saved, monkeypatch, unresolved):
    root, child, _ = saved
    pipeline_configs(root)
    source = root / json.loads((child / "manifest.json").read_bytes())["source_workflow"]["path"]
    value = json.loads((source / "result.json").read_bytes())
    q = Query.model_validate(value["query"])
    if unresolved == "unverified_results":
        value["used_budget"]["unverified_worker_results"] = 1
    else:
        path = source / "worker-fundamental.json"
        attempt = json.loads(path.read_bytes())
        attempt["halt_generation"] = True
        path.write_text(json.dumps(attempt), encoding="utf-8")
        base.seal(source)
    monkeypatch.setattr(views.parent, "run", lambda *args: (source, value))
    monkeypatch.setattr(
        views.worker,
        "run",
        lambda *args: pytest.fail("Unresolved source must not start another generation"),
    )
    journal = views.run(root, q)
    state = views.sealed(journal)
    assert state["status"] == "stopped_source_runtime" and state["worker_run_id"] is None
    assert state["source_workflow_id"] == source.name


def test_source_exception_is_retained_in_history_without_retry(tmp_path, monkeypatch):
    source = source_run(tmp_path)
    pipeline_configs(tmp_path)
    q = Query.model_validate(json.loads((source / "result.json").read_bytes())["query"])
    calls = []

    def fail(*args):
        calls.append(1)
        raise OSError("synthetic source failure")

    monkeypatch.setattr(views.parent, "run", fail)
    journal = views.run(tmp_path, q)
    state = views.sealed(journal)
    assert state["status"] == "failed_source" and calls == [1]
    assert views.detail(tmp_path, journal.name, "pipeline")["cells"] == []
    assert any(r["run_id"] == journal.name for r in views.history(tmp_path))


@pytest.mark.parametrize(
    "question,ticker",
    [
        ("Doanh thu", "FPT"),
        ("Doanh thu 2023 và 2024", "FPT"),
        ("Doanh thu quý 1 2024", "FPT"),
        ("Doanh thu 2024", "ABC"),
    ],
)
def test_query_validation_precedes_model_and_pipeline_creation(saved, question, ticker):
    root, _, _ = saved
    q = Query(ticker=ticker, question=question, mode="exploratory_current")
    with pytest.raises(ValueError):
        views.validate_query(root, q)
    assert not (root / "outputs/structured-analyses").exists()


def test_http_history_detail_images_and_no_store_replay(saved):
    root, child, _ = saved
    with TestClient(create_app(root)) as client:
        endpoint = "/api/research/structured-analysis"
        assert client.get(endpoint).json()["runs"][0]["run_id"] == child.name
        response = client.get(endpoint + "/" + child.name)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert response.json()["human_reviewed_facts"] == 0
        image = client.get(endpoint + f"/{child.name}/pages/1/image")
        assert image.status_code == 200 and image.content.startswith(b"\x89PNG")
        assert client.get(endpoint + f"/{child.name}/pages/0/image").status_code == 404
        assert client.get(endpoint + "/bad-id").status_code == 503
        assert client.get(endpoint + f"/{child.name}?kind=unknown").status_code == 422


def test_http_create_validates_issuer_year_cutoff_and_origin_before_pipeline(saved, monkeypatch):
    root, _, _ = saved
    called = []
    monkeypatch.setattr(views, "run", lambda *args: called.append(args))
    with TestClient(create_app(root)) as client:
        endpoint = "/api/research/structured-analysis"
        good = {"ticker": "FPT", "query": "Doanh thu 2024"}
        for body in [
            {**good, "query": "Doanh thu"},
            {**good, "ticker": "ABC"},
            {**good, "mode": "strict_point_in_time"},
            {**good, "run_kind": "test_fixture"},
        ]:
            assert client.post(endpoint, json=body).status_code == 422
        assert (
            client.post(
                endpoint, json=good, headers={"Origin": "https://untrusted.example"}
            ).status_code
            == 403
        )
        assert not called


def test_pipeline_uses_same_model_lock_as_other_analysis_and_releases_after_completion(
    saved, monkeypatch
):
    root, _, _ = saved
    started, release = threading.Event(), threading.Event()

    def blocked(*args):
        started.set()
        assert release.wait(10)
        return root / "20261111T010000Z-11111111"

    monkeypatch.setattr(views, "run", blocked)
    monkeypatch.setattr(views, "detail", lambda *args: {"verified_facts": [], "test_fixture": True})
    app = create_app(root)
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=1) as pool:
        body = {"ticker": "FPT", "query": "Doanh thu 2024"}
        future = pool.submit(client.post, "/api/research/structured-analysis", json=body)
        assert started.wait(5)
        try:
            assert client.post("/api/research/structured-analysis", json=body).status_code == 409
            response = client.post("/api/research/table-evidence", json=body)
            assert response.status_code == 409
        finally:
            release.set()
        assert future.result(timeout=10).status_code == 200
        assert client.post("/api/research/structured-analysis", json=body).status_code == 200
