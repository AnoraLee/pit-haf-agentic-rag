# 42 — Giá gốc và đối chiếu hai nguồn 2021–2024

Ngày 09/11/2026. Protocol `dual_trade_price_diagnostic_v0.1` bổ sung
capture có giới hạn phân trang, chuẩn hóa trường giá gốc/điều chỉnh do
SSI và VNDIRECT cung cấp, đối chiếu chính xác và replay offline. Đã tải
đủ 998 phiên cho từng mã FPT, HPG, VCB ở cả hai nguồn: 5.988 dòng theo
vendor, tương ứng 2.994 phiên theo mã. Còn 82 giá trị bất đồng trên 73
phiên theo mã; chưa chọn nguồn chuẩn hoặc đưa vào thực thi giá thật.

## Nguồn và ánh xạ trường

Hai endpoint công khai quan sát được trong phản hồi thực tế:

- [SSI iBoard — ví dụ FPT, trang 1](https://iboard-api.ssi.com.vn/statistics/company/ssmi/stock-info?symbol=FPT&page=1&pageSize=40&fromDate=01%2F01%2F2021&toDate=31%2F12%2F2024).
- [VNDIRECT — ví dụ FPT](https://api-finfo.vndirect.com.vn/v4/stock_prices?sort=date&size=1000&q=code%3AFPT~date%3Agte%3A2021-01-01~date%3Alte%3A2024-12-31).

Đây là schema quan sát khi phát triển, chưa có cam kết API ổn định từ
nhà cung cấp. Không dùng SSI FastConnect, VNDIRECT MCP, key hoặc cookie.
Capture dùng HTTPS kiểm chứng chỉ mặc định, không redirect/retry tự động,
giới hạn 8 MiB mỗi body và sau giải nén, deadline đọc và ngân sách trang.

| Nội dung | SSI | VNDIRECT | Quy ước xuất |
|---|---|---|---|
| OHLC gốc do provider đặt tên | `openRaw/highRaw/lowRaw/closeRaw` | `open/high/low/close` | VND; nhân 1 ở SSI, 1.000 ở VNDIRECT |
| OHLC điều chỉnh | `open/high/low/closePriceAdjusted` | `adOpen/adHigh/adLow/adClose` | Lưu riêng `adjusted_*`, không fallback thay giá gốc |
| Tham chiếu | `refPrice` | `basicPrice` | VND, cùng hệ số đơn vị trên |
| Trần/sàn | `ceilingPrice/floorPrice` | `ceilingPrice/floorPrice` | VND, cùng hệ số đơn vị trên |
| Khối lượng khớp lệnh | `totalMatchVol` | `nmVolume` | Số cổ phiếu nguyên; không cộng thỏa thuận |

Đơn vị dựa trên trường provider và hiệu chỉnh bằng các anchor đã chọn;
chưa xác nhận độc lập toàn bộ lịch sử. Hai vendor có thể dùng chung
upstream. Không coi đồng thuận giữa họ là hai nguồn gốc độc lập.

SSI giới hạn 40 dòng/trang dù lượt khảo sát ban đầu yêu cầu 1.000.
Capture cuối dùng 25 trang/mã, trang cuối 38 dòng; VNDIRECT dùng một
trang/mã, `totalElements=998`. Tổng 75 + 3 = 78 request chính thức, đều
HTTP 200, không lỗi giải mã/phân trang. Trước đó có 10 request khảo sát,
9 thành công và một lỗi kết nối được giữ nguyên. Archive sáu request
ban đầu dùng schema trước contract; nó là bằng chứng khảo sát, không
là input replay hợp lệ của contract cuối. Không sửa hoặc reseal nó.

Validator kiểm mã/loại cổ phiếu/thị trường, ngày trong window, số dòng,
total/page/size, thứ tự trang, trùng phiên, loại số và quan hệ OHLC.
Thiếu trường giá gốc, trang hoặc vendor không được thay bằng trường
điều chỉnh, deduplicate hay chọn lại dòng. Dòng OHLC không hợp lệ được
giữ và đánh dấu; lỗi transport/schema giữ trong kết quả chẩn đoán.

## Kết quả phát triển

Sáu chuỗi đều có số phiên theo năm 2021/2022/2023/2024 lần lượt
250/249/249/250. Tập ngày khớp nhau và snapshot KBS đã ghim; đây là
kiểm tra độ phủ quan sát, chưa xác nhận độc lập lịch phiên HOSE.
Không có vi phạm thứ tự OHLC trong trường giá gốc của hai feed mới.

| Mã | Phiên chung | Open | High | Low | Close | Volume | Tham chiếu | Trần | Sàn | Tổng giá trị bất đồng |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| FPT | 998 | 1 | 0 | 0 | 0 | 1 | 5 | 2 | 2 | 11 |
| HPG | 998 | 1 | 0 | 0 | 0 | 0 | 7 | 2 | 2 | 12 |
| VCB | 998 | 0 | 0 | 0 | 0 | 0 | 55 | 2 | 2 | 59 |
| Tổng | 2.994 | 2 | 0 | 0 | 0 | 1 | 67 | 6 | 6 | 82 |

82 là số ô bất đồng trong tám trường so sánh, không phải 82 lỗi OHLCV
đã được xác minh. `differences.csv` giữ đủ mã/ngày/trường/hai giá trị,
so bằng Decimal chính xác, không tolerance hoặc tự chọn vendor đúng.
Ví dụ FPT 16/04/2021 có open SSI 81.000 và VNDIRECT 79.800; FPT
05/07/2021 có khối lượng 2.961.100 và 2.934.200. Chưa xác định nguyên
nhân là revision, semantics hoặc lỗi dữ liệu. Cả ba mã giữ
`reported_trade_fields_candidate=false` do còn bất đồng.

Hai tài liệu SSI ở [mốc 41](41-price-basis-witnesses.md) tạo bốn cặp
witness/vendor, mỗi cặp kiểm hai điều kiện: close phiên trước bằng tham
chiếu chưa điều chỉnh, và giá tham chiếu ngày điều chỉnh bằng con số
sau điều chỉnh. Cả tám điều kiện đều khớp ở hai feed mới. Không dùng
close ngày điều chỉnh để so với tham chiếu, không nâng hai anchor thành
gold toàn chuỗi. Curation và giả định phiên/tham chiếu kế thừa giới hạn
của mốc 41. Bất đồng KBS cũ vẫn giữ nguyên, không thay dữ liệu cũ.

## Chạy và replay

```powershell
pwsh -NoProfile -File scripts/capture-trade-prices.ps1
.\run.ps1 trade-prices --build --sources-run 20261109T141553Z-99d54e82 --witness-run 20261109T140052Z-fe3d5383
.\run.ps1 trade-prices --replay outputs/trade-price-audits/20261109T143055Z-8e5973b6
```

Capture cần mạng và PowerShell 7.2+. Build/replay chạy offline, cần đủ
archive nguồn cuối, witness và dependency cũ gồm KBS/catalog/audit quyền/
nguồn công bố. `new_data_downloads=0` trong manifest build chỉ nói bước
offline đó; mốc này thực tế có 78 request giá chính thức và 10 khảo sát.
Không gọi LLM hoặc cài package mới.

Output gồm `result.json`, `bars.csv` (giá gốc lẫn điều chỉnh),
`differences.csv`, `anchors.csv`, code snapshot, dependency binding và
seal. Replay kiểm file set/hash, input/metadata/transport, tái tính JSON/
CSV bằng code hiện tại và từ chối override. Không thực thi code archive.

Study `outputs/trade-price-development/20261109T143048Z-ea20065e/` ghi rõ
đây là phát triển schema/nguồn sau khảo sát, không preregistered holdout.
168 hash bảo vệ giữ nguyên, không tạo database review thật. Kiểm thử
phần mới bao gồm phân trang/đơn vị, raw khác adjusted, thiếu/đúp phiên,
transport/schema lỗi, giữ bất đồng, nguồn/CSV/provenance bị sửa dù reseal
và CLI. Số kiểm thử đầy đủ nằm trong
[validation](../../data/development/trade-prices-v0.1/validation.json).
Frontend không đổi nên không chạy lại build/QA giao diện.

Git chỉ lưu code/config/tài liệu và metadata nhỏ. Raw JSON nén, CSV,
snapshot, archive khảo sát và test log ở local; chủ dự án tự đồng bộ lên
Drive. Metadata không thay toàn bộ dependency. Xem
[data card](../../data/development/trade-prices-v0.1/DATA_CARD.md).

Tiếp theo đối chiếu 82 bất đồng bằng bằng chứng lịch sử gốc và ghi rõ
revision/semantics trước khi chọn adapter giá thật. Cần tiếp tục xác
nhận ex-date từ sở, lịch phiên và thời điểm tài sản khả dụng. Không tự
repair giá, suy factor hoặc cộng quyền vào chuỗi cũ. Strict PiT cohort
vẫn 0; chưa có lợi suất backtest thị trường, full hierarchy hay ablation cuối.
