# D4 — Ghi chú audit nghiệp vụ nguồn A (issue #9)

**Owner:** Nhân · **Xem tác động gold policy:** Trang · Nguồn: HF `v1.0.0` (cùng snapshot D2)

## 1. Cách tái lập

```bash
python -m src.data.audit_d4 --parquet-dir /path/to/snapshot --out data/audit \
    [--pdf-checks data/audit/pdf_checks.csv]   # tùy chọn, xem mục 5
pytest -q tests/test_audit_d4.py
```

Đầu ra: `sign_convention.csv`, `provider_derived.csv`, `label_alignment.csv` (3 file của issue),
thêm `d4_identity_checks.csv` (bằng chứng dấu) và `d4_summary.json`.

"Nhãn/dấu mẫu BCTC" là nhãn và cách in của biểu mẫu TT200 (B01/B02/B03-DN), **không phải** nhãn đọc
trên PDF của từng công ty. Mọi trường PDF đang là `UNKNOWN` / `NOT_PDF_VERIFIED`.

## 2. Quy ước dấu (`sign_convention.csv`)

**Nguồn A lưu chi phí và khoản giảm trừ là số âm; BCTC in số dương.** Bằng chứng: mọi đẳng thức
giả định chi phí âm (`*_SIGNED`) khớp ~100%, mọi đẳng thức giả định chi phí dương (`*_PRINTED`) khớp ~0%
(`d4_identity_checks.csv`, ~4.500–9.300 cặp mã×năm mỗi đẳng thức).

- 8 chỉ tiêu KQKD ngược dấu với PDF (`sign_vs_pdf = FLIPPED`): giảm trừ doanh thu, giá vốn,
  CP tài chính, trong đó lãi vay, CP bán hàng, CP QLDN, CP khác, thuế TNDN hiện hành.
  Mỗi dòng có 4–213 ô dấu ngược (ví dụ trong `minority_examples`) cần xem PDF trước khi dùng.
- Dự phòng, hao mòn lũy kế, cổ phiếu quỹ: âm ở A, khớp cách in trong ngoặc trên PDF (`SAME`).
- **Quy tắc:** không đảo dấu toàn cột. So với PDF thì dùng `-value` cho dòng `FLIPPED`;
  câu hỏi "chi phí … bao nhiêu" lấy `|value|`.
- 6 chỉ tiêu (mẫu thường) có năm dấu lẫn lộn (`year_sign_changes`), chủ yếu dòng vốn khác/quỹ
  và vài dòng LCTT: không dùng làm gold khi chưa xem PDF.

Đẳng thức cần lưu ý: `IS_PBT` (LNTT = LN HĐKD + LN khác) và `BS_SOURCES` (Tổng nguồn vốn = Nợ + VCSH)
chỉ hỏng ở 2011–2014; trong khung pilot 2023–2025 khớp 100% (`pass_rate_pilot_window`).

## 3. Chỉ tiêu nhà cung cấp tự tính (`provider_derived.csv`)

| Chỉ tiêu | Phân loại | Công thức khớp nhất trên dữ liệu | Gold |
|---|---|---|---|
| EBIT | YES (không có dòng trên B02-DN) | LN gộp + CP bán hàng + CP QLDN (dấu A), 99,8% | loại |
| EBITDA | YES | EBIT + khấu hao (LCTT): 91,4%, chưa đủ ngưỡng 95% → `UNKNOWN` | loại |
| Chi phí thuế TNDN (tổng) | DERIVABLE | thuế hiện hành + hoãn lại, 100% | chỉ khi lấy 2 dòng 51, 52 từ PDF |

EBIT của A là **lợi nhuận hoạt động cốt lõi** (không gồm hoạt động tài chính), khác cách hiểu
"LNTT + lãi vay" thường gặp: thêm một lý do giữ EBIT ngoài gold.

Các chỉ tiêu khác: `NO` = có dòng mẫu (118), `UNKNOWN` = chưa có tham chiếu (581, phần lớn là dòng
riêng của mẫu ngân hàng/chứng khoán/bảo hiểm hoặc dòng chi tiết) → `EXCLUDE_UNTIL_MAPPED`.

## 4. Nhãn chỉ tiêu (`label_alignment.csv`)

`match_status`: `EXACT` 36, `PROVIDER_RENAMED` 56, `AMBIGUOUS` 26, `NO_VAS_LINE` 3, `NOT_MAPPED` 581.
Cột `same_value_items` liệt kê các mã bằng nhau ở ≥99% ô cùng có giá trị (14 cặp).

Ca nhập nhằng ảnh hưởng tới Formula Registry / gold:

- **Tổng tài sản** có 2 mã (`bs_tong_tai_san`, `bs_tong_cong_tai_san`); tổng nguồn vốn có thêm
  `bs_no_phai_tra_va_von_chu_so_huu`.
- **VCSH:** `bs_von_chu_so_huu_4d280b22` (dòng 400) và `bs_von_chu_so_huu_6cda78ae` (410) bằng nhau 100%
  ở ô cùng có; `bs_von_va_cac_quy` cũng là 410. Trên PDF cả 400 và 410 đều in "Vốn chủ sở hữu".
- **Hàng tồn kho:** dòng 140 (ròng) và 141 (giá gốc) cùng nhãn "Hàng tồn kho" trên PDF;
  mã A `bs_hang_ton_kho_rong_fd969671` ghi "Ròng" nhưng bằng giá gốc.
- **Doanh thu tài chính, LNTT, vay ngắn hạn**: mỗi khái niệm có 2–3 mã A.
- Nhãn A gây hiểu sai: "Thu nhập khác, ròng" là dòng 40 *Lợi nhuận khác*; "Chi phí lãi vay đã trả"
  (LCTT dòng 14) khác "Chi phí lãi vay" (dòng 06); "Tiền thu từ … phát hành công cụ nợ" thực ra là
  dòng 24 *thu hồi cho vay*; "cổ đông thiểu số" nay in là "cổ đông không kiểm soát".
- Ở mẫu ngân hàng, `is_ebit` bằng `is_thu_nhap_lai_thuan`: thêm một lý do loại EBIT.

**Danh sách cặp tương đương cho GOLD_POLICY mục 7:** các cặp `EQUAL` trong `same_value_items`.
Đề xuất dùng một mã chuẩn cho mỗi khái niệm trong registry: `bs_tong_tai_san` (270),
`bs_tong_cong_nguon_von` (440), `bs_von_chu_so_huu_4d280b22` (400), `bs_hang_ton_kho_rong_746c904f` (140).

## 5. Còn lại (bước C, cần PDF)

- Đối chiếu PDF chưa làm (`pdf_checks_rows = 0`). Điền file theo cột `PDF_CHECK_COLUMNS` trong
  script (`ticker, year, item_code, pdf_label, pdf_value_as_printed, pdf_url, page, checked_by`)
  rồi chạy lại với `--pdf-checks`: script tự điền `original_pdf_label`, `pdf_match_status`,
  `pdf_sign_checked/flipped`.
- Ưu tiên PDF cho 10 doanh nghiệp pilot, các dòng `FLIPPED`, các ca dấu ngược trong
  `minority_examples`, và các cặp nhập nhằng ở mục 4.
