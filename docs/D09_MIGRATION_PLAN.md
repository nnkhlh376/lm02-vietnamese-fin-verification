# D-09: B1 ghi `verifier_output/1.1`

> Trạng thái (30/12): **đã có code; Linh đã quyết định mọi điểm ở mục 6** ([review #86](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/86#pullrequestreview-6555310410)).

## 1. Mục tiêu

Mỗi candidate được giao cho B1 có **đúng một** bản ghi verifier output. Reply không hợp lệ, hết lượt gửi hoặc bị từ chối vì vượt context thì ghi `ABSTAIN` + `VERIFIER_OUTPUT_INVALID`. Các ca này nằm trong mẫu số của mọi metric và được báo số lượng riêng.

Trước D-09 chúng chỉ nằm trong accounting. Evaluator báo chúng ở `missing_outputs` và tính metric trên phần còn lại, nên mẫu số của B1 nhỏ hơn các verifier khác. Candidate sai bị thiếu làm FAR của B1 cao hơn thực tế.

| Nội dung | Căn cứ |
|---|---|
| `ABSTAIN` + `VERIFIER_OUTPUT_INVALID` cho reply không hợp lệ và lỗi vận hành; schema 1.1; tính vào coverage; báo số lượng riêng | Linh duyệt trong review #78 (26/12) |
| `NO_REPLY`; dòng độ nhạy; cách tính trên tập U | Linh duyệt trong review #86 (30/12), mục 6 |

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
| `llm.parse_status` | 5 giá trị | thêm `NO_REPLY` (mục 6) |
| `llm` | có thể `null` | bắt buộc |

Ràng buộc trong schema: có `VERIFIER_OUTPUT_INVALID` khi và chỉ khi `parse_status` khác `OK`; khi đó verdict là `ABSTAIN` và đây là mã duy nhất.

| Outcome trong accounting | `parse_status` | `raw_output` |
|---|---|---|
| `VERDICT` | `OK` | reply gốc |
| `INVALID_OUTPUT` | giá trị parser đã ghi | reply gốc |
| `TRANSPORT_EXHAUSTED`, `CONTEXT_REJECTED` | `NO_REPLY` | rỗng, mọi trường runtime là `null` |

`trace` giữ lý do: mã lỗi của parser, `TRANSPORT_EXHAUSTED` hoặc `CONTEXT_REJECTED`. `verifier_version` vẫn là `B1_v0.1` vì prompt, parser và cách ra verdict không đổi.

B0, B2, P1 và E3 tiếp tục ghi 1.0. Judge không được tự trả `VERIFIER_OUTPUT_INVALID`: parser vẫn xếp reply như vậy vào `SCHEMA_INVALID`. Prompt và cấu hình judge không đổi.

## 4. Thay đổi theo file

| File | Thay đổi |
|---|---|
| `schemas/verifier_output_schema_v1.1.json` | File mới, theo mục 3 |
| `src/generation/contracts.py` | `read_verifier_output` chọn schema theo phiên bản |
| `src/verifiers/llm_judge.py` | `to_verifier_output` ghi 1.1 cho mọi outcome |
| `src/verifiers/judge_run.py` | `export` ghi đủ mọi candidate; `b1_accounting/2` bỏ `proposed_operational_verdict` và `verifier_output_exported`; `b1_export/2` thêm `operational_failures` |
| `src/eval/io.py` | Nhận thêm 1.1, kiểm theo schema và theo file hoàn tất; `VerifierOutput.reply_status` |
| `src/eval/metrics.py` | Hai khối mới: `operational_failures` và `sensitivity_operational_as_incorrect` |
| `docs/FORMULA_POLICY.md`, `docs/GOLD_POLICY.md` | Không sửa trong #86; Linh và Trang cập nhật sau khi merge (mục 6) |

## 5. Không thiếu, không đếm hai lần

**Export dừng** trừ khi ba tập `candidate_id` bằng nhau và không trùng lặp: assignment của judge run, accounting, verifier output. File hoàn tất ghi cả ba số đếm.

**Evaluator** chỉ lấy verdict từ file verifier output và dừng với lỗi khi:
- file B1 1.1 thiếu `<tên>.export.json` đi kèm, sai SHA-256, hoặc sai số bản ghi hay số lỗi vận hành (vì vậy phải giữ các file của một lần export cạnh nhau);
- bản ghi 1.1 vi phạm schema;
- một cặp (`verifier_id`, `candidate_id`) xuất hiện hai lần, hoặc B1 có cả bản 1.0 lẫn 1.1;
- file accounting bị đưa vào như verifier output;
- B1 thiếu output cho bất kỳ candidate nào có nhãn. Verifier khác vẫn chỉ được báo ở `missing_outputs` như trước.

**Metric.** Định nghĩa FAR, FRR, Accepted Precision, coverage, ABSTAIN rate và macro-F1 không đổi. Báo cáo không có output 1.1 giữ nguyên nội dung cũ. Khi có output 1.1, báo cáo thêm:

| Khối | Nội dung |
|---|---|
| `operational_failures` | Số ca và tỉ lệ theo bảng, verifier, model; tách reply không hợp lệ và không có reply; chia theo nhãn. `totals` đối chiếu số ca nằm trong bảng với số ca thuộc output bị loại (mock, `REVIEW_REQUIRED`...). |
| `sensitivity_operational_as_incorrect` | `status: SECONDARY`. **Kết quả phụ, không thay số chính.** Định nghĩa ở mục 6. |

**Output cũ.** File 1.0 của B0, B2, P1 và E3 đọc như cũ và phải cho metric giống hệt. Judge run đã freeze (`b1_judge_run/1`) giữ đủ reply và sổ attempt, nên export lại sang 1.1 được **mà không chạy lại inference**. Bản mới dùng tên file mới; bản cũ không bị ghi đè.

Test: `tests/test_llm_judge.py` (schema, export, evaluator từ chối file thiếu hoặc trùng) và `tests/test_operational_failures.py` (metric tính tay).

## 6. Quyết định đã duyệt

Nguồn: [review #86 của Linh, 30/12/2026](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/86#pullrequestreview-6555310410).

1. **`NO_REPLY`: đồng ý.** `EMPTY` là đã nhận reply rỗng. `NO_REPLY` là không nhận được reply, và giữ được model, prompt và cấu hình trong bản ghi.
2. **Tập U, bảng chính: giữ quy tắc chung.** Lỗi vận hành là `ABSTAIN`, nên trên nhãn `ABSTAIN` vẫn tính là đúng và có thể nâng macro-F1 của B1. Vì vậy bảng U luôn kèm số lỗi vận hành của B1 ngay cạnh macro-F1. Báo cáo markdown của evaluator hiện in số này ở khối "Lỗi vận hành của verifier", nên khi dựng bảng U cho paper phải ghép vào cạnh macro-F1.
3. **Dòng độ nhạy: có, là kết quả phụ** (`SECONDARY`). Phạm vi là mọi lỗi vận hành, cả reply không hợp lệ lẫn không có reply, đều tính là sai:
   - Bảng chính và scope chưa xác minh: trên candidate sai tính là nhận nhầm, trên candidate đúng tính là loại nhầm. Đây là cận xấu nhất của FAR và FRR; coverage và Accepted Precision không tính lại.
   - Tập U: trên nhãn `ABSTAIN` tính là bỏ sót thay vì đoán đúng; trên nhãn khác thì bảng chính vốn đã tính là sai. Vì vậy macro-F1 này không bao giờ cao hơn bảng chính.
   - Paper chỉ ghi khi B1 có ít nhất một lỗi vận hành trên TEST: một câu hoặc chú thích dưới bảng E1 nêu FAR và FRR của B1 khi tính các ca này là sai, kèm số ca. Không thay số chính.
4. **Tài liệu chính sách**, làm ngoài #86:
   - Linh mở PR nhỏ sau khi #86 merge, thêm mục mới vào FORMULA_POLICY, không đổi P1_v1.0: "`VERIFIER_OUTPUT_INVALID` | B1 | ABSTAIN: mã vận hành, chỉ của B1, không phải lỗi tài chính và không dùng khi so sánh theo reason code".
   - Trang ghi vào GOLD_POLICY §6 rằng các ca này nằm trong mẫu số và được báo riêng.

Khi chạy metrics, file nhãn phải khớp đúng tập candidate mà B1 được giao, vì evaluator báo lỗi khi B1 thiếu output cho một candidate có nhãn (mục 5).

## 7. Thứ tự

#78 đã merge (`18e8a76`); nhánh này đã rebase lên `main` và chỉ còn phần D-09. Export và metric làm lại được từ run đã freeze, nên run B1 có trước khi #86 merge không cần chạy lại inference.
