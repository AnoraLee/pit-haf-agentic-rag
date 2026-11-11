"""Bounded, query-independent PDF readability before financial document selection."""

import copy
import io
import json
from collections import OrderedDict
from typing import Literal

import pdfplumber

from pit_haf.agents import workflow
from pit_haf.backtest.contracts import Contract
from pit_haf.data import pdf_text, retrieval_scope
from pit_haf.data import workflow_retrieval as legacy
from pit_haf.data.financial_sections import contains, normalized
from pit_haf.llm.ollama import write_json
from pit_haf.research import reports

PROFILE = "configs/readable_document_policy_v0_3.json"


class Policy(Contract):
    protocol: Literal["readable_financial_document_v0.3"]
    status: Literal["development_not_frozen"]
    max_documents_probed: Literal[3]
    max_document_pages: Literal[400]
    max_sampled_pages_per_document: Literal[5]
    min_readable_samples: Literal[2]
    min_alphanumeric_characters: Literal[80]
    max_sample_characters: Literal[200000]
    max_cached_probes: Literal[9]
    selection: Literal[
        "legacy_metadata_order; first_with_readable_samples; no_context_or_answer_feedback"
    ]
    ocr_performed: Literal[False]


def sample_pages(count):
    if type(count) is not int or not 1 <= count <= 400:
        raise ValueError("Readability requires a bounded physical page count")
    return sorted({1 + (count - 1) * i // 4 for i in range(5)})


def probe_bytes(raw, digest, expected_pages, policy):
    # Store.read_blob normally verifies this too. Keep the pure probe safe on its own.
    from pit_haf.llm.ollama import sha256

    if sha256(raw) != digest:
        raise ValueError("Readability PDF checksum differs")
    samples = []
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        if len(pdf.pages) != expected_pages:
            raise ValueError("Readability physical page count differs from catalog")
        for number in sample_pages(expected_pages):
            text = pdf.pages[number - 1].extract_text() or ""
            if len(text) > policy.max_sample_characters:
                raise ValueError("Readability sample character budget exceeded")
            characters = sum(ch.isalnum() for ch in text)
            samples.append(
                {
                    "page": number,
                    "alphanumeric_characters": characters,
                    "readable": characters >= policy.min_alphanumeric_characters,
                }
            )
    required = min(policy.min_readable_samples, len(samples))
    return {
        "content_hash": digest,
        "physical_pages": expected_pages,
        "samples": samples,
        "required_readable_samples": required,
        "readable": sum(s["readable"] for s in samples) >= required,
        "ocr_performed": False,
    }


class ProbeCache:
    """Only bounded counts survive a probe; raw bytes are rehashed before every cache use."""

    def __init__(self):
        self.rows = OrderedDict()

    def probe(self, store, digest, pages, policy):
        raw = store.read_blob(digest)
        key = (digest, pages, policy.model_dump_json())
        if key not in self.rows:
            result = probe_bytes(raw, digest, pages, policy)
            self.rows[key] = result
            if len(self.rows) > policy.max_cached_probes:
                self.rows.popitem(last=False)
        self.rows.move_to_end(key)
        return copy.deepcopy(self.rows[key])


def choose_scope(catalog, scope, allowed, policy, cache):
    trace = {
        "protocol": policy.protocol,
        "selection_basis": policy.selection,
        "max_documents_probed": policy.max_documents_probed,
        "max_document_pages": policy.max_document_pages,
        "max_sampled_pages_per_document": policy.max_sampled_pages_per_document,
        "max_probe_page_reads": 15,
        "probe_page_reads": 0,
        "probes": [],
        "selected": None,
        "semantic_support": "not_assessed",
        "ocr_performed": False,
    }
    if allowed == set():
        trace["stop_reason"] = "empty_gateway_allowlist"
        return None, trace
    if not scope.reporting_period:
        raise ValueError("Readability selection requires one reporting period")
    where, params = scope.sql()
    with catalog.connect() as db:
        rows = [
            (v, n, json.loads(raw))
            for v, n, raw in db.execute(
                "SELECT version_id,pages,metadata_json FROM documents d WHERE " + where, params
            )
            if allowed is None or v in allowed
        ]
    eligible = [
        (v, n, m) for v, n, m in rows if type(n) is int and 1 <= n <= policy.max_document_pages
    ]
    trace.update(
        scoped_documents=len(rows), excluded_invalid_or_over_budget=len(rows) - len(eligible)
    )

    def rank(item):
        version, _, metadata = item
        title = normalized(metadata["title"])
        vi = any(
            contains(title, phrase)
            for phrase in ("Vietnamese", "tiếng Việt", "báo cáo", "thường niên")
        )
        return (
            not vi,
            {"financial_statement": 0, "financial_report": 1, "annual_report": 2}.get(
                metadata["document_type"], 3
            ),
            version,
        )

    for version, pages, metadata in sorted(eligible, key=rank)[: policy.max_documents_probed]:
        # Hash/parser/geometry errors propagate. They are not grounds for a hidden fallback.
        result = cache.probe(catalog.store, metadata["content_hash"], pages, policy)
        trace["probes"].append({"version_id": version, **result})
        trace["probe_page_reads"] += len(result["samples"])
        if result["readable"]:
            trace["selected"] = {
                "version_id": version,
                "pages": pages,
                "content_hash": metadata["content_hash"],
            }
            return retrieval_scope.DocumentReportScope(
                **scope.model_dump(), version_id=version
            ), trace
    trace["stop_reason"] = (
        "no_readable_sampled_document" if eligible else "no_scoped_pdf_within_budget"
    )
    return None, trace


class Retriever:
    """Fundamental-only opt-in backend; passage/year/entity/context budgets remain v0.2."""

    def __init__(
        self,
        root,
        query,
        config,
        folder,
        entity_policy,
        allowed,
        pinned,
        binding,
        document_policy,
        cache,
    ):
        self.root, self.query, self.config, self.folder = root, query, config, folder
        self.policy, self.allowed, self.catalog, self.binding = (
            entity_policy,
            allowed,
            pinned,
            binding,
        )
        self.document_policy, self.cache = document_policy, cache

    def __call__(self, role):
        if role != "fundamental":
            raise ValueError("Readable document backend supports fundamental only")
        q = self.query
        trace = {
            "profile_id": self.document_policy.protocol,
            "role": role,
            "excluded": [],
            "entity_gate": "observed_names_and_primary_metadata; not_semantic_verification",
        }
        labels = legacy.labels(self.policy, q.ticker)
        if self.allowed == set() or q.ticker not in self.policy["entities"]:
            trace["stop_reason"] = (
                "empty_gateway_allowlist" if self.allowed == set() else "entity_profile_missing"
            )
            write_json(self.folder / "ranking-fundamental-evaluator-only.json", trace)
            return workflow.Retrieval(packets=[], entity_review_labels=labels)
        scope, choice = choose_scope(
            self.catalog,
            retrieval_scope.resolve_scope(q.question, q.ticker),
            self.allowed,
            self.document_policy,
            self.cache,
        )
        trace["document_selection"] = choice
        packets = []
        if scope is not None:
            data, hits, detail = pdf_text.search_annual_pdf_text(
                self.catalog, q.question, scope=scope, allowed_versions=self.allowed
            )
            trace["financial_retrieval"] = detail
            eligible = []
            for hit in hits:
                source = next(v for v in data.versions if v.version_id == hit.version_id)
                reason = legacy.entity_check(self.policy, q.ticker, role, source, hit.text)
                if reason:
                    trace["excluded"].append(
                        {
                            "version_id": hit.version_id,
                            "page": hit.page,
                            "start": hit.start,
                            "reason": reason,
                        }
                    )
                else:
                    eligible.append(hit)
            selected = reports.select_context(
                data,
                eligible,
                q.ticker,
                mode=q.mode,
                decision_at=q.decision_at,
                allowed_versions=self.allowed,
                scope=scope,
            )
            used = 0
            for item in selected[: self.config.max_passages_per_role]:
                span = item["passage"]
                size = min(len(span["text"]), self.config.max_context_characters - used)
                if size < 12:
                    break
                span.update(text=span["text"][:size], end=span["start"] + size)
                page = next(
                    p
                    for p in data.pages
                    if (p.version_id, p.page) == (span["version_id"], span["page"])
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
        else:
            trace["stop_reason"] = choice["stop_reason"]
        trace["selected_passages"] = len(packets)
        write_json(self.folder / "ranking-fundamental-evaluator-only.json", trace)
        return legacy.guard_reply(
            q, role, workflow.Retrieval(packets=packets, entity_review_labels=labels), self.policy
        )
