# D2 — Ghi chú quyết định nguồn dữ liệu (G0, 08/12/2026)

**Owner:** Nhân · **Duyệt chọn nguồn:** Linh · **Xem tác động gold policy:** Trang · Issue #2

> Trạng thái: **đã chạy audit trên snapshot thật (HF `v1.0.0`)**; nguồn **A + C đã được duyệt** (mục 5).
> Mục 2 là bằng chứng từ tài liệu nguồn; mục 3 là kết quả từ `d2_summary.json` và 4 CSV.

## 1. Cách tái lập

```bash
pip install -r requirements.txt huggingface_hub
hf auth login                      # dataset có thể yêu cầu đăng nhập
python -m src.data.audit_d2 --download --out data/audit
# hoặc, nếu đã có snapshot (data/<statement>/<EXCHANGE>.parquet [+ metadata/item_dictionary.csv]):
python -m src.data.audit_d2 --parquet-dir /path/to/snapshot --out data/audit
pytest -q tests/test_audit_d2.py   # unit test trên fixture giả định
```

Nguồn: `thanhnp-uel/vietnam-listed-companies-financial-statements`, revision `v1.0.0`.
Script ghi SHA-256 từng file Parquet vào `source_manifest.csv`.

## 2. Bằng chứng từ tài liệu nguồn A (chưa phải kết quả audit)

Theo README của gói `vnfinancialdata` 0.1.2 (loader chính thức của dataset) và dataset card:

| Điểm | Bằng chứng | Hệ quả cho D2 |
|---|---|---|
| Cấu trúc nguồn | 6 workbook Excel dạng wide (`Mã chứng khoán`, `Năm`, các chỉ tiêu), 1 file / sàn × loại BCTC | `source_file/source_sheet` trỏ tới **bảng tổng hợp nhiều doanh nghiệp**, không tới BCTC PDF của từng công ty → `traceable_to_pdf = NO`, `pdf_url/page = UNKNOWN` |
| Kỳ | Chỉ có cột `year` (“reporting year”) | Kỳ = năm; **ngày kết thúc năm tài chính, đã kiểm toán hay chưa, bản điều chỉnh hồi tố: UNKNOWN** |
| Phạm vi | Không có cột riêng/hợp nhất; schema gộp cả mẫu “consolidated/group” | `scope = UNKNOWN` cho mọi bảng; script chỉ đưa `scope_hint` (có/không có dòng lợi ích CĐTS) làm gợi ý |
| Đơn vị | Parquet không có cột đơn vị; `metadata/item_dictionary.csv` có cột `unit` | Nếu từ điển có → `FROM_DICTIONARY_NOT_PDF_VERIFIED`; không có → `UNKNOWN`. Scale theo độ lớn số chỉ ở cột `scale_inferred` |
| Độ phủ | HSX 386 mã, HNX 307 mã; 2009–2025 (CF từ 2006/2008); BS 311, IS 195, CF 196 chỉ tiêu | Đủ rộng để chọn 8–12 doanh nghiệp có khung ≥3 năm liên tiếp |
| Chỉ tiêu do nhà cung cấp tính | Có `EBIT`, `EBITDA` | Gắn cờ `PROVIDER_DERIVED_CANDIDATE`; xử lý đầy đủ ở D4 |
| Mẫu biểu theo ngành | Ngân hàng, chứng khoán, bảo hiểm dùng dòng khác | Pilot chỉ lấy doanh nghiệp phi tài chính (`template_guess = ordinary_or_unknown`) |
| Thay đổi chế độ báo cáo | Tên dòng có “(trước 2015)”, “(từ năm 2015)”… | Gắn cờ `REPORTING_REGIME_SPECIFIC`; tránh khung năm vắt qua mốc đổi |
| License | “Open Data / Public Domain”, kèm lưu ý tự kiểm điều khoản nguồn gốc | Không commit dữ liệu thô (`data/raw/` đã trong `.gitignore`) |

## 3. Kết quả audit trên snapshot thật

| Chỉ số | Giá trị | Ghi chú |
|---|---|---|
| Dòng (long-format) | 1.879.465 | 6 file Parquet, SHA-256 trong `source_manifest.csv` |
| Mã chứng khoán | 693 (HSX 386, HNX 307) | khớp tài liệu |
| Năm | 2006–2025 | chỉ có cột `year` |
| Bảng logic (mã × loại BC) có khung 3 năm liên tiếp | 2.079 | 1.892 khung gần nhất là 2023–2025 |
| Bảng `pilot_candidate` (phi tài chính, có khung 3 năm, không trùng) | 1.908 = 636 mã × 3 loại BC | đủ để chọn 8–12 doanh nghiệp |
| Mẫu biểu ngành tài chính (loại khỏi pilot) | 63 ngân hàng, 81 chứng khoán, 27 bảo hiểm (bảng) | theo dòng đặc trưng |
| Cặp (mã, năm, item) trùng lặp | 0 | không thấy dấu hiệu nhiều phiên bản báo cáo |
| `source_file` | 6 file `*_Tong_Hop.xlsx` (vd. `HSX_Income_Statement_Tong_Hop.xlsx`) | mỗi file chứa 307–386 mã → **0/6 truy được tới PDF** |
| `scope` xác định được | 0 / 2.079 | 1.962 bảng có giá trị ở dòng lợi ích CĐTS/LN công ty mẹ (gợi ý hợp nhất), 117 không có; **cả hai vẫn là UNKNOWN** |
| Đơn vị từ `item_dictionary.csv` | 702/702 chỉ tiêu ghi `VND` | gán đồng loạt, kể cả EPS (xem dưới) |

**Phát hiện cần lưu ý:**

1. **Từ điển ghi `VND` cho mọi chỉ tiêu, kể cả 4 dòng EPS.** Giá trị EPS có trung vị 1.291–1.621,
   tức VND/cổ phiếu, không phải VND tổng. Script bản mới gắn `DICTIONARY_UNIT_CONFLICT` và để
   `scale = UNKNOWN` cho các dòng này: không được tin cột `unit` của từ điển ở cấp từng chỉ tiêu.
2. **EPS có giá trị bất thường:** `Lãi cơ bản trên cổ phiếu` có min = −19.880.000 (ngoài khoảng hợp lý
   ±100.000 VND/cp). Script bản mới gắn `PER_SHARE_OUTLIER(n)`; cần xem ô này ở D4/PDF.
3. **EBIT, EBITDA** có mặt và có giá trị âm → `PROVIDER_DERIVED_CANDIDATE`, chuyển D4.
4. **22 chỉ tiêu** có tên gắn chế độ báo cáo (“trước/từ năm …”) → tránh khung năm vắt qua mốc đổi.
5. Scale tiền tệ suy theo độ lớn `TỔNG TÀI SẢN` là **VND đồng** (heuristic, chưa đối chiếu PDF).

Sau khi sửa script, `unit_audit.csv` đã được sinh lại: 698 chỉ tiêu tiền tệ, 4 chỉ tiêu EPS
(`DICTIONARY_CONFLICT`, scale `UNKNOWN`), 1 cờ `PER_SHARE_OUTLIER`.

## 4. Đề xuất A/B/C

**Đề xuất: A + C (lai).** Không dùng A một mình làm nguồn sự thật cho gold.

- **A** dùng làm **chỉ mục**: chọn doanh nghiệp phi tài chính, khung 3 năm liên tiếp, chỉ tiêu
  và giá trị ứng viên. Lý do: độ phủ lớn, schema long-format sẵn, `item_code` ổn định.
- **C** (đối chiếu/nhập tay từ BCTC PDF công bố chính thức) cho **mọi ô dùng làm gold evidence**
  của pilot: ghi `pdf_url`, trang, bản (riêng/hợp nhất, kiểm toán), đơn vị in trên BCTC vào
  `source_manifest.csv`. Lý do: A không truy được tới PDF, không có scope và không có đơn vị
  trong Parquet — đúng điều kiện chuyển nguồn ở G0.
- **B** (vnstock) **không** đề xuất làm nguồn chính: cũng là dữ liệu tổng hợp của nhà cung cấp,
  không giải quyết được vấn đề truy vết PDF; chỉ dùng đối chiếu chéo nếu cần.
- **Không** mặc định workbook tổng hợp (`Tong_Hop*.xlsx` hay tương tự) là báo cáo hợp nhất.
  Scope của từng bảng pilot lấy từ trang bìa/tiêu đề BCTC PDF; chưa xem được PDF → `UNKNOWN`.

Tác động tới gold policy (cho Trang): ô chưa đối chiếu PDF chỉ được ghi
`verification_level = SOURCE_A_ONLY` và không vào TEST; chỉ tiêu `PROVIDER_DERIVED_CANDIDATE`
không vào gold cho tới khi D4 xử lý.

## 5. Quyết định đã duyệt (G0, 08/12/2026)

Duyệt trên PR #45: **nguồn A + C**.

- **A** dùng làm chỉ mục và dữ liệu bảng: 8–12 doanh nghiệp phi tài chính, khung **2023–2025**.
  Loại EPS, EBIT/EBITDA và các dòng gắn chế độ báo cáo cho tới khi xong D4.
- **C**: với mỗi doanh nghiệp × năm, mở PDF xem trang bìa/tiêu đề để ghi scope (riêng/hợp nhất)
  và đơn vị in trên BCTC.
- Kiểm giá trị theo mức v7:
  - Dev/pilot: PDF spot-check 3–5 ô/bảng, kèm identity check
    (ví dụ Tổng tài sản = Nợ phải trả + Vốn chủ sở hữu).
  - TEST: đối chiếu PDF **100% ô gold evidence**, Nhân kiểm 50%, Trang kiểm 50%, cùng duyệt ca bất đồng.
- Ô chưa kiểm được ghi `UNKNOWN` / `SOURCE_A_ONLY`, không vào TEST.
- Tác động tới gold policy: Trang xem ở #3.
