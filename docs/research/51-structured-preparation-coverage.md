# 51 — Kiểm tra độ phủ chuẩn bị ô PDF

Ngày 11/11/2026. Công cụ `structured-coverage` kiểm tra bước truy xuất
và dựng ngữ cảnh ô PDF trên toàn bộ bộ câu hỏi development v0.2 của
FPT, HPG, VCB. Công cụ không sinh câu trả lời, không chọn ô bằng LLM,
không đọc đáp án/đoạn tham chiếu và không ghi phiếu duyệt.

## Chạy local

```powershell
.\run.ps1 structured-coverage --build
.\run.ps1 structured-coverage --replay outputs/structured-coverage/<run-id>
```

Cần corpus/PDF, registry và catalog local đúng checksum. Không cần
Ollama, không tự tải dữ liệu. Profile giới hạn 24 case, hai dạng câu
hỏi và hai mode, tổng 96 dòng kiểm tra. Mốc strict được ghim ở
31/12/2024 23:59:59 giờ Việt Nam, tương ứng 16:59:59 UTC.

## Hai dạng câu hỏi tách biệt

- `original`: nguyên văn trường `question` của bộ case, như khi người
  dùng nhập câu hỏi trên web. Không thay bằng trường truy vấn tìm kiếm
  `query` đã soạn riêng trong pack. 18/24 câu gốc không nêu năm; worker
  hiện yêu cầu một kỳ năm rõ ràng nên ghi `unsupported_question`.
- `explicit_pack_period`: giữ nguyên câu hỏi và thêm dòng “Phạm vi tài
  liệu: báo cáo năm 2024.” từ metadata `retrieval_scope.reporting_period`
  của chính case. Đây là đầu vào thay đổi được khai báo rõ, không phải
  kết quả trên câu gốc. Năm của báo cáo không tự xác nhận năm của mọi
  số liệu hoặc kế hoạch trong nội dung.

Mỗi dạng được kiểm ở `exploratory_current` và `strict_point_in_time`.
Chế độ hiện tại không được gọi là bằng chứng có sẵn trong lịch sử.
Strict dùng gateway trước khi mở trang PDF và không mượn nguồn hiện
tại khi allowlist rỗng. Bước này chỉ truy xuất vai trò fundamental;
không chạy worker đọc tin hoặc các backend technical/peer.

## Nguồn, ngân sách và replay

Giữ nguyên thuật toán truy xuất scoped v0.2, parser bảng v0.9 và bộ
lọc context của worker v0.1. Catalog được ghim từ metadata pack v0.2,
không tự chọn catalog mới nhất khi chạy batch. Chọn tối đa một PDF
400 trang, ba đoạn/ba trang vào parser và tám ô/3.000 ký tự ngữ cảnh
theo cấu hình cũ. Model không được gọi ngay cả khi có ô đầy đủ trường.

Một cache tạm trong tiến trình CLI giữ tối đa ba tài liệu, mỗi tài
liệu tối đa 400 trang. Khóa cache gồm byte PDF, hash và yêu cầu trang;
không tái dùng theo tên tệp. Kết quả trả ra là danh sách mới, cache
được hủy và hàm đọc PDF gốc được khôi phục cả khi lỗi. Không sửa
module truy xuất/parser cũ, raw PDF hoặc catalog để tăng độ phủ.

Archive local giữ câu hỏi đã dùng, mode/cutoff, gateway audit dùng
riêng cho đánh giá, xếp hạng nguồn, đoạn truy xuất, bảng/locator,
context, lý do loại/dừng/lỗi và mã nguồn/cấu hình/hash. Registry phải
giữ nguyên trong cả lượt chạy. Những câu không hỗ trợ và lỗi vẫn có
dòng kết quả, không bị loại khỏi mẫu số hoặc tự chạy lại.

Replay kiểm bộ tệp/hash, case index, registry, catalog và mã/config,
sau đó tính lại gateway, xếp hạng, bảng từ PDF gốc và context trong
thư mục tạm. Thư mục lượt đã lưu được giữ nguyên. Registry hoặc cấu
hình thay đổi sẽ khiến replay dừng; muốn kiểm cohort mới phải tạo
lượt mới. Hash là kiểm toàn vẹn local, không xác thực danh tính người
chấm hay chứng minh nguồn đã tồn tại tại một thời điểm lịch sử.

## Cách đọc số đếm

Lượt development đã chạy đủ 96 dòng, không có lỗi truy xuất/chuẩn bị:

| Đầu vào | Mode | Có ô ứng viên | Không có đoạn nguồn | Có đoạn nhưng thiếu ô | Chưa hỗ trợ câu hỏi |
|---|---|---:|---:|---:|---:|
| Câu gốc (24) | Hiện tại | 4 | 2 | 0 | 18 |
| Câu gốc (24) | Strict | 0 | 6 | 0 | 18 |
| Bổ sung phạm vi năm (24) | Hiện tại | 7 | 8 | 9 | 0 |
| Bổ sung phạm vi năm (24) | Strict | 0 | 24 | 0 | 0 |

Với bản có phạm vi năm ở mode hiện tại, FPT có 3/8 câu dựng được ô,
VCB 4/8, HPG 0/8. Tổng ngữ cảnh của nhóm này có 26 ô; không tính
đây là 26 fact, không cộng với ô ở nhóm câu gốc để công bố độ phủ
duy nhất. Nhóm câu gốc có 15 ô trong bốn câu. Các mẫu hai nhóm có
thể trùng nguồn/ô và không độc lập thống kê.

PDF HPG được policy chọn là bản 40 trang; cả 40 trang không có lớp
chữ đọc được bằng pdfplumber, chưa thực hiện OCR. Vì vậy không có
tiêu đề năm để vượt page gate. Không tự chọn một PDF khác sau khi
thấy kết quả thiếu nguồn. Dữ liệu strict chưa giao nguồn đủ điều
kiện ở cutoff đã ghim; batch không dùng mode hiện tại để lấp chỗ
trống này.

`candidates_prepared` chỉ nói bộ lọc dựng được ô có đủ trường nguồn
để đưa vào selector. Nó không nói ô trả lời đúng câu hỏi, được model
chọn, được người duyệt hoặc có giá trị dự báo. `no_passages` và
`no_structured_candidates` tách thiếu đoạn nguồn khỏi thiếu ô đủ
điều kiện. Lỗi truy xuất/chuẩn bị và câu chưa được hỗ trợ có trạng
thái riêng.

Không tính precision, recall hoặc semantic accuracy; chưa có nhãn
độc lập. `generation_calls=0`, `verified_facts=[]`,
`selection_performed=false`. Batch này là chẩn đoán development trên
ba doanh nghiệp và metadata báo cáo 2024, chưa là test độc lập,
ablation Full PiT-HAF hoặc kết quả dự báo/backtest 2021–2024.

Lượt kiểm tra đạt 1.310 test phần mềm, gồm 24 test coverage mới, lint
đạt và không bỏ test. Test kiểm câu gốc/phạm vi bổ sung, không đưa
đáp án vào truy xuất, ngân sách/cache, allowlist, lỗi không retry,
catalog được ghim và phát hiện sửa ranking/context sau khi tự niêm
phong lại. Replay thật đã tính lại đủ 96 dòng từ gateway và PDF gốc.
Không thay frontend trong mốc này.

Kết quả kiểm tra và checksum được lưu ở
[metadata coverage v0.1](../../data/development/structured-coverage-v0.1/DATA_CARD.md).
Các đoạn/bảng/PDF và log chi tiết chỉ ở `outputs/` local, không commit.
