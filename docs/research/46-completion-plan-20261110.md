# Kế hoạch hoàn thiện và ước lượng còn lại — 10/11/2026

Ước lượng từ mã nguồn và artifact hiện có, thay cho suy tiến độ bằng
số tài liệu, milestone hoặc test. Mục tiêu vẫn là toàn bộ đề tài:
PiT-HAF phân cấp, dữ liệu/thực nghiệm có kiểm chứng, đủ baseline và
ablation, giao diện, khả năng tái lập và quyển khóa luận.

**Toàn bộ dự án: khoảng 8–12 tuần nếu làm đều 30–40 giờ/tuần**, với
điều kiện có nguồn lịch sử cần thiết, người xác nhận nhãn độc lập và
ngân sách chạy thực nghiệm. Đây là ước lượng công sức/lịch có điều
kiện, không cam kết ngày nghiệm thu hoặc bảo vệ thành công.

**Demo tích hợp ba doanh nghiệp: khoảng 2–3 tuần** trong cùng mức giờ
làm. Demo tập trung luồng hỏi–bằng chứng–báo cáo/từ chối–trace trên UI,
cùng kết quả định lượng được gắn đúng nhãn giả lập/chẩn đoán. Mốc demo
không yêu cầu coi dữ liệu hiện tại là PiT strict hoặc nghiên cứu đã xong.

Nếu tính liên tục từ 10/11/2026, hai khoảng tương ứng khoảng
24/11–01/12/2026 cho demo và 05/01–02/02/2027 cho toàn bộ phạm vi.
Cần cập nhật khi có deadline thực tế, giờ làm hoặc kết quả đo mới.

## Hiện trạng làm cơ sở ước lượng

- Đã có corpus, snapshot/hash/gateway, truy xuất, một agent đọc tài liệu,
  trích dẫn/OCR, FastAPI + React/Vite và 24 case phát triển. Đối chiếu
  trợ lý chưa thay nhãn được xác nhận độc lập; chưa có cohort PiT strict.
- Đã có engine giả lập, thanh toán theo thời điểm, ledger quyền, Q0/Q1
  giả lập, comparator Q2 close-only. Panel giá thật có 2.994 bar và ba
  dòng cách ly; chưa chạy thành danh mục thực thi thị trường.
- [Mốc 45](45-execution-cost-components.md) thêm bộ tính thành phần phí/
  thuế có nguồn. Chưa có đủ biểu phí/lịch/giờ broker/quyền để nâng cổng
  thực thi, chưa có Q3/Q4 hoặc đủ năm baseline trên dữ liệu thật.
- Chưa hoàn thiện graph, peer agents, planner/synthesizer, verifier/risk/
  memory theo kiến trúc Full PiT-HAF. Chưa có final ablation hoặc bản
  Chương 1–5 hoàn chỉnh để coi quyển khóa luận đã xong.

## Khối lượng còn lại ước lượng

| Phần việc | Giờ công còn lại | Điều kiện nghiệm thu |
|---|---:|---|
| Dữ liệu thời gian/quyền/lịch/chi phí và adapter thực thi thật | 25–45 | Input có phạm vi/lineage, điều kiện thiếu được xử lý hoặc loại đúng protocol; ledger/replay kiểm chứng |
| Đủ Q0–Q4 và định lượng | 20–35 | Cùng dữ liệu/lịch/chi phí, trễ thực thi, không trộn comparator với portfolio |
| Luồng LLM/trích xuất và nhãn tham chiếu | 20–35 | Đo local, schema/verifier/từ chối, nhãn và nguồn xác nhận độc lập |
| Full PiT-HAF: hierarchy, graph/peer, risk/verifier/memory | 45–70 | Chạy end-to-end với trace/budget/lineage và cách ly memory theo thời gian |
| Freeze, mở rộng dữ liệu, thực nghiệm/ablation và phân tích lỗi | 30–55 | Coverage/split khóa, giữ cả failure, so sánh cùng ngân sách, metric và độ bất định |
| Chương 1–5, bảng/hình, demo/slides | 35–55 | Claim dẫn artifact, kết quả đúng phạm vi và limits, quyển hoàn chỉnh |
| Tích hợp, cold replay và sửa lỗi cuối | 15–25 | Máy/checkout mới chạy được, tài liệu đúng, bản bàn giao có dependency |
| **Tổng** | **190–320** | Chưa gồm thời gian chờ nguồn/nhãn và giờ inference |

Giờ công có thể chồng nhau giữa viết luận văn, dữ liệu và phần mềm.
Khoảng 8–12 tuần đã dành dư địa cho tích hợp và phụ thuộc; không cộng
đơn giản giờ inference vào giờ người làm hoặc dùng số test để quy đổi
phần trăm hoàn thành. Nếu chỉ có 15–20 giờ/tuần, khoảng lịch sẽ dài hơn.

## Thứ tự thực hiện

1. Hoàn thiện các điều kiện thực thi, luồng facts/case và demo ba mã;
   viết bản thảo Chương 1–2 từ đặc tả hiện có ngay trong giai đoạn này.
2. Triển khai hierarchy/graph/peer/verifier/risk/memory và Q3/Q4, đồng
   thời xây nhãn độc lập và kiểm feasibility mở rộng VN30 2021–2024.
3. Khóa cấu hình/split/cohort sau khi dữ liệu đạt; chạy đủ arm/baseline/
   ablation, đo compute và phân tích cả lỗi/từ chối.
4. Hoàn thiện Chương 3–5, cold replay, demo/slides và kiểm tra từng claim.

Mỗi mốc bàn giao cần code/artifact, phép kiểm và giới hạn rõ; các file
raw do chủ dự án đồng bộ Drive, Git giữ code/config/metadata. Tiếp tục
push sau mỗi mốc đã kiểm thử theo yêu cầu của chủ dự án.

## Điều có thể kéo dài lịch

- Metadata known-at/phiên bản lịch sử và thành phần VN30 theo thời gian
  chưa đủ: cần nguồn gốc/coverage trước khi khóa thực nghiệm; không
  tự nâng dữ liệu hồi cứu thành strict hoặc thay cohort âm thầm.
- Nhãn con người chưa có: trợ lý có thể chuẩn bị phiếu/đối chiếu nhưng
  không tự tạo xác nhận độc lập thay người chấm.
- Local inference/ablation: phải đo số call, median/p95, failure và
  tài nguyên trên cấu hình thật; không lấy tốc độ model khác để cam kết.
- Nguồn pháp lý/broker và thuế cổ tức: cần xác nhận phạm vi theo thời
  gian; hai mức phí/thuế quan sát không thay toàn bộ hợp đồng thực thi.

Đánh giá lại ước lượng sau demo tích hợp và sau pilot Full PiT-HAF,
dựa trên giờ thực tế, coverage và số đo inference.
