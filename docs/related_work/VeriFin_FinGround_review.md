# LM02 – H8 | Deep review: VeriFin & FinGround

**Ngày rà soát:** 07/12/2026  
**Mục đích:** Đối chiếu trực tiếp Method, Experimental Setup, Results, Error Analysis/Limitations với H8 (Table QA trên báo cáo tài chính tiếng Việt). Đây là **phụ lục nghiên cứu** để ghép vào Related Work/PROJECT_CONTEXT; không thay thế và không tự thay đổi kế hoạch v6/v7.  
**Trạng thái:** Đã đọc nguyên văn HTML toàn bài (các mục và phụ lục liên quan), không chỉ Abstract. Các kết quả dưới đây là **số liệu tác giả báo cáo**, không phải nhóm H8 tự tái lập.

## 0. Nguồn gốc và phiên bản

| Công trình | Bản đã đọc | Trích dẫn gốc |
|---|---|---|
| **VeriFin: A Neurosymbolic Framework for Verifying LLM-Generated Financial Claims** – Bethel Hall, Sachi Shome, William Eiers | **arXiv v3, 23/10/2026**, Method §3, Experimental Setup §4, Results §5, Error Analysis §6, Conclusion §7 | https://arxiv.org/abs/2608.10213 ; https://arxiv.org/html/2608.10213v3 |
| **FinGround: Detecting and Grounding Financial Hallucinations via Atomic Claim Verification** – Dongxin Guo, Jikun Wu, Siu Ming Yiu | **arXiv v1, 26/04/2026**, Method §3, Experiments §4, Results §5, Limitations §7, Appendix U và Appendix J | https://arxiv.org/abs/2604.23588 ; https://arxiv.org/html/2604.23588v1 |

**Sửa lỗi tài liệu cũ:** **VeriFin dùng XBRLFiling, FinanceBench và TAT-DQA**, KHÔNG phải FinQA/TAT-QA. **FinGround** mới là công trình đánh giá trên **FinQA, TAT-QA và FinanceBench**. Hai cặp tên benchmark **TAT-DQA** và **TAT-QA** không được đánh đồng. FinVerify (arXiv:2611.20423) là một bài khác, không phải VeriFin.

## 1. VeriFin — phân tích từ Method (§3)

### 1.1 Bài toán và kiến trúc

VeriFin nhận **câu hỏi số, câu trả lời ứng viên và bằng chứng filing**, xem câu trả lời là một claim không đáng tin cậy, tách generation khỏi verification. Kết quả là **Verified / Violated / Abstain** (§3.1). Các mô-đun:

1. **Evidence Retriever (§3.2):** truy vấn mở rộng theo line item, kỳ và statement; hybrid dense + lexical retrieval, rerank, giới hạn bằng chứng trong một filing để tránh trộn nguồn.
2. **Verification Planner (§3.4):** LLM cấu trúc **target metric, công thức, vai trò toán hạng, đơn vị, kỳ báo cáo và nguồn công thức**.
3. **Provenance Verifier (§3.5):** đối chiếu toán hạng đến fact XBRL (taxonomy concept, period, unit, filed value, accession/fact ID); **không tin giá trị do answer model đưa ra**. Công thức được phê chuẩn từ câu hỏi, XBRL calculation linkbase, metric registry hoặc định nghĩa trong filing, **độc lập với lời giải ứng viên**. Không đủ chứng cứ thì abstain.
4. **Claim Verifier (§3.6):** đưa các ràng buộc số và công thức vào **Z3**; dùng tolerance theo **độ chính xác được công bố** (ví dụ ±0,5 triệu đối với số làm tròn đến triệu). Unsat → Violated; thỏa → Verified; không đủ xác lập → Abstain.

**Registry không mới:** VeriFin có sẵn **59 metric entries, 17 phép toán, 126 financial concepts** (§4.2). Ý tưởng của H8 về Question Spec, Formula Registry, xác minh period/unit/source và ba verdict đều đã có tiền lệ rất gần.

### 1.2 Experimental Setup (§4)

- **XBRLFiling:** 600 câu dựa trên công thức khai báo trong SEC filings của 28 doanh nghiệp Hoa Kỳ; 15 metrics ở 3 nhóm báo cáo; subtotal mục tiêu bị ẩn trong context để tránh chép đáp án.
- **FinanceBench:** 67 câu số được chọn.
- **TAT-DQA:** 403 câu số được chọn, phải ghép với SEC filings có XBRL hợp lệ.
- **6 answer generators** được sử dụng; phần so sánh baseline dùng 4 models. Các baseline gồm **LLM Judge, FinDVer, VerifierFC**.
- **Các phương pháp cùng dùng frozen candidate claims trong từng so sánh**. Tuy nhiên **retrieval/evidence-input theo từng phương pháp**, KHÔNG thể mô tả toàn bộ bảng so sánh này là retrieval-equalized.
- Metrics: số false accepts, accepted precision, accuracy trên các verdict không abstain, coverage và abstention rate. Gold labels chỉ phục vụ evaluation.

### 1.3 Results (§5) — đọc đúng điều kiện

- Theo báo cáo, **0 false accepts quan sát được** ở các thiết lập được nêu với known correctness; điều này **không chứng minh FAR bằng 0 trên quần thể khác**, cũng không có nghĩa không false reject.
- Ví dụ cụ thể: **Qwen3-30B, XBRLFiling (600 câu)**: VeriFin **304 true accepts, 0 false accepts, 63 false rejects, 2 abstentions**, accepted precision **100%**, coverage **99,7%**; baseline **LLM Judge có 87 false accepts** trong cùng candidate pool. Cần phân biệt numerator/denominator khi diễn giải.
- **TAT-DQA** và **FinanceBench** có coverage thấp hơn tùy model; không được chỉ so sánh precision/FAR mà bỏ qua coverage.
- §5.3 trình bày **verifier-guided repair** dạng exploratory, so sánh các tập archived khác nhau; chính tác giả nói **không phải paired controlled comparison**. Không sử dụng kết quả này để kết luận causal superiority.

### 1.4 Error Analysis & Limitations (§6–7)

- **Abstain** xuất hiện khi thiếu công thức được xác nhận, không nối được concept với dữ liệu, hoặc đầu ra không phải claim số dùng được. Bằng chứng có thể hiện hữu nhưng ánh xạ concept thất bại.
- **False reject** do sai kỳ (ví dụ FY2025 đối chiếu FY2026), nhầm khái niệm net/gross PP&E, **quy ước dấu**. Solver chỉ đúng khi representation và grounding đầu vào đúng.
- Bài không có heading độc lập “Limitations” trong HTML v3; không nên gán cho tác giả các giới hạn không được họ nêu. Các giới hạn thực chứng đọc từ Error Analysis và phần discussion.

### 1.5 Tác động đối với H8

**Không tuyên bố mới:** independent formula validation, registry, period/unit checks, verdict ba trạng thái, provenance check, benchmark tài chính có program.

**H8 khác về phạm vi triển khai:** báo cáo tài chính Việt Nam không có XBRL/linkbase như đối tượng trung tâm của VeriFin; có nguy cơ khác nhãn, kỳ, dấu và phạm vi báo cáo; nhóm nghiên cứu **khả năng áp dụng cùng gia đình kỹ thuật** trên dữ liệu bảng nhiều năm tiếng Việt, với đối chiếu PDF, schema gold độc lập P1, natural LLM errors và phân tích lỗi/coverage.

**Đề xuất nghiên cứu:** tách riêng error attribution ở bước Question Spec/grounding với lỗi số học; báo cáo UNKNOWN/ABSTAIN; so same cached candidates, matched coverage chỉ khi có thể đạt thực sự.

## 2. FinGround — phân tích từ Method (§3)

### 2.1 Kiến trúc ba giai đoạn

1. **Finance-aware hybrid retrieval (§3.1):** phân luồng truy vấn theo độ phức tạp, sử dụng BM25, dense retrieval, table extraction giữ quan hệ hàng/cột; provenance bao gồm document, section, page, element type.
2. **Atomic claim verification (§3.2):** tách câu trả lời thành claim độc lập, phân loại thành **6 kiểu**: numerical, temporal, entity-attribute, comparative, regulatory, computational. Căn chỉnh evidence bằng cross-encoder học trên dữ liệu NLI tài chính; claim số đối chiếu giá trị, unit, period, entity với **table cells**. Với computational claims, xây lại công thức từ **47 mẫu công thức**, lấy operand trong bảng và tính lại (bài mô tả tolerance ±0,5% cho xử lý làm tròn).
3. **Grounded regeneration (§3.3):** sửa claim sai/không kiểm được và gắn trích dẫn **đoạn văn hoặc hàng/cột ô bảng**. Với nhiều claim cần sửa, hệ thống tái sinh toàn bộ để giảm lỗi tích lũy.

§3.4 dùng **distillation** từ GPT-4o sang bộ phát hiện 8B; H8 hiện không có mục tiêu đào tạo detector hoặc viết lại câu trả lời như FinGround.

**Quan trọng:** FinGround đã có **cell-level citation, công thức tài chính, temporal/unit alignment và loại verdict `supported / contradicted / unverifiable`**. Vì thế H8 không thể xem cell-level evidence là đóng góp thuật toán mới. Khác biệt bổ sung cần kiểm chứng là **Question Spec từ câu hỏi tiếng Việt và công thức có thẩm quyền độc lập**; FinGround mô tả formula reconstruction từ computational claim, khác với independent formula provenance ở VeriFin.

### 2.2 Experimental Setup (§4)

- **FinQA** (8.281 QA), **TAT-QA** (16.552 QA), **FinanceBench** (150 QA): benchmark cho evaluation end-to-end theo mô tả tác giả.
- **FinHalu:** 1.200 bộ (question, answer, evidence) gán nhãn claim-level từ câu trả lời GPT-4o/GPT-3.5, 3 chuyên gia tài chính, agreement κ=0,83.
- Metrics bao gồm **hallucination rate (HalRate), claim-level detection F1, citation precision/recall, QA accuracy**, bootstrap 95% CI. So sánh dưới cấu hình **retrieval-equalized**: cho các phương pháp cùng retrieval đầu vào để cô lập ích lợi của verification.
- Baselines: Vanilla RAG, Self-RAG, CRAG, SelfCheckGPT, HHEM, GPT-4o+CoT, FActScore; có domain-adapted baselines.

### 2.3 Results (§5) — chính xác nhưng không đánh đồng metrics

- **FinHalu:** bộ phát hiện distilled 8B đạt **91,4% detection F1 (±1,2 theo bài)**; GPT-4o teacher 95,0%. Đây là metric *hallucination detection*, **không phải FAR** của H8.
- **Full pipeline:** HalRate trung bình **4,1%**, thấp hơn khoảng **78% tương đối** so với GPT-4o+CoT theo protocol tác giả; không suy rộng cho tiếng Việt.
- **Retrieval-equalized trên FinQA:** HalRate của GPT-4o+CoT (cùng retrieval của FinGround) **11,3%**, FinGround **3,6%**; tác giả mô tả giảm **68% tương đối** ở cặp so sánh này. Cần giữ đúng điều kiện đó.
- Ablation của FinGround về **taxonomy, table retrieval và regeneration**, không phải đúng ba nhóm E3 của H8 (Evidence+Period, Formula, Unit). Các số liệu không so sánh trực tiếp giữa hai nghiên cứu.
- Tác giả cũng kiểm tra domain-adapted baselines; lượng dữ liệu huấn luyện chưa cân bằng hoàn toàn (FinGround 3.200 so với baseline 500–1.000), chính paper công nhận đây là hạn chế.

### 2.4 Limitations (§7 + Appendix U/J)

- Thử nghiệm chính trên **tiếng Anh và SEC Mỹ**; khái quát sang ngôn ngữ, quốc gia khác chưa được kiểm chứng đầy đủ.
- Hiệu quả giảm khi chuyển generator ngoài GPT; near-miss numerical errors (giá trị sai cách đáp án thật <5%) có **recall 71,4%** trong thử nghiệm đối kháng.
- **Alignment F1 87,2%** nghĩa là lỗi nối claim-evidence có thể lan sang verifier. Nguồn tài chính được trích **không đồng nghĩa nguồn đó tuyệt đối chính xác**.
- **Regeneration** có tỷ lệ tự thêm lỗi 4,1% (theo tác giả), rủi ro tích lũy; đánh giá analyst pilot chỉ ở một cơ sở và không có controlled trial.
- Chi phí chuyển sang jurisdiction khác, calibration và độ trễ ở production-scale chưa được đánh giá đầy đủ.

### 2.5 Tác động đối với H8

- Lấy cảm hứng từ **retrieval-equalized**: B1 và P1 phải nhận cùng context/evidence, cùng candidate cache, không được để P1 nhận thông tin nhiều hơn chỉ vì có quyền truy cập gold.
- Có thể học cách phân loại lỗi natural, nhưng **không cần 6-type taxonomy, retrieval hybrid, finetune 8B hay regeneration** trong scope H8.
- Khác biệt chủ yếu: **Vietnamese financial statement table QA**, không phải financial RAG tiếng Anh; benchmark nhiều năm có đối chiếu nguồn; Question Spec và independent gold; kiểm tra sai kỳ, dấu, đơn vị và công thức dưới các ràng buộc thực tế của BCTC Việt Nam.
- Cần stress test những sai số gần đáp án, cách diễn đạt “khoảng”, sai giá trị cùng tên nhưng khác năm/kỳ; tách diagnostic stress khỏi natural-error main test.

## 3. Bảng so sánh với P1 của H8

| Khía cạnh | VeriFin (2026) | FinGround (2026) | H8 P1 — kế hoạch, **chưa có kết quả** |
|---|---|---|---|
| Nhiệm vụ | Verified/Violated/Abstain cho numerical filing claims | Detect + ground + regenerate atomic claims | ACCEPT/REJECT/ABSTAIN cho đáp án số Table QA Việt |
| Ngôn ngữ / nguồn | SEC / XBRL tiếng Anh | SEC text + table tiếng Anh | BCTC Việt Nam / Parquet + đối chiếu PDF |
| Xác định metric, công thức | Plan + filing/linkbase + registry độc lập candidate | 47 formula templates / reconstruction | Question Spec tiếng Việt + Formula Registry độc lập candidate |
| Cấp bằng chứng | XBRL fact/concept + period/unit/accession | Paragraph và table-cell references | Cell evidence trong bảng **doanh nghiệp × loại BCTC × nhiều năm**, metadata provenance |
| Kiểm tra số học | Z3 constraints | Formula recomputation | Safe arithmetic/semantic check giới hạn tập công thức |
| Tập đánh giá | XBRLFiling, FinanceBench, **TAT-DQA** | **FinQA, TAT-QA**, FinanceBench, FinHalu | 150–200 QA *mục tiêu*; test 80–100 nếu đủ; cùng natural cached candidates |
| Công bằng so sánh | Frozen candidates, nhưng retrieval theo từng phương pháp | Retrieval-equalized + ablations | Frozen candidates, cùng evidence, matched coverage khi khả thi; clustered sensitivity |
| Cái H8 **không được nhận là mới** | Formula registry, period/unit, verdict, provenance | Cell-level citation, formula recomputation, typed claims | H8 đóng góp **thích nghi + benchmark Việt + thực nghiệm có kiểm soát**, tùy kết quả thực tế |

## 4. Kết luận research gap — mức độ khẳng định an toàn

**Không nên viết:** “No existing method verifies cell-level financial table answers”, “Our novel formula verifier…” hoặc “This is the first financial Table QA verification work in Vietnamese” nếu chưa khảo sát đủ.

**Có thể viết (dạng giả thuyết/mục tiêu):**

> Prior work demonstrates structured verification of numerical financial claims through source-grounded operands, formula provenance, and table-cell alignment (Hall et al., 2026; Guo et al., 2026). However, the empirical behavior of such verification pipelines on Vietnamese corporate financial-statement tables, including reporting-period interpretation, sign conventions, unit normalization, and natural LLM-generated errors, remains insufficiently characterized in the literature reviewed here. We therefore study a constrained question- and formula-grounded verifier on an independently curated Vietnamese financial Table QA benchmark, emphasizing false-accept risk, coverage, and component-level error analysis.

**Giải thích:** “insufficiently characterized in the literature reviewed here” là giới hạn **trong các nghiên cứu đã đọc**, không khẳng định cả ngành chưa có công trình tương tự.

## 5. Đoạn Related Work có thể đưa thẳng vào paper (English draft)

> Recent financial verification work has moved beyond plausibility-based judgments. VeriFin grounds numerical operands in filed XBRL facts, establishes formula provenance independently of the candidate response, and checks arithmetic consistency using an SMT solver, with explicit abstention when grounding fails (Hall et al., 2026). FinGround instead integrates finance-aware retrieval, atomic claim verification, and grounded regeneration, including table-cell evidence alignment and formula reconstruction; its retrieval-equalized comparisons help isolate the contribution of verification from retrieval (Guo et al., 2026). These works already address several components often treated as independent improvements, including temporal and unit consistency, formula checking, and fine-grained evidence attribution. Our study does not claim novelty in those mechanisms. Rather, it investigates their constrained adaptation to Vietnamese financial-statement Table QA, using independently verified question–answer evidence, fixed naturally generated candidate answers, and false-accept/coverage analyses, while examining errors specific to financial terminology, periods, units, and sign conventions.

**Status:** Draft phương pháp — chưa phải kết quả của H8. Chỉ trích dẫn các tuyên bố đã được paper gốc hỗ trợ. Rút ngắn khi ghép ACL Short Paper ≤4 trang.

## 6. Cách cập nhật kế hoạch H8 mà không mở scope

1. **Related Work (Trang):** thay note “VeriFin/FinGround chỉ đọc abstract” bằng “đã đọc Method/Experiments/Results/Limitations từ HTML bản gốc”; trích dẫn đúng benchmark; bảng so sánh ở mục 3.
2. **Research Gap/Contribution (Linh):** không nhận formula registry, cell evidence, verdict ba trạng thái là invention; chỉ mô tả *Vietnamese adaptation/evaluation* và benchmark có kiểm chứng nguồn. Kết quả chưa chạy phải gọi là planned/hypothesis.
3. **E3 (Trang):** **giữ chính xác ba ablation đã chốt**: (a) bỏ **Evidence+Period** cùng lúc; (b) bỏ Formula; (c) bỏ Unit. Chỉ thêm nhánh nếu Trang và nhóm thống nhất. Một lần bỏ Evidence+Period không cho phép kết luận riêng đóng góp của Evidence hoặc Period.
4. **B1 (Long):** cung cấp **cùng candidate và evidence** như P1; tránh vô tình làm B1 yếu đi do input bất cân xứng. Viết log model, prompt, temperature/config, tokens; UNKNOWN và các ABSTAIN được báo riêng.
5. **Evaluator (Trang):** chỉ công bố “FAR at matched coverage” nếu thực sự có ngưỡng/matched coverage; nếu baseline verdict rời rạc thì báo điểm gần nhất và sai khác coverage. Đánh giá bootstrap ghép cặp theo question_id và phân tích độ nhạy theo company/table; **không dùng gold trong verifier**.
6. **Dataset (Nhân):** các chỉ tiêu audit D2/D4 (unit, scope, source, sign, provider-derived, label mismatch) càng quan trọng do VeriFin chứng minh parser sai kỳ/dấu có thể gây false reject; FinGround lưu ý có nguồn không bảo đảm nguồn đúng. Gold generator độc lập code P1; 100% ô evidence test đối chiếu PDF.
7. **Không thêm task bất khả thi:** không yêu cầu nhóm replicate FinGround 8B, XBRL/Z3 của VeriFin, retriever đầy đủ, repair/regeneration, hay chạy các benchmark tiếng Anh làm main experiment.

## 7. Các kết luận KHÔNG thể rút ra từ hai bài

- Không thể nói “P1 tốt hơn VeriFin/FinGround” vì chưa chạy cùng data và cùng metric.
- Không thể so trực tiếp **F1 hallucination detection** của FinGround với **false accept rate/accepted precision** của H8.
- VeriFin **không có false accepts trong tập thử quan sát được** không có nghĩa hệ thống không thể mắc lỗi; paper nêu false reject và abstain do grounding sai.
- Không thể kết luận “báo cáo tài chính tiếng Việt chưa ai kiểm chứng” từ hai công trình tiếng Anh.
- Không thể lấy tỷ lệ improved hallucination của FinGround làm hiệu quả kỳ vọng cho H8.
- Đã có **cell-level evidence** và **formula templates** trước H8; novelty phải nằm ở research question, protocol, nguồn tiếng Việt, dữ liệu/triển khai, và phát hiện thực nghiệm nếu có.

## 8. Vấn đề bổ sung cần xác minh / ưu tiên

- **VeriFin official code:** paper cung cấp đường dẫn dataset **https://huggingface.co/datasets/bethelhall/XBRLFiling**; *chưa xác minh được repository code chính thức* tại thời điểm rà soát. Không viết “không có code”.
- **FinGround code:** bản giấy có đường dẫn **https://github.com/bettyguo/FinGround** tại mục Reproducibility; nội dung repository chưa kiểm tra độc lập do truy cập GitHub bị giới hạn. Không tuyên bố đã chạy code.
- Hạn chế riêng của v4/v6 dataset H8: sự khác nhau giữa source Excel/Parquet và PDF công bố, hợp nhất/riêng, kỳ, ký hiệu dấu, đơn vị EPS/% và provider-derived items; phải kiểm thực tế trước khi khóa gold.
- Không sửa 37 GitHub Issues trong báo cáo này: nếu cần thay liên kết v6 → v7, thay **references** sau khi v7 được nhóm chốt; giữ owners và deadlines.

## 9. Source pointers để đối chiếu nhanh

- VeriFin §3.2–§3.6: https://arxiv.org/html/2608.10213v3#S3
- VeriFin §4–§5, bảng baseline/result: https://arxiv.org/html/2608.10213v3
- VeriFin §6 Error Analysis, §7: https://arxiv.org/html/2608.10213v3
- FinGround §3–§5: https://arxiv.org/html/2604.23588v1
- FinGround §7 Limitations và Appendix U: https://arxiv.org/html/2604.23588v1
- Original abstracts/bibliography: https://arxiv.org/abs/2608.10213 ; https://arxiv.org/abs/2604.23588

## 10. Citation metadata cho References (draft)

- Hall, B., Shome, S., & Eiers, W. (2026). *VeriFin: A Neurosymbolic Framework for Verifying LLM-Generated Financial Claims*. arXiv:2608.10213v3.
- Guo, D., Wu, J., & Yiu, S. M. (2026). *FinGround: Detecting and Grounding Financial Hallucinations via Atomic Claim Verification*. arXiv:2604.23588v1. (arXiv record indicates accepted to ACL 2026 Industry Track; kiểm tra metadata hội nghị cuối trước khi tạo BibTeX chính thức.)
