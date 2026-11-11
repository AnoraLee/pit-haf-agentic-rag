"""Local UI bridge: bounded parent+cell worker, retained pipeline failures and source views."""

import io
import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import pdfplumber

from pit_haf.agents.workflow import Query
from pit_haf.data.hub import file_sha
from pit_haf.data.retrieval_scope import resolve_scope
from pit_haf.data.snapshots import SnapshotStore
from pit_haf.llm.ollama import write_json
from pit_haf.research import qualified_agent_workflow as parent
from pit_haf.research import structured_worker as worker
from pit_haf.research.calendar_audit import output_base

RUN = re.compile(r"\d{8}T\d{6}Z-[0-9a-f]{8}")


def folder(root, kind, run_id):
    if kind not in {"worker", "pipeline"} or not RUN.fullmatch(run_id):
        raise ValueError("Invalid structured analysis locator")
    base = output_base(
        root.resolve(), "structured-workers" if kind == "worker" else "structured-analyses"
    )
    target = base / run_id
    if target.is_symlink() or target.resolve() != target:
        raise ValueError("Structured analysis locator was redirected")
    return target


def sealed(path):
    files = json.loads((path / "integrity.json").read_bytes())["files"]
    if files != worker.base.file_map(path):
        raise ValueError("Structured analysis file set/hash differs")
    return json.loads((path / "result.json").read_bytes())


def validate_query(root, query):
    query = Query.model_validate(query.model_dump())
    policy = parent.retrieval.load_policy((root / parent.retrieval.PROFILE).read_bytes())
    if query.ticker not in policy["entities"]:
        raise ValueError("Phân tích theo ô hiện có cấu hình cho FPT, HPG và VCB.")
    period = resolve_scope(query.question, query.ticker).reporting_period
    if period is None or not re.fullmatch(r"(?:19|20)\d{2}", period):
        raise ValueError("Hãy nêu một năm báo cáo rõ ràng, ví dụ doanh thu năm 2024.")
    return query


def run(root, query):
    """The caller holds the app-wide model lock; no retries or hidden stage restarts."""
    root = root.resolve()
    query = validate_query(root, query)
    parent_bytes = (root / "configs/qualified_workflow_v0_1.json").read_bytes()
    worker_bytes = (root / worker.PROFILE).read_bytes()
    parent_config = parent.workflow.Config.model_validate_json(parent_bytes)
    worker_config = worker.core.Config.model_validate_json(worker_bytes)
    if parent_config.expected_model_digest != worker_config.expected_model_digest:
        raise ValueError("Hai bước cần cùng digest mô hình đã ghim.")
    path = output_base(root, "structured-analyses") / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    path.mkdir(parents=True)
    write_json(path / "request.json", query.model_dump())
    (path / "parent-config.json").write_bytes(parent_bytes)
    (path / "worker-config.json").write_bytes(worker_bytes)
    state = {
        "run_id": path.name,
        "kind": "pipeline",
        "query": query.model_dump(),
        "status": "started",
        "source_workflow_id": None,
        "worker_run_id": None,
        "error": None,
        "generation_calls": 0,
        "max_generation_calls": 3,
        "verified_facts": [],
        "research_result": False,
        "independent_gold": False,
    }
    stage = "source"
    try:
        source, source_result = parent.run(root, query, parent_bytes)
        state["source_workflow_id"] = source.name
        state["source_seal_sha256"] = file_sha(source / "integrity.json")
        state["generation_calls"] = source_result["used_budget"]["generation_calls"]
        attempts = [json.loads(p.read_bytes()) for p in source.glob("worker-*.json")]
        unresolved = source_result["used_budget"]["unverified_worker_results"] or any(
            a["halt_generation"]
            or a["before_digest"] != parent_config.expected_model_digest
            or (a["generation_called"] and a["after_digest"] != parent_config.expected_model_digest)
            for a in attempts
        )
        if unresolved:
            state["status"] = "stopped_source_runtime"
        else:
            stage = "worker"
            child, result = worker.run(root, source, worker_bytes)
            state.update(
                status="completed",
                worker_run_id=child.name,
                worker_seal_sha256=file_sha(child / "integrity.json"),
                worker_status=result["status"],
                selected_candidates=len(result["selected_candidates"]),
            )
            state["generation_calls"] += result["generation_calls"]
    except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error) as exc:
        state.update(status="failed_" + stage, error=str(exc)[:1000])
    write_json(path / "result.json", state)
    (path / "orchestrator.py").write_bytes(Path(__file__).read_bytes())
    worker.base.seal(path)
    return path


def history(root, ticker=None):
    root = root.resolve()
    rows, linked_workers = [], set()
    for kind, name in [("pipeline", "structured-analyses"), ("worker", "structured-workers")]:
        for path in sorted(output_base(root, name).glob("*"), reverse=True)[:40]:
            if not RUN.fullmatch(path.name):
                continue
            try:
                value = sealed(folder(root, kind, path.name))
                q = value["query"]
                if kind == "pipeline":
                    if value["run_id"] != path.name or value["kind"] != kind:
                        raise ValueError("Pipeline identity differs")
                    if value["worker_run_id"]:
                        linked_workers.add(value["worker_run_id"])
                if ticker and q["ticker"] != ticker:
                    continue
                rows.append(
                    {
                        "run_id": path.name,
                        "kind": kind,
                        "ticker": q["ticker"],
                        "question": q["question"],
                        "mode": q["mode"],
                        "status": value.get("worker_status", value["status"]),
                        "generation_calls": value["generation_calls"],
                        "integrity": "saved_bytes_checked; replay_on_open",
                    }
                )
            except (OSError, ValueError, KeyError, TypeError):
                if not ticker:
                    rows.append({"run_id": path.name, "kind": kind, "status": "integrity_failed"})
    rows = [r for r in rows if r["kind"] != "worker" or r["run_id"] not in linked_workers]
    return sorted(rows, key=lambda r: r["run_id"], reverse=True)[:20]


def worker_view(root, run_id):
    path = folder(root, "worker", run_id)
    result = worker.replay(root.resolve(), path)
    context = json.loads((path / "context.json").read_bytes())
    selected = {c["candidate_id"] for c in result["selected_candidates"]}
    sources, identities = [], {}
    for file in sorted(path.glob("table-*.json")):
        bundle = json.loads(file.read_bytes())
        source, table = bundle["source"], bundle["table"]
        index = len(sources) + 1
        identities[(source["version_id"], table["page"])] = index
        sources.append(
            {
                "index": index,
                "page": table["page"],
                "width": table["width"],
                "height": table["height"],
                "title": source["title"],
                "version_id": source["version_id"],
                "content_hash": source["content_hash"],
                "image_url": f"/api/research/structured-analysis/{run_id}/pages/{index}/image",
                "raw_url": "/api/documents/" + quote(source["version_id"], safe="") + "/raw",
            }
        )
    cells = [
        {
            **c,
            "model_selected": c["candidate_id"] in selected,
            "source_index": identities[(c["version_id"], c["page"])],
            "human_reviewed": False,
            "fact_gate_reasons": ["independent_source_review_missing"],
        }
        for c in context
    ]
    return {
        "run": {
            "run_id": run_id,
            **result["query"],
            "status": result["status"],
            "generation_calls": result["generation_calls"],
        },
        "cells": cells,
        "sources": sources,
        "selected_count": len(selected),
        "verified_facts": [],
        "human_reviewed_facts": 0,
        "replay": "passed",
        "semantic_support": "not_assessed",
        "prediction": "ABSTAIN",
        "fact_gate_reasons": result["fact_gate_reasons"],
        "failure": result["failure"],
        "pipeline": None,
    }


def detail(root, run_id, kind="worker"):
    root = root.resolve()
    if kind == "worker":
        return worker_view(root, run_id)
    path = folder(root, kind, run_id)
    state = sealed(path)
    if state["kind"] != "pipeline" or state["run_id"] != run_id or state["verified_facts"]:
        raise ValueError("Invalid pipeline identity/provenance")
    if state["source_workflow_id"]:
        if not RUN.fullmatch(state["source_workflow_id"]):
            raise ValueError("Invalid pipeline source ID")
        source = output_base(root, "qualified-agent-workflows") / state["source_workflow_id"]
        if (
            not RUN.fullmatch(source.name)
            or file_sha(source / "integrity.json") != state["source_seal_sha256"]
        ):
            raise ValueError("Pipeline source seal differs")
        parent.replay(root, source)
    if state["worker_run_id"]:
        child = folder(root, "worker", state["worker_run_id"])
        if file_sha(child / "integrity.json") != state["worker_seal_sha256"]:
            raise ValueError("Pipeline worker seal differs")
        view = worker_view(root, child.name)
        if state["query"] != {key: view["run"][key] for key in Query.model_fields}:
            raise ValueError("Pipeline and worker questions differ")
        view["pipeline"] = state
        return view
    return {
        "run": {
            "run_id": run_id,
            **state["query"],
            "status": state["status"],
            "generation_calls": state["generation_calls"],
        },
        "cells": [],
        "sources": [],
        "selected_count": 0,
        "verified_facts": [],
        "human_reviewed_facts": 0,
        "replay": "journal_checked; pipeline_stopped",
        "semantic_support": "not_assessed",
        "prediction": "ABSTAIN",
        "fact_gate_reasons": [state["status"]],
        "failure": state["error"],
        "pipeline": state,
    }


def page_image(root, run_id, index):
    if type(index) is not int or not 1 <= index <= 3:
        raise KeyError("Unknown structured PDF page")
    path = folder(root.resolve(), "worker", run_id)
    worker.replay(root.resolve(), path)
    names = sorted(path.glob("table-*.json"))
    if type(index) is not int or not 1 <= index <= len(names):
        raise KeyError("Unknown structured PDF page")
    bundle = json.loads(names[index - 1].read_bytes())
    source, table = bundle["source"], bundle["table"]
    raw = SnapshotStore(root / "data/cache/evidence").read_blob(source["content_hash"])
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        page = pdf.pages[table["page"] - 1]
        if page.rotation or (float(page.width), float(page.height)) != (
            table["width"],
            table["height"],
        ):
            raise ValueError("Structured PDF image geometry differs")
        image = page.to_image(width=1500, antialias=True).original
        out = io.BytesIO()
        image.save(out, format="PNG")
        return out.getvalue()
