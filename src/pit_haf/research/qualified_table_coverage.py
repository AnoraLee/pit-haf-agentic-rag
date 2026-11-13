"""Same-page scoped tables from pinned readable PDFs; no model or reviewed facts."""

import argparse
import json
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import Field

from pit_haf.agents import workflow
from pit_haf.backtest.contracts import Contract
from pit_haf.data import catalog
from pit_haf.data import pdf_tables_v10 as tables
from pit_haf.data import qualified_table_pages as pages
from pit_haf.data.evidence import EvidenceVersion
from pit_haf.data.hub import file_sha
from pit_haf.data.retrieval_scope import DocumentReportScope, check_document_scope, resolve_scope
from pit_haf.data.snapshots import SnapshotStore
from pit_haf.llm.ollama import write_json
from pit_haf.research import readable_coverage as prior
from pit_haf.research import structured_coverage as base
from pit_haf.research.calendar_audit import output_base

PROFILE = "configs/qualified_table_coverage_v0_1.json"
NAMESPACE = "qualified-table-coverage"


class Config(Contract):
    protocol: Literal["qualified_table_preparation_v0.1"]
    baseline_metadata: Literal["data/development/readable-coverage-v0.1/manifest.json"]
    baseline_metadata_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    page_policy_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    max_generation_calls: Literal[0]


def code_paths():
    return {
        **prior.code_paths(),
        "qualified_pages.py": Path(pages.__file__),
        "tables_v10.py": Path(tables.__file__),
        "qualified_table_runner.py": Path(__file__),
    }


def baseline(root, config, test_fixture):
    if file_sha(root / config.baseline_metadata) != config.baseline_metadata_sha256:
        raise ValueError("Qualified table baseline metadata differs")
    metadata = json.loads((root / config.baseline_metadata).read_bytes())
    folder = base.local_path(root, metadata["run"]["path"])
    if (
        folder.parent != output_base(root, prior.NAMESPACE)
        or file_sha(folder / "integrity.json") != metadata["run"]["integrity_sha256"]
        or json.loads((folder / "integrity.json").read_bytes())["files"] != base.files(folder)
    ):
        raise ValueError("Qualified table baseline archive differs")
    _, _, original, original_manifest, original_rows = prior.inputs(
        root, (folder / "config.json").read_bytes(), test_fixture=test_fixture
    )
    manifest = json.loads((folder / "manifest.json").read_bytes())
    if (
        manifest["code_hashes"] != {n: file_sha(p) for n, p in prior.code_paths().items()}
        or manifest["run_kind"]
        != ("test_fixture" if test_fixture else "development_preparation_only")
        or manifest["baseline_integrity_sha256"] != file_sha(original / "integrity.json")
        or manifest["generation_calls"] != 0
        or manifest["independent_gold"] is not False
        or manifest["references_consumed"] is not False
    ):
        raise ValueError("Qualified table baseline provenance differs")
    rows = [
        json.loads((folder / f"case-{i:03d}/result.json").read_bytes())
        for i in range(1, len(original_rows) + 1)
    ]
    if prior.comparison(original_rows, rows) != json.loads((folder / "result.json").read_bytes()):
        raise ValueError("Qualified table baseline rows differ")
    return folder, original_manifest, rows


def prepare(root, query, reply, config, entity):
    bundles, seen = [], set()
    for packet in reply.packets:
        key = packet.source.version_id, packet.passage.page
        if key in seen:
            continue
        if len(seen) >= config.max_pdf_pages:
            raise ValueError("Qualified table page budget exceeded")
        seen.add(key)
        raw = SnapshotStore(root / "data/cache/evidence").read_blob(packet.source.content_hash)
        bundles.append(
            {
                "source": packet.source.model_dump(mode="json"),
                "table": tables.extract_page(raw, packet.source.content_hash, packet.passage.page),
            }
        )
    return bundles, *context(query, config, bundles, entity, base.table_context.load_policy(root))


def context(query, config, bundles, entity, context_policy):
    scope = resolve_scope(query.question, query.ticker)
    identities = [(b["source"]["version_id"], b["table"]["page"]) for b in bundles]
    if (
        len(bundles) > config.max_pdf_pages
        or not scope.reporting_period
        or not re.fullmatch(r"(?:19|20)\d{2}", scope.reporting_period)
        or len(set(identities)) != len(identities)
    ):
        raise ValueError("Qualified table scope/page budget differs")
    for bundle in bundles:
        source = EvidenceVersion.model_validate(bundle["source"])
        if not scope.matches(source) or (
            query.run_kind != "test_fixture" and source.data_kind != "real_document"
        ):
            raise ValueError("Qualified table issuer/period/provenance differs")
        if query.mode == "strict_point_in_time" and (
            source.quarantine_reasons("strict")
            or source.available_at is None
            or source.available_at > workflow.instant(query.decision_at)
        ):
            raise ValueError("Qualified table source violates cutoff")
        table = bundle["table"]
        rebuilt = tables.bind_words(
            table["words"],
            width=table["width"],
            height=table["height"],
            content_hash=table["content_hash"],
            page_number=table["page"],
        )
        actual = {k: v for k, v in table.items() if k != "excluded_outside_or_rotated_words"}
        if rebuilt != actual or table["content_hash"] != source.content_hash:
            raise ValueError("Qualified table fields differ from word geometry")
    rows, detail = base.table_context.build_context(
        bundles,
        query=query.question,
        year=scope.reporting_period,
        policy=context_policy,
        max_cells=18,
        max_characters=9000,
    )
    lookup = {
        (b["source"]["version_id"], c["cell_id"]): (b, c)
        for b in bundles
        for c in b["table"]["cells"]
    }
    result, excluded = [], []
    for row in rows:
        bundle, cell = lookup[(row["version_id"], row["cell_id"])]
        reason = base.workflow_retrieval.entity_check(
            entity,
            query.ticker,
            "fundamental",
            EvidenceVersion.model_validate(bundle["source"]),
            row["label"],
        )
        if not reason and (
            row["review_reasons"]
            or row.get("conflict_group_id")
            or cell["structural_status"] != "linked_candidate"
            or any(cell["fields"][k] is None for k in base.structured_worker.core.FIELDS)
        ):
            reason = "incomplete_ambiguous_or_conflicting_cell"
        candidate = {
            **row,
            "model_cell_id": f"C{len(result) + 1}",
            "human_reviewed": False,
            "source_url": bundle["source"]["source_url"],
            "content_hash": bundle["source"]["content_hash"],
            "coordinate_system": bundle["table"]["coordinate_system"],
            "citations": {k: cell["fields"][k] for k in base.structured_worker.core.FIELDS},
        }
        if not reason and (
            len(result) >= config.max_candidates
            or len(
                json.dumps(
                    base.structured_worker.core.compact([*result, candidate]), ensure_ascii=False
                )
            )
            > config.max_model_context_characters
        ):
            reason = "model_context_budget"
        if reason:
            excluded.append({"candidate_id": row["candidate_id"], "reason": reason})
        else:
            result.append(candidate)
    return result, {
        "context_policy": detail,
        "excluded": excluded,
        "context_cells": len(result),
        "semantic_support": "not_assessed",
    }


def retrieve(root, query, parent_config, entity, allowed, pinned, selected):
    labels = base.workflow_retrieval.labels(entity, query.ticker)
    trace = {"selected": selected, "qualified_page_policy_sha256": file_sha(root / pages.PROFILE)}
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
        pinned, query.question, scope=scope, allowed_versions=allowed, page_policy=pages.gate(root)
    )
    trace["financial_retrieval"] = detail
    hits = [
        h
        for h in hits
        if not base.workflow_retrieval.entity_check(
            entity,
            query.ticker,
            "fundamental",
            next(v for v in data.versions if v.version_id == h.version_id),
            h.text,
        )
    ]
    chosen = base.reports.select_context(
        data,
        hits,
        query.ticker,
        mode=query.mode,
        decision_at=query.decision_at,
        allowed_versions=allowed,
        scope=scope,
    )
    packets, used = [], 0
    for item in chosen[: parent_config.max_passages_per_role]:
        span = item["passage"]
        size = min(len(span["text"]), parent_config.max_context_characters - used)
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
    workflow.validate_context(query, parent_config, "fundamental", reply)
    return base.workflow_retrieval.guard_reply(query, "fundamental", reply, entity), trace


def evaluate(root, destination, old_folder, old_manifest, old_rows):
    entity = base.workflow_retrieval.load_policy(
        (root / base.workflow_retrieval.PROFILE).read_bytes()
    )
    pc = base.structured_worker.parent.workflow.Config.model_validate_json(
        (root / "configs/qualified_workflow_v0_1.json").read_bytes()
    )
    wc = base.structured_worker.core.Config.model_validate_json(
        (root / base.structured_worker.PROFILE).read_bytes()
    )
    rows = []
    active = None
    allowed = None
    pinned = None
    for old in old_rows:
        q = workflow.Query.model_validate(old["query"])
        if active != q.mode:
            allowed, audit = base.reports.retrieval_access(root, q.mode, q.decision_at)
            gate = {"allowed": sorted(allowed) if allowed is not None else None, "audit": audit}
            if gate != json.loads((old_folder / f"gateway-{q.mode}.json").read_bytes()):
                raise ValueError("Qualified table gateway differs")
            write_json(destination / f"gateway-{q.mode}.json", gate)
            if allowed != set():
                binding = old_manifest["catalog_binding"]
                pinned = catalog.Catalog(root, base.local_path(root, binding["snapshot"]))
                if (
                    file_sha(pinned.summary_path) != binding["summary_sha256"]
                    or file_sha(pinned.path) != binding["catalog_sha256"]
                ):
                    raise ValueError("Qualified table catalog differs")
            active = q.mode
        folder = destination / f"case-{old['row_id']:03d}"
        folder.mkdir()
        row = {
            **old,
            "status": "unsupported_question",
            "error": None,
            "passages": 0,
            "pages": [],
            "raw_cells": 0,
            "context_cells": 0,
        }
        if old["status"] != "unsupported_question":
            prior_trace = json.loads(
                (old_folder / folder.name / "ranking-fundamental-evaluator-only.json").read_bytes()
            )
            selected = prior_trace.get("document_selection", {}).get("selected")
            stage = "retrieval"
            try:
                reply, trace = retrieve(root, q, pc, entity, allowed, pinned, selected)
                write_json(folder / "ranking-fundamental-evaluator-only.json", trace)
                write_json(folder / "retrieval.json", reply.model_dump(mode="json"))
                row["passages"] = len(reply.packets)
                stage = "preparation"
                bundles, ctx, audit = prepare(root, q, reply, wc, entity)
                for i, bundle in enumerate(bundles, 1):
                    write_json(folder / f"table-{i:02d}.json", bundle)
                write_json(folder / "context.json", ctx)
                write_json(folder / "audit.json", audit)
                row.update(
                    raw_cells=sum(len(b["table"]["cells"]) for b in bundles),
                    context_cells=len(ctx),
                    pages=[
                        {
                            "version_id": b["source"]["version_id"],
                            "page": b["table"]["page"],
                            "content_hash": b["source"]["content_hash"],
                        }
                        for b in bundles
                    ],
                    status="candidates_prepared"
                    if ctx
                    else "no_structured_candidates"
                    if reply.packets
                    else "no_passages",
                )
            except base.ERRORS as exc:
                row.update(status="failed_" + stage, error=str(exc)[:1000])
        write_json(folder / "result.json", row)
        rows.append(row)
    if file_sha(root / "data/cache/evidence/registry.sqlite3") != old_manifest["registry_sha256"]:
        raise ValueError("Registry changed during qualified table run")
    result = prior.comparison(old_rows, rows)
    result["comparison_type"] = (
        "development; pinned readable PDF and unchanged passage/context bounds; not final ablation"
    )
    return result


def inputs(root, raw, test_fixture):
    config = Config.model_validate_json(raw)
    pages.load_policy(root)
    if file_sha(root / pages.PROFILE) != config.page_policy_sha256:
        raise ValueError("Qualified table page policy differs")
    return config, *baseline(root, config, test_fixture)


@base.with_pdf_cache
def build(root, config_bytes=None, *, test_fixture=False):
    root = root.resolve()
    raw = config_bytes if config_bytes is not None else (root / PROFILE).read_bytes()
    config, old, old_manifest, old_rows = inputs(root, raw, test_fixture)
    folder = output_base(root, NAMESPACE) / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    (folder / "config.json").write_bytes(raw)
    result = evaluate(root, folder, old, old_manifest, old_rows)
    write_json(folder / "result.json", result)
    for name, path in code_paths().items():
        (folder / name).write_bytes(path.read_bytes())
    write_json(
        folder / "manifest.json",
        {
            "protocol": config.protocol,
            "run_kind": "test_fixture" if test_fixture else "development_preparation_only",
            "config_sha256": file_sha(folder / "config.json"),
            "baseline_metadata_sha256": config.baseline_metadata_sha256,
            "baseline_path": old.relative_to(root).as_posix(),
            "baseline_integrity_sha256": file_sha(old / "integrity.json"),
            "page_policy_sha256": config.page_policy_sha256,
            "code_hashes": {n: file_sha(p) for n, p in code_paths().items()},
            "generation_calls": 0,
            "independent_gold": False,
            "references_consumed": False,
        },
    )
    base.seal(folder)
    return folder, result


@base.with_pdf_cache
def replay(root, folder, *, test_fixture=False):
    root, folder = root.resolve(), Path(folder).absolute()
    if (
        folder.parent != output_base(root, NAMESPACE)
        or folder.resolve() != folder
        or not re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{8}", folder.name)
    ):
        raise ValueError("Invalid qualified table run")
    saved = json.loads((folder / "integrity.json").read_bytes())["files"]
    if saved != base.files(folder):
        raise ValueError("Qualified table archive hash differs")
    config, old, old_manifest, old_rows = inputs(
        root, (folder / "config.json").read_bytes(), test_fixture
    )
    manifest = json.loads((folder / "manifest.json").read_bytes())
    expected = {
        "protocol": config.protocol,
        "run_kind": "test_fixture" if test_fixture else "development_preparation_only",
        "config_sha256": file_sha(folder / "config.json"),
        "baseline_metadata_sha256": config.baseline_metadata_sha256,
        "baseline_path": old.relative_to(root).as_posix(),
        "baseline_integrity_sha256": file_sha(old / "integrity.json"),
        "page_policy_sha256": config.page_policy_sha256,
        "code_hashes": {n: file_sha(p) for n, p in code_paths().items()},
        "generation_calls": 0,
        "independent_gold": False,
        "references_consumed": False,
    }
    if manifest != expected or any(
        file_sha(folder / n) != h for n, h in manifest["code_hashes"].items()
    ):
        raise ValueError("Qualified table code/config/provenance differs")
    temp = output_base(root, "qualified-table-replay-tmp")
    temp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp) as scratch:
        scratch = Path(scratch)
        result = evaluate(root, scratch, old, old_manifest, old_rows)
        if result != json.loads((folder / "result.json").read_bytes()):
            raise ValueError("Recomputed qualified table result differs")
        files = base.files(scratch)
        if any(saved.get(p) != h for p, h in files.items()) or set(saved) != {
            "config.json",
            "manifest.json",
            "result.json",
            *code_paths(),
            *files,
        }:
            raise ValueError("Recomputed qualified table sources/context differ")
    return result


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


if __name__ == "__main__":
    main()
