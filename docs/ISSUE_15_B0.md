# Issue #15: B0 accept-all, contract verifier chung và generator batch

## Ngữ nghĩa của B0

B0 là baseline "không kiểm chứng" (PROJECT_CONTEXT §5, *Direct LLM-based TQA*). B0 trả `ACCEPT` cho mọi candidate qua được admission chung. B0 không:
- kiểm đáp án, bằng chứng, program, công thức, kỳ, scope, đơn vị hay scale;
- gọi LLM hay verifier khác;
- đọc input câu hỏi, gold hay nhãn.

Admission và verdict là hai bước tách riêng:
- **Admission** giống hệt B2. `contracts.read_candidate` kiểm record theo schema. Schema là allowlist đóng nên trường gold bị từ chối. Bản ghi `verifier_output/1.0` dùng chung còn cần cache identity của `candidate/1.0`. Record sai cấu trúc báo lỗi và không có output.
- **Verdict**: mọi record đã được nhận đều `ACCEPT`. Kể cả record không có đáp án, abstention có cấu trúc, và parse failure đã lưu (`PARSE_ERROR`, `SCHEMA_INVALID`, `TRUNCATED`, `EMPTY`).

Tỉ lệ ACCEPT của B0 luôn là 100% số candidate được nhận. Đây **không phải** độ chính xác. FAR/FRR của B0 chỉ tính ở evaluator, có nhãn (GOLD_POLICY §6).

## Contract đầu ra

`src/verifiers/b0_accept_all.py` ghi một bản ghi `verifier_output/1.0` cho mỗi candidate được nhận:

| Trường | Giá trị B0 |
|---|---|
| `verifier_id` / `verifier_version` | `B0` / `B0_v1.0` (cố định; không có tham số hay cờ CLI nào đổi được) |
| `candidate_id`, `question_id`, `candidate_cache_key` | Chép từ candidate frozen |
| `verdict`, `reason_codes` | `ACCEPT`, `[]` |
| `check_results` | Cả bảy check `NOT_APPLICABLE`; schema bắt buộc điều này với B0 |
| `scores`, `llm`, `trace` | `[]`, `null`, `[]` |
| `created_at` | Thời điểm UTC |

Mỗi bản ghi được kiểm bằng `contracts.read_verifier_output` với candidate của nó trước khi ghi. Mỗi dòng là JSON chặt (`allow_nan=False`), UTF-8, xuống dòng LF.

## Chạy B0

```
python -m src.verifiers.b0_accept_all --run <run_dir>=sha256:<manifest hash> [--run ...] --out outputs/<thư mục mới>/b0.jsonl
```

Cách lệnh xử lý:
- Mỗi `--run` được nạp bằng `cache.load_frozen_run`, kiểm SHA-256 manifest đã ghim, hash từng file, attempts và số đếm.
- Chỉ nhận **run frozen đầy đủ**, giống điều kiện "clean" của `run_generation reconcile`: run có `stop_reason` khác null hoặc `stats.unattempted` > 0 bị từ chối. Assignment có lỗi backend hoặc transport đã được ghi nhận thì không có candidate và không có bản ghi B0. Vì vậy số output có thể nhỏ hơn `assigned`; B0 không đòi `responses == assigned`.
- Dòng cache sai cấu trúc (null, mảng, chuỗi, số, object thiếu trường định danh) bị `load_frozen_run` từ chối bằng `ValueError`. CLI trả exit 2 và không ghi output.
- `run_b0` tự kiểm từng record bằng `verify_b0` trước khi đọc bất kỳ trường nào, kể cả `candidate_id` dùng để chặn trùng lặp. Vì vậy record thiếu trường bắt buộc luôn ra `ValidationError` và exit 2, không ra `KeyError`, kể cả khi record không đi qua `load_frozen_run`.
- `candidate_id` trùng giữa các run bị từ chối.
- File output phải chưa tồn tại. Toàn bộ bản ghi được serialize trước, rồi ghi vào file tạm `.<tên>.<uuid>.pending` trong cùng thư mục, flush và fsync. Sau đó file được publish bằng `os.link`, giống `RunCache.freeze`: lệnh này thất bại nếu đích đã tồn tại, kể cả khi đích vừa được tạo ngay trước đó. Cuối cùng file tạm bị xóa. Lỗi ở bất kỳ bước nào đều không để lại file output dở dang, và có thể chạy lại với cùng đường dẫn.
- Tóm tắt provenance (run ID, model, manifest hash, số đếm) in ra stdout.

Evaluator đã có B0 trong bộ nhớ (`metrics.py --with-b0`). Kết quả của nó trùng từng bản ghi với file B0 (`tests/test_b0_accept_all.py::test_shared_b0_records_match_evaluator_b0`). Chỉ dùng một trong hai cách. Từ bản này, dùng `--with-b0` cùng lúc với dòng B0 trong `--outputs` sẽ báo lỗi, để B0 không bị đếm hai lần.

## Yêu cầu của Issue #15

| Yêu cầu | Trạng thái |
|---|---|
| B0 luôn ACCEPT | Mới trong nhánh này: `src/verifiers/b0_accept_all.py`, `tests/test_b0_accept_all.py`. |
| Stub Evidence/Period | Đã được thay thế. Check thật `src/verifiers/evidence_check.py` và `src/verifiers/period_check.py` (Period/Scope) vào từ #57 (`02682b2`); orchestrator vào từ #58 (`47fcfd2`). Không tạo stub. |
| Generator batch | Đã có từ #14/#60 (`2d2cc71`). `python -m src.generation.run_generation run --model <tag> --run-id <id> [--split pilot] [--limit N]` đọc tập input, gọi shared model client cho từng assignment, parse output, ghi cache bất biến kèm manifest và giữ attempt của lần gọi lỗi. Lệnh `verify` nạp lại run frozen. Test: `tests/test_generation_phase_a.py`, `tests/test_generation_phase_b.py`, và run mock trong `tests/test_b0_accept_all.py`. |
| Unit test | `tests/test_b0_accept_all.py` (47 test, gồm hồi quy cho publish nguyên tử, run thiếu assignment và dòng cache sai cấu trúc). |

## Giới hạn

- Record `candidate/0.1` bị từ chối vì không có cache key để join `verifier_output/1.0`. B2 adapter cũng làm như vậy.
- Publish bằng `os.link` cần filesystem hỗ trợ hard link (NTFS, ext4…), giống cache của generator.
- Nếu publish đã thành công nhưng không xóa được file tạm (ví dụ Windows báo sharing violation), output vẫn đầy đủ và được giữ, CLI trả exit 0 kèm `warning:` nêu tên file `.pending` còn sót. File này có cùng nội dung với output và có thể xóa tay. Nếu lỗi xảy ra trước khi publish thì không có output, và lỗi gốc được báo.
- Manifest và dòng cache sai cấu trúc ở mức trên cùng (thiếu trường bắt buộc, `question_id` hay tên preflight check không phải chuỗi, `passed` không phải boolean) bị từ chối bằng `ValueError`. Kiểu của các trường manifest mà loader dùng cũng được kiểm: `manifest_version`, `namespace`, `files`, `assigned_inputs`, `dataset`, `identity.config.retry_limit` (số nguyên), và `preflight_checks` (object với giá trị boolean thật; `1` không được coi là `true`). Các trường chỉ dùng để so sánh bằng (`stats`, `outcomes`, các hash) không cần kiểm kiểu riêng, vì giá trị sai kiểu sẽ không khớp và bị từ chối bằng `ValueError`.
- Phương pháp tính score và cách xử lý verifier output lỗi vẫn chờ #23. B0 không ghi score.
