# FORMULA_POLICY: contract khoa học cho P1 (issue #1)

Trạng thái: **v1.4, 22/12/2026, ĐÓNG BĂNG** (tag `method-v1.0`, #27) (v1.0 chốt 08/12; v1.1 09/12; v1.2 12/12; v1.3 17/12; thay đổi xem mục 10–14). Ngày 30/12 thêm mục 14 về mã vận hành của B1 (D-09); P1, Question Spec và B2 không đổi. · Owner: Linh · Căn cứ: kế hoạch v7 mục 1, 4, 5 và PROJECT_CONTEXT mục 4.3, 9.

Tài liệu này là contract chung để mọi người code cùng một cách hiểu:

- **Long** dùng mục 3, 4, 6, 7 để làm schema candidate, các check và orchestrator.
- **Trang** dùng mục 2, 5, 7 cho gold policy, auto-label và evaluator.
- **Nhân** dùng mục 2, 5 để sinh gold độc lập. `generate_gold_qa.py` **không import** code P1; chỉ dùng chung định nghĩa viết trong tài liệu này.

Thay đổi contract sau khi chốt phải tăng version (`v0.x` → `v1.0`) và báo nhóm. Không sửa contract sau khi đã nhìn kết quả TEST.

Các quyết định chốt ngày 08/12 được ghi lại ở mục 9; thay đổi của v1.1 ở mục 10, của v1.2 ở mục 11, của v1.3 ở mục 12.

---

## 1. Câu hỏi nghiên cứu (khóa)

| Mã | Câu hỏi | Cách trả lời |
|----|---------|--------------|
| RQ1 | LLM tự kiểm tra (B1) phát hiện bao nhiêu lỗi tự nhiên trong câu trả lời QA tài chính tiếng Việt? | FAR, FRR, Accepted Precision, coverage trên lỗi tự nhiên. |
| **RQ2 (chính)** | P1 (Question Specification + Formula Registry + Evidence/Period/Unit + Calculation) có giảm **FAR** so với B1/B2 **ở mức answer coverage tương đương** không? | Cùng candidate cache; matched hoặc nearest-matched coverage; bootstrap ghép cặp theo `question_id`. |
| RQ3 | Evidence/Period, Formula và Unit Checks phát hiện nhóm lỗi nào, và làm tăng ABSTAIN bao nhiêu? | Ablation E3 trên dev (3 nhóm), FA/FR theo reason code, `spec_unknown_rate`, `abstain_by_reason`. |

RQ2 là **giả thuyết cần kiểm định**, không phải kết quả định trước.

---

## 2. Bốn phép toán trong phạm vi

Ký hiệu: `v(m, t)` là giá trị ô của chỉ tiêu `m`, kỳ `t`, trong **cùng một bảng logic** (1 công ty × 1 loại báo cáo × 1 scope). Mọi phép toán chỉ dùng ô trong bảng logic đó.

| Phép toán | Công thức chuẩn | Vai trò toán hạng | Đơn vị output |
|-----------|-----------------|-------------------|---------------|
| `lookup` | `v(m, t)` | `value`: (m, t) | Đơn vị của ô; đổi sang đơn vị câu hỏi yêu cầu nếu có (vd "bao nhiêu tỷ đồng"). |
| `difference` | `v(m, t_cmp) − v(m, t_base)` | `compare`: (m, t_cmp); `base`: (m, t_base) | Đơn vị tiền của ô (VND sau chuẩn hóa). |
| `growth` | `(v(m, t_cmp) − v(m, t_base)) / v(m, t_base) × 100` | `compare`, `base`; **mẫu số bắt buộc là `base`** | `percent` (số phần trăm, vd 25 nghĩa là 25%). |
| `share_margin` | `v(m_part, t) / v(m_whole, t) × 100` | `part`: (m_part, t); `whole`: (m_whole, t); cùng kỳ `t` | `percent`. |

### 2.1. Quy ước bắt buộc

1. **Kỳ gốc và kỳ so sánh.**
   - "X năm B so với năm A" → `base = A`, `compare = B`.
   - "từ năm A đến năm B" → `base = A`, `compare = B`.
   - Hai năm mà câu hỏi không nói rõ chiều → **`UNKNOWN`** (`SPEC_UNKNOWN` → ABSTAIN), theo quy tắc "không chắc thì không đoán" ở mục 3. Câu hỏi gold **luôn** phải nói rõ chiều. *(v1.1, chờ Nhân xác nhận)*
2. **Dấu của `difference`.** Kết quả có dấu, `compare − base`. Câu hỏi "giảm bao nhiêu" có thể được trả lời bằng độ lớn dương; khi đó so `|answer|` với `|compare − base|` và kiểm hướng (giảm thì `compare < base`). Sai hướng là `WRONG_FORMULA_ORDER`.
   - Áp dụng tương tự cho `growth` ("giảm bao nhiêu %"): đáp án dương được chấp nhận nếu tăng trưởng thực tế < 0 và `|answer|` khớp `|growth|`; sai hướng là `WRONG_FORMULA_ORDER`. *(v1.1)*
   - **Hướng và dấu của đáp án trong P1** *(v1.3)*. Nguyên tắc chung: chỉ chấp nhận đáp án **không thể đọc thành một hướng sai** so với dữ liệu. Kết quả được xét theo chiều `compare − base`; nếu chương trình viết `base − compare` thì đổi dấu trước khi xét.
     - Câu hỏi "giảm" (`direction = decrease`): dữ liệu phải thực sự giảm (`compare < base`). Khi đó chấp nhận cả đáp án có dấu (âm) lẫn độ lớn (dương). Nếu dữ liệu tăng thì mọi đáp án, âm hay dương, đều khẳng định một mức giảm không có thật: `WRONG_FORMULA_ORDER`.
     - Câu hỏi "tăng" hoặc không nói chiều: đáp án phải cùng dấu với kết quả. Ví dụ dữ liệu giảm 20% thì đáp án −20% được chấp nhận (chỉ có một cách đọc là "giảm 20%"), còn +20% là sai: `CALC_MISMATCH`.
     - Đáp án 0 hoặc kết quả 0 không xét dấu.
     - **Ngoại lệ: dữ liệu không đổi** (`compare = base`, với `growth` thì `base > 0`) *(v1.3, làm rõ 21/12)*. Câu hỏi "giảm" có đáp án 0 được **ACCEPT**, dù dữ liệu không thực sự giảm: 0 không có dấu nên không đọc thành hướng sai, và gold (GOLD_POLICY v0.5) so `|answer|` với `|gold|` = 0 nên cũng coi là đúng; REJECT ở đây sẽ tạo false reject so với gold. Đáp án khác 0 trên dữ liệu không đổi là `CALC_MISMATCH` (REJECT), với mọi cách hỏi. Áp dụng cho cả `difference` và `growth`. Chốt với Long trong review #62.
     - Sai dấu dùng `CALC_MISMATCH`, không có code riêng: sai dấu là một dạng kết quả lệch đáp án. Lý do ghi trong `details`.
     - `lookup` và `share_margin` (vd lợi nhuận âm, biên âm): đáp án phải cùng dấu với giá trị trong bảng, sai dấu là `CALC_MISMATCH`.
     - B2 vẫn so độ lớn (mục 4.3), không áp dụng quy tắc này.
3. **`growth`:**
   - `v(base) = 0`: không xác định, ra `UNDEFINED_BASE_ZERO` → ABSTAIN. Nhân không sinh câu hỏi dạng này.
   - `v(base) < 0`: **ngoài phạm vi** (ý nghĩa % mơ hồ). Nhân không sinh câu hỏi; P1 ra `OUT_OF_SCOPE_OPERATION` → ABSTAIN.
   - Chỉ 2 kỳ. Tăng trưởng bình quân nhiều năm (CAGR) ngoài phạm vi.
4. **`share_margin`** chỉ dùng các cặp (part, whole) có trong **Formula Registry** (mục 2.2). Cặp không có trong registry → `OUT_OF_SCOPE_OPERATION` → ABSTAIN. Yêu cầu `v(whole) > 0`.
5. **Không trộn** scope (riêng/hợp nhất), loại kỳ (năm/quý) hay công ty trong một phép toán.

### 2.2. Formula Registry cho `share_margin` (bản đầu)

`item_code` lấy từ `data/audit/unit_audit.csv` (nguồn A, HF `v1.0.0`). Nguồn A dùng nhãn của nhà cung cấp ("Doanh số thuần", "Lãi gộp"…), không phải nhãn VAS in trên BCTC, nên việc ánh xạ nhãn A ↔ dòng trên PDF do D4 của Nhân (#9) xác nhận.

| Tên trong câu hỏi | part (`item_code`) | whole (`item_code`) | Statement |
|-------------------|--------------------|---------------------|-----------|
| biên lợi nhuận gộp | Lợi nhuận gộp về bán hàng và cung cấp dịch vụ (`is_lai_gop`) | Doanh thu thuần về bán hàng và cung cấp dịch vụ (`is_doanh_so_thuan`) | Kết quả kinh doanh |
| biên lợi nhuận ròng / biên LNST | Lợi nhuận sau thuế thu nhập doanh nghiệp (`is_lai_lo_thuan_sau_thue`) | Doanh thu thuần (`is_doanh_so_thuan`) | Kết quả kinh doanh |
| tỷ trọng X trong tổng tài sản | X (một khoản mục con của tài sản) | Tổng cộng tài sản (`bs_tong_tai_san`; một số mã dùng `bs_tong_cong_tai_san`) | Cân đối kế toán |
| tỷ trọng X trong tổng nguồn vốn | X: nợ phải trả (`bs_no_phai_tra`) hoặc vốn chủ sở hữu (`bs_von_chu_so_huu_4d280b22`) | Tổng cộng nguồn vốn (`bs_tong_cong_nguon_von`) | Cân đối kế toán |

**Đã chốt:** v1.0 **không** thêm biên lợi nhuận trước thuế hay biên lợi nhuận hoạt động: ở nguồn A các dòng lợi nhuận hoạt động có nhiều tên khác nhau, dễ mơ hồ. Chỉ xem xét lại sau G2 nếu còn thời gian, và khi đó phải tăng version.

### 2.3. Ngoài phạm vi (P1 trả `OUT_OF_SCOPE_OPERATION` → ABSTAIN; không sinh gold)

- ROE, ROA, EPS tự tính, P/E và mọi chỉ số dùng **bình quân** đầu kỳ/cuối kỳ hoặc có nhiều cách tính.
- CAGR, tăng trưởng nhiều kỳ, TTM, số liệu quý.
- So sánh giữa hai công ty, giữa riêng và hợp nhất.
- Chỉ tiêu do nhà cung cấp tự tính mà không truy được về ô BCTC gốc (theo audit D4 của Nhân).
- **Trong pilot (theo quyết định nguồn D2):** mọi câu hỏi về EPS, EBIT, EBITDA, kể cả `lookup`, cho tới khi D4 (#9) xác nhận các dòng này. Question Spec ra `OUT_OF_SCOPE`. `VND_per_share` vẫn giữ trong enum để dùng sau D4. *(v1.1, review 12/12)*

---

## 3. Question Specification

Schema đầy đủ: [`schemas/question_spec_schema.json`](../schemas/question_spec_schema.json).

**Input được phép nhìn:** `question_vi` cùng metadata nhìn thấy của bảng (`ticker`, `statement`, `scope`, `years`, danh sách `item_name` và `item_code`). **Không** nhận candidate, không nhận gold.

| Trường | Ý nghĩa |
|--------|---------|
| `question_id` | Khóa nối với candidate. |
| `status` | `OK`, `UNKNOWN` (không hiểu một trường thiết yếu) hoặc `OUT_OF_SCOPE`. |
| `operation` | `lookup`, `difference`, `growth`, `share_margin` hoặc `UNKNOWN`. |
| `operand_requirements` | Danh sách `{role, item, period}`; `role` thuộc `value`, `base`, `compare`, `part`, `whole`. Đây là thứ Formula Check dùng để so vai trò toán hạng. |
| `scope` | `separate`, `consolidated` hoặc `UNKNOWN`. Lấy từ câu hỏi nếu nêu rõ, nếu không thì từ metadata bảng. |
| `output_unit` | `VND`, `percent`, `VND_per_share` hoặc `UNKNOWN`; kèm `requested_scale` nếu câu hỏi yêu cầu (vd `billion`). |
| `direction` | `increase`, `decrease` hoặc `none` (chỉ dùng cho `difference`/`growth`). |
| `unknown_fields` | Danh sách trường không xác định được. |
| `parser` | `method` (`rules` hoặc `llm`), `version`; nếu `llm` thì bắt buộc `model_id`, `prompt_hash`, `temperature`. |

**Ràng buộc khi `status = OK`** *(v1.1, review 12/12)*:

- `output_unit` khác `UNKNOWN`; `growth` và `share_margin` là `percent`, `difference` là `VND`. Schema kiểm.
- `difference`/`growth`: `base` và `compare` cùng chỉ tiêu, khác năm. `share_margin`: `part` và `whole` cùng năm. JSON Schema không so được hai phần tử trong mảng, nên parser bảo đảm và có test riêng (`tests/test_question_spec.py`).

**Quy tắc:** không chắc thì ghi `UNKNOWN`, không đoán. Spec `UNKNOWN` ở trường thiết yếu, nếu không có lỗi nào khác được chứng minh, dẫn tới ABSTAIN với `SPEC_UNKNOWN`.

### 3.1. Từ khóa nhận dạng phép toán (rules-first, bản đầu)

| Phép toán | Mẫu câu tiếng Việt |
|-----------|--------------------|
| `growth` | "tăng/giảm bao nhiêu phần trăm", "tăng trưởng bao nhiêu %", "tốc độ tăng trưởng", "tăng/giảm … %" |
| `difference` | "tăng/giảm bao nhiêu" (không có %), "chênh lệch", "nhiều hơn/ít hơn bao nhiêu" |
| `share_margin` | "chiếm bao nhiêu %", "tỷ trọng", "biên lợi nhuận …", "tỷ lệ … trên …" |
| `lookup` | "là bao nhiêu", "bằng bao nhiêu", "đạt bao nhiêu" (một kỳ, không so sánh) |

"tăng/giảm" đi kèm % thì là `growth`; không kèm % thì là `difference`. Danh sách này sẽ mở rộng trên **dev**, không mở rộng sau khi nhìn TEST.

---

## 4. Contract safe executor (`calculation.py`) và B2

### 4.1. Input chương trình

Candidate khai báo chương trình dạng cây JSON. Long chốt tên trường trong `candidate_schema.json`; executor yêu cầu tối thiểu như sau:

```json
{"op": "mul", "args": [
  {"op": "div", "args": [
    {"op": "sub", "args": [{"ref": {"item_code": "NET_REVENUE", "year": 2025}}, {"ref": {"item_code": "NET_REVENUE", "year": 2024}}]},
    {"ref": {"item_code": "NET_REVENUE", "year": 2024}}
  ]},
  {"const": 100}
]}
```

- **Lá:** `{"ref": {...}}` (ô bảng; executor thay bằng giá trị từ bảng nhìn thấy, kèm đơn vị của ô) hoặc `{"const": số}` (hằng, không đơn vị).
- **Whitelist `op`:** `add`, `sub`, `mul`, `div`, `neg`. Không có op nào khác, không `eval`, không chạy chuỗi code. Nếu candidate chỉ có biểu thức dạng chuỗi, parser chuyển sang cây bằng `ast` với whitelist (`BinOp` gồm `+ - * /`, `UnaryOp -`, số, tên ô đã khai báo); mọi node khác bị từ chối.
- Độ sâu cây tối đa 10, tối đa 20 lá; kiểm **trước** khi chạy.
- **Toán hạng phải là `ref`** *(v1.1)*. `const` chỉ được là `100` hoặc hệ số scale (`1e3`, `1e6`, `1e9`). Chương trình thiếu `ref` cho một toán hạng mà spec yêu cầu (vd chép số cứng vào `const`) thì P1 không ACCEPT: `PROGRAM_NOT_GROUNDED` → ABSTAIN. B2 vẫn chạy bình thường (đúng bản chất calculation-only).
- **Ngoại lệ duy nhất: hằng số `1` trong `growth`** *(v1.3)*. `(v(m, t1) / v(m, t2) − 1) × 100` tương đương `(v(m, t1) − v(m, t2)) / v(m, t2) × 100` và rất phổ biến trong output của LLM. Hằng số `1` được coi là có căn cứ khi **đồng thời**:
  - câu hỏi là `growth`;
  - **toàn bộ** chương trình, sau khi bỏ các phép nhân/chia với `100` hoặc hệ số scale, có dạng `v(m, t1) / v(m, t2) − 1`: cùng một chỉ tiêu, hai năm khác nhau;
  - công thức `growth` của Formula Registry nhận ra chương trình.

  Số `1` ở bất kỳ chỗ nào khác (vd `1 − b/c`, `× 1`, hai số `1`, hoặc trong câu `difference`, `share_margin`, `lookup`) vẫn là `PROGRAM_NOT_GROUNDED`. Năm và mẫu số đúng hay sai do Formula check xét như mọi chương trình khác.
- JSON đầu vào chứa `NaN`/`Infinity` bị từ chối khi parse (`INVALID_EXPR`); executor vẫn kiểm `NON_FINITE` cho giá trị trung gian.

### 4.2. Output và lỗi

```json
{"status": "OK", "value": 25.0, "unit": "percent_or_ratio", "error_code": null}
```

| `error_code` | Khi nào |
|--------------|---------|
| `INVALID_EXPR` | Cú pháp sai, op ngoài whitelist, vượt độ sâu hoặc số lá. |
| `REF_NOT_FOUND` | `ref` không có trong bảng nhìn thấy. |
| `DIV_BY_ZERO` | Mẫu số bằng 0. |
| `NON_FINITE` | Kết quả hoặc giá trị trung gian là NaN/Inf. |
| `UNIT_MISMATCH` | Cộng/trừ hai đại lượng khác đơn vị (vd VND với %) hoặc khác scale chưa chuẩn hóa. |

Đơn vị: `add`/`sub` yêu cầu cùng đơn vị. `div` cho hai đại lượng cùng đơn vị ra tỷ lệ không đơn vị. `mul` với `const 100` biến tỷ lệ thành `percent`.

**Quy tắc đổi đơn vị** *(v1.3)*. Executor theo dõi đơn vị của mỗi giá trị gồm loại (tiền, tỷ lệ, EPS) và scale; giá trị ở đơn vị chuẩn là `value × scale`.
- **Trong chương trình**, nhân hoặc chia cho `100`, `1e3`, `1e6`, `1e9` là **đổi đơn vị**, không làm đổi đại lượng. Vì vậy `(c − b) / b × 100`, `100 × (c − b) / b` và `(c × 100 − b × 100) / b` đều là 25%; `v / 1e9` là cùng số tiền tính bằng tỷ.
- **Kết quả cuối** phải ở một đơn vị người đọc dùng: tỷ lệ là phân số (scale 1) hoặc phần trăm (0,01); tiền là đồng, nghìn, triệu hoặc tỷ. Hệ số còn thừa là **phép tính thật**: giá trị được đọc ở đơn vị hợp lệ gần nhất (theo log10). Ví dụ `(c − b) / b × 100 × 100` là 2500%, không phải 25%; một ô tiền nhân 100 là 100 lần số tiền đó.
- Hằng số khác (vd chia 2 để lấy trung bình) luôn là phép tính thật.
- Kết quả hữu hạn ở đơn vị của nó nhưng tràn số khi đổi về đơn vị chuẩn, hoặc khi đổi tỷ lệ sang điểm phần trăm, là `NON_FINITE` / `CALC_ERROR`.
- Formula check so chương trình với công thức chuẩn: chương trình bằng công thức nhân 10^n với n ≠ 0 thì báo `WRONG_UNIT_SCALE` nếu hệ số đến từ hằng số scale, còn lại là `WRONG_FORMULA_OPERATION` (vd cộng cùng một ô 10 lần).

### 4.3. B2 (calculation-only)

- Chạy executor trên chương trình của candidate.
  - Lỗi executor: REJECT, `CALC_ERROR`.
  - Kết quả lệch đáp án ghi ra quá dung sai (mục 5): REJECT, `CALC_MISMATCH`.
  - Khớp: ACCEPT.
  - Candidate không có chương trình parse được: ABSTAIN, `NO_PROGRAM`.
  - Có chương trình nhưng không có đáp án số (hoặc đáp án không hữu hạn): REJECT, `NO_ANSWER`. *(v1.2)*
- B2 **không** kiểm công thức có đúng ý nghĩa câu hỏi không. Ví dụ `(500 − 400) / 500 × 100 = 20` sẽ được B2 ACCEPT; đó là điểm khác với P1.
- B2 so **độ lớn** (mục 2.1), nên không bắt được sai chiều tăng/giảm: chương trình `base − compare` với đáp án dương cho câu hỏi "tăng" vẫn được ACCEPT. B2 ghi `signs_agree` vào output để phân tích. P1 bắt lỗi này bằng `WRONG_FORMULA_ORDER` (Formula check). Đây là hạn chế đã biết của baseline, ghi vào phần thảo luận. *(v1.2)*
- Ít nhất 12 unit test: mỗi op, mỗi `error_code`, dung sai, ví dụ sai mẫu số được B2 chấp nhận.

---

## 5. Đơn vị và dung sai (dùng chung cho P1, B2, gold và evaluator)

| Loại | Đơn vị chuẩn | Quy đổi |
|------|--------------|---------|
| Tiền | `VND` | nghìn = 1e3, triệu = 1e6, tỷ = 1e9. |
| Tỷ lệ | `percent` (25 nghĩa là 25%) | Đáp án dạng 0,25 khi đơn vị khai báo là `percent` là sai scale: `WRONG_UNIT_SCALE`. |
| EPS | `VND_per_share` | Không cộng/trừ với tiền tổng. |

Đơn vị của ô phải lấy từ `unit_audit` của Nhân. Ô có đơn vị `UNKNOWN` thì không ACCEPT được: `METADATA_UNKNOWN` → ABSTAIN, trừ khi có lỗi khác đã được chứng minh.

**Scope không rõ** *(v1.1)*: nếu câu hỏi **không** yêu cầu scope cụ thể và scope của bảng là `UNKNOWN` (nguồn A), P1 không ABSTAIN vì lý do này mà gắn cờ `SCOPE_UNVERIFIED` (báo cáo riêng, không ảnh hưởng verdict). Nếu câu hỏi yêu cầu riêng/hợp nhất mà bảng `UNKNOWN` → `METADATA_UNKNOWN` → ABSTAIN.

Câu hỏi mang cờ `SCOPE_UNVERIFIED` thuộc mức `SOURCE_A_ONLY` (quyết định D2): **không vào TEST**, không tính vào FAR, FRR hay coverage của TEST. Kết quả trên các câu này chỉ báo riêng, dưới nhãn "scope chưa xác minh". *(v1.1, review 12/12)*

**Dung sai so khớp số** (chốt cùng Trang 08/12; sửa ở v1.1, *chờ Trang xác nhận*):
- `percent`: `|answer − đúng| ≤ max(0,1; min(h; 0,5))` điểm phần trăm.
- Tiền và EPS: sau khi đổi về đơn vị chuẩn, `|answer − đúng| ≤ 0,5% × |đúng|`. **Không dùng `h`.**
- `h` = nửa đơn vị của chữ số cuối mà candidate ghi ra (vd "25,3%" → h = 0,05; "19%" → h = 0,5). Chỉ dùng `h` khi đáp án có **≥ 2 chữ số có nghĩa**; đáp án 1 chữ số có nghĩa (vd "5%") chỉ dùng mức cố định 0,1.
- **Đếm chữ số có nghĩa:** bỏ các số 0 ở đầu. Số 0 ở cuối **phần nguyên** không tính ("1200" có 2 chữ số có nghĩa, "20%" có 1); số 0 ở cuối **phần thập phân** có tính ("1,0" có 2, "20,0%" có 3).
- Lý do (review 12/12): `h` theo cách candidate ghi số nên ghi thô thì được nới rộng. Với tiền, "1,0 tỷ" sẽ được lệch 5%, quá rộng cho RQ2 (FAR), nên tiền chỉ dùng ±0,5%. Bảng cho số đồng chính xác, nên đáp án tiền làm tròn thô hơn 0,5% (vd "1,2 tỷ" khi đúng là 1,24 tỷ, lệch 3,2%) bị coi là sai giá trị. Với `percent`, trần 0,5 điểm vẫn cho phép làm tròn tới số nguyên phần trăm ("19%" cho 19,37%), là cách trả lời rất phổ biến; lỗi công thức (vd sai mẫu số) thường lệch xa hơn nhiều và do Formula Check bắt, không dựa vào dung sai.
- v1.0 ghi rằng 0,5% đủ cho làm tròn "1,2 tỷ"; điều đó sai (1,2 so với 1,24 lệch 3,2%). v1.1 quyết định không nới cho trường hợp này.
- Theo quyết định nguồn D2, EPS chưa vào pilot cho tới khi xong D4; trong pilot, mức 0,5% thực tế chỉ áp cho tiền.

Gold, B2 và P1 phải dùng **đúng một** bộ dung sai này.

Căn cứ: FinGround dùng ±0,5% để xử lý làm tròn khi tính lại công thức; VeriFin đặt dung sai theo độ chính xác được công bố của số liệu (Guo et al., 2026; Hall et al., 2026). Xem `docs/related_work/VeriFin_FinGround_review.md`.

---

## 6. Reason codes (dùng chung)

| Code | Nhóm check | Hệ quả |
|------|------------|--------|
| `EVIDENCE_NOT_FOUND` | Evidence | REJECT: ô spec yêu cầu **có** trong bảng nhìn thấy nhưng candidate dẫn ô không tồn tại. |
| `WRONG_OPERAND_ITEM` | Evidence | REJECT |
| `WRONG_PERIOD` | Period | REJECT |
| `WRONG_SCOPE` | Period/Scope | REJECT |
| `WRONG_FORMULA_OPERATION` | Formula | REJECT |
| `WRONG_FORMULA_DENOMINATOR` | Formula | REJECT |
| `WRONG_FORMULA_ORDER` | Formula | REJECT |
| `CALC_MISMATCH` | Calculation | REJECT: kết quả lệch đáp án quá dung sai, kể cả sai dấu (mục 2.1). *(v1.3)* |
| `CALC_ERROR` | Calculation | REJECT |
| `NO_ANSWER` | Calculation | REJECT: candidate không có đáp án số parse được. Không có đáp án thì không thể đúng. Gold (GOLD_POLICY #51) dùng cùng tên và cùng hệ quả. *(v1.2)* Đáp án không hữu hạn hoặc quá lớn để biểu diễn (vd 10^400) cũng là `NO_ANSWER`. Nếu candidate **không có cả chương trình lẫn đáp án**: B2 ra ABSTAIN (`NO_PROGRAM`), còn P1 và gold ra REJECT (`NO_PROGRAM` + `NO_ANSWER`). *(v1.3)* |
| `WRONG_UNIT_SCALE` | Unit | REJECT |
| `WRONG_UNIT_TYPE` | Unit | REJECT |
| `MISSING_EVIDENCE` | Evidence | ABSTAIN: ô spec yêu cầu **không có** trong bảng nhìn thấy (kể cả khi candidate có dẫn), có dòng nhưng `value` rỗng (`null`) *(v1.3)*, hoặc candidate không khai báo ô nào. Không che các lỗi REJECT độc lập (mục 7). |
| `PROGRAM_NOT_GROUNDED` | Calculation | ABSTAIN: toán hạng spec yêu cầu không được lấy qua `ref` (mục 4.1). *(v1.1)* |
| `METADATA_UNKNOWN` | Period/Unit | ABSTAIN |
| `SPEC_UNKNOWN` | Question Spec | ABSTAIN |
| `OUT_OF_SCOPE_OPERATION` | Question Spec/Formula | ABSTAIN |
| `UNDEFINED_BASE_ZERO` | Formula | ABSTAIN |
| `NO_PROGRAM` | Calculation | ABSTAIN |

Bảng này là tập mã của P1, B2 và gold. B1 còn có thêm mã vận hành `VERIFIER_OUTPUT_INVALID`, không nằm trong bảng (mục 14).

---

## 7. Quy tắc verdict

1. Có ít nhất một code dẫn tới **REJECT** → **REJECT**. Liệt kê mọi code tìm được, kể cả code ABSTAIN.
   - **Thiếu bằng chứng không che lỗi độc lập** *(v1.3, phương án (b) trên #56)*. Khi bảng thiếu ô spec yêu cầu (`MISSING_EVIDENCE`), các check vẫn chạy tiếp và vẫn báo những lỗi candidate tự gây ra mà không phụ thuộc ô bị thiếu: sai chỉ tiêu (`WRONG_OPERAND_ITEM`), thay năm yêu cầu bằng một năm có trong bảng (`WRONG_PERIOD`), sai công thức, `NO_ANSWER`. Có lỗi như vậy thì REJECT. Căn cứ: PROJECT_CONTEXT mục 6 ("ABSTAIN chỉ khi … không có lỗi xác định để REJECT") và mục 9 case 7. Riêng việc dẫn một ô bảng không có **không** tính là `EVIDENCE_NOT_FOUND` khi còn thiếu ô bắt buộc: đó là thiếu dữ liệu nguồn, không phải lỗi của candidate. Tập U chỉ ABSTAIN khi candidate không có lỗi độc lập nào, cùng hướng với GOLD_POLICY (tập U). Khác biệt còn lại: gold thấy bảng gốc nên phân biệt được ô bị loại khỏi context với ô không có cả trong bảng gốc (`EVIDENCE_NOT_FOUND`); P1 chỉ thấy bảng nhìn thấy nên không báo trường hợp sau.
2. Không có code REJECT nhưng có code dẫn tới **ABSTAIN** → **ABSTAIN**.
3. Mọi check áp dụng đều `PASS` → **ACCEPT**.

Thứ tự: **REJECT > ABSTAIN > ACCEPT**. Mỗi check trả `PASS`, `FAIL`, `UNKNOWN` hoặc `NOT_APPLICABLE`.

---

## 8. Ví dụ minh họa (số giả định)

Bảng: Doanh thu thuần năm 2024 = 400, năm 2025 = 500 (tỷ VND, scope hợp nhất đã xác minh).
Câu hỏi: *"Doanh thu thuần năm 2025 tăng bao nhiêu phần trăm so với năm 2024?"*
Spec: `operation = growth`, `base` = (Doanh thu thuần, 2024), `compare` = (Doanh thu thuần, 2025), `output_unit = percent`.

| Candidate | Chương trình | Đáp án | B2 | P1 | Reason codes |
|-----------|--------------|--------|----|----|--------------|
| Đúng | `(v2025 − v2024) / v2024 × 100` | 25% | ACCEPT | **ACCEPT** | — |
| Sai mẫu số | `(v2025 − v2024) / v2025 × 100` | 20% | ACCEPT | **REJECT** | `WRONG_FORMULA_DENOMINATOR` |
| Sai năm | dùng giá trị năm 2023 thay cho 2024 | 31,6% | ACCEPT | **REJECT** | `WRONG_PERIOD` |
| Tính sai | `(500 − 400) / 400 × 100` | 30% | REJECT | **REJECT** | `CALC_MISMATCH` |
| Sai scale | đúng công thức | 0,25 (%) | REJECT | **REJECT** | `WRONG_UNIT_SCALE` |
| Thiếu bằng chứng | bảng nhìn thấy không có năm 2024 | 25% | REJECT (`CALC_ERROR` vì `REF_NOT_FOUND`) | **ABSTAIN** | `MISSING_EVIDENCE` |

Ở dòng sai năm, bảng có thêm năm 2023 = 380. Fixture `tests/fixtures/candidates_mock.jsonl` (#50) dùng cùng số liệu nhưng ghi năm 2021–2023; đó là số giả định, không ảnh hưởng. Ở dòng sai scale, B2 ra REJECT vì giá trị tính được (25) lệch đáp án ghi ra (0,25).

Ở dòng thiếu bằng chứng, B2 và P1 cho kết quả khác nhau; đây là hành vi đúng của từng phương pháp, không phải lỗi. Nếu candidate ở dòng này còn dùng năm 2023 thay cho 2024 (năm 2023 có trong bảng), P1 ra **REJECT** với `WRONG_PERIOD` + `MISSING_EVIDENCE` (mục 7). *(v1.3)*

---

## 9. Việc còn mở

**Đã chốt (08/12/2026, v1.0):**

- [x] Dung sai mục 5: giữ ±0,1 điểm phần trăm cho `percent`; ±0,5% tương đối cho tiền (và EPS khi được đưa vào sau D4).
- [x] ~~Quy ước kỳ gốc mục 2.1: không nói rõ chiều → `base` là năm sớm hơn.~~ Thay ở v1.1 (mục 10).
- [x] Registry mục 2.2: không thêm biên LN trước thuế / biên LN hoạt động ở v1.0.
- [x] Nguồn dữ liệu: A + C (duyệt trên #45); `item_code` của registry điền theo `unit_audit.csv`.

**Còn mở (không chặn G0):**

- [ ] D4 (#9) xác nhận ánh xạ nhãn nguồn A ↔ dòng VAS trên PDF cho các `item_code` ở mục 2.2.
- [ ] Long đối chiếu mục 4.1 với `candidate_schema.json` (#4, #14), gồm quy tắc `ref`/`const` của v1.1.
- [ ] Nhân xác nhận điểm B, Trang xác nhận điểm G ở mục 10.

---

## 10. Thay đổi v1.1 (09/12/2026)

Căn cứ: review ngoài về contract v1.0. Chưa có kết quả TEST nào, nên không vi phạm quy tắc khóa.

| Điểm | Mục | Thay đổi |
|------|-----|----------|
| A | 3, schema | `status = OK` bắt buộc `operation ≠ UNKNOWN`, số toán hạng và vai trò khớp phép toán (lookup: `value`; difference/growth: `base` + `compare`; share_margin: `part` + `whole`), năm là số nguyên. Năm chỉ được là số nguyên hoặc `"UNKNOWN"`. Test: `tests/test_question_spec_schema.py`. |
| B | 2.1 | Không rõ chiều → `UNKNOWN` thay vì đoán năm sớm hơn. **Chờ Nhân xác nhận** (gold ở #52 đã nói rõ chiều). |
| C | 4.1, 6 | Toán hạng phải là `ref`; `const` chỉ 100 hoặc scale. Code mới `PROGRAM_NOT_GROUNDED` (ABSTAIN). NaN/Inf bị từ chối khi parse. |
| D | 6, 8 | Tách `MISSING_EVIDENCE` (ô không có trong bảng, hoặc không dẫn ô) với `EVIDENCE_NOT_FOUND` (ô có nhưng dẫn sai). Mục 6 và ví dụ mục 8 giờ nhất quán. |
| E | 2.1 | Quy tắc độ lớn dương cho "giảm" mở rộng sang `growth`. |
| G | 5 | Dung sai thêm `h` theo độ chính xác hiển thị; bỏ câu sai về "1,2 tỷ". **Chờ Trang xác nhận** (dùng chung với gold/evaluator). |
| Scope | 5 | Bảng scope `UNKNOWN` mà câu hỏi không yêu cầu scope → cờ `SCOPE_UNVERIFIED`, không ABSTAIN. |

**Sửa theo review của Nhân trên #53 (12/12/2026),** trước khi merge v1.1:

| Điểm | Mục | Thay đổi |
|------|-----|----------|
| R1 | 5 | Câu mang cờ `SCOPE_UNVERIFIED` thuộc `SOURCE_A_ONLY`: không vào TEST, không tính vào FAR/FRR/coverage của TEST. |
| R2 | 5 | Thu hẹp điểm G: tiền chỉ dùng ±0,5% (bỏ `h`); `percent` dùng `h` với trần 0,5 điểm. Thêm quy tắc đếm chữ số có nghĩa khi có số 0 ở cuối. |
| R3 | 4.1, 8, schema | Ví dụ đổi sang năm 2024/2025, nằm trong khung D2. |
| R4 | 3, schema | `status = OK` bắt buộc `output_unit` khác `UNKNOWN` và khớp phép toán. Ràng buộc giữa các toán hạng (cùng chỉ tiêu/khác năm; cùng năm) do parser bảo đảm. Thêm test vai trò sai cho `difference`, `share_margin`. |
| R5 | 2.3 | Pilot: câu hỏi EPS, EBIT, EBITDA → `OUT_OF_SCOPE` cho tới khi xong D4. |

---

## 11. Thay đổi v1.2 (12/12/2026)

Chưa có kết quả TEST nào, nên không vi phạm quy tắc khóa.

| Điểm | Mục | Thay đổi |
|------|-----|----------|
| N1 | 4.3, 6 | Thêm `NO_ANSWER` (REJECT): có chương trình nhưng không có đáp án số. Thống nhất với B2 (#54) và GOLD_POLICY (#51). |
| N2 | 4.3 | Ghi rõ hạn chế của B2: so độ lớn nên không bắt sai chiều tăng/giảm; ghi `signs_agree`. P1 bắt bằng `WRONG_FORMULA_ORDER`. |

---

## 12. Thay đổi v1.3 (17/12/2026)

Chốt các điểm mở trong review #62 (Formula check, #18) và #56. Chưa có kết quả TEST hay kết quả chạy trên candidate thật (#14), nên không vi phạm quy tắc khóa.

| Điểm | Mục | Thay đổi |
|------|-----|----------|
| P1 | 2.1, 6 | Hướng và dấu của đáp án trong P1: câu "giảm" cần dữ liệu giảm thật; câu "tăng"/không nói chiều cần đáp án cùng dấu kết quả. Sai dấu dùng `CALC_MISMATCH`, không thêm code mới. |
| P2 | 4.1 | Cho phép hằng số `1` trong đúng dạng `growth` "tỷ số − 1" mà Formula Registry nhận ra. Gold (GOLD_POLICY bước 5) cần cập nhật cùng quy tắc. |
| P3 | 6, 7, 8 | Phương án (b): thiếu bằng chứng không che lỗi REJECT độc lập. Ô có dòng nhưng `value` rỗng tính là `MISSING_EVIDENCE`. |
| P4 | 4.2 | Ghi rõ quy tắc đổi đơn vị của executor: hằng số scale trong chương trình là đổi đơn vị, kết quả cuối phải ở đơn vị người đọc dùng, hệ số thừa là phép tính thật. |
| P5 | 6 | `NO_ANSWER`: thêm đáp án không hữu hạn/quá lớn; không có cả chương trình lẫn đáp án thì P1 và gold REJECT, B2 ABSTAIN (góp ý của Trang trên #56). |
| P6 | 2.1 | *(làm rõ 21/12, review #62)* Dữ liệu không đổi (`compare = base`): câu "giảm" với đáp án 0 là ACCEPT, đáp án khác 0 là `CALC_MISMATCH`. Không đổi hành vi của code, chỉ ghi rõ ca biên mà quy tắc "dữ liệu phải thực sự giảm" chưa nói tới. |

## 13. Thay đổi v1.4 và đóng băng phương pháp (22/12/2026)

Sửa lỗi tìm được khi chạy P1 trên **DEV** (#27): 20 QA pilot với candidate dựng từ gold và các lỗi cố ý (sai năm, đảo ô, sai chỉ tiêu, sai scale, lệch đáp án), cùng 120 ca U của 10 mã DEV. Không chạy gì trên TEST. Cả hai thay đổi chỉ đổi **reason code**, không đổi verdict trên DEV.

| Điểm | Mục | Thay đổi |
|------|-----|----------|
| P7 | 6 | **Sai năm chỉ là lỗi Period.** Formula check đọc vai trò ô theo hai cách: theo thứ tự thời gian (cả hai năm lệch) và theo ô trùng đúng spec (một năm sai). Công thức khớp một trong hai cách thì Formula PASS, và `WRONG_PERIOD` là mã duy nhất. Trước đây năm compare sai về trước năm base (vd 2023 thay 2025) còn bị báo thêm `WRONG_FORMULA_DENOMINATOR`/`WRONG_FORMULA_ORDER` (6/20 probe). Hệ quả: ablation E3-A (bỏ Period) không còn bắt lỗi kỳ bằng mã Formula, nên đóng góp của Period được đo đúng. Đảo thứ tự trên đúng hai ô của spec vẫn là `WRONG_FORMULA_ORDER`. |
| P8 | 2.1, 6 | **Một lỗi, một mã.** Chương trình `base − compare` cho câu "tăng"/không nói chiều mà đáp án chép đúng giá trị (âm) của chương trình: chỉ `WRONG_FORMULA_ORDER`, không thêm `CALC_MISMATCH` (3/20 probe). Đáp án sai dấu so với một chương trình đúng vẫn là `CALC_MISMATCH`. |
| P9 | 6, 7 | **Định nghĩa ablation E3** (chốt 22/12, phương án (a); viết lại theo review #75). Bỏ một nhóm check thì nhóm đó không chạy; các check còn lại **giữ nguyên quy tắc của chúng**, không quy tắc nào được thêm hay đổi theo ablation. Hệ quả, đúng với code: (1) Calculation luôn để lỗi đáp án lệch đúng hệ số scale cho Unit, kể cả khi Unit tắt, nên ở E3-C không check nào bắt lỗi này (trên 40 candidate D3, DEV: 8 ca P1-E3C ACCEPT mà B2 REJECT); (2) hệ số scale thừa **trong chương trình** là quy tắc riêng của Formula, nên E3-C vẫn REJECT `WRONG_UNIT_SCALE`; (3) Calculation chỉ nhường chương trình lệch lũy thừa của 10 cho Formula khi Formula có chạy, nên ở E3-B lỗi này thành `CALC_MISMATCH`; (4) Formula để lỗi sai năm cho Period (P7) kể cả khi Period tắt (E3-A). Vì vậy E3 đo phần lỗi mất đi khi bỏ một nhóm check, với quy tắc quy lỗi cố định của các check còn lại; một biến thể ablation có thể ACCEPT lỗi mà B2 REJECT. Ghi rõ định nghĩa này trong phần Method của bài. Test: `test_an_ablation_drops_its_error_class_and_no_other_check_takes_it_over`, `test_p9_a_check_keeps_its_own_rules_when_another_is_off`. |

Cũng thuộc v1.4 (review #62, 22/12): Calculation check đối chiếu đáp án với kết quả của công thức chuẩn trên bảng (dung sai mục 5) khi Formula PASS; dữ liệu không đổi (P6) đọc từ hai ô `compare`/`base` của spec.

**Version đóng băng** (ghi trong `verifier_version` của mọi output):

| Thành phần | Version | Ở đâu |
|---|---|---|
| P1 (và E3-A/B/C) | `P1_v1.0` (`P1_v1.0-E3-A`…) | `proposed_verifier.VERIFIER_VERSION` |
| Question Specification | `1.0` | `question_spec.PARSER_VERSION`, `spec.parser.version` |
| B2 | `B2_v1.0` | `b2_adapter.B2_VERSION` (mặc định của `verify_b2`) |
| FORMULA_POLICY | v1.4 | tài liệu này |

Sau tag `method-v1.0`, mọi thay đổi Spec/Formula/B2 phải tăng version và ghi lý do ở đây. Không sửa sau khi đã nhìn kết quả TEST.

---

## 14. Mã vận hành của B1 (D-09, 30/12/2026)

Chỉ ghi lại một mã của baseline B1. P1 (`P1_v1.0`), Question Spec (`1.0`), B2 (`B2_v1.0`) và các mục 1–13 không đổi.

| Code | Verifier | Hệ quả |
|------|----------|--------|
| `VERIFIER_OUTPUT_INVALID` | chỉ B1 | ABSTAIN: judge không cho verdict dùng được, vì reply không hợp lệ (`parse_status` khác `OK`: `EMPTY`, `PARSE_ERROR`, `SCHEMA_INVALID`, `TRUNCATED`) hoặc không nhận được reply (`NO_REPLY`: hết lượt gửi, bị từ chối vì vượt context). |

- **Mã vận hành, không phải lỗi tài chính** của candidate. Judge không được tự trả mã này: reply có mã này bị parser xếp vào `SCHEMA_INVALID`.
- **Chỉ có trong `verifier_output/1.1`** (`schemas/verifier_output_schema_v1.1.json`). Khi có mã này thì đây là mã duy nhất và verdict là ABSTAIN. B0, B2, P1 và E3 vẫn ghi `verifier_output/1.0`.
- **Đánh giá.** Các ca này nằm trong mẫu số của mọi metric và được tính như ABSTAIN theo mục 7. Số ca được báo riêng theo bảng, verifier và model. Trên tập U, bảng chính cũng tính chúng như ABSTAIN và luôn ghi số ca bên cạnh macro-F1. Dòng độ nhạy tính các ca này là sai là kết quả phụ (`SECONDARY`), không thay số chính.
- **So sánh theo reason code:** không dùng mã này, vì đây là mã vận hành.
- **Mã tài chính của B1:** B1 liệt kê mọi mã judge trả. P1 cũng liệt kê mọi mã tìm được (mục 7), trừ quy tắc hẹp P8: không ghi thêm `CALC_MISMATCH` khi đã có `WRONG_FORMULA_ORDER`. Paper ghi rõ điểm này khi so sánh theo mã (ISSUE_23_B1 mục 7, điểm 3).

Căn cứ: review #78 (26/12), review #86 (30/12), [D09_MIGRATION_PLAN.md](D09_MIGRATION_PLAN.md). Phần nhãn và metric tương ứng ở GOLD_POLICY mục 6 (Trang).
