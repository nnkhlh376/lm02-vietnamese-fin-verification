"""Unit test cho src/data/g2_gold.py (issue #20) trên FIXTURE GIẢ ĐỊNH, không phải số liệu thật."""

import ast
import csv
import json
import math
import re
from pathlib import Path

import pandas as pd
import pytest

from src.data import g2_gold as g2
from src.data import generate_gold_qa as gq
from tests.test_generate_gold_qa import BS, IS, _firm_rows

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "src" / "data" / "g2_gold.py"
GOLD_KEYS = re.compile(r"gold_|error_types|answer_unit|split|template_id|direction")


def _extra_rows(ticker, k):
    """Thêm dòng con để chạy đủ đẳng thức (dấu A: chi phí âm)."""
    rows = []
    for j, y in enumerate((2022, 2023, 2024, 2025)):
        rev = (400 + 50 * k + 30 * j) * 1e9
        gp, ni = rev * 0.25, rev * 0.1
        li = (300 + 10 * k + 20 * j) * 1e9
        eq = (200 + 5 * k + 15 * j) * 1e9
        vals = {
            "is_gia_von_hang_ban": gp - rev,
            "is_lai_lo_rong_truoc_thue": ni / 0.8,
            "is_chi_phi_thue_thu_nhap_doanh_nghiep": -(ni / 0.8 - ni),
            "bs_tai_san_ngan_han": (li + eq) * 0.4,
            "bs_tai_san_dai_han": (li + eq) * 0.6,
            "bs_no_ngan_han": li,
        }
        for code, v in vals.items():
            st = "income_statement" if code.startswith("is_") else "balance_sheet"
            rows.append({"ticker": ticker, "year": y, "exchange": "HSX", "statement": st, "item_code": code,
                         "item_name": code, "value": v, "source_file": f"HSX_{st}_Tong_Hop.xlsx",
                         "source_sheet": "s"})
    return rows


@pytest.fixture
def fixture_data():
    tickers = [f"FIX{c}" for c in "ABCDEFGH"]
    rows = []
    for k, t in enumerate(tickers):
        rows += _firm_rows(t, k)
        if t != "FIXH":  # FIXH thiếu dòng con → NOT_APPLICABLE
            rows += _extra_rows(t, k)
    df = pd.DataFrame(rows)
    df["parquet_file"] = "data/x.parquet"
    df["parquet_sha256"] = "0" * 64
    prof = [{"ticker": t, "statement": st, "pilot_candidate": True, "latest_3y_window": "2023-2025",
             "template_guess": "ordinary_or_unknown"}
            for t in tickers for st in ("balance_sheet", "income_statement", "cash_flow")]
    codes = {**BS, **IS, **{c: c for c in ("is_gia_von_hang_ban", "is_lai_lo_rong_truoc_thue",
                                           "is_chi_phi_thue_thu_nhap_doanh_nghiep", "bs_tai_san_ngan_han",
                                           "bs_tai_san_dai_han", "bs_no_ngan_han")}}
    unit = [{"item_code": c, "item_name": n, "unit_kind": "currency", "scale": "VND", "exceptions": None}
            for c, n in codes.items() if c != "is_eps"]
    unit.append({"item_code": "is_eps", "item_name": IS["is_eps"], "unit_kind": "per_share", "scale": "UNKNOWN",
                 "exceptions": "DICTIONARY_UNIT_CONFLICT"})
    return df, pd.DataFrame(prof), pd.DataFrame(unit)


@pytest.fixture
def out(fixture_data):
    return g2.build(*fixture_data, n_firms=8, qa_per_table=3, seed=10)


# ------------------------------------------------------------ độc lập với P1
def test_script_independent_of_p1():
    text = SCRIPT.read_text(encoding="utf-8")
    assert not re.search(r"question_spec|formula_registry|calculation|verifiers|proposed_verifier", text)
    tree = ast.parse(text)
    mods = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    mods += [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module]
    assert [m for m in mods if m.startswith("src")] == ["src.data"], mods


# ------------------------------------------------------------ QA
def test_counts_and_ids(out):
    r = out["report"]
    assert r["n_firms"] == 8 and r["n_tables"] == 16 and r["n_qa"] == 48
    ids = [q["question_id"] for q in out["qa_gold"]]
    assert ids[0] == "QA_G0001" and len(set(ids)) == 48
    assert all(q["qa_generation_version"] == g2.G2_VERSION and q["split"] == g2.G2_SPLIT for q in out["qa_gold"])


def test_three_distinct_templates_per_table(out):
    by_table: dict[str, list[str]] = {}
    for q in out["qa_gold"]:
        by_table.setdefault(q["table_id"], []).append(q["template_id"])
    assert all(len(v) == 3 and len(set(v)) == 3 for v in by_table.values())


def test_pilot_mode_unchanged(fixture_data):
    """qa_per_table=1 vẫn cho đúng 1 QA/bảng, mã QA_P, version pilot (tái lập PR #52)."""
    o = gq.generate(*fixture_data, n_firms=4, n_u=2, seed=10)
    assert [q["question_id"] for q in o["qa_gold"]] == [f"QA_P{i:04d}" for i in range(1, 9)]
    assert {q["qa_generation_version"] for q in o["qa_gold"]} == {gq.GENERATION_VERSION}
    assert {q["split"] for q in o["qa_gold"]} == {"pilot"}


def test_no_gold_in_inputs(out):
    for q in out["qa_inputs"]:
        assert not [k for k in _walk_keys(q) if GOLD_KEYS.search(k)]


def test_gold_answers_recomputed(out):
    tables = {tb["table_id"]: g2._legacy_table(tb) for tb in out["tables"]}
    for q in out["qa_gold"]:
        assert math.isclose(gq.eval_formula(q["gold_formula"], tables[q["table_id"]]), q["gold_answer"])


def _walk_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_keys(v)


# ------------------------------------------------------------ identity checks
def test_identity_pass_and_not_applicable(out):
    by = {tb["table_id"]: tb for tb in out["tables"]}
    a = by["FIXA_balance_sheet_2023_2025"]["identity_summary"]
    assert a == {"PASS": 12, "FAIL": 0, "NOT_APPLICABLE": 0}  # 4 đẳng thức × 3 năm
    h = {c["check_id"]: c["status"] for c in by["FIXH_balance_sheet_2023_2025"]["identity_checks"]}
    assert h["BS_ASSETS"] == "NOT_APPLICABLE" and h["BS_BALANCE"] == "PASS"
    i = by["FIXA_income_statement_2023_2025"]["identity_summary"]
    assert i["FAIL"] == 0 and i["PASS"] == 6  # IS_GROSS, IS_PAT; IS_OPER/IS_PBT thiếu dòng → N/A


def test_identity_fail_detected(fixture_data):
    df = fixture_data[0].copy()
    m = (df.ticker == "FIXA") & (df.item_code == "bs_tai_san_ngan_han") & (df.year == 2024)
    df.loc[m, "value"] += 5e9
    checks = g2.identity_checks(df, "FIXA", "balance_sheet")
    fails = [(c["check_id"], c["year"]) for c in checks if c["status"] == "FAIL"]
    assert fails == [("BS_ASSETS", 2024)]


# ------------------------------------------------------------ phiếu kiểm PDF
def test_spot_cells_cover_all_evidence(out):
    """≥3 ô/bảng và mọi ô bằng chứng đều có trong phiếu (TEST cần 100%, kế hoạch v7 mục 3.1)."""
    per: dict[str, list[dict]] = {}
    for r in out["todo"]:
        per.setdefault(r["table_id"], []).append(r)
    assert set(per) == {tb["table_id"] for tb in out["tables"]}
    assert all(len(v) >= 3 for v in per.values())
    cells = {(r["table_id"], r["item_code"], r["year"]) for r in out["todo"]}
    for q in out["qa_gold"]:
        for e in q["gold_evidence_ids"]:
            assert (q["table_id"], e["item_code"], e["year"]) in cells


def test_evidence_beyond_five_is_appended():
    """Bảng dùng 6 ô bằng chứng: 5 ô đầu giữ thứ tự cũ, ô thứ 6 nối vào cuối."""
    tb = {"table_id": "T", "statement": "balance_sheet", "years": [2023, 2024, 2025],
          "rows": [{"item_code": c, "year": y} for c in ("a", "b", "c") for y in (2023, 2024, 2025)]}
    qa = [{"table_id": "T", "gold_evidence_ids": [{"item_code": c, "year": y} for c, y in pair]}
          for pair in ((("a", 2023), ("a", 2024)), (("b", 2023), ("b", 2025)), (("c", 2024), ("c", 2025)))]
    cells = g2.pick_spot_cells(tb, qa)
    assert cells == [("a", 2023), ("a", 2024), ("b", 2023), ("b", 2025), ("c", 2024), ("c", 2025)]


@pytest.mark.parametrize("s,v", [("1.234.567", 1234567), ("(1.234)", -1234), ("1,234,567", 1234567),
                                 ("1.250", 1250),  # số tiền: phân cách nghìn, không phải 1,25
                                 ("12,5", 12.5), ("-7 000", -7000), ("3.5", 3.5)])
def test_parse_number(s, v):
    assert g2.parse_number(s) == v


def _fill(todo, **over):
    rows = []
    for r in todo:
        v = float(r["value_A_vnd"])
        rows.append({**r, "pdf_value_as_printed": f"{v / 1e6:,.0f}".replace(",", "."), "pdf_unit": "triệu",
                     "scope": "consolidated", "fiscal_year_end": f"31/12/{r['year']}", "pdf_url": "https://x/y.pdf",
                     "page": "5", "checked_by": "Nhân", "resolution": "", "note": "", **over.get(r["check_id"], {})})
    return rows


def test_apply_all_match(out):
    res = g2.apply_pdf(out["tables"], out["qa_gold"], out["qa_inputs"], _fill(out["todo"]))
    s = res["summary"]
    assert s["problems"] == [] and s["n_tables_kept"] == 16 and s["n_tables_pdf_spot_checked"] == 16
    assert s["n_qa_kept"] == 48 and s["cell_status"] == {"MATCH": len(out["todo"])}
    assert {tb["scope"] for tb in res["tables"]} == {"consolidated"}
    assert all(q["scope"] == "consolidated" for q in res["qa_gold"])
    assert set(s["qa_verification_levels"]) <= {"PDF_VERIFIED_EVIDENCE", "PDF_SPOT_CHECKED"}
    assert all(q["visible_context"]["scope"] == "consolidated" for q in res["qa_inputs"])
    # không đổi đầu vào gốc
    assert out["tables"][0]["sample_pdf_checks"] == []


def test_apply_scope_written_lowercase(out):
    """Phiếu ghi chữ hoa vẫn nhận, nhưng ghi ra chữ thường như question_spec_schema / P1."""
    schema = json.loads((ROOT / "schemas" / "question_spec_schema.json").read_text(encoding="utf-8"))
    assert {"consolidated", "separate"} <= set(json.dumps(schema).replace('"', " ").split())
    for sheet_scope, expected in (("CONSOLIDATED", "consolidated"), ("Separate", "separate")):
        rows = _fill(out["todo"])
        for r in rows:
            r["scope"] = sheet_scope
        res = g2.apply_pdf(out["tables"], out["qa_gold"], out["qa_inputs"], rows)
        assert res["summary"]["problems"] == []
        assert {tb["scope"] for tb in res["tables"]} == {expected}
        assert {q["scope"] for q in res["qa_gold"]} == {expected}
        assert {q["visible_context"]["scope"] for q in res["qa_inputs"]} == {expected}
        assert {c["scope"] for tb in res["tables"] for c in tb["sample_pdf_checks"]} == {expected}


def test_apply_unexplained_mismatch_excludes_table(out):
    r0 = out["todo"][0]
    res = g2.apply_pdf(out["tables"], out["qa_gold"], out["qa_inputs"],
                       _fill(out["todo"], **{r0["check_id"]: {"pdf_value_as_printed": "1", "pdf_unit": "VND"}}))
    s = res["summary"]
    assert s["excluded_tables"] == {r0["table_id"]: f"PDF_MISMATCH:{r0['check_id']}"}
    assert s["n_qa_kept"] == 45 and {d["table_id"] for d in res["dropped"]} == {r0["table_id"]}
    assert all(q["visible_context"]["table_id"] != r0["table_id"] for q in res["qa_inputs"])


def test_apply_fix_from_pdf_recomputes(out):
    r0 = out["todo"][0]
    new_v = float(r0["value_A_vnd"]) * 1.1
    fix = {"pdf_value_as_printed": f"{new_v:.0f}", "pdf_unit": "VND", "resolution": "FIX_FROM_PDF",
           "note": "A lệch BCTC kiểm toán"}
    res = g2.apply_pdf(out["tables"], out["qa_gold"], out["qa_inputs"], _fill(out["todo"], **{r0["check_id"]: fix}))
    tb = next(t for t in res["tables"] if t["table_id"] == r0["table_id"])
    assert tb["status"] == "KEEP" and len(tb["corrections"]) == 1
    changed = [q for q in res["qa_gold"] if "gold_answer_before_fix" in q]
    assert changed and all(q["table_id"] == r0["table_id"] for q in changed)
    legacy = g2._legacy_table(tb)
    for q in changed:
        assert math.isclose(gq.eval_formula(q["gold_formula"], legacy), q["gold_answer"])
    # input nhìn thấy dùng giá trị đã sửa
    qi = next(q for q in res["qa_inputs"] if q["question_id"] == changed[0]["question_id"])
    cell = next(c for c in qi["visible_context"]["rows"]
                if c["item_code"] == r0["item_code"] and c["year"] == int(r0["year"]))
    assert math.isclose(cell["value"], new_v)


def test_apply_bad_input_reported(out):
    r0 = out["todo"][0]
    res = g2.apply_pdf(out["tables"], out["qa_gold"], out["qa_inputs"],
                       _fill(out["todo"], **{r0["check_id"]: {"pdf_unit": "cân", "page": ""}}))
    assert len(res["summary"]["problems"]) == 1


def test_apply_partial_keeps_source_a_level(out):
    rows = _fill(out["todo"])
    for r in rows[2:]:
        r["pdf_value_as_printed"] = ""  # chưa kiểm
    res = g2.apply_pdf(out["tables"], out["qa_gold"], out["qa_inputs"], rows)
    assert res["summary"]["n_tables_pdf_spot_checked"] == 0
    assert res["summary"]["n_qa_kept"] == 48


def test_apply_fiscal_year_change_excluded(out):
    r0, r1 = out["todo"][0], out["todo"][1]
    assert r0["table_id"] == r1["table_id"] and r0["year"] != r1["year"]
    res = g2.apply_pdf(out["tables"], out["qa_gold"], out["qa_inputs"],
                       _fill(out["todo"], **{r0["check_id"]: {"fiscal_year_end": f"30/09/{r0['year']}"}}))
    assert res["summary"]["excluded_tables"][r0["table_id"]] == "FISCAL_YEAR_END_CHANGES"


# ------------------------------------------------------------ đầu-cuối
def test_main_build_then_apply(tmp_path, fixture_data):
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
    common = ["--parquet-dir", str(snap), "--audit-dir", str(audit), "--data-dir", str(data), "--n-firms", "4",
              "--splits", "none"]
    assert g2.main(["build", *common]) == 0
    gold = data / "gold" / "g2"
    assert len((gold / "qa_gold.jsonl").read_text(encoding="utf-8").splitlines()) == 24
    assert "gold_" not in (data / "inputs" / "g2" / "qa_inputs.jsonl").read_text(encoding="utf-8")
    with open(gold / "pdf_spotcheck_todo.csv", encoding="utf-8-sig") as fh:
        todo = list(csv.DictReader(fh))
    assert list(todo[0]) == g2.TODO_COLUMNS
    done = tmp_path / "done.csv"
    g2.write_csv(done, _fill(todo), g2.TODO_COLUMNS)
    bad = tmp_path / "bad.csv"
    g2.write_csv(bad, _fill(todo, **{todo[0]["check_id"]: {"pdf_unit": "cân"}}), g2.TODO_COLUMNS)
    before = (gold / "qa_gold.jsonl").read_text(encoding="utf-8")
    assert g2.main(["apply-pdf", "--checks", str(bad), *common]) == 1
    assert not (gold / "pdf_spotcheck_report.json").exists()  # phiếu sai: không ghi gì
    assert (gold / "qa_gold.jsonl").read_text(encoding="utf-8") == before
    for _ in range(2):  # chạy lại vẫn cùng kết quả
        assert g2.main(["apply-pdf", "--checks", str(done), *common]) == 0
        rep = json.loads((gold / "pdf_spotcheck_report.json").read_text(encoding="utf-8"))
        assert rep["n_qa_kept"] == 24 and rep["n_tables_pdf_spot_checked"] == 8


# ------------------------------------------------------------ split DEV/TEST theo mã
def test_split_file_is_by_ticker_and_dev_is_pilot():
    spec = json.loads((ROOT / "data" / "splits" / "g2_ticker_split.json").read_text(encoding="utf-8"))
    by = g2.load_split(ROOT / "data" / "splits" / "g2_ticker_split.json")
    assert len(by) == len(spec["DEV"]) + len(spec["TEST"]) == spec["n_firms"]
    pilot = json.loads((ROOT / "data" / "gold" / "pilot_report.json").read_text(encoding="utf-8"))["tickers"]
    assert set(pilot) <= set(spec["DEV"])  # 10 DN pilot luôn ở DEV
    assert not set(spec["excluded_before_split"]) & set(by)


def test_load_split_rejects_ticker_in_both(tmp_path):
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"DEV": ["A", "B"], "TEST": ["B"]}), encoding="utf-8")
    with pytest.raises(ValueError, match="B"):
        g2.load_split(f)


def test_build_assigns_split_by_ticker(fixture_data):
    tickers = [f"FIX{c}" for c in "ABCDEFGH"]
    by = {t: ("DEV" if i % 2 else "TEST") for i, t in enumerate(tickers)}
    o = g2.build(*fixture_data, n_firms=8, split_by_ticker=by)
    assert all(q["split"] == by[q["company"]] for q in o["qa_gold"])
    assert all(tb["split"] == by[tb["ticker"]] for tb in o["tables"])
    sc = o["report"]["split_counts"]
    assert sc["DEV"]["total"] == sc["TEST"]["total"] == 24
    assert sum(v for k, v in sc["DEV"].items() if k != "total") == 24
    # không mã nào ở hai split
    dev = {q["company"] for q in o["qa_gold"] if q["split"] == "DEV"}
    assert not dev & {q["company"] for q in o["qa_gold"] if q["split"] == "TEST"}
    res = g2.apply_pdf(o["tables"], o["qa_gold"], o["qa_inputs"], _fill(o["todo"]))
    assert res["summary"]["split_counts"] == sc
    assert not [k for q in res["qa_inputs"] for k in _walk_keys(q) if k == "split"]


def test_build_rejects_missing_ticker_in_split(fixture_data):
    with pytest.raises(ValueError, match="thiếu mã"):
        g2.build(*fixture_data, n_firms=8, split_by_ticker={"FIXA": "DEV"})


def test_main_missing_split_file_stops(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        g2.main(["build", "--parquet-dir", str(tmp_path), "--splits", str(tmp_path / "missing.json")])
    assert e.value.code == 2 and "Không thấy file split" in capsys.readouterr().err


def test_default_split_file_is_repo_relative():
    assert g2.SPLIT_FILE.is_absolute() and g2.SPLIT_FILE.is_file()


def test_assign_split_checks_qa_companies(fixture_data):
    o = g2.build(*fixture_data, n_firms=8)
    by = {tb["ticker"]: "DEV" for tb in o["tables"]}
    o["qa_gold"][0] = {**o["qa_gold"][0], "company": "LACK"}
    with pytest.raises(ValueError, match="LACK"):
        g2.assign_split(o["tables"], o["qa_gold"], by)


def test_test_tickers_are_not_pilot():
    """TEST là 10 DN G2 ngoài pilot. Đủ 20 mã G2 chỉ kiểm được trên dữ liệu thật: build dừng nếu thiếu mã."""
    spec = json.loads(g2.SPLIT_FILE.read_text(encoding="utf-8"))
    pilot = json.loads((ROOT / "data" / "gold" / "pilot_report.json").read_text(encoding="utf-8"))["tickers"]
    assert len(set(spec["TEST"])) >= 10 and not set(spec["TEST"]) & set(pilot)


@pytest.mark.parametrize("spec,msg", [
    ({"DEV": ["A"], "TEST": ["B"], "VAL": ["C"]}, "khóa lạ"),
    ({"dev": ["A"], "TEST": ["B"]}, "khóa lạ"),
    ({"DEV": ["A"]}, "thiếu khóa TEST"),
    ({"DEV": ["A", "A"], "TEST": ["B"]}, "ghi hai lần trong DEV"),
])
def test_load_split_strict(tmp_path, spec, msg):
    f = tmp_path / "s.json"
    f.write_text(json.dumps(spec), encoding="utf-8")
    with pytest.raises(ValueError, match=msg):
        g2.load_split(f)


def test_assign_split_rejects_extra_ticker(fixture_data):
    o = g2.build(*fixture_data, n_firms=8)
    by = {tb["ticker"]: "DEV" for tb in o["tables"]} | {"EXTRA": "TEST"}
    with pytest.raises(ValueError, match="thừa mã"):
        g2.assign_split(o["tables"], o["qa_gold"], by)


def test_split_inputs_per_split_files(tmp_path, fixture_data):
    tickers = [f"FIX{c}" for c in "ABCDEFGH"]
    by = {t: ("DEV" if i % 2 else "TEST") for i, t in enumerate(tickers)}
    o = g2.build(*fixture_data, n_firms=8, split_by_ticker=by)
    path = tmp_path / "qa_inputs.jsonl"
    counts = g2.write_split_inputs(path, o["qa_inputs"], o["qa_gold"])
    assert counts == {"DEV": 24, "TEST": 24}
    dev = g2.read_jsonl(tmp_path / "qa_inputs_dev.jsonl")
    gold = {q["question_id"]: q for q in o["qa_gold"]}
    assert all(gold[q["question_id"]]["split"] == "DEV" for q in dev)
    assert "split" not in (tmp_path / "qa_inputs_dev.jsonl").read_text(encoding="utf-8")
    # U: khóa case_id
    u_gold = [{"case_id": "U1", "split": "TEST"}, {"case_id": "U2", "split": "DEV"}]
    u_in = [{"question_id": "U1"}, {"question_id": "U2"}]
    assert g2.write_split_inputs(tmp_path / "u_inputs.jsonl", u_in, u_gold) == {"TEST": 1, "DEV": 1}


def test_report_has_no_unassigned_split_field(fixture_data):
    o = g2.build(*fixture_data, n_firms=8)
    assert "split" not in o["report"]


def test_exclude_ticker_keeps_earlier_firms_and_pulls_next(fixture_data):
    base = g2.build(*fixture_data, n_firms=4)
    order = []
    for q in base["qa_gold"]:
        if q["company"] not in order:
            order.append(q["company"])
    ex = g2.build(*fixture_data, n_firms=4, exclude_tickers=(order[2],))
    ex_order = []
    for q in ex["qa_gold"]:
        if q["company"] not in ex_order:
            ex_order.append(q["company"])
    assert ex_order[:2] == order[:2] and order[2] not in ex_order and len(ex_order) == 4
    n_keep = sum(q["company"] in order[:2] for q in base["qa_gold"])
    assert ex["qa_gold"][:n_keep] == base["qa_gold"][:n_keep]  # cùng question_id, cùng nội dung


def test_split_meta(tmp_path):
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"DEV": ["A"], "TEST": ["B"], "n_firms": 2,
                             "excluded_before_split": {"C": "đổi phạm vi"}}), encoding="utf-8")
    assert g2.load_split_meta(f) == {"n_firms": 2, "excluded": {"C": "đổi phạm vi"}}
    f.write_text(json.dumps({"DEV": ["A"], "TEST": ["B"], "excluded_before_split": {"A": "x"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="vừa bị loại"):
        g2.load_split_meta(f)
