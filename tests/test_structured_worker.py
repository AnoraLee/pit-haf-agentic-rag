"""Explicit synthetic PDF/selector fixtures, never independently reviewed financial facts."""

import copy
import json
from pathlib import Path

import pdfplumber
import pytest
from test_agent_workflow import Transport as BaseTransport
from test_agent_workflow import query
from test_pdf_tables_v05 import fixture as word_fixture
from test_qualified_agent_workflow import Transport as ParentTransport
from test_qualified_agent_workflow import config as parent_config
from test_scoped_agent_workflow import reply as base_reply
from test_scoped_agent_workflow import resources
from test_table_evidence import synthetic_pdf

from pit_haf.agents import structured_worker as w
from pit_haf.agents import workflow as legacy
from pit_haf.data import pdf_tables_v09
from pit_haf.data.snapshots import SnapshotStore, canonical
from pit_haf.llm.ollama import HttpReply, OllamaAdapter, sha256
from pit_haf.research import qualified_agent_workflow as parent
from pit_haf.research import structured_worker as runner
from pit_haf.research import table_context

ROOT = Path(__file__).resolve().parents[1]


def config(**updates):
    return w.Config.model_validate(
        {
            "protocol": w.PROTOCOL,
            "expected_model_digest": "a" * 64,
            "max_pdf_pages": 3,
            "max_candidates": 8,
            "max_model_context_characters": 3000,
            "max_generation_calls": 1,
            "independent_source_review_required": True,
            **updates,
        }
    )


def policies():
    return {
        "context_policy": table_context.load_policy(ROOT),
        "entity_policy": runner.parent.retrieval.load_policy(
            (ROOT / runner.parent.retrieval.PROFILE).read_bytes()
        ),
    }


def bundle():
    source = base_reply().packets[0].source.model_dump(mode="json")
    table = pdf_tables_v09.bind_words(
        word_fixture(), width=600, height=800, content_hash=source["content_hash"], page_number=1
    )
    return {"source": source, "table": table}


def prepare(value=None, **kwargs):
    return w.prepare(query(), config(), [value or bundle()], **policies(), **kwargs)


def rehash(cell):
    cell["cell_id"] = sha256(
        canonical(
            {k: cell[k] for k in ("extractor", "content_hash", "page", "header_index", "fields")}
        )
    )


def attempt(**updates):
    return w.Attempt.model_validate(
        {
            "generation_called": True,
            "before_digest": "a" * 64,
            "after_digest": "a" * 64,
            "draft": {
                "selected_cell_ids": ["C1"],
                "insufficient_evidence": False,
                "missing_information": [],
            },
            **updates,
        }
    )


def test_geometric_context_keeps_negative_value_year_units_scope_and_five_locators():
    context, audit = prepare()
    assert len(context) == 1 and context[0]["value"] == "(12)" and context[0]["year"] == "2024"
    row = context[0]
    assert row["observed_statement_scope"] == "consolidated" and row["unit"] == "Trieu VND"
    assert set(row["citations"]) == set(w.FIELDS) and not row["human_reviewed"]
    assert row["citations"]["value"]["word_ids"] != row["citations"]["period"]["word_ids"]
    assert len(json.dumps(w.compact(context), ensure_ascii=False)) <= 3000
    assert audit["context_cells"] == 1


@pytest.mark.parametrize("field", w.FIELDS)
def test_self_rehashed_field_locator_tamper_is_detected(field):
    value = bundle()
    cell = value["table"]["cells"][0]
    ref = cell["fields"][field]
    if field in {"unit", "statement_scope"}:
        ref = ref["source"]
    ref["bbox"][0] += 1
    rehash(cell)
    with pytest.raises(ValueError, match="locator"):
        prepare(value)


@pytest.mark.parametrize("change", ["year", "source_hash", "reviewed", "semantic"])
def test_cell_identity_and_unreviewed_provenance_cannot_be_relabelled(change):
    value = bundle()
    cell = value["table"]["cells"][0]
    if change == "year":
        cell["year"] = "2025"
    elif change == "source_hash":
        value["source"]["content_hash"] = "c" * 64
    elif change == "reviewed":
        cell["human_reviewed"] = True
    else:
        cell["semantic_support"] = "verified"
    with pytest.raises(ValueError):
        prepare(value)


@pytest.mark.parametrize("field", ["unit", "statement_scope"])
def test_missing_qualifiers_do_not_reach_model_context(field):
    value = bundle()
    for cell in value["table"]["cells"]:
        cell["fields"][field] = None
        cell["review_reasons"] = ["missing_or_ambiguous_" + field]
        cell["structural_status"] = "needs_review"
        rehash(cell)
    context, audit = prepare(value)
    assert not context and audit["excluded"]


def test_nonannual_query_and_future_unproven_sources_never_become_eligible_cells():
    value = bundle()
    context, audit = w.prepare(
        query(question="Doanh thu quý I 2024"), config(), [value], **policies()
    )
    assert not context and audit["stop_reason"] == "single_annual_period_required"
    with pytest.raises(ValueError, match="cutoff"):
        w.prepare(
            query(mode="strict_point_in_time", decision_at="2024-12-31T23:59:59+07:00"),
            config(),
            [value],
            **policies(),
        )
    with pytest.raises(ValueError, match="issuer/period"):
        w.prepare(query(ticker="ABC"), config(), [value], **policies())


def test_duplicate_pages_and_page_budget_are_rejected():
    value = bundle()
    with pytest.raises(ValueError, match="Duplicate"):
        w.prepare(query(), config(), [value, value], **policies())
    with pytest.raises(ValueError, match="page budget"):
        w.prepare(query(), config(), [value] * 4, **policies())


def test_conflicting_same_year_values_are_excluded_instead_of_selecting_one_page():
    first = bundle()
    words = word_fixture()
    for word in words:
        if word["text"] == "(12)":
            word["text"] = "99"
    second = {
        "source": copy.deepcopy(first["source"]),
        "table": pdf_tables_v09.bind_words(
            words,
            width=600,
            height=800,
            content_hash=first["source"]["content_hash"],
            page_number=2,
        ),
    }
    context, audit = w.prepare(query(), config(), [first, second], **policies())
    assert not context and audit["context_policy"]["conflict_groups"]


def test_many_relevant_rows_cannot_exceed_eight_compact_slots():
    value = bundle()
    words = [word for word in word_fixture() if word["top"] < 80]
    for index in range(12):
        for text, left, right in [
            (f"Doanh thu nhom {index}", 60, 180),
            (str(100 + index), 280, 300),
            (str(90 + index), 380, 400),
        ]:
            words.append(
                {
                    "id": len(words),
                    "text": text,
                    "x0": left,
                    "x1": right,
                    "top": 90 + 35 * index,
                    "bottom": 100 + 35 * index,
                }
            )
    value["table"] = pdf_tables_v09.bind_words(
        words, width=600, height=800, content_hash=value["source"]["content_hash"], page_number=1
    )
    context, _ = prepare(value)
    assert len(context) == 8 and context[-1]["model_cell_id"] == "C8"
    assert len(json.dumps(w.compact(context), ensure_ascii=False)) <= 3000


def test_known_related_entity_label_is_not_treated_as_requested_issuer():
    value = bundle()
    value["source"]["title"] = "FPT Retail financial results"
    context, audit = prepare(value)
    assert not context and audit["excluded"][0]["reason"] == "observed_entity_requires_review"


def test_prompt_only_contains_compact_candidate_fields_not_page_text_or_bboxes():
    context, _ = prepare()
    messages = w.messages(query(), context)
    body = json.loads(messages[1]["content"])
    assert body["unreviewed_pdf_cells"] == w.compact(context)
    assert "word_ids" not in messages[1]["content"] and "bbox" not in messages[1]["content"]
    assert "semantic_support" not in messages[1]["content"]


def test_valid_selection_still_cannot_emit_reviewed_facts_or_fake_a_literal_quote():
    context, _ = prepare()
    result = w.finish(query(), config(), context, attempt())
    assert (
        result["status"] == "candidate_selected_needs_review"
        and len(result["selected_candidates"]) == 1
    )
    selected = result["selected_candidates"][0]
    assert selected["value"] == "(12)" and selected["literal_quote"] is False
    assert selected["citation_type"] == "multi_field_pdf_word_boxes"
    assert not result["verified_facts"] and result["human_reviewed_facts"] == 0
    assert not result["research_result"] and result["prediction"] == "ABSTAIN"


@pytest.mark.parametrize(
    "updates,reason",
    [
        ({"after_digest": "b" * 64}, "model_digest_changed"),
        (
            {
                "draft": {
                    "selected_cell_ids": ["C8"],
                    "insufficient_evidence": False,
                    "missing_information": [],
                }
            },
            "unknown_cell_id",
        ),
        (
            {
                "draft": {
                    "selected_cell_ids": ["C1"],
                    "insufficient_evidence": True,
                    "missing_information": [],
                }
            },
            "model_abstained",
        ),
    ],
)
def test_untrusted_selections_are_blocked(updates, reason):
    context, _ = prepare()
    result = w.finish(query(), config(), context, attempt(**updates))
    assert (
        not result["selected_candidates"] and reason in result["rejected_selections"][0]["reasons"]
    )


@pytest.mark.parametrize(
    "value",
    [
        {
            "selected_cell_ids": ["C1", "C2"],
            "insufficient_evidence": False,
            "missing_information": [],
        },
        {"selected_cell_ids": ["C9"], "insufficient_evidence": False, "missing_information": []},
        {
            "selected_cell_ids": ["C1"],
            "insufficient_evidence": False,
            "missing_information": [],
            "answer": "invented",
        },
    ],
)
def test_selector_schema_cannot_generate_answers_or_exceed_slots(value):
    with pytest.raises(ValueError):
        w.Selection.model_validate(value)


def source_run(root, *, strict=False):
    resources(root)
    for name in [pdf_tables_v09.POLICY, table_context.POLICY]:
        (root / name).write_bytes((ROOT / name).read_bytes())
    raw = synthetic_pdf(rows=3)
    store = SnapshotStore(root / "data/cache/evidence")
    digest = store.put_blob(raw)
    item = base_reply().packets[0]
    source = item.source.model_copy(
        update={"content_hash": digest, "raw_snapshot_path": f"blobs/{digest[:2]}/{digest}"}
    )
    import io

    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        text = pdf.pages[0].extract_text()
    page = item.page.model_copy(
        update={"content_hash": digest, "text": text, "text_hash": sha256(text.encode())}
    )
    span = item.passage.model_copy(
        update={"start": 0, "end": len(text), "text": text, "page_text_hash": page.text_hash}
    )
    packet = legacy.Packet(evidence_id="S1", source=source, page=page, passage=span)

    def retrieve(role):
        return legacy.Retrieval(
            packets=[] if strict or role != "fundamental" else [packet],
            entity_review_labels=base_reply().entity_review_labels,
        )

    q = query(
        question="Lợi nhuận sau thuế năm 2024",
        **(
            {"mode": "strict_point_in_time", "decision_at": "2024-12-31T23:59:59+07:00"}
            if strict
            else {}
        ),
    )
    folder, _ = parent.run(
        root,
        q,
        parent_config().model_dump_json().encode(),
        retriever=retrieve,
        adapter=OllamaAdapter(parent.LLM, transport=ParentTransport()),
    )
    return folder


class Transport(BaseTransport):
    def __call__(self, url, payload, timeout):
        if url.endswith("/chat"):
            draft = {
                "selected_cell_ids": ["C1"],
                "insufficient_evidence": False,
                "missing_information": [],
            }
            return HttpReply(
                200,
                json.dumps(
                    {"done": True, "done_reason": "stop", "message": {"content": json.dumps(draft)}}
                ).encode(),
                {},
            )
        return super().__call__(url, payload, timeout)


def fixture_run(root, *, transport=None, strict=False):
    source = source_run(root, strict=strict)
    return runner.run(
        root,
        source,
        config().model_dump_json().encode(),
        adapter=OllamaAdapter(runner.LLM, transport=transport or Transport()),
    )


def test_source_workflow_raw_pdf_context_and_selector_replay_without_model(tmp_path):
    folder, result = fixture_run(tmp_path)
    assert result["status"] == "candidate_selected_needs_review" and result["generation_calls"] == 1
    assert runner.replay(tmp_path, folder) == result
    assert not (tmp_path / "outputs/table-reviews/reviews.sqlite3").exists()
    assert not (tmp_path / "outputs/ocr-reviews/reviews.sqlite3").exists()


def test_strict_empty_source_never_reads_raw_or_calls_model(tmp_path, monkeypatch):
    source = source_run(tmp_path, strict=True)
    monkeypatch.setattr(
        SnapshotStore, "read_blob", lambda *args: pytest.fail("Empty strict source read raw PDF")
    )
    folder, result = runner.run(
        tmp_path,
        source,
        config().model_dump_json().encode(),
        adapter=OllamaAdapter(runner.LLM, transport=Transport()),
    )
    assert result["generation_calls"] == 0 and not result["selected_candidates"]
    assert runner.replay(tmp_path, folder) == result


@pytest.mark.parametrize("failure", ["timeout", "invalid_json", "wrong_schema"])
def test_generation_failures_are_saved_without_retry_and_replay(tmp_path, failure):
    class Failed(Transport):
        def __call__(self, url, payload, timeout):
            if url.endswith("/chat"):
                if failure == "timeout":
                    raise TimeoutError("synthetic timeout")
                if failure == "invalid_json":
                    return HttpReply(200, b"broken-json", {})
                return HttpReply(
                    200,
                    json.dumps(
                        {"done": True, "message": {"content": '{"answer":"invented"}'}}
                    ).encode(),
                    {},
                )
            return super().__call__(url, payload, timeout)

    folder, result = fixture_run(tmp_path, transport=Failed())
    assert result["generation_calls"] == 1 and not result["selected_candidates"]
    assert runner.replay(tmp_path, folder) == result


@pytest.mark.parametrize(
    "name",
    [
        "context.json",
        "table-01.json",
        "generation-fundamental/attempt-01/response.raw",
        "result.json",
    ],
)
def test_outer_reseal_cannot_hide_context_locator_model_or_fact_tamper(tmp_path, name):
    folder, _ = fixture_run(tmp_path)
    path = folder / name
    value = json.loads(path.read_bytes())
    if name == "context.json":
        value[0]["value"] = "999"
    elif name == "table-01.json":
        value["table"]["cells"][0]["fields"]["period"]["bbox"][0] += 1
    elif name.endswith("response.raw"):
        value["message"]["content"] = (
            '{"selected_cell_ids":[],"insufficient_evidence":false,"missing_information":[]}'
        )
    else:
        value["verified_facts"] = [{"invented": True}]
    path.write_text(json.dumps(value), encoding="utf-8")
    runner.base.seal(folder)
    with pytest.raises(ValueError):
        runner.replay(tmp_path, folder)


def test_review_gate_and_model_budgets_cannot_be_weakened():
    for updates in [
        {"independent_source_review_required": False},
        {"max_generation_calls": 2},
        {"max_candidates": 99},
    ]:
        with pytest.raises(ValueError):
            config(**updates)
