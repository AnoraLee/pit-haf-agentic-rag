# 43 — Hồ sơ bất đồng giá và đối chiếu nguồn bổ sung

Ngày 09/11/2026. Protocol `price_conflict_diagnostic_v0.1` điều tra 82
giá trị bất đồng ở [mốc 42](42-dual-trade-price-audit.md). Đã bổ sung
47 dòng lịch sử CafeF và tạo hồ sơ cho đủ 82 trường hợp, với 146 ngữ
cảnh theo vendor/phiên. Ba bất đồng OHLCV được CafeF đồng thuận phía
VNDIRECT. Phép tính nội bộ phát hiện 64/67 tham chiếu SSI đang bất đồng
không khớp `closeRaw − priceChanged`; VNDIRECT khớp cả 67. Chưa xác
nhận nguyên nhân hoặc chọn nguồn chuẩn; cả 82 hồ sơ vẫn unresolved.

## Nguồn bổ sung và kết quả đối chiếu

[Trang lịch sử CafeF](https://cafef.vn/du-lieu/lich-su-giao-dich-fpt-1.chn)
hiển thị đơn vị giá nghìn VNĐ, phân biệt đóng cửa/điều chỉnh, OHLC,
khối lượng khớp lệnh và thỏa thuận. HTML/template lưu cùng raw/hash,
không thực thi JavaScript. Ánh xạ `GiaMoCua/GiaCaoNhat/GiaThapNhat/
GiaDongCua` nhân 1.000 sang VND; `GiaDieuChinh` lưu riêng.
`KhoiLuongKhopLenh` giữ số cổ phiếu nguyên, không cộng `KLThoaThuan`.

Capture chính thức gồm trang nhãn trường và ba truy vấn công khai:

- [FPT tháng 4/2021](https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/PriceHistory.ashx?ExchangeType=HOSE&Symbol=FPT&StartDate=04%2F01%2F2021&EndDate=04%2F30%2F2021&PageIndex=1&PageSize=40): 20 dòng.
- [HPG tháng 4/2021](https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/PriceHistory.ashx?ExchangeType=HOSE&Symbol=HPG&StartDate=04%2F01%2F2021&EndDate=04%2F30%2F2021&PageIndex=1&PageSize=40): 20 dòng.
- [FPT 01–09/07/2021](https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/PriceHistory.ashx?ExchangeType=HOSE&Symbol=FPT&StartDate=07%2F01%2F2021&EndDate=07%2F09%2F2021&PageIndex=1&PageSize=40): 7 dòng.

Mỗi query có cửa sổ tối đa 31 ngày, `ExchangeType=HOSE`, page 1/size 40;
validator yêu cầu TotalCount nguyên, không quá 40 và bằng số dòng nhận,
đúng mã/ngày, không trùng hoặc ngoài window. Không tự tải tiếp khi vượt
budget. Chỉ so nguồn bổ sung khi nhãn đơn vị/template hợp lệ và OHLC
của dòng hỗ trợ đúng thứ tự. Trường tham chiếu/trần/sàn không có trong
response này nên không suy từ giá điều chỉnh, mức thay đổi dạng text
hoặc quy tắc biên độ giả định để bổ sung 79 ô còn lại.

| Mã / ngày | Trường | SSI | VNDIRECT | CafeF | Trạng thái |
|---|---|---:|---:|---:|---|
| FPT 16/04/2021 | Open (VND) | 81.000 | 79.800 | 79.800 | Đồng thuận VNDIRECT; chưa giải quyết |
| HPG 16/04/2021 | Open (VND) | 53.500 | 54.100 | 54.100 | Đồng thuận VNDIRECT; chưa giải quyết |
| FPT 05/07/2021 | Khối lượng khớp (cổ phiếu) | 2.961.100 | 2.934.200 | 2.934.200 | Đồng thuận VNDIRECT; chưa giải quyết |

Đây là ba feed công bố, chưa chứng minh upstream độc lập hoặc xác thực
với dữ liệu gốc của sở. Hai nguồn đồng thuận không tự tạo gold hay cho
phép chọn vendor theo đa số. Giá thỏa thuận/điều chỉnh không được dùng
thay trường cần so.

Bốn request chính thức đều HTTP 200, không lỗi transport/schema; sáu
request khảo sát trước đó cũng được giữ nguyên. Hai query khảo sát
ngày 16/04 không có tham số HOSE trả mảng trống; các query tháng có
HOSE tìm thấy dòng cần so. Cả phạm vi ngày và tham số đều thay đổi,
chưa cô lập nguyên nhân phản hồi trống. Không ghi đè phản hồi cũ.
Capture HTTPS kiểm chứng chỉ mặc định, không key/cookie/redirect/retry,
giới hạn body/deadline. Các schema này là quan sát khi phát triển,
không là cam kết API ổn định của nhà cung cấp.

## Chẩn đoán nội bộ và ngữ cảnh thời gian

Runner replay toàn bộ audit giá mốc 42 và dependency cũ. Với mỗi phiên
có bất đồng, đọc đúng raw qua `source_page/source_row` đã ghim, lưu ID
nguồn và SHA-256. Ngữ cảnh chứa close, tham chiếu, mức thay đổi do chính
vendor báo, close một/hai phiên quan sát trước, và phép kiểm OHLC nằm
trong trần/sàn được báo. Có 73 phiên theo mã × hai vendor = 146 ngữ cảnh.
Không thêm phiên tương lai hay suy lịch HOSE từ thứ tự dòng.

Phép tính chẩn đoán là `implied_reference = close − reported_change`,
với `priceChanged` SSI tính VND, `change` VNDIRECT nhân 1.000. Trong 67
trường hợp tham chiếu bất đồng, 64 giá SSI không thỏa quan hệ này,
VNDIRECT có 0. Ví dụ VCB 12/09/2023 có close 89.900, change +1.400,
suy ra 88.500; SSI `refPrice=89.500`, VNDIRECT `basicPrice=88.500`.

Đây là bất đồng đại số dưới giả định semantics của trường, chưa chứng
minh công thức tham chiếu của sở hoặc xác định lỗi lag/revision ở SSI.
Close phiên trước có thể khác tham chiếu hợp lệ khi có quyền; trùng
close hai phiên trước cũng không tự chứng minh một bug. Mọi giá được
báo giữ nguyên; giá suy ra chỉ nằm trong chẩn đoán, không sửa input.

Mỗi `case_id` cố định theo mã/ngày/trường giữ cả hai giá trị, liên kết
ngữ cảnh và provenance nguồn bổ sung nếu có. `support_status` phân biệt
đồng thuận SSI/VNDIRECT/không bên nào, không khả dụng hoặc không có
trường để so; `resolution_status` luôn unresolved trong protocol này.
Lỗi nguồn/nhãn/JSON giữ lại, không biến response trống hoặc thiếu nhãn
thành xác nhận. Các kiểm tra này không phải đánh giá semantic accuracy
của LLM hoặc kết quả dự báo tài chính.

## Chạy và kiểm chứng

```powershell
pwsh -NoProfile -File scripts/capture-price-conflicts.ps1
.\run.ps1 price-conflicts --build --sources-run 20261109T144950Z-cf522c6e --trade-run 20261109T143055Z-8e5973b6
.\run.ps1 price-conflicts --replay outputs/price-conflict-audits/20261109T145713Z-d675b028
```

Capture cần PowerShell 7.2+ và mạng. Build/replay offline xuất JSON,
`cases.csv`, `contexts.csv`, code snapshot, binding và seal; kiểm lại
nguồn/dependency/tái tính từng output, không thực thi code archive.
Manifest build ghi 0 download chỉ cho bước offline, không phủ nhận 4
request chính thức và 6 khảo sát của mốc này. Không gọi LLM/cài package.

Study `outputs/price-conflict-development/20261109T145707Z-03b1dfa4/`
là điều tra nguồn/phép tính sau quan sát, không preregistered holdout.
180 hash bảo vệ giữ nguyên, không tạo database review thật. 37 kiểm
thử mới gồm đơn vị/raw-adjusted, query/row budget, thiếu nhãn/nguồn,
trùng/ngoài ngày, số học, đồng thuận không tự giải quyết, tamper/reseal,
dependency replay và CLI. Kết quả toàn repository trong
[validation](../../data/development/price-conflicts-v0.1/validation.json).
Frontend không thay đổi nên không chạy lại build/QA giao diện.

Git giữ code/config/tài liệu và metadata nhỏ; raw HTML/JSON/CSV/run/log
ở local, chủ dự án tự đồng bộ Drive. Metadata không thay toàn bộ
dependency để replay. Xem [data card](../../data/development/price-conflicts-v0.1/DATA_CARD.md).

Bước tiếp theo xác minh semantics/revision và nguồn gốc của dữ liệu
đang tranh chấp, rồi xác lập chính sách chọn feed cho adapter mới có
điều kiện sử dụng rõ ràng. Snapshot KBS và audit mốc 42 không đổi.
Chưa có đủ nguồn ex-date/lịch/giờ tài sản về cho backtest thực thi thật;
strict PiT cohort vẫn 0, chưa có lợi suất thị trường hoặc ablation cuối.
