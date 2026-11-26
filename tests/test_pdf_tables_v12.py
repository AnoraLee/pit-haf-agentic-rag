"""Regression tests for v0.12 balance-sheet headers, opening-date columns, and wrapped labels."""

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_pdf_tables_v05 import fixture

from pit_haf.data import panel_caption_pages_v12 as captions_v12
from pit_haf.data import pdf_tables_v10 as v10
from pit_haf.data import pdf_tables_v11 as v11
from pit_haf.data import pdf_tables_v12 as v12
from pit_haf.data.snapshots import SnapshotStore
from pit_haf.research import table_context

ROOT = Path(__file__).resolve().parents[1]


def make_words(rows_spec):
    words = []
    for top, parts in rows_spec:
        for text, x0, x1 in parts:
            words.append(
                {
                    "id": len(words),
                    "text": text,
                    "x0": x0,
                    "x1": x1,
                    "top": top,
                    "bottom": top + 10,
                }
            )
    return words


def test_balance_sheet_headers_tai_san_and_nguon_von_are_admitted():
    for header_prefix in (
        [("Tai", 60, 80), ("san", 82, 105)],
        [
            ("Nguon", 60, 90),
            ("von", 92, 115),
        ],
    ):
        rows = [
            (
                15,
                [
                    ("BẢNG", 40, 70),
                    ("CÂN", 72, 95),
                    ("ĐỐI", 97, 115),
                    ("KẾ", 117, 135),
                    ("TOÁN", 137, 165),
                    ("HỢP", 167, 190),
                    ("NHẤT", 192, 220),
                ],
            ),
            (35, [("Don", 40, 60), ("vi:", 62, 75), ("VND", 77, 100)]),
            (
                60,
                [
                    ("Ma", 35, 50),
                    ("so", 52, 58),
                    *header_prefix,
                    ("Thuyet", 200, 230),
                    ("minh", 232, 255),
                    ("2024", 280, 300),
                    ("2023", 380, 400),
                ],
            ),
            (90, [("TONG", 60, 90), ("CONG", 92, 120), ("100", 280, 300), ("90", 380, 400)]),
            (120, [("Tai", 60, 80), ("san", 82, 105), ("60", 280, 300), ("50", 380, 400)]),
            (
                150,
                [
                    ("No", 60, 75),
                    ("phai", 77, 98),
                    ("tra", 100, 115),
                    ("40", 280, 300),
                    ("40", 380, 400),
                ],
            ),
        ]
        ws = make_words(rows)
        old_bundle = v10.bind_words(
            copy.deepcopy(ws), width=600, height=800, content_hash="a" * 64, page_number=1
        )
        new_bundle = v12.bind_words(
            copy.deepcopy(ws), width=600, height=800, content_hash="a" * 64, page_number=1
        )
        assert not old_bundle["cells"]
        assert len(new_bundle["cells"]) == 6
        panel_res = captions_v12.inspect_panels(new_bundle, "2024", captions_v12.load_policy(ROOT))
        assert panel_res["eligible"] and panel_res["panels"][0]["scope_values"] == ["consolidated"]


def test_opening_date_comparison_column_verifies_alignment_without_false_conflict():
    rows = [
        (
            15,
            [
                ("BẢNG", 40, 70),
                ("CÂN", 72, 95),
                ("ĐỐI", 97, 115),
                ("KẾ", 117, 135),
                ("TOÁN", 137, 165),
                ("HỢP", 167, 190),
                ("NHẤT", 192, 220),
            ],
        ),
        (60, [("Ma", 35, 50), ("so", 52, 58), ("31/12/2024", 270, 310), ("1/1/2024", 370, 410)]),
        (72, [("VND", 285, 310), ("VND", 385, 410)]),
        (
            100,
            [
                ("TONG", 60, 90),
                ("TAI", 92, 110),
                ("SAN", 112, 135),
                ("224.489", 280, 310),
                ("187.782", 380, 410),
            ],
        ),
        (
            130,
            [
                ("NO", 60, 75),
                ("PHAI", 77, 100),
                ("TRA", 102, 125),
                ("109.842", 280, 310),
                ("84.946", 380, 410),
            ],
        ),
        (
            160,
            [
                ("VON", 60, 85),
                ("CHU", 87, 110),
                ("SO", 112, 128),
                ("HUU", 130, 155),
                ("114.647", 280, 310),
                ("102.836", 380, 410),
            ],
        ),
        # Row missing the 1/1/2024 comparison column must still be rejected as incomplete.
        (190, [("Hang", 60, 85), ("ton", 87, 105), ("kho", 107, 125), ("46.091", 280, 310)]),
    ]
    ws = make_words(rows)
    assert not v10.bind_words(
        copy.deepcopy(ws), width=600, height=800, content_hash="b" * 64, page_number=1
    )["cells"]
    bundle = v12.bind_words(
        copy.deepcopy(ws), width=600, height=800, content_hash="b" * 64, page_number=1
    )
    assert len(bundle["cells"]) == 3
    assert all(
        c["year"] == "2024" and c["fields"]["period"]["text"] == "31/12/2024"
        for c in bundle["cells"]
    )
    assert len(bundle["header_diagnostics"][0]["opening_date_word_ids"]) == 1
    assert len(bundle["skipped_rows"]) == 1
    ctx, trace = table_context.build_context(
        [
            {
                "source": {
                    "version_id": "v1",
                    "content_hash": "b" * 64,
                    "ticker": "HPG",
                    "source_url": "https://example.com/hpg.pdf",
                },
                "table": bundle,
            }
        ],
        query="Nguồn nêu thông tin nào về tài sản và nghĩa vụ nợ?",
        year="2024",
        policy=table_context.load_policy(ROOT),
    )
    assert len(ctx) == 3 and not trace["conflict_groups"]


def test_duplicate_closing_years_and_opening_only_headers_fail_closed():
    for col_a, col_b in [("31/12/2024", "31/12/2024"), ("2024", "2024"), ("1/1/2024", "1/1/2023")]:
        rows = [
            (20, [("Hop", 40, 60), ("nhat", 62, 85)]),
            (40, [("VND", 285, 310), ("VND", 385, 410)]),
            (60, [(col_a, 270, 310), (col_b, 370, 410)]),
            (100, [("A", 60, 80), ("10", 280, 310), ("20", 380, 410)]),
            (130, [("B", 60, 80), ("30", 280, 310), ("40", 380, 410)]),
            (160, [("C", 60, 80), ("50", 280, 310), ("60", 380, 410)]),
        ]
        bundle = v12.bind_words(
            make_words(rows), width=600, height=800, content_hash="c" * 64, page_number=1
        )
        assert not bundle["cells"]


def test_pre_row_wrapped_labels_and_section_heading_separation():
    rows = [
        (20, [("Hop", 40, 60), ("nhat", 62, 85)]),
        (60, [("2024", 280, 300), ("2023", 380, 400)]),
        (72, [("VND", 280, 300), ("VND", 380, 400)]),
        # Section heading with paragraph spacing (gap = 18 >= 14.5) must NOT merge into next row
        (95, [("LUU", 60, 85), ("CHUYEN", 87, 130), ("TIEN", 132, 160)]),
        (
            115,
            [
                ("LOI", 60, 80),
                ("NHUAN", 82, 120),
                ("TRUOC", 122, 160),
                ("THUE", 162, 190),
                ("100", 280, 300),
                ("90", 380, 400),
            ],
        ),
        # ALL-CAPS heading immediately above Title-case child row must NOT merge
        (
            140,
            [
                ("DIEU", 60, 85),
                ("CHINH", 87, 120),
                ("CHO", 122, 145),
                ("CAC", 147, 170),
                ("KHOAN", 172, 210),
            ],
        ),
        (152, [("Khau", 60, 85), ("hao", 87, 110), ("20", 280, 300), ("15", 380, 400)]),
        # Pre-row ALL-CAPS split total (gap = 12 < 14.5) MUST merge
        (
            180,
            [
                ("LUU", 60, 85),
                ("CHUYEN", 87, 130),
                ("TIEN", 132, 160),
                ("THUAN", 162, 195),
                ("TU", 197, 212),
                ("HOAT", 214, 240),
                ("DONG", 242, 270),
            ],
        ),
        (192, [("KINH", 60, 90), ("DOANH", 92, 135), ("120", 280, 300), ("105", 380, 400)]),
        # Pre-row formula-only second line (gap = 12 < 14.5) MUST merge and keep all formula tokens
        (
            220,
            [
                ("LUU", 60, 85),
                ("CHUYEN", 87, 130),
                ("TIEN", 132, 160),
                ("THUAN", 162, 200),
                ("TRONG", 202, 240),
                ("NAM", 242, 268),
            ],
        ),
        (
            232,
            [
                ("(50", 60, 78),
                ("=", 80, 88),
                ("20", 90, 104),
                ("+", 106, 114),
                ("30)", 116, 135),
                ("50", 230, 245),
                ("(50)", 280, 300),
                ("40", 380, 400),
            ],
        ),
        # Pre-row lowercase continuation MUST merge
        (
            260,
            [
                ("Tien", 60, 85),
                ("thu", 87, 108),
                ("tu", 110, 124),
                ("co", 126, 140),
                ("dong", 142, 170),
            ],
        ),
        (
            272,
            [
                ("khong", 60, 95),
                ("kiem", 97, 125),
                ("soat", 127, 155),
                ("10", 280, 300),
                ("5", 380, 400),
            ],
        ),
    ]
    bundle = v12.bind_words(
        make_words(rows), width=600, height=800, content_hash="d" * 64, page_number=1
    )
    cells_2024 = [c for c in bundle["cells"] if c["year"] == "2024"]
    labels = [c["fields"]["label"]["text"] for c in cells_2024]
    assert labels == [
        "LOI NHUAN TRUOC THUE",
        "Khau hao",
        "LUU CHUYEN TIEN THUAN TU HOAT DONG KINH DOANH",
        "LUU CHUYEN TIEN THUAN TRONG NAM (50 = 20 + 30)",
        "Tien thu tu co dong khong kiem soat",
    ]
    assert all(
        c["structural_status"] == "linked_candidate" and not c["review_reasons"] for c in cells_2024
    )
    assert len(cells_2024[2]["fields"]["label_parts"]) == 2
    assert len(cells_2024[3]["fields"]["label_parts"]) == 2
    assert len(cells_2024[4]["fields"]["label_parts"]) == 2


def test_two_panel_interleaved_rows_and_sign_alternation_slashes():
    left = fixture()
    # Replace row 0 label with post-row wrapped label ending in 've tai' + 'san hoat dong'
    # and row 1 label with sign-alternation slash 'tu/(cho)'
    # and row 2 label with ratio slash 'VND/co phieu'
    rows = [
        (20, [("Hop", 40, 60), ("nhat", 62, 85)]),
        (40, [("Trieu", 255, 275), ("VND", 277, 300), ("Trieu", 355, 375), ("VND", 377, 400)]),
        (60, [("2024", 280, 300), ("2023", 380, 400)]),
        (
            90,
            [
                ("Luu", 60, 80),
                ("chuyen", 82, 115),
                ("ve", 117, 130),
                ("tai", 132, 150),
                ("30", 280, 300),
                ("40", 380, 400),
            ],
        ),
        # Interleaved right-panel row at top=96 must not break left-panel continuation at top=102
        (96, [("Right", 700, 730), ("panel", 732, 760), ("row", 762, 785)]),
        (102, [("san", 60, 80), ("hoat", 82, 105), ("dong", 107, 135)]),
        (
            130,
            [
                ("Luu", 60, 80),
                ("chuyen", 82, 115),
                ("tu/(cho)", 117, 160),
                ("hoat", 162, 185),
                ("dong", 187, 215),
                ("59", 280, 300),
                ("(38)", 380, 400),
            ],
        ),
        (
            170,
            [
                ("Lai", 60, 80),
                ("co", 82, 95),
                ("ban", 97, 118),
                ("VND/co", 120, 160),
                ("phieu", 162, 195),
                ("1.751", 280, 300),
                ("1.005", 380, 400),
            ],
        ),
        # Truncated label with no continuation must still require review
        (
            210,
            [
                ("Chi", 60, 80),
                ("tieu", 82, 105),
                ("bi", 107, 120),
                ("cat", 122, 140),
                ("va", 142, 155),
                ("10", 280, 300),
                ("12", 380, 400),
            ],
        ),
    ]
    # Add a valid right panel so right boundary is computed
    right = copy.deepcopy(left)
    for w in right:
        w["x0"] += 650
        w["x1"] += 650
    ws = make_words(rows)
    for w in right:
        w["id"] = len(ws)
        ws.append(w)
    bundle = v12.bind_words(ws, width=1300, height=800, content_hash="e" * 64, page_number=1)
    left_2024 = [c for c in bundle["cells"] if c["header_index"] == 0 and c["year"] == "2024"]
    assert left_2024[0]["fields"]["label"]["text"] == "Luu chuyen ve tai san hoat dong"
    assert left_2024[0]["review_reasons"] == []
    assert left_2024[1]["fields"]["label"]["text"] == "Luu chuyen tu/(cho) hoat dong"
    assert left_2024[1]["review_reasons"] == []
    assert left_2024[2]["fields"]["label"]["text"] == "Lai co ban VND/co phieu"
    assert "row_specific_unit_or_ratio_requires_review" in left_2024[2]["review_reasons"]
    assert left_2024[3]["fields"]["label"]["text"] == "Chi tieu bi cat va"
    assert "wrapped_label_requires_review" in left_2024[3]["review_reasons"]


def test_real_corpus_pages_unlock_fpt_assets_hpg_assets_hpg_cash_and_vcb_cash():
    store = SnapshotStore(ROOT / "data/cache/evidence")
    fpt_hash = "041c5a2ac49f0e8f4a29f2b1fdb82aea00608579ad33c0606adf9ad06dd8da40"
    hpg_hash = "4f203765a2c39a14aa8c78838d3b21db5b03f663b2c4490b801d17427830446d"
    vcb_hash = "9deccc3518e23302d00353b4d371a9dd251b67b12f9fe58a4da4ad3c727e99f8"

    fpt_raw = store.read_blob(fpt_hash)
    fpt_148 = v12.extract_page(fpt_raw, fpt_hash, 148)
    fpt_149 = v12.extract_page(fpt_raw, fpt_hash, 149)
    fpt_150 = v12.extract_page(fpt_raw, fpt_hash, 150)
    assert any(
        c["year"] == "2024"
        and "TỔNG TÀI SẢN" in c["fields"]["label"]["text"]
        and c["fields"]["value"]["text"] == "71.999.995.678.620"
        and c["structural_status"] == "linked_candidate"
        for c in fpt_148["cells"]
    )
    assert any(
        c["year"] == "2024"
        and "NỢ PHẢI TRẢ" in c["fields"]["label"]["text"]
        and c["fields"]["value"]["text"] == "36.272.455.573.820"
        and c["structural_status"] == "linked_candidate"
        for c in fpt_149["cells"]
    )
    assert any(
        c["year"] == "2024"
        and "TỔNG NGUỒN VỐN" in c["fields"]["label"]["text"]
        and c["fields"]["value"]["text"] == "71.999.995.678.620"
        and c["structural_status"] == "linked_candidate"
        for c in fpt_150["cells"]
    )

    hpg_raw = store.read_blob(hpg_hash)
    hpg_101 = v12.extract_page(hpg_raw, hpg_hash, 101)
    hpg_105 = v12.extract_page(hpg_raw, hpg_hash, 105)
    hpg_107 = v12.extract_page(hpg_raw, hpg_hash, 107)
    assert any(
        c["year"] == "2024"
        and c["fields"]["label"]["text"] == "TỔNG TÀI SẢN (270 = 100 + 200)"
        and c["fields"]["value"]["text"] == "224.489.707.553.981"
        and c["structural_status"] == "linked_candidate"
        for c in hpg_101["cells"]
    )
    assert any(
        c["year"] == "2024"
        and c["fields"]["label"]["text"] == "LƯU CHUYỂN TIỀN THUẦN TỪ HOẠT ĐỘNG KINH DOANH"
        and c["fields"]["value"]["text"] == "6.608.320.655.215"
        and c["structural_status"] == "linked_candidate"
        for c in hpg_105["cells"]
    )
    assert any(
        c["year"] == "2024"
        and c["fields"]["label"]["text"]
        == "TIỀN VÀ CÁC KHOẢN TƯƠNG ĐƯƠNG TIỀN CUỐI NĂM (70 = 50 + 60 + 61)"
        and c["fields"]["value"]["text"] == "6.887.646.139.852"
        and c["structural_status"] == "linked_candidate"
        for c in hpg_107["cells"]
    )

    vcb_raw = store.read_blob(vcb_hash)
    vcb_68 = v12.extract_page(vcb_raw, vcb_hash, 68)
    assert any(
        c["year"] == "2024"
        and c["fields"]["label"]["text"] == "Lưu chuyển tiền thuần từ/(cho) hoạt động kinh doanh"
        and c["fields"]["value"]["text"] == "59.122.831"
        and c["structural_status"] == "linked_candidate"
        for c in vcb_68["cells"]
    )
    assert v12.replay_page(vcb_68, vcb_raw)


@pytest.mark.parametrize(
    "module,field,value",
    [
        (v12, "allow_conflict_override", True),
        (v12, "allow_numeric_rescaling", True),
        (v12, "emit_opening_date_annual_cells", True),
        (captions_v12, "allow_scope_assignment", True),
        (captions_v12, "allow_cross_page_scope", True),
        (captions_v12, "allow_numeric_rescaling", True),
    ],
)
def test_v12_policies_reject_unsafe_mutations(tmp_path, module, field, value):
    rel = getattr(module, "POLICY", None) or getattr(module, "PROFILE")
    policy = json.loads((ROOT / rel).read_bytes())
    policy[field] = value
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(policy), encoding="utf-8")
    with pytest.raises(ValueError):
        module.load_policy(tmp_path)


def test_panel_caption_pages_v12_session_gate_admits_balance_sheet_headers(monkeypatch):
    session = captions_v12.Session(ROOT)
    fpt_hash = "041c5a2ac49f0e8f4a29f2b1fdb82aea00608579ad33c0606adf9ad06dd8da40"
    hpg_hash = "4f203765a2c39a14aa8c78838d3b21db5b03f663b2c4490b801d17427830446d"
    store = SnapshotStore(ROOT / "data/cache/evidence")
    cat = SimpleNamespace(store=store)

    fpt_page = SimpleNamespace(
        version_id="fpt-v1",
        content_hash=fpt_hash,
        page=148,
        text="BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT\nĐơn vị tính: VND\nMã số Tài sản Thuyết minh 2024 2023",
    )
    fpt_gate = session.gate(cat, fpt_page, {"fpt-v1"})
    fpt_res = fpt_gate(fpt_page, "2024", "assets")
    assert fpt_res["eligible"] and fpt_res["geometry_checked"]

    hpg_page = SimpleNamespace(
        version_id="hpg-v1",
        content_hash=hpg_hash,
        page=101,
        text="BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT\nMã số Thuyết 31/12/2024 1/1/2024\nminh VND VND",
    )
    hpg_gate = session.gate(cat, hpg_page, {"hpg-v1"})
    hpg_res = hpg_gate(hpg_page, "2024", "assets")
    assert hpg_res["eligible"] and hpg_res["geometry_checked"]

    # Ensure v0.11 behavior remains untouched
    assert v11.load_policy(ROOT)["protocol"] == "header_local_scaled_units_v0.11"
