"""Unit test cho src/data/generate_gold_qa.py (issue #10) trên FIXTURE GIẢ ĐỊNH, không phải số liệu thật."""

import ast
import json
import math
import re
from pathlib import Path

import pandas as pd
import pytest

from src.data import generate_gold_qa as g

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "src" / "data" / "generate_gold_qa.py"
GOLD_KEYS = re.compile(r"gold_|error_types|answer_unit|split|template_id|direction")

BS = {
    "bs_tong_tai_san": "TỔNG TÀI SẢN",
    "bs_no_phai_tra": "NỢ PHẢI TRẢ",
    "bs_von_chu_so_huu_4d280b22": "VỐN CHỦ SỞ HỮU",
    "bs_tong_cong_nguon_von": "TỔNG CỘNG NGUỒN VỐN",
}
IS = {
    "is_doanh_so_thuan": "Doanh số thuần",
    "is_lai_gop": "Lãi gộp",
    "is_lai_lo_thuan_sau_thue": "Lãi/(lỗ) thuần sau thuế",
    "is_eps": "Lãi cơ bản trên cổ phiếu",
}


def _firm_rows(ticker, k, broken=False):
    rows = []
    for j, y in enumerate((2022, 2023, 2024, 2025)):
        rev = (400 + 50 * k + 30 * j) * 1e9
        gp = rev * 0.25
        ni = rev * 0.1
        li = (300 + 10 * k + 20 * j) * 1e9
        eq = (200 + 5 * k + 15 * j) * 1e9
        ta = li + eq + (50e9 if broken else 0)
        vals = {
            "is_doanh_so_thuan": rev, "is_lai_gop": gp, "is_lai_lo_thuan_sau_thue": ni, "is_eps": 1500.0,
            "bs_tong_tai_san": ta, "bs_no_phai_tra": li, "bs_von_chu_so_huu_4d280b22": eq,
            "bs_tong_cong_nguon_von": li + eq,
        }
        for code, v in vals.items():
            st = "income_statement" if code.startswith("is_") else "balance_sheet"
            name = {**BS, **IS}[code]
            rows.append({"ticker": ticker, "year": y, "exchange": "HSX", "statement": st, "item_code": code,
                         "item_name": name, "value": v, "source_file": f"HSX_{st}_Tong_Hop.xlsx",
                         "source_sheet": "s"})
    return rows


@pytest.fixture
def fixture_data():
    tickers = [f"FIX{c}" for c in "ABCDEFGH"]
    rows = []
    for k, t in enumerate(tickers):
        rows += _firm_rows(t, k)
    rows += _firm_rows("FIXBAD", 0, broken=True)
    rows += _firm_rows("FIXBANK", 1)
    df = pd.DataFrame(rows)
    df["parquet_file"] = "data/x.parquet"
    df["parquet_sha256"] = "0" * 64
    prof = []
    for t in [*tickers, "FIXBAD", "FIXBANK"]:
        for st in ("balance_sheet", "income_statement", "cash_flow"):
            prof.append({"ticker": t, "statement": st, "pilot_candidate": t != "FIXBANK",
                         "latest_3y_window": "2023-2025",
                         "template_guess": "bank" if t == "FIXBANK" else "ordinary_or_unknown"})
    unit = [{"item_code": c, "item_name": n, "unit_kind": "currency", "scale": "VND", "exceptions": None}
            for c, n in {**BS, **IS}.items() if c != "is_eps"]
    unit.append({"item_code": "is_eps", "item_name": IS["is_eps"], "unit_kind": "per_share", "scale": "UNKNOWN",
                 "exceptions": "DICTIONARY_UNIT_CONFLICT"})
    return df, pd.DataFrame(prof), pd.DataFrame(unit)


@pytest.fixture
def out(fixture_data):
    return g.generate(*fixture_data, n_firms=6, n_u=4, seed=10)


def _walk_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_keys(v)


# ------------------------------------------------------------ độc lập với P1
def test_script_has_no_p1_imports_or_tokens():
    text = SCRIPT.read_text(encoding="utf-8")
    assert not re.search(r"question_spec|formula_registry|calculation|verifiers|proposed_verifier", text)
    tree = ast.parse(text)
    mods = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    mods += [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module]
    assert not [m for m in mods if m.startswith("src")], mods


# ------------------------------------------------------------ chọn bảng và QA
def test_counts_and_selection(out):
    r = out["report"]
    assert r["n_firms"] == 6 and r["n_tables"] == 12 and r["n_qa"] == 12
    assert "FIXBANK" not in r["tickers"]
    assert "FIXBAD" not in r["tickers"]
    assert set(r["operations"]) == {"lookup", "difference", "growth", "share_margin"}


def test_identity_failure_is_skipped(fixture_data):
    df, prof, unit = fixture_data
    o = g.generate(df, prof, unit, n_firms=20, seed=10)
    assert "FIXBAD" in o["report"]["tickers_skipped_checks"]
    assert o["report"]["n_firms"] == 8


def test_deterministic(fixture_data, out):
    again = g.generate(*fixture_data, n_firms=6, n_u=4, seed=10)
    assert again["qa_gold"] == out["qa_gold"]


def test_inputs_and_gold_aligned(out):
    assert [q["question_id"] for q in out["qa_inputs"]] == [x["question_id"] for x in out["qa_gold"]]
    for qi, gd in zip(out["qa_inputs"], out["qa_gold"]):
        assert qi["question_vi"] == gd["question_vi"]
        assert qi["visible_context"]["table_id"] == gd["table_id"]
        assert gd["split"] == "pilot" and gd["verification_level"] == "SOURCE_A_ONLY"
        assert gd["gold_source"] == "independent_script"


def test_no_gold_in_inputs(out):
    for q in out["qa_inputs"] + out["u_inputs"]:
        assert set(q) == {"question_id", "question_vi", "visible_context"}
        assert not [k for k in _walk_keys(q) if GOLD_KEYS.search(k)]


def test_excluded_items_and_window(out):
    for q in out["qa_inputs"]:
        rows = q["visible_context"]["rows"]
        assert all(r["item_code"] != "is_eps" for r in rows)
        assert {r["year"] for r in rows} == {2023, 2024, 2025}
        assert q["visible_context"]["scope"] == "UNKNOWN"


# ------------------------------------------------------------ đáp án (nhánh tính trong test)
def _val(table, code, year):
    return next(r["value"] for r in table["rows"] if r["item_code"] == code and r["year"] == year)


def test_gold_answers_recomputed(out):
    tables = {t["table_id"]: t for t in out["tables"]}
    for gd in out["qa_gold"]:
        tb = tables[gd["table_id"]]
        ev = {e["role"]: (e["item_code"], e["year"]) for e in gd["gold_evidence_ids"]}
        op = gd["operation"]
        if op == "growth":
            b, c = _val(tb, *ev["base"]), _val(tb, *ev["compare"])
            exp = (c - b) / b * 100
            assert gd["answer_unit"] == "percent" and ev["base"][1] < ev["compare"][1]
        elif op == "difference":
            exp = _val(tb, *ev["compare"]) - _val(tb, *ev["base"])
            assert gd["answer_unit"] == "VND" and gd["requested_scale"] == "billion"
        elif op == "share_margin":
            exp = _val(tb, *ev["part"]) / _val(tb, *ev["whole"]) * 100
            assert ev["part"][1] == ev["whole"][1]
        else:
            exp = _val(tb, *ev["value"])
        assert math.isclose(gd["gold_answer"], exp, rel_tol=1e-12)
        if op in ("growth", "difference"):
            want = "tăng" if gd["direction"] == "increase" else "giảm"
            assert want in gd["question_vi"]


def test_share_margin_pairs_in_registry(out):
    registry = {("is_lai_gop", "is_doanh_so_thuan"), ("is_lai_lo_thuan_sau_thue", "is_doanh_so_thuan"),
                ("bs_no_phai_tra", "bs_tong_cong_nguon_von"), ("bs_von_chu_so_huu_4d280b22", "bs_tong_cong_nguon_von")}
    for gd in out["qa_gold"]:
        if gd["operation"] == "share_margin":
            ev = {e["role"]: e["item_code"] for e in gd["gold_evidence_ids"]}
            assert (ev["part"], ev["whole"]) in registry


def test_growth_template_example():
    tb = {"rows": [{"item_code": g.REVENUE, "year": 2023, "value": 400.0},
                   {"item_code": g.REVENUE, "year": 2024, "value": 500.0}], "ticker": "FIXZ"}
    qa = g.make_qa(tb, g.IS_TEMPLATES[0], 0)
    assert qa["gold_answer"] == pytest.approx(25.0)
    assert qa["question_vi"] == "Doanh thu thuần năm 2024 của FIXZ tăng bao nhiêu phần trăm so với năm 2023?"


def test_growth_skips_nonpositive_base():
    tb = {"rows": [{"item_code": g.REVENUE, "year": 2023, "value": 0.0},
                   {"item_code": g.REVENUE, "year": 2024, "value": 500.0}], "ticker": "FIXZ"}
    assert g.make_qa(tb, g.IS_TEMPLATES[0], 0) is None


# ------------------------------------------------------------ tập U
def test_u_cases_remove_required_year(out):
    gold = {x["question_id"]: x for x in out["qa_gold"]}
    ins = {x["question_id"]: x for x in out["u_inputs"]}
    assert len(out["u_stress"]) == 4
    assert len({gold[u["base_question_id"]]["operation"] for u in out["u_stress"]}) == 4
    for u in out["u_stress"]:
        assert u["gold_verdict"] == "ABSTAIN"
        y = u["context_removed"]["year"]
        ctx = ins[u["case_id"]]["visible_context"]
        assert y not in ctx["years"] and all(r["year"] != y for r in ctx["rows"])
        needed = {e["year"] for e in gold[u["base_question_id"]]["gold_evidence_ids"]}
        assert y in needed


# ------------------------------------------------------------ chạy đầu-cuối
def test_main_end_to_end(tmp_path, fixture_data):
    df, prof, unit = fixture_data
    snap = tmp_path / "snap"
    for st, sub in df.drop(columns=["parquet_file", "parquet_sha256"]).groupby("statement"):
        (snap / "data" / st).mkdir(parents=True)
        sub.to_parquet(snap / "data" / st / "HSX.parquet")
    audit = tmp_path / "audit"
    audit.mkdir()
    prof.to_csv(audit / "data_profile.csv", index=False)
    unit.to_csv(audit / "unit_audit.csv", index=False)
    data = tmp_path / "data"
    assert g.main(["--parquet-dir", str(snap), "--audit-dir", str(audit), "--data-dir", str(data),
                   "--n-firms", "3", "--n-u", "2"]) == 0
    lines = (data / "inputs" / "qa_inputs.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 6
    assert "gold_" not in (data / "inputs" / "qa_inputs.jsonl").read_text(encoding="utf-8")
    assert len((data / "gold" / "u_stress.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    rep = json.loads((data / "gold" / "pilot_report.json").read_text(encoding="utf-8"))
    assert rep["n_qa"] == 6
