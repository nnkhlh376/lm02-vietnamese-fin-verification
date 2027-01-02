# GOLD_POLICY: nhãn chuẩn, auto-label, audit và metrics (issue #3)

Trạng thái: **v0.7.1, nháp** (v0.4 sửa theo review #51 ngày 09/12 và 12/12; v0.5 đồng bộ FORMULA_POLICY v1.3, xem mục 8; v0.6 đồng bộ v1.4, xem mục 9; v0.7 ghi D-07 (chấm điểm), xem mục 10; v0.7.1 ghi nơi đếm lượt gọi không ra candidate và chia người audit, xem mục 11) · Owner: Trang · Dựa trên [FORMULA_POLICY.md](FORMULA_POLICY.md) **v1.4** (#75), kế hoạch v7 mục 5, PROJECT_CONTEXT mục 6.

Chỉ code evaluator và người audit đọc nhãn. Generator và verifier không đọc `data/gold/`, `data/labels/`. Không đổi policy sau khi đã nhìn kết quả TEST.

## 1. Nhãn

Nhãn trả lời câu hỏi: *đáp án của candidate này có đúng không?* Việc đáp án có kiểm chứng được hay không là phần việc của verifier (ABSTAIN), không phải của nhãn.

| `gold_verdict` | Nghĩa |
|---|---|
| `ACCEPT` | Có đáp án số; đáp án và đơn vị đúng; không có lỗi ô bằng chứng hay công thức nào chứng minh được. |
| `REJECT` | Có ít nhất một lỗi chứng minh được, kể cả không có đáp án số (`NO_ANSWER`). |
| `ABSTAIN` | Chỉ dùng cho tập U: context nhìn thấy không đủ để chứng minh hay bác bỏ, và không có lỗi nào khác. |
| `null` | Chưa quyết được (`review_status = REVIEW_REQUIRED`). |

Số trùng nhưng **dẫn sai** ô, sai kỳ hoặc sai công thức vẫn là `REJECT`. Số đúng mà **không dẫn** ô hoặc chương trình không lấy toán hạng qua `ref` được xử lý theo mục 4.1.

Ràng buộc theo tập (`eval_set`):

- `main` (dev, test, pilot): không có `ABSTAIN`.
- `U`: không có `ACCEPT`, vì bằng chứng cần thiết đã bị loại khỏi context nên không chứng minh được đáp án đúng. `REJECT` vẫn hợp lệ nếu có lỗi chứng minh được.

## 2. Gold từ Nhân

Đã khớp với `qa_gold.jsonl` và `u_stress.jsonl` ở #52.

| Trường | Quy ước |
|---|---|
| `question_id`, `table_id`, `company`, `split` | Như v7 mục 3.3. |
| `operation` | `lookup`, `difference`, `growth`, `share_margin`. |
| `gold_answer` | Số ở đơn vị chuẩn (VND đồng hoặc số phần trăm); `difference` và `growth` giữ dấu (vd câu "giảm" có `gold_answer` âm). |
| `answer_unit` | `VND`, `percent`, `VND_per_share`. |
| `requested_scale` | `unit`, `thousand`, `million`, `billion` hoặc `null`: scale câu hỏi yêu cầu (vd "bao nhiêu tỷ đồng"). |
| `direction` | `increase`, `decrease`, `none`: câu hỏi hỏi theo hướng nào (`difference` và `growth`). |
| `gold_evidence_ids` | Danh sách `{item_code, year, role}`. |
| `gold_formula` | Cây phép tính cùng dạng `program` trong `candidate_schema.json`. |
| `scope`, `verification_level` | Mọi bảng nguồn A hiện là `scope = UNKNOWN`, `SOURCE_A_ONLY` (mục 6). |
| `qa_generation_version` | Ghi vào `gold_version` của nhãn. |

Tập U (`u_stress.jsonl`) có `case_id`, `base_question_id` và `context_removed` (các ô đã bị loại khỏi context).

**Hai trạng thái review khác nhau, không lẫn:**

- `review_status` **trong file gold** (vd `PENDING_REVIEW`) là trạng thái duyệt **câu hỏi và đáp án gold** của Nhân. Gold chưa duyệt chỉ dùng cho pilot, không dùng cho TEST.
- `review_status` **trong `labels.jsonl`** (`AUTO`, `AUDITED`, `ADJUDICATED`, `REVIEW_REQUIRED`, mục 4) là trạng thái của **nhãn candidate**.

## 3. Auto-label

Đầu vào: gold, candidate, bảng nhìn thấy. Auto-label tính toán bằng code riêng trong `src/eval/`, không import `src/verifiers/`. Chạy đủ các bước, gom mọi lỗi và mọi cờ review (`review_flags`).

| Bước | Kiểm | Lỗi (`error_types`) | Cờ review (`review_flags`) |
|---|---|---|---|
| 1. Đáp án | Parse được số và đơn vị | `parsed_answer = null`, không hữu hạn hoặc quá lớn để biểu diễn (vd 10^400): `NO_ANSWER` (bỏ qua bước 2, 3, 6) | `claimed_unit = UNKNOWN`: `UNKNOWN_UNIT` |
| 2. Đơn vị | Loại đơn vị khớp `answer_unit` | `WRONG_UNIT_TYPE` | |
| 3. Giá trị | `parsed_answer × claimed_scale` khớp `gold_answer` theo dung sai FORMULA_POLICY v1.3 mục 5 | Lệch đúng hệ số 10^k: `WRONG_UNIT_SCALE` (xem quy tắc scale). Lệch khác mà bước 4–6 không giải thích được: `WRONG_ANSWER` | |
| 4. Bằng chứng | Tập ô dẫn khớp `gold_evidence_ids` | Dẫn ô không có trong bảng nhìn thấy (và không phải ô gold đã bị loại ở tập U): `EVIDENCE_NOT_FOUND`; đúng chỉ tiêu, sai năm: `WRONG_PERIOD`; sai chỉ tiêu: `WRONG_OPERAND_ITEM` | Không dẫn ô nào: `NO_EVIDENCE`; dẫn thiếu hoặc thừa ô mà không sai ô nào: `EVIDENCE_INCOMPLETE`; ô thuộc cặp chỉ tiêu có thể tương đương (vd `bs_tong_tai_san` và `bs_tong_cong_tai_san`): `EQUIVALENT_ITEM` |
| 5. Công thức | Thay giá trị giả ngẫu nhiên vào các ô, so kết quả `program` với `gold_formula` | Mẫu số sai: `WRONG_FORMULA_DENOMINATOR`; đảo thứ tự: `WRONG_FORMULA_ORDER`; còn lại: `WRONG_FORMULA_OPERATION` | `program = null`: `NO_PROGRAM`; toán hạng không lấy qua `ref` hoặc `const` khác `100`/hệ số scale (FORMULA_POLICY v1.3 mục 4.1): `PROGRAM_NOT_GROUNDED`. Ngoại lệ duy nhất: câu `growth` mà **toàn bộ** `program`, sau khi bỏ phép nhân/chia với `100` hoặc hệ số scale, là `v(m, t1) / v(m, t2) − 1` (cùng chỉ tiêu, hai năm khác nhau): hằng số `1` này được coi là bám ô |
| 6. Phép tính | Chạy `program` trên giá trị thật, so với `parsed_answer × claimed_scale` | Lệch: `CALC_MISMATCH` (kể cả `program` và đáp án khác loại đơn vị: phần trăm, VND, VND/cổ phiếu, trừ khi bước 2 đã ghi `WRONG_UNIT_TYPE`); không chạy được: `CALC_ERROR` | |

**Đơn vị trong `program` (bước 5, 6):** theo FORMULA_POLICY v1.3 mục 4.2, nhân hoặc chia cho `100`, `1e3`, `1e6`, `1e9` bên trong `program` là đổi đơn vị, không đổi đại lượng. Auto-label so **đại lượng** (phần trăm quy về điểm phần trăm, tiền quy về đồng), không so con số thô. Vì vậy `(c − b) / b` và `(c − b) / b × 100` cùng là 25%, `v / 1e6` và `v / 1e9` cùng là số tiền `v`, và không cái nào là lỗi. Hệ số còn thừa sau khi kết quả đã ở một đơn vị người đọc dùng là phép tính thật, ví dụ `(c − b) / b × 100 × 100` là 2500%, một ô tiền nhân 100 là 100 lần số tiền đó. Auto-label tự cài lại quy tắc này, không gọi code của executor.

**Dung sai (bước 3, 6):** dùng đúng bộ dung sai FORMULA_POLICY v1.3 mục 5, chung với B2 và P1. Với `percent`, `h` tính theo số **như candidate viết trong `raw_output`** (vd "19.0" khác "19"), nên auto-label đọc token gốc, không chỉ `parsed_answer`. Cách đọc giống B2 (#61): lấy trường `"answer"` cấp ngoài cùng của object JSON đầu tiên trong `raw_output` (kể cả trong code fence), chỉ dùng khi token bằng `parsed_answer`; nếu không có thì tính `h` từ `parsed_answer`. Tiền chỉ dùng ±0,5%, không dùng `h`.

**Quy tắc tránh đếm trùng:**

- **Ô sai kéo theo công thức khác:** nếu chỉ vì sai ô (bước 4) mà công thức khác đi thì ghi lỗi ô, không ghi thêm lỗi công thức.
- **Scale:** lệch đúng một hệ số 10^k với k ∈ {±2, ±3, ±6, ±9} ở bất kỳ bước nào (bước 3, 5 hoặc 6) chỉ ghi `WRONG_UNIT_SCALE`, không ghi lỗi công thức hay `CALC_MISMATCH`. Ở bước 5, điều kiện là tỷ số `program / gold_formula` bằng cùng một hệ số 10^k ở mọi lần thay giá trị ngẫu nhiên, sau khi đã tính theo đại lượng như trên (vd nhân `100` hai lần). Thiếu `× 100` mà đáp án ghi 25% thì không lỗi. Thiếu `× 100` mà đáp án ghi 0,25% thì bị bắt ở bước 3 và 6. Ví dụ "Sai scale" ở FORMULA_POLICY mục 8 chỉ có một code, nhãn gold cũng vậy.
- **Câu hỏi `direction = decrease`** với `operation` là `difference` hoặc `growth` (FORMULA_POLICY v1.3 mục 2.1): bước 3 so `|answer|` với `|gold_answer|`, nên "giảm 94,6 tỷ" khớp gold `−94.592.400.624`. Bước 5 chấp nhận `program` bằng `gold_formula` **hoặc** bằng `−gold_formula` (vd `base − compare`, `(base − compare) / base × 100`). Mẫu số sai vẫn bị bắt vì không bằng ±gold. Câu `direction = increase` mà ra `−gold_formula` vẫn là `WRONG_FORMULA_ORDER`. Câu `increase`/`none` và mọi câu `lookup`, `share_margin` so **có dấu**: đáp án ngược dấu là sai (cùng hướng với FORMULA_POLICY v1.3 mục 2.1).
- **Program đảo thứ tự** (câu `difference`/`growth`, bước 5 ra tỷ số −1 hoặc −10^k): bước 6 chấp nhận đáp án bằng kết quả `program` hoặc bằng kết quả đó đổi dấu. Đáp án đúng như gold hay chép đúng giá trị (âm) của `program` thì chỉ ghi `WRONG_FORMULA_ORDER` (một lỗi, một mã: FORMULA_POLICY v1.4 P8, giống P1); đáp án khác cả hai thì ghi thêm `CALC_MISMATCH`. `lookup` và `share_margin` không đổi dấu.

**`NO_ANSWER`:** cùng tên và cùng hệ quả với verifier (B2 ở #54; FORMULA_POLICY v1.2): không có đáp án số thì không thể là "đúng", nên `REJECT`. Không dùng `WRONG_ANSWER` vì `WRONG_ANSWER` nghĩa là *có* số nhưng sai, tách riêng để thống kê lỗi. Mọi ca `NO_ANSWER` vào audit 100% để phân biệt model không trả lời với parser đọc sót (mục 4). Parser đọc sót thì sửa parser, không sửa nhãn, và **chỉ sửa trên DEV** *(v0.7, D-07 điểm 6)*: parser đóng băng trước TEST. Trên TEST, ca parser đọc sót vẫn giữ nhãn `NO_ANSWER`, được đếm theo model và ghi vào Limitations; không sửa parser rồi chấm lại TEST. Candidate **không có cả chương trình lẫn đáp án**: nhãn `REJECT` (`NO_ANSWER`, kèm cờ `NO_PROGRAM`), giống P1; B2 ra ABSTAIN (`NO_PROGRAM`) theo FORMULA_POLICY v1.3 mục 6.

`WRONG_SCOPE` có trong từ vựng nhưng auto-label không sinh ra (ô chỉ có `item_code`, `year`; mọi bảng nguồn A có `scope = UNKNOWN`). Nhãn này chỉ dùng khi audit tay.

**Kết luận:**

1. Có lỗi → `REJECT`, `review_status = AUTO`.
2. Không lỗi nhưng có cờ → `gold_verdict = null`, `REVIEW_REQUIRED`. Ngoại lệ ở tập U (xem dưới).
3. Không lỗi, không cờ → `ACCEPT` (tập `main`) hoặc `ABSTAIN` (tập `U`), `AUTO`.

Vì vậy nhãn `AUTO` có verdict `ACCEPT` luôn có `review_flags` rỗng (schema chặn).

**Tập U:** bước 3 không áp dụng vì không kiểm được đáp án bằng bảng nhìn thấy. Dẫn ô gold đã bị loại khỏi context (`context_removed`) **không** phải lỗi: FORMULA_POLICY v1.1 mục 6 xếp ca này vào `MISSING_EVIDENCE` (ABSTAIN), không phải `EVIDENCE_NOT_FOUND`. Dẫn ô không tồn tại cả trong bảng gốc → `EVIDENCE_NOT_FOUND` → `REJECT`. Các lỗi khác (dùng sai chỉ tiêu hoặc thay năm yêu cầu bằng một năm có trong bảng, công thức, phép tính, `NO_ANSWER`) vẫn → `REJECT`. Không lỗi → `ABSTAIN`. Tập U không bao giờ ra `ACCEPT`. Quy tắc này trùng với phương án (b) ở FORMULA_POLICY v1.3 mục 7 (thiếu bằng chứng không che lỗi độc lập). Khác biệt duy nhất: gold thấy bảng gốc nên phân biệt được ô bị loại khỏi context với ô không có cả trong bảng gốc (`EVIDENCE_NOT_FOUND`); P1 không thấy bảng gốc nên không báo trường hợp sau.

Ở tập U, các cờ `NO_EVIDENCE`, `EVIDENCE_INCOMPLETE`, `NO_PROGRAM`, `PROGRAM_NOT_GROUNDED`, `UNKNOWN_UNIT` **không** chặn kết luận `ABSTAIN`: đáp án vốn không chứng minh được, nên thiếu ô hay thiếu program không đổi nhãn. Các cờ này vẫn được ghi để thống kê. Chỉ `EQUIVALENT_ITEM` vẫn dẫn tới `REVIEW_REQUIRED`, vì cần người quyết ô đó là đúng chỉ tiêu hay `WRONG_OPERAND_ITEM` (`REJECT`).

`error_types` dùng tên reason code của FORMULA_POLICY mục 6, thêm `WRONG_ANSWER` (chỉ evaluator dùng) và `NO_ANSWER`. Mỗi nhãn ghi `labeler_version` (version + git hash của auto-label) để biết nhãn sinh từ bản quy tắc nào; sửa quy tắc sau audit thì chạy lại và tăng version.

### 3.1. Test bắt buộc khi viết `src/eval/` (#12)

Mỗi ca một unit test, số giả định trừ khi ghi khác:

| Ca | Kỳ vọng |
|---|---|
| `difference` giảm, gold có dấu (dạng `QA_P0015`, gold âm), candidate trả độ lớn dương | Không lỗi |
| `growth` giảm, program `(base − compare) / base × 100`, đáp án dương | Không lỗi |
| `direction = increase`, program `base − compare`, đáp án đúng như gold | Chỉ `WRONG_FORMULA_ORDER` |
| `direction = increase`, program `base − compare`, đáp án chép giá trị (âm) của program *(v0.6)* | Chỉ `WRONG_FORMULA_ORDER` (P8) |
| `growth` thiếu `× 100`, đáp án 0,25 | Chỉ `WRONG_UNIT_SCALE` |
| `growth` thiếu `× 100`, đáp án 25% *(v0.5)* | Không lỗi |
| `growth` nhân `100` hai lần, đáp án 25% *(v0.5)* | Chỉ `WRONG_UNIT_SCALE` |
| `program` ra tiền (`compare − base`), đáp án ghi phần trăm *(v0.5)* | Có `CALC_MISMATCH` |
| Program đúng (ra 25) nhưng ghi 0,25 | Chỉ `WRONG_UNIT_SCALE` |
| Sai mẫu số | `WRONG_FORMULA_DENOMINATOR` |
| `parsed_answer = null` | `REJECT`, `NO_ANSWER` |
| Tập U, dẫn ô gold đã bị loại, không lỗi khác | `ABSTAIN` |
| Đáp án `percent` làm tròn "19%" khi đúng là 19,37 | Khớp (dung sai `h`) |

## 4. Audit

Người audit: Trang audit nhãn QA (DEV và TEST, gồm E1); Nhân audit nhãn tập U (DEV và TEST). Chia theo #22, 02/01/2027. Hai người dùng cùng quy tắc dưới đây.

- **100%:** mọi ca `REVIEW_REQUIRED`; mọi ca đáp án số khớp gold nhưng bị `REJECT`; mọi ca `NO_ANSWER`.
- **Ngẫu nhiên ≥20%** các nhãn `AUTO` còn lại, phân tầng theo công ty × phép toán × verdict, mỗi tầng ít nhất 1 mẫu. Ghi seed để tái lập.
- Nếu người audit sửa nhãn trong một tầng, kiểm thêm toàn bộ tầng đó và sửa auto-label nếu là lỗi quy tắc.
- Người audit đối chiếu câu hỏi, bảng, gold và `raw_output`, không nhìn kết quả của B1, B2, P1.
- **Không xem verdict trước khi audit xong.** Người audit không mở output, verdict hay số liệu (`summary.json`, verdict, metric) của B0, B1, B2, P1 và E3 trên tập đang audit (DEV hoặc TEST, QA hoặc U) cho tới khi audit tập đó xong và nhãn đã chốt. Người chạy runner chỉ đăng `manifest_hash` và chỗ để file lên #30, không đăng số verdict (chốt trên #22, 02/01/2027). Nếu lỡ xem thì ghi rõ trong tài liệu kết quả, như đã ghi ở pilot D3 (EVAL_PILOT_D3 §2).
- Sau audit vẫn giữ nguyên `review_flags` để thống kê.

| `review_status` | Nghĩa | Bắt buộc |
|---|---|---|
| `AUTO` | Nhãn máy, chưa ai xem | `label_method = auto` |
| `AUDITED` | Người đã xem và chốt | `reviewer` |
| `ADJUDICATED` | Hai người bất đồng hoặc ca khó đã phân xử | `reviewer`, `adjudication_note` |
| `REVIEW_REQUIRED` | Chờ người quyết | `gold_verdict = null`, ít nhất một `review_flags` |

Ca còn `REVIEW_REQUIRED` sau audit bị loại khỏi main test và được báo số lượng.

### 4.1. Đáp án đúng nhưng không dẫn ô hoặc chương trình không bám ô

Cờ `NO_EVIDENCE`, `NO_PROGRAM`, `PROGRAM_NOT_GROUNDED` khi không có lỗi nào khác. Các ca này **không** bị loại khỏi main test: loại đi sẽ che mất chi phí thật của P1 (P1 ABSTAIN `MISSING_EVIDENCE`, `NO_PROGRAM` hoặc `PROGRAM_NOT_GROUNDED` ở các ca này, làm giảm coverage). Người audit đọc `raw_output`:

1. Số đúng và `raw_output` không mâu thuẫn (không nêu sai toán hạng, kỳ hay công thức) → `ACCEPT`.
2. `raw_output` cho thấy toán hạng, kỳ hoặc công thức sai → `REJECT` với lỗi tương ứng.
3. Mơ hồ thật → giữ `REVIEW_REQUIRED`.

Báo riêng số ca có các cờ này theo từng model.

## 5. File `labels.jsonl`

Schema: [`schemas/label_schema.json`](../schemas/label_schema.json). Mỗi dòng một candidate, lưu ở `data/labels/`. Trường chính: `gold_verdict`, `error_types`, `review_flags`, `eval_set`, `label_method`, `review_status`, `labeler_version`, `reviewer`, `adjudication_note`; tùy chọn `gold_version`.

## 6. Metrics

**Đơn vị đo: candidate.** Báo cho từng model và gộp. E4 báo thêm theo question.

**Tập được tính (N):** candidate tự nhiên (không phải mock) thuộc `eval_set = main` có nhãn `ACCEPT` hoặc `REJECT`. Gọi *đúng* là nhãn `ACCEPT`, *sai* là nhãn `REJECT`.

**Scope chưa xác minh:** câu hỏi trên bảng `SOURCE_A_ONLY` (scope `UNKNOWN`, P1 gắn cờ `SCOPE_UNVERIFIED`) không vào TEST và không tính vào FAR, FRR, coverage của TEST (FORMULA_POLICY v1.1 mục 5). Evaluator lấy `verification_level` từ gold và báo các câu này thành một bảng riêng, dưới nhãn "scope chưa xác minh". Toàn bộ pilot hiện thuộc nhóm này.

| Metric | Công thức |
|---|---|
| FAR | số candidate sai được verifier ACCEPT / số candidate sai |
| FRR | số candidate đúng bị verifier REJECT / số candidate đúng |
| Accepted Precision | số candidate đúng được ACCEPT / số ACCEPT |
| Coverage | số ACCEPT / N |
| ABSTAIN rate | số ABSTAIN / N; báo thêm riêng trên nhóm đúng và nhóm sai |

- ABSTAIN của verifier vẫn nằm trong mẫu số của FAR và FRR, không gộp vào REJECT.
- Mẫu số bằng 0 → metric là `undefined`, luôn kèm tử số và mẫu số.
- Mọi so sánh FAR đi kèm FRR, ABSTAIN rate và Coverage.
- RQ2: chỉ nói "cùng coverage" khi coverage khớp; nếu verdict rời rạc thì báo điểm gần nhất và độ lệch.
- Tập U báo riêng: macro-F1 và confusion matrix 3 lớp.
### 6.1. D-07 (chấm điểm): candidate không có đáp án số *(v0.7)*

Chốt trên #22 (30/12/2026), điểm 1–7 và a–g. Gọi là "D-07 (chấm điểm)" để không lẫn với D-07 admission của B2 (GENERATION_POLICY).

1. **Giữ trong N.** Candidate `EMPTY`, `PARSE_ERROR`, `SCHEMA_INVALID`, `TRUNCATED` và abstention có cấu trúc (`answer = null`, parse `OK`) vẫn nằm trong N, nhãn `REJECT` `NO_ANSWER` (mục 3, bước 1). Không loại khỏi N: hệ thống thật vẫn trả ra những output này, và loại đi thì N đổi theo generator.
2. **Bảng phụ bắt buộc, đăng ký trước: "chỉ đáp án số".** Mọi bảng (main, scope chưa xác minh, U) được tính lại trên các candidate có đáp án số (parse `OK`, `answer` hữu hạn). Điều kiện chọn ca là `io.has_numeric_answer`, cũng là hàm auto-label dùng cho `NO_ANSWER`, nên nhãn và bảng phụ không lệch định nghĩa. Bảng chính vẫn là bảng trên toàn N.
   - Lý do (a, b): các ca `NO_ANSWER` không bao giờ được ACCEPT, trừ ở B0, nên chúng kéo FAR của B1, B2 và P1 xuống cùng một kiểu, làm mờ chênh lệch giữa các verifier. Với B0, FAR luôn là 100%; cái bị pha loãng là Accepted Precision. Coverage cũng bị pha loãng (N tăng mà số ACCEPT không đổi), nên bảng phụ tính đủ bộ metric và bootstrap như bảng chính.
3. **Số đếm cạnh N, theo từng model và từng bảng:** số candidate có đáp án số, số không có (abstention có cấu trúc, `null` khác, đáp án không hữu hạn, không parse được), và số ca theo từng `parse_status` (`candidate_counts`). Báo thêm số ca `NO_ANSWER` mà mỗi verifier ACCEPT / REJECT / ABSTAIN (`no_answer_verdicts`). Với B1 đây là số đo thật, vì judge không buộc phải theo quy tắc `NO_ANSWER` của prompt (f).
4. **Lượt gọi không ra candidate** (lỗi HTTP/backend cuối, transport hết lượt thử): không vào metric của verifier vì không có gì để kiểm. `metrics.py` (E1) chỉ thấy candidate nên không đếm phần này; **E4 đếm** (`src/eval/e4.py`, #94). Nguồn số liệu là `stats` trong `MANIFEST.json` (câu (d), Long xác nhận trên #22): `load_run` đọc `backend_failed_inputs` và `transport_exhausted_inputs`, và dừng nếu tổng của chúng khác số câu được giao trừ số candidate. Ở E4, câu đó có outcome `no_candidate`: không có đáp án được chấp nhận, vẫn nằm trong mẫu số N; khối `generator` ghi nó là `NO_CANDIDATE` trong `parse_status`, theo model và theo bảng. Khi báo E1, số này lấy từ output E4 của cùng các run và ghi cạnh N. Slot chưa chạy (`unattempted > 0`) không tới evaluator: theo D-06, run chưa xong không vào registry, và E4 dừng với run đó. Không chạy lại có chọn lọc; muốn thay thế thì phải qua supersession được duyệt (D-06 mục 4–5).
5. **Mọi verifier phải có output cho mọi candidate,** kể cả candidate lỗi cấu trúc: B0, B1, B2, P1 và các biến thể E3. Thiếu output là lỗi run và evaluator dừng (`metrics.py`, `bootstrap.py`), không phải lý do loại candidate. Vì vậy, trên DEV, runner chạy trên **cả QA và tập U** trong cùng một lần, để E3-A/B/C (tất định, rẻ) có output cho mọi candidate U như B0, B2, P1 (review #99, cách (a)). TEST không chạy E3 (runner chỉ chạy B0, B2, P1), nên không có output E3 nào và quy tắc này không đòi E3 trên TEST.
6. **Parser đóng băng trước TEST** (e): xem câu `NO_ANSWER` ở mục 3.
7. **Tập U:** cùng quy tắc. Báo riêng số lần generator tự abstain trên U (bảng U của `candidate_counts`). Đây là hành vi đúng của generator khi thiếu bằng chứng, nhưng nhãn vẫn là `REJECT` `NO_ANSWER`, vì nhãn chỉ trả lời câu hỏi "đáp án có đúng không" (mục 1).

**Chiều của RQ2 (c).** Hai bảng "cùng chiều" nghĩa là chênh lệch FAR ghép cặp (P1 − B1, P1 − B2) cùng dấu trên bảng N và bảng chỉ đáp án số. Bảng có khoảng tin cậy chứa 0 thì ghi "chưa kết luận được" cho bảng đó. Chênh lệch đúng bằng 0 thì ghi "không khác biệt". Chỉ kết luận RQ2 khi hai bảng cùng chiều; nếu khác chiều thì báo cả hai và nói rõ. Kết luận RQ2 luôn ghi kèm khoảng cách coverage của từng bảng. Cách tính ở dòng bootstrap bên dưới.

### 6.2. Khoảng tin cậy

- Khoảng tin cậy: bootstrap ghép cặp theo cụm (`src/eval/bootstrap.py`, #34). Mỗi lần lặp rút **cụm** có hoàn lại, số cụm bằng số cụm gốc. Mọi candidate của cụm được rút đi cùng nhau, kèm verdict của **mọi** verifier, nên các verifier luôn được so trên cùng một mẫu (ghép cặp). Khoảng tin cậy percentile 95%, B = 2000, seed cố định `20261216`.
  - Cụm chính là `question_id`: hai candidate của cùng một câu không bị coi là độc lập.
  - Cụm phụ là **doanh nghiệp** (phân tích độ nhạy). Theo split v1.1, DEV có 12 doanh nghiệp và TEST có 16, nên cụm ít và đây chỉ là phân tích phụ. Báo cáo luôn ghi nhãn "phân tích phụ" cho bảng theo doanh nghiệp, bất kể số cụm, và ghi thêm "ít cụm" khi có dưới 10 cụm.
  - Mỗi verifier có FAR, FRR, Accepted Precision, Coverage, ABSTAIN rate, gồm giá trị điểm, tử/mẫu và khoảng tin cậy. Mỗi cặp so sánh (mặc định P1 − B1, P1 − B2) có chênh lệch ghép cặp của từng metric. Lần lặp có mẫu số bằng 0 thì không cho giá trị của metric đó; báo cáo ghi số lần lặp hợp lệ (`n_valid`) và liệt kê mọi khoảng tin cậy dựng trên ít hơn B lần lặp. Results phải ghi lại các trường hợp này.
  - Tập N dùng đúng bộ lọc của evaluator (`metrics.classify_output`), tính riêng bảng main và bảng scope chưa xác minh. Verifier thiếu output cho một candidate của N là lỗi chạy, không được bỏ candidate (D-07).
  - Chạy cho N và cho bảng phụ "chỉ đáp án số" (`io.has_numeric_answer`, đúng quy tắc `NO_ANSWER` của bước 1), gộp và theo từng model.
  - Chiều của RQ2 theo D-07 (c) trên #22: mỗi bảng xét dấu của chênh lệch FAR ghép cặp. Chênh lệch đúng bằng 0 là "không khác biệt". Khoảng tin cậy chứa 0, **kể cả khi một đầu mút bằng đúng 0** (ví dụ [−0,3; 0,0]), là "chưa kết luận được". Chỉ kết luận khi cả hai bảng (N và chỉ đáp án số) cùng chiều và đều không chứa 0. Hai bảng khác dấu thì báo cả hai, không kết luận. Luôn ghi kèm chênh lệch coverage của từng bảng.

## 7. Cần chốt với nhóm

- [x] Linh: đáp án đúng nhưng không dẫn ô hoặc không có chương trình → không loại khỏi main test, audit theo mục 4.1 (review #51, 09/12).
- [x] Linh: đồng ý thêm `WRONG_ANSWER` vào từ vựng nhãn, chỉ evaluator dùng (review #51, 09/12).
- [x] Linh: quy ước "giảm" dương cho `growth` đã vào FORMULA_POLICY v1.1 mục 2.1 (#53).
- [x] Không có đáp án số → `REJECT` với mã `NO_ANSWER`, khớp B2 (#54) (review #51, 12/12).
- [x] Linh: đưa `NO_ANSWER` vào FORMULA_POLICY v1.2 mục 6 như đã hẹn ở #54 (#56).
- [x] Linh, Trang: hằng số `1` trong `growth` và phương án (b) cho thiếu bằng chứng (#56, FORMULA_POLICY v1.3 #64).
- [x] Linh, Trang, Long: D-07 (chấm điểm), cách tính candidate có `parse_status ≠ OK` và lượt gọi lỗi không ra candidate (#22, 30/12; mục 6.1). Câu (d): Long xác nhận trên #22 (31/12) nguồn số liệu là `stats` trong `MANIFEST.json`; E4 đếm (`src/eval/e4.py`, #94; mục 6.1 điểm 4, v0.7.1).
- [ ] Nhân: xác nhận danh sách cặp chỉ tiêu tương đương (D4, #9).

## 8. Thay đổi v0.5 (17/12/2026)

Đồng bộ với FORMULA_POLICY v1.3 (#64) và cách tính `h` của B2 (#61). Chưa có kết quả TEST nào, nên không vi phạm quy tắc khóa.

| Mục | Thay đổi |
|---|---|
| 3, bước 1 | `NO_ANSWER` gồm cả đáp án không hữu hạn hoặc quá lớn để biểu diễn. |
| 3, bước 5 | Hằng số `1` trong dạng `growth` "tỷ số − 1" được coi là bám ô, đúng một dạng như FORMULA_POLICY v1.3 mục 4.1. |
| 3, dung sai | `h` đọc từ token `"answer"` trong `raw_output`, cùng cách với B2 (#61). |
| 3, dấu | Câu `increase`/`none`, `lookup`, `share_margin` so có dấu. |
| 3, `NO_ANSWER` | Không có cả chương trình lẫn đáp án → `REJECT`, giống P1; B2 ra ABSTAIN. |
| 3, tập U | Ghi rõ quy tắc tập U trùng phương án (b) ở FORMULA_POLICY v1.3 mục 7. |
| 3, bước 5–6 | So `program` theo đại lượng (FORMULA_POLICY v1.3 mục 4.2): nhân/chia `100`, `1e3`, `1e6`, `1e9` trong `program` là đổi đơn vị. Thiếu `× 100` mà đáp án 25% không còn bị ghi `WRONG_UNIT_SCALE`. `program` ra tiền cho đáp án phần trăm là `CALC_MISMATCH`. Thêm 3 ca vào mục 3.1. |

## 9. Thay đổi v0.6 (22/12/2026)

Đồng bộ với FORMULA_POLICY v1.4 (#75, method-v1.0). Chưa có kết quả TEST nào, nên không vi phạm quy tắc khóa.

| Mục | Thay đổi |
|---|---|
| 3, dấu | P8, một lỗi một mã: `program` đảo thứ tự mà đáp án chép đúng giá trị (âm) của nó chỉ ghi `WRONG_FORMULA_ORDER`, bỏ `CALC_MISMATCH` thêm vào ở v0.5. Đáp án khác cả giá trị `program` lẫn giá trị đổi dấu vẫn ghi thêm `CALC_MISMATCH`. |
| 3.1 | Sửa ca `base − compare` với đáp án âm cho khớp P8. |

P6 (dữ liệu không đổi) và P7 (sai năm chỉ là lỗi Period) không đổi nhãn gold: bước 3 so đáp án với `gold_answer` = 0, và quy tắc "ô sai kéo theo công thức khác" ở mục 3 vốn chỉ ghi lỗi ô.

## 10. Thay đổi v0.7 (01/01/2027)

Ghi D-07 (chấm điểm) đã chốt trên #22. Chưa có kết quả TEST nào, nên không vi phạm quy tắc khóa. Không nhãn nào đổi.

| Mục | Thay đổi |
|---|---|
| 3, `NO_ANSWER` | Chỉ sửa parser trên DEV; trên TEST giữ nhãn `NO_ANSWER`, đếm theo model và ghi vào Limitations (D-07 điểm 6). |
| 6.1 | Mới: D-07 điểm 1–7 và quy tắc "cùng chiều" của RQ2 (c). Bảng phụ "chỉ đáp án số", số đếm cạnh N, verdict trên các ca `NO_ANSWER`, và kiểm thiếu output cho mọi verifier đã có trong `metrics.py`. |
| 6.1, điểm 5 | Trên DEV, runner chạy cả QA và U để E3 có output cho mọi candidate U; TEST không chạy E3 (review #99). |
| 6.2 | Bootstrap ghép cặp theo cụm (#34, PR #97). Theo review #97: số doanh nghiệp theo split v1.1 (DEV 12, TEST 16), bảng theo doanh nghiệp luôn ghi "phân tích phụ", khoảng tin cậy chạm đúng 0 là "chưa kết luận được", liệt kê khoảng tin cậy dựng trên ít hơn B lần lặp. |
| 7 | Đánh dấu D-07 (chấm điểm); còn câu (d). |

## 11. Thay đổi v0.7.1 (02/01/2027)

Chưa có nhãn DEV hay TEST nào, nên không vi phạm quy tắc khóa. Không quy tắc gán nhãn nào đổi.

| Mục | Thay đổi |
|---|---|
| 4 | Chia người audit (#22): Trang audit nhãn QA DEV và TEST, Nhân audit nhãn tập U DEV và TEST. Quy tắc phân tầng giữ nguyên, kể cả "mỗi tầng ít nhất 1 mẫu". |
| 4, không xem verdict | Ghi thành quy tắc: người audit không mở output hay số liệu (`summary.json`, verdict, metric) của B0, B1, B2, P1, E3 trên tập đang audit cho tới khi audit xong; trên #30 chỉ đăng `manifest_hash` và chỗ để file (#22). |
| 4, phiếu audit | `audit_sample` ghi thêm các cột `recheck_*`: đáp án và program của candidate quy về đơn vị của gold, tỷ lệ so với gold (nêu rõ khi lệch đúng một lũy thừa của 10 hoặc đổi dấu), và so ô dẫn với ô gold. Chỉ là phép tính cộng trừ nhân chia, không gọi auto-label, chỉ để đọc nhanh hơn: người audit vẫn tự quyết nhãn. |
| 6.1, điểm 4 | Bỏ ghi chú "Evaluator chưa đếm phần này": E4 (#94) đếm lượt gọi không ra candidate từ `stats` trong `MANIFEST.json`; `metrics.py` (E1) không đếm, số cạnh N của E1 lấy từ output E4. "Slot chưa chạy" chuyển thành quy tắc D-06: run chưa xong không tới evaluator. |
| 7 | Đánh dấu xong câu (d). |
