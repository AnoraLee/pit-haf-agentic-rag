# 48 — Trích dẫn tài chính tự chứa năm và đơn vị

Ngày 10/11/2026. Protocol `qualified_evidence_workflow_v0.1` bổ sung
prompt và kiểm tra qualifier dạng chữ cho worker tài chính. Giữ bộ
truy xuất, model, ngân sách và các kiểm tra trích dẫn/số trước đó.
Module, cấu hình và các run v0.1/v0.2 không bị sửa.

## Hành vi

Worker tài chính trả tối đa một claim trực tiếp cho câu hỏi. Quote
vẫn là một đoạn liền mạch tối đa 400 ký tự trong một evidence_id,
có năm được hỏi, đơn vị và dòng chỉ tiêu/số tiền. Không nối header
với dòng số bằng dấu ba chấm, không đưa thêm văn bản ngoài đoạn được
giao, không dùng metadata để thay năm hoặc đơn vị trong quote.
Nếu không đủ đoạn tự chứa thông tin thì trả rỗng và báo thiếu bằng
chứng. News giữ prompt và verifier trước đó.

Verifier chạy nguyên các kiểm tra cũ: quote nguyên văn/ánh xạ khoảng
trắng, mọi chuỗi số của statement/extracted_numbers có trong quote,
digest model, nhãn chủ thể và dấu hiệu model từ chối. Sau đó bổ sung
các điều kiện cho tài chính:

- Câu hỏi có đúng một kỳ năm; quý, nhiều năm hoặc không rõ kỳ không
  thuộc profile này. Năm cần xuất hiện như một token trong quote.
- Quote và statement có một thang VND phù hợp: đồng, nghìn/ngàn,
  triệu hoặc tỷ/tỉ. Không đổi đơn vị, làm tròn hoặc suy số. Giữ dấu
  tiếng Việt khi nhận diện đơn vị để không nhầm “cổ đông” thành “đồng”.
- Đơn vị thiếu, nhiều thang đơn vị, một số ngoại tệ phổ biến hoặc
  phần trăm bị chặn. Đây là grammar tiền tệ giới hạn; không hỗ trợ
  mọi cách ghi đơn vị hoặc chỉ tiêu tài chính.
- Phạm vi hợp nhất/công ty mẹ nếu được câu hỏi hoặc statement nêu
  phải có trong quote; các dấu hiệu phạm vi mâu thuẫn bị chặn.
- Nhiều hơn một claim tài chính bị chặn toàn bộ; không chọn lại
  claim thuận lợi hoặc gọi model để sửa câu trả lời.

Chi tiết qualifier được lưu cùng các lý do từ chối. Citation vẫn
trỏ đến offset nguyên văn trên văn bản trích xuất đã kiểm hash,
không phải tọa độ ký tự trên ảnh PDF. Claim bị chặn và raw output
được giữ nguyên, không hậu xử lý để chèn năm/đơn vị vào lời model.

## Giới hạn đánh giá

Sự hiện diện năm, đơn vị và số trong cùng quote chưa chứng minh số
thuộc đúng cột năm. Quote có thể chứa cả 2024 lẫn 2023. Profile chưa
đối soát toàn bộ liên kết chỉ tiêu–cột–giá trị, ngữ nghĩa, phạm vi
doanh nghiệp hoặc kế hoạch/kết quả. Trạng thái vẫn ghi rõ
`year_column_amount_alignment=not_assessed`,
`semantic_support=not_assessed`, `independent_gold=false`.

Đây là thay đổi trên development sau khi đã xem lỗi của một câu hỏi
FPT; prompt và kiểm tra qualifier thay đổi cùng lúc. Không nhận đây
là thử nghiệm độc lập, semantic accuracy hoặc ablation cuối.
Strict vẫn gọi gateway trước truy xuất; không hạ điều kiện thời gian.
Không có dự báo giá, kết quả giao dịch thị trường thật hoặc Full PiT-HAF.

## Chạy và replay

```powershell
.\run.ps1 qualified-agent-workflow --build --ticker FPT --query "Doanh thu năm 2024 của FPT và thông tin liên quan"
.\run.ps1 qualified-agent-workflow --build --ticker FPT --query "Doanh thu năm 2024 của FPT" --mode strict_point_in_time --decision-at "2024-12-31T23:59:59+07:00"
.\run.ps1 qualified-agent-workflow --replay outputs/qualified-agent-workflows/<run-id>
```

Config mới là `configs/qualified_workflow_v0_1.json`. Truy xuất vẫn
dùng `scoped_workflow_retrieval_v0.2`; context tối đa ba đoạn/2.100
ký tự mỗi vai trò. Tổng tối đa hai lượt sinh; model/seed/schema và
giới hạn đầu ra giữ nguyên, không retry. Technical/peer vẫn chưa có
backend. Luồng hiện chỉ qua CLI, frontend không đổi.

Replay không gọi model hoặc xếp hạng lại: kiểm source/raw PDF,
context, prompt, raw generation, code/config đã ghim rồi tái tính
verifier và trace. Runner mới dùng lại các helper đã đóng phiên bản,
giữ snapshot/hash của cả helper và module hợp đồng cũ. Sửa hoặc đổi
phiên bản dependency sẽ bị từ chối; hash không thay xác thực độc lập.

Git chỉ lưu code/config/tài liệu chức năng và metadata nhỏ. Corpus,
raw PDF, context, generation, JSONL/run/log ở local ngoài Git; chủ
dự án tự đồng bộ Drive.

## Kiểm tra phát triển

Hai smoke giữ câu hỏi "Doanh thu năm 2024 của FPT và thông tin liên
quan" và context khớp hoàn toàn với hai run v0.2. Strict từ chối trước
model. Khám phá sinh hai lượt JSON hợp lệ/digest ổn định, gồm một
claim tài chính và hai claim news. Claim tài chính chỉ nêu tên chỉ
tiêu, quote dòng số thiếu năm/đơn vị nên bị chặn bởi ba điều kiện mới.
News vẫn bị chặn do model báo thiếu bằng chứng. Tổng hợp zero claim,
giữ ABSTAIN; thay đổi prompt chưa làm model tuân thủ trích dẫn.

Đối chiếu offline cùng raw draft tài chính/context: verifier cũ cho
qua một claim theo kiểm literal, verifier mới chặn vì
`requested_year_missing_from_quote`, `missing_or_ambiguous_quote_unit`
và `statement_unit_not_supported_by_quote`. Đây là kiểm hành vi guard,
không phải kết luận đúng/sai ngữ nghĩa hoặc đánh giá accuracy.

Hai run mới và hai run v0.2 replay khớp, 246 hash bảo vệ giữ nguyên.
Không có lượt sửa output/retry hoặc nguồn/giá tải mới; tổng hai lượt
sinh mới. Không tạo nhãn người dùng hoặc database review thật.
Xem [data card](../../data/development/qualified-workflow-v0.1/DATA_CARD.md),
[manifest](../../data/development/qualified-workflow-v0.1/manifest.json) và
[validation](../../data/development/qualified-workflow-v0.1/validation.json).

Toàn repository đạt 1.233 kiểm thử, gồm 36 test mới; lint đạt, không
bỏ test. Các test kiểm quote/offset, thiếu năm/đơn vị, nhầm cổ đông,
sai thang hoặc phạm vi, điều kiện verifier cũ, ngân sách, timeout và
raw/code tamper dù reseal. Hai cảnh báo deprecation thuộc dependency
TestClient. Frontend không đổi nên không chạy lại build/QA giao diện.
