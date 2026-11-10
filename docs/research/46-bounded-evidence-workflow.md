# 46 — Luồng bằng chứng theo vai trò có giới hạn

Ngày 10/11/2026. Protocol `bounded_evidence_workflow_v0.1` triển khai
điều phối tuần tự hai worker đọc báo cáo (`fundamental`) và đọc tin
(`news`), kiểm trích dẫn/số và tổng hợp bằng mã xác định. Cùng một
Ollama/Qwen3:4b được dùng cho hai vai trò. Đây là thành phần phát triển,
chưa là Full PiT-HAF, agentic search thích nghi hoặc đồng thuận giữa
những mô hình độc lập.

## Hành vi đã triển khai

Config mặc định yêu cầu bốn vai trò. `fundamental` và `news` có backend;
`technical`/`peer` ghi `unavailable` với lý do rõ, không bịa memo hoặc
gọi thêm model. Bộ điều phối có tối đa hai lượt truy xuất và hai lượt
worker, mỗi vai trò tối đa ba đoạn/2.100 ký tự, từng đoạn tối đa 700.
Ngân sách được tính trước callback; lỗi không hoàn lại lượt.

Worker dùng model digest đã ghim, context 4.096, tối đa 512 token đầu
ra, temperature 0, seed 42, think=false, retry=0. Model chạy tuần tự.
Timeout/OOM hoặc trạng thái worker chưa xác định dừng các worker còn
lại; không chuyển vai trò thành một lần retry ẩn khi server có thể
vẫn xử lý yêu cầu cũ.

Gateway lọc trước truy xuất ở chế độ strict. Phạm vi báo cáo dùng PDF
của issuer và kỳ suy từ câu hỏi; news dùng các loại tin đã khai báo và
liên kết ticker. Năm xuất bản tin không bị đổi thành kỳ kế toán. Liên
kết ticker là metadata/heuristic, không chứng minh đúng chủ thể hoặc
quan hệ sở hữu. Context tin có thể cần duyệt ngữ nghĩa thêm.

Mỗi packet giữ version, trang đầy đủ và hash, đoạn/offset nguyên văn,
nguồn và mã bằng chứng riêng của vai trò. Kiểm mã công ty, loại nguồn,
identity/hash và cutoff trước khi gọi model. Prompt chỉ nhận đoạn được
giao cùng metadata cần thiết; trang đầy đủ và audit của evaluator được
giữ để kiểm tra, không đưa vào prompt.

Mỗi worker trả JSON theo schema hiện có. Quote Resolution, chuỗi số,
nhãn chủ thể cần review, dấu hiệu model từ chối và tính ổn định digest
quyết định claim có được vào tập khớp trích dẫn hay không. Claim bị chặn
nằm trong memo riêng. Bất đồng digest ở một worker chặn toàn bộ bước
tổng hợp. Bước tổng hợp chỉ lấy claim đã qua kiểm tra, không gọi thêm
LLM hoặc thêm diễn giải mới.

Trace ghi sự kiện có thứ tự, ngân sách và hash context, nối bằng
SHA-256. Hash hỗ trợ phát hiện thay đổi trong archive; không là chữ ký
xác thực độc lập. `semantic_support=not_assessed`, `prediction=ABSTAIN`
và `research_result=false` luôn được ghi rõ.

## Smoke test trên corpus thật

Câu hỏi phát triển: doanh thu FPT năm 2024 và thông tin liên quan.
Không dùng kết quả này làm semantic accuracy hoặc thực nghiệm cuối.

| Chế độ | Truy xuất | Worker / lượt sinh | Nhận định vào tổng hợp | Kết quả |
|---|---:|---:|---:|---|
| Strict, cutoff 31/12/2024 23:59:59 +07 | 2 | 0 / 0 | 0 | Từ chối vì chưa có nguồn đủ điều kiện |
| Khám phá hiện tại | 2 | 2 / 2 | 0 | Giữ và chặn cả năm claim của model |

Hai lượt sinh trả JSON hợp lệ, digest ổn định. Cả năm claim đi cùng
dấu hiệu `insufficient_evidence` của model nên bị chặn; ba claim còn có
chuỗi số không được quote hỗ trợ. Không sửa output hoặc bỏ lượt từ
chối để tạo một kết quả thuận lợi.

Context báo cáo còn chứa các mục quản trị/phát triển bền vững; context
tin có FPT Retail/FPT Shop và tin liên kết khác. Điều này cho thấy truy
xuất/ticker linking chưa bảo đảm đúng chỉ tiêu và chủ thể của câu hỏi.
Không coi số liệu FPT Retail là đáp án của Tập đoàn FPT. Kiểm trích dẫn
literal không thay kiểm ngữ nghĩa; tại smoke test này không có claim
nào được tổng hợp thành câu trả lời.

Run strict: `outputs/agent-workflows/20261110T063947Z-91a272b3/`.
Run khám phá: `outputs/agent-workflows/20261110T063958Z-7d0cafe1/`.
Study: `outputs/agent-workflow-development/20261110T063947Z-02b3bf2b/`.
Cả hai replay offline khớp; 218 hash bảo vệ giữ nguyên. Không tải nguồn
ngoài/giá, tạo nhãn người dùng hoặc database review thật.

## Chạy và replay

```powershell
.\run.ps1 agent-workflow --build --ticker FPT --query "Doanh thu năm 2024 của FPT và thông tin liên quan"
.\run.ps1 agent-workflow --build --ticker FPT --query "Doanh thu năm 2024 của FPT" --mode strict_point_in_time --decision-at "2024-12-31T23:59:59+07:00"
.\run.ps1 agent-workflow --replay outputs/agent-workflows/20261110T063958Z-7d0cafe1
```

Build cần corpus local, policy và Ollama khi có bằng chứng đủ điều
kiện. Replay không gọi model hoặc truy xuất lại theo thứ hạng hiện tại:
kiểm catalog/registry/raw lineage đã ghim, context và phản hồi model,
rồi tái tính verifier, memo, trace và báo cáo. Replay đối chiếu request
với prompt/schema/config, draft với response.raw và digest với các
phản hồi inspection. Không thực thi code archive, không nhận override.

Output có JSON/Markdown, sự kiện JSONL, context từng vai trò, audit
evaluator riêng, model inspection, request/response và code snapshot.
Archive có file set/hash và giới hạn file; đường dẫn chuyển hướng bị
từ chối. Các lỗi JSON/timeout được giữ và có kiểm thử replay.

Toàn repository đạt 1.161 test và lint. 37 test mới gồm fixture có nhãn,
ngân sách, nguồn sai/tương lai, offset/
hash, không lộ trang ngoài đoạn/audit vào model, từ chối claim/số không
khớp, digest drift, lỗi JSON/timeout, tamper/reseal và CLI. Xem kết quả
toàn bộ ở [validation](../../data/development/agent-workflow-v0.1/validation.json).
Đây là luồng CLI; frontend chưa tích hợp màn hình mới nên không chạy
lại build/QA giao diện trong mốc này.

Git chỉ giữ code/config/tài liệu chức năng và metadata nhỏ. Context,
raw generation, JSONL/run/log ở local; chủ dự án tự đồng bộ Drive.
Xem [data card](../../data/development/agent-workflow-v0.1/DATA_CARD.md).

Chưa có technical/peer backend, graph, memory, semantic verifier hoặc
LLM synthesizer. Chưa có dự báo, lệnh giao dịch, ablation cuối hoặc
chứng minh giải quyết kiến thức tương lai trong trọng số model.
