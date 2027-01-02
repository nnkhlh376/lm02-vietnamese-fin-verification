# Issue #23: B1 LLM-as-a-Judge (GPT-OSS 20B)

> Trạng thái (02/01/2027): lượt D3 thật đầu tiên đã chạy xong trên Colab T4 (40/40 candidate, run `b1-gptoss20b-d3-01`, kết quả ở §8). G2 DEV: hai run candidate QA và hai run candidate U đã được Linh xác nhận trên #85, `reconcile` cả bốn run đã đạt, và bốn manifest hash đã được điền vào notebook. B1 QA đã chạy xong và đã export. B1 U chưa chạy. Linh đã kiểm prompt, parser và phần cách ly gold trong review #78; D-09 đã merge ở #86.

## 1. Ngữ nghĩa của B1

B1 là một LLM judge độc lập. Model (`gpt-oss:20b` qua Ollama) đọc câu hỏi, bảng ngữ cảnh được phép thấy và các trường đã parse của candidate, rồi tự trả verdict `ACCEPT`, `REJECT` hoặc `ABSTAIN` kèm reason code.

Verdict chỉ đến từ model. B1 **không** có:
- quy tắc ghi đè kiểu P1;
- logic calculation, evidence hay formula của P1/B2.

B1 không đọc:
- gold, nhãn hay bằng chứng ẩn;
- verdict của verifier khác;
- danh tính generator (`model_id`, `prompt_version`, `raw_output`, `cache_key`, `run_id`).

Các ràng buộc trên theo Research V1.3 §4.4 và §5.9.

Mọi candidate qua admission đều được judge, kể cả abstention có cấu trúc và parse failure của generator. Với các candidate này, judge thấy `answer` hoặc `program` là `null`.

## 2. Cấu hình (duyệt tạm)

| Tham số | Giá trị |
|---|---|
| Model | `gpt-oss:20b`, digest ghi trong `RUN.json`, ghim bằng `--expected-model-digest` |
| Decoding | `temperature=0`, `seed=20261209`, `think="low"` |
| Ngữ cảnh | `num_ctx=32768`, `max_tokens=4096`. Ngân sách thật được đo ở preflight (`max_prompt_tokens`, `max_output_tokens`, `context_guard.json`) |
| Timeout | 900 giây mỗi lời gọi |
| Retry | Tối đa 3 lời gọi đã gửi cho mỗi candidate (2 retry vận chuyển), đếm qua các lần resume. Không retry reply đã nhận, không retry vì chất lượng |
| Ollama | `0.40.22` (cùng bản với generator #14). Client đặt `retry_limit=0`, nên mỗi lời gọi là đúng một HTTP attempt và runner giữ sổ attempt |

Có hai điểm lệch so với kế hoạch thực nghiệm ban đầu, **Linh đã xác nhận ngày 02/01/2027**:
- **D-16 (chọn judge):** kế hoạch là cho GPT-OSS 20B và Mistral-Small-3.2 chấm cùng bộ candidate DEV rồi mới chọn. Thực tế chỉ dùng GPT-OSS 20B, không chạy Mistral. Vì không có so sánh, **không kết luận GPT-OSS tốt hơn Mistral**; kết quả B1 chỉ nói về GPT-OSS 20B với cấu hình ở trên.
- **D-17 (môi trường chạy):** kế hoạch là Kaggle T4 ×2, còn Colab chỉ để dự phòng vì một T4 được cho là sát giới hạn với GPT-OSS 20B. Thực tế chạy trên Colab với **một T4**. Căn cứ: lượt D3 thật cho thấy GPT-OSS 20B với `num_ctx=32768` chạy được trên một Colab T4 (14,6 GiB): chấm xong 40/40 candidate, cả 25/25 layer trên GPU. Đó là một phiên, trên D3, không bảo đảm mọi phiên T4 đều đủ VRAM; preflight kiểm `fully_on_gpu` ở từng phiên. L4 hoặc A100 cũng dùng được.

Ngoài ra, `num_ctx` 8192 trong pre-register không khả thi: user prompt DEV dài 9–48 KB và system prompt dài 6,8 KB.

### Preflight bắt buộc trước DEV

`run` (namespace `dev`) cần `--preflight-run-id`. Runner chỉ chạy khi preflight đó thỏa cả bốn điều kiện:
1. Cùng cấu hình: verifier, model và digest, backend, chi tiết model, prompt, `llm_config`, giới hạn attempt, timeout, dataset, split, input và các run candidate. Vì vậy preflight trên D3 không dùng được cho G2 DEV.
2. `context_guard.json` hợp lệ, `passed: true` và có `guard_identity_hash` khớp model, digest, backend và config.
3. Mọi candidate của preflight ở trạng thái `judged`, không có reply `TRUNCATED`.
4. **Mọi** reply của preflight báo `context_length` thật (từ `/api/ps`) là số nguyên bằng `num_ctx`. Thiếu (`null`), sai kiểu (chuỗi, số thực, boolean) hay khác giá trị đều chặn DEV; giá trị thiếu không bị lọc bỏ trước khi kiểm.

Hash của `RUN.json` và guard của preflight được ghi vào identity của DEV, nên mỗi lần resume đều kiểm lại.

Guard đã lưu **luôn** được kiểm, kể cả khi resume. Guard thất bại, sai cấu trúc hoặc thuộc cấu hình khác sẽ chặn inference; runner không probe lại để thay guard. CLI trả mã 2 cho mọi lỗi, và notebook dừng cell khi gặp mã khác 0.

Summary của `preflight` và `run` báo:
- `guard`: `passed`, `failed`, `absent` hoặc `invalid`;
- `truncated`;
- `placement`: `size_vram`, `size`, `context_length` thật (giữ cả giá trị thiếu hoặc sai kiểu), `context_ok`, `unreported`, `fully_on_gpu`;
- `max_prompt_tokens`, `max_output_tokens`.

Notebook kiểm các giá trị này sau preflight và sau DEV.

### Batch của Ollama

B1 không đặt `num_batch`. Ollama tự chọn theo VRAM trống mỗi lần nạp model, và API không báo lại giá trị. Notebook vì vậy đọc giá trị **thật** từ log server và lưu riêng, không đưa vào `RUN.json`, verifier output hay accounting:

| File trong `RESULTS_ROOT/<DATASET>/ollama_batch/` | Nội dung |
|---|---|
| `ollama-<giờ mở server>-<mã>.log` | Mỗi lần mở server một file, chỉ dài thêm. Chỉ gồm: dòng mở server, GPU, lệnh nạp model, số layer trên GPU, `n_ctx`/`n_batch`/`n_ubatch`, và giờ của từng `POST /api/chat`. Không chép prompt, reply hay biến môi trường |
| `<namespace>-<run_id>-<giờ>.json` | Báo cáo sau preflight và sau run chính: run, model digest, GPU, các lần nạp model và số judgment ở từng mức batch. Mỗi lần chạy lại cell tạo một file mới |

Một judgment chỉ được tính khi log có reply 200 đúng lúc lời gọi kết thúc, và lần nạp gần nhất trước đó dùng đúng file trọng số và có đủ hai giá trị thật.
- `VERIFIED`: mọi judgment có bằng chứng.
- `PARTIAL`, `MISSING`: các judgment trong `without_evidence` **chưa biết** batch. Không suy ra từ loại GPU.

Batch là thông tin để báo cáo, không phải điều kiện chạy: báo cáo thiếu hay batch khác 512 không làm dừng run.

### Chặn TEST

`preflight` và `run` đọc split bằng `runner.load_split()` (cùng file và cùng quy tắc với runner #30) và kiểm **mọi** record trong các file `--inputs`, trước khi nạp candidate, gọi model hay tạo thư mục run.

| Tình huống | Kết quả |
|---|---|
| Có ít nhất một record TEST, không có `--allow-test` | Từ chối cả lệnh, kể cả khi không candidate nào dùng record đó |
| Input trộn DEV và TEST | Từ chối, kể cả khi có `--allow-test` |
| File split thiếu, hỏng, thiếu khóa, hoặc một mã nằm ở hai split | Từ chối |
| Record không có mã công ty, hoặc mã không thuộc split nào | Từ chối |
| Record tự khai `split` khác file split, hoặc `table_id` thuộc mã khác | Từ chối |

`--allow-test` chỉ dành cho lượt chạy khóa cuối cùng sau tag phương pháp. Với judge thật, cờ này còn phải đi cùng `--dataset g2-test`, và kết quả nằm ở namespace `test`. `--split-file` chỉ dùng được với judge giả; judge thật luôn dùng `data/splits/g2_ticker_split.json`.

### Tách D3 và G2

Judge thật phải khai `--dataset`:

| Dataset | Dữ liệu được nhận | Mục đích |
|---|---|---|
| `d3` | Đúng file input pilot đã ghim và run candidate `pilot_pr52_01398f3184e7` | Preflight và hồi quy |
| `g2-dev` | Input DEV; không nhận input, run hay prompt generator của D3; mọi run candidate cùng một prompt | DEV chính thức |
| `g2-test` | Như trên, cho TEST | Khóa |

`dataset`, `split` và hash của bảng mã → split nằm trong identity của run và trong điều kiện khớp preflight; file hoàn tất ghi `dataset` và `split`. `--inputs` lặp lại được, mỗi file kèm SHA-256. Notebook chạy QA và U của G2 DEV thành hai run riêng, QA trước (§9).

## 3. Reason code

Prompt `b1_judge_vi_v1` có hash `sha256:cceed2421fe83c045f2a18b9095b7010a1598e8243beecc107c1477df684e820`. Prompt nêu rõ:
- bốn phép toán chuẩn, trong đó có `lookup`, và danh sách cặp `share_margin`;
- quy ước kỳ gốc và kỳ so sánh;
- mẫu số của `growth` (kỳ gốc) và `share_margin` (tổng) phải dương: bằng 0 thì `UNDEFINED_BASE_ZERO`, âm thì `OUT_OF_SCOPE_OPERATION` (FORMULA_POLICY §2.1);
- hướng tăng/giảm và dấu;
- trường hợp kết quả bằng 0 (kỳ gốc bằng kỳ so sánh): answer phải bằng 0 trong dung sai, không xét dấu;
- dung sai FORMULA_POLICY §5 (percent `max(0,1; min(h; 0,5))` điểm, tiền 0,5%);
- phân biệt bằng chứng thiếu (`MISSING_EVIDENCE`) với bằng chứng sai (`EVIDENCE_NOT_FOUND`, `WRONG_*`);
- mục chống prompt injection;
- mẫu đầu ra trung tính với placeholder, không gợi ý verdict nào.

**Giới hạn độ chính xác khi parse:** judge chỉ thấy `parsed_answer` là số JSON đã parse. Số chữ số candidate thực sự viết ra (ví dụ "19%" so với "19,0%") có thể bị mất, nên `h` trong dung sai percent chỉ được ước lượng từ số mà judge thấy. Judge cũng tự tính toán, nên có thể sai số học. Đây là đặc điểm của baseline LLM judge, không được bù bằng kiểm tra tất định của P1.

B1 chỉ dùng các code của FORMULA_POLICY §6 mà một judge xác định được từ bảng nhìn thấy. Cách kết hợp theo §7, với thứ tự REJECT > ABSTAIN > ACCEPT.

| Verdict | reason_codes |
|---|---|
| REJECT | Ít nhất một trong: `EVIDENCE_NOT_FOUND`, `WRONG_OPERAND_ITEM`, `WRONG_PERIOD`, `WRONG_SCOPE`, `WRONG_FORMULA_OPERATION`, `WRONG_FORMULA_DENOMINATOR`, `WRONG_FORMULA_ORDER`, `CALC_MISMATCH`, `WRONG_UNIT_SCALE`, `WRONG_UNIT_TYPE`, `NO_ANSWER`. Có thể kèm code ABSTAIN |
| ABSTAIN | Ít nhất một trong: `MISSING_EVIDENCE`, `METADATA_UNKNOWN`, `SPEC_UNKNOWN`, `OUT_OF_SCOPE_OPERATION`, `UNDEFINED_BASE_ZERO`. Không có code REJECT |
| ACCEPT | `[]` |

Ba code không được dùng vì chúng định nghĩa theo cơ chế program của P1/B2, không phải theo đánh giá của judge:
- `CALC_ERROR` (lỗi thực thi program);
- `NO_PROGRAM`;
- `PROGRAM_NOT_GROUNDED`.

Parser từ chối các trường hợp sau và gán `SCHEMA_INVALID`:
- code ngoài tập trên;
- code bị lặp;
- verdict không khớp với code.

`scores` là `[]`.

## 4. Kiến trúc

| Thành phần | File |
|---|---|
| Prompt `b1_judge_vi_v1` (hash tính trên LF) | `src/verifiers/prompts/b1_judge_vi_v1.txt` |
| Adapter: `judge_view`, `build_messages`, `parse_judgment`, `to_verifier_output` | `src/verifiers/llm_judge.py` |
| Runner: `stage`, `preflight`, `run`, `freeze`, `export`, `restore` | `src/verifiers/judge_run.py` |
| Tham số `think` của Ollama (mặc định `False`, generator không đổi) | `src/generation/ollama_client.py` |
| Notebook Colab (chỉ điều phối) | `notebooks/b1_gpt_oss_colab.ipynb` |
| Test (mock, fixture tổng hợp) | `tests/test_llm_judge.py` |

### Sổ attempt và khôi phục fail-closed

Một run lưu các file sau trong `<out-root>/<namespace>/<run_id>/`:
- `RUN.json`: identity của run.
- `attempts.jsonl`: dòng `started` cho mỗi lời gọi, ghi và mirror **trước** khi gửi.
- `judgments.jsonl`: reply đã nhận, gắn số attempt.
- `failures.jsonl`: lời gọi không có reply, gắn số attempt.
- `context_guard.json`: chỉ có ở preflight.
- `MANIFEST.json`: tạo khi freeze.

Mỗi dòng được ghi bằng một lệnh write, sau đó flush và fsync.

Trạng thái của mỗi candidate được dựng lại từ ba file log:

| Trạng thái | Điều kiện |
|---|---|
| `judged` | Có reply, kể cả reply không parse được. Kết thúc, không gửi lại |
| `context_rejected` | Server từ chối vì prompt quá dài. Lỗi này tất định nên kết thúc ngay, không retry |
| `exhausted` | Đã gửi 3 lời gọi đều thất bại. Batch dừng; resume sẽ tiếp tục với candidate kế tiếp |
| `pending` | Còn lượt gửi. Lời gọi thất bại được retry trong cùng session sau 5 rồi 15 giây |

**Trạng thái mơ hồ thì dừng (fail closed):**
- **Attempt đã `started` nhưng không có kết quả.** Reply có thể đã sinh ra rồi bị mất. Runner từ chối chạy tiếp cho tới khi có `--record-interrupted`; cờ này ghi attempt đó là thất bại và **tính** vào giới hạn 3 lần.
- **Dòng cuối của file log bị dở.** Phần dở được chuyển sang `<file>.partial-<uuid>`, không bị xóa. Attempt tương ứng trở thành attempt không có kết quả và xử lý như trên.
- **Sổ attempt không nhất quán.** Gồm: kết quả không có attempt; hai kết quả cho một attempt; attempt sau kết quả cuối; số attempt không liên tiếp; nhiều hơn một attempt không có kết quả; quá 3 lời gọi. Mọi trường hợp đều dừng run, `freeze` và `export`.
- **Không ghi được snapshot Drive trước khi gửi.** Lời gọi không được gửi. Attempt được ghi là `sent: false` và không tính vào giới hạn.

**Mirror Drive (`--mirror-dir`):**
- Sau mỗi thay đổi, runner ghi một snapshot đầy đủ `snap-NNNNNN/`. Snapshot chỉ được coi là hoàn chỉnh khi đã có `SNAPSHOT.json` chứa SHA-256 các file; file này được publish cuối cùng bằng `os.replace`. Runner giữ hai snapshot mới nhất.
- Snapshot ghi attempt được hoàn tất trước khi gửi. Vì vậy, nếu snapshot mới nhất đã lên tới Drive, mất máy Colab không làm mất reply một cách âm thầm: snapshot đó hoặc đã có reply, hoặc có attempt không kết quả và runner sẽ dừng.
- **Giới hạn:** runner chỉ biết file đã ghi xong vào thư mục Drive trên máy Colab. Việc đẩy lên đám mây do Drive làm sau đó, và runner không kiểm được. Nếu mất máy trước khi đẩy xong, `restore` lấy một snapshot cũ hơn; các lời gọi sau snapshot đó không còn dấu vết trong run và sẽ được gửi lại. Khi nghi có chuyện này, so số dòng `attempts.jsonl` với số `POST /api/chat` trong `ollama_batch/` và ghi lại sự việc.
- `restore` chỉ chép snapshot hoàn chỉnh mới nhất (đã kiểm hash) vào thư mục run trống. Snapshot dở dang mới hơn được báo ra, không dùng. Snapshot sai hash bị từ chối.
- Runner từ chối chạy nếu Drive có snapshot mà run cục bộ bị thiếu, hoặc nếu file cục bộ không phải bản nối dài (append) của snapshot mới nhất (bị tụt lại hoặc khác).

## 5. Đầu ra

**Bố cục cache candidate.** Manifest `candidate_run/2` gắn run với đường dẫn `<namespace>/<dataset_version>/<run_id>`. `stage` (hoặc `stage_frozen_runs`) nhận thư mục run ở bất kỳ chỗ nào dưới `--from-root`, kể cả dạng phẳng `candidates/<run_id>/` hay sau một shortcut của Drive. Nó kiểm hash manifest ở nguồn, lấy ba thành phần từ chính manifest đó, chép sang đúng bố cục rồi nạp lại bản chép để kiểm mọi hash. Nguồn chỉ được đọc.

`export` cần một run đã freeze và nhận đầy đủ các run candidate đã ghim. Nó ghi ba file theo thứ tự:

1. **`verifier_output/1.1`** (D-09): đúng **một bản ghi cho mỗi candidate được giao**. Schema: `schemas/verifier_output_schema_v1.1.json`; schema 1.0 không đổi.

   | Trường | Giá trị |
   |---|---|
   | `verifier_id` / `verifier_version` | `B1` / `B1_v0.1` |
   | `check_results` | Cả bảy check `NOT_APPLICABLE` |
   | `scores` | `[]` |
   | `llm` | model, digest, prompt, config, `raw_output`, `thinking_text`, `parse_status`, runtime |
   | `trace` | `explanation_vi`, hoặc lý do của lỗi vận hành |

   Reply không hợp lệ hoặc không có reply thì ghi `ABSTAIN` với mã duy nhất `VERIFIER_OUTPUT_INVALID`. Khi không có reply, `parse_status` là `NO_REPLY`.

2. **Accounting** (`<out>.accounting.jsonl`, định dạng `b1_accounting/2`): đúng **một dòng cho mỗi candidate được giao**.
   - `outcome` là một trong `VERDICT`, `INVALID_OUTPUT`, `TRANSPORT_EXHAUSTED`, `CONTEXT_REJECTED`.
   - Các trường khác: `sent_calls`, `parse_status`, `parse_error`. Accounting chỉ để đối chiếu, không phải nguồn verdict; evaluator từ chối nhận file này.
   - Export dừng trừ khi assignment, accounting và verifier output có cùng tập candidate, mỗi candidate đúng một lần.

3. **File hoàn tất** (`<out stem>.export.json`, định dạng `b1_export/2`), ghi cuối cùng. File gồm `complete: true`, `dataset`, `split`, hash manifest của judge run, các run candidate, và tên, SHA-256, số bản ghi của hai file trên, và `operational_failures`. Evaluator bắt buộc có file này cạnh file verifier output.

Mỗi file được publish nguyên tử và không bao giờ bị ghi đè. Nội dung là tất định: `created_at` lấy `frozen_at` của manifest. Nhờ vậy, nếu export bị ngắt giữa chừng thì chạy lại sẽ dùng lại file đã có **khi và chỉ khi trùng từng byte**, rồi ghi tiếp phần còn thiếu. File đã có mà khác nội dung thì export dừng.

Như vậy reply không hợp lệ và lỗi vận chuyển **không bị loại âm thầm**: chúng có bản ghi verifier output, nằm trong mẫu số của metric, và được evaluator báo riêng.

## 6. Lệnh

Chạy offline với judge giả:
```bash
python -m src.generation.run_generation run --model mock-phase-a --run-id demo --limit 3   # in ra thư mục run và manifest hash
python -m src.verifiers.judge_run run --mock --run <run_dir>=<manifest_hash> --inputs tests/fixtures/qa_inputs_phase_a.jsonl=<sha256> --split-file tests/fixtures/split_phase_a.json --run-id demo
python -m src.verifiers.judge_run freeze --run-dir outputs/b1/mock/demo
python -m src.verifiers.judge_run export --run-dir outputs/b1/mock/demo --expected-manifest-hash <hash> --run <run_dir>=<manifest_hash> --out outputs/b1/mock/demo/verifier_outputs.jsonl
python -m src.verifiers.judge_run restore --mirror-dir <mirror> --out-root outputs/b1 --namespace mock --run-id demo
python -m src.verifiers.judge_run stage --from-root <cache root> --to-root <đích> --run <thư mục run dưới cache root>=<manifest_hash>
# Thật (Colab): preflight trước, rồi DEV với --preflight-run-id
python -m src.verifiers.judge_run preflight --dataset g2-dev --run-id <pf> ...
python -m src.verifiers.judge_run run --dataset g2-dev --run-id <dev> --preflight-run-id <pf> ...
```

Các lệnh trên Colab có trong notebook.

## 7. Quyết định và việc còn mở

1. **D-09 (Linh đồng ý ngày 26/12).** Reply không hợp lệ và lỗi vận hành là `ABSTAIN` + `VERIFIER_OUTPUT_INVALID` trong `verifier_output/1.1`, tính vào coverage và báo số lượng riêng. `NO_REPLY`, cách tính trên tập U và dòng độ nhạy (kết quả phụ) được duyệt ngày 30/12, ghi ở mục 6 của [D09_MIGRATION_PLAN.md](D09_MIGRATION_PLAN.md).
2. **Số B1 chính thức** chỉ lấy từ output 1.1 sau khi #86 merge. Run đã freeze trước D-09 export lại được sang 1.1 dưới tên file mới, không cần chạy lại inference.
3. **Reason code.** B1 liệt kê mọi mã, còn P1 theo P8 là "một lỗi một mã". Verdict không bị ảnh hưởng; paper ghi rõ khi so sánh theo mã.
4. **D-16/D-17 (Linh xác nhận ngày 02/01/2027).** Chỉ dùng GPT-OSS 20B, và chạy trên Colab một T4. Đây là hai điểm lệch đã được ghi nhận so với kế hoạch ban đầu; nội dung và căn cứ ở §2.

## 8. Giới hạn

- Số đo thật ghi ở đây lấy từ một lượt D3 trên T4: 40 candidate trong khoảng 13 phút, một lần nạp model với `n_batch = n_ubatch = 512`, không reply nào bị cắt, 1/40 reply không hợp lệ (`SCHEMA_INVALID`, tính `ABSTAIN` theo D-09). Trên G2 DEV, B1 QA đã chạy xong và đã export, còn B1 U chưa chạy; số liệu của G2 DEV chưa được công bố trước khi audit mù xong.
- `temperature=0` và seed cố định không bảo đảm reply giống từng chữ. Trong lượt D3, hai candidate của `QA_P0006` có cùng `request_fingerprint`: `raw_output` giống hệt (verdict, reason code, giải thích), nhưng `thinking_text` khác một từ. Chưa xác định nguyên nhân. Đây là cặp request trùng duy nhất trong run, nên chưa nói được verdict ổn định tới mức nào.
- Mọi test trong repo dùng mock. Luồng chạy bình thường của notebook (judge, freeze, publish, export và ghi commit judge) đã hoàn tất trên Colab T4 thật ở lượt G2 DEV QA. Phần khôi phục sau khi mất runtime và phần ghi tiếp khi publish bị ngắt mới chỉ kiểm offline với Drive giả lập.
- Một tiến trình chết sau khi ghi attempt nhưng trước khi gửi cũng tạo ra attempt không kết quả. Runner vẫn dừng một cách thận trọng, và nếu dùng `--record-interrupted` thì attempt đó bị tính dù chưa gửi.

## 9. Handoff Colab

Notebook `notebooks/b1_gpt_oss_colab.ipynb` ghim cấu hình judge (`gpt-oss:20b`, Ollama 0.40.22, `think=low`, `num_ctx` 32768, `max_tokens` 4096, timeout 900 giây), `PROMPT_SHA256` và digest model. Phần dữ liệu là tham số ở cell 1.

### Cho người chạy lại kết quả (kể cả giảng viên)

- **Cần có:** tài khoản Google, và quyền xem thư mục dữ liệu riêng của nhóm (xin Long). Không cần token GitHub hay tài khoản Ollama.
- **Runtime:** T4 GPU là đủ cho lượt D3 đã chạy. Lượt D3 gồm cài Ollama (khoảng 1,7 GB), tải model (khoảng 13 GB), preflight 2 câu và 40 lời gọi; riêng phần judge mất khoảng 13 phút.
- **Cách chạy:** để nguyên `DATASET = "d3"`, chạy các cell từ trên xuống, dừng khi có lỗi. Không sửa hash, digest hay tham số model để qua lỗi.
- **Kết quả mong đợi:** 40/40 candidate có kết quả, file `*.export.json` ghi `complete: true`, và dòng `Batch thật:` cho biết batch của từng lời gọi.
- **So sánh:** đối chiếu verdict và reason code. Không đòi hỏi trùng từng byte: phần suy luận và câu chữ của model có thể khác giữa hai lần chạy (§8).

### Ghim commit

`COMMIT` ghim `317e3c68913d2f70b1c6fdda3fd0fce21bee7413` trên main. Commit này có #78 (judge), #83 (split v1.1 và input DEV), #86 (`verifier_output/1.1`) và #104 (`candidate/1.1`), nên đọc được cả run D3 (`candidate/1.0`) lẫn run G2 DEV. Nó chỉ quyết định code judge chạy trên Colab, nên thay đổi sau đó ở nơi khác không cần ghim lại. Nếu `judge_run.py`, `llm_judge.py`, schema hoặc input đổi, sửa dòng `COMMIT` trong một PR riêng.

Lượt D3 ngày 01/01 chạy ở `ec40251e043466426a614e4b63d673fbe2349bd6`. Giữa hai commit, `judge_run.py`, prompt, schema output, split và input không đổi; `llm_judge.py` chỉ đổi chỗ nhận thêm `candidate/1.1`. Kiểm offline trên bản export D3 thật: 40/40 request trùng fingerprint và export dựng lại trùng từng byte.

Cell 4 từ chối mọi commit không nằm trên `origin/main`.

### Tham số dữ liệu (cell 1)

| Tham số | Ý nghĩa |
|---|---|
| `DATASET` | Profile: `d3`, `g2-dev-qa` hoặc `g2-dev-u` |
| `PROFILES[...]["dataset"]`, `["dataset_version"]` | Giá trị `--dataset` của runner (`d3`, `g2-dev`), và `dataset_version` mà mọi run candidate phải có |
| `DRIVE_ROOT` | Thư mục `lm02_private`. `None`: cell 3 tự dò |
| `RESULTS_ROOT` | Nơi ghi kết quả, trong My Drive của người chạy; không được nằm trong thư mục dùng chung |
| `PROFILES[...]["inputs"]` | `drive:<đường dẫn>` hoặc `repo:<đường dẫn>` kèm SHA-256 |
| `PROFILES[...]["runs"]` | Thư mục run dưới `DRIVE_ROOT` kèm SHA-256 của `MANIFEST.json` |
| `PROFILES[...]["generator_prompt"]` | Tên prompt generator đúng như trong manifest |
| `PROFILES[...]["run_id"]`, `["preflight_id"]` | Run ID riêng cho từng dataset |

Cả ba profile đã đủ. Hai hash của `g2-dev-qa` (`g2-dev-qa-qwen-02` và `g2-dev-qa-gemma-01`) lấy từ [xác nhận QA của Linh trên #85](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8308397448). Hai hash của `g2-dev-u` (`g2-dev-u-qwen-01` và `g2-dev-u-gemma-01`) lấy từ [xác nhận registry cuối](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8311078023). Chỉ điền hash đã được Linh xác nhận; notebook từ chối chạy profile còn thiếu hash. `COMMIT` hiện tại đã đọc được `candidate/1.1`, nên khi điền hash không cần đổi `COMMIT`. `reconcile` cả bốn run candidate đã đạt ([G2_DEV_GENERATION.md](G2_DEV_GENERATION.md) §6). Tách hai profile để B1 trên QA không phải chờ tập U; mỗi profile cho một export, và runner #30 nhận cả hai (xem dưới). Kết quả, cache và snapshot nằm ở thư mục riêng theo `DATASET`.

### Gắn Drive

Thư mục dữ liệu do nhóm chia sẻ riêng (hỏi Long lấy link; không ghi link vào repo công khai). Bố cục hiện có:

```
LM02_H8_D10_private/lm02_private/
├── inputs/qa_inputs.jsonl
└── candidates/
    ├── issue14-official-v2-qwen-02/   MANIFEST.json, candidates.jsonl, attempts.jsonl
    └── issue14-official-v2-gemma-01/  MANIFEST.json, candidates.jsonl, attempts.jsonl
```

1. Đăng nhập Colab bằng đúng tài khoản Google đã được chia sẻ. Thư mục nằm ở **Shared with me**, nên Colab chưa thấy nó.
2. Trên drive.google.com, chuột phải vào `LM02_H8_D10_private` (hoặc `lm02_private`) → **Organize** → **Add shortcut** → **My Drive**. Thao tác này không chép dữ liệu và không đổi quyền chia sẻ.
3. Chạy cell 3. Nó mount Drive và tìm `lm02_private` trong `MyDrive` lẫn `.shortcut-targets-by-id`. Không thấy, hoặc thấy nhiều hơn một, thì cell dừng; khi đó đặt `DRIVE_ROOT` bằng tay.
4. Cell 7 chép dữ liệu sang đĩa cục bộ và kiểm mọi hash. Thư mục dùng chung chỉ được đọc.

Không đưa lên Drive gold, nhãn, dữ liệu TEST hay run `qwen-01` (run bị dừng giữa chừng).

Bố cục này đã dùng được trên Drive thật ở lượt D3 ngày 01/01.

### Chạy

1. Mở notebook từ `main`. Chọn **Runtime → Change runtime type → T4 GPU** và đặt `DATASET`. Nếu preflight báo model không nằm hết trên GPU, dừng lại và báo; có thể thử phiên khác hoặc L4.
2. Chạy cell 1–10. Cell 4 clone ẩn danh từ repo công khai, không hỏi token. Cell 6 dừng nếu digest model khác `EXPECTED_MODEL_DIGEST` ở cell 1; không sửa giá trị này để chạy tiếp.
3. **Preflight đạt** khi cell 10 không có assert nào thất bại, cụ thể:
   - `dataset` và `split` đúng (`DEV`);
   - `guard == "passed"`;
   - `truncated == 0`;
   - `by_state == {"judged": 2}`;
   - `fully_on_gpu`;
   - `context_ok`;
   - `context_length == [32768]`;
   - `max_prompt_tokens + 4096 ≤ 32768`.

   Nếu không đạt thì dừng và báo lại, không chạy tiếp. Dòng `Batch thật: ...` ngay sau preflight chỉ để ghi nhận.
4. Cell 11 chạy run chính với `--preflight-run-id`. Runner tự từ chối nếu preflight không đạt, khác cấu hình hoặc khác dataset.
5. Cell 12 làm freeze, export và publish vào `RESULTS_ROOT/<DATASET>/final/<RUN_ID>/`. Ghi lại dòng `EXPORT_SHA256`: đó là hash cần cho `--b1` của runner #30. Giữ cả `RESULTS_ROOT/<DATASET>/ollama_batch/` để báo cáo batch.
6. Trước khi tắt runtime, mở Drive trên trình duyệt và chờ tới khi thấy đủ file trong `final/<RUN_ID>/`. Cell 12 có đọc lại và kiểm hash, nhưng chỉ trên máy Colab, nên không chứng minh Drive đã đẩy xong. Sau khi tải về, đối chiếu SHA-256 của `verifier_outputs.export.json` với `EXPORT_SHA256`.

### Kết quả đã publish

Các file được ghi lần lượt: `MANIFEST.json`, các file của run, accounting, verifier output, `judge_provenance.json`, và cuối cùng là `verifier_outputs.export.json`. Chưa có file cuối nghĩa là chưa publish xong. Mỗi file được ghi qua file tạm rồi đổi tên. File đã có chỉ được chấp nhận khi trùng từng byte; notebook không ghi đè, không xóa.

Cell 10, 11 và 12 đều kiểm `final/<RUN_ID>/` trước khi gọi model hoặc freeze:

| Trên Drive | Notebook làm gì |
|---|---|
| Chưa có gì | Chạy, freeze và publish như bình thường |
| Đủ và hợp lệ | Dùng lại. Không gọi model, không freeze, không ghi file nào |
| Publish bị ngắt (có `MANIFEST.json`, chưa có `*.export.json`) | Lấy lại đúng manifest đó, dựng lại export và ghi tiếp phần thiếu. Không gọi model |
| Sai SHA-256, file lạ, thiếu `MANIFEST.json`, hoặc có `*.export.json` mà thiếu file khác | Dừng |
| Thuộc run, cấu hình, model, prompt, input hoặc manifest candidate khác | Dừng |

"Hợp lệ" gồm: mọi hash trong manifest đúng; identity của run khớp profile đang chọn; và export dựng lại từ run đã freeze trùng từng byte với ba file trên Drive. Khi notebook dừng, giữ nguyên thư mục và báo nhóm; không xóa file để chạy tiếp.

Freeze lại cùng một run tạo `MANIFEST.json` có giờ khác, nên hash của export cũng khác. Vì vậy `MANIFEST.json` được đưa lên trước tiên và không bao giờ bị thay. Muốn chạy thử lại D3, dùng `RESULTS_ROOT` khác; với thư mục cũ, notebook chỉ kiểm và dùng lại kết quả cũ.

### Commit của judge

`RUN.json` và export không ghi commit, và định dạng của chúng giữ nguyên. Notebook ghi riêng:

| File | Nội dung |
|---|---|
| `judge_sessions/<namespace>-<run_id>-<giờ>-<mã>.json` | Commit thật (`git rev-parse HEAD`, cây làm việc sạch), ghi trước mỗi lần chạy judge. Không ghi được thì judge không chạy |
| `final/<RUN_ID>/judge_provenance.json` | Số lời gọi theo commit, gắn với hash của manifest và của export. Runner và evaluator không đọc file này |

Mỗi lời gọi được gán cho phiên gần nhất bắt đầu **trước** nó. Lời gọi không có phiên nào trước nó được đếm là chưa biết. `VERIFIED`: biết hết; `PARTIAL`: biết một phần; `UNKNOWN`: không biết. Kết quả publish trước khi có file này, gồm lượt D3 ngày 01/01, vẫn hợp lệ: notebook báo "CHƯA BIẾT" và không tạo file thay. `env-*.json` mô tả runtime, không phải nguồn gốc của kết quả.

### Đưa kết quả vào runner #30

Tải cả ba file export về cùng một thư mục, giữ nguyên tên, rồi chạy (mỗi export một `--b1`):

```bash
python -m src.verifiers.runner \
    --run <run QA>=<manifest_hash> --run <run U>=<manifest_hash> ... \
    --inputs data/inputs/g2/qa_inputs_dev.jsonl=<hash> --inputs data/inputs/g2/u_inputs_dev.jsonl=<hash> \
    --b1 <dir QA>/verifier_outputs.export.json=<hash> --b1 <dir U>/verifier_outputs.export.json=<hash> \
    --split DEV --out outputs/<thư mục mới>
```

Runner không gọi judge. Nó dừng, và không ghi gì, nếu:
- hash của file export, output hoặc accounting khác giá trị đã ghim;
- export thuộc split khác, judge khác, hoặc run candidate không nằm trong `--run`;
- có candidate thiếu bản ghi B1 hoặc có hai bản ghi;
- output và accounting không khớp nhau.

Ba file được chép nguyên byte vào `<out>/B1/<judge run id>/`; evaluator đọc `verifier_outputs.jsonl` ở đó. `created_at` của B0, B2 và P1 là giờ chạy, nên muốn so hai lần chạy thì so `content_sha256` trong `summary.json`, không so hash file. Lệnh in ra `manifest_hash`: SHA-256 của `MANIFEST.json`, file ghi hash của mọi file còn lại.

### Khi mất runtime

- Chạy lại từ cell 1. Cell 9 tự khôi phục snapshot mới nhất từ `RESULTS_ROOT/<DATASET>/mirror`, sau đó chạy lại cell 10, 11 và 12. Reply có trong snapshot không bị gửi lại, và mỗi candidate được gửi tối đa 3 lần tính cả qua các lần resume.
- Log server của runtime cũ mất theo máy, nhưng phần đã chép lên `ollama_batch/` còn nguyên (chép 5 giây một lần khi judge chạy). Runtime mới có file log riêng; báo cáo sau khi chạy tiếp gộp mọi phiên.
- Runner báo "started but has no recorded outcome": ghi lại sự việc, đặt `RECORD_INTERRUPTED = True`, chạy lại, rồi trả cờ về `False`.
- Runner báo "behind or diverges", SHA sai hoặc digest khác: không xóa `mirror`, dừng lại và báo.
- Freeze, export hoặc publish bị ngắt: chạy lại cell 12, kể cả trên runtime mới (sau cell 1–9). Xem "Kết quả đã publish".
- Không mở hai runtime cùng lúc cho cùng một `DATASET`: lock của runner chỉ nằm trên đĩa của từng máy, nên không chặn được runtime kia.
