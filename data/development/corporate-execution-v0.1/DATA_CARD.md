# Corporate execution development v0.1

Ngày 09/11/2026. Bộ metadata phát triển do trợ lý tạo, không là nhãn
người dùng hoặc kết quả tài chính. Protocol thực thi:
`synthetic_corporate_execution_v0.1`.

- Một fixture tự tạo: `SYN_A`, sáu phiên, tiền đầu 2.320, phí/slippage/
  thuế bằng 0, lô 1; các tham số không đại diện thị trường thật.
- Quyền từ trade inventory trước lệnh mở cửa ngày quyền; gồm cổ phiếu
  mua trước đó còn chờ thanh toán, loại mua ngay mở cửa ngày quyền.
  Đây là giả định, chưa xác nhận điều kiện đăng ký hưởng quyền thực tế.
- 20 cổ phiếu giá 116 → giá 100, quyền 20 tiền + 3 cổ phiếu: tổng 2.320.
  Pending assets tính vào NAV/exposure; receipt áp đúng một lần, chỉ
  sử dụng tài sản sau timestamp đã khai báo. Có giữ cổ phiếu lô lẻ và quyền
  chờ về cuối mẫu, không ép thanh lý hoặc tự retry lệnh.
- Ba policy manual/Q0/Q1 mỗi hai phiên. Cả sáu close của mỗi run có NAV
  2.320; kết quả replay khớp. Đây không là lợi suất nghiên cứu.
- Cấu hình, schema và code snapshot được ghim SHA-256 trong run.
  Bảo vệ 136 artifact/hash cũ, replay tám run cũ; không sửa các protocol
  trước, source book hoặc bất đồng ngày HPG.
- Không tạo database review thật, tải giá mới, gọi LLM hoặc nâng cohort
  PiT strict. Chưa có accepted ex-date proof mới hoặc adapter giá thật.

Plan/study: `outputs/corporate-execution-development/20261109T131723Z-e6466610/`.
Run, JSON/CSV, input và log nằm ngoài Git. Metadata nhỏ trong thư mục này
không thay thế archive; chủ dự án tự đồng bộ archive lên Drive.

[Quy tắc và các run](../../../docs/research/39-corporate-execution.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

`eligible_for_execution=false`, `historical_availability_validated=false`,
`venue_calendar_verified=false`, `research_result=false`,
`independent_gold=false`. Lịch/availability chỉ được khai báo giả lập;
giá thật chưa rõ adjustment/factor, lịch sử sự kiện chưa đầy đủ.
