# Sinh candidate G2 DEV: input, prompt v3, registry và lệnh chạy

Trạng thái: **đã duyệt ngày 30/12/2026, quyết định 5 sửa cùng ngày, chưa có run chính thức** · Owner: Long · Custodian: Linh · Chính sách chung: [GENERATION_POLICY.md](GENERATION_POLICY.md) · Template registry: [G2_DEV_REGISTRY_TEMPLATE.json](G2_DEV_REGISTRY_TEMPLATE.json)

Quyết định của nhóm (§1) được ghi vào `G2_DEV_APPROVAL` trong `src/generation/run_generation.py`. Chỉ chạy preflight từ `main` sau khi PR kích hoạt giới hạn output (§1, mục 5) đã merge. Đến nay mới có một preflight trên G2 DEV, Qwen × QA, không đạt theo luật cũ; chi tiết ở [PREFLIGHT_OUTPUT_BUDGET.md](PREFLIGHT_OUTPUT_BUDGET.md) §3.

## 1. Quyết định đã duyệt

Hai comment của Linh trên #85:
- [Quyết định 1–6, 30/12/2026](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8208981658). Hạn phản đối: 21:00 ngày 30/12/2026 (giờ Việt Nam).
- [Sửa quyết định 5, 23:33 ngày 30/12/2026](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8227504683), giữ nguyên 1–4 và 6. Đây là `d05_approval_ref` hiện tại. Hạn phản đối ghi trong comment (22:00 cùng ngày) sớm hơn giờ đăng, nên xác nhận của nhóm được ghi ở PR kích hoạt.

| # | Nội dung | Quyết định |
|---|---|---|
| 1 | Prompt `gen_v3` (§3) | Duyệt theo SHA-256. Sửa một chữ thì phải duyệt lại. |
| 2 | Custodian của registry (D-10) | Linh giữ registry, Long vận hành. Linh đăng SHA-256 của registry bằng comment trên #85; Long đối chiếu với comment, không lấy hash từ file hay từ Drive. |
| 3 | Tiêu chí chấp nhận | `min_parsed_ok = 324` trên mẫu số cố định 432 (75%). Abstention có cấu trúc (`answer = null`, parse `OK`) vẫn tính là `OK`. |
| 4 | Ngưỡng riêng cho QA, **kiểm tay** | QA dưới **108/144** (75%, gộp hai model) thì dừng và báo nhóm trước khi chạy B1, B2, P1 trên DEV. Code không tự kiểm ngưỡng này; cách kiểm ở §6. |
| 5 | Output vượt ngân sách trong preflight: bị cắt cụt ở 1.024 token hoặc còn dư dưới 256 token, đếm chung | Tối đa **3/72** cho QA và **7/144** cho U, xét riêng từng preflight, không bù trừ. Vượt giới hạn thì dừng và mang số liệu tới nhóm. Lỗi hạ tầng, cấu hình hoặc bị cắt bất thường: không cho phép ca nào. TEST dùng cùng tỉ lệ 5%. Lý do: [PREFLIGHT_OUTPUT_BUDGET.md](PREFLIGHT_OUTPUT_BUDGET.md). |
| 6 | Thứ tự chạy | Hai run QA trước, hai run U sau. |

`G2_DEV_APPROVAL` ghi link thứ hai, custodian, ngưỡng 324, giới hạn 3 và 7, SHA-256 của prompt và của hai file input. Đổi prompt hoặc input làm phê duyệt mất hiệu lực. Registry phải lặp lại đúng `d05_approval_ref`, custodian, ngưỡng và giới hạn này, nên người vận hành không tự đặt được tiêu chí.

## 2. Input

| `--split` | File | Số câu | `dataset_version` | SHA-256 |
|---|---|---:|---|---|
| `g2-dev-qa` | `data/inputs/g2/qa_inputs_dev.jsonl` | 72 | `g2_qa_dev_592416d9a736` | `592416d9a736b9ef5a80ea160ca196d6ede65f4b36692fa393b055bc18470a03` |
| `g2-dev-u` | `data/inputs/g2/u_inputs_dev.jsonl` | 144 | `g2_u_dev_964fe6613948` | `964fe6613948a98a0c8eb4a9fc9d95ed47b37654a660168c0d03c0e8a36dadf6` |

- Hai file đến từ #83, đã merge (`8ff6b63`). Code và test không cần file có sẵn; khi thiếu file, lệnh dừng với lỗi.
- Kiểm tra trước khi render: SHA-256, schema đóng `schemas/g2_qa_input_schema.json` (trường gold ở bất kỳ mức nào bị từ chối), ID đúng tập và không trùng, `table_id` khớp mã và báo cáo, ô không trùng và không ngoài các năm của bảng, đủ số câu, mọi mã thuộc DEV trong `data/splits/g2_ticker_split.json`. Mã thuộc TEST, mã lạ hay split mâu thuẫn đều bị từ chối.
- `g2-test-qa` và `g2-test-u` có trên CLI nhưng bị khóa (§7). `input_source` của candidate là `qa_inputs`, có sẵn trong `candidate/1.0`; schema candidate không đổi.
- `.gitattributes` đánh dấu `-text` cho hai file. Nếu máy Windows đã checkout chúng trước khi có dòng này thì file bị đổi sang CRLF và hash sai. `git pull` không tự sửa file đã checkout. File pilot `data/inputs/qa_inputs.jsonl` gặp lỗi tương tự, khi đó `tests/test_generation_phase_b.py` fail. Sửa một lần cho mỗi checkout, sau khi đã có `.gitattributes` mới; nội dung trong Git không đổi:

```powershell
$Pinned = 'data/inputs/qa_inputs.jsonl', 'data/inputs/g2/qa_inputs_dev.jsonl', 'data/inputs/g2/u_inputs_dev.jsonl'
Remove-Item -LiteralPath $Pinned
git checkout -- $Pinned
git ls-files --eol -- $Pinned   # cả ba phải là i/lf w/lf attr/-text
```

## 3. Prompt `gen_v3`

`src/generation/prompts/gen_v3.txt`, `sha256:2a80e41654adaeddfdcad2ecd18a1def9f51b2b65b6bb338382fd7573b8e5255`.

| So với `gen_pilot_v2` | Nội dung |
|---|---|
| Bỏ | Câu nêu cách tính chênh lệch, tăng trưởng, tỷ trọng và biên lợi nhuận. |
| Thay | Ví dụ JSON "nợ phải trả / tổng tài sản × 100" thành ví dụ đọc một ô và đổi sang tỷ đồng, với mã giả định `demo_ma_a`. Ví dụ cú pháp tham chiếu ô dùng cùng mã này. |
| Giữ nguyên | Sáu trường JSON, enum `unit`/`scale`, cách đổi nghìn/triệu/tỷ và phần trăm, cú pháp `[item_code\|year]` và các dạng sai, "dùng đúng kỳ", "không bịa số hoặc ô", chống chỉ dẫn nằm trong dữ liệu. |

- **Message người dùng** chỉ có `question_vi` và `visible_context` không kèm `table_id`. ID câu hỏi lộ tập QA hay U. `table_id` cũng gợi ý: bảng U bị bỏ một năm vẫn mang tên `..._2023_2025`. Số năm trong bảng vẫn thấy được vì đó là dữ liệu cần để trả lời.
- `input_hash` vẫn là hash của toàn bộ bản ghi gốc, `messages_hash` là hash của nội dung thật sự gửi đi. Hai hash này nằm trong assignment của manifest.
- `gen_v3` nằm trong `G2_PROMPT_SHA256`, tách khỏi `PILOT_PROMPT_SHA256`. Judge B1 (#78) dùng danh sách pilot để từ chối run D3 trong dataset G2.
- Xem đúng nội dung sẽ gửi, không gọi model: `python -m src.generation.run_generation render --split g2-dev-qa`.
- Có thể thử cú pháp trên **một câu pilot** mà không chạm G2 DEV: `preflight --split pilot --question-id QA_P0016 --prompt-version gen_v3 --num-ctx 24576`. Lệnh này gọi model thật và không cần `G2_DEV_APPROVAL`; kết quả không phải bằng chứng cho G2.

## 4. Preflight

Cấu hình và server như [GENERATION_POLICY](GENERATION_POLICY.md) §4. Dùng cùng máy, cùng biến môi trường cho cả preflight và run. Bốn preflight, mỗi cái chạy đủ mọi câu:

```powershell
# Không gọi model: hash, schema, split và assignment
python -m src.generation.run_generation validate-inputs --split g2-dev-qa
python -m src.generation.run_generation validate-inputs --split g2-dev-u

$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
foreach ($Split in 'g2-dev-qa', 'g2-dev-u') {
  foreach ($Model in @(@('qwen', 'qwen3.5:9b'), @('gemma', 'gemma4:e4b-it-q4_K_M'))) {
    python -m src.generation.run_generation preflight --split $Split --model $Model[1] `
      --run-id "$Stamp-$Split-$($Model[0])" --prompt-version gen_v3 `
      --num-ctx 24576 --max-tokens 1024 --context-scan
    if ($LASTEXITCODE) { throw "Preflight $Split $($Model[0]) không đạt: giữ nguyên bằng chứng và báo nhóm" }
  }
}
```

Mỗi lệnh in `manifest_hash`; đăng bốn `run_id` và `manifest_hash` lên #85 để Linh dựng registry. Theo tốc độ pilot, bốn preflight mất khoảng 3 giờ và bốn run chính thức thêm khoảng 3 giờ. Preflight dùng được khi mã thoát 0, không có `stop_reason`, mọi câu có response, và cả ba check `no_truncation` (từ chối request quá context), `output_budget` (tối đa 3 hoặc 7 output vượt ngân sách, §1 mục 5) và `deterministic_repeat` (lặp lại ra đúng output) đều đạt. Lệnh `preflight` tự kiểm cả ba. Output bị cắt cụt không làm nó dừng sớm: nó chạy hết roster rồi mới đếm, và báo `output_budget_exceptions_exceeded` khi vượt giới hạn. Lỗi hạ tầng vẫn làm preflight hỏng. Bước mở run chính thức đếm lại từ record.

**Chạy lại cả bốn** với `run_id` mới; preflight chạy theo luật cũ không được nhận. Khi đăng hash, báo kèm số output vượt ngân sách và số token dư nhỏ nhất:

```powershell
$Report = python -m src.generation.run_generation verify --namespace preflight --dataset-version <dataset_version> `
  --run-id <run_id> --expected-manifest-hash <manifest_hash> | ConvertFrom-Json
$Left = @($Report.response_checks.runtime.eval_count | ForEach-Object { 1024 - $_ })
@($Left | Where-Object { $_ -lt 256 }).Count   # tối đa 3 (QA) hoặc 7 (U)
($Left | Measure-Object -Minimum).Minimum      # 0 khi có output bị cắt cụt
```

Với mỗi model, preflight QA và U phải cùng cấu hình và cùng host.

So sánh host của G2 theo tên và giá trị của `advertised_parameters`, không theo thứ tự dòng, vì Ollama 0.40.22 đổi thứ tự giữa các lần khởi động ([báo cáo pilot](ISSUE_14_OFFICIAL_PILOT_REPORT.md) §4.2). Manifest vẫn lưu chuỗi gốc. D3 giữ cách so sánh cũ.

## 5. Registry `official_run_registry/3`

Template công khai có version `-template` và để trống phê duyệt, custodian, ngưỡng, giới hạn output và preflight, nên không chạy được. Custodian tạo bản riêng, không commit:

```powershell
$Draft = Get-Content -LiteralPath 'docs\G2_DEV_REGISTRY_TEMPLATE.json' -Encoding utf8 -Raw | ConvertFrom-Json
$Draft.version = 'official_run_registry/3'
$Draft.d05_approval_ref = 'https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8227504683'
$Draft.custodian = 'Linh'
$Draft.acceptance.min_parsed_ok = 324   # hai dòng này giống G2_DEV_APPROVAL
$Draft.acceptance.max_budget_exceptions = [ordered]@{ 'g2-dev-qa' = 3; 'g2-dev-u' = 7 }
$Pin = $Draft.preflights.'g2_qa_dev_592416d9a736'.'qwen3.5:9b'
$Pin.run_id = '<run_id>'; $Pin.manifest_hash = '<sha256:...>'
# ... làm tương tự cho ba preflight còn lại
$Bytes = [Text.UTF8Encoding]::new($false).GetBytes((ConvertTo-Json -InputObject $Draft -Depth 20) + "`n")
$Archive = '<thư mục lưu trữ riêng>\g2-dev-launch-registry.json'
$Stream = [IO.File]::Open($Archive, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)  # không ghi đè
try { $Stream.Write($Bytes, 0, $Bytes.Length) } finally { $Stream.Dispose() }
'sha256:' + (Get-FileHash -Algorithm SHA256 -LiteralPath $Archive).Hash.ToLowerInvariant()
```

Registry khóa prompt, digest hai model, hash split, hash nguồn và assignment của hai tập, tiêu chí chấp nhận và bốn preflight. Bốn ô tập × model đều phải đăng ký trước. Runner kiểm tra toàn bộ trước khi kết nối Ollama. Một registry khởi chạy dùng cho cả bốn run.

## 6. Run chính thức và reconcile

```powershell
$Registry = '<g2-dev-launch-registry.json>'
$RegistryHash = '<sha256 trong comment của Linh trên #85>'
$Lock = Get-Content -LiteralPath $Registry -Encoding utf8 -Raw | ConvertFrom-Json
foreach ($Run in $Lock.runs) {
  $Split = if ($Run.dataset_version -like 'g2_qa_dev_*') { 'g2-dev-qa' } else { 'g2-dev-u' }
  $Pin = $Lock.preflights.($Run.dataset_version).($Run.model_id)
  python -m src.generation.run_generation run --split $Split --model $Run.model_id --run-id $Run.run_id `
    --prompt-version gen_v3 --num-ctx 24576 --max-tokens 1024 `
    --preflight-run-id $Pin.run_id --preflight-manifest-hash $Pin.manifest_hash `
    --registry $Registry --expected-registry-hash $RegistryHash --d05-approval-ref $Lock.d05_approval_ref
  if ($LASTEXITCODE) { throw "Run $($Run.run_id) có lỗi: giữ nguyên bằng chứng và báo nhóm" }
}

python -m src.generation.run_generation verify --namespace official --dataset-version <dataset_version> `
  --run-id <run_id> --expected-manifest-hash <manifest_hash>
```

Registry liệt kê hai run QA trước, nên vòng lặp trên chạy QA trước U.

**Kiểm QA sau hai run QA.** `reconcile` cần đủ bốn run đã đóng băng, nên lúc này chưa có `by_dataset`. Cộng `stats.by_parse_status.OK` của hai run QA từ lệnh `verify`; mẫu số là 144, gồm cả câu lỗi và câu chưa chạy. Dưới 108 thì dừng và báo nhóm. Sau bốn run, đối chiếu lại với `by_dataset.g2-dev-qa.parsed_ok` của `reconcile`.

Sau bốn run, custodian ghi `manifest_hash` và `admission_registry_sha256` (SHA-256 của registry khởi chạy) của từng run vào bản registry mới, lưu trữ và gửi digest của nó:

```powershell
python -m src.generation.run_generation reconcile --registry <g2-dev-final-registry.json> --expected-registry-hash <sha256>
```

- Mẫu số là **432 = (72 + 144) × 2**. Output sai định dạng, lỗi backend, transport hết lượt thử và câu chưa chạy đều ở trong mẫu số; `raw_output` và mọi attempt được giữ.
- `by_dataset` cho `assigned` và `parsed_ok` riêng của QA và U. QA phải đạt ít nhất 108/144 (§1); lệnh không tự kiểm và vẫn trả mã 0 khi QA dưới ngưỡng này. Mỗi phần tử trong `pairs` và `runs` có `dataset_version`.
- Lệnh trả mã 0 khi cả bốn run hoàn tất và `parsed_ok` đạt ngưỡng. Kho `official` phải khớp tuyệt đối với registry.
- Run bị ngắt không mở lại được. Chạy lại cần supersession được duyệt, cùng tập và cùng model ([GENERATION_POLICY](GENERATION_POLICY.md) §7–§8).
- Mã thoát 1 của một run cũng xuất hiện khi chỉ có một câu lỗi HTTP 500. Theo D-06, dừng và báo nhóm trước khi chạy ô tiếp theo.

## 7. TEST: code đã có, cổng đang đóng

`--split g2-test-qa` (96 câu) và `--split g2-test-u` (192 câu) dùng lại nguyên quy trình của §2–§6, với phê duyệt và registry riêng. Hiện mọi lệnh trên hai split này, kể cả `render`, `validate-inputs` và mock, dừng **trước khi mở file TEST**. Có hai khóa độc lập:

| Khóa | Nơi | Hiện tại |
|---|---|---|
| Phê duyệt của nhóm | `G2_TEST_APPROVAL` trong `src/generation/run_generation.py` | `None` |
| SHA-256 của hai file input | `G2_TEST_DATASETS` trong `src/generation/input_builder.py` | `None`, chưa ai tính |

**Điều kiện G3 ([#31](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/issues/31)), phải đạt trước khi mở PR mở cổng:**

| Điều kiện | Nội dung | Trạng thái ngày 01/01/2027 |
|---|---|---|
| 2 | Đọc mù xong các ô bằng chứng TEST. SHA-256 của input TEST chỉ được lấy **sau** bước này, vì đọc mù có thể loại bảng và làm đổi input. | Đạt: 141/141 ô khớp ([#96](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/96)) |
| 4 | B0, B1, B2, P1 và E3-A/B/C chạy xong trên G2 DEV (QA và U), và phương pháp không đổi sau khi xem kết quả DEV: prompt, model, cấu hình, parser, spec, công thức, dung sai, verifier và quy tắc chấm. | **Chưa đạt** |

Nếu phương pháp đổi sau khi xem DEV thì điều kiện 4 chưa đạt: chạy lại DEV bằng phương pháp mới trước.

Mở cổng là một PR riêng, sau khi cả hai điều kiện đạt. PR đó cần quyết định của nhóm về:

1. **SHA-256 của hai file input TEST.** Lấy từ comment của nhóm, không tự tính trong PR.
2. **Ngưỡng chấp nhận** `min_parsed_ok` trên 576 lượt (96 + 192 câu, hai model), và có đặt ngưỡng riêng cho QA hay không.
3. **Giới hạn output vượt ngân sách:** tối đa **4/96** cho mỗi preflight QA và **9/192** cho mỗi preflight U, tức 5% làm tròn xuống như DEV (quyết định 5 sửa đổi). Phê duyệt TEST ghi lại đúng hai số này: `max_budget_exceptions = {"g2-test-qa": 4, "g2-test-u": 9}`.
4. **Custodian** và link tới quyết định (`d05_approval_ref`).

PR đó cũng sửa `test_repository_keeps_the_test_gate_closed`. Hai file TEST đã có `-text` trong `.gitattributes`; checkout cũ trên Windows cần sửa CRLF như §2 trước khi ai đó tính hash. Registry của DEV không dùng được cho TEST và ngược lại. Prompt, model và cấu hình phải giống DEV. Khi chạy verifier trên TEST, `src.verifiers.runner` bắt buộc `--inputs PATH=SHA256`.
