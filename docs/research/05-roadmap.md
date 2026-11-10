# Roadmap 8–12 tuần, giữ đầy đủ phạm vi

Ước lượng còn lại cập nhật ngày 10/11/2026 được ghi riêng ở
[kế hoạch hoàn thiện](46-completion-plan-20261110.md): demo tích hợp
2–3 tuần, toàn bộ phạm vi khoảng 8–12 tuần nếu làm đều 30–40 giờ/tuần
và có nguồn/nhãn/compute cần thiết. Bảng dưới là khung gốc từ lúc bắt
đầu, không dùng để suy trực tiếp phần trăm đã hoàn thành.

Khung tính từ khi bắt đầu thực hiện, chưa có deadline chính thức. Tuần có thể
chồng nhau khi công việc độc lập; viết luận văn ngay từ M1. Thời gian dưới đây
là ước lượng engineering/annotation/phân tích của một người, không cam kết
hoàn tất nghiên cứu hoặc được chấm đạt. Nếu feasibility/compute không đủ, tăng
tài nguyên/thời gian với số đo; không tự loại graph/peer/verifier/memory.

| Mốc / tuần đề xuất | Dependencies | Artifacts/lệnh kiểm chứng đích | Pass / fail trước chuyển mốc | Công sức ước lượng |
|---|---|---|---|---|
| M1, tuần 1–2: audit/spec/literature/data + local pilot | repo/máy/nguồn | hồ sơ research; doctor; 20–30 case thật và benchmark | pass khi task/selection/model feasibility có bằng chứng; audit xong không đồng nghĩa pilot xong | 20–35h + inference pilot |
| M2, tuần 2–4: snapshot/schema/gateway + quant engine | task + source feasibility; độc lập LLM | ingest/pilot data card, immutable hash/version registry; baseline CLI | late/revision/quarantine tests; calendar/fees/cash/settlement examples; unknown adjustment không gọi strict | 35–60h |
| M3, tuần 4–5: adapter và PiT single-agent | model measured + M2 evidence | validated JSON adapter; vector/lexical/structured; L0/L1/L2 runner | no future corpus statistics; gold locators; timeout/JSON/OOM/ABSTAIN; model digest fixed | 25–45h |
| M4, tuần 5–7: graph/peer/full hierarchy | facts/peer mapping + M3 | temporal nodes/edges, 4 specialists/planner/synthesizer trace | edge/fact lineage valid, branch budget bounded, real peer cases | 35–55h |
| M5, tuần 6–8: verifier/risk/memory/audit/UI/E2E | M3/M4 contracts | quote/numeric/semantic checks, memory isolation, persisted trace, UI outputs thật | future→past replay invariant; no rejected memo/context; full ABSTAIN path; immutable E2E snapshot | 30–50h |
| M6, tuần 8–10+: freeze và full experiments | data coverage/gold + M2–M5 | freeze config/splits; matrix CLI; raw outputs/metrics/CI/error analysis | complete samples incl failures, no mock/diagnostic mixing, paired/block inference | 35–65h + compute/annotation |
| M7, tuần 10–12+: reproducibility/thesis/demo/slides | method/results/limits | replay package; chương/hình/bảng/case đúng/lỗi; demo và hỏi bảo vệ | mỗi thesis claim có artifact/run/source; unknown có placeholder; cold replay succeeds | 30–50h |

Tổng sơ bộ 210–360 giờ công, cộng thời gian inference/thu thập/chấm nhãn có thể
lớn. Giờ làm mỗi tuần chưa xác định. Không suy ra 8 tuần đủ chỉ từ checklist.
Các CLI chưa hiện thực trong cột artifacts là tiêu chí đích, không lệnh đang chạy.
Hiện lệnh có thật: test/lint/pit-demo/data/app/doctor qua run.ps1.
Ngày 02/11/2026 bổ sung `backtest-synthetic`: động cơ thực thi và lịch
Q0/Q1 trên kịch bản tự tạo, có ledger/replay. Đây mới là nền tảng M2;
chưa đạt tiêu chí calendar/settlement/giá thật hoặc đủ năm baseline.
Xem [mốc 33](33-synthetic-execution-engine.md).
`market-snapshot` ở [mốc 34](34-market-price-snapshots.md) lưu phản hồi
giá KBS 2021–2024 và kiểm chất lượng/replay; ba mã có 2.994 bar, VNINDEX
bị chặn vì quan hệ OHLC. Chưa chuyển các bar vào thực thi hoặc coi lịch,
adjustment và tính khả dụng là đã xác minh.
`index-crosscheck` ở [mốc 35](35-index-vendor-crosscheck.md) đối chiếu
KBS/Vietcap và tạo comparator close-only cho Q2 phát triển khi toàn bộ
close/tập ngày đồng thuận. Không nâng dữ liệu OHLCV thành đủ điều kiện
thực thi, chưa thay tiêu chí nghiệm thu M2 hoặc freeze thực nghiệm.
Ngày 03/11/2026 bổ sung `backtest-timed` ở
[mốc 36](36-timestamp-settlement.md): tách lịch phiên/lịch thanh toán,
kiểm tài sản theo thời điểm khả dụng, giữ nguyên protocol mốc 33.
Đã có mô hình giả lập cho thanh toán giữa ngày; lịch HOSE/VSDC,
broker availability và adapter thực thi giá thật vẫn chưa được xác minh.
`calendar-audit` ở [mốc 37](37-settlement-calendar-audit.md) pin chín
thông báo VSD/VSDC, giữ sửa đổi và đối chiếu ngày của ba mã với 998 ngày
thanh toán ứng viên. Có cặp ngày T+2 qua đầu năm 2025; chưa nâng thành
lịch HOSE đã xác minh hoặc tự gán giờ tài sản về để thực thi.
Ngày 06/11/2026, `corporate-actions` ở
[mốc 38](38-corporate-action-ledger.md) bổ sung ledger quyền giả lập,
ba sự kiện nguồn và giữ bất đồng ngày HPG. Chưa có đầy đủ ex-date,
factor lịch sử, số lượng được hưởng hoặc tích hợp vào engine giá thật.
Ngày 09/11/2026, `backtest-corporate` ở
[mốc 39](39-corporate-execution.md) tích hợp ledger vào protocol giả lập
mới: quyền tính trước lệnh mở cửa, NAV gồm tài sản chờ về, receipt cập
nhật tiền/vị thế và target sizing gồm stock exposure chờ về. Đây là bước
kiểm kế toán M2; vẫn cần xác minh ex-date/factor/lịch/giờ tài khoản trước
khi chạy giá thật, chưa hoàn thành full baseline hoặc ablation.
`event-catalog` ở [mốc 40](40-event-catalog.md) bổ sung snapshot DIV/ISS
2021–2024 cho ba mã, chuẩn hóa 29 bản ghi và giữ chín ESOP/phát hành khác
ngoài các ứng viên phân phối. Có đối chiếu bốn thành phần với audit VSDC,
PDF gốc bổ sung cho HPG và replay. Chưa xác nhận ex-date từ sở giao dịch,
lịch sử đầy đủ hoặc factor; không nâng điều kiện dữ liệu thật của M2.
`price-witness` ở [mốc 41](41-price-basis-witnesses.md) đối chiếu hai mốc
giá tham chiếu chưa điều chỉnh trong phụ lục SSI với KBS. Cả hai không
khớp; giữ trạng thái unknown và chặn suy giá gốc/factor chỉ từ tỷ lệ.
Có source/page/bbox, ghép catalog và replay. Bước tiếp theo cần feed
giá gốc hoặc tài liệu factor/revision theo thời gian cùng nguồn ex-date
của sở, thay vì cộng quyền vào chuỗi giá chưa rõ cơ sở điều chỉnh.
`trade-prices` ở [mốc 42](42-dual-trade-price-audit.md) tải trường giá gốc
và điều chỉnh của SSI/VNDIRECT: 998 phiên/mã/nguồn cho ba mã 2021–2024.
Hai anchor cũ khớp các feed mới, nhưng giữ 82 giá trị bất đồng trên 73
phiên theo mã trong tám trường đối chiếu; chưa chọn vendor, repair hoặc
nối thực thi. Bước tiếp theo xử lý nguồn/revision/semantics của bất đồng,
rồi xác minh điều kiện lịch/ex-date/khả dụng cho adapter giá thật của M2.
`price-conflicts` ở [mốc 43](43-price-conflict-dossiers.md) tạo hồ sơ đủ
82 bất đồng/146 ngữ cảnh và thêm 47 dòng CafeF. Ba bất đồng OHLCV khớp
VNDIRECT ở nguồn bổ sung; 64/67 tham chiếu SSI không khớp phép tính
close-change nội bộ. Các kết quả khoanh vùng vấn đề, chưa xác nhận
upstream độc lập hoặc nguyên nhân; không tự sửa, chọn vendor hay nâng
điều kiện thực thi. Cần chính sách nguồn dựa trên semantics/revision
được kiểm chứng trước adapter giá thật, cùng lịch/ex-date/khả dụng.
Ngày 10/11/2026, `price-panel` ở [mốc 44](44-observed-price-panel.md)
chuẩn bị panel một nguồn VNDIRECT, giữ 2.994 dòng/82 case và cách ly
ba dòng OHLCV. Có kiểm tra cửa sổ 1–60 phiên, provenance, replay và
cổng từ chối đầu vào thực thi. Chính sách chọn nguồn là phát triển sau
khảo sát; 2.991 bar ứng viên và bốn cửa sổ sạch không là dữ liệu PiT
strict hoặc đủ điều kiện backtest. Tiếp tục ghim lịch/quyền/known-at/
broker/chi phí cho adapter thực thi riêng, giữ nguyên engine giả lập cũ.
`execution-costs` ở [mốc 45](45-execution-cost-components.md) bổ sung
số học phí/thuế có nguồn và phạm vi ngày/tài khoản, tách phí môi giới
khỏi thuế chuyển nhượng, chặn nghĩa vụ cổ tức còn/chưa rõ. Có 11 probe
và replay; chưa có all-in cost, lịch sử biểu phí toàn kỳ hoặc adapter
thực thi thật. Mốc này chưa đóng các điều kiện còn thiếu của M2.

```mermaid
flowchart LR
    M1A[M1 audit / task / data feasibility] --> M2[M2 data + engine]
    M1B[M1 local pilot] --> M3[M3 adapter + PiT RAG]
    M2 --> M3
    M3 --> M4[M4 graph / peers / hierarchy]
    M4 --> M5[M5 verifier / risk / memory / UI]
    M2 --> M6[M6 frozen protocol / experiments]
    M5 --> M6
    M6 --> M7[M7 replay / defense package]
    M1A --> W[Viết luận văn xuyên các mốc]
    W --> M7
```

## Ước lượng compute có thể kiểm tra

Đếm calls theo trace từng arm: `C = sum_samples sum_arms calls(sample,arm)`.
Thời gian sequential dự kiến `T = C * measured_median_call_latency`, cộng cold
loads, embedding/index, retries và I/O. Ước lượng p95/worst case và giờ máy rảnh
riêng. Không lấy latency GPT-4o-mini trong paper để dự báo máy RTX 3050.

Ví dụ **giả định**, không số đo: 300 samples × tổng 60 calls/sample qua các
arms/ablation = 18.000 calls. Nếu median 20/60/180s thì khoảng 100/300/900 giờ
inference tuần tự trước overhead. 2.000 input + 400 output tokens/call tương
ứng 43,2 triệu token; actual context/thinking/retries có thể khác nhiều.
24 case pilot và traces sẽ thay các giả định này bằng số đo.

Compute plan không giảm scientific scope: pilot subset để phát triển; final
sample size tính theo coverage/power và ngân sách thực. Nếu full matrix vượt
deadline, trao đổi bổ sung RAM/GPU/máy hoặc kéo dài; API/cloud chỉ bật khi có
ngân sách xác nhận. Local không phí token API nhưng có giờ máy/điện/khấu hao.

RAM tổng 15,4 GiB/VRAM4 GiB đã đo, RAM trống khoảng2,7 GiB lúc audit. Bắt đầu
một model/1 concurrent request, bounded context, không giữ nhiều models. Cần
đo model+KV cache/offload và embedding riêng; dung lượng file không là memory
peak. Không tự đóng ứng dụng của người dùng để lấy RAM.

## Source/model không đạt thì làm gì?

- Timestamp/old revision thiếu: giữ quarantine, thử official listing/sở/IR khác;
  conservative cohort chỉ báo riêng, không downgrade strictness âm thầm.
- PDF scanned khó: kiểm OCR mẫu, thêm correction/gold annotation, báo coverage;
  không giao số liệu hoàn toàn cho LLM hoặc bỏ ngành khó không giải thích.
- Local JSON/numeric/tiếng Việt không đạt: error analysis, bounded context/prompt
  trên dev; thử candidate khác giữ adapter/contracts. Không mặc định 8b sẽ vừa4GB.
- Inference chậm/OOM: đo giảm context/offload, serial schedule, tài nguyên bổ sung;
  vẫn phát triển data/engine/gateway/docs độc lập.

## Viết và bảo vệ theo milestone

M1 viết vấn đề/RQ/literature và contribution ledger; M2 data card/threat model;
M3–M5 phương pháp/hiện thực/diagrams; M6 thực nghiệm và lỗi, kể cả kết quả âm;
M7 limits/conclusion/replay/demo. Mỗi claim dẫn artifact/run/source. Hình/bảng
kết quả chỉ từ dữ liệu thật; chưa có thì ghi "chưa chạy". Demo gồm một case đúng,
một case lỗi/ABSTAIN; sinh slide khi đã có artifact phù hợp mẫu trường.
