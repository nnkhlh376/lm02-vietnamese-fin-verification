"""Unit test cho src/data/build_u_stress.py (issue #21) trên bảng GIẢ ĐỊNH, không phải số liệu thật."""

import ast
import itertools
import json
import re
from pathlib import Path

import pytest

from src.data import build_u_stress as u

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "src" / "data" / "build_u_stress.py"
GOLD_KEYS = re.compile(r"gold_|error_types|answer_unit|template_id|direction|target_cell|context_removed")
YEARS = (2023, 2024, 2025)


def _bs_values(j):
    cash, recv, fixed, wip = 100 + 7 * j, 230 + 11 * j, 410 + 13 * j, 37 + 3 * j
    ca, nca = cash + recv, fixed + wip
    ta = ca + nca
    st_debt, lt_debt = 150 + 5 * j, 90 + 17 * j
    li = st_debt + lt_debt
    capital, retained = 300, ta - li - 300
    eq = capital + retained
    return {
        "bs_tien": cash, "bs_cac_khoan_phai_thu": recv, "bs_tai_san_ngan_han": ca,
        "bs_gtcl_tscd_huu_hinh": fixed, "bs_tai_san_do_dang_dai_han": wip, "bs_tai_san_dai_han": nca,
        "bs_tong_tai_san": ta, "bs_no_ngan_han": st_debt, "bs_no_dai_han": lt_debt, "bs_no_phai_tra": li,
        "bs_von_gop": capital, "bs_lai_chua_phan_phoi": retained, "bs_von_chu_so_huu_4d280b22": eq,
        "bs_von_va_cac_quy": eq, "bs_tong_cong_nguon_von": li + eq, "bs_quy_khac": 0,
    }


def _is_values(j):
    gross = 1000 + 97 * j
    ded = 0 if j == 1 else 13 + j  # = 0 riêng năm 2024: Doanh số = Doanh số thuần chỉ năm đó
    rev = gross - ded
    cogs = -(700 + 41 * j)
    gp = rev + cogs
    sga = -(120 + 9 * j)
    op = gp + sga
    tax = -(31 + 2 * j)
    return {
        "is_doanh_so": gross, "is_cac_khoan_giam_tru": -ded, "is_doanh_so_thuan": rev,
        "is_gia_von_hang_ban": cogs, "is_lai_gop": gp, "is_chi_phi_quan_ly_doanh_nghiep": sga,
        "is_lai_lo_tu_hoat_dong_kinh_doanh": op, "is_chi_phi_thue_thu_nhap_doanh_nghiep": tax,
        "is_lai_lo_thuan_sau_thue": op + tax,
    }


def _table(statement, fn):
    rows = []
    for j, y in enumerate(YEARS):
        for code, v in fn(j).items():
            rows.append({"item_code": code, "item_name": code, "year": y, "value": float(v * 1e9), "unit": "VND"})
    return {"table_id": f"FIX_{statement}_2023_2025", "ticker": "FIX", "exchange": "HSX", "statement": statement,
            "scope": "UNKNOWN", "years": list(YEARS), "rows": rows}


def _gold(qid, table_id, op, evidence):
    return {"question_id": qid, "table_id": table_id, "company": "FIX", "question_vi": f"câu hỏi {qid}?",
            "operation": op, "gold_evidence_ids": evidence, "gold_formula": {}, "gold_answer": 1.0,
            "split": "pilot", "qa_generation_version": "gold_pilot/0.1"}


@pytest.fixture
def tables():
    return {"bs": _table("balance_sheet", _bs_values), "is": _table("income_statement", _is_values)}


@pytest.fixture
def golds(tables):
    bs, is_ = tables["bs"]["table_id"], tables["is"]["table_id"]
    return [
        _gold("QA_P0001", bs, "lookup", [{"item_code": "bs_tong_tai_san", "year": 2024, "role": "value"}]),
        _gold("QA_P0002", bs, "share_margin", [{"item_code": "bs_no_phai_tra", "year": 2025, "role": "part"},
                                               {"item_code": "bs_tong_cong_nguon_von", "year": 2025, "role": "whole"}]),
        _gold("QA_P0003", is_, "lookup", [{"item_code": "is_doanh_so_thuan", "year": 2024, "role": "value"}]),
        _gold("QA_P0004", is_, "growth", [{"item_code": "is_lai_gop", "year": 2023, "role": "base"},
                                          {"item_code": "is_lai_gop", "year": 2025, "role": "compare"}]),
    ]


def _value(table, code, year):
    return next(int(round(r["value"])) for r in table["rows"] if r["item_code"] == code and r["year"] == year)


def _any_subset_sum(values, target):
    """Vét cạn mọi tổ hợp ±1/0 (bảng nhỏ nên làm được): có tổ hợp nào bằng target không."""
    vals = [v for v in values if v]
    for coefs in itertools.product((0, 1, -1), repeat=len(vals)):
        if any(coefs) and sum(c * v for c, v in zip(coefs, vals)) == target:
            return True
    return False


# ---------------------------------------------------------------- đẳng thức
def test_identities_are_structural(tables):
    _, vec = u.table_vectors(tables["bs"])
    ids = u.find_identities(vec)
    sets = [frozenset(i.items()) for i in ids]

    def has(*terms):
        f = frozenset(terms)
        neg = frozenset((c, -s) for c, s in terms)
        return f in sets or neg in sets

    assert has(("bs_tong_tai_san", 1), ("bs_tong_cong_nguon_von", -1))
    assert has(("bs_tong_cong_nguon_von", 1), ("bs_no_phai_tra", -1), ("bs_von_chu_so_huu_4d280b22", -1))
    assert has(("bs_tai_san_ngan_han", 1), ("bs_tien", -1), ("bs_cac_khoan_phai_thu", -1))
    assert has(("bs_von_chu_so_huu_4d280b22", 1), ("bs_von_va_cac_quy", -1))  # chỉ tiêu trùng giá trị
    for idt in ids:  # mọi đẳng thức đúng ở mọi năm
        for k in range(3):
            assert sum(s * vec[c][k] for c, s in idt.items()) == 0
        assert "bs_quy_khac" not in idt  # chỉ tiêu toàn 0 không tạo đường
    for a in sets:  # tối giản
        assert not any(b < a for b in sets)


def test_derivable_linear_algebra():
    ids = [{"x": 1, "a": -1, "b": -1}, {"a": 1, "c": -1}]
    assert u.derivable("x", {"x"}, ids)
    assert u.derivable("x", {"x", "a"}, ids)  # a = c vẫn hiện
    assert not u.derivable("x", {"x", "a", "c"}, ids)
    assert not u.derivable("x", {"x"}, [])


# ---------------------------------------------------------------- ca U
@pytest.fixture
def out(tables, golds):
    return u.build(golds, list(tables.values()), seed=21)


def test_counts_and_ids(out, golds):
    assert out["report"]["by_variant"] == {"cell": len(golds), "year": len(golds)}
    ids = [c["case_id"] for c in out["u_stress"]]
    assert len(ids) == len(set(ids))
    assert {i[:3] for i in ids} == {"U_C", "U_Y"}
    assert [r["question_id"] for r in out["u_inputs"]] == ids
    for c in out["u_stress"]:
        assert c["gold_verdict"] == "ABSTAIN" and c["reason"] == "MISSING_EVIDENCE"
        assert c["review_status"] == "PENDING_REVIEW" and c["split"] == "pilot"


def test_cell_cases_remove_every_path(out, tables):
    by_id = {t["table_id"]: t for t in tables.values()}
    inputs = {r["question_id"]: r["visible_context"] for r in out["u_inputs"]}
    for c in out["u_stress"]:
        if c["variant"] != "cell":
            continue
        tb = by_id[c["table_id"]]
        code, year = c["target_cell"]["item_code"], c["target_cell"]["year"]
        ctx = inputs[c["case_id"]]
        assert ctx["years"] == list(YEARS)  # năm vẫn hiện, chỉ thiếu ô
        assert not any(r["item_code"] == code and r["year"] == year for r in ctx["rows"])
        removed = {(r["item_code"], r["year"]) for r in c["context_removed"]["rows_removed"]}
        assert len(tb["rows"]) - len(ctx["rows"]) == len(removed) == c["context_removed"]["n_cells_removed"]
        # Kiểm độc lập: không tổ hợp ±1 nào của ô còn hiện cùng năm cho lại giá trị ô đích.
        same_year = [int(round(r["value"])) for r in ctx["rows"] if r["year"] == year]
        assert not _any_subset_sum(same_year, _value(tb, code, year)), c["case_id"]
        assert all(ch["result"] in ("PASS", "REVIEW") for ch in c["remaining_sources_checked"])


def test_zero_in_target_year_not_used_to_break(out):
    """Năm 2024 khoản giảm trừ = 0 nên Doanh số = Doanh số thuần: phải bỏ Doanh số, không chỉ bỏ ô 0."""
    c = next(x for x in out["u_stress"] if x["variant"] == "cell" and x["base_question_id"] == "QA_P0003")
    removed = {r["item_code"] for r in c["context_removed"]["rows_removed"]}
    assert "is_doanh_so" in removed
    assert "is_cac_khoan_giam_tru" not in removed


def test_other_operand_kept_visible(out):
    c = next(x for x in out["u_stress"] if x["variant"] == "cell" and x["base_question_id"] == "QA_P0002")
    removed = {r["item_code"] for r in c["context_removed"]["rows_removed"]}
    other = {"bs_no_phai_tra", "bs_tong_cong_nguon_von"} - {c["target_cell"]["item_code"]}
    assert not (other & removed)


def test_year_cases_drop_whole_year(out):
    inputs = {r["question_id"]: r["visible_context"] for r in out["u_inputs"]}
    for c in out["u_stress"]:
        if c["variant"] != "year":
            continue
        y = c["context_removed"]["year"]
        assert c["context_removed"]["rows_removed"] == "ALL_ITEMS"
        assert y not in inputs[c["case_id"]]["years"]
        assert all(r["year"] != y for r in inputs[c["case_id"]]["rows"])


def test_deterministic(tables, golds):
    a = u.build(golds, list(tables.values()), seed=21)
    b = u.build(golds, list(tables.values()), seed=21)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_inputs_have_no_gold(out):
    for r in out["u_inputs"]:
        assert set(r) == {"question_id", "question_vi", "visible_context"}
        assert not GOLD_KEYS.search(json.dumps(r, ensure_ascii=False))


def test_main_writes_files(tmp_path, tables, golds):
    d = tmp_path / "data"
    u.write_jsonl(d / "gold" / "qa_gold.jsonl", golds)
    u.write_jsonl(d / "gold" / "pilot_tables.jsonl", list(tables.values()))
    assert u.main(["--data-dir", str(d), "--variants", "cell"]) == 0
    lines = (d / "gold" / "u_stress.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(golds)
    assert len((d / "inputs" / "u_inputs.jsonl").read_text(encoding="utf-8").splitlines()) == len(golds)
    assert json.loads((d / "gold" / "u_report.json").read_text(encoding="utf-8"))["n_u"] == len(golds)


def test_independent_of_pipeline():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any(m and m.startswith("src") for m in mods)


def test_wide_g2_tables(tables, golds):
    """Bảng G2 (#20) lưu ``values`` theo năm: kết quả phải giống bảng dạng dài."""
    def wide(tb):
        rows = {}
        for r in tb["rows"]:
            w = rows.setdefault(r["item_code"], {"item_code": r["item_code"], "item_name": r["item_name"],
                                                 "unit": r["unit"], "values": {}})
            w["values"][str(r["year"])] = r["value"]
        return {**tb, "rows": list(rows.values())}

    a = u.build(golds, list(tables.values()), seed=21)
    b = u.build(golds, [wide(t) for t in tables.values()], seed=21)
    assert a["u_stress"] == b["u_stress"]
    for x, y in zip(a["u_inputs"], b["u_inputs"]):  # cùng ô, thứ tự dòng có thể khác
        key = lambda r: (r["item_code"], r["year"])  # noqa: E731
        assert sorted(x["visible_context"]["rows"], key=key) == sorted(y["visible_context"]["rows"], key=key)
