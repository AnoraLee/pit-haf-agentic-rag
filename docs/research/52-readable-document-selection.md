# 52 — Chọn PDF có lớp chữ đọc được

Ngày 11/11/2026. Nhánh thử nghiệm `readable-coverage` bổ sung kiểm tra
lớp chữ trước khi chọn một PDF cho vai trò fundamental. Động lực là
batch v0.1 chọn PDF HPG 40 trang nhưng không đọc được chữ. Thay đổi
được khai báo thành policy riêng, không sửa profile/runner hoặc kết
quả v0.1 và chưa chuyển luồng web sang nhánh này.

## Chạy và đối chiếu

```powershell
.\run.ps1 readable-coverage --build
.\run.ps1 readable-coverage --replay outputs/readable-coverage/<run-id>
```

Cần corpus và baseline `structured-coverage` đã lưu đúng checksum.
Không cần Ollama, không tự tải dữ liệu, không chạy OCR hoặc chọn ô
bằng model. Config ghim manifest metadata baseline và policy mới.
96 dòng giữ đúng case ID, nguyên văn đầu vào hai dạng, ticker,
mode/cutoff, registry, catalog và parser/context của baseline.

## Policy đọc được v0.3

1. Lọc issuer, kỳ báo cáo, phạm vi nếu có và allowlist PiT trước khi
   đọc raw PDF. Allowlist rỗng dừng trước catalog/trang nguồn.
2. Giữ thứ tự metadata v0.2: gợi ý tiếng Việt trong tiêu đề, loại
   báo cáo rồi version ID. Chỉ xem tối đa ba tài liệu đúng scope,
   mỗi tài liệu tối đa 400 trang.
3. Lấy tối đa năm trang trải đều, gồm đầu và cuối tài liệu. Trang
   có ít nhất 80 ký tự chữ/số được tính đọc được. Yêu cầu ít nhất
   hai trang đạt, hoặc tất cả số trang mẫu nếu tài liệu chỉ có một
   trang. Đây là kiểm tra lớp chữ, chưa xác nhận ngôn ngữ, chỉ tiêu,
   báo cáo hợp nhất hay chất lượng trích bảng.
4. Chọn tài liệu đầu tiên đạt. Ngoài scope doanh nghiệp/kỳ, không dùng
   nội dung câu hỏi, đáp án, tham chiếu,
   số ô hoặc việc model trả lời được để thử tiếp tài liệu khác.
   Hash/page count sai hoặc lỗi parser không được dùng làm lý do
   tự chuyển sang nguồn khác. Không có tài liệu đạt thì từ chối.
5. Truy xuất trên một PDF đã chọn với budget cũ: tối đa ba đoạn,
   2.100 ký tự, ba trang bảng, tám ô và 3.000 ký tự context. Header
   năm, entity gate và yêu cầu đủ năm locator vẫn giữ nguyên.

Preflight tối đa 15 trang mẫu, cộng tối đa 400 trang đọc văn bản của
PDF được chọn. Đây là ngân sách bổ sung được công khai; so sánh
development này chưa là ablation cuối với ngân sách bằng nhau.
`probe_page_reads` trong trace đếm số trang mẫu được xem xét cho
mỗi quyết định, kể cả kết quả lấy từ cache, không phải đo số lần I/O
hoặc chi phí thực tế của batch. Cache chỉ giữ tối đa chín kết quả
đếm, vẫn kiểm raw blob khi dùng lại, trả bản sao và không giữ đoạn
trích/đáp án. Cache văn bản tạm của batch giữ tối đa ba tài liệu.

## Kết quả trên cùng cohort phát triển

FPT và VCB giữ nguyên PDF được chọn. Với HPG, hai PDF BCTC 40/67
trang không đạt đọc lớp chữ; PDF thường niên 156 trang đạt trên mẫu.
Các lựa chọn được tính lại theo policy chung cho mọi mã, không ghim
version HPG hoặc trang có đáp án trong thuật toán.

| Đầu vào / mode | Có ô đủ trường | Có đoạn nhưng thiếu ô | Không có đoạn | Chưa hỗ trợ |
|---|---:|---:|---:|---:|
| Câu gốc / hiện tại (24) | 4 | 2 | 0 | 18 |
| Thêm năm / hiện tại (24) | 7 | 17 | 0 | 0 |
| Câu gốc / strict (24) | 0 | 0 | 6 | 18 |
| Thêm năm / strict (24) | 0 | 0 | 24 | 0 |

Nhóm thêm năm ở mode hiện tại có đoạn nguồn cho 24/24 câu, trước
đó 16/24. HPG có đoạn cho 8/8 câu; chưa câu nào có ô đủ điều kiện.
Cộng hai dạng đầu vào có 10 dòng từ `no_passages` sang
`no_structured_candidates`; các dạng có thể trùng câu/nguồn, không
là mười câu độc lập. Không mất trường hợp có ô trước đó. Số ô context
giữ ở 15 với câu gốc và 26 với dạng thêm năm; không tăng fact.

Chẩn đoán HPG cho thấy bảng tổng quan trang 12 có 78 ô thô ở nhiều
cột năm. Parser chưa tìm được locator phạm vi báo cáo trên trang này;
toàn bộ 78 ô thiếu `statement_scope`. Không lấy “hợp nhất” từ tên
tài liệu, không suy phạm vi từ toàn tập đoàn hoặc tự điền trường
thiếu. Các câu hoạt động/rủi ro/kế hoạch còn vượt loại chỉ tiêu bảng
đang hỗ trợ. Có đoạn đọc được không chứng minh đoạn trả lời câu hỏi.

Strict vẫn không có nguồn đủ điều kiện tại cutoff 31/12/2024
23:59:59 giờ Việt Nam. `generation_calls=0`, `verified_facts=[]`,
`selection_performed=false`, `independent_gold=false`; không công
bố semantic accuracy, dự báo hoặc backtest từ batch này.

## Kiểm toàn vẹn

Replay kiểm case/baseline, registry, config, code, raw PDF và tiêu
chí lấy mẫu, rồi tính lại lựa chọn/xếp hạng/trích bảng/context. Tệp
của baseline và các workflow cũ được giữ nguyên. Không tự khởi động
lại lượt lỗi. Metadata chỉ lưu ID, số đếm, lý do và checksum. PDF gốc
ở `data/cache/evidence/`; bảng/locator, đoạn, log và test proof ở
`outputs/` local.

Lượt kiểm tra đạt 1.341 test, gồm 31 test mới; lint đạt và không bỏ
test. Các kiểm tra mới bao gồm cô lập issuer/kỳ/allowlist trước đọc,
ngân sách mẫu/cache, hash/số trang, không thử PDF khác khi context
rỗng, giữ baseline và phát hiện sửa probe/ranking/context sau khi tự
niêm phong lại. Replay thật tính lại đủ 96 đầu vào từ PDF gốc.

Xem [metadata kết quả](../../data/development/readable-coverage-v0.1/DATA_CARD.md)
và [baseline 24 câu](51-structured-preparation-coverage.md).
