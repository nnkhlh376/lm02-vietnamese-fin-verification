# tests/fixtures/eval

**FIXTURE GIẢ ĐỊNH** cho evaluator (#12). Không phải số liệu doanh nghiệp thật, không trộn vào benchmark.

| File | Nội dung |
|---|---|
| `qa_gold.jsonl` | 2 câu hỏi trên một bảng giả: `Q_FX_1` tăng trưởng doanh thu 2024→2025 (400 → 500 tỷ, đáp án 25%), mức kiểm `FIXTURE_VERIFIED` để vào bảng main; `Q_FX_2` biên lợi nhuận gộp 2025 (19,37%), mức `SOURCE_A_ONLY` để vào bảng "scope chưa xác minh". |
| `qa_inputs.jsonl` | Bảng nhìn thấy của 2 câu (năm 2023–2025). |
| `candidates.jsonl` | 8 candidate dạng `candidate/1.0` **rút gọn** (chỉ các trường evaluator đọc): 2 model giả, 1 candidate `mock`, 1 candidate `TRUNCATED`. |
| `verifier_outputs_b2.jsonl` | Output B2 **giả định** dạng `verifier_output/1.0` rút gọn, để kiểm metric tính tay. Không phải kết quả thật của B2. |

Nhãn kỳ vọng và metric tính tay nằm trong `tests/test_metrics.py`.
