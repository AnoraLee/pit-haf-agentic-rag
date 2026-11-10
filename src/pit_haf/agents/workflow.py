"""Sequential evidence roles with finite budgets and citation-only aggregation."""

import hashlib
import json
from typing import Literal

from pydantic import Field, model_validator

from pit_haf.backtest.contracts import Contract, instant
from pit_haf.data.evidence import EvidencePage, EvidenceVersion
from pit_haf.data.retrieval_scope import REPORT_KINDS
from pit_haf.research.reports import ReportDraft, messages, verify_claims

PROTOCOL = "bounded_evidence_workflow_v0.1"
Role = Literal["fundamental", "news", "technical", "peer"]
SUPPORTED = {"fundamental", "news"}
NEWS_KINDS = {"issuer_news", "news_article", "official_policy_news"}


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


class Config(Contract):
    protocol: Literal["bounded_evidence_workflow_v0.1"]
    roles: list[Role] = Field(min_length=1, max_length=4)
    max_retrieval_calls: int = Field(ge=0, le=2)
    max_worker_calls: int = Field(ge=0, le=2)
    max_passages_per_role: int = Field(ge=1, le=3)
    max_context_characters: int = Field(ge=12, le=2100)
    expected_model_digest: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def unique(self):
        if len(self.roles) != len(set(self.roles)):
            raise ValueError("Workflow roles must be unique")
        return self


class Query(Contract):
    ticker: str = Field(pattern=r"^[A-Z0-9]{2,12}$")
    question: str = Field(min_length=2, max_length=300)
    mode: Literal["exploratory_current", "strict_point_in_time"]
    decision_at: str | None = None
    run_kind: Literal["development_evidence_workflow", "test_fixture"] = (
        "development_evidence_workflow"
    )

    @model_validator(mode="after")
    def cutoff(self):
        if self.mode == "strict_point_in_time" and self.decision_at is None:
            raise ValueError("Historical workflow requires a cutoff")
        if self.decision_at is not None:
            instant(self.decision_at)
        return self


class Span(Contract):
    version_id: str
    record_id: str
    ticker: str
    page: int = Field(ge=1)
    start: int = Field(ge=0)
    end: int = Field(ge=1)
    text: str = Field(min_length=12, max_length=700)
    page_text_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    score: float = Field(allow_inf_nan=False)


class Packet(Contract):
    evidence_id: str = Field(pattern=r"^S[1-3]$")
    source: EvidenceVersion
    passage: Span
    page: EvidencePage

    @model_validator(mode="after")
    def source_identity(self):
        s, p, span = self.source, self.page, self.passage
        if len(p.text) > 2_000_000 or hashlib.sha256(p.text.encode()).hexdigest() != p.text_hash:
            raise ValueError("Evidence page text hash or budget differs")
        if any(
            getattr(s, k) != getattr(p, k)
            for k in [
                "record_id",
                "version_id",
                "ticker",
                "content_hash",
                "source_url",
                "retrieved_at",
                "data_kind",
                "related_tickers",
            ]
        ):
            raise ValueError("Evidence page/version identity differs")
        if (
            any(
                getattr(span, k) != getattr(p, k)
                for k in ["record_id", "version_id", "ticker", "page"]
            )
            or span.page_text_hash != p.text_hash
            or not 0 <= span.start < span.end <= len(p.text)
            or span.text != p.text[span.start : span.end]
        ):
            raise ValueError("Evidence passage offset or page identity differs")
        return self

    def selected(self):
        return {
            "evidence_id": self.evidence_id,
            "source": self.source.model_dump(mode="json"),
            "passage": self.passage.model_dump(),
        }


class Retrieval(Contract):
    packets: list[Packet] = Field(max_length=3)
    entity_review_labels: list[str] = Field(max_length=30)


class Attempt(Contract):
    generation_called: bool
    halt_generation: bool = False
    before_digest: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    after_digest: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    draft: ReportDraft | None = None
    failure: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def generation(self):
        if not self.generation_called and self.draft is not None:
            raise ValueError("An uncalled model cannot supply a draft")
        return self


def role_accepts(role, source):
    return source.document_type in (REPORT_KINDS if role == "fundamental" else NEWS_KINDS)


def validate_context(query, config, role, reply):
    if (
        len(reply.packets) > config.max_passages_per_role
        or sum(len(p.passage.text) for p in reply.packets) > config.max_context_characters
    ):
        raise ValueError("Workflow context exceeds the configured budget")
    if [p.evidence_id for p in reply.packets] != [f"S{i + 1}" for i in range(len(reply.packets))]:
        raise ValueError("Role evidence IDs must be sequential and unique")
    identities = [(p.source.version_id, p.passage.page, p.passage.start) for p in reply.packets]
    if len(identities) != len(set(identities)):
        raise ValueError("Duplicate role evidence passage")
    for p in reply.packets:
        s = p.source
        if not role_accepts(role, s) or query.ticker not in {s.ticker, *s.related_tickers}:
            raise ValueError("Source violates the role or requested company")
        if query.run_kind != "test_fixture" and s.data_kind != "real_document":
            raise ValueError("Fixture evidence cannot enter a real workflow")
        if query.mode == "strict_point_in_time" and (
            s.available_at is None
            or s.available_at > instant(query.decision_at)
            or s.quarantine_reasons("strict")
        ):
            raise ValueError("Evidence was not eligible at the strict cutoff")


def worker_messages(query, role, reply):
    selected = [p.selected() for p in reply.packets]
    result = messages(query.question, query.ticker, selected)
    result[0]["content"] += (
        " Vai trò: "
        + ("đọc báo cáo tài chính" if role == "fundamental" else "đọc tin và sự kiện doanh nghiệp")
        + ". Không suy nhận định của vai trò khác hoặc khuyến nghị giao dịch."
    )
    body = json.loads(result[1]["content"])
    for item, packet in zip(body["evidence"], reply.packets):
        item["document"].update(
            title=packet.source.title,
            publication_date=str(packet.source.publication_date)
            if packet.source.publication_date
            else None,
        )
    result[1]["content"] = json.dumps(body, ensure_ascii=False)
    return result


def execute(query, config, retrieve, generate):
    query = Query.model_validate(query.model_dump())
    config = Config.model_validate(config.model_dump())
    events, memos = [], []
    halted = False
    used = {
        "retrieval_calls": 0,
        "worker_calls": 0,
        "generation_calls": 0,
        "unverified_worker_results": 0,
    }

    def emit(kind, **payload):
        row = {
            "sequence": len(events) + 1,
            "event": kind,
            "payload": payload,
            "previous_sha256": events[-1]["sha256"] if events else "0" * 64,
        }
        row["sha256"] = digest(row)
        events.append(row)

    emit(
        "started",
        query_sha256=digest(query.model_dump()),
        config_sha256=digest(config.model_dump()),
    )
    for role in config.roles:
        memo = {
            "role": role,
            "status": "unavailable",
            "reason": None,
            "context_sha256": None,
            "claims": [],
            "rejected_claims": [],
        }
        memos.append(memo)
        if role not in SUPPORTED:
            memo["reason"] = "role_backend_not_implemented"
            emit("role_unavailable", role=role)
            continue
        if halted:
            memo.update(status="skipped_runtime", reason="previous_worker_runtime_unresolved")
            emit("runtime_halted", role=role)
            continue
        if used["retrieval_calls"] >= config.max_retrieval_calls:
            memo.update(status="skipped_budget", reason="retrieval_budget_exhausted")
            emit("budget_exhausted", role=role, resource="retrieval")
            continue
        used["retrieval_calls"] += 1
        emit("retrieval_started", role=role, used=used["retrieval_calls"])
        try:
            reply = Retrieval.model_validate(retrieve(role).model_dump())
            validate_context(query, config, role, reply)
        except (ValueError, KeyError, OSError) as exc:
            memo.update(status="failed", reason="retrieval_or_context_invalid: " + str(exc))
            emit("retrieval_failed", role=role, reason=memo["reason"])
            continue
        memo["context_sha256"] = digest(reply.model_dump(mode="json"))
        emit(
            "context_checked",
            role=role,
            context_sha256=memo["context_sha256"],
            passages=len(reply.packets),
        )
        if not reply.packets:
            memo.update(status="abstained", reason="no_eligible_role_evidence")
            emit("role_abstained", role=role, reason=memo["reason"])
            continue
        if used["worker_calls"] >= config.max_worker_calls:
            memo.update(status="skipped_budget", reason="worker_budget_exhausted")
            emit("budget_exhausted", role=role, resource="worker")
            continue
        used["worker_calls"] += 1
        emit("worker_started", role=role, used=used["worker_calls"])
        try:
            attempt = Attempt.model_validate(
                generate(role, worker_messages(query, role, reply)).model_dump()
            )
        except (ValueError, KeyError, OSError) as exc:
            used["unverified_worker_results"] += 1
            halted = True
            memo.update(
                status="failed",
                reason="invalid_worker_result: " + str(exc),
                model_digest_stable=False,
            )
            emit("worker_failed", role=role, reason=memo["reason"])
            continue
        used["generation_calls"] += int(attempt.generation_called)
        halted = attempt.halt_generation
        stable = attempt.before_digest == attempt.after_digest == config.expected_model_digest
        memo.update(model_digest_stable=stable, failure=attempt.failure)
        if attempt.draft is None:
            memo.update(status="failed", reason=attempt.failure or "no_valid_model_draft")
        else:
            accepted, rejected = verify_claims(
                attempt.draft,
                [p.selected() for p in reply.packets],
                stable,
                entity_review_labels=reply.entity_review_labels,
            )
            memo.update(
                claims=accepted,
                rejected_claims=rejected,
                status="citation_checked" if accepted else "abstained",
                reason=None if accepted else "no_claim_passed_literal_checks",
            )
        emit(
            "worker_checked",
            role=role,
            status=memo["status"],
            accepted=len(memo["claims"]),
            rejected=len(memo["rejected_claims"]),
            digest_stable=stable,
        )
    # Any unverified model version blocks aggregation across all role outputs.
    digest_ok = all(m.get("model_digest_stable", True) for m in memos)
    claims = (
        [
            {"claim_id": f"{m['role']}.C{i + 1}", "role": m["role"], **c}
            for m in memos
            for i, c in enumerate(m["claims"])
        ]
        if digest_ok
        else []
    )
    emit("aggregated", claim_count=len(claims), digest_consistent=digest_ok)
    return {
        "protocol": PROTOCOL,
        "run_kind": query.run_kind,
        "query": query.model_dump(),
        "status": "citation_checked" if claims else "abstained",
        "claims": claims,
        "memos": memos,
        "used_budget": used,
        "events": events,
        "trace_sha256": events[-1]["sha256"],
        "aggregation_blockers": [] if digest_ok else ["model_digest_unverified_in_workflow"],
        "semantic_support": "not_assessed",
        "prediction": "ABSTAIN",
        "prediction_reason": "return_prediction_not_implemented",
        "research_result": False,
        "historical_availability_validated": False,
        "independent_gold": False,
        "limitations": [
            "Sequential role workflow is not full hierarchy, adaptive agentic search, peer/technical agents, graph or memory",
            "Literal/numeric citation checks do not establish semantic correctness or investment performance",
            "A shared local model is not independent agreement between models",
        ],
    }
