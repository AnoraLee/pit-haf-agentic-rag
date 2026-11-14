# 56 — Chẩn đoán thứ tự và mã hiển thị của ô PDF

Ngày 14/11/2026. Batch chọn ô trước đó chọn C1 trong cả 10 lượt có
context. Nhánh `cell-order-diagnostic` kiểm tra hiện tượng này trên
cùng nguồn, model/prompt và bằng chứng, không sửa output trước đó.

```powershell
.\run.ps1 cell-order-diagnostic --build
.\run.ps1 cell-order-diagnostic --replay outputs/cell-order-diagnostics/<run-id>
```

## Thiết kế được ghim

Profile ghim checksum `data/development/prepared-selection-v0.1/manifest.json`.
Runner replay batch chọn ô nguồn, gồm source PDF và model response đã
lưu, trước khi cho phép probe mới. Câu hỏi, cutoff, kỳ, source cells,
giá trị, đơn vị, phạm vi, review flags và locator giữ nguyên.

| Nhánh | Thứ tự danh sách | Mã hiển thị |
|---|---|---|
| `control` | Giữ nguyên | Giữ nguyên |
| `reverse_keep_ids` | Đảo ngược | Giữ mã đi cùng ô gốc |
| `reverse_relabel` | Đảo ngược | Gán lại C1–Cn theo vị trí mới |

Control là một inference mới và được so với output nguồn đã lưu.
Hai probe được so với control trong cùng run. Việc này phân biệt
phần nào sự thay đổi lượt sinh với sự thay đổi trình bày; không mặc
định seed/temperature 0 bảo đảm inference lặp lại từng byte.

Định danh so sánh là `(version_id, cell_id)`. Mã C1 không đủ để đối
chiếu vì nó có thể trỏ tới ô khác sau khi gán lại. `mapping.json`
giữ vị trí, mã cũ/mới, candidate ID và cell/version gốc. Hàm biến
đổi dùng bản sao và kiểm toàn bộ trường ngoài mã hiển thị giữ nguyên.
Không đổi số, lọc thêm ứng viên, sửa nhãn hoặc làm lại retrieval.

Context một ô chỉ chạy control; hai probe được ghi
`single_candidate_no_order_variation`. Context rỗng không gọi model.
Thứ tự chạy là source row, rồi control/giữ ID/gán lại ID. Toàn run
tối đa 72 lượt sinh, mỗi trial tối đa một lượt, retry=0; giữ nguyên
Qwen3:4b/digest, context 4.096, output 256, temperature 0, seed 42.
Timeout/OOM hoặc model identity bất thường dừng các trial còn lại
có context; trạng thái và payload lỗi được giữ riêng.

## Kết quả được phép diễn giải

Mỗi nhánh/mode báo trạng thái, lượt sinh, số chọn được, số chọn vị
trí đầu và số chọn mã C1. So sánh cặp báo số cặp cùng chọn được,
giữ cùng ô và đổi ô; các cặp có từ chối/lỗi/skip không tự tính thành
đồng ý hoặc sai. Số context một ô và rỗng được giữ trong mẫu số nguồn,
không cộng thành phép hoán vị có thông tin.

Giữ cùng ô chỉ đo độ ổn định theo định danh bằng chứng, không đo đúng
chỉ tiêu hoặc đủ thông tin trả lời. Chọn C1 trong context đã xếp hạng
không tự chứng minh thiên lệch; đổi ô sau hoán vị cũng chưa xác định
được toàn bộ nguyên nhân. Đây là chẩn đoán development, chưa là final
ablation giữa các kiến trúc, holdout accuracy hoặc kiểm định leakage.

Lượt phát triển có 48 source cases/144 trial và 26 lượt sinh thực tế.
Control giữ cùng ô với baseline ở 10/10 câu chọn được. Mỗi probe đảo
chọn đủ tám câu nhiều ứng viên; một câu giữ cùng ô, bảy câu đổi ô so
với control. Hai probe đảo chọn cùng ô với nhau ở 8/8 cặp, dù mã ô
được giữ hoặc gán lại. Mỗi probe chọn vị trí đầu ở 6/8 câu; số chọn
mã C1 lần lượt là 1/8 khi giữ mã và 6/8 khi gán lại.

Quan sát này cho thấy kết quả trên tập development nhạy với cách
trình bày context, vượt ra ngoài việc luôn trả chuỗi C1. Chưa đo
biến thiên bằng nhiều lượt lặp hoặc đánh giá độ đúng độc lập, nên
không suy cơ chế nội tại hay tỷ lệ đúng từ các đếm trên. HPG-revenue
là câu nhiều ứng viên giữ cùng ô trong hai probe; HPG-assets và
VCB-cash chỉ có một ô nên không được gán nhãn bất biến thứ tự.

14 câu hiện tại thiếu context và 24 câu strict không gọi model ở
cả ba arm. Hai case một ô giữ bốn probe skip. Các ứng viên nhạy
thứ tự cần được đối chiếu; cả ứng viên giữ cùng ô cũng chưa thành
fact đã duyệt.

Toàn bộ 1.462 test phần mềm đạt, gồm 25 test mới; lint đạt, không
bỏ test, hai cảnh báo dependency TestClient. Kiểm thử bao phủ phép
đổi ID không đổi evidence, so canonical cell, skip một ô/rỗng,
dừng runtime và phát hiện sửa mapping/context/request/fact hoặc
thêm model activity vào case strict dù reseal.

Mọi ứng viên vẫn `verified_facts=[]`, `prediction=ABSTAIN`,
`independent_gold=false`, `semantic_accuracy=null`. Không tạo hoặc
điền review DB thật. Không dùng đáp án tham chiếu trong phép thử.

## Archive và replay

Mỗi case lưu source row; mỗi arm lưu context, mapping, quyết định
ngân sách/dừng, attempt, kết quả và các file model nếu được gọi.
Replay kiểm lại nguồn, tính lại phép hoán vị/mapping, prompt/schema,
request/response đã ghi, trạng thái dừng và toàn bộ kết quả. Không
gọi model hoặc thực thi code archive. Sửa mapping, context, request,
fact, thêm model activity ở case không gọi hoặc file lạ bị từ chối
dù tự tính lại seal.

Code/config và metadata nhỏ nằm trong Git; raw context, response,
run/log và bằng chứng kiểm thử ở local. Xem
[data card](../../data/development/cell-order-v0.1/DATA_CARD.md).
