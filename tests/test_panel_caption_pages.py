"""Geometric captions on staggered table panels; isolated synthetic fixtures."""

import copy
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter
from test_pdf_tables_v05 import fixture
from test_qualified_table_coverage import scoped_pdf

from pit_haf.data import panel_caption_pages as p
from pit_haf.data import pdf_tables_v10 as tables
from pit_haf.llm.ollama import sha256

ROOT = Path(__file__).resolve().parents[1]


def words(scope="consolidated", shift=0, x=0):
    ws = [w for w in fixture() if w["text"] not in {"Hop", "nhat"}]
    caption = "TAI CHINH HOP NHAT" if scope == "consolidated" else "TAI CHINH RIENG LE"
    if scope:
        ws.extend(
            [
                {"text": "BAO CAO TINH HINH", "x0": 35, "x1": 240, "top": 5, "bottom": 15},
                {"text": caption, "x0": 35, "x1": 225, "top": 20, "bottom": 30},
            ]
        )
    for i, w in enumerate(ws):
        w["id"] = i
        w["x0"] += x
        w["x1"] += x
        w["top"] += shift
        w["bottom"] += shift
    return ws


def table(ws, width=1300):
    for i, w in enumerate(ws):
        w["id"] = i
    return tables.bind_words(ws, width=width, height=800, content_hash="a" * 64, page_number=1)


def test_wrapped_caption_in_staggered_left_panel_survives_other_panel_header():
    t = table(words(shift=130) + words(scope=None, x=650))
    original = copy.deepcopy(t)
    result = p.inspect_panels(t, "2024", p.load_policy(ROOT))
    assert result["eligible"] and result["scope_assignment_performed"] is False
    assert len(result["panels"]) == 1
    assert result["panels"][0]["caption"]["text"] == "BAO CAO TINH HINH TAI CHINH HOP NHAT"
    assert t == original
    assert all(t["words"][i]["x0"] < 650 for i in result["panels"][0]["caption"]["word_ids"])
    assert any(c["fields"]["statement_scope"] is None for c in t["cells"])


@pytest.mark.parametrize("scope", ["consolidated", "parent"])
def test_caption_scope_is_read_with_original_word_ids_and_boxes(scope):
    t = table(words(scope), width=600)
    result = p.inspect_panels(t, "2024", p.load_policy(ROOT))
    assert result["eligible"] and result["panels"][0]["scope_values"] == [scope]
    ref = result["panels"][0]["caption"]
    assert p.raw_tables.locator([t["words"][i] for i in ref["word_ids"]]) == ref


@pytest.mark.parametrize("label_left,eligible", [(150, True), (350, False)])
def test_large_caption_font_handles_indented_labels_with_a_bounded_margin(label_left, eligible):
    ws = fixture()
    for w in ws:
        if w["x1"] < 200:
            w["x0"] += label_left - 60
            w["x1"] += label_left - 60
    ws.append(
        {
            "text": "BAO CAO TINH HINH TAI CHINH HOP NHAT",
            "x0": 35,
            "x1": 590,
            "top": 0,
            "bottom": 30,
        }
    )
    result = p.inspect_panels(table(ws, width=1200), "2024", p.load_policy(ROOT))
    assert result["eligible"] is eligible


def test_mixed_parent_and_consolidated_panels_fail_closed():
    result = p.inspect_panels(table(words() + words("parent", x=650)), "2024", p.load_policy(ROOT))
    assert not result["eligible"] and result["reason"] == "ambiguous_panel_scopes"


@pytest.mark.parametrize(
    "change", ["after_header", "distant_scope", "different_year", "no_caption"]
)
def test_body_footnotes_unknown_year_and_distant_scope_do_not_qualify(change):
    ws = words()
    if change == "after_header":
        for w in ws:
            if w["text"].startswith(("BAO CAO", "TAI CHINH")):
                w["top"] += 400
                w["bottom"] += 400
    elif change == "distant_scope":
        for w in ws:
            if w["text"].startswith("TAI CHINH"):
                w["x0"] += 180
                w["x1"] += 180
    elif change == "no_caption":
        ws = words(scope=None)
    result = p.inspect_panels(
        table(ws, width=600), "2021" if change == "different_year" else "2024", p.load_policy(ROOT)
    )
    assert not result["eligible"]


def test_empty_allowlist_and_wrong_version_stop_before_geometry(monkeypatch):
    session = p.Session(ROOT)
    cat = SimpleNamespace(store=object())
    scope = SimpleNamespace(version_id="allowed")
    monkeypatch.setattr(session, "geometry", lambda *a: pytest.fail("Gate opened raw PDF"))
    with pytest.raises(ValueError):
        session.gate(cat, scope, set())
    with pytest.raises(ValueError):
        session.gate(cat, scope, {"other"})
    gate = session.gate(cat, scope, {"allowed"})
    with pytest.raises(ValueError):
        gate(SimpleNamespace(version_id="other"), "2024", "income")
    result = gate(SimpleNamespace(version_id="allowed", text="Thông tin rủi ro"), "2024", "risk")
    assert result["eligible"] and not result["geometry_checked"]
    result = gate(
        SimpleNamespace(version_id="allowed", text="2023 2022\nVND VND"), "2024", "income"
    )
    assert not result["eligible"] and not result["geometry_checked"]


def test_geometry_cache_copies_results_and_rechecks_raw_on_hit(monkeypatch):
    raw = scoped_pdf()
    digest = sha256(raw)

    class Store:
        count = 0

        def read_blob(self, h):
            assert h == digest
            self.count += 1
            if self.count == 3:
                raise ValueError("synthetic changed raw")
            return raw

    store = Store()
    session = p.Session(ROOT)
    first = session.geometry(store, digest, 1)
    first["words"].clear()
    assert session.geometry(store, digest, 1)["words"]
    with pytest.raises(ValueError, match="changed raw"):
        session.geometry(store, digest, 1)


def test_decision_cache_reuses_geometry_across_topics_but_rechecks_bytes_and_year(monkeypatch):
    reads, geometry_calls = [], []
    changed = False

    def read_blob(digest):
        reads.append(digest)
        if changed:
            raise ValueError("synthetic changed raw")
        return b"verified by store"

    session = p.Session(ROOT)
    t = table(words(), width=600)
    monkeypatch.setattr(session, "geometry", lambda *a: geometry_calls.append(a) or t)
    catalog = SimpleNamespace(store=SimpleNamespace(read_blob=read_blob))
    page = SimpleNamespace(
        version_id="allowed", content_hash="a" * 64, page=1, text="2024 2023\nVND VND"
    )
    gate = session.gate(catalog, page, {"allowed"})
    result = gate(page, "2024", "income")
    assert result["eligible"] and result["geometry_checked"]
    result["panels"].clear()
    assert gate(page, "2024", "assets")["panels"]
    assert len(geometry_calls) == 1 and len(reads) == 2
    gate(page, "2023", "revenue")
    assert len(geometry_calls) == 2 and len(session.decisions) == 2
    page.page = True
    with pytest.raises(ValueError, match="page index"):
        gate(page, "2024", "assets")
    page.page, changed = 1, True
    with pytest.raises(ValueError, match="changed raw"):
        gate(page, "2024", "assets")
    assert len(geometry_calls) == 2


@pytest.mark.parametrize("limit", ["entries", "words"])
def test_decision_cache_evicts_lru_with_bounded_caption_references(monkeypatch, limit):
    session = p.Session(ROOT)
    session.policy.update(max_documents=1, max_document_pages=2, max_cached_words=3)
    monkeypatch.setattr(session, "geometry", lambda *a: {})
    monkeypatch.setattr(
        p,
        "inspect_panels",
        lambda *a: {
            "eligible": True,
            "panels": [{"caption": {"word_ids": [1, 2] if limit == "words" else []}}],
        },
    )
    page = SimpleNamespace(version_id="allowed", content_hash="a" * 64, page=1, text="2024\nVND")
    gate = session.gate(
        SimpleNamespace(store=SimpleNamespace(read_blob=lambda h: b"raw")), page, {"allowed"}
    )
    for number in [1, 2, 1, 3]:
        page.page = number
        gate(page, "2024", "income")
    expected = [1, 3] if limit == "entries" else [3]
    assert [key[1] for key in session.decisions] == expected


@pytest.mark.parametrize("limit", ["pages", "words", "cells"])
def test_geometry_cache_enforces_all_three_memory_budgets(monkeypatch, limit):
    writer = PdfWriter()
    for _ in range(33):
        writer.add_blank_page(width=600, height=800)
    out = io.BytesIO()
    writer.write(out)
    raw = out.getvalue()
    digest = sha256(raw)
    store = SimpleNamespace(read_blob=lambda h: raw)
    session = p.Session(ROOT)
    monkeypatch.setattr(
        p.tables,
        "extract_page",
        lambda raw, h, n: {
            "page": n,
            "words": [None] * (60000 if limit == "words" else 0),
            "cells": [None] * (2500 if limit == "cells" else 0),
        },
    )
    count = 33 if limit == "pages" else 3
    for n in range(1, count + 1):
        session.geometry(store, digest, n)
    assert len(session.cache) == 32 if limit == "pages" else len(session.cache) == 2


@pytest.mark.parametrize("number", [0, 2, True])
def test_geometry_page_index_is_bounded(number):
    raw = scoped_pdf()
    with pytest.raises(ValueError):
        p.Session(ROOT).geometry(SimpleNamespace(read_blob=lambda h: raw), sha256(raw), number)


@pytest.mark.parametrize(
    "key,value",
    [
        ("max_documents", 4),
        ("max_cached_pages", 1000),
        ("allow_scope_assignment", True),
        ("allow_cross_page_scope", True),
    ],
)
def test_policy_changes_require_new_version(tmp_path, key, value):
    policy = p.load_policy(ROOT)
    policy[key] = value
    f = tmp_path / p.PROFILE
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps(policy), encoding="utf-8")
    with pytest.raises(ValueError):
        p.load_policy(tmp_path)
