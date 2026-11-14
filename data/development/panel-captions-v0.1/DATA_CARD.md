# Tiêu đề theo vùng bảng và đơn vị theo cột — v0.1

Ngày 14/11/2026. Thử nghiệm chuẩn bị ô PDF trên cùng 96 đầu vào,
case/cutoff và ba PDF đã ghim của baseline qualified-table. Không
đọc đáp án/tham chiếu, tải nguồn mới, gọi LLM hoặc chạy OCR.

| Đầu vào / mode | Có ô ứng viên | Có đoạn, thiếu ô | Không có đoạn | Chưa hỗ trợ | Ô context |
|---|---:|---:|---:|---:|---:|
| Câu gốc / hiện tại (24) | 6 | 0 | 0 | 18 | 23 |
| Câu gốc / strict (24) | 0 | 0 | 6 | 18 | 0 |
| Thêm năm / hiện tại (24) | 10 | 14 | 0 | 0 | 37 |
| Thêm năm / strict (24) | 0 | 0 | 24 | 0 | 0 |

VCB-assets có lại sáu ô context khi câu hỏi bổ sung năm. Ba câu HPG
income/revenue/assets vẫn có ứng viên; không mất trường hợp đã có
ứng viên ở baseline. Context cũ được so theo hash/trang/nhãn/giá trị/
năm/đơn vị/phạm vi, không theo ID mới. Đối chiếu chuỗi này không
chứng minh chỉ tiêu đúng hoặc câu hỏi đã được trả lời. Các dạng
câu hỏi có thể trùng nguồn/ô; không cộng thành số fact duy nhất.

Cổng trang v0.11 xét tiêu đề phía trên từng header qua word box,
ghép tối đa ba dòng căn x, giữ phạm vi trang không mâu thuẫn. Cổng
chỉ cho phép xếp hạng trang, không điền scope cho ô hoặc dùng tiêu
đề một bảng xác nhận bảng bên cạnh. Parser ô v0.11 buộc nguồn đơn
vị triệu/tỷ bám header/cột; thiếu, trùng, khác thang hoặc USD vẫn
bị chặn. Nhánh VND không thang giữ nguyên; không đổi số/quy đổi.

Trợ lý kiểm ảnh năm locator của một ứng viên VCB trên trang 66:
nguồn đơn vị đã ở dưới cột năm tương ứng trong bảng bên trái.
Đây là QA hình học của một ứng viên, không phải duyệt toàn bộ bảng,
nhãn người độc lập hoặc semantic accuracy. Không tạo review DB thật.

Giữ ngân sách ba đoạn/2.100 ký tự, ba trang và tám ô/3.000 ký tự.
Geometry cache tối đa 32 trang/120.000 từ/5.000 ô; cache admission
tối đa 1.200 mục/120.000 word ID tiêu đề, vẫn kiểm hash raw khi hit.
Có thêm công việc kiểm geometry, chưa đo chi phí tính toán để nhận
là final ablation. Replay tính lại ranking/bảng/context từ PDF gốc.

Lượt đầu dừng vì biên bỏ sót tiêu đề FPT. Lượt kế tiếp chạy đủ case
và qua test nhưng QA phát hiện đơn vị trỏ sang bảng khác; giữ nguyên
lượt và sự kiện QA không đạt. Lượt đổi parser được dừng để bổ sung
cache; lượt test dùng temp Windows lỗi quyền cũng được giữ riêng.
Lượt cuối dùng temp trong workspace. Manifest liên kết toàn bộ các
giai đoạn, không gộp lượt dở hoặc QA không đạt vào kết quả cuối.

Đạt 1.418 test phần mềm, gồm 46 test mới; lint đạt,
không bỏ test, 2 cảnh báo dependency TestClient. Giữ nguyên
316 artifact được bảo vệ. Chưa thay luồng web mặc định.

generation_calls=0, selection_performed=false, verified_facts=[],
independent_gold=false, semantic_accuracy=null. Strict cohort vẫn
0 tại cutoff 31/12/2024 23:59:59 giờ Việt Nam; chưa có kết quả dự
báo/backtest mới hoặc thực nghiệm cuối trên test độc lập.

PDF gốc ở data/cache/evidence; raw table/locator, đoạn, ảnh QA và
test proof ở outputs local. Git chỉ chứa code/config và metadata
nhỏ. Manifest ghi đường dẫn/checksum; chủ dự án tự đồng bộ Drive.

Xem [cơ chế và giới hạn](../../../docs/research/54-panel-caption-pages.md).
