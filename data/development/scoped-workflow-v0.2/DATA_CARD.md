# Scoped workflow retrieval development v0.2

Ngày 10/11/2026. Profile `scoped_workflow_retrieval_v0.2`, dùng bộ điều
phối `bounded_evidence_workflow_v0.1`. Đây là sửa lỗi truy xuất trên
development, không phải kết quả nghiên cứu hoặc ablation cuối.

- Chọn một PDF trong đúng issuer/kỳ/allowlist, tối đa 400 trang, theo
  metadata: dấu hiệu tiếng Việt trên tiêu đề, loại tài liệu và mã
  phiên bản. Không chọn theo đáp án, case ID hoặc locator trang.
- Truy xuất theo chỉ tiêu và tiêu đề năm; kiểm primary ticker, tên
  quan sát và nhãn dễ nhầm trước worker. Chỉ có profile FPT/HPG/VCB.
  Quy tắc tên do trợ lý soạn, chưa xác nhận độc lập hoặc đủ ngữ nghĩa.
- Pilot cuối giữ cùng câu hỏi FPT của v0.1. Strict từ chối trước model.
  Khám phá chọn PDF tiếng Việt 213 trang, lấy ba đoạn trang 151 có
  bảng kết quả kinh doanh hợp nhất; loại 10 ứng viên tin, giữ hai đoạn.
- Hai lượt sinh cuối có JSON hợp lệ/digest ổn định. Ba claim tài chính
  bị chặn vì câu nêu năm 2024 nhưng quote thiếu năm; hai claim tin bị
  chặn do model báo thiếu bằng chứng. Tổng hợp vẫn ABSTAIN, zero claim
  đạt. Không dùng kết quả này để công bố semantic accuracy.
- Hai run cuối replay khớp; hai run v0.1 cũng replay khớp. 237 hash bảo
  vệ giữ nguyên, không tạo nhãn người dùng hoặc database review thật.
  Không tải nguồn/giá ngoài. Tổng lượt sinh mới trong mốc: ba.
- Giữ riêng hai run chẩn đoán ban đầu: strict không gọi model, khám
  phá gặp 426 trang vượt ngân sách và sinh một lượt news. Các run này
  replay khớp với code ban đầu; code cuối từ chối khi phiên bản thay
  đổi. Raw, snapshot và log kiểm thử bị dừng được giữ ngoài Git.

Study cuối: `outputs/scoped-workflow-development/20261110T085303Z-95513b5e/`.
Strict: `outputs/scoped-agent-workflows/20261110T085303Z-aa100ff6/`.
Khám phá: `outputs/scoped-agent-workflows/20261110T085317Z-d503a4cc/`.
Study chẩn đoán: `outputs/scoped-workflow-development/20261110T084836Z-bf1b6a70/`.

Git chỉ chứa code/config/tài liệu chức năng và metadata nhỏ. Corpus,
raw PDF, context, generation, JSONL/run/log ở local, ngoài Git; chủ dự
án tự đồng bộ lên Drive. Metadata không thay các dependency để replay.

[Hành vi/cách chạy](../../../docs/research/47-scoped-workflow-retrieval.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

`semantic_support=not_assessed`, `prediction=ABSTAIN`,
`research_result=false`, `independent_gold=false`,
`historical_availability_validated=false`. Strict PiT cohort vẫn 0;
chưa có full hierarchy, technical/peer backend, adaptive search,
graph, memory, dự báo hoặc thực thi thị trường thật.
