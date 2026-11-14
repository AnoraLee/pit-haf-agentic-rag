"""Source/time/budget guards shared by statically registered word-cell parsers."""

import json
import re

from pit_haf.agents import workflow
from pit_haf.data.evidence import EvidenceVersion
from pit_haf.data.retrieval_scope import resolve_scope
from pit_haf.data.snapshots import SnapshotStore
from pit_haf.research import structured_coverage as base


def prepare(root, query, reply, config, entity, parser):
    parser.load_policy(root)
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
                "table": parser.extract_page(raw, packet.source.content_hash, packet.passage.page),
            }
        )
    return bundles, *context(
        query, config, bundles, entity, base.table_context.load_policy(root), parser
    )


def context(query, config, bundles, entity, context_policy, parser):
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
        rebuilt = parser.bind_words(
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
