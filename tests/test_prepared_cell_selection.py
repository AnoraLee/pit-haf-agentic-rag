"""Selection over replayed synthetic preparation; no independent financial gold."""

import json
from pathlib import Path

import pytest
import test_panel_caption_coverage as fixtures
from test_agent_workflow import query
from test_structured_worker import config as worker_config
from test_structured_worker import prepare as synthetic_context

from pit_haf.agents import structured_worker as core
from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import HttpReply, OllamaAdapter, write_json
from pit_haf.research import panel_caption_coverage as prep
from pit_haf.research import prepared_cell_selection as batch
from pit_haf.research import structured_coverage as archive

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL_EXTRACT = OllamaAdapter.extract
DIGEST = json.loads((ROOT / batch.worker.PROFILE).read_bytes())["expected_model_digest"]


class Transport:
    def __init__(self, failure=None):
        self.failure, self.calls, self.inspections = failure, 0, 0

    def __call__(self, url, payload, timeout):
        endpoint = url.rsplit("/", 1)[-1]
        if endpoint == "version":
            value = {"version": "synthetic-fixture"}
        elif endpoint == "tags":
            self.inspections += 1
            digest = (
                "b" * 64 if self.failure == "digest_change" and self.inspections > 1 else DIGEST
            )
            value = {"models": [{"name": "qwen3:4b", "digest": digest}]}
        elif endpoint == "show":
            value = {}
        elif endpoint == "ps":
            value = {"models": []}
        else:
            assert endpoint == "chat"
            self.calls += 1
            if self.failure == "timeout":
                raise TimeoutError("Synthetic socket timeout")
            if self.failure == "invalid_json":
                return HttpReply(200, b"not-json", {})
            draft = {
                "selected_cell_ids": ["C8" if self.failure == "unknown_id" else "C1"],
                "insufficient_evidence": False,
                "missing_information": [],
            }
            value = {"done": True, "done_reason": "stop", "message": {"content": json.dumps(draft)}}
        return HttpReply(200, json.dumps(value).encode(), {})


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    root, _ = fixtures.prepared.__wrapped__(tmp_path, monkeypatch)
    source, _ = prep.build(root, test_fixture=True)
    meta = root / batch.METADATA
    meta.parent.mkdir(parents=True)
    write_json(
        meta,
        {
            "protocol": prep.VARIANT.protocol,
            "run": {
                "path": source.relative_to(root).as_posix(),
                "integrity_sha256": file_sha(source / "integrity.json"),
            },
        },
    )
    cfg = json.loads((ROOT / batch.PROFILE).read_bytes())
    cfg["preparation_metadata_sha256"] = file_sha(meta)
    write_json(root / batch.PROFILE, cfg)
    monkeypatch.setattr(OllamaAdapter, "extract", ORIGINAL_EXTRACT)
    return root, source


def run(root, failure=None):
    transport = Transport(failure)
    folder, result = batch.run(
        root, adapter=OllamaAdapter(batch.worker.LLM, transport=transport), test_fixture=True
    )
    return folder, result, transport


def test_batch_replays_raw_preparation_and_recorded_model_without_new_generation(
    prepared, monkeypatch
):
    root, source = prepared
    protected = archive.files(source)
    folder, result, transport = run(root)
    assert result["rows"] == 4 and result["generation_calls"] == transport.calls == 1
    assert result["groups"][0]["statuses"] == {
        "candidate_selected_needs_review": 1,
        "no_prepared_candidates": 1,
    }
    assert (
        result["groups"][1]["generation_calls"] == result["groups"][1]["selected_candidates"] == 0
    )
    monkeypatch.setattr(OllamaAdapter, "extract", lambda *a, **k: pytest.fail("Replay generated"))
    assert batch.replay(root, folder, test_fixture=True) == result
    assert archive.files(source) == protected
    assert result["verified_facts"] == [] and result["semantic_accuracy"] is None
    assert not (root / "outputs/table-reviews").exists()
    assert not (root / "outputs/ocr-reviews").exists()


@pytest.mark.parametrize("failure", ["timeout", "digest_change", "invalid_json", "unknown_id"])
def test_failed_or_blocked_outputs_are_retained_and_replayed_without_retry(prepared, failure):
    root, _ = prepared
    folder, result, transport = run(root, failure)
    assert (
        result["generation_calls"] == transport.calls == 1
        and result["groups"][0]["selected_candidates"] == 0
    )
    assert result["runtime_stopped"] is (failure in {"timeout", "digest_change"})
    assert batch.replay(root, folder, test_fixture=True) == result
    assert list(folder.glob("case-*/generation-fundamental/attempt-01/request.json"))
    assert not list(folder.glob("case-*/generation-fundamental/attempt-02"))


@pytest.mark.parametrize("target", ["context", "fact", "request", "extra_model"])
def test_self_resealed_context_fact_request_or_strict_model_activity_is_rejected(prepared, target):
    root, _ = prepared
    folder, _, _ = run(root)
    invoked = next(
        f.parent
        for f in folder.glob("case-*/decision.json")
        if json.loads(f.read_bytes())["reason"] == "invoke"
    )
    if target == "context":
        f = invoked / "context.json"
        value = json.loads(f.read_bytes())
        value[0]["human_reviewed"] = True
    elif target == "fact":
        f = invoked / "result.json"
        value = json.loads(f.read_bytes())
        value["worker"]["verified_facts"] = [{"invented": True}]
    elif target == "request":
        f = invoked / "generation-fundamental/attempt-01/request.json"
        value = json.loads(f.read_bytes())
        value["messages"][1]["content"] = "Different question"
    else:
        skipped = next(
            f.parent
            for f in folder.glob("case-*/source.json")
            if json.loads(f.read_bytes())["query"]["mode"] == "strict_point_in_time"
        )
        f = skipped / "generation-fundamental/result.json"
        f.parent.mkdir()
        value = {"hidden_generation": True}
    write_json(f, value)
    archive.seal(folder)
    with pytest.raises(ValueError):
        batch.replay(root, folder, test_fixture=True)


def test_changed_source_cannot_be_self_resealed_into_a_new_selection_batch(prepared):
    root, source = prepared
    f = source / "case-001/context.json"
    value = json.loads(f.read_bytes())
    value[0]["value"] = "invented"
    write_json(f, value)
    archive.seal(source)
    meta = json.loads((root / batch.METADATA).read_bytes())
    meta["run"]["integrity_sha256"] = file_sha(source / "integrity.json")
    write_json(root / batch.METADATA, meta)
    cfg = json.loads((root / batch.PROFILE).read_bytes())
    cfg["preparation_metadata_sha256"] = file_sha(root / batch.METADATA)
    write_json(root / batch.PROFILE, cfg)
    with pytest.raises(ValueError, match="Recomputed"):
        batch.run(root, test_fixture=True)
    assert not (root / "outputs" / batch.NAMESPACE).exists()


@pytest.mark.parametrize(
    "key,value",
    [
        ("max_generation_calls", 25),
        ("stop_on_runtime_failure", False),
        ("query_form", "original"),
        ("callback", "external.module"),
    ],
)
def test_config_cannot_increase_budget_disable_stop_or_choose_unregistered_inputs(key, value):
    cfg = json.loads((ROOT / batch.PROFILE).read_bytes())
    cfg[key] = value
    with pytest.raises(ValueError):
        batch.Config.model_validate(cfg)


def unit_inputs(root, count=2, strict=False):
    source = root / "source"
    context, _ = synthetic_context()
    rows = []
    for i in range(1, count + 1):
        folder = source / f"case-{i:03d}"
        folder.mkdir(parents=True)
        write_json(folder / "context.json", [] if strict else context)
        rows.append(
            {
                "row_id": i,
                "case_id": f"fixture-{i}",
                "query_form": "explicit_pack_period",
                "query": query(
                    **(
                        {"mode": "strict_point_in_time", "decision_at": "2024-12-31T23:59:59+07:00"}
                        if strict
                        else {}
                    )
                ).model_dump(),
                "context_cells": 0 if strict else len(context),
                "status": "no_passages" if strict else "candidates_prepared",
            }
        )
    cfg = batch.Config.model_validate_json((ROOT / batch.PROFILE).read_bytes())
    return source, rows, cfg, worker_config(expected_model_digest=DIGEST)


@pytest.mark.parametrize("failure", ["timeout", "digest_change"])
def test_runtime_stop_is_shared_with_later_eligible_cases(tmp_path, failure):
    source, rows, cfg, wc = unit_inputs(tmp_path)
    transport = Transport(failure)
    client = OllamaAdapter(batch.worker.LLM, transport=transport)
    result = batch.evaluate(
        source,
        rows,
        tmp_path / "out",
        cfg,
        wc,
        lambda f, q, c: batch.worker.local_attempt(
            client, f, "fundamental", core.messages(q, c), wc.expected_model_digest
        ),
    )
    assert result["runtime_stopped"] and result["generation_calls"] == transport.calls == 1
    assert result["groups"][0]["statuses"]["skipped_after_runtime_stop"] == 1


def test_global_generation_budget_stops_the_twenty_fifth_eligible_case(tmp_path):
    source, rows, cfg, wc = unit_inputs(tmp_path, count=25)
    calls = []

    def generate(folder, query, context):
        calls.append(folder)
        return core.Attempt(
            generation_called=True,
            before_digest=DIGEST,
            after_digest=DIGEST,
            draft=core.Selection(
                selected_cell_ids=["C1"], insufficient_evidence=False, missing_information=[]
            ),
        )

    result = batch.evaluate(source, rows, tmp_path / "out", cfg, wc, generate)
    assert result["generation_calls"] == len(calls) == 24
    assert result["groups"][0]["statuses"]["generation_budget_exhausted"] == 1


def test_strict_empty_context_never_invokes_model(tmp_path):
    source, rows, cfg, wc = unit_inputs(tmp_path, strict=True)
    result = batch.evaluate(
        source, rows, tmp_path / "out", cfg, wc, lambda *a: pytest.fail("Strict model call")
    )
    assert result["generation_calls"] == 0 and result["groups"][1]["selected_candidates"] == 0


def test_production_rejects_injected_adapter_and_fixture_source(prepared):
    root, _ = prepared
    with pytest.raises(ValueError, match="Injected"):
        batch.run(root, adapter=object())
    with pytest.raises(ValueError):
        batch.run(root)
