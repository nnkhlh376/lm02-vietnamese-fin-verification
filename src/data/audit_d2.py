"""Audit D2 (G0, owner Nhân): 4 file quyết định nguồn dữ liệu cho nguồn A.

Nguồn A: Hugging Face dataset ``thanhnp-uel/vietnam-listed-companies-financial-statements``
(revision ``v1.0.0``, Parquet long-format; cột ticker, year, exchange, statement,
item_code, item_name, value, source_file, source_sheet).

Script chỉ BÁO CÁO những gì dữ liệu thật chứng minh được. Mọi metadata không
suy ra được trực tiếp từ dữ liệu (đơn vị/scale chưa có từ điển, phạm vi
riêng/hợp nhất, PDF công bố, trang) được ghi ``UNKNOWN`` / ``NOT_VERIFIED``.
Các suy luận heuristic (ví dụ scale theo độ lớn giá trị) được tách sang cột
riêng ``*_inferred`` và không bao giờ được coi là đã xác minh.

Đầu ra (mặc định ``data/audit/``):
    data_profile.csv, unit_audit.csv, scope_period_audit.csv,
    source_manifest.csv, d2_summary.json

Chạy:
    # 1) đã có snapshot Parquet (cấu trúc data/<statement>/<EXCHANGE>.parquet)
    python -m src.data.audit_d2 --parquet-dir /path/to/snapshot --out data/audit
    # 2) tự tải từ Hugging Face (cần `hf auth login` nếu dataset bị gated)
    python -m src.data.audit_d2 --download --out data/audit

Không import bất kỳ module verifier/generator nào; không đọc gold.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from itertools import pairwise
from pathlib import Path

import pandas as pd

DATASET_REPO = "thanhnp-uel/vietnam-listed-companies-financial-statements"
DATASET_REVISION = "v1.0.0"
EXPECTED_COLUMNS = [
    "ticker",
    "year",
    "exchange",
    "statement",
    "item_code",
    "item_name",
    "value",
    "source_file",
    "source_sheet",
]
STATEMENTS = ("balance_sheet", "income_statement", "cash_flow")
EXCHANGES = ("HSX", "HNX")
UNKNOWN = "UNKNOWN"
NOT_VERIFIED = "NOT_VERIFIED"
WINDOW_YEARS = 3

# --- quy tắc theo tên chỉ tiêu (chỉ dùng để PHÂN LOẠI, không để xác minh) ---
_PER_SHARE = re.compile(
    r"trên cổ phiếu|trên mỗi cổ phiếu|\beps\b|/\s*cp\b|/\s*cổ phiếu", re.IGNORECASE
)
# "(%)" chứ không phải "%" trần: tên như "Thu xử lý hàng bồi thường 100%" là tiền.
_PERCENT = re.compile(r"\(%\)|tỷ lệ|tỷ suất|\bbiên\b|\bmargin\b", re.IGNORECASE)
# Không dùng "nhân viên"/"số lượng" trần: "Thanh toán cho nhân viên..." là tiền.
_COUNT = re.compile(r"số lượng cổ phiếu|số cổ phiếu|khối lượng cổ phiếu", re.IGNORECASE)
_CURRENCY_UNITS = {"vnd", "đồng", "dong", "vnđ"}
PER_SHARE_MAX_PLAUSIBLE = 1e5
_PROVIDER_DERIVED = re.compile(r"^\s*(ebit|ebitda)\s*$", re.IGNORECASE)
_REGIME = re.compile(r"\((trước|từ)( năm)? \d{4}\)", re.IGNORECASE)

# Dấu hiệu mẫu biểu theo ngành (tên dòng nêu trong README của vnfinancialdata 0.1.2).
_TEMPLATE_MARKERS = {
    "bank": ["Thu nhập lãi thuần", "Chi phí dự phòng rủi ro tín dụng"],
    "securities": [
        "Doanh thu hoạt động môi giới chứng khoán",
        "Chi phí môi giới chứng khoán",
    ],
    "insurance": ["Doanh thu phí bảo hiểm", "Doanh thu phí bảo hiểm thuần"],
}
# Dòng chỉ xuất hiện có giá trị ở báo cáo hợp nhất (có công ty con) — chỉ là GỢI Ý.
_CONSOLIDATION_MARKERS = [
    "Lợi ích của cổ đông thiểu số",
    "Lợi nhuận của Cổ đông của Công ty mẹ",
]
_TOTAL_ASSETS = "TỔNG TÀI SẢN"


# ---------------------------------------------------------------- loading
def load_parquet_dir(root: Path) -> pd.DataFrame:
    """Đọc mọi ``*.parquet`` dưới ``root`` và kiểm tra schema."""
    files = sorted(Path(root).rglob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"Không tìm thấy file .parquet nào dưới {root}")
    frames = []
    for f in files:
        df = pd.read_parquet(f)
        df["_parquet_file"] = str(f.relative_to(root))
        df["_parquet_sha256"] = sha256_file(f)
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    validate_schema(df)
    return df


def validate_schema(df: pd.DataFrame) -> None:
    missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Thiếu cột bắt buộc: {missing}")


def load_item_dictionary(root: Path) -> pd.DataFrame | None:
    path = Path(root) / "metadata" / "item_dictionary.csv"
    if not path.exists():
        return None
    return pd.read_csv(path, encoding="utf-8-sig")


def download_snapshot(dest: Path) -> Path:  # pragma: no cover - cần mạng
    from huggingface_hub import snapshot_download

    return Path(
        snapshot_download(
            repo_id=DATASET_REPO,
            repo_type="dataset",
            revision=DATASET_REVISION,
            local_dir=dest,
            allow_patterns=["data/*/*.parquet", "metadata/*"],
        )
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _prep(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["ticker"] = df["ticker"].astype(str).str.strip().str.upper()
    df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df["item_name"] = df["item_name"].astype(str).str.strip()
    return df


# ---------------------------------------------------------------- helpers
def longest_consecutive_run(years: list[int]) -> tuple[int, int | None, int | None]:
    """Trả về (độ dài, năm đầu, năm cuối) của chuỗi năm liên tiếp dài nhất (ưu tiên gần nhất)."""
    ys = sorted({int(y) for y in years})
    if not ys:
        return 0, None, None
    best = (1, ys[0], ys[0])
    start = ys[0]
    for prev, cur in pairwise(ys):
        if cur != prev + 1:
            start = cur
        length = cur - start + 1
        if length >= best[0]:
            best = (length, start, cur)
    return best


def latest_window(years: list[int], k: int = WINDOW_YEARS) -> str:
    """Khung k năm liên tiếp gần nhất có đủ dữ liệu, ví dụ '2023-2025'; '' nếu không có."""
    ys = sorted({int(y) for y in years}, reverse=True)
    s = set(ys)
    for y in ys:
        if all((y - i) in s for i in range(k)):
            return f"{y - k + 1}-{y}"
    return ""


def classify_unit_kind(item_name: str) -> str:
    name = str(item_name)
    if _PER_SHARE.search(name):
        return "per_share"
    if _PERCENT.search(name):
        return "percent_or_ratio"
    if _COUNT.search(name):
        return "count"
    return "currency"


def infer_currency_scale(median_total_assets: float | None) -> str:
    """Heuristic theo độ lớn TỔNG TÀI SẢN; KHÔNG phải bằng chứng đơn vị.

    Doanh nghiệp niêm yết VN thường có tổng tài sản cỡ 1e11–1e14 VND.
    """
    if (
        median_total_assets is None
        or pd.isna(median_total_assets)
        or median_total_assets <= 0
    ):
        return UNKNOWN
    m = float(median_total_assets)
    if m >= 1e9:
        return "VND"
    if 1e5 <= m < 1e9:
        return "thousand_or_million_VND"
    if 1e2 <= m < 1e5:
        return "billion_VND"
    return UNKNOWN


def infer_per_share_scale(median_abs: float | None) -> str:
    if median_abs is None or pd.isna(median_abs):
        return UNKNOWN
    return "VND_per_share" if 10 <= float(median_abs) <= 1e5 else UNKNOWN


def _reported(df: pd.DataFrame) -> pd.DataFrame:
    """Ô có giá trị: khác NaN và khác 0 (0 có thể là ô trống bị điền)."""
    return df[df["value"].notna() & (df["value"] != 0)]


def template_by_ticker(df: pd.DataFrame) -> dict[str, str]:
    rep = _reported(df)
    out: dict[str, str] = {}
    for tmpl, names in _TEMPLATE_MARKERS.items():
        for t in rep.loc[rep["item_name"].isin(names), "ticker"].unique():
            out.setdefault(t, tmpl)
    for t in df["ticker"].unique():
        out.setdefault(t, "ordinary_or_unknown")
    return out


# ---------------------------------------------------------------- audits
def build_data_profile(df: pd.DataFrame) -> pd.DataFrame:
    tmpl = template_by_ticker(df)
    rep = _reported(df)
    rows = []
    for (ex, tk, st), g in df.groupby(["exchange", "ticker", "statement"], sort=True):
        years = [int(y) for y in g["year"].dropna().unique()]
        rg = rep[
            (rep["exchange"] == ex) & (rep["ticker"] == tk) & (rep["statement"] == st)
        ]
        years_rep = sorted(int(y) for y in rg["year"].dropna().unique())
        run_len, run_start, run_end = longest_consecutive_run(years_rep)
        window = latest_window(years_rep)
        items_per_year = rg.groupby("year")["item_code"].nunique()
        top_items = rg["item_name"].value_counts().index[:5].tolist()
        dup = int(g.duplicated(["year", "item_code"]).sum())
        rows.append(
            {
                "exchange": ex,
                "ticker": tk,
                "statement": st,
                "template_guess": tmpl.get(tk, "ordinary_or_unknown"),
                "n_rows": len(g),
                "n_rows_reported": len(rg),
                "years_reported": ";".join(map(str, years_rep)),
                "n_years_reported": len(years_rep),
                "year_min": min(years_rep) if years_rep else "",
                "year_max": max(years_rep) if years_rep else "",
                "n_years_in_file": len(years),
                "longest_consecutive_run": run_len,
                "run_start": run_start or "",
                "run_end": run_end or "",
                f"latest_{WINDOW_YEARS}y_window": window,
                f"has_{WINDOW_YEARS}y_window": bool(window),
                "median_items_per_year": int(items_per_year.median())
                if len(items_per_year)
                else 0,
                "n_duplicate_year_item": dup,
                "sample_items": " | ".join(top_items),
                "pilot_candidate": bool(window)
                and tmpl.get(tk) == "ordinary_or_unknown"
                and dup == 0,
            }
        )
    return pd.DataFrame(rows)


def build_unit_audit(df: pd.DataFrame, item_dict: pd.DataFrame | None) -> pd.DataFrame:
    rep = _reported(df)
    ta = rep.loc[rep["item_name"] == _TOTAL_ASSETS, "value"].abs()
    currency_scale = infer_currency_scale(ta.median() if len(ta) else None)
    dict_unit = {}
    if item_dict is not None and "unit" in item_dict.columns:
        dict_unit = dict(
            zip(item_dict["item_code"].astype(str), item_dict["unit"].astype(str))
        )

    rows = []
    for (st, code), g in df.groupby(["statement", "item_code"], sort=True):
        names = sorted(g["item_name"].unique())
        name = names[0]
        v = g["value"].dropna()
        nz = v[v != 0]
        kind = classify_unit_kind(name)
        exceptions = []
        if len(names) > 1:
            exceptions.append(f"MULTIPLE_ITEM_NAMES({len(names)})")
        if _PROVIDER_DERIVED.match(name):
            exceptions.append("PROVIDER_DERIVED_CANDIDATE")
        if _REGIME.search(name):
            exceptions.append("REPORTING_REGIME_SPECIFIC")
        if kind == "currency" and len(nz) and (nz.abs() < 1).mean() > 0.5:
            exceptions.append("CURRENCY_ITEM_WITH_FRACTIONAL_VALUES")
        if kind == "percent_or_ratio" and len(nz):
            exceptions.append(
                "RATIO_0_1_LIKELY"
                if (nz.abs() <= 1).mean() > 0.9
                else "PERCENT_0_100_OR_MIXED"
            )
        if len(nz) and (nz < 0).any():
            exceptions.append(f"HAS_NEGATIVE({int((nz < 0).sum())})")
        if kind == "per_share" and len(nz):
            n_out = int((nz.abs() > PER_SHARE_MAX_PLAUSIBLE).sum())
            if n_out:
                exceptions.append(f"PER_SHARE_OUTLIER({n_out})")

        if kind == "currency":
            scale_inf = currency_scale
        elif kind == "per_share":
            scale_inf = infer_per_share_scale(nz.abs().median() if len(nz) else None)
        else:
            scale_inf = UNKNOWN
        unit_dict = dict_unit.get(str(code), "")
        unit_dict = unit_dict if unit_dict and unit_dict.lower() != "nan" else UNKNOWN
        dict_conflict = (
            kind != "currency" and unit_dict.strip().lower() in _CURRENCY_UNITS
        )
        if dict_conflict:
            exceptions.append(f"DICTIONARY_UNIT_CONFLICT({unit_dict}_vs_{kind})")
        rows.append(
            {
                "statement": st,
                "item_code": code,
                "item_name": name,
                "unit_kind": kind,
                "unit_kind_basis": "item_name_rule",
                "unit_from_dictionary": unit_dict,
                "scale": UNKNOWN if dict_conflict else unit_dict,
                "scale_inferred": scale_inf,
                "scale_inferred_basis": (
                    "median |TỔNG TÀI SẢN| toàn bộ dữ liệu"
                    if kind == "currency"
                    else "median |value| của item"
                    if kind == "per_share"
                    else ""
                ),
                "n_obs": len(v),
                "n_nonzero": len(nz),
                "n_tickers": int(
                    g.loc[g["value"].notna() & (g["value"] != 0), "ticker"].nunique()
                ),
                "min": float(nz.min()) if len(nz) else "",
                "median_abs": float(nz.abs().median()) if len(nz) else "",
                "max": float(nz.max()) if len(nz) else "",
                "exceptions": ";".join(exceptions),
                "verification_status": (
                    "DICTIONARY_CONFLICT"
                    if dict_conflict
                    else "FROM_DICTIONARY_NOT_PDF_VERIFIED"
                    if unit_dict != UNKNOWN
                    else NOT_VERIFIED
                ),
            }
        )
    return pd.DataFrame(rows)


def build_scope_period_audit(df: pd.DataFrame) -> pd.DataFrame:
    rep = _reported(df)
    cons = rep[rep["item_name"].isin(_CONSOLIDATION_MARKERS)]
    cons_tickers = cons.groupby("ticker")["item_name"].unique().to_dict()
    tmpl = template_by_ticker(df)
    rows = []
    for (ex, tk, st), g in df.groupby(["exchange", "ticker", "statement"], sort=True):
        markers = cons_tickers.get(tk)
        dup = int(g.duplicated(["year", "item_code"]).sum())
        if markers is not None and len(markers):
            hint = "CONSOLIDATED_INDICATOR_PRESENT"
            evidence = "Có giá trị khác 0 ở: " + "; ".join(sorted(markers))
        else:
            hint = "NO_CONSOLIDATION_INDICATOR"
            evidence = "Không có giá trị ở dòng lợi ích CĐTS/LN công ty mẹ (không chứng minh là BC riêng)"
        years_rep = sorted(
            int(y)
            for y in rep.loc[
                (rep["exchange"] == ex)
                & (rep["ticker"] == tk)
                & (rep["statement"] == st),
                "year",
            ]
            .dropna()
            .unique()
        )
        rows.append(
            {
                "exchange": ex,
                "ticker": tk,
                "statement": st,
                "template_guess": tmpl.get(tk, "ordinary_or_unknown"),
                "years_reported": ";".join(map(str, years_rep)),
                "fiscal_period": "ANNUAL_YEAR_FIELD_ONLY",
                "fiscal_period_basis": "Dữ liệu chỉ có cột year, không có cột quý/kỳ",
                "fiscal_year_end": UNKNOWN,
                "audited_status": UNKNOWN,
                "report_version": UNKNOWN,
                "scope": UNKNOWN,
                "scope_hint": hint,
                "scope_evidence": evidence,
                "n_duplicate_year_item": dup,
                "verification_status": NOT_VERIFIED,
            }
        )
    return pd.DataFrame(rows)


def build_source_manifest(df: pd.DataFrame) -> pd.DataFrame:
    keys = ["source_file", "source_sheet"]
    extra = [c for c in ("_parquet_file", "_parquet_sha256") if c in df.columns]
    rows = []
    for (sf, ss), g in df.groupby(keys, dropna=False, sort=True):
        years = g["year"].dropna()
        sf_s = "" if pd.isna(sf) else str(sf)
        pdf_like = sf_s.lower().endswith(".pdf")
        rows.append(
            {
                "source_file": sf_s or UNKNOWN,
                "source_sheet": UNKNOWN if pd.isna(ss) else str(ss),
                "source_type": Path(sf_s).suffix.lstrip(".").lower() or UNKNOWN,
                "parquet_file": ";".join(sorted(g[extra[0]].unique())) if extra else "",
                "parquet_sha256": ";".join(sorted(g[extra[1]].unique()))
                if len(extra) > 1
                else "",
                "exchanges": ";".join(sorted(g["exchange"].astype(str).unique())),
                "statements": ";".join(sorted(g["statement"].astype(str).unique())),
                "n_tickers": int(g["ticker"].nunique()),
                "n_rows": len(g),
                "year_min": int(years.min()) if len(years) else "",
                "year_max": int(years.max()) if len(years) else "",
                "per_company_document": "NO" if g["ticker"].nunique() > 1 else UNKNOWN,
                "pdf_url": UNKNOWN,
                "pdf_page": UNKNOWN,
                "pdf_report_version": UNKNOWN,
                "traceable_to_pdf": "YES" if pdf_like else "NO",
                "verification_status": NOT_VERIFIED,
                "note": (
                    "Một file nguồn chứa nhiều doanh nghiệp/năm: không trỏ được tới BCTC PDF cụ thể"
                    if g["ticker"].nunique() > 1
                    else ""
                ),
            }
        )
    return pd.DataFrame(rows)


def build_summary(df, profile, units, scope, manifest) -> dict:
    return {
        "dataset_repo": DATASET_REPO,
        "dataset_revision": DATASET_REVISION,
        "n_rows": len(df),
        "n_tickers": int(df["ticker"].nunique()),
        "exchanges": sorted(df["exchange"].astype(str).unique()),
        "statements": sorted(df["statement"].astype(str).unique()),
        "year_min": int(df["year"].min()),
        "year_max": int(df["year"].max()),
        "n_logical_tables_with_3y_window": int(
            profile[f"has_{WINDOW_YEARS}y_window"].sum()
        ),
        "n_pilot_candidate_tables": int(profile["pilot_candidate"].sum()),
        "n_items": len(units),
        "n_items_unit_from_dictionary": int(
            (units["unit_from_dictionary"] != UNKNOWN).sum()
        ),
        "unit_kind_counts": units["unit_kind"].value_counts().to_dict(),
        "scope_known": int((scope["scope"] != UNKNOWN).sum()),
        "scope_hint_counts": scope["scope_hint"].value_counts().to_dict(),
        "n_source_files": len(manifest),
        "n_source_traceable_to_pdf": int((manifest["traceable_to_pdf"] == "YES").sum()),
        "n_duplicate_year_item": int(profile["n_duplicate_year_item"].sum()),
    }


def run_audit(df: pd.DataFrame, item_dict: pd.DataFrame | None, out_dir: Path) -> dict:
    validate_schema(df)
    df = _prep(df)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    profile = build_data_profile(df)
    units = build_unit_audit(df, item_dict)
    scope = build_scope_period_audit(df)
    manifest = build_source_manifest(df)
    profile.to_csv(out_dir / "data_profile.csv", index=False, encoding="utf-8")
    units.to_csv(out_dir / "unit_audit.csv", index=False, encoding="utf-8")
    scope.to_csv(out_dir / "scope_period_audit.csv", index=False, encoding="utf-8")
    manifest.to_csv(out_dir / "source_manifest.csv", index=False, encoding="utf-8")
    summary = build_summary(df, profile, units, scope, manifest)
    (out_dir / "d2_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--parquet-dir", type=Path, help="Thư mục snapshot chứa *.parquet")
    src.add_argument(
        "--download", action="store_true", help="Tải snapshot từ Hugging Face"
    )
    ap.add_argument("--cache-dir", type=Path, default=Path("data/raw/source_a"))
    ap.add_argument("--out", type=Path, default=Path("data/audit"))
    args = ap.parse_args(argv)

    root = download_snapshot(args.cache_dir) if args.download else args.parquet_dir
    df = load_parquet_dir(root)
    summary = run_audit(df, load_item_dictionary(root), args.out)
    json.dump(summary, sys.stdout, ensure_ascii=False, indent=2, default=str)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
