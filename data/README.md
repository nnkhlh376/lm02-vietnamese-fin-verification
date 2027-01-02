# data/: layout và quyền truy cập

Theo PROJECT_CONTEXT mục 4–5 và kế hoạch v7 mục 3.3. Tên file trong bảng là contract của v7;
schema chi tiết của từng file do owner tương ứng chốt.

| Thư mục | Nội dung | Bên ghi | Bên được đọc | Commit? |
|---|---|---|---|---|
| `raw/` | Snapshot nguồn A, PDF tải về | Nhân | `src/data/` | **Không** (license, dung lượng; đã gitignore) |
| `cache/` | Cache cục bộ, output tạm | mọi người | — | **Không** (đã gitignore) |
| `audit/` | Audit D2/D4 | Nhân | mọi người | Có |
| `inputs/` | `qa_inputs.jsonl`: chỉ `question_id`, `question_vi` và visible table context; `u_inputs.jsonl`: cùng dạng cho tập U (bảng đã bỏ bằng chứng) | Nhân | **generator, B1, B2, P1**, evaluator | Có |
| `gold/` | `qa_gold.jsonl`, `u_stress.jsonl`: đáp án, công thức, bằng chứng chuẩn; `pilot_tables.jsonl`, `pilot_report.json`: bảng logic đã dựng + QC; `u_report.json`: tóm tắt tập U | Nhân | **chỉ evaluator / audit** | Có (sau khi duyệt) |
| `inputs/g2/`, `gold/g2/` | G2 (issue #20): như trên cho 168 QA `QA_G…` (DEV 72, TEST 96; split v1.1), thêm `tables_verified.jsonl` và phiếu kiểm PDF; xem `docs/G2_PDF_SPOTCHECK.md` | Nhân | như `inputs/`, `gold/` | Có (sau khi duyệt) |
| `labels/` | `labels.jsonl`: verdict chuẩn, loại lỗi, reviewer | Trang | **chỉ evaluator / audit** | Có (sau khi duyệt) |

Quy tắc:

- File `*.parquet` và `*.pdf` ở **bất kỳ đâu trong `data/`** đều bị gitignore (dữ liệu thô), **trừ `data/audit/`**
  (artifact audit đã duyệt). Fixture nhỏ tự tạo để test đặt ở `tests/fixtures/`.
- Git cho phép theo dõi một file **không** có nghĩa là được phép commit: nội dung bị hạn chế license
  (snapshot nguồn, PDF BCTC tải về) không được commit ở bất kỳ đâu, kể cả `data/audit/`.
- Tải lại snapshot nguồn A vào `raw/`: `python -m src.data.audit_d2 --download` (mặc định vào
  `data/raw/source_a`). Lệnh này cần thêm `pip install huggingface_hub`, không có trong `requirements.txt`.

- Generator (`src/generation/`) và verifier (`src/verifiers/`) **chỉ đọc `inputs/`**, không đọc
  `gold/` hay `labels/`, không import code evaluator. CI và `tests/test_generation_isolation.py` kiểm tra.
- Vị trí và cache key của `candidates.jsonl` chốt ở issue #14; schema nháp ở
  `schemas/candidate_schema.json`. Candidate mock (`config.provider = "mock"`) lưu tách khỏi
  candidate tự nhiên.
- Không dùng TEST để chỉnh prompt, công thức, ngưỡng hay policy.

## Tập U (issue #21)

`python -m src.data.build_u_stress` đọc `gold/qa_gold.jsonl` + `gold/pilot_tables.jsonl` và ghi lại
`inputs/u_inputs.jsonl`, `gold/u_stress.jsonl`, `gold/u_report.json`. Chạy **sau** `generate_gold_qa.py`
(script đó vẫn ghi 5 ca U pilot cũ; bước này thay chúng). Với bộ G2 của #20: thêm
`--qa-gold <qa_gold G2 đầy đủ> --tables data/gold/g2/tables_verified.jsonl --out-dir <thư mục>`. Repo chỉ có gold DEV (`data/gold/g2/qa_gold_dev.jsonl`); gold TEST không commit, chỉ có SHA-256 ở `data/gold/g2/test_gold_sha256.json`. Mỗi câu QA cho tối đa 2 ca:

- `cell` (`U_C…`): bỏ một ô toán hạng và mọi ô cho phép suy ra lại nó qua đẳng thức trong bảng;
  các năm khác và chỉ tiêu khác vẫn hiện.
- `year` (`U_Y…`): bỏ cả năm chứa ô toán hạng.

`context_removed.rows_removed` liệt kê ô đã bỏ (hoặc `ALL_ITEMS`); `remaining_sources_checked` ghi các
kiểm tra đã chạy. Ca có cờ `near_value_cells = REVIEW` cần người xem ô gần giá trị có phải chỉ tiêu
tương đương không.
