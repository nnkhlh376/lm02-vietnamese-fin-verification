# Sinh candidate G2 DEV: input, prompt v3, registry và lệnh chạy

Trạng thái: **đã duyệt ngày 30/12/2026, quyết định 5 sửa cùng ngày; ghim `num_batch=512` duyệt ngày 01/01/2027 (§4.1); bốn run chính thức đã xong và `reconcile` đạt ngày 02/01/2027 (§6)** · Owner: Long · Custodian: Linh · Chính sách chung: [GENERATION_POLICY.md](GENERATION_POLICY.md) · Template registry: [G2_DEV_REGISTRY_TEMPLATE.json](G2_DEV_REGISTRY_TEMPLATE.json)

Quyết định của nhóm (§1) được ghi vào `G2_DEV_APPROVAL` trong `src/generation/run_generation.py`. Chỉ chạy preflight từ `main` sau khi PR ghim `num_batch` (§4.1) đã merge. Các preflight chạy trước khi có luật output mới hoặc trước khi ghim `num_batch` đều không dùng được cho run chính thức: Qwen × QA ngày 30/12 không đạt theo luật output cũ ([PREFLIGHT_OUTPUT_BUDGET.md](PREFLIGHT_OUTPUT_BUDGET.md) §3); bốn preflight đầu ngày 01/01 chạy khi chưa ghim `num_batch`, và một trong bốn không đạt. Bốn run chính thức dùng bốn preflight chạy lại tối 01/01 với `num_batch=512` (`20270101-215559-g2-dev-*`), cả bốn đều đạt.

## 1. Quyết định đã duyệt

Ba comment của Linh trên #85:
- [Quyết định 1–6, 30/12/2026](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8208981658). Hạn phản đối: 21:00 ngày 30/12/2026 (giờ Việt Nam).
- [Sửa quyết định 5, 23:33 ngày 30/12/2026](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8227504683), giữ nguyên 1–4 và 6. Hạn phản đối ghi trong comment (22:00 cùng ngày) sớm hơn giờ đăng, nên xác nhận của nhóm được ghi ở PR kích hoạt.
- [Ghim `num_batch=512`, 01/01/2027](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8273069577), giữ nguyên mọi quyết định trên và hủy cả bốn preflight ngày 01/01. **Đây là `d05_approval_ref` hiện tại.**

| # | Nội dung | Quyết định |
|---|---|---|
| 1 | Prompt `gen_v3` (§3) | Duyệt theo SHA-256. Sửa một chữ thì phải duyệt lại. |
| 2 | Custodian của registry (D-10) | Linh giữ registry, Long vận hành. Linh đăng SHA-256 của registry bằng comment trên #85; Long đối chiếu với comment, không lấy hash từ file hay từ Drive. |
| 3 | Tiêu chí chấp nhận | `min_parsed_ok = 324` trên mẫu số cố định 432 (75%). Abstention có cấu trúc (`answer = null`, parse `OK`) vẫn tính là `OK`. |
| 4 | Ngưỡng riêng cho QA, **kiểm tay** | QA dưới **108/144** (75%, gộp hai model) thì dừng và báo nhóm trước khi chạy B1, B2, P1 trên DEV. Code không tự kiểm ngưỡng này; cách kiểm ở §6. |
| 5 | Output vượt ngân sách trong preflight: bị cắt cụt ở 1.024 token hoặc còn dư dưới 256 token, đếm chung | Tối đa **3/72** cho QA và **7/144** cho U, xét riêng từng preflight, không bù trừ. Vượt giới hạn thì dừng và mang số liệu tới nhóm. Lỗi hạ tầng, cấu hình hoặc bị cắt bất thường: không cho phép ca nào. TEST dùng cùng tỉ lệ 5%. Lý do: [PREFLIGHT_OUTPUT_BUDGET.md](PREFLIGHT_OUTPUT_BUDGET.md). |
| 6 | Thứ tự chạy | Hai run QA trước, hai run U sau. |

`G2_DEV_APPROVAL` ghi link thứ ba, custodian, ngưỡng 324, giới hạn 3 và 7, SHA-256 của prompt và của hai file input. Đổi prompt hoặc input làm phê duyệt mất hiệu lực. Registry phải lặp lại đúng `d05_approval_ref`, custodian, ngưỡng và giới hạn này, nên người vận hành không tự đặt được tiêu chí.

## 2. Input

| `--split` | File | Số câu | `dataset_version` | SHA-256 |
|---|---|---:|---|---|
| `g2-dev-qa` | `data/inputs/g2/qa_inputs_dev.jsonl` | 72 | `g2_qa_dev_592416d9a736` | `592416d9a736b9ef5a80ea160ca196d6ede65f4b36692fa393b055bc18470a03` |
| `g2-dev-u` | `data/inputs/g2/u_inputs_dev.jsonl` | 144 | `g2_u_dev_964fe6613948` | `964fe6613948a98a0c8eb4a9fc9d95ed47b37654a660168c0d03c0e8a36dadf6` |

- Hai file đến từ #83, đã merge (`8ff6b63`). Code và test không cần file có sẵn; khi thiếu file, lệnh dừng với lỗi.
- Kiểm tra trước khi render: SHA-256, schema đóng `schemas/g2_qa_input_schema.json` (trường gold ở bất kỳ mức nào bị từ chối), ID đúng tập và không trùng, `table_id` khớp mã và báo cáo, ô không trùng và không ngoài các năm của bảng, đủ số câu, mọi mã thuộc DEV trong `data/splits/g2_ticker_split.json`. Mã thuộc TEST, mã lạ hay split mâu thuẫn đều bị từ chối.
- `g2-test-qa` và `g2-test-u` có trên CLI nhưng bị khóa (§7). `input_source` của candidate là `qa_inputs`. Candidate G2 ghi theo `candidate/1.1`: giống `candidate/1.0`, thêm trường bắt buộc `config.num_batch`.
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

Mỗi lệnh in `manifest_hash`; đăng bốn `run_id` và `manifest_hash`, kèm batch thật đọc từ log server (§4.1), lên #85 để Linh dựng registry. Theo tốc độ pilot, bốn preflight mất khoảng 3 giờ và bốn run chính thức thêm khoảng 3 giờ. Preflight dùng được khi mã thoát 0, không có `stop_reason`, mọi câu có response, và cả ba check `no_truncation` (từ chối request quá context), `output_budget` (tối đa 3 hoặc 7 output vượt ngân sách, §1 mục 5) và `deterministic_repeat` (lặp lại ra đúng output) đều đạt. Lệnh `preflight` tự kiểm cả ba. Output bị cắt cụt không làm nó dừng sớm: nó chạy hết roster rồi mới đếm, và báo `output_budget_exceptions_exceeded` khi vượt giới hạn. Lỗi hạ tầng vẫn làm preflight hỏng. Bước mở run chính thức đếm lại từ record.

**Chạy lại cả bốn** với `run_id` mới; preflight chạy theo luật cũ không được nhận. Khi đăng hash, báo kèm số output vượt ngân sách và số token dư nhỏ nhất:

```powershell
$Report = python -m src.generation.run_generation verify --namespace preflight --dataset-version <dataset_version> `
  --run-id <run_id> --expected-manifest-hash <manifest_hash> | ConvertFrom-Json
$Left = @($Report.response_checks.runtime.eval_count | ForEach-Object { 1024 - $_ })
@($Left | Where-Object { $_ -lt 256 }).Count   # tối đa 3 (QA) hoặc 7 (U)
($Left | Measure-Object -Minimum).Minimum      # 0 khi có output bị cắt cụt
```

Với mỗi model, preflight QA và U phải cùng cấu hình và cùng host.

### 4.1. Ghim `num_batch = 512`

**Sự cố.** Bốn preflight ngày 01/01/2027 (commit `8b71618`) có ba cái đạt. Gemma × U (`20270101-042741-g2-dev-u-gemma`) dừng với `deterministic_repeat_failed`: câu `U_Y0001` lặp lại cho cùng đáp án, đơn vị, scale, bằng chứng và biểu thức, nhưng khác `explanation_vi`.

**Nguyên nhân.** Khi request không có `num_batch`, Ollama 0.40.22 tự chọn mỗi lần nạp model. Với context 24.576, nó thử 1.024 rồi hạ xuống 512 nếu ước lượng VRAM trống không đủ (`server/sched.go`, `automaticGenerationBatch`). Theo log server, giá trị này là khác biệt duy nhất trong lệnh khởi động giữa các lần nạp cùng một model; lần đầu của `U_Y0001` dùng 1.024, lần lặp dùng 512. Gemma × U có 61 câu chạy ở 1.024 và 83 câu ở 512. Qwen luôn là 512.

**Chẩn đoán có kiểm soát** (01/01/2027; cùng server, digest, prompt và input; nạp lại model trước mỗi lượt; kết quả không vào cache):

| Câu | Model | Batch thật | Số lượt | Output (SHA-256, 12 ký tự đầu) |
|---|---|---:|---:|---|
| `U_Y0001` | Gemma | 1.024 (3 lượt tự động, 3 lượt ghim) | 6 | `e18675730d54`, giống lần đầu của preflight |
| `U_Y0001` | Gemma | 512 (ghim) | 3 | `02f529feffd6`, giống lần lặp của preflight |
| `U_C0025` | Gemma | 512 / 1.024 (ghim) | 2 / 1 | `fee8bfd03239` / `4171afd737aa` |
| `U_C0001`, `U_C0049`, `U_Y0168` | Gemma | 512 / 1.024 (ghim) | 2 / 1 mỗi câu | Giống nhau ở hai mức batch |
| `U_Y0001` | Qwen | 512 (1 lượt tự động, 2 lượt ghim) | 3 | `f2e325983230`, giống preflight |

- Batch thật đọc từ log server; mọi lượt ghim đều chạy đúng giá trị đã gửi. Số token input giống nhau giữa hai mức, model nằm hết trên GPU, không dùng lại prefix.
- Cùng một mức batch thì output giống từng byte ở mọi lượt lặp. Đổi batch thì 2/5 câu Gemma đổi output.
- Ở `U_C0025`, batch làm đổi cả đáp án (50 và 23,13 phần trăm), không chỉ phần giải thích. Vì vậy trộn hai mức batch trong một run là vấn đề về tính tái lập của kết quả, không chỉ là lỗi của phép kiểm.

**Cách sửa.** Mọi request G2 gửi `num_batch=512` (`G2_NUM_BATCH` trong `run_generation.py`), nên Ollama không tự chọn nữa. Chọn 512 vì Qwen đã luôn chạy ở mức này, và đây là mức Ollama tự hạ về khi thiếu VRAM; không chọn theo độ đúng của đáp án.

- Giá trị nằm trong `identity.config`, nên có mặt trong `config_hash`, cache key, manifest, registry (qua preflight đã ghim) và phép so sánh giữa preflight với run chính thức.
- Preflight thiếu `num_batch` hoặc có giá trị khác bị từ chối khi mở run chính thức, nhưng vẫn đọc được bằng `verify`.
- D3 và judge B1 không đổi: request của chúng không có `num_batch`.

**Phải chạy lại cả bốn preflight,** kể cả ba cái đã đạt: cấu hình đã đổi, và run chính thức phải giống hệt preflight. Mọi tiêu chí giữ nguyên, gồm lặp lại đúng từng byte, giới hạn 3/72 và 7/144, và các ngưỡng 108/144, 324/432.

**Giới hạn.**
- API của Ollama không báo batch thật, nên manifest chỉ ghi giá trị đã yêu cầu. Mở server với file log mới cho mỗi đợt chạy, rồi kiểm giá trị thật trong log đó; lệnh dưới phải chỉ in một nhóm, `-b 512 -ub 512`. Không có dòng nào khớp là **thiếu bằng chứng**, không phải đạt:

```powershell
$Loads = @(Select-String -LiteralPath '<log server>' -Pattern 'msg="starting llama-server"')
$Batch = @($Loads | ForEach-Object { if ($_.Line -match '-b \d+ -ub \d+') { $Matches[0] } else { 'không đọc được' } } | Group-Object -NoElement)
$Batch
if ($Batch.Count -ne 1 -or $Batch[0].Name -ne '-b 512 -ub 512') { throw 'Batch thật sai hoặc thiếu bằng chứng' }
```

  Runner nạp lại model trước mỗi câu, nên mỗi preflight có số lần nạp bằng số câu cộng 2 (phép thử context và lượt lặp lại): 74 với QA, 146 với U; cả đợt là 440. Ít hơn nghĩa là log không đủ hoặc không phải log của server đã chạy. Log server không đưa lên repo.

- Chẩn đoán chỉ có vài câu trên một máy. Nó không chứng minh mọi câu đều lặp lại được; `deterministic_repeat` vẫn là cổng bắt buộc.

So sánh host của G2 theo tên và giá trị của `advertised_parameters`, không theo thứ tự dòng, vì Ollama 0.40.22 đổi thứ tự giữa các lần khởi động ([báo cáo pilot](ISSUE_14_OFFICIAL_PILOT_REPORT.md) §4.2). Manifest vẫn lưu chuỗi gốc. D3 giữ cách so sánh cũ.

## 5. Registry `official_run_registry/3`

Template công khai có version `-template` và để trống phê duyệt, custodian, ngưỡng, giới hạn output và preflight, nên không chạy được. Custodian tạo bản riêng, không commit:

```powershell
$Draft = Get-Content -LiteralPath 'docs\G2_DEV_REGISTRY_TEMPLATE.json' -Encoding utf8 -Raw | ConvertFrom-Json
$Draft.version = 'official_run_registry/3'
$Draft.d05_approval_ref = 'https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8273069577'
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

Code đọc candidate G2 phải có `candidate/1.1`. Notebook B1 đã ghim `COMMIT` `317e3c68913d2f70b1c6fdda3fd0fce21bee7413` trên `main`; commit này có schema đó nên đọc được cả run D3 lẫn run G2. Nếu chỉ điền hash của run G2 thì không cần ghim lại `COMMIT`. Hash vẫn phải qua `verify` và được Linh xác nhận trên #85 rồi mới điền vào notebook ([ISSUE_23_B1.md](ISSUE_23_B1.md) §9). Hai hash QA ([xác nhận](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8308397448)) và hai hash U ([xác nhận](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8311078023)) đã được điền. `reconcile` cả bốn run đã đạt với registry cuối `sha256:cdc94e96d5f652064c3f9edfff73e250e590bb9280bb0cc6fbaefefbb622d952`.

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
