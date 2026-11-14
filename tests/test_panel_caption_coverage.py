"""Registered comparison engine, baseline preservation and raw replay on synthetic catalogs."""

import json
from pathlib import Path

import pytest
import test_qualified_table_coverage as fixtures

from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import write_json
from pit_haf.research import panel_caption_coverage as r
from pit_haf.research import qualified_table_coverage as old
from pit_haf.research import structured_coverage as base

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    root, _ = fixtures.prepared.__wrapped__(tmp_path, monkeypatch)
    for name in [r.VARIANT.profile, r.VARIANT.policy.PROFILE, *r.VARIANT.dependencies]:
        f = root / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes((ROOT / name).read_bytes())
    baseline, _ = old.build(root, test_fixture=True)
    metadata = root / r.VARIANT.baseline_metadata
    metadata.parent.mkdir(parents=True)
    write_json(
        metadata,
        {
            "protocol": "qualified_table_preparation_v0.1",
            "run": {
                "path": baseline.relative_to(root).as_posix(),
                "integrity_sha256": file_sha(baseline / "integrity.json"),
            },
        },
    )
    cfg = json.loads((root / r.VARIANT.profile).read_bytes())
    cfg["baseline_metadata_sha256"] = file_sha(metadata)
    write_json(root / r.VARIANT.profile, cfg)
    return root, baseline


def test_registered_engine_replays_raw_geometry_and_keeps_baseline_and_review_gates(prepared):
    root, baseline = prepared
    protected = base.files(baseline)
    folder, result = r.build(root, test_fixture=True)
    assert (
        result["rows"] == 8 and result["generation_calls"] == 0 and result["verified_facts"] == []
    )
    assert result["groups"][0]["statuses"] == {"candidates_prepared": 1, "unsupported_question": 1}
    table = json.loads((folder / "case-001/table-01.json").read_bytes())["table"]
    assert table["extractor"] == r.VARIANT.parser.EXTRACTOR
    trace = json.loads((folder / "case-001/ranking-fundamental-evaluator-only.json").read_bytes())
    assert trace["financial_retrieval"]["page_year_checks"][0]["panels"]
    assert r.replay(root, folder, test_fixture=True) == result
    assert base.files(baseline) == protected and result["independent_gold"] is False
    assert (
        not (root / "outputs/table-reviews").exists()
        and not (root / "outputs/ocr-reviews").exists()
    )


@pytest.mark.parametrize("target", ["caption", "context", "result", "extra"])
def test_self_resealed_geometry_or_result_tampering_is_detected(prepared, target):
    root, _ = prepared
    folder, result = r.build(root, test_fixture=True)
    if target == "caption":
        f = folder / "case-001/ranking-fundamental-evaluator-only.json"
        value = json.loads(f.read_bytes())
        value["financial_retrieval"]["page_year_checks"][0]["panels"][0]["caption"]["bbox"][0] += 1
    elif target == "context":
        f = folder / "case-001/context.json"
        value = json.loads(f.read_bytes())
        value[0]["human_reviewed"] = True
    elif target == "result":
        f = folder / "result.json"
        value = result
        value["verified_facts"] = [{"fake": True}]
    else:
        f = folder / "generation.json"
        value = {"fake": True}
    write_json(f, value)
    base.seal(folder)
    with pytest.raises(ValueError, match="Recomputed"):
        r.replay(root, folder, test_fixture=True)


def test_changed_baseline_cannot_be_resealed_into_comparison(prepared):
    root, baseline = prepared
    f = baseline / "case-001/result.json"
    value = json.loads(f.read_bytes())
    value["query"]["question"] = "Doanh thu 2023"
    write_json(f, value)
    base.seal(baseline)
    with pytest.raises(ValueError, match="baseline archive"):
        r.build(root, test_fixture=True)


@pytest.mark.parametrize(
    "key,value",
    [
        ("protocol", "unknown_protocol"),
        ("max_generation_calls", 1),
        ("callback", "untrusted.module.function"),
    ],
)
def test_config_cannot_select_unregistered_code_or_generation(prepared, key, value):
    root, _ = prepared
    cfg = json.loads((root / r.VARIANT.profile).read_bytes())
    cfg[key] = value
    with pytest.raises(ValueError):
        r.build(root, json.dumps(cfg).encode(), test_fixture=True)
    assert not (root / "outputs" / r.VARIANT.namespace).exists()


def test_production_cannot_consume_fixture_baseline(prepared):
    root, _ = prepared
    with pytest.raises(ValueError):
        r.build(root)
