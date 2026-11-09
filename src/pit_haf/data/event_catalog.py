"""Observed Vietcap DIV/ISS catalog; never converts provider dates into executable rights."""

import json
import re
import zlib
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from typing import Literal
from urllib.parse import urlencode

from pydantic import Field, model_validator

from pit_haf.backtest.contracts import Contract
from pit_haf.backtest.engine import literal
from pit_haf.data.market_prices import unique_object

BUDGET = 8 * 1024 * 1024
PROTOCOL = "event_catalog_diagnostic_v0.1"


class Plan(Contract):
    protocol: Literal["event_catalog_capture_v0.1"]
    start: str
    end: str
    symbols: list[str] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def window(self):
        first, last = date.fromisoformat(self.start), date.fromisoformat(self.end)
        if (
            first.isoformat() != self.start
            or last.isoformat() != self.end
            or not 0 <= (last - first).days <= 1461
        ):
            raise ValueError("Require an ISO date window of at most four years")
        if len(set(self.symbols)) != len(self.symbols) or any(
            not re.fullmatch(r"[A-Z][A-Z0-9]{2}", s) for s in self.symbols
        ):
            raise ValueError("Require unique three-character symbols")
        return self


def source_url(plan, symbol):
    if symbol not in plan.symbols:
        raise ValueError("Symbol is outside event capture plan")
    query = urlencode(
        {
            "ticker": symbol,
            "fromDate": plan.start.replace("-", ""),
            "toDate": plan.end.replace("-", ""),
            "eventCode": "DIV,ISS",
            "page": 0,
            "size": 50,
        }
    )
    return "https://iq.vietcap.com.vn/api/iq-insight-service/v1/events?" + query


def json_payload(raw, encoding):
    if len(raw) > BUDGET:
        raise ValueError("Event payload exceeds 8 MiB")
    if encoding == "gzip":
        decoder = zlib.decompressobj(31)
        try:
            raw = decoder.decompress(raw, BUDGET + 1)
        except zlib.error as exc:
            raise ValueError("Invalid gzip event payload") from exc
        if len(raw) > BUDGET or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
            raise ValueError("Event gzip exceeds budget, is incomplete or contains extra members")
    elif encoding != "identity":
        raise ValueError("Unsupported event content encoding")

    def invalid(value):
        raise ValueError("Non-finite event number")

    return json.loads(
        raw, object_pairs_hook=unique_object, parse_float=Decimal, parse_constant=invalid
    )


def provider_day(value):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T00:00:00", value):
        raise ValueError("Provider date must be a naive midnight date claim")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S").date().isoformat()


def number(value):
    if (
        type(value) not in {int, Decimal}
        or not Decimal(value).is_finite()
        or not 0 <= value <= 10**12
    ):
        raise ValueError("Event amount/ratio must be a finite non-negative JSON number")
    return Decimal(value)


def decode(raw, plan, symbol, *, encoding):
    plan = Plan.model_validate(plan.model_dump())
    source_url(plan, symbol)
    payload = json_payload(raw, encoding)
    if (
        not isinstance(payload, dict)
        or type(payload.get("status")) is not int
        or payload["status"] != 200
        or payload.get("successful") is not True
        or type(payload.get("code")) is not int
        or payload["code"] != 0
    ):
        raise ValueError("Provider did not return a successful event response")
    data = payload.get("data")
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("content"), list)
        or len(data["content"]) > 50
    ):
        raise ValueError("Require a bounded provider event page")
    rows = data["content"]
    if any(
        type(data.get(k)) is not int
        for k in ["totalElements", "totalPages", "numberOfElements", "size", "number"]
    ):
        raise ValueError("Invalid provider pagination metadata")
    total = data["totalElements"]
    if (
        total < len(rows)
        or data["numberOfElements"] != len(rows)
        or data["size"] != 50
        or data["number"] != 0
        or data.get("first") is not True
        or type(data.get("last")) is not bool
        or data["totalPages"] != (total + 49) // 50
        or ("total" in data and type(data["total"]) is not int)
        or data.get("total", total) != total
    ):
        raise ValueError("Inconsistent provider pagination metadata")
    complete = total == len(rows)
    if data["last"] != complete:
        raise ValueError("Provider last-page flag differs from counts")
    events, ids = [], set()
    for index, row in enumerate(rows):
        if (
            not isinstance(row, dict)
            or row.get("ticker") != symbol
            or row.get("organCode") != symbol
        ):
            raise ValueError("Provider event identity differs from requested symbol")
        event_id = row.get("id")
        if (
            not isinstance(event_id, str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", event_id)
            or event_id in ids
        ):
            raise ValueError("Missing or duplicate provider event ID")
        ids.add(event_id)
        if row.get("eventCode") not in {"DIV", "ISS"}:
            raise ValueError("Provider returned an event outside requested codes")
        title = row.get("eventTitleEn")
        if not isinstance(title, str) or len(title) > 1000:
            raise ValueError("Require a bounded provider event title")
        dates = {
            k: provider_day(row.get(k))
            for k in [
                "publicDate",
                "recordDate",
                "exrightDate",
                "payoutDate",
                "listingDate",
                "displayDate1",
                "displayDate2",
            ]
        }
        selector = dates["displayDate1"]
        if selector is None or not plan.start <= selector <= plan.end:
            raise ValueError("Provider selected event lies outside capture window")
        issues = []
        ratio = number(row["exerciseRatio"]) if "exerciseRatio" in row else None
        cash = number(row["valuePerShare"]) if "valuePerShare" in row else None
        classification = "unsupported_issue"
        if row["eventCode"] == "DIV" and title.startswith("Cash Dividend - "):
            classification = "cash_dividend"
            if cash is None or cash <= 0 or dates["payoutDate"] is None:
                issues.append("cash_amount_or_payment_missing")
        elif row["eventCode"] == "ISS" and re.match(
            r"^Share Issue - (?:Stock dividend|Bonus Issue) ratio ", title
        ):
            classification = "stock_distribution"
            match = re.fullmatch(
                r"Share Issue - (?:Stock dividend|Bonus Issue) ratio (\d+(?:\.\d+)?)%", title
            )
            if (
                ratio is None
                or not 0 < ratio <= 100
                or match is None
                or Fraction(ratio) != Fraction(Decimal(match[1])) / 100
            ):
                issues.append("stock_ratio_or_title_inconsistent")
            if dates["listingDate"] is None:
                issues.append("provider_listing_date_missing")
        else:
            issues.append("ESOP_private_or_other_issue_not_holder_distribution")
        ex, record = dates["exrightDate"], dates["recordDate"]
        if ex is None or record is None or ex >= record:
            issues.append("ex_record_dates_missing_or_unordered")
        for key in ["payoutDate", "listingDate"]:
            if dates[key] is not None and record is not None and dates[key] < record:
                issues.append(key + "_before_record")
        fraction = (
            Fraction(ratio)
            if classification == "stock_distribution" and ratio is not None and ratio > 0
            else None
        )
        events.append(
            {
                "provider_id": event_id,
                "symbol": symbol,
                "row_index": index,
                "json_pointer": f"/data/content/{index}",
                "event_code": row["eventCode"],
                "title": title,
                "classification": classification,
                "provider_public_date": dates["publicDate"],
                "record_date": record,
                "observed_ex_date": ex,
                "provider_payout_date": dates["payoutDate"],
                "provider_listing_date": dates["listingDate"],
                "provider_display_date": selector,
                "cash_per_share": literal(cash)
                if classification == "cash_dividend" and cash is not None
                else None,
                "provider_exercise_ratio": literal(ratio) if ratio is not None else None,
                "stock_ratio_old": fraction.denominator if fraction else None,
                "stock_ratio_new": fraction.numerator if fraction else None,
                "diagnostic_candidate": not issues,
                "issues": issues,
                "available_at": None,
                "broker_credit_at": None,
                "eligible_for_execution": False,
                "historical_availability_validated": False,
            }
        )
    return {
        "symbol": symbol,
        "events": events,
        "provider_total_elements": total,
        "provider_page_complete": complete,
        "historical_history_complete": False,
        "source_url": source_url(plan, symbol),
        "research_result": False,
    }


def compare(catalogs, reference):
    """Compare provider claims to an already replayed VSDC source audit; keep disagreements."""
    if (
        reference.get("kind") != "real_corporate_action_source_diagnostic"
        or reference.get("research_result") is not False
        or reference.get("eligible_for_execution") is not False
    ):
        raise ValueError("Require a validated corporate source diagnostic")
    rows = [r for c in catalogs for r in c["events"]]
    links = []
    for event in reference["events"]:
        for kind in ["stock_distribution", "cash_dividend"]:
            if kind == "cash_dividend" and Decimal(event["cash_per_share"]) == 0:
                continue
            candidates = [
                r
                for r in rows
                if r["symbol"] == event["symbol"]
                and r["record_date"] == event["record_date"]
                and r["classification"] == kind
            ]
            row = candidates[0] if len(candidates) == 1 else None
            checks = {}
            if row:
                checks = {"candidate_shape_valid": row["diagnostic_candidate"]}
                if kind == "stock_distribution":
                    checks["ratio_matches"] = row["stock_ratio_new"] is not None and Fraction(
                        row["stock_ratio_new"], row["stock_ratio_old"]
                    ) == Fraction(event["ratio_new"], event["ratio_old"])
                    checks["listing_matches_notice_tradable_day"] = (
                        row["provider_listing_date"] == event["stock_tradable_date"]
                    )
                else:
                    checks["cash_matches"] = row["cash_per_share"] == literal(
                        Decimal(event["cash_per_share"])
                    )
                    checks["payment_matches"] = (
                        row["provider_payout_date"] == event["cash_payment_date"]
                    )
            links.append(
                {
                    "event_id": event["id"],
                    "symbol": event["symbol"],
                    "component": kind,
                    "record_date": event["record_date"],
                    "candidate_count": len(candidates),
                    "provider_id": row["provider_id"] if row else None,
                    "observed_provider_ex_date": row["observed_ex_date"] if row else None,
                    "checks": checks,
                    "agreement_on_compared_fields": bool(checks) and all(checks.values()),
                    "prior_record_date_status": event["record_date_status"],
                    "independent_gold": False,
                    "eligible_for_execution": False,
                }
            )
    return {
        "protocol": PROTOCOL,
        "kind": "real_event_catalog_source_diagnostic",
        "research_result": False,
        "eligible_for_execution": False,
        "historical_availability_validated": False,
        "independent_gold": False,
        "full_corporate_history_verified": False,
        "automatic_disagreement_resolutions": 0,
        "provider_upstream_independence_established": False,
        "catalogs": catalogs,
        "reference_comparisons": links,
        "counts": {
            "provider_records": len(rows),
            "by_symbol": dict(Counter(r["symbol"] for r in rows)),
            "by_classification": dict(Counter(r["classification"] for r in rows)),
            "diagnostic_candidates": sum(r["diagnostic_candidate"] for r in rows),
            "quarantined": sum(not r["diagnostic_candidate"] for r in rows),
        },
        "limitations": [
            "Provider dates are retrospective claims; no known-at timestamp or source version history",
            "DIV/ISS page completion is not proof of complete corporate action history",
            "ESOP/private issues are preserved and excluded from holder distributions",
            "Listing date is not broker availability; cash ratio is not a stock ratio",
            "Ex-dates remain provider observations; no new primary exchange proof or resolution of HPG conflict",
            "No real price adapter, adjustment factors, orders or investment returns",
        ],
    }
