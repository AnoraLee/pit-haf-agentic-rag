"""Order and ID stability are diagnostics, never semantic gold labels."""

import copy
import json
from pathlib import Path

import pytest
import test_prepared_cell_selection as fixtures

from pit_haf.agents import structured_worker as core
from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import OllamaAdapter, write_json
from pit_haf.research import cell_order_diagnostic as d
from pit_haf.research import structured_coverage as archive

ROOT = Path(__file__).resolve().parents[1]


def context():
    result = []
    for i in range(3):
        result.append(
            {
                "model_cell_id": f"C{i + 1}",
                "candidate_id": f"candidate-{i}",
                "version_id": "version",
                "cell_id": f"cell-{i}",
                "label": f"label-{i}",
                "value": str(10 + i),
                "year": "2024",
                "unit": "VND",
                "observed_statement_scope": "consolidated",
                "human_reviewed": False,
                "citations": {"opaque": "preserve source references"},
            }
        )
    return result


@pytest.mark.parametrize("arm", d.ARMS)
def test_presentations_change_only_order_and_permitted_ids_with_a_bijection(arm):
    original = context()
    before = copy.deepcopy(original)
    shown, mapping = d.presentation(original, arm)
    assert original == before and len(shown) == len(mapping) == 3
    assert {m["cell_id"] for m in mapping} == {c["cell_id"] for c in original}
    assert [m["shown_id"] for m in mapping] == [c["model_cell_id"] for c in shown]
    for c, m in zip(shown, mapping):
        source = next(v for v in original if v["cell_id"] == m["cell_id"])
        assert {k: v for k, v in c.items() if k != "model_cell_id"} == {
            k: v for k, v in source.items() if k != "model_cell_id"
        }
    if arm == "reverse_keep_ids":
        assert [c["model_cell_id"] for c in shown] == ["C3", "C2", "C1"]
    if arm == "reverse_relabel":
        assert shown[0]["model_cell_id"] == "C1" and shown[0]["cell_id"] == "cell-2"
    shown[0]["citations"].clear()
    assert original == before


@pytest.mark.parametrize("change", ["unknown_arm", "duplicate_cell", "bad_ids", "over_budget"])
def test_invalid_order_input_is_rejected(change):
    cs = context()
    arm = "control"
    if change == "unknown_arm":
        arm = "rotate_from_config"
    elif change == "duplicate_cell":
        cs[1]["cell_id"] = cs[0]["cell_id"]
    elif change == "bad_ids":
        cs[0]["model_cell_id"] = "C8"
    else:
        cs = cs * 3
    with pytest.raises(ValueError):
        d.presentation(cs, arm)


def test_same_id_after_relabel_does_not_mean_same_evidence():
    cs = context()
    a, _ = d.presentation(cs, "control")
    b, _ = d.presentation(cs, "reverse_relabel")

    def selected(c):
        return {"worker": {"selected_candidates": [c]}}

    assert a[0]["model_cell_id"] == b[0]["model_cell_id"] == "C1"
    assert d.identity(selected(a[0])) != d.identity(selected(b[0]))
    assert d.identity(selected(a[0])) == d.identity(selected(b[-1]))


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    root, _ = fixtures.prepared.__wrapped__(tmp_path, monkeypatch)
    source, _, _ = fixtures.run(root)
    meta = root / d.METADATA
    meta.parent.mkdir(parents=True)
    write_json(
        meta,
        {
            "protocol": d.parent.PROTOCOL,
            "run": {
                "path": source.relative_to(root).as_posix(),
                "integrity_sha256": file_sha(source / "integrity.json"),
            },
        },
    )
    cfg = json.loads((ROOT / d.PROFILE).read_bytes())
    cfg["selection_metadata_sha256"] = file_sha(meta)
    write_json(root / d.PROFILE, cfg)
    return root, source


def run(root, failure=None):
    transport = fixtures.Transport(failure)
    folder, result = d.run(
        root, adapter=OllamaAdapter(d.parent.worker.LLM, transport=transport), test_fixture=True
    )
    return folder, result, transport


def test_full_source_raw_model_and_probe_replay_without_new_generation(prepared, monkeypatch):
    root, source = prepared
    before = archive.files(source)
    folder, result, transport = run(root)
    assert result["source_cases"] == 4 and result["trials"] == 12
    assert result["generation_calls"] == transport.calls == 1
    assert (
        sum(g["statuses"].get("single_candidate_no_order_variation", 0) for g in result["groups"])
        == 2
    )
    monkeypatch.setattr(
        OllamaAdapter, "extract", lambda *a, **k: pytest.fail("Replay called model")
    )
    assert d.replay(root, folder, test_fixture=True) == result
    assert (
        archive.files(source) == before
        and result["verified_facts"] == []
        and result["semantic_accuracy"] is None
    )
    assert not (root / "outputs/table-reviews").exists()


@pytest.mark.parametrize("target", ["mapping", "context", "request", "fact", "strict_model"])
def test_self_resealed_probe_artifacts_cannot_change_source_ids_prompts_or_facts(prepared, target):
    root, _ = prepared
    folder, _, _ = run(root)
    trial = next(
        f.parent
        for f in folder.glob("case-*/control/decision.json")
        if json.loads(f.read_bytes())["reason"] == "invoke"
    )
    if target == "mapping":
        f = trial / "mapping.json"
        v = json.loads(f.read_bytes())
        v[0]["original_id"] = "C8"
    elif target == "context":
        f = trial / "context.json"
        v = json.loads(f.read_bytes())
        v[0]["value"] = "invented"
    elif target == "request":
        f = trial / "generation-fundamental/attempt-01/request.json"
        v = json.loads(f.read_bytes())
        v["messages"][1]["content"] = "changed"
    elif target == "fact":
        f = trial / "result.json"
        v = json.loads(f.read_bytes())
        v["worker"]["verified_facts"] = [{"invented": True}]
    else:
        strict = next(
            f.parent
            for f in folder.glob("case-*/source.json")
            if json.loads(f.read_bytes())["query"]["mode"] == "strict_point_in_time"
        )
        f = strict / "reverse_relabel/generation-fundamental/result.json"
        f.parent.mkdir()
        v = {"hidden_generation": True}
    write_json(f, v)
    archive.seal(folder)
    with pytest.raises(ValueError):
        d.replay(root, folder, test_fixture=True)


@pytest.mark.parametrize("failure", ["timeout", "digest_change", "invalid_json"])
def test_probe_failure_remains_in_archive_and_replays(prepared, failure):
    root, _ = prepared
    folder, result, transport = run(root, failure)
    assert result["generation_calls"] == transport.calls == 1
    assert result["runtime_stopped"] is (failure in {"timeout", "digest_change"})
    assert d.replay(root, folder, test_fixture=True) == result


@pytest.mark.parametrize(
    "key,value",
    [
        ("max_generation_calls", 73),
        ("arm_policy", "random_until_success"),
        ("skip_single_candidate_probes", False),
        ("callback", "untrusted.module"),
    ],
)
def test_frozen_diagnostic_design_cannot_be_changed_by_config(key, value):
    cfg = json.loads((ROOT / d.PROFILE).read_bytes())
    cfg[key] = value
    with pytest.raises(ValueError):
        d.Config.model_validate(cfg)


def unit_source(root, context_value):
    source, rows, _, wc = fixtures.unit_inputs(root, count=1)
    row = rows[0]
    row["context_cells"] = len(context_value)
    row["status"] = "candidates_prepared" if context_value else "no_passages"
    write_json(source / "case-001/context.json", context_value)
    write_json(
        source / "case-001/result.json", {"worker": {"selected_candidates": context_value[:1]}}
    )
    cfg = d.Config.model_validate_json((ROOT / d.PROFILE).read_bytes())
    return source, rows, cfg, wc


def test_metrics_follow_canonical_cell_instead_of_first_slot_or_C1(tmp_path):
    cs = context()
    source, rows, cfg, wc = unit_source(tmp_path, cs)

    def generate(f, q, c):
        wanted = next(v for v in c if v["cell_id"] == "cell-0")
        return core.Attempt(
            generation_called=True,
            before_digest=wc.expected_model_digest,
            after_digest=wc.expected_model_digest,
            draft=core.Selection(
                selected_cell_ids=[wanted["model_cell_id"]],
                insufficient_evidence=False,
                missing_information=[],
            ),
        )

    result = d.evaluate(source, rows, tmp_path / "out", cfg, wc, generate)
    current = [g for g in result["groups"] if g["mode"] == "exploratory_current"]
    assert result["generation_calls"] == 3
    assert all(g["same_canonical_cell"] == 1 and g["changed_canonical_cell"] == 0 for g in current)
    assert [g["selected_first_position"] for g in current] == [1, 0, 0]
    assert [g["selected_id_C1"] for g in current] == [1, 1, 0]


def test_runtime_stop_blocks_later_arms_without_synthetic_model_activity(tmp_path):
    source, rows, cfg, wc = unit_source(tmp_path, context())
    calls = []

    def fail(f, q, c):
        calls.append(f)
        return core.Attempt(
            generation_called=True,
            halt_generation=True,
            before_digest=wc.expected_model_digest,
            after_digest=wc.expected_model_digest,
            failure="timeout",
        )

    result = d.evaluate(source, rows, tmp_path / "out", cfg, wc, fail)
    assert len(calls) == result["generation_calls"] == 1 and result["runtime_stopped"]
    assert sum(g["statuses"].get("skipped_after_runtime_stop", 0) for g in result["groups"]) == 2


def test_empty_context_does_not_invoke_any_arm(tmp_path):
    source, rows, cfg, wc = unit_source(tmp_path, [])
    result = d.evaluate(
        source, rows, tmp_path / "out", cfg, wc, lambda *a: pytest.fail("Empty model call")
    )
    assert result["generation_calls"] == 0 and result["trials"] == 3


def test_production_refuses_injected_adapter_and_fixture_source(prepared):
    root, _ = prepared
    with pytest.raises(ValueError, match="Injected"):
        d.run(root, adapter=object())
    with pytest.raises(ValueError):
        d.run(root)
