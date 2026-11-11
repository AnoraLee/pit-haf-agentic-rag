# 50 — Phân tích theo ô PDF trên giao diện

Ngày 11/11/2026. Mục **Phân tích theo ô PDF** nối workflow qualified và
worker chọn ô đã có vào FastAPI/React. Đây là điều phối tuần tự có giới
hạn và màn hình đối chiếu nguồn, chưa là Full PiT-HAF hoặc đánh giá
ngữ nghĩa độc lập.

## Sử dụng

Mở **Phân tích tài liệu**, chọn FPT/HPG/VCB và nhập câu hỏi có một năm
báo cáo, ví dụ “Doanh thu năm 2024 của FPT và thông tin liên quan”.
Chọn phạm vi thời gian ở phần câu hỏi rồi bấm **Phân tích ô PDF**.
Tác vụ dùng workflow qualified để lấy bằng chứng, sau đó worker chọn
một mã ô đã trích xuất. Toàn luồng tối đa ba lượt sinh, không retry.
Strict thiếu nguồn đủ điều kiện dừng trước model.

Phần **Kết quả đã lưu** cho mở cả các lượt worker CLI trước đây và
các lượt chạy mới từ web. Mở lịch sử không gọi mô hình. Câu hỏi, mode
và mốc quyết định của lượt đã lưu hiển thị riêng, không nhận là kết
quả cho nội dung đang gõ. Lịch sử có trạng thái tải và lỗi nguồn;
request cũ không ghi đè kết quả khi người dùng đổi phạm vi.

Màn hình hiển thị số ô đưa vào model, số ô được chọn và fact xác nhận
độc lập. Có thể chọn một ô, bấm **Chỉ tiêu**, **Số gốc**, **Năm**,
**Đơn vị**, **Phạm vi** hoặc **Cả 5 vị trí** để xem hộp nguồn trên
PDF. Có phóng to và liên kết mở PDF local. Số được giữ nguyên từ ô
bảng; các trường ghép lại không phải một quote liền mạch.

Fact xác nhận vẫn bằng 0. Phần này chưa đọc hoặc ghi phiếu duyệt độc
lập, không tự chuyển ứng viên thành fact, dự báo hoặc lệnh giao dịch.
Kiểm hình học/ảnh nguồn và lựa chọn của model không thay thế xác
nhận ngữ nghĩa, đơn vị hay phạm vi doanh nghiệp.

## API và điều phối

- `POST /api/research/structured-analysis`: câu hỏi, ticker, mode và
  decision_at; không nhận đường dẫn source hoặc config do client gửi.
- `GET /api/research/structured-analysis`: lịch sử đã kiểm bytes,
  lọc ticker, gộp lượt web với worker CLI và tránh hiện hai bản của
  cùng một worker khi đã có pipeline cha.
- `GET /api/research/structured-analysis/{id}?kind=worker|pipeline`:
  replay nguồn/worker trước khi trả ô và locator.
- `GET /api/research/structured-analysis/{worker_id}/pages/{index}/image`:
  kiểm lại nguồn và kích thước trước khi render trang PDF.

Năm phải rõ ràng và là kỳ năm; ticker phải có profile. Validation và
same-origin gate có trước generation. API dùng chung khóa model với
các chức năng phân tích cũ, trả 409 nếu đang bận và nhả khóa cả khi lỗi.
Nếu bước nguồn có timeout, trạng thái chưa xác minh hoặc digest không
đúng, không gọi tiếp worker. JSON chưa hợp lệ nhưng model đã kết thúc
và digest ổn định được phân biệt với runtime chưa rõ.

Mỗi pipeline giữ request, hai config, mã điều phối, source/worker ID,
seal phụ thuộc, số lượt sinh, trạng thái và lỗi. Lỗi/dừng cũng được
lưu ngoài Git, không tự khởi động lại. Các workflow/worker, schema
và artifact cũ giữ nguyên; API/view mới là lớp nối bên ngoài.

## Kiểm tra phát triển

Backend đạt 1.286 kiểm thử, gồm 18 test mới; lint đạt, không bỏ test.
Test kiểm route, schema, cutoff bắt buộc, ticker/năm không hỗ trợ,
same-origin, shared model lock, dừng trước worker khi nguồn chưa rõ,
giữ lỗi, history, câu hỏi bị sửa, ảnh PDF và chốt fact chưa duyệt.
Frontend build và Prettier check đạt. Build có hai thông báo về
directive `use client` từ dependency lucide-react; test có hai cảnh
báo deprecation TestClient.

Kiểm tra trình duyệt gồm mở worker cũ không generation, bấm đủ năm
vùng và cả năm vùng, màn hình 390 px không tràn ngang, strict không
gọi model, chạy mới từ web và mở lại qua lịch sử. Hai lượt strict
đã lưu dùng mốc hiển thị mặc định 01/04/2025 lúc 16:00 giờ Việt Nam;
không nhận đây là lượt UI tại cutoff 31/12/2024. Lượt khám phá có hai
generation của nguồn và một của worker, bốn ô vào model, một ứng
viên được chọn, fact xác nhận vẫn 0. Không có semantic accuracy hoặc
ablation cuối; đây là câu hỏi development FPT đã được quan sát.

Raw corpus/PDF, request/response, bảng, ảnh UI và journal/log nằm
local ngoài Git. Chỉ code, cấu hình checkout, tài liệu chức năng và
metadata nhỏ được commit; chủ dự án tự đồng bộ Drive.
