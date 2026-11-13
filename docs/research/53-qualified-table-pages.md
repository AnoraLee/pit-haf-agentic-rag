# 53 — Trang bảng có bằng chứng phạm vi cùng trang

Ngày 13/11/2026. Nhánh CLI `qualified-table-coverage` chọn trang có
tiêu đề báo cáo và phạm vi trước khi xếp hạng cho câu hỏi số liệu,
đồng thời dùng parser v0.10. Đây là thử nghiệm chuẩn bị bằng chứng,
chưa nối vào model hoặc thay luồng web. Giữ nguyên nhánh readable
và toàn bộ parser/workflow trước đó để replay.

```powershell
.\run.ps1 qualified-table-coverage --build
.\run.ps1 qualified-table-coverage --replay outputs/qualified-table-coverage/<run-id>
```

## Phạm vi thay đổi

Nguồn là PDF đã được chọn và ghim trong baseline readable, không tự
thử tài liệu khác. Giữ 96 đầu vào, case ID, hai dạng câu hỏi, hai
mode/cutoff, registry, catalog, ba đoạn/2.100 ký tự, tối đa ba trang
bảng và tám ô/3.000 ký tự context. Không dùng đáp án, tham chiếu,
case ID hoặc trang được ghim thủ công làm tiêu chí xếp hạng.

Với income/revenue/assets/cash, page gate giữ yêu cầu header năm cũ
và thêm tiêu đề báo cáo bắt đầu trước header cột. Xem tối đa 12 dòng
đầu, cửa sổ tối đa ba dòng/45 từ; tiêu đề phải nêu hợp nhất hoặc riêng
lẻ, không đồng thời cả hai. Tiêu đề tóm tắt, nội dung văn xuôi, scope
sau bảng hoặc chỉ nhắc năm trong thân bài không đủ. Câu không thuộc
nhóm số liệu dùng page gate cũ; không tự mở rộng loại chỉ tiêu của
cell context.

Page gate chỉ lọc trước ranking. Các ô vẫn phải có đủ locator nhãn,
giá trị, năm, đơn vị và phạm vi từ chữ trên chính trang PDF. Không kế
thừa phạm vi từ tên file, metadata hay trang khác. Không đổi số,
đơn vị hoặc tự gán một cột đầu năm thành cột năm trước.

## Parser v0.10

Khi nhận diện nhóm header năm, yêu cầu các từ còn lại là nhãn cột
được hỗ trợ. Điều này ngăn năm ở sidebar ghép với ngày văn bản pháp
lý thành một bảng giả, rồi làm mất vùng nhãn của bảng chính. Toàn
bộ chữ gốc, word ID và bbox giữ nguyên; chỉ thay bước chọn header.

Trong dải đơn vị ngay dưới header, chỉ bỏ qua các từ nhãn cột “mã”,
“số”, “thuyết”, “minh” nằm rõ bên trái dải cột số khi gọi bộ phân
giải VND. Các từ đó vẫn có trong nguồn. Không bỏ đơn vị USD, từ chỉ
thang triệu/tỷ, văn xuôi không biết hoặc từ nằm trong dải cột số.
Bộ phân giải đơn vị v0.9 và các kiểm tra số/cột còn lại giữ nguyên.

Parser mới có extractor/cell ID riêng. Preparer mới tính lại bảng
từ word geometry trước khi dùng, giữ lọc nhãn, conflict/review reason,
entity gate, cutoff và ngân sách. Không gắn nhãn v0.9 cho bảng mới
hoặc chỉnh lại artifact cũ. Quote ghép từ năm trường không phải một
trích dẫn liền mạch; các ô còn là ứng viên chưa duyệt.

## Kết quả development

| Đầu vào / mode | Có ô ứng viên | Có đoạn nhưng thiếu ô | Không có đoạn | Chưa hỗ trợ |
|---|---:|---:|---:|---:|
| Câu gốc / hiện tại (24) | 6 | 0 | 0 | 18 |
| Thêm năm / hiện tại (24) | 9 | 15 | 0 | 0 |
| Câu gốc / strict (24) | 0 | 0 | 6 | 18 |
| Thêm năm / strict (24) | 0 | 0 | 24 | 0 |

So với readable, câu gốc tăng từ 4 lên 6 câu có ô; dạng thêm năm tăng
từ 7 lên 9. HPG thêm ba câu trong dạng thêm năm: income, revenue và
assets; cash vẫn chưa có ô đủ điều kiện. VCB-assets hồi quy từ bốn
ô context xuống không có ô. Giữ và công bố cả hồi quy này; chưa đổi
mặc định web hoặc coi nhánh mới tốt hơn về ngữ nghĩa.

Xét hai dạng đầu vào, năm dòng chuyển từ thiếu ô sang có ô và
một dòng mất ô; các dạng có thể trùng câu/nguồn nên không phải năm
mẫu độc lập. Tổng context là 23 ô với câu gốc và 31 ô với dạng thêm
năm, trước đó 15 và 26. Không cộng hai nhóm thành số fact duy nhất.

Kiểm hình ảnh nguồn của trợ lý trên một ứng viên HPG xác nhận các
vùng tô nằm ở nhãn/số/header năm/VND/tiêu đề phạm vi trên cùng trang.
Đây là QA hình học của trợ lý, không là annotation người dùng hoặc
xác nhận ngữ nghĩa độc lập. Không ghi review DB thật.

Strict chưa có nguồn đủ điều kiện tại cutoff 31/12/2024 23:59:59 giờ
Việt Nam. `generation_calls=0`, `verified_facts=[]`,
`selection_performed=false`, `independent_gold=false`. Chưa đo
semantic accuracy, chất lượng dự báo hoặc final ablation. So sánh
chỉ giữ giới hạn nguồn/đoạn/context; không nhận là đo ngân sách tính
toán bằng nhau giữa các thuật toán.

## Truy nguyên

Archive giữ config/code/hash, baseline seal, gateway, page gate,
ranking, đoạn, word-box table, context và lý do loại/lỗi của cả 96
dòng. Replay tính lại từ raw PDF và so khớp mọi tệp của từng case.
Lỗi và case chưa hỗ trợ không bị bỏ khỏi mẫu số, không tự retry.

Đạt 1.372 kiểm thử phần mềm, gồm 31 test mới; lint đạt, không bỏ test.
Test kiểm caption cùng trang, năm giả ở sidebar/ngày pháp lý, nhãn
cột đơn vị, USD/thang đơn vị chưa rõ, ngày đầu/cuối cùng năm, issuer,
cutoff, duplicate, locator/review flag và sửa archive sau khi tự niêm
phong lại. Hai cảnh báo dependency TestClient. Các số đếm kiểm thử
không thay đánh giá ngữ nghĩa. 306 artifact được bảo vệ giữ nguyên.

PDF gốc ở `data/cache/evidence/`; bảng/locator, ảnh QA, đoạn, log và
test proof ở `outputs/` local. Git chỉ có code, cấu hình, mô tả chức
năng và metadata nhỏ. Xem
[metadata kết quả](../../data/development/qualified-tables-v0.1/DATA_CARD.md)
và [baseline readable](52-readable-document-selection.md).
