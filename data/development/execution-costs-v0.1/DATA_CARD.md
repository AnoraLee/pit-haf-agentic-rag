# Execution-cost component development v0.1

Ngày 10/11/2026. Protocol `execution_cost_components_v0.1` tính thành
phần phí môi giới/thuế bán từ nguồn đã ghim, không tạo tổng chi phí đầy
đủ hoặc kết quả thực thi thị trường.

- Hai HTML: thông báo SSI 06/09/2021 về gói 0,15% cho nhóm tài khoản
  mới chủ động đầu tư; Cổng Chính phủ 05/04/2023 dẫn thuế chuyển nhượng
  cá nhân 0,1% và nghĩa vụ cổ tức bằng cổ phiếu. Có raw/body SHA-256 và
  năm offset/token; curation trợ lý, chưa xác nhận độc lập.
- Chỉ chọn ngày 06/09/2021 cho chẩn đoán, không suy tính liên tục đến
  2024. Áp dụng phí đối xứng từng fill và không làm tròn là giả định;
  chưa có sao kê broker. Thuế chuyển nhượng tách riêng khỏi phí môi giới.
- Probe phải khai trạng thái nghĩa vụ cổ tức ngoài nguồn gốc lô bán.
  Bán cổ phiếu cùng loại khi còn/chưa rõ nghĩa vụ cũng bị chặn. Không
  tính thiếu bằng cách chỉ đánh dấu lô bán là mua thường.
- 11 probe dùng open trong panel mốc 44 và số lượng giả định: năm tính
  được các thành phần, sáu blocked. Các khoản chưa tính là null; trường
  `all_in_cost` luôn null. Không gộp probe thành danh mục hoặc lợi suất.
- Replay khớp, 198 hash bảo vệ giữ nguyên. Hai request nguồn thành công,
  không tải giá/gọi LLM/cài package/tạo database review thật. Xem kết quả
  kiểm thử đầy đủ trong validation; lượt phát triển ngắt để thêm phạm vi
  thuế cổ tức được giữ log và chạy lại toàn bộ sau sửa.

Nguồn: `outputs/execution-cost-sources/20261110T053316Z-9b903a41/`.
Study: `outputs/execution-cost-development/20261110T054755Z-d34a6b38/`.
Audit: `outputs/execution-cost-audits/20261110T054804Z-08800c97/`.

Git giữ code/config/metadata nhỏ, không HTML/CSV/run/JUnit/log; chủ dự
án tự đồng bộ raw lên Drive. Hai nguồn không tự nhập vào corpus.
[Nguồn và cách chạy](../../../docs/research/45-execution-cost-components.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

`eligible_for_execution=false`, `historical_availability_validated=false`,
`independent_gold=false`, `research_result=false`; strict PiT cohort 0.
Chưa có lịch sử phí liên tục, thuế cổ tức đầy đủ, rounding/slippage,
lot/tick/giờ broker hoặc adapter thực thi thị trường hoàn chỉnh.
