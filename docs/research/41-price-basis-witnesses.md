# 41 — Đối chiếu cơ sở giá bằng tài liệu tham chiếu

Ngày 09/11/2026. Protocol `price_basis_witness_diagnostic_v0.1` bổ sung
phép đối chiếu mốc giá trước khi đưa dữ liệu thật vào engine. KBS không
khớp hai giá tham chiếu chưa điều chỉnh do SSI nêu trong phụ lục điều
chỉnh chứng quyền FPT/HPG năm 2024. Kết quả là dấu hiệu bất đồng tại các
mốc đã chọn, chưa xác nhận toàn bộ recipe/factor hoặc giá đúng của mọi
phiên. Không sửa các snapshot hoặc protocol cũ.

## Nguồn và cách đọc

Đã tải trực tiếp bốn nguồn công khai của SSI bằng HTTPS có kiểm chứng
chỉ, không key/cookie/đăng nhập, redirect hoặc retry tự động:

- [Công bố FPT 12/06/2024](https://www.ssi.com.vn/quan-he-nha-dau-tu/cong-bo-thong-tin/chi-tiet/cong-bo-thong-tin-dieu-chinh-chung-quyen-10)
  liên kết [phụ lục CFPT2313](https://www.ssi.com.vn/upload/files/IR/20240612_CFPT2313_Cong_bo_thong_tin_dieu_chinh_chung_quyen.pdf).
- [Công bố HPG 23/05/2024](https://www.ssi.com.vn/quan-he-nha-dau-tu/cong-bo-thong-tin/chi-tiet/cong-bo-thong-tin-dieu-chinh-chung-quyen-8)
  liên kết [phụ lục CHPG2331](https://www.ssi.com.vn/upload/files/IR/20240523_CHPG2331_Cong_bo_thong_tin_dieu_chinh_chung_quyen.pdf).

Mỗi PDF có bốn trang dạng ảnh; đã render và đọc đủ tám trang. Trang 3
của mỗi PDF có mã cơ sở, ngày điều chỉnh, lý do và bảng giá tham chiếu
trước/sau điều chỉnh. Các trang còn lại giữ ngữ cảnh văn bản, công bố,
ký tên. Hai tài liệu do chính tổ chức phát hành chứng quyền công bố;
chúng chưa thay thế thông báo ex-date gốc của sở hoặc xác thực chữ ký.

Profile lưu SHA-256, trang và hai bbox chuẩn hóa 0–10.000 cho ngữ cảnh/
bảng. Phần chép số do trợ lý thực hiện, `independent_confirmation=false`.
Validator kiểm đúng raw/hash, PDF/page, bbox, mã chứng quyền/mã cơ sở và
liên kết PDF trong trang công bố. Nó không tự xác nhận ngữ nghĩa của số
trên ảnh hoặc biến curation thành gold độc lập. Ảnh preview lưu riêng,
giữ nguyên file set/seal của archive nguồn.

## Phép so và kết quả phát triển

Runner replay catalog mốc 40 và snapshot KBS mốc 34. Kiểm cùng window,
đơn vị VND, cùng snapshot gốc của audit quyền trong dependency catalog.
Ghép ngày điều chỉnh do SSI nêu với ex-date quan sát của provider, yêu
cầu một thành phần stock duy nhất và cash đúng lượng khai báo. Tỷ lệ
20:3 hoặc 10:1 được phân biệt với tỷ lệ chuyển đổi chứng quyền 10:1/6:1.
ESOP/phát hành khác trùng ngày hoặc thành phần trùng/thiếu/mâu thuẫn làm
pairing không đạt; không chọn lại một dòng thuận lợi.

Phép so sử dụng close của phiên đứng ngay trước ngày điều chỉnh trong
snapshot với giá tham chiếu chưa điều chỉnh của tài liệu. Nó có giả
định tham chiếu trước điều chỉnh tương ứng close trước đó và thứ tự
phiên quan sát đúng; lịch sàn/semantics này chưa được xác nhận độc lập.
Không so close ngày ex với giá tham chiếu đã điều chỉnh, vì giá thực tế
có thể biến động trong phiên. Thiếu ngày ex hoặc close trước nó thì
báo unavailable; không bịa một phiên hay lấy ngày sau.

| Mã | Ngày điều chỉnh SSI | Phiên KBS đứng trước | Tham chiếu chưa điều chỉnh SSI (VND) | Close KBS (VND) | KBS − tham chiếu (VND) |
|---|---|---|---:|---:|---:|
| FPT | 12/06/2024 | 11/06/2024 | 146.500 | 96.184 | −50.316 |
| HPG | 23/05/2024 | 22/05/2024 | 31.300 | 21.146 | −10.154 |

Cả hai có `selected_unadjusted_anchor_mismatch`. Điều này cho thấy
snapshot không khớp giả định giá gốc tại hai anchor được so. Chưa kết
luận nguyên nhân là riêng cổ tức, chia tách, đơn vị, lỗi vendor hoặc
recipe nào. Tỷ lệ KBS/anchor chỉ là quan sát tại một mốc, không phải
factor lịch sử được xác nhận; không đảo tỷ lệ để khôi phục toàn bộ
OHLCV. Trạng thái của snapshot vẫn `unknown`, metadata cũ không đổi.

Tài liệu FPT ghi tham chiếu sau điều chỉnh 126.500, cash 1.000 và tỷ lệ
cổ phiếu 20:3; HPG ghi 28.450 và tỷ lệ 10:1. Công thức chẩn đoán chỉ gồm
cash/stock `(P − cash) × old / (old + new)` cho lần lượt khoảng
126.521,739 và 28.454,545 trước rounding. Chênh lệch với con số tài liệu
được giữ trong kết quả; chưa gán quy tắc bước giá/rounding của sở hoặc
đặt tolerance để biến thành pass.

Thông tin phân phối của hai cặp đồng thuận catalog. Điều này hỗ trợ
đối soát sự kiện, không chứng minh ngày ex từ sở, lịch sử factor đầy đủ
hoặc đúng ngữ nghĩa của mọi trường. Bất đồng record date HPG với BCTC
vẫn được kế thừa; không tự giải quyết bằng số nguồn đồng thuận.

## Chạy và replay

```powershell
pwsh -NoProfile -File scripts/capture-price-witnesses.ps1
.\run.ps1 price-witness --build --sources-run 20261109T135020Z-5bbaec46 --market-run 20261102T145138Z-21243d88 --catalog-run 20261109T133917Z-8c3959de
.\run.ps1 price-witness --replay outputs/price-witness-audits/20261109T140052Z-fe3d5383
```

Capture cần mạng và PowerShell 7.2+, giới hạn 8 MiB mỗi nguồn và deadline
đọc. Cấu hình nguồn cố định host/path SSI; raw/hash, HTTP metadata, script,
plan và cả lỗi được lưu. Build/replay chạy offline, không gọi LLM. Build
cần các archive nguồn, KBS và catalog cùng toàn bộ dependency cũ của chúng.
`--profile` chỉ dùng khi build run mới, replay từ chối override.

Kết quả gồm JSON/CSV, profile nguyên byte, source snapshot, binding/seal.
Replay kiểm dependency và tái tính bằng code hiện tại, không thực thi
code archive. Hai nguồn có nội dung thay đổi phải tạo profile/version
mới, không reseal bản cũ để ép khớp. Không tự tạo lệnh, điều chỉnh giá,
cổ tức phải thu hoặc phiên bản dữ liệu được gắn nhãn verified.

Study: `outputs/price-witness-development/20261109T140049Z-e1c29476/`.
Run replay khớp; 157 hash bảo vệ giữ nguyên. 31 test mới đạt, gồm phép
tính tay, không dùng close ngày ex, thiếu/đúp session, ghép sự kiện sai,
đúng/không đúng anchor đều không promote, source/page/bbox, transport,
tamper/reseal và CLI. Kết quả toàn repository ghi ở
[validation](../../data/development/price-witness-v0.1/validation.json).
Frontend không đổi nên không chạy lại build/QA giao diện.

Git giữ code/config và metadata nhỏ; raw PDF/HTML/ảnh/CSV/run/test log
ở local, người dùng tự đồng bộ lên Drive. Xem
[data card](../../data/development/price-witness-v0.1/DATA_CARD.md).

Tiếp theo cần feed giá gốc hoặc tài liệu factor/revision kiểm chứng được,
nguồn ex-date của sở và lịch/giờ khả dụng theo thời gian, trước adapter
thực thi giá thật. Cohort PiT strict vẫn 0; chưa có lợi suất thị trường,
Q3/Q4, full hierarchy hoặc ablation cuối.
