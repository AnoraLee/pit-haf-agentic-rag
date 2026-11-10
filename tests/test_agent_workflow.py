"""Bounded role execution, strict source isolation, rejection and raw-output replay."""

import hashlib
import json
import subprocess
import sys

import pytest

from pit_haf.agents import workflow as w
from pit_haf.data.evidence import EvidencePage, EvidenceVersion
from pit_haf.llm.ollama import HttpReply, OllamaAdapter
from pit_haf.research import agent_workflow as runner
from pit_haf.research.reports import ReportDraft

DIGEST = "a" * 64
TEXT = "Doanh thu năm 2024 đạt 100 tỷ đồng."


def config(**updates):
    return w.Config.model_validate(
        {
            "protocol": w.PROTOCOL,
            "roles": ["fundamental", "news", "technical", "peer"],
            "max_retrieval_calls": 2,
            "max_worker_calls": 2,
            "max_passages_per_role": 3,
            "max_context_characters": 2100,
            "expected_model_digest": DIGEST,
            **updates,
        }
    )


def query(**updates):
    return w.Query.model_validate(
        {
            "ticker": "FPT",
            "question": "Doanh thu năm 2024",
            "mode": "exploratory_current",
            "run_kind": "test_fixture",
            **updates,
        }
    )


def packet(role="fundamental", *, verified=False):
    source = EvidenceVersion(
        record_id="synthetic-" + role,
        version_id="synthetic-version-" + role,
        source_id="synthetic",
        source_url="https://fixture.example/" + role,
        ticker="FPT",
        document_type="annual_report" if role == "fundamental" else "news_article",
        title="Synthetic fixture; not real company evidence",
        content_hash="b" * 64,
        raw_snapshot_path="blobs/bb/" + "b" * 64,
        retrieved_at="2026-11-10T00:00:00Z",
        system_recorded_at="2026-11-10T00:00:00Z",
        data_kind="test_fixture",
        **(
            {
                "published_at": "2024-01-01T00:00:00Z",
                "available_at": "2024-01-01T00:00:00Z",
                "availability_basis": "verified_publication",
                "timestamp_precision": "second",
                "timestamp_evidence_hash": "c" * 64,
                "version_basis": "archived_bytes",
                "version_evidence_hash": "d" * 64,
                "proof_reviewed_by": "fixture",
                "proof_review_note": "synthetic fixture proof",
            }
            if verified
            else {}
        ),
    )
    prefix = "Synthetic page. "
    page_text = prefix + TEXT + " EVALUATOR-ONLY-OUTSIDE-SPAN"
    page = EvidencePage(
        record_id=source.record_id,
        version_id=source.version_id,
        ticker=source.ticker,
        content_hash=source.content_hash,
        page=1,
        text=page_text,
        text_hash=hashlib.sha256(page_text.encode()).hexdigest(),
        source_url=source.source_url,
        retrieved_at=source.retrieved_at,
        extractor="synthetic fixture",
        extraction_status="text_present",
        data_kind="test_fixture",
    )
    return w.Packet(
        evidence_id="S1",
        source=source,
        page=page,
        passage=w.Span(
            version_id=source.version_id,
            record_id=source.record_id,
            ticker=source.ticker,
            page=1,
            start=len(prefix),
            end=len(prefix) + len(TEXT),
            text=TEXT,
            page_text_hash=page.text_hash,
            score=1.0,
        ),
    )


def retrieval(role="fundamental", **kwargs):
    return w.Retrieval(packets=[packet(role, **kwargs)], entity_review_labels=[])


def draft(**claim_updates):
    return ReportDraft.model_validate(
        {
            "claims": [
                {
                    "evidence_id": "S1",
                    "statement": TEXT,
                    "quote": TEXT,
                    "extracted_numbers": ["100"],
                    **claim_updates,
                }
            ],
            "missing_information": [],
            "insufficient_evidence": False,
        }
    )


def attempt(**updates):
    return w.Attempt.model_validate(
        {
            "generation_called": True,
            "before_digest": DIGEST,
            "after_digest": DIGEST,
            "draft": draft(),
            **updates,
        }
    )


def test_two_supported_roles_have_separate_memos_and_only_checked_claims_are_aggregated():
    calls = []

    def worker(role, messages):
        calls.append((role, messages))
        return attempt()

    result = w.execute(query(), config(), retrieval, worker)
    assert len(calls) == 2 and len(result["claims"]) == 2
    assert result["used_budget"] == {
        "retrieval_calls": 2,
        "worker_calls": 2,
        "generation_calls": 2,
        "unverified_worker_results": 0,
    }
    assert [m["status"] for m in result["memos"]] == [
        "citation_checked",
        "citation_checked",
        "unavailable",
        "unavailable",
    ]
    assert result["claims"][0]["citation"]["start"] == len("Synthetic page. ")
    assert result["prediction"] == "ABSTAIN" and result["semantic_support"] == "not_assessed"
    assert not result["research_result"] and not result["historical_availability_validated"]
    assert "EVALUATOR-ONLY-OUTSIDE-SPAN" not in json.dumps(calls)
    previous = "0" * 64
    for event in result["events"]:
        body = {k: v for k, v in event.items() if k != "sha256"}
        assert event["previous_sha256"] == previous and w.digest(body) == event["sha256"]
        previous = event["sha256"]


@pytest.mark.parametrize(
    "overrides,expected_retrieval,expected_workers",
    [
        ({"max_worker_calls": 0}, 2, 0),
        ({"max_worker_calls": 1}, 2, 1),
        ({"max_retrieval_calls": 0}, 0, 0),
        ({"max_retrieval_calls": 1}, 1, 1),
        ({"roles": ["technical", "peer"]}, 0, 0),
    ],
)
def test_budgets_and_unimplemented_roles_do_not_invoke_hidden_callbacks(
    overrides, expected_retrieval, expected_workers
):
    calls = {"retrieval": 0, "worker": 0}

    def retrieve(role):
        calls["retrieval"] += 1
        return retrieval(role)

    def generate(role, messages):
        calls["worker"] += 1
        return attempt()

    result = w.execute(query(), config(**overrides), retrieve, generate)
    assert calls == {"retrieval": expected_retrieval, "worker": expected_workers}
    assert result["used_budget"]["worker_calls"] == expected_workers


@pytest.mark.parametrize(
    "mode", ["future", "missing_proof", "wrong_company", "wrong_role", "fixture_in_real"]
)
def test_ineligible_context_is_blocked_before_generation(mode):
    q = (
        query(mode="strict_point_in_time", decision_at="2023-12-31T23:59:59+07:00")
        if mode == "future"
        else query()
    )

    def get(role):
        item = packet(role, verified=mode == "future").model_dump(mode="json")
        if mode == "missing_proof":
            pass
        elif mode == "wrong_company":
            item["source"]["ticker"] = item["page"]["ticker"] = item["passage"]["ticker"] = "HPG"
        elif mode == "wrong_role":
            item["source"]["document_type"] = (
                "news_article" if role == "fundamental" else "annual_report"
            )
        return w.Retrieval(packets=[w.Packet.model_validate(item)], entity_review_labels=[])

    if mode == "missing_proof":
        q = query(mode="strict_point_in_time", decision_at="2024-12-31T23:59:59+07:00")
    if mode == "fixture_in_real":
        q = query(run_kind="development_evidence_workflow")
    result = w.execute(q, config(), get, lambda *args: pytest.fail("Invalid context reached model"))
    assert not result["claims"] and result["used_budget"]["worker_calls"] == 0


def test_valid_strict_fixture_is_checked_but_does_not_become_a_research_result():
    result = w.execute(
        query(mode="strict_point_in_time", decision_at="2024-12-31T23:59:59+07:00"),
        config(),
        lambda role: retrieval(role, verified=True),
        lambda *args: attempt(),
    )
    assert len(result["claims"]) == 2 and result["run_kind"] == "test_fixture"
    assert not result["research_result"]
    with pytest.raises(ValueError):
        query(mode="strict_point_in_time")
    with pytest.raises(ValueError):
        query(decision_at="2024-12-31T12:00:00")


@pytest.mark.parametrize(
    "field,value",
    [
        ("page_hash", "bad"),
        ("offset", 0),
        ("source_url", "https://fixture.example/other"),
        ("duplicate_id", "S2"),
    ],
)
def test_packet_identity_offsets_hashes_and_evidence_ids_are_validated(field, value):
    data = packet().model_dump(mode="json")
    if field == "page_hash":
        data["page"]["text_hash"] = "a" * 64
    elif field == "offset":
        data["passage"]["start"] = value
    elif field == "source_url":
        data["page"]["source_url"] = value
    else:
        data["evidence_id"] = value
        item = w.Packet.model_validate(data)
        with pytest.raises(ValueError):
            w.validate_context(
                query(),
                config(),
                "fundamental",
                w.Retrieval(packets=[item], entity_review_labels=[]),
            )
        return
    with pytest.raises(ValueError):
        w.Packet.model_validate(data)


@pytest.mark.parametrize(
    "override",
    [
        {"statement": "Doanh thu năm 2024 đạt 999 tỷ đồng."},
        {"evidence_id": "S3"},
        {"quote": "Một câu không tồn tại trong nguồn được giao."},
    ],
)
def test_rejected_claims_do_not_enter_aggregation(override):
    result = w.execute(query(), config(), retrieval, lambda *args: attempt(draft=draft(**override)))
    assert not result["claims"] and all(m["rejected_claims"] for m in result["memos"][:2])


def test_changed_digest_in_one_role_blocks_all_aggregation_and_is_not_an_ensemble_vote():
    result = w.execute(
        query(),
        config(),
        retrieval,
        lambda role, messages: attempt(after_digest="b" * 64) if role == "news" else attempt(),
    )
    assert result["memos"][0]["claims"] and not result["claims"]
    assert result["aggregation_blockers"] == ["model_digest_unverified_in_workflow"]


def test_empty_or_failed_retrieval_does_not_spend_generation_budget():
    result = w.execute(
        query(),
        config(),
        lambda role: w.Retrieval(packets=[], entity_review_labels=[]),
        lambda *args: pytest.fail("No context"),
    )
    assert result["used_budget"]["generation_calls"] == 0

    def fail(role):
        raise OSError("synthetic retrieval unavailable")

    result = w.execute(query(), config(), fail, lambda *args: pytest.fail("Retrieval failed"))
    assert result["used_budget"]["retrieval_calls"] == 2 and not result["claims"]


def test_worker_failure_is_not_refunded_or_hidden_and_corrupt_config_is_rejected():
    def fail(*args):
        raise ValueError("synthetic worker failure")

    result = w.execute(query(), config(), retrieval, fail)
    assert (
        result["used_budget"]["worker_calls"]
        == result["used_budget"]["unverified_worker_results"]
        == 1
    )
    assert not result["claims"]
    with pytest.raises(ValueError):
        config(roles=["news", "news"])
    with pytest.raises(ValueError):
        config(max_worker_calls=3)
    with pytest.raises(ValueError):
        w.Attempt(generation_called=False, draft=draft())


class Transport:
    def __call__(self, url, payload, timeout):
        endpoint = url.rsplit("/", 1)[-1]
        if endpoint == "version":
            value = {"version": "synthetic-fixture"}
        elif endpoint == "tags":
            value = {"models": [{"name": "qwen3:4b", "digest": DIGEST}]}
        elif endpoint == "show":
            value = {}
        elif endpoint == "ps":
            value = {"models": []}
        else:
            assert endpoint == "chat"
            value = {
                "done": True,
                "done_reason": "stop",
                "message": {"content": json.dumps(draft().model_dump())},
            }
        return HttpReply(200, json.dumps(value).encode(), {})


def run_fixture(root):
    return runner.run(
        root,
        query(),
        config().model_dump_json().encode(),
        adapter=OllamaAdapter(runner.LLM, transport=Transport()),
        retriever=retrieval,
    )


def reseal(folder):
    (folder / "integrity.json").unlink()
    runner.seal(folder)


def test_saved_raw_generations_context_and_trace_replay_without_model_calls(tmp_path):
    folder, result = run_fixture(tmp_path)
    assert runner.replay(tmp_path, folder) == result
    assert result["used_budget"]["generation_calls"] == 2
    assert (folder / "generation-news/attempt-01/response.raw").exists()
    assert not (tmp_path / "outputs/table-reviews").exists()


@pytest.mark.parametrize("mode", ["invalid_api_json", "invalid_draft", "missing_content"])
def test_failed_generation_payloads_are_retained_and_replay_as_failures(tmp_path, mode):
    class BadTransport(Transport):
        def __call__(self, url, payload, timeout):
            if url.endswith("/chat"):
                if mode == "invalid_api_json":
                    return HttpReply(200, b"not-json", {})
                content = "not-json" if mode == "invalid_draft" else None
                return HttpReply(
                    200, json.dumps({"done": True, "message": {"content": content}}).encode(), {}
                )
            return super().__call__(url, payload, timeout)

    folder, result = runner.run(
        tmp_path,
        query(),
        config().model_dump_json().encode(),
        adapter=OllamaAdapter(runner.LLM, transport=BadTransport()),
        retriever=retrieval,
    )
    assert not result["claims"] and result["used_budget"]["generation_calls"] == 2
    assert runner.replay(tmp_path, folder) == result


def test_timeout_halts_the_next_worker_without_hidden_retry_and_replays(tmp_path):
    class TimeoutTransport(Transport):
        def __call__(self, url, payload, timeout):
            if url.endswith("/chat"):
                raise TimeoutError("synthetic timeout; server cancellation unconfirmed")
            return super().__call__(url, payload, timeout)

    folder, result = runner.run(
        tmp_path,
        query(),
        config().model_dump_json().encode(),
        adapter=OllamaAdapter(runner.LLM, transport=TimeoutTransport()),
        retriever=retrieval,
    )
    assert result["used_budget"]["generation_calls"] == result["used_budget"]["worker_calls"] == 1
    assert result["memos"][1]["status"] == "skipped_runtime"
    assert not (folder / "generation-news").exists()
    assert runner.replay(tmp_path, folder) == result


@pytest.mark.parametrize(
    "change",
    ["result", "trace", "context", "request", "raw", "worker", "digest", "extra", "provenance"],
)
def test_resealed_artifact_tampering_cannot_replay(tmp_path, change):
    folder, _ = run_fixture(tmp_path)
    if change == "result":
        (folder / "result.json").write_bytes(b"{}")
    elif change == "trace":
        (folder / "events.jsonl").write_bytes(b"{}\n")
    elif change == "context":
        path = folder / "retrieval-fundamental.json"
        data = json.loads(path.read_bytes())
        data["reply"]["packets"][0]["passage"]["text"] = "forged context"
        write(path, data)
    elif change == "request":
        path = folder / "generation-fundamental/attempt-01/request.json"
        data = json.loads(path.read_bytes())
        data["messages"][1]["content"] = "forged prompt"
        write(path, data)
    elif change == "raw":
        (folder / "generation-fundamental/attempt-01/response.raw").write_bytes(b"{}")
    elif change == "worker":
        path = folder / "worker-news.json"
        data = json.loads(path.read_bytes())
        data["draft"]["claims"][0]["statement"] = "Doanh thu đạt 999 tỷ đồng."
        write(path, data)
    elif change == "digest":
        path = folder / "model-fundamental-before/inspection.json"
        data = json.loads(path.read_bytes())
        data["digest"] = "b" * 64
        write(path, data)
    elif change == "provenance":
        path = folder / "manifest.json"
        data = json.loads(path.read_bytes())
        data["research_result"] = True
        write(path, data)
    else:
        (folder / "extra.txt").write_bytes(b"extra")
    reseal(folder)
    with pytest.raises((ValueError, KeyError)):
        runner.replay(tmp_path, folder)


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def test_cli_replays_fixture_offline_and_refuses_input_override(tmp_path):
    folder, result = run_fixture(tmp_path)
    command = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "pit_haf.research.agent_workflow",
        "--root",
        str(tmp_path),
        "--replay",
        str(folder),
    ]
    replayed = json.loads(subprocess.check_output(command))
    assert replayed["claims"] == len(result["claims"])
    rejected = subprocess.run([*command, "--ticker", "FPT"], capture_output=True)
    assert rejected.returncode == 2 and b"omit overrides" in rejected.stderr
