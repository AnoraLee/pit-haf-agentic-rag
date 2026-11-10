# 45 — Tách phí môi giới và thuế chuyển nhượng

Ngày 10/11/2026. Protocol `execution_cost_components_v0.1` bổ sung bộ
tính các khoản phí/thuế có nguồn và kiểm tra phạm vi. Phí môi giới, thuế
bán và tiền vào/ra trước các khoản chưa mô hình hóa được lưu riêng.
Không sửa engine giả lập cũ hoặc coi các khoản này là tổng chi phí đầy
đủ của một backtest thị trường.

## Nguồn, phạm vi và giả định

- [Thông báo SSI 06/09/2021](https://www.ssi.com.vn/tin-tuc/tin-tuc-su-kien-ssi/%5Btcbc%5D-ctcp-chung-khoan-ssi-ra-mat-goi-phi-giao-dich-moi-hap-dan)
  công bố gói phí 0,15% cho nhóm khách hàng mở mới, đầu tư chủ động trên
  thị trường cơ sở, triển khai từ 06/09/2021. Không gán gói này cho mọi
  tài khoản hoặc suy ngược cho ngày trước khi ra mắt.
- [Giải đáp thuế trên Cổng Chính phủ 05/04/2023](https://chinhsachonline.chinhphu.vn/chuyen-nhuong-co-phieu-nop-thue-the-nao-67689.htm)
  dẫn quy định thuế chuyển nhượng chứng khoán cá nhân 0,1% trên giá
  chuyển nhượng từng lần. Phần trả lời cũng phân biệt thu nhập từ cổ tức
  bằng cổ phiếu và nghĩa vụ khi chuyển nhượng cổ phiếu cùng loại.

Hai HTML được tải qua HTTPS kiểm chứng chỉ mặc định, không key/cookie,
redirect/retry, có giới hạn body/deadline. Plan, script, raw và metadata
được ghim bằng SHA-256. Profile lưu thêm hash văn bản chuẩn hóa cùng
offset/token cho ngày, đối tượng, hai tỷ lệ và ngữ cảnh cổ tức. Kiểm
hash/locator bảo đảm truy nguyên, không là xác nhận pháp lý hoặc gold
ngữ nghĩa độc lập; curation do trợ lý thực hiện.

0,15% được ánh xạ thành 15 bps và 0,1% thành 10 bps. Profile chọn giả
định tài khoản mới SSI tự giao dịch, áp dụng phí đối xứng theo từng
fill giả định và tính Decimal không làm tròn. Chưa có sao kê broker,
quy tắc làm tròn hoặc xác nhận mức phí thực tế của chủ dự án.

Chỉ **ngày chẩn đoán 06/09/2021** được chọn để tính. Giới hạn một ngày
là cửa sổ phát triển do đề tài đặt, không tuyên bố gói phí chấm dứt hôm
đó. Nguồn ra mắt chưa xác nhận tính liên tục hay sửa đổi đến hết 2024;
ngoài ngày đã ghim thì trả blocked thay vì tự kéo dài mức phí.

Nguồn thuế công bố năm 2023 và raw tải năm 2026 là bằng chứng hồi cứu,
không phải dữ liệu known-at năm 2021. Mốc này chưa kiểm toàn bộ sửa đổi
văn bản hoặc lịch sử pháp lý của giai đoạn nghiên cứu.

## Phép tính và kiểm tra phạm vi

Với giá giả định `P`, số lượng khớp giả định `q`, giá trị `N=P×q`:

- Phí môi giới: `N × 15 / 10.000` cho cả buy/sell theo profile chẩn đoán.
- Thuế chuyển nhượng được mô hình hóa: sell là `N × 10 / 10.000`, buy là 0.
- Tiền trước các khoản chưa mô hình hóa: buy là `−(N+phí)`, sell là
  `N−phí−thuế`.

Ví dụ tính tay với N=1.500.000 VND: phí 2.250, thuế bán 1.500;
buy −1.502.250 và sell +1.496.250 VND trước các khoản chưa mô hình hóa.
Tính theo số lượng khớp được cung cấp, không tính trên số lượng đặt
ban đầu. Fill bằng 0 có các khoản đã mô hình hóa bằng 0. Giá trị lẻ được
giữ nguyên; chưa áp dụng làm tròn số tiền theo sao kê.

Probe phải khai báo cả nguồn gốc cổ phiếu và trạng thái nghĩa vụ cổ
tức (`none_assumed`, `present`, `unknown`). Sell có nguồn gốc cổ tức,
hoặc còn/chưa rõ nghĩa vụ cổ tức, đều bị chặn. Điều này bao gồm lô mua
thường nhưng tài khoản còn nghĩa vụ từ cổ phiếu cùng loại. Chưa tính
thuế thu nhập từ cổ tức hoặc tự suy nghĩa vụ chỉ từ nhãn lô bán.

Ngày ngoài phạm vi, dòng giá cách ly hoặc nghĩa vụ chưa xử lý trả các
khoản tiền bằng `null` và giữ lý do blocked. Không dùng số 0 để biểu
diễn chi phí chưa biết. Trường `all_in_cost` luôn null, kể cả probe có
phép tính hợp lệ: chưa xác nhận slippage, phí sở đã nằm trong phí môi
giới hay chưa, các thuế/phí khác, tick/lot và quy tắc thực thi.

## Probe trên panel quan sát

Đầu vào là [panel mốc 44](44-observed-price-panel.md), dùng open đã ghim
làm giá cho phép tính giả định; không gọi đó là một fill thực tế.
Các số lượng 100 hoặc 0 là tham số probe, chưa xác nhận lot/tick.

| Probe ngày 06/09/2021 | Giá trị giả định (VND) | Phí | Thuế bán | Tiền trước khoản chưa mô hình hóa |
|---|---:|---:|---:|---:|
| FPT buy 100 | 9.240.000 | 13.860 | 0 | −9.253.860 |
| FPT sell 100 | 9.240.000 | 13.860 | 9.240 | 9.216.900 |
| HPG buy 100 | 4.950.000 | 7.425 | 0 | −4.957.425 |
| VCB sell 100 | 9.940.000 | 14.910 | 9.940 | 9.915.150 |
| FPT buy 0 | 0 | 0 | 0 | 0 |

11 probe gồm năm phép tính trên và sáu trường hợp blocked: trước ngày
ra mắt (01/09/2021), sau ngày chẩn đoán (07/09/2021), bán nguồn gốc cổ
tức, bán lô thường còn nghĩa vụ cổ tức, bán lô thường chưa rõ nghĩa vụ,
và open FPT 16/04/2021 cách ly/ngoài phạm vi. Không cộng các probe độc
lập thành lợi suất hoặc tổng phí của một danh mục.

## Chạy và kiểm chứng

```powershell
pwsh -NoProfile -File scripts/capture-execution-costs.ps1
.\run.ps1 execution-costs --build --sources-run 20261110T053316Z-9b903a41 --panel-run 20261109T152239Z-ae196c1a
.\run.ps1 execution-costs --replay outputs/execution-cost-audits/20261110T054804Z-08800c97
```

Capture cần PowerShell 7.2+ và mạng. Build/replay offline cần cả archive
nguồn và toàn bộ dependency của panel. `--profile` chỉ cho build mới;
replay dùng profile/nguồn đã lưu và từ chối override. Output gồm JSON,
`quotes.csv`, profile nguyên byte, code snapshot, binding và seal; kiểm
nguồn/locator và tái tính output, không thực thi code archive.

Study: `outputs/execution-cost-development/20261110T054755Z-d34a6b38/`.
Toàn repository đạt 1.124 test, gồm 43 test mới; lint và replay đạt.
198 hash bảo vệ giữ nguyên. Có hai request nguồn chính thức thành công,
không tải giá/gọi LLM/cài package hoặc tạo database review thật. Các
case cũ và cổng thực thi của panel giữ nguyên. Lượt kiểm thử phát triển
trước bổ sung trạng thái nghĩa vụ cổ tức được ngắt và giữ log; lượt cuối
chạy lại toàn bộ, không loại test. Xem
[validation](../../data/development/execution-costs-v0.1/validation.json).

Git giữ code/config/tài liệu và metadata nhỏ; HTML/CSV/run/JUnit/log
ở local, chủ dự án tự đồng bộ Drive. Xem
[data card](../../data/development/execution-costs-v0.1/DATA_CARD.md).

Đã có thành phần số học phí/thuế để tiếp tục tích hợp. Điều kiện chi phí
thực thi đầy đủ vẫn chưa đạt: cần lịch sử biểu phí, tài khoản giả định
được khóa, xử lý nghĩa vụ cổ tức, rounding/slippage và các quy tắc giao
dịch. Strict PiT cohort vẫn 0, chưa có lệnh hoặc lợi suất thị trường.
