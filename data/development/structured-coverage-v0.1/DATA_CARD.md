# Độ phủ chuẩn bị ô PDF v0.1

Ngày 11/11/2026. Kiểm toàn bộ 24 câu development FPT/HPG/VCB, hai
dạng đầu vào và hai mode: 96 dòng. Không gọi LLM, không đọc trường
query/đáp án/tham chiếu; không tạo hoặc tiêu thụ phiếu duyệt.

| Đầu vào | Mode | Có ô | Không có đoạn | Thiếu ô đủ trường | Chưa hỗ trợ |
|---|---|---:|---:|---:|---:|
| Câu gốc (24) | Hiện tại | 4 | 2 | 0 | 18 |
| Câu gốc (24) | Strict | 0 | 6 | 0 | 18 |
| Thêm năm từ metadata (24) | Hiện tại | 7 | 8 | 9 | 0 |
| Thêm năm từ metadata (24) | Strict | 0 | 24 | 0 | 0 |

18 câu gốc không nêu năm. Bản bổ sung năm công khai thêm phạm vi báo
cáo 2024, không thay thế hoặc được tính là kết quả trên câu gốc.
Nhóm có năm ở mode hiện tại: FPT 3/8 câu có ô, VCB 4/8, HPG 0/8;
26 ô ngữ cảnh. Nhóm câu gốc có 15 ô trong bốn câu; các nhóm có thể
trùng ô/nguồn. Đây không phải số câu trả lời đúng hoặc semantic accuracy.

PDF HPG được policy chọn có 40 trang, cả 40 không có lớp chữ đọc
được; OCR không chạy. Giữ trạng thái thiếu nguồn, không tự thử PDF
khác theo kết quả. Strict ghim cutoff 31/12/2024 23:59:59 giờ Việt
Nam, chưa có nguồn đủ điều kiện; không nới guard.

Replay đã tính lại gateway, ranking, bảng từ raw PDF và context.
Archive có cấu hình, mã và dependency SHA-256; 288 artifact được
bảo vệ giữ nguyên. Lượt đầu đọc lặp PDF đã dừng có chủ đích, được
giữ cùng lý do và mã trước cache. Lượt hoàn chỉnh dùng cache tạm tối
đa ba tài liệu, không phải retry tự động. Không thay module cũ.

Đạt 1.310 kiểm thử phần mềm, gồm 24 test mới; lint đạt, không bỏ
test. Hai cảnh báo dependency TestClient. Frontend không thay đổi.
Test dùng dữ liệu synthetic tách khỏi corpus; không là nhãn người.

`generation_calls=0`, `selection_performed=false`, `verified_facts=[]`,
`independent_gold=false`, `semantic_accuracy=null`. Không có kết quả
dự báo, backtest, ablation cuối hoặc bằng chứng PiT lịch sử mới.

Git chỉ chứa metadata số đếm/ID/checksum. PDF, đoạn, bảng, audit,
log và test proof nằm local trong outputs; manifest có đường dẫn.
Chủ dự án tự đồng bộ dữ liệu qua Drive, chưa xác nhận upload.

Xem [cách chạy và giới hạn](../../../docs/research/51-structured-preparation-coverage.md).
