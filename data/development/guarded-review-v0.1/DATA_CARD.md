# Chốt kiểm tra lựa chọn ô — v0.1

Ngày 15/11/2026. Dùng 48 source cases từ chẩn đoán thứ tự đã ghim:
24 câu hiện tại có bổ sung năm 2024 và 24 câu PiT strict. Không thêm
tài liệu, OCR, model inference, đáp án tham chiếu hoặc nhãn người.

| Chế độ | Qua kiểm tra, chờ đối chiếu | Bị chặn | Chưa có ô | Fact đã duyệt |
|---|---:|---:|---:|---:|
| Hiện tại | 1 | 9 | 14 | 0 |
| PiT strict | 0 | 0 | 24 | 0 |

Ứng viên HPG-revenue giữ cùng ô qua ba arm và vượt các heuristic hiện
có, vẫn cần kiểm nguồn độc lập. Bảy câu đổi ô theo thứ tự bị chặn;
HPG-assets và VCB-cash có một ô, chưa thể đánh giá biến thiên thứ tự.
Các lý do khác gồm sai loại báo cáo, dòng tiền hoạt động chưa rõ,
chỉ tiêu trung gian, nhãn bị cắt và câu hỏi nhiều khía cạnh. Một case
có thể có nhiều lý do; không cộng lý do để suy số case khác nhau.

Tiêu đề được ràng buộc vào panel của ô bằng header/năm/bounding box,
không lấy tiêu đề bảng bên cạnh. Kiểm liên quan dùng policy truy xuất
đã ghim; không có bảng đáp án theo doanh nghiệp hoặc giá trị số. Quy
tắc là heuristic development bảo thủ, chưa được khóa hoặc đánh giá
trên holdout. Chốt này chưa sửa lỗi model nhạy thứ tự.

Build và replay đã khớp từ chuỗi nguồn PDF, context và response cũ;
không gọi model mới. 373 artifact được bảo vệ giữ nguyên. Giữ nguyên
các lượt test fixture từng thất bại, cùng các lượt đã sửa và đạt.
Đạt 1.495 test phần mềm, gồm 33 mới; không bỏ test, hai cảnh báo
dependency TestClient. Ruff, Prettier và frontend build đạt; build
giữ hai cảnh báo use-client của lucide-react.

Màn hình chỉ đọc trong tab Phân tích hiển thị câu hỏi, ô đã chọn và
lý do chặn. Đã kiểm trình duyệt theo validation.json. API chỉ chấp
nhận archive được ghim bằng seal metadata, kiểm integrity/code/policy
khi xem; không replay raw PDF hoặc gọi model trong thao tác xem.
Máy khác cần khôi phục archive tương ứng. Không tạo review DB thật.

verified_facts=[], prediction=ABSTAIN, independent_gold=false,
semantic_accuracy=null. Các đếm trên không phải độ chính xác câu trả
lời, final ablation hoặc kiểm định loại bỏ leakage. Strict cohort
vẫn 0; chưa tạo một fact độc lập để đưa vào backtest.

Thêm bản thảo nội dung Chương 3 và Chương 4 về kiểm chứng development,
có ghi hỗ trợ biên soạn của trợ lý. Chưa là các chương đã định dạng,
được duyệt hoặc toàn quyển đã hoàn tất.

Git giữ code/config/tài liệu và metadata nhỏ; PDF/context/model output,
run/log/proof ở local. Chủ dự án tự đồng bộ bản dữ liệu lên Drive.
Xem [thiết kế và giới hạn](../../../docs/research/57-guarded-cell-review.md).
