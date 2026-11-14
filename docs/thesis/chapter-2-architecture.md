# Chương 2. Phương pháp và kiến trúc PiT-HAF

> Bản thảo nội dung ngày 14/11/2026. Chương này trình bày thiết kế toàn bộ
> khung PiT-HAF và chỉ rõ phần hiện thực đang có. Sơ đồ hoặc hợp đồng được
> đề xuất không được xem là bằng chứng một thành phần đã triển khai đầy đủ.

## 2.1. Nguyên tắc thiết kế

PiT-HAF được tổ chức quanh ba nguyên tắc. Thứ nhất, quyền sử dụng dữ liệu
phụ thuộc thời điểm quyết định và đúng phiên bản, không chỉ phụ thuộc mã
doanh nghiệp hoặc năm ghi trong tài liệu. Thứ hai, nhận định cần giữ liên
kết với bằng chứng cụ thể để có thể kiểm tra lại. Thứ ba, trạng thái thiếu
thông tin, lỗi thực thi và từ chối là đầu ra hợp lệ của hệ thống, không
phải những mẫu được phép âm thầm loại khỏi báo cáo.

Thiết kế phân biệt tầng phương pháp với backend thực thi. Một model local
có thể phục vụ nhiều vai trò tuần tự; mỗi vai trò vẫn cần hợp đồng đầu
vào, quyền truy cập và ngân sách riêng. Hệ thống cũng cần phân biệt việc
chạy inference mới với replay một lần chạy đã lưu. Inference có thể không
lặp lại từng byte dù cố định seed; replay kiểm tra lại phép xử lý trên
đầu vào và response đã ghi nhận.

Mục đích của kiến trúc phân cấp là điều phối tác vụ và giới hạn đường
truyền bằng chứng. Không thể suy ra chất lượng chỉ từ số vai trò hoặc số
lượt gọi LLM. Hiệu quả của từng thành phần phải được đánh giá bằng các
biến thể đối chứng trong cùng điều kiện đã xác định.

## 2.2. Kiến trúc tổng thể và các ranh giới dữ liệu

Sơ đồ dưới đây mô tả **thiết kế đầy đủ**. Các thành phần graph, memory,
technical/peer specialist, risk và tổng hợp phân cấp chưa được xem là đã
hoàn chỉnh chỉ vì xuất hiện trong sơ đồ.

```mermaid
flowchart TD
    Q[Doanh nghiệp, câu hỏi, cutoff, cấu hình] --> P[Planner có ngân sách]
    P --> G[Gateway thời gian và phiên bản]
    D[Snapshot và registry bằng chứng] --> G
    M[Cache và memory có lineage] --> G
    G --> H[Truy xuất structured, lexical, vector và graph]
    H --> F[Fundamental]
    H --> N[News / Event]
    H --> T[Technical]
    H --> E[Peer / Industry]
    F --> V[Đối soát bằng chứng]
    N --> V
    T --> V
    E --> V
    V --> R[Risk và quyền từ chối]
    R --> S[Tổng hợp có phân cấp]
    S --> O[Báo cáo, prediction hoặc ABSTAIN]
    G --> A[Audit và trace]
    V --> A
    O --> EV[Evaluator và engine thực thi]
    L[Nhãn tương lai và dữ liệu chấm kết quả] --> EV
```

Ranh giới quan trọng nhất nằm giữa dữ liệu mà agent được nhìn thấy và dữ
liệu mà evaluator cần để chấm kết quả. Evaluator có thể đọc nhãn sau
horizon hoặc giá dùng để tính hiệu quả thực thi. Các trường này không
được trở thành context, phản hồi tool hay memory của agent ở cutoff cũ.

Gateway không chỉ xuất một danh sách tài liệu. Nó cần xuất phạm vi quyền
sử dụng của lượt phân tích, gồm các version được phép, lý do cách ly và
thông tin phục vụ kiểm tra. Audit đầy đủ có thể chứa dữ liệu chỉ dành
cho evaluator; không đưa toàn bộ audit vào prompt chỉ vì nó được tạo
trong cùng một lần chạy.

## 2.3. Mô hình bằng chứng và phiên bản

Một bản ghi logic của tài liệu được định danh bằng `record_id`; từng
phiên bản cụ thể có `version_id` và hash của raw bytes. Văn bản trích
xuất, đoạn và ô bảng giữ extractor version cùng tham chiếu tới tài liệu
nguồn. Cách tổ chức này giúp phân biệt tài liệu được sửa đổi với việc
chỉ chia lại đoạn hoặc chạy parser khác trên cùng bytes.

| Nhóm trường | Vai trò trong hợp đồng |
|---|---|
| `record_id`, `version_id`, `content_hash` | Định danh bản ghi, revision và raw bytes |
| `source_url`, `source_id` | Truy nguyên nguồn thu thập |
| `ticker`, `document_type`, `reporting_period` | Xác định doanh nghiệp, loại tài liệu và kỳ |
| `published_at`, `available_at`, `availability_basis` | Biểu diễn thời gian công bố/khả dụng và cơ sở xác minh |
| `retrieved_at`, `system_recorded_at` | Phân biệt lúc hệ thống thu thập hoặc ghi nhận |
| `page`, text hash, offset hoặc word box | Tìm lại bằng chứng trong đúng phiên bản |
| Đơn vị, năm, phạm vi báo cáo | Tránh đồng nhất những chuỗi số có ý nghĩa khác nhau |

`retrieved_at` và `available_at` không thay thế cho nhau. Việc hệ thống
tải một tệp hôm nay chỉ chứng minh rằng nó đọc được tệp tại thời điểm
thu thập; không chứng minh cùng bytes đã được công bố trong quá khứ.
Khi chỉ xác minh được ngày, hệ thống phải giữ độ chính xác ngày và cơ
sở tạo cận thời gian, thay vì gán một giờ công bố giả.

Đối với một artifact được suy ra từ nhiều đầu vào, thời gian khả dụng
phải phản ánh toàn bộ dependencies. Quy tắc khái niệm là:

\[
a(z) = \max_{i} a(x_i), \quad z = f(x_1,\ldots,x_n).
\]

Nếu một dependency chưa có thời gian đủ điều kiện, không thể mặc nhiên
gắn cho đầu ra một thời gian cũ hơn. Quy tắc này đặc biệt cần cho memo,
cạnh graph, kết quả tính toán và memory. Công thức không tự xác minh
chất lượng metadata; nguồn của từng \(a(x_i)\) vẫn cần được kiểm tra.

## 2.4. Gateway Point-in-Time

Tại cutoff, gateway kiểm schema, phân loại bản chưa đủ proof, lọc phiên
bản theo khả năng sử dụng và xác định revision phù hợp với policy. Sau
đó, các thao tác truy xuất phải tiếp tục giữ version đã được cấp quyền.
Nếu phiên bản mới nhất đã biết bị hỏng hoặc thiếu proof, hệ thống không
được âm thầm chọn một phiên bản cũ để tạo cảm giác dữ liệu vẫn đầy đủ.

Chế độ `strict_point_in_time` và `exploratory_current` có mục đích khác
nhau. Chế độ strict yêu cầu các điều kiện lịch sử được thỏa mãn theo
contract. Chế độ khám phá hỗ trợ kiểm tra dữ liệu đang có và phát triển
parser/agent; kết quả của nó không được đổi nhãn thành một thực nghiệm
lịch sử strict. Trong batch phát triển đã ghim ở mốc chương này, strict
không có nguồn đủ điều kiện, vì vậy không có context hoặc inference.

PiT trong thiết kế bao gồm cả dữ liệu dẫn xuất. Chỉ lọc ngày của một
tài liệu sau khi đã dùng toàn corpus để tính thống kê truy xuất có thể
không đáp ứng contract đề xuất. Tương tự, graph traversal, kết quả peer,
cache và memory đều cần giữ lineage và quyền theo cutoff. Đây là yêu
cầu của thiết kế xuyên suốt; các đường chưa hiện thực không được xem
là đã kiểm chứng bằng tests của gateway hiện có.

## 2.5. Truy xuất bằng chứng và xử lý bảng

### 2.5.1. Truy xuất kết hợp

Thiết kế hybrid retrieval kết hợp bốn nguồn tín hiệu. Structured filters
giới hạn doanh nghiệp, loại tài liệu và kỳ. Lexical retrieval hỗ trợ
những tên chỉ tiêu hoặc cụm từ chính xác. Vector retrieval bổ sung khả
năng tìm các diễn đạt khác nhau. Graph/peer context cung cấp quan hệ
giữa doanh nghiệp, sự kiện, phiên bản và bằng chứng đã có quyền sử dụng.

Các phương thức này không có cùng vai trò và không được thay đổi ngầm
giữa các nhánh thực nghiệm. Index, model embedding, cấu hình xếp hạng
và ngân sách context cần được định danh. Nếu có fallback, lần chạy phải
ghi method và lý do. Sự hiện diện của một kho tài liệu lớn hoặc lexical
search không đủ để gọi hệ thống đã có đầy đủ hybrid retrieval theo
thiết kế này.

### 2.5.2. Locator văn bản và ô PDF

Bằng chứng văn bản dùng đoạn trích, trang và offset trong văn bản đã
trích xuất. Những offset này không phải tọa độ ký tự trên hình ảnh PDF.
Bằng chứng ô bảng dùng word IDs và bounding boxes theo điểm PDF, gốc
trên trái. Với ô số, cần giữ ít nhất năm thành phần: nhãn, giá trị,
cột năm, đơn vị và phạm vi báo cáo.

Một trang vật lý có thể chứa hai trang in hoặc nhiều bảng cạnh nhau.
Khi đó, thứ tự dòng văn bản chung không đủ để gắn tiêu đề hoặc đơn vị
với đúng bảng. Nhánh parser v0.11 hiện dùng hình học của header/cột và
word box để kiểm các bố cục đã hỗ trợ. Không được dùng tiêu đề bảng
bên trái xác nhận ô bên phải, hoặc dùng cùng một chữ đơn vị ở vị trí
khác để thay cho nguồn đơn vị thực sự của cột số.

Parser không quy đổi số hoặc tự điền trường thiếu chỉ để tạo đủ một ô.
Nhãn xuống dòng, mâu thuẫn, chủ thể khó phân biệt và thiếu phạm vi cần
được giữ với trạng thái tương ứng. Ngay cả khi năm trường có locator
hợp lệ, khả năng trả lời đúng câu hỏi vẫn cần đối chiếu về ngữ nghĩa.

## 2.6. Chọn ô bằng LLM và chẩn đoán thứ tự

Nhánh chọn ô hiện có cung cấp cho Qwen local một context hữu hạn, tối
đa tám ô và 3.000 ký tự dữ liệu ô. Model chọn tối đa một mã C1–C8,
từ chối hoặc ghi ngắn thông tin còn thiếu. Số liệu và locator trong
ứng viên cuối được lấy từ context, không lấy từ ghi chú tự do của model.

Mã C1 chỉ là định danh hiển thị trong một prompt. Định danh nội dung
cần dùng để đối chiếu là `(version_id, cell_id)`. Nếu đảo context rồi
gán lại mã, cùng chuỗi C1 có thể chỉ một ô khác. Vì vậy, so sánh chuỗi
ID model mà không đối chiếu mapping sẽ đưa đến kết luận sai về độ ổn định.

Thiết kế chẩn đoán phân biệt ba nhánh:

| Nhánh | Thay đổi được phép | Mục đích đối chiếu |
|---|---|---|
| Control | Giữ nội dung, thứ tự và mã | So lượt inference mới với output đã lưu |
| Đảo thứ tự, giữ mã | Đảo danh sách; mã đi cùng ô gốc | Khảo sát thay đổi vị trí hiển thị |
| Đảo thứ tự, gán lại mã | Đảo danh sách và gán C1–Cn theo vị trí mới | Phân biệt mã hiển thị với định danh nội dung |

Các trường bằng chứng, giá trị, năm, đơn vị, phạm vi và locator phải
giữ nguyên trong phép biến đổi. Context chỉ có một ứng viên không có
biến thiên thứ tự hữu ích; các probe đảo của nó được ghi là không áp
dụng, thay vì gọi model thêm để tăng số mẫu.

Kết quả được so theo từng case và cặp nhánh. Mẫu số của tỷ lệ giữ cùng
ô phải là số cặp đều chọn được ứng viên; số từ chối, output lỗi và không
gọi model cần báo riêng. Việc giữ cùng ô không tự chứng minh ô đó đúng.
Phép thử cũng chưa thay thế ablation giữa RAG thường, PiT single-agent
và Full PiT-HAF.

Hiện thực phép biến đổi và replay được lưu tại
[runner chẩn đoán thứ tự](../../src/pit_haf/research/cell_order_diagnostic.py).
Các phép thử này khảo sát độ tin cậy của bước chọn bằng chứng trước
khi sử dụng kết quả đó trong một đầu ra phân tích được xác nhận.

## 2.7. Vai trò, điều phối và kiểm chứng

Thiết kế đầy đủ gồm các vai trò fundamental, news/event, technical và
peer/industry. Fundamental xử lý tài liệu doanh nghiệp và chỉ tiêu;
news/event xử lý bằng chứng tin/công bố; technical chỉ dùng bar/features
được cấp quyền; peer dùng mapping ngành và thông tin đối sánh đã khả
dụng. Planner điều phối yêu cầu bằng chứng và dừng theo ngân sách.

Ở hiện thực đang có, fundamental/news đã có backend chạy tuần tự;
technical/peer và kiến trúc phân cấp đầy đủ chưa hoàn chỉnh. Không
được dùng số thư mục hoặc tên vai trò trong schema để thay cho bằng
chứng backend đã thực thi.

Verifier được chia thành các lớp kiểm tra. Lớp định danh kiểm version,
hash và nguồn. Lớp thời gian kiểm quyền sử dụng. Lớp literal/hình học
kiểm quote, chuỗi số và locator. Lớp ngữ nghĩa cần xác định liệu bằng
chứng có hỗ trợ claim, đúng chủ thể, đúng loại chỉ tiêu và đủ phạm vi
hay không. Một lớp thành công không làm những lớp còn lại tự thành công.

Tầng risk/uncertainty trong thiết kế cần xem xét thiếu bằng chứng,
mâu thuẫn và các điều kiện của tác vụ. Tầng tổng hợp chỉ được sử dụng
những claim vượt các chốt áp dụng, không đọc rồi diễn giải lại các
claim đã bị từ chối thành kết luận. Nếu chưa có claim đủ điều kiện,
đầu ra dự báo là ABSTAIN. Các ô chọn được trong nhánh hiện tại vẫn có
`verified_facts=[]` và trạng thái cần đối chiếu độc lập.

## 2.8. Graph, cache, memory và audit

Graph được đề xuất để biểu diễn company, period, metric, fact, event
và document revision. Cạnh cần giữ loại quan hệ, endpoints, nguồn,
phiên bản và điều kiện khả dụng. Một quan hệ giải thích do nguồn nêu
không được chuyển thành quan hệ nhân quả đã chứng minh. Peer mapping
cũng cần có phiên bản, thay vì lấy danh sách hiện tại áp cho mọi năm.

Cache và memory cần namespace theo nhánh, cutoff, snapshot, model và
cấu hình. Kết quả tương lai không được đọc khi replay quá khứ. Việc
lưu một output vào ổ đĩa không tự khiến output đó đủ điều kiện làm
memory. Một realized outcome chỉ có thể dùng sau khi horizon và điều
kiện khả dụng tương ứng đã thỏa mãn. Đây là yêu cầu của thiết kế, chưa
phải chức năng memory đầy đủ đã được chứng minh trong hiện thực.

Audit giữ các thao tác, context được cung cấp, cấu hình, output bị
chặn, failure và ngân sách. Archive cần lưu request/response gốc,
digest model, source hashes và binding tới dependencies. Replay kiểm
lại các ràng buộc và tái tính kết quả; không thực thi mã Python lấy từ
archive. File lạ hoặc nội dung được sửa không trở nên hợp lệ chỉ vì
người sửa tính lại checksum bên ngoài.

SHA-256 hỗ trợ kiểm toàn vẹn của các bytes được ghim. Nó không xác thực
danh tính người tạo tài liệu hoặc biến một nhận định thành ground truth.
Do vậy, audit kỹ thuật cần đi cùng quy trình đối chiếu nguồn và giải
thích giới hạn của dữ liệu.

## 2.9. Giao diện với evaluator và engine thực thi

Prediction, policy target, lệnh và giao dịch đã khớp là các đối tượng
khác nhau. Một dự đoán UP có thể dẫn đến target theo policy, nhưng
không bảo đảm còn vốn, tài sản đã bán được hoặc có thanh khoản phù hợp.
ABSTAIN không tự biến thành một lệnh bán vị thế đang nắm giữ.

Protocol phát triển tách thời điểm ra quyết định với phiên khớp sớm
nhất tiếp theo. Nhãn horizon năm phiên dùng để đánh giá dự báo cũng
không tự đồng nhất với PnL của engine. Giá mở cửa tham chiếu không
bảo đảm lệnh thật đã có thể khớp; chi phí, lô, thanh toán, quyền cổ
đông và dữ liệu điều chỉnh cần được xác định theo các giả định công bố.

Engine hiện có đã được kiểm trên kịch bản giả lập. Các snapshot giá
thật và panel quan sát chưa tự đủ điều kiện cho backtest thị trường.
Vì thế, chương này không đưa ra tỷ suất sinh lời hoặc khẳng định năm
baseline định lượng đã chạy hoàn chỉnh. Các kết quả đó cần có artifact
thực nghiệm và dữ liệu đáp ứng contract riêng.

## 2.10. Đối chiếu thiết kế với hiện thực

| Nhóm thành phần | Bằng chứng hiện thực đang có | Phần chưa được xác nhận đầy đủ |
|---|---|---|
| Snapshot, registry, gateway | Module nguồn, phiên bản, hash và chặn strict | Cohort thật có proof lịch sử đủ điều kiện |
| PDF và citation | Quote resolution, parser/locator, context và chọn ô | Đúng ngữ nghĩa toàn bộ câu hỏi, nhãn độc lập |
| Vai trò LLM | Fundamental/news tuần tự, worker chọn ô có ngân sách | Technical/peer và điều phối phân cấp đầy đủ |
| Hybrid retrieval/graph | Lọc có cấu trúc và các nhánh lexical/PDF | Tích hợp vector, graph và peer theo thiết kế xuyên suốt |
| Risk/memory/tổng hợp | Trạng thái chặn, missing-data, ABSTAIN trong các luồng có thật | Toàn bộ tầng risk, memory và tổng hợp phân cấp |
| Evaluator/backtest | Engine giả lập, snapshot và đối soát giá | Chạy thị trường, cohort/split/gold và full experiment matrix |
| Giao diện và tái lập | FastAPI, React/Vite, lịch sử một số luồng, archive/replay | Quan sát đầy đủ mọi thành phần của thiết kế tổng thể |

Các đối chiếu trên dựa vào [gateway](../../src/pit_haf/data/gateway.py),
[parser v0.11](../../src/pit_haf/data/pdf_tables_v11.py),
[luồng chọn ô](../../src/pit_haf/research/prepared_cell_selection.py),
[engine giả lập](../research/33-synthetic-execution-engine.md) và
[panel giá](../research/44-observed-price-panel.md).
Chương này sử dụng [đặc tả tác vụ](../research/01-task-protocol.md) và
[hợp đồng kiến trúc](../research/03-architecture.md) làm cơ sở thiết kế;
các phát biểu về hiện thực được tách khỏi mô tả các thành phần đề xuất.

Kiến trúc chỉ được đánh giá đầy đủ khi dữ liệu, cấu hình và các nhánh
thực nghiệm đã được xác định, các đường truyền bằng chứng được kiểm
chứng, và kết quả được đối chiếu với những baseline phù hợp. Bản thảo
này mô tả phương pháp và ranh giới trách nhiệm; nó không thay thế
chương thực nghiệm hoặc kết luận về hiệu quả của PiT-HAF.
