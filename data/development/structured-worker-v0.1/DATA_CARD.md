# Structured PDF-cell worker development v0.1

Cập nhật ngày 11/11/2026; pilot và kiểm thử chạy ngày 10/11/2026. Protocol `structured_financial_worker_v0.1`, dùng lại
parser PDF v0.9 và context policy v0.6. Nhánh CLI này lấy context từ
workflow qualified đã niêm phong; chưa nối vào dispatcher/frontend.

- Chỉ dùng packet fundamental kế thừa issuer/kỳ/mode/cutoff; tối đa
  ba trang, tám ô và 3.000 ký tự JSON dữ liệu ô. Kiểm identity, năm,
  word ID, text/bbox từng trường; loại ô thiếu hoặc mâu thuẫn.
- Qwen3:4b chỉ chọn một mã ô C1–C8, không có trường để viết số hoặc
  quote. Ngân sách riêng một generation, tối đa 256 token, retry=0.
  Nếu dựng mới cả workflow nguồn thì tổng ngân sách tối đa ba lượt;
  không nhận worker này nằm trong hai lượt của workflow nguồn.
- Pilot kế thừa đúng hai workflow FPT đã xem ở development. Strict
  không đọc bảng/gọi model. Khám phá trích 36 ô trên một trang, lọc
  thành bốn ứng viên, sinh một JSON hợp lệ/digest ổn định và chọn C2.
- Kết quả giữ một ứng viên với năm locator riêng: nhãn, giá trị, năm,
  đơn vị và phạm vi. `literal_quote=false`, citation là hộp từ trên
  PDF; chuỗi số lấy từ parser, không từ lời model hoặc chuyển đơn vị.
- `verified_facts=[]`, `human_reviewed_facts=0`, prediction=ABSTAIN.
  Chưa đọc phiếu review, luôn chặn fact chưa xác nhận độc lập. Không
  coi lựa chọn mã ô hoặc ảnh QA của trợ lý là gold/semantic accuracy.
- Hai worker run và workflow nguồn replay khớp; 263 hash bảo vệ giữ
  nguyên. Một lượt sinh mới, không tải nguồn/giá, tạo nhãn người dùng
  hoặc database review thật. Hai ảnh QA được trợ lý xem, ngoài Git.

Study: `outputs/structured-worker-development/20261110T095008Z-48532feb/`.
Strict: `outputs/structured-workers/20261110T095009Z-3eae1bcf/`.
Khám phá: `outputs/structured-workers/20261110T095021Z-6275b3ec/`.
Ảnh ô đã chọn: `outputs/structured-worker-previews/20261110T095021Z-6275b3ec/`.

Git chỉ giữ code/config/tài liệu chức năng và metadata nhỏ. Corpus,
raw PDF, context, bảng, generation, ảnh và run/log ở local ngoài Git;
chủ dự án tự đồng bộ Drive. Metadata không thay dependency để replay.

[Hành vi/cách chạy](../../../docs/research/49-structured-financial-worker.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

`semantic_support=not_assessed`, `independent_gold=false`,
`historical_availability_validated=false`, `research_result=false`.
Liên kết hình học là ứng viên chưa kiểm độc lập. Chỉ có một câu hỏi
development đã được quan sát; chưa có held-out accuracy, ablation
cuối, Full PiT-HAF hoặc kết quả thực thi thị trường thật.
