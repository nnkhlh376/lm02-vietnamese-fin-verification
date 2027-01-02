# GENERATION_POLICY: sinh candidate, cấu hình suy luận và pilot chính thức (issue #14)

Trạng thái: **v1.2, 28/12/2026** (thêm §11 G2 DEV, nhóm duyệt 30/12/2026; v1.1, 18/12/2026: pilot chính thức hoàn tất, sửa đổi D-10 tự lưu giữ; xem [báo cáo pilot](ISSUE_14_OFFICIAL_PILOT_REPORT.md)) · Owner: Long · Căn cứ: kế hoạch v7, PROJECT_CONTEXT, [FORMULA_POLICY.md](FORMULA_POLICY.md) v1.1, [GOLD_POLICY.md](GOLD_POLICY.md), [quyết định issue #14](ISSUE_14_D05_DECISION_PROPOSAL.md).

Tài liệu này là contract của generator: input được nhìn thấy, schema candidate, cấu hình suy luận đã duyệt, kết quả preflight, registry cho run chính thức và cách tái lập. Generator **chỉ đọc `data/inputs/`**; không đọc gold, nhãn hay TEST. Không đổi prompt, cấu hình hay ngưỡng sau khi đã nhìn kết quả TEST.

---

## 1. Input được nhìn thấy

| Mục | Giá trị khóa |
|---|---|
| Split, dataset | `pilot`, `pilot_pr52_01398f3184e7` |
| Nguồn | `data/inputs/qa_inputs.jsonl`, export từ PR #52 (revision `01398f3184e7b3d9f5285b876ee4ceedb1034d96`), 604.551 byte, SHA-256 `e70b6bafc8a9fa8fd945b0b0a29e003eeb46c7f8c252605bfc8456eb112d7a4a`. `.gitattributes` đánh dấu `-text` để giữ đúng byte trên Windows. |
| Nội dung | 20 câu `QA_P0001`–`QA_P0020`, 10 doanh nghiệp, 10 KQKD + 10 CĐKT, 4.200 ô hữu hạn, năm 2023–2025. Phân bố phép toán 4 lookup / 4 difference / 4 growth / 8 share-margin. `SOURCE_A_ONLY`, scope `UNKNOWN`, chưa đối chiếu PDF. |
| Roster | 20 câu × 2 model = 40 cặp. Assignment hash v2 `sha256:001d4abb75ca8fa4c70c8cf5786dc8e89898805b17bdb2d5a0ac6772f25f0e89`. |

- Ingress (`src/generation/input_builder.py`, `schemas/pilot_qa_input_schema.json`) có đường dẫn cố định, kiểm SHA-256, schema đóng ở mọi độ sâu và roster ID/công ty/báo cáo trước khi render hay gọi Ollama. Canary ở gốc, bảng và ô đều bị từ chối. Fixture (`schemas/fixture_qa_input_schema.json`, `tests/fixtures/qa_inputs_phase_a.jsonl`) là đường riêng chỉ dùng cho test.
- **Quy ước đơn vị.** Export giữ nguyên giá trị Source A, đơn vị VND (đồng) theo `data/audit/unit_audit.csv`; D2 §3 ghi rằng quy ước này suy từ độ lớn tài sản, chưa xác nhận bằng PDF. Prompt nêu quy ước VND và yêu cầu model tự viết phép đổi đơn vị trong `answer` và `expression` (FORMULA_POLICY §5). Lỗi đơn vị, scale, số học và bằng chứng do model viết được giữ nguyên để verifier đánh giá.
- G2 DEV có ingress riêng, ghim SHA-256 và kiểm tra split công ty (§11). TEST ingress vẫn đóng. Mười công ty pilot (**CAP, PVC, FRT, TDP, SMC, THT, HAH, PGN, ADC, VRE**) bị loại khỏi TEST (D-13).

## 2. Contract đầu ra

| Thành phần | Contract |
|---|---|
| Prompt | `src/generation/prompts/gen_pilot_v2.txt`, `sha256:40e7d9b1d64631ba7aad717b70eee21c6894a49d5322e4822ccefea09cc01cda` (hash trên văn bản đã chuẩn hóa xuống dòng). `gen_pilot_v1` và `gen_v1` giữ lại cho tái lập lịch sử và fixture. G2 DEV dùng `gen_v3` (§11). |
| Output của model | `schemas/generator_output_schema.json`: sáu trường `answer`, `unit`, `scale`, `evidence`, `expression`, `explanation_vi`. `expression` là ngôn ngữ biểu thức hạn chế với tham chiếu ô `[item_code\|year]`. |
| Parser | `src/generation/parse_output.py`. Thứ tự: rỗng → `EMPTY`; cắt cụt → `TRUNCATED`; JSON lỗi → `PARSE_ERROR`; sai schema hoặc biểu thức → `SCHEMA_INVALID`; còn lại `OK`. Chuyển biểu thức sang program tree của FORMULA_POLICY §4.1, **không** sửa hay tính lại số học của model. Số ngoài miền binary64 hữu hạn bị từ chối trước khi vào trường đã parse. |
| Candidate | `schemas/candidate_schema.json` (`candidate/1.0`): completion gốc, trường đã parse, parse status và chẩn đoán, run identity, cấu hình suy luận, thời gian, token và attempts. Mọi object là allowlist đóng nên không chứa được trường gold. `contracts.read_candidate` đọc cả `candidate/0.1` (`schemas/candidate_schema_v0.1.json`) mà không bịa provenance. |
| Verifier output | `schemas/verifier_output_schema.json` (`verifier_output/1.0`): bản ghi chung cho B0/B2/P1 và biến thể E3; hash của file này được ghim trong manifest nên không sửa. B1 ghi `verifier_output/1.1` ([D-09](D09_MIGRATION_PLAN.md)). Cả hai dùng verdict, check status và reason code của FORMULA_POLICY. Join theo candidate ID, question ID và cache key. `WRONG_ANSWER` chỉ dành cho evaluator. |
| B2 | `src/verifiers/b2_adapter.verify_b2` đưa `program` đã lưu cho B2 và giữ verdict, reason code. B2 đọc candidate qua `contracts.read_candidate`, nhận theo version cả `candidate/0.1` và `candidate/1.0` (bản vá admission được D-07 duyệt); phần tính toán không đổi. |
| B0 | `src/verifiers/b0_accept_all.verify_b0` dùng cùng admission với B2 (`read_candidate`, yêu cầu `candidate/1.0`) và trả `ACCEPT` cho mọi candidate được nhận. CLI chỉ nhận run frozen đầy đủ: không có `stop_reason`, `stats.unattempted` bằng 0. Bảy check ghi `NOT_APPLICABLE`; `reason_codes`, `scores` và `trace` rỗng; `llm` là `null`. Xem [ISSUE_15_B0.md](ISSUE_15_B0.md). |

`OK` nghĩa là **dùng được về cấu trúc**, không phải đúng về tài chính. Đáp án, toán hạng, kỳ, công thức, đơn vị và bằng chứng do verifier và evaluator đánh giá. `EMPTY`, `PARSE_ERROR`, `SCHEMA_INVALID`, `TRUNCATED` giữ completion gốc và attempts với trường parse rỗng. Lỗi HTTP/backend cuối cùng và lỗi transport đã hết lượt thử có attempt record nhưng không có candidate. Cách tính các lỗi này khi chấm điểm thuộc D-07.

## 3. Cache, manifest và tính toàn vẹn

- Run ghi vào `data/cache/candidates/<namespace>/<dataset_version>/<run_id>/` (gitignore) với `candidates.jsonl`, `attempts.jsonl`, `MANIFEST.json`; preflight thêm `preflight_checks.jsonl`. Namespace: `mock`, `fixture`, `preflight`, `official`.
- Cache key là SHA-256 trên JSON UTF-8 chuẩn hóa của input, câu hỏi, model/digest, backend, prompt, cấu hình và run ID. Run ID chỉ dùng một lần; thư mục bị ngắt giữa chừng được giữ lại, muốn chạy tiếp phải dùng ID mới.
- Manifest ghi hash nguồn và assignment, giờ bắt đầu và đóng băng (UTC), GPU/driver, cấu hình, phiên bản, hash từng file, kết quả từng assignment và `stop_reason`. Mọi consumer nạp bằng `load_frozen_run(path, expected_manifest_hash=...)` hoặc `verify --expected-manifest-hash`; sai hash, thiếu manifest hoặc `stop_reason` khác rỗng thì phải review trước khi dùng.
- Completion gốc, body lỗi và cache chỉ chia sẻ qua kênh riêng của nhóm (D-10), không đưa vào Git.

## 4. Cấu hình suy luận đã duyệt (D-05)

| Mục | Giá trị khóa |
|---|---|
| Qwen3.5 9B | `qwen3.5:9b`, `sha256:56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90`, Q4_K_M |
| Gemma 4 E4B | `gemma4:e4b-it-q4_K_M`, `sha256:dc35e8d9c6061baa6f0fa870975ab6932e2542b579b13ea0f199fa4bb7300c9c`, Q4_K_M |
| Backend | Ollama `0.40.22`, server riêng tại `127.0.0.1:11434` |
| Suy luận | `num_ctx=24576`, tối đa 1.024 token output, temperature 0, seed `20261209`, `think=false`, không stream, `truncate=false`, `shift=false`, Prompt-JSON + kiểm tra tất định. Các tham số còn lại giữ mặc định model như ghi trong manifest preflight. |
| Server | `OLLAMA_CONTEXT_LENGTH=8192`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`; `OLLAMA_FLASH_ATTENTION`, `OLLAMA_KV_CACHE_TYPE` không đặt (cả server và client). |
| Host đã ghi | `Windows-10-10.0.26300-SP0`, Python 3.11.9, NVIDIA GeForce RTX 5070 Ti Laptop GPU (12.227 MiB), driver 591.59 |
| Preflight ghim | Qwen `20261215-010448-1386537-qwen-v2-roster` `sha256:c3baacac563f87bfc43dd0f63a37a82e126109ff45f4dcccb763110f598decc6`; Gemma `20261215-010448-1386537-gemma-v2-roster` `sha256:f73db29941aefdea0bff830248ac25d0f9c94c4b84853e4d309e8b38e22a01cb`; cổng Qwen `QA_P0016` `sha256:f70260137885b65ea2901728e6b4bcd153d83b1450049861011bf64561009a3d` |

| Lựa chọn | Lý do và giới hạn |
|---|---|
| Context 24.576 | Context chung nhỏ nhất đã thử chứa được cả 40 cặp kèm 1.024 token dự trữ. 8.192 và 16.384 từ chối mọi input CĐKT. Request lớn nhất v2 là 20.709 token (21.733 kể cả dự trữ). 32.768 không cải thiện; các kích thước trung gian chưa thử. |
| Output 1.024 | Mọi response khớp cặp kết thúc bình thường; dài nhất 576 token, còn 448 (yêu cầu ≥ 256). |
| Prompt v2 | Làm rõ cú pháp tham chiếu ô và thêm một ví dụ JSON tổng hợp; input, parser và nhiệm vụ không đổi. |
| Prompt-JSON | Chế độ duy nhất đạt với cả hai model trên toàn roster. Structured output v1 làm Gemma lặp tới giới hạn token; schema string-or-null không ép được ngữ pháp biểu thức. Chưa có so sánh structured mode với v2. |

Trước khi tạo run chính thức, runner kiểm tra model digest, backend, cấu hình, host và môi trường client khớp preflight. Trong khi chạy, số token của từng prompt phải khớp số đo preflight lạnh. Phép thử từ chối request quá context (HTTP 400 tường minh) và lặp lạnh được thực hiện ở preflight, không lặp lại trong run chính thức. Lệch bất kỳ thì dừng; muốn đổi cấu hình phải có preflight mới được duyệt và pin mới.

## 5. Kết quả preflight

Đây là **kết quả kỹ thuật trong mẫu** trên chính 20 câu pilot dùng để phát triển prompt; nằm ngoài mẫu số chính thức. Không có gold, nhãn hay TEST nào được dùng.

| Prompt, model | `OK` / giao | `SCHEMA_INVALID` | Đáp án số | Abstention có cấu trúc | Program tham chiếu ô | Program chỉ hằng số |
|---|---:|---:|---:|---:|---:|---:|
| v1 Qwen | 18/20 | 2 | 18 | 0 | 4 | 14 |
| v1 Gemma | 11/20 | 9 | 11 | 0 | 0 | 10 |
| **v1 tổng** | **29/40** | **11** | **29** | **0** | **4** | **24** |
| v2 Qwen | 20/20 | 0 | 18 | 2 | 18 | 0 |
| v2 Gemma | 20/20 | 0 | 20 | 0 | 20 | 0 |
| **v2 tổng** | **40/40** | **0** | **38** | **2** | **38** | **0** |

Cả bốn run: Ollama 0.40.22, context 24.576, output 1.024, Prompt-JSON. Manifest so sánh v1: Qwen `sha256:718294667dc4aeb0f8030d47947f2cb1ad44d81ec1f924043520ff321ccc6b95`, Gemma `sha256:38fa7d98f0d340140bda03c4c26ffb648bcf3aa01b4d3a2f8e2f20350ae636cb`. 11 lỗi v1 đều là `SCHEMA_INVALID / EXPR_NOT_ALLOWED` do viết sai cú pháp tham chiếu ô. Một response `OK` của v1 Gemma có đáp án số nhưng không có biểu thức, nên không nằm trong hai cột program.

| Prompt, model | Token input min / TB / max | Token output min / TB / max | Context dư tối thiểu sau dự trữ | Giây/request TB | VRAM đỉnh lấy mẫu (MiB) |
|---|---|---|---:|---:|---:|
| v2 Qwen | 4.106 / 11.319,4 / 18.866 | 51 / 165,45 / 244 | 4.686 | 12,09 | 7.078 |
| v2 Gemma | 4.512 / 12.435,8 / 20.709 | 174 / 258,9 / 576 | 2.843 | 12,94 | 5.272 |

Cổng kỹ thuật v2: mọi request roster thành công ở lần đầu (HTTP 200, `done_reason=stop`), không có lỗi backend/transport, retry, cắt cụt hay dừng run. Cả 80 response của bốn run so sánh (v1 và v2) có context hiệu dụng 24.576, không dùng prompt cache, không có thinking, nạp hoàn toàn lên GPU. Cả hai run v2 từ chối request quá context bằng HTTP 400 và lặp lạnh `QA_P0001` ra đúng từng byte.

### 5.1. Kho bằng chứng đóng băng

20 run sau được giữ nguyên (gồm cả lỗi và retry) làm chẩn đoán trong mẫu; 20 manifest và 60 file được liệt kê đã verify khớp digest.

| Run ID | Manifest SHA-256 | Kết quả |
|---|---|---|
| `20261214-220730-5310533-qwen-8192-1024-scan` | `sha256:d24b84693514f857cf0561f963ba269b159a859c899bc2052963f92a933a8a03` | Từ chối context |
| `20261214-221218-6299056-gemma-8192-1024-scan` | `sha256:f7b3ef1a6e70afc64c3429387262faebc02ab2e4311dbe61504715e20811a32b` | Từ chối context |
| `20261214-221703-0388737-qwen-16384-1024-scan` | `sha256:078db1ee83b9632646facbd362257b504354a418812e9ec938464cfa1083deda` | Từ chối context |
| `20261214-222049-4154130-gemma-16384-1024-scan` | `sha256:a8ffbcd6083f5a30313fc487fb2eb0b68cd7c37420980698325dc90515059122` | Từ chối context |
| `20261214-222548-3421404-qwen-24576-1024-scan` | `sha256:718294667dc4aeb0f8030d47947f2cb1ad44d81ec1f924043520ff321ccc6b95` | Hoàn tất (v1) |
| `20261214-223214-6952121-gemma-24576-1024-scan` | `sha256:38fa7d98f0d340140bda03c4c26ffb648bcf3aa01b4d3a2f8e2f20350ae636cb` | Hoàn tất (v1) |
| `20261214-223940-8527751-qwen-32768-1024-scan` | `sha256:a448ce0465a4250e944b055e3af80c23bd6984389f81221f39ad575cb3daa79f` | Hoàn tất |
| `20261214-224519-6483254-gemma-32768-1024-scan` | `sha256:c45db19a18eaa474d5aa308e0417af0b3ec99b9f15299e1924b5325290390a77` | Hoàn tất |
| `20261214-234357-4652190-qwen-24576-1024-schema` | `sha256:997d5c17843945cb4c66b445149dfe198286f2ff6760a2934289077053f0c8fd` | Hoàn tất |
| `20261214-234448-9846606-gemma-24576-1024-schema` | `sha256:3900d2a3f6c5aa43918fd1580a99aea6150da863dc41357439735773bfca7546` | Output bị cắt cụt |
| `20261214-234540-2807019-qwen-32768-1024-schema` | `sha256:7a51819427ff8e8d2e6a4f6c8e775768b11ea2e55965b4b6f3b5dd33420bb0f0` | Hoàn tất |
| `20261214-234632-2147815-gemma-32768-1024-schema` | `sha256:c711e3ecc8ee90f0eca7d5ee3eeaeda11433973747d5bf41a3bc93904c7152a5` | Structured validation lỗi |
| `expr-20261215-001930-5673378-QA_P0008-prompt_json` | `sha256:8c0dcb9d823b1a2ebd0b3f4377aa2722b2ae77015239f20da0d9c960c3773ab0` | Hoàn tất |
| `expr-20261215-001930-5673378-QA_P0010-prompt_json` | `sha256:3fda1732b349f37762eecfe607c47b424a33a7ee7654e956215779ee4511e741` | Guard lỗi do backend HTTP 500 |
| `expr-20261215-002544-3474885-QA_P0010-prompt_json` | `sha256:2c49ae38845574f7866b0fcc548a9102b46a9953a9eaf55a7e66f3c6e09712c0` | Retry hoàn tất |
| `expr-20261215-002635-0328291-QA_P0010-prompt_json` | `sha256:02a248c03e009994320e3e886725928f1ac0b05bcf800eccf91418d25c198424` | Lặp lại hoàn tất |
| `expr-20261215-002635-0328291-QA_P0015-prompt_json` | `sha256:133ac2b02ee6e0dc007258e826b772cb85afb1a1029bbcd96341465cbed51d91` | Abstention; tiêu chí cú pháp không đạt |
| `expr-20261215-004426-7830598-QA_P0016-prompt_json` | `sha256:f70260137885b65ea2901728e6b4bcd153d83b1450049861011bf64561009a3d` | Hoàn tất; cổng roster Qwen đạt |
| `20261215-010448-1386537-qwen-v2-roster` | `sha256:c3baacac563f87bfc43dd0f63a37a82e126109ff45f4dcccb763110f598decc6` | Hoàn tất |
| `20261215-010448-1386537-gemma-v2-roster` | `sha256:f73db29941aefdea0bff830248ac25d0f9c94c4b84853e4d309e8b38e22a01cb` | Hoàn tất |

Session `20261215-004908-2381261-v2-roster` chỉ có input và một receipt verify cho probe `QA_P0016`, không có run directory; lý do dừng **không rõ**.

## 6. Giới hạn

- **Trong mẫu.** Lỗi pilot dẫn đường cho việc sửa prompt rồi chính 20 câu đó được dùng lại để đo; mức tăng 29/40 → 40/40 không phải kết quả ngoài mẫu. Prompt phải đóng băng trước DEV; đo tính hợp lệ cấu trúc ngoài mẫu đầu tiên là trên roster DEV.
- **Phân bố lỗi tự nhiên thay đổi.** Program chỉ hằng số giảm 24 → 0, tham chiếu ô tăng 4 → 38. Hai abstention v2 của Qwen (`QA_P0004`, `QA_P0015`) không có căn cứ: `QA_P0004` viện dẫn thiếu dữ liệu 2026 trong khi câu hỏi chỉ cần 2025 và 2024, đều có trong bảng; `QA_P0015` nói thiếu doanh thu 2024 dù bảng có. Giữ nhóm lỗi **answer-program inconsistency** cùng với sai toán hạng, kỳ, bằng chứng, đơn vị, scale và abstention không có căn cứ. Việc từ ngữ v2 gây ra một lỗi cụ thể chỉ là giả thuyết.
- **Tính hợp lệ cấu trúc ≠ đúng tài chính hay bám bằng chứng.** Hai thứ sau đánh giá riêng.
- **Phạm vi tái lập.** Chỉ khẳng định cho prompt và cấu hình đã ghim, Ollama 0.40.22, đúng model build và host đã ghi. Ở v1, output đổi theo context (Qwen 5/10 câu chung ở context nhỏ hơn; Gemma 11/20 ở 32.768). Lặp lại khác context, host hay backend chưa được kiểm chứng.
- **Độ tin cậy backend.** Một lần llama-server dừng (exit `0xc0000409`, lỗi khởi tạo CUDA) trả HTTP 500 cho guard Gemma; nguyên nhân chưa rõ. Retry độc lập và roster đầy đủ chạy bình thường.
- **DEV.** Mỗi prompt DEV đã render phải qua kiểm tra ngân sách input lạnh cho cả hai model, với đủ dự trữ output, context hiệu dụng đã xác nhận và bảo vệ overflow tường minh. Độ dài tối đa của pilot không bảo đảm gì cho DEV.

## 7. Registry và admission cho run chính thức

Run chính thức chỉ chạy được khi có registry đã chốt và digest tin cậy. Quy trình mặc định của D-10 do nhóm duyệt: một custodian riêng tạo, chốt và lưu trữ registry rồi phân phối SHA-256 qua kênh độc lập.

**Ngoại lệ D-10 cho pilot chính thức Issue #14 (18/12/2026): tự lưu giữ, do sinh viên ủy quyền; nhóm chưa phê chuẩn.** Ở pilot này, người vận hành tự tạo, chốt và lưu trữ registry, tính digest một lần từ byte đã lưu trữ và ghi vào hồ sơ khởi chạy trước khi dùng. Không có custodian riêng và digest không được phân phối độc lập. Mọi báo cáo phải công bố điều này. Kiểm tra toàn vẹn không chống được việc người vận hành cố ý sửa, nên review độc lập sau chạy vẫn bắt buộc. Ngoại lệ chỉ áp dụng cho pilot này. Dùng lại cho run chính thức khác (DEV, TEST) cần nhóm quyết định; nếu không, quay về quy trình mặc định. Ủy quyền và công bố: [báo cáo pilot](ISSUE_14_OFFICIAL_PILOT_REPORT.md) §6.

Template công khai: [ISSUE_14_OFFICIAL_REGISTRY_TEMPLATE.json](ISSUE_14_OFFICIAL_REGISTRY_TEMPLATE.json), version `official_run_registry/2-template` — **không thể dùng để chạy**, kể cả khi đưa đúng SHA-256 của nó (có test kiểm tra).

- Registry là JSON UTF-8 không BOM. Trường gốc: `version`, `dataset_version`, `dataset_source_sha256`, `assignment_list_hash`, `prompt_version`, `prompt_hash`, `d05_approval_ref`, `preflights`, `runs`. `preflights` ánh xạ mỗi tag model tới `run_id` và `manifest_hash` preflight đã duyệt; hai manifest này ghim model, backend, cấu hình, host và contract.
- Mỗi phần tử `runs` có `run_id`, `model_id`, `manifest_hash`, `supersession`, `admission_registry_sha256`. Run mới đăng ký trước có ba trường cuối là `null`.
- Người giữ registry tạo bản riêng `official_run_registry/2` từ template, xác nhận run ID chưa dùng và lưu trữ đúng từng byte. Theo quy trình mặc định, người giữ registry là custodian và phân phối SHA-256 qua kênh độc lập. Theo ngoại lệ của pilot này, người giữ registry là người vận hành và ghi SHA-256 vào hồ sơ khởi chạy trước khi dùng. Runner kiểm tra bytes registry với digest tin cậy, lock cấu hình, cả hai preflight và việc đăng ký trước **trước khi** khởi tạo backend. Manifest chính thức ghi `d05_approval_ref`, digest registry khởi chạy và hash bất biến của lock.
- Sau khi run đóng băng, người giữ registry ghi `manifest_hash` đã verify và `admission_registry_sha256` vào bản registry mới, lưu trữ bản đó và xử lý digest của nó như bản khởi chạy. Bản khởi chạy được giữ nguyên.
- Supersession cần object `{replacement_run_id, approval_ref, reason}`, replacement đăng ký trước cho cùng model, chuỗi kết thúc ở run active. Thư mục bị ngắt không có manifest giữ `manifest_hash: null`. Registry cuối có đúng một run active (`supersession: null`) cho mỗi model.
- `reconcile --registry <path> --expected-registry-hash <sha256>` đòi khớp tuyệt đối giữa registry và kho `official`, verify mọi run đóng băng (kể cả bị thay thế) và báo cáo supersession. Chỉ hai run active vào mẫu số 40. Ledger `official_run_registry/1` cũ vẫn reconcile được artifact v1.

## 8. Chính sách đếm và lỗi (D-06)

1. Mẫu số cố định **40 cặp model-câu hỏi**; cần **≥ 30 cặp duy nhất hợp lệ cấu trúc** (`parsed_ok`). Abstention hợp lệ được tính và báo cáo riêng khỏi đáp án số và null khác. Tính đúng tài chính và bám bằng chứng là thước đo riêng.
2. Giữ mọi lỗi, thư mục bị ngắt, attempt gốc và slot chưa chạy; giữ cả run gốc và run thay thế khi supersession được duyệt.
3. HTTP 500 là kết cục cuối cho request đó. Runner có thể chạy nốt slot khác nhưng quy trình dừng ở run lỗi; chạy lại cần nhóm review.
4. Supersession cần duyệt tường minh, lý do ghi lại, thay thế cùng model, ID mới đăng ký trước và provenance đầy đủ trong registry.
5. Dưới 30 hoặc run không hoàn tất: dừng, mang kết quả với mẫu số gốc tới nhóm. Không sinh lại có chọn lọc.

Báo cáo reconcile giữ tên trường `proposed_minimum`, `meets_proposed_count`; `answer_forms` tách đáp án số, abstention có cấu trúc và null khác.

**Kết quả pilot chính thức (18/12/2026):** G1 đạt, `parsed_ok` 40/40 (38 đáp án số, 2 abstention có cấu trúc của Qwen), không có lỗi cấu trúc, cắt cụt hay slot chưa chạy. Registry cuối `sha256:1a5291f8ef6d9398f395517ca054df468c08d9b00bd612a773c0ae52344ceba9`; một run Qwen bị ngắt do mất điện được giữ nguyên và thay thế theo mục 4. Chi tiết, digest và công bố: [ISSUE_14_OFFICIAL_PILOT_REPORT.md](ISSUE_14_OFFICIAL_PILOT_REPORT.md).

## 9. Tái lập

Môi trường: Python 3.11.9, `pip install -r requirements.txt pytest ruff`. Mọi lệnh chạy ở gốc repo.

```powershell
# Toàn bộ test offline, lint, whitespace
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
python -m pytest -q
python -m ruff check .
git diff --check

# Kiểm tra input pilot và roster (không gọi model)
python -m src.generation.run_generation validate-inputs --split pilot --prompt-version gen_pilot_v2

# Verify một run đóng băng theo digest đã ghim (cần cache cục bộ nhận qua kênh D-10)
python -m src.generation.run_generation verify --namespace preflight `
  --dataset-version pilot_pr52_01398f3184e7 `
  --run-id 20261215-010448-1386537-qwen-v2-roster `
  --expected-manifest-hash sha256:c3baacac563f87bfc43dd0f63a37a82e126109ff45f4dcccb763110f598decc6
```

Người giữ registry (§7; ở pilot này là người vận hành theo ngoại lệ tự lưu giữ) tạo registry khởi chạy từ template (bản riêng, không commit), xác nhận hai run ID chưa dùng, lưu trữ đúng byte rồi ghi SHA-256 vào hồ sơ khởi chạy trước khi dùng:

```powershell
$Draft = Get-Content -LiteralPath 'docs\ISSUE_14_OFFICIAL_REGISTRY_TEMPLATE.json' -Encoding utf8 -Raw | ConvertFrom-Json
$Draft.version = 'official_run_registry/2'
$Bytes = [Text.UTF8Encoding]::new($false).GetBytes((ConvertTo-Json -InputObject $Draft -Depth 20) + "`n")
$Archive = '<thư mục lưu trữ riêng>\issue14-launch-registry.json'
$Stream = [IO.File]::Open($Archive, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)  # không ghi đè
try { $Stream.Write($Bytes, 0, $Bytes.Length) } finally { $Stream.Dispose() }
'sha256:' + (Get-FileHash -Algorithm SHA256 -LiteralPath $Archive).Hash.ToLowerInvariant()
```

Run chính thức (chỉ sau khi có ủy quyền chạy, commit đã qua CI và registry đã chốt với digest đã ghi), chạy tuần tự Qwen rồi Gemma, verify đóng băng sau mỗi model:

```powershell
python -m src.generation.run_generation run --split pilot --model qwen3.5:9b `
  --run-id <run_id đã đăng ký> --prompt-version gen_pilot_v2 --num-ctx 24576 --max-tokens 1024 `
  --preflight-run-id 20261215-010448-1386537-qwen-v2-roster `
  --preflight-manifest-hash sha256:c3baacac563f87bfc43dd0f63a37a82e126109ff45f4dcccb763110f598decc6 `
  --registry <launch-registry.json> --expected-registry-hash <sha256 tin cậy> `
  --d05-approval-ref "<d05_approval_ref trong registry>"
python -m src.generation.run_generation verify --namespace official `
  --dataset-version pilot_pr52_01398f3184e7 --run-id <run_id> --expected-manifest-hash <manifest_hash>
python -m src.generation.run_generation reconcile --registry <final-registry.json> --expected-registry-hash <sha256 tin cậy>
```

Gemma dùng `gemma4:e4b-it-q4_K_M` với preflight `20261215-010448-1386537-gemma-v2-roster` / `sha256:f73db29941aefdea0bff830248ac25d0f9c94c4b84853e4d309e8b38e22a01cb`. Sau khi run đóng băng, người vận hành ghi `manifest_hash` và `admission_registry_sha256` vào một bản registry mới (§7), lưu trữ và ghi digest của nó, rồi mới chạy `reconcile`. Mọi lỗi lệch, HTTP 500 hay run không hoàn tất: dừng, giữ nguyên bằng chứng và báo nhóm (§8).

## 10. Việc còn mở

- ~~Ba lỗi số học của B2~~ **Đã sửa ở upstream (#61, `81e42f0`, đã vào `main`):**
  1. Số nguyên quá lớn không còn ném `OverflowError`. Literal trong chương trình cho `INVALID_EXPR`, ô bảng cho `InputError`, đáp án cho `NO_ANSWER`.
  2. Kết quả hữu hạn ở scale của nó nhưng tràn khi đổi về đơn vị chuẩn là `NON_FINITE` → REJECT `CALC_ERROR` (FORMULA_POLICY §4.2).
  3. Độ chính xác phần trăm dùng token đáp án đã viết (quy tắc nửa đơn vị, FORMULA_POLICY §5).

  Test `test_b2_adapter_rejects_nonfinite_details_before_serialization` khẳng định hành vi (2), output JSON nghiêm ngặt và schema. B2 không còn bị chặn bởi các lỗi này. Chấm điểm B2 trên candidate pilot là bước sau, không thuộc phạm vi sinh candidate.
- Review độc lập sau chạy cho pilot chính thức (reviewer không phải người vận hành) và phê duyệt của nhóm cho sửa đổi D-10, ủy quyền chạy và supersession `qwen-01` → `qwen-02` ([báo cáo pilot](ISSUE_14_OFFICIAL_PILOT_REPORT.md) §4.3, §6).
- ~~So sánh `advertised_parameters` theo tên và giá trị thay vì chuỗi thô (báo cáo §4.2)~~ **Đã sửa cho G2 DEV** (§11). D3 giữ cách so sánh cũ vì các run đã đóng băng.
- Kiểm tra ngân sách input DEV bằng preflight G2 (§11). Prompt v3, custodian và tiêu chí chấp nhận đã duyệt ngày 30/12/2026.
- Judge và chọn judge cho B1 thuộc issue #23.
- Cách chấm output lỗi, "D-07 (chấm điểm)", do Linh và Trang thống nhất ở [#22](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/issues/22#issuecomment-8225720787); quy tắc nằm ở [GOLD_POLICY](GOLD_POLICY.md) v0.7 mục 6.1. Phần liên quan tới sinh candidate:
  - Candidate `EMPTY`, `PARSE_ERROR`, `SCHEMA_INVALID`, `TRUNCATED` và abstention có cấu trúc ở lại trong N.
  - Lượt gọi không ra candidate không vào metric của verifier, nhưng được đếm từ `MANIFEST.json`, và ở E4 (`src.eval.e4`) tính là không có câu trả lời được chấp nhận. Không chạy lại có chọn lọc.
  - Tên này khác D-07 ở §2, là bản vá admission của B2.

## 11. G2 DEV

Input, prompt, lệnh và các quyết định đã duyệt: [G2_DEV_GENERATION.md](G2_DEV_GENERATION.md). Luật của §3–§8 áp dụng cho G2 DEV, với các điểm khác sau:

| Mục | D3 (đã đóng băng) | G2 DEV |
|---|---|---|
| Split, roster | `pilot`, 20 câu × 2 model = 40 | `g2-dev-qa` (72) và `g2-dev-u` (144) × 2 model = 432, bốn run riêng |
| Prompt | `gen_pilot_v2`; message gồm toàn bộ bản ghi | `gen_v3`, không gợi ý công thức; message không có `question_id` và `table_id` |
| Registry | `official_run_registry/2` | `official_run_registry/3`: khóa thêm digest model, hash split, hai tập dữ liệu, custodian và tiêu chí chấp nhận |
| Mở cổng | `OFFICIAL_PILOT_ENABLED` | `G2_DEV_APPROVAL`, ghi quyết định ngày 30/12/2026; mất hiệu lực khi prompt hoặc input đổi |
| Ngưỡng | ≥ 30/40 | ≥ 324/432; QA và U báo cáo riêng, kiểm tay QA ≥ 108/144 |
| So sánh host | Chuỗi `advertised_parameters` gốc | Theo tên và giá trị tham số |
| Kích thước batch | Ollama tự chọn, không ghi trong manifest | `num_batch=512`, gửi trong mọi request ([lý do](G2_DEV_GENERATION.md#41-ghim-num_batch--512)) |
| Candidate | `candidate/1.0` | `candidate/1.1` (`schemas/candidate_schema_v1.1.json`): thêm `config.num_batch` |

Đường D3 không đổi: registry `/1` và `/2`, manifest và kết quả `reconcile` của pilot giữ nguyên. Ngoại lệ tự lưu giữ ở §7 không áp dụng cho G2.
