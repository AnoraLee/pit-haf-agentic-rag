# Observed price-panel development v0.1

Cập nhật 10/11/2026; study bắt đầu 09/11/2026.
Protocol `observed_price_panel_v0.1`, policy
`observed_price_panel_policy_v0.1`. Chọn nguồn sau khảo sát do trợ lý
thực hiện, không holdout hoặc gold độc lập.

- Cố định VNDIRECT, sao nguyên OHLCV đã chuẩn hóa VND cho FPT/HPG/VCB
  trong 2021–2024: 998 dòng/mã, tổng 2.994. Không trộn SSI/CafeF,
  adjusted/reference/trần/sàn, fallback, điền hoặc chỉnh giá.
- Cách ly cả ba dòng còn tranh chấp OHLCV: hai open ngày 16/04/2021
  và volume FPT 05/07/2021. Giữ đủ bar và case ID; 2.991 dòng ứng viên
  còn lại không là một lịch liên tục được phép bỏ các dòng cách ly.
- Giữ toàn bộ 82 case unresolved, gồm 79 case không phải OHLCV nằm
  trong issue ledger. Chọn feed không tự giải quyết bất đồng.
- Mỗi bar có vendor/source ID/ordinal/hash, `available_at=None`.
  Cửa sổ 1–60 phiên quan sát không dùng dòng sau phiên yêu cầu. Trong
  tám probe: ba bị chặn vì cách ly, một thiếu lịch sử, bốn đủ kiểm tra
  hồi cứu. Cả tám bị chặn khi yêu cầu đầu vào thực thi.
- Replay khớp, 191 hash bảo vệ giữ nguyên; 39 test mới và toàn bộ
  1.081 test đạt, lint đạt. Không tải giá/gọi LLM/cài package hoặc tạo
  database review thật trong mốc này.

Study: `outputs/price-panel-development/20261109T152230Z-877b0c39/`.
Panel: `outputs/price-panels/20261109T152239Z-ae196c1a/`.

Git chỉ lưu metadata nhỏ, code/config và tài liệu; panel/CSV/run/log
ở local, chủ dự án tự đồng bộ Drive. Đây là tái tổ chức giá đã ghim,
không tăng số tài liệu corpus hoặc số quan sát thị trường độc lập.
[Cách chạy và giới hạn](../../../docs/research/44-observed-price-panel.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

`eligible_for_execution=false`, `historical_availability_validated=false`,
`independent_gold=false`, `research_result=false`; strict PiT cohort 0.
Chưa có known-at/revision lịch sử, đủ lịch sàn/quyền/giờ broker/chi phí.
Không đổi nhãn thành synthetic, tạo lệnh hoặc tính lợi suất thị trường.
