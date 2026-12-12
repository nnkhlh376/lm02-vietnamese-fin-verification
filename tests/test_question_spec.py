"""Tests for src/verifiers/question_spec.py (issue #7), one group per question form.

Contract: docs/FORMULA_POLICY.md v1.1 sections 2.1, 2.2, 2.3, 3 and
schemas/question_spec_schema.json v1.1. Table metadata below uses source A item names;
cell values are hypothetical (the parser ignores values).
"""

import copy
import inspect
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from src.verifiers.question_spec import (
    GoldLeakError,
    InputError,
    build_spec,
    main,
    parse_question,
)

SCHEMA = json.loads((Path(__file__).parents[1] / "schemas" / "question_spec_schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)

ITEMS = [
    ("is_doanh_so", "Doanh số"),
    ("is_doanh_so_thuan", "Doanh số thuần"),
    ("is_gia_von_hang_ban", "Giá vốn hàng bán"),
    ("is_lai_gop", "Lãi gộp"),
    ("is_lai_lo_thuan_sau_thue", "Lãi/(lỗ) thuần sau thuế"),
    ("is_loi_nhuan_cua_co_dong_cua_cong_ty_me", "Lợi nhuận của Cổ đông của Công ty mẹ"),
    ("bs_tong_tai_san", "TỔNG TÀI SẢN"),
    ("bs_hang_ton_kho", "Hàng tồn kho"),
    ("bs_no_phai_tra", "NỢ PHẢI TRẢ"),
    ("bs_von_chu_so_huu_4d280b22", "VỐN CHỦ SỞ HỮU"),
    ("bs_tong_cong_nguon_von", "TỔNG CỘNG NGUỒN VỐN"),
    ("bs_co_phieu_quy_48ebf932", "Cổ phiếu Quỹ"),
]


def ctx(scope="UNKNOWN", ticker="CAP"):
    return {
        "table_id": f"{ticker}_2023_2025",
        "ticker": ticker,
        "statement": "income_statement",
        "scope": scope,
        "period_type": "annual",
        "years": [2023, 2024, 2025],
        "rows": [
            {"item_code": c, "item_name": n, "year": y, "value": 1.0, "unit": "VND"}
            for c, n in ITEMS
            for y in (2023, 2024, 2025)
        ],
    }


def parse(question, **kw):
    spec, reasons = build_spec("Q_TEST", question, ctx(**kw))
    errors = [e.message for e in VALIDATOR.iter_errors(spec)]
    assert not errors, errors  # every spec, whatever its status, follows schema v1.1
    return spec, reasons


def operands(spec):
    return {(o["role"], o["item"]["item_code"], o["period"]["year"]) for o in spec["operand_requirements"]}


# ----------------------------------------------------------------------------- growth


@pytest.mark.parametrize(
    "question, base, compare, direction",
    [
        ("Doanh thu thuần năm 2025 của CAP tăng bao nhiêu phần trăm so với năm 2024?", 2024, 2025, "increase"),
        ("So với năm 2024, doanh thu thuần năm 2025 tăng bao nhiêu %?", 2024, 2025, "increase"),
        ("Doanh thu thuần năm 2025 giảm bao nhiêu % so với năm 2023?", 2023, 2025, "decrease"),
        ("Từ năm 2023 đến năm 2025, doanh thu thuần tăng trưởng bao nhiêu %?", 2023, 2025, "none"),
        ("doanh thu thuan nam 2025 tang bao nhieu phan tram so voi nam 2024", 2024, 2025, "increase"),
    ],
    ids=["so_voi_after", "so_voi_first", "decrease", "tu_den", "no_diacritics"],
)
def test_growth(question, base, compare, direction):
    spec, _ = parse(question)
    assert spec["status"] == "OK" and spec["operation"] == "growth"
    assert operands(spec) == {("base", "is_doanh_so_thuan", base), ("compare", "is_doanh_so_thuan", compare)}
    assert spec["output_unit"] == "percent" and spec["direction"] == direction


# ----------------------------------------------------------------------------- difference


@pytest.mark.parametrize(
    "question, base, compare, scale, direction",
    [
        ("Tổng tài sản năm 2025 của CAP tăng bao nhiêu tỷ đồng so với năm 2023?", 2023, 2025, "billion", "increase"),
        ("Tổng tài sản năm 2025 giảm bao nhiêu triệu đồng so với năm 2024?", 2024, 2025, "million", "decrease"),
        ("Tổng tài sản năm 2025 tăng bao nhiêu tỷ đồng so với năm trước?", 2024, 2025, "billion", "increase"),
        ("Chênh lệch tổng tài sản năm 2025 so với năm 2024 là bao nhiêu đồng?", 2024, 2025, "unit", "none"),
    ],
    ids=["billion", "million_decrease", "nam_truoc", "chenh_lech"],
)
def test_difference(question, base, compare, scale, direction):
    spec, _ = parse(question)
    assert spec["status"] == "OK" and spec["operation"] == "difference"
    assert operands(spec) == {("base", "bs_tong_tai_san", base), ("compare", "bs_tong_tai_san", compare)}
    assert spec["output_unit"] == "VND" and spec["requested_scale"] == scale and spec["direction"] == direction


# ----------------------------------------------------------------------------- lookup


@pytest.mark.parametrize(
    "question, code, year, scale",
    [
        ("Tổng tài sản của CAP năm 2025 là bao nhiêu tỷ đồng?", "bs_tong_tai_san", 2025, "billion"),
        ("Doanh thu thuần của CAP năm 2023 đạt bao nhiêu đồng?", "is_doanh_so_thuan", 2023, "unit"),
        ("Lợi nhuận sau thuế của cổ đông công ty mẹ năm 2024 là bao nhiêu?", "is_loi_nhuan_cua_co_dong_cua_cong_ty_me", 2024, None),
        ("Cổ phiếu quỹ năm 2025 là bao nhiêu đồng?", "bs_co_phieu_quy_48ebf932", 2025, "unit"),  # quỹ is not quý
    ],
    ids=["billion", "dat_dong", "parent_profit_longest_match", "co_phieu_quy"],
)
def test_lookup(question, code, year, scale):
    spec, _ = parse(question)
    assert spec["status"] == "OK" and spec["operation"] == "lookup"
    assert operands(spec) == {("value", code, year)}
    assert spec["output_unit"] == "VND" and spec["requested_scale"] == scale and spec["direction"] == "none"


# ----------------------------------------------------------------------------- share_margin (registry 2.2)


@pytest.mark.parametrize(
    "question, part, whole, year",
    [
        ("Nợ phải trả chiếm bao nhiêu phần trăm tổng nguồn vốn của CAP năm 2024?", "bs_no_phai_tra", "bs_tong_cong_nguon_von", 2024),
        ("Vốn chủ sở hữu chiếm bao nhiêu % tổng nguồn vốn năm 2023?", "bs_von_chu_so_huu_4d280b22", "bs_tong_cong_nguon_von", 2023),
        ("Biên lợi nhuận gộp năm 2024 của CAP là bao nhiêu phần trăm?", "is_lai_gop", "is_doanh_so_thuan", 2024),
        ("Biên lợi nhuận sau thuế năm 2025 là bao nhiêu %?", "is_lai_lo_thuan_sau_thue", "is_doanh_so_thuan", 2025),
        ("Tỷ trọng hàng tồn kho trong tổng tài sản năm 2025 là bao nhiêu %?", "bs_hang_ton_kho", "bs_tong_tai_san", 2025),
    ],
    ids=["liabilities", "equity", "gross_margin", "net_margin", "ty_trong_assets"],
)
def test_share_margin(question, part, whole, year):
    spec, _ = parse(question)
    assert spec["status"] == "OK" and spec["operation"] == "share_margin"
    assert operands(spec) == {("part", part, year), ("whole", whole, year)}
    assert spec["output_unit"] == "percent"


# ----------------------------------------------------------------------------- UNKNOWN: do not guess


@pytest.mark.parametrize(
    "question, field",
    [
        ("Chênh lệch doanh thu thuần giữa năm 2024 và năm 2025 là bao nhiêu tỷ đồng?", "period"),  # no direction
        ("Tổng tài sản của CAP là bao nhiêu tỷ đồng?", "period"),  # no year
        ("Tổng tài sản năm 2024 và 2025 là bao nhiêu?", "period"),  # lookup with two years
        ("Doanh thu năm 2025 là bao nhiêu tỷ đồng?", "item"),  # "doanh thu" alone: gross or net?
        ("Biên lợi nhuận năm 2025 là bao nhiêu %?", "item"),  # margin type not named
        ("Tổng tài sản và nợ phải trả năm 2025 là bao nhiêu?", "item"),  # two items
        ("Doanh thu thuần năm 2025 của CAP?", "operation"),
        ("Tổng tài sản của FRT năm 2025 là bao nhiêu tỷ đồng?", "company"),  # table is CAP
        ("Tổng tài sản năm 2025 là bao nhiêu phần trăm?", "output_unit"),
    ],
    ids=["no_direction", "no_year", "lookup_two_years", "doanh_thu_alone", "margin_unnamed", "two_items", "no_operation", "other_company", "lookup_percent"],
)
def test_unknown_instead_of_guessing(question, field):
    spec, reasons = parse(question)
    assert spec["status"] == "UNKNOWN"
    assert field in spec["unknown_fields"]
    assert reasons, "every UNKNOWN comes with a reason"


def test_unknown_period_writes_unknown_years():
    spec, _ = parse("Chênh lệch doanh thu thuần giữa năm 2024 và năm 2025 là bao nhiêu tỷ đồng?")
    assert {o["period"]["year"] for o in spec["operand_requirements"]} == {"UNKNOWN"}


# ----------------------------------------------------------------------------- OUT_OF_SCOPE (2.3)


@pytest.mark.parametrize(
    "question",
    [
        "ROE năm 2025 của CAP là bao nhiêu %?",
        "Doanh thu thuần tăng trưởng kép bao nhiêu % từ năm 2023 đến năm 2025?",
        "Doanh thu thuần bình quân giai đoạn 2023-2025 là bao nhiêu?",
        "Doanh thu thuần quý 3 năm 2025 là bao nhiêu tỷ đồng?",
        "Biên lợi nhuận gộp năm 2025 tăng bao nhiêu so với năm 2024?",  # change of a ratio
        "Doanh thu thuần năm 2025 của CAP và FRT chênh lệch bao nhiêu?",  # two companies
        "Giá vốn hàng bán chiếm bao nhiêu % tổng nguồn vốn năm 2025?",  # pair not in registry
        "Biên lợi nhuận trước thuế năm 2025 là bao nhiêu %?",  # excluded from registry v1.0
        "Doanh thu thuần hợp nhất và báo cáo riêng năm 2025 chênh lệch bao nhiêu?",
        "EPS năm 2025 của CAP là bao nhiêu đồng?",  # pilot: per-share out until D4
        "Lãi cơ bản trên cổ phiếu năm 2025 tăng bao nhiêu so với năm 2024?",
        "EBIT năm 2025 là bao nhiêu tỷ đồng?",
        "EBITDA năm 2025 tăng bao nhiêu phần trăm so với năm 2024?",
    ],
    ids=["roe", "cagr", "binh_quan", "quarter", "ratio_change", "two_companies", "pair_not_in_registry", "pretax_margin", "separate_vs_consolidated", "eps", "eps_by_name", "ebit", "ebitda"],
)
def test_out_of_scope(question):
    spec, reasons = parse(question)
    assert spec["status"] == "OUT_OF_SCOPE"
    assert any(r.startswith("out of scope") for r in reasons)


def test_per_share_item_is_out_of_scope_even_without_keyword():
    # an EPS line found through the table (code contains "eps"), not through a keyword
    c = ctx()
    c["rows"] += [{"item_code": "is_eps_co_ban", "item_name": "Lãi cơ bản", "year": y, "value": 1.0, "unit": "VND_per_share"}
                  for y in (2023, 2024, 2025)]
    spec, reasons = build_spec("Q_TEST", "Lãi cơ bản năm 2025 là bao nhiêu đồng?", c)
    assert spec["status"] == "OUT_OF_SCOPE", reasons
    assert not list(VALIDATOR.iter_errors(spec))


@pytest.mark.parametrize(
    "question",
    [
        "Doanh thu thuần năm 2025 tăng bao nhiêu phần trăm so với năm 2024?",
        "Doanh thu thuần năm 2025 tăng bao nhiêu tỷ đồng so với năm 2024?",
        "Biên lợi nhuận gộp năm 2025 là bao nhiêu %?",
        "Hàng tồn kho chiếm bao nhiêu % tổng tài sản năm 2025?",
    ],
)
def test_ok_spec_cross_operand_invariants(question):
    # FORMULA_POLICY 3: JSON Schema cannot compare array items, so the parser guarantees these
    spec, _ = parse(question)
    assert spec["status"] == "OK"
    ops = {o["role"]: o for o in spec["operand_requirements"]}
    if spec["operation"] in ("difference", "growth"):
        assert ops["base"]["item"] == ops["compare"]["item"]
        assert ops["base"]["period"]["year"] != ops["compare"]["period"]["year"]
    else:
        assert ops["part"]["period"]["year"] == ops["whole"]["period"]["year"]


def test_same_year_twice_is_unknown_not_ok():
    spec, _ = parse("Doanh thu thuần năm 2025 tăng bao nhiêu so với năm 2025?")
    assert spec["status"] == "UNKNOWN"


# ----------------------------------------------------------------------------- scope


def test_scope_from_question_then_table():
    q = "Tổng tài sản năm 2025 là bao nhiêu tỷ đồng?"
    assert parse(q)[0]["scope"] == "UNKNOWN"  # source A: SCOPE_UNVERIFIED later, not a parser UNKNOWN
    assert parse(q)[0]["status"] == "OK"
    assert parse(q, scope="consolidated")[0]["scope"] == "consolidated"
    assert parse("Tổng tài sản hợp nhất năm 2025 là bao nhiêu tỷ đồng?")[0]["scope"] == "consolidated"
    assert parse("Theo báo cáo riêng, tổng tài sản năm 2025 là bao nhiêu tỷ đồng?")[0]["scope"] == "separate"


def test_item_missing_from_table_keeps_alias_name_and_null_code():
    context = ctx()
    context["rows"] = [r for r in context["rows"] if r["item_code"] != "bs_tong_tai_san"]
    spec, _ = build_spec("Q", "Tổng tài sản năm 2025 là bao nhiêu tỷ đồng?", context)
    assert spec["status"] == "OK"  # missing cell is MISSING_EVIDENCE for the Evidence check, not a spec problem
    assert spec["operand_requirements"][0]["item"] == {"item_name_vi": "Tổng tài sản", "item_code": None}


# ----------------------------------------------------------------------------- isolation


# ----------------------------------------------------------------------------- review regressions (PR review, 12/12)


@pytest.mark.parametrize(
    "question, base, compare",
    [
        ("Tỷ lệ tăng doanh thu thuần năm 2025 so với năm 2024 là bao nhiêu?", 2024, 2025),
        ("Tỷ lệ tăng trưởng doanh thu thuần năm 2025 so với năm 2024 là bao nhiêu %?", 2024, 2025),
        ("Tỷ lệ giảm doanh thu thuần năm 2025 so với năm 2023 là bao nhiêu %?", 2023, 2025),
    ],
    ids=["ty_le_tang", "ty_le_tang_truong", "ty_le_giam"],
)
def test_review4_ty_le_tang_is_growth_not_share(question, base, compare):
    spec, _ = parse(question)
    assert spec["status"] == "OK" and spec["operation"] == "growth"
    assert operands(spec) == {("base", "is_doanh_so_thuan", base), ("compare", "is_doanh_so_thuan", compare)}
    assert spec["output_unit"] == "percent"


def test_review4_growth_of_a_ratio_is_still_out_of_scope():
    spec, _ = parse("Tỷ lệ tăng biên lợi nhuận gộp năm 2025 so với năm 2024 là bao nhiêu?")
    assert spec["status"] == "OUT_OF_SCOPE"


@pytest.mark.parametrize(
    "question",
    [
        "Nợ phải trả chiếm bao nhiêu % tổng tài sản năm 2025?",  # liability, not an asset line
        "Vốn chủ sở hữu chiếm bao nhiêu % tổng tài sản năm 2025?",
        "Tổng cộng nguồn vốn chiếm bao nhiêu % tổng tài sản năm 2025?",  # a total
        "Cổ phiếu quỹ chiếm bao nhiêu % tổng tài sản năm 2025?",  # bs_ code, equity side
    ],
)
def test_review3_share_of_total_assets_needs_an_asset_line(question):
    spec, _ = parse(question)
    assert spec["status"] == "OUT_OF_SCOPE"


def test_review1_item_missing_from_table_is_noted_not_unknown():
    # FORMULA_POLICY 6: a required cell absent from the visible table is MISSING_EVIDENCE (Evidence
    # check), not SPEC_UNKNOWN. The parser keeps status OK and leaves a trace note.
    context = ctx()
    context["rows"] = [r for r in context["rows"] if r["item_code"] != "bs_tong_tai_san"]
    spec, reasons = build_spec("Q", "Tổng tài sản năm 2025 là bao nhiêu tỷ đồng?", context)
    assert spec["status"] == "OK" and spec["operand_requirements"][0]["item"]["item_code"] is None
    assert any(r.startswith("note:") and "not in visible table" in r for r in reasons)


def test_review2_unknown_table_scope_is_scope_unverified_not_spec_unknown():
    # FORMULA_POLICY 5 (v1.1): scope UNKNOWN in source A without a scope in the question -> flag
    # SCOPE_UNVERIFIED downstream; SPEC_UNKNOWN here would make every source-A question ABSTAIN.
    spec, reasons = parse("Tổng tài sản năm 2025 là bao nhiêu tỷ đồng?")
    assert spec["status"] == "OK" and spec["scope"] == "UNKNOWN" and spec["unknown_fields"] == []
    assert any("SCOPE_UNVERIFIED" in r for r in reasons)


def test_review5_year_missing_from_table_is_noted_for_the_u_set():
    # U stress cases remove a year: the spec must still name it so the Evidence check can return
    # MISSING_EVIDENCE (the U gold reason), not SPEC_UNKNOWN.
    context = ctx()
    context["rows"] = [r for r in context["rows"] if r["year"] != 2024]
    context["years"] = [2023, 2025]
    spec, reasons = build_spec("Q", "Doanh thu thuần năm 2025 tăng bao nhiêu % so với năm 2024?", context)
    assert spec["status"] == "OK" and ("base", "is_doanh_so_thuan", 2024) in operands(spec)
    assert any("year 2024 not in visible table" in r for r in reasons)


def test_review5_non_annual_table_is_noted():
    context = ctx()
    context["period_type"] = "quarterly"
    _, reasons = build_spec("Q", "Tổng tài sản năm 2025 là bao nhiêu tỷ đồng?", context)
    assert any("period_type" in r for r in reasons)


def test_signature_takes_no_candidate_or_gold():
    for fn in (build_spec, parse_question):
        assert list(inspect.signature(fn).parameters) == ["question_id", "question_vi", "visible_context"]


def test_cell_values_do_not_change_the_spec():
    q = "Doanh thu thuần năm 2025 tăng bao nhiêu % so với năm 2024?"
    other = ctx()
    for r in other["rows"]:
        r["value"] = 123456.0
    assert build_spec("Q", q, ctx())[0] == build_spec("Q", q, other)[0]


def test_gold_in_context_is_rejected():
    context = ctx()
    context["rows"][0]["gold_role"] = "base"
    with pytest.raises(GoldLeakError):
        build_spec("Q", "Tổng tài sản năm 2025 là bao nhiêu?", context)


def test_unexpected_context_key_is_rejected():
    context = copy.deepcopy(ctx())
    context["candidate"] = {"parsed_answer": 1}
    with pytest.raises(InputError):
        build_spec("Q", "Tổng tài sản năm 2025 là bao nhiêu?", context)


# ----------------------------------------------------------------------------- CLI


def test_cli(tmp_path, capsys):
    rows = [
        {"question_id": "Q1", "question_vi": "Tổng tài sản năm 2025 là bao nhiêu tỷ đồng?", "visible_context": ctx()},
        {"question_id": "Q2", "question_vi": "Tổng tài sản là bao nhiêu?", "visible_context": ctx()},
    ]
    inputs, out, trace = tmp_path / "in.jsonl", tmp_path / "specs.jsonl", tmp_path / "trace.jsonl"
    inputs.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    assert main(["--inputs", str(inputs), "--out", str(out), "--trace", str(trace)]) == 0
    specs = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [s["status"] for s in specs] == ["OK", "UNKNOWN"]
    assert json.loads(capsys.readouterr().out)["spec_unknown_rate"] == 0.5
    assert json.loads(trace.read_text(encoding="utf-8").splitlines()[1])["reasons"]


def test_cli_rejects_rows_with_extra_fields(tmp_path):
    inputs = tmp_path / "in.jsonl"
    inputs.write_text(json.dumps({"question_id": "Q", "question_vi": "?", "visible_context": ctx(), "gold_x": 1}), encoding="utf-8")
    with pytest.raises(InputError):
        main(["--inputs", str(inputs), "--out", str(tmp_path / "o.jsonl")])
