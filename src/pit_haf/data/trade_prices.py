"""Provider-named raw/adjusted price fields, bounded pagination and exact source comparisons."""

import re
from collections import Counter
from datetime import date, datetime
from decimal import Context, Decimal, localcontext
from typing import Literal
from urllib.parse import urlencode

from pydantic import Field, model_validator

from pit_haf.backtest.contracts import Contract
from pit_haf.backtest.engine import literal
from pit_haf.data.event_catalog import json_payload

PROTOCOL = "dual_trade_price_diagnostic_v0.1"
PRICE_FIELDS = ("open", "high", "low", "close")
COMPARE_FIELDS = (*PRICE_FIELDS, "volume", "reference", "ceiling", "floor")


class Plan(Contract):
    protocol: Literal["dual_trade_price_capture_v0.1"]
    start: str
    end: str
    symbols: list[str] = Field(min_length=1, max_length=3)
    ssi_page_size: Literal[40]
    max_ssi_pages: Literal[25]
    vndirect_page_size: Literal[1000]

    @model_validator(mode="after")
    def window(self):
        first, last = date.fromisoformat(self.start), date.fromisoformat(self.end)
        if (
            first.isoformat() != self.start
            or last.isoformat() != self.end
            or not 0 <= (last - first).days <= 1461
        ):
            raise ValueError("Require ordered ISO dates within four years")
        if len(set(self.symbols)) != len(self.symbols) or any(
            not re.fullmatch(r"[A-Z][A-Z0-9]{2}", s) for s in self.symbols
        ):
            raise ValueError("Require unique equity symbols")
        return self


def source_url(plan, symbol, vendor, page):
    if symbol not in plan.symbols or type(page) is not int or page < 1:
        raise ValueError("Invalid trade price request identity")
    if vendor == "SSI" and page <= plan.max_ssi_pages:
        query = {
            "symbol": symbol,
            "page": page,
            "pageSize": 40,
            "fromDate": date.fromisoformat(plan.start).strftime("%d/%m/%Y"),
            "toDate": date.fromisoformat(plan.end).strftime("%d/%m/%Y"),
        }
        return "https://iboard-api.ssi.com.vn/statistics/company/ssmi/stock-info?" + urlencode(
            query
        )
    if vendor == "VNDIRECT" and page == 1:
        query = {
            "sort": "date",
            "size": 1000,
            "q": f"code:{symbol}~date:gte:{plan.start}~date:lte:{plan.end}",
        }
        return "https://api-finfo.vndirect.com.vn/v4/stock_prices?" + urlencode(query)
    raise ValueError("Unsupported vendor or pagination budget")


def number(value, *, string):
    if string:
        if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9]\d*)(?:\.\d+)?", value):
            raise ValueError("Require an explicit decimal source string")
        value = Decimal(value)
    elif type(value) not in {int, Decimal}:
        raise ValueError("Require a JSON number, never boolean or guessed numeric string")
    value = Decimal(value)
    if not value.is_finite() or not 0 <= value <= Decimal("999999999999999"):
        raise ValueError("Trade price number exceeds finite nonnegative budget")
    return value


def decode_page(raw, plan, symbol, vendor, page, *, encoding):
    plan = Plan.model_validate(plan.model_dump())
    source_url(plan, symbol, vendor, page)
    data = json_payload(raw, encoding)
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        raise ValueError("Trade price response requires a data array")
    if vendor == "SSI":
        if data.get("code") != "SUCCESS" or data.get("status") != "ok":
            raise ValueError("SSI trade price response failed")
        paging = data.get("paging", {})
        if not isinstance(paging, dict):
            raise ValueError("Invalid SSI pagination")
        total, index, size = (paging.get(k) for k in ["total", "page", "pageSize"])
        expected_size = 40
    else:
        total, index, size = (data.get(k) for k in ["totalElements", "currentPage", "size"])
        expected_size = 1000
        if (
            type(data.get("totalPages")) is not int
            or type(total) is not int
            or data["totalPages"] != (total + 999) // 1000
        ):
            raise ValueError("VNDIRECT page counts differ")
    if (
        any(type(v) is not int for v in [total, index, size])
        or total < 0
        or total > 100000
        or index != page
        or size != expected_size
    ):
        raise ValueError("Trade source pagination identity differs")
    rows = data["data"]
    if len(rows) != max(0, min(size, total - (page - 1) * size)):
        raise ValueError("Trade source row count differs from pagination")
    parsed = []
    with localcontext(Context(prec=50)):
        for ordinal, row in enumerate(rows):
            if (
                not isinstance(row, dict)
                or row.get("symbol" if vendor == "SSI" else "code") != symbol
            ):
                raise ValueError("Trade source equity identity differs")
            is_ssi = vendor == "SSI"
            if not is_ssi and (row.get("floor") != "HOSE" or row.get("type") != "STOCK"):
                raise ValueError("Require the HOSE equity price series")
            stamp = row.get("tradingDate" if is_ssi else "date")
            if not isinstance(stamp, str):
                raise ValueError("Missing trade session date")
            fmt = "%d/%m/%Y" if is_ssi else "%Y-%m-%d"
            day = datetime.strptime(stamp, fmt).date()
            if day.strftime(fmt) != stamp or not plan.start <= day.isoformat() <= plan.end:
                raise ValueError("Trade session date is outside the request or noncanonical")
            multiplier = Decimal(1 if is_ssi else 1000)
            values = {}
            for name in PRICE_FIELDS:
                raw_key = name + "Raw" if is_ssi else name
                adj_key = (
                    ("closePriceAdjusted" if name == "close" else name)
                    if is_ssi
                    else "ad" + name.title()
                )
                values[name] = literal(number(row[raw_key], string=is_ssi) * multiplier)
                values["adjusted_" + name] = literal(
                    number(row[adj_key], string=is_ssi) * multiplier
                )
            for name, key in [
                ("reference", "refPrice" if is_ssi else "basicPrice"),
                ("ceiling", "ceilingPrice"),
                ("floor", "floorPrice"),
            ]:
                values[name] = literal(number(row[key], string=is_ssi) * multiplier)
            if any(Decimal(v) <= 0 for v in values.values()):
                raise ValueError("Require positive trade price fields")
            volume = number(row["totalMatchVol" if is_ssi else "nmVolume"], string=is_ssi)
            if volume != volume.to_integral_value() or volume > 10**12:
                raise ValueError("Matching volume must be a whole share count")
            valid = (
                Decimal(values["low"])
                <= min(Decimal(values["open"]), Decimal(values["close"]))
                <= max(Decimal(values["open"]), Decimal(values["close"]))
                <= Decimal(values["high"])
            )
            parsed.append(
                {
                    "session_date": day.isoformat(),
                    **values,
                    "volume": int(volume),
                    "ohlc_order_valid": valid,
                    "source_page": page,
                    "source_row": ordinal,
                    "source_time_label": row.get("time") if not is_ssi else stamp,
                    "available_at": None,
                }
            )
    return {
        "symbol": symbol,
        "vendor": vendor,
        "page": page,
        "size": size,
        "total": total,
        "rows": parsed,
    }


def combine(plan, symbol, vendor, pages):
    plan = Plan.model_validate(plan.model_dump())
    source_url(plan, symbol, vendor, 1)
    if not pages or len(pages) > (plan.max_ssi_pages if vendor == "SSI" else 1):
        raise ValueError("No captured trade pages")
    size = 40 if vendor == "SSI" else 1000
    if (
        [p["page"] for p in pages] != list(range(1, len(pages) + 1))
        or len({p["total"] for p in pages}) != 1
        or any(p["symbol"] != symbol or p["vendor"] != vendor or p["size"] != size for p in pages)
    ):
        raise ValueError("Trade pages are missing, duplicated or changed total/identity")
    rows = [r for p in pages for r in p["rows"]]
    dates = [r["session_date"] for r in rows]
    if len(dates) != len(set(dates)):
        raise ValueError("Duplicate trade session across pages; never silently deduplicate")
    rows.sort(key=lambda r: r["session_date"])
    total = pages[0]["total"]
    complete = len(rows) == total and len(pages) == max(1, (total + size - 1) // size)
    return {
        "symbol": symbol,
        "vendor": vendor,
        "price_unit": "VND",
        "field_basis": "SSI_*Raw_and_closePriceAdjusted"
        if vendor == "SSI"
        else "VNDIRECT_non_ad_and_ad_fields",
        "source_price_multiplier": "1" if vendor == "SSI" else "1000",
        "unit_basis": "provider_field_names_and_selected_reference_calibration; not_independent_full_history_validation",
        "volume_basis": "matching_volume_only; SSI.totalMatchVol_or_VNDIRECT.nmVolume",
        "provider_total": total,
        "captured_pages": len(pages),
        "provider_pagination_complete": complete,
        "bars": rows,
        "sessions_by_year": dict(Counter(r["session_date"][:4] for r in rows)),
        "ohlc_issue_dates": [r["session_date"] for r in rows if not r["ohlc_order_valid"]],
        "adjustment_status": "provider_reported_trade_fields; recipe_and_revision_history_unverified",
        "historical_availability_validated": False,
        "eligible_for_execution": False,
    }


def compare(plan, frames, failures, witness_audit, legacy):
    if (
        witness_audit.get("kind") != "real_price_basis_witness_diagnostic"
        or witness_audit.get("eligible_for_execution") is not False
    ):
        raise ValueError("Require replayed reference witness diagnostic")
    mapping = {(f["symbol"], f["vendor"]): f for f in frames}
    if len(mapping) != len(frames):
        raise ValueError("Duplicate vendor equity frame")
    legacy_dates = {
        n["symbol"]: {b["session_date"] for b in n["normalized"]["bars"]}
        for n in legacy
        if n.get("normalized")
    }
    symbols, differences, anchors = [], [], []
    for symbol in plan.symbols:
        left, right = (mapping.get((symbol, v)) for v in ["SSI", "VNDIRECT"])
        by_vendor = {
            v: {b["session_date"]: b for b in mapping[(symbol, v)]["bars"]}
            for v in ["SSI", "VNDIRECT"]
            if (symbol, v) in mapping
        }
        common = sorted(set(by_vendor.get("SSI", {})) & set(by_vendor.get("VNDIRECT", {})))
        count_before = len(differences)
        for day in common:
            for field in COMPARE_FIELDS:
                a, b = by_vendor["SSI"][day][field], by_vendor["VNDIRECT"][day][field]
                if Decimal(a) != Decimal(b):
                    differences.append(
                        {
                            "symbol": symbol,
                            "session_date": day,
                            "field": field,
                            "SSI": a,
                            "VNDIRECT": b,
                        }
                    )
        for w in witness_audit["witnesses"]:
            if w["symbol"] != symbol:
                continue
            for vendor, bars in by_vendor.items():
                prior = bars.get(w["previous_observed_session"])
                ex = bars.get(w["adjustment_date"])
                checks = {
                    "preceding_close_matches_unadjusted_reference": prior is not None
                    and prior["close"] == w["unadjusted_reference_claim"],
                    "ex_reference_matches_adjusted_reference": ex is not None
                    and ex["reference"] == w["adjusted_reference_claim"],
                }
                anchors.append(
                    {
                        "witness_id": w["witness_id"],
                        "symbol": symbol,
                        "vendor": vendor,
                        "previous_session": w["previous_observed_session"],
                        "adjustment_date": w["adjustment_date"],
                        "close": prior["close"] if prior else None,
                        "unadjusted_reference_claim": w["unadjusted_reference_claim"],
                        "ex_reference": ex["reference"] if ex else None,
                        "adjusted_reference_claim": w["adjusted_reference_claim"],
                        "checks": checks,
                        "agreement_on_selected_fields": all(checks.values()),
                        "independent_gold": False,
                        "eligible_for_execution": False,
                    }
                )
        days_a, days_b = (set(by_vendor.get(v, {})) for v in ["SSI", "VNDIRECT"])
        dates_match = bool(common) and days_a == days_b
        observed = legacy_dates.get(symbol)
        coverage = dates_match and observed is not None and days_a == observed
        complete = (
            left is not None
            and right is not None
            and left["provider_pagination_complete"]
            and right["provider_pagination_complete"]
        )
        valid = (
            left is not None
            and right is not None
            and not left["ohlc_issue_dates"]
            and not right["ohlc_issue_dates"]
        )
        symbol_anchors = [a for a in anchors if a["symbol"] == symbol]
        anchor_checks_pass = not symbol_anchors or all(
            a["agreement_on_selected_fields"] for a in symbol_anchors
        )
        symbols.append(
            {
                "symbol": symbol,
                "common_sessions": len(common),
                "SSI_only": sorted(days_a - days_b),
                "VNDIRECT_only": sorted(days_b - days_a),
                "both_provider_pages_complete": complete,
                "dates_match_legacy_snapshot": coverage,
                "raw_field_disagreements": len(differences) - count_before,
                "disagreements_by_field": dict(
                    Counter(d["field"] for d in differences[count_before:])
                ),
                "selected_anchor_checks_pass": anchor_checks_pass,
                "raw_OHLC_valid": valid,
                "reported_trade_fields_candidate": bool(
                    complete
                    and coverage
                    and valid
                    and anchor_checks_pass
                    and len(differences) == count_before
                ),
                "eligible_for_execution": False,
            }
        )
    return {
        "protocol": PROTOCOL,
        "kind": "real_dual_trade_price_diagnostic",
        "research_result": False,
        "eligible_for_execution": False,
        "historical_availability_validated": False,
        "independent_gold": False,
        "upstream_source_independence_established": False,
        "raw_prices_reconstructed_from_factors": False,
        "frames": frames,
        "failures": failures,
        "symbols": symbols,
        "field_disagreements": differences,
        "anchor_comparisons": anchors,
        "counts": {
            "normalized_vendor_bars": sum(len(f["bars"]) for f in frames),
            "common_symbol_sessions": sum(s["common_sessions"] for s in symbols),
            "raw_field_disagreements": len(differences),
            "disagreements_by_field": dict(Counter(d["field"] for d in differences)),
            "disagreement_symbol_sessions": len(
                {(d["symbol"], d["session_date"]) for d in differences}
            ),
            "anchor_vendor_pairs": len(anchors),
            "anchor_vendor_pairs_agree": sum(a["agreement_on_selected_fields"] for a in anchors),
        },
        "limitations": [
            "Provider raw-field naming and selected anchor agreement do not prove full independent historical validity",
            "Both vendors may share upstream data; agreeing prices do not establish source independence",
            "Adjusted fields and source-reported time labels are retained, not treated as known-at or broker availability",
            "Pagination and date-set agreement are coverage diagnostics, not independently verified exchange calendars",
            "No verified factor/revision history, entitlement eligibility, real execution adapter or strategy returns",
        ],
    }
