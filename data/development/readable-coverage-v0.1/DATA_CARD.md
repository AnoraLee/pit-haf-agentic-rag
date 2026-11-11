# Chọn PDF đọc được — coverage v0.1

Ngày 11/11/2026. Nhánh CLI thử nghiệm chọn tài liệu theo lớp chữ,
chưa thay luồng web. 96 đầu vào/cutoff/case giữ nguyên baseline;
không đọc đáp án/tham chiếu, không LLM hoặc OCR, không tải nguồn mới.

| Đầu vào / mode | Có ô đủ trường | Có đoạn, thiếu ô | Không có đoạn | Chưa hỗ trợ |
|---|---:|---:|---:|---:|
| Câu gốc / hiện tại (24) | 4 | 2 | 0 | 18 |
| Thêm năm / hiện tại (24) | 7 | 17 | 0 | 0 |
| Câu gốc / strict (24) | 0 | 0 | 6 | 18 |
| Thêm năm / strict (24) | 0 | 0 | 24 | 0 |

Ở dạng thêm năm/mode hiện tại, có đoạn nguồn tăng từ 16 lên 24/24
câu; ô đủ điều kiện giữ 7/24. HPG phục hồi đoạn cho 8/8 câu nhưng
chưa có ô được đưa vào model. Tổng 26 ô context của nhóm này và 15
ô của nhóm câu gốc giữ nguyên; hai dạng có thể trùng ô/nguồn.

Policy chung giữ thứ tự metadata cũ, thử tối đa ba PDF 400 trang,
mỗi PDF tối đa năm trang lấy mẫu trải đều. Cần hai mẫu có ít nhất
80 ký tự chữ/số (một mẫu nếu PDF một trang). HPG: 40/67 trang không
đạt đọc lớp chữ; báo cáo thường niên 156 trang đạt. FPT/VCB giữ PDF.
Ngoài scope, không dùng câu hỏi/đáp án, số ô hay kết quả model để
thử PDF tiếp theo.
Lỗi hash/số trang không phải lý do tự chuyển nguồn.

Có thêm budget tối đa 15 trang mẫu trước khi đọc tối đa 400 trang
văn bản PDF đã chọn; chưa là ablation với ngân sách bằng nhau. Trace
probe_page_reads đếm mẫu được xem xét kể cả cache, không là chi phí
I/O thực đo. Cache giới hạn chín kết quả đếm, vẫn rehash raw blob.

HPG trang tổng quan 12 có 78 ô thô ở nhiều cột năm, toàn bộ thiếu
locator statement_scope. Không tự suy phạm vi từ tên tài liệu hoặc
điền hợp nhất. Câu hoạt động/rủi ro/kế hoạch còn ngoài loại chỉ tiêu
bảng đang hỗ trợ. Đọc được chữ không xác nhận đúng câu hỏi/số liệu.

Replay đã tính lại lấy mẫu/lựa chọn, gateway, ranking, bảng và
context từ raw. 297 artifact được bảo vệ giữ nguyên. Đạt 1.341
test phần mềm, gồm 31 test mới; lint đạt, không bỏ test. Hai cảnh
báo dependency TestClient. Test synthetic không là nhãn độc lập.

generation_calls=0, selection_performed=false, verified_facts=[],
independent_gold=false, semantic_accuracy=null. Strict cohort vẫn
0 ở cutoff 31/12/2024 23:59:59 giờ Việt Nam. Chưa có kết quả dự báo,
backtest hoặc final ablation. Không ghi phiếu duyệt thật.

Git chứa metadata ID/số đếm/lý do/checksum. PDF gốc ở data/cache/evidence;
đoạn, bảng/locator, audit và test proof ở outputs; manifest ghi đường dẫn. Chủ
dự án tự đồng bộ Drive, chưa xác nhận upload.

Xem [policy và cách chạy](../../../docs/research/52-readable-document-selection.md).
