"""Unit tests cho src/data/audit_d4.py.

Dữ liệu dưới đây là FIXTURE GIẢ ĐỊNH (ticker FIXA/FIXB/FIXC), không phải số liệu doanh nghiệp thật.
Quy ước của fixture giống điều D4 cần phát hiện: chi phí lưu âm, EBIT = LNTT + |lãi vay|.
"""

import json
from pathlib import Path

import pandas as pd
import pytest

from src.data import audit_d4 as a

NAMES = {
    "is_doanh_so": "Doanh số",
    "is_cac_khoan_giam_tru": "Các khoản giảm trừ",
    "is_doanh_so_thuan": "Doanh số thuần",
    "is_gia_von_hang_ban": "Giá vốn hàng bán",
    "is_lai_gop": "Lãi gộp",
    "is_chi_phi_quan_ly_doanh_nghiep": "Chi phí quản lý doanh nghiệp",
    "is_trong_do_chi_phi_lai_vay": "Trong đó: Chi phí lãi vay",
    "is_lai_lo_rong_truoc_thue": "Lãi/(lỗ) ròng trước thuế",
    "is_ebit": "EBIT",
    "bs_tong_tai_san": "TỔNG TÀI SẢN",
    "bs_tong_cong_tai_san": "TỔNG CỘNG TÀI SẢN",
    "bs_xyz_unmapped": "Chỉ tiêu lạ",
}


def _row(ticker, year, code, value):
    st = {"is": "income_statement", "bs": "balance_sheet"}[code[:2]]
    return {
        "ticker": ticker,
        "year": year,
        "exchange": "HSX",
        "statement": st,
        "item_code": code,
        "item_name": NAMES[code],
        "value": value,
        "source_file": "HSX_Tong_Hop.xlsx",
        "source_sheet": "Sheet1",
    }


@pytest.fixture
def df():
    rows = []
    for t in ("FIXA", "FIXB", "FIXC"):
        for y in range(2010, 2025):  # 3 mã x 15 năm = 45 ô / chỉ tiêu
            k = 1 + (y - 2010) / 10 + (0.5 if t == "FIXB" else 0)
            gross_rev = 1_000e9 * k
            ded = -10e9 * k
            net = gross_rev + ded
            cogs = -700e9 * k
            gp = net + cogs
            sga = -50e9 * k
            interest = -20e9 * k
            pbt = gp + sga
            ta = 5_000e9 * k
            rows += [
                _row(t, y, "is_doanh_so", gross_rev),
                _row(t, y, "is_cac_khoan_giam_tru", ded),
                _row(t, y, "is_doanh_so_thuan", net),
                _row(t, y, "is_gia_von_hang_ban", cogs),
                _row(t, y, "is_lai_gop", gp),
                _row(t, y, "is_chi_phi_quan_ly_doanh_nghiep", sga),
                _row(t, y, "is_trong_do_chi_phi_lai_vay", interest),
                _row(t, y, "is_lai_lo_rong_truoc_thue", pbt),
                _row(t, y, "is_ebit", pbt - interest),
                _row(t, y, "bs_tong_tai_san", ta),
                _row(t, y, "bs_tong_cong_tai_san", ta),
                _row(t, y, "bs_xyz_unmapped", 1e9 if y % 2 else -1e9),
            ]
    d = pd.DataFrame(rows)
    # một ca bất thường: giá vốn dương
    d.loc[
        (d.ticker == "FIXC")
        & (d.year == 2020)
        & (d.item_code == "is_gia_von_hang_ban"),
        "value",
    ] = 5e9
    return d


@pytest.fixture
def out(df, tmp_path):
    summary = a.run_audit(df, tmp_path)
    return summary, tmp_path


def _csv(path: Path, name: str) -> pd.DataFrame:
    return pd.read_csv(path / name, keep_default_na=False)


def test_writes_three_deliverables_and_evidence(out):
    _, p = out
    for f in (
        "sign_convention.csv",
        "provider_derived.csv",
        "label_alignment.csv",
        "d4_identity_checks.csv",
        "d4_summary.json",
    ):
        assert (p / f).exists(), f
    json.loads((p / "d4_summary.json").read_text(encoding="utf-8"))


def test_cost_stored_negative_is_flagged_flipped_with_example(out):
    _, p = out
    s = _csv(p, "sign_convention.csv").set_index("item_code")
    cogs = s.loc["is_gia_von_hang_ban"]
    assert cogs["expected_sign_pdf"] == "+"
    assert cogs["expected_sign_source_a"] == "NEGATIVE"
    assert cogs["sign_vs_pdf"] == "FLIPPED"
    assert int(cogs["n_minority_sign"]) == 1
    assert "FIXC:2020:5000000000" in cogs["minority_examples"]
    assert "Không đảo dấu toàn cột" in cogs["handling_rule"]
    assert s.loc["bs_tong_tai_san", "sign_vs_pdf"] == "SAME"
    assert s.loc["is_lai_gop", "sign_vs_pdf"] == "EITHER_SIGN"
    assert s.loc["bs_xyz_unmapped", "sign_vs_pdf"] == "UNKNOWN"
    assert s.loc["bs_xyz_unmapped", "expected_sign_source_a"] == "MIXED"


def test_values_are_not_modified(df, tmp_path):
    before = df.copy()
    a.run_audit(df, tmp_path)
    pd.testing.assert_frame_equal(df, before)


def test_identity_checks_pick_signed_convention(out):
    _, p = out
    c = _csv(p, "d4_identity_checks.csv").set_index("check_id")
    assert c.loc["IS_NET_REV_SIGNED", "status"] == "HOLDS"
    assert c.loc["IS_NET_REV_PRINTED", "status"] == "FAILS"
    assert c.loc["IS_GROSS_PRINTED", "status"] == "FAILS"
    # ca giá vốn dương làm 1/45 ô hỏng đẳng thức SIGNED nhưng vẫn >= 95%
    assert c.loc["IS_GROSS_SIGNED", "status"] == "HOLDS"
    assert int(c.loc["IS_GROSS_SIGNED", "n_pass"]) == 44
    assert "FIXC:2020" in c.loc["IS_GROSS_SIGNED", "fail_examples"]
    assert c.loc["CF_NET", "status"] == "NOT_TESTABLE"


def test_provider_derived_ebit_formula_found(out):
    _, p = out
    pdv = _csv(p, "provider_derived.csv").set_index("item_code")
    e = pdv.loc["is_ebit"]
    assert e["is_provider_derived"] == "YES"
    assert e["gold_action"] == "EXCLUDE_FROM_GOLD"
    assert e["best_formula"] == "LNTT + chi phí lãi vay"
    assert float(e["best_formula_match_rate"]) == 1.0
    assert pdv.loc["is_gia_von_hang_ban", "is_provider_derived"] == "NO"
    assert pdv.loc["bs_xyz_unmapped", "is_provider_derived"] == "UNKNOWN"
    assert pdv.loc["bs_xyz_unmapped", "gold_action"] == "EXCLUDE_UNTIL_MAPPED"


def test_label_alignment_statuses_and_equivalent_pairs(out):
    _, p = out
    lab = _csv(p, "label_alignment.csv").set_index("item_code")
    assert lab.loc["is_gia_von_hang_ban", "match_status"] == "EXACT"
    assert lab.loc["is_doanh_so_thuan", "match_status"] == "PROVIDER_RENAMED"
    assert lab.loc["is_ebit", "match_status"] == "NO_VAS_LINE"
    assert lab.loc["bs_xyz_unmapped", "match_status"] == "NOT_MAPPED"
    ta = lab.loc["bs_tong_tai_san"]
    assert ta["match_status"] == "AMBIGUOUS"
    assert "bs_tong_cong_tai_san(EQUAL" in ta["same_value_items"]
    assert (lab["original_pdf_label"] == "UNKNOWN").all()
    assert (lab["pdf_match_status"] == "NOT_PDF_VERIFIED").all()


def test_pdf_checks_fill_label_and_sign(df, tmp_path):
    pdf = pd.DataFrame(
        [
            {
                "ticker": "FIXA",
                "year": 2024,
                "item_code": "is_gia_von_hang_ban",
                "pdf_label": "Giá vốn hàng bán",
                "pdf_value_as_printed": 1.0,
                "pdf_url": "u",
                "page": 5,
                "checked_by": "test",
            },
            {
                "ticker": "FIXA",
                "year": 2023,
                "item_code": "is_gia_von_hang_ban",
                "pdf_label": "Giá vốn hàng bán",
                "pdf_value_as_printed": 1.0,
                "pdf_url": "u",
                "page": 5,
                "checked_by": "test",
            },
        ]
    )
    f = tmp_path / "pdf.csv"
    pdf.to_csv(f, index=False)
    a.run_audit(df, tmp_path / "o", a.load_pdf_checks(f))
    lab = _csv(tmp_path / "o", "label_alignment.csv").set_index("item_code")
    assert lab.loc["is_gia_von_hang_ban", "pdf_match_status"] == "PDF_MATCHES_TEMPLATE"
    assert lab.loc["is_gia_von_hang_ban", "original_pdf_label"] == "Giá vốn hàng bán"
    s = _csv(tmp_path / "o", "sign_convention.csv").set_index("item_code")
    assert int(s.loc["is_gia_von_hang_ban", "pdf_sign_checked"]) == 2
    assert int(s.loc["is_gia_von_hang_ban", "pdf_sign_flipped"]) == 2


def test_pdf_checks_require_columns(tmp_path):
    f = tmp_path / "bad.csv"
    pd.DataFrame({"ticker": ["X"]}).to_csv(f, index=False)
    with pytest.raises(ValueError):
        a.load_pdf_checks(f)


def test_reference_codes_exist_in_source_a():
    """Mọi item_code dùng trong tham chiếu phải có trong unit_audit.csv (D2, dữ liệu thật)."""
    codes = set(pd.read_csv("data/audit/unit_audit.csv")["item_code"])
    used = set(a.VAS_REFERENCE) | set(a.PROVIDER_DERIVED)
    for _cid, _d, lhs, rhs, req in a.IDENTITIES:
        used |= {lhs, *rhs, *req}
    for _cls, _r, hyps in a.PROVIDER_DERIVED.values():
        for _n, terms in hyps:
            used |= set(terms)
    assert used <= codes, sorted(used - codes)


def test_no_gold_or_verifier_imports():
    src = Path("src/data/audit_d4.py").read_text(encoding="utf-8")
    assert "verifiers" not in src and "generation" not in src
    assert "data/gold" not in src


def test_identity_reports_pilot_window_rate(out):
    _, p = out
    c = _csv(p, "d4_identity_checks.csv").set_index("check_id")
    # fixture có 2023-2024 trong khung pilot: 3 mã x 2 năm
    assert int(c.loc["IS_GROSS_SIGNED", "n_tested_pilot_window"]) == 6
    assert float(c.loc["IS_GROSS_SIGNED", "pass_rate_pilot_window"]) == 1.0
