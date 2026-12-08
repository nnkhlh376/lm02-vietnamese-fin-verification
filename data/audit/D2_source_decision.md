# D2 — Ghi chú quyết định nguồn dữ liệu (G0, 08/12/2026)

**Owner:** Nhân · **Duyệt chọn nguồn:** Linh · **Xem tác động gold policy:** Trang · Issue #2

> Trạng thái: **ĐỀ XUẤT, chờ chạy audit trên snapshot thật.** Bốn CSV trong thư mục này
> được sinh bằng `src/data/audit_d2.py`; các con số trong mục 2 chỉ là bằng chứng từ
> tài liệu của nguồn, chưa phải kết quả audit. Sau khi chạy script, điền mục 3 từ
> `d2_summary.json` và chốt mục 4.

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

_Điền sau khi chạy script (từ `d2_summary.json`):_ số dòng, số mã, số bảng logic có khung 3 năm,
số bảng `pilot_candidate`, số chỉ tiêu có đơn vị từ từ điển, số cặp (năm, item) trùng lặp.

## 4. Đề xuất A/B/C (chờ Linh duyệt)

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
