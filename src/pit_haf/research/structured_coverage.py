"""Offline development coverage of PDF preparation; no model, answers or gold labels."""

import argparse
import json
import re
import sqlite3
import tempfile
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache, wraps
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import uuid4

from pydantic import Field

from pit_haf.agents import workflow
from pit_haf.backtest.contracts import Contract
from pit_haf.data import catalog, pdf_tables_v09, pdf_text, workflow_retrieval
from pit_haf.data.hub import file_sha
from pit_haf.data.retrieval_scope import resolve_scope
from pit_haf.data.snapshots import SnapshotStore
from pit_haf.llm.ollama import write_json
from pit_haf.research import reports, structured_worker, table_context
from pit_haf.research.calendar_audit import decode, output_base

PROFILE = "configs/structured_coverage_v0_1.json"
NAMESPACE = "structured-coverage"
DEPENDENCIES = (
    *structured_worker.DEPENDENCIES,
    structured_worker.PROFILE,
    "configs/qualified_workflow_v0_1.json",
)
SOURCES = {**structured_worker.SOURCES, "coverage_runner.py": None}
ERRORS = (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error)
_CACHE_LOCK = Lock()


class Config(Contract):
    protocol: Literal["structured_preparation_coverage_v0.1"]
    status: Literal["development_not_frozen"]
    case_index: Literal["data/development/v0.2/case_index.json"]
    case_index_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    max_cases: Literal[24]
    query_forms: list[Literal["original", "explicit_pack_period"]]
    modes: list[Literal["exploratory_current", "strict_point_in_time"]]
    strict_decision_at: Literal["2024-12-31T16:59:59+00:00"]
    max_cached_documents: Literal[3]
    max_cached_document_pages: Literal[400]
    max_generation_calls: Literal[0]


@contextmanager
def bounded_pdf_cache():
    """CLI-only, byte-keyed cache; return fresh lists and restore the frozen function even on errors."""
    if not _CACHE_LOCK.acquire(blocking=False):
        raise RuntimeError("A coverage preparation cache is already active in this process")
    original = pdf_text.extract_text_pages

    @lru_cache(maxsize=3)
    def parse(payload, content_hash, max_pages, numbers):
        return tuple(original(payload, content_hash, max_pages=max_pages, numbers=numbers))

    def cached(payload, content_hash, *, max_pages, numbers=None):
        if max_pages > 400:
            raise ValueError("Coverage cache exceeds the pinned 400-page document budget")
        return list(
            parse(
                payload,
                content_hash,
                max_pages,
                tuple(sorted(set(numbers))) if numbers is not None else None,
            )
        )

    pdf_text.extract_text_pages = cached
    try:
        yield
    finally:
        pdf_text.extract_text_pages = original
        parse.cache_clear()
        _CACHE_LOCK.release()


def with_pdf_cache(function):
    @wraps(function)
    def invoke(*args, **kwargs):
        with bounded_pdf_cache():
            return function(*args, **kwargs)

    return invoke


def config_from(raw):
    config = Config.model_validate_json(raw)
    if config.query_forms != ["original", "explicit_pack_period"] or config.modes != [
        "exploratory_current",
        "strict_point_in_time",
    ]:
        raise ValueError("Coverage requires both fixed query forms and both time modes")
    return config


def local_path(root, relative):
    relative = str(relative).replace("\\", "/")
    if not relative or ":" in relative or ".." in relative.split("/"):
        raise ValueError("Coverage dependency must be project-relative")
    path = root / relative
    if Path(relative).is_absolute() or path.resolve() != path or not path.is_relative_to(root):
        raise ValueError("Coverage dependency cannot be redirected")
    return path


def cases_from(index, maximum):
    """Only question/issuer/report-period metadata; references and answers are never inputs."""
    rows, seen = [], set()
    if not 1 <= len(index["index"]) <= maximum or index["cases"] != len(index["index"]):
        raise ValueError("Invalid development case count/budget")
    for item in index["index"]:
        case_id, ticker, question = item["case_id"], item["ticker"], item["question"]
        period = item["retrieval_scope"]["reporting_period"]
        if (
            not isinstance(case_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", case_id)
            or case_id in seen
            or not isinstance(question, str)
            or not question.strip()
            or len(question) > 1000
            or not isinstance(period, str)
            or not re.fullmatch(r"(?:19|20)\d{2}", period)
            or ticker != item["retrieval_scope"]["ticker"]
        ):
            raise ValueError("Invalid/duplicate case or missing annual pack period")
        seen.add(case_id)
        rows.append(
            {
                "case_id": case_id,
                "ticker": ticker,
                "question": question,
                "pack_reporting_period": period,
            }
        )
    return rows


def query_for(case, form, mode, config, *, test_fixture=False):
    question = case["question"]
    if form == "explicit_pack_period":
        question += "\nPhạm vi tài liệu: báo cáo năm " + case["pack_reporting_period"] + "."
    return workflow.Query(
        ticker=case["ticker"],
        question=question,
        mode=mode,
        decision_at=config.strict_decision_at if mode == "strict_point_in_time" else None,
        run_kind="test_fixture" if test_fixture else "development_evidence_workflow",
    )


class PinnedRetriever(workflow_retrieval.Retriever):
    """Reuse the frozen retrieval algorithm with one pinned catalog and shared gateway result."""

    def __init__(self, root, query, config, folder, policy, allowed, pinned, binding):
        self.root, self.query, self.config, self.folder, self.policy = (
            root,
            query,
            config,
            folder,
            policy,
        )
        self.allowed, self.catalog, self.binding = allowed, pinned, binding


def bundles_from(root, query, config, reply):
    bundles, seen = [], set()
    for packet in reply.packets:
        key = packet.source.version_id, packet.passage.page
        if key in seen:
            continue
        if len(seen) >= config.max_pdf_pages:
            raise ValueError("Structured PDF page budget exceeded")
        seen.add(key)
        raw = SnapshotStore(root / "data/cache/evidence").read_blob(packet.source.content_hash)
        table = pdf_tables_v09.extract_page(raw, packet.source.content_hash, packet.passage.page)
        bundles.append({"source": packet.source.model_dump(mode="json"), "table": table})
    return bundles


def prepare_one(
    root,
    folder,
    query,
    policy,
    parent_config,
    worker_config,
    allowed,
    pinned,
    binding,
    *,
    retrieve=None,
):
    """A preparation result is never a model selection or a verified answer."""
    row = {
        "query": query.model_dump(),
        "status": None,
        "error": None,
        "passages": 0,
        "pages": [],
        "raw_cells": 0,
        "context_cells": 0,
        "generation_calls": 0,
        "verified_facts": [],
        "semantic_support": "not_assessed",
    }
    scope = resolve_scope(query.question, query.ticker)
    if (
        query.ticker not in policy["entities"]
        or not scope.reporting_period
        or not re.fullmatch(r"(?:19|20)\d{2}", scope.reporting_period)
    ):
        row["status"] = "unsupported_question"
        return row
    provider = retrieve or PinnedRetriever(
        root, query, parent_config, folder, policy, allowed, pinned, binding
    )
    stage = "retrieval"
    try:
        reply = workflow.Retrieval.model_validate(provider("fundamental").model_dump())
        workflow.validate_context(query, parent_config, "fundamental", reply)
        workflow_retrieval.guard_reply(query, "fundamental", reply, policy)
        if allowed is not None and any(p.source.version_id not in allowed for p in reply.packets):
            raise ValueError("Coverage retrieval bypassed captured gateway allowlist")
        write_json(folder / "retrieval.json", reply.model_dump(mode="json"))
        row["passages"] = len(reply.packets)
        stage = "preparation"
        bundles = bundles_from(root, query, worker_config, reply)
        context, audit = structured_worker.core.prepare(
            query,
            worker_config,
            bundles,
            context_policy=table_context.load_policy(root),
            entity_policy=policy,
        )
        for number, bundle in enumerate(bundles, 1):
            write_json(folder / f"table-{number:02d}.json", bundle)
        write_json(folder / "context.json", context)
        write_json(folder / "audit.json", audit)
        row.update(
            pages=[
                {
                    "version_id": b["source"]["version_id"],
                    "page": b["table"]["page"],
                    "content_hash": b["source"]["content_hash"],
                }
                for b in bundles
            ],
            raw_cells=sum(len(b["table"]["cells"]) for b in bundles),
            context_cells=len(context),
            status="candidates_prepared"
            if context
            else ("no_structured_candidates" if reply.packets else "no_passages"),
        )
    except ERRORS as exc:
        row.update(status="failed_" + stage, error=str(exc)[:1000])
    return row


def summary(rows):
    groups = []
    for form in ["original", "explicit_pack_period"]:
        for mode in ["exploratory_current", "strict_point_in_time"]:
            group = [r for r in rows if r["query_form"] == form and r["query"]["mode"] == mode]
            groups.append(
                {
                    "query_form": form,
                    "mode": mode,
                    "cases": len(group),
                    "statuses": dict(sorted(Counter(r["status"] for r in group).items())),
                    "context_cells": sum(r["context_cells"] for r in group),
                }
            )
    return {
        "groups": groups,
        "rows": len(rows),
        "generation_calls": 0,
        "verified_facts": [],
        "independent_gold": False,
        "semantic_accuracy": None,
        "research_result": False,
        "historical_availability_validated": False,
        "selection_performed": False,
    }


def files(folder):
    result = {}
    for path in sorted(folder.rglob("*")):
        if (
            path.is_symlink()
            or (hasattr(path, "is_junction") and path.is_junction())
            or path.resolve() != path
        ):
            raise ValueError("Coverage archive cannot contain redirected paths")
        if path.is_file() and path != folder / "integrity.json":
            if path.stat().st_size > 32 * 1024 * 1024 or len(result) >= 4096:
                raise ValueError("Coverage archive exceeds file budget")
            result[path.relative_to(folder).as_posix()] = file_sha(path)
    return result


def seal(folder):
    write_json(folder / "integrity.json", {"files": files(folder)})


def code_paths():
    return {
        name: Path(module.__file__) if module else Path(__file__)
        for name, module in SOURCES.items()
    }


@with_pdf_cache
def build(root, config_bytes=None, *, test_fixture=False, retrieve=None):
    root = root.resolve()
    if retrieve is not None and not test_fixture:
        raise ValueError("Injected retrieval requires an explicit test fixture")
    raw = config_bytes if config_bytes is not None else (root / PROFILE).read_bytes()
    config = config_from(raw)
    index_path = local_path(root, config.case_index)
    if file_sha(index_path) != config.case_index_sha256:
        raise ValueError("Pinned case index checksum differs")
    index = decode(index_path.read_bytes())
    cases = cases_from(index, config.max_cases)
    path = output_base(root, NAMESPACE) / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    path.mkdir(parents=True)
    (path / "config.json").write_bytes(raw)
    write_json(path / "cases.json", cases)
    policy = workflow_retrieval.load_policy((root / workflow_retrieval.PROFILE).read_bytes())
    parent_config = structured_worker.parent.workflow.Config.model_validate_json(
        (root / "configs/qualified_workflow_v0_1.json").read_bytes()
    )
    worker_config = structured_worker.core.Config.model_validate_json(
        (root / structured_worker.PROFILE).read_bytes()
    )
    registry = root / "data/cache/evidence/registry.sqlite3"
    registry_before = file_sha(registry)
    binding = {k: index[k] for k in ["snapshot", "summary_sha256", "catalog_sha256"]}
    snapshot = local_path(root, binding["snapshot"])
    pinned = None
    rows = []
    for mode in config.modes:
        allowed, audit = reports.retrieval_access(
            root, mode, config.strict_decision_at if mode == "strict_point_in_time" else None
        )
        write_json(
            path / f"gateway-{mode}.json",
            {"allowed": sorted(allowed) if allowed is not None else None, "audit": audit},
        )
        if allowed != set() and retrieve is None:
            pinned = catalog.Catalog(root, snapshot)
            if (
                file_sha(snapshot) != binding["summary_sha256"]
                or file_sha(pinned.path) != binding["catalog_sha256"]
            ):
                raise ValueError("Pinned case catalog checksum differs")
        for form in config.query_forms:
            for case in cases:
                number = len(rows) + 1
                destination = path / f"case-{number:03d}"
                destination.mkdir()
                query = query_for(case, form, mode, config, test_fixture=test_fixture)
                row = prepare_one(
                    root,
                    destination,
                    query,
                    policy,
                    parent_config,
                    worker_config,
                    allowed,
                    pinned,
                    binding,
                    retrieve=retrieve(query) if retrieve else None,
                )
                row.update(case_id=case["case_id"], query_form=form, row_id=number)
                write_json(destination / "result.json", row)
                rows.append(row)
                print(
                    json.dumps(
                        {
                            "row": number,
                            "case": case["case_id"],
                            "form": form,
                            "mode": mode,
                            "status": row["status"],
                            "cells": row["context_cells"],
                        }
                    ),
                    flush=True,
                )
    if file_sha(registry) != registry_before:
        raise ValueError("Registry changed during coverage; do not aggregate a moving cohort")
    result = summary(rows)
    write_json(path / "result.json", result)
    for name, source in code_paths().items():
        (path / name).write_bytes(source.read_bytes())
    write_json(
        path / "manifest.json",
        {
            "protocol": config.protocol,
            "run_kind": "test_fixture" if test_fixture else "development_preparation_only",
            "config_sha256": file_sha(path / "config.json"),
            "cases_sha256": file_sha(path / "cases.json"),
            "case_index_sha256": config.case_index_sha256,
            "catalog_binding": binding,
            "registry_sha256": registry_before,
            "dependencies": {p: file_sha(root / p) for p in DEPENDENCIES},
            "code_hashes": {name: file_sha(path / name) for name in code_paths()},
            "generation_calls": 0,
            "references_consumed": False,
            "independent_gold": False,
        },
    )
    seal(path)
    return path, result


@with_pdf_cache
def replay(root, path, *, retrieve=None):
    root, path = root.resolve(), Path(path).absolute()
    if (
        not re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{8}", path.name)
        or path.parent != output_base(root, NAMESPACE)
        or path.resolve() != path
    ):
        raise ValueError("Replay must select a project coverage archive")
    recorded = decode((path / "integrity.json").read_bytes())["files"]
    if recorded != files(path):
        raise ValueError("Coverage file set/hash differs")
    manifest = decode((path / "manifest.json").read_bytes())
    config = config_from((path / "config.json").read_bytes())
    test_fixture = manifest["run_kind"] == "test_fixture"
    if retrieve is not None and not test_fixture:
        raise ValueError("Injected replay retrieval requires a test fixture")
    index_path = local_path(root, config.case_index)
    if (
        file_sha(index_path) != config.case_index_sha256
        or manifest["config_sha256"] != file_sha(path / "config.json")
        or manifest["case_index_sha256"] != config.case_index_sha256
        or manifest["dependencies"] != {p: file_sha(root / p) for p in DEPENDENCIES}
        or manifest["code_hashes"] != {n: file_sha(p) for n, p in code_paths().items()}
        or any(file_sha(path / n) != h for n, h in manifest["code_hashes"].items())
        or manifest["registry_sha256"] != file_sha(root / "data/cache/evidence/registry.sqlite3")
        or manifest["protocol"] != config.protocol
        or manifest["generation_calls"] != 0
        or manifest["references_consumed"] is not False
        or manifest["independent_gold"] is not False
        or manifest["run_kind"] not in {"test_fixture", "development_preparation_only"}
    ):
        raise ValueError("Coverage code/config/provenance dependencies differ")
    index = decode(index_path.read_bytes())
    cases = cases_from(index, config.max_cases)
    if (
        decode((path / "cases.json").read_bytes()) != cases
        or manifest["cases_sha256"] != file_sha(path / "cases.json")
        or manifest["catalog_binding"]
        != {k: index[k] for k in ["snapshot", "summary_sha256", "catalog_sha256"]}
    ):
        raise ValueError("Coverage case identities or catalog binding differ")
    # Recompute the ranking and raw PDF tables in temporary scratch space, never in saved runs.
    scratch_base = output_base(root, "structured-coverage-replay-tmp")
    scratch_base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch_base) as scratch:
        scratch = Path(scratch)
        expected_rows, pinned = [], None
        policy = workflow_retrieval.load_policy((root / workflow_retrieval.PROFILE).read_bytes())
        parent_config = structured_worker.parent.workflow.Config.model_validate_json(
            (root / "configs/qualified_workflow_v0_1.json").read_bytes()
        )
        worker_config = structured_worker.core.Config.model_validate_json(
            (root / structured_worker.PROFILE).read_bytes()
        )
        for mode in config.modes:
            allowed, audit = reports.retrieval_access(
                root, mode, config.strict_decision_at if mode == "strict_point_in_time" else None
            )
            gateway = {"allowed": sorted(allowed) if allowed is not None else None, "audit": audit}
            if decode((path / f"gateway-{mode}.json").read_bytes()) != gateway:
                raise ValueError("Coverage gateway cohort differs")
            if allowed != set() and retrieve is None:
                pinned = catalog.Catalog(root, local_path(root, index["snapshot"]))
                if (
                    file_sha(pinned.summary_path) != index["summary_sha256"]
                    or file_sha(pinned.path) != index["catalog_sha256"]
                ):
                    raise ValueError("Coverage catalog binding differs")
            for form in config.query_forms:
                for case in cases:
                    number = len(expected_rows) + 1
                    dest = scratch / f"case-{number:03d}"
                    dest.mkdir()
                    query = query_for(case, form, mode, config, test_fixture=test_fixture)
                    row = prepare_one(
                        root,
                        dest,
                        query,
                        policy,
                        parent_config,
                        worker_config,
                        allowed,
                        pinned,
                        manifest["catalog_binding"],
                        retrieve=retrieve(query) if retrieve else None,
                    )
                    row.update(case_id=case["case_id"], query_form=form, row_id=number)
                    write_json(dest / "result.json", row)
                    saved = path / dest.name
                    if files(dest) != files(saved):
                        raise ValueError("Recomputed coverage retrieval/table/context differs")
                    expected_rows.append(row)
        expected = summary(expected_rows)
        if expected != decode((path / "result.json").read_bytes()):
            raise ValueError("Coverage aggregate differs")
    expected_names = {
        "config.json",
        "cases.json",
        "manifest.json",
        "result.json",
        *code_paths(),
        *(f"gateway-{mode}.json" for mode in config.modes),
    }
    expected_names.update(
        name
        for name in recorded
        if re.fullmatch(
            r"case-\d{3}/(?:result|retrieval|context|audit|ranking-fundamental-evaluator-only|table-0[1-3])\.json",
            name,
        )
        and 1 <= int(name[5:8]) <= len(expected_rows)
    )
    if set(recorded) != expected_names:
        raise ValueError("Unknown coverage archive artifact path")
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    path, result = (
        (args.replay, replay(args.root, args.replay)) if args.replay else build(args.root)
    )
    print(json.dumps({"path": str(path), **result}, ensure_ascii=False))


if __name__ == "__main__":
    main()
