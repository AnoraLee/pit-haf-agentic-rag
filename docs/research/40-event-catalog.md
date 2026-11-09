# 40 — Danh mục sự kiện và đối soát nguồn 2021–2024

Ngày 09/11/2026. `event_catalog_diagnostic_v0.1` mở rộng danh mục quan
sát corporate actions, chuẩn bị kiểm chứng dữ liệu thật cho M2. Chưa có
lệnh, điều chỉnh giá hoặc kết quả đầu tư từ danh mục này. Các protocol,
book nguồn và artifact của mốc 38–39 giữ nguyên.

## Thu thập và chuẩn hóa

Capture từ API công khai Vietcap `iq-insight-service/v1/events`, với mã,
khoảng 01/01/2021–31/12/2024, `eventCode=DIV,ISS`, page 0, size 50. Cấu
trúc endpoint được đọc từ source thư viện đã cài; không import Vnstock,
không đọc key, cookie hoặc đăng nhập. Downloader dùng HTTPS với kiểm
chứng chỉ mặc định, giữ nguyên body kể cả gzip, status/URL/encoding,
capture time, SHA-256, script và cấu hình. Giới hạn 8 MiB và deadline
đọc; không redirect hoặc retry tự động. Lỗi vẫn có metadata.

Decoder kiểm identity mã/ID, JSON trùng key, số không hữu hạn, ngày và
phân trang. Gzip có giới hạn cả compressed/decompressed; chặn truncated
stream và member thừa. Giữ JSON pointer tới mỗi record trong payload.
Ngày naive midnight chỉ chuyển thành **ngày do provider khai báo**, không
gán timezone/giờ công bố hoặc lịch sử `available_at`.

| Mã | Bản ghi provider | Cash dividend | Stock distribution | ESOP/phát hành khác, giữ và chặn |
|---|---:|---:|---:|---:|
| FPT | 20 | 8 | 4 | 8 |
| HPG | 5 | 2 | 3 | 0 |
| VCB | 4 | 1 | 2 | 1 |
| Tổng | 29 | 11 | 9 | 9 |

20 record đủ trường cho đối soát phát triển; không phải 20 entitlement
được xác nhận hoặc 20 tài liệu mới trong corpus. Cash/stock của cùng đợt
có thể là hai record. ESOP/private placement không trở thành cổ phiếu
thưởng cho mọi người nắm giữ. Số 0 của exercise ratio không được diễn
giải thành một sự kiện phân phối hợp lệ. Cash ratio phần trăm mệnh giá
không chuyển thành stock ratio; stock ratio dùng phân số chính xác.

Cả ba phản hồi báo một trang hoàn chỉnh (20/5/4 record). Đó là độ đầy đủ
của response theo truy vấn provider; chưa chứng minh đầy đủ lịch sử
sự kiện 2021–2024, revision/cancellation, split/rights issue hoặc nguồn
upstream độc lập. Nếu metadata báo còn trang, lưu các dòng đã nhận và
`provider_page_complete=false`; không tự tải thêm hoặc báo đã đủ.
Window kiểm theo `displayDate1` của provider, không suy rằng API lọc theo
ngày công bố, ex-date hay mọi sự kiện ảnh hưởng giá trong window.

## Đối chiếu ba sự kiện đã có nguồn

Runner replay audit VSDC mốc 38 cùng dependency trước khi join theo
symbol/record date và loại thành phần. Có bốn cặp đối chiếu: FPT cash,
FPT stock, HPG stock, VCB stock. Các trường được so (tỷ lệ cổ phiếu và
ngày listing với ngày được giao dịch trong thông báo, hoặc cash và ngày
thanh toán) đều đồng thuận. Join cần một candidate duy nhất; thiếu hoặc
trùng candidate không tự chọn một dòng. Mọi record vẫn được xuất CSV.

| Đợt quan sát | Ex-date do Vietcap khai báo | Record date join với VSDC |
|---|---|---|
| FPT 2024 | 12/06/2024 | 13/06/2024 |
| HPG 2024 | 23/05/2024 | 24/05/2024 |
| VCB 2023 | 25/07/2023 | 26/07/2023 |

Các ex-date trên là quan sát bổ sung, chưa là bằng chứng gốc sở giao dịch
được xác nhận. Không ghi đè `ex_date=null` của book cũ. Provider listing
date không là giờ cổ phiếu khả dụng trong tài khoản. Provider publicDate
không là timestamp PiT đã xác minh; source được chụp trong 2026. Đồng
thuận vài trường không giải quyết bất đồng HPG với BCTC, không chứng minh
độc lập dữ liệu, đúng semantics mọi record hoặc factor điều chỉnh.

## PDF gốc bổ sung cho HPG

Đã đọc danh mục IR 2024 của HPG và tải trực tiếp hai PDF của doanh nghiệp:

- [Thông báo ngày đăng ký cuối cùng, ngày 09/05/2024](https://file.hoaphat.com.vn/hoaphat-com-vn/2024/05/20240509-hpg-thong-bao-ve-ngay-dkcc-thuc-hien-quyen-nhan-co-phieu-phat-hanh-do-tang-von-co-phan-tu-nvcsh.pdf):
  trang 1 ghi record 24/05/2024, tỷ lệ 10:1; ngày văn bản ở trang 2.
- [Báo cáo kết quả phát hành, ngày 03/06/2024](https://file.hoaphat.com.vn/hoaphat-com-vn/2024/06/20240603-hpg-bao-cao-ket-qua-phat-hanh-co-phieu.pdf):
  trang 2 ghi kết thúc phát hành 24/05/2024, dự kiến chuyển giao
  28/06/2024, phân phối 581.464.500 cổ phiếu và hủy phần lẻ 14.070.

Đã render và đọc đủ năm trang. Đây là quan sát trực quan của trợ lý từ
nguồn doanh nghiệp, không phải gold độc lập hoặc xác thực chữ ký. Văn bản
thông báo hỗ trợ ngày record 24/05. Trong báo cáo phát hành mới này,
03/06 là ngày văn bản. BCTC năm đã ghim ở mốc 38 vẫn ghi chốt danh sách
03/06, nên giữ bất đồng và chờ giải trình/đính chính hoặc xác nhận độc
lập; không tự suy rằng BCTC sai. Hai PDF không nêu ex-date để đóng điều
kiện đó. Metadata quan sát và raw/hash lưu riêng, không sửa book cũ.

Một lượt tải thông báo lỗi DNS; đã lưu lỗi và tải lại thủ công đúng một
lần vào archive khác, thành công. Không xóa lượt lỗi hoặc bật retry tự
động. Các PDF là nguồn phục vụ đối chiếu, không được đưa vào instruction
thực thi trong runner danh mục.

## Chạy và tái kiểm tra

```powershell
pwsh -NoProfile -File scripts/capture-event-catalog.ps1
.\run.ps1 event-catalog --build --sources-run 20261109T133303Z-9238c324 --corporate-run 20261106T071034Z-aa43ce9a
.\run.ps1 event-catalog --replay outputs/event-catalogs/20261109T133917Z-8c3959de
```

Chỉ capture cần mạng/PowerShell 7.2+. Build/replay dùng archive local,
audit quyền cũ và các dependency của nó (raw thông báo, snapshot KBS,
blob BCTC HPG). Không cần LLM. Replay kiểm seal của dependency, tái
tính JSON/CSV bằng source hiện tại và từ chối override; không thực thi
source snapshot trong archive. JSON/CSV/run ngoài Git; Git giữ code,
config và metadata nhỏ, người dùng tự đồng bộ archive lên Drive.

Study: `outputs/event-catalog-development/20261109T134046Z-c825e89a/`.
Run danh mục replay khớp; engine corporate manual cũ replay khớp. 146
hash bảo vệ giữ nguyên, không tạo review DB thật, tải giá hoặc gọi LLM.
42 test mới đạt; toàn bộ kết quả kiểm thử ghi trong
[validation](../../data/development/event-catalog-v0.1/validation.json).
Xem [data card](../../data/development/event-catalog-v0.1/DATA_CARD.md).

Tiếp theo: đối chiếu thông báo ex-date gốc của sở, lịch sử phát hành/
điều chỉnh theo phiên bản và factor của feed giá; xác minh lịch sàn và
giờ tài khoản trước adapter giá thật. Cohort PiT strict vẫn 0. Full
hierarchy, Q3/Q4 và ablation cuối chưa được triển khai.
