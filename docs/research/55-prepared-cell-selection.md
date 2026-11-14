# 55 — Chọn ô từ archive chuẩn bị đã kiểm lại

Ngày 14/11/2026. Nhánh CLI `prepared-cell-selection` đưa context từ
`panel-caption-coverage` vào worker chọn ô hiện có. Parser v0.11,
page gate v0.11, preparer, prompt/schema worker và các archive cũ
giữ nguyên. Đây là bước chọn ứng viên bằng Qwen local, chưa phải
xác nhận đáp án, đánh giá ngữ nghĩa hoặc Full PiT-HAF.

```powershell
.\run.ps1 prepared-cell-selection --build
.\run.ps1 prepared-cell-selection --replay outputs/prepared-cell-selections/<run-id>
```

Cần phục hồi corpus/registry, baseline và run chuẩn bị đã ghim trong
`data/development/panel-captions-v0.1/manifest.json`. Profile mới ghim
hash metadata đó và worker profile v0.1; CLI không nhận câu hỏi, mã
cổ phiếu, callback hoặc đường dẫn nguồn để override. Không tải nguồn
hoặc model. API chỉ cho inject adapter với provenance `test_fixture`.

## Đầu vào và ngân sách

Runner kiểm seal/code/config/dependency và replay toàn bộ archive
chuẩn bị từ PDF gốc trước khi sinh model. Nó lấy đúng các câu dạng
`explicit_pack_period`, gồm 24 câu hiện tại và cùng 24 câu strict;
giữ nguyên câu hỏi bổ sung phạm vi năm, cutoff, context và locator.
Replay nguồn chung có xử lý PDF của các lượt khám phá; từng lượt
strict chỉ nhận context đã qua kiểm riêng của nguồn, không nhận
context khám phá. Đây không phải experiment trên câu hỏi nguyên
bản hoặc một tập test độc lập.

Model chỉ nhận tối đa tám ô/3.000 ký tự dữ liệu ô và câu hỏi. Mỗi ô
có C1–C8, nhãn, giá trị nguyên trạng, năm, đơn vị, phạm vi và cờ chưa
duyệt. Schema cho chọn tối đa một ID, từ chối và ghi ngắn thông tin
còn thiếu. Nội dung tự do trong ghi chú không được dùng làm claim.
Số liệu và năm locator của ứng viên được nối lại từ context đã kiểm,
không lấy từ văn bản model tự viết.

Giữ Qwen3:4b local, digest ghim, context 4.096, đầu ra 256 token,
temperature 0, seed 42, think=false, retry=0. Mỗi câu tối đa một lượt
sinh, toàn batch tối đa 24 lượt, dùng chung ngân sách giữa hai mode.
Thứ tự kế thừa source row ID. Câu không có context bỏ qua model;
khi hết budget, câu còn context được ghi `generation_budget_exhausted`.

Timeout/OOM, lỗi kiểm model, digest trước khác cấu hình hoặc digest
sau thay đổi dừng những câu còn lại có context. Chúng được ghi rõ
`skipped_after_runtime_stop`; không tự chạy lại hoặc thay bằng model
khác. Output JSON chưa hợp lệ vẫn tiêu một lượt sinh và được giữ;
chưa có retry sửa JSON. Một ID ngoài context bị chặn, dù ID nằm
trong miền C1–C8 của schema.

## Kết quả và replay

Mỗi case giữ source row, context đầy đủ, quyết định ngân sách/dừng,
attempt, kết quả worker và raw request/response/kiểm digest khi được
gọi. Bảng tổng hợp phân biệt không có ứng viên, không gọi do runtime/
budget, output lỗi, từ chối và chọn ứng viên cần duyệt. Có cột số câu
chuẩn bị được, lượt sinh và số ứng viên được chọn cho từng mode.

Replay không gọi Ollama: kiểm lại nguồn từ PDF gốc, prompt/schema,
request/config, response raw và digest đã lưu; tính lại thứ tự,
ngân sách, trạng thái dừng và kết quả từng câu. File model trong case
không được gọi, file lạ, thay context, prompt hoặc fact đều bị chặn
dù người sửa tự tạo lại seal. Hash không xác thực người tạo artifact
và không thay thế kiểm chứng ngữ nghĩa độc lập.

Lượt phát triển có 10 câu hiện tại với context; cả 10 gọi một lượt
model và chọn một ứng viên, 14 câu thiếu context không gọi model.
24 lượt strict không có context hoặc model activity. Không có
timeout/digest thay đổi trong lượt này. Số liệu và locator của 10
ứng viên được chọn giữ nguyên từ context nguồn.

Cả 10 lựa chọn đều là C1 từ context đã được xếp hạng. Chưa thử
hoán vị thứ tự để đánh giá phụ thuộc vị trí. Quan sát của trợ lý
ghi nhận FPT-cash, HPG-assets, VCB-assets và VCB-cash cần xem xét
thêm: ô được chọn có thể chỉ hỗ trợ một phần câu hỏi, thuộc biến
động dòng tiền thay vì số dư, hoặc có nhãn chưa đầy đủ. Những cờ
này không phải chấm đúng/sai hoặc nhãn người xác nhận độc lập.

Ứng viên được chọn có `candidate_selected_needs_review`,
`literal_quote=false`, `citation_type=multi_field_pdf_word_boxes`.
`verified_facts=[]`, `prediction=ABSTAIN`, `independent_gold=false`,
`semantic_accuracy=null`. Không ghi review DB thật hoặc giả lập nhãn
người. Không suy độ chính xác từ tỷ lệ JSON hợp lệ hay chọn được ID.

Luồng web chưa dùng runner này. Bảng, nguồn, context, generation,
log và run/replay ở `outputs/` local; Git chỉ giữ code/config/tài
liệu và metadata nhỏ. Chủ dự án tự đồng bộ artifact lên Drive.

Đạt 1.437 test phần mềm, gồm 19 test mới; lint đạt, không bỏ test.
Hai cảnh báo deprecation thuộc dependency TestClient. Kiểm thử bao
phủ raw-source replay, output lỗi/ID lạ, timeout/digest đổi, ngân
sách dùng chung, giả fact/context/request và model activity ẩn ở
case strict. Các kiểm thử phần mềm không thay thế nhãn gold hoặc
thử nghiệm ngữ nghĩa độc lập.

Kết quả lượt phát triển được ghi tại
[data card](../../data/development/prepared-selection-v0.1/DATA_CARD.md).
