# Chọn ô từ context đã kiểm — v0.1

Ngày 14/11/2026. Batch dùng đúng 24 câu có bổ sung phạm vi năm của
archive panel-caption, ở mode hiện tại và strict (48 lượt). Runner
replay nguồn từ PDF gốc trước model; không truy xuất mới, đọc đáp án
tham chiếu, tải nguồn hoặc OCR. Đây là development, chưa khóa cuối.

| Mode | Số câu | Có context | Lượt sinh | Ứng viên được chọn |
|---|---:|---:|---:|---:|
| exploratory_current | 24 | 10 | 10 | 10 |
| strict_point_in_time | 24 | 0 | 0 | 0 |

Ngân sách tối đa 24 lượt sinh dùng chung toàn batch, mỗi câu tối đa
một lượt. Qwen3:4b local/digest ghim, JSON Schema chọn một C1–C8 hoặc
từ chối; tám ô/3.000 ký tự, context 4.096, đầu ra 256 token,
temperature 0, seed 42, think=false, retry=0. Nguồn không đủ context
không gọi model. Runtime/digest bất thường dừng các câu còn context.

Trạng thái dừng runtime của lượt này: false.
Xem validation và case_diagnostics để phân biệt không có context,
không gọi, output lỗi, từ chối và chọn ứng viên. Chọn được ID không
chứng minh đúng chỉ tiêu hoặc đủ thông tin trả lời câu hỏi. Các
trường số và năm locator lấy từ context đã kiểm hình học; ghi chú
tự do của model không được dùng làm claim. Chưa đối chiếu độc lập
về ngữ nghĩa.

Trong lượt này cả 10 lựa chọn đều là C1 từ context đã được xếp hạng.
Chưa thử hoán vị thứ tự, không kết luận model đúng hoặc có thiên
lệch vị trí từ quan sát này. Trợ lý ghi cờ cần xem xét cho FPT-cash,
HPG-assets, VCB-assets và VCB-cash: một ô có thể chỉ phản ánh một
phần câu hỏi, thuộc biến động dòng tiền thay vì số dư, hoặc có nhãn
chưa đầy đủ. Đây là quan sát trên context/tiêu đề trích xuất, không
phải chấm đúng/sai, duyệt PDF độc lập hoặc nhãn gold.

Giữ source row, context, quyết định ngân sách/dừng, request/response,
digest và cả output bị chặn. Replay tính lại nguồn từ PDF và model
output đã lưu; không gọi model. 24 lượt strict không có context,
model activity hoặc ứng viên. Replay nguồn chung vẫn đọc PDF cho
các lượt khám phá, không đưa chúng vào context strict.

verified_facts=[], prediction=ABSTAIN, independent_gold=false,
semantic_accuracy=null. Không tạo review DB thật, human gold hoặc
nhận số ID được chọn làm tỷ lệ trả lời đúng. Chưa có dự báo/backtest
mới hay final ablation; strict cohort vẫn 0 tại cutoff năm 2024.

Đạt 1.437 test phần mềm, gồm 19 test mới; lint đạt, không bỏ test,
2 cảnh báo dependency TestClient. Giữ nguyên 348 artifact
được bảo vệ. Luồng web chưa đổi; runner mới chạy bằng CLI.

Git giữ code/config và metadata nhỏ; raw PDF, context, generation,
run/log và test proof ở local ngoài Git. Manifest ghim checksum và
đường dẫn; chủ dự án tự đồng bộ artifact lên Drive.

Xem [cơ chế và giới hạn](../../../docs/research/55-prepared-cell-selection.md).
