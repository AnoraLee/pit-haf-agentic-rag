# Price-conflict development v0.1

Ngày 09/11/2026. Protocol `price_conflict_diagnostic_v0.1` tạo hồ sơ cho
82 bất đồng giữa SSI và VNDIRECT ở mốc 42. Điều tra sau quan sát do trợ
lý thực hiện, không holdout, xác nhận con người hoặc gold độc lập.

- Đủ 82 case, 146 ngữ cảnh vendor/phiên, giữ raw pointer/hash và cả hai
  giá trị. Cả 82 vẫn unresolved; không sửa giá hoặc chọn nguồn tự động.
- Bổ sung 47 dòng CafeF: FPT/HPG tháng 4 có 20 dòng/mã, FPT 01–09/07
  có 7. Nguồn có HTML nhãn đơn vị/template, query HOSE, budget 31 ngày/
  40 dòng. Giá nhân 1.000 sang VND; giữ giá điều chỉnh riêng, khối lượng
  chỉ gồm khớp lệnh. Bốn request chính thức thành công; sáu khảo sát,
  gồm hai response rỗng ban đầu, được bảo toàn.
- CafeF khớp VNDIRECT ở hai open ngày 16/04/2021 và volume FPT ngày
  05/07/2021. Không có trường để kiểm trực tiếp 79 giá trị tham chiếu/
  trần/sàn. Chưa chứng minh ba feed có upstream độc lập.
- Trong 67 tham chiếu bất đồng, 64 giá SSI không khớp `close − change`
  của chính phản hồi; VNDIRECT có 0. Đây là chẩn đoán dưới giả định
  semantics, chưa xác nhận công thức sở, nguyên nhân lag hoặc revision.
  Close một/hai phiên trước chỉ là ngữ cảnh, không giá thay thế.
- Replay khớp, 180 hash cũ giữ nguyên. Không gọi LLM, cài package hay
  tạo database review thật. Các số đo không là semantic accuracy.

Nguồn: `outputs/price-conflict-sources/20261109T144950Z-cf522c6e/`.
Study: `outputs/price-conflict-development/20261109T145707Z-03b1dfa4/`.
Audit: `outputs/price-conflict-audits/20261109T145713Z-d675b028/`.

Git chỉ giữ metadata nhỏ, code/config và tài liệu; raw/run/CSV/log ở
local, chủ dự án tự đồng bộ Drive. 47 dòng là dữ liệu giá bổ sung,
không cộng vào số tài liệu corpus. Metadata không thay dependency.
[Nguồn và cách chạy](../../../docs/research/43-price-conflict-dossiers.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

`eligible_for_execution=false`, `historical_availability_validated=false`,
`independent_gold=false`, `research_result=false`; strict PiT cohort 0.
Chưa có adapter giá thật, đủ lịch/ex-date/giờ tài khoản, lợi suất thị
trường, full hierarchy hoặc ablation cuối.
