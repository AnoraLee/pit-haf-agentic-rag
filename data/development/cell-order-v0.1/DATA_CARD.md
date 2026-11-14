# Chẩn đoán thứ tự và mã ô — v0.1

Ngày 14/11/2026. Cùng 48 source cases của batch chọn ô: 24 câu có
bổ sung năm ở mode hiện tại và 24 strict. Ba arm tạo 144 trial;
không thêm tài liệu, đổi bằng chứng, đọc đáp án tham chiếu hoặc OCR.
Control là inference mới; hai probe đảo danh sách, giữ ID hoặc gán
lại ID. So sánh theo version/cell gốc, không theo chuỗi C1.

| Nhánh hiện tại | Lượt sinh | Có chọn | So được cặp | Giữ cùng ô | Đổi ô | Chọn vị trí đầu | Chọn C1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| control | 10 | 10 | 10 | 10 | 0 | 10 | 10 |
| reverse_keep_ids | 8 | 8 | 8 | 1 | 7 | 6 | 1 |
| reverse_relabel | 8 | 8 | 8 | 1 | 7 | 6 | 6 |

Control so với output nguồn đã lưu; hai probe so với control cùng
run. Có 7 case đổi ô trong ít nhất một probe và
1 case nhiều ứng viên giữ cùng ô ở cả hai probe.
Hai probe giữ cùng ô với nhau ở 8/8
cặp chọn được, dù mã hiển thị khác nhau. Đây là kết quả mô tả trên
development nhỏ, chưa đo đầy đủ biến thiên inference hoặc chứng
minh nguyên nhân nội tại. Không suy ra tỷ lệ trả lời đúng.

Hai case chỉ có một ứng viên không chạy hai probe không có biến
thiên, giữ 4 trial skip. 14 case thiếu context ở mode hiện tại và
24 case strict không gọi model ở cả ba arm. Tổng số gọi model thực
tế: 26, retry=0, không timeout/digest đổi.
Số liệu, nhãn, năm, đơn vị, phạm vi và locator giữ nguyên khi biến
đổi; mapping cũ/mới được lưu. 72 trial strict không có model activity.

Các case nhạy thứ tự được ghi trong case_diagnostics và cần review;
case giữ cùng ô cũng chưa đủ để xác nhận ngữ nghĩa. Không tạo nhãn
người hoặc review DB thật. verified_facts=[], prediction=ABSTAIN,
independent_gold=false, semantic_accuracy=null. Đây chưa là final
ablation/holdout hoặc kiểm định loại bỏ leakage; strict cohort vẫn 0.

Replay khớp toàn bộ nguồn PDF, context/mapping, prompt, response đã
lưu và phép so sánh; không gọi model. Giữ cả request/response/digest
và trạng thái không gọi. Đạt 1.462 test, gồm 25 mới, lint đạt,
không bỏ test, 2 cảnh báo dependency TestClient. Giữ nguyên
361 artifact được bảo vệ; luồng web chưa đổi.

Có thêm hai bản thảo nội dung Chương 1–2, ghim hash tại manifest và
test proof. Đây chưa phải quyển luận văn hoàn chỉnh hoặc đã định
dạng theo mẫu trường.

Git giữ code/config/tài liệu và metadata nhỏ; context, model output,
run/log và proof ở local. Chủ dự án tự đồng bộ Drive.

Xem [thiết kế và giới hạn](../../../docs/research/56-cell-order-diagnostic.md).
