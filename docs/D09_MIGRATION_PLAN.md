# D-09: kế hoạch chuyển B1 sang `verifier_output/1.1`

> Trạng thái (28/12): **kế hoạch, chưa có code**. Linh đã đồng ý hướng này trong review #78. Làm ở một PR riêng sau khi #78 merge.

## 1. Mục tiêu

Mỗi candidate được giao cho B1 có **đúng một** bản ghi verifier output. Reply không hợp lệ, hết lượt gửi hoặc bị từ chối vì vượt context thì ghi `ABSTAIN` + `VERIFIER_OUTPUT_INVALID`. Các ca này tính vào coverage và được báo số lượng riêng.

Hiện nay chúng chỉ nằm trong accounting. Evaluator báo chúng ở `missing_outputs` và tính metric trên phần còn lại, nên mẫu số của B1 nhỏ hơn các verifier khác. Candidate sai bị thiếu làm FAR của B1 cao hơn thực tế.

## 2. Không sửa schema 1.0 tại chỗ

`run_generation._contracts()` ghi hash của `schemas/verifier_output_schema.json` vào manifest generation, và các bước kiểm preflight đã khóa so lại hash đó. Hai run D3 đang ghim `sha256:954a5207…`. Sửa file này sẽ làm các preflight đã khóa không còn khớp, và làm hỏng một lượt G2 đang chạy dở.

Vì vậy:
- giữ nguyên nội dung `verifier_output_schema.json`;
- thêm file mới `schemas/verifier_output_schema_v1.1.json`;
- `contracts.read_verifier_output` chọn schema theo `schema_version`; phiên bản lạ vẫn bị từ chối.

## 3. Nội dung 1.1

| Mục | 1.0 | 1.1 |
|---|---|---|
| `verifier_id` | mọi verifier | chỉ `B1` |
| `reason_codes` | 19 mã | thêm `VERIFIER_OUTPUT_INVALID` |
| `llm.parse_status` | 5 giá trị | thêm `NO_REPLY` (chờ xác nhận, mục 6) |

Ràng buộc trong schema: có `VERIFIER_OUTPUT_INVALID` khi và chỉ khi `parse_status` khác `OK`; khi đó verdict là `ABSTAIN` và đây là mã duy nhất.

| Outcome trong accounting | `parse_status` | `raw_output` |
|---|---|---|
| `VERDICT` | `OK` | reply gốc |
| `INVALID_OUTPUT` | giá trị parser đã ghi | reply gốc |
| `TRANSPORT_EXHAUSTED`, `CONTEXT_REJECTED` | `NO_REPLY` | rỗng, mọi trường runtime là `null` |

B0, B2, P1 và E3 tiếp tục ghi 1.0. Judge không được tự trả `VERIFIER_OUTPUT_INVALID`: parser vẫn xếp reply như vậy vào `SCHEMA_INVALID`. Prompt và cấu hình judge không đổi.

## 4. Thay đổi theo file

| File | Thay đổi |
|---|---|
| `schemas/verifier_output_schema_v1.1.json` | File mới, theo mục 3 |
| `src/generation/contracts.py` | `read_verifier_output` chọn schema theo phiên bản |
| `src/verifiers/llm_judge.py` | `to_verifier_output` ghi 1.1 cho mọi outcome |
| `src/verifiers/judge_run.py` | `export` ghi đủ mọi candidate; `b1_accounting/2` bỏ `proposed_operational_verdict`; `b1_export/2` |
| `src/eval/io.py` | Nhận thêm 1.1; `VerifierOutput` có cờ `operational` |
| `src/eval/metrics.py` | Báo số ca vận hành theo bảng, verifier và model |
| `docs/FORMULA_POLICY.md`, `docs/GOLD_POLICY.md` | Ghi đây là mã vận hành, chỉ của B1, không phải lỗi tài chính (Linh) |

## 5. Không thiếu, không đếm hai lần

**Export dừng** trừ khi ba tập `candidate_id` bằng nhau và không trùng lặp: assignment của judge run, accounting, verifier output. File hoàn tất ghi cả ba số đếm.

**Evaluator** chỉ lấy verdict từ file verifier output. Accounting chỉ dùng để đối chiếu, không bao giờ thành nguồn verdict thứ hai. `load_verifier_outputs` đã từ chối cặp (`verifier_id`, `candidate_id`) trùng, nên đưa nhầm cả bản 1.0 lẫn 1.1 của cùng một run sẽ báo lỗi. Với B1, `missing_outputs` phải rỗng.

**Output cũ.** File 1.0 của B0, B2, P1 và E3 đọc như cũ và phải cho metric giống hệt. Judge run đã freeze (`b1_judge_run/1`) giữ đủ reply và sổ attempt, nên export lại sang 1.1 được **mà không chạy lại inference**. Bản mới dùng tên file mới; bản cũ không bị ghi đè.

**Test cần có:**
1. Run gồm đủ bốn outcome: số bản ghi bằng số được giao, `missing_outputs` rỗng.
2. FAR và coverage tính tay, trước và sau, trên cùng dữ liệu.
3. Thiếu một dòng, trùng một dòng, hoặc trộn 1.0 với 1.1 của cùng run đều báo lỗi.
4. Hash của schema 1.0 không đổi; metric của fixture 1.0 không đổi.
5. Bản 1.1 vi phạm ràng buộc ở mục 3 bị từ chối.

## 6. Cần Linh xác nhận

1. **`NO_REPLY`.** Review ghi "chỉ thêm mã". Tuy vậy, schema bắt B1 có khối `llm` với `parse_status`, và không giá trị nào hiện có đúng cho ca không nhận được reply. `EMPTY` nghĩa là đã nhận reply rỗng. Đề xuất thêm `NO_REPLY` để giữ được model, prompt và cấu hình trong bản ghi.
2. **Tập U.** `metrics.u_metrics` so thẳng verdict với nhãn, nên trên ca có nhãn `ABSTAIN`, một lỗi vận hành sẽ được tính là **đoán đúng** và nâng macro-F1 của B1. Đề xuất: giữ quy tắc chung `ABSTAIN` trong bảng chính, báo số ca vận hành trên U, và thêm một dòng macro-F1 tính các ca đó là sai.

## 7. Thứ tự

Không cần chờ D-09 để chạy inference DEV, vì export làm lại được từ run đã freeze. Cần D-09 trước khi báo cáo số B1 chính thức và trước khi đưa B1 vào runner #30.
