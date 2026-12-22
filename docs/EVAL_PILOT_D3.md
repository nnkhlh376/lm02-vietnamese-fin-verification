# Kết quả evaluator trên pilot D3 (issue #12)

Trạng thái: 23/12/2026 · Owner: Trang · Nhãn: [`data/labels/labels_pilot.jsonl`](../data/labels/labels_pilot.jsonl) · Quy tắc: [GOLD_POLICY.md](GOLD_POLICY.md) v0.6 (nhãn gán theo v0.5; đổi duy nhất của v0.6 là P8, không đổi nhãn pilot nào), [FORMULA_POLICY.md](FORMULA_POLICY.md) v1.4 (method-v1.0)

## 1. Dữ liệu

40 candidate của D3 Pilot (#14): 20 câu pilot × 2 model, toàn bộ thuộc DEV (#72).

| Run | Model | Manifest |
|---|---|---|
| `issue14-official-v2-qwen-02` | qwen3.5:9b | `sha256:039fd3ef318484525ff372c52a716d707ae5476ece74eae5b1ea1a167e38b825` |
| `issue14-official-v2-gemma-01` | gemma4:e4b-it-q4_K_M | `sha256:0623870c5ec658b04d338d5c18b0c775296db4b488fb543d0261194a5e49d27f` |

Cả 20 câu đều trên bảng `SOURCE_A_ONLY`, nên mọi số liệu dưới đây thuộc nhóm "scope chưa xác minh" (GOLD_POLICY mục 6), không phải kết quả TEST.

## 2. Nhãn và audit

- Auto-label (`src.eval.auto_label`): 11 `ACCEPT`, 29 `REJECT`. Lỗi: `CALC_MISMATCH` 19, `WRONG_UNIT_SCALE` 8, `NO_ANSWER` 2. Không có `REVIEW_REQUIRED`.
- Audit (`src.eval.audit_sample`, seed 20261216): 31/40 nhãn, gồm 100% ca `NO_ANSWER` và mẫu ngẫu nhiên phân tầng công ty × phép toán × verdict (≥ 20%, mỗi tầng ≥ 1).
- Cách audit: mỗi nhãn được chấm lại độc lập bằng một lần tính lại tự động từ bảng (giá trị program, so gold theo dung sai mục 5, phân loại lệch 10^k). Trang xem xét và xác nhận, đọc kỹ 4 ca biên (`QA_P0004`, `QA_P0015` của Qwen; `QA_P0005`, `QA_P0018` của Gemma). **Không nhãn nào bị sửa.** 31 nhãn này có `review_status = AUDITED`, `reviewer = Trang`; 9 nhãn còn lại giữ `AUTO`.
- 8 ca `WRONG_UNIT_SCALE` đã được đối chiếu với `raw_output`: con số và `scale` model tự ghi trùng với giá trị parser đọc ra, nên đây là lỗi của model, không phải lỗi parser.
- **Audit không làm mù hoàn toàn:** GOLD_POLICY mục 4 quy định người audit không xem kết quả của B1, B2, P1, nhưng kết quả P1/B2 trên 40 candidate này đã được xem trước khi audit xong. Không nhãn nào bị sửa trong audit.

| Model | Đúng | Sai | `CALC_MISMATCH` | `WRONG_UNIT_SCALE` | `NO_ANSWER` |
|---|---:|---:|---:|---:|---:|
| Qwen | 9 | 11 | 5 | 4 | 2 |
| Gemma | 2 | 18 | 14 | 4 | 0 |

## 3. Metrics

Output từ runner #30 (`src.verifiers.runner`, `main` e407433), metric từ `src.eval.metrics`.

| Verifier | FAR | FRR | Acc. Precision | Coverage | ABSTAIN |
|---|---|---|---|---|---|
| B0 | 1,000 (29/29) | 0,000 (0/11) | 0,275 (11/40) | 1,000 (40/40) | 0 |
| B2 | 0,000 (0/29) | 0,000 (0/11) | 1,000 (11/11) | 0,275 (11/40) | 0,050 (2/40) |
| P1 | 0,000 (0/29) | 0,000 (0/11) | 1,000 (11/11) | 0,275 (11/40) | 0 |
| P1-E3A | 0,000 (0/29) | 0,000 (0/11) | 1,000 (11/11) | 0,275 (11/40) | 0 |
| P1-E3B | 0,000 (0/29) | 0,000 (0/11) | 1,000 (11/11) | 0,275 (11/40) | 0 |
| P1-E3C | 0,276 (8/29) | 0,000 (0/11) | 0,579 (11/19) | 0,475 (19/40) | 0 |

P1 cho cùng verdict với nhãn gold ở cả 40 candidate. Mã lỗi cũng khớp, trừ 2 ca `NO_ANSWER`, nơi P1 ghi thêm `MISSING_EVIDENCE`, `NO_PROGRAM`, `METADATA_UNKNOWN`. B2 khác P1 đúng ở 2 ca đó: B2 `ABSTAIN` (`NO_PROGRAM`), P1 `REJECT` (FORMULA_POLICY mục 6).

## 4. Nhận xét

1. **Pilot không phân biệt được P1 với B2.** Cả 38 program đều đúng công thức và đúng ô; mọi lỗi nằm ở con số cuối (tính sai hoặc ghi sai đơn vị). Đây đúng là loại lỗi B2 bắt được. Có thể do prompt `gen_pilot_v2` gợi ý công thức; DEV dùng prompt v3 bỏ gợi ý này (quyết định 17/12 ở #14).
2. **E3-A, E3-B trùng P1** vì không có lỗi kỳ hay lỗi công thức để bỏ sót.
3. **E3-C ACCEPT 8 ca sai scale** mà P1 và B2 đều REJECT, đúng định nghĩa ablation P9: lỗi đáp án lệch đúng hệ số scale thuộc Unit check, tắt Unit thì không check nào bắt.
4. **Mẫu nhỏ** (40 candidate, 20 câu, 10 công ty), chưa có khoảng tin cậy; chỉ dùng để kiểm tra pipeline, không dùng để kết luận RQ.

## 5. Tái lập

```bash
A=data/cache/official/pilot_pr52_01398f3184e7   # 2 run tải từ Drive (D-10), không lên git
Q="$A/issue14-official-v2-qwen-02=sha256:039fd3ef318484525ff372c52a716d707ae5476ece74eae5b1ea1a167e38b825"
G="$A/issue14-official-v2-gemma-01=sha256:0623870c5ec658b04d338d5c18b0c775296db4b488fb543d0261194a5e49d27f"
python -m src.eval.auto_label --gold data/gold/qa_gold.jsonl --inputs data/inputs/qa_inputs.jsonl --run "$Q" --run "$G" --out labels_auto.jsonl
python -m src.eval.audit_sample --gold data/gold/qa_gold.jsonl --inputs data/inputs/qa_inputs.jsonl --labels labels_auto.jsonl --run "$Q" --run "$G" --out audit_pilot.csv
python -m src.verifiers.runner --run "$Q" --run "$G" --inputs data/inputs/qa_inputs.jsonl --out data/cache/runs/dev_e3
python -m src.eval.metrics --gold data/gold/qa_gold.jsonl --labels data/labels/labels_pilot.jsonl --run "$Q" --run "$G" \
    --outputs data/cache/runs/dev_e3/{B0,B2,P1,P1-E3A,P1-E3B,P1-E3C}.jsonl --out-md metrics.md
```

`labels_pilot.jsonl` = nhãn auto, với 31 nhãn trong phiếu audit chuyển sang `AUDITED`. Chạy lại `auto_label` trên `main` sau GOLD_POLICY v0.6 (#79) cho cùng nhãn.
