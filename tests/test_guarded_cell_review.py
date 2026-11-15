"""Recorded-order review and read-only HTTP boundaries over explicitly synthetic data."""

import json
from pathlib import Path

import pytest
import test_cell_order_diagnostic as fixtures
from fastapi.testclient import TestClient

from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import OllamaAdapter, write_json
from pit_haf.research import guarded_cell_review as review
from pit_haf.research import guarded_review_views as views
from pit_haf.research import structured_coverage as archive
from pit_haf.ui.api import create_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    root, _ = fixtures.prepared.__wrapped__(tmp_path, monkeypatch)
    order, _, _ = fixtures.run(root)
    for name in [review.PROFILE, review.guard.PROFILE]:
        (root / name).write_bytes((ROOT / name).read_bytes())
    meta = root / review.METADATA
    meta.parent.mkdir(parents=True)
    write_json(
        meta,
        {
            "protocol": review.source.PROTOCOL,
            "run": {
                "path": order.relative_to(root).as_posix(),
                "integrity_sha256": file_sha(order / "integrity.json"),
            },
        },
    )
    cfg = json.loads((root / review.PROFILE).read_bytes())
    cfg["order_metadata_sha256"] = file_sha(meta)
    write_json(root / review.PROFILE, cfg)
    monkeypatch.setattr(
        OllamaAdapter, "extract", lambda *a, **k: pytest.fail("Review generated model output")
    )
    return root, order


def publish(root, folder):
    f = root / views.METADATA
    f.parent.mkdir(parents=True)
    write_json(
        f,
        {
            "protocol": review.PROTOCOL,
            "run": {
                "path": folder.relative_to(root).as_posix(),
                "integrity_sha256": file_sha(folder / "integrity.json"),
            },
        },
    )


def test_review_replays_all_ancestors_without_new_model_or_review_database(prepared):
    root, parent = prepared
    before = archive.files(parent)
    folder, result = review.run(root, test_fixture=True)
    assert (
        result["rows"] == 4 and result["generation_calls"] == 0 and result["verified_facts"] == []
    )
    assert result["groups"][0]["statuses"] == {
        "blocked_candidate_checks": 1,
        "no_prepared_candidates": 1,
    }
    assert result["groups"][1]["statuses"] == {"no_prepared_candidates": 2}
    assert review.replay(root, folder, test_fixture=True) == result
    assert archive.files(parent) == before and not list(folder.glob("case-*/generation-*"))
    assert (
        not (root / "outputs/table-reviews").exists()
        and not (root / "outputs/ocr-reviews").exists()
    )


@pytest.mark.parametrize("target", ["fact", "reason", "model_activity"])
def test_self_resealed_review_cannot_promote_a_fact_or_remove_a_reason(prepared, target):
    root, _ = prepared
    folder, _ = review.run(root, test_fixture=True)
    # Directory enumeration differs between Windows and Linux. Select the
    # blocked result whose reasons can actually be removed, not an empty case.
    path = next(
        p
        for p in folder.glob("case-*/result.json")
        if json.loads(p.read_bytes())["status"] == "blocked_candidate_checks"
    )
    assert json.loads(path.read_bytes())["automatic_check_reasons"]
    before = archive.files(folder)
    if target == "model_activity":
        path = path.parent / "generation-fundamental/result.json"
        path.parent.mkdir()
        value = {"hidden": True}
    else:
        value = json.loads(path.read_bytes())
        if target == "fact":
            value["verified_facts"] = [{"invented": True}]
        else:
            value["automatic_check_reasons"] = []
    write_json(path, value)
    assert archive.files(folder) != before
    archive.seal(folder)
    with pytest.raises(ValueError):
        review.replay(root, folder, test_fixture=True)


def test_reader_checks_registered_seal_without_inference_or_raw_source_replay(
    prepared, monkeypatch
):
    root, _ = prepared
    folder, result = review.run(root, test_fixture=True)
    publish(root, folder)
    before = archive.files(folder)
    monkeypatch.setattr(
        review.source, "replay", lambda *a, **k: pytest.fail("Reader replayed raw sources")
    )
    assert views.history(root)[0]["run_id"] == folder.name
    value = views.detail(root, folder.name, test_fixture=True)
    assert len(value["cases"]) == result["rows"] and value["archive_integrity_verified"]
    assert value["source_replay_performed_now"] is False and not value["independent_gold"]
    assert archive.files(folder) == before
    f = next(folder.glob("case-*/result.json"))
    v = json.loads(f.read_bytes())
    v["status"] = "candidate_checks_passed_needs_review"
    write_json(f, v)
    archive.seal(folder)
    with pytest.raises(ValueError, match="seal differs"):
        views.detail(root, folder.name, test_fixture=True)


def test_empty_reader_and_api_do_not_create_output_or_review_storage(tmp_path):
    assert views.history(tmp_path) == []
    with TestClient(create_app(tmp_path)) as client:
        response = client.get("/api/research/cell-reliability")
        assert response.status_code == 200 and response.json() == {"runs": []}
        assert response.headers["cache-control"] == "no-store"
    assert not (tmp_path / "outputs").exists()


def test_http_reader_maps_missing_and_corrupt_reports_without_running_replay(tmp_path, monkeypatch):
    def missing(*a):
        raise FileNotFoundError("fixture")

    monkeypatch.setattr(views, "detail", missing)
    with TestClient(create_app(tmp_path)) as client:
        assert (
            client.get("/api/research/cell-reliability/20261115T000000Z-12345678").status_code
            == 404
        )

        def bad(*a):
            raise ValueError("private diagnostic")

        monkeypatch.setattr(views, "detail", bad)
        response = client.get("/api/research/cell-reliability/20261115T000000Z-12345678")
        assert response.status_code == 503 and "private diagnostic" not in response.text


def test_production_http_does_not_display_a_fixture_as_real(prepared):
    root, _ = prepared
    folder, _ = review.run(root, test_fixture=True)
    publish(root, folder)
    with TestClient(create_app(root)) as client:
        assert client.get("/api/research/cell-reliability/" + folder.name).status_code == 503


@pytest.mark.parametrize("run_id", ["../outside", "bad-id", "20261115T000000Z-zzzzzzzz"])
def test_reader_rejects_untrusted_ids_before_resolving_paths(tmp_path, run_id):
    with pytest.raises(ValueError):
        views.detail(tmp_path, run_id)


@pytest.mark.parametrize(
    "key,value",
    [("max_generation_calls", 1), ("max_cases_per_mode", 25), ("callback", "outside.module")],
)
def test_review_config_cannot_add_model_calls_or_external_code(key, value):
    cfg = json.loads((ROOT / review.PROFILE).read_bytes())
    cfg[key] = value
    with pytest.raises(ValueError):
        review.Config.model_validate(cfg)
