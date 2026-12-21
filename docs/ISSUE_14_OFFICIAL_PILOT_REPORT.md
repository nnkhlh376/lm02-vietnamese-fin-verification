# Issue #14: báo cáo pilot D3 chính thức

Trạng thái: **hoàn tất, chờ review độc lập sau chạy** · 18/12/2026 (giờ Việt Nam) · Commit chạy: `f641de158296fcc3860898e897cc1be3ab8a28c8` (CI xanh: [run 49526180393](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/actions/runs/49526180393)) · Chính sách: [GENERATION_POLICY.md](GENERATION_POLICY.md)

Pilot sinh 40 candidate (20 câu × 2 model) trên đúng cấu hình đã khóa. Không dùng gold, nhãn hay TEST. Cache, registry và completion gốc nằm ngoài Git (D-10).

## 1. Kết quả G1

| Model | Run active | `OK` / giao | Đáp án số | Abstention có cấu trúc | Program tham chiếu ô | Lỗi cấu trúc |
|---|---|---:|---:|---:|---:|---:|
| Qwen3.5 9B | `issue14-official-v2-qwen-02` | 20/20 | 18 | 2 (`QA_P0004`, `QA_P0015`) | 18 | 0 |
| Gemma 4 E4B | `issue14-official-v2-gemma-01` | 20/20 | 20 | 0 | 20 | 0 |
| **Tổng** | | **40/40** | **38** | **2** | **38** | **0** |

**G1 đạt** theo D-06: mẫu số cố định 40, `parsed_ok` 40 ≥ 30, `all_assignments_attempted_and_no_stop = true`, `meets_proposed_count = true`. `other_null_answer`, `unparsed`, `no_response` đều 0. `OK` là hợp lệ cấu trúc, **không** phải đúng tài chính hay bám bằng chứng. Hai abstention của Qwen giống hệt preflight; preflight đã ghi lý do thiếu dữ liệu của chúng là sai (bảng có đủ năm cần).

## 2. Định danh và digest

| Hạng mục | Giá trị |
|---|---|
| Lock cấu hình | `sha256:d4a88638c293e7c797a2e58526a688203ba0776319382273d18a2646eee3b5ef` (ghi trong cả hai manifest chính thức) |
| Registry khởi chạy | `sha256:2a2ec28e0ecaddff57d4c99984232905f3c289c3d0486fe791787a87f1e508cc` |
| Registry phục hồi | `sha256:854bd2d521e071d284713f3552c216c6bfac2d62fc6276709ab6f573a34f5237` (admission của cả hai run active) |
| Registry cuối | `sha256:1a5291f8ef6d9398f395517ca054df468c08d9b00bd612a773c0ae52344ceba9` |
| Qwen active | `issue14-official-v2-qwen-02`, manifest `sha256:039fd3ef318484525ff372c52a716d707ae5476ece74eae5b1ea1a167e38b825`, 14:36:46–14:46:37 UTC |
| Gemma active | `issue14-official-v2-gemma-01`, manifest `sha256:0623870c5ec658b04d338d5c18b0c775296db4b488fb543d0261194a5e49d27f`, 14:46:46–14:53:23 UTC |
| Qwen bị thay thế | `issue14-official-v2-qwen-01`, bị ngắt, không có manifest, giữ nguyên (§4.3) |
| Preflight ghim | Qwen `sha256:c3baacac…decc6`, Gemma `sha256:f73db299…01cb` (§4 của GENERATION_POLICY) |

Dataset `pilot_pr52_01398f3184e7`, nguồn `sha256:e70b6baf…7a4a`, roster `sha256:001d4abb…0e89`, prompt `gen_pilot_v2` `sha256:40e7d9b1…1cda`. Ngay trước khi chạy, `qa_inputs.jsonl` trên `origin/main` (`a29a7aa`) giống từng byte bản ghim (blob `3dbc7e09…94a`).

## 3. Cổng kỹ thuật

| Kiểm tra | Qwen | Gemma |
|---|---|---|
| Backend, digest, cấu hình, host so với preflight (Step 5 và runner) | khớp | khớp |
| Ollama 0.40.22, context hiệu dụng 24.576 trên mọi response | đạt | đạt |
| Nạp hoàn toàn lên GPU (`size_vram == size`), prompt cache 0, thinking rỗng | đạt | đạt |
| Request: 20 lần thử, HTTP 200, `done_reason=stop`, không retry, không lỗi backend/transport | đạt | đạt |
| Cắt cụt, `stop_reason`, slot chưa chạy | không | không |
| Token input min / TB / max | 4.106 / 11.319,4 / 18.866 | 4.512 / 12.435,8 / 20.709 |
| Token output min / TB / max | 51 / 165,45 / 244 | 174 / 258,25 / 576 |
| Output còn dư tối thiểu (yêu cầu ≥ 256) | 780 | 448 |
| Context dư tối thiểu sau dự trữ 1.024 | 4.686 | 2.843 |
| Giây/request min / TB / max | 10,67 / 25,40 / 41,15 | 12,34 / 16,65 / 36,28 |
| Thời gian run đóng băng | 591,3 s | 397,4 s |
| `verify` theo digest, kiểm tra lại snapshot, `reconcile`, re-verify gói bàn giao | đạt | đạt |

Request chậm hơn preflight (Qwen TB 25,40 s so với 12,09 s) sau khi máy khởi động lại; chỉ là quan sát, không ảnh hưởng kết quả cấu trúc. Run chính thức không lấy mẫu VRAM thiết bị; vị trí GPU lấy từ `/api/ps` của từng response.

## 4. Diễn biến và sự cố

### 4.1. Lệch phiên bản Ollama (trước khi chạy)

Trình cập nhật của ứng dụng khay tự nâng Ollama lên 0.40.23. Một preflight tương thích riêng (namespace `preflight`, run `20261218-195834-8172348-{qwen,gemma}-v2-compat-04023`, chạy qua shim chấp nhận đúng 0.40.23) cho thấy mọi cổng kỹ thuật đạt; Qwen giống từng byte, còn Gemma khác 10/20 output thô và 4/20 đáp án số. Nhóm giữ 0.40.22; bộ cài chính thức v0.40.22 được kiểm SHA-256 và chữ ký Ollama Inc. rồi cài đè (không gỡ cài đặt, giữ nguyên model). Shortcut khởi động và bản cập nhật tải sẵn được đưa ra khỏi chỗ cũ, ứng dụng khay tắt suốt lúc chạy. Kết quả 0.40.23 chỉ là bằng chứng bổ sung, không vào lock. Đính chính: “tham số quảng bá khác” của Gemma ở so sánh đó là hiện tượng thứ tự ở §4.2, không phải khác biệt phiên bản.

### 4.2. Thứ tự tham số quảng bá và số lần khởi động server

Lần chạy Step 5 đầu tiên dừng trước suy luận: `host.model_runtime.advertised_parameters` của Qwen khác preflight **chỉ ở thứ tự dòng**, tên và giá trị giống hệt. Ollama 0.40.22 trả các dòng này theo thứ tự cố định trong một tiến trình server nhưng đổi giữa các lần khởi động, còn kiểm tra so sánh chuỗi thô. Theo phê duyệt của sinh viên (lựa chọn 1, tối đa 10 lần khởi động chỉ để xử lý thứ tự), server riêng được khởi động lại; mỗi lần khởi động kiểm tra danh tính sống của hai model **không suy luận** (`/api/version`, `/api/show`) và dừng nếu có bất kỳ khác biệt nào ngoài thứ tự. Không chọn lần khởi động dựa trên câu trả lời sinh ra.

| Lần khởi động | Mục đích | Kết quả |
|---|---|---|
| Launch lần 1 | Step 5 | Qwen lệch thứ tự → dừng, không có run |
| 5 lần chẩn đoán | Xác nhận nguyên nhân (không suy luận) | Thứ tự xoay vòng giữa các lần; log server của 5 lần này không được giữ, chỉ có bảng thứ tự |
| Chọn lần 1 | Trước khi mất điện | Khớp chính xác → launch lần 2 (bị ngắt, §4.3) |
| Chọn phục hồi 1 | Sau khi khởi động lại máy | Chỉ khác thứ tự → dừng |
| Chọn phục hồi 2 | | Khớp chính xác → chạy phục hồi |

Tổng cộng **3 lần khởi động để chọn** (giới hạn 10); mọi log của chúng được giữ trong kho lưu trữ riêng. Bản sửa so sánh không phụ thuộc thứ tự được hoãn tới sau pilot (§7).

### 4.3. Máy tắt đột ngột và phục hồi bằng supersession

Trong Step 6, máy tắt đột ngột (khởi động lại lúc 21:26:03 +07). Run `issue14-official-v2-qwen-01` đã ghi 12/20 candidate (`QA_P0001`–`QA_P0012`, đều `OK`) và 12 attempt, không có `MANIFEST.json`. Run ID chỉ dùng một lần nên không chạy tiếp tại chỗ. Thủ tục phục hồi theo D-06 mục 4:

1. Giữ nguyên thư mục bị ngắt; ghi SHA-256 hai file của nó và kiểm tra lại trước khi chạy phục hồi.
2. Tạo registry phục hồi từ registry khởi chạy đã lưu trữ: lock không đổi; `qwen-01` có `supersession` (replacement `qwen-02`, tham chiếu phê duyệt, lý do) và `admission_registry_sha256` của registry khởi chạy; `qwen-02` đăng ký trước, trạng thái chờ.
3. Chạy lại Step 5 với kiểm tra bổ sung cho run bị ngắt, rồi chạy toàn bộ 20 câu cho Qwen dưới `qwen-02` và 20 câu cho Gemma. Không sinh lại có chọn lọc.
4. `reconcile` báo `qwen-01` là `interrupted` trong `superseded_runs`; chỉ hai run active vào mẫu số 40.

So sánh chỉ đọc: cả 12 output của `qwen-01` giống từng byte output tương ứng của `qwen-02`, số token input cũng giống. Phê duyệt supersession là chỉ thị của sinh viên; nhóm chưa review sự cố này.

## 5. Tái lập so với preflight

| Model | Token input giống preflight | Output thô giống preflight |
|---|---:|---:|
| Qwen | 20/20 | 20/20 |
| Gemma | 20/20 | 19/20 |

Gemma `QA_P0002`: cùng biểu thức (`([bs_no_phai_tra|2024] / [bs_tong_cong_nguon_von|2024]) * 100`), cùng bằng chứng, cùng 19.795 token input; đáp án đã viết đổi 101,47 → 101,77, output 279 → 266 token. Vậy ngay cả khi cùng phiên bản, cấu hình và host, output của Gemma có thể khác giữa các phiên server; phép lặp lạnh preflight chỉ phủ `QA_P0001`. Không khẳng định tái lập từng byte ngoài các so sánh đã ghi.

## 6. D-10: tự lưu giữ và ủy quyền

Pilot chạy theo sửa đổi D-10 do sinh viên thông qua ngày 18/12/2026. Ủy quyền được ghi nguyên văn trong hồ sơ khởi chạy của sinh viên:

> I explicitly authorize the simplified D-10 procedure and execution of the Official D3 Pilot. [...] Record my explicit authorization and the use of self-custody. Do not claim team approval or independent custody that did not occur.

- Bỏ custodian riêng, phân phối digest qua kênh độc lập và checkpoint của custodian. Người vận hành tự tạo, kiểm tra, chốt và lưu trữ các registry bằng đúng các lệnh đã duyệt; mỗi digest được tính một lần từ byte đã lưu trữ và ghi vào hồ sơ khởi chạy trước khi dùng.
- **Công bố bắt buộc:** registry do người vận hành tự lưu giữ; digest không được phân phối độc lập; các kiểm tra toàn vẹn phát hiện thay đổi ngẫu nhiên và lệch cấu hình, không chống được việc người vận hành cố ý sửa. Claude Code là công cụ của người vận hành, không phải custodian độc lập.
- **Nhóm chưa phê duyệt** sửa đổi D-10, ủy quyền chạy hay supersession; chưa chỉ định reviewer độc lập.
- Giữ nguyên: lock môi trường và cấu hình, các pin dataset/prompt/roster/preflight, mọi kiểm tra do code thực thi, output thô và đã parse, chính sách G1/D-06.

## 7. Giới hạn và việc còn mở

- **Trong mẫu.** 20 câu pilot đã dùng để phát triển prompt; 40/40 là kết quả kỹ thuật trong mẫu. Đo ngoài mẫu đầu tiên là roster DEV.
- **Hợp lệ cấu trúc ≠ đúng tài chính.** Chấm đáp án, bằng chứng và phân loại lỗi tự nhiên (gồm answer-program inconsistency và abstention không căn cứ) do B0/B1/B2/P1 và evaluator thực hiện.
- **Kiểm tra host phụ thuộc thứ tự.** Cần so sánh `advertised_parameters` theo tên và giá trị (không theo thứ tự dòng) trước DEV; hoãn theo chỉ thị, cần test và CI riêng.
- **Độ tin cậy vận hành.** Một lần mất điện giữa run; một lần HTTP 500 lịch sử ở preflight. Tắt ứng dụng khay và cập nhật tự động trong mọi phiên chính thức.
- **B2.** Ba lỗi số học từng chặn chấm điểm B2 chính thức đã được sửa ở upstream (#61, `81e42f0`, đã vào `main`; GENERATION_POLICY §10). Nhánh này đã đồng bộ bản sửa. Tràn số khi đổi về đơn vị chuẩn nay cho REJECT `CALC_ERROR` thay vì đưa giá trị vô hạn vào bản ghi. Candidate đóng băng không bị ảnh hưởng. Chấm điểm B2 trên chúng là bước sau.

## 8. Bàn giao và review độc lập

Hiện vật cục bộ (gitignore, chia sẻ qua kho riêng của nhóm): `data/cache/candidates/official/pilot_pr52_01398f3184e7/` (ba thư mục run), `outputs/official-issue14/` (registry khởi chạy, phục hồi, snapshot, cuối; biên nhận phiên; gói `candidate-handoff` có `package-reconciliation.json`). Kho lưu trữ riêng của người vận hành giữ bản byte gốc của các registry, hồ sơ khởi chạy với các digest, checksum run bị ngắt, log server từng lần khởi động và script đã chạy.

Reviewer độc lập (không phải người vận hành) kiểm tra: (1) SHA-256 các registry khớp hồ sơ khởi chạy và §2; (2) `verify --namespace official` cho hai run active theo digest manifest ở §2; (3) `reconcile --registry final-registry.json --expected-registry-hash sha256:1a5291f8…ceba9` cho `assigned 40`, `parsed_ok 40`, `qwen-01` ở `superseded_runs`; (4) checksum của `qwen-01` khớp hồ sơ; (5) tính đầy đủ của phần công bố ở §4 và §6.
