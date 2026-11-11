"""Readability comparison on isolated synthetic catalogs; no local human reviews."""

import json
from pathlib import Path

import pytest
from test_readable_documents import blank_pdf
from test_structured_coverage import case, index_for
from test_table_evidence import synthetic_pdf

from pit_haf.data.catalog import build_catalog
from pit_haf.data.evidence import EvidencePage, EvidenceVersion
from pit_haf.data.hub import file_sha
from pit_haf.data.snapshots import SnapshotStore
from pit_haf.llm.ollama import OllamaAdapter, sha256, write_json
from pit_haf.research import readable_coverage as r
from pit_haf.research import structured_coverage as base

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    root = tmp_path
    for name in [*base.DEPENDENCIES, base.PROFILE, r.documents.PROFILE, r.PROFILE]:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    store = SnapshotStore(root / "data/cache/evidence")
    pages, versions = [], []
    for label, raw in [("a-scanned", blank_pdf()), ("b-readable", synthetic_pdf(rows=3))]:
        digest = store.put_blob(raw)
        # Catalog contract requires real_document. All artifacts stay in a test_fixture run.
        source = EvidenceVersion(
            record_id=label,
            version_id=label,
            source_id="synthetic",
            ticker="FPT",
            source_url=f"https://fixture.example/{label}.pdf",
            document_type="financial_statement",
            title="Báo cáo fixture FPT",
            reporting_period="2024",
            content_hash=digest,
            retrieved_at="2026-11-11T00:00:00Z",
            system_recorded_at="2026-11-11T00:00:00Z",
        )
        store.register(source)
        text = "Synthetic legacy damaged text, not financial evidence"
        pages.append(
            EvidencePage(
                record_id=label,
                version_id=label,
                ticker="FPT",
                content_hash=digest,
                page=1,
                text=text,
                text_hash=sha256(text.encode()),
                source_url=source.source_url,
                retrieved_at=source.retrieved_at,
                extractor="synthetic-legacy",
                extraction_status="text_present",
                data_kind="real_document",
            )
        )
        versions.append(
            {
                "version_id": label,
                "record_id": label,
                "status": "extracted",
                "pages": 1,
                "text_pages": 1,
            }
        )
    folder = root / "outputs/milestone-1/data-pilot/fixture"
    folder.mkdir(parents=True)
    (folder / "pages.jsonl").write_text(
        "\n".join(p.model_dump_json() for p in pages) + "\n", encoding="utf-8"
    )
    write_json(
        folder / "summary.json",
        {"documents": versions, "page_count": 2, "pages_sha256": file_sha(folder / "pages.jsonl")},
    )
    write_json(
        folder / "catalog.json",
        build_catalog(folder / "summary.json", store=store, output=folder / "catalog.sqlite3"),
    )
    index = index_for([case(), case("Nguồn nêu tài sản gì?", case_id="dev01-FPT-assets")])
    index.update(
        summary_sha256=file_sha(folder / "summary.json"),
        catalog_sha256=file_sha(folder / "catalog.sqlite3"),
    )
    index_path = root / "data/development/v0.2/case_index.json"
    index_path.parent.mkdir(parents=True)
    write_json(index_path, index)
    old_config = json.loads((root / base.PROFILE).read_bytes())
    old_config["case_index_sha256"] = file_sha(index_path)
    write_json(root / base.PROFILE, old_config)
    monkeypatch.setattr(
        OllamaAdapter, "extract", lambda *a, **kw: pytest.fail("Comparison called model")
    )
    old, _ = base.build(root, test_fixture=True)
    metadata = root / "data/development/structured-coverage-v0.1/manifest.json"
    metadata.parent.mkdir(parents=True)
    write_json(
        metadata,
        {
            "protocol": "structured_preparation_coverage_v0.1",
            "run": {
                "path": old.relative_to(root).as_posix(),
                "integrity_sha256": file_sha(old / "integrity.json"),
            },
        },
    )
    config = json.loads((root / r.PROFILE).read_bytes())
    config["baseline_metadata_sha256"] = file_sha(metadata)
    write_json(root / r.PROFILE, config)
    return root, old


def test_real_retrieval_stops_on_first_readable_source_then_replays_without_changing_baseline(
    prepared,
):
    root, old = prepared
    before = base.files(old)
    folder, result = r.build(root, test_fixture=True)
    assert result["rows"] == 8 and result["generation_calls"] == 0
    assert result["verified_facts"] == [] and result["independent_gold"] is False
    assert result["groups"][0]["statuses"] == {"candidates_prepared": 1, "unsupported_question": 1}
    assert result["baseline_groups"][0]["statuses"] == {"no_passages": 1, "unsupported_question": 1}
    trace = json.loads((folder / "case-001/ranking-fundamental-evaluator-only.json").read_bytes())
    assert [p["version_id"] for p in trace["document_selection"]["probes"]] == [
        "a-scanned",
        "b-readable",
    ]
    assert r.replay(root, folder, test_fixture=True) == result
    assert base.files(old) == before
    assert not (root / "outputs/table-reviews").exists()
    assert not (root / "outputs/ocr-reviews").exists()


@pytest.mark.parametrize("target", ["ranking", "context", "result", "extra"])
def test_self_resealed_comparison_tampering_is_detected(prepared, target):
    root, _ = prepared
    folder, result = r.build(root, test_fixture=True)
    if target == "ranking":
        p = folder / "case-001/ranking-fundamental-evaluator-only.json"
        value = json.loads(p.read_bytes())
        value["document_selection"]["probes"][0]["readable"] = True
    elif target == "context":
        p = folder / "case-001/context.json"
        value = json.loads(p.read_bytes())
        value[0]["value"] = "999999"
    elif target == "result":
        p, value = folder / "result.json", result
        value["generation_calls"] = 1
    else:
        p, value = folder / "extra-model.json", {"fake": True}
    write_json(p, value)
    base.seal(folder)
    with pytest.raises(ValueError, match="Recomputed|Unknown"):
        r.replay(root, folder, test_fixture=True)


def test_changed_baseline_or_policy_cannot_be_silently_compared(prepared):
    root, old = prepared
    with pytest.raises(ValueError, match="provenance"):
        r.build(root)
    p = old / "case-001/result.json"
    value = json.loads(p.read_bytes())
    value["query"]["question"] = "Changed query 2024"
    write_json(p, value)
    base.seal(old)
    with pytest.raises(ValueError, match="baseline archive"):
        r.build(root, test_fixture=True)


def test_comparison_refuses_mixed_inputs_cutoffs_and_does_not_report_accuracy():
    q = {"question": "Doanh thu 2024", "mode": "exploratory_current"}
    row = {
        "row_id": 1,
        "case_id": "x",
        "query_form": "original",
        "query": q,
        "status": "no_passages",
        "context_cells": 0,
    }
    changed = {**row, "query": {**q, "question": "Doanh thu 2023"}}
    with pytest.raises(ValueError, match="mix case"):
        r.comparison([row], [changed])
    result = r.comparison([row], [row])
    assert result["semantic_accuracy"] is None and result["selection_performed"] is False
