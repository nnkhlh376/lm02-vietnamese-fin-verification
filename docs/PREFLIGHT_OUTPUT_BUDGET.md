# Giới hạn số output vượt ngân sách trong preflight G2

Trạng thái: **có hiệu lực trên `main` từ khi PR kích hoạt merge** · Đề xuất: 30/12/2026, #90 · Owner: Long · Refs #14, #31. Quyết định: [comment của Linh trên #85](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8227504683), 23:33 ngày 30/12/2026, sửa mục 5 của [G2_DEV_GENERATION.md](G2_DEV_GENERATION.md) §1. Trước đó, một output bị cắt cụt là preflight hỏng.

## 1. Vấn đề

Preflight Qwen × QA (`20261230-213051-g2-dev-qa-qwen`, manifest `sha256:4e4d097947385882ec81544456f22072f3cc41540654c1ab30028d363aeae338`) dừng với `output_truncated`: 1/72 output dùng hết 1024 token. Model lặp phần tự kiểm phép chia trong `explanation_vi`. Input chỉ 4.215 token, context đúng 24.576, model nằm trọn trên GPU, không lỗi backend. Output dài thứ hai là 416 token.

Preflight cần trả lời "hạ tầng và ngân sách có đủ không". Luật cũ lại đòi model không được lỗi lần nào trên 432 output. Trong khi đó, run chính thức vốn ghi output như vậy là `TRUNCATED`, giữ trong mẫu số 432 và chạy tiếp. D-07 (chấm điểm), Linh và Trang đã thống nhất ở [#22](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/issues/22#issuecomment-8225720787), cũng giữ nó trong N với nhãn `REJECT` `NO_ANSWER`.

## 2. Phân loại

| Loại | Dấu hiệu trong record | Xử lý |
|---|---|---|
| Hạ tầng, cấu hình | Sai context, input vượt ngân sách, không nằm trọn trên GPU, dùng prompt cache, có thinking, lỗi HTTP hoặc transport, guard không đạt, lặp lại không giống | Không cho phép ca nào (như cũ) |
| Bị cắt bất thường | `done_reason = length` nhưng `eval_count` khác `max_tokens` | Không cho phép ca nào: không phải do model dùng hết ngân sách |
| **Vượt ngân sách output** | Dùng hết 1024 token, hoặc tự kết thúc nhưng còn dư dưới 256 token | Đếm chung, có giới hạn (§3) |
| Lỗi định dạng khác | `PARSE_ERROR`, `SCHEMA_INVALID`, `EMPTY` | Như cũ: ghi lại, tính vào 324/432 của run chính thức |

Hai trường hợp ở dòng ba dùng chung một giới hạn. Nếu chỉ nới cho output bị cắt cụt, một output dài 1024 token được chấp nhận còn output hoàn chỉnh dài 800 token lại làm hỏng preflight.

## 3. Tiêu chí

**Mỗi preflight có tối đa 5% output vượt ngân sách, làm tròn xuống: QA 3/72, U 7/144.** Áp dụng như nhau cho hai model, xét riêng từng ô, không bù trừ giữa các ô. TEST dùng cùng tỉ lệ 5%.

Xác suất một preflight đạt, theo tỉ lệ vượt ngân sách thật của model (nhị thức, coi các câu là độc lập):

| Giới hạn | Tập | 1% | 2% | 5% | 10% | 15% |
|---|---|---:|---:|---:|---:|---:|
| 2% (1/72, 2/144) | QA / U | 0,84 / 0,82 | 0,58 / 0,45 | 0,12 / 0,02 | 0,00 / 0,00 | 0,00 / 0,00 |
| **5% (3/72, 7/144)** | QA / U | 0,99 / 1,00 | 0,94 / 0,99 | 0,51 / 0,57 | 0,06 / 0,02 | 0,00 / 0,00 |
| 10% (7/72, 14/144) | QA / U | 1,00 / 1,00 | 1,00 / 1,00 | 0,97 / 0,99 | 0,57 / 0,53 | 0,14 / 0,04 |

- 2% loại nhầm quá thường xuyên khi lỗi chỉ lác đác. 10% vẫn cho qua khoảng một nửa số cấu hình có tỉ lệ lỗi 10%.
- Vì làm tròn xuống (3,6 → 3; 7,2 → 7), mức thật là 4,2% cho QA và 4,9% cho U. Code lưu số nguyên, không lưu tỉ lệ.
- **Cả bốn preflight cùng đạt** khó hơn từng ô. Nếu mọi ô có cùng tỉ lệ thật 1%, 2%, 3%, 5% thì xác suất lần lượt là 0,99; 0,87; 0,60; 0,08. Khi có ô vượt giới hạn thì vẫn dừng và báo nhóm.
- Bốn ô cùng chạm giới hạn 5% là 20/432 (4,6%), nhỏ hơn nhiều so với 108 output lỗi mà ngưỡng 324/432 cho phép.

**Đã thấy gì khi đề xuất 5%** (giờ Việt Nam, 30/12/2026):

| Ô | Preflight trước khi đề xuất | Output vượt ngân sách |
|---|---|---:|
| Qwen × QA | 21:30–21:55, không đạt | 1/72 (`QA_G0013`, 1024 token) |
| Gemma × QA | Chưa chạy, không có output | – |
| Qwen × U | Chưa chạy, không có output | – |
| Gemma × U | Chưa chạy, không có output | – |

- Bốn preflight chạy tuần tự và script dừng ở lỗi đầu tiên. Server Ollama riêng cho preflight tắt lúc 21:56; mức 5% được viết ra từ 22:23, commit đầu tiên lúc 22:26.
- Căn cứ: log chạy chỉ có một dòng `START`; log server chỉ nạp Qwen; kho candidate trên máy chạy chỉ có một run G2 DEV. File QA DEV đã khóa vào `main` lúc 10:28 cùng ngày. Kiểm này chỉ bao gồm máy của Long, máy được giao chạy generation.

**Giới hạn cần ghi rõ:**
- 5% là lựa chọn quy ước, đề xuất **sau** khi thấy 1/72 ở Qwen × QA, **trước** khi có output của ba ô còn lại. Với 1/72, khoảng tin cậy 95% của tỉ lệ thật lên tới 7,5%.
- Quyết định này không dùng gold, nhãn hay kết quả verifier. Nó không đổi đáp án nào, chỉ quyết định run có được bắt đầu hay không.
- Paper cần nêu thay đổi này và số `TRUNCATED` theo model và tập.

## 4. Giữ nguyên

Prompt `gen_v3`, 24576/1024, temperature 0, seed, parser, schema, mẫu số 432, ngưỡng 324/432, kiểm tay QA 108/144, guard context, lặp lại tất định, và toàn bộ đường D3. Không tăng token, không gửi lại câu bị cắt cụt, không sửa output.

## 5. Phương án khác

| Phương án | Lý do không chọn |
|---|---|
| Tăng `max_tokens` | Model đang lặp nên có thể vẫn hết ngân sách; phải duyệt cấu hình mới. |
| Sửa prompt | Chỉnh prompt sau khi thấy output DEV. |
| Gửi lại hoặc loại câu lỗi | Chọn lọc theo kết quả; làm thay đổi mẫu số. |
| Bỏ hẳn giới hạn | Không phát hiện được ngân sách output đặt quá thấp. |

## 6. Code

Khóa `max_budget_exceptions` trong `G2_DEV_APPROVAL`, đặt là `{"g2-dev-qa": 3, "g2-dev-u": 7}`. Bỏ khóa này thì trở về luật cũ. Khi có khóa:
- `preflight` chạy hết roster, ghi thêm check `output_budget` (giới hạn và danh sách câu vượt), rồi vẫn kiểm lặp lại tất định. Vượt giới hạn thì dừng với `output_budget_exceptions_exceeded`. Mức dư 256 token được kiểm ngay ở bước này.
- `acceptance` trong registry phải lặp lại đúng giới hạn. Bước mở run chính thức đếm lại từ record, không chỉ tin manifest.
- Preflight chạy theo luật cũ không được nhận theo luật mới, và ngược lại.

## 7. Kích hoạt

1. PR kích hoạt đặt giới hạn trong `G2_DEV_APPROVAL`, đổi `d05_approval_ref` sang comment mới và thêm `max_budget_exceptions` vào `acceptance` của registry template.
2. Sau khi merge, chạy lại **cả bốn** preflight với `run_id` mới ([G2_DEV_GENERATION.md](G2_DEV_GENERATION.md) §4). Preflight hỏng ở §1 được giữ làm bằng chứng và không dùng cho registry: nó có `stop_reason` và chưa kiểm lặp lại.
3. Một ô vượt giới hạn thì dừng và mang số liệu tới nhóm.
