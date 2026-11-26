"""Balance-sheet headers, opening-date comparison anchors, and panel-local wrapped labels."""

import json
import math
import re
from statistics import median

from pit_haf.data import pdf_tables as legacy
from pit_haf.data import pdf_tables_v05 as layout
from pit_haf.data import pdf_tables_v09 as currency
from pit_haf.data.financial_sections import contains, normalized
from pit_haf.data.snapshots import canonical
from pit_haf.llm.ollama import sha256

EXTRACTOR = "pdf_word_cells_v0.12"
POLICY = "configs/table_units_v0_12.json"
OPENING_DATE = re.compile(r"0?1[/.-]0?1[/.-]((?:19|20)\d{2})$")
SIGN_ALTERNATION_SLASH = re.compile(
    r"(?:\([a-zà-ỹ\s]+\)/[a-zà-ỹ]+|[a-zà-ỹ]+/\([a-zà-ỹ\s]+\))",
    re.IGNORECASE,
)
RULES = {
    "protocol": "header_local_scaled_units_v0.12",
    "status": "development_not_frozen",
    "above_header_font_heights": 4,
    "below_header_font_heights": 2.5,
    "column_tolerance_font_heights": 2,
    "column_gap_fraction": 0.25,
    "pre_row_wrap_font_heights": 1.45,
    "pre_row_indent_font_heights": 0.75,
    "post_row_wrap_font_heights": 1.7,
    "post_row_indent_font_heights": 3,
    "header_words": [
        "stt",
        "chi",
        "tieu",
        "ma",
        "so",
        "thuyet",
        "minh",
        "nam",
        "ngay",
        "don",
        "vi",
        "trieu",
        "ty",
        "dong",
        "vnd",
        "vnđ",
        "tai",
        "san",
        "nguon",
        "von",
    ],
    "trailing_fragments": ["va", "cua", "ve", "tai", "tu", "cho"],
    "require_all_aligned_columns": True,
    "single_global_declaration_only": True,
    "allow_opening_date_comparison_columns": True,
    "emit_opening_date_annual_cells": False,
    "allow_sign_alternation_slashes": True,
    "allow_conflict_override": False,
    "allow_numeric_rescaling": False,
}
HEADER_WORDS = set(RULES["header_words"])
PREFIX_STRIP_WORDS = {"ma", "so", "thuyet", "minh", "tai", "san", "nguon", "von"}
TRAILING_FRAGMENTS = set(RULES["trailing_fragments"])
aligned, complete = layout.aligned, layout.complete
label_cluster, column_anchors = layout.label_cluster, layout.column_anchors


def load_policy(root):
    policy = json.loads((root / POLICY).read_bytes())
    if policy != RULES:
        raise ValueError("Unknown v0.12 table unit/geometry policy")
    return policy


def period_key(text):
    opening = OPENING_DATE.fullmatch(text)
    if opening:
        return f"01/01/{opening[1]}"
    return legacy.YEAR.fullmatch(text)[1]


def header_groups(rows):
    clean = [
        row
        for row in rows
        if all(
            legacy.YEAR.fullmatch(w["text"]) or normalized(w["text"]) in HEADER_WORDS for w in row
        )
    ]
    groups = []
    for row in clean:
        years = [w for w in row if legacy.YEAR.fullmatch(w["text"])]
        if not 2 <= len(years) <= 12:
            continue
        cutoff = 2.5 * median(b["x1"] - a["x1"] for a, b in zip(years, years[1:]))
        parts = [[]]
        for year in years:
            if parts[-1] and year["x1"] - parts[-1][-1]["x1"] > cutoff:
                parts.append([])
            parts[-1].append(year)
        for cols in parts:
            keys = [period_key(w["text"]) for w in cols]
            if (
                2 <= len(cols) <= 8
                and len(set(keys)) == len(keys)
                and any(not OPENING_DATE.fullmatch(w["text"]) for w in cols)
            ):
                groups.append(
                    {
                        "columns": cols,
                        "top": min(w["top"] for w in cols),
                        "bottom": max(w["bottom"] for w in cols),
                    }
                )
    return groups


def resolve_units(context, header, left, right):
    cols = header["columns"]
    font = median(c["bottom"] - c["top"] for c in cols)
    boundary = min(c["x0"] for c in cols) - 2 * font
    clean = []
    for row in context:
        band = header["bottom"] <= row[0]["top"] <= header["bottom"] + 2.5 * font
        if band:
            row = [
                w
                for w in row
                if not (w["x1"] < boundary and normalized(w["text"]) in PREFIX_STRIP_WORDS)
            ]
        if row:
            clean.append(row)
    units, diagnostic = currency.resolve_units(clean, header, left, right)
    if not units or diagnostic.get("unit_binding_basis") != "scaled_header_phrase":
        return units, diagnostic
    low = header["top"] - font * RULES["above_header_font_heights"]
    high = header["bottom"] + font * RULES["below_header_font_heights"]
    refs = [
        r
        for r in legacy.phrase_refs(clean, legacy.UNITS)
        if low <= r["source"]["bbox"][1] and r["source"]["bbox"][3] <= high
    ]
    detail = {**diagnostic, "scaled_unit_policy": RULES["protocol"]}
    gap = min((b["x0"] + b["x1"] - a["x0"] - a["x1"]) / 2 for a, b in zip(cols, cols[1:]))
    tolerance = min(
        font * RULES["column_tolerance_font_heights"], gap * RULES["column_gap_fraction"]
    )
    by_col = {
        c["id"]: [
            r
            for r in refs
            if abs(sum(r["source"]["bbox"][::2]) / 2 - (c["x0"] + c["x1"]) / 2) <= tolerance
        ]
        for c in cols
    }
    if any(by_col.values()):
        if all(len(v) == 1 for v in by_col.values()):
            result = {
                c["id"]: {**by_col[c["id"]][0], "binding_basis": "scaled_aligned_year_column"}
                for c in cols
            }
            return result, {**detail, "unit_binding_basis": "scaled_aligned_year_columns"}
        return {}, {**detail, "unit_binding_failure": "partial_or_ambiguous_scaled_column_units"}
    if len(refs) == 1 and refs[0]["source"]["bbox"][2] < min(c["x0"] for c in cols) - tolerance:
        ref = refs[0]
        row = next(
            (r for r in clean if set(ref["source"]["word_ids"]).issubset({w["id"] for w in r})),
            [],
        )
        text = normalized(" ".join(w["text"] for w in row))
        if text == normalized(ref["source"]["text"]) or contains(text, "don vi"):
            value = {**ref, "binding_basis": "single_global_scaled_unit_declaration"}
            return {c["id"]: value for c in cols}, {
                **detail,
                "unit_binding_basis": "single_global_scaled_unit_declaration",
            }
    return {}, {**detail, "unit_binding_failure": "missing_or_ambiguous_header_local_scaled_unit"}


def formula_cluster(row, lower, edge, width):
    words = [w for w in row if lower <= w["x0"] and w["x1"] < edge - 2]
    clusters = [[]]
    for w in words:
        limit = max((w["bottom"] - w["top"]) * 3, width * 0.025)
        if clusters[-1] and w["x0"] - clusters[-1][-1]["x1"] > limit:
            clusters.append([])
        clusters[-1].append(w)
    usable = [
        p
        for p in clusters
        if p
        and p[0]["text"].startswith("(")
        and p[-1]["text"].endswith(")")
        and any("=" in w["text"] or "+" in w["text"] or "-" in w["text"] for w in p)
    ]
    return usable[-1] if usable else []


def has_unit_or_ratio_slash(label_words):
    text = " ".join(w["text"] for w in label_words)
    if "/" not in text:
        return False
    cleaned = SIGN_ALTERNATION_SLASH.sub("", text)
    return "/" in cleaned


def is_truncated_or_unbalanced(label_words):
    text = " ".join(w["text"] for w in label_words)
    if text.count("(") != text.count(")"):
        return True
    tokens = normalized(text).split()
    return bool(tokens and tokens[-1] in TRAILING_FRAGMENTS)


def bind_words(
    words,
    *,
    width,
    height,
    content_hash,
    page_number,
    unit_resolver=resolve_units,
    extractor=EXTRACTOR,
):
    if not 0 < width < 10000 or not 0 < height < 10000 or len(words) > 12000:
        raise ValueError("PDF page geometry/word budget exceeded")
    for i, w in enumerate(words):
        if (
            w["id"] != i
            or not isinstance(w["text"], str)
            or not w["text"].strip()
            or any(not math.isfinite(w[k]) for k in ("x0", "x1", "top", "bottom"))
            or not (
                0 <= w["x0"] < w["x1"] <= width + 1 and 0 <= w["top"] < w["bottom"] <= height + 1
            )
        ):
            raise ValueError("Invalid/out-of-page word geometry")
    rows = legacy.word_rows(words)
    groups = header_groups(rows)
    headers = []
    skipped = []
    for h in groups:
        cols = h["columns"]
        h["tolerance"] = min(
            min(b["x1"] - a["x1"] for a, b in zip(cols, cols[1:])) * 0.25, width * 0.035
        )
        preceding = [
            g["columns"][-1]["x1"]
            for g in groups
            if abs(g["top"] - h["top"]) < height * 0.12 and g["columns"][-1]["x1"] < cols[0]["x0"]
        ]
        lower = max(preceding, default=-10) + 5
        bottom = min(
            (
                g["top"]
                for g in groups
                if g["top"] > h["bottom"] + 10
                and abs(g["columns"][0]["x1"] - cols[0]["x1"]) < h["tolerance"]
            ),
            default=height,
        )
        cols = column_anchors(rows, h, width, bottom)
        if not cols:
            continue
        h["columns"] = cols
        starts = []
        for row in rows:
            if not h["bottom"] < row[0]["top"] < bottom:
                continue
            values = aligned(row, cols, h["tolerance"])
            if not complete(values, cols):
                continue
            edge = min(v[0]["x0"] for v in values.values())
            label = label_cluster(row, lower, edge, width)
            if label and any(c.isalpha() for w in label for c in w["text"]):
                starts.append(label[0]["x0"])
        if len(starts) < 3:
            continue
        h.update(left=min(starts), lower=lower, bottom_limit=bottom, aligned_rows=len(starts))
        headers.append(h)
    cells, diagnostics = [], []
    for index, h in enumerate(headers):
        cols, tolerance = h["columns"], h["tolerance"]
        right = min(
            (
                g["left"] - 10
                for g in headers
                if abs(g["top"] - h["top"]) < height * 0.12 and g["left"] > cols[-1]["x1"]
            ),
            default=width,
        )
        context_left = max(h["lower"], h["left"] - max(40, width * 0.025))
        context = [
            [w for w in row if context_left <= w["x0"] < right]
            for row in rows
            if h["top"] - height * 0.20 <= row[0]["top"] <= h["bottom"] + 30
        ]
        context = [r for r in context if r]
        if unit_resolver is None:
            units = legacy.phrase_refs(context, legacy.UNITS)
            unit_values = {u["value"] for u in units}
            units_by_column = {c["id"]: units[0] for c in cols} if len(unit_values) == 1 else {}
            unit_diagnostic = {}
        else:
            units_by_column, unit_diagnostic = unit_resolver(context, h, context_left, right)
            unit_values = {u["value"] for u in units_by_column.values()}
        scopes = legacy.phrase_refs(context, {"hop nhat": "consolidated", "rieng le": "parent"})
        scope_values = {s["value"] for s in scopes}
        diagnostic = {
            "header_index": index,
            "year_word_ids": [c["id"] for c in cols],
            "opening_date_word_ids": [c["id"] for c in cols if OPENING_DATE.fullmatch(c["text"])],
            "aligned_rows": h["aligned_rows"],
            "unit_values": sorted(unit_values),
            "scope_values": sorted(scope_values),
            "label_region_left": h["left"],
            "numeric_column_right_edges": [c["anchor"] for c in cols],
        }
        diagnostic.update(unit_diagnostic)
        diagnostics.append(diagnostic)
        if len(unit_values) != 1 or any(c["id"] not in units_by_column for c in cols):
            diagnostic["stop_reason"] = "missing_or_ambiguous_currency_unit"
            continue
        scope = scopes[0] if len(scope_values) == 1 else None
        panel_rows = [
            local
            for row in rows
            if h["bottom"] < row[0]["top"] < h["bottom_limit"]
            and (local := [w for w in row if h["left"] - 10 <= w["x0"] < right])
        ]
        consumed = set()
        for row_index, local in enumerate(panel_rows):
            values = aligned(local, cols, tolerance)
            if not complete(values, cols):
                if values:
                    skipped.append(
                        {
                            "header_index": index,
                            "row_word_ids": [w["id"] for w in local],
                            "reason": "incomplete_or_duplicate_column_alignment",
                        }
                    )
                continue
            edge = min(v[0]["x0"] for v in values.values())
            label = label_cluster(local, h["left"] - 10, edge, width)
            if not label:
                label = formula_cluster(local, h["left"] - 10, edge, width)
            if not label:
                continue
            font_height = median(w["bottom"] - w["top"] for w in label)
            parts = [label]
            if row_index > 0 and (row_index - 1) not in consumed:
                prev_row = panel_rows[row_index - 1]
                if not aligned(prev_row, cols, tolerance):
                    prev_label = label_cluster(prev_row, h["left"] - 10, edge, width)
                    if (
                        prev_label
                        and not prev_label[-1]["text"].endswith(":")
                        and 0
                        < label[0]["top"] - prev_label[0]["top"]
                        < font_height * RULES["pre_row_wrap_font_heights"]
                        and abs(label[0]["x0"] - prev_label[0]["x0"])
                        <= font_height * RULES["pre_row_indent_font_heights"]
                    ):
                        first_text = label[0]["text"]
                        both_upper = all(
                            not c.islower()
                            for w in (*prev_label, *label)
                            for c in w["text"]
                            if c.isalpha()
                        )
                        if first_text[0].islower() or first_text.startswith("(") or both_upper:
                            parts.insert(0, prev_label)
                            consumed.add(row_index - 1)
            if not any(c.isalpha() for part in parts for w in part for c in w["text"]):
                continue
            last_top = max(w["top"] for w in local)
            for next_index in range(row_index + 1, min(row_index + 3, len(panel_rows))):
                nxt_row = panel_rows[next_index]
                if aligned(nxt_row, cols, tolerance):
                    break
                following = [w for w in nxt_row if h["left"] - 10 <= w["x0"] < edge - 2]
                if (
                    not following
                    or not 0
                    < following[0]["top"] - last_top
                    < font_height * RULES["post_row_wrap_font_heights"]
                ):
                    break
                if (
                    not following[0]["text"][0].islower()
                    or abs(following[0]["x0"] - parts[0][0]["x0"])
                    > RULES["post_row_indent_font_heights"] * font_height
                ):
                    break
                parts.append(following)
                consumed.add(next_index)
                last_top = max(w["top"] for w in following)
            label_words = [w for part in parts for w in part]
            for col in cols:
                if OPENING_DATE.fullmatch(col["text"]):
                    continue
                value = values[col["id"]][0]
                reasons = [] if scope else ["missing_or_ambiguous_statement_scope"]
                if is_truncated_or_unbalanced(label_words):
                    reasons.append("wrapped_label_requires_review")
                if value["text"] == "-":
                    reasons.append("dash_is_not_zero")
                if has_unit_or_ratio_slash(label_words):
                    reasons.append("row_specific_unit_or_ratio_requires_review")
                fields = {
                    "label": legacy.locator(label_words),
                    "label_parts": [legacy.locator(p) for p in parts],
                    "value": legacy.locator([value]),
                    "period": legacy.locator([col]),
                    "unit": units_by_column[col["id"]],
                    "statement_scope": scope,
                }
                identity = {
                    "extractor": extractor,
                    "content_hash": content_hash,
                    "page": page_number,
                    "header_index": index,
                    "fields": fields,
                }
                cells.append(
                    {
                        "cell_id": sha256(canonical(identity)),
                        **identity,
                        "year": legacy.YEAR.fullmatch(col["text"])[1],
                        "review_reasons": reasons,
                        "structural_status": "needs_review" if reasons else "linked_candidate",
                        "semantic_support": "not_assessed",
                        "human_reviewed": False,
                    }
                )
    return {
        "extractor": extractor,
        "pdfplumber_version": legacy.pdfplumber.__version__,
        "content_hash": content_hash,
        "page": page_number,
        "width": width,
        "height": height,
        "coordinate_system": "PDF points; top-left origin; word boxes, not character offsets",
        "words": words,
        "header_diagnostics": diagnostics,
        "skipped_rows": skipped,
        "cells": cells,
    }


def extract_page(payload, content_hash, page_number):
    original = legacy.extract_page(payload, content_hash, page_number)
    table = bind_words(
        original["words"],
        width=original["width"],
        height=original["height"],
        content_hash=content_hash,
        page_number=page_number,
    )
    table["excluded_outside_or_rotated_words"] = original["excluded_outside_or_rotated_words"]
    return table


def replay_page(bundle, payload):
    if extract_page(payload, bundle["content_hash"], bundle["page"]) != bundle:
        raise ValueError("Table v0.12 bundle differs from raw PDF extraction")
    return True
