"""Page admission using scoped captions above individual table headers in PDF coordinates."""

import copy
import io
import json
from collections import OrderedDict
from statistics import median

import pdfplumber

from pit_haf.data import pdf_tables as raw_tables
from pit_haf.data import pdf_tables_v10 as tables
from pit_haf.data import qualified_table_pages as previous
from pit_haf.data import table_page_policy as years
from pit_haf.data.financial_sections import contains, normalized

PROFILE = "configs/panel_caption_pages_v0_11.json"
RULES = {
    "protocol": "panel_caption_pages_v0.11",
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
    "require_caption_above_panel_header": True,
    "require_unambiguous_page_scope": True,
    "allow_scope_assignment": False,
    "allow_cross_page_scope": False,
    "allow_numeric_rescaling": False,
}


def load_policy(root):
    value = json.loads((root / PROFILE).read_bytes())
    if value != RULES:
        raise ValueError("Unknown panel-caption policy")
    return value


def clusters(row, width, policy):
    result = [[]]
    for word in row:
        if result[-1]:
            prev = result[-1][-1]
            gap = max(
                policy["cluster_gap_font_heights"] * (prev["bottom"] - prev["top"]),
                width * policy["cluster_gap_page_fraction"],
            )
            if word["x0"] - prev["x1"] > gap:
                result.append([])
        result[-1].append(word)
    return result


def inspect_panels(table, year, policy):
    """A qualifying panel admits the page; it never supplies a field to another panel/cell."""
    words, width = table["words"], table["width"]
    if len(words) > policy["max_page_words"] or table["extractor"] != tables.EXTRACTOR:
        raise ValueError("Panel caption geometry/extractor differs")
    rows = raw_tables.word_rows(words)
    headers = table["header_diagnostics"]
    matches = []
    prefixes = tuple(" ".join(title.split()[:3]) for title in previous.TITLES)
    for header in headers:
        columns = [words[i] for i in header["year_word_ids"]]
        if not any(raw_tables.YEAR.fullmatch(w["text"])[1] == year for w in columns):
            continue
        if header.get("stop_reason") or len(header["unit_values"]) != 1:
            continue
        top = min(w["top"] for w in columns)
        neighbours = [
            (h, [words[i] for i in h["year_word_ids"]]) for h in headers if h is not header
        ]
        lower = max(
            (cs[-1]["x1"] + 5 for _, cs in neighbours if cs[-1]["x1"] < columns[0]["x0"]), default=0
        )
        right = min(
            (
                h["label_region_left"] - 10
                for h, _ in neighbours
                if h["label_region_left"] > columns[-1]["x1"]
            ),
            default=width,
        )
        font = max(
            (
                w["bottom"] - w["top"]
                for w in words
                if lower <= w["x0"] and w["x1"] <= right and w["bottom"] < top
            ),
            default=0,
        )
        margin = min(
            width * policy["max_caption_left_margin_page_fraction"],
            max(
                40,
                width * policy["caption_left_margin_page_fraction"],
                font * policy["caption_left_margin_font_heights"],
            ),
        )
        left = max(lower, header["label_region_left"] - margin)
        local = []
        for row in rows:
            part = [w for w in row if left <= w["x0"] and w["x1"] <= right and w["bottom"] < top]
            if part:
                local.extend(clusters(part, width, policy))
        for start in local:
            if not normalized(" ".join(w["text"] for w in start)).startswith(prefixes):
                continue
            font = median(w["bottom"] - w["top"] for w in start)
            aligned = [
                r
                for r in local
                if r[0]["top"] > start[0]["top"]
                and r[0]["top"] - start[0]["top"] <= policy["caption_vertical_font_heights"] * font
                and abs(r[0]["x0"] - start[0]["x0"])
                <= policy["caption_alignment_font_heights"] * font
            ]
            selected = []
            for line in [start, *aligned[: policy["max_caption_rows"] - 1]]:
                selected.extend(line)
                if len(selected) > policy["max_caption_words"]:
                    break
                text = normalized(" ".join(w["text"] for w in selected))
                if not text.startswith(previous.TITLES):
                    continue
                scopes = [
                    v
                    for k, v in [("hop nhat", "consolidated"), ("rieng le", "parent")]
                    if contains(text, k)
                ]
                if scopes:
                    matches.append(
                        {
                            "header_index": header["header_index"],
                            "scope_values": scopes,
                            "panel_x": [left, right],
                            "header_word_ids": header["year_word_ids"],
                            "caption": raw_tables.locator(selected),
                        }
                    )
                    break
    scopes = {scope for m in matches for scope in m["scope_values"]}
    return {
        "eligible": len(scopes) == 1,
        "panels": matches,
        "reason": "panel_caption_scope_and_year"
        if len(scopes) == 1
        else "ambiguous_panel_scopes"
        if len(scopes) > 1
        else "no_panel_caption_scope_and_year",
        "scope_assignment_performed": False,
    }


class Session:
    """Bounded raw geometry cache, instantiated per CLI run/replay; no model or OCR."""

    def __init__(self, root):
        self.policy = load_policy(root)
        self.year_policy = years.load_policy(root)
        self.cache = OrderedDict()
        self.decisions = OrderedDict()
        self.documents = {}

    def geometry(self, store, digest, number):
        policy = self.policy
        raw = store.read_blob(digest)  # A cache hit still verifies raw bytes.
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
            result = years.page_check(page, year, topic, self.year_policy)
            if topic not in {"income", "revenue", "assets", "cash"} or not result["eligible"]:
                return {**result, "panels": [], "geometry_checked": False}
            if type(page.page) is not int:
                raise ValueError("Panel geometry page index differs")
            catalog.store.read_blob(page.content_hash)  # Verify bytes even on a decision hit.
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
