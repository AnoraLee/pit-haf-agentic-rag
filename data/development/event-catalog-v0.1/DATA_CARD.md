# Event catalog development v0.1

Ngày 09/11/2026. Danh mục sự kiện quan sát từ Vietcap và metadata đối
soát nguồn do trợ lý thực hiện; không là nhãn người dùng hoặc kết quả
đầu tư. Protocol `event_catalog_diagnostic_v0.1`.

- Capture DIV/ISS giai đoạn 2021–2024: FPT 20 record, HPG 5, VCB 4.
  Cả ba báo hoàn chỉnh một trang; lịch sử thực tế chưa được xác nhận đủ.
- 11 cash dividend, 9 stock distribution đủ trường cho đối soát phát
  triển. 9 ESOP/phát hành riêng/khác được giữ raw và chuẩn hóa, chặn
  khỏi phân phối cho người nắm giữ. Không coi mọi ISS là cổ phiếu thưởng.
- Bốn thành phần của ba sự kiện VSDC mốc 38 có record join duy nhất;
  số tiền/tỷ lệ và ngày trả/listing được so đều đồng thuận. Ex-date vẫn
  là quan sát provider, không có bằng chứng mới từ sở được xác nhận.
- Có hai PDF gốc HPG tải trực tiếp, trợ lý đọc đủ năm trang. Thông báo
  hỗ trợ record 24/05/2024; BCTC cũ vẫn ghi 03/06, giữ bất đồng. Giữ
  lượt tải DNS thất bại và một lượt thử lại thủ công thành công.
- Không sửa book nguồn cũ, không suy giờ khả dụng từ public/listing date,
  không xác minh giá unadjusted/factor và không tạo entitlement thật.
- Plan/study mang tính phát triển sau khi quan sát source/schema, không
  preregistered holdout hoặc semantic gold độc lập. 146 hash cũ giữ nguyên.

Study: `outputs/event-catalog-development/20261109T134046Z-c825e89a/`.
Capture: `outputs/event-catalog-sources/20261109T133303Z-9238c324/`.
Run: `outputs/event-catalogs/20261109T133917Z-8c3959de/`.

Raw JSON/gzip/PDF/ảnh/CSV/run và log ở local ngoài Git; chủ dự án tự đồng
bộ archive lên Drive. Metadata ở đây không thay thế archive dependency.
[Quy tắc và nguồn](../../../docs/research/40-event-catalog.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

`eligible_for_execution=false`, `historical_availability_validated=false`,
`research_result=false`, `independent_gold=false`. Cohort PiT strict 0.
Không tạo review DB thật, tải giá mới hoặc gọi LLM trong mốc này.
