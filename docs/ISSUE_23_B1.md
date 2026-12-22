# Issue #23: B1 LLM-as-a-Judge (GPT-OSS 20B)

> Trạng thái: cấu hình đã được **duyệt tạm**. Ba mục chính sách dùng chung vẫn chờ nhóm duyệt (§7), và prompt chờ duyệt nội dung. Chưa chạy inference thật.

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

Có hai điểm lệch so với kế hoạch đã pre-register, cả hai là **đề xuất** chờ nhóm ghi nhận:
- **D-16:** chỉ dùng GPT-OSS 20B. Chưa so sánh với Mistral-Small-3.2. Không kết luận GPT-OSS tốt hơn Mistral khi chưa có bằng chứng.
- **D-17:** chạy trên Colab (GPU ≥ 16 GB) thay vì Kaggle T4x2. Lý do: GPU cục bộ chỉ có 12 GB, và T4 15 GB có thể không đủ cho `num_ctx` 32768.

Ngoài ra, `num_ctx` 8192 trong pre-register không khả thi: user prompt DEV dài 9–48 KB và system prompt dài 6,8 KB.

### Preflight bắt buộc trước DEV

`run` (namespace `dev`) cần `--preflight-run-id`. Runner chỉ chạy khi preflight đó thỏa cả bốn điều kiện:
1. Cùng cấu hình: verifier, model và digest, backend, chi tiết model, prompt, `llm_config`, giới hạn attempt, timeout, input và các run candidate.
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
- Vì snapshot ghi attempt được hoàn tất trước khi gửi, mất cả máy Colab không thể làm mất một reply một cách âm thầm: snapshot mới nhất hoặc đã có reply, hoặc có attempt không kết quả và runner sẽ dừng.
- `restore` chỉ chép snapshot hoàn chỉnh mới nhất (đã kiểm hash) vào thư mục run trống. Snapshot dở dang mới hơn được báo ra, không dùng. Snapshot sai hash bị từ chối.
- Runner từ chối chạy nếu Drive có snapshot mà run cục bộ bị thiếu, hoặc nếu file cục bộ không phải bản nối dài (append) của snapshot mới nhất (bị tụt lại hoặc khác).

## 5. Đầu ra

**Bố cục cache candidate.** Manifest `candidate_run/2` gắn run với đường dẫn `<namespace>/<dataset_version>/<run_id>`. `stage` (hoặc `stage_frozen_runs`) chép run và giữ nguyên ba thành phần này; manifest hash được kiểm ở cả nguồn lẫn đích. Bản chép phẳng sẽ không nạp được.

`export` cần một run đã freeze và nhận đầy đủ các run candidate đã ghim. Nó ghi ba file theo thứ tự:

1. **`verifier_output/1.0`** cho các reply `OK`. Schema không đổi.

   | Trường | Giá trị |
   |---|---|
   | `verifier_id` / `verifier_version` | `B1` / `B1_v0.1` |
   | `check_results` | Cả bảy check `NOT_APPLICABLE` |
   | `scores` | `[]` |
   | `llm` | model, digest, prompt, config, `raw_output`, `thinking_text`, `parse_status`, runtime |
   | `trace` | `explanation_vi` |

2. **Accounting** (`<out>.accounting.jsonl`, định dạng `b1_accounting/1`): đúng **một dòng cho mỗi candidate được giao**.
   - `outcome` là một trong `VERDICT`, `INVALID_OUTPUT`, `TRANSPORT_EXHAUSTED`, `CONTEXT_REJECTED`.
   - Các trường khác: `sent_calls`, `parse_status`, `verifier_output_exported`, và `proposed_operational_verdict` (`ABSTAIN` + `VERIFIER_OUTPUT_INVALID` cho mọi outcome khác `VERDICT`).
   - Export dừng nếu accounting không phủ đủ các candidate được giao.

3. **File hoàn tất** (`<out stem>.export.json`, định dạng `b1_export/1`), ghi cuối cùng. File gồm `complete: true`, hash manifest của judge run, các run candidate, và tên, SHA-256, số bản ghi của hai file trên. Bên dùng kết quả phải kiểm file này.

Mỗi file được publish nguyên tử và không bao giờ bị ghi đè. Nội dung là tất định: `created_at` lấy `frozen_at` của manifest. Nhờ vậy, nếu export bị ngắt giữa chừng thì chạy lại sẽ dùng lại file đã có **khi và chỉ khi trùng từng byte**, rồi ghi tiếp phần còn thiếu. File đã có mà khác nội dung thì export dừng.

Như vậy reply không hợp lệ và lỗi vận chuyển **không bị loại âm thầm**: chúng luôn xuất hiện trong accounting cho tới khi contract dùng chung được duyệt.

## 6. Lệnh

Chạy offline với judge giả:
```bash
python -m src.generation.run_generation run --model mock-phase-a --run-id demo --limit 3   # in ra thư mục run và manifest hash
python -m src.verifiers.judge_run run --mock --run <run_dir>=<manifest_hash> --inputs tests/fixtures/qa_inputs_phase_a.jsonl=<sha256> --run-id demo
python -m src.verifiers.judge_run freeze --run-dir outputs/b1/mock/demo
python -m src.verifiers.judge_run export --run-dir outputs/b1/mock/demo --expected-manifest-hash <hash> --run <run_dir>=<manifest_hash> --out outputs/b1/mock/demo/verifier_outputs.jsonl
python -m src.verifiers.judge_run restore --mirror-dir <mirror> --out-root outputs/b1 --namespace mock --run-id demo
python -m src.verifiers.judge_run stage --from-root <cache root> --to-root <đích> --run <namespace>/<dataset_version>/<run_id>=<manifest_hash>
# Thật (Colab): preflight trước, rồi DEV với --preflight-run-id
python -m src.verifiers.judge_run preflight --run-id <pf> ...
python -m src.verifiers.judge_run run --run-id <dev> --preflight-run-id <pf> ...
```

Các lệnh trên Colab có trong notebook.

## 7. Chờ nhóm duyệt

1. **Contract cho lỗi vận hành.** Đề xuất: ghi `verifier_output` với `ABSTAIN` + `VERIFIER_OUTPUT_INVALID` cho `INVALID_OUTPUT`, `TRANSPORT_EXHAUSTED` và `CONTEXT_REJECTED`.
   - Việc này cần đổi schema dùng chung: thêm code vào enum, và với lỗi vận chuyển cần cho phép khối `llm` không có reply, vì `parse_status` hiện không có giá trị cho trường hợp này.
   - Đây là D-09 và cần Linh duyệt cùng một lần nâng phiên bản policy.
   - Cách thay thế: giữ accounting làm contract chính thức và để evaluator đọc thêm file này.
2. **Evaluator (cần phối hợp).** Evaluator hiện chỉ đọc `verifier_output`, nên nếu chỉ đưa file verifier output vào thì các candidate lỗi vận hành sẽ bị thiếu. Cần sửa evaluator để đọc file hoàn tất và accounting, và báo lỗi khi số candidate không khớp. Cần quyết định cách tính mẫu số coverage/FAR/FRR cho các dòng accounting không có output. Đề xuất: tính như ABSTAIN.
3. **Prompt `b1_judge_vi_v1`** (hash `cceed2…`). Cần duyệt nội dung, contract đầu vào và contract đầu ra.
4. **Điểm lệch D-16/D-17** ở §2. Cần nhóm ghi nhận.

## 8. Giới hạn

- Chưa chạy inference thật, nên chưa đo được VRAM, độ trễ, tỉ lệ reply không hợp lệ hay ngân sách token thật.
- Mọi test dùng mock. `probe_context_guard` cần Ollama thật mới kiểm được.
- Một tiến trình chết sau khi ghi attempt nhưng trước khi gửi cũng tạo ra attempt không kết quả. Runner vẫn dừng một cách thận trọng, và nếu dùng `--record-interrupted` thì attempt đó bị tính dù chưa gửi.

## 9. Handoff Colab

Notebook `notebooks/b1_gpt_oss_colab.ipynb` đã ghim sẵn mọi tham số: `REPO_URL`, `COMMIT = 1732b942a3cb4e6141c211ed29e2a49199c3974b`, `PROMPT_SHA256 = sha256:cceed242…e820`, `gpt-oss:20b`, Ollama 0.40.22, `think=low`, `num_ctx` 32768, `max_tokens` 4096, timeout 900 giây, cùng hash của hai run frozen và của file input. Người chạy không cần sửa gì.

**Phụ thuộc.** PR #74 (B0) đã merge vào main (`32058d2`), và nhánh này đã rebase lên đó; commit nguồn `1732b94` có nội dung giống hệt `91f823a` đã review. Kết quả DEV chỉ được dùng cho đánh giá chính thức khi nhóm đã chốt D-09 (`VERIFIER_OUTPUT_INVALID`) và cách evaluator đọc file accounting cùng file hoàn tất.

### Tải lên Drive (đúng 7 file, giữ nguyên cấu trúc)

Lấy từ `data/` của worktree chứa các run frozen của Issue #14:

```
MyDrive/lm02_private/
├── candidates/official/pilot_pr52_01398f3184e7/
│   ├── issue14-official-v2-qwen-02/   MANIFEST.json, candidates.jsonl, attempts.jsonl
│   └── issue14-official-v2-gemma-01/  MANIFEST.json, candidates.jsonl, attempts.jsonl
├── inputs/qa_inputs.jsonl
└── b1_results/                        (notebook tự tạo)
```

Không tải gold, nhãn, dữ liệu TEST hay run `qwen-01` (run bị dừng giữa chừng). Cell 7 kiểm hash của manifest và của input, và từ chối thư mục bị làm phẳng.

### Chạy

1. Mở notebook từ GitHub ở nhánh `long/23-b1-llm-judge`. Chọn **Runtime → GPU L4 hoặc A100** (VRAM ≥ 16 GB).
2. Chạy cell 1–10. Ở cell 4, nhập token GitHub nếu repo riêng tư. Ở cell 6, lần pull đầu tiên ghi digest thật vào `b1_results/model_digest.json`, và mọi lần sau phải ra đúng digest đó.
3. **Preflight đạt** khi cell 10 không có assert nào thất bại, cụ thể:
   - `guard == "passed"`;
   - `truncated == 0`;
   - `by_state == {"judged": 2}`;
   - `fully_on_gpu`;
   - `context_ok`;
   - `context_length == [32768]`;
   - `max_prompt_tokens + 4096 ≤ 32768`.

   Nếu không đạt thì dừng và báo lại, không chạy DEV.
4. Cell 11 chạy DEV với `--preflight-run-id`. Runner tự từ chối nếu preflight không đạt hoặc khác cấu hình.
5. Cell 12 làm freeze và export. Kết quả nằm ở `b1_results/final/b1-gptoss20b-dev-01/`, kèm `*.accounting.jsonl` và `*.export.json`.

### Khi mất runtime

- Chạy lại từ cell 1. Cell 9 tự khôi phục snapshot mới nhất từ `b1_results/mirror`, sau đó chạy lại cell 10 hoặc 11. Reply đã nhận không bị gửi lại, và mỗi candidate được gửi tối đa 3 lần tính cả qua các lần resume.
- Runner báo "started but has no recorded outcome": ghi lại sự việc, đặt `RECORD_INTERRUPTED = True`, chạy lại, rồi trả cờ về `False`.
- Runner báo "behind or diverges", SHA sai hoặc digest khác: không xóa `mirror`, dừng lại và báo.
- Export bị ngắt: chạy lại cell 12. File đã có chỉ được dùng lại khi trùng từng byte.
