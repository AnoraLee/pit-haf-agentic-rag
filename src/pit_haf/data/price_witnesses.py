"""Compare curated issuer reference-price anchors to a pinned market snapshot, without repair."""

import hashlib
from datetime import date
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from io import BytesIO
from typing import Literal
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from pydantic import Field, model_validator
from pypdf import PdfReader

from pit_haf.backtest.contracts import Amount, Contract
from pit_haf.backtest.engine import literal

URL = r"^https://www\.ssi\.com\.vn/(?:upload/files/IR/[A-Za-z0-9_.-]+\.pdf|quan-he-nha-dau-tu/cong-bo-thong-tin/chi-tiet/[a-z0-9-]+)$"
PROTOCOL = "price_basis_witness_diagnostic_v0.1"


class Source(Contract):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,60}$")
    url: str = Field(pattern=URL)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class Witness(Contract):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,60}$")
    symbol: str = Field(pattern=r"^[A-Z][A-Z0-9]{2}$")
    warrant: str = Field(pattern=r"^C[A-Z][A-Z0-9]{6}$")
    page_source_id: str
    pdf_source_id: str
    pdf_page: int = Field(ge=1, le=100)
    context_bbox_10000: list[int] = Field(min_length=4, max_length=4)
    reference_bbox_10000: list[int] = Field(min_length=4, max_length=4)
    adjustment_date: str
    unadjusted_reference: Amount
    adjusted_reference: Amount
    reference_unit: Literal["VND"]
    cash_per_share: Amount
    ratio_old: int = Field(ge=1, le=10**6)
    ratio_new: int = Field(ge=1, le=10**6)
    source_role: Literal["primary_warrant_issuer_document; not_exchange_notice"]
    independent_confirmation: Literal[False]

    @model_validator(mode="after")
    def geometry_and_prices(self):
        if date.fromisoformat(self.adjustment_date).isoformat() != self.adjustment_date:
            raise ValueError("Require an ISO witness date")
        if self.warrant[1:4] != self.symbol:
            raise ValueError("Warrant must identify the witness underlying symbol")
        for box in [self.context_bbox_10000, self.reference_bbox_10000]:
            if not 0 <= box[0] < box[2] <= 10000 or not 0 <= box[1] < box[3] <= 10000:
                raise ValueError("Invalid page bounding box")
        outer, inner = self.context_bbox_10000, self.reference_bbox_10000
        if not (
            outer[0] <= inner[0] < inner[2] <= outer[2]
            and outer[1] <= inner[1] < inner[3] <= outer[3]
        ):
            raise ValueError("Reference box must be inside context box")
        if not Decimal(self.unadjusted_reference) > Decimal(self.adjusted_reference) > 0 or Decimal(
            self.cash_per_share
        ) >= Decimal(self.unadjusted_reference):
            raise ValueError("Require positive, decreasing reference prices and bounded cash")
        return self


class Profile(Contract):
    protocol: Literal["price_basis_witness_diagnostic_v0.1"]
    start: str
    end: str
    curation: Literal["assistant_visual_transcription_not_independent_gold"]
    sources: list[Source] = Field(min_length=2, max_length=12)
    witnesses: list[Witness] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def identities(self):
        first, last = date.fromisoformat(self.start), date.fromisoformat(self.end)
        if (
            first.isoformat() != self.start
            or last.isoformat() != self.end
            or not 0 < (last - first).days <= 1461
        ):
            raise ValueError("Require ordered ISO dates within four years")
        sources = {s.id: s for s in self.sources}
        if (
            len(sources) != len(self.sources)
            or len({s.url for s in self.sources}) != len(self.sources)
            or len({w.id for w in self.witnesses}) != len(self.witnesses)
            or len({(w.symbol, w.adjustment_date) for w in self.witnesses}) != len(self.witnesses)
        ):
            raise ValueError("Duplicate witness or source identity")
        used = set()
        for w in self.witnesses:
            if (
                not self.start <= w.adjustment_date <= self.end
                or not {w.page_source_id, w.pdf_source_id} <= sources.keys()
            ):
                raise ValueError("Witness date or source is outside profile")
            if sources[w.page_source_id].url.endswith(".pdf") or not sources[
                w.pdf_source_id
            ].url.endswith(".pdf"):
                raise ValueError("Witness must bind a disclosure page and a PDF")
            used |= {w.page_source_id, w.pdf_source_id}
        if used != sources.keys():
            raise ValueError("Unused source in witness profile")
        return self


def validate_sources(profile, payloads):
    if set(payloads) != {s.id for s in profile.sources}:
        raise ValueError("Witness source set differs")
    sources = {s.id: s for s in profile.sources}
    for key, raw in payloads.items():
        if len(raw) > 8 * 1024 * 1024 or hashlib.sha256(raw).hexdigest() != sources[key].sha256:
            raise ValueError("Witness raw source hash or budget differs")
    for w in profile.witnesses:
        page = sources[w.page_source_id]
        pdf = sources[w.pdf_source_id]
        soup = BeautifulSoup(payloads[page.id].decode("utf-8"), "html.parser")
        links = {urljoin(page.url, a["href"]) for a in soup.find_all("a", href=True)}
        if pdf.url not in links:
            raise ValueError("Issuer disclosure page does not link the pinned PDF")
        raw = payloads[pdf.id]
        if not raw.startswith(b"%PDF-") or w.pdf_page > len(PdfReader(BytesIO(raw)).pages):
            raise ValueError("Witness PDF or page differs")


def audit(profile, payloads, normalized, catalog):
    profile = Profile.model_validate(profile.model_dump())
    validate_sources(profile, payloads)
    if (
        catalog.get("kind") != "real_event_catalog_source_diagnostic"
        or catalog.get("eligible_for_execution") is not False
    ):
        raise ValueError("Require replayed event catalog diagnostic")
    assets = [n["normalized"] for n in normalized if n.get("normalized") is not None]
    if len({n["symbol"] for n in assets}) != len(assets):
        raise ValueError("Duplicate market symbol in witness audit")
    assets = {n["symbol"]: n for n in assets}
    events = [e for c in catalog["catalogs"] for e in c["events"]]
    rows = []
    with localcontext(Context(prec=50)):
        for w in profile.witnesses:
            asset = assets.get(w.symbol)
            if (
                asset is None
                or asset["asset_type"] != "equity"
                or asset["price_unit"] != w.reference_unit
            ):
                raise ValueError("Witness requires a same-unit equity snapshot")
            selected = [
                e
                for e in events
                if e["symbol"] == w.symbol and e["observed_ex_date"] == w.adjustment_date
            ]
            stock = [e for e in selected if e["classification"] == "stock_distribution"]
            cash = [e for e in selected if e["classification"] == "cash_dividend"]
            valid = (
                len(stock) == 1
                and all(
                    e["classification"] in {"stock_distribution", "cash_dividend"} for e in selected
                )
                and all(e["diagnostic_candidate"] for e in selected)
                and stock[0]["stock_ratio_new"] is not None
                and Fraction(stock[0]["stock_ratio_new"], stock[0]["stock_ratio_old"])
                == Fraction(w.ratio_new, w.ratio_old)
                and len(cash) == (1 if Decimal(w.cash_per_share) else 0)
                and (not cash or cash[0]["cash_per_share"] == literal(Decimal(w.cash_per_share)))
            )
            bars = asset["bars"]
            dates = [b["session_date"] for b in bars]
            if dates != sorted(set(dates)):
                raise ValueError("Market witness sessions must be unique and ordered")
            index = dates.index(w.adjustment_date) if w.adjustment_date in dates else None
            previous = bars[index - 1] if index is not None and index > 0 else None
            before = Decimal(w.unadjusted_reference)
            adjusted = Decimal(w.adjusted_reference)
            close = Decimal(previous["close"]) if previous else None
            status = (
                "unavailable_preceding_observation"
                if previous is None
                else "selected_unadjusted_anchor_match"
                if close == before
                else "selected_unadjusted_anchor_mismatch"
            )
            if not valid:
                status = "event_catalog_disagreement"
            theoretical = (
                (before - Decimal(w.cash_per_share)) * w.ratio_old / (w.ratio_old + w.ratio_new)
            )
            prior_links = [
                c
                for c in catalog["reference_comparisons"]
                if c["symbol"] == w.symbol and c["observed_provider_ex_date"] == w.adjustment_date
            ]
            rows.append(
                {
                    "witness_id": w.id,
                    "symbol": w.symbol,
                    "adjustment_date": w.adjustment_date,
                    "source_role": w.source_role,
                    "source_pdf_id": w.pdf_source_id,
                    "pdf_page": w.pdf_page,
                    "reference_bbox_10000": w.reference_bbox_10000,
                    "unadjusted_reference_claim": w.unadjusted_reference,
                    "adjusted_reference_claim": w.adjusted_reference,
                    "previous_observed_session": previous["session_date"] if previous else None,
                    "snapshot_previous_close": literal(close) if close is not None else None,
                    "snapshot_minus_unadjusted_reference": literal(close - before)
                    if close is not None
                    else None,
                    "observed_snapshot_to_anchor_ratio": literal(close / before)
                    if close is not None
                    else None,
                    "witness_reference_ratio": literal(adjusted / before),
                    "formula_reference_before_rounding": literal(theoretical),
                    "reported_minus_formula_reference": literal(adjusted - theoretical),
                    "formula_basis": "declared_cash_and_stock_only_diagnostic; exchange_rounding_rule_not_validated",
                    "event_catalog_matches_claimed_distribution": valid,
                    "matched_provider_ids": [e["provider_id"] for e in selected],
                    "reference_record_date_statuses": [
                        c["prior_record_date_status"] for c in prior_links
                    ],
                    "status": status,
                    "snapshot_adjustment_status": asset["adjustment_status"],
                    "available_at": None,
                    "independent_gold": False,
                    "eligible_for_execution": False,
                }
            )
    return {
        "protocol": PROTOCOL,
        "kind": "real_price_basis_witness_diagnostic",
        "research_result": False,
        "eligible_for_execution": False,
        "historical_availability_validated": False,
        "independent_gold": False,
        "primary_exchange_ex_date_verified": False,
        "automatic_price_repairs": 0,
        "automatic_disagreement_resolutions": 0,
        "prices_rescaled": False,
        "witnesses": rows,
        "counts": {
            "witnesses": len(rows),
            "anchor_mismatches": sum(
                r["status"] == "selected_unadjusted_anchor_mismatch" for r in rows
            ),
            "catalog_disagreements": sum(r["status"] == "event_catalog_disagreement" for r in rows),
        },
        "limitations": [
            "Witness values are assistant visual transcriptions; hash/page/bbox are locators, not semantic validation",
            "Preceding snapshot session is observed, not an independently verified exchange calendar",
            "Comparison assumes the unadjusted ex-date reference corresponds to preceding close; mismatch does not identify the vendor recipe",
            "Do not invert a selected-anchor ratio to repair an entire OHLCV series or infer corporate factors",
            "Issuer warrant adjustment date is corroboration, not an original exchange ex-date notice",
            "No independent gold, verified factor lineage, execution adapter or investment returns",
        ],
    }
