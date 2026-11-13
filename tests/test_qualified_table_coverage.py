"""Versioned parser/caption pipeline replay on isolated synthetic sources."""

import io
import json
from pathlib import Path

import pytest
import test_readable_coverage as fixtures
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from test_table_evidence import synthetic_pdf

from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import write_json
from pit_haf.research import qualified_table_coverage as r
from pit_haf.research import readable_coverage as old
from pit_haf.research import structured_coverage as base

ROOT = Path(__file__).resolve().parents[1]


def scoped_pdf(rows=3):
    reader = PdfReader(io.BytesIO(synthetic_pdf(rows=rows)))
    writer = PdfWriter()
    writer.add_page(reader.pages[0])
    stream = DecodedStreamObject()
    stream.set_data(
        writer.pages[0]
        .get_contents()
        .get_data()
        .replace(b"(Hop nhat)", b"(BAO CAO KET QUA KINH DOANH HOP NHAT)")
    )
    writer.pages[0][NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    monkeypatch.setattr(fixtures, "synthetic_pdf", scoped_pdf)
    root, _ = fixtures.prepared.__wrapped__(tmp_path, monkeypatch)
    for name in [r.pages.PROFILE, r.PROFILE]:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    before, _ = old.build(root, test_fixture=True)
    metadata = root / "data/development/readable-coverage-v0.1/manifest.json"
    metadata.parent.mkdir(parents=True)
    write_json(
        metadata,
        {
            "protocol": "readable_preparation_comparison_v0.1",
            "run": {
                "path": before.relative_to(root).as_posix(),
                "integrity_sha256": file_sha(before / "integrity.json"),
            },
        },
    )
    cfg = json.loads((root / r.PROFILE).read_bytes())
    cfg["baseline_metadata_sha256"] = file_sha(metadata)
    write_json(root / r.PROFILE, cfg)
    return root, before


def test_scoped_caption_and_five_locators_replay_from_raw_without_model(prepared):
    root, before = prepared
    protected = base.files(before)
    folder, result = r.build(root, test_fixture=True)
    assert (
        result["rows"] == 8 and result["generation_calls"] == 0 and result["verified_facts"] == []
    )
    table = json.loads((folder / "case-001/table-01.json").read_bytes())["table"]
    assert table["extractor"] == r.tables.EXTRACTOR
    context = json.loads((folder / "case-001/context.json").read_bytes())
    assert context and set(context[0]["citations"]) == set(base.structured_worker.core.FIELDS)
    assert (
        context[0]["observed_statement_scope"] == "consolidated"
        and context[0]["human_reviewed"] is False
    )
    assert r.replay(root, folder, test_fixture=True) == result
    assert base.files(before) == protected and result["independent_gold"] is False
    assert not (root / "outputs/table-reviews").exists()


@pytest.mark.parametrize("name", ["context", "table", "ranking", "extra"])
def test_self_resealed_fields_page_gate_and_raw_source_tampering_is_detected(prepared, name):
    root, _ = prepared
    folder, _ = r.build(root, test_fixture=True)
    if name == "context":
        target = folder / "case-001/context.json"
        value = json.loads(target.read_bytes())
        value[0]["year"] = "2023"
    elif name == "table":
        target = folder / "case-001/table-01.json"
        value = json.loads(target.read_bytes())
        value["table"]["cells"][0]["fields"]["statement_scope"]["source"]["bbox"][0] += 1
    elif name == "ranking":
        target = folder / "case-001/ranking-fundamental-evaluator-only.json"
        value = json.loads(target.read_bytes())
        value["financial_retrieval"]["page_year_checks"][0]["eligible"] = False
    else:
        target = folder / "model-activity.json"
        value = {"fake": True}
    write_json(target, value)
    base.seal(folder)
    with pytest.raises(ValueError, match="Recomputed"):
        r.replay(root, folder, test_fixture=True)


def test_real_run_cannot_consume_fixture_baseline_and_policy_byte_changes_fail(prepared):
    root, _ = prepared
    with pytest.raises(ValueError):
        r.build(root)
    with (root / r.pages.PROFILE).open("ab") as f:
        f.write(b" ")
    with pytest.raises(ValueError, match="policy differs"):
        r.build(root, test_fixture=True)


def test_strict_empty_allowlist_does_not_touch_selected_future_pdf(tmp_path, monkeypatch):
    class Catalog:
        def connect(self):
            pytest.fail("Strict empty allowlist opened catalog")

    (tmp_path / r.pages.PROFILE).parent.mkdir(parents=True)
    (tmp_path / r.pages.PROFILE).write_bytes((ROOT / r.pages.PROFILE).read_bytes())
    from test_agent_workflow import config, query

    q = query(mode="strict_point_in_time", decision_at="2024-12-31T23:59:59+07:00")
    entity = base.workflow_retrieval.load_policy(
        (ROOT / base.workflow_retrieval.PROFILE).read_bytes()
    )
    reply, trace = r.retrieve(
        tmp_path, q, config(), entity, set(), Catalog(), {"version_id": "future"}
    )
    assert not reply.packets and trace["stop_reason"] == "empty_gateway_or_no_selected_pdf"


@pytest.mark.parametrize(
    "change", ["ticker", "period", "cutoff", "duplicate", "locator", "reviewed"]
)
def test_new_preparer_keeps_source_time_locator_and_review_gates(change):
    import copy

    from test_agent_workflow import query
    from test_pdf_tables_v05 import fixture as words
    from test_scoped_agent_workflow import reply
    from test_structured_worker import config

    source = reply().packets[0].source.model_dump(mode="json")
    table = r.tables.bind_words(
        words(), width=600, height=800, content_hash=source["content_hash"], page_number=1
    )
    bundle = {"source": source, "table": table}
    q = query(question="Doanh thu năm 2024")
    entity = base.workflow_retrieval.load_policy(
        (ROOT / base.workflow_retrieval.PROFILE).read_bytes()
    )
    policy = base.table_context.load_policy(ROOT)
    ctx, _ = r.context(q, config(), [bundle], entity, policy)
    assert ctx and ctx[0]["human_reviewed"] is False
    bundle = copy.deepcopy(bundle)
    bundles = [bundle]
    if change == "ticker":
        bundle["source"]["ticker"] = "HPG"
    elif change == "period":
        bundle["source"]["reporting_period"] = "2023"
    elif change == "cutoff":
        q = query(
            question=q.question,
            mode="strict_point_in_time",
            decision_at="2024-12-31T23:59:59+07:00",
        )
    elif change == "duplicate":
        bundles.append(copy.deepcopy(bundle))
    elif change == "locator":
        bundle["table"]["cells"][0]["fields"]["value"]["bbox"][0] += 1
    else:
        bundle["table"]["cells"][0]["human_reviewed"] = True
    with pytest.raises(ValueError):
        r.context(q, config(), bundles, entity, policy)
