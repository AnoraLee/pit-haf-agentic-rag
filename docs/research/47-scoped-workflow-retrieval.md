# 47 — Truy xuất tài chính và kiểm tên chủ thể cho worker

Ngày 10/11/2026. Profile `scoped_workflow_retrieval_v0.2` dùng lại bộ
điều phối `bounded_evidence_workflow_v0.1`, hai backend fundamental/news
và ngân sách cũ. Phiên bản này xử lý hai vấn đề quan sát ở
[pilot trước](46-bounded-evidence-workflow.md): đoạn quản trị/phát triển
bền vững thay cho số liệu doanh thu, và tin FPT Retail/FPT Shop xuất
hiện trong câu hỏi về FPT. Đây là chỉnh sửa trên development, không
phải so sánh trên tập test độc lập.

## Hành vi

Worker tài chính dùng `financial_pdf_text_v0.8`: yêu cầu một kỳ rõ ràng,
lọc issuer/kỳ và allowlist trước khi đọc PDF. Bộ chọn metadata lấy một
PDF tối đa 400 trang, ưu tiên dấu hiệu tiếng Việt trên tiêu đề, rồi
loại BCTC/báo cáo năm và mã phiên bản để phá hòa. Đây là heuristic,
không bảo đảm bản được chọn chứa mọi thông tin cần thiết; không chọn
lại tài liệu theo kết quả model hoặc đáp án. Sau đó trích lại văn bản từ bytes đã kiểm hash,
xếp hạng theo chỉ tiêu, kiểm tiêu đề năm trên trang rồi lấy đoạn
nguyên văn. Không dùng đáp án, case ID hoặc locator đáp án để chọn
trang. Chủ đề chưa hỗ trợ hoặc không có đoạn đủ điều kiện trả rỗng,
không quay về truy xuất lexical rộng. Ngân sách đọc PDF tối đa 400
trang; vượt ngân sách yêu cầu thu hẹp phạm vi.

News lọc loại nguồn và primary ticker trước truy xuất. Sau đó, tiêu
đề hoặc đoạn phải có tên quan sát của doanh nghiệp được hỏi; metadata
related ticker riêng lẻ không đủ. Đoạn/tiêu đề nhắc FPT Retail,
FPT Shop, FRT, Long Châu, FPT Telecom, FPT Capital, FOX hoặc các nhãn
VCBS đã quan sát bị loại trước
khi chọn context. Các đoạn trộn chủ thể cũng bị loại một cách bảo thủ.
Tối đa 12 ứng viên tin được xét; không tìm tiếp vô hạn khi đã loại hết.

Profile hiện khai báo FPT, HPG, VCB. Issuer chưa có profile từ chối
truy xuất; không tự mở rộng ra các tin liên quan. Đây là bộ tên do trợ
lý soạn từ lỗi phát triển, chưa được người đối chiếu độc lập xác nhận.
Nó không phải đồ thị sở hữu, bộ nhận diện thực thể đầy đủ hoặc bằng
chứng rằng chủ thể của từng phát biểu đã đúng. Bộ lọc tên có thể bỏ
sót cách viết khác hoặc loại nhầm đoạn hữu ích.

Nhãn cần review cũng được chuyển vào verifier để chặn tên đó trong
claim/quote. Kiểm tra tên, primary ticker và kỳ được thực hiện lại ở
đầu vào worker và replay. Khớp tên không xác minh ngữ nghĩa, đơn vị,
phạm vi hợp nhất/công ty mẹ hoặc kế hoạch/kết quả.

Strict vẫn gọi gateway trước khi đọc kho nguồn. Allowlist rỗng dừng
trước catalog/PDF/model; không hạ điều kiện thời gian để trả lời.
Technical/peer vẫn chưa có backend. Không có lệnh giao dịch, dự báo,
Full PiT-HAF hoặc semantic accuracy trong mốc này.

## Chạy và replay

```powershell
.\run.ps1 scoped-agent-workflow --build --ticker FPT --query "Doanh thu năm 2024 của FPT và thông tin liên quan"
.\run.ps1 scoped-agent-workflow --build --ticker FPT --query "Doanh thu năm 2024 của FPT" --mode strict_point_in_time --decision-at "2024-12-31T23:59:59+07:00"
.\run.ps1 scoped-agent-workflow --replay outputs/scoped-agent-workflows/<run-id>
```

Context có tối đa ba đoạn/2.100 ký tự mỗi vai trò; tổng hai lượt sinh,
không retry. Kết quả loại ứng viên và thứ hạng nằm trong file
evaluator riêng, không đưa vào prompt. Request/response, claim bị
chặn, code snapshot, profile và hash cấu hình truy xuất được lưu
cùng run. Replay không gọi model và không xếp hạng lại; kiểm raw
PDF bằng cách trích lại các trang đã chọn, kiểm offset/hash, năm,
policy, raw generation rồi tái tính memo/trace.

Replay yêu cầu đúng phiên bản code/config đã ghim; thay đổi phụ thuộc
sẽ bị từ chối. Module/config/run v0.1 giữ nguyên và dùng lệnh cũ để
replay. Hash chỉ hỗ trợ phát hiện thay đổi, không thay xác minh nguồn
độc lập hay chữ ký xác thực.

## Kiểm tra phát triển

Cùng câu hỏi "Doanh thu năm 2024 của FPT và thông tin liên quan" như
v0.1. Strict/cutoff 31/12/2024 không có nguồn đủ điều kiện và không
gọi model. Khám phá chọn báo cáo tiếng Việt 213 trang theo metadata,
lấy ba đoạn bảng kết quả kinh doanh hợp nhất ở trang 151. Bộ lọc tin
loại 10 ứng viên, giữ hai đoạn. Việc đọc ngữ cảnh này do trợ lý thực
hiện trong phát triển, không phải nhãn xác nhận độc lập.

Hai lượt sinh cuối có JSON hợp lệ/digest ổn định. Ba claim tài chính
bị chặn bởi `numbers_not_supported_by_quote`: statement nêu năm 2024
nhưng quote riêng từng claim không chứa năm. Hai claim news bị chặn
bởi `model_abstained`. Tổng hợp vẫn zero claim/ABSTAIN. Truy xuất đã
đến bảng cần đọc trong câu hỏi này; chưa chứng minh chất lượng trả lời
hoặc thay điều kiện kiểm chứng để nhận claim.

Hai run cuối replay offline khớp và hai run v0.1 replay khớp. 237 hash
bảo vệ giữ nguyên. Giữ riêng study ban đầu với lỗi tổng 426 trang
vượt ngân sách 400, một lượt sinh news và log kiểm thử bị dừng để sửa
bộ chọn tài liệu. Study ban đầu replay bằng code lúc đó; không nhận
là replay bằng code cuối khi hash phiên bản đã khác. Tổng lượt sinh
mới của mốc là ba, không tải nguồn/giá hoặc tạo database review thật.

Xem [data card](../../data/development/scoped-workflow-v0.2/DATA_CARD.md),
[manifest](../../data/development/scoped-workflow-v0.2/manifest.json) và
[validation](../../data/development/scoped-workflow-v0.2/validation.json).

Luồng mới chỉ qua CLI, chưa có màn hình frontend. Raw PDF, nội dung
corpus, generation, run/log nằm local ngoài Git; chỉ code, cấu hình,
tài liệu chức năng và metadata kiểm chứng nhỏ được commit.

Toàn repository đạt 1.197 kiểm thử, gồm 36 test mới, không bỏ test;
lint đạt. Test mới kiểm scope/năm/allowlist trước đọc nguồn, giới hạn
chọn PDF, tên dễ nhầm và alias một phần, chặn trước model, raw PDF
trích lại và phát hiện sửa text/response dù reseal. Hai cảnh báo
deprecation thuộc dependency TestClient, không phải lỗi test.
Frontend không đổi nên không chạy lại build hoặc QA giao diện.
