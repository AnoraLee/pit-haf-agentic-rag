"""Same-page caption and column isolation regressions; synthetic, no semantic gold."""

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_pdf_tables_v05 import fixture

from pit_haf.data import pdf_tables_v09 as old
from pit_haf.data import pdf_tables_v10 as new
from pit_haf.data import qualified_table_pages as gate

ROOT = Path(__file__).resolve().parents[1]


def check(text, topic="income"):
    return gate.check(
        SimpleNamespace(text=text),
        "2024",
        topic,
        gate.old.load_policy(ROOT),
        gate.load_policy(ROOT),
    )


@pytest.mark.parametrize("scope", ["HỢP NHẤT", "RIÊNG LẺ"])
def test_statement_caption_before_year_columns_is_required(scope):
    text = f"BÁO CÁO KẾT QUẢ KINH DOANH {scope}\nĐơn vị: VND\nMã số Thuyết 2024 2023\nminh VND VND\nLợi nhuận 12 10"
    result = check(text)
    assert result["eligible"] and result["reason"] == "same_page_statement_scope_and_year"
    assert result["statement_captions"][0]["text"].endswith(scope)


@pytest.mark.parametrize(
    "caption",
    [
        "TÓM TẮT CÁC CHỈ SỐ",
        "BÁO CÁO THƯỜNG NIÊN HỢP NHẤT",
        "Theo báo cáo kết quả hợp nhất",
        "BÁO CÁO KẾT QUẢ HỢP NHẤT VÀ RIÊNG LẺ",
    ],
)
def test_summary_prose_or_ambiguous_caption_does_not_supply_scope(caption):
    assert not check(caption + "\nĐơn vị: VND\n2024 2023\nVND VND\nLợi nhuận 12 10")["eligible"]


def test_caption_after_table_and_body_years_cannot_qualify_numeric_page():
    assert not check("Đơn vị: VND\n2024 2023\nVND VND\nBÁO CÁO KẾT QUẢ HỢP NHẤT")["eligible"]
    assert not check("BÁO CÁO KẾT QUẢ HỢP NHẤT\nLợi nhuận năm 2024 đạt 12 VND")["eligible"]


def test_caption_wrap_and_window_budget_and_nonnumeric_queries():
    assert check("BÁO CÁO KẾT QUẢ KINH DOANH\nHỢP NHẤT\nĐơn vị VND\n2024 2023\nVND VND")["eligible"]
    assert not check("BÁO CÁO KẾT QUẢ\nA\nB\nHỢP NHẤT\n2024 2023\nVND VND")["eligible"]
    assert check("Thông tin rủi ro", topic="risk")["eligible"]


def bind(words):
    return new.bind_words(words, width=600, height=800, content_hash="a" * 64, page_number=1)


def test_false_footer_legal_year_panel_cannot_hide_main_row_labels():
    words = fixture()
    extra = [
        {"text": text, "x0": x0, "x1": x1, "top": 50, "bottom": 60}
        for text, x0, x1 in [
            ("2024", 1, 26),
            ("Thông", 35, 60),
            ("tư", 62, 75),
            ("22/12/2014", 125, 190),
        ]
    ]
    words.extend(extra)
    for i, w in enumerate(words):
        w["id"] = i
    original = copy.deepcopy(words)
    assert (
        old.bind_words(words, width=600, height=800, content_hash="a" * 64, page_number=1)["cells"]
        == []
    )
    result = bind(words)
    assert result["cells"] and result["extractor"] == new.EXTRACTOR
    assert words == original and result["words"] == words
    assert all(c["human_reviewed"] is False for c in result["cells"])


def currency_words(prefix="minh"):
    words = [w for w in fixture() if w["text"] not in {"Trieu", "VND"}]
    words.extend(
        [
            {"text": prefix, "x0": 100, "x1": 120, "top": 72, "bottom": 82},
            {"text": "VND", "x0": 280, "x1": 300, "top": 72, "bottom": 82},
            {"text": "VND", "x0": 380, "x1": 400, "top": 72, "bottom": 82},
        ]
    )
    for i, w in enumerate(words):
        w["id"] = i
    return words


def test_note_column_label_is_excluded_only_from_currency_band_not_source_words():
    words = currency_words()
    table = bind(words)
    assert table["cells"] and table["words"] == words
    assert all(c["fields"]["unit"]["value"] == "VND" for c in table["cells"])
    assert all(c["fields"]["unit"]["source"]["text"] == "VND" for c in table["cells"])


@pytest.mark.parametrize("prefix", ["USD", "Triệu", "ty", "unknown"])
def test_unknown_currency_scale_or_prose_is_not_silently_removed(prefix):
    assert bind(currency_words(prefix))["cells"] == []


def test_opening_and_closing_dates_of_same_year_remain_ambiguous():
    words = fixture()
    for w in words:
        if w["text"] == "2024":
            w["text"] = "31/12/2024"
        elif w["text"] == "2023":
            w["text"] = "1/1/2024"
    assert bind(words)["cells"] == []


@pytest.mark.parametrize(
    "key,value",
    [
        ("allow_cross_page_scope", True),
        ("max_caption_lines", 100),
        ("allow_numeric_rescaling", True),
    ],
)
def test_policy_changes_are_not_accepted_under_existing_version(tmp_path, key, value):
    target = tmp_path / gate.PROFILE
    target.parent.mkdir(parents=True)
    policy = gate.load_policy(ROOT)
    policy[key] = value
    target.write_text(json.dumps(policy), encoding="utf-8")
    with pytest.raises(ValueError):
        gate.load_policy(tmp_path)
