"""Header-local scaled units; plain VND and all literal numeric geometry remain v0.10."""

import json
from statistics import median

from pit_haf.data import pdf_tables as raw
from pit_haf.data import pdf_tables_v10 as previous
from pit_haf.data.financial_sections import contains, normalized

EXTRACTOR = "pdf_word_cells_v0.11"
POLICY = "configs/table_units_v0_11.json"
RULES = {
    "protocol": "header_local_scaled_units_v0.11",
    "status": "development_not_frozen",
    "above_header_font_heights": 4,
    "below_header_font_heights": 2.5,
    "column_tolerance_font_heights": 2,
    "column_gap_fraction": 0.25,
    "require_all_aligned_columns": True,
    "single_global_declaration_only": True,
    "allow_conflict_override": False,
    "allow_numeric_rescaling": False,
}


def load_policy(root):
    policy = json.loads((root / POLICY).read_bytes())
    if policy != RULES:
        raise ValueError("Unknown header-local scaled-unit policy")
    return policy


def resolve_units(context, header, left, right):
    units, diagnostic = previous.resolve_units(context, header, left, right)
    if not units or diagnostic.get("unit_binding_basis") != "scaled_header_phrase":
        return units, diagnostic
    cols = header["columns"]
    font = median(c["bottom"] - c["top"] for c in cols)
    low = header["top"] - font * RULES["above_header_font_heights"]
    high = header["bottom"] + font * RULES["below_header_font_heights"]
    refs = [
        r
        for r in raw.phrase_refs(context, raw.UNITS)
        if low <= r["source"]["bbox"][1] and r["source"]["bbox"][3] <= high
    ]
    detail = {**diagnostic, "scaled_unit_policy": RULES["protocol"]}
    gap = min((b["x0"] + b["x1"] - a["x0"] - a["x1"]) / 2 for a, b in zip(cols, cols[1:]))
    tolerance = min(
        font * RULES["column_tolerance_font_heights"], gap * RULES["column_gap_fraction"]
    )
    aligned = {
        c["id"]: [
            r
            for r in refs
            if abs(sum(r["source"]["bbox"][::2]) / 2 - (c["x0"] + c["x1"]) / 2) <= tolerance
        ]
        for c in cols
    }
    if any(aligned.values()):
        if all(len(v) == 1 for v in aligned.values()):
            result = {
                c["id"]: {**aligned[c["id"]][0], "binding_basis": "scaled_aligned_year_column"}
                for c in cols
            }
            return result, {**detail, "unit_binding_basis": "scaled_aligned_year_columns"}
        return {}, {**detail, "unit_binding_failure": "partial_or_ambiguous_scaled_column_units"}
    if len(refs) == 1 and refs[0]["source"]["bbox"][2] < min(c["x0"] for c in cols) - tolerance:
        ref = refs[0]
        row = next(
            (r for r in context if set(ref["source"]["word_ids"]).issubset({w["id"] for w in r})),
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


def bind_words(words, *, width, height, content_hash, page_number):
    return previous.bind_words(
        words,
        width=width,
        height=height,
        content_hash=content_hash,
        page_number=page_number,
        unit_resolver=resolve_units,
        extractor=EXTRACTOR,
    )


def extract_page(payload, content_hash, page_number):
    original = raw.extract_page(payload, content_hash, page_number)
    table = bind_words(
        original["words"],
        width=original["width"],
        height=original["height"],
        content_hash=content_hash,
        page_number=page_number,
    )
    table["excluded_outside_or_rotated_words"] = original["excluded_outside_or_rotated_words"]
    return table
