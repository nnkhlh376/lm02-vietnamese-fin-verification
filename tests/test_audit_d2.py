"""Unit tests cho src/data/audit_d2.py.

Dữ liệu dưới đây là FIXTURE GIẢ ĐỊNH (ticker FIXA/FIXB/FIXBANK), không phải số liệu doanh nghiệp thật.
"""

import json

import pandas as pd
import pytest

from src.data import audit_d2 as a

SRC = "Tong_Hop_HSX.xlsx"


def _row(ticker, year, statement, code, name, value, sf=SRC, sheet="Sheet1", ex="HSX"):
    return {
        "ticker": ticker,
        "year": year,
        "exchange": ex,
        "statement": statement,
        "item_code": code,
        "item_name": name,
        "value": value,
        "source_file": sf,
        "source_sheet": sheet,
    }


@pytest.fixture
def df():
    rows = []
    # FIXA: doanh nghiệp thường, 2021-2024 liên tiếp, có lợi ích CĐTS (gợi ý hợp nhất)
    for y in (2021, 2022, 2023, 2024):
        rows += [
            _row("FIXA", y, "balance_sheet", "BS_TA", "TỔNG TÀI SẢN", 5e12 + y),
            _row("FIXA", y, "income_statement", "IS_NS", "Doanh số thuần", 4e11),
            _row(
                "FIXA",
                y,
                "income_statement",
                "IS_EPS",
                "Lãi cơ bản trên cổ phiếu",
                2500,
            ),
            _row(
                "FIXA",
                y,
                "income_statement",
                "IS_MI",
                "Lợi ích của cổ đông thiểu số",
                1e9,
            ),
            _row("FIXA", y, "income_statement", "IS_EBITDA", "EBITDA", 9e10),
            _row("FIXA", y, "income_statement", "IS_COGS", "Giá vốn hàng bán", -3e11),
        ]
    # FIXB: có lỗ năm (2019, 2021, 2022) -> không có khung 3 năm liên tiếp
    for y in (2019, 2021, 2022):
        rows += [
            _row(
                "FIXB",
                y,
                "balance_sheet",
                "BS_TA",
                "TỔNG TÀI SẢN",
                8e11,
                ex="HNX",
                sf="Tong_Hop_HNX.xlsx",
            ),
        ]
    rows.append(
        _row(
            "FIXB",
            2020,
            "balance_sheet",
            "BS_TA",
            "TỔNG TÀI SẢN",
            0,
            ex="HNX",
            sf="Tong_Hop_HNX.xlsx",
        )
    )
    # FIXBANK: mẫu biểu ngân hàng
    for y in (2022, 2023, 2024):
        rows += [
            _row(
                "FIXBANK", y, "income_statement", "IS_NII", "Thu nhập lãi thuần", 2e13
            ),
            _row("FIXBANK", y, "balance_sheet", "BS_TA", "TỔNG TÀI SẢN", 6e14),
        ]
    return pd.DataFrame(rows)


def test_longest_run_and_window():
    assert a.longest_consecutive_run([2019, 2021, 2022]) == (2, 2021, 2022)
    assert a.longest_consecutive_run([]) == (0, None, None)
    assert a.latest_window([2020, 2021, 2022, 2024]) == "2020-2022"
    assert a.latest_window([2019, 2021, 2022]) == ""


@pytest.mark.parametrize(
    "name,kind",
    [
        ("Lãi cơ bản trên cổ phiếu", "per_share"),
        ("Tỷ suất lợi nhuận gộp (%)", "percent_or_ratio"),
        ("Số lượng cổ phiếu lưu hành", "count"),
        ("TỔNG TÀI SẢN", "currency"),
        # tên có "nhân viên"/"100%" nhưng là tiền (gặp trong dữ liệu thật)
        ("Thanh toán cho nhân viên và nhà cung cấp", "currency"),
        ("Thu xử lý hàng bồi thường 100%", "currency"),
    ],
)
def test_classify_unit_kind(name, kind):
    assert a.classify_unit_kind(name) == kind


def test_scale_heuristics_are_conservative():
    assert a.infer_currency_scale(5e12) == "VND"
    assert a.infer_currency_scale(None) == a.UNKNOWN
    assert a.infer_currency_scale(0.5) == a.UNKNOWN
    assert a.infer_per_share_scale(2500) == "VND_per_share"
    assert a.infer_per_share_scale(2.5e9) == a.UNKNOWN


def test_schema_validation_rejects_missing_columns(df):
    with pytest.raises(ValueError):
        a.validate_schema(df.drop(columns=["source_file"]))


def test_profile_windows_templates_and_zero_not_reported(df):
    p = a.build_data_profile(a._prep(df)).set_index(["ticker", "statement"])
    fixa = p.loc[("FIXA", "income_statement")]
    assert fixa["latest_3y_window"] == "2022-2024"
    assert bool(fixa["pilot_candidate"]) is True
    fixb = p.loc[("FIXB", "balance_sheet")]
    # năm 2020 có value=0 -> không tính là có báo cáo
    assert fixb["years_reported"] == "2019;2021;2022"
    assert bool(fixb["has_3y_window"]) is False
    assert p.loc[("FIXBANK", "income_statement")]["template_guess"] == "bank"
    assert bool(p.loc[("FIXBANK", "income_statement")]["pilot_candidate"]) is False


def test_unit_audit_flags_and_unknown_without_dictionary(df):
    u = a.build_unit_audit(a._prep(df), None).set_index("item_code")
    assert (u["scale"] == a.UNKNOWN).all()
    assert (u["verification_status"] == a.NOT_VERIFIED).all()
    assert u.loc["IS_EPS", "unit_kind"] == "per_share"
    assert u.loc["IS_EPS", "scale_inferred"] == "VND_per_share"
    assert u.loc["BS_TA", "scale_inferred"] == "VND"
    assert "PROVIDER_DERIVED_CANDIDATE" in u.loc["IS_EBITDA", "exceptions"]
    assert "HAS_NEGATIVE" in u.loc["IS_COGS", "exceptions"]


def test_unit_audit_uses_dictionary_when_present(df):
    d = pd.DataFrame({"item_code": ["IS_EPS"], "unit": ["VND/cổ phiếu"]})
    u = a.build_unit_audit(a._prep(df), d).set_index("item_code")
    assert u.loc["IS_EPS", "scale"] == "VND/cổ phiếu"
    assert u.loc["IS_EPS", "verification_status"] == "FROM_DICTIONARY_NOT_PDF_VERIFIED"
    assert u.loc["BS_TA", "scale"] == a.UNKNOWN


def test_dictionary_vnd_for_eps_is_flagged_not_trusted(df):
    d = pd.DataFrame({"item_code": ["IS_EPS", "BS_TA"], "unit": ["VND", "VND"]})
    u = a.build_unit_audit(a._prep(df), d).set_index("item_code")
    assert u.loc["IS_EPS", "scale"] == a.UNKNOWN
    assert u.loc["IS_EPS", "verification_status"] == "DICTIONARY_CONFLICT"
    assert "DICTIONARY_UNIT_CONFLICT" in u.loc["IS_EPS", "exceptions"]
    assert u.loc["BS_TA", "scale"] == "VND"


def test_per_share_outlier_flagged(df):
    df = df.copy()
    df.loc[(df.item_code == "IS_EPS") & (df.year == 2021), "value"] = -19_880_000
    u = a.build_unit_audit(a._prep(df), None).set_index("item_code")
    assert "PER_SHARE_OUTLIER(1)" in u.loc["IS_EPS", "exceptions"]


def test_scope_is_never_asserted(df):
    s = a.build_scope_period_audit(a._prep(df))
    assert (s["scope"] == a.UNKNOWN).all()
    assert (s["fiscal_year_end"] == a.UNKNOWN).all()
    hints = s.set_index(["ticker", "statement"])["scope_hint"]
    assert hints[("FIXA", "income_statement")] == "CONSOLIDATED_INDICATOR_PRESENT"
    assert hints[("FIXBANK", "income_statement")] == "NO_CONSOLIDATION_INDICATOR"


def test_source_manifest_aggregated_workbook_not_traceable(df):
    m = a.build_source_manifest(a._prep(df)).set_index("source_file")
    assert m.loc[SRC, "per_company_document"] == "NO"
    assert m.loc[SRC, "traceable_to_pdf"] == "NO"
    assert m.loc[SRC, "pdf_url"] == a.UNKNOWN
    assert m.loc[SRC, "verification_status"] == a.NOT_VERIFIED


def test_end_to_end_from_parquet(tmp_path, df):
    root = tmp_path / "snap"
    (root / "data" / "balance_sheet").mkdir(parents=True)
    (root / "data" / "income_statement").mkdir(parents=True)
    df[df.statement == "balance_sheet"].to_parquet(
        root / "data/balance_sheet/HSX.parquet"
    )
    df[df.statement == "income_statement"].to_parquet(
        root / "data/income_statement/HSX.parquet"
    )
    out = tmp_path / "audit"
    assert a.main(["--parquet-dir", str(root), "--out", str(out)]) == 0
    for f in (
        "data_profile.csv",
        "unit_audit.csv",
        "scope_period_audit.csv",
        "source_manifest.csv",
    ):
        assert (out / f).exists()
    summary = json.loads((out / "d2_summary.json").read_text(encoding="utf-8"))
    assert summary["scope_known"] == 0
    assert summary["n_source_traceable_to_pdf"] == 0
    man = pd.read_csv(out / "source_manifest.csv")
    assert man["parquet_sha256"].str.len().gt(0).all()


def test_audit_does_not_touch_gold_or_p1():
    from pathlib import Path

    src = Path(a.__file__).read_text(encoding="utf-8")
    for bad in (
        "gold_",
        "qa_gold",
        "error_types",
        "question_spec",
        "formula_registry",
        "verifiers",
    ):
        assert bad not in src
