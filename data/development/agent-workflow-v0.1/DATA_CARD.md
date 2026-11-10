# Bounded evidence-workflow development v0.1

Ngày 10/11/2026. Protocol `bounded_evidence_workflow_v0.1`. Thành phần
điều phối tuần tự đọc báo cáo/tin, dùng chung Qwen3:4b; chưa là Full
PiT-HAF hoặc agentic search thích nghi.

- Hai backend fundamental/news, hai vai trò technical/peer ghi rõ
  unavailable. Tối đa hai lượt truy xuất và hai lượt worker/sinh; context
  giới hạn, không retry ẩn, dừng worker còn lại khi timeout/OOM chưa rõ.
- Context riêng theo vai trò, version/page/hash/offset và cutoff được
  kiểm trước inference. Prompt không nhận trang đầy đủ hoặc audit của
  evaluator. Có memo accepted/rejected, trace hash và tổng hợp xác định.
- Smoke strict trên FPT/cutoff 31/12/2024 không có nguồn đủ điều kiện:
  zero generation. Smoke khám phá gọi hai lần, JSON hợp lệ/digest ổn định,
  năm claim đều bị chặn do model từ chối; ba claim còn lỗi hỗ trợ số.
- Truy xuất có mục không đúng chỉ tiêu và tin FPT Retail/FPT Shop/liên
  kết khác; chưa xác nhận đúng chủ thể của đáp án FPT. Không biến quote
  khớp thành semantic gold hoặc số đo độ chính xác của model.
- Hai run replay khớp, 218 hash bảo vệ giữ nguyên; không tải nguồn/giá,
  tạo nhãn người dùng hoặc database review thật. Model calls mới: 2.

Study: `outputs/agent-workflow-development/20261110T063947Z-02b3bf2b/`.
Strict: `outputs/agent-workflows/20261110T063947Z-91a272b3/`.
Khám phá: `outputs/agent-workflows/20261110T063958Z-7d0cafe1/`.

Git không chứa context/raw response/JSONL/run/log. Metadata nhỏ không
thay dependency corpus/catalog/registry/raw cần để replay. Chủ dự án
tự đồng bộ archive lên Drive.
[Hành vi và cách chạy](../../../docs/research/46-bounded-evidence-workflow.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

`semantic_support=not_assessed`, `prediction=ABSTAIN`, `research_result=false`,
`independent_gold=false`, `historical_availability_validated=false`.
Strict PiT cohort vẫn 0; chưa có graph/peer/technical/memory đầy đủ,
dự báo, lệnh, semantic accuracy hoặc ablation cuối.
