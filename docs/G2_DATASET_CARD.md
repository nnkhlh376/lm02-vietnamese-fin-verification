# Dataset card: G2, QA trên báo cáo tài chính Việt Nam

Trạng thái: **bản nháp 25/12/2026** · Owner: Nhân · Issue: #28

> Số liệu dưới đây lấy từ lần chạy `build` ngày 17/12 (`gold_g2/0.1`), **trước khi kiểm PDF**.
> Ô ghi **[CHỜ]** cần điền hoặc cập nhật sau `apply-pdf`, sau khi dựng lại tập U và sau khi tăng lên ≥150 QA; danh sách ở mục 10.

## 1. Tóm tắt

| | |
|---|---|
| Nội dung | Câu hỏi tiếng Việt về số liệu báo cáo tài chính (BCTC), kèm bảng số liệu, đáp án, công thức và ô bằng chứng |
| Dùng để | Đánh giá verifier: đáp án do LLM sinh ra nên được chấp nhận, bác bỏ hay bỏ ngỏ (ACCEPT / REJECT / ABSTAIN) |
| Quy mô | 120 QA, 40 bảng, 20 doanh nghiệp, khung 2023–2025 **[CHỜ]** |
| Tập U (thiếu bằng chứng) | 240 ca, sinh từ 120 QA trên **[CHỜ]** |
| Ngôn ngữ | Tiếng Việt |
| Phiên bản | QA: `gold_g2/0.1`; U: `u_stress/0.2`; split: `g2_split/1.0` |
| Mức kiểm chứng | Toàn bộ là `SOURCE_A_ONLY`, chưa ô nào được đối chiếu PDF **[CHỜ]** |

Bộ pilot (20 QA `QA_P…`, 5 ca U ban đầu) là bộ riêng, không tính vào các số trên. 10 doanh nghiệp pilot cũng có trong G2, ở phía DEV.

## 2. Các file

| File | Nội dung | Ai được đọc |
|---|---|---|
| `data/inputs/g2/qa_inputs.jsonl` | câu hỏi và bảng nhìn thấy | generator, B1, B2, P1 |
| `data/inputs/g2/u_inputs.jsonl` | như trên, bảng đã bỏ bằng chứng | generator, B1, B2, P1 |
| `data/gold/g2/qa_gold.jsonl` | đáp án, công thức, ô bằng chứng | chỉ evaluator, audit |
| `data/gold/g2/u_stress.jsonl` | mô tả ca U, ô đã bỏ, lý do | chỉ evaluator, audit |
| `data/gold/g2/tables_verified.jsonl` | bảng đầy đủ, kết quả kiểm đẳng thức và kiểm PDF | chỉ evaluator, audit |
| `data/splits/g2_ticker_split.json` | danh sách mã DEV/TEST | mọi người |

Tại ngày viết, `main` chỉ có file split và hai file U; hai file U này là bản cũ, `split = UNASSIGNED`, sẽ được dựng lại. **[CHỜ]** ba file còn lại.

**Trường chính của `qa_gold.jsonl`:** `question_id`, `table_id`, `company`, `question_vi`, `operation`, `gold_evidence_ids` (mã chỉ tiêu, năm, vai trò, nguồn), `gold_formula` (cây phép tính), `gold_answer`, `answer_unit`, `requested_scale`, `direction`, `scope`, `verification_level`, `split`, `review_status`. Quy ước từng trường ở [GOLD_POLICY.md](GOLD_POLICY.md) mục 2. `gold_answer` là số chưa làm tròn, tính bằng đồng hoặc phần trăm, kể cả khi câu hỏi yêu cầu tỷ đồng.

## 3. Nguồn gốc dữ liệu

- **Nguồn A:** [`thanhnp-uel/vietnam-listed-companies-financial-statements`](https://huggingface.co/datasets/thanhnp-uel/vietnam-listed-companies-financial-statements), bản `v1.0.0`, tác giả Ngo Phu Thanh. SHA-256 của từng file Parquet ở [`source_manifest.csv`](../data/audit/source_manifest.csv); mỗi bảng G2 cũng ghi SHA-256 của file nguồn trong `provenance`.
- **Nguồn C:** BCTC dạng PDF do doanh nghiệp công bố, dùng để đối chiếu nguồn A. Link, số trang, người kiểm được ghi theo từng ô trong `sample_pdf_checks`. **[CHỜ]**
- Nguồn A là bảng tổng hợp nhiều doanh nghiệp, không trỏ tới PDF cụ thể và không ghi báo cáo riêng hay hợp nhất. Vì vậy `scope` và ngày kết thúc năm tài chính đang là `UNKNOWN` cho tới khi đọc được từ PDF. Lý do chọn A + C: [D2_source_decision.md](../data/audit/D2_source_decision.md).

## 4. Cách tạo

1. **Chọn doanh nghiệp:** phi tài chính, có đủ số liệu 2023–2025, thứ tự cố định theo seed 10. Bảng phải có doanh thu thuần > lợi nhuận gộp > 0, nợ phải trả và vốn chủ sở hữu dương, và cân đối kế toán khớp trong 0,1%. Hai mã không qua bước này: VPG, GKM.
2. **Dựng bảng:** mỗi bảng là một doanh nghiệp × một loại BCTC × 3 năm. Bảng cân đối kế toán có 118 chỉ tiêu (354 ô), kết quả kinh doanh có 22 chỉ tiêu (66 ô). Bỏ 28 chỉ tiêu: EPS, EBIT/EBITDA, các dòng chỉ thuộc một chế độ báo cáo và các dòng bị gắn cờ bất thường.
3. **Sinh câu hỏi:** 10 mẫu câu, mỗi bảng lấy 3 mẫu khác nhau.
4. **Tính đáp án:** bằng script riêng (`generate_gold_qa.py`, `g2_gold.py`), không dùng code của verifier. Mỗi đáp án được tính lại lần hai từ `gold_formula` và phải khớp.
5. **Kiểm PDF:** 3–5 ô mỗi bảng, quy tắc ở [G2_PDF_SPOTCHECK.md](G2_PDF_SPOTCHECK.md). Bảng lệch mà không giải thích được thì bị loại cùng mọi câu hỏi của bảng.
6. **Tập U:** xem mục 6.

**Dấu:** nguồn A lưu chi phí là số âm, còn BCTC in số dương ([D4_audit_note.md](../data/audit/D4_audit_note.md)). Bảy chỉ tiêu dùng trong câu hỏi (doanh thu thuần, lợi nhuận gộp, lợi nhuận sau thuế, tổng tài sản, nợ phải trả, vốn chủ sở hữu, tổng nguồn vốn) không bị ngược dấu.

## 5. Thống kê QA và split

Chia theo mã công ty, chốt ngày 18/12 trước khi kiểm PDF. Mọi câu và mọi ca U của một công ty nằm cùng một phía.

| | DEV | TEST | Tổng |
|---|---:|---:|---:|
| Doanh nghiệp | 10 | 10 | 20 |
| HNX / HSX | 5 / 5 | 6 / 4 | 11 / 9 |
| Bảng | 20 | 20 | 40 |
| **QA** **[CHỜ]** | **60** | **60** | **120** |
| `lookup` (tra số) | 12 | 12 | 24 |
| `difference` (chênh lệch) | 12 | 12 | 24 |
| `growth` (tăng trưởng %) | 13 | 12 | 25 |
| `share_margin` (tỷ trọng, biên lợi nhuận) | 23 | 24 | 47 |
| Ô bằng chứng, không tính trùng **[CHỜ]** | 87 | 88 | 175 |

- **DEV:** ADC, CAP, FRT, HAH, PGN, PVC, SMC, TDP, THT, VRE.
- **TEST:** BKC, CMX, CX8, HCT, HII, LCG, PGT, TOT, TTT, VFG.

Ví dụ câu hỏi (DEV):

| Phép tính | Câu hỏi | Đơn vị đáp án |
|---|---|---|
| `lookup` | Tổng tài sản của HAH năm 2025 là bao nhiêu tỷ đồng? | VND |
| `difference` | Vốn chủ sở hữu năm 2024 của HAH tăng bao nhiêu tỷ đồng so với năm 2023? | VND |
| `growth` | Tổng tài sản năm 2025 của HAH tăng bao nhiêu phần trăm so với năm 2024? | phần trăm |
| `share_margin` | Biên lợi nhuận gộp năm 2024 của HAH là bao nhiêu phần trăm? | phần trăm |

## 6. Tập U (thiếu bằng chứng)

Mỗi câu QA sinh hai ca, nhãn chuẩn là `ABSTAIN` vì bảng không còn đủ số liệu để trả lời:

| Loại | Cách tạo | Số ca **[CHỜ]** |
|---|---|---:|
| `cell` (khó) | bỏ một ô cần dùng và mọi ô cho phép suy ra lại nó; trung bình bỏ 10,7 ô (3–30) | 120 |
| `year` (dễ) | bỏ cả năm chứa ô đó | 120 |

Ca U nhận split từ câu QA gốc (120 DEV, 120 TEST sau khi dựng lại **[CHỜ]**). 26 ca có một ô còn lại gần bằng giá trị đã bỏ (lệch ≤ 0,5%), được gắn cờ `REVIEW` để người xem lại **[CHỜ]**. Script chỉ tìm đẳng thức tối đa 6 số hạng, nên không loại trừ hoàn toàn khả năng suy lại được số đã bỏ.

## 7. Kiểm tra chất lượng

| Kiểm tra | Kết quả |
|---|---|
| Đẳng thức kế toán (8 loại, mỗi năm, mỗi bảng) | 480/480 `PASS` |
| Đáp án tính lại từ công thức | 120/120 khớp (script dừng nếu lệch) |
| Kiểm PDF 3–5 ô/bảng | 0/171 ô **[CHỜ]** |
| Kiểm PDF ô bằng chứng TEST | 0/88 ô **[CHỜ]** |
| Bảng bị loại, ô phải sửa theo PDF | **[CHỜ]** |
| Người duyệt câu hỏi và đáp án | chưa, cả 120 câu là `PENDING_REVIEW` **[CHỜ]** |

Đẳng thức khớp 100% **không** chứng minh số liệu đúng: nhà cung cấp có thể đã tự tính các dòng tổng. Kiểm 3–5 ô cũng không chứng minh cả bảng đúng.

Mức kiểm chứng ghi ở `verification_level`: `SOURCE_A_ONLY` (chưa kiểm PDF), `PDF_SPOT_CHECKED` (bảng có ≥3 ô khớp), `PDF_VERIFIED_EVIDENCE` (mọi ô bằng chứng của câu đã khớp). Quy định của nhóm: 100% ô bằng chứng TEST phải được kiểm PDF, Nhân và Trang mỗi người 50%; câu `SOURCE_A_ONLY` không vào TEST.

## 8. Giới hạn

- **Mẫu nhỏ và không độc lập.** Ba câu của một bảng có thể dùng chung ô. Khoảng tin cậy tính theo câu có thể quá hẹp; nên phân tích thêm theo doanh nghiệp.
- **Câu hỏi theo mẫu.** Chỉ có 10 mẫu, DEV và TEST dùng chung mẫu, nên TEST đo khả năng áp dụng cho công ty mới, không đo cách hỏi mới. Kế hoạch v7 đặt mục tiêu viết lại tự nhiên 20–30% câu; G2 hiện chưa có câu nào **[CHỜ]**.
- **Câu hỏi cho biết trước hướng.** Câu `growth` và `difference` ghi sẵn "tăng" hoặc "giảm" đúng với đáp án.
- **Phạm vi hẹp.** Chỉ có 4 phép tính, 7 chỉ tiêu, 2 loại BCTC; không có lưu chuyển tiền tệ, ngân hàng, chứng khoán, bảo hiểm.
- **Thiên lệch chọn mẫu.** Điều kiện ở mục 4 loại doanh nghiệp lỗ gộp hoặc âm vốn chủ. Không nên suy kết quả ra toàn thị trường.
- **Năm tài chính.** CAP có thể kết thúc năm vào 30/9, cần xác nhận bằng PDF **[CHỜ]**.

## 9. Sử dụng, giấy phép, trích dẫn

- **Nên dùng:** đánh giá verifier và hệ hỏi đáp trên bảng BCTC tiếng Việt.
- **Không dùng:** ra quyết định đầu tư, hoặc làm nguồn số liệu tài chính. Hãy đọc BCTC gốc.
- **Không dùng TEST** để chỉnh prompt, công thức, ngưỡng hay policy. Không đưa file `gold/` vào prompt.
- **Giấy phép:** trang nguồn A ghi "Open Data / Public Domain" và nhắc người dùng tự kiểm tra điều khoản của tài liệu gốc. Repo không chứa file Parquet hay PDF gốc. Nhóm chưa chọn giấy phép cho phần QA **[CHỜ]**.
- **Dữ liệu cá nhân:** chỉ có số liệu cấp doanh nghiệp.
- **Trích dẫn nguồn A:** khóa `thanhnp2025vnfs` trong [`paper/references.bib`](../paper/references.bib).

**Tái lập** (cần snapshot nguồn A trong `data/raw/source_a`):

```bash
python -m src.data.g2_gold build --parquet-dir data/raw/source_a
python -m src.data.g2_gold apply-pdf --parquet-dir data/raw/source_a \
    --checks data/gold/g2/pdf_spotcheck_done.csv
python -m src.data.build_u_stress --qa-gold data/gold/g2/qa_gold.jsonl \
    --tables data/gold/g2/tables_verified.jsonl --out-dir <thư mục>
```

## 10. Việc cần làm trước khi chốt card

| Cần cập nhật | Lấy từ |
|---|---|
| Số QA, bảng, doanh nghiệp, split theo phép tính (mục 1, 5) | `split_counts` trong `pdf_spotcheck_report.json` |
| Số ô đã kiểm, bảng bị loại, ô đã sửa, `verification_level` (mục 1, 7) | `pdf_spotcheck_report.json` |
| `scope`, năm tài chính (mục 3, 8) | `tables_verified.jsonl` |
| Số ca U, số ca cần xem lại (mục 1, 6) | `u_report.json` sau khi dựng lại |
| Kiểm 100% ô bằng chứng TEST (mục 7) | log của Nhân và Trang (#28, #29) |
| Câu viết lại tự nhiên, giấy phép phần QA (mục 8, 9) | nhóm quyết định |
| Phiên bản và danh sách file (mục 1, 2) | PR dữ liệu G2 |
