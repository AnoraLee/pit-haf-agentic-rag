# 57 — Chốt kiểm tra lựa chọn ô và giải thích từng câu

Ngày 15/11/2026. Một ô có locator và khớp chuỗi số vẫn có thể sai chỉ
tiêu. Batch trước còn cho thấy bảy trong tám câu nhiều ứng viên đổi ô
khi đảo thứ tự context. Nhánh này dùng kết quả đã lưu để ngăn những
lựa chọn đó được trình bày như bằng chứng đủ tin cậy. Nó không cải
thiện model bằng huấn luyện hoặc tự tạo đáp án tham chiếu.

```powershell
.\run.ps1 guarded-cell-review --build
.\run.ps1 guarded-cell-review --replay outputs/guarded-cell-reviews/<run-id>
```

## Đầu vào và các chốt kiểm tra

Profile ghim hash metadata của thí nghiệm thứ tự và policy mới.
Build/replay gọi lại chuỗi kiểm chứng nguồn: PDF gốc, chuẩn bị bảng,
context, request/response đã ghi và ba phép thử thứ tự. Không gọi LLM
mới, không sửa các archive cũ và không đọc đáp án tham chiếu.

1. So sánh theo `(version_id, cell_id)`, kiểm cả các trường bằng chứng
   ngoài mã hiển thị. Control phải khớp lần chọn trước, model digest
   phải ổn định; ba arm phải chọn cùng ô. Context một ô được ghi chưa
   thể kiểm tra thứ tự, không được tính thành một ca ổn định có thông tin.
2. Tái dựng parser v0.11 từ word boxes đã ràng buộc với nguồn. Gắn ô
   vào đúng panel bằng header, từ chỉ năm và bounding box của nhãn/giá
   trị. Chỉ dùng tiêu đề riêng của panel đó để phân loại báo cáo;
   tiêu đề của bảng bên cạnh không được dùng thay thế.
3. Nhận diện loại báo cáo câu hỏi cần: kết quả kinh doanh, cân đối/tình
   hình tài chính hoặc lưu chuyển tiền tệ. Tên báo cáo được hỏi trực
   tiếp ưu tiên hơn từ chỉ tiêu chung. Câu cần nhiều loại báo cáo hoặc
   không rõ phạm vi bị chặn theo policy development bảo thủ.
4. Kiểm liên quan giữa câu hỏi và nhãn bằng policy truy xuất đã ghim;
   phát hiện tổng tài sản nhưng chọn thành phần, dòng tiền hoạt động
   nhưng chọn dòng tiền cả năm, chỉ tiêu trung gian, nhãn bị cắt và
   câu hỏi cần cả tài sản lẫn nghĩa vụ nợ nhưng chỉ có một ô.

Các quy tắc dùng cụm từ tài chính chung, không có bảng đáp án theo mã
doanh nghiệp, case hoặc giá trị số. Những phép kiểm ngữ nghĩa này còn
hạn chế: chưa chứng minh đầy đủ năm so sánh, dấu, đơn vị, phạm vi hợp
nhất, quan hệ công ty con, kế hoạch/thực hiện hay đủ ý cho một câu trả
lời. Policy chưa khóa cho thực nghiệm cuối; không dùng kết quả development
để tuyên bố khả năng tổng quát trên holdout.

## Trạng thái đầu ra

| Trạng thái | Ý nghĩa |
|---|---|
| `candidate_checks_passed_needs_review` | Qua các kiểm tra hiện có; vẫn cần đối chiếu nguồn độc lập |
| `blocked_candidate_checks` | Giữ nguyên ô model đã chọn cùng lý do chặn để kiểm tra lại |
| `no_prepared_candidates` | Chưa có context đủ điều kiện; không giả lập một lượt chọn |

`review_candidates` chỉ giữ ô qua kiểm tra. Ô bị chặn được lưu riêng
trong `blocked_candidate`, không bị xóa khỏi lịch sử. Tất cả trạng
thái giữ `verified_facts=[]`, `prediction=ABSTAIN`,
`independent_gold=false` và `semantic_accuracy=null`. Không tạo hoặc
điền review DB thật.

Một ứng viên qua kiểm tra không phải một đáp án đúng. Ngược lại,
chặn trường hợp chỉ có một ô là quyết định bảo thủ vì thiếu phép thử,
không phải bằng chứng rằng giá trị của ô chắc chắn sai. Chốt này xử
lý quyền sử dụng lựa chọn, chưa sửa nguyên nhân model nhạy thứ tự.

## Màn hình và API chỉ đọc

Mở tab **Phân tích**, mục **Kiểm tra độ tin cậy của ô được chọn**.
Người dùng xem đủ câu hỏi, lọc FPT/HPG/VCB, chuyển hiện tại/PiT strict,
chọn từng câu và xem nhãn, số, đơn vị, năm, phạm vi, trang, tiêu đề
vùng bảng cùng lý do chặn. Liên kết PDF sử dụng endpoint tài liệu đã
lưu, không tải nguồn mới.

- `GET /api/research/cell-reliability`: báo cáo được đăng ký và tình
  trạng archive có sẵn trên máy.
- `GET /api/research/cell-reliability/{run_id}`: nội dung báo cáo sau
  khi kiểm seal đăng ký, file hashes, code/config/policy binding.

Mở màn hình không chạy lại raw PDF hoặc model. Cờ
`source_replay_performed_now=false` phân biệt thao tác xem bản lưu với
CLI build/replay đầy đủ. Chỉ báo cáo có seal được ghim trong metadata
phát hành mới hiển thị; archive tùy ý hoặc tự reseal bị từ chối. Khi
thiếu archive trên máy mới, giao diện thông báo chưa có báo cáo thay
vì ngầm tạo một kết quả thay thế. Lỗi toàn vẹn trả thông báo chung,
không đưa đường dẫn nội bộ trong exception ra trình duyệt.

## Bản ghi kiểm chứng

Kết quả thực chạy, đếm từng trạng thái, checksum, kiểm thử và giới hạn
được lưu tại [data card](../../data/development/guarded-review-v0.1/DATA_CARD.md)
và metadata cùng thư mục. Git giữ code/config, tài liệu và metadata nhỏ;
PDF, context, response, run và log ở local. Chủ dự án tự đồng bộ bản
dữ liệu lên Drive. Báo cáo này chưa là final ablation, đánh giá ngữ
nghĩa độc lập hoặc kiểm chứng loại bỏ toàn bộ leakage.

## Sửa kiểm thử chéo hệ điều hành — 16/11/2026

Lượt CI của commit `2afe1c2` đạt 1.494 test và thất bại một test sửa lý
do chặn. Test dùng thư mục đầu tiên từ `Path.glob`; trên Linux thư mục
đó thuộc case có danh sách lý do rỗng, nên gán lại `[]` không tạo thay
đổi và replay chấp nhận đúng bản lưu. Test đã được sửa để chọn theo
trạng thái `blocked_candidate_checks`, xác nhận lý do ban đầu không
rỗng và kiểm file hashes thật sự thay đổi trước khi reseal/replay.
Không bỏ test hoặc sửa logic production để chấp nhận dữ liệu bị đổi.
Metadata và proof ngày 15/11 được giữ nguyên như bản ghi lịch sử của
lượt phát triển local; không ghi đè chúng thành kết quả CI đã đạt.
