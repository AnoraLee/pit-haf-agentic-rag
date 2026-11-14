"""Bounded comparison engine for statically registered page-policy variants; no generation."""

import argparse
import json
import re
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Literal
from uuid import uuid4

from pydantic import Field

from pit_haf.agents import workflow
from pit_haf.backtest.contracts import Contract
from pit_haf.data import catalog
from pit_haf.data.hub import file_sha
from pit_haf.data.retrieval_scope import DocumentReportScope, check_document_scope, resolve_scope
from pit_haf.llm.ollama import write_json
from pit_haf.research import qualified_table_coverage as previous
from pit_haf.research import structured_coverage as base
from pit_haf.research import table_preparation
from pit_haf.research.calendar_audit import output_base


@dataclass(frozen=True)
class Variant:
    protocol: str
    namespace: str
    profile: str
    baseline_metadata: str
    policy: ModuleType
    wrapper: Path
    parser: ModuleType
    dependencies: tuple[str, ...]


class Config(Contract):
    protocol: str = Field(pattern=r"^[a-z0-9_.]+$")
    status: Literal["development_not_frozen"]
    baseline_metadata_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    policy_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    max_generation_calls: Literal[0]
    dependency_sha256: dict[str, str]


def code_paths(variant):
    return {
        **previous.code_paths(),
        "comparison_engine.py": Path(__file__),
        "page_variant.py": variant.wrapper,
        "page_policy_variant.py": Path(variant.policy.__file__),
        "variant_parser.py": Path(variant.parser.__file__),
        "table_preparation.py": Path(table_preparation.__file__),
    }


def inputs(root, variant, raw, test_fixture):
    config = Config.model_validate_json(raw)
    if (
        config.protocol != variant.protocol
        or file_sha(root / variant.policy.PROFILE) != config.policy_sha256
    ):
        raise ValueError("Comparison variant/policy differs")
    variant.policy.load_policy(root)
    if set(config.dependency_sha256) != set(variant.dependencies) or any(
        file_sha(root / p) != h for p, h in config.dependency_sha256.items()
    ):
        raise ValueError("Comparison parser dependency differs")
    if file_sha(root / variant.baseline_metadata) != config.baseline_metadata_sha256:
        raise ValueError("Comparison baseline metadata differs")
    metadata = json.loads((root / variant.baseline_metadata).read_bytes())
    if metadata["protocol"] != "qualified_table_preparation_v0.1":
        raise ValueError("Unknown comparison baseline protocol")
    folder = base.local_path(root, metadata["run"]["path"])
    if (
        folder.parent != output_base(root, previous.NAMESPACE)
        or not re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{8}", folder.name)
        or file_sha(folder / "integrity.json") != metadata["run"]["integrity_sha256"]
        or json.loads((folder / "integrity.json").read_bytes())["files"] != base.files(folder)
    ):
        raise ValueError("Comparison baseline archive differs")
    old_config, ancestor, original_manifest, ancestor_rows = previous.inputs(
        root, (folder / "config.json").read_bytes(), test_fixture
    )
    manifest = json.loads((folder / "manifest.json").read_bytes())
    expected = {
        "protocol": old_config.protocol,
        "run_kind": "test_fixture" if test_fixture else "development_preparation_only",
        "config_sha256": file_sha(folder / "config.json"),
        "baseline_metadata_sha256": old_config.baseline_metadata_sha256,
        "baseline_path": ancestor.relative_to(root).as_posix(),
        "baseline_integrity_sha256": file_sha(ancestor / "integrity.json"),
        "page_policy_sha256": old_config.page_policy_sha256,
        "code_hashes": {n: file_sha(p) for n, p in previous.code_paths().items()},
        "generation_calls": 0,
        "independent_gold": False,
        "references_consumed": False,
    }
    if manifest != expected or any(
        file_sha(folder / n) != h for n, h in manifest["code_hashes"].items()
    ):
        raise ValueError("Comparison baseline code/config/provenance differs")
    rows = [
        json.loads((folder / f"case-{i:03d}/result.json").read_bytes())
        for i in range(1, len(ancestor_rows) + 1)
    ]
    result = previous.prior.comparison(ancestor_rows, rows)
    result["comparison_type"] = (
        "development; pinned readable PDF and unchanged passage/context bounds; not final ablation"
    )
    if result != json.loads((folder / "result.json").read_bytes()):
        raise ValueError("Comparison baseline rows differ")
    return config, folder, original_manifest, rows


def retrieve(root, query, config, entity, allowed, pinned, selected, session, policy_sha):
    labels = base.workflow_retrieval.labels(entity, query.ticker)
    trace = {"selected": selected, "page_policy_sha256": policy_sha}
    if allowed == set() or selected is None:
        return workflow.Retrieval(packets=[], entity_review_labels=labels), {
            **trace,
            "stop_reason": "empty_gateway_or_no_selected_pdf",
        }
    scope = DocumentReportScope(
        **resolve_scope(query.question, query.ticker).model_dump(),
        version_id=selected["version_id"],
    )
    check_document_scope(pinned, scope, allowed)
    data, hits, detail = base.pdf_text.search_pdf_text(
        pinned,
        query.question,
        scope=scope,
        allowed_versions=allowed,
        page_policy=session.gate(pinned, scope, allowed),
    )
    trace["financial_retrieval"] = detail
    eligible = []
    for hit in hits:
        source = next(v for v in data.versions if v.version_id == hit.version_id)
        if not base.workflow_retrieval.entity_check(
            entity, query.ticker, "fundamental", source, hit.text
        ):
            eligible.append(hit)
    chosen = base.reports.select_context(
        data,
        eligible,
        query.ticker,
        mode=query.mode,
        decision_at=query.decision_at,
        allowed_versions=allowed,
        scope=scope,
    )
    packets = []
    used = 0
    for item in chosen[: config.max_passages_per_role]:
        span = item["passage"]
        size = min(len(span["text"]), config.max_context_characters - used)
        if size < 12:
            break
        span.update(text=span["text"][:size], end=span["start"] + size)
        page = next(
            p for p in data.pages if (p.version_id, p.page) == (span["version_id"], span["page"])
        )
        packets.append(
            workflow.Packet.model_validate(
                {
                    **item,
                    "evidence_id": f"S{len(packets) + 1}",
                    "page": page.model_dump(mode="json"),
                }
            )
        )
        used += size
    reply = workflow.Retrieval(packets=packets, entity_review_labels=labels)
    workflow.validate_context(query, config, "fundamental", reply)
    return base.workflow_retrieval.guard_reply(query, "fundamental", reply, entity), trace


def evaluate(root, variant, destination, config, old, original_manifest, old_rows):
    entity = base.workflow_retrieval.load_policy(
        (root / base.workflow_retrieval.PROFILE).read_bytes()
    )
    pc = base.structured_worker.parent.workflow.Config.model_validate_json(
        (root / "configs/qualified_workflow_v0_1.json").read_bytes()
    )
    wc = base.structured_worker.core.Config.model_validate_json(
        (root / base.structured_worker.PROFILE).read_bytes()
    )
    session = variant.policy.Session(root)
    rows = []
    active = None
    allowed = None
    pinned = None
    for prior in old_rows:
        query = workflow.Query.model_validate(prior["query"])
        if active != query.mode:
            allowed, audit = base.reports.retrieval_access(root, query.mode, query.decision_at)
            gateway = {"allowed": sorted(allowed) if allowed is not None else None, "audit": audit}
            if gateway != json.loads((old / f"gateway-{query.mode}.json").read_bytes()):
                raise ValueError("Comparison gateway differs")
            write_json(destination / f"gateway-{query.mode}.json", gateway)
            if allowed != set():
                binding = original_manifest["catalog_binding"]
                pinned = catalog.Catalog(root, base.local_path(root, binding["snapshot"]))
                if (
                    file_sha(pinned.summary_path) != binding["summary_sha256"]
                    or file_sha(pinned.path) != binding["catalog_sha256"]
                ):
                    raise ValueError("Comparison catalog differs")
            active = query.mode
        folder = destination / f"case-{prior['row_id']:03d}"
        folder.mkdir()
        row = {
            **prior,
            "error": None,
            "status": "unsupported_question",
            "passages": 0,
            "pages": [],
            "raw_cells": 0,
            "context_cells": 0,
        }
        if prior["status"] != "unsupported_question":
            selected = json.loads(
                (old / folder.name / "ranking-fundamental-evaluator-only.json").read_bytes()
            )["selected"]
            stage = "retrieval"
            try:
                reply, trace = retrieve(
                    root,
                    query,
                    pc,
                    entity,
                    allowed,
                    pinned,
                    selected,
                    session,
                    config.policy_sha256,
                )
                write_json(folder / "ranking-fundamental-evaluator-only.json", trace)
                write_json(folder / "retrieval.json", reply.model_dump(mode="json"))
                row["passages"] = len(reply.packets)
                stage = "preparation"
                bundles, context, audit = table_preparation.prepare(
                    root, query, reply, wc, entity, variant.parser
                )
                for i, bundle in enumerate(bundles, 1):
                    write_json(folder / f"table-{i:02d}.json", bundle)
                write_json(folder / "context.json", context)
                write_json(folder / "audit.json", audit)
                row.update(
                    raw_cells=sum(len(b["table"]["cells"]) for b in bundles),
                    context_cells=len(context),
                    pages=[
                        {
                            "version_id": b["source"]["version_id"],
                            "content_hash": b["source"]["content_hash"],
                            "page": b["table"]["page"],
                        }
                        for b in bundles
                    ],
                    status="candidates_prepared"
                    if context
                    else "no_structured_candidates"
                    if reply.packets
                    else "no_passages",
                )
            except base.ERRORS as exc:
                row.update(status="failed_" + stage, error=str(exc)[:1000])
        write_json(folder / "result.json", row)
        rows.append(row)
    if (
        file_sha(root / "data/cache/evidence/registry.sqlite3")
        != original_manifest["registry_sha256"]
    ):
        raise ValueError("Comparison registry changed")
    result = previous.prior.comparison(old_rows, rows)
    result["comparison_type"] = (
        "development; pinned PDF and passage/context bounds; extra geometry work; not final ablation"
    )
    return result


def manifest_for(root, variant, config, folder, old, test_fixture):
    return {
        "protocol": variant.protocol,
        "run_kind": "test_fixture" if test_fixture else "development_preparation_only",
        "config_sha256": file_sha(folder / "config.json"),
        "policy_sha256": config.policy_sha256,
        "baseline_metadata_sha256": config.baseline_metadata_sha256,
        "baseline_path": old.relative_to(root).as_posix(),
        "baseline_integrity_sha256": file_sha(old / "integrity.json"),
        "code_hashes": {n: file_sha(p) for n, p in code_paths(variant).items()},
        "generation_calls": 0,
        "independent_gold": False,
        "references_consumed": False,
        "dependencies": config.dependency_sha256,
    }


@base.with_pdf_cache
def build(root, variant, config_bytes=None, *, test_fixture=False):
    root = root.resolve()
    raw = config_bytes if config_bytes is not None else (root / variant.profile).read_bytes()
    config, old, original_manifest, rows = inputs(root, variant, raw, test_fixture)
    folder = output_base(root, variant.namespace) / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    (folder / "config.json").write_bytes(raw)
    (folder / "policy.json").write_bytes((root / variant.policy.PROFILE).read_bytes())
    for i, p in enumerate(variant.dependencies, 1):
        (folder / f"dependency-{i:02d}.json").write_bytes((root / p).read_bytes())
    result = evaluate(root, variant, folder, config, old, original_manifest, rows)
    write_json(folder / "result.json", result)
    for name, path in code_paths(variant).items():
        (folder / name).write_bytes(path.read_bytes())
    write_json(
        folder / "manifest.json", manifest_for(root, variant, config, folder, old, test_fixture)
    )
    base.seal(folder)
    return folder, result


@base.with_pdf_cache
def replay(root, variant, folder, *, test_fixture=False):
    root, folder = root.resolve(), Path(folder).absolute()
    if (
        folder.parent != output_base(root, variant.namespace)
        or folder.resolve() != folder
        or not re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{8}", folder.name)
    ):
        raise ValueError("Invalid comparison locator")
    recorded = json.loads((folder / "integrity.json").read_bytes())["files"]
    if recorded != base.files(folder):
        raise ValueError("Comparison archive hash differs")
    config, old, original_manifest, rows = inputs(
        root, variant, (folder / "config.json").read_bytes(), test_fixture
    )
    expected = manifest_for(root, variant, config, folder, old, test_fixture)
    if (
        json.loads((folder / "manifest.json").read_bytes()) != expected
        or (folder / "policy.json").read_bytes() != (root / variant.policy.PROFILE).read_bytes()
        or any(file_sha(folder / n) != h for n, h in expected["code_hashes"].items())
        or any(
            (folder / f"dependency-{i:02d}.json").read_bytes() != (root / p).read_bytes()
            for i, p in enumerate(variant.dependencies, 1)
        )
    ):
        raise ValueError("Comparison code/config/provenance differs")
    temp = output_base(root, variant.namespace + "-replay-tmp")
    temp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp) as scratch:
        scratch = Path(scratch)
        result = evaluate(root, variant, scratch, config, old, original_manifest, rows)
        if result != json.loads((folder / "result.json").read_bytes()):
            raise ValueError("Recomputed comparison result differs")
        files = base.files(scratch)
        if any(recorded.get(p) != h for p, h in files.items()) or set(recorded) != {
            "config.json",
            "policy.json",
            "manifest.json",
            "result.json",
            *code_paths(variant),
            *files,
            *(f"dependency-{i:02d}.json" for i in range(1, len(variant.dependencies) + 1)),
        }:
            raise ValueError("Recomputed comparison source/context differs")
    return result


def main(variant):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    path, result = (
        (args.replay, replay(args.root, variant, args.replay))
        if args.replay
        else build(args.root, variant)
    )
    print(
        json.dumps(
            {
                "path": str(path),
                "groups": result["groups"],
                "status_transitions": result["status_transitions"],
                "generation_calls": 0,
            }
        )
    )
