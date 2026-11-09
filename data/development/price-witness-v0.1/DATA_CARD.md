# Price-basis witness development v0.1

Ngày 09/11/2026. Đối chiếu hai mốc giá tham chiếu SSI với snapshot KBS
và catalog sự kiện đã ghim. Protocol `price_basis_witness_diagnostic_v0.1`.
Nguồn do tổ chức phát hành chứng quyền công bố; số/bbox do trợ lý chép
và chọn bằng đọc ảnh, chưa có người dùng xác nhận độc lập.

- Bốn nguồn SSI: hai trang công bố, hai PDF; đã đọc đủ tám trang ảnh.
  Bảng/ngữ cảnh trên trang 3 mỗi PDF có locator và SHA-256. Kiểm hash/
  link/page/bbox không thay xác nhận ngữ nghĩa số trên ảnh hoặc chữ ký.
- Hai pairing FPT/HPG đồng thuận catalog về ngày điều chỉnh quan sát và
  cash/stock. Không là thông báo ex-date gốc của sở hoặc đóng bất đồng HPG.
- Close KBS trước ngày điều chỉnh không khớp hai anchor chưa điều chỉnh
  được SSI nêu: FPT 96.184 so với 146.500, HPG 21.146 so với 31.300 VND.
  Phép so dựa trên giả định tham chiếu trước điều chỉnh tương ứng close
  trước đó và thứ tự phiên quan sát; lịch/semantics chưa xác nhận độc lập.
- Báo mismatch tại anchor, giữ unknown. Không suy recipe/factor toàn
  chuỗi, không nhân ngược tỷ lệ, không đổi raw/normalized hoặc tạo lệnh.
  Chênh lệch công thức cash/stock với giá tham chiếu giữ nguyên, chưa áp
  quy tắc rounding/tolerance thị trường. Giá ex-close không dùng làm anchor.
- Curation/selection mang tính phát triển sau đọc nguồn, không là
  preregistered holdout hoặc gold độc lập. 157 hash cũ giữ nguyên.

Study: `outputs/price-witness-development/20261109T140049Z-e1c29476/`.
Nguồn: `outputs/price-witness-sources/20261109T135020Z-5bbaec46/`.
Audit: `outputs/price-witness-audits/20261109T140052Z-fe3d5383/`.

Raw PDF/HTML/PNG/CSV, input và test log ở local ngoài Git; chủ dự án tự
đồng bộ archive lên Drive. Metadata nhỏ không thay toàn bộ dependency.
[Nguồn và cách chạy](../../../docs/research/41-price-basis-witnesses.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

`eligible_for_execution=false`, `historical_availability_validated=false`,
`research_result=false`, `independent_gold=false`. Strict PiT cohort 0.
Không tải giá mới, gọi LLM hoặc tạo database review thật trong mốc này.
