"""Audit D4 (owner Nhân, issue #9): rà nghiệp vụ nguồn A trước khi sinh QA diện rộng.

Ba câu hỏi của kế hoạch v7 (mục 2.2), mỗi câu một file:

* ``sign_convention.csv``  — chi phí / khoản giảm trừ được ghi âm hay dương ở nguồn A,
  so với cách in trên mẫu BCTC (Thông tư 200: B01/B02/B03-DN); theo kỳ (năm) và có ví dụ
  ca bất thường. **Không** đảo dấu toàn cột: file chỉ ghi quy ước và cách so với PDF.
* ``provider_derived.csv`` — chỉ tiêu do nhà cung cấp tự tính (không có dòng tương ứng
  trên mẫu BCTC), kèm công thức giả thuyết và tỷ lệ khớp trên dữ liệu thật.
* ``label_alignment.csv``  — tên chỉ tiêu của nguồn A vs nhãn dòng trên mẫu BCTC,
  ``match_status`` và các cặp chỉ tiêu trùng giá trị (đồng nghĩa / nhập nhằng).

Thêm hai file bằng chứng: ``d4_identity_checks.csv`` (các đẳng thức dùng để xác định
dấu, có tỷ lệ khớp) và ``d4_summary.json``.

Nguyên tắc (giống D2): chỉ báo cáo điều dữ liệu chứng minh được. Nhãn "mẫu BCTC" là nhãn
dòng của biểu mẫu chuẩn TT200, **không phải** nhãn đã đọc trên PDF của từng công ty.
``original_pdf_label`` và mọi trường PDF là ``UNKNOWN`` cho tới khi có file đối chiếu PDF
(``--pdf-checks``; mẫu cột ở ``PDF_CHECK_COLUMNS``).

Chạy:
    python -m src.data.audit_d4 --parquet-dir /path/to/snapshot --out data/audit \
        [--pdf-checks data/audit/pdf_checks.csv]

Không import verifier/generator; không đọc gold.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

from src.data.audit_d2 import (
    DATASET_REVISION,
    UNKNOWN,
    _prep,
    load_parquet_dir,
    template_by_ticker,
    validate_schema,
)

DOMINANT_SHARE = 0.95  # >= 95% ô khác 0 cùng dấu thì coi là dấu chủ đạo
MIN_OBS_PER_YEAR = 20  # năm có ít hơn số ô này không dùng để kết luận đổi dấu
N_EXAMPLES = 3
EQUIV_MIN_OVERLAP = 30  # số ô cùng (mã, năm) khác 0 tối thiểu để so 2 chỉ tiêu
EQUIV_SHARE = 0.99
ABS_TOL = 1_000.0  # VND; nguồn A làm tròn tới đồng, để dư cho tổng nhiều dòng
REL_TOL = 1e-6
IDENTITY_PASS = 0.95
PILOT_WINDOW = (2023, 2025)  # khung năm pilot đã duyệt ở D2

PDF_CHECK_COLUMNS = [
    "ticker",
    "year",
    "item_code",
    "pdf_label",  # nhãn in trên BCTC PDF
    "pdf_value_as_printed",  # số in trên PDF, (x) ghi là -x
    "pdf_url",
    "page",
    "checked_by",
]

# ---------------------------------------------------------------- tham chiếu mẫu BCTC
# item_code nguồn A -> (mã số dòng TT200, nhãn dòng trên mẫu, dấu khi in, ghi chú nhãn).
# Dấu khi in: "+" số dương; "-" in trong ngoặc / số âm (dòng chi ra, dự phòng, hao mòn);
# "±" có thể âm hoặc dương (lợi nhuận, chênh lệch, lưu chuyển thuần).
# Ghi chú nhãn: "" nếu chỉ khác cách viết; nếu có rủi ro nhầm thì ghi rõ (-> AMBIGUOUS).
VAS_REFERENCE: dict[str, tuple[str, str, str, str]] = {
    # B02-DN — Kết quả hoạt động kinh doanh (chi phí in số dương, trừ theo công thức)
    "is_doanh_so": ("01", "Doanh thu bán hàng và cung cấp dịch vụ", "+", ""),
    "is_cac_khoan_giam_tru": ("02", "Các khoản giảm trừ doanh thu", "+", ""),
    "is_doanh_so_thuan": (
        "10",
        "Doanh thu thuần về bán hàng và cung cấp dịch vụ",
        "+",
        "",
    ),
    "is_gia_von_hang_ban": ("11", "Giá vốn hàng bán", "+", ""),
    "is_lai_gop": ("20", "Lợi nhuận gộp về bán hàng và cung cấp dịch vụ", "±", ""),
    "is_thu_nhap_tai_chinh": (
        "21",
        "Doanh thu hoạt động tài chính",
        "+",
        "Nguồn A còn mã is_doanh_thu_hoat_dong_tai_chinh mang đúng nhãn này; xem cặp trùng giá trị",
    ),
    "is_doanh_thu_hoat_dong_tai_chinh": (
        "21",
        "Doanh thu hoạt động tài chính",
        "+",
        "Trùng khái niệm với is_thu_nhap_tai_chinh (nhãn A khác); chỉ một nhóm nhỏ mã dùng",
    ),
    "is_chi_phi_tai_chinh": ("22", "Chi phí tài chính", "+", ""),
    "is_trong_do_chi_phi_lai_vay": ("23", "Trong đó: Chi phí lãi vay", "+", ""),
    "is_lai_lo_tu_cong_ty_lien_doanh": (
        "24",
        "Phần lãi hoặc lỗ trong công ty liên doanh, liên kết",
        "±",
        "Chỉ có trên BCTC hợp nhất; A còn dòng '(từ năm 2015)' riêng",
    ),
    "is_chi_phi_ban_hang": ("25", "Chi phí bán hàng", "+", ""),
    "is_chi_phi_quan_ly_doanh_nghiep": ("26", "Chi phí quản lý doanh nghiệp", "+", ""),
    "is_lai_lo_tu_hoat_dong_kinh_doanh": (
        "30",
        "Lợi nhuận thuần từ hoạt động kinh doanh",
        "±",
        "",
    ),
    "is_thu_nhap_khac": ("31", "Thu nhập khác", "+", ""),
    "is_chi_phi_khac": ("32", "Chi phí khác", "+", ""),
    "is_thu_nhap_khac_rong_e446ace8": (
        "40",
        "Lợi nhuận khác",
        "±",
        "A gọi 'Thu nhập khác, ròng'; dễ nhầm với dòng 31 'Thu nhập khác'",
    ),
    "is_lai_lo_rong_truoc_thue": ("50", "Tổng lợi nhuận kế toán trước thuế", "±", ""),
    "is_tong_loi_nhuan_ke_toan_truoc_thue": (
        "50",
        "Tổng lợi nhuận kế toán trước thuế",
        "±",
        "Trùng khái niệm với is_lai_lo_rong_truoc_thue; chỉ một nhóm nhỏ mã dùng",
    ),
    "is_thue_thu_nhap_doanh_nghiep_hien_thoi": (
        "51",
        "Chi phí thuế TNDN hiện hành",
        "+",
        "",
    ),
    "is_thue_thu_nhap_doanh_nghiep_hoan_lai": (
        "52",
        "Chi phí thuế TNDN hoãn lại",
        "±",
        "",
    ),
    "is_lai_lo_thuan_sau_thue": (
        "60",
        "Lợi nhuận sau thuế thu nhập doanh nghiệp",
        "±",
        "",
    ),
    "is_loi_nhuan_cua_co_dong_cua_cong_ty_me": (
        "61",
        "Lợi nhuận sau thuế của công ty mẹ",
        "±",
        "Chỉ có trên BCTC hợp nhất",
    ),
    "is_loi_ich_cua_co_dong_thieu_so": (
        "62",
        "Lợi nhuận sau thuế của cổ đông không kiểm soát",
        "±",
        "Tên cũ 'cổ đông thiểu số' (trước TT200/TT202); PDF mới in 'không kiểm soát'",
    ),
    "is_lai_co_ban_tren_co_phieu": ("70", "Lãi cơ bản trên cổ phiếu", "±", ""),
    "is_lai_tren_co_phieu_pha_loang": ("71", "Lãi suy giảm trên cổ phiếu", "±", ""),
    # B01-DN — Bảng cân đối kế toán (dự phòng, hao mòn, cổ phiếu quỹ in trong ngoặc)
    "bs_tai_san_ngan_han": ("100", "TÀI SẢN NGẮN HẠN", "+", ""),
    "bs_tien_va_tuong_duong_tien": (
        "110",
        "Tiền và các khoản tương đương tiền",
        "+",
        "",
    ),
    "bs_tien": ("111", "Tiền", "+", ""),
    "bs_cac_khoan_tuong_duong_tien": ("112", "Các khoản tương đương tiền", "+", ""),
    "bs_gia_tri_thuan_dau_tu_ngan_han": ("120", "Đầu tư tài chính ngắn hạn", "+", ""),
    "bs_cac_khoan_phai_thu": ("130", "Các khoản phải thu ngắn hạn", "+", ""),
    "bs_phai_thu_khach_hang": ("131", "Phải thu ngắn hạn của khách hàng", "+", ""),
    "bs_tra_truoc_nguoi_ban": ("132", "Trả trước cho người bán ngắn hạn", "+", ""),
    "bs_phai_thu_khac": ("136", "Phải thu ngắn hạn khác", "+", ""),
    "bs_du_phong_no_kho_doi": (
        "137",
        "Dự phòng phải thu ngắn hạn khó đòi (*)",
        "-",
        "",
    ),
    "bs_hang_ton_kho_rong_746c904f": (
        "140",
        "Hàng tồn kho",
        "+",
        "Dòng 140 (sau dự phòng) trên PDF in là 'Hàng tồn kho'; A gọi 'Hàng tồn kho, ròng'",
    ),
    "bs_hang_ton_kho": (
        "141",
        "Hàng tồn kho",
        "+",
        "Dòng 141 (giá gốc) cùng nhãn 'Hàng tồn kho' với dòng 140 trên PDF: dễ lấy nhầm dòng",
    ),
    "bs_du_phong_giam_gia_htk": ("149", "Dự phòng giảm giá hàng tồn kho (*)", "-", ""),
    "bs_tai_san_luu_dong_khac": (
        "150",
        "Tài sản ngắn hạn khác",
        "+",
        "A gọi 'Tài sản lưu động khác' và có thêm mã '[2]'",
    ),
    "bs_tai_san_dai_han": ("200", "TÀI SẢN DÀI HẠN", "+", ""),
    "bs_phai_thu_dai_han": ("210", "Các khoản phải thu dài hạn", "+", ""),
    "bs_tai_san_co_dinh": ("220", "Tài sản cố định", "+", ""),
    "bs_gtcl_tscd_huu_hinh": ("221", "Tài sản cố định hữu hình", "+", ""),
    "bs_nguyen_gia_tscd_huu_hinh": ("222", "Nguyên giá", "+", ""),
    "bs_khau_hao_luy_ke_tscd_huu_hinh": ("223", "Giá trị hao mòn lũy kế (*)", "-", ""),
    "bs_gtcl_tai_san_co_dinh_vo_hinh": ("227", "Tài sản cố định vô hình", "+", ""),
    "bs_nguyen_gia_tscd_vo_hinh": ("228", "Nguyên giá", "+", ""),
    "bs_khau_hao_luy_ke_tscd_vo_hinh": ("229", "Giá trị hao mòn lũy kế (*)", "-", ""),
    "bs_bat_dong_san_dau_tu": ("230", "Bất động sản đầu tư", "+", ""),
    "bs_tai_san_do_dang_dai_han": ("240", "Tài sản dở dang dài hạn", "+", ""),
    "bs_xay_dung_co_ban_do_dang": ("242", "Chi phí xây dựng cơ bản dở dang", "+", ""),
    "bs_dau_tu_dai_han": ("250", "Đầu tư tài chính dài hạn", "+", ""),
    "bs_tai_san_dai_han_khac": ("260", "Tài sản dài hạn khác", "+", ""),
    "bs_tra_truoc_dai_han": ("261", "Chi phí trả trước dài hạn", "+", ""),
    "bs_tong_tai_san": (
        "270",
        "TỔNG CỘNG TÀI SẢN",
        "+",
        "A có 2 mã: bs_tong_tai_san và bs_tong_cong_tai_san",
    ),
    "bs_tong_cong_tai_san": (
        "270",
        "TỔNG CỘNG TÀI SẢN",
        "+",
        "A có 2 mã: bs_tong_tai_san và bs_tong_cong_tai_san",
    ),
    "bs_no_phai_tra": ("300", "NỢ PHẢI TRẢ", "+", ""),
    "bs_no_ngan_han": ("310", "Nợ ngắn hạn", "+", ""),
    "bs_phai_tra_nguoi_ban": ("311", "Phải trả người bán ngắn hạn", "+", ""),
    "bs_nguoi_mua_tra_tien_truoc": (
        "312",
        "Người mua trả tiền trước ngắn hạn",
        "+",
        "",
    ),
    "bs_thue_va_cac_khoan_phai_tra_nha_nuoc": (
        "313",
        "Thuế và các khoản phải nộp Nhà nước",
        "+",
        "",
    ),
    "bs_phai_tra_nguoi_lao_dong": ("314", "Phải trả người lao động", "+", ""),
    "bs_chi_phi_phai_tra": ("315", "Chi phí phải trả ngắn hạn", "+", ""),
    "bs_vay_ngan_han": (
        "320",
        "Vay và nợ thuê tài chính ngắn hạn",
        "+",
        "A có thêm 2 mã cho dòng 320",
    ),
    "bs_vay_va_no_thue_tai_chinh_ngan_han": (
        "320",
        "Vay và nợ thuê tài chính ngắn hạn",
        "+",
        "A có thêm 2 mã cho dòng 320",
    ),
    "bs_vay_no_ngan_han": (
        "320",
        "Vay và nợ thuê tài chính ngắn hạn",
        "+",
        "A có thêm 2 mã cho dòng 320",
    ),
    "bs_von_dau_tu_cua_chu_so_huu": (
        "411",
        "Vốn góp của chủ sở hữu",
        "+",
        "Tên cũ trước TT200; trùng giá trị với mã Cổ phiếu phổ thông",
    ),
    "bs_no_phai_tra_va_von_chu_so_huu": (
        "440",
        "TỔNG CỘNG NGUỒN VỐN",
        "+",
        "Mã thứ hai cho dòng 440",
    ),
    "bs_hang_ton_kho_rong_fd969671": (
        "141",
        "Hàng tồn kho",
        "+",
        "Tên A ghi 'Ròng' nhưng giá trị bằng mã giá gốc bs_hang_ton_kho (dòng 141)",
    ),
    "bs_quy_khen_thuong_phuc_loi_8e4748cb": (
        "322",
        "Quỹ khen thưởng, phúc lợi",
        "±",
        "",
    ),
    "bs_no_dai_han": ("330", "Nợ dài hạn", "+", ""),
    "bs_vay_dai_han": ("338", "Vay và nợ thuê tài chính dài hạn", "+", ""),
    "bs_von_chu_so_huu_4d280b22": (
        "400",
        "VỐN CHỦ SỞ HỮU",
        "±",
        "A có 3 mã gần nghĩa (VỐN CHỦ SỞ HỮU / Vốn chủ sở hữu / Vốn và các quỹ) cho dòng 400 và 410",
    ),
    "bs_von_chu_so_huu_6cda78ae": (
        "410",
        "Vốn chủ sở hữu",
        "±",
        "Chỉ khác chữ hoa với mã dòng 400; xem cặp trùng giá trị",
    ),
    "bs_von_va_cac_quy": (
        "410",
        "Vốn chủ sở hữu",
        "±",
        "A gọi 'Vốn và các quỹ'; dòng 410 trên PDF in 'Vốn chủ sở hữu' giống dòng 400",
    ),
    "bs_von_gop": ("411", "Vốn góp của chủ sở hữu", "+", ""),
    "bs_co_phieu_pho_thong": (
        "411a",
        "Cổ phiếu phổ thông có quyền biểu quyết",
        "+",
        "",
    ),
    "bs_thang_du_von_co_phan": ("412", "Thặng dư vốn cổ phần", "±", ""),
    "bs_co_phieu_quy_48ebf932": ("415", "Cổ phiếu quỹ (*)", "-", ""),
    "bs_quy_dau_tu_va_phat_trien": ("418", "Quỹ đầu tư phát triển", "+", ""),
    "bs_lai_chua_phan_phoi": ("421", "Lợi nhuận sau thuế chưa phân phối", "±", ""),
    "bs_lnst_chua_phan_phoi_luy_ke_den_cuoi_ky_truoc": (
        "421a",
        "LNST chưa phân phối lũy kế đến cuối kỳ trước",
        "±",
        "",
    ),
    "bs_lnst_chua_phan_phoi_ky_nay": ("421b", "LNST chưa phân phối kỳ này", "±", ""),
    "bs_loi_ich_co_dong_khong_kiem_soat": (
        "429",
        "Lợi ích cổ đông không kiểm soát",
        "±",
        "",
    ),
    "bs_tong_cong_nguon_von": ("440", "TỔNG CỘNG NGUỒN VỐN", "+", ""),
    # B03-DN gián tiếp — Lưu chuyển tiền tệ (dòng chi in trong ngoặc)
    "cf_lai_truoc_thue": ("01", "Lợi nhuận trước thuế", "±", ""),
    "cf_khau_hao_tscd": ("02", "Khấu hao TSCĐ và BĐSĐT", "+", ""),
    "cf_chi_phi_du_phong": ("03", "Các khoản dự phòng", "±", ""),
    "cf_lai_lo_chenh_lech_ty_gia_chua_thuc_hien": (
        "04",
        "Lãi, lỗ chênh lệch tỷ giá hối đoái do đánh giá lại các khoản mục tiền tệ có gốc ngoại tệ",
        "±",
        "",
    ),
    "cf_lai_lo_tu_hoat_dong_dau_tu_985e6cdf": (
        "05",
        "Lãi, lỗ từ hoạt động đầu tư",
        "±",
        "",
    ),
    "cf_chi_phi_lai_vay": ("06", "Chi phí lãi vay", "+", ""),
    "cf_lai_lo_truoc_nhung_thay_doi_von_luu_dong": (
        "08",
        "Lợi nhuận từ hoạt động kinh doanh trước thay đổi vốn lưu động",
        "±",
        "",
    ),
    "cf_tang_giam_cac_khoan_phai_thu_1b1069ea": (
        "09",
        "Tăng, giảm các khoản phải thu",
        "±",
        "",
    ),
    "cf_tang_giam_hang_ton_kho_55b57620": ("10", "Tăng, giảm hàng tồn kho", "±", ""),
    "cf_tang_giam_cac_khoan_phai_tra": ("11", "Tăng, giảm các khoản phải trả", "±", ""),
    "cf_tang_giam_chi_phi_tra_truoc_309ca2e9": (
        "12",
        "Tăng, giảm chi phí trả trước",
        "±",
        "",
    ),
    "cf_chi_phi_lai_vay_da_tra": (
        "14",
        "Tiền lãi vay đã trả",
        "-",
        "A gọi 'Chi phí lãi vay đã trả'; dễ nhầm với dòng 06 'Chi phí lãi vay' (điều chỉnh, dương)",
    ),
    "cf_thue_thu_nhap_doanh_nghiep_da_tra": (
        "15",
        "Thuế thu nhập doanh nghiệp đã nộp",
        "-",
        "",
    ),
    "cf_tien_thu_khac_tu_cac_hoat_dong_kinh_doanh": (
        "16",
        "Tiền thu khác từ hoạt động kinh doanh",
        "+",
        "",
    ),
    "cf_tien_chi_khac_tu_cac_hoat_dong_kinh_doanh": (
        "17",
        "Tiền chi khác cho hoạt động kinh doanh",
        "-",
        "",
    ),
    "cf_luu_chuyen_tien_thuan_tu_cac_hoat_dong_san_xuat_kinh_doanh": (
        "20",
        "Lưu chuyển tiền thuần từ hoạt động kinh doanh",
        "±",
        "",
    ),
    "cf_tien_mua_tai_san_co_dinh_va_cac_tai_san_dai_han_khac": (
        "21",
        "Tiền chi để mua sắm, xây dựng TSCĐ và các tài sản dài hạn khác",
        "-",
        "",
    ),
    "cf_tien_thu_duoc_tu_thanh_ly_tai_san_co_dinh": (
        "22",
        "Tiền thu từ thanh lý, nhượng bán TSCĐ và các tài sản dài hạn khác",
        "+",
        "",
    ),
    "cf_tien_cho_vay_hoac_mua_cong_cu_no": (
        "23",
        "Tiền chi cho vay, mua các công cụ nợ của đơn vị khác",
        "-",
        "",
    ),
    "cf_tien_thu_tu_cho_vay_hoac_thu_tu_phat_hanh_cong_cu_no": (
        "24",
        "Tiền thu hồi cho vay, bán lại các công cụ nợ của đơn vị khác",
        "+",
        "Nhãn A 'thu từ phát hành công cụ nợ' sai nghĩa (phát hành nợ là hoạt động tài chính)",
    ),
    "cf_dau_tu_vao_cac_doanh_nghiep_khac": (
        "25",
        "Tiền chi đầu tư góp vốn vào đơn vị khác",
        "-",
        "",
    ),
    "cf_tien_thu_tu_viec_ban_cac_khoan_dau_tu_vao_cac_doanh_nghiep_khac": (
        "26",
        "Tiền thu hồi đầu tư góp vốn vào đơn vị khác",
        "+",
        "",
    ),
    "cf_co_tuc_va_tien_lai_nhan_duoc": (
        "27",
        "Tiền thu lãi cho vay, cổ tức và lợi nhuận được chia",
        "+",
        "",
    ),
    "cf_luu_chuyen_tien_te_rong_tu_hoat_dong_dau_tu": (
        "30",
        "Lưu chuyển tiền thuần từ hoạt động đầu tư",
        "±",
        "",
    ),
    "cf_tien_thu_tu_phat_hanh_co_phieu_va_von_gop": (
        "31",
        "Tiền thu từ phát hành cổ phiếu, nhận vốn góp của chủ sở hữu",
        "+",
        "",
    ),
    "cf_tien_thu_duoc_cac_khoan_di_vay": ("33", "Tiền thu từ đi vay", "+", ""),
    "cf_tien_tra_cac_khoan_di_vay": ("34", "Tiền trả nợ gốc vay", "-", ""),
    "cf_co_tuc_da_tra": ("36", "Cổ tức, lợi nhuận đã trả cho chủ sở hữu", "-", ""),
    "cf_luu_chuyen_tien_te_tu_hoat_dong_tai_chinh": (
        "40",
        "Lưu chuyển tiền thuần từ hoạt động tài chính",
        "±",
        "",
    ),
    "cf_luu_chuyen_tien_thuan_trong_ky": (
        "50",
        "Lưu chuyển tiền thuần trong kỳ",
        "±",
        "",
    ),
    "cf_tien_va_tuong_duong_tien_dau_ky": (
        "60",
        "Tiền và tương đương tiền đầu kỳ",
        "+",
        "",
    ),
    "cf_anh_huong_cua_chenh_lech_ty_gia": (
        "61",
        "Ảnh hưởng của thay đổi tỷ giá hối đoái quy đổi ngoại tệ",
        "±",
        "",
    ),
    "cf_tien_va_tuong_duong_tien_cuoi_ky": (
        "70",
        "Tiền và tương đương tiền cuối kỳ",
        "+",
        "",
    ),
}

# ---------------------------------------------------------------- provider-derived
# item_code -> (phân loại, lý do, [(tên giả thuyết, {item_code: hệ số})]).
# Phân loại: YES = không có dòng trên mẫu BCTC; DERIVABLE = không có dòng riêng nhưng
# cộng được từ các dòng có trên PDF; CANDIDATE = cần kiểm thêm.
PROVIDER_DERIVED: dict[str, tuple[str, str, list[tuple[str, dict[str, float]]]]] = {
    "is_ebit": (
        "YES",
        "Không có dòng EBIT trên B02-DN; nhà cung cấp tự tính",
        [
            # nguồn A lưu chi phí lãi vay âm, nên LNTT + |lãi vay| = LNTT - lai_vay
            (
                "LNTT + chi phí lãi vay",
                {"is_lai_lo_rong_truoc_thue": 1, "is_trong_do_chi_phi_lai_vay": -1},
            ),
            (
                "LN thuần HĐKD + chi phí lãi vay",
                {
                    "is_lai_lo_tu_hoat_dong_kinh_doanh": 1,
                    "is_trong_do_chi_phi_lai_vay": -1,
                },
            ),
            (
                "LNTT + chi phí tài chính",
                {"is_lai_lo_rong_truoc_thue": 1, "is_chi_phi_tai_chinh": -1},
            ),
            (
                "LNTT - chi phí lãi vay",
                {"is_lai_lo_rong_truoc_thue": 1, "is_trong_do_chi_phi_lai_vay": 1},
            ),
            (
                "LN gộp - CP bán hàng - CP QLDN",
                {
                    "is_lai_gop": 1,
                    "is_chi_phi_ban_hang": 1,
                    "is_chi_phi_quan_ly_doanh_nghiep": 1,
                },
            ),
            (
                "LN thuần HĐKD - (TN tài chính - CP tài chính)",
                {
                    "is_lai_lo_tu_hoat_dong_kinh_doanh": 1,
                    "is_thu_nhap_tai_chinh": -1,
                    "is_chi_phi_tai_chinh": -1,
                },
            ),
            (
                "LNTT - (TN tài chính - CP tài chính)",
                {
                    "is_lai_lo_rong_truoc_thue": 1,
                    "is_thu_nhap_tai_chinh": -1,
                    "is_chi_phi_tai_chinh": -1,
                },
            ),
            (
                "LN gộp - CP bán hàng - CP QLDN + LN khác",
                {
                    "is_lai_gop": 1,
                    "is_chi_phi_ban_hang": 1,
                    "is_chi_phi_quan_ly_doanh_nghiep": 1,
                    "is_thu_nhap_khac_rong_e446ace8": 1,
                },
            ),
        ],
    ),
    "is_ebitda": (
        "YES",
        "Không có dòng EBITDA trên B02-DN; nhà cung cấp tự tính, cần khấu hao từ B03",
        [
            ("EBIT + khấu hao (LCTT)", {"is_ebit": 1, "cf_khau_hao_tscd": 1}),
            (
                "LNTT + lãi vay + khấu hao",
                {
                    "is_lai_lo_rong_truoc_thue": 1,
                    "is_trong_do_chi_phi_lai_vay": -1,
                    "cf_khau_hao_tscd": 1,
                },
            ),
        ],
    ),
    "is_chi_phi_thue_thu_nhap_doanh_nghiep": (
        "DERIVABLE",
        "B02-DN chỉ có dòng 51 (hiện hành) và 52 (hoãn lại), không có dòng tổng",
        [
            (
                "thuế hiện hành + thuế hoãn lại",
                {
                    "is_thue_thu_nhap_doanh_nghiep_hien_thoi": 1,
                    "is_thue_thu_nhap_doanh_nghiep_hoan_lai": 1,
                },
            ),
        ],
    ),
}

# ---------------------------------------------------------------- đẳng thức kiểm dấu
# (id, mô tả, vế trái, {item_code: hệ số} vế phải, item bắt buộc có mặt ở vế phải).
# Cặp *_SIGNED / *_PRINTED: SIGNED giả định chi phí lưu âm (cộng thẳng); PRINTED giả định
# chi phí lưu dương như trên PDF (trừ). Bên nào khớp ~100% cho biết quy ước dấu của A.
IDENTITIES: list[tuple[str, str, str, dict[str, float], list[str]]] = [
    (
        "IS_NET_REV_SIGNED",
        "DT thuần = DT + giảm trừ",
        "is_doanh_so_thuan",
        {"is_doanh_so": 1, "is_cac_khoan_giam_tru": 1},
        ["is_doanh_so", "is_cac_khoan_giam_tru"],
    ),
    (
        "IS_NET_REV_PRINTED",
        "DT thuần = DT - giảm trừ",
        "is_doanh_so_thuan",
        {"is_doanh_so": 1, "is_cac_khoan_giam_tru": -1},
        ["is_doanh_so", "is_cac_khoan_giam_tru"],
    ),
    (
        "IS_GROSS_SIGNED",
        "LN gộp = DT thuần + giá vốn",
        "is_lai_gop",
        {"is_doanh_so_thuan": 1, "is_gia_von_hang_ban": 1},
        ["is_doanh_so_thuan", "is_gia_von_hang_ban"],
    ),
    (
        "IS_GROSS_PRINTED",
        "LN gộp = DT thuần - giá vốn",
        "is_lai_gop",
        {"is_doanh_so_thuan": 1, "is_gia_von_hang_ban": -1},
        ["is_doanh_so_thuan", "is_gia_von_hang_ban"],
    ),
    (
        "IS_OPER_SIGNED",
        "LN HĐKD = LN gộp + TN tài chính + CP tài chính + CP bán hàng + CP QLDN + LD/LK",
        "is_lai_lo_tu_hoat_dong_kinh_doanh",
        {
            "is_lai_gop": 1,
            "is_thu_nhap_tai_chinh": 1,
            "is_chi_phi_tai_chinh": 1,
            "is_chi_phi_ban_hang": 1,
            "is_chi_phi_quan_ly_doanh_nghiep": 1,
            "is_lai_lo_tu_cong_ty_lien_doanh": 1,
        },
        ["is_lai_gop", "is_chi_phi_quan_ly_doanh_nghiep"],
    ),
    (
        "IS_OPER_PRINTED",
        "LN HĐKD = LN gộp + TN tài chính - CP tài chính - CP bán hàng - CP QLDN + LD/LK",
        "is_lai_lo_tu_hoat_dong_kinh_doanh",
        {
            "is_lai_gop": 1,
            "is_thu_nhap_tai_chinh": 1,
            "is_chi_phi_tai_chinh": -1,
            "is_chi_phi_ban_hang": -1,
            "is_chi_phi_quan_ly_doanh_nghiep": -1,
            "is_lai_lo_tu_cong_ty_lien_doanh": 1,
        },
        ["is_lai_gop", "is_chi_phi_quan_ly_doanh_nghiep"],
    ),
    (
        "IS_OTHER_SIGNED",
        "LN khác = TN khác + CP khác",
        "is_thu_nhap_khac_rong_e446ace8",
        {"is_thu_nhap_khac": 1, "is_chi_phi_khac": 1},
        ["is_thu_nhap_khac", "is_chi_phi_khac"],
    ),
    (
        "IS_OTHER_PRINTED",
        "LN khác = TN khác - CP khác",
        "is_thu_nhap_khac_rong_e446ace8",
        {"is_thu_nhap_khac": 1, "is_chi_phi_khac": -1},
        ["is_thu_nhap_khac", "is_chi_phi_khac"],
    ),
    (
        "IS_PBT",
        "LNTT = LN HĐKD + LN khác",
        "is_lai_lo_rong_truoc_thue",
        {"is_lai_lo_tu_hoat_dong_kinh_doanh": 1, "is_thu_nhap_khac_rong_e446ace8": 1},
        ["is_lai_lo_tu_hoat_dong_kinh_doanh"],
    ),
    (
        "IS_PAT_SIGNED",
        "LNST = LNTT + CP thuế TNDN",
        "is_lai_lo_thuan_sau_thue",
        {"is_lai_lo_rong_truoc_thue": 1, "is_chi_phi_thue_thu_nhap_doanh_nghiep": 1},
        ["is_lai_lo_rong_truoc_thue", "is_chi_phi_thue_thu_nhap_doanh_nghiep"],
    ),
    (
        "IS_PAT_PRINTED",
        "LNST = LNTT - CP thuế TNDN",
        "is_lai_lo_thuan_sau_thue",
        {"is_lai_lo_rong_truoc_thue": 1, "is_chi_phi_thue_thu_nhap_doanh_nghiep": -1},
        ["is_lai_lo_rong_truoc_thue", "is_chi_phi_thue_thu_nhap_doanh_nghiep"],
    ),
    (
        "IS_PAT_SPLIT",
        "LNST = công ty mẹ + cổ đông thiểu số",
        "is_lai_lo_thuan_sau_thue",
        {
            "is_loi_nhuan_cua_co_dong_cua_cong_ty_me": 1,
            "is_loi_ich_cua_co_dong_thieu_so": 1,
        },
        ["is_loi_nhuan_cua_co_dong_cua_cong_ty_me"],
    ),
    (
        "BS_ASSETS",
        "Tổng tài sản = TS ngắn hạn + TS dài hạn",
        "bs_tong_tai_san",
        {"bs_tai_san_ngan_han": 1, "bs_tai_san_dai_han": 1},
        ["bs_tai_san_ngan_han", "bs_tai_san_dai_han"],
    ),
    (
        "BS_BALANCE",
        "Tổng tài sản = Tổng nguồn vốn",
        "bs_tong_tai_san",
        {"bs_tong_cong_nguon_von": 1},
        ["bs_tong_cong_nguon_von"],
    ),
    (
        "BS_SOURCES",
        "Tổng nguồn vốn = Nợ phải trả + VCSH (400)",
        "bs_tong_cong_nguon_von",
        {"bs_no_phai_tra": 1, "bs_von_chu_so_huu_4d280b22": 1},
        ["bs_no_phai_tra", "bs_von_chu_so_huu_4d280b22"],
    ),
    (
        "BS_LIAB",
        "Nợ phải trả = Nợ ngắn hạn + Nợ dài hạn",
        "bs_no_phai_tra",
        {"bs_no_ngan_han": 1, "bs_no_dai_han": 1},
        ["bs_no_ngan_han"],
    ),
    (
        "BS_CASH",
        "Tiền và TĐ tiền = Tiền + Các khoản TĐ tiền",
        "bs_tien_va_tuong_duong_tien",
        {"bs_tien": 1, "bs_cac_khoan_tuong_duong_tien": 1},
        ["bs_tien"],
    ),
    (
        "BS_INV_SIGNED",
        "HTK ròng = HTK + dự phòng (dự phòng lưu âm)",
        "bs_hang_ton_kho_rong_746c904f",
        {"bs_hang_ton_kho": 1, "bs_du_phong_giam_gia_htk": 1},
        ["bs_hang_ton_kho", "bs_du_phong_giam_gia_htk"],
    ),
    (
        "BS_INV_PRINTED",
        "HTK ròng = HTK - dự phòng (dự phòng lưu dương)",
        "bs_hang_ton_kho_rong_746c904f",
        {"bs_hang_ton_kho": 1, "bs_du_phong_giam_gia_htk": -1},
        ["bs_hang_ton_kho", "bs_du_phong_giam_gia_htk"],
    ),
    (
        "BS_PPE_SIGNED",
        "GTCL TSCĐHH = nguyên giá + hao mòn (hao mòn lưu âm)",
        "bs_gtcl_tscd_huu_hinh",
        {"bs_nguyen_gia_tscd_huu_hinh": 1, "bs_khau_hao_luy_ke_tscd_huu_hinh": 1},
        ["bs_nguyen_gia_tscd_huu_hinh", "bs_khau_hao_luy_ke_tscd_huu_hinh"],
    ),
    (
        "BS_PPE_PRINTED",
        "GTCL TSCĐHH = nguyên giá - hao mòn (hao mòn lưu dương)",
        "bs_gtcl_tscd_huu_hinh",
        {"bs_nguyen_gia_tscd_huu_hinh": 1, "bs_khau_hao_luy_ke_tscd_huu_hinh": -1},
        ["bs_nguyen_gia_tscd_huu_hinh", "bs_khau_hao_luy_ke_tscd_huu_hinh"],
    ),
    (
        "CF_NET",
        "LCTT trong kỳ = HĐKD + HĐĐT + HĐTC",
        "cf_luu_chuyen_tien_thuan_trong_ky",
        {
            "cf_luu_chuyen_tien_thuan_tu_cac_hoat_dong_san_xuat_kinh_doanh": 1,
            "cf_luu_chuyen_tien_te_rong_tu_hoat_dong_dau_tu": 1,
            "cf_luu_chuyen_tien_te_tu_hoat_dong_tai_chinh": 1,
        },
        ["cf_luu_chuyen_tien_thuan_tu_cac_hoat_dong_san_xuat_kinh_doanh"],
    ),
    (
        "CF_END",
        "Tiền cuối kỳ = đầu kỳ + LCTT + ảnh hưởng tỷ giá",
        "cf_tien_va_tuong_duong_tien_cuoi_ky",
        {
            "cf_tien_va_tuong_duong_tien_dau_ky": 1,
            "cf_luu_chuyen_tien_thuan_trong_ky": 1,
            "cf_anh_huong_cua_chenh_lech_ty_gia": 1,
        },
        ["cf_tien_va_tuong_duong_tien_dau_ky", "cf_luu_chuyen_tien_thuan_trong_ky"],
    ),
    (
        "X_CF_BS_CASH",
        "Tiền cuối kỳ (LCTT) = Tiền và TĐ tiền (CĐKT)",
        "cf_tien_va_tuong_duong_tien_cuoi_ky",
        {"bs_tien_va_tuong_duong_tien": 1},
        ["bs_tien_va_tuong_duong_tien"],
    ),
    (
        "X_CF_IS_PBT",
        "LNTT (LCTT) = LNTT (KQKD)",
        "cf_lai_truoc_thue",
        {"is_lai_lo_rong_truoc_thue": 1},
        ["is_lai_lo_rong_truoc_thue"],
    ),
]

# Từ khóa nhận diện dòng chi phí / giảm trừ khi item không có trong VAS_REFERENCE.
_COST_NAME = re.compile(
    r"^(chi phí|giá vốn|các khoản giảm trừ|dự phòng|khấu hao|hao mòn|lỗ |tiền chi|tiền trả|"
    r"cổ tức đã trả|thuế .*đã (trả|nộp)|cổ phiếu quỹ)|chi phí lãi vay",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- helpers
def _norm(s: str) -> str:
    s = unicodedata.normalize("NFC", str(s)).lower()
    s = re.sub(r"\(\*\)|[^\w\s]", " ", s)
    s = re.sub(r"\bvà các khoản\b", "và", s)
    return re.sub(r"\s+", " ", s).strip()


def _close(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.abs(a - b) <= np.maximum(
        ABS_TOL, REL_TOL * np.maximum(np.abs(a), np.abs(b))
    )


def _sign_label(n_pos: int, n_neg: int) -> str:
    n = n_pos + n_neg
    if n == 0:
        return "NO_DATA"
    if n_pos / n >= DOMINANT_SHARE:
        return "POSITIVE"
    if n_neg / n >= DOMINANT_SHARE:
        return "NEGATIVE"
    return "MIXED"


def _fmt_examples(g: pd.DataFrame, k: int = N_EXAMPLES) -> str:
    g = g.reindex(g["value"].abs().sort_values(ascending=False).index).head(k)
    return "; ".join(f"{r.ticker}:{int(r.year)}:{r.value:.0f}" for r in g.itertuples())


def item_templates(df: pd.DataFrame) -> dict[str, str]:
    """item_code -> ordinary / financial / mixed theo mẫu biểu của các mã có giá trị."""
    tmpl = template_by_ticker(df)
    rep = df[df["value"].notna() & (df["value"] != 0)][
        ["item_code", "ticker"]
    ].drop_duplicates()
    rep = rep.assign(fin=rep["ticker"].map(tmpl).ne("ordinary_or_unknown"))
    out = {}
    for code, g in rep.groupby("item_code"):
        share = g["fin"].mean()
        out[code] = (
            "financial" if share >= 0.9 else "ordinary" if share <= 0.1 else "mixed"
        )
    return out


def wide(df: pd.DataFrame) -> pd.DataFrame:
    """(ticker, year) x item_code; 0 coi như ô trống (giống D2)."""
    w = df.pivot_table(
        index=["ticker", "year"], columns="item_code", values="value", aggfunc="first"
    )
    return w.replace(0, np.nan)


def load_pdf_checks(path: Path | None) -> pd.DataFrame | None:
    if path is None:
        return None
    pc = pd.read_csv(path, encoding="utf-8-sig")
    missing = [c for c in PDF_CHECK_COLUMNS[:5] if c not in pc.columns]
    if missing:
        raise ValueError(f"pdf-checks thiếu cột: {missing}")
    pc["ticker"] = pc["ticker"].astype(str).str.strip().str.upper()
    pc["year"] = pd.to_numeric(pc["year"], errors="coerce").astype("Int64")
    pc["pdf_value_as_printed"] = pd.to_numeric(
        pc["pdf_value_as_printed"], errors="coerce"
    )
    return pc


# ---------------------------------------------------------------- identity checks
def build_identity_checks(w: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for cid, desc, lhs, rhs, required in IDENTITIES:
        cols = [lhs, *rhs]
        if any(c not in w.columns for c in [lhs, *required]):
            rows.append(
                {
                    "check_id": cid,
                    "description": desc,
                    "n_tested": 0,
                    "n_pass": 0,
                    "pass_rate": "",
                    "n_tested_pilot_window": 0,
                    "pass_rate_pilot_window": "",
                    "status": "NOT_TESTABLE",
                    "fail_years": "",
                    "fail_examples": "",
                }
            )
            continue
        sub = w.reindex(columns=cols)
        mask = sub[[lhs, *required]].notna().all(axis=1)
        sub = sub[mask]
        rhs_val = sum(sub[c].fillna(0) * k for c, k in rhs.items())
        ok = _close(sub[lhs].to_numpy(), rhs_val.to_numpy())
        n, p = len(sub), int(ok.sum())
        by_year = (
            pd.Series(ok, index=sub.index.get_level_values("year"))
            .groupby(level=0)
            .agg(["mean", "size"])
        )
        fail_years = by_year[
            (by_year["size"] >= MIN_OBS_PER_YEAR) & (by_year["mean"] < IDENTITY_PASS)
        ]
        diff = (sub[lhs] - rhs_val)[~ok]
        ex = diff.abs().sort_values(ascending=False).head(N_EXAMPLES).index
        rate = p / n if n else None
        yrs = sub.index.get_level_values("year")
        pw = ok[(yrs >= PILOT_WINDOW[0]) & (yrs <= PILOT_WINDOW[1])]
        rows.append(
            {
                "check_id": cid,
                "description": desc,
                "n_tested": n,
                "n_pass": p,
                "pass_rate": round(rate, 4) if rate is not None else "",
                "n_tested_pilot_window": len(pw),
                "pass_rate_pilot_window": round(float(pw.mean()), 4) if len(pw) else "",
                "status": "NOT_TESTABLE"
                if n == 0
                else "HOLDS"
                if rate >= IDENTITY_PASS
                else "FAILS",
                "fail_years": ";".join(
                    f"{int(y)}({m:.2f})" for y, m in fail_years["mean"].items()
                ),
                "fail_examples": "; ".join(
                    f"{t}:{int(y)}:diff={diff[(t, y)]:.0f}" for t, y in ex
                ),
            }
        )
    return pd.DataFrame(rows)


def _identity_evidence(checks: pd.DataFrame) -> dict[str, str]:
    """item_code -> 'CHECK_ID=HOLDS(0.998)' cho các đẳng thức mà item tham gia."""
    ev: dict[str, list[str]] = {}
    status = checks.set_index("check_id")
    for cid, _desc, lhs, rhs, _req in IDENTITIES:
        if cid not in status.index or status.at[cid, "status"] == "NOT_TESTABLE":
            continue
        s = f"{cid}={status.at[cid, 'status']}({status.at[cid, 'pass_rate']})"
        for c in [lhs, *rhs]:
            ev.setdefault(c, []).append(s)
    return {k: ";".join(v) for k, v in ev.items()}


# ---------------------------------------------------------------- sign_convention
def build_sign_convention(
    df: pd.DataFrame, checks: pd.DataFrame, pdf: pd.DataFrame | None
) -> pd.DataFrame:
    tmpl = item_templates(df)
    evidence = _identity_evidence(checks)
    rows = []
    for (st, code), g in df.groupby(["statement", "item_code"], sort=True):
        name = min(g["item_name"].unique())
        v = g[g["value"].notna() & (g["value"] != 0)]
        n_pos, n_neg = int((v["value"] > 0).sum()), int((v["value"] < 0).sum())
        observed = _sign_label(n_pos, n_neg)
        ref = VAS_REFERENCE.get(code)
        printed = ref[2] if ref else UNKNOWN
        if ref is None and _COST_NAME.search(name):
            printed_basis = "name_rule_cost_like"
        else:
            printed_basis = "vas_template" if ref else ""
        if printed in ("+", "-") and observed in ("POSITIVE", "NEGATIVE"):
            same = (printed == "+") == (observed == "POSITIVE")
            vs = "SAME" if same else "FLIPPED"
        elif printed == "±":
            vs = "EITHER_SIGN"
        elif observed == "MIXED" and printed in ("+", "-"):
            vs = "MIXED_IN_A"
        else:
            vs = UNKNOWN
        # theo năm: năm có dấu chủ đạo khác dấu chủ đạo toàn cột
        flips = []
        if observed in ("POSITIVE", "NEGATIVE"):
            for y, gy in v.groupby("year"):
                if len(gy) < MIN_OBS_PER_YEAR:
                    continue
                ly = _sign_label(
                    int((gy["value"] > 0).sum()), int((gy["value"] < 0).sum())
                )
                if ly != observed:
                    flips.append(f"{int(y)}:{ly}")
        minority = (
            v[v["value"] < 0]
            if observed == "POSITIVE"
            else v[v["value"] > 0]
            if observed == "NEGATIVE"
            else v.iloc[0:0]
        )
        if vs == "FLIPPED":
            rule = "Nguồn A lưu ngược dấu so với PDF: so với PDF dùng -value; khi trả lời 'chi phí bao nhiêu' dùng |value|. Không đảo dấu toàn cột trong dữ liệu."
        elif vs == "SAME":
            rule = "Cùng dấu với PDF; dùng nguyên giá trị."
        elif vs == "EITHER_SIGN":
            rule = "Dòng kết quả/chênh lệch, âm là lỗ/giảm; dùng nguyên giá trị."
        elif vs == "MIXED_IN_A":
            rule = "Dấu không ổn định ở nguồn A: chưa dùng làm gold cho tới khi đối chiếu PDF."
        else:
            rule = "Chưa có tham chiếu mẫu BCTC: UNKNOWN, không dùng làm gold."
        row = {
            "statement": st,
            "item_code": code,
            "item_name": name,
            "template_scope": tmpl.get(code, "no_data"),
            "vas_code": ref[0] if ref else UNKNOWN,
            "expected_sign_pdf": printed,
            "expected_sign_pdf_basis": printed_basis,
            "n_nonzero": len(v),
            "n_pos": n_pos,
            "n_neg": n_neg,
            "share_neg": round(n_neg / len(v), 4) if len(v) else "",
            "expected_sign_source_a": observed,
            "sign_vs_pdf": vs,
            "year_sign_changes": ";".join(flips),
            "n_minority_sign": len(minority),
            "minority_examples": _fmt_examples(minority) if len(minority) else "",
            "identity_evidence": evidence.get(code, ""),
            "handling_rule": rule,
            "pdf_sign_checked": 0,
            "pdf_sign_flipped": 0,
        }
        if pdf is not None:
            pc = pdf[pdf["item_code"] == code].merge(
                g[["ticker", "year", "value"]], on=["ticker", "year"], how="inner"
            )
            pc = pc[
                pc["pdf_value_as_printed"].notna()
                & pc["value"].notna()
                & (pc["value"] != 0)
            ]
            row["pdf_sign_checked"] = len(pc)
            row["pdf_sign_flipped"] = int(
                (np.sign(pc["value"]) != np.sign(pc["pdf_value_as_printed"])).sum()
            )
        rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- equivalence
def find_equivalent_pairs(df: pd.DataFrame) -> pd.DataFrame:
    """Cặp item_code (cùng loại BC) bằng nhau (hoặc đối dấu) ở >=99% ô cùng có giá trị."""
    out = []
    for st, g in df.groupby("statement"):
        w = wide(g)
        codes = list(w.columns)
        m = w.to_numpy(dtype=float)
        present = ~np.isnan(m)
        for i in range(len(codes) - 1):
            a = m[:, i : i + 1]
            pa = present[:, i : i + 1]
            if pa.sum() < EQUIV_MIN_OVERLAP:
                continue
            rest = m[:, i + 1 :]
            both = pa & present[:, i + 1 :]
            n_both = both.sum(axis=0)
            with np.errstate(invalid="ignore"):
                tol = np.maximum(ABS_TOL, REL_TOL * np.abs(a))
                eq = (np.abs(rest - a) <= tol) & both
                neg = (np.abs(rest + a) <= tol) & both
            for j in np.nonzero(n_both >= EQUIV_MIN_OVERLAP)[0]:
                for kind, cnt in (
                    ("EQUAL", eq[:, j].sum()),
                    ("NEGATED", neg[:, j].sum()),
                ):
                    if cnt / n_both[j] >= EQUIV_SHARE:
                        out.append(
                            {
                                "statement": st,
                                "item_code_a": codes[i],
                                "item_code_b": codes[i + 1 + j],
                                "relation": kind,
                                "n_overlap": int(n_both[j]),
                                "share": round(cnt / n_both[j], 4),
                            }
                        )
    return pd.DataFrame(
        out,
        columns=[
            "statement",
            "item_code_a",
            "item_code_b",
            "relation",
            "n_overlap",
            "share",
        ],
    )


# ---------------------------------------------------------------- provider_derived
def build_provider_derived(
    df: pd.DataFrame, w_all: pd.DataFrame, units: pd.DataFrame
) -> pd.DataFrame:
    names = df.groupby("item_code")["item_name"].first().to_dict()
    stmts = df.groupby("item_code")["statement"].first().to_dict()
    rows = []
    for code in sorted(names):
        ref = VAS_REFERENCE.get(code)
        if code in PROVIDER_DERIVED:
            cls, reason, hyps = PROVIDER_DERIVED[code]
        elif ref is not None:
            cls, reason, hyps = "NO", f"Có dòng {ref[0]} '{ref[1]}' trên mẫu BCTC", []
        else:
            cls, reason, hyps = (
                UNKNOWN,
                "Chưa có tham chiếu mẫu BCTC cho chỉ tiêu này",
                [],
            )
        tested = []
        best = ("", 0.0, 0)
        for hname, terms in hyps:
            cols = [code, *terms]
            if any(c not in w_all.columns for c in cols):
                tested.append(f"{hname}: NOT_TESTABLE")
                continue
            sub = w_all[cols].dropna(subset=[code, next(iter(terms))])
            if not len(sub):
                tested.append(f"{hname}: n=0")
                continue
            rhs = sum(sub[c].fillna(0) * k for c, k in terms.items())
            rate = float(_close(sub[code].to_numpy(), rhs.to_numpy()).mean())
            tested.append(f"{hname}: {rate:.3f} (n={len(sub)})")
            if rate > best[1]:
                best = (hname, rate, len(sub))
        if cls == "YES":
            action = "EXCLUDE_FROM_GOLD"
        elif cls == "DERIVABLE":
            action = "GOLD_ONLY_VIA_PDF_LINES"
        elif cls == "NO":
            action = "OK_IF_PDF_VERIFIED"
        else:
            action = "EXCLUDE_UNTIL_MAPPED"
        rows.append(
            {
                "statement": stmts[code],
                "item_code": code,
                "source_label": names[code],
                "is_provider_derived": cls,
                "reason": reason,
                "formula_hypotheses_tested": " | ".join(tested),
                "best_formula": best[0]
                if best[1] >= IDENTITY_PASS
                else (UNKNOWN if hyps else ""),
                "best_formula_match_rate": round(best[1], 4) if hyps else "",
                "best_formula_n": best[2] if hyps else "",
                "gold_action": action,
            }
        )
    out = pd.DataFrame(rows)
    if units is not None and "exceptions" in units.columns:
        flagged = set(
            units.loc[
                units["exceptions"]
                .fillna("")
                .str.contains("PROVIDER_DERIVED_CANDIDATE"),
                "item_code",
            ]
        )
        out["d2_flag"] = (
            out["item_code"]
            .isin(flagged)
            .map({True: "PROVIDER_DERIVED_CANDIDATE", False: ""})
        )
    return out


# ---------------------------------------------------------------- label_alignment
def build_label_alignment(
    df: pd.DataFrame, pairs: pd.DataFrame, pdf: pd.DataFrame | None
) -> pd.DataFrame:
    tmpl = item_templates(df)
    names = df.groupby("item_code")["item_name"].agg(lambda s: sorted(s.unique()))
    stmts = df.groupby("item_code")["statement"].first()
    by_concept: dict[tuple[str, str], list[str]] = {}
    for code, ref in VAS_REFERENCE.items():
        if code in names.index:
            by_concept.setdefault((stmts[code], ref[0]), []).append(code)
    rel: dict[str, list[str]] = {}
    for r in pairs.itertuples():
        rel.setdefault(r.item_code_a, []).append(
            f"{r.item_code_b}({r.relation},{r.share})"
        )
        rel.setdefault(r.item_code_b, []).append(
            f"{r.item_code_a}({r.relation},{r.share})"
        )
    rows = []
    for code in names.index:
        std = names[code][0]
        ref = VAS_REFERENCE.get(code)
        notes = []
        if len(names[code]) > 1:
            notes.append(
                f"A có {len(names[code])} tên cho mã này: {' / '.join(names[code])}"
            )
        if code in PROVIDER_DERIVED and PROVIDER_DERIVED[code][0] == "YES":
            status, vas_label, vas_code = "NO_VAS_LINE", "", ""
        elif ref is None:
            status, vas_label, vas_code = "NOT_MAPPED", UNKNOWN, UNKNOWN
        else:
            vas_code, vas_label, _sign, note = ref
            siblings = [
                c for c in by_concept.get((stmts[code], vas_code), []) if c != code
            ]
            if note:
                notes.append(note)
            if siblings:
                notes.append("Cùng dòng mẫu với: " + ", ".join(siblings))
            if note or siblings:
                status = "AMBIGUOUS"
            elif _norm(std) == _norm(vas_label):
                status = "EXACT"
            else:
                status = "PROVIDER_RENAMED"
        if code in PROVIDER_DERIVED and PROVIDER_DERIVED[code][0] == "DERIVABLE":
            status = "NO_VAS_LINE"
            notes.append(PROVIDER_DERIVED[code][1])
        row = {
            "statement": stmts[code],
            "item_code": code,
            "standardized_name": std,
            "template_scope": tmpl.get(code, "no_data"),
            "vas_code": vas_code,
            "vas_template_label": vas_label,
            "original_pdf_label": UNKNOWN,
            "match_status": status,
            "pdf_match_status": "NOT_PDF_VERIFIED",
            "n_pdf_checks": 0,
            "same_value_items": "; ".join(rel.get(code, [])),
            "notes": " | ".join(notes),
        }
        if pdf is not None:
            pc = pdf[pdf["item_code"] == code]
            if len(pc):
                labels = pc["pdf_label"].dropna().astype(str)
                row["n_pdf_checks"] = len(pc)
                row["original_pdf_label"] = (
                    labels.mode().iat[0] if len(labels) else UNKNOWN
                )
                ok = (
                    labels.map(_norm).eq(_norm(vas_label))
                    if ref
                    else pd.Series([], dtype=bool)
                )
                row["pdf_match_status"] = (
                    "PDF_MATCHES_TEMPLATE"
                    if len(ok) and ok.all()
                    else "PDF_DIFFERS_FROM_TEMPLATE"
                    if len(ok)
                    else "PDF_CHECKED"
                )
        rows.append(row)
    return (
        pd.DataFrame(rows)
        .sort_values(["statement", "item_code"])
        .reset_index(drop=True)
    )


# ---------------------------------------------------------------- run
def build_summary(sign, prov, label, checks, pairs, pdf) -> dict:
    ordinary = sign["template_scope"].isin(["ordinary", "mixed"])
    return {
        "dataset_revision": DATASET_REVISION,
        "n_items": len(sign),
        "n_items_mapped_to_vas_template": int(sign["vas_code"].ne(UNKNOWN).sum()),
        "sign_vs_pdf_counts": sign["sign_vs_pdf"].value_counts().to_dict(),
        "flipped_items": sign.loc[
            sign["sign_vs_pdf"] == "FLIPPED", "item_code"
        ].tolist(),
        "items_with_year_sign_changes_ordinary": sign.loc[
            ordinary & sign["year_sign_changes"].ne(""), "item_code"
        ].tolist(),
        "identity_checks": checks.set_index("check_id")[
            ["status", "pass_rate", "n_tested"]
        ].to_dict(orient="index"),
        "provider_derived_counts": prov["is_provider_derived"].value_counts().to_dict(),
        "provider_derived_best_formula": prov.loc[
            prov["is_provider_derived"].isin(["YES", "DERIVABLE"]),
            ["item_code", "best_formula", "best_formula_match_rate"],
        ].to_dict(orient="records"),
        "label_match_status_counts": label["match_status"].value_counts().to_dict(),
        "n_equivalent_pairs": len(pairs),
        "pdf_checks_rows": 0 if pdf is None else len(pdf),
    }


def run_audit(
    df: pd.DataFrame,
    out_dir: Path,
    pdf_checks: pd.DataFrame | None = None,
    units: pd.DataFrame | None = None,
) -> dict:
    validate_schema(df)
    df = _prep(df)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    w_all = wide(df)
    checks = build_identity_checks(w_all)
    sign = build_sign_convention(df, checks, pdf_checks)
    pairs = find_equivalent_pairs(df)
    prov = build_provider_derived(df, w_all, units)
    label = build_label_alignment(df, pairs, pdf_checks)
    sign.to_csv(out_dir / "sign_convention.csv", index=False, encoding="utf-8")
    prov.to_csv(out_dir / "provider_derived.csv", index=False, encoding="utf-8")
    label.to_csv(out_dir / "label_alignment.csv", index=False, encoding="utf-8")
    checks.to_csv(out_dir / "d4_identity_checks.csv", index=False, encoding="utf-8")
    summary = build_summary(sign, prov, label, checks, pairs, pdf_checks)
    (out_dir / "d4_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--parquet-dir", type=Path, required=True, help="Snapshot nguồn A (*.parquet)"
    )
    ap.add_argument("--out", type=Path, default=Path("data/audit"))
    ap.add_argument(
        "--pdf-checks", type=Path, default=None, help="CSV đối chiếu PDF (tùy chọn)"
    )
    ap.add_argument(
        "--unit-audit", type=Path, default=Path("data/audit/unit_audit.csv")
    )
    args = ap.parse_args(argv)
    df = load_parquet_dir(args.parquet_dir)
    units = pd.read_csv(args.unit_audit) if args.unit_audit.exists() else None
    summary = run_audit(df, args.out, load_pdf_checks(args.pdf_checks), units)
    json.dump(summary, sys.stdout, ensure_ascii=False, indent=2, default=str)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
