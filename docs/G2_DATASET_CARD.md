# Dataset card: G2, QA trên báo cáo tài chính Việt Nam

Trạng thái: **01/01/2027, đã đọc mù các ô TEST (141/141 khớp)** · Owner: Nhân · Issue: #28

> Số liệu lấy từ lần `apply-pdf` với split `g2_split/1.1` (PR #83, đã merge).
> **Lượt đối chiếu PDF đầu tiên do Claude (mô hình AI) đọc, không phải đọc mù.** Các ô bằng chứng TEST đã được đọc mù lại bằng một model khác (GPT-6.2 Sol) và khớp cả 141/141 (mục 7, #31). Chưa có người kiểm lại; các ô DEV chưa đọc mù. Việc còn mở ghi **[CHỜ]**, danh sách ở mục 10.

## 1. Tóm tắt

| | |
|---|---|
| Nội dung | Câu hỏi tiếng Việt về số liệu báo cáo tài chính (BCTC), kèm bảng số liệu, đáp án, công thức và ô bằng chứng |
| Dùng để | Đánh giá verifier: đáp án do LLM sinh ra nên được chấp nhận, bác bỏ hay bỏ ngỏ (ACCEPT / REJECT / ABSTAIN) |
| Quy mô | 168 QA, 56 bảng, 28 doanh nghiệp, khung 2023–2025 |
| Tập U (thiếu bằng chứng) | 336 ca, sinh từ 168 QA trên |
| Ngôn ngữ | Tiếng Việt |
| Phiên bản | QA: `gold_g2/0.1`; U: `u_stress/0.2`; split: `g2_split/1.1` |
| Mức kiểm chứng | 168/168 câu là `PDF_VERIFIED_EVIDENCE`; lượt đầu do Claude đọc, không mù; ô TEST đã đọc mù lại bằng GPT-6.2 Sol, 141/141 khớp |

Bộ pilot (20 QA `QA_P…`, 5 ca U ban đầu) là bộ riêng, không tính vào các số trên. 10 doanh nghiệp pilot đều được xếp vào DEV; riêng CAP bị loại sau khi kiểm PDF.

## 2. Các file

| File | Nội dung | Ai được đọc |
|---|---|---|
| `data/inputs/g2/qa_inputs.jsonl` (và `_dev`, `_test`) | câu hỏi và bảng nhìn thấy | generator, B1, B2, P1 |
| `data/inputs/g2/u_inputs.jsonl` (và `_dev`, `_test`) | như trên, bảng đã bỏ bằng chứng | generator, B1, B2, P1 |
| `data/gold/g2/qa_gold_dev.jsonl` | đáp án, công thức, ô bằng chứng của DEV | chỉ evaluator, audit |
| `data/gold/g2/u_stress_dev.jsonl` | mô tả ca U của DEV, ô đã bỏ, lý do | chỉ evaluator, audit |
| `data/gold/g2/tables_verified.jsonl` | bảng đầy đủ (kể cả bảng bị loại), kết quả kiểm đẳng thức và PDF | chỉ evaluator, audit |
| `data/gold/g2/pdf_spotcheck_done.csv` | phiếu kiểm PDF: số đọc được, link, trang | chỉ evaluator, audit |
| `data/gold/g2/pdf_blindread_form_test.csv`, `pdf_blindread_test.csv`, `pdf_blindread_report.json` | phiếu đọc mù ô TEST (không có số), số đọc mù, kết quả đối chiếu và SHA-256 | chỉ evaluator, audit |
| `data/gold/g2/qa_dropped.jsonl` | câu bị loại và lý do | chỉ evaluator, audit |
| `data/gold/g2/test_gold_sha256.json` | SHA-256 của gold TEST | mọi người |
| `data/splits/g2_ticker_split.json` | danh sách mã DEV/TEST | mọi người |

**Gold TEST không có trong repo** vì repo công khai; repo chỉ có SHA-256 để đối chiếu. Cách này chỉ che được một phần: ai có nguồn A và code đều dựng lại được.

**Trường chính của file gold QA:** `question_id`, `table_id`, `company`, `question_vi`, `operation`, `gold_evidence_ids` (mã chỉ tiêu, năm, vai trò, nguồn), `gold_formula` (cây phép tính), `gold_answer`, `answer_unit`, `requested_scale`, `direction`, `scope`, `verification_level`, `split`, `review_status`. Quy ước từng trường ở [GOLD_POLICY.md](GOLD_POLICY.md) mục 2. `gold_answer` là số chưa làm tròn, tính bằng đồng hoặc phần trăm, kể cả khi câu hỏi yêu cầu tỷ đồng.

## 3. Nguồn gốc dữ liệu

- **Nguồn A:** [`thanhnp-uel/vietnam-listed-companies-financial-statements`](https://huggingface.co/datasets/thanhnp-uel/vietnam-listed-companies-financial-statements), bản `v1.0.0`, tác giả Ngo Phu Thanh. SHA-256 của từng file Parquet ở [`source_manifest.csv`](../data/audit/source_manifest.csv); mỗi bảng G2 cũng ghi SHA-256 của file nguồn trong `provenance`.
- **Nguồn C:** BCTC dạng PDF do doanh nghiệp công bố, dùng để đối chiếu nguồn A. Link, số trang, người kiểm được ghi theo từng ô trong `pdf_spotcheck_done.csv` và `sample_pdf_checks`. Cả 270 ô đều đọc từ báo cáo đã kiểm toán. Riêng file CAP 2025 tên là `VI_BaoCaoTaiChinh_Q4_2025` nhưng là báo cáo năm đã kiểm toán (niên độ 01/10/2024–30/09/2025): trang 10–11 của PDF là báo cáo kiểm toán độc lập số 1002.01.02/2025/BCTC-NTV2 của Công ty TNHH Kiểm toán Nhân Tâm Việt, ngày 05/11/2025. File PDF không commit.
- Nguồn A là bảng tổng hợp nhiều doanh nghiệp, không trỏ tới PDF cụ thể và không ghi báo cáo riêng hay hợp nhất. Vì vậy `scope` và ngày kết thúc năm tài chính lấy từ PDF. Lý do chọn A + C: [D2_source_decision.md](../data/audit/D2_source_decision.md).

## 4. Cách tạo

1. **Chọn doanh nghiệp:** phi tài chính, có đủ số liệu 2023–2025, thứ tự cố định theo seed 10. Bảng phải có doanh thu thuần > lợi nhuận gộp > 0, nợ phải trả và vốn chủ sở hữu dương, và cân đối kế toán khớp trong 0,1%. Ba mã không qua bước này: VPG, GKM, DST. TV2 bị loại trước khi chia vì đổi từ báo cáo riêng sang hợp nhất trong khung 3 năm. Còn 31 doanh nghiệp, 62 bảng, 186 câu trước khi kiểm PDF.
2. **Dựng bảng:** mỗi bảng là một doanh nghiệp × một loại BCTC × 3 năm. Bảng cân đối kế toán có 118 chỉ tiêu (354 ô), kết quả kinh doanh có 22 chỉ tiêu (66 ô). Bỏ 28 chỉ tiêu: EPS, EBIT/EBITDA, các dòng chỉ thuộc một chế độ báo cáo và các dòng bị gắn cờ bất thường.
3. **Sinh câu hỏi:** 10 mẫu câu, mỗi bảng lấy 3 mẫu khác nhau.
4. **Tính đáp án:** bằng script riêng (`generate_gold_qa.py`, `g2_gold.py`), không dùng code của verifier. Mỗi đáp án được tính lại lần hai từ `gold_formula` và phải khớp.
5. **Kiểm PDF:** mọi ô bằng chứng, ít nhất 3 ô mỗi bảng (thực tế 3–6), quy tắc ở [G2_PDF_SPOTCHECK.md](G2_PDF_SPOTCHECK.md). Bảng lệch mà không giải thích được thì bị loại cùng mọi câu hỏi của bảng.
6. **Tập U:** xem mục 6.

**Dấu:** nguồn A lưu chi phí là số âm, còn BCTC in số dương ([D4_audit_note.md](../data/audit/D4_audit_note.md)). Bảy chỉ tiêu dùng trong câu hỏi (doanh thu thuần, lợi nhuận gộp, lợi nhuận sau thuế, tổng tài sản, nợ phải trả, vốn chủ sở hữu, tổng nguồn vốn) không bị ngược dấu.

## 5. Thống kê QA và split

Chia theo mã công ty. Mọi câu và mọi ca U của một công ty nằm cùng một phía. Bản 1.0 (20 mã) chốt ngày 18/12. Bản 1.1 (25/12) thêm 11 mã để đạt ≥150 câu; các mã cũ không đổi phía. Bảng dưới tính sau khi loại 6 bảng ở mục 7.

| | DEV | TEST | Tổng |
|---|---:|---:|---:|
| Doanh nghiệp | 12 | 16 | 28 |
| HNX / HSX | 7 / 5 | 8 / 8 | 15 / 13 |
| Báo cáo hợp nhất / riêng | 6 / 6 | 11 / 5 | 17 / 11 |
| Bảng | 24 | 32 | 56 |
| **QA** | **72** | **96** | **168** |
| `lookup` (tra số) | 14 | 21 | 35 |
| `difference` (chênh lệch) | 15 | 19 | 34 |
| `growth` (tăng trưởng %) | 15 | 18 | 33 |
| `share_margin` (tỷ trọng, biên lợi nhuận) | 28 | 38 | 66 |

- **DEV:** ADC, CAG, FRT, HAH, HCC, NAP, PGN, PVC, SMC, TDP, THT, VRE.
- **TEST:** CMX, CX8, DGW, HCT, HDC, HHS, HII, HJS, KHP, KKC, LCG, NRC, PGT, SHI, TOT, TTT.
- **Có trong file split nhưng đã loại hết bảng:** CAP (DEV); BKC, VFG (TEST).

Ví dụ câu hỏi (DEV):

| Phép tính | Câu hỏi | Đơn vị đáp án |
|---|---|---|
| `lookup` | Tổng tài sản của HAH năm 2025 là bao nhiêu tỷ đồng? | VND |
| `difference` | Vốn chủ sở hữu năm 2024 của HAH tăng bao nhiêu tỷ đồng so với năm 2023? | VND |
| `growth` | Tổng tài sản năm 2025 của HAH tăng bao nhiêu phần trăm so với năm 2024? | phần trăm |
| `share_margin` | Biên lợi nhuận gộp năm 2024 của HAH là bao nhiêu phần trăm? | phần trăm |

## 6. Tập U (thiếu bằng chứng)

Mỗi câu QA sinh hai ca, nhãn chuẩn là `ABSTAIN` vì bảng không còn đủ số liệu để trả lời:

| Loại | Cách tạo | Số ca |
|---|---|---:|
| `cell` (khó) | bỏ một ô cần dùng và mọi ô cho phép suy ra lại nó; trung bình bỏ 11,5 ô (3–32) | 168 |
| `year` (dễ) | bỏ cả năm chứa ô đó | 168 |

Ca U nhận split từ câu QA gốc (DEV 144, TEST 192). 39 ca (DEV 18, TEST 21) có một ô còn lại gần bằng giá trị đã bỏ (lệch ≤ 0,5%), được gắn cờ `REVIEW`. Kết quả duyệt (01/01/2027): giữ cả 39 ca. 38 ca Trang chấp nhận kết quả kiểm bằng script (ô gần bằng là chỉ tiêu hoặc năm khác, không suy lại được ô đã bỏ). 1 ca biên Trang tự quyết: U_C0146, ô còn lại là LNST của cổ đông công ty mẹ, không phải LNST hợp nhất đã bỏ; giữ vì `EQUIVALENT_ITEMS` chỉ có cặp tổng tài sản, nên candidate dùng ô này là dùng sai chỉ tiêu và bị `REJECT`, nhất quán với tập main. Kết quả ở [`u_flagged_review.csv`](../data/gold/g2/u_flagged_review.csv). Script chỉ tìm đẳng thức tối đa 6 số hạng, nên không loại trừ hoàn toàn khả năng suy lại được số đã bỏ.

## 7. Kiểm tra chất lượng

| Kiểm tra | Kết quả |
|---|---|
| Đẳng thức kế toán (8 loại, mỗi năm, 62 bảng) | 744/744 `PASS` |
| Đáp án tính lại từ công thức | khớp cả 186 câu đã sinh (script dừng nếu lệch) |
| Đối chiếu PDF, Claude đọc | 270/270 ô: 264 khớp, 6 lệch (đều của CAP), 0 ô phải sửa |
| Đọc mù lại bằng model khác, các ô TEST của bảng còn giữ | 141/141 ô khớp cả nguồn A và lượt Claude đọc (GPT-6.2 Sol); 16 ô của BKC, VFG không đọc vì bảng đã loại |
| Người xem 6 ô lệch của CAP | Nhân xem lại với PDF (01/01/2027): số PDF trong phiếu đúng; lệch vì CAP chốt năm tài chính 30/9 còn nguồn A theo 31/12, nên loại CAP là đúng |
| Bảng bị loại | 6/62 bảng, kéo theo 18 câu |
| Người duyệt câu hỏi và đáp án | TEST: Trang duyệt 96/96 câu, đều `APPROVE` (01/01/2027). 91 câu không có cờ tự động, Trang chấp nhận kết quả kiểm bằng script; 5 câu có cờ, Trang xem ghi chú rồi quyết. Kết quả ở [`test_gold_review.csv`](../data/gold/g2/test_gold_review.csv), không có đáp án; file gold TEST vẫn ghi `PENDING_REVIEW` vì không commit. DEV: còn `PENDING_REVIEW`, duyệt cùng lúc với audit nhãn **[CHỜ]** |

**Bảng bị loại:** CAP (2 bảng: năm tài chính kết thúc 30/9, số nguồn A lệch với PDF); BKC và VFG (4 bảng: đổi giữa báo cáo riêng và hợp nhất trong khung 3 năm).

**Cách đọc PDF:** khi đọc, Claude thấy sẵn số của nguồn A trong phiếu, nên đây **không phải đọc mù** và tỷ lệ khớp 264/270 có thể cao hơn thực tế. Theo review #83, cần một lượt đọc mù bằng model khác trước khi chạy TEST. Ô nào cả hai lượt đọc và nguồn A cùng khớp thì coi là đã kiểm; người chỉ xem các ô lệch. Phần lớn báo cáo là bản scan (theo mô tả PR #83).

**Đọc mù (31/12/2026–01/01/2027, #31):** GPT-6.2 Sol, mức suy luận High, qua ChatGPT (Temporary Chat, mỗi mã một cuộc trò chuyện, upload PDF gốc). Phiếu `pdf_blindread_form_test.csv` chỉ ghi vị trí ô (mã, báo cáo, phạm vi, năm, chỉ tiêu, mã dòng TT200, link, gợi ý trang lấy từ lượt Claude), không có số, đơn vị hay kết quả lượt trước. Kết quả: 141/141 ô khớp cả nguồn A và lượt Claude (dung sai như trên), không ô nào lệch hay không đọc được, nên không cần người xem tay; 4 ô có dấu mộc đè lên số, model vẫn ghi đọc rõ. Tái lập phần đối chiếu: `python -m src.data.g2_blindread compare --blind data/gold/g2/pdf_blindread_test.csv`. Giới hạn: hai lượt đều là LLM, gợi ý trang lấy từ lượt đầu, và chỉ các ô TEST được đọc mù.

Đẳng thức khớp 100% **không** chứng minh số liệu đúng: nhà cung cấp có thể đã tự tính các dòng tổng. Kiểm vài ô cũng không chứng minh cả bảng đúng.

Mức kiểm chứng ghi ở `verification_level`: `SOURCE_A_ONLY` (chưa kiểm PDF), `PDF_SPOT_CHECKED` (bảng có ≥3 ô khớp), `PDF_VERIFIED_EVIDENCE` (mọi ô bằng chứng của câu đã khớp). Script gán các mức này theo phiếu, **không phân biệt người hay Claude đọc**; xem cột `checked_by`. Vì vậy nhãn `PDF_VERIFIED_EVIDENCE` hiện tại chưa tính lượt đọc mù. Kế hoạch v7 yêu cầu kiểm PDF 100% ô bằng chứng TEST; điều kiện này đạt từ 01/01/2027 với lượt đọc mù ở trên (#31). Câu `SOURCE_A_ONLY` không vào TEST.

## 8. Giới hạn

- **Mẫu nhỏ và không độc lập.** Ba câu của một bảng có thể dùng chung ô. Khoảng tin cậy tính theo câu có thể quá hẹp; nên phân tích thêm theo doanh nghiệp.
- **Câu hỏi theo mẫu.** Chỉ có 10 mẫu, DEV và TEST dùng chung mẫu, nên TEST đo khả năng áp dụng cho công ty mới, không đo cách hỏi mới. Kế hoạch v7 đặt mục tiêu viết lại tự nhiên 20–30% câu; G2 không làm (quyết định 30/12, review #81), vì input DEV đã được ghim hash trước khi sinh candidate.
- **Câu hỏi cho biết trước hướng.** Câu `growth` và `difference` ghi sẵn "tăng" hoặc "giảm" đúng với đáp án.
- **Phạm vi hẹp.** Chỉ có 4 phép tính, 7 chỉ tiêu, 2 loại BCTC; không có lưu chuyển tiền tệ, ngân hàng, chứng khoán, bảo hiểm.
- **Thiên lệch chọn mẫu.** Điều kiện ở mục 4 loại doanh nghiệp lỗ gộp hoặc âm vốn chủ; bước kiểm PDF loại doanh nghiệp đổi loại báo cáo hoặc lệch năm tài chính. Không nên suy kết quả ra toàn thị trường.
- **Lẫn báo cáo riêng và hợp nhất giữa các công ty.** 11 công ty dùng báo cáo riêng, 17 dùng báo cáo hợp nhất. Mỗi bảng chỉ có một loại, nhưng không nên so số tuyệt đối giữa các công ty.
- **Bản báo cáo.** Có công ty trình bày lại số năm trước trong báo cáo năm sau. PGN 2025 có ý kiến kiểm toán ngoại trừ, NRC có lưu ý về hoạt động liên tục (theo PR #83).

## 9. Sử dụng, giấy phép, trích dẫn

- **Nên dùng:** đánh giá verifier và hệ hỏi đáp trên bảng BCTC tiếng Việt.
- **Không dùng:** ra quyết định đầu tư, hoặc làm nguồn số liệu tài chính. Hãy đọc BCTC gốc.
- **Không dùng TEST** để chỉnh prompt, công thức, ngưỡng hay policy. Không đưa file `gold/` vào prompt.
- **Giấy phép:** trang nguồn A ghi "Open Data / Public Domain" và nhắc người dùng tự kiểm tra điều khoản của tài liệu gốc. Repo không chứa file Parquet hay PDF gốc. Câu hỏi, đáp án và nhãn do nhóm tạo: đề xuất CC BY 4.0 (review #81); Nhân đồng ý (01/01/2027), chờ các thành viên còn lại xác nhận **[CHỜ]**. Giấy phép này **không** áp dụng cho số liệu của nguồn A và các file PDF gốc; hai phần đó theo điều khoản của nguồn tương ứng.
- **Dữ liệu cá nhân:** chỉ có số liệu cấp doanh nghiệp.
- **Trích dẫn nguồn A:** khóa `thanhnp2025vnfs` trong [`paper/references.bib`](../paper/references.bib).

**Tái lập** (cần snapshot nguồn A trong `data/raw/source_a`):

```bash
python -m src.data.g2_gold apply-pdf --parquet-dir data/raw/source_a \
    --checks data/gold/g2/pdf_spotcheck_done.csv
python -m src.data.build_u_stress --qa-gold data/gold/g2/qa_gold.jsonl \
    --tables data/gold/g2/tables_verified.jsonl --out-dir data/cache/g2_test/u
```

`apply-pdf` ghi đè `data/gold/g2/`, nên chạy trên bản clone sạch. Cách tách gold TEST và so SHA-256: [G2_PDF_SPOTCHECK.md](G2_PDF_SPOTCHECK.md) mục 4.

## 10. Việc còn mở

| Việc | Người làm |
|---|---|
| Duyệt câu hỏi và đáp án (`PENDING_REVIEW`) của DEV, cùng lúc với audit nhãn. TEST đã xong (01/01/2027) | Trang |
| Xác nhận giấy phép CC BY 4.0 cho phần QA (Nhân đã đồng ý) | các thành viên còn lại |
