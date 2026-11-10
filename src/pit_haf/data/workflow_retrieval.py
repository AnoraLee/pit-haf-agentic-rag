"""Scoped workflow retrieval, with conservative observed-name exclusions before generation."""

import json

from pit_haf.agents import workflow
from pit_haf.data import catalog, pdf_text, retrieval_scope
from pit_haf.data.financial_sections import contains, normalized
from pit_haf.data.hub import file_sha
from pit_haf.llm.ollama import write_json
from pit_haf.research import reports

PROFILE = "configs/evidence_retrieval_v0_2.json"
DEPENDENCIES = (
    "configs/financial_sections_v0_3.json",
    "configs/pdf_text_v0_7.json",
    "configs/table_page_policy_v0_8.json",
)


def load_policy(raw):
    value = json.loads(raw)
    if (set(value) != {"profile_id", "status", "financial_backend", "financial_document_policy",
                       "news_policy", "entities", "limitations"}
            or value["profile_id"] != "scoped_workflow_retrieval_v0.2"
            or value["status"] != "development_not_frozen"
            or value["financial_backend"] != "financial_pdf_text_v0.8"
            or value["financial_document_policy"] != (
                "single_period; one_pdf_max_400_pages; vietnamese_title_hint_then_kind_then_version_id")
            or value["news_policy"] != "primary_ticker_and_observed_name; exclude_review_labels"
            or not isinstance(value["entities"], dict)):
        raise ValueError("Unknown workflow retrieval policy")
    for ticker, entity in value["entities"].items():
        if (not isinstance(ticker, str) or set(entity) != {"aliases", "review_labels"}
                or not entity["aliases"] or any(
                    not isinstance(label, str) or not label.strip()
                    for label in [*entity["aliases"], *entity["review_labels"]])):
            raise ValueError("Invalid observed entity names")
    return value


def choose_financial_scope(catalog, scope, allowed_versions):
    """Choose one PDF by scoped metadata, never by answer values or page locators."""
    if not scope.reporting_period:
        raise ValueError("Financial worker requires one explicit or unambiguous reporting period")
    where, params = scope.sql()
    with catalog.connect() as db:
        rows = [(version, count, json.loads(raw)) for version, count, raw in db.execute(
            "SELECT version_id,pages,metadata_json FROM documents d WHERE " + where, params)
            if allowed_versions is None or version in allowed_versions]
    eligible = [(v, n, m) for v, n, m in rows if type(n) is int and 1 <= n <= 400]
    trace = {"selection_basis": "metadata_only; Vietnamese title hint, kind priority, version_id",
             "max_documents": 1, "max_pages": 400, "scoped_documents": len(rows),
             "selected": None, "excluded_over_budget_or_invalid_pages": len(rows) - len(eligible),
             "language_is_heuristic": True}
    if not eligible:
        if rows:
            raise ValueError("No scoped PDF fits the 400-page document budget")
        trace["stop_reason"] = "no_scoped_pdf"
        return None, trace

    def rank(item):
        version, _, metadata = item
        title = normalized(metadata["title"])
        vi = any(contains(title, phrase) for phrase in ("Vietnamese", "tiếng Việt", "báo cáo", "thường niên"))
        kinds = {"financial_statement": 0, "financial_report": 1, "annual_report": 2}
        return (not vi, kinds.get(metadata["document_type"], 3), version)

    version, pages, _ = min(eligible, key=rank)
    trace["selected"] = {"version_id": version, "pages": pages}
    trace["excluded_other_scoped_documents"] = len(eligible) - 1
    return retrieval_scope.DocumentReportScope(**scope.model_dump(), version_id=version), trace


def labels(policy, ticker):
    return policy["entities"].get(ticker, {}).get("review_labels", [])


def entity_check(policy, ticker, role, source, text):
    """A limited name/metadata gate, never a semantic or ownership verification."""
    if source.ticker != ticker:
        return "primary_ticker_mismatch"
    entity = policy["entities"].get(ticker)
    if entity is None:
        return "entity_profile_missing"
    body = normalized(source.title + "\n" + text)
    if any(contains(body, label) for label in entity["review_labels"]):
        return "observed_entity_requires_review"
    if role == "news" and not any(contains(body, alias) for alias in entity["aliases"]):
        return "requested_entity_name_missing"
    return None


def guard_reply(query, role, reply, policy):
    if reply.entity_review_labels != labels(policy, query.ticker):
        raise ValueError("Worker entity labels differ from the captured policy")
    for packet in reply.packets:
        if role == "fundamental" and not retrieval_scope.resolve_scope(
                query.question, query.ticker).matches(packet.source):
            raise ValueError("Worker report violates the requested issuer/period scope")
        reason = entity_check(policy, query.ticker, role, packet.source, packet.passage.text)
        if reason:
            raise ValueError("Worker entity gate: " + reason)
    return reply


class NewsScope(retrieval_scope.ReportScope):
    def sql(self):
        where, params = super().sql()
        kinds = sorted(workflow.NEWS_KINDS)
        return (where + " AND d.ticker=? AND d.kind IN (" + ",".join("?" for _ in kinds) + ")",
                [*params, self.ticker, *kinds])

    def matches(self, source):
        return (super().matches(source) and source.ticker == self.ticker
                and source.document_type in workflow.NEWS_KINDS)


class Retriever:
    def __init__(self, root, query, config, folder, policy):
        self.root, self.query, self.config, self.folder, self.policy = root, query, config, folder, policy
        self.catalog, self.binding = None, None
        self.allowed, audit = reports.retrieval_access(root, query.mode, query.decision_at)
        write_json(folder / "gateway-audit-evaluator-only.json", audit)

    def __call__(self, role):
        q = self.query
        trace = {"profile_id": self.policy["profile_id"], "role": role, "excluded": [],
                 "entity_gate": "observed_names_and_primary_metadata; not_semantic_verification"}
        review_labels = labels(self.policy, q.ticker)
        if self.allowed == set() or q.ticker not in self.policy["entities"]:
            trace["stop_reason"] = ("empty_gateway_allowlist" if self.allowed == set()
                                    else "entity_profile_missing")
            write_json(self.folder / f"ranking-{role}-evaluator-only.json", trace)
            return workflow.Retrieval(packets=[], entity_review_labels=review_labels)
        if self.catalog is None:
            candidates = sorted(self.root.glob("outputs/milestone-1/data-pilot/*/summary.json"),
                                key=lambda p: p.stat().st_mtime_ns, reverse=True)
            if not candidates:
                raise ValueError("No active local document catalog")
            self.catalog = catalog.Catalog(self.root, candidates[0])
            self.binding = {"snapshot": self.catalog.snapshot, "summary_sha256": file_sha(candidates[0]),
                            "catalog_sha256": file_sha(self.catalog.path)}
        scope = (retrieval_scope.resolve_scope(q.question, q.ticker) if role == "fundamental"
                 else NewsScope(ticker=q.ticker, source_policy="all_linked"))
        if role == "fundamental":
            scope, choice = choose_financial_scope(self.catalog, scope, self.allowed)
            trace["document_selection"] = choice
            if scope is None:
                trace["stop_reason"] = "no_scoped_pdf"
                write_json(self.folder / f"ranking-{role}-evaluator-only.json", trace)
                return workflow.Retrieval(packets=[], entity_review_labels=review_labels)
            data, hits, detail = pdf_text.search_annual_pdf_text(
                self.catalog, q.question, scope=scope, allowed_versions=self.allowed)
            trace["financial_retrieval"] = detail
        else:
            data, hits = self.catalog.search(q.question, ticker=q.ticker, allowed_versions=self.allowed,
                                             limit=12, scope=scope)
        eligible = []
        for hit in hits:
            source = next(v for v in data.versions if v.version_id == hit.version_id)
            reason = entity_check(self.policy, q.ticker, role, source, hit.text)
            if reason:
                trace["excluded"].append({"version_id": hit.version_id, "page": hit.page,
                                          "start": hit.start, "reason": reason})
            else:
                eligible.append(hit)
        selected = reports.select_context(data, eligible, q.ticker, mode=q.mode,
                                          decision_at=q.decision_at, allowed_versions=self.allowed, scope=scope)
        packets, used = [], 0
        for item in selected[:self.config.max_passages_per_role]:
            span = item["passage"]
            size = min(len(span["text"]), self.config.max_context_characters - used)
            if size < 12:
                break
            span.update(text=span["text"][:size], end=span["start"] + size)
            item["evidence_id"] = f"S{len(packets) + 1}"
            page = next(p for p in data.pages if (p.version_id, p.page) == (span["version_id"], span["page"]))
            packets.append(workflow.Packet.model_validate({**item, "page": page.model_dump(mode="json")}))
            used += size
        trace["selected_passages"] = len(packets)
        write_json(self.folder / f"ranking-{role}-evaluator-only.json", trace)
        return guard_reply(q, role, workflow.Retrieval(packets=packets, entity_review_labels=review_labels), self.policy)
