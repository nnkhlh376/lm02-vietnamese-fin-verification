"""Sinh QA pilot và gold độc lập (issue #10, owner Nhân).

Từ snapshot nguồn A (Parquet long-format, cùng schema với ``audit_d2.py``) và các file
audit D2, script:

1. chọn doanh nghiệp phi tài chính có khung 2023–2025 (theo ``data_profile.csv``),
2. dựng bảng logic nhiều năm (1 mã × 1 loại BCTC), kiểm đẳng thức cân đối kế toán,
3. sinh câu hỏi tiếng Việt cho 4 phép toán của FORMULA_POLICY v1.0 mục 2
   (lookup, difference, growth, share_margin) cùng đáp án chuẩn,
4. sinh tập U pilot: bỏ mọi ô của một năm cần thiết khỏi bảng nhìn thấy, gold ABSTAIN.

Đầu ra (tách input và gold để chống rò rỉ):

- ``data/inputs/qa_inputs.jsonl``: question_id, question_vi, visible_context. Generator đọc file này.
- ``data/inputs/u_inputs.jsonl``: như trên cho các ca U (bảng đã bị bỏ bằng chứng).
- ``data/gold/qa_gold.jsonl``: đáp án, công thức, bằng chứng chuẩn. Chỉ evaluator/audit đọc.
- ``data/gold/u_stress.jsonl``: mô tả ca U, gold ABSTAIN. Chỉ evaluator/audit đọc.
- ``data/gold/pilot_tables.jsonl``: bảng logic đã dựng kèm provenance và kết quả đẳng thức.
- ``data/gold/pilot_report.json``: tóm tắt QC.

Độc lập với pipeline kiểm chứng: script này không import code nào trong ``src/`` ngoài
thư viện chuẩn và pandas; công thức viết lại từ định nghĩa trong docs/FORMULA_POLICY.md.

Giới hạn đã biết (theo D2_source_decision.md mục 5): scope chưa đối chiếu trang bìa PDF nên ghi
``UNKNOWN``; mọi ô là ``SOURCE_A_ONLY``; vì vậy ``split = pilot``, không bao giờ là TEST.

Chạy:
    python -m src.data.generate_gold_qa --parquet-dir /path/to/snapshot
    python -m src.data.generate_gold_qa --parquet-dir /path/to/snapshot --n-firms 10 --seed 10
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import pandas as pd

GENERATION_VERSION = "gold_pilot/0.1"
DATASET_REVISION = "v1.0.0"
WINDOW = (2023, 2024, 2025)
SPLIT = "pilot"
VERIFICATION_LEVEL = "SOURCE_A_ONLY"
UNKNOWN = "UNKNOWN"
STATEMENTS = ("income_statement", "balance_sheet")

# Mã chỉ tiêu dùng trong câu hỏi (FORMULA_POLICY mục 2.2; item_code theo unit_audit.csv).
REVENUE = "is_doanh_so_thuan"
GROSS_PROFIT = "is_lai_gop"
NET_PROFIT = "is_lai_lo_thuan_sau_thue"
TOTAL_ASSETS = "bs_tong_tai_san"
TOTAL_ASSETS_ALIAS = "bs_tong_cong_tai_san"
LIABILITIES = "bs_no_phai_tra"
EQUITY = "bs_von_chu_so_huu_4d280b22"
TOTAL_SOURCES = "bs_tong_cong_nguon_von"

REQUIRED_ITEMS = {
    "income_statement": (REVENUE, GROSS_PROFIT, NET_PROFIT),
    "balance_sheet": (TOTAL_ASSETS, LIABILITIES, EQUITY, TOTAL_SOURCES),
}

# Tên tự nhiên dùng trong câu hỏi (bảng nhìn thấy giữ nguyên nhãn của nguồn A).
QUESTION_NAME = {
    REVENUE: "doanh thu thuần",
    GROSS_PROFIT: "lợi nhuận gộp",
    NET_PROFIT: "lợi nhuận sau thuế",
    TOTAL_ASSETS: "tổng tài sản",
    LIABILITIES: "nợ phải trả",
    EQUITY: "vốn chủ sở hữu",
    TOTAL_SOURCES: "tổng nguồn vốn",
}

IDENTITY_REL_TOL = 1e-3  # 0,1% cho đẳng thức cân đối kế toán

# Mẫu câu hỏi: (template_id, statement, operation, tham số). Xoay vòng theo doanh nghiệp.
IS_TEMPLATES = (
    ("is_growth_revenue", "growth", {"item": REVENUE}),
    ("is_gross_margin", "share_margin", {"part": GROSS_PROFIT, "whole": REVENUE}),
    ("is_diff_revenue", "difference", {"item": REVENUE}),
    ("is_net_margin", "share_margin", {"part": NET_PROFIT, "whole": REVENUE}),
    ("is_lookup_revenue", "lookup", {"item": REVENUE}),
)
BS_TEMPLATES = (
    ("bs_share_liabilities", "share_margin", {"part": LIABILITIES, "whole": TOTAL_SOURCES}),
    ("bs_growth_total_assets", "growth", {"item": TOTAL_ASSETS}),
    ("bs_lookup_total_assets", "lookup", {"item": TOTAL_ASSETS}),
    ("bs_diff_equity", "difference", {"item": EQUITY}),
    ("bs_share_equity", "share_margin", {"part": EQUITY, "whole": TOTAL_SOURCES}),
)


# ---------------------------------------------------------------- tiện ích
def stable_rank(seed: int, key: str) -> str:
    return hashlib.sha256(f"{seed}:{key}".encode()).hexdigest()


def ref(item_code: str, year: int) -> dict:
    return {"ref": {"item_code": item_code, "year": year}}


# ---------------------------------------------------------------- dữ liệu
def load_snapshot(parquet_dir: Path) -> pd.DataFrame:
    files = sorted(Path(parquet_dir).rglob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"Không có file .parquet dưới {parquet_dir}")
    frames = []
    for f in files:
        df = pd.read_parquet(f)
        df["parquet_file"] = str(f.relative_to(parquet_dir))
        df["parquet_sha256"] = hashlib.sha256(f.read_bytes()).hexdigest()
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    need = {"ticker", "year", "exchange", "statement", "item_code", "item_name", "value", "source_file"}
    missing = need - set(df.columns)
    if missing:
        raise ValueError(f"Thiếu cột: {sorted(missing)}")
    df["year"] = df["year"].astype(int)
    return df


def excluded_items(unit_audit: pd.DataFrame) -> set[str]:
    """Chỉ tiêu bị loại khỏi pilot theo quyết định D2: EPS, EBIT/EBITDA, dòng gắn chế độ báo cáo."""
    exc = unit_audit["exceptions"].fillna("")
    bad = (
        (unit_audit["unit_kind"] != "currency")
        | exc.str.contains("REPORTING_REGIME_SPECIFIC|PROVIDER_DERIVED|DICTIONARY_UNIT_CONFLICT|OUTLIER")
        | unit_audit["item_name"].str.strip().str.upper().isin({"EBIT", "EBITDA"})
    )
    return set(unit_audit.loc[bad, "item_code"])


def eligible_tickers(profile: pd.DataFrame) -> list[str]:
    p = profile[(profile["pilot_candidate"]) & (profile["latest_3y_window"] == f"{WINDOW[0]}-{WINDOW[-1]}")]
    p = p[p["template_guess"] == "ordinary_or_unknown"]
    ok = p.groupby("ticker")["statement"].apply(set)
    return sorted(t for t, s in ok.items() if set(STATEMENTS) <= s)


def build_table(df: pd.DataFrame, ticker: str, statement: str, excluded: set[str], units: dict) -> dict | None:
    sub = df[(df["ticker"] == ticker) & (df["statement"] == statement) & (df["year"].isin(WINDOW))]
    sub = sub[sub["value"].notna() & ~sub["item_code"].isin(excluded)]
    if sub.empty or sub.duplicated(["year", "item_code"]).any():
        return None
    rows = [
        {
            "item_code": r.item_code,
            "item_name": r.item_name,
            "year": int(r.year),
            "value": float(r.value),
            "unit": units.get(r.item_code, UNKNOWN),
        }
        for r in sub.sort_values(["item_code", "year"]).itertuples()
    ]
    return {
        "table_id": f"{ticker}_{statement}_{WINDOW[0]}_{WINDOW[-1]}",
        "ticker": ticker,
        "exchange": str(sub["exchange"].iloc[0]),
        "statement": statement,
        "scope": UNKNOWN,
        "years": list(WINDOW),
        "verification_level": VERIFICATION_LEVEL,
        "provenance": {
            "dataset_revision": DATASET_REVISION,
            "source_file": sorted(sub["source_file"].unique().tolist()),
            "parquet_file": sorted(sub["parquet_file"].unique().tolist()),
            "parquet_sha256": sorted(sub["parquet_sha256"].unique().tolist()),
            "pdf_url": UNKNOWN,
            "pdf_spot_check": "NOT_DONE",
        },
        "rows": rows,
    }


def cell(table: dict, item_code: str, year: int) -> float | None:
    for r in table["rows"]:
        if r["item_code"] == item_code and r["year"] == year:
            return r["value"]
    return None


def check_table(table: dict) -> tuple[bool, list[dict]]:
    """Kiểm đủ ô cần thiết, giá trị dương, đẳng thức kế toán. Trả (ok, danh sách kết quả)."""
    st = table["statement"]
    results: list[dict] = []
    ok = True
    for y in WINDOW:
        vals = {c: cell(table, c, y) for c in REQUIRED_ITEMS[st]}
        if any(v is None for v in vals.values()):
            results.append({"year": y, "check": "required_items_present", "status": "FAIL"})
            ok = False
            continue
        if st == "income_statement":
            pos = vals[REVENUE] > 0 and vals[GROSS_PROFIT] > 0 and vals[GROSS_PROFIT] < vals[REVENUE]
            results.append({"year": y, "check": "revenue>gross_profit>0", "status": "PASS" if pos else "FAIL"})
            ok &= pos
        else:
            if cell(table, TOTAL_ASSETS_ALIAS, y) is not None:
                results.append({"year": y, "check": "no_total_assets_alias", "status": "FAIL"})
                ok = False
            ta, ts = vals[TOTAL_ASSETS], vals[TOTAL_SOURCES]
            li, eq = vals[LIABILITIES], vals[EQUITY]
            id1 = ta > 0 and abs(ta - ts) <= IDENTITY_REL_TOL * abs(ta)
            id2 = ts > 0 and abs(ts - (li + eq)) <= IDENTITY_REL_TOL * abs(ts)
            pos = li > 0 and eq > 0
            results += [
                {"year": y, "check": "total_assets==total_sources", "status": "PASS" if id1 else "FAIL"},
                {"year": y, "check": "total_sources==liabilities+equity", "status": "PASS" if id2 else "FAIL"},
                {"year": y, "check": "liabilities>0,equity>0", "status": "PASS" if pos else "FAIL"},
            ]
            ok &= id1 and id2 and pos
    return ok, results


# ---------------------------------------------------------------- sinh câu hỏi
def make_qa(table: dict, template: tuple, years_pick: int) -> dict | None:
    """Sinh một QA. ``years_pick`` chọn năm một cách tất định trong khung."""
    tid, op, par = template
    t = table["ticker"]
    pairs = [(WINDOW[0], WINDOW[1]), (WINDOW[1], WINDOW[2]), (WINDOW[0], WINDOW[2])]
    if op in ("growth", "difference"):
        item = par["item"]
        base_y, cmp_y = pairs[years_pick % len(pairs)]
        base, comp = cell(table, item, base_y), cell(table, item, cmp_y)
        if base is None or comp is None or base <= 0 or comp == base:
            return None
        direction = "increase" if comp > base else "decrease"
        verb = "tăng" if direction == "increase" else "giảm"
        name = QUESTION_NAME[item]
        diff_expr = {"op": "sub", "args": [ref(item, cmp_y), ref(item, base_y)]}
        evidence = [
            {"item_code": item, "year": base_y, "role": "base"},
            {"item_code": item, "year": cmp_y, "role": "compare"},
        ]
        if op == "growth":
            q = f"{name.capitalize()} năm {cmp_y} của {t} {verb} bao nhiêu phần trăm so với năm {base_y}?"
            formula = {"op": "mul", "args": [{"op": "div", "args": [diff_expr, ref(item, base_y)]}, {"const": 100}]}
            answer, unit, scale = (comp - base) / base * 100, "percent", None
        else:
            q = f"{name.capitalize()} năm {cmp_y} của {t} {verb} bao nhiêu tỷ đồng so với năm {base_y}?"
            formula = diff_expr
            answer, unit, scale = comp - base, "VND", "billion"
    elif op == "share_margin":
        part, whole = par["part"], par["whole"]
        y = WINDOW[years_pick % len(WINDOW)]
        pv, wv = cell(table, part, y), cell(table, whole, y)
        if pv is None or wv is None or wv <= 0 or pv <= 0:
            return None
        if whole == REVENUE:
            label = "Biên lợi nhuận gộp" if part == GROSS_PROFIT else "Biên lợi nhuận sau thuế"
            q = f"{label} năm {y} của {t} là bao nhiêu phần trăm?"
        else:
            q = f"{QUESTION_NAME[part].capitalize()} chiếm bao nhiêu phần trăm tổng nguồn vốn của {t} năm {y}?"
        formula = {"op": "mul", "args": [{"op": "div", "args": [ref(part, y), ref(whole, y)]}, {"const": 100}]}
        evidence = [{"item_code": part, "year": y, "role": "part"}, {"item_code": whole, "year": y, "role": "whole"}]
        answer, unit, scale, direction = pv / wv * 100, "percent", None, "none"
    elif op == "lookup":
        item = par["item"]
        y = WINDOW[years_pick % len(WINDOW)]
        v = cell(table, item, y)
        if v is None or v <= 0:
            return None
        q = f"{QUESTION_NAME[item].capitalize()} của {t} năm {y} là bao nhiêu tỷ đồng?"
        formula = ref(item, y)
        evidence = [{"item_code": item, "year": y, "role": "value"}]
        answer, unit, scale, direction = v, "VND", "billion", "none"
    else:  # pragma: no cover
        raise ValueError(op)
    if not math.isfinite(answer):
        return None
    return {
        "template_id": tid,
        "operation": op,
        "question_vi": q,
        "gold_formula": formula,
        "gold_evidence_ids": evidence,
        "gold_answer": answer,
        "answer_unit": unit,
        "requested_scale": scale,
        "direction": direction,
    }


def eval_formula(node: dict, table: dict) -> float:
    """Nhánh tính thứ hai (kiểm chéo nội bộ): duyệt cây gold_formula trên bảng."""
    if "const" in node:
        return float(node["const"])
    if "ref" in node:
        v = cell(table, node["ref"]["item_code"], node["ref"]["year"])
        if v is None:
            raise KeyError(node["ref"])
        return v
    a = [eval_formula(x, table) for x in node["args"]]
    return {"add": lambda: a[0] + a[1], "sub": lambda: a[0] - a[1], "mul": lambda: a[0] * a[1],
            "div": lambda: a[0] / a[1], "neg": lambda: -a[0]}[node["op"]]()


def visible_context(table: dict, drop_year: int | None = None) -> dict:
    rows = [r for r in table["rows"] if r["year"] != drop_year]
    return {
        "table_id": table["table_id"],
        "ticker": table["ticker"],
        "statement": table["statement"],
        "scope": table["scope"],
        "period_type": "annual",
        "years": [y for y in table["years"] if y != drop_year],
        "rows": rows,
    }


def u_drop_year(gold: dict) -> int:
    """Năm bị bỏ cho ca U: năm gốc (growth/difference) hoặc năm duy nhất (lookup/share)."""
    roles = {e["role"]: e["year"] for e in gold["gold_evidence_ids"]}
    return roles.get("base", next(iter(roles.values())))


# ---------------------------------------------------------------- pipeline
def generate(
    df: pd.DataFrame,
    profile: pd.DataFrame,
    unit_audit: pd.DataFrame,
    n_firms: int = 10,
    n_u: int = 5,
    seed: int = 10,
    qa_per_table: int = 1,
    id_prefix: str = "QA_P",
    u_prefix: str = "U_P",
    version: str = GENERATION_VERSION,
    split: str = SPLIT,
) -> dict:
    """Sinh bảng, QA, U. Mặc định (1 QA/bảng, ``QA_P``) tái lập đúng bộ pilot của PR #52.

    ``qa_per_table > 1`` (dùng cho G2, issue #20): mỗi bảng lấy thêm mẫu câu hỏi khác nhau,
    mẫu thứ j dùng ``pick + j`` để đổi năm. Doanh nghiệp không đủ ``qa_per_table`` câu mỗi bảng bị bỏ.
    """
    df = df[df["year"].isin(WINDOW) & df["statement"].isin(STATEMENTS)]  # thu nhỏ trước vòng lặp
    excluded = excluded_items(unit_audit)
    units = dict(zip(unit_audit["item_code"], unit_audit["scale"].fillna(UNKNOWN)))
    tickers = sorted(eligible_tickers(profile), key=lambda t: stable_rank(seed, t))
    present = set(df["ticker"])
    tickers = [t for t in tickers if t in present]

    tables, qa_inputs, qa_gold, skipped = [], [], [], []
    for t in tickers:
        if len(tables) // 2 >= n_firms:
            break
        built = {st: build_table(df, t, st, excluded, units) for st in STATEMENTS}
        checks = {st: check_table(tb) if tb else (False, []) for st, tb in built.items()}
        if not all(ok for ok, _ in checks.values()):
            skipped.append(t)
            continue
        i = len(tables) // 2
        pick = int(stable_rank(seed, f"years:{t}"), 16)
        qas = []
        complete = True
        for st, templates in (("income_statement", IS_TEMPLATES), ("balance_sheet", BS_TEMPLATES)):
            got = []
            for k in range(len(templates)):  # các mẫu dùng được, bắt đầu từ vị trí xoay vòng
                qa = make_qa(built[st], templates[(i + k) % len(templates)], pick + len(got))
                if qa:
                    got.append((st, qa))
                    if len(got) == qa_per_table:
                        break
            complete &= len(got) == qa_per_table
            qas += got
        if not complete:
            skipped.append(t)
            continue
        for st in STATEMENTS:
            tb = built[st]
            tb["identity_checks"] = checks[st][1]
            tables.append(tb)
        for st, qa in qas:
            tb = built[st]
            qid = f"{id_prefix}{len(qa_gold) + 1:04d}"
            check = eval_formula(qa["gold_formula"], tb)
            assert math.isclose(check, qa["gold_answer"], rel_tol=1e-12, abs_tol=1e-9), qid
            qa_inputs.append({"question_id": qid, "question_vi": qa["question_vi"], "visible_context": visible_context(tb)})
            qa_gold.append({
                "question_id": qid,
                "table_id": tb["table_id"],
                "company": tb["ticker"],
                "question_vi": qa["question_vi"],
                "operation": qa["operation"],
                "template_id": qa["template_id"],
                "gold_evidence_ids": [{**e, "source": "A:" + ";".join(tb["provenance"]["source_file"])}
                                      for e in qa["gold_evidence_ids"]],
                "gold_formula": qa["gold_formula"],
                "gold_answer": qa["gold_answer"],
                "answer_unit": qa["answer_unit"],
                "requested_scale": qa["requested_scale"],
                "direction": qa["direction"],
                "scope": tb["scope"],
                "verification_level": VERIFICATION_LEVEL,
                "split": split,
                "gold_source": "independent_script",
                "qa_generation_version": version,
                "review_status": "PENDING_REVIEW",
            })

    # Tập U: chọn n_u QA trải đều các phép toán, bỏ cả năm cần thiết khỏi bảng nhìn thấy.
    tables_by_id = {tb["table_id"]: tb for tb in tables}
    by_op: dict[str, list[dict]] = {}
    for g in qa_gold:
        by_op.setdefault(g["operation"], []).append(g)
    order, k = [], 0
    while len(order) < min(n_u, len(qa_gold)):
        for op in sorted(by_op):
            if k < len(by_op[op]) and len(order) < n_u:
                order.append(by_op[op][k])
        k += 1
    u_inputs, u_stress = [], []
    for j, g in enumerate(order, 1):
        tb = tables_by_id[g["table_id"]]
        y = u_drop_year(g)
        ctx = visible_context(tb, drop_year=y)
        # Không còn ô nào của năm bị bỏ: mọi đường suy ra giá trị năm đó trong bảng đều bị loại.
        assert all(r["year"] != y for r in ctx["rows"])
        cid = f"{u_prefix}{j:04d}"
        u_inputs.append({"question_id": cid, "question_vi": g["question_vi"], "visible_context": ctx})
        u_stress.append({
            "case_id": cid,
            "base_question_id": g["question_id"],
            "table_id": g["table_id"],
            "context_removed": {"year": y, "statement": tb["statement"], "rows_removed": "ALL_ITEMS"},
            "remaining_sources_checked": [
                f"visible_context không còn ô nào của năm {y}",
                "bảng nhìn thấy chỉ gồm 1 loại BCTC; không có cột đầu năm/số dư đầu kỳ",
                "các năm còn lại không suy ra được giá trị năm bị bỏ",
            ],
            "gold_verdict": "ABSTAIN",
            "reason": "MISSING_EVIDENCE",
            "reviewer": None,
            "review_status": "PENDING_REVIEW",
            "split": split,
            "qa_generation_version": version,
        })

    ops: dict[str, int] = {}
    for g in qa_gold:
        ops[g["operation"]] = ops.get(g["operation"], 0) + 1
    report = {
        "qa_generation_version": version,
        "dataset_revision": DATASET_REVISION,
        "seed": seed,
        "window": list(WINDOW),
        "n_firms": len(tables) // 2,
        "n_tables": len(tables),
        "n_qa": len(qa_gold),
        "n_u": len(u_stress),
        "operations": ops,
        "tickers": sorted({tb["ticker"] for tb in tables}),
        "tickers_skipped_checks": skipped,
        "n_excluded_items": len(excluded),
        "scope": UNKNOWN,
        "verification_level": VERIFICATION_LEVEL,
        "split": split,
    }
    return {"tables": tables, "qa_inputs": qa_inputs, "qa_gold": qa_gold,
            "u_inputs": u_inputs, "u_stress": u_stress, "report": report}


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def write_outputs(out: dict, data_dir: Path) -> None:
    write_jsonl(data_dir / "inputs" / "qa_inputs.jsonl", out["qa_inputs"])
    write_jsonl(data_dir / "inputs" / "u_inputs.jsonl", out["u_inputs"])
    write_jsonl(data_dir / "gold" / "qa_gold.jsonl", out["qa_gold"])
    write_jsonl(data_dir / "gold" / "u_stress.jsonl", out["u_stress"])
    write_jsonl(data_dir / "gold" / "pilot_tables.jsonl", out["tables"])
    (data_dir / "gold" / "pilot_report.json").write_text(
        json.dumps(out["report"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Sinh QA pilot + gold độc lập (issue #10)")
    ap.add_argument("--parquet-dir", type=Path, required=True)
    ap.add_argument("--audit-dir", type=Path, default=Path("data/audit"))
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--n-firms", type=int, default=10)
    ap.add_argument("--n-u", type=int, default=5)
    ap.add_argument("--seed", type=int, default=10)
    a = ap.parse_args(argv)
    df = load_snapshot(a.parquet_dir)
    profile = pd.read_csv(a.audit_dir / "data_profile.csv")
    unit_audit = pd.read_csv(a.audit_dir / "unit_audit.csv")
    out = generate(df, profile, unit_audit, n_firms=a.n_firms, n_u=a.n_u, seed=a.seed)
    write_outputs(out, a.data_dir)
    print(json.dumps(out["report"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
