# Qualified financial-quote workflow development v0.1

Ngày 10/11/2026. Protocol `qualified_evidence_workflow_v0.1` bổ sung
prompt một claim tài chính và kiểm qualifier năm/thang VND/phạm vi.
Giữ nguyên bộ kiểm quote/số/model/chủ thể và truy xuất v0.2.

- Quote là một đoạn liền mạch tối đa 400 ký tự, không hậu xử lý để
  chèn năm/đơn vị vào lời model. Claim thiếu hoặc mâu thuẫn qualifier
  bị chặn; không retry hoặc chọn lại claim để có kết quả thuận lợi.
- Hai smoke dùng cùng câu hỏi FPT của v0.2. Context cả hai vai trò
  khớp hoàn toàn với run v0.2 đã ghim. Đây là câu hỏi development đã
  được xem khi sửa prompt, không phải tập test độc lập.
- Strict/cutoff 31/12/2024 không có nguồn đủ điều kiện, zero generation.
  Khám phá có hai lượt sinh, JSON hợp lệ và digest ổn định. Tài chính
  trả một claim chỉ có tên chỉ tiêu và quote dòng số, vẫn thiếu năm
  và đơn vị; ba lý do bổ sung chặn claim. Hai claim news bị chặn vì
  model báo thiếu bằng chứng. Tổng hợp vẫn zero claim/ABSTAIN.
- Đối chiếu offline đúng raw draft/context đó: verifier cũ cho qua
  một claim theo kiểm literal, verifier mới chặn claim này. Đây là
  minh họa điều kiện kiểm được siết, không phải đo độ chính xác hay
  nhãn đúng/sai độc lập. Prompt mới chưa làm model tuân thủ trích dẫn.
- Hai run mới và hai run v0.2 replay khớp. 246 hash bảo vệ giữ nguyên.
  Hai lượt sinh mới, không tải nguồn/giá hoặc tạo database review thật.

Study: `outputs/qualified-workflow-development/20261110T091544Z-21f38b5b/`.
Strict: `outputs/qualified-agent-workflows/20261110T091544Z-823d7e59/`.
Khám phá: `outputs/qualified-agent-workflows/20261110T091558Z-6042da40/`.
Đối chiếu verifier: `outputs/qualified-workflow-diagnostics/20261110T092250Z-09e8d326/`.

Git chỉ giữ code/config/tài liệu chức năng và metadata nhỏ. Corpus,
raw PDF, context, generation, JSONL/run/log nằm local ngoài Git;
chủ dự án tự đồng bộ Drive. Metadata không thay dependency để replay.

[Hành vi/cách chạy](../../../docs/research/48-qualified-financial-quotes.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

`semantic_support=not_assessed`, `year_column_amount_alignment=not_assessed`,
`prediction=ABSTAIN`, `research_result=false`, `independent_gold=false`,
`historical_availability_validated=false`. Có năm/đơn vị/số trong quote
chưa chứng minh đúng cột, chỉ tiêu hoặc ngữ nghĩa. Strict PiT cohort
vẫn 0, chưa có Full PiT-HAF hoặc kết quả thực thi thị trường thật.
