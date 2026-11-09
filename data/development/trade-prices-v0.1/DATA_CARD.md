# Dual trade-price development v0.1

Ngày 09/11/2026. Protocol `dual_trade_price_diagnostic_v0.1` đối chiếu
trường giá gốc do SSI/VNDIRECT đặt tên cho FPT, HPG, VCB năm 2021–2024.
Đây là phát triển nguồn/schema sau khảo sát, không holdout hoặc gold độc lập.

- Sáu chuỗi, mỗi chuỗi 998 phiên; 5.988 dòng theo vendor và 2.994 phiên
  chung theo mã. SSI 25 trang/mã × tối đa 40 dòng, VNDIRECT một trang/mã.
  78 request chính thức đều thành công. 10 request khảo sát có một lỗi
  kết nối được lưu; archive schema cũ không là input contract cuối.
- Tách `*Raw`/non-`ad` với trường điều chỉnh; SSI nhân 1, VNDIRECT nhân
  1.000 sang VND. Khối lượng chỉ gồm khớp lệnh. Ánh xạ dựa trên provider
  và anchor chọn trước ở mốc 41, chưa kiểm chứng độc lập mọi phiên.
- Giữ đủ 82 giá trị bất đồng trên 73 phiên theo mã: 67 tham chiếu,
  6 trần, 6 sàn, 2 open, 1 volume. High/low/close đồng thuận. FPT có 11,
  HPG 12, VCB 59 giá trị bất đồng. Chưa chọn vendor đúng hoặc tự repair.
- Hai witness SSI × hai vendor, mỗi cặp hai điều kiện, đều khớp. Không
  dùng ex-close làm tham chiếu; nguồn/bbox/curation kế thừa mốc 41.
  Tám kiểm tra không thay gold toàn chuỗi hoặc chứng minh upstream độc lập.
- Replay nguồn/dependency/JSON/CSV khớp; 168 hash bảo vệ giữ nguyên.
  Raw KBS, các kết quả cũ và bất đồng HPG được bảo toàn.

Nguồn cuối: `outputs/trade-price-sources/20261109T141553Z-99d54e82/`.
Study: `outputs/trade-price-development/20261109T143048Z-ea20065e/`.
Audit: `outputs/trade-price-audits/20261109T143055Z-8e5973b6/`.

Raw/CSV/run/log ở local ngoài Git; chủ dự án tự đồng bộ Drive. Sáu chuỗi
là dữ liệu giá, không cộng thành 5.988 tài liệu cho corpus. Manifest nhỏ
không thay toàn bộ dependency cần để replay.
[Nguồn và cách chạy](../../../docs/research/42-dual-trade-price-audit.md),
[manifest](manifest.json), [validation](validation.json), [seal](integrity.json).

`eligible_for_execution=false`, `historical_availability_validated=false`,
`independent_gold=false`, `research_result=false`; strict PiT cohort 0.
Chưa xác nhận đầy đủ revision/factor/lịch sàn/ex-date/giờ tài khoản,
chưa nối thực thi giá thật, tạo lợi suất hoặc chạy ablation cuối.
Không gọi LLM hay tạo database review thật trong mốc này.
