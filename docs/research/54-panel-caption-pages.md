# 54 — Kiểm tiêu đề theo tọa độ vùng bảng

Ngày 14/11/2026. Nhánh `panel-caption-coverage` xử lý việc một trang
PDF chứa nhiều trang in/bảng cạnh nhau. Cổng v0.10 dùng thứ tự dòng
văn bản chung nên có thể gặp header của bảng bên phải trước khi đọc
xong tiêu đề bên trái. Policy v0.11 dùng word box và header bảng để
kiểm tiêu đề. Parser ô mới v0.11 ràng buộc đơn vị theo header/cột;
các parser và archive cũ giữ nguyên.

```powershell
.\run.ps1 panel-caption-coverage --build
.\run.ps1 panel-caption-coverage --replay outputs/panel-caption-coverage/<run-id>
```

Cần corpus, registry và baseline qualified-table đã ghim. Công cụ
không tải nguồn, gọi LLM/OCR, thay luồng web hoặc ghi nhãn người.

## Cổng trang v0.11

- Lọc issuer/kỳ, version đã chọn và allowlist PiT trước khi đọc PDF.
  Giữ page gate năm v0.8 trước kiểm hình học. Nonnumeric hoặc trang
  không qua header năm không mở geometry.
- Dùng các header đã nhận diện bằng parser v0.10, có cột năm cần tìm
  và binding đơn vị. Ước lượng biên ngang từ cột số/vùng nhãn của các
  bảng lân cận; đây là heuristic cho bố cục đã hỗ trợ, không phải
  bộ nhận dạng mọi bảng hoặc chứng minh chủ thể về ngữ nghĩa.
- Chia cụm chữ theo khoảng cách ngang; tìm tiêu đề báo cáo trên các
  dòng ở phía trên header của từng vùng. Ghép tối đa ba dòng căn x,
  tối đa 45 từ, khoảng cách dọc trong bốn chiều cao chữ. Vì vậy hai
  dòng tiêu đề có thể nối lại dù dòng văn bản từ bảng khác chen giữa.
- Biên trái tính cả cỡ chữ tiêu đề để xử lý nhãn hàng thụt vào. Biên
  mở rộng tối đa 15% chiều rộng trang và vẫn chịu giới hạn từ bảng
  lân cận. Không có số trang, mã doanh nghiệp hoặc giá trị đáp án trong
  thuật toán.
- Tiêu đề phải nêu hợp nhất hoặc riêng lẻ; các vùng có phạm vi trái
  nhau khiến trang bị từ chối. Tiêu đề sau header, năm trong thân
  bài và scope ở vùng xa không tự đủ điều kiện.

Một vùng đủ điều kiện chỉ cho phép **xếp hạng trang**. Cổng không
điền scope cho ô, không dùng tiêu đề bên trái xác nhận ô bên phải,
không kế thừa từ tên file, metadata hoặc trang khác. Từng ô vẫn phải
qua năm locator và bộ kiểm issuer/kỳ/cutoff, review reason, conflict
và ngân sách của preparer. Các ô còn là ứng viên chưa duyệt.

## Đơn vị của cột số

QA ảnh nguồn phát hiện hai bảng có cùng chữ “Triệu VND” nhưng
locator đơn vị cũ trỏ sang bảng bên cạnh. Parser v0.11 giữ kết quả
từ chối của resolver v0.10 và giữ nguyên nhánh VND không thang số.
Với thang triệu/tỷ đã nhận diện, nguồn đơn vị phải ở vùng header
trong bốn chiều cao chữ phía trên và 2,5 phía dưới. Ưu tiên một
nguồn căn với từng cột năm; thiếu, trùng hoặc mâu thuẫn thì từ chối.
Một nguồn dùng chung chỉ được nhận khi ở bên trái các cột và nằm
trên dòng khai báo đơn vị riêng. Không sửa số hoặc quy đổi thang.

Đây là kiểm hình học cho bố cục đã hỗ trợ, chưa phải chứng minh
ngữ nghĩa của bảng. Cell ID/extractor mới ghi rõ phiên bản v0.11;
không ghi đè kết quả parser v0.10. Engine đăng ký parser cố định,
ghim cả checksum policy đơn vị và mã preparer trong archive.

## Giới hạn và truy nguyên

Giữ cùng 96 đầu vào/case/cutoff và một PDF đã ghim mỗi doanh nghiệp.
Tối đa ba tài liệu, mỗi PDF tối đa 400 trang vật lý/128 MiB; một trang
tối đa 12.000 từ. Chỉ mở geometry cho câu số liệu đã qua kiểm năm.
Cache geometry giữ tối đa 32 trang, 120.000 từ và 5.000 ô; raw blob
được kiểm hash cả khi cache hit. Quyết định admission được nhớ
riêng theo hash/trang/năm, tối đa 1.200 mục và 120.000 tham chiếu
word ID tiêu đề. Các chủ đề số dùng cùng quyết định hình học;
hash raw vẫn kiểm lại và kết quả được sao chép khi trả ra. Cache
LRU tránh parse lại một trang đã xét khi cache geometry bị loại.
Đây không phải số đo I/O hoặc cam kết giới hạn RAM toàn tiến trình.

Giữ ba đoạn/2.100 ký tự, ba trang bảng và tám ô/3.000 ký tự context.
Có thêm công việc kiểm geometry; không nhận là ablation với chi phí
tính toán bằng nhau. `geometry_checked` trong trace cho biết bước
kiểm đã dùng, không phải số lượt parse cache miss.

Engine so sánh đăng ký policy bằng đối tượng Python cố định trong
mã. CLI/config không nhận callback hoặc tên module để nạp động.
Archive giữ code/config/hash, baseline seal, gateway, kết quả page
gate với word ID/bbox tiêu đề, ranking, bảng và context của từng
case. Replay tính lại từ PDF gốc và phát hiện sửa kết quả dù người
ghi tự tạo lại seal. Hash không xác thực danh tính hay semantic gold.

Lượt development đầu dừng có chủ đích do biên tiêu đề bỏ sót từ đầu
của FPT. Mã/config, các case đã ghi và lý do dừng được giữ nguyên.
Lượt tiếp theo dùng biên tương đối theo cỡ chữ có giới hạn và chạy
đủ case, nhưng QA ảnh không chấp nhận locator đơn vị khác bảng.
Giữ nguyên lượt đó, bằng chứng test tương ứng và sự kiện cần sửa;
không tính nó là kết quả đã qua QA. Sau khi đổi parser đơn vị, một
lượt dừng để bổ sung cache quyết định và một lượt test lỗi quyền
thư mục tạm Windows cũng được giữ riêng. Lượt kiểm cuối dùng thư
mục tạm riêng trong workspace. Đây là sửa trên development chưa
khóa cuối, không phải retry model hoặc tập test độc lập. Không gộp
các lượt dở vào số mẫu hoàn chỉnh.

Lượt hoàn chỉnh cuối có ứng viên cho 6/24 câu gốc (23 ô context) và
10/24 câu bổ sung năm (37 ô context), trước đó là 9/24 ở dạng bổ sung
năm. VCB-assets có lại sáu ô; ba câu HPG income/revenue/assets còn
được giữ. Không mất trường hợp chuẩn bị được hoặc tuple context cũ
theo hash/trang/nhãn/giá trị/năm/đơn vị/phạm vi. ID ô mới và locator
đơn vị mới vẫn được ghi riêng. Đối chiếu tuple không xác nhận đúng
chỉ tiêu, phạm vi về ngữ nghĩa hoặc câu hỏi đã được trả lời.

Strict có 0 context; cả 48 lượt strict không tạo bảng raw khi gateway
đóng. Đạt 1.418 test, gồm 46 test mới; lint đạt, không bỏ test, hai
cảnh báo dependency TestClient. 316 artifact được bảo vệ giữ nguyên.

Kết quả, hồi quy và nguồn QA được đối chiếu tại
[metadata v0.1](../../data/development/panel-captions-v0.1/DATA_CARD.md).
Ảnh nguồn do trợ lý kiểm chỉ là QA hình học, không ghi phiếu duyệt
thật hoặc tự nâng ô thành fact. Không dùng đáp án/tham chiếu để chọn
trang. PDF ở `data/cache/evidence/`, bảng/đoạn/ảnh/log ở `outputs/`
local; Git chỉ giữ code, cấu hình và metadata nhỏ.
