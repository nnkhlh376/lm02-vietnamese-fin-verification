# Sinh candidate G2 DEV: input, prompt v3, registry và lệnh chạy

Trạng thái: **code sẵn sàng để review, chưa được phép chạy** · Owner: Long · Chính sách chung: [GENERATION_POLICY.md](GENERATION_POLICY.md) · Template registry: [G2_DEV_REGISTRY_TEMPLATE.json](G2_DEV_REGISTRY_TEMPLATE.json)

Chưa có preflight hay inference nào trên G2 DEV. Mọi lệnh gọi model thật với split G2 bị từ chối cho tới khi quyết định của nhóm (§1) được ghi vào `G2_DEV_APPROVAL` trong `src/generation/run_generation.py` qua một commit đã review.

## 1. Quyết định đang chờ Linh

| # | Cần quyết định | Đề xuất |
|---|---|---|
| 1 | Duyệt nội dung `gen_v3` và SHA-256 (§3). | Duyệt như trong PR; mọi sửa đổi chữ tạo hash mới và phải duyệt lại. |
| 2 | Custodian của registry (D-10). Ngoại lệ tự lưu giữ chỉ áp dụng cho pilot. | Linh giữ registry và gửi SHA-256 qua kênh riêng. |
| 3 | Tiêu chí chấp nhận: `min_parsed_ok` trên mẫu số cố định 432. | 324 (75%, cùng tỷ lệ 30/40 của D-06). QA và U báo cáo riêng. |
| 4 | Xử lý khi preflight có output bị cắt cụt ở 1.024 token hoặc còn dư dưới 256 token. | Giữ luật D3: preflight đó không dùng được, dừng và mang số liệu tới nhóm. |
| 5 | Merge #83 (input DEV và split v1.1). | Cần trước preflight. Với split v1.0 hiện ở `main`, code từ chối các mã HCC, CAG, NAP. |

Khi đã có quyết định, một PR nhỏ thay `G2_DEV_APPROVAL = None` bằng:

```python
G2_DEV_APPROVAL = {
    "d05_approval_ref": "<link comment duyệt>",
    "custodian": "<người giữ registry>",
    "min_parsed_ok": 324,  # số được duyệt
    "prompt_hash": "sha256:2a80e41654adaeddfdcad2ecd18a1def9f51b2b65b6bb338382fd7573b8e5255",
    "source_sha256": {
        "g2-dev-qa": "sha256:592416d9a736b9ef5a80ea160ca196d6ede65f4b36692fa393b055bc18470a03",
        "g2-dev-u": "sha256:964fe6613948a98a0c8eb4a9fc9d95ed47b37654a660168c0d03c0e8a36dadf6",
    },
}
```

Đổi prompt hoặc input sau khi duyệt làm phê duyệt mất hiệu lực. Registry phải lặp lại đúng `d05_approval_ref`, custodian và ngưỡng này, nên người vận hành không tự đặt được tiêu chí.

## 2. Input

| `--split` | File | Số câu | `dataset_version` | SHA-256 |
|---|---|---:|---|---|
| `g2-dev-qa` | `data/inputs/g2/qa_inputs_dev.jsonl` | 72 | `g2_qa_dev_592416d9a736` | `592416d9a736b9ef5a80ea160ca196d6ede65f4b36692fa393b055bc18470a03` |
| `g2-dev-u` | `data/inputs/g2/u_inputs_dev.jsonl` | 144 | `g2_u_dev_964fe6613948` | `964fe6613948a98a0c8eb4a9fc9d95ed47b37654a660168c0d03c0e8a36dadf6` |

- Hai file đến từ #83 (head `98ee55b`). Code và test không cần file có sẵn; khi thiếu file, lệnh dừng với lỗi.
- Kiểm tra trước khi render: SHA-256, schema đóng `schemas/g2_qa_input_schema.json` (trường gold ở bất kỳ mức nào bị từ chối), ID đúng tập và không trùng, `table_id` khớp mã và báo cáo, ô không trùng và không ngoài các năm của bảng, đủ số câu, mọi mã thuộc DEV trong `data/splits/g2_ticker_split.json`. Mã thuộc TEST, mã lạ hay split mâu thuẫn đều bị từ chối.
- Không có lựa chọn TEST trên CLI. `input_source` của candidate là `qa_inputs`, có sẵn trong `candidate/1.0`; schema candidate không đổi.
- `.gitattributes` đánh dấu `-text` cho hai file. Nếu máy Windows đã checkout chúng trước khi có dòng này thì file bị đổi sang CRLF và hash sai. Sửa một lần:

```powershell
Remove-Item data\inputs\g2\qa_inputs_dev.jsonl, data\inputs\g2\u_inputs_dev.jsonl
git checkout -- data/inputs/g2/qa_inputs_dev.jsonl data/inputs/g2/u_inputs_dev.jsonl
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

Mỗi lệnh in `manifest_hash`; ghi lại cả bốn. Theo tốc độ pilot, bốn preflight mất khoảng 3 giờ và bốn run chính thức thêm khoảng 3 giờ. Preflight dùng được khi không có `stop_reason`, mọi câu có response, còn dư ≥ 256 token output, từ chối request quá context và lặp lại ra đúng output. Với mỗi model, preflight QA và U phải cùng cấu hình và cùng host.

So sánh host của G2 theo tên và giá trị của `advertised_parameters`, không theo thứ tự dòng, vì Ollama 0.40.22 đổi thứ tự giữa các lần khởi động ([báo cáo pilot](ISSUE_14_OFFICIAL_PILOT_REPORT.md) §4.2). Manifest vẫn lưu chuỗi gốc. D3 giữ cách so sánh cũ.

## 5. Registry `official_run_registry/3`

Template công khai có version `-template` và để trống phê duyệt, custodian, ngưỡng và preflight, nên không chạy được. Custodian tạo bản riêng, không commit:

```powershell
$Draft = Get-Content -LiteralPath 'docs\G2_DEV_REGISTRY_TEMPLATE.json' -Encoding utf8 -Raw | ConvertFrom-Json
$Draft.version = 'official_run_registry/3'
$Draft.d05_approval_ref = '<giống G2_DEV_APPROVAL>'
$Draft.custodian = '<giống G2_DEV_APPROVAL>'
$Draft.acceptance.min_parsed_ok = 324   # giống G2_DEV_APPROVAL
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
$RegistryHash = '<sha256 nhận từ custodian>'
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

Sau bốn run, custodian ghi `manifest_hash` và `admission_registry_sha256` (SHA-256 của registry khởi chạy) của từng run vào bản registry mới, lưu trữ và gửi digest của nó:

```powershell
python -m src.generation.run_generation reconcile --registry <g2-dev-final-registry.json> --expected-registry-hash <sha256>
```

- Mẫu số là **432 = (72 + 144) × 2**. Output sai định dạng, lỗi backend, transport hết lượt thử và câu chưa chạy đều ở trong mẫu số; `raw_output` và mọi attempt được giữ.
- `by_dataset` cho `assigned` và `parsed_ok` riêng của QA và U. Mỗi phần tử trong `pairs` và `runs` có `dataset_version`.
- Lệnh trả mã 0 khi cả bốn run hoàn tất và `parsed_ok` đạt ngưỡng. Kho `official` phải khớp tuyệt đối với registry.
- Run bị ngắt không mở lại được. Chạy lại cần supersession được duyệt, cùng tập và cùng model ([GENERATION_POLICY](GENERATION_POLICY.md) §7–§8).
- Mã thoát 1 của một run cũng xuất hiện khi chỉ có một câu lỗi HTTP 500. Theo D-06, dừng và báo nhóm trước khi chạy ô tiếp theo.
