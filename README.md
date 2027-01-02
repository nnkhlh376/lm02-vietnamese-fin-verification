# LM02: Kiểm chứng câu trả lời số trên báo cáo tài chính tiếng Việt

Hệ thống nhận một câu hỏi tiếng Việt, một bảng báo cáo tài chính và câu trả lời của một LLM, rồi quyết định `ACCEPT`, `REJECT` hoặc `ABSTAIN` kèm lý do ở mức từng ô.

Nhóm so sánh bốn verifier trên cùng một tập câu trả lời đã đóng băng của hai LLM (Qwen3.5 9B và Gemma 4 E4B):

| Verifier | Cách làm |
|---|---|
| B0 | Chấp nhận mọi câu trả lời |
| B1 | LLM judge (`gpt-oss:20b`) đọc câu hỏi, bảng và câu trả lời |
| B2 | Tính lại chương trình của câu trả lời, chỉ kiểm phép tính |
| P1 | Đề xuất: kiểm bằng chứng, kỳ, công thức, phép tính và đơn vị theo ô |

**Trạng thái (01/01/2027):** mới có kết quả trên pilot 40 candidate ([EVAL_PILOT_D3.md](docs/EVAL_PILOT_D3.md)). Lượt chính thức trên DEV và TEST chưa chạy.

## Cài đặt

Python 3.11 trở lên, chạy mọi lệnh ở gốc repo:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest
```

Kiểm nhanh, không cần GPU, model hay mạng (khoảng 10 giây):

```bash
python -m pytest -q tests/test_e4.py
```

Test này đi hết pipeline trên dữ liệu giả định: candidate đóng băng → B0, B1 (mock), B2, P1 → gán nhãn → E1 → E4. Chạy toàn bộ test bằng `python -m pytest -q`.

Chỉ cần model khi sinh candidate (Ollama 0.40.22, GPU 12 GB) hoặc chạy B1 (GPU từ 16 GB, trên Colab).

## Thư mục

| Đường dẫn | Nội dung |
|---|---|
| `src/data/` | Dựng câu hỏi, gold và tập U từ bảng nguồn |
| `src/generation/` | Gọi LLM, đọc câu trả lời, đóng băng candidate |
| `src/verifiers/` | B0, B1, B2, P1 và runner chạy chúng |
| `src/eval/` | Gán nhãn, audit, E1 (`metrics`), khoảng tin cậy (`bootstrap`), E4 (`e4`) |
| `schemas/` | JSON Schema của các file trao đổi |
| `data/` | Input, gold, nhãn, split; quyền truy cập ở [data/README.md](data/README.md) |
| `notebooks/` | Chạy B1 trên Colab |
| `docs/` | Chính sách và báo cáo từng phần |
| `paper/` | Bản LaTeX của báo cáo |

## Tái lập kết quả từ candidate đã đóng băng

Các bước dưới đây chạy offline và không gọi LLM. Candidate và output B1 không nằm trong Git; xin link Drive của nhóm, và lấy SHA-256 của từng `MANIFEST.json` từ registry đã công bố. Lệnh dừng nếu file khác hash.

```bash
# DEV có bốn run: QA và U, mỗi tập hai model. Mọi bước nhận cả bốn (GOLD_POLICY mục 6.1, điểm 5)
C=data/cache/candidates/official
RUNS=(--run "$C/g2_qa_dev_592416d9a736/<qa-qwen>=sha256:<hash>"  --run "$C/g2_qa_dev_592416d9a736/<qa-gemma>=sha256:<hash>"
      --run "$C/g2_u_dev_964fe6613948/<u-qwen>=sha256:<hash>"    --run "$C/g2_u_dev_964fe6613948/<u-gemma>=sha256:<hash>")
GOLD=(--gold data/gold/g2/qa_gold_dev.jsonl --u-stress data/gold/g2/u_stress_dev.jsonl)

# 1. B0, B2, P1 và ba ablation của P1; nhập kèm output B1 (mỗi --b1 là một export, cần phủ đủ bốn run)
python -m src.verifiers.runner "${RUNS[@]}" --split DEV --out outputs/dev \
    --inputs data/inputs/g2/qa_inputs_dev.jsonl --inputs data/inputs/g2/u_inputs_dev.jsonl \
    --b1 "<B1-qa>/verifier_outputs.export.json=sha256:<hash>" --b1 "<B1-u>/verifier_outputs.export.json=sha256:<hash>"

# 2. Gán nhãn. Ca REVIEW_REQUIRED và mẫu audit phải có người xem (docs/GOLD_POLICY.md mục 4)
python -m src.eval.auto_label "${RUNS[@]}" "${GOLD[@]}" --tables data/gold/g2/tables_verified.jsonl \
    --inputs data/inputs/g2/qa_inputs_dev.jsonl --u-inputs data/inputs/g2/u_inputs_dev.jsonl \
    --out outputs/labels_auto.jsonl

# 3. E1 và E3: metric theo candidate, rồi khoảng tin cậy
B1=(outputs/dev/B1/*/verifier_outputs.jsonl)
python -m src.eval.metrics "${RUNS[@]}" "${GOLD[@]}" --labels <nhãn đã audit> \
    --outputs outputs/dev/{B0,B2,P1,P1-E3A,P1-E3B,P1-E3C}.jsonl "${B1[@]}" \
    --out-json outputs/e1.json --out-md outputs/e1.md
python -m src.eval.bootstrap "${RUNS[@]}" --gold data/gold/g2/qa_gold_dev.jsonl --labels <nhãn đã audit> \
    --outputs outputs/dev/{B0,B2,P1}.jsonl "${B1[@]}" --out-json outputs/ci.json --out-md outputs/ci.md

# 4. E4: hỏi đáp đầu cuối, theo câu hỏi
python -m src.eval.e4 "${RUNS[@]}" "${GOLD[@]}" --labels <nhãn đã audit> \
    --outputs outputs/dev/{B0,B2,P1}.jsonl "${B1[@]}" \
    --out-json outputs/e4.json --out-md outputs/e4.md
```

- Các lệnh trên dùng cú pháp Bash (Windows: Git Bash).
- Ba file export của B1 phải để cùng thư mục, giữ nguyên tên.
- `created_at` trong output của verifier là giờ chạy, nên hash của các file này khác nhau giữa hai lần chạy; verdict thì phải giống. File JSON và Markdown của E4 giống nhau từng byte nếu các file đầu vào giống nhau.

Chạy lại từ đầu, gồm cả gọi LLM: [G2_DEV_GENERATION.md](docs/G2_DEV_GENERATION.md) cho candidate và [ISSUE_23_B1.md](docs/ISSUE_23_B1.md) mục 9 cho B1. Kết quả LLM có thể khác khi đổi GPU, driver hoặc phiên bản Ollama.

## E4 đếm gì

Mỗi câu hỏi được giao cho mỗi model tính đúng một lần. N đọc từ manifest, nên giống nhau cho mọi verifier. Mỗi câu rơi vào đúng một ô: nhãn (đúng, sai, hoặc thiếu bằng chứng ở tập U) × verdict, còn chờ audit, hoặc không có candidate. Câu mà lời gọi LLM thất bại vẫn nằm trong N và tính là không có câu trả lời được chấp nhận (D-07); số câu này phải khớp với số lỗi ghi trong manifest. Trên tập U, bảng generator báo riêng số lần generator tự abstain và để trống cột "Đúng trước khi kiểm", vì tập U không có nhãn `ACCEPT`.

## TEST

Không chạy model hay verifier trên TEST trước khi nhóm khóa phương pháp. Runner từ chối TEST nếu không có `--allow-test`. Không dùng TEST để chỉnh prompt, công thức hay ngưỡng.

## Đóng gói để nộp

```bash
git status --short                                   # phải trống
git archive --format=zip --prefix=lm02/ -o ../lm02-code.zip <tag hoặc commit>
```

`git archive` chỉ lấy file đã commit, nên cache, `outputs/`, PDF nguồn và gold đầy đủ của TEST không lọt vào. Nộp kèm, sau khi nhóm xác nhận được phép chia sẻ: candidate đã đóng băng, export B1, nhãn đã audit và bảng SHA-256 của chúng. Giải nén bản zip vào thư mục mới rồi chạy lại phần kiểm nhanh ở trên trước khi nộp.

## Giới hạn sử dụng dữ liệu

Bảng số liệu lấy từ một dataset công khai trên Hugging Face và được đối chiếu với báo cáo kiểm toán; nguồn và điều kiện ở [G2_DATASET_CARD.md](docs/G2_DATASET_CARD.md). Không commit snapshot nguồn hay PDF báo cáo.
