# PROJECT_CONTEXT — LM02 / H8: Vietnamese Financial Table QA Verification

> **Mục đích:** File context để đặt ở thư mục gốc repository, cho AI coding agent đọc trước khi phân tích, tạo code, sửa code, viết test, thiết kế seminar hoặc hỗ trợ báo cáo.
>
> **Trạng thái:** Bản context triển khai, đồng bộ với **kế hoạch v7 — Research Alignment (07/12/2026)**. V7 chỉ bổ sung cơ sở nghiên cứu và định vị phương pháp; phân công, mốc, dữ liệu, module và verdict giữ như v6. Đây **không phải** đặc tả do giảng viên ban hành; mọi mục được đánh dấu *đề xuất kỹ thuật* đều có thể thay đổi khi nhóm duyệt.
>
> **Đọc cùng:** `LM02_H8_Ke_Hoach_Phan_Cong_v7_Research_Alignment.md` (phân công, thời hạn, cơ sở nghiên cứu), `LM-code_requirements.pdf` (yêu cầu chính thức).

---

## 0. HƯỚNG DẪN BẮT BUỘC CHO AI AGENT

1. **Đọc context này và kế hoạch v7 (Research Alignment) trước khi code.** Nếu thông tin chưa đủ, rà soát file, test, schema, issue và code hiện hữu trước khi tự quyết định.
2. **Không tự đổi đề tài:** Hướng nghiên cứu là **H8 — Faithfulness & Verification** cho **Table Question Answering (TQA)** trên **bảng báo cáo tài chính Việt Nam**. Đây không phải dự án OCR, web chatbot, tư vấn đầu tư, dự báo cổ phiếu hay fine-tuning model.
3. **Mọi dữ liệu dùng trong benchmark chính đều bằng tiếng Việt và thuộc dữ liệu tài chính Việt Nam:** câu hỏi, bảng/ngữ cảnh, candidate answer, đánh giá. Paper cuối kỳ viết **tiếng Anh** theo ACL Short Paper.
4. **Không phụ thuộc ViNumQA:** nhóm đang xin quyền; không chặn việc triển khai nếu chưa được cấp. Không tự đưa TAT-QA tiếng Anh vào làm tập test chính.
5. **Không được rò rỉ gold:** `gold_answer`, `gold_formula`, `gold_evidence`, `gold_verdict`, `error_types` chỉ dành cho generator gold/evaluator/audit. **Không đưa vào input của LLM generator, B1, B2 hoặc P1**. Không dùng code P1 để tự tạo gold.
6. **Không bịa metadata hoặc số liệu:** năm/kỳ, phạm vi riêng/hợp nhất, đơn vị, quy ước dấu, tên chỉ tiêu và đường dẫn PDF phải có căn cứ. Nếu thiếu, đánh dấu `UNKNOWN`/`NOT_VERIFIED` và áp dụng policy; không mặc định `Tong_Hop.xlsx` là báo cáo hợp nhất.
7. **Không tùy tiện thay owner hoặc timeline** trong v6/v7 (không đổi ở v7). Nhiệm vụ vượt phạm vi owner phải có mô tả giao diện/hợp đồng và được bàn giao rõ.
8. **Không lấy synthetic lỗi làm main evaluation.** Main E1 dùng lỗi tự nhiên từ output của hai LLM; synthetic và stress test thiếu bằng chứng chỉ phục vụ thí nghiệm bổ sung.
9. **Không đổi test sau khi khóa:** không tuning prompt, formula, threshold, policy bằng tập test. Tách doanh nghiệp giữa dev và test; tránh đưa mẫu phái sinh cùng doanh nghiệp sang hai split.
10. **Mọi thay đổi code phải có cách kiểm chứng:** unit test, fixture, log và lệnh chạy tái lập. Không báo “đã hoàn thành” nếu chưa thực thi được bước kiểm chứng tương ứng.
11. Trước khi viết code, nêu ngắn: mục tiêu → file dự kiến thay đổi → contract → tests. Sau khi làm, báo kết quả, artifact, lệnh chạy và điểm chưa chắc chắn.
12. **Phân biệt hai bài báo tham khảo (v7):** survey ACL 2026 (2026.acl-long.557) là **nền tảng LM02**, không bắt buộc tái hiện; FinVerify (arXiv:2611.20423) là **tham khảo phương pháp chính cho H8**. Khi viết slide/paper/docstring: không gọi P1 là “FinVerify” hay bản tái hiện FinVerify, không tuyên bố P1 là thuật toán hoàn toàn mới, không nhận thành phần của FinVerify là đóng góp của nhóm; ghi nguồn cho phần kế thừa (xem §2.1).
13. **Quyết định chốt v7 — không tự mở rộng:** E3 giữ đúng 3 nhóm (Evidence+Period / Formula / Unit); chỉ tách Evidence và Period khi Trang đồng ý. Không tuyên bố bằng chứng cấp ô (đã có ở FinGround), công thức độc lập với đáp án (đã có ở VeriFin) hay verdict 3 lớp/check kỳ-đơn vị (đã có ở FinVerify) là đóng góp mới; đóng góp nằm ở benchmark tiếng Việt, Question Specification tiếng Việt, BCTC Việt Nam và đánh giá có kiểm soát.

### Quy tắc ưu tiên khi tài liệu có khác biệt

1. **Giảng viên — `LM-code_requirements*.pdf`:** yêu cầu học thuật và bàn giao.
2. **Quyết định đã chốt — kế hoạch v7 (kế thừa nguyên v6):** phạm vi H8, owner, protocol, milestones, cơ sở nghiên cứu.
3. **Context này:** quy ước kỹ thuật nhằm giúp agent code nhất quán.
4. **Code/README/schema hiện hữu:** xem hiện trạng; nếu xung đột với 1–3, báo rõ, không âm thầm thay đổi.

---

## 1. ĐỀ BÀI GIẢNG VIÊN — TÓM TẮT NGUỒN CHÍNH THỨC

**Mã đề tài:** LM02. Chủ đề: **Research on Table-Based Question Answering in the Context of Large Language Models**. Bài survey `https://aclanthology.org/2026.acl-long.557/` là **tài liệu khởi đầu**, **không** phải yêu cầu phải tái hiện nguyên bài. Có thể chọn dữ liệu, model, kiến trúc và thực nghiệm khác nếu vẫn giải quyết đúng chủ đề.

**Bắt buộc / cần thể hiện:**

- Mô tả bài toán có **phạm vi, input, output, ràng buộc, ví dụ và sơ đồ/hình minh họa**.
- Trình bày **nguồn dữ liệu, quy mô, đặc điểm, tiền xử lý, chất lượng, split** (nếu có).
- Mô tả **phương pháp, baseline, thiết kế thực nghiệm, metric**. Có thể dùng mã nguồn/model/thư viện có sẵn nếu hiểu và ghi nguồn.
- Báo cáo **định lượng** (so sánh cấu hình, metric; ablation nếu phù hợp) và **định tính** (đúng/sai, trường hợp khó, error analysis), có giải thích nguyên nhân.
- Đề xuất **future work** xuất phát từ kết quả; trích dẫn tài liệu/mô hình/code/dataset đầy đủ.
- **Dữ liệu tiếng Việt hoặc liên quan Việt Nam được khuyến khích và có điểm cộng.**

**Seminar:** ≤20 slide (tính cả bìa và references). Giới thiệu chủ đề, động lực, bài toán, các phương pháp liên quan, dữ liệu, phương pháp dự kiến, đánh giá, kế hoạch phân tích và hướng phát triển. **Không bắt buộc có kết quả cuối** lúc seminar.

**Final paper:** **ACL Short Paper**, viết **tiếng Anh**, **tối đa 4 trang nội dung chính**, không tính references; appendix chỉ để hỗ trợ; nộp **PDF**. Mã nguồn, dữ liệu được phép chia sẻ và notebook được nén/đưa lên Google Drive kèm liên kết.

Nguồn văn bản chính thức: `LM-code_requirements(1).pdf`, trang 1–9. Nếu cần trích dẫn trang/điều khoản, mở lại PDF thay vì trích dẫn từ file context này.

---

## 2. ĐỀ TÀI NHÓM ĐÃ CHỐT

**Working title:** **Evidence- and Formula-Grounded Verification for Vietnamese Financial Table Question Answering**.

**H8 / Faithfulness & Verification:** Thay vì chỉ tạo đáp án, nhóm nghiên cứu **cách xác minh đáp án LLM có đúng căn cứ trong bảng, đúng chỉ tiêu/kỳ, đúng công thức và đúng đơn vị hay không**.

**Bài toán:**

- **Input QA:** bảng báo cáo tài chính Việt Nam có cấu trúc và provenance, cộng câu hỏi tiếng Việt.
- **Answer generator:** một LLM sinh `candidate_answer` + tham chiếu bằng chứng + phép toán + đơn vị (có thể dùng hai LLM năng lực khác nhau để tạo đủ lỗi tự nhiên).
- **Verifier input:** `question + visible_table_context + candidate`, **KHÔNG** thấy gold.
- **Verifier output:** một trong `ACCEPT`, `REJECT`, `ABSTAIN` cùng `reason_codes`, evidence/metadata check results, trace.
- **Evaluation:** nhãn chuẩn tách biệt để đo chất lượng từng verifier và chất lượng downstream TQA.

**RQ1:** LLM tự kiểm tra (B1) phát hiện được bao nhiêu lỗi tự nhiên từ câu trả lời QA tài chính tiếng Việt?

**RQ2 — chính:** P1 dựa trên **Question Specification + Formula Registry** có giảm **False Accept Rate (FAR)** so với B1/B2 **ở mức answer coverage tương đương** hay không?

**RQ3:** các thành phần kiểm tra bằng chứng/kỳ, công thức và đơn vị phát hiện được lỗi gì, gây bao nhiêu trường hợp `ABSTAIN`?

### Phạm vi đã khóa

- 4 nhóm câu hỏi: **lookup**, **difference**, **growth percentage**, **share/margin** với định nghĩa công thức rõ ràng.
- Ưu tiên bảng nhiều năm, câu hỏi cần hai chỉ tiêu/nhiều kỳ để tạo tình huống sai tự nhiên.
- Không đánh giá các công thức mơ hồ khi thiếu định nghĩa (ví dụ ROE có thể dùng các quy ước khác nhau) hoặc không xác minh được metadata.
- Không triển khai hệ thống OCR mới. Chỉ có thể dùng PDF gốc để đối chiếu hoặc nhập bảng thủ công khi cần.
- Không khẳng định một đáp án được hỗ trợ chỉ vì con số có xuất hiện đâu đó trong bảng.

### Ví dụ chuẩn — số GIẢ ĐỊNH, không phải dữ liệu doanh nghiệp thật

Bảng doanh thu thuần (tỷ VND): năm 2022 = 400, năm 2023 = 500.

- Hỏi: `Doanh thu thuần năm 2023 tăng bao nhiêu phần trăm so với năm 2022?`
- Đáp án gold: `(500 - 400) / 400 * 100 = 25%`.
- `ACCEPT`: candidate trả 25%, dùng đúng hàng doanh thu thuần của 2022 và 2023, công thức tăng trưởng và đơn vị %.
- `REJECT`: candidate trả 20% dùng `(500 - 400) / 500 * 100` — tính đúng biểu thức nhưng **sai mẫu số theo ý nghĩa câu hỏi**.
- `REJECT`: candidate chọn 400 từ **sai chỉ tiêu hoặc sai kỳ**, dù số 400 tồn tại trong bảng.
- `ABSTAIN`: context đã thiếu hẳn số 2022 và không còn nguồn/bằng chứng thay thế để xác minh, không có lỗi cụ thể khác chứng minh được.

**Verdict priority:** nếu có một lỗi xác định được, `REJECT` ưu tiên hơn `ABSTAIN`; nếu không thể xác minh điều kiện thiết yếu và không chứng minh được lỗi, `ABSTAIN`; chỉ `ACCEPT` khi mọi điều kiện thiết yếu đều được xác minh.

### 2.1. Research background, Related Work và đóng góp dự kiến (bổ sung v7)

Chi tiết đầy đủ ở kế hoạch v7, mục 1.4 và 4. Tóm tắt cho agent:

| Hướng | Kiểm gì | Vị trí trong đồ án |
|---|---|---|
| Direct LLM-based TQA (survey ACL 2026) | Không kiểm | B0 |
| LLM-as-a-Judge / Self-Verification | LLM phán đúng/sai, không truy vết bằng chứng | B1 |
| Calculation-Only | Chỉ **phép tính** chạy đúng và khớp đáp án | B2 |
| VeriFin (Hall et al., 2026) | Neo giá trị vào XBRL facts, **công thức xác lập độc lập với đáp án**, Z3 | Related Work |
| FinGround (Guo et al., 2026) | Hybrid retrieval văn bản + bảng, atomic claim, taxonomy 6 loại, **trích dẫn cấp đoạn văn và cấp ô bảng**, đánh giá với cùng retrieval | Related Work |
| FinVerify (Guan et al., 2026) | **Bằng chứng + ràng buộc** cho numerical claim tài chính (SEC/XBRL, tiếng Anh), verdict accept/reject/abstain, metric registry, Z3; tự nêu kế thừa VeriFin | Tham khảo cho P1 |
| P1 | **Bằng chứng cấp ô** + **công thức phù hợp câu hỏi** (Question Spec + Formula Registry) + phép tính | Phương pháp của nhóm |

- **Kế thừa từ FinVerify (phải ghi nguồn):** verdict 3 lớp theo nguyên tắc “accept khi mọi check đạt / reject khi vi phạm được chứng minh / abstain khi thiếu bằng chứng”; ý tưởng các check source fidelity, temporal integrity, comparability; metric registry; tính lại chương trình của candidate.
- **Nhóm tự thiết kế / điều chỉnh:** Question Specification tiếng Việt (rules-first); Formula Registry cho 4 phép toán với so khớp vai trò toán hạng; kiểm chứng theo ô item_code × năm trong bảng logic có provenance; scope riêng/hợp nhất và đơn vị BCTC Việt Nam; safe executor whitelist thay cho Z3 (không có XBRL linkbase).
- **Research gap (viết thận trọng):** Existing financial verification approaches motivate structured evidence and constraint checking, while this project investigates their application to numerical Table Question Answering over Vietnamese corporate financial statements — Vietnamese questions/answers, cell-level evidence, operand/period/formula/unit checks, natural LLM errors. Không khẳng định là khoảng trống chưa ai nghiên cứu.
- **Đóng góp dự kiến (chưa chứng minh):** (1) benchmark numerical TQA tiếng Việt từ BCTC Việt Nam có đối chiếu nguồn; (2) thích nghi và triển khai verification có cấu trúc cho đáp án từ bảng tài chính; (3) so sánh B0/B1/B2/P1; (4) phân tích lỗi toán hạng, công thức, kỳ, đơn vị.
- **Khác phạm vi thực nghiệm với FinVerify:** dữ liệu Việt, không có XBRL, 4 phép toán, main test chỉ lỗi tự nhiên từ hai LLM ⇒ không so sánh trực tiếp số liệu với FinVerify.
- **Định vị đóng góp:** nghiên cứu thực nghiệm có kiểm soát về thích nghi verification cho TQA trên BCTC tiếng Việt, **không phải framework mới**. “P1 giảm FAR so với B1” là **giả thuyết**: trên FinQA/TAT-QA, FinVerify có precision 89,0%/92,1% so với judge 85,2%/93,1%, nhưng FA 49/43 so với 26/15 và coverage thấp hơn (86,2%/93,5% so với 96,0%/99,2%), trong khi judge có FR 333/338 (Table 5 của bài).
- **Limitations của FinVerify mà H8 xử lý trong RQ hiện có:** không ablate từng protocol → E3 báo theo từng thành phần bị bỏ; judge thiếu bằng chứng → **B1 nhận cùng question + visible context + candidate như P1**; thiếu phân tích equal coverage → RQ2 matched coverage, luôn kèm FRR/ABSTAIN.
- **Code FinVerify:** official implementation not confirmed; repo GitHub trùng tên do người khác duy trì không phải code của bài.

---

## 3. NGUỒN DỮ LIỆU VÀ DATA GATE

**Nguồn A (ưu tiên):** `https://huggingface.co/datasets/thanhnp-uel/vietnam-listed-companies-financial-statements` (dữ liệu Parquet dạng long-format, cần dựng thành bảng theo nhiều năm). **Không có QA gold sẵn.** `source_file/source_sheet` trỏ về tài liệu nguồn dạng bảng tính, **không mặc nhiên là PDF gốc**.

**Nguồn B (dự phòng):** vnstock với provider phù hợp (ví dụ KBS nếu đang khả dụng); cần khóa phiên bản, nguồn, API params, quyền sử dụng, thời kỳ, đơn vị, scope và PDF đối chiếu.

**Nguồn C (dự phòng):** nhập có kiểm chứng một tập bảng từ PDF báo cáo tài chính Việt Nam công bố chính thức; không phát triển OCR.

**ViNumQA:** tùy chọn nếu được cấp phép, **không nằm trên đường găng**. **TAT-QA:** nghiên cứu/đối chiếu học thuật nếu cần, **không phải benchmark chính** vì dự án đã chốt dữ liệu Việt Nam.

### 3.1. Định nghĩa bảng logic

**Một bảng logic = một doanh nghiệp × một loại báo cáo × một phạm vi (riêng/hợp nhất) × một khung nhiều năm** (ví dụ 2022–2024). Giữ item_code, tên chỉ tiêu, năm/kỳ, đơn vị từng chỉ tiêu, provenance và phiên bản báo cáo; không tạo từng bảng đơn năm nếu câu hỏi cần so sánh nhiều kỳ.

### 3.2. Audit D2 (08/12/2026), owner Nhân — cổng chọn nguồn

| Artifact | Phải chứng minh được |
|---|---|
| `data_profile.csv` | doanh nghiệp, loại bảng, các năm/kỳ, độ phủ nhiều năm |
| `unit_audit.csv` | đơn vị/scale theo item_code; EPS, %, per-share và các ngoại lệ |
| `scope_period_audit.csv` | kỳ kế toán, báo cáo riêng/hợp nhất hoặc UNKNOWN có căn cứ |
| `source_manifest.csv` | có thể truy bảng từ nguồn nào đến PDF công bố nào, năm/kỳ/trang, trạng thái xác minh |

**Quyết định D2:** nếu nguồn A không đủ truy vết PDF/metadata quan trọng, chuyển sang B/C trên pilot. **Không chờ dữ liệu hoàn hảo hoặc ViNumQA.**

### 3.3. Audit D4 (10/12/2026), owner Nhân — trước sinh QA diện rộng

| Artifact | Phải chứng minh được |
|---|---|
| `sign_convention.csv` | chi phí/giảm trừ được ghi âm/dương như thế nào theo chỉ tiêu/nguồn |
| `provider_derived.csv` | chỉ tiêu do nguồn tổng hợp tự tính, không phải dòng có sẵn ở BCTC gốc |
| `label_alignment.csv` | item_name chuẩn hóa vs nhãn gốc trên BCTC; các trường hợp lệch/nhập nhằng |

**Không** đưa chỉ tiêu `provider-derived` thiếu chứng cứ vào gold QA nếu bài toán đòi bằng chứng trực tiếp từ BCTC. Không đảo dấu toàn bộ chi phí hoặc mặc định mọi số là VND thuần.

### 3.4. Hai lớp kiểm tra chất lượng bảng

1. **Automatic accounting identities** nơi có đủ chỉ tiêu, cùng scope và quy ước dấu: ví dụ `Assets ≈ Liabilities + Equity`. Kết quả `PASS / FAIL / NOT_APPLICABLE`; khớp đẳng thức **không xác nhận toàn bộ bảng chính xác**.
2. **PDF spot-check 3–5 giá trị trên mỗi bảng logic** ở các chỉ tiêu/năm khác nhau; lưu nguồn, trang, phiên bản, reviewer và trạng thái. Sai lệch chưa giải thích ⇒ tạm loại/sửa có lưu vết.

**Với tập TEST:** đối chiếu PDF **100% ô gold evidence được sử dụng**, ghi nhận theo `evidence_id` để tránh kiểm lặp. **Nhân kiểm 50%, Trang kiểm 50%**, cùng duyệt các ca bất đồng. Các ô trên dev chưa được đối chiếu riêng phải ghi `verification_level`.

### 3.5. Quy mô, split và giới hạn thống kê

- **Mục tiêu:** 10–15 bảng logic từ ~8–12 doanh nghiệp; **150–200 QA tiếng Việt**.
- **Test:** 80–100 QA ở **ít nhất 4 doanh nghiệp giữ riêng**; phần còn lại dev. Nếu không đủ chất lượng, tối thiểu 100–120 QA toàn bộ và phải ghi giới hạn.
- Khoảng 20–30% câu hỏi có diễn đạt tự nhiên được kiểm tra lại, không thay đổi gold semantic.
- Sinh **hai answer candidates trên một câu** từ hai LLM nếu khả thi (một nhỏ ~3–4B, một mạnh hơn), lưu output **một lần theo lô**, sau đó chỉ đọc cache trong các thí nghiệm.
- Nhiều QA trên cùng bảng **không độc lập**; báo số doanh nghiệp, bảng logic, QA, ứng viên và lỗi tự nhiên; dùng bootstrap ghép cặp theo `question_id` và phân tích độ nhạy theo doanh nghiệp/bảng khi đủ cluster.

---

## 4. ARCHITECTURE — HAI LUỒNG PHẢI TÁCH BIỆT

```text
[VIETNAMESE FINANCIAL DATA + VERIFIED PROVENANCE]
                  |
        +---------+-------------------------------+
        |                                         |
[OFFLINE GOLD PIPELINE - Nhân]           [VISIBLE QA PIPELINE]
  verified table -> QA generation          table context + question_vi
  -> gold_evidence / gold_formula                  |
  -> gold_answer                              [LLM generator]
        |                                         |
  [GOLD / LABEL STORAGE]                   [candidate + refs + program]
        |                                         |
        |                      +------------------+------------------+
        |                      |                                     |
        |                   [B0/B1/B2]                      [P1 VERIFIER]
        |                                                        |
        |                                   Question Spec -> Formula Registry
        |                                   Evidence/Period/Unit -> Safe Executor
        |                                                        |
        +------------------------------->[OFFLINE EVALUATOR]<-----+
                                              |
                                    metrics, CI, analysis
```

**Security / anti-leak invariant:** Offline gold and labels may be loaded **only by annotation/evaluation code**, never by generator/verifier input builders. Unit tests phải assert điều này.

### 4.1. Baseline và phương pháp

| ID | Chức năng | Owner |
|---|---|---|
| `B0` | Accept-all: luôn ACCEPT candidate | Long |
| `B1` | LLM-as-a-Judge tiếng Việt, cùng cache; prompt và config cố định | Long |
| `B2` | Calculation-only: kiểm tra biểu thức chạy đúng và output có nhất quán, **không** hiểu công thức theo câu hỏi | Linh |
| `P1` | Question Specification + Formula Registry + Evidence/Period/Unit + safe executor → verdict (verdict 3 lớp và ý tưởng checks kế thừa FinVerify, xem §2.1) | Linh thiết kế; Long triển khai checks và orchestrator |

### 4.2. Thành phần P1 và giao tiếp

**Question Specification — Linh:** nhận câu hỏi + metadata được phép nhìn, xuất đặc tả gồm `metric`, `periods`, `scope`, `operation`, `operand_requirements`, `output_unit`, `status/confidence`. Ưu tiên rules-first; nếu fallback LLM, log và khóa `model_id`, `prompt_version/hash`, temperature. Nếu không hiểu, xuất `UNKNOWN`; không tự đoán.

**Formula Registry — Linh:** định nghĩa phép lookup, difference, growth và share/margin; đối chiếu **cấu trúc phép toán và vai trò toán hạng**, không chỉ so chữ của expression. Các công thức nghiệp vụ mơ hồ phải ghi rõ convention trong QA hoặc loại khỏi scope.

**Safe Executor / `calculation.py` / B2 — Linh:** chỉ phép toán whitelist (`add`, `subtract`, `multiply`, `divide`, chuyển % theo định nghĩa); từ chối zero division, NaN/Inf, expression không hợp lệ, code tùy ý, trộn đơn vị vô nghĩa. Có ≥12 unit tests theo kế hoạch v7.

**Evidence Check — Long:** đối chiếu `evidence_ref` với ô thật và item/metric; xác minh chỉ tiêu + kỳ, không chỉ tìm giá trị số.

**Period / Scope Check — Long:** kiểm ticker, phạm vi, năm/kỳ của từng bằng chứng với đặc tả câu hỏi và provenance; missing metadata không được mặc định đúng.

**Unit / Scale Check — Long:** chuẩn hóa đơn vị đúng quy tắc; tách tiền, tỷ lệ phần trăm, VND/cổ phiếu, các chỉ tiêu đặc thù. `UNKNOWN` nếu không chứng minh được.

**Orchestrator — Long:** thu nhận kết quả các checks, có `reason_code`, áp dụng thứ tự `REJECT > ABSTAIN > ACCEPT`; cùng contract cho test và chạy thật; có fixtures/mocks để người khác phát triển độc lập.

### 4.3. Contract JSON đề xuất cho agent (*chỉ là mẫu giao diện; sửa có version*)

> Đây là **đề xuất kỹ thuật** dựa trên các trường tối thiểu của kế hoạch v7, không phải schema đã triển khai. Trước khi tạo file thực, kiểm tra `schemas/` hoặc tài liệu hiện hữu để không ghi đè contract đã được nhóm chốt.

```json
{
  "question_id": "QA_0001",
  "question_vi": "Doanh thu thuần năm 2023 tăng bao nhiêu phần trăm so với năm 2022?",
  "table_id": "FIRM_A_income_2022_2023",
  "visible_context": {
    "ticker": "FIRM_A",
    "statement": "income_statement",
    "scope": "UNKNOWN",
    "years": [2022, 2023],
    "rows": [
      {"item_code": "NET_REVENUE", "item_name": "Doanh thu thuần", "year": 2022, "value": 400, "unit": "billion_VND"},
      {"item_code": "NET_REVENUE", "item_name": "Doanh thu thuần", "year": 2023, "value": 500, "unit": "billion_VND"}
    ]
  },
  "candidate": {
    "candidate_id": "C_0001",
    "model_id": "model_example",
    "parsed_answer": 20,
    "claimed_unit": "percent",
    "evidence_refs": [
      {"item_code": "NET_REVENUE", "year": 2022},
      {"item_code": "NET_REVENUE", "year": 2023}
    ],
    "program": {"operation": "growth", "numerator": [500, 400], "denominator": 500}
  }
}
```

**Lưu ý:** dữ liệu trên là **giả định**, không có nghĩa `scope=UNKNOWN` mặc nhiên làm kết quả `REJECT`; khi scope là điều kiện thiết yếu cần kiểm tra và không có lỗi rõ ràng, P1 phải `ABSTAIN`. Với chương trình sai mẫu số đã chứng minh, P1 có thể `REJECT` bất kể còn trường UNKNOWN.

**Output tối thiểu đề xuất:**

```json
{
  "candidate_id": "C_0001",
  "verdict": "REJECT",
  "reason_codes": ["WRONG_FORMULA_DENOMINATOR"],
  "check_results": {
    "formula": "FAIL",
    "evidence": "PASS",
    "period": "PASS",
    "unit": "PASS",
    "calculation": "PASS"
  },
  "verifier_version": "P1_v1"
}
```

---

## 5. DATA CONTRACT, BẤT BIẾN VÀ CACHE

Các file tối thiểu theo kế hoạch v7:

| Artifact | Bên tạo / bên được phép đọc | Vai trò |
|---|---|---|
| `tables_verified.jsonl` | Nhân tạo; generator và P1 chỉ thấy **visible subset** | Bảng nhiều năm, provenance và audit |
| `qa_gold.jsonl` | Nhân tạo bằng `generate_gold_qa.py`, Trang review; **evaluator only** | Câu hỏi, đáp án, chứng cứ, phép tính chuẩn |
| `candidates.jsonl` | Long chạy hai LLM rồi lưu immutable | Output tự nhiên, model/prompt/config và refs |
| `labels.jsonl` | Trang tự gán nhãn sơ bộ và audit; **evaluator only** | Verdict chuẩn, loại lỗi, reviewer |
| `u_stress.jsonl` | Nhân tạo, Trang review | Context bị thiếu, gold ABSTAIN để stress test |

**Bảo vệ dữ liệu:** `qa_gold.jsonl` có thể chứa câu hỏi công khai cho generator nhưng không được đưa phần gold ra input. Khi tách input, xuất file `qa_inputs.jsonl` chỉ chứa question + allowed context để tránh rủi ro truyền nhầm entire JSON object.

**Script gold là độc lập:** `generate_gold_qa.py` do Nhân viết **không import `question_spec.py`, `formula_registry.py`, `calculation.py`, `verifiers/` hoặc orchestrator**. Có thể chia sẻ kiểu dữ liệu/JSON schema và quy ước nghiệp vụ được ghi thành tài liệu; evaluator đối chiếu và kiểm tra chéo công thức bằng nhánh độc lập.

**Candidate cache:** key gồm dataset version, question_id, model_id, prompt version/hash, generation params. Lưu `raw_output` và `parsed` (không chỉ parsed); không tạo lại ứng viên khi so B0/B1/B2/P1. Mocks/fixtures phải được đánh dấu riêng, không trộn vào đánh giá lỗi tự nhiên.

**Dev/test:** khóa phân chia theo company/ticker; nếu cùng dữ liệu nguồn có mã hoặc bản ghi trùng giữa các doanh nghiệp cần xử lý leakage. Test được chạy **sau khi** khóa phương pháp và không dùng để chỉnh tham số.

---

## 6. ĐÁNH GIÁ (E1–E4, U) VÀ CÁC CON SỐ CẦN BÁO CÁO

| Experiment | Nội dung | Owner |
|---|---|---|
| `E1` **chính** | So B0/B1/B2/P1 trên **lỗi tự nhiên** sinh từ hai LLM, cùng candidate cache | Trang |
| `E2` | Error analysis theo lỗi sai toán hạng/kỳ, công thức, đơn vị; lỗi chèn nhân tạo **chỉ phụ trợ** | Trang |
| `E3` | Ablation trên **dev** — **chốt 3 nhóm:** E3-A bỏ Evidence+Period (chỉ đo tác động gộp), E3-B bỏ Formula, E3-C bỏ Unit; cùng cache/metric; báo cả coverage và FAR | Trang |
| `E4` | End-to-end TQA đo câu đúng, được chấp nhận/từ chối; cùng cache; offline runner | Long, Trang có thể chạy từ cache |
| `U` | Stress test thiếu bằng chứng, label ABSTAIN; báo riêng 3-class macro-F1/confusion matrix | Nhân tạo; Trang audit |

**Metrics / chính sách:**

- `FAR = (# invalid candidates ACCEPTed) / (# invalid candidates)`; ghi rõ cách xử lý ABSTAIN và nhãn REVIEW_REQUIRED.
- `FRR = (# valid candidates REJECTed) / (# valid candidates)`; **ABSTAIN được báo riêng**, không gộp lén vào REJECT.
- `Accepted Precision = (# valid accepted) / (# all accepted)`; nếu không có ACCEPT thì báo undefined kèm count.
- `Answer Coverage = (# candidate/question được ACCEPT) / (# candidate/question đủ điều kiện)`; xác định đơn vị đo candidate hay question và nhất quán giữa phương pháp.
- `Spec UNKNOWN Rate`, `ABSTAIN by reason`, count theo error type, confusion matrix, latency khi khả thi.
- **RQ2:** so FAR ở *matched coverage* nếu có score/threshold; nếu chỉ có verdict rời rạc, báo mức gần nhất và độ lệch coverage, **không** nói “cùng coverage” nếu chưa thỏa.
- **Bootstrap:** ghép cặp theo `question_id`; nhạy cảm theo company/table khi đủ cluster. Hai đáp án từ hai model của cùng một question không độc lập. Báo CI, số mẫu tuyệt đối, số lỗi tự nhiên và giới hạn nếu tập nhỏ.

**Policy gán nhãn:**

- Nhân tạo gold độc lập; Trang xây auto-label + audit **ít nhất 20%** mẫu chọn đa dạng, **100%** mẫu mơ hồ, parse lỗi, số khớp nhưng evidence sai hoặc mismatch không giải thích được.
- Khi `gold_answer` đúng mà dẫn chứng sai, verdict không được ACCEPT chỉ vì kết quả số trùng.
- `REVIEW_REQUIRED` phải được phân giải trước khi đưa vào main test; không ép thành ACCEPT/REJECT tự động.
- Tập U có `ABSTAIN` chỉ khi **mọi đường bằng chứng hợp lệ đều đã bị loại** khỏi visible context và không có lỗi xác định để REJECT.

---

## 7. PHÂN CÔNG VÀ MỐC BÀN GIAO KHÔNG ĐƯỢC CHẶN NHAU

| Thành viên | Phần sở hữu | Giao cho ai / nhận từ ai |
|---|---|---|
| **Linh** | RQ, Question Spec, Formula Registry, safe executor/B2, ý tưởng Method, paper lead | Đưa interface/fixtures cho Long và Trang; nhận schema Gold từ Nhân |
| **Nhân** | Audit D2/D4, bảng Việt nhiều năm, independent `generate_gold_qa.py`, tập U, 50% kiểm PDF TEST, seminar deck merge | Xuất tables/qa_inputs/qa_gold cho Long/Trang; gửi QC report cho Linh |
| **Trang** | Gold policy, candidate labels, evaluator E1–E3, bootstrap, 50% kiểm PDF TEST, error analysis | Dùng candidate cache Long và gold Nhân; xuất metrics và chart cho paper |
| **Long** | Shared model client, hai LLM generator/candidate cache, B0/B1, Evidence/Period/Unit, orchestrator P1, E4, README/archive | Có D3 cache/fixtures để Trang bắt đầu; import Spec/Formula/B2 từ Linh qua contract |

**Seminar 17 slide:** Linh 1–4, 11 & 15 (hướng phát triển); Trang 5–6 & 12–14 (Related Work, gap, RQs, metrics, phân tích kết quả); Nhân 7–9 & 17; Long 10 & 16. Owner slide cung cấp **nội dung**; **Trang làm toàn bộ slide/ghép deck** (cập nhật 07/12).

**Mốc** (lịch nhóm v7; cập nhật chỉ khi nhóm duyệt):

| Gate | Ngày | Exit criteria | Failover |
|---|---|---|---|
| G0 | **D2 — 08/12** | 4 audit nguồn + quyết định A/B/C; D4 phải xong 3 audit nghiệp vụ | Chuyển vnstock/KBS hoặc nhập bảng PDF; ghi rõ UNKNOWN |
| G1 | **D3 — 09/12** | Schema, mock client, **≥30 natural candidates pilot**, mocks riêng | Trang dùng fixtures, Linh code offline |
| G2 | **D14 — 20/12** | Audit D4 hoàn tất; **≥100 QA gold**; PDF spot-check; B1 thử nghiệm; B2/P1 modules; U pilot | Thu hẹp công thức/ngành, **không hạ chuẩn gold** |
| G3 | **D19–D21 — 25–27/12** | Mục tiêu 150–200 QA, 80–100 test theo công ty, **100% evidence TEST kiểm PDF**, cache, runner | 100–120 QA + giới hạn; bỏ ablation mở rộng trước |
| G4 | **D24 — 30/12** | PDF ACL, slides, data/code/notebook/README, links và rerun | 31/12 chỉ dự phòng/nộp, không thêm tính năng |

**Seminar S = 11/12/2026.** Linh outline S−4 (07/12); nội dung gửi Trang và Trang ghép deck S−2 (09/12); rehearsal S−1 (10/12). Nếu S sát với gate kỹ thuật, **dùng kế hoạch thí nghiệm**, không tự tạo số liệu kết quả.

---

## 8. GỢI Ý CẤU TRÚC REPO (*ĐỀ XUẤT, KHÔNG GHI ĐÈ CẤU TRÚC ĐÃ CÓ*)

```text
LM02-H8/
├── PROJECT_CONTEXT.md               # Có thể sao chép nội dung file này vào đây
├── README.md
├── docs/
│   ├── LM-code_requirements.pdf
│   ├── LM02_H8_Ke_Hoach_Phan_Cong_v7_Research_Alignment.md
│   ├── DATA_POLICY.md
│   └── FORMULA_POLICY.md
├── configs/
│   ├── models.yaml
│   ├── eval.yaml
│   └── splits.yaml
├── schemas/
│   ├── candidate_schema.json
│   ├── question_spec_schema.json
│   └── verifier_output_schema.json
├── data/
│   ├── raw/                     # không commit dữ liệu hạn chế license
│   ├── audit/
│   ├── verified/
│   ├── splits/
│   ├── gold/                    # không cho runtime verifier truy cập
│   ├── inputs/                  # chỉ question + visible context
│   ├── candidates/              # immutable
│   └── labels/                  # chỉ evaluator
├── src/
│   ├── data/
│   │   ├── build_tables.py
│   │   ├── verify_sources.py
│   │   └── generate_gold_qa.py   # độc lập verifier, owner Nhân
│   ├── generator/
│   │   ├── model_client.py
│   │   ├── generate_candidates.py
│   │   └── parse_output.py
│   ├── verifiers/
│   │   ├── question_spec.py
│   │   ├── formula_registry.py
│   │   ├── calculation.py
│   │   ├── evidence_check.py
│   │   ├── period_check.py
│   │   ├── unit_check.py
│   │   ├── llm_judge.py
│   │   └── proposed_verifier.py
│   └── evaluation/
│       ├── gold_policy.py
│       ├── label_candidates.py
│       ├── metrics.py
│       ├── bootstrap.py
│       └── experiments.py
├── tests/
│   ├── fixtures/
│   ├── test_no_gold_leakage.py
│   ├── test_formula_registry.py
│   ├── test_evidence_period_unit.py
│   ├── test_verdict_policy.py
│   └── test_data_split.py
├── results/
├── seminar/
└── paper/
```

Các tên folder/script là **gợi ý tổ chức code**, không phải tên bắt buộc hoặc bằng chứng chúng đã tồn tại. Nếu repo hiện có cấu trúc khác, thích nghi bằng cách bảo toàn contracts và import boundaries.

---

## 9. ACCEPTANCE TESTS / FIXTURES TỐI THIỂU

Agent phải tạo dữ liệu giả định có nhãn rõ ràng, không trộn vào benchmark thật, để kiểm tra:

1. **Đúng đầy đủ:** đúng row/item_code + đúng năm + đúng đơn vị + đúng formula + đúng output ⇒ `ACCEPT`.
2. **Wrong period/operand:** số tồn tại nhưng thuộc năm khác hoặc chỉ tiêu khác ⇒ `REJECT`.
3. **Wrong denominator:** `(new-old)/new` được tính đúng số nhưng sai growth formula ⇒ `REJECT` trong P1, có thể không bị B2 bắt được.
4. **Wrong arithmetic:** biểu thức cho 25 nhưng answer ghi 30 ⇒ `REJECT`.
5. **Wrong scale:** VND vs nghìn/triệu/tỷ VND; EPS VND/cổ phiếu vs VND tổng; % vs tỷ lệ 0–1 ⇒ `REJECT` khi xác định được sai.
6. **Missing required evidence:** thiếu kỳ hoặc hàng cần thiết, không có bằng chứng khác, không có lỗi xác định ⇒ `ABSTAIN`.
7. **Known error plus missing metadata:** có lỗi sai kỳ/công thức được chứng minh và cũng thiếu metadata khác ⇒ `REJECT` ưu tiên.
8. **UNKNOWN spec:** không phân tích được operation/metric thiết yếu ⇒ `ABSTAIN`, log nguyên nhân/UNKNOWN rate.
9. **Provider-derived metric without ground-trace:** không được ACCEPT chỉ vì có trong Parquet, nếu policy yêu cầu ô BCTC gốc.
10. **Data leakage:** test assert input của B0/B1/B2/P1 không chứa `gold_*`, `gold_verdict`, `error_types`, `split` nếu không cần.
11. **Reproducibility:** B0/B1/B2/P1 đọc **cùng candidate cache**, không tự sinh candidate mới; seed và model/prompt config được ghi lại.
12. **Split:** không có ticker chung giữa dev và test; không dùng output test để tuning.
13. **Statistical unit:** hai ứng viên cùng câu hỏi phải được gom theo question khi bootstrap; thêm summary theo company/table nếu đủ mẫu.
14. **Gold separation:** `generate_gold_qa.py` không import hoặc tái sử dụng code P1 / Formula Registry / Safe Executor.
15. **Audit gate:** thiếu nguồn và đơn vị cho pilot ⇒ source status chưa đạt G0, không sinh gold test như thể đã verify.

---

## 10. DEFINITION OF DONE (DoD) CHO MỖI TASK

Một task chỉ được coi là hoàn thành khi có đủ:

- **Code hoặc tài liệu cụ thể** đã commit/chốt đường dẫn, không chỉ mô tả.
- **Input/output schema** và một ví dụ/fixture có thể chạy.
- **Tests** chạy được, có command và kết quả; các lỗi/ngoại lệ được log.
- **Owner** và người reviewer xác định; không thay phần việc của thành viên khác mà không thông báo.
- **Reproducibility:** model ID, prompt version, dependency versions, seed/parameters, dataset hash nếu liên quan.
- **Provenance:** với số liệu benchmark, có chỉ tiêu, kỳ, đơn vị, nguồn báo cáo/PDF hoặc trạng thái chưa xác minh.
- **No-leakage:** gold và labels chỉ đi vào evaluation/audit.
- **Giới hạn:** nếu chưa thể xác nhận một điều kiện, ghi UNKNOWN và điều chỉnh kết luận, không tuyên bố kết quả đã chắc chắn.

### Định dạng báo cáo tiến độ cho AI agent sau một lần code

```text
Task ID / Owner:
Mục tiêu:
File đã tạo/sửa:
Hợp đồng input/output:
Lệnh chạy:
Tests đã chạy + kết quả:
Dữ liệu đã dùng (real/fixture):
Những gì chưa làm / UNKNOWN:
Phụ thuộc cần bàn giao cho ai:
```

### Các tác vụ nên giao agent theo thứ tự

1. **G0:** viết script phân tích Parquet → bốn audit D2 + quyết định A/B/C (chỉ báo cáo những gì dữ liệu thật hỗ trợ).
2. **G1:** khóa schemas, tạo fixtures và shared model client mock; có candidate pilot tách rõ real/mocks.
3. **Data:** dựng bảng nhiều năm, QC và phát triển `generate_gold_qa.py` độc lập P1.
4. **Parallel modules:** Question Spec/Formula/B2 (Linh), Evidence/Period/Unit + client (Long), evaluator/gold policy (Trang), QA/gold/U (Nhân).
5. **P1 integration:** nối modules qua contracts, test 3 verdict và no leakage.
6. **Evaluation:** cache → B0/B1/B2/P1 → E1/E2/E4; U báo riêng; E3 trên dev.
7. **Research outputs:** thống kê + error cases → seminar → ACL paper PDF + code/notebook/data-sharing policy.

---

**Quy trình PR:** `main` được bảo vệ (kể cả admin); mỗi issue một nhánh, PR có `Closes #`, CI `test` phải qua, không bắt buộc duyệt trước G3 (Code Owner xem sau), nhánh cập nhật theo `main`, chỉ squash merge. Chi tiết: v7 mục 6.1.

## 11. NGUYÊN TẮC ĐỐI VỚI SEMINAR VÀ BÀI BÁO

**Seminar 17 slide đã phân công trong v7:**

- Linh: slide 1–4, 11, 15 — motivation, problem, input/output, P1 concept, hướng phát triển.
- Trang: slide 5–6, 12–13 — **Related Work, research gap, RQ1–RQ3** (survey ACL 2026 làm nền; FinVerify là tham khảo phương pháp; gap theo §2.1), baseline, metrics/experiments; slide 14 kế hoạch phân tích kết quả.
- Nhân: slide 7–9, 17 — dữ liệu Việt, audit, gold QA, references (nội dung).
- Trang: dựng toàn bộ slide và ghép deck từ outline của Linh + nội dung các thành viên.
- Long: slide 10, 16 — generator/cache, timeline và risks.

**Final ACL Short Paper (tiếng Anh):** Abstract; Introduction; Problem/Background; Related Work; Method; Experimental Setup; Results & Analysis; Conclusion/Future Work; Summary of proposed method khi phù hợp; link data/code/notebook. **Nội dung chính ≤4 trang**, References ngoài 4 trang. Điều quan trọng là **thực nghiệm và giải thích**, không phải tóm tắt dài bài báo.

**Các tuyên bố phải tránh:**

- “P1 chắc chắn tốt hơn B1” khi chưa có E1/test hợp lệ.
- “Dữ liệu đã xác minh hoàn toàn” chỉ vì spot-check 3–5 ô/bảng hoặc đẳng thức kế toán khớp.
- “100% dữ liệu gốc BCTC” khi một số item là provider-derived.
- “Kiểm tra đúng công thức” nếu B2 chỉ kiểm tính toán cú pháp/nhất quán, không kiểm semantic formula.
- “Giảm hallucination” mà không báo coverage/abstention và số mẫu lỗi tự nhiên.
- “Một kết luận có ý nghĩa thống kê” khi số lỗi/công ty quá ít hoặc dữ liệu câu hỏi trùng nguồn.

---

## 12. TÀI LIỆU ĐỐI CHIẾU

- `LM-code_requirements(1).pdf` — yêu cầu chính thức của thầy, 9 trang. **Không commit vào repo** (tài liệu của giảng viên, repo public; `.gitignore` chặn `LM-code_requirements*.pdf`): mỗi thành viên giữ bản của mình ở thư mục gốc.
- `LM02_H8_Ke_Hoach_Phan_Cong_v7_Research_Alignment.md` — phạm vi, owner, timeline, gate G0–G4, slide, paper và cơ sở nghiên cứu.
- `https://aclanthology.org/2026.acl-long.557/` — **Nền tảng LM02:** Zhou, Ma, Friedrich, Mesgar (2026), *Table Question Answering in the Era of Large Language Models: A Comprehensive Survey of Tasks, Methods, and Evaluation*, ACL 2026 (Long), pp. 12161–12189, DOI 10.18653/v1/2026.acl-long.557.
- `https://huggingface.co/datasets/thanhnp-uel/vietnam-listed-companies-financial-statements` — nguồn Parquet A.
- `https://github.com/thinh-vu/vnstock` — phương án dữ liệu B, cần kiểm tra API/version/provider tại thời điểm triển khai.
- `https://arxiv.org/abs/2611.20423` — **Tham khảo phương pháp chính H8:** Guan, Chen, Meng, Liu (2026), *FinVerify: A Verification Framework for Financial Agents*, arXiv:2611.20423 v1; NeurIPS 2026 Workshop on Who Verifies the Agents?. Official implementation not confirmed.
- VeriFin — Hall, Shome, Eiers (2026), arXiv:2608.10213; FinGround — Guo, Wu, Yiu (2026), ACL 2026 Industry Track, arXiv:2604.23588. Đã đối chiếu trang arXiv (VeriFin v1 10/08/2026, bản mới nhất v3; FinGround v1 26/04/2026). Chưa đưa số liệu thực nghiệm của hai bài vào bảng so sánh.

**Điều kiện kết thúc:** Hệ thống có thể tái lập trên bảng/câu hỏi tài chính tiếng Việt đã kiểm chứng, cùng cache candidate và cùng protocol đánh giá; báo cáo đủ baseline, metric, case analysis và giới hạn; không có leak giữa gold/evaluation và runtime verifier.
