# G2: ≥100 QA gold, identity checks, PDF spot-check (issue #20)

Owner: Nhân · Script: `src/data/g2_gold.py` · Test: `tests/test_g2_gold.py`

## 1. Chạy

```bash
# B1. Sinh bảng, QA, identity checks, phiếu kiểm PDF (20 DN × 2 bảng × 3 câu = 120 QA)
python -m src.data.g2_gold build --parquet-dir data/raw/source_a

# B2. Điền phiếu (mục 2), lưu thành data/gold/g2/pdf_spotcheck_done.csv, rồi áp kết quả
python -m src.data.g2_gold apply-pdf --parquet-dir data/raw/source_a \
    --checks data/gold/g2/pdf_spotcheck_done.csv
```

`apply-pdf` dựng lại y hệt bước `build` rồi mới áp phiếu, nên chạy lại bao nhiêu lần cũng cùng kết quả.
Nếu phiếu có dòng nhập sai, `apply-pdf` in danh sách `problems`, trả mã thoát 1 và **không ghi file nào**: sửa phiếu rồi chạy lại.

Đầu ra (`data/gold/g2/`, `data/inputs/g2/`):

| File | Nội dung | Ai đọc |
|---|---|---|
| `inputs/g2/qa_inputs.jsonl` | câu hỏi + bảng nhìn thấy | generator, B1, B2, P1 |
| `gold/g2/qa_gold.jsonl` | đáp án, công thức, bằng chứng, `verification_level` | evaluator |
| `gold/g2/tables_verified.jsonl` | bảng nhiều năm, `identity_checks`, `sample_pdf_checks`, `pdf_refs_by_year`, `corrections`, `status` | evaluator, audit |
| `gold/g2/pdf_spotcheck_todo.csv` | phiếu kiểm PDF trống | reviewer |
| `gold/g2/g2_report.json`, `pdf_spotcheck_report.json`, `qa_dropped.jsonl` | tóm tắt, QA bị loại | mọi người |

**Trạng thái phiếu và gold (26/12/2026, split v1.1, 31 DN):** đủ 270 ô, 264 khớp, 6 lệch (đều của CAP). Còn 168 QA (DEV 72, TEST 96) và 336 ca U.
Số PDF của cả DEV và TEST do Claude đọc từ báo cáo tải về (cột `checked_by`), **chưa có người kiểm lại**.
Các ô TEST đã được đọc mù lại bằng GPT-6.2 Sol (01/01/2027, #31): 141/141 khớp; xem `pdf_blindread_report.json` và dataset card mục 7.
Loại 6 bảng: CAP (niên độ 30/9 so với số nguồn A theo năm dương lịch), BKC và VFG (đổi giữa BCTC riêng và hợp nhất).
Repo công khai nên gold TEST không commit: repo chỉ có `qa_gold_dev.jsonl`, `u_stress_dev.jsonl` và SHA-256 của bản đầy đủ + phần TEST
trong `test_gold_sha256.json`; `pdf_spotcheck_done.csv` để trống cột `used_by_qa` ở dòng TEST vì cột này chỉ ra ô đáp án (`apply-pdf` không dùng cột đó).

Bộ pilot 20 QA (`data/gold/qa_gold.jsonl`, mã `QA_P…`) giữ nguyên; G2 dùng mã `QA_G…`, version `gold_g2/0.1`.
10 DN pilot nằm trong 20 DN của G2 (cùng seed).

**Split DEV/TEST** (chốt 18/12, review #70): theo mã công ty trong `data/splits/g2_ticker_split.json`,
10 DN pilot = DEV, 10 DN còn lại = TEST (60/60 câu trước khi áp phiếu PDF). File này commit **trước**
khi chạy `apply-pdf`; `build` và `apply-pdf` đọc nó (`--splits`), báo `split_counts` theo phép tính, và dừng
nếu không thấy file, có mã G2 không nằm trong file, hoặc mã nằm ở cả hai split. Muốn chạy không chia thì phải ghi rõ `--splits none`. Không chạy model nào trên TEST trước khi chốt.
Tập U (`build_u_stress.py --qa-gold data/gold/g2/qa_gold.jsonl --tables data/gold/g2/tables_verified.jsonl`)
dựng lại **sau** `apply-pdf` và nhận split từ câu QA gốc.

## 2. Điền phiếu kiểm PDF

Mỗi bảng có ít nhất 3 ô và **mọi** ô bằng chứng của QA (cột `used_by_qa`), nên vài bảng có 6 ô: TEST cần kiểm 100% ô bằng chứng (kế hoạch v7 mục 3.1). `split-inputs` / `apply-pdf` ghi thêm `qa_inputs_dev.jsonl`, `qa_inputs_test.jsonl`; với U: `python -m src.data.g2_gold split-inputs --inputs data/inputs/g2/u_inputs.jsonl --gold data/gold/g2/u_stress.jsonl`. `pdf_line_hint` là mã số dòng
trên mẫu TT200 (B01-DN, B02-DN). Các chỉ tiêu trong phiếu có dấu giống PDF (không thuộc nhóm `FLIPPED` của D4).

| Cột | Cách điền |
|---|---|
| `pdf_value_as_printed` | chép đúng số tiền in, ví dụ `1.234.567.890` hoặc `(12.345)`. Dấu chấm/phẩy trước đúng 3 chữ số là phân cách nghìn (`1.250` = 1250), nên cột này chỉ dùng cho số tiền, không dùng cho số thập phân |
| `pdf_unit` | `VND`, `nghìn`, `triệu` hoặc `tỷ` (đơn vị ghi ở đầu bảng) |
| `pdf_label` | nhãn dòng trên PDF |
| `scope` | `consolidated` (hợp nhất) hoặc `separate` (riêng); chữ hoa cũng được, khi ghi ra luôn đổi về chữ thường như `question_spec_schema` / P1. Mọi ô của một bảng phải cùng scope |
| `fiscal_year_end` | ngày kết thúc năm tài chính, ví dụ `31/12/2024` |
| `report_year`, `report_type` | năm của báo cáo dùng để đọc số; loại: `audited`, `reviewed`, `restated`… Nên đọc số năm Y ở cột năm nay của BCTC năm Y |
| `pdf_url`, `page` | link PDF và số trang (bắt buộc) |
| `checked_by`, `checked_at` | người kiểm, ngày kiểm (bắt buộc `checked_by`) |
| `resolution` | để trống nếu khớp. Nếu lệch: `FIX_FROM_PDF` (sửa theo PDF, tính lại đáp án), `ACCEPT_EXPLAINED` (giữ số A, có lý do), `EXCLUDE_TABLE` (loại bảng) |
| `note` | bắt buộc khi `FIX_FROM_PDF` hoặc `ACCEPT_EXPLAINED` |

Dòng chưa điền `pdf_value_as_printed` coi là chưa kiểm.

## 3. Quy tắc

- Khớp: lệch ≤ 1 đơn vị in hoặc ≤ 0,05%.
- Lệch mà `resolution` trống hoặc `EXCLUDE_TABLE` → bảng `EXCLUDED`, mọi QA của bảng bị loại (`qa_dropped.jsonl`).
- Scope khác nhau giữa các ô, hoặc ngày kết thúc năm tài chính đổi giữa các năm → bảng `EXCLUDED`.
- Bảng giữ lại, có ≥3 ô khớp → `verification_level = PDF_SPOT_CHECKED`; scope lấy từ phiếu.
- QA mà mọi ô bằng chứng đều được kiểm và khớp → `PDF_VERIFIED_EVIDENCE`.
- Identity checks (dấu theo D4: chi phí lưu âm): `IS_GROSS`, `IS_OPER`, `IS_PBT`, `IS_PAT`, `BS_ASSETS`,
  `BS_BALANCE`, `BS_SOURCES`, `BS_LIAB`; mỗi năm `PASS`/`FAIL`/`NOT_APPLICABLE` (thiếu dòng), dung sai 0,1%.
- Khớp đẳng thức hay khớp 3–5 ô **không** chứng minh cả bảng đúng (PROJECT_CONTEXT mục 3.4).

## 4. Dựng lại gold TEST trên máy (để chấm điểm)

Repo không có đáp án TEST, chỉ có hash trong `data/gold/g2/test_gold_sha256.json`.
Ai có snapshot nguồn A (`data/raw/source_a`, cùng SHA với D2) đều dựng lại được đúng từng byte từ các file đã commit:

```bash
# 1. QA gold đầy đủ (DEV + TEST); ghi đè data/gold/g2/, nên chạy trên bản clone sạch
python -m src.data.g2_gold apply-pdf --parquet-dir data/raw/source_a \
    --checks data/gold/g2/pdf_spotcheck_done.csv

# 2. Tập U từ gold vừa dựng (ghi vào data/cache/g2_test/, thư mục đã gitignore)
python -m src.data.build_u_stress --qa-gold data/gold/g2/qa_gold.jsonl \
    --tables data/gold/g2/tables_verified.jsonl --out-dir data/cache/g2_test/u

# 3. Tách phần TEST và so hash với file đã commit
python - <<'PY'
import hashlib, json
want = json.load(open("data/gold/g2/test_gold_sha256.json"))
for src, name in [("data/gold/g2/qa_gold.jsonl", "qa_gold_test.jsonl"),
                  ("data/cache/g2_test/u/gold/u_stress.jsonl", "u_stress_test.jsonl")]:
    lines = open(src, encoding="utf-8", newline="").readlines()
    full = "".join(lines).encode()
    test = [l for l in lines if json.loads(l)["split"] == "TEST"]
    open(f"data/cache/g2_test/{name}", "w", encoding="utf-8", newline="\n").writelines(test)
    got = hashlib.sha256("".join(test).encode()).hexdigest()
    full_name = src.rsplit("/", 1)[1]
    print(name, len(test), "OK" if got == want[name]["sha256"] else "SAI",
          "| full", "OK" if hashlib.sha256(full).hexdigest() == want[full_name]["sha256"] else "SAI")
PY
```

Kết quả đúng là `qa_gold_test.jsonl 96 OK | full OK` và `u_stress_test.jsonl 192 OK | full OK`; hai file TEST nằm ở `data/cache/g2_test/` (đã gitignore, chạy được cả trên Windows).
Nếu ra `SAI`, kiểm lại SHA của snapshot và lưu ý phải giữ đúng xuống dòng LF (git trên Windows với `core.autocrlf=true` có thể đổi file).
`data/gold/g2/qa_gold.jsonl` (có đáp án TEST) đã nằm trong `.gitignore` nên không lỡ commit được.
Bước 1 cũng sửa `split_file.path` trong `pdf_spotcheck_report.json` thành đường dẫn trên máy; đừng commit thay đổi đó.
Đã thử 26/12/2026 trên commit `f6ab925`: cả bốn hash khớp.
