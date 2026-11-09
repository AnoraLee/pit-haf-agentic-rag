"""Retrospective conflict dossiers, provider arithmetic and third-feed corroboration."""

import re
from collections import Counter
from datetime import date, datetime
from decimal import Context, Decimal, localcontext
from typing import Literal
from urllib.parse import urlencode

from bs4 import BeautifulSoup
from pydantic import Field, model_validator

from pit_haf.backtest.contracts import Contract
from pit_haf.backtest.engine import literal
from pit_haf.data.trade_prices import json_payload, number

PROTOCOL = "price_conflict_diagnostic_v0.1"
PAGE_URL = "https://cafef.vn/du-lieu/lich-su-giao-dich-fpt-1.chn"
PRICE_URL = "https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/PriceHistory.ashx"
CAFEF_FIELDS = {
    "open": "GiaMoCua",
    "high": "GiaCaoNhat",
    "low": "GiaThapNhat",
    "close": "GiaDongCua",
    "adjusted_close": "GiaDieuChinh",
}


class Source(Contract):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,39}$")
    role: Literal["field_labels", "prices"]
    url: str
    symbol: str | None = None
    start: str | None = None
    end: str | None = None

    @model_validator(mode="after")
    def identity(self):
        if self.role == "field_labels":
            if (
                self.id != "cafef_history_page"
                or self.url != PAGE_URL
                or any(v is not None for v in [self.symbol, self.start, self.end])
            ):
                raise ValueError("Require the fixed public history field-label page")
        else:
            if not self.symbol or not re.fullmatch(r"[A-Z][A-Z0-9]{2}", self.symbol):
                raise ValueError("Require an equity symbol")
            if self.start is None or self.end is None:
                raise ValueError("Require both query dates")
            first, last = date.fromisoformat(self.start), date.fromisoformat(self.end)
            if (
                first.isoformat() != self.start
                or last.isoformat() != self.end
                or not 0 <= (last - first).days <= 30
            ):
                raise ValueError("Require canonical ISO dates within 31 calendar days")
            expected = (
                PRICE_URL
                + "?"
                + urlencode(
                    {
                        "ExchangeType": "HOSE",
                        "Symbol": self.symbol,
                        "StartDate": first.strftime("%m/%d/%Y"),
                        "EndDate": last.strftime("%m/%d/%Y"),
                        "PageIndex": 1,
                        "PageSize": 40,
                    }
                )
            )
            if self.url != expected:
                raise ValueError("Require the fixed bounded CafeF query, including HOSE")
        return self


class Plan(Contract):
    protocol: Literal["price_conflict_sources_v0.1"]
    sources: list[Source] = Field(min_length=2, max_length=4)

    @model_validator(mode="after")
    def unique(self):
        if len({s.id for s in self.sources}) != len(self.sources) or [
            s.role for s in self.sources
        ] != ["field_labels", *["prices"] * (len(self.sources) - 1)]:
            raise ValueError("Require one field-label source followed by unique price queries")
        prices = self.sources[1:]
        for i, a in enumerate(prices):
            if any(
                a.symbol == b.symbol and max(a.start, b.start) <= min(a.end, b.end)
                for b in prices[i + 1 :]
            ):
                raise ValueError("Overlapping equity query windows are ambiguous")
        return self


def labels(raw, encoding):
    if encoding != "identity" or len(raw) > 8 * 1024 * 1024:
        raise ValueError("Require bounded identity-encoded field-label HTML")
    text = raw.decode("utf-8", errors="strict")
    readable = " ".join(BeautifulSoup(text, "html.parser").stripped_strings)
    if not all(
        word in readable
        for word in ["nghìn VNĐ", "Mở cửa", "Cao nhất", "Thấp nhất", "GD khớp lệnh"]
    ) or not all(word in text for word in ["PriceHistory.ashx", *CAFEF_FIELDS.values()]):
        raise ValueError("CafeF field-label/template context differs")


def cafef(raw, spec, encoding):
    spec = Source.model_validate(spec.model_dump())
    if spec.role != "prices":
        raise ValueError("Require a price query source")
    data = json_payload(raw, encoding)
    if not isinstance(data, dict) or data.get("Success") is not True:
        raise ValueError("CafeF response did not succeed")
    data = data.get("Data")
    if not isinstance(data, dict) or not isinstance(data.get("Data"), list):
        raise ValueError("Require CafeF price data array")
    total = data.get("TotalCount")
    if type(total) is not int or not 0 <= total <= 40 or total != len(data["Data"]):
        raise ValueError("CafeF query is incomplete, oversized or has invalid total")
    result, seen = [], set()
    with localcontext(Context(prec=50)):
        for ordinal, row in enumerate(data["Data"]):
            if not isinstance(row, dict) or row.get("Symbol") != spec.symbol:
                raise ValueError("CafeF equity identity differs")
            stamp = row.get("Ngay")
            if not isinstance(stamp, str):
                raise ValueError("Missing CafeF session date")
            day = datetime.strptime(stamp, "%d/%m/%Y").date()
            if (
                day.strftime("%d/%m/%Y") != stamp
                or not spec.start <= day.isoformat() <= spec.end
                or day in seen
            ):
                raise ValueError("Duplicate, noncanonical or out-of-window CafeF session")
            seen.add(day)
            values = {
                name: literal(number(row[key], string=False) * 1000)
                for name, key in CAFEF_FIELDS.items()
            }
            if any(Decimal(v) <= 0 for v in values.values()):
                raise ValueError("Require positive CafeF price fields")
            volume = number(row["KhoiLuongKhopLenh"], string=False)
            if volume != volume.to_integral_value() or volume > 10**12:
                raise ValueError("CafeF matching volume must be a whole share count")
            valid = (
                Decimal(values["low"])
                <= min(Decimal(values["open"]), Decimal(values["close"]))
                <= max(Decimal(values["open"]), Decimal(values["close"]))
                <= Decimal(values["high"])
            )
            result.append(
                {
                    "symbol": spec.symbol,
                    "session_date": day.isoformat(),
                    **values,
                    "volume": int(volume),
                    "ohlc_order_valid": valid,
                    "source_id": spec.id,
                    "source_row": ordinal,
                    "available_at": None,
                }
            )
    return sorted(result, key=lambda r: r["session_date"])


def change_number(value, *, string):
    if string:
        if not isinstance(value, str) or not re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?", value):
            raise ValueError("Require an explicit signed decimal change")
    elif type(value) not in {int, Decimal}:
        raise ValueError("Require a JSON number for the reported change")
    value = Decimal(value)
    if not value.is_finite() or abs(value) > Decimal("999999999999999"):
        raise ValueError("Reported change exceeds budget")
    return value


def context(frame, index, raw, provenance):
    bars, vendor = frame["bars"], frame["vendor"]
    bar = bars[index]
    prev = bars[index - 1] if index else None
    prev2 = bars[index - 2] if index > 1 else None
    with localcontext(Context(prec=50)):
        try:
            change = change_number(
                raw["priceChanged" if vendor == "SSI" else "change"], string=vendor == "SSI"
            ) * (1 if vendor == "SSI" else 1000)
            implied = literal(Decimal(bar["close"]) - change)
            status = "available"
        except (KeyError, ValueError, TypeError) as exc:
            change, implied, status = None, None, "unavailable: " + str(exc)
        return {
            "symbol": frame["symbol"],
            "vendor": vendor,
            "session_date": bar["session_date"],
            "reported_close": bar["close"],
            "reported_reference": bar["reference"],
            "reported_change_VND": literal(change) if change is not None else None,
            "close_minus_reported_change": implied,
            "arithmetic_status": status,
            "reference_matches_own_close_change": Decimal(bar["reference"]) == Decimal(implied)
            if implied is not None
            else None,
            "previous_observed_session": prev["session_date"] if prev else None,
            "previous_observed_close": prev["close"] if prev else None,
            "reference_matches_previous_close": bar["reference"] == prev["close"] if prev else None,
            "two_sessions_back_date": prev2["session_date"] if prev2 else None,
            "two_sessions_back_close": prev2["close"] if prev2 else None,
            "reference_matches_two_sessions_back_close": bar["reference"] == prev2["close"]
            if prev2
            else None,
            "OHLC_inside_reported_limits": Decimal(bar["floor"])
            <= Decimal(bar["low"])
            <= Decimal(bar["high"])
            <= Decimal(bar["ceiling"]),
            "raw_auxiliary_fields": {
                k: str(raw[k]) if raw.get(k) is not None else None
                for k in (
                    ["closeRaw", "refPrice", "priceChanged", "totalMatchVol", "totalMatchVal"]
                    if vendor == "SSI"
                    else ["close", "basicPrice", "change", "nmVolume", "nmValue"]
                )
            },
            "provenance": provenance,
            "independent_gold": False,
            "causal_explanation_verified": False,
        }


def dossiers(trade, contexts, support, failures, *, labels_validated):
    if (
        trade.get("kind") != "real_dual_trade_price_diagnostic"
        or trade.get("eligible_for_execution") is not False
    ):
        raise ValueError("Require replayed dual-trade diagnostic")
    mapping = {(c["symbol"], c["vendor"], c["session_date"]): c for c in contexts}
    if len(mapping) != len(contexts):
        raise ValueError("Duplicate conflict contexts")
    supporting = {(r["symbol"], r["session_date"]): r for r in support}
    if len(supporting) != len(support):
        raise ValueError("Duplicate supporting vendor sessions")
    cases, seen = [], set()
    for diff in trade["field_disagreements"]:
        symbol, day, field = (diff[k] for k in ["symbol", "session_date", "field"])
        key = (symbol, day, field)
        if key in seen or Decimal(diff["SSI"]) == Decimal(diff["VNDIRECT"]):
            raise ValueError("Duplicate or non-conflicting case")
        seen.add(key)
        if any((symbol, vendor, day) not in mapping for vendor in ["SSI", "VNDIRECT"]):
            raise ValueError("Missing per-vendor conflict context")
        extra = supporting.get((symbol, day)) if labels_validated else None
        status, value = "field_not_provided", None
        if field in ["open", "high", "low", "close", "volume"]:
            status = "not_available"
            if extra is not None and extra["ohlc_order_valid"]:
                value = extra[field]
                status = "agrees_neither"
                for vendor in ["SSI", "VNDIRECT"]:
                    if Decimal(value) == Decimal(diff[vendor]):
                        status = "agrees_" + vendor
        cases.append(
            {
                "case_id": "_".join(key),
                **diff,
                "contexts": {v: mapping[(symbol, v, day)] for v in ["SSI", "VNDIRECT"]},
                "support_status": status,
                "support_value": value,
                "support_provenance": {k: extra[k] for k in ["source_id", "source_row"]}
                if value is not None
                else None,
                "resolution_status": "unresolved",
                "independent_gold": False,
                "eligible_for_execution": False,
            }
        )
    reference_cases = [c for c in cases if c["field"] == "reference"]
    return {
        "protocol": PROTOCOL,
        "kind": "retrospective_price_conflict_diagnostic",
        "research_result": False,
        "eligible_for_execution": False,
        "historical_availability_validated": False,
        "independent_gold": False,
        "upstream_source_independence_established": False,
        "automatic_disagreement_resolutions": 0,
        "automatic_price_repairs": 0,
        "field_label_context_validated": labels_validated,
        "cases": cases,
        "session_contexts": contexts,
        "supporting_bars": support,
        "support_failures": failures,
        "counts": {
            "conflicts": len(cases),
            "unresolved": len(cases),
            "unique_vendor_session_contexts": len(contexts),
            "supporting_bars": len(support),
            "support_statuses": dict(Counter(c["support_status"] for c in cases)),
            "reference_cases": len(reference_cases),
            "reference_cases_inconsistent_with_own_close_change": {
                v: sum(
                    c["contexts"][v]["reference_matches_own_close_change"] is False
                    for c in reference_cases
                )
                for v in ["SSI", "VNDIRECT"]
            },
        },
        "limitations": [
            "Provider arithmetic is a diagnostic assumption, not a verified exchange reference formula or causal diagnosis",
            "Previous observed closes can differ legitimately after corporate actions; lag matches do not prove a data bug",
            "CafeF is a third publishing feed with unestablished upstream independence and no known-at history",
            "Corroboration and arithmetic never select a canonical vendor, modify snapshots or resolve cases automatically",
        ],
    }
