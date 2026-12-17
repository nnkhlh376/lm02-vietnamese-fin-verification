# data/: layout và quyền truy cập

Theo PROJECT_CONTEXT mục 4–5 và kế hoạch v7 mục 3.3. Tên file trong bảng là contract của v7;
schema chi tiết của từng file do owner tương ứng chốt.

| Thư mục | Nội dung | Bên ghi | Bên được đọc | Commit? |
|---|---|---|---|---|
| `raw/` | Snapshot nguồn A, PDF tải về | Nhân | `src/data/` | **Không** (license, dung lượng; đã gitignore) |
| `cache/` | Cache cục bộ, output tạm | mọi người | — | **Không** (đã gitignore) |
| `audit/` | Audit D2/D4 | Nhân | mọi người | Có |
| `inputs/` | `qa_inputs.jsonl`: chỉ `question_id`, `question_vi` và visible table context; `u_inputs.jsonl`: cùng dạng cho tập U (bảng đã bỏ bằng chứng) | Nhân | **generator, B1, B2, P1**, evaluator | Có |
| `gold/` | `qa_gold.jsonl`, `u_stress.jsonl`: đáp án, công thức, bằng chứng chuẩn; `pilot_tables.jsonl`, `pilot_report.json`: bảng logic đã dựng + QC | Nhân | **chỉ evaluator / audit** | Có (sau khi duyệt) |
| `inputs/g2/`, `gold/g2/` | G2 (issue #20): như trên cho 120 QA `QA_G…`, thêm `tables_verified.jsonl` và phiếu kiểm PDF; xem `docs/G2_PDF_SPOTCHECK.md` | Nhân | như `inputs/`, `gold/` | Có (sau khi duyệt) |
| `labels/` | `labels.jsonl`: verdict chuẩn, loại lỗi, reviewer | Trang | **chỉ evaluator / audit** | Có (sau khi duyệt) |

Quy tắc:

- File `*.parquet` và `*.pdf` ở **bất kỳ đâu trong `data/`** đều bị gitignore (dữ liệu thô), **trừ `data/audit/`**
  (artifact audit đã duyệt). Fixture nhỏ tự tạo để test đặt ở `tests/fixtures/`.
- Git cho phép theo dõi một file **không** có nghĩa là được phép commit: nội dung bị hạn chế license
  (snapshot nguồn, PDF BCTC tải về) không được commit ở bất kỳ đâu, kể cả `data/audit/`.

- Generator (`src/generation/`) và verifier (`src/verifiers/`) **chỉ đọc `inputs/`**, không đọc
  `gold/` hay `labels/`, không import code evaluator. CI và `tests/test_generation_isolation.py` kiểm tra.
- Vị trí và cache key của `candidates.jsonl` chốt ở issue #14; schema nháp ở
  `schemas/candidate_schema.json`. Candidate mock (`config.provider = "mock"`) lưu tách khỏi
  candidate tự nhiên.
- Không dùng TEST để chỉnh prompt, công thức, ngưỡng hay policy.
