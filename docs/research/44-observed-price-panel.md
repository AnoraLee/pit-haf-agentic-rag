# 44 — Bộ giá ứng viên, cách ly và cửa sổ lịch sử

Cập nhật 10/11/2026, kế thừa run phát triển bắt đầu 09/11/2026.
Protocol `observed_price_panel_v0.1` chuẩn bị đầu vào OHLCV từ các audit
đã ghim: cố định VNDIRECT, giữ đủ 2.994 dòng cho FPT/HPG/VCB trong
2021–2024, cách ly ba dòng có bất đồng OHLCV và giữ cả 82 case trong sổ
vấn đề. Đây là adapter chuẩn bị dữ liệu và kiểm tra cửa sổ quan sát;
chưa phải adapter thực thi backtest thị trường.

## Chính sách chọn nguồn

Profile `observed_price_panel_policy_v0.1` cố định một vendor và sao
nguyên OHLCV đã chuẩn hóa sang VND từ [mốc 42](42-dual-trade-price-audit.md).
Không thay số liệu bằng SSI/CafeF khi có bất đồng, trộn trường, điều
chỉnh thêm giá hoặc dùng trường adjusted thay raw.

VNDIRECT được chọn làm ứng viên phát triển sau kết quả
[mốc 43](43-price-conflict-dossiers.md): nguồn CafeF đồng thuận với
VNDIRECT ở ba bất đồng OHLCV, và tham chiếu VNDIRECT khớp quan hệ
close-change tại 67 case đang so. Đây là lựa chọn sau khảo sát dữ liệu,
không preregistered holdout, gold độc lập, bằng chứng upstream độc lập
hoặc quyết định dựa trên lợi suất chiến lược.

| Quy tắc | Hành vi |
|---|---|
| Một nguồn OHLCV | Chỉ VNDIRECT; không fallback hoặc ghép nguồn |
| Bất đồng OHLCV chưa giải quyết | Giữ nguyên giá trị và cách ly cả dòng bằng case ID |
| Tham chiếu/trần/sàn bất đồng | Giữ case trong ledger; không đưa các trường này vào bar OHLCV |
| Thiếu/trùng phiên hoặc dòng | Từ chối panel; không điền, bỏ dòng hay đánh lại thứ tự phiên |
| Nguồn và đơn vị | Yêu cầu coverage/schema cũ đạt, VND, raw pointer/hash và giá trị case khớp |
| Thực thi | Giữ blocked; không cho profile tự khai đã verified để bỏ chặn |

Mỗi bar lưu mã, phiên, OHLCV, vendor, ID nguồn, ordinal dòng raw,
SHA-256 và các case cách ly. Raw pointer không được dùng lại cho hai
phiên; một nguồn phải có cùng hash. `available_at=None` được giữ nguyên,
không lấy nhãn giờ trong phản hồi làm thời điểm công bố hoặc thực thi.

## Panel đã tạo

| Mã | Tổng dòng | Dòng cách ly | Ứng viên kiểm tra hồi cứu |
|---|---:|---:|---:|
| FPT | 998 | 2 | 996 |
| HPG | 998 | 1 | 997 |
| VCB | 998 | 0 | 998 |
| Tổng | 2.994 | 3 | 2.991 |

Ba dòng cách ly là FPT/HPG 16/04/2021 do open và FPT 05/07/2021 do
volume. Việc CafeF đồng thuận một phía chưa đóng các case này. 79 case
tham chiếu/trần/sàn vẫn nằm trong `issues.csv`, cùng ba case OHLCV;
cả 82 giữ unresolved. Không thay đổi kết quả hoặc seal của mốc 42–43.

`bars.csv` và `panel.json` giữ đủ 2.994 dòng, bao gồm ba dòng cách ly.
Con số 2.991 không là một panel liên tục được phép bỏ ba phiên khỏi
lịch; consumer phải kiểm tra cửa sổ trên panel đầy đủ. Đây cũng không
là cohort PiT strict hoặc số phiên đủ điều kiện giao dịch.

## Cửa sổ quan sát và chặn thực thi

Request nêu mã, phiên quyết định và lookback 1–60 phiên quan sát. Cửa
sổ kết thúc tại phiên được yêu cầu, gồm phiên đó và các phiên trước;
không lấy dòng tương lai, mã khác, tự điền ngày hoặc bỏ dòng cách ly.
Phiên yêu cầu phải có trong tập ngày quan sát. Thiếu lịch sử hoặc có
case OHLCV trong cửa sổ làm `retrospective_inspection_ready=false`.

Tám probe phát triển được chọn sau khảo sát, không là đánh giá holdout:

| Mã / phiên cuối | Lookback | Kết quả kiểm tra dữ liệu |
|---|---:|---|
| FPT 04/01/2021 | 20 | Chặn: mới có một phiên |
| FPT 16/04/2021 | 20 | Chặn: dòng open còn tranh chấp |
| HPG 16/04/2021 | 20 | Chặn: dòng open còn tranh chấp |
| FPT 05/07/2021 | 20 | Chặn: dòng volume còn tranh chấp |
| FPT 03/08/2021 | 20 | Đủ để kiểm tra hồi cứu |
| FPT / HPG / VCB 31/12/2024 | 60 mỗi mã | Ba cửa sổ đủ để kiểm tra hồi cứu |

Bốn cửa sổ sạch cũng giữ `eligible_for_execution=false`. Hàm
`require_execution` từ chối cả tám probe, liệt kê điều kiện còn thiếu:
khả dụng lịch sử, revision/cơ sở điều chỉnh giá, lịch sàn, quyền cổ đông
đầy đủ, giờ tài sản khả dụng tại broker và cấu hình chi phí/quy tắc
thực thi được ghim. Có thêm lý do cách ly/thiếu lịch sử nếu gặp.

Kiểm tra chỉ bảo đảm không đưa dòng ngày sau vào cửa sổ. Annotation và
vintage giá được thu thập năm 2026 chưa có known-at lịch sử; cơ chế này
không chứng minh loại bỏ nhìn trước từ revision hoặc nhãn cách ly.
Giá gốc còn chứa tác động quyền; không suy total return hoặc tính lợi
suất đầu tư bằng cửa sổ này. Panel dùng kind/currency riêng, không
đổi nhãn dữ liệu thật thành synthetic để vượt validator engine cũ.

## Chạy, replay và bàn giao

```powershell
.\run.ps1 price-panel --build --conflict-run 20261109T145713Z-d675b028
.\run.ps1 price-panel --replay outputs/price-panels/20261109T152239Z-ae196c1a
```

Build mặc định đọc `configs/price_panel_v0_1.json`; `--policy` chỉ cho
run mới, replay từ chối override. Cả hai chạy offline với toàn bộ
dependency của audit mốc 43. Không gọi LLM, tải giá hoặc cài package mới.
Output gồm `result.json`, `panel.json`, `bars.csv`, `issues.csv`,
`windows.csv`, policy nguyên byte, code snapshot, binding và seal.
Replay kiểm nguồn/dependency/hash/file set và tái tính output bằng
code hiện tại; không thực thi code archive.

Study: `outputs/price-panel-development/20261109T152230Z-877b0c39/`.
191 hash bảo vệ giữ nguyên, tám probe thực thi đều bị từ chối và replay
khớp. 39 kiểm thử mới gồm sao đúng trường/nguồn, không trộn hoặc fill,
case/value/provenance, cách ly, thiếu lịch sử, không lấy dòng tương lai,
không promote hoặc giả nhãn synthetic, tamper/reseal/dependency và CLI.
Toàn repository đạt 1.081 test và lint; JUnit/log được giữ ngoài Git.
Xem [validation](../../data/development/price-panel-v0.1/validation.json).
Frontend không đổi nên không chạy lại build/QA giao diện.

Git lưu code/config/tài liệu và metadata nhỏ. Panel/CSV/run/log ở local,
chủ dự án tự đồng bộ Drive; metadata không thay toàn bộ dependency.
Xem [data card](../../data/development/price-panel-v0.1/DATA_CARD.md).

Bước tiếp theo ghim các điều kiện lịch/quyền/thời điểm/chi phí còn thiếu
và thiết kế adapter thực thi thật theo protocol mới. Strict PiT cohort
vẫn 0; chưa phát sinh lệnh, lợi suất thị trường, full hierarchy hoặc
ablation cuối từ mốc này.
