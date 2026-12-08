# tests/fixtures

**FIXTURE GIẢ ĐỊNH** — không phải số liệu doanh nghiệp thật, không trộn vào benchmark hay đánh giá lỗi tự nhiên.

| File | Nội dung |
|---|---|
| `candidates_mock.jsonl` | 6 candidate mock (`config.provider = "mock"`) theo bảng ví dụ FORMULA_POLICY mục 8: Doanh thu thuần 2021 = 380, 2022 = 400, 2023 = 500 (tỷ VND), câu hỏi tăng trưởng 2023 so với 2022. Gồm: đúng, sai mẫu số, sai kỳ, tính sai, sai scale, không parse được. |

File candidate **không chứa** verdict hay loại lỗi mong đợi: đó là nhãn, thuộc evaluator (Trang).
Test nào cần verdict kỳ vọng thì khai báo ngay trong file test của mình.
