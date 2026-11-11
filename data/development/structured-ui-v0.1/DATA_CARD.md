# Structured analysis UI development v0.1

Ngày 11/11/2026. FastAPI/React nối workflow qualified và worker chọn
ô PDF vào mục “Phân tích theo ô PDF”, dùng câu hỏi/ticker/mode chung.
Giữ nguyên artifact và module trích xuất trước đó.

- Có chạy mới, lịch sử, mở worker CLI cũ, ảnh PDF và nút tô từng phần
  chỉ tiêu/số/năm/đơn vị/phạm vi. Mở lịch sử replay nguồn, không sinh
  model. Câu hỏi/mode của kết quả đã lưu hiển thị riêng.
- Toàn pipeline tối đa ba lượt sinh, dùng chung khóa model của API;
  runtime nguồn chưa rõ dừng trước worker, lỗi được lưu vào journal.
  Ticker/năm/cutoff/origin được kiểm trước generation, không nhận path
  hoặc config tùy ý từ client.
- Ba lượt thử từ trình duyệt được giữ: hai strict với cutoff mặc
  định hiển thị 01/04/2025 lúc 16:00 giờ Việt Nam đều zero generation;
  một khám phá FPT có ba lượt sinh, bốn ô context và một ô được chọn.
  Fact xác nhận vẫn 0. Không nhận đây là UI smoke cutoff 31/12/2024.
- Kiểm desktop, chiều rộng 390 px, sáu chế độ tô vùng, mở lại sau
  reload, ảnh nguồn tải thành công và console không lỗi. Ảnh/QA của
  trợ lý không phải xác nhận nguồn độc lập.
- 1.286 kiểm thử backend, gồm 18 test mới, lint, frontend build và
  Prettier check đạt; không bỏ test. 273 hash bảo vệ giữ nguyên.
- Ba lượt sinh mới, không tải corpus/giá hoặc tạo database review
  thật. Chốt fact/prediction vẫn đóng; giao diện không ghi phiếu duyệt.

Study: `outputs/structured-ui-development/20261111T021511Z-53d53528/`.
Pipeline strict: `outputs/structured-analyses/20261111T022447Z-09c888a5/`
và `outputs/structured-analyses/20261111T024549Z-4aa98625/`.
Pipeline khám phá: `outputs/structured-analyses/20261111T024809Z-d8946f85/`.

Git chỉ giữ code, tài liệu chức năng và metadata nhỏ. Corpus/raw PDF,
ô bảng, model request/response, journal, ảnh và log ở local ngoài Git;
chủ dự án tự đồng bộ Drive. Metadata không thay dependency để replay.

[Hành vi/cách dùng](../../../docs/research/50-structured-analysis-ui.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

Một câu hỏi FPT đã được xem khi phát triển, không có held-out accuracy,
ablation cuối, independent gold, Full PiT-HAF hay backtest thị trường
thật. `semantic_support=not_assessed`, `prediction=ABSTAIN`,
`research_result=false`, `historical_availability_validated=false`.
