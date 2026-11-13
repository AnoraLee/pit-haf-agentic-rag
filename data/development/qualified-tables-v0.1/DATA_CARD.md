# Trang bảng có phạm vi cùng trang — v0.1

Ngày 13/11/2026. Nhánh thử nghiệm chuẩn bị bằng chứng, chưa thay web
hoặc chạy model. Giữ 96 đầu vào/cutoff/PDF từ baseline readable;
không đọc đáp án/tham chiếu, không đổi raw hoặc chạy OCR.

| Đầu vào / mode | Có ô ứng viên | Có đoạn, thiếu ô | Không có đoạn | Chưa hỗ trợ |
|---|---:|---:|---:|---:|
| Câu gốc / hiện tại (24) | 6 | 0 | 0 | 18 |
| Thêm năm / hiện tại (24) | 9 | 15 | 0 | 0 |
| Câu gốc / strict (24) | 0 | 0 | 6 | 18 |
| Thêm năm / strict (24) | 0 | 0 | 24 | 0 |

Câu gốc tăng 4 lên 6 trường hợp có ô; dạng thêm năm tăng 7 lên 9.
HPG thêm income/revenue/assets, cash còn thiếu ô. VCB-assets hồi quy
từ bốn ô context xuống 0, được giữ nguyên trong báo cáo. Tổng context
23/31 cho hai dạng, trước đó 15/26; các dạng có thể trùng nguồn/ô.
Đây không phải tỷ lệ đúng, không cộng thành số fact duy nhất.

Numeric page gate yêu cầu header năm và tiêu đề báo cáo nêu phạm
vi hợp nhất/riêng lẻ trước cột năm trên cùng trang. Parser v0.10
chặn năm sidebar/ngày pháp lý tạo panel giả; loại riêng nhãn mã/số/
thuyết/minh nằm ngoài dải đơn vị. Không xóa chữ gốc, không bỏ USD/
thang triệu/tỷ không rõ, không đổi số hoặc suy năm đầu kỳ. Cell ID
và extractor mới, không giả là output v0.9.

Preparer giữ kiểm cutoff, issuer/kỳ, locator/geometry, review/conflict
và ngân sách ba đoạn/2.100 ký tự, ba trang, tám ô/3.000 ký tự. Không
kế thừa scope từ tên file/metadata/trang khác. Row nhiều dòng và
phần tiếp theo chưa được xác nhận ngữ nghĩa độc lập.

Replay tính lại source/page ranking, raw table và context. Trợ lý
đã kiểm ảnh năm vị trí của một ứng viên HPG; QA hình học không phải
annotation người hoặc human gold. Không tạo review DB thật.

Đạt 1.372 test phần mềm, gồm 31 test mới; lint đạt, không bỏ test.
Hai cảnh báo dependency TestClient. 306 artifact được bảo vệ giữ
nguyên. Nhánh có hồi quy nên chưa thay luồng web. Chưa là final
ablation với chi phí tính toán được đo bằng nhau.

generation_calls=0, selection_performed=false, verified_facts=[],
independent_gold=false, semantic_accuracy=null. Strict cohort vẫn
0 tại 31/12/2024 23:59:59 giờ Việt Nam; chưa có dự báo/backtest mới.

PDF gốc ở data/cache/evidence; bảng/locator, đoạn, ảnh QA và test
proof ở outputs local. Git chỉ chứa code/config và metadata nhỏ.
Manifest ghi đường dẫn/checksum; chủ dự án tự đồng bộ Drive.

Xem [policy, kết quả và hồi quy](../../../docs/research/53-qualified-table-pages.md).
