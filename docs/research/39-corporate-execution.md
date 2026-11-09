# 39 — Tích hợp cổ tức và cổ phiếu thưởng vào thực thi giả lập

Ngày 09/11/2026. Protocol `synthetic_corporate_execution_v0.1` nối
`CorporateLedger` của mốc 38 vào động cơ next-open có thanh toán theo
timestamp. Quyền phải thu đi vào NAV; receipt cập nhật sổ tiền và vị thế.
Các protocol cũ giữ nguyên mã nguồn, cấu hình và artifact. Đây là kiểm
chứng kế toán trên kịch bản tự tạo, chưa có kết quả đầu tư hoặc giá thật.

## Thứ tự sự kiện và lượng được hưởng

Tại mỗi phiên: giải phóng tài sản đến hạn mở cửa → ghi nhận quyền của
phiên → áp receipt đến hạn ngay lúc đó → thực hiện lệnh bán rồi mua.
Lượng được hưởng là tổng cổ phiếu đang nắm giữ trước các lệnh mở cửa,
bao gồm giao dịch mua các phiên trước còn chờ thanh toán. Mua tại mở
cửa ngày quyền không được hưởng; người bán tại mở cửa ngày quyền vẫn
giữ quyền đã ghi nhận. Lệnh mua chưa khớp không tạo quyền.

Đây là giả định tường minh `trade_inventory_before_ex_open_orders`,
không là xác nhận số dư đăng ký hưởng quyền theo quy định thực tế.
Action phải nằm đúng timestamp mở cửa của một phiên đã khai báo,
đúng symbol, có ID duy nhất và thứ tự thời gian. Chặn quyền cổ phiếu
chồng lấn của cùng mã khi quyền trước còn chờ về; không tự suy chuỗi
quyền hoặc quan hệ giữa các lần phát hành. Cash-only có thể chồng lấn.

Các receipt mới được ghép theo thời điểm với thanh toán giao dịch.
Chúng chỉ được áp một lần dù engine kiểm tra nhiều checkpoint. Tiền
ghi có tăng available cash; cổ phiếu về tạo lot đã khả dụng. Ghi cả giờ
khả dụng thực tế được khai báo và checkpoint engine quan sát. Tài sản
về sau mở cửa không được dùng cho lệnh mở cửa đó. Snapshot đóng cửa
giữ nguyên khi receipt đến sau close nhưng trước decision.

## NAV, target và làm tròn

NAV cuối phiên gồm tiền dùng được, tiền bán chờ thanh toán, giá trị cổ
phiếu đã mua và quyền phải thu. Tiền cổ tức tính ròng sau thuế giả lập;
cổ phiếu chờ về định giá bằng close hiện tại. Khi tính chênh lệch target,
engine dùng tổng cổ phiếu nắm giữ và cổ phiếu thưởng còn chờ về, tránh
mua bổ sung vì bỏ sót exposure. Các chuyển giao sau close được cập nhật
trước khi tính lượng nắm giữ tại decision, không cộng quyền hai lần.

Lượng đặt lệnh và giới hạn bán khả dụng đều làm tròn xuống theo lô.
Phần cổ phiếu lẻ sau phát hành tiếp tục nằm trong danh mục và NAV;
phiên bản này chưa có giao dịch lô lẻ. Phần quyền dưới một cổ phiếu bị
hủy theo policy giả lập, không nhận tiền bù. Thuế cổ tức tách khỏi phí
giao dịch. Decimal dùng context 50 chữ số, chưa làm tròn theo tiền tệ,
bước giá hoặc hóa đơn môi giới.

Lệnh chốt lượng tại decision phiên trước, khớp tại next open; không tự
nhân/chia lượng lệnh khi qua ngày quyền. Không retry lệnh chưa khớp,
tự phát lệnh khi cổ phiếu về hoặc buộc thanh lý cuối kỳ. Đây là policy
phát triển cần khóa/đánh giá trước khi sử dụng cho chiến lược thật.
Không hỗ trợ split, rights issue hoặc cash-in-lieu. Giá được khai báo
`synthetic_unadjusted_marks`; schema không nhận trạng thái giá unknown,
chuỗi total-return hoặc tự chuyển book sự kiện thật thành instruction.

## Phép tính tay và các lượt phát triển

Fixture dùng một mã `SYN_A`, sáu phiên tự tạo, tiền ban đầu 2.320,
lot size 1 và phí/slippage/thuế bằng 0. Các con số này phục vụ kiểm tra,
không đại diện quy tắc hoặc giá Việt Nam. Mua 20 cổ phiếu giá 116 rồi
nhận 1 đơn vị tiền/cổ phiếu cùng tỷ lệ 20:3. Giá sau quyền là 100:
`20 × 116 = 20 × 100 + 3 × 100 + 20 = 2320`.

| Mốc trong fixture manual | Diễn biến | Tài sản cuối phiên |
|---|---|---|
| 02/01/2024 | Phát target mua, khớp vào phiên kế tiếp | 2.320 tiền |
| 03/01 | Mua 20 giá 116, cổ phiếu chưa thanh toán | 20 cổ phiếu |
| 04/01, mở cửa | Ghi quyền từ 20 cổ phiếu, đều chưa thanh toán | 20 cổ phiếu + 20 tiền/3 cổ phiếu chờ về |
| 05/01 | Lệnh bán bị chặn lúc mở cửa; cổ phiếu mua và 20 tiền về lúc 13h | 20 cổ phiếu + 20 tiền + 3 cổ phiếu chờ về |
| 08/01, mở cửa | 3 cổ phiếu thưởng về; bán 23 giá 100 | 20 tiền + 2.300 tiền bán chờ về |
| 09/01, hết mẫu | Giữ tiền bán chờ ngày 10/01 | Như trên; không ép tài sản về sớm |

Cả sáu close có NAV 2.320. Manual có một lệnh bán không khớp do cổ
phiếu chưa khả dụng; lệnh bán tiếp theo đến từ target mới. Q0 và Q1
mỗi hai phiên giữ 23 cổ phiếu cùng 20 tiền sau nhận quyền, không mua
trùng phần stock exposure. Ba lượt đều replay khớp JSON và mọi CSV.
Đây là kiểm bảo toàn tài sản trong fixture, không là so sánh lợi suất.

Study: `outputs/corporate-execution-development/20261109T131723Z-e6466610/`.

| Policy chẩn đoán | Run trong `outputs/backtest-corporate-synthetic/` |
|---|---|
| manual | `20261109T131723Z-f5eb144a` |
| Q0 | `20261109T131724Z-6add0324` |
| Q1, mỗi 2 phiên | `20261109T131724Z-11560694` |

Plan ghi trước các lượt chạy fixture; fixture do trợ lý xây dựng trong
phát triển, không phải preregistered holdout hoặc gold độc lập. Đã replay
tám run cũ (hai component quyền, ba timed, ba engine ban đầu); 136 hash
bảo vệ giữ nguyên. Không tạo review DB thật, tải giá hoặc gọi LLM mới.
40 test mới cùng nhóm liên quan đạt 136 test. Kết quả toàn bộ bộ kiểm thử
ghi tại [validation](../../data/development/corporate-execution-v0.1/validation.json).
Frontend không đổi nên không chạy lại build/QA giao diện.

## Chạy và lưu trữ

```powershell
.\run.ps1 backtest-corporate --demo
.\run.ps1 backtest-corporate --demo --baseline Q0
.\run.ps1 backtest-corporate --demo --baseline Q1 --rebalance-every 2
.\run.ps1 backtest-corporate --replay outputs/backtest-corporate-synthetic/20261109T131723Z-f5eb144a
```

Chạy offline, không cần corpus hoặc Ollama. `--scenario` nhận JSON theo
schema riêng; `--config` nhận cấu hình mới cho run mới. Replay dùng input
đã lưu, từ chối override. Mỗi run giữ original/config nguyên bytes,
scenario theo policy, kết quả, CSV, snapshot source và manifest/seal.
Thêm `corporate_journal.csv`, `corporate_receipts.csv` và
`corporate_eligibility.csv`; bảng rỗng vẫn có header. Replay dùng code
hiện tại để tái tính, không thực thi snapshot source trong archive.

Mã nguồn/config/data card/metadata nhỏ nằm trong Git; run JSON/CSV/log
và fixture artifact ở local ngoài Git. Người dùng tự đồng bộ archive
lên Drive khi cần. Xem [data card](../../data/development/corporate-execution-v0.1/DATA_CARD.md).

## Điều kiện còn thiếu

Tra cứu thêm chưa cung cấp bằng chứng mới được chấp nhận để chốt ex-date
hoặc giải quyết bất đồng HPG của mốc 38. Book cũ giữ nguyên. Chưa đủ lịch
sử corporate actions/factor 2021–2024, lịch sàn và giờ tài sản vào tài
khoản. Snapshot KBS vẫn có adjustment status unknown, không được nối
vào engine này. Eligibility, venue calendar, historical availability,
independent gold và research result đều giữ false.

Bước tiếp theo là đóng các điều kiện nguồn và kiểm chứng adapter dữ liệu
thật; sau đó mới chạy baseline có khả năng thực thi. Cohort PiT strict
vẫn 0; Q3/Q4, full hierarchy và ablation cuối chưa được triển khai.
