# Chương 1. Tổng quan đề tài

> Bản thảo nội dung ngày 14/11/2026. Các mục tiêu và giả thuyết dưới đây là
> vấn đề nghiên cứu của đề tài; chúng không đồng nghĩa với tính năng đã hoàn
> tất hoặc kết quả thực nghiệm đã được chứng minh. Bản thảo chưa áp dụng mẫu
> trình bày chính thức của trường.

## 1.1. Bối cảnh và vấn đề đặt ra

Phân tích một doanh nghiệp tại một thời điểm cụ thể đòi hỏi người phân tích
kết hợp nhiều loại thông tin: báo cáo tài chính, công bố của doanh nghiệp,
tin tức, dữ liệu thị trường và diễn biến của các doanh nghiệp cùng ngành.
Các nguồn này khác nhau về cấu trúc, kỳ báo cáo, thời điểm công bố và phạm
vi phản ánh. Một số chỉ tiêu được trình bày trong bảng; phần giải thích
lại nằm ở thuyết minh hoặc tài liệu khác. Vì vậy, một hệ thống tự động cần
xử lý đồng thời việc tìm nguồn, hiểu ngữ cảnh và kiểm tra tính nhất quán.

Trong tài liệu tài chính tiếng Việt, một chuỗi số có thể xuất hiện nhiều
lần với ý nghĩa khác nhau. Số liệu năm hiện tại và năm so sánh thường đứng
cạnh nhau; báo cáo hợp nhất và riêng lẻ có thể dùng những tên chỉ tiêu
tương tự. Đơn vị có thể được nêu một lần ở đầu bảng hoặc riêng dưới từng
cột. Việc trích đúng chuỗi ký tự vì thế chưa đủ để khẳng định hệ thống đã
đọc đúng chỉ tiêu, năm, đơn vị và phạm vi doanh nghiệp.

LLM có khả năng xử lý ngôn ngữ và tổng hợp thông tin, nhưng câu trả lời
mạch lạc không tự bảo đảm độ tin cậy của số liệu. Với tác vụ tài chính,
mỗi nhận định cần có bằng chứng truy nguyên được. Khi bằng chứng không đủ,
hệ thống phải biểu diễn được trạng thái thiếu thông tin, thay vì tạo một
con số hoặc một kết luận để làm đầy báo cáo.

Một yêu cầu khác xuất hiện khi đánh giá hệ thống trên dữ liệu lịch sử.
Thông tin hợp lệ để phân tích hôm nay có thể chưa tồn tại tại thời điểm
ra quyết định trong quá khứ. Nếu mô hình được cung cấp một báo cáo công
bố sau thời điểm đó, kết quả đánh giá có thể phản ánh việc sử dụng thông
tin tương lai. Đây là vấn đề khác với việc trích dẫn có khớp nguồn hay
không: một nhận định có thể trích đúng tài liệu nhưng vẫn dùng sai thời
điểm.

Đề tài PiT-HAF được xây dựng từ hai yêu cầu gắn liền này: bằng chứng phải
đủ khả năng truy nguyên và việc sử dụng bằng chứng phải phù hợp với thời
điểm phân tích. Hệ thống hướng tới hỗ trợ phân tích cổ phiếu Việt Nam;
dự báo và đánh giá chiến lược chỉ có ý nghĩa khi đầu vào, quy tắc quyết
định và dữ liệu dùng để chấm kết quả được phân biệt rõ.

## 1.2. Cơ sở lựa chọn hướng tiếp cận

### 1.2.1. Kết hợp truy xuất với mô hình ngôn ngữ

Retrieval-Augmented Generation kết hợp mô hình sinh với một nguồn thông
tin được truy xuất từ bên ngoài tham số mô hình. Công trình của
[Lewis và cộng sự (2020)](https://arxiv.org/abs/2005.11401v4) là một cơ sở
quan trọng cho hướng tiếp cận này. Đối với đề tài, giá trị của truy xuất
là khả năng cung cấp ngữ cảnh có nguồn cụ thể để kiểm tra lại, thay vì
chỉ dựa vào kiến thức mà mô hình đã học.

Việc áp dụng RAG vào tài liệu doanh nghiệp đặt ra thêm các ràng buộc của
tác vụ. Một đoạn có từ khóa phù hợp chưa chắc chứa chỉ tiêu cần tìm.
Một đoạn có số liệu đúng vẫn có thể thiếu tiêu đề cột hoặc đơn vị. Do đó,
PiT-HAF phân biệt bằng chứng văn bản với bằng chứng bảng có liên kết
hình học; mỗi loại cần hợp đồng dữ liệu và cơ chế kiểm tra tương ứng.

Kho tài liệu phục vụ truy xuất cũng không phải tập huấn luyện một LLM mới.
Trong phạm vi triển khai của đề tài, LLM đã huấn luyện sẵn được dùng cho
inference. Dữ liệu bên ngoài cung cấp bằng chứng và cơ sở đánh giá. Việc
tăng số tài liệu chỉ hữu ích khi cải thiện độ phủ, chất lượng hoặc khả
năng kiểm chứng của bằng chứng; số lượng tài liệu không trực tiếp phản
ánh chất lượng câu trả lời.

### 1.2.2. Phân vai phân tích và ngữ cảnh doanh nghiệp

[Li và Lu (2026)](https://aclanthology.org/2026.eacl-long.141/) đề xuất
CARAG, trong đó các agent đảm nhiệm những tác vụ phân tích chuyên biệt
và sử dụng bằng chứng từ đồ thị tri thức tài chính có ngữ cảnh thời gian.
Công trình này là nguồn tham khảo cho việc tổ chức vai trò và bổ sung
thông tin lịch sử, doanh nghiệp cùng ngành vào quá trình phân tích.

PiT-HAF kế thừa ý tưởng phân vai ở mức kiến trúc và đặt thêm yêu cầu kiểm
soát thời gian, phiên bản và nguồn gốc dữ liệu trong các đường truyền
thông tin. Việc dùng nhiều agent, một đồ thị hoặc một bộ nhớ không tự tạo
ra đóng góp mới. Đóng góp chỉ có thể được lập luận qua cơ chế cụ thể và
thực nghiệm đối chiếu phù hợp. Kết quả của CARAG trên thị trường và dữ
liệu gốc cũng không thể được xem là kết quả của PiT-HAF tại Việt Nam.

### 1.2.3. Thiên lệch thời gian trong đánh giá

[Benhenda (2026)](https://arxiv.org/abs/2601.13770v1) nghiên cứu đánh giá
look-ahead bias của LLM tài chính bằng Look-Ahead-Bench. Công trình là
một căn cứ để đặt câu hỏi về sự khác biệt giữa năng lực dự báo và lợi
ích từ thông tin đã biết sau sự kiện. Đề tài sử dụng vấn đề này như một
động lực thiết kế protocol; không dùng kết quả benchmark đó thay cho
đánh giá trên dữ liệu Việt Nam.

[Li và cộng sự (2025)](https://arxiv.org/abs/2510.07920v1) cũng xem xét
information leakage trong financial agents và đề xuất các chẩn đoán,
trong đó có thay đổi đầu vào theo hướng counterfactual. Đối với PiT-HAF,
các phép thay đổi có kiểm soát được dùng để khảo sát hành vi hệ thống.
Một thay đổi kết quả là tín hiệu cần phân tích, không tự xác định được
nguyên nhân hoặc chứng minh một mô hình đã ghi nhớ dữ liệu tương lai.

Từ các cơ sở trên, đề tài phân biệt hai lớp rủi ro. Lớp thứ nhất là thông
tin bên ngoài được hệ thống truy xuất, chuyển qua tool, graph, cache hoặc
memory. Lớp thứ hai là kiến thức có thể nằm trong trọng số LLM. Cổng PiT
được thiết kế để kiểm soát lớp thứ nhất theo hợp đồng dữ liệu; riêng cơ
chế lọc này không chứng minh đã loại bỏ rủi ro ở lớp thứ hai.

## 1.3. Phát biểu bài toán nghiên cứu

Đầu vào của một lượt phân tích gồm doanh nghiệp, thời điểm quyết định,
horizon đánh giá và cấu hình hệ thống. Tập bằng chứng có nhiều tài liệu
và nhiều phiên bản của cùng một tài liệu. Mỗi phiên bản cần được định
danh và gắn thông tin về khả năng sử dụng tại thời điểm phân tích.

Gọi \(D\) là tập các phiên bản tài liệu, \(t\) là thời điểm quyết định
và \(a(d)\) là thời điểm hoặc cận khả dụng của phiên bản \(d\). Tập ứng
viên theo thời gian được biểu diễn ở mức khái niệm như sau:

\[
D_t = \{d \in D \mid a(d) \leq t\}.
\]

Điều kiện này cần đi kèm kiểm chứng về nguồn thời gian và đúng phiên bản
bytes. Một ngày được ghi trong tên tệp không tự xác định \(a(d)\). Thời
điểm hệ thống tải tài liệu cũng không tự chứng minh tài liệu đã khả dụng
ở một ngày lịch sử. Nếu thông tin khả dụng chưa đủ tin cậy, tài liệu phải
được cách ly hoặc đưa vào một chế độ khảo sát có nhãn rõ ràng.

Ví dụ minh họa: một báo cáo trình bày kết quả năm 2024 nhưng được công bố
sau ngày 31/12/2024 không tự trở thành bằng chứng hợp lệ cho quyết định
tại ngày 31/12/2024. Năm được báo cáo và thời điểm thông tin khả dụng có
vai trò khác nhau. Đây là ví dụ khái niệm, không phải một sự kiện công bố
cụ thể đã được xác minh trong dataset.

Đầu ra phân tích cần giữ nhận định, bằng chứng hỗ trợ, giới hạn thông tin
và trạng thái xác minh. Với đầu ra dự báo, hệ thống sử dụng UP, DOWN hoặc
ABSTAIN theo protocol. ABSTAIN thể hiện việc không đưa ra dự đoán; không
được dùng như một lớp nhãn thật thứ ba để làm tăng chỉ số phân loại.
Đầu ra phân tích và quyết định giao dịch cũng được tách biệt: nhận định
được hỗ trợ chưa có nghĩa một lệnh có thể khớp ở giá tham chiếu.

## 1.4. Mục tiêu và câu hỏi nghiên cứu

Mục tiêu tổng quát là xây dựng và đánh giá một khung phân tích phân cấp
có truy xuất bằng chứng cho cổ phiếu Việt Nam, trong đó quyền sử dụng
bằng chứng được kiểm soát theo thời gian và phiên bản. Hệ thống cần cho
phép truy nguyên quyết định, tái lập phép kiểm tra và biểu diễn việc
thiếu bằng chứng một cách có cấu trúc.

Các mục tiêu cụ thể của thiết kế gồm chuẩn hóa bằng chứng và lịch sử
phiên bản; kiểm soát quyền truy cập qua gateway; tổ chức truy xuất và
phân vai; đối soát trích dẫn, số liệu và ngữ cảnh; biểu diễn rủi ro và
quyền từ chối; đánh giá với các đối chứng trong cùng điều kiện đã khóa.
Đây là các mục tiêu của toàn đề tài, không phải danh sách chức năng đã
hoàn thành ở thời điểm viết bản thảo.

Các câu hỏi nghiên cứu chính được đặt ra như sau:

1. Kiểm soát thời gian và phiên bản tại các điểm đưa dữ liệu vào hệ thống
   thay đổi mức phơi nhiễm bằng chứng không hợp lệ như thế nào?
2. Kiến trúc phân vai và ngữ cảnh có cấu trúc tạo khác biệt gì so với một
   agent trong cùng điều kiện dữ liệu, model và ngân sách?
3. Đối soát bằng chứng ảnh hưởng thế nào đến phát biểu không được hỗ trợ,
   khả năng từ chối và độ phủ câu trả lời?
4. Các thay đổi về retrieval, graph, verifier và memory ảnh hưởng ra sao
   đến chất lượng, chi phí và độ ổn định của hệ thống?

Một kết quả âm vẫn có giá trị khi protocol và giới hạn được trình bày
đầy đủ. Ví dụ, việc tăng số agent mà không cải thiện chất lượng có thể
cho thấy chi phí phối hợp hoặc chất lượng đầu vào là yếu tố chi phối.
Không giả định trước PiT-HAF sẽ vượt mọi baseline hoặc tạo lợi nhuận.

## 1.5. Phạm vi và các khái niệm vận hành

Thị trường chính của đề tài là Việt Nam. Báo cáo doanh nghiệp, công bố,
tin tức và dữ liệu giá được xử lý theo loại nguồn, đơn vị và ngữ cảnh
phù hợp. FPT, HPG và VCB là các doanh nghiệp của bộ phát triển đang có;
chúng không tự đại diện cho thị trường hoặc universe thực nghiệm cuối.

LLM được dùng dưới dạng đã huấn luyện sẵn. Nhiều vai trò có thể dùng
chung một model và chạy tuần tự theo ngân sách hữu hạn. Số model đang
chạy không phải số agent về mặt chức năng; ngược lại, đặt tên nhiều
prompt không tự chứng minh đã có một kiến trúc agent phân cấp hoàn chỉnh.

Trong đề tài, cần phân biệt các trạng thái bằng chứng sau:

| Trạng thái | Ý nghĩa trong phạm vi hệ thống |
|---|---|
| Đã thu thập | Có bản ghi hoặc bytes được lưu, chưa đủ điều kiện sử dụng lịch sử |
| Đủ điều kiện PiT | Đáp ứng policy thời gian/phiên bản của lượt phân tích cụ thể |
| Ô ứng viên | Đọc được các trường liên quan và locator, chưa xác nhận đủ ngữ nghĩa |
| Model chọn ứng viên | Model chọn một ID trong context, chưa tạo ra ground truth |
| Đối chiếu độc lập | Có đánh giá nguồn và ngữ nghĩa theo quy trình, tách khỏi output cần chấm |

Các trạng thái này không được đồng nhất. Đặc biệt, hash khớp xác nhận
tính toàn vẹn theo bytes được kiểm; không xác nhận tài liệu đúng về
nội dung, người phát hành hoặc ý nghĩa tài chính. Một locator khớp từ
gốc cũng không tự chứng minh chỉ tiêu được chọn trả lời đủ câu hỏi.

## 1.6. Hướng đóng góp và cách kiểm chứng

Hướng đóng góp của PiT-HAF nằm ở đặc tả và đánh giá một hệ thống có
lineage bằng chứng xuyên các thành phần trong bối cảnh dữ liệu Việt Nam.
Phần kế thừa gồm RAG, phân vai và các ý tưởng ngữ cảnh từ nghiên cứu liên
quan. Phần hiện thực kỹ thuật gồm hợp đồng dữ liệu, gateway, kiểm chứng
nguồn, điều phối, lưu vết và giao diện quan sát. Giá trị nghiên cứu của
các cơ chế cần được đánh giá riêng, không suy từ việc đã viết nhiều module.

Để kiểm chứng, các biến thể cần được chạy trên cùng cohort và cách chia
dữ liệu đã khóa. Nhãn lợi suất tương lai phục vụ evaluator phải được
tách khỏi đầu vào agent. Các phép ablation cần nêu thành phần bị bỏ,
ngân sách và cách khởi tạo, tránh việc cải thiện retrieval ở một nhánh
nhưng quy toàn bộ chênh lệch kết quả cho số lượng agent.

Đối với bằng chứng, đánh giá cần có tập được đối chiếu theo rubric.
Các chỉ số như tính hợp lệ của citation, mức hỗ trợ claim và độ phủ
không thể được thay thế bằng tỷ lệ JSON hợp lệ. Đối với dự báo, cần báo
coverage và abstention cùng metric phân loại; đối với chiến lược, cần
tách lợi suất nhãn khỏi kết quả thực thi sau chi phí và các ràng buộc
được mô hình hóa.

Các phép kiểm nhạy thứ tự cũng có vai trò trong đánh giá hành vi. Nếu
model luôn chọn C1, cần so sánh định danh ô thực sự được chọn sau khi
đảo danh sách hoặc đổi mã hiển thị. Hai kết quả cùng mang mã C1 có thể
tham chiếu hai ô khác nhau. Phép thử này khảo sát tính ổn định trước
cách trình bày, không trực tiếp đo độ đúng của câu trả lời.

## 1.7. Cơ sở hiện có và giới hạn của bản thảo

Mốc dữ liệu và phần mềm trước phép thử thứ tự ô được đối chiếu từ các
artifact đã lưu trong repository:

| Thành phần được đối chiếu | Kết quả đang có | Giới hạn diễn giải |
|---|---|---|
| Corpus v0.5 | 30.939 tài liệu: 264 PDF, 675 bài trực tiếp, 30.000 bài nhập | Quy mô corpus không phải số mẫu thực nghiệm hợp lệ |
| Bộ phát triển v0.2 | 24 câu FPT/HPG/VCB và 72 tham chiếu | Chưa có nhãn người xác nhận độc lập |
| Chuẩn bị ô v0.11 | 10/24 câu có bổ sung năm có context | Đủ trường hình học chưa phải đúng về ngữ nghĩa |
| Chọn ô Qwen | 10 lượt gọi chọn 10 ứng viên; 14 câu thiếu context | Ứng viên vẫn cần đối chiếu, chưa có semantic accuracy |
| PiT strict trong batch | 24 lượt không có context hoặc gọi model | Chưa có cohort dữ liệu thật đủ điều kiện strict |

Nguồn đối chiếu là [corpus data card](../../data/corpus/v0.5/DATA_CARD.md),
[bộ case](../../data/development/v0.2/DATA_CARD.md) và
[batch chọn ô](../../data/development/prepared-selection-v0.1/DATA_CARD.md).
Các số này mô tả development tại mốc đã ghim, không phải kết quả trên
test độc lập hoặc toàn bộ kiến trúc PiT-HAF.

Những giới hạn này xác định cách diễn đạt các kết luận trong luận văn.
Khi chưa có cohort đủ điều kiện lịch sử, không thể công bố kết quả
backtest strict như thể dữ liệu đã được xác minh. Khi chưa có nhãn độc
lập, không thể dùng những lựa chọn của chính model làm đáp án để chấm
model đó. Việc hệ thống từ chối trong điều kiện thiếu bằng chứng cần
được báo cáo cùng nguyên nhân và độ phủ, thay vì bị xóa khỏi thực nghiệm.

Chương này đặt nền tảng cho việc mô tả phương pháp và hiện thực. Các
kết luận về hiệu quả từng thành phần, độ đúng và khả năng dự báo phải
dựa trên kết quả thực nghiệm tương ứng; chúng chưa được khẳng định
bằng bản thảo tổng quan này.

## Tài liệu tham khảo của chương

1. Patrick Lewis và cộng sự. 2020. *Retrieval-Augmented Generation for
   Knowledge-Intensive NLP Tasks*. NeurIPS 2020.
   [Bản arXiv v4](https://arxiv.org/abs/2005.11401v4).
2. Chenhui Li và Weihai Lu. 2026. *Decoding the Market's Pulse:
   Context-Enriched Agentic Retrieval Augmented Generation for Predicting
   Post-Earnings Price Shocks*. EACL, trang 3055–3073.
   [Nguồn ACL](https://aclanthology.org/2026.eacl-long.141/).
3. Mostapha Benhenda. 2026. *Look-Ahead-Bench: a Standardized Benchmark of
   Look-ahead Bias in Point-in-Time LLMs for Finance*.
   [arXiv:2601.13770v1](https://arxiv.org/abs/2601.13770v1).
4. Xiangyu Li, Yawen Zeng, Xiaofen Xing, Jin Xu và Xiangmin Xu. 2025.
   *Profit Mirage: Revisiting Information Leakage in LLM-based Financial
   Agents*. [arXiv:2510.07920v1](https://arxiv.org/abs/2510.07920v1).
