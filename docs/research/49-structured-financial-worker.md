# 49 — Worker chọn ô PDF có cấu trúc

Cập nhật ngày 11/11/2026; pilot và kiểm thử chạy ngày 10/11/2026. Protocol `structured_financial_worker_v0.1` tạo một
nhánh fundamental riêng từ context của workflow qualified đã niêm
phong. Dùng lại parser ô PDF v0.9 và context policy v0.6 đã có; không
nhận đây là parser mới hoặc Full PiT-HAF.

## Hành vi

Đầu vào là một thư mục `outputs/qualified-agent-workflows/<run-id>`.
Runner replay và kiểm seal/code/config/source của workflow đó trước
khi làm việc; ticker, câu hỏi, mode và cutoff được kế thừa, không nhận
override. Chỉ các packet fundamental đã qua gateway/scope được dùng.
Trang được khử lặp và giới hạn tối đa ba trang; strict không có packet
dừng trước đọc bảng hoặc gọi model.

Mỗi trang được trích lại từ raw PDF đã kiểm hash. Parser v0.9 giữ liên
kết hình học giữa nhãn, giá trị, cột năm, đơn vị và phạm vi. Worker
kiểm identity, word ID, bbox, text từng trường, năm theo locator và
các cờ chưa duyệt. Chặn trường thiếu, wrapped label còn cần review,
bất đồng cùng nhãn/kỳ, nguồn sai issuer/kỳ và nhãn công ty dễ nhầm.
Context policy vẫn là heuristic tài chính đã đóng phiên bản.

Model chỉ thấy JSON rút gọn tối đa tám ô/3.000 ký tự dữ liệu ô, cùng
câu hỏi và chỉ dẫn. Mỗi ô có mã C1–C8, nhãn, chuỗi số nguyên trạng,
năm, đơn vị và phạm vi; bbox, trang đầy đủ, audit và output model cũ
không vào prompt. Schema chỉ cho chọn tối đa một mã ô, báo thiếu bằng
chứng và ghi ngắn thông tin còn thiếu. Model không có trường để tự
viết số, quote hoặc câu trả lời.

Một lượt sinh tối đa, context 4.096, đầu ra 256 token, temperature 0,
seed 42, think=false, retry=0, digest Qwen3:4b ghim như trước. Mã ô
không tồn tại, output sai schema, model từ chối hoặc digest thay đổi
bị chặn; timeout không tạo lượt sửa ẩn. Raw request/response và lỗi
được giữ để replay.

Ứng viên được chọn giữ chuỗi số gốc cùng năm trường citation riêng:
nhãn, giá trị, năm, đơn vị, phạm vi. Locator dùng word ID và bbox theo
điểm PDF, gốc trên trái. Nội dung hiển thị là bản ghép các trường,
`literal_quote=false`, `citation_type=multi_field_pdf_word_boxes`;
không đưa nó vào bộ kiểm quote liền mạch để nhận là trích dẫn nguyên văn.

## Chốt xác nhận và ngân sách

Profile luôn để `verified_facts=[]`, `human_reviewed_facts=0`,
`semantic_support=not_assessed`, `prediction=ABSTAIN`. Khi chọn được
ô, trạng thái là `candidate_selected_needs_review` với lý do
`independent_source_review_missing`. Profile chưa đọc phiếu duyệt;
không tạo hoặc tự điền database review. Kiểm hình học, model chọn mã
và QA ảnh do trợ lý không thay thế đối chiếu độc lập.

Đây là worker CLI riêng dùng workflow đã lưu; dispatcher và frontend
vẫn dùng luồng hiện có. Một lượt sinh của worker được tính riêng,
không gộp vào ngân sách hai lượt của workflow nguồn. Nếu dựng lại
cả workflow nguồn rồi chạy worker, tổng ngân sách tối đa là ba lượt.
Replay workflow nguồn và worker không sinh thêm model.

## Pilot phát triển

Hai run dùng lại câu hỏi/ngữ cảnh FPT đã xem trong development. Strict
không có packet, zero trang bảng/ô/lượt sinh. Khám phá trích 36 ô
trên một trang, lọc thành bốn ứng viên năm 2024; model sinh một JSON
hợp lệ và chọn C2, digest ổn định. Runner giữ một ứng viên với đủ năm
locator; fact xác nhận vẫn zero.

Hai run mới replay khớp và workflow nguồn cũng được replay khi build/
replay. Không có generation sửa lại, nguồn/giá tải mới hoặc nhãn người
dùng mới. 263 hash bảo vệ giữ nguyên. Hai ảnh QA từ raw PDF được trợ
lý xem để kiểm hộp nguồn; không ghi chúng thành human gold. Đây không
phải semantic accuracy, thành công trả lời độc lập hoặc ablation cuối.

## Chạy và replay

```powershell
.\run.ps1 structured-worker --build --source-workflow outputs/qualified-agent-workflows/20261110T091558Z-6042da40
.\run.ps1 structured-worker --build --source-workflow outputs/qualified-agent-workflows/20261110T091544Z-823d7e59
.\run.ps1 structured-worker --replay outputs/structured-workers/<run-id>
```

Config là `configs/structured_worker_v0_1.json`. Replay kiểm cây file,
dependency workflow nguồn, raw PDF trích lại, bundle/context, prompt,
schema/request/raw model, code/config và kết quả cuối. Sửa context,
locator, response hoặc giả tạo fact không qua được chỉ bằng reseal
bên ngoài. Hash chỉ hỗ trợ kiểm toàn vẹn, không thay chữ ký xác thực.

Git giữ code/config/tài liệu chức năng và metadata nhỏ. Corpus/raw
PDF, context, bảng, generation, ảnh QA và run/log ở local ngoài Git;
chủ dự án tự đồng bộ Drive. Các artifact, parser, workflow và cấu
hình v0.1/v0.2 trước đó được giữ nguyên.

Toàn repository đạt 1.268 kiểm thử, gồm 35 test mới; lint đạt, không
bỏ test. Test bao phủ locator/năm/provenance, trường thiếu, mâu thuẫn,
ngân sách ô, schema chọn mã, timeout/output lỗi và tamper context,
PDF/model/fact dù reseal. Hai cảnh báo deprecation thuộc dependency
TestClient. Frontend không đổi nên không chạy lại build/QA giao diện.
Xem [data card](../../data/development/structured-worker-v0.1/DATA_CARD.md),
[manifest](../../data/development/structured-worker-v0.1/manifest.json) và
[validation](../../data/development/structured-worker-v0.1/validation.json).
