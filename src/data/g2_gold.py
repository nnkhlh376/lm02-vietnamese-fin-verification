"""G2 gold (issue #20, owner Nhân): ≥100 QA, identity checks, PDF spot-check 3–5 ô/bảng.

Hai bước, đều chạy lại được:

``build``: từ snapshot nguồn A, gọi ``generate_gold_qa.generate`` với 3 QA/bảng (mặc định 20 doanh
nghiệp → 120 QA), chạy đẳng thức kế toán đầy đủ (PASS/FAIL/NOT_APPLICABLE) trên toàn bộ dòng của
bảng, rồi xuất:

- ``data/gold/g2/tables_verified.jsonl``: bảng logic + identity checks + chỗ trống cho PDF.
- ``data/gold/g2/qa_gold.jsonl``, ``data/inputs/g2/qa_inputs.jsonl``: QA (gold tách khỏi input).
- ``data/gold/g2/pdf_spotcheck_todo.csv``: phiếu kiểm PDF, 3–5 ô/bảng (ưu tiên ô bằng chứng của QA).
- ``data/gold/g2/g2_report.json``: tóm tắt.

``apply-pdf``: dựng lại y hệt ``build`` từ snapshot (nên chạy lại bao nhiêu lần cũng ra cùng kết quả),
rồi đọc phiếu đã điền (``pdf_spotcheck_done.csv``), so từng ô với nguồn A, rồi

- bảng có sai lệch chưa giải thích → ``status = EXCLUDED`` và QA của bảng bị loại;
- ô có ``resolution = FIX_FROM_PDF`` → sửa giá trị theo PDF, tính lại đáp án, ghi vào ``corrections``;
- bảng đủ ≥3 ô khớp, không sai lệch → ``verification_level = PDF_SPOT_CHECKED``;
- QA mà mọi ô bằng chứng đều khớp PDF → ``verification_level = PDF_VERIFIED_EVIDENCE``.

Đẳng thức khớp hay spot-check khớp **không** chứng minh mọi ô đúng (PROJECT_CONTEXT mục 3.4).
Quy ước dấu theo D4 (issue #9): nguồn A lưu chi phí là số âm, nên đẳng thức dùng dạng "SIGNED".
Các chỉ tiêu QA dùng (doanh thu thuần, LN gộp, LNST, tổng tài sản, nợ, VCSH, tổng nguồn vốn) có
dấu giống PDF, nên phiếu kiểm so trực tiếp giá trị in trên PDF.

Độc lập với pipeline kiểm chứng: chỉ import ``generate_gold_qa`` (cũng độc lập), pandas, thư viện chuẩn.

Chạy:
    python -m src.data.g2_gold build --parquet-dir /path/to/source_a
    python -m src.data.g2_gold apply-pdf --parquet-dir /path/to/source_a \
        --checks data/gold/g2/pdf_spotcheck_done.csv
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import re
from pathlib import Path

import pandas as pd

from src.data import generate_gold_qa as gq

G2_VERSION = "gold_g2/0.1"
G2_SPLIT = "UNASSIGNED"  # khi không có file split
REPO_ROOT = Path(__file__).resolve().parents[2]
# DEV/TEST theo mã, chốt trước apply-pdf. Tính theo gốc repo, không theo cwd.
SPLIT_FILE = REPO_ROOT / "data" / "splits" / "g2_ticker_split.json"
NO_SPLIT = "none"  # --splits none: tắt có chủ đích, split = UNASSIGNED
IDENTITY_REL_TOL = 1e-3  # 0,1%, như pilot
IDENTITY_ABS_TOL = 1e6  # 1 triệu đồng, cho làm tròn ở các bảng nhỏ
MIN_CHECKS, MAX_CHECKS = 3, 5
MATCH_REL_TOL = 5e-4  # 0,05%: sai lệch lớn hơn mà vẫn ≤ làm tròn đơn vị in thì vẫn coi là khớp

# (check_id, mô tả, statement, đích, {thành phần: hệ số}, thành phần bắt buộc) — dấu theo D4.
IDENTITIES = (
    ("IS_GROSS", "LN gộp = DT thuần + giá vốn (giá vốn lưu âm)", "income_statement", "is_lai_gop",
     {"is_doanh_so_thuan": 1, "is_gia_von_hang_ban": 1}, ("is_doanh_so_thuan", "is_gia_von_hang_ban")),
    ("IS_OPER", "LN HĐKD = LN gộp + TN TC + CP TC + CP BH + CP QLDN + LD/LK (chi phí lưu âm)",
     "income_statement", "is_lai_lo_tu_hoat_dong_kinh_doanh",
     {"is_lai_gop": 1, "is_thu_nhap_tai_chinh": 1, "is_chi_phi_tai_chinh": 1, "is_chi_phi_ban_hang": 1,
      "is_chi_phi_quan_ly_doanh_nghiep": 1, "is_lai_lo_tu_cong_ty_lien_doanh": 1},
     ("is_lai_gop", "is_chi_phi_quan_ly_doanh_nghiep")),
    ("IS_PBT", "LNTT = LN HĐKD + LN khác", "income_statement", "is_lai_lo_rong_truoc_thue",
     {"is_lai_lo_tu_hoat_dong_kinh_doanh": 1, "is_thu_nhap_khac_rong_e446ace8": 1},
     ("is_lai_lo_tu_hoat_dong_kinh_doanh",)),
    ("IS_PAT", "LNST = LNTT + CP thuế TNDN (thuế lưu âm)", "income_statement", "is_lai_lo_thuan_sau_thue",
     {"is_lai_lo_rong_truoc_thue": 1, "is_chi_phi_thue_thu_nhap_doanh_nghiep": 1},
     ("is_lai_lo_rong_truoc_thue", "is_chi_phi_thue_thu_nhap_doanh_nghiep")),
    ("BS_ASSETS", "Tổng tài sản = TS ngắn hạn + TS dài hạn", "balance_sheet", "bs_tong_tai_san",
     {"bs_tai_san_ngan_han": 1, "bs_tai_san_dai_han": 1}, ("bs_tai_san_ngan_han", "bs_tai_san_dai_han")),
    ("BS_BALANCE", "Tổng tài sản = Tổng nguồn vốn", "balance_sheet", "bs_tong_tai_san",
     {"bs_tong_cong_nguon_von": 1}, ("bs_tong_cong_nguon_von",)),
    ("BS_SOURCES", "Tổng nguồn vốn = Nợ phải trả + VCSH (400)", "balance_sheet", "bs_tong_cong_nguon_von",
     {"bs_no_phai_tra": 1, "bs_von_chu_so_huu_4d280b22": 1}, ("bs_no_phai_tra", "bs_von_chu_so_huu_4d280b22")),
    ("BS_LIAB", "Nợ phải trả = Nợ ngắn hạn + Nợ dài hạn", "balance_sheet", "bs_no_phai_tra",
     {"bs_no_ngan_han": 1, "bs_no_dai_han": 1}, ("bs_no_ngan_han",)),
)

# Cột phiếu kiểm PDF. Cột A_* do script điền; cột còn lại reviewer điền.
TODO_COLUMNS = [
    "check_id", "table_id", "ticker", "statement", "year", "item_code", "item_name_A", "pdf_line_hint",
    "value_A_vnd", "value_A_billion", "used_by_qa",
    "pdf_value_as_printed", "pdf_unit", "pdf_label", "scope", "fiscal_year_end", "report_year",
    "report_type", "pdf_url", "page", "checked_by", "checked_at", "resolution", "note",
]
FILLED_REQUIRED = ["check_id", "pdf_value_as_printed", "pdf_unit", "pdf_url", "page", "checked_by"]
UNIT_MULT = {"vnd": 1, "đồng": 1, "dong": 1, "nghìn": 1e3, "nghin": 1e3, "ngàn": 1e3, "1000": 1e3,
             "triệu": 1e6, "trieu": 1e6, "tỷ": 1e9, "ty": 1e9}
RESOLUTIONS = {"", "FIX_FROM_PDF", "EXCLUDE_TABLE", "ACCEPT_EXPLAINED"}
# Phiếu nhận chữ hoa hoặc thường; khi ghi ra luôn dùng chữ thường, khớp enum scope trong schemas/ của P1.
SCOPES = {"", "consolidated", "separate"}

# Gợi ý mã số dòng trên mẫu TT200 (B01-DN / B02-DN) để reviewer tìm nhanh.
PDF_LINE_HINT = {
    "is_doanh_so_thuan": "B02 mã 10", "is_lai_gop": "B02 mã 20", "is_lai_lo_thuan_sau_thue": "B02 mã 60",
    "bs_tong_tai_san": "B01 mã 270", "bs_no_phai_tra": "B01 mã 300",
    "bs_von_chu_so_huu_4d280b22": "B01 mã 400", "bs_tong_cong_nguon_von": "B01 mã 440",
}


# ---------------------------------------------------------------- identity checks
def identity_checks(raw: pd.DataFrame, ticker: str, statement: str, years=gq.WINDOW) -> list[dict]:
    """Đẳng thức trên mọi dòng của 1 mã × 1 BCTC (kể cả dòng bị loại khỏi bảng nhìn thấy).

    NOT_APPLICABLE khi thiếu đích hoặc thành phần bắt buộc; thành phần tùy chọn thiếu coi là 0.
    """
    sub = raw[(raw["ticker"] == ticker) & (raw["statement"] == statement) & raw["year"].isin(years)]
    vals = {(r.item_code, int(r.year)): float(r.value) for r in sub.itertuples() if pd.notna(r.value)}
    out = []
    for cid, desc, st, target, terms, required in IDENTITIES:
        if st != statement:
            continue
        for y in years:
            t = vals.get((target, y))
            if t is None or any((c, y) not in vals for c in required):
                out.append({"check_id": cid, "description": desc, "year": y, "status": "NOT_APPLICABLE",
                            "lhs": t, "rhs": None, "diff": None})
                continue
            rhs = sum(k * vals.get((c, y), 0.0) for c, k in terms.items())
            diff = t - rhs
            ok = abs(diff) <= max(IDENTITY_ABS_TOL, IDENTITY_REL_TOL * abs(t))
            out.append({"check_id": cid, "description": desc, "year": y, "status": "PASS" if ok else "FAIL",
                        "lhs": t, "rhs": rhs, "diff": diff})
    return out


def identity_summary(checks: list[dict]) -> dict:
    s = {"PASS": 0, "FAIL": 0, "NOT_APPLICABLE": 0}
    for c in checks:
        s[c["status"]] += 1
    return s


# ---------------------------------------------------------------- chọn ô kiểm PDF
def pick_spot_cells(table: dict, qa_gold: list[dict]) -> list[tuple[str, int]]:
    """Mọi ô bằng chứng của QA (theo thứ tự QA), rồi bù tới ``MIN_CHECKS`` bằng chỉ tiêu bắt buộc khác năm."""
    cells: list[tuple[str, int]] = []
    for g in qa_gold:
        if g["table_id"] != table["table_id"]:
            continue
        for e in g["gold_evidence_ids"]:
            c = (e["item_code"], e["year"])
            if c not in cells:
                cells.append(c)
    # Mọi ô bằng chứng đều vào phiếu (TEST cần kiểm 100% ô bằng chứng, kế hoạch v7 mục 3.1), nên một bảng
    # có thể vượt MAX_CHECKS khi các câu hỏi dùng tới 6 ô. Thứ tự giữ nguyên nên check_id cũ không đổi.
    have = {(r["item_code"], r["year"]) for r in table["rows"]}
    req = gq.REQUIRED_ITEMS[table["statement"]]
    # bù tới MIN_CHECKS, ưu tiên năm và chỉ tiêu chưa có trong danh sách
    while len(cells) < MIN_CHECKS:
        used_items = {c[0] for c in cells}
        used_years = {c[1] for c in cells}
        cands = [(i, y) for i in req for y in table["years"] if (i, y) in have and (i, y) not in cells]
        if not cands:
            break
        cands.sort(key=lambda c: (c[0] in used_items) + (c[1] in used_years))
        cells.append(cands[0])
    return cells


def value_of(table: dict, item_code: str, year: int) -> float | None:
    return gq.cell(table, item_code, year)


# ---------------------------------------------------------------- build
def tables_verified_record(table: dict, raw: pd.DataFrame) -> dict:
    checks = identity_checks(raw, table["ticker"], table["statement"], table["years"])
    items: dict[str, dict] = {}
    for r in table["rows"]:
        it = items.setdefault(r["item_code"], {"item_code": r["item_code"], "item_name": r["item_name"],
                                               "unit": r["unit"], "values": {}})
        it["values"][str(r["year"])] = r["value"]
    return {
        "table_id": table["table_id"],
        "ticker": table["ticker"],
        "exchange": table["exchange"],
        "statement": table["statement"],
        "scope": gq.UNKNOWN,
        "years": table["years"],
        "fiscal_periods": {str(y): gq.UNKNOWN for y in table["years"]},
        "unit_by_item": {k: v["unit"] for k, v in items.items()},
        "rows": list(items.values()),
        "pdf_refs_by_year": {},
        "identity_checks": checks,
        "identity_summary": identity_summary(checks),
        "sample_pdf_checks": [],
        "corrections": [],
        "verification_level": gq.VERIFICATION_LEVEL,
        "split": G2_SPLIT,
        "status": "KEEP",
        "status_reason": None,
        "provenance": table["provenance"],
        "qa_generation_version": G2_VERSION,
    }


def todo_rows(tables: list[dict], qa_gold: list[dict]) -> list[dict]:
    rows = []
    for tb in tables:
        used: dict[tuple[str, int], list[str]] = {}
        for g in qa_gold:
            if g["table_id"] == tb["table_id"]:
                for e in g["gold_evidence_ids"]:
                    used.setdefault((e["item_code"], e["year"]), []).append(g["question_id"])
        names = {r["item_code"]: r["item_name"] for r in tb["rows"]}
        for k, (item, y) in enumerate(pick_spot_cells(tb, qa_gold), 1):
            v = value_of(tb, item, y)
            rows.append({
                "check_id": f"{tb['table_id']}#{k}", "table_id": tb["table_id"], "ticker": tb["ticker"],
                "statement": tb["statement"], "year": y, "item_code": item, "item_name_A": names[item],
                "pdf_line_hint": PDF_LINE_HINT.get(item, ""), "value_A_vnd": f"{v:.0f}",
                "value_A_billion": f"{v / 1e9:.3f}", "used_by_qa": ";".join(used.get((item, y), [])),
                **{c: "" for c in TODO_COLUMNS[11:]},
            })
    return rows


SPLIT_KEYS = ("DEV", "TEST")
SPLIT_META_KEYS = ("version", "decided", "rule", "n_firms", "excluded_before_split", "changes")


def load_split(path: Path) -> dict[str, str]:
    """Đọc file split theo mã: {"DEV": [...], "TEST": [...]} → {ticker: split}.

    Chỉ nhận đúng khóa DEV, TEST (viết hoa) cùng vài khóa ghi chú; khóa lạ, mã trùng là lỗi.
    """
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    unknown = sorted(set(spec) - set(SPLIT_KEYS) - set(SPLIT_META_KEYS))
    if unknown:
        raise ValueError(f"File split có khóa lạ: {unknown} (chỉ nhận {list(SPLIT_KEYS)})")
    out: dict[str, str] = {}
    for split in SPLIT_KEYS:
        if split not in spec:
            raise ValueError(f"File split thiếu khóa {split}")
        for t in spec[split]:
            if out.get(t) == split:
                raise ValueError(f"Mã {t} ghi hai lần trong {split}")
            if t in out:
                raise ValueError(f"Mã {t} nằm ở cả {out[t]} và {split}")
            out[t] = split
    return out


def load_split_meta(path: Path) -> dict:
    """n_firms và mã loại trước khi chia (chỉ xét trang bìa: đổi phạm vi/niên độ) ghi trong file split."""
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    excluded = spec.get("excluded_before_split", {})
    if not isinstance(excluded, dict):
        raise TypeError("excluded_before_split phải là {mã: lý do}")
    both = sorted(set(excluded) & set(load_split(path)))
    if both:
        raise ValueError(f"Mã vừa bị loại vừa có split: {both}")
    return {"n_firms": spec.get("n_firms"), "excluded": excluded}


def assign_split(tables: list[dict], qa_gold: list[dict], split_by_ticker: dict[str, str] | None) -> None:
    """Gán split cho bảng và QA theo mã công ty. Tập mã trong file phải bằng đúng tập mã G2."""
    if split_by_ticker is None:
        return
    g2_tickers = {tb["ticker"] for tb in tables} | {g["company"] for g in qa_gold}
    missing = sorted(g2_tickers - set(split_by_ticker))
    if missing:
        raise ValueError(f"File split thiếu mã: {missing}")
    extra = sorted(set(split_by_ticker) - g2_tickers)
    if extra:
        raise ValueError(f"File split thừa mã (không có trong G2): {extra}")
    for tb in tables:
        tb["split"] = split_by_ticker[tb["ticker"]]
    for g in qa_gold:
        g["split"] = split_by_ticker[g["company"]]


def split_inputs(inputs: list[dict], gold: list[dict]) -> dict[str, list[dict]]:
    """Tách file input (QA hoặc U) theo split của gold tương ứng; input không mang khóa split."""
    split_of = {g.get("question_id", g.get("case_id")): g["split"] for g in gold}
    out: dict[str, list[dict]] = {}
    for q in inputs:
        out.setdefault(split_of[q["question_id"]], []).append(q)
    return out


def write_split_inputs(path: Path, inputs: list[dict], gold: list[dict]) -> dict[str, int]:
    """Ghi <tên>_dev.jsonl, <tên>_test.jsonl cạnh ``path``. Trả số dòng mỗi file."""
    counts = {}
    for split, rows in split_inputs(inputs, gold).items():
        if split not in SPLIT_KEYS:
            continue
        gq.write_jsonl(path.with_name(f"{path.stem}_{split.lower()}{path.suffix}"), rows)
        counts[split] = len(rows)
    return counts


def split_counts(qa_gold: list[dict]) -> dict:
    """Số câu mỗi split theo phép tính."""
    out: dict[str, dict[str, int]] = {}
    for g in qa_gold:
        d = out.setdefault(g["split"], {"total": 0})
        d["total"] += 1
        d[g["operation"]] = d.get(g["operation"], 0) + 1
    return out


def build(raw: pd.DataFrame, profile: pd.DataFrame, unit_audit: pd.DataFrame,
          n_firms: int = 20, qa_per_table: int = 3, seed: int = 10,
          split_by_ticker: dict[str, str] | None = None, exclude_tickers=()) -> dict:
    """``exclude_tickers``: mã bỏ khỏi danh sách ứng viên trước khi sinh (DN sau trong thứ tự seed thế chỗ).

    Mã đứng trước mã bị loại giữ nguyên câu hỏi và question_id."""
    if exclude_tickers:
        raw = raw[~raw["ticker"].isin(set(exclude_tickers))]
    out = gq.generate(raw, profile, unit_audit, n_firms=n_firms, n_u=0, seed=seed,
                      qa_per_table=qa_per_table, id_prefix="QA_G", u_prefix="U_G",
                      version=G2_VERSION, split=G2_SPLIT)
    tables = [tables_verified_record(tb, raw) for tb in out["tables"]]
    assign_split(tables, out["qa_gold"], split_by_ticker)
    todo = todo_rows(out["tables"], out["qa_gold"])
    report = {k: v for k, v in out["report"].items() if k not in ("n_u", "split")}
    report.update({
        "qa_per_table": qa_per_table,
        "identity_checks": identity_summary([c for tb in tables for c in tb["identity_checks"]]),
        "tables_with_identity_fail": sorted(tb["table_id"] for tb in tables if tb["identity_summary"]["FAIL"]),
        "n_pdf_cells_todo": len(todo),
        "n_pdf_files_needed_hint": f"{len({tb['ticker'] for tb in tables})} DN × 3 năm (2023–2025)",
        "pilot_tickers_included": None,
        "split_counts": split_counts(out["qa_gold"]),
    })
    return {"tables": tables, "qa_inputs": out["qa_inputs"], "qa_gold": out["qa_gold"],
            "todo": todo, "report": report}


# ---------------------------------------------------------------- apply-pdf
def parse_number(s: str) -> float:
    """Số tiền in trên PDF: '1.234.567', '(1.234)', '1,234,567', '-1 234'. Dấu ngoặc = số âm.

    Chỉ dùng cho số tiền: một dấu chấm/phẩy đi trước đúng 3 chữ số được hiểu là phân cách nghìn,
    nên '1.250' là 1250 (không phải 1,25). Không dùng hàm này cho số thập phân."""
    t = str(s).strip().replace("\u00a0", "").replace(" ", "")
    if not t:
        raise ValueError("trống")
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if t.startswith("-"):
        neg, t = True, t[1:]
    if "." in t and "," in t:  # dấu thập phân là ký tự xuất hiện sau cùng
        dec = "." if t.rfind(".") > t.rfind(",") else ","
        t = t.replace("," if dec == "." else ".", "").replace(dec, ".")
    elif t.count(".") > 1 or (t.count(".") == 1 and len(t.split(".")[1]) == 3):
        t = t.replace(".", "")
    elif t.count(",") > 1 or (t.count(",") == 1 and len(t.split(",")[1]) == 3):
        t = t.replace(",", "")
    else:
        t = t.replace(",", ".")
    v = float(t)
    return -v if neg else v


def compare_cell(value_a: float, printed: str, unit: str) -> dict:
    mult = UNIT_MULT.get(str(unit).strip().lower())
    if mult is None:
        return {"match_status": "BAD_INPUT", "detail": f"pdf_unit không rõ: {unit!r}"}
    try:
        pdf = parse_number(printed) * mult
    except ValueError as e:
        return {"match_status": "BAD_INPUT", "detail": f"pdf_value_as_printed: {e}"}
    diff = value_a - pdf
    tol = max(mult, MATCH_REL_TOL * abs(pdf))  # làm tròn theo đơn vị in, hoặc 0,05%
    status = "MATCH" if abs(diff) <= tol else "MISMATCH"
    return {"match_status": status, "pdf_value_vnd": pdf, "diff_vnd": diff,
            "rel_diff": diff / pdf if pdf else None}


def read_checks(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if rows:
        missing = [c for c in FILLED_REQUIRED if c not in rows[0]]
        if missing:
            raise ValueError(f"Phiếu thiếu cột: {missing}")
    return rows


def apply_pdf(tables: list[dict], qa_gold: list[dict], qa_inputs: list[dict], checks: list[dict]) -> dict:
    tables = copy.deepcopy(tables)
    qa_gold = copy.deepcopy(qa_gold)
    qa_inputs = copy.deepcopy(qa_inputs)
    by_id = {tb["table_id"]: tb for tb in tables}
    problems: list[str] = []
    for row in checks:
        if not str(row.get("pdf_value_as_printed", "")).strip():
            continue  # ô chưa kiểm
        tid = row.get("table_id") or row["check_id"].split("#")[0]
        tb = by_id.get(tid)
        if tb is None:
            problems.append(f"{row['check_id']}: không có bảng {tid}")
            continue
        item, year = row["item_code"], int(row["year"])
        tr = next((r for r in tb["rows"] if r["item_code"] == item), None)
        va = tr["values"].get(str(year)) if tr else None
        if va is None:
            problems.append(f"{row['check_id']}: bảng không có ô {item}/{year}")
            continue
        res = compare_cell(va, row["pdf_value_as_printed"], row.get("pdf_unit", ""))
        resolution = str(row.get("resolution", "")).strip().upper()
        scope = str(row.get("scope", "")).strip().lower()
        if resolution not in RESOLUTIONS:
            res = {"match_status": "BAD_INPUT", "detail": f"resolution không hợp lệ: {resolution!r}"}
        if scope not in SCOPES:
            res = {"match_status": "BAD_INPUT", "detail": f"scope không hợp lệ: {scope!r}"}
        for c in ("pdf_url", "page", "checked_by"):
            if not str(row.get(c, "")).strip():
                res = {"match_status": "BAD_INPUT", "detail": f"thiếu {c}"}
        if resolution in ("FIX_FROM_PDF", "ACCEPT_EXPLAINED") and not str(row.get("note", "")).strip():
            res = {"match_status": "BAD_INPUT", "detail": f"{resolution} cần ghi lý do ở cột note"}
        rec = {"check_id": row["check_id"], "item_code": item, "year": year, "value_A": va, "scope": scope,
               **{c: row.get(c, "") for c in ("pdf_value_as_printed", "pdf_unit", "pdf_label",
                                               "fiscal_year_end", "report_year", "report_type", "pdf_url",
                                               "page", "checked_by", "checked_at", "note")},
               "resolution": resolution, **res}
        tb["sample_pdf_checks"].append(rec)
        if res["match_status"] == "BAD_INPUT":
            problems.append(f"{row['check_id']}: {res['detail']}")
            continue
        ref = tb["pdf_refs_by_year"].setdefault(str(year), [])
        src = {"pdf_url": rec["pdf_url"], "report_year": rec["report_year"], "report_type": rec["report_type"]}
        if src not in ref:
            ref.append(src)
        if rec["fiscal_year_end"]:
            tb["fiscal_periods"][str(year)] = rec["fiscal_year_end"]
        if res["match_status"] == "MISMATCH" and resolution == "FIX_FROM_PDF":
            tr["values"][str(year)] = res["pdf_value_vnd"]
            tb["corrections"].append({"item_code": item, "year": year, "old_value_A": va,
                                      "new_value": res["pdf_value_vnd"], "source": rec["pdf_url"],
                                      "page": rec["page"], "by": rec["checked_by"], "note": rec["note"]})

    # trạng thái bảng
    for tb in tables:
        done = [c for c in tb["sample_pdf_checks"] if c["match_status"] in ("MATCH", "MISMATCH")]
        scopes = {c["scope"] for c in done if c["scope"]}
        if len(scopes) == 1:
            tb["scope"] = scopes.pop()
        elif len(scopes) > 1:
            tb["status"], tb["status_reason"] = "EXCLUDED", "MIXED_SCOPE_IN_PDF_CHECKS"
        fys = {_day_month(v) for v in tb["fiscal_periods"].values() if v != gq.UNKNOWN}
        if len(fys) > 1:  # ví dụ CAP: nghi kỳ kết thúc 30/9 → không so được với năm dương lịch
            tb["status"], tb["status_reason"] = "EXCLUDED", "FISCAL_YEAR_END_CHANGES"
        mism = [c for c in done if c["match_status"] == "MISMATCH"]
        unexplained = [c for c in mism if c["resolution"] in ("", "EXCLUDE_TABLE")]
        if unexplained:
            tb["status"] = "EXCLUDED"
            tb["status_reason"] = "PDF_MISMATCH:" + ",".join(c["check_id"] for c in unexplained)
        n_ok = sum(c["match_status"] == "MATCH" or c["resolution"] in ("FIX_FROM_PDF", "ACCEPT_EXPLAINED")
                   for c in done)
        if tb["status"] == "KEEP" and n_ok >= MIN_CHECKS:
            tb["verification_level"] = "PDF_SPOT_CHECKED"

    # cập nhật QA
    kept_gold, kept_inputs, dropped = [], [], []
    inputs_by_id = {q["question_id"]: q for q in qa_inputs}
    for g in qa_gold:
        tb = by_id[g["table_id"]]
        if tb["status"] != "KEEP":
            dropped.append({"question_id": g["question_id"], "table_id": tb["table_id"], "reason": tb["status_reason"]})
            continue
        legacy = _legacy_table(tb)
        new_answer = gq.eval_formula(g["gold_formula"], legacy)
        if not math.isclose(new_answer, g["gold_answer"], rel_tol=1e-12, abs_tol=1e-9):
            g["gold_answer_before_fix"] = g["gold_answer"]
            g["gold_answer"] = new_answer
        checked = {(c["item_code"], c["year"]): c for c in tb["sample_pdf_checks"]
                   if c["match_status"] in ("MATCH", "MISMATCH")}
        ev_ok = all(
            (e["item_code"], e["year"]) in checked
            and (checked[(e["item_code"], e["year"])]["match_status"] == "MATCH"
                 or checked[(e["item_code"], e["year"])]["resolution"] in ("FIX_FROM_PDF", "ACCEPT_EXPLAINED"))
            for e in g["gold_evidence_ids"])
        g["verification_level"] = "PDF_VERIFIED_EVIDENCE" if ev_ok else tb["verification_level"]
        g["scope"] = tb["scope"]
        kept_gold.append(g)
        qi = inputs_by_id[g["question_id"]]
        qi["visible_context"] = gq.visible_context(legacy)
        qi["visible_context"]["scope"] = tb["scope"]
        kept_inputs.append(qi)

    levels: dict[str, int] = {}
    for g in kept_gold:
        levels[g["verification_level"]] = levels.get(g["verification_level"], 0) + 1
    summary = {
        "n_tables": len(tables),
        "n_tables_kept": sum(tb["status"] == "KEEP" for tb in tables),
        "n_tables_pdf_spot_checked": sum(tb["verification_level"] == "PDF_SPOT_CHECKED" for tb in tables),
        "excluded_tables": {tb["table_id"]: tb["status_reason"] for tb in tables if tb["status"] != "KEEP"},
        "n_cells_checked": sum(len(tb["sample_pdf_checks"]) for tb in tables),
        "cell_status": _count(c["match_status"] for tb in tables for c in tb["sample_pdf_checks"]),
        "n_corrections": sum(len(tb["corrections"]) for tb in tables),
        "n_qa_kept": len(kept_gold),
        "n_qa_dropped": len(dropped),
        "qa_verification_levels": levels,
        "split_counts": split_counts(kept_gold),
        "problems": problems,
    }
    return {"tables": tables, "qa_gold": kept_gold, "qa_inputs": kept_inputs, "dropped": dropped,
            "summary": summary}


def _day_month(s: str) -> str:
    """'31/12/2024' hoặc '2024-12-31' → '31/12' (ngày kết thúc năm tài chính)."""
    t = str(s).strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return f"{int(m[3]):02d}/{int(m[2]):02d}"
    m = re.match(r"(\d{1,2})[/.-](\d{1,2})", t)
    return f"{int(m[1]):02d}/{int(m[2]):02d}" if m else t


def _count(it) -> dict:
    d: dict[str, int] = {}
    for x in it:
        d[x] = d.get(x, 0) + 1
    return d


def _legacy_table(tb: dict) -> dict:
    """Đổi bản ghi tables_verified về dạng bảng của generate_gold_qa (rows phẳng)."""
    rows = [{"item_code": r["item_code"], "item_name": r["item_name"], "year": int(y), "value": v,
             "unit": r["unit"]} for r in tb["rows"] for y, v in sorted(r["values"].items())]
    return {"table_id": tb["table_id"], "ticker": tb["ticker"], "statement": tb["statement"],
            "scope": tb["scope"], "years": tb["years"], "rows": rows}


# ---------------------------------------------------------------- I/O
def read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="G2 gold: ≥100 QA + identity + PDF spot-check (issue #20)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="sinh bảng, QA, identity checks và phiếu kiểm PDF")
    si = sub.add_parser("split-inputs", help="tách file input (QA hoặc U) thành _dev/_test theo gold")
    si.add_argument("--inputs", type=Path, required=True)
    si.add_argument("--gold", type=Path, required=True, help="qa_gold.jsonl hoặc u_stress.jsonl tương ứng")
    p = sub.add_parser("apply-pdf", help="dựng lại từ snapshot rồi áp phiếu PDF (chạy lại bao nhiêu lần cũng được)")
    p.add_argument("--checks", type=Path, required=True, help="phiếu kiểm PDF đã điền (CSV)")
    for q in (b, p):
        q.add_argument("--parquet-dir", type=Path, required=True)
        q.add_argument("--audit-dir", type=Path, default=Path("data/audit"))
        q.add_argument("--data-dir", type=Path, default=Path("data"))
        q.add_argument("--n-firms", type=int, default=None,
                       help="mặc định: n_firms trong file split, không có thì 20")
        q.add_argument("--qa-per-table", type=int, default=3)
        q.add_argument("--seed", type=int, default=10)
        q.add_argument("--splits", default=str(SPLIT_FILE),
                       help=f"file split DEV/TEST theo mã (không thấy file thì dừng); "
                            f"'{NO_SPLIT}' để tắt có chủ đích (split = UNASSIGNED)")
    a = ap.parse_args(argv)
    if a.cmd == "split-inputs":
        counts = write_split_inputs(a.inputs, read_jsonl(a.inputs), read_jsonl(a.gold))
        print(json.dumps(counts, ensure_ascii=False))
        return 0
    gold_dir, in_dir = a.data_dir / "gold" / "g2", a.data_dir / "inputs" / "g2"
    meta = {"n_firms": None, "excluded": {}}
    if a.splits.strip().lower() == NO_SPLIT:
        split_by_ticker = None
    else:
        split_path = Path(a.splits)
        if not split_path.is_file():
            ap.error(f"Không thấy file split: {split_path} (dùng --splits {NO_SPLIT} nếu cố ý không chia)")
        split_by_ticker = load_split(split_path)
        meta = load_split_meta(split_path)
    raw = gq.load_snapshot(a.parquet_dir)
    profile = pd.read_csv(a.audit_dir / "data_profile.csv")
    unit_audit = pd.read_csv(a.audit_dir / "unit_audit.csv")
    n_firms = a.n_firms or meta["n_firms"] or 20
    out = build(raw, profile, unit_audit, n_firms=n_firms, qa_per_table=a.qa_per_table, seed=a.seed,
                split_by_ticker=split_by_ticker, exclude_tickers=tuple(meta["excluded"]))
    out["report"]["excluded_before_split"] = meta["excluded"]
    out["report"]["split_file"] = None if split_by_ticker is None else {
        "path": str(split_path), "sha256": hashlib.sha256(split_path.read_bytes()).hexdigest()}

    if a.cmd == "build":
        pilot = a.data_dir / "gold" / "pilot_report.json"
        if pilot.exists():
            pt = set(json.loads(pilot.read_text(encoding="utf-8"))["tickers"])
            out["report"]["pilot_tickers_included"] = sorted(pt & set(out["report"]["tickers"]))
        gq.write_jsonl(gold_dir / "tables_verified.jsonl", out["tables"])
        gq.write_jsonl(gold_dir / "qa_gold.jsonl", out["qa_gold"])
        gq.write_jsonl(in_dir / "qa_inputs.jsonl", out["qa_inputs"])
        write_split_inputs(in_dir / "qa_inputs.jsonl", out["qa_inputs"], out["qa_gold"])
        write_csv(gold_dir / "pdf_spotcheck_todo.csv", out["todo"], TODO_COLUMNS)
        (gold_dir / "g2_report.json").write_text(
            json.dumps(out["report"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(out["report"], ensure_ascii=False, indent=2))
        return 0

    res = apply_pdf(out["tables"], out["qa_gold"], out["qa_inputs"], read_checks(a.checks))
    if res["summary"]["problems"]:  # phiếu nhập sai: không ghi gì, sửa phiếu rồi chạy lại
        print(json.dumps({"problems": res["summary"]["problems"]}, ensure_ascii=False, indent=2))
        return 1
    gq.write_jsonl(gold_dir / "tables_verified.jsonl", res["tables"])
    gq.write_jsonl(gold_dir / "qa_gold.jsonl", res["qa_gold"])
    gq.write_jsonl(in_dir / "qa_inputs.jsonl", res["qa_inputs"])
    write_split_inputs(in_dir / "qa_inputs.jsonl", res["qa_inputs"], res["qa_gold"])
    gq.write_jsonl(gold_dir / "qa_dropped.jsonl", res["dropped"])
    res["summary"]["split_file"] = out["report"]["split_file"]
    (gold_dir / "pdf_spotcheck_report.json").write_text(
        json.dumps(res["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
