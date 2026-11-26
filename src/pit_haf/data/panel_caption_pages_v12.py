"""Page admission v0.12: balance-sheet header remainder words and opening-date columns."""

import copy
import io
import json
import re
from collections import OrderedDict

import pdfplumber

from pit_haf.data import panel_caption_pages as previous_captions
from pit_haf.data import pdf_tables as raw_tables
from pit_haf.data import pdf_tables_v12 as tables
from pit_haf.data import table_page_policy as years
from pit_haf.data.financial_sections import contains, normalized

PROFILE = "configs/panel_caption_pages_v0_12.json"
HEADER_DATE_TOKEN = re.compile(r"(?<![\w/])(?:(?:31/12|0?1/0?1)/)?((?:19|20)\d{2})(?![\w/])")
OPENING_DATE_TOKEN = re.compile(r"(?<![\w/])0?1/0?1/((?:19|20)\d{2})(?![\w/])")
RULES = {
    "protocol": "panel_caption_pages_v0.12",
    "status": "development_not_frozen",
    "max_document_pages": 400,
    "max_documents": 3,
    "max_page_words": 12000,
    "max_cached_pages": 32,
    "max_cached_words": 120000,
    "max_cached_cells": 5000,
    "max_caption_rows": 3,
    "max_caption_words": 45,
    "caption_alignment_font_heights": 3,
    "caption_vertical_font_heights": 4,
    "cluster_gap_font_heights": 3,
    "cluster_gap_page_fraction": 0.015,
    "caption_left_margin_page_fraction": 0.05,
    "caption_left_margin_font_heights": 4,
    "max_caption_left_margin_page_fraction": 0.15,
    "column_remainder_words": [
        "nam",
        "chenh",
        "lech",
        "stt",
        "chi",
        "tieu",
        "thuyet",
        "minh",
        "ma",
        "so",
        "don",
        "vi",
        "trieu",
        "ty",
        "dong",
        "vnd",
        "tai",
        "san",
        "nguon",
        "von",
    ],
    "require_caption_above_panel_header": True,
    "require_unambiguous_page_scope": True,
    "allow_opening_date_comparison_columns": True,
    "allow_scope_assignment": False,
    "allow_cross_page_scope": False,
    "allow_numeric_rescaling": False,
}


def load_policy(root):
    value = json.loads((root / PROFILE).read_bytes())
    if value != RULES:
        raise ValueError("Unknown v0.12 panel-caption policy")
    return value


def inspect_headers(text, year_policy, remainder_words):
    observed = set()
    extra = []
    rows = text.splitlines()
    for i, line in enumerate(rows):
        matches = list(HEADER_DATE_TOKEN.finditer(line))
        closing = [m for m in matches if not OPENING_DATE_TOKEN.match(m.group(0))]
        if not (1 <= len(matches) <= year_policy["max_column_year_tokens"] and closing):
            continue
        remainder = normalized(HEADER_DATE_TOKEN.sub(" ", line))
        if len(remainder.split()) > year_policy["max_header_words"] or any(
            word not in remainder_words for word in remainder.split()
        ):
            continue
        nearby = normalized(
            " ".join(
                rows[
                    max(0, i - year_policy["nearby_header_lines_before"]) : i
                    + year_policy["nearby_header_lines_after"]
                    + 1
                ]
            )
        )
        if not any(contains(nearby, unit) for unit in year_policy["unit_phrases"]):
            continue
        found_years = sorted({m.group(1) for m in closing})
        observed.update(found_years)
        extra.append({"line_index": i, "text": line, "years": found_years})
    return {"years": sorted(observed), "column_headers": extra}


def page_check(page, expected_year, topic, year_policy, remainder_words):
    result = inspect_headers(page.text, year_policy, remainder_words)
    applies = topic in year_policy["numeric_topics"] and bool(expected_year)
    eligible = not applies or expected_year in result["years"]
    return {
        **result,
        "eligible": eligible,
        "reason": (
            "requested_year_in_observed_header"
            if eligible and applies
            else "not_a_numeric_annual_query"
            if not applies
            else "missing_year_header"
            if not result["years"]
            else "header_period_mismatch"
        ),
    }


def inspect_panels(table, year, policy):
    """A qualifying panel admits the page; it never supplies a field to another panel/cell."""
    words = table["words"]
    if len(words) > policy["max_page_words"] or table["extractor"] != tables.EXTRACTOR:
        raise ValueError("Panel caption geometry/extractor differs")
    converted = {**table, "extractor": previous_captions.tables.EXTRACTOR}
    # Closing-year check: opening-date columns (01/01/YYYY) cannot alone satisfy closing year YYYY.
    filtered_headers = []
    for header in converted["header_diagnostics"]:
        closing_ids = [
            wid
            for wid in header["year_word_ids"]
            if wid not in set(header.get("opening_date_word_ids", []))
        ]
        if any(raw_tables.YEAR.fullmatch(words[i]["text"])[1] == year for i in closing_ids):
            filtered_headers.append(header)
    converted["header_diagnostics"] = filtered_headers
    return previous_captions.inspect_panels(converted, year, policy)


class Session:
    """Bounded raw geometry cache for v0.12; no model or OCR."""

    def __init__(self, root):
        self.policy = load_policy(root)
        self.year_policy = years.load_policy(root)
        self.remainder_words = set(self.policy["column_remainder_words"])
        self.cache = OrderedDict()
        self.decisions = OrderedDict()
        self.documents = {}

    def geometry(self, store, digest, number):
        policy = self.policy
        raw = store.read_blob(digest)
        if digest not in self.documents:
            if len(self.documents) >= policy["max_documents"] or len(raw) > 128 * 1024 * 1024:
                raise ValueError("Panel geometry document/byte budget exceeded")
            with pdfplumber.open(io.BytesIO(raw)) as pdf:
                count = len(pdf.pages)
            if not 1 <= count <= policy["max_document_pages"]:
                raise ValueError("Panel geometry document page budget exceeded")
            self.documents[digest] = count
        if type(number) is not int or not 1 <= number <= self.documents[digest]:
            raise ValueError("Panel geometry page index differs")
        key = digest, number
        if key not in self.cache:
            self.cache[key] = tables.extract_page(raw, digest, number)
        self.cache.move_to_end(key)
        result = copy.deepcopy(self.cache[key])
        while (
            len(self.cache) > policy["max_cached_pages"]
            or sum(len(t["words"]) for t in self.cache.values()) > policy["max_cached_words"]
            or sum(len(t["cells"]) for t in self.cache.values()) > policy["max_cached_cells"]
        ):
            self.cache.popitem(last=False)
        return result

    def gate(self, catalog, scope, allowed):
        if allowed == set() or (allowed is not None and scope.version_id not in allowed):
            raise ValueError("Panel geometry requires gateway-delivered version")

        def check(page, year, topic):
            if page.version_id != scope.version_id:
                raise ValueError("Panel geometry source version differs")
            result = page_check(page, year, topic, self.year_policy, self.remainder_words)
            if topic not in {"income", "revenue", "assets", "cash"} or not result["eligible"]:
                return {**result, "panels": [], "geometry_checked": False}
            if type(page.page) is not int:
                raise ValueError("Panel geometry page index differs")
            catalog.store.read_blob(page.content_hash)
            key = page.content_hash, page.page, year
            if key not in self.decisions:
                table = self.geometry(catalog.store, page.content_hash, page.page)
                self.decisions[key] = inspect_panels(table, year, self.policy)
            self.decisions.move_to_end(key)
            decision = copy.deepcopy(self.decisions[key])
            while (
                len(self.decisions)
                > self.policy["max_documents"] * self.policy["max_document_pages"]
                or sum(
                    len(panel["caption"]["word_ids"])
                    for value in self.decisions.values()
                    for panel in value["panels"]
                )
                > self.policy["max_cached_words"]
            ):
                self.decisions.popitem(last=False)
            return {**result, **decision, "geometry_checked": True}

        return check
