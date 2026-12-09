# GOLD_POLICY: nhãn chuẩn, auto-label, audit và metrics (issue #3)

Trạng thái: **v0.1, nháp** · Owner: Trang · Dựa trên [FORMULA_POLICY.md](FORMULA_POLICY.md) v1.0, kế hoạch v7 mục 5, PROJECT_CONTEXT mục 6.

Chỉ code evaluator và người audit đọc nhãn. Generator và verifier không đọc `data/gold/`, `data/labels/`. Không đổi policy sau khi đã nhìn kết quả TEST.

## 1. Nhãn

Nhãn trả lời câu hỏi: *candidate này có đúng và có căn cứ không?*

| `gold_verdict` | Nghĩa |
|---|---|
| `ACCEPT` | Đúng đáp án, đơn vị, ô bằng chứng và công thức. |
| `REJECT` | Có ít nhất một lỗi chứng minh được. |
| `ABSTAIN` | Chỉ dùng cho tập U: context nhìn thấy không đủ để chứng minh hay bác bỏ, và không có lỗi nào khác. |
| `null` | Chưa quyết được (`review_status = REVIEW_REQUIRED`). |

Số trùng nhưng sai ô, sai kỳ hoặc sai công thức vẫn là `REJECT`.

## 2. Gold cần từ Nhân (đề xuất, chờ Nhân xác nhận)

| Trường | Quy ước |
|---|---|
| `question_id`, `table_id`, `company`, `split` | Như v7 mục 3.3. |
| `operation` | `lookup`, `difference`, `growth`, `share_margin`. |
| `gold_answer` | Số ở đơn vị chuẩn (VND đồng hoặc số phần trăm), `difference` giữ dấu. |
| `answer_unit` | `VND`, `percent`, `VND_per_share`. |
| `direction` | `increase`, `decrease`, `none`: câu hỏi hỏi theo hướng nào. |
| `gold_evidence_ids` | Danh sách `{item_code, year, role}`. |
| `gold_formula` | Cây phép tính cùng dạng `program` trong `candidate_schema.json`. |

## 3. Auto-label

Đầu vào: gold, candidate, bảng nhìn thấy. Auto-label tính toán bằng code riêng trong `src/eval/`, không import `src/verifiers/`. Chạy đủ các bước, gom mọi lỗi và mọi cờ review.

| Bước | Kiểm | Lỗi (`error_types`) | Cờ review |
|---|---|---|---|
| 1. Đáp án | Parse được số và đơn vị | | `parsed_answer = null`; `claimed_unit = UNKNOWN` |
| 2. Đơn vị | Loại đơn vị khớp `answer_unit` | `WRONG_UNIT_TYPE` | |
| 3. Giá trị | `parsed_answer × claimed_scale` khớp `gold_answer` theo dung sai FORMULA_POLICY mục 5 | Lệch đúng hệ số 100 hoặc 10^3, 10^6, 10^9: `WRONG_UNIT_SCALE`. Lệch khác mà bước 4–6 không giải thích được: `WRONG_ANSWER` | |
| 4. Bằng chứng | Tập ô dẫn khớp `gold_evidence_ids` | Ô không có trong bảng: `EVIDENCE_NOT_FOUND`; đúng chỉ tiêu, sai năm: `WRONG_PERIOD`; sai chỉ tiêu: `WRONG_OPERAND_ITEM` | Không dẫn ô nào; dẫn thiếu hoặc thừa ô mà không sai ô nào; ô thuộc cặp chỉ tiêu có thể tương đương (vd `bs_tong_tai_san` và `bs_tong_cong_tai_san`) |
| 5. Công thức | Thay giá trị giả ngẫu nhiên vào các ô, so kết quả `program` với `gold_formula` | Mẫu số sai: `WRONG_FORMULA_DENOMINATOR`; đảo thứ tự: `WRONG_FORMULA_ORDER`; còn lại: `WRONG_FORMULA_OPERATION` | `program = null`; chương trình chép số thành hằng thay vì tham chiếu ô |
| 6. Phép tính | Chạy `program` trên giá trị thật, so với đáp án ghi ra | Lệch: `CALC_MISMATCH`; không chạy được: `CALC_ERROR` | |

Nếu chỉ sai ô (bước 4) khiến công thức khác đi thì ghi lỗi ô, không ghi thêm lỗi công thức.

Câu hỏi `direction = decrease`: chấp nhận độ lớn dương nếu giá trị thật sự giảm (FORMULA_POLICY mục 2.1).

**Kết luận:**

1. Có lỗi → `REJECT`, `review_status = AUTO`.
2. Không lỗi nhưng có cờ → `gold_verdict = null`, `REVIEW_REQUIRED`.
3. Không lỗi, không cờ → `ACCEPT`, `AUTO`.

`error_types` dùng tên reason code của FORMULA_POLICY mục 6, thêm `WRONG_ANSWER` (chỉ evaluator dùng).

## 4. Audit

Người audit: Trang, Nhân hỗ trợ.

- **100%:** mọi ca `REVIEW_REQUIRED`; mọi ca đáp án số khớp gold nhưng bị `REJECT`.
- **Ngẫu nhiên ≥20%** các nhãn `AUTO` còn lại, phân tầng theo công ty × phép toán × verdict, mỗi tầng ít nhất 1 mẫu. Ghi seed để tái lập.
- Nếu người audit sửa nhãn trong một tầng, kiểm thêm toàn bộ tầng đó và sửa auto-label nếu là lỗi quy tắc.
- Người audit đối chiếu câu hỏi, bảng, gold và `raw_output`, không nhìn kết quả của B1, B2, P1.

| `review_status` | Nghĩa | Bắt buộc |
|---|---|---|
| `AUTO` | Nhãn máy, chưa ai xem | |
| `AUDITED` | Người đã xem và chốt | `reviewer` |
| `ADJUDICATED` | Hai người bất đồng hoặc ca khó đã phân xử | `reviewer`, `adjudication_note` |
| `REVIEW_REQUIRED` | Chờ người quyết | `gold_verdict = null` |

Ca còn `REVIEW_REQUIRED` sau audit bị loại khỏi main test và được báo số lượng.

## 5. File `labels.jsonl`

Schema: [`schemas/label_schema.json`](../schemas/label_schema.json). Mỗi dòng một candidate, lưu ở `data/labels/`.

## 6. Metrics

**Đơn vị đo: candidate.** Báo cho từng model và gộp. E4 báo thêm theo question.

**Tập được tính (N):** candidate tự nhiên (không phải mock) có nhãn `ACCEPT` hoặc `REJECT`. Gọi *đúng* là nhãn `ACCEPT`, *sai* là nhãn `REJECT`.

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
- Khoảng tin cậy: bootstrap ghép cặp theo `question_id` (làm ở T04).

## 7. Cần chốt với nhóm

- [ ] Linh: đáp án đúng nhưng không dẫn ô hoặc không có chương trình đang là `REVIEW_REQUIRED`. Nếu model nhỏ bỏ trống nhiều, người audit gán theo quy tắc nào? Đề xuất: `ACCEPT` chỉ khi `raw_output` cho thấy đúng toán hạng và công thức, còn lại loại khỏi main test.
- [ ] Linh: đồng ý thêm `WRONG_ANSWER` vào từ vựng nhãn.
- [ ] Nhân: xác nhận trường gold ở mục 2 và danh sách cặp chỉ tiêu tương đương (D4).
