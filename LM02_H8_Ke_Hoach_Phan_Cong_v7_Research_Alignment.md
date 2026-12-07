**PHÂN CÔNG & LỘ TRÌNH NGHIÊN CỨU**

# LM02 — H8 | KẾ HOẠCH TRIỂN KHAI V7 (RESEARCH ALIGNMENT)

*Evidence- and Formula-Grounded Verification for Vietnamese Financial Table Question Answering*

Bản cập nhật V6: sửa lỗi bảng, chia audit D2/D4 và cân bằng Nhân–Long–Trang \| 07/12/2026 \| Nhân • Linh • Trang • Long \| Seminar → Thực nghiệm → ACL Short Paper

Bản V7 — Research Alignment (07/12/2026): chỉ bổ sung cơ sở nghiên cứu, vai trò hai bài báo tham khảo và định vị P1 (mục 1.4, 4, 7, 9, 11). Phân công, mốc D2/D4, G0–G4, dữ liệu, baseline, module, schema và quy tắc verdict giữ nguyên như V6.

QUYẾT ĐỊNH KHÓA: Toàn bộ benchmark, câu hỏi, ngữ cảnh bảng, câu trả lời ứng viên và đánh giá chính đều bằng tiếng Việt trên số liệu tài chính Việt Nam. Không phụ thuộc ViNumQA; không phát triển OCR. Báo cáo nộp viết tiếng Anh theo mẫu ACL Short Paper.

| **THÀNH VIÊN** | **MẢNG SỞ HỮU CHÍNH**                                                                                             | **VAI TRÒ DỰ PHÒNG**                           |
|----------------|-------------------------------------------------------------------------------------------------------------------|------------------------------------------------|
| Linh           | Research lead; Question Specification, Formula Registry, safe executor, B2, ý tưởng P1                            | Rà công thức, QA pilot và review phần khoa học |
| Nhân           | Dữ liệu Việt; QA/gold generator độc lập P1; audit D2 (4 tệp), D4 (3 tệp), tập U; 50% kiểm PDF TEST; nội dung slide dữ liệu + references. | Shared model client và kiểm tra nhãn           |
| Trang          | Gold policy, auto-label + audit, evaluator, E1–E3, thống kê; 50% kiểm PDF TEST và xử lý chênh lệch.               | Chạy E4 từ cache và kiểm tra reproducibility   |
| Long           | Generator/cache; B0 + B1 (LLM Judge); Evidence/Period/Unit Checks; tích hợp P1/E4; đóng gói.                      | Mock client, kiểm thử giao tiếp và README      |

Mốc nội bộ: khóa toàn bộ sản phẩm D24 = 30/12/2026; D25 = 31/12 chỉ dự phòng/nộp. D1 = 07/12, D2 = 08/12, D3 = 09/12.

## 1. Bài toán, RQ và nguyên tắc nghiên cứu

### 1.1. Bài toán H8

Input: câu hỏi tiếng Việt + bảng BCTC Việt Nam có nguồn đối chiếu → LLM sinh candidate gồm đáp án, ô bằng chứng, phép tính và đơn vị → verifier xác minh theo ý nghĩa câu hỏi. Output: ACCEPT, REJECT hoặc ABSTAIN kèm lý do có cấu trúc. Nhóm nghiên cứu cơ chế kiểm chứng, không xây trợ lý đầu tư hay hệ thống OCR.

### 1.2. Câu hỏi nghiên cứu — phải xuất hiện trên seminar và paper

| **MÃ**      | **RESEARCH QUESTION**                                                                                                                       | **CÁCH TRẢ LỜI**                                                                          |
|-------------|---------------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------|
| RQ1         | LLM tự kiểm tra (B1) phát hiện bao nhiêu lỗi tự nhiên trong câu trả lời QA tài chính tiếng Việt?                                            | FAR, false rejection, accepted precision, coverage theo lỗi tự nhiên.                     |
| RQ2 — CHÍNH | Kiểm chứng dựa trên Question Specification + Formula Registry (P1) có giảm False Accept Rate so với B1/B2 ở cùng mức answer coverage không? | So sánh cùng candidate cache; đường risk–coverage hoặc điểm matched coverage, báo cáo CI. |
| RQ3         | Evidence/Period, Formula và Unit Checks giúp phát hiện những nhóm lỗi nào, và làm tăng ABSTAIN bao nhiêu?                                   | Ablation trên dev, confusion/error analysis, UNKNOWN rate và abstention reasons.          |

### 1.3. Phạm vi tối thiểu

- Bốn dạng QA: lookup, difference, growth (%) và tỷ trọng/biên lợi nhuận có định nghĩa nêu rõ; ưu tiên câu nhiều kỳ hoặc cần hai chỉ tiêu để tạo lỗi tự nhiên.

- Không trộn phạm vi báo cáo riêng/hợp nhất, quý/năm hoặc đơn vị chưa được xác minh; chỉ khai thác các trường mà nguồn bảo đảm.

- Gold answer, công thức và bằng chứng nằm ở evaluator/data annotation; verifier chỉ nhìn question + context + candidate, tuyệt đối không thấy gold.

### 1.4. Cơ sở nghiên cứu và định vị phương pháp (bổ sung V7)

#### 1.4.1. Vai trò hai bài báo tham khảo

| **BÀI BÁO**                                                                                                                                                              | **VAI TRÒ TRONG ĐỒ ÁN**                                                                                                                                                                                                                                                                                                                                                                                                                                       | **KHÔNG ĐƯỢC**                                                                                                                   |
|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------|
| **A — Nền tảng LM02.** Zhou, Ma, Friedrich, Mesgar (2026). *Table Question Answering in the Era of Large Language Models: A Comprehensive Survey of Tasks, Methods, and Evaluation.* ACL 2026 (Long), tr. 12161–12189. | Tài liệu khởi đầu do giảng viên cung cấp. Dùng để định nghĩa bài toán TQA, các hướng mô hình hóa (hiểu bảng, truy vấn phức tạp, bảng lớn, dữ liệu dị thể, tích hợp tri thức; agentic/tool-based với Python/SQL/calculator) và đánh giá (task performance, robustness, giải thích/suy luận). Survey ghi nhận module verification cho suy luận trung gian và vấn đề faithfulness của lời giải thích; H8 tiếp nối hai hướng này. | Không bắt buộc tái hiện thuật toán cụ thể nào trong survey (theo yêu cầu giảng viên).                                             |
| **B — Tham khảo phương pháp chính cho H8.** Guan, Chen, Meng, Liu (2026). *FinVerify: A Verification Framework for Financial Agents.* arXiv:2611.20423 (v1, 16/11/2026); NeurIPS 2026 Workshop “Who Verifies the Agents?”. | Khung kiểm chứng *numerical claim* tài chính dựa trên bằng chứng: LLM cấu trúc hóa claim + evidence, validator tất định kiểm các yêu cầu tài chính (temporal integrity, source fidelity, comparability, accounting integrity, financial-model fidelity), metric registry, Z3 khi có công thức chính thức; ACCEPT khi mọi check áp dụng đều đạt, REJECT khi vi phạm được chứng minh, ABSTAIN khi thiếu bằng chứng. | Không trình bày P1 là bản tái hiện đầy đủ FinVerify; không nhận các thành phần của FinVerify là đóng góp mới của nhóm. |

#### 1.4.2. Related Work — so sánh các hướng

| **HƯỚNG**                              | **KIỂM CÁI GÌ**                                                                                                                         | **GIỚI HẠN VỚI BÀI TOÁN H8**                                                                                                       | **TRONG ĐỒ ÁN** |
|----------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|-----------------|
| Direct LLM-based TQA                   | Không kiểm; LLM trả lời trực tiếp (hoặc qua Python/SQL/tool) từ bảng.                                                                    | Đáp án có thể sai chỉ tiêu/kỳ/công thức/đơn vị mà không có tín hiệu cảnh báo.                                                      | B0 (accept-all) |
| LLM-as-a-Judge / Self-Verification     | LLM đọc câu hỏi + bảng + candidate và phán đúng/sai.                                                                                     | Phán quyết không có bằng chứng truy vết; có thể bỏ sót lỗi số hoặc từ chối đáp án đúng.                                            | B1              |
| Calculation-Only Verification          | **Kiểm chứng phép tính:** biểu thức chạy được và kết quả khớp đáp án.                                                                    | Không biết công thức có đúng *ý nghĩa câu hỏi* không: `(500−400)/500` tính đúng nhưng sai mẫu số growth; số lấy sai kỳ vẫn “đúng”. | B2              |
| VeriFin (Hall et al., 2026)            | Neurosymbolic: neo giá trị vào XBRL facts, **xác lập công thức cần dùng độc lập với đáp án ứng viên**, Z3 kiểm ràng buộc số học.        | Phụ thuộc XBRL/SEC; tiếng Anh. Rất gần P1 về tư tưởng kiểm chứng độc lập với đáp án.                                                | Related Work    |
| FinGround (Guo et al., 2026)           | Hybrid retrieval trên văn bản + bảng, tách đáp án thành atomic claim, kiểm theo taxonomy 6 loại, **trích dẫn cấp đoạn văn và cấp ô bảng**; đánh giá khi mọi hệ thống nhận cùng retrieval. | Tài chính tiếng Anh; không nhắm BCTC Việt Nam hay câu hỏi tiếng Việt.                                                               | Related Work    |
| FinVerify (Guan et al., 2026)          | **Kiểm chứng bằng chứng + ràng buộc:** nguồn số liệu, kỳ, đơn vị/scale, đẳng thức kế toán, định nghĩa chỉ tiêu; verdict 3 lớp. Tự nêu kế thừa cơ chế grounding/recomputation từ VeriFin. | Thiết kế cho claim của financial agent trên filing Mỹ (SEC/XBRL), tiếng Anh; không nhắm bảng BCTC Việt Nam hay câu hỏi tiếng Việt. | Tham khảo cho P1 |
| P1 của nhóm                            | **Kiểm chứng bằng chứng** (ô bảng, kỳ, scope, đơn vị) + **kiểm chứng tính phù hợp của công thức với câu hỏi** (Question Spec + Formula Registry) + phép tính. | Phạm vi hẹp: 4 dạng phép toán, bảng BCTC Việt Nam có provenance.                                                                    | P1              |

Ba mức kiểm chứng cần phân biệt rõ trong seminar và paper: (1) **phép tính** — chương trình cho ra đúng con số; (2) **bằng chứng** — toán hạng là ô thật, đúng chỉ tiêu, kỳ, scope, đơn vị; (3) **công thức phù hợp câu hỏi** — phép toán và vai trò toán hạng đúng với điều câu hỏi yêu cầu. B2 chỉ làm (1); P1 làm cả ba.

**Kết quả FinVerify trên hai tập có bảng (Table 5 của bài, đã đối chiếu PDF):** n = 600 mỗi tập; FA = false accept, FR = false reject.

| Benchmark | Verifier  | Precision | FA | FR  | Abstain | Coverage |
|-----------|-----------|-----------|----|-----|---------|----------|
| FinQA     | FinVerify | 89,0%     | 49 | 46  | 83      | 86,2%    |
| FinQA     | LLM judge | 85,2%     | 26 | 333 | 24      | 96,0%    |
| TAT-QA    | FinVerify | 92,1%     | 43 | 13  | 39      | 93,5%    |
| TAT-QA    | LLM judge | 93,1%     | 15 | 338 | 5       | 99,2%    |

Hai verifier có coverage và hành vi khác nhau (judge từ chối rất nhiều câu đúng; FinVerify abstain nhiều hơn và accept nhiều câu sai hơn về số tuyệt đối), nên không thể kết luận phương pháp nào tốt hơn chỉ từ một metric. Với H8, **“P1 giảm FAR so với B1” là giả thuyết cần kiểm định**, không phải kết quả định trước.

**Limitations do chính FinVerify nêu (mục 6 của bài) và cách H8 xử lý trong phạm vi RQ hiện có:**

| Hạn chế của FinVerify                                                                                 | H8 xử lý (không thêm RQ/thí nghiệm mới)                                                                      |
|-------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------|
| Không ablate từng protocol, không báo kết quả theo protocol                                           | RQ3/E3: ablation bỏ lần lượt Evidence/Period, Formula, Unit trên dev; báo FA/FR theo reason code              |
| LLM judge không được cung cấp cùng bằng chứng như FinVerify                                           | RQ1/E1: B1 nhận **cùng** question + visible table context + candidate như P1 (cùng contract input)            |
| Abstain nhiều hơn baseline nhưng chưa có phân tích risk–coverage ở coverage tương đương               | RQ2: FAR ở matched coverage hoặc nearest-matched (mục 5.3), luôn kèm FRR và ABSTAIN riêng                     |
| Taxonomy lỗi in-sample, phân loại bằng một lần gọi LLM, phần lớn candidate từ một model                | Lỗi tự nhiên từ hai LLM; nhãn audit thủ công theo gold policy; test tách theo doanh nghiệp                    |

**Mã nguồn:** bài không cung cấp link code (đã rà PDF). Có một repository GitHub trùng tên “FinVerify” nhưng do người khác duy trì với phương pháp khác — **không** coi là code chính thức. Ghi trong paper: *official implementation not confirmed*.

#### 1.4.3. Research gap

Các hướng kiểm chứng tài chính hiện có (VeriFin, FinGround, FinVerify) cho thấy kiểm tra bằng chứng và ràng buộc có cấu trúc là hướng triển vọng; đồ án này **khảo sát việc áp dụng hướng đó cho numerical Table QA trên báo cáo tài chính doanh nghiệp Việt Nam**. Đóng góp chính được định vị là **một nghiên cứu thực nghiệm có kiểm soát** về việc thích nghi verification cho Table QA trên BCTC tiếng Việt — bằng chứng cấp ô được kiểm chứng, lỗi tự nhiên, so sánh công bằng (cùng input cho B1 và P1, matched coverage) và ablation từng thành phần — chứ không phải một framework verification mới. Phạm vi cụ thể:

- Bảng BCTC doanh nghiệp Việt Nam có đối chiếu nguồn.
- Câu hỏi, ngữ cảnh và đáp án bằng tiếng Việt.
- Kiểm chứng ở cấp ô dữ liệu (cell-level evidence).
- Kiểm tra toán hạng, kỳ kế toán, công thức và đơn vị.
- Đánh giá trên lỗi tự nhiên của LLM.

Nhóm **không khẳng định** đây là khoảng trống hoàn toàn chưa được nghiên cứu; chưa thực hiện khảo sát hệ thống về verification cho TQA tiếng Việt. Từng đặc điểm riêng lẻ **không phải là mới**: bằng chứng cấp ô đã có ở FinGround; công thức xác lập độc lập với đáp án đã có ở VeriFin; verdict 3 lớp và các check kỳ/đơn vị đã có ở FinVerify. Đóng góp nằm ở việc **kết hợp và đánh giá có kiểm soát** trên benchmark tiếng Việt, với Question Specification tiếng Việt và BCTC Việt Nam.

#### 1.4.4. Đóng góp dự kiến (chưa phải kết quả đã chứng minh)

1. Xây dựng benchmark numerical Table QA tiếng Việt từ dữ liệu BCTC Việt Nam có đối chiếu nguồn.
2. Thích nghi và triển khai quy trình verification có cấu trúc cho câu trả lời từ bảng tài chính.
3. So sánh B0, B1, B2 và P1 để đánh giá hiệu quả.
4. Phân tích các lỗi liên quan đến toán hạng, công thức, kỳ và đơn vị.

#### 1.4.5. Khác biệt phạm vi thực nghiệm so với FinVerify

FinVerify đánh giá trên các tập tiếng Anh (Agent Finance Reasoning, FinQA, TAT-QA, FinanceBench, XBRLFiling), kiểm số liệu với XBRL/SEC filing và dùng Z3 khi có công thức chính thức. Đồ án này: dữ liệu và câu hỏi tiếng Việt trên BCTC Việt Nam; bằng chứng là ô trong bảng logic nhiều năm có provenance (không có XBRL); chỉ 4 dạng phép toán định nghĩa rõ; safe executor whitelist thay cho Z3; candidate từ hai LLM và **main test chỉ dùng lỗi tự nhiên**; so sánh ở matched coverage với B1/B2. Kết quả của hai công trình **không so sánh trực tiếp** được. Chưa đưa số liệu thực nghiệm của VeriFin và FinGround vào bảng so sánh cho tới khi nhóm đọc kỹ Method/Experiments của hai bài.

#### 1.4.6. Quyết định chốt V7 và giới hạn thực nghiệm

- **V7 được chốt** về phạm vi nghiên cứu và triển khai; không tạo V8, không đổi phân công.
- **E3 giữ 3 nhóm ablation như V6** (owner: Trang). Chỉ tách Evidence và Period khi Trang đồng ý và có đủ dữ liệu thực nghiệm.

| **CẤU HÌNH** | **THÀNH PHẦN BỊ LOẠI BỎ**  | **MỤC ĐÍCH**                                           |
|--------------|----------------------------|--------------------------------------------------------|
| P1 Full      | Không bỏ thành phần nào    | Phương pháp đầy đủ                                     |
| E3-A         | Evidence + Period Checks   | Vai trò kiểm chứng bằng chứng và kỳ kế toán (gộp)      |
| E3-B         | Formula Check              | Vai trò kiểm chứng công thức                           |
| E3-C         | Unit Check                 | Vai trò kiểm chứng đơn vị                              |

- E3-A chỉ cho biết **tác động tổng hợp** của Evidence và Period; paper không được kết luận thành phần nào trong hai thành phần này đóng góp nhiều hơn.
- Mọi cấu hình dùng **cùng candidate cache, cùng tập dữ liệu và cùng quy tắc tính metric** (E3 chạy trên dev theo mục 5.2). Nếu một cấu hình làm thay đổi coverage, phải báo cả coverage lẫn FAR.
- **Đóng góp nghiên cứu** giữ trọng tâm ở: benchmark tiếng Việt, Question Specification tiếng Việt, kiểm chứng trên BCTC Việt Nam và đánh giá có kiểm soát.

## 2. Chiến lược dữ liệu tiếng Việt và cổng D2/D4

### 2.1. Chọn nguồn và phương án dự phòng

| **LỰA CHỌN**                          | **CÁCH SỬ DỤNG**                                                                                                                     | **QUYẾT ĐỊNH**                                                       |
|---------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------|
| A — Parquet thanhnp-uel               | Dữ liệu chuẩn hóa dạng long-format: ticker/year/statement/item_code/item_name/value, nguồn gốc dạng identifier; dựng lại bảng.       | Ưu tiên nếu xác minh được thời gian, đơn vị, scope và PDF.           |
| B — vnstock (KBS hoặc nguồn khả dụng) | Truy xuất báo cáo năm và chỉ tiêu có cấu trúc, ghi rõ bản thư viện, provider và tham số; kiểm tra metadata và đối chiếu PDF độc lập. | Dự phòng sau D2; kiểm tra điều kiện sử dụng, API, giới hạn truy cập. |
| C — PDF công bố chính thức            | Nhập tay một tập bảng BCTC nhỏ nếu A/B không đủ provenance; không xây OCR model.                                                     | Phương án bảo đảm có benchmark Việt dù bị chặn nguồn.                |

Không coi dữ liệu do API chuẩn hóa là dữ liệu gốc đã kiểm toán. Với B, phải lưu provider, version, năm/kỳ, loại báo cáo, đơn vị và đường dẫn PDF; nếu không xác minh được thì hạn chế loại câu hỏi, không suy đoán metadata.

### 2.2. Audit dữ liệu hai đợt: D2 quyết định nguồn, D4 rà soát nghiệp vụ

| **ĐỢT / NỘI DUNG CẦN XÁC MINH**                                                                                                | **BẰNG CHỨNG / FILE BÀN GIAO**                                                                                                                     |
|--------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------|
| \[D2 — 08/12\] Kho dữ liệu có những năm/kỳ nào, bao nhiêu công ty và các nhóm doanh nghiệp × loại BCTC × khung nhiều năm nào?  | data_profile.csv: phân bố theo ticker, statement, năm/kỳ; độ phủ các khung nhiều năm, số năm thực có và mẫu bảng.                                  |
| \[D2 — 08/12\] Đơn vị từng item_code và trường value là gì? EPS (VND/cổ phiếu), tỷ lệ % và các chỉ tiêu đặc biệt xử lý ra sao? | unit_audit.csv: unit_kind, scale, exceptions, chứng cứ nguồn; không mặc định mọi item dùng đơn vị tiền tệ chung.                                   |
| \[D2 — 08/12\] Phạm vi báo cáo riêng/hợp nhất, báo cáo năm/quý và khả năng đối chiếu nhất quán các kỳ như thế nào?             | scope_period_audit.csv: ticker, statement, fiscal_period, scope, xác minh bằng nguồn và trạng thái UNKNOWN nếu chưa rõ.                            |
| \[D2 — 08/12\] Có truy được từ source_file/source_sheet về PDF đúng doanh nghiệp, loại BCTC và các năm liên quan?              | source_manifest.csv: file nguồn, PDF URL/path, năm/kỳ, trang, phiên bản và mức độ khớp; ghi UNKNOWN nếu không truy được.                           |
| \[D4 — 10/12\] Quy ước dấu của chi phí và khoản giảm trừ như thế nào (âm, dương, dấu đảo theo nguồn)?                          | sign_convention.csv: item_code, expected_sign, kỳ/loại báo cáo, ví dụ kiểm tra, trường hợp bất thường; không tự đảo dấu toàn cột.                  |
| \[D4 — 10/12\] Chỉ tiêu nào do nhà cung cấp tính thêm, không có dòng tương ứng trong BCTC gốc?                                 | provider_derived.csv: item_code, source_label, is_provider_derived, công thức/nguồn nếu có; loại khỏi QA yêu cầu chứng cứ ô gốc khi chưa xác minh. |
| \[D4 — 10/12\] Tên item_name đã chuẩn hóa có khác cách ghi trong BCTC gốc? Có nhập nhằng đồng nghĩa không?                     | label_alignment.csv: item_code, standardized_name, original_pdf_label, match_status, notes; dùng để tránh nhầm chỉ tiêu.                           |

Quy tắc kiểm soát dữ liệu: hết D2 (08/12), Nhân chỉ cần nộp 4 tệp để quyết định nguồn: data_profile.csv, unit_audit.csv, scope_period_audit.csv và source_manifest.csv. Nếu không xác minh được metadata thiết yếu hoặc nguồn PDF cho pilot, D3 chuyển B (vnstock/KBS đã đối chiếu) hoặc C (bảng nhập từ PDF), không chờ Parquet. Hết D4 (10/12), Nhân nộp sign_convention.csv, provider_derived.csv và label_alignment.csv trước khi mở rộng sinh gold QA. Các mục UNKNOWN phải được ghi rõ; Linh phê duyệt chọn nguồn, Trang rà soát tác động đến chính sách gold.

## 3. Quy mô và quy trình xây benchmark 150–200 QA

### 3.1. Kiểm dữ liệu theo bảng, không kiểm PDF từng câu hỏi

Đơn vị bảng logic của benchmark: 1 doanh nghiệp × 1 loại báo cáo × 1 phạm vi báo cáo (riêng/hợp nhất) × 1 khung nhiều năm phù hợp (ví dụ 2022–2024). Mỗi bảng phải giữ tiêu đề chỉ tiêu, mã chỉ tiêu, năm/kỳ, đơn vị và nguồn. Không xây bảng độc lập theo từng năm, vì câu hỏi tăng trưởng/chênh lệch phải đối chiếu nhiều kỳ trong cùng một ngữ cảnh.

- Lớp 1 — Tự động kiểm tra tính nhất quán kế toán, khi đủ chỉ tiêu và phạm vi: ví dụ Tổng tài sản ≈ Nợ phải trả + Vốn chủ sở hữu; chỉ kiểm công thức khác khi đã xác nhận quy ước dấu, taxonomy và đơn vị. Ghi PASS/FAIL/NOT_APPLICABLE; đẳng thức khớp không chứng minh mọi ô đều đúng.

- Lớp 2 — Với MỖI bảng logic nhiều năm, kiểm tra đối chiếu ngẫu nhiên có chủ đích 3–5 giá trị thuộc những chỉ tiêu/năm khác nhau với PDF nguồn. Sai lệch chưa giải thích thì tạm ngừng dùng bảng để xử lý, kiểm tra thêm hoặc loại. Đây là kiểm tra mẫu, không phải xác nhận toàn bộ bảng.

- Chỉ sinh QA từ các ô có nguồn rõ ràng. Với TEST, đối chiếu PDF riêng cho 100% các ô gold evidence dùng trong phép tính/trả lời (ghi trang và chứng cứ): Nhân phụ trách 50% khối lượng, Trang phụ trách 50% còn lại và duyệt chéo các ca sai lệch/mơ hồ. Một ô có thể dùng chung cho nhiều QA, cần lưu nhật ký kiểm theo evidence_id thay vì kiểm lại theo từng câu. Với DEV, ô chưa đối chiếu riêng phải ghi verification_level; 20–30% câu hỏi được viết lại tự nhiên nhưng không thay đổi ý nghĩa/công thức.

Nhân sở hữu script generate_gold_qa.py: dựng bảng nhiều năm → chọn item_code/năm đã kiểm → sinh câu hỏi, gold_evidence, gold_formula, gold_answer, answer_unit. Script này độc lập với Question Specification, Formula Registry, B2 và P1, không import hoặc gọi code verifier; Trang kiểm toán nhãn bằng evaluator và rà soát thủ công theo policy. Nếu tính công thức bằng hai nhánh độc lập vẫn dùng cùng định nghĩa nghiệp vụ, phải ghi rõ và kiểm tra chéo để hạn chế lỗi chung.

### 3.2. Khối lượng, phân tách và giới hạn thống kê

| **THÀNH PHẦN**         | **MỨC MỤC TIÊU**                                                                 | **LƯU Ý**                                                                                                  |
|------------------------|----------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|
| Bảng logic có nguồn rõ | 10–15 bảng theo doanh nghiệp × loại BCTC × khung nhiều năm, từ 8–12 doanh nghiệp | Kiểm nhất quán tự động và đối chiếu 3–5 ô/bảng; gold evidence trên TEST kiểm đủ 100%, Nhân–Trang chia đôi. |
| Gold QA tiếng Việt     | 150–200 QA; mốc tối thiểu khả dụng 100–120 nếu gate chất lượng không đạt         | Công thức và đáp án được sinh độc lập từ item_code/kỳ; đa dạng câu, chú ý tương quan trong cùng bảng.      |
| Test độc lập           | 80–100 QA ở ≥4 doanh nghiệp giữ riêng; phần còn lại dùng dev                     | Tách theo doanh nghiệp; 100% ô evidence của TEST kiểm PDF, chia 50% Nhân / 50% Trang; có log nguồn.        |
| Candidate answers      | Mục tiêu 2 LLM (một nhỏ ~3–4B, một mạnh hơn); lưu tất cả output vào cache        | Không giả định số lỗi tự nhiên; báo cáo count thực tế cho từng nhóm.                                       |
| Thống kê               | Bootstrap theo question_id; thêm phân tích độ nhạy theo doanh nghiệp/bảng        | Câu sinh từ một bảng có tương quan; CI theo question có thể quá hẹp.                                       |

150–200 QA không đồng nghĩa 150–200 bằng chứng độc lập: các QA trong cùng bảng nhiều năm có thể chia sẻ toán hạng. Paper phải ghi số doanh nghiệp, bảng logic, số năm, số QA, số candidate, số lỗi tự nhiên và CI/sensitivity theo doanh nghiệp/bảng.

### 3.3. Hợp đồng dữ liệu, provenance và test lock

| **FILE**              | **TRƯỜNG TỐI THIỂU / QUY TẮC**                                                                                                                                                               |
|-----------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| tables_verified.jsonl | table_id, ticker, statement, scope, years\[\], fiscal_periods\[\], unit_by_item, rows×years matrix, pdf_refs_by_year, identity_checks, sample_pdf_checks, verification_level                 |
| qa_gold.jsonl         | question_id, table_id, company, question_vi, gold_evidence_ids (item_code+year+source), gold_formula, gold_answer, answer_unit, qa_generation_version, gold_source=independent_script, split |
| candidates.jsonl      | candidate_id, question_id, model_id, prompt_version, raw_output, parsed_answer, evidence_refs, program, claimed_unit, timestamp/config; cache immutable                                      |
| labels.jsonl          | candidate_id, gold_verdict, error_types, label_method, review_status, reviewer, adjudication_note; không xuất sang verifier                                                                  |
| u_stress.jsonl        | case_id, base_question_id, context_removed, remaining_sources_checked, gold_verdict=ABSTAIN, reviewer, reason                                                                                |

## 4. Phương pháp P1 — tách ý tưởng và cài đặt

Pipeline: Vietnamese Question → Question Specification → candidate evidence/program → Evidence/Period/Unit Checks + Formula Registry + safe executor → ACCEPT / REJECT / ABSTAIN. Cấu trúc code dùng giao diện module thay vì Long tích hợp toàn bộ theo kiểu thủ công.

**Nguồn gốc thiết kế (bổ sung V7, không đổi kiến trúc/giao diện/logic verdict):**

| **THÀNH PHẦN P1**                          | **LẤY CẢM HỨNG TỪ**                                                                                                                       | **NHÓM TỰ THIẾT KẾ / ĐIỀU CHỈNH**                                                                                                                                  |
|--------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Verdict 3 lớp ACCEPT/REJECT/ABSTAIN        | FinVerify: accept khi mọi check áp dụng đều đạt, reject khi vi phạm được chứng minh, abstain khi thiếu bằng chứng.                       | Thứ tự REJECT > ABSTAIN > ACCEPT, reason codes và cách đo ABSTAIN cho bài toán TQA tiếng Việt.                                                                      |
| Evidence / Period-Scope / Unit-Scale Checks | FinVerify: source fidelity, temporal integrity, comparability (kỳ, đơn vị, scale, thực thể); FinGround: trích dẫn cấp ô bảng.                | Kiểm theo ô (item_code × năm) trong bảng logic có provenance; scope riêng/hợp nhất; đơn vị VND/nghìn/triệu/tỷ, EPS, %; thiếu metadata → UNKNOWN.                   |
| Formula Registry                           | FinVerify: metric registry / authorized definition; VeriFin: xác lập công thức độc lập với đáp án ứng viên.                                  | 4 phép toán (lookup, difference, growth, share/margin) và so khớp **vai trò toán hạng** với đặc tả câu hỏi; loại công thức mơ hồ khỏi phạm vi.                       |
| Question Specification                     | —                                                                                                                                            | Nhóm thiết kế: phân tích câu hỏi tiếng Việt (rules-first) thành metric, kỳ, scope, phép toán, đơn vị output; UNKNOWN khi không chắc.                                |
| Safe executor (calculation.py)             | Ý tưởng chung tính lại chương trình của candidate (FinVerify re-execute program).                                                            | Executor whitelist thay cho Z3, vì bảng BCTC Việt Nam không có XBRL calculation linkbase.                                                                          |

**Vì sao cần Question Specification + Formula Registry cho câu hỏi tài chính tiếng Việt:** cùng một phép tính có nhiều cách diễn đạt (“tăng bao nhiêu phần trăm”, “tốc độ tăng trưởng”, “chiếm bao nhiêu phần trăm”, “so với năm …”), và kỳ gốc/kỳ so sánh nằm trong ngôn ngữ câu hỏi chứ không nằm trong bảng. Không có đặc tả câu hỏi thì verifier không biết toán hạng nào phải đóng vai trò mẫu số hay kỳ gốc.

**Vì sao phép tính đúng chưa đủ:** candidate `(500 − 400) / 500 × 100 = 20%` tính đúng nhưng sai mẫu số tăng trưởng; candidate lấy số 400 thuộc chỉ tiêu/kỳ khác vẫn qua được kiểm tra số học. Vì vậy B2 chỉ là baseline kiểm chứng phép tính; P1 cần thêm kiểm chứng bằng chứng và công thức theo câu hỏi.

**UNKNOWN và thiếu bằng chứng:** giữ nguyên quy tắc ở mục 4.1 — lỗi được chứng minh → REJECT; Question Spec/metadata UNKNOWN hoặc thiếu bằng chứng mà không có lỗi xác định → ABSTAIN, được log theo `spec_unknown_rate` và `abstain_by_reason`.

| **THÀNH PHẦN**         | **LEAD**                                 | **ĐẦU VÀO → ĐẦU RA / PHẠM VI**                                                                                                                           |
|------------------------|------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------|
| Question Specification | Linh                                     | question_vi, metadata → {metric, periods, scope, operation, operands, output_unit, confidence/status}; rules-first, fallback LLM có ghi rõ model/prompt. |
| Formula Registry       | Linh                                     | Spec → phép toán chuẩn/các toán hạng hợp lệ; lookup, difference, growth, share/margin; định nghĩa không mơ hồ.                                           |
| calculation.py / B2    | Linh                                     | Chỉ dùng phép toán whitelist và kiểm tra số/cú pháp; B2 không kiểm semantic formula như P1; ≥12 unit tests.                                              |
| Evidence Check         | Long                                     | candidate evidence ref → ô có thật, đúng row/metric; không chấp nhận chỉ vì số tồn tại ở bảng bất kỳ.                                                    |
| Period / Scope Check   | Long                                     | Đối chiếu kỳ/năm, doanh nghiệp, scope trên candidate evidence với Question Spec và nguồn.                                                                |
| Unit / Scale Check     | Long                                     | Đối chiếu đơn vị bảng, chuyển đổi được phép, scale output; UNKNOWN nếu không chứng minh được.                                                            |
| P1 orchestrator        | Long triển khai; Linh review phương pháp | Gom outputs, kiểm tra công thức/ngữ nghĩa theo registry, hợp nhất verdict + reason code; test với mock data.                                             |

### 4.1. Quy tắc verdict và UNKNOWN

| **TRẠNG THÁI** | **QUY TẮC**                                                                                                                                                      |
|----------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| ACCEPT         | Đủ bằng chứng, đúng kỳ/scope/chỉ tiêu, đúng chương trình và đơn vị; tất cả điều kiện thiết yếu được xác minh.                                                    |
| REJECT         | Có ít nhất một sai lệch chứng minh được (sai toán hạng/kỳ, sai công thức, sai phép tính, sai đơn vị). REJECT ưu tiên nếu vừa thiếu dữ liệu vừa phát hiện lỗi rõ. |
| ABSTAIN        | Không đủ bằng chứng hoặc Question Spec/metadata là UNKNOWN và không có lỗi xác định nào để REJECT.                                                               |

Bắt buộc theo dõi \`spec_unknown_rate\` và \`abstain_by_reason\`. Nếu dùng LLM fallback cho Question Spec: khóa model_id, temperature, prompt_hash; không gọi lần nữa ở lúc test ngoài cùng giao thức. UNKNOWN có thể làm giảm coverage chứ không phải trực tiếp cải thiện verification.

## 5. Candidate labels, baseline và thiết kế đánh giá

### 5.1. Nhãn tự động có kiểm soát, Trang làm kiểm toán

Nhân tạo gold_answer, gold_formula và gold_evidence bằng script riêng dựa trên dữ liệu tài chính được kiểm; Trang sử dụng các nhãn đó tại evaluator để tự động đối chiếu candidate, tạo ACCEPT/REJECT sơ bộ và các loại lỗi. Script kiểm nhãn có thể chia sẻ format/schema nhưng KHÔNG dùng code P1/Formula Registry để sinh đáp án gold; B1, B2 và P1 không thấy các trường gold. Câu đáp án số trùng nhưng chứng cứ sai phải REJECT hoặc chuyển review theo policy.

- Trang và Nhân kiểm tra ngẫu nhiên ít nhất 20% trên các nhóm công ty/loại câu/lỗi, đồng thời kiểm tra 100% ca mơ hồ, không parse được, có conflict hoặc số bằng nhau nhưng chứng cứ khác.

- Những nhãn không phân giải rõ sau audit được gắn REVIEW_REQUIRED và loại khỏi main test cho đến khi adjudicate; không cho auto-label thành ACCEPT chỉ vì khớp answer.

- Tập U thiếu bằng chứng do Nhân tạo bằng cách xóa cả các đường suy luận thay thế; Trang duyệt và chỉ gán ABSTAIN khi context nhìn thấy thực sự không đủ chứng minh hay bác bỏ.

### 5.2. Baselines và experiments

| **MÃ** | **PHƯƠNG PHÁP / THÍ NGHIỆM**                                                                  | **LEAD**                      |
|--------|-----------------------------------------------------------------------------------------------|-------------------------------|
| B0     | Accept-all, mọi candidate đều được chấp nhận; mốc nền                                         | Long                          |
| B1     | LLM-as-a-Judge tiếng Việt, cùng candidate cache, có verdict và confidence nếu hỗ trợ          | Long                          |
| B2     | Calculation-only: safe executor và consistency check, không biết công thức đúng nghĩa câu hỏi | Linh                          |
| P1     | Full verifier: Question Spec, Evidence/Period/Unit, Formula Registry và Calculation           | Linh (method) + Long (code)   |
| E1     | Main: lỗi tự nhiên hai model; FAR, FRR, Accepted Precision, Coverage, counts, CI              | Trang                         |
| E2     | Phân tích theo sai kỳ/toán hạng, sai công thức, sai đơn vị; synthetic chỉ phụ trợ             | Trang                         |
| E3     | Ablation trên dev: bỏ Evidence/Period, Formula hoặc Unit mỗi lần một thành phần               | Trang                         |
| E4     | End-to-end QA trên cùng candidate cache: đúng/được chấp nhận/từ chối theo question            | Long, Trang chạy được offline |
| U      | Stress test thiếu bằng chứng (ABSTAIN) báo cáo riêng; macro-F1 và confusion matrix 3 lớp      | Nhân tạo + Trang audit        |

*Bổ sung V7 — tiêu chí so sánh công bằng (làm rõ, không thêm thí nghiệm):* (1) B1 nhận cùng question + visible table context + candidate như P1, không ít bằng chứng hơn; (2) E3 báo kết quả theo từng thành phần bị bỏ (Evidence/Period, Formula, Unit), kèm FA/FR theo reason code; (3) mọi so sánh FAR luôn kèm FRR, ABSTAIN và coverage.

*Bổ sung V7 — phạm vi so với FinVerify:* B0/B1/B2/P1, E1–E4 và U giữ nguyên. Khác FinVerify (tập tiếng Anh, XBRL/SEC, Z3), thực nghiệm của nhóm dùng bảng BCTC Việt Nam và câu hỏi tiếng Việt, bằng chứng cấp ô có provenance, 4 dạng phép toán, main test chỉ trên lỗi tự nhiên từ hai LLM; vì vậy không so sánh trực tiếp số liệu với FinVerify (xem mục 1.4.5).

### 5.3. Protocol thống kê và tránh kết luận ảo

- Báo cáo FAR = số candidate sai bị ACCEPT / số candidate sai; FRR = số candidate đúng bị REJECT; trình bày ABSTAIN riêng, không âm thầm gộp thành REJECT.

- RQ2: so FAR ở mức coverage tương đương nếu các phương pháp có score/ngưỡng; nếu chỉ có verdict rời rạc, báo nearest-matched coverage và phần chênh lệch coverage, không tuyên bố so sánh cùng coverage khi chưa khớp.

- Có bootstrap theo question_id ghép cặp giữa B1/B2/P1; thêm bootstrap/sensitivity ở cấp doanh nghiệp hoặc bảng khi đủ cluster và ghi rõ hạn chế nếu ít cluster. Không coi 2 answers của cùng question là độc lập.

- Main test chỉ gồm lỗi tự nhiên từ 2 LLM; lỗi tạo chủ động và tập U dùng báo cáo phụ/chẩn đoán. Test cố định, không sửa prompt, formula hay thresholds sau khi nhìn kết quả test.

## 6. Phân công công việc cân bằng của 4 thành viên

| **THÀNH VIÊN** | **KỸ THUẬT, DỮ LIỆU VÀ ĐÁNH GIÁ**                                                                                                                                                                                                                                                 | **SEMINAR / PAPER**                                                                                |
|----------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| Linh           | L01 problem + RQs; L02 Question Spec; L03 Formula Registry, calculation.py/B2, ≥12 unit test; L04 method review P1; L05 kiểm soát G0–G4, tổng biên tập.                                                                                                                           | Slide 1–4, 11, 15; Abstract, Intro, Problem, phần ý tưởng Method, Conclusion, biên tập ACL.            |
| Nhân           | N01: audit D2 (profile/unit/scope/source) và D4 (dấu chi phí, provider-derived, tên chỉ tiêu); N02: dựng bảng nhiều năm + generate_gold_qa.py độc lập P1 (150–200 QA); N03: kiểm đẳng thức, PDF mẫu 3–5 ô/bảng và 50% evidence TEST; N04: tập U; N05: hỗ trợ kiểm nhãn / dữ liệu. | Nội dung slide 7–9, 17 (Trang dựng slide); Experimental Setup: dữ liệu, QA generation độc lập, audit và provenance. |
| Trang          | T01 gold policy; T02 auto-label candidate + audit ≥20% và toàn bộ ca mơ hồ; T03 evaluator; T04 E1–E3, bootstrap và biểu đồ; T05 khóa test, 50% PDF evidence TEST, adjudication & error analysis.                                                                                  | Slide 5–6, 12–14; Related Work, Results & Analysis, References review.                             |
| Long           | G01 repo/schema/client; G02 generator 2 LLM + cache; G03 B0 và B1 LLM-as-a-Judge (D10–D16); G04 Evidence/Period/Unit Checks; G05 P1 orchestrator, E4, README và đóng gói.                                                                                                         | Slide 10, 16; Implementation trong Method, model/config trong Setup.                               |

Mỗi mã việc có một owner rõ ràng. Đặc biệt, Nhân có quyền sở hữu và tự triển khai generate_gold_qa.py, Trang kiểm định chất lượng nhãn; không dùng P1, Question Specification hay Formula Registry làm nguồn sự thật cho gold. Reviewer chỉ kiểm tra và phê duyệt; không thay owner.

### 6.1. Quy trình PR và bảo vệ `main` (cập nhật 07/12)

`main` được bảo vệ, áp dụng cho mọi người kể cả admin: không push thẳng, không force-push. Mọi thay đổi (code, dữ liệu, tài liệu) đi qua pull request; CI phải qua; không bắt buộc người khác duyệt trước G3.

| **BƯỚC** | **VIỆC CẦN LÀM** |
|----------|------------------|
| 1. Tạo nhánh | Mỗi issue một nhánh từ `main` mới nhất, tên `<người>/<số issue>-<mô tả>`, ví dụ `nhan/10-gold-pilot`. |
| 2. Làm việc | Chỉ sửa file thuộc phần mình theo `.github/CODEOWNERS`; file chung (schema, `pyproject.toml`, `requirements.txt`) phải báo nhóm trước. Có unit test cho phần mới. |
| 3. Cập nhật | Mỗi ngày `git pull --rebase origin main`; tự sửa conflict trên nhánh của mình. |
| 4. Mở PR | Dùng mẫu PR, ghi `Closes #<số issue>`; PR nhỏ, gộp trong 1–2 ngày. |
| 5. CI | Check `test` phải qua: ruff, pytest, chặn verifier/generator đọc gold, chặn `generate_gold_qa.py` import code P1. |
| 6. Duyệt | Không bắt buộc duyệt trước khi gộp (để không phải chờ nhau); GitHub tự gắn Code Owner của phần bị sửa làm người xem, họ xem lại sau khi gộp. Từ khi khóa TEST (G3, 25–27/12) bật lại bắt buộc 1 người duyệt. |
| 7. Gộp | Nhánh phải cập nhật theo `main`; chỉ gộp kiểu squash; nhánh tự xóa sau khi gộp. |

Code Owners: Linh — `question_spec`, `formula_registry`, `calculation` và file mặc định; Nhân — `src/data/`; Long — `src/generation/`, các verifier còn lại; Trang — `src/eval/`. Không commit dữ liệu thô, cache candidate hay outputs vào code (xem `.gitignore`).

## 7. Seminar 17 slide — cập nhật owner

| **SLIDE** | **NỘI DUNG**                                                          | **OWNER** |
|-----------|-----------------------------------------------------------------------|-----------|
| 1–2       | Title & Motivation / Lý do cần kiểm chứng đáp án tài chính            | Linh      |
| 3–4       | Problem, Input/Output, ví dụ ACCEPT–REJECT–ABSTAIN                    | Linh      |
| 5–6       | Related Work (survey ACL 2026 làm nền TQA; Direct TQA, LLM-as-a-Judge, Calculation-only, FinVerify), research gap theo mục 1.4.3, RQ1–RQ3 | Trang     |
| 7–9       | Dữ liệu Việt, so với dữ liệu tài liệu tham khảo, kiểm chứng theo bảng, ví dụ QA, gold, split, hạn chế dữ liệu | Nhân      |
| 10        | Generator hai mô hình + candidate cache / giao tiếp module            | Long      |
| 11        | Question Spec, Formula Registry, các checks và quyết định 3 lớp; ghi rõ phần kế thừa từ FinVerify và phần nhóm tự thiết kế (mục 4) | Linh      |
| 12–13     | Baseline B0–P1, độ đo thường dùng và lý do chọn, E1–E4 và U           | Trang     |
| 14        | Kế hoạch phân tích kết quả: định lượng, định tính, ca khó             | Trang     |
| 15        | Hướng phát triển                                                      | Linh      |
| 16        | Timeline, risks, milestone và vai trò dự phòng                        | Long      |
| 17        | References (Nhân biên soạn nội dung; Trang dựng slide)                | Nhân      |

Seminar: tối đa 20 slide theo yêu cầu thầy; outline 17 slide phủ đủ 9 mục yêu cầu (cập nhật 07/12: thêm slide 14 phân tích kết quả, slide 15 hướng phát triển). **Cập nhật 07/12: S = 11/12/2026.** Linh soạn/duyệt outline S−4 (07/12); mỗi người gửi **nội dung** phần slide của mình cho **Trang** trước S−2 (09/12); **Trang làm toàn bộ slide/ghép deck** (chuyển từ Nhân để Nhân tập trung audit D2/D4); toàn nhóm duyệt, diễn tập S−1 (10/12); mỗi người trình bày phần mình. Không trình bày kết quả chưa được chạy như số liệu thật.

## 8. Timeline 3,5 tuần và gates kiểm soát

<table style="width:100%;">
<colgroup>
<col style="width: 14%" />
<col style="width: 21%" />
<col style="width: 21%" />
<col style="width: 21%" />
<col style="width: 19%" />
</colgroup>
<thead>
<tr class="header">
<th><strong>MỐC</strong></th>
<th><strong>LINH</strong></th>
<th><strong>NHÂN</strong></th>
<th><strong>TRANG</strong></th>
<th><strong>LONG</strong></th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td>D1–D2<br />
07–08/12</td>
<td>Khóa RQ, 4 công thức, spec fields; kiểm data với Nhân</td>
<td>D2: 4 file quyết định nguồn (profile, unit, scope, source); kết luận A/B/C. Ba audit dấu/provider/nhãn được chuyển sang D4.</td>
<td>Gold policy; auto-label design; test schema</td>
<td>Repo, shared client/mock; schema proposal</td>
</tr>
<tr class="even">
<td>D3–D7<br />
09–13/12</td>
<td>B2 + executor; Spec/parser; slide 1–4,11</td>
<td>D4: nộp sign_convention, provider_derived, label_alignment trước khi sinh QA diện rộng; sau đó 10–15 QA pilot qua generate_gold_qa.py, ≥2 bảng logic có audit; U pilot; slides.</td>
<td>Auto labels pilot, audit 20%, baseline evaluator; slide 5–6,12–13</td>
<td>D3 cache ≥30 natural candidates; generator batch; B0; Evidence/Period stub; slide 10/16</td>
</tr>
<tr class="odd">
<td>D8–D14<br />
14–20/12</td>
<td>Chốt Formula Registry, rule test, Method draft</td>
<td>≥100 QA gold từ bảng nhiều năm; kiểm đẳng thức + PDF mẫu 3–5 ô/bảng; chuẩn bị U stress; phối hợp sửa dữ liệu khi audit lỗi.</td>
<td>Auto labels + audit; metrics; dev results</td>
<td>D10–D16: triển khai B1 Judge trên candidate cache; Evidence/Period/Unit Checks; P1 orchestrator; batch generator.</td>
</tr>
<tr class="even">
<td>D15–D19<br />
21–25/12</td>
<td>Chốt Question Spec/Formula; dev error fixes</td>
<td>≥150 QA mục tiêu; cùng Trang đối chiếu 50% ô gold evidence của TEST bằng PDF; tổng hợp provenance/dataset card.</td>
<td>Cùng Nhân đối chiếu 50% ô gold evidence TEST; kiểm các ca bất đồng; khóa test 80–100 QA theo doanh nghiệp; E3 trên dev.</td>
<td>Hoàn tất B1 (D16), đóng băng cache; tích hợp P1/E4 và cấu hình chạy độc lập.</td>
</tr>
<tr class="odd">
<td>D20–D24<br />
26–30/12</td>
<td>Paper, Method/Abstract/Intro/Conclusion; final review</td>
<td>Dataset card, Setup data, nguồn công bố và links</td>
<td>E1/E2/E4, CI, error analysis, Results</td>
<td>Implementation/Setup, README, reproduce, đóng gói, smoke test</td>
</tr>
<tr class="even">
<td>D25<br />
31/12</td>
<td>Nộp/dự phòng; không thêm tính năng</td>
<td>Kiểm nguồn và file đính kèm</td>
<td>Khớp số liệu bài báo với logs</td>
<td>Kiểm link, archive và lỗi bàn giao</td>
</tr>
</tbody>
</table>

### 8.1. Gates và failover

| **GATE**    | **TIÊU CHÍ BẮT BUỘC**                                                                                                                                                                                         | **NẾU KHÔNG ĐẠT**                                                                                                                       |
|-------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------|
| G0 — D2     | D2: đủ 4 file profile/unit/scope/source để xác định năm, đơn vị, phạm vi và truy vết PDF pilot; quyết định nguồn A/B/C. Ba audit nghiệp vụ bổ sung phải xong D4 trước sinh gold QA diện rộng.                 | Chuyển vnstock/KBS hoặc bảng nhập từ PDF, không chờ dataset; ghi rõ metadata UNKNOWN và giới hạn các công thức không đủ nguồn.          |
| G1 — D3     | Schema khóa, shared client/mock, 30 candidate pilot thật hoặc ghi rõ mocks tách biệt                                                                                                                          | Trang dùng fixture để code evaluator; Linh/Long làm độc lập.                                                                            |
| G2 — D14    | D4 đã hoàn tất sign/provider/label; đến D14 có ≥100 QA từ script Nhân độc lập P1, identity checks và PDF mẫu 3–5 ô/bảng; B1 có bản thử nghiệm trên dev (hoàn thiện D16); B2/P1 modules chạy được; có U cases. | Giảm số công thức và số ngành trước khi giảm chuẩn gold; ưu tiên các chỉ tiêu có nguồn PDF, giữ một baseline dùng được.                 |
| G3 — D19–21 | Mục tiêu 150–200 QA; khóa test theo doanh nghiệp (80–100 QA nếu đủ); 100% các ô gold evidence TEST đối chiếu PDF do Nhân/Trang chia đôi; đủ candidate tự nhiên từ cache, runner hoạt động.                    | Tối thiểu 100–120 QA, báo kết luận giới hạn; bỏ ablation mở rộng trước; tuyệt đối không nới chuẩn gold hoặc dùng test để chỉnh tham số. |
| G4 — D24    | PDF ACL, slide seminar, logs/results, dữ liệu được phép chia sẻ, notebook, README                                                                                                                             | D25 chỉ dự phòng nộp; không thay protocol sau test.                                                                                     |

## 9. Viết ACL Short Paper (tiếng Anh, 4 trang nội dung chính)

| **PHẦN BÀI BÁO**                  | **CHỦ TRÌ**                 | **NỘI DUNG CẦN CÓ**                                                                                                                                                                                                                                        |
|-----------------------------------|-----------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Abstract / Introduction / Problem | Linh                        | TQA, câu trả lời có căn cứ, RQ, giả thuyết và ví dụ từ bảng Việt. Introduction nêu survey ACL 2026 là nền LM02, FinVerify là nguồn cảm hứng phương pháp, và **đóng góp dự kiến** theo mục 1.4.4 (viết thận trọng, không tuyên bố thuật toán hoàn toàn mới). |
| Related Work                      | Trang                       | Table QA (survey ACL 2026); Direct LLM TQA, LLM-as-a-Judge/self-verification, calculation-only, VeriFin, FinGround, FinVerify (kèm kết quả FinQA/TAT-QA và Limitations của FinVerify, mục 1.4.2); phân biệt kiểm chứng phép tính / bằng chứng / công thức phù hợp câu hỏi; research gap theo mục 1.4.3. |
| Method — Research Design          | Linh                        | Question Spec, Formula Registry, rationale verdict và khác biệt so B1/B2; bảng “lấy cảm hứng từ / nhóm tự thiết kế” (mục 4); khác biệt phạm vi so với FinVerify (mục 1.4.5). |
| Method — Implementation           | Long                        | Evidence/Period/Unit Checks, interface, batching/caching, UNKNOWN handling.                                                                                                                                                                                |
| Experimental Setup                | Nhân + Trang; Long cấu hình | Nhân: benchmark Việt, script sinh QA độc lập P1, bảng logic nhiều năm, dấu/đơn vị, hai lớp audit và log PDF TEST. Trang: gold policy, nhãn, dev/test split, metrics và evaluation protocol. Long: cấu hình hai mô hình, prompt, cache, môi trường tái lập. |
| Results & Analysis                | Trang                       | Bảng FAR/FRR/precision/coverage, số n và CI, risk–coverage, natural vs synthetic, case study.                                                                                                                                                              |
| Conclusion / Future Work          | Linh                        | Kết quả đúng như test; giới hạn cỡ mẫu/cluster và khó khăn metadata.                                                                                                                                                                                       |
| References / Appendix / Links     | Trang + Nhân + Long         | URLs, license, nguồn PDF, prompts/config, link code/notebook; Appendix chỉ phần bổ sung.                                                                                                                                                                   |

Yêu cầu giảng viên: seminar không quá 20 slide; report ACL Short Paper bằng tiếng Anh, tối đa 4 trang nội dung chính (không tính References), nộp PDF và link data/code/notebook được phép công bố. Results phải có định lượng và định tính; không tuyên bố vượt baseline chỉ từ lỗi nhân tạo hoặc test quá nhỏ.

## 10. Rủi ro và thứ tự cắt việc

| **RỦI RO**                                                         | **HÀNH ĐỘNG GIẢM RỦI RO**                                                                                                                                                                               |
|--------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Parquet thiếu unit/scope/PDF hoặc có chỉ tiêu không truy được BCTC | D3 chuyển nguồn B (vnstock/KBS) hoặc C (bảng nhập từ PDF); loại chỉ tiêu provider-derived khỏi QA khi thiếu bằng chứng gốc; chỉ dùng gold evidence có căn cứ, ghi UNKNOWN và giới hạn phạm vi đánh giá. |
| 150–200 QA nhưng quá ít bảng/công ty                               | Ghi effective data diversity; sensitivity theo company/table; báo giới hạn confidence.                                                                                                                  |
| Hai LLM sinh quá ít lỗi tự nhiên                                   | Dùng thêm câu nhiều kỳ/nhiều chỉ tiêu, model nhỏ ~3–4B; báo số lỗi thật, không thay bằng synthetic trong E1.                                                                                            |
| Auto-label bỏ sót lỗi evidence                                     | Audit ngẫu nhiên ≥20% + 100% các ca mơ hồ, inconsistent, wrong-source; adjudication độc lập.                                                                                                            |
| Question Spec UNKNOWN nhiều → coverage tụt                         | Log UNKNOWN theo loại; quy tắc fallback cố định; báo ratio riêng và không giấu abstention.                                                                                                              |
| Long kẹt GPU/tích hợp                                              | D3 cache và shared model client; Nhân dùng fixture để làm gold/U độc lập; Linh triển khai Spec/Formula/B2; Trang chạy evaluator offline; B1 dùng cùng cache và có thể tạm chạy sau khi có ứng viên.     |
| Thiếu thời gian                                                    | Giữ main natural-error E1 + 3 checks + E4 + paper; cắt trước mở rộng 4th formula, ablation E3 rộng, UI, OCR, fine-tuning.                                                                               |

### 10.1. Việc cần thực hiện trong 48 giờ đầu

- Nhân: D2 (08/12) nộp 4 audit quyết định nguồn: data_profile.csv, unit_audit.csv (EPS/%), scope_period_audit.csv, source_manifest.csv. D4 (10/12) nộp 3 audit nghiệp vụ: sign_convention.csv, provider_derived.csv, label_alignment.csv; sau D4 triển khai generate_gold_qa.py độc lập P1. Chia PDF evidence TEST 50% với Trang.

- Linh: khóa RQ1–RQ3, từ điển 4 phép toán, Question Spec schema, safe executor contract và bản minh họa kiểm chứng sai năm/mẫu số.

- Trang: công bố gold policy, quy tắc auto-label/audit ≥20%, metrics/evaluator và fixture mẫu; lên danh sách 50% gold evidence TEST cần đối chiếu PDF, thống nhất log với Nhân và duyệt các ca sai lệch.

- Long: repo, candidate_schema.json, shared model client + mock và candidate cache runner; đến hết D3 có ≥30 ứng viên thật (mocks ghi riêng). Phụ trách B1 LLM-as-a-Judge từ D10–D16 cùng B0 và các Evidence/Period/Unit Checks.

## 11. Nguồn tham khảo và căn cứ kế hoạch

- LM-code_requirements.pdf — yêu cầu seminar, thực nghiệm, báo cáo ACL Short Paper do giảng viên cung cấp.

- https://huggingface.co/datasets/thanhnp-uel/vietnam-listed-companies-financial-statements (dataset card v1.0.0; metadata/provenance).

- https://github.com/thinh-vu/vnstock/blob/main/vnstock/api/financial.py (Finance(source="kbs" hoặc "vci") ở API công bố).

- https://www.vnstocks.com/docs/vnstock/tham-khao/phuong-phap-chuan-hoa (chuẩn hóa tài chính, mã chỉ tiêu, đơn vị và đối chiếu công bố).

- \[Nền tảng LM02\] Wei Zhou, Bolei Ma, Annemarie Friedrich, Mohsen Mesgar. 2026. *Table Question Answering in the Era of Large Language Models: A Comprehensive Survey of Tasks, Methods, and Evaluation.* In Proceedings of ACL 2026 (Volume 1: Long Papers), pages 12161–12189. DOI 10.18653/v1/2026.acl-long.557. https://aclanthology.org/2026.acl-long.557/

- \[Tham khảo phương pháp H8\] Mao Guan, Qian Chen, Ge Meng, Xiao-Yang Liu. 2026. *FinVerify: A Verification Framework for Financial Agents.* arXiv:2611.20423 (v1, 16/11/2026); NeurIPS 2026 Workshop on Who Verifies the Agents?. https://arxiv.org/abs/2611.20423 — tham khảo verification; không tuyên bố P1 là FinVerify hay thuật toán hoàn toàn mới. Official implementation not confirmed.

- \[Related Work\] Bethel Hall, Sachi Shome, William Eiers. 2026. *VeriFin: A Neurosymbolic Framework for Verifying LLM-Generated Financial Claims.* arXiv:2608.10213 (v1 10/08/2026; bản mới nhất v3, 23/10/2026; chưa ghi venue). https://arxiv.org/abs/2608.10213 — đã đối chiếu trang arXiv.

- \[Related Work\] Dongxin Guo, Jikun Wu, Siu Ming Yiu. 2026. *FinGround: Detecting and Grounding Financial Hallucinations via Atomic Claim Verification.* Accepted to ACL 2026 Industry Track; arXiv:2604.23588 (v1 26/04/2026). https://arxiv.org/abs/2604.23588 — đã đối chiếu trang arXiv. Khi trích trong paper, ưu tiên bản ACL Anthology nếu đã xuất bản.
