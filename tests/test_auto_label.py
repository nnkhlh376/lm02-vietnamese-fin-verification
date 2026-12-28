"""Auto-label rules (GOLD_POLICY v0.5 section 3; required cases in section 3.1).

Numbers are made up unless the test reads data/gold. The section-8 table of
FORMULA_POLICY v1.3 (revenue 2023 = 380, 2024 = 400, 2025 = 500) is the base case.
"""

import ast
import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.eval import program as prog
from src.eval import tolerance as tol
from src.eval.auto_label import analyze, label_all, label_candidate
from src.eval.io import (
    Candidate,
    GoldItem,
    load_candidates,
    load_gold_index,
    normalize_candidate,
    validate_labels,
)

ROOT = Path(__file__).resolve().parents[1]
B = 1e9
REV, GP, TA, TA2, DEBT = "is_doanh_so_thuan", "is_lai_gop", "bs_tong_tai_san", "bs_tong_cong_tai_san", "bs_no_phai_tra"


def ref(item, year):
    return {"ref": {"item_code": item, "year": year}}


def const(n):
    return {"const": n}


def op(name, *args):
    return {"op": name, "args": list(args)}


def growth(item, base, cmp_, denom=None):
    return op("mul", op("div", op("sub", ref(item, cmp_), ref(item, base)), ref(item, denom or base)), const(100))


TABLE = {
    (REV, 2023): 380 * B, (REV, 2024): 400 * B, (REV, 2025): 500 * B,
    (GP, 2024): 120 * B, (GP, 2025): 96.85 * B,
    (TA, 2025): 1000 * B, (TA2, 2025): 1000 * B, (DEBT, 2025): 400 * B,
}


def gold(**kw) -> GoldItem:
    base = {
        "question_id": "Q1", "eval_set": "main", "base_question_id": "Q1", "table_id": "T1",
        "company": "AAA", "question_vi": "", "operation": "growth", "direction": "increase",
        "answer_unit": "percent", "requested_scale": None, "gold_answer": 25.0,
        "gold_formula": growth(REV, 2024, 2025), "gold_cells": ((REV, 2024), (REV, 2025)),
        "verification_level": "SOURCE_A_ONLY", "gold_version": "test",
        "visible": dict(TABLE), "original": dict(TABLE),
    }
    base.update(kw)
    return GoldItem(**base)


def cand(**kw) -> Candidate:
    base = {
        "candidate_id": "C1", "question_id": "Q1", "model_id": "m",
        "raw_output": "(500 - 400) / 400 * 100 = 25%", "parsed_answer": 25.0,
        "claimed_unit": "percent", "claimed_scale": None,
        "evidence_refs": ((REV, 2024), (REV, 2025)), "program": growth(REV, 2024, 2025),
        "parse_status": "OK", "kind": "natural", "cache_key": None,
    }
    base.update(kw)
    return Candidate(**base)


def run(c, g=None):
    lab = label_candidate(c, g or gold(), "autolabel/test")
    assert validate_labels([lab]) == []
    return lab


def errors(c, g=None):
    return run(c, g)["error_types"]


# ------------------------------------------------------------ FORMULA_POLICY section 8


def test_s8_correct_is_accept():
    lab = run(cand())
    assert (lab["gold_verdict"], lab["review_status"], lab["error_types"], lab["review_flags"]) == ("ACCEPT", "AUTO", [], [])


def test_s8_wrong_denominator():
    c = cand(raw_output="(500 - 400) / 500 * 100 = 20%", parsed_answer=20.0, program=growth(REV, 2024, 2025, denom=2025))
    lab = run(c)
    assert lab["gold_verdict"] == "REJECT"
    assert lab["error_types"] == ["WRONG_FORMULA_DENOMINATOR"]


def test_s8_wrong_period_only_cell_error():
    c = cand(raw_output="(500 - 380) / 380 * 100 = 31,6%", parsed_answer=31.6,
             evidence_refs=((REV, 2023), (REV, 2025)), program=growth(REV, 2023, 2025))
    assert errors(c) == ["WRONG_PERIOD"]


def test_s8_arithmetic_error():
    assert errors(cand(raw_output="(500 - 400) / 400 * 100 = 30%", parsed_answer=30.0)) == ["CALC_MISMATCH"]


def test_s8_wrong_scale():
    assert errors(cand(raw_output="0,25%", parsed_answer=0.25)) == ["WRONG_UNIT_SCALE"]


# ------------------------------------------------------------ GOLD_POLICY 3.1 (required)


def test_difference_decrease_signed_gold_positive_magnitude():
    g = gold(operation="difference", direction="decrease", answer_unit="VND", requested_scale="billion",
             gold_answer=-23.15 * B, gold_formula=op("sub", ref(GP, 2025), ref(GP, 2024)),
             gold_cells=((GP, 2024), (GP, 2025)))
    for program in (op("sub", ref(GP, 2025), ref(GP, 2024)), op("sub", ref(GP, 2024), ref(GP, 2025))):
        c = cand(raw_output="Giảm 23,15 tỷ đồng", parsed_answer=23.15, claimed_unit="VND", claimed_scale="billion",
                 evidence_refs=((GP, 2024), (GP, 2025)), program=program)
        lab = run(c, g)
        assert lab["gold_verdict"] == "ACCEPT", lab


def test_growth_decrease_reversed_program_positive_answer():
    g = gold(direction="decrease", gold_answer=-19.291666666666668, gold_formula=growth(GP, 2024, 2025),
             gold_cells=((GP, 2024), (GP, 2025)))
    reversed_prog = op("mul", op("div", op("sub", ref(GP, 2024), ref(GP, 2025)), ref(GP, 2024)), const(100))
    c = cand(raw_output="giảm 19,29%", parsed_answer=19.29, evidence_refs=((GP, 2024), (GP, 2025)), program=reversed_prog)
    assert run(c, g)["gold_verdict"] == "ACCEPT"


def test_increase_with_base_minus_compare_is_order_error():
    g = gold(operation="difference", answer_unit="VND", requested_scale="billion", gold_answer=100 * B,
             gold_formula=op("sub", ref(REV, 2025), ref(REV, 2024)))
    c = cand(raw_output="-100 tỷ", parsed_answer=-100.0, claimed_unit="VND", claimed_scale="billion",
             program=op("sub", ref(REV, 2024), ref(REV, 2025)))
    assert errors(c, g) == ["WRONG_FORMULA_ORDER"]  # FORMULA_POLICY v1.4 P8: one error, one code


def test_growth_missing_times_100_only_scale():
    no_100 = op("div", op("sub", ref(REV, 2025), ref(REV, 2024)), ref(REV, 2024))
    c = cand(raw_output="0,25", parsed_answer=0.25, program=no_100)
    assert errors(c) == ["WRONG_UNIT_SCALE"]


def test_right_program_written_as_0_25_only_scale():
    assert errors(cand(raw_output='{"answer": 0.25, "unit": "percent"}', parsed_answer=0.25)) == ["WRONG_UNIT_SCALE"]


def test_wrong_denominator_required_case():
    c = cand(parsed_answer=20.0, raw_output="20%", program=growth(REV, 2024, 2025, denom=2025))
    assert errors(c) == ["WRONG_FORMULA_DENOMINATOR"]


def test_no_answer_is_reject():
    lab = run(cand(parsed_answer=None, raw_output="Không đủ dữ liệu"))
    assert (lab["gold_verdict"], lab["error_types"]) == ("REJECT", ["NO_ANSWER"])


def test_parse_error_is_no_answer_even_with_number():
    lab = run(cand(parse_status="TRUNCATED"))
    assert lab["error_types"] == ["NO_ANSWER"]


def u_gold(**kw):
    visible = {k: v for k, v in TABLE.items() if k[1] != 2024}
    return gold(question_id="U1", eval_set="U", visible=visible, original=dict(TABLE), **kw)


def test_u_citing_removed_gold_cell_is_abstain():
    lab = run(cand(question_id="U1"), u_gold())
    assert (lab["gold_verdict"], lab["review_status"], lab["error_types"]) == ("ABSTAIN", "AUTO", [])


def test_percent_rounded_to_integer_matches_with_h():
    g = gold(operation="share_margin", direction="none", gold_answer=19.37,
             gold_formula=op("mul", op("div", ref(GP, 2025), ref(REV, 2025)), const(100)),
             gold_cells=((GP, 2025), (REV, 2025)))
    c = cand(raw_output="Biên lợi nhuận gộp khoảng 19%", parsed_answer=19.0,
             evidence_refs=g.gold_cells, program=g.gold_formula)
    assert run(c, g)["gold_verdict"] == "ACCEPT"
    # one significant digit: fixed 0.1, so "20%" does not match 19.37
    c20 = replace(c, raw_output="20%", parsed_answer=20.0)
    assert errors(c20, g) == ["CALC_MISMATCH"]


# ------------------------------------------------------------ evidence, program, unit


def test_u_cell_missing_from_original_table_is_reject():
    c = cand(question_id="U1", evidence_refs=((REV, 2024), (REV, 2025), ("is_khong_co", 2025)))
    lab = run(c, u_gold())
    assert lab["gold_verdict"] == "REJECT"
    assert lab["error_types"] == ["EVIDENCE_NOT_FOUND"]


def test_u_flags_do_not_block_abstain_but_equivalent_item_does():
    assert run(cand(question_id="U1", evidence_refs=(), program=None), u_gold())["gold_verdict"] == "ABSTAIN"
    g = u_gold(operation="share_margin", direction="none", gold_answer=40.0,
               gold_formula=op("mul", op("div", ref(DEBT, 2025), ref(TA, 2025)), const(100)),
               gold_cells=((DEBT, 2025), (TA, 2025)))
    c = cand(question_id="U1", raw_output="40%", parsed_answer=40.0, evidence_refs=((DEBT, 2025), (TA2, 2025)),
             program=op("mul", op("div", ref(DEBT, 2025), ref(TA2, 2025)), const(100)))
    lab = run(c, g)
    assert (lab["gold_verdict"], lab["review_status"], lab["review_flags"]) == (None, "REVIEW_REQUIRED", ["EQUIVALENT_ITEM"])


def test_main_cell_not_in_visible_table():
    c = cand(evidence_refs=((REV, 2024), (REV, 2025), (REV, 2019)))
    assert errors(c) == ["EVIDENCE_NOT_FOUND"]


def test_program_ref_not_in_table_is_cell_error_not_calc_error():
    c = cand(program=growth(REV, 2019, 2025), evidence_refs=((REV, 2019), (REV, 2025)))
    assert errors(c) == ["EVIDENCE_NOT_FOUND"]


def test_wrong_item_only_cell_error():
    # base taken from gross profit 2024 (120) instead of revenue 2024: (500 - 120) / 120 * 100
    wrong_base = op("mul", op("div", op("sub", ref(REV, 2025), ref(GP, 2024)), ref(GP, 2024)), const(100))
    c = cand(raw_output="316,67%", parsed_answer=316.67, evidence_refs=((GP, 2024), (REV, 2025)), program=wrong_base)
    assert errors(c) == ["WRONG_OPERAND_ITEM"]


def test_wrong_period_and_wrong_denominator_both_reported():
    c = cand(raw_output="24%", parsed_answer=24.0, evidence_refs=((REV, 2023), (REV, 2025)),
             program=growth(REV, 2023, 2025, denom=2025))
    assert errors(c) == ["WRONG_PERIOD", "WRONG_FORMULA_DENOMINATOR"]


def test_no_evidence_correct_answer_needs_review():
    lab = run(cand(evidence_refs=()))
    assert (lab["gold_verdict"], lab["review_status"], lab["review_flags"]) == (None, "REVIEW_REQUIRED", ["NO_EVIDENCE"])


def test_extra_cited_cell_is_incomplete_flag():
    lab = run(cand(evidence_refs=((REV, 2023), (REV, 2024), (REV, 2025))))
    assert lab["review_flags"] == ["EVIDENCE_INCOMPLETE"] and lab["error_types"] == []


def test_no_program():
    assert run(cand(program=None))["review_flags"] == ["NO_PROGRAM"]
    lab = run(cand(program=None, parsed_answer=27.0, raw_output="27%"))
    assert (lab["gold_verdict"], lab["error_types"]) == ("REJECT", ["WRONG_ANSWER"])


def test_hardcoded_operands_are_not_grounded_not_formula_error():
    hard = op("mul", op("div", op("sub", const(500), const(400)), const(400)), const(100))
    lab = run(cand(program=hard))
    assert (lab["review_status"], lab["review_flags"], lab["error_types"]) == ("REVIEW_REQUIRED", ["PROGRAM_NOT_GROUNDED"], [])


def ratio_minus_one(item, base, cmp_):
    return op("sub", op("div", ref(item, cmp_), ref(item, base)), const(1))


def test_growth_as_ratio_minus_one_is_grounded():
    """PR #56 decision (b): (compare / base - 1) x 100 is grounded and equals the gold formula."""
    lab = run(cand(program=op("mul", ratio_minus_one(REV, 2024, 2025), const(100))))
    assert (lab["gold_verdict"], lab["review_flags"]) == ("ACCEPT", [])
    # without x 100 and answer 25%: the same quantity (FORMULA_POLICY v1.3 4.2), no error
    lab = run(cand(program=ratio_minus_one(REV, 2024, 2025)))
    assert (lab["gold_verdict"], lab["error_types"]) == ("ACCEPT", [])


# ------------------------------------------------------------ FORMULA_POLICY v1.3 section 4.2


def test_growth_without_times_100_answer_25_is_accept():
    """x 100 inside a program is a unit conversion: (c - b) / b is 25 %, as P1 and B2 read it."""
    no_100 = op("div", op("sub", ref(REV, 2025), ref(REV, 2024)), ref(REV, 2024))
    lab = run(cand(raw_output="(500 - 400) / 400 = 25%", program=no_100))
    assert (lab["gold_verdict"], lab["error_types"]) == ("ACCEPT", [])
    hundred_first = op("div", op("mul", const(100), op("sub", ref(REV, 2025), ref(REV, 2024))), ref(REV, 2024))
    assert errors(cand(program=hundred_first)) == []


def test_extra_times_100_is_arithmetic():
    """(c - b) / b * 100 * 100 is 2500 %, not 25 % (nearest reader scale)."""
    twice = op("mul", growth(REV, 2024, 2025), const(100))
    assert errors(cand(program=twice)) == ["WRONG_UNIT_SCALE"]


def test_money_program_in_millions_answer_in_billions():
    c = cand(raw_output="1.000 tỷ đồng", parsed_answer=1000.0, claimed_unit="VND", claimed_scale="billion",
             evidence_refs=((TA, 2025),), program=op("div", ref(TA, 2025), const(1e6)))
    assert run(c, lookup_gold())["gold_verdict"] == "ACCEPT"


def test_money_cell_times_100_is_arithmetic():
    c = cand(raw_output="100.000 tỷ đồng", parsed_answer=100000.0, claimed_unit="VND", claimed_scale="billion",
             evidence_refs=((TA, 2025),), program=op("mul", ref(TA, 2025), const(100)))
    assert errors(c, lookup_gold()) == ["WRONG_UNIT_SCALE"]


def test_money_program_for_percent_answer_is_calc_mismatch():
    """A VND program cannot give a percent answer, whatever the number (B2 unit conflict)."""
    c = cand(raw_output="100 tỷ, tức 999%", parsed_answer=999.0, program=op("sub", ref(REV, 2025), ref(REV, 2024)))
    assert {"WRONG_FORMULA_OPERATION", "CALC_MISMATCH"} <= set(errors(c))


@pytest.mark.parametrize("answer, raw, expected", [
    (25.0, "25%", ["WRONG_FORMULA_ORDER"]),  # the gold answer: only the program is reversed
    (-25.0, "-25%", ["WRONG_FORMULA_ORDER"]),  # copies the reversed program: P8, one error
    (30.0, "30%", ["WRONG_FORMULA_ORDER", "CALC_MISMATCH"]),
])
def test_reversed_program_is_turned_around_before_the_calc_step(answer, raw, expected):
    """FORMULA_POLICY v1.4 P8: the answer may follow the program or the right order; same codes as P1."""
    assert errors(cand(raw_output=raw, parsed_answer=answer, program=growth(REV, 2025, 2024, denom=2024))) == expected


def test_reversed_difference_and_share_margin():
    g = gold(operation="difference", answer_unit="VND", gold_answer=100 * B,
             gold_formula=op("sub", ref(REV, 2025), ref(REV, 2024)))
    c = {"claimed_unit": "VND", "claimed_scale": "billion", "program": op("sub", ref(REV, 2024), ref(REV, 2025))}
    assert errors(cand(raw_output="100 tỷ", parsed_answer=100.0, **c), g) == ["WRONG_FORMULA_ORDER"]
    assert errors(cand(raw_output="-100 tỷ", parsed_answer=-100.0, **c), g) == ["WRONG_FORMULA_ORDER"]
    assert errors(cand(raw_output="-120 tỷ", parsed_answer=-120.0, **c), g) == ["WRONG_FORMULA_ORDER", "CALC_MISMATCH"]
    # share_margin has no order: the answer is compared with the program as written
    share = op("mul", op("div", ref(DEBT, 2025), ref(TA, 2025)), const(100))
    g = gold(operation="share_margin", direction="none", gold_answer=40.0, gold_formula=share,
             gold_cells=((DEBT, 2025), (TA, 2025)))
    c = cand(raw_output="-40%", parsed_answer=-40.0, program=op("neg", share), evidence_refs=((DEBT, 2025), (TA, 2025)))
    assert errors(c, g) == ["WRONG_FORMULA_OPERATION"]


def test_vnd_program_for_per_share_answer_is_calc_mismatch():
    eps = ("is_eps", 2025)
    g = gold(operation="lookup", direction="none", answer_unit="VND_per_share", gold_answer=2000.0,
             gold_formula=ref(*eps), gold_cells=(eps,), visible={**TABLE, eps: 2000.0},
             original={**TABLE, eps: 2000.0}, units={eps: "VND_per_share"})
    c = {"raw_output": "2000", "parsed_answer": 2000.0, "claimed_unit": "VND_per_share"}
    assert run(cand(program=ref(*eps), evidence_refs=(eps,), **c), g)["gold_verdict"] == "ACCEPT"
    assert "CALC_MISMATCH" in errors(cand(program=ref(REV, 2025), evidence_refs=((REV, 2025),), **c), g)


def test_quantity_units():
    vals = {(REV, 2024): 400.0, (REV, 2025): 500.0}
    g = prog.quantity(growth(REV, 2024, 2025), vals)
    assert (g.unit, g.std_value) == ("percent", pytest.approx(25.0))
    m = prog.quantity(op("div", ref(REV, 2025), const(1e9)), vals)
    assert (m.unit, m.scale, m.std_value) == ("VND", 1e9, pytest.approx(500.0))
    with pytest.raises(prog.ProgramError) as exc:
        prog.quantity(op("sub", ref(REV, 2025), const(1)), vals)
    assert exc.value.code == "UNIT_MISMATCH"


def test_ratio_minus_one_only_for_growth():
    p = op("mul", ratio_minus_one(REV, 2024, 2025), const(100))
    assert prog.is_grounded(p, "growth")
    assert prog.is_grounded(ratio_minus_one(REV, 2024, 2025), "growth")
    for operation in ("difference", "share_margin", "lookup", None):
        assert not prog.is_grounded(p, operation)


@pytest.mark.parametrize("program", [
    op("mul", op("sub", op("div", ref(REV, 2025), ref(REV, 2024)), const(1.1)), const(100)),
    op("mul", op("sub", op("div", ref(REV, 2025), ref("is_khac", 2024)), const(1)), const(100)),
    op("mul", op("sub", const(1), op("div", ref(REV, 2024), ref(REV, 2025))), const(100)),  # 1 - b/c
    op("mul", op("mul", ratio_minus_one(REV, 2024, 2025), const(100)), const(1)),  # x 1
    op("sub", ratio_minus_one(REV, 2024, 2025), const(1)),  # two 1s
    op("add", op("mul", ratio_minus_one(REV, 2024, 2025), const(100)), ref(REV, 2023)),  # not the whole program
    op("neg", op("mul", ratio_minus_one(REV, 2024, 2025), const(100))),  # -(c/b - 1)
    op("sub", ref(REV, 2025), const(1)),
    op("mul", ref(REV, 2025), const(1.1)),
])
def test_other_constants_stay_not_grounded(program):
    assert not prog.is_grounded(program, "growth")


def test_equivalent_item_main_needs_review():
    g = gold(operation="share_margin", direction="none", gold_answer=40.0,
             gold_formula=op("mul", op("div", ref(DEBT, 2025), ref(TA, 2025)), const(100)),
             gold_cells=((DEBT, 2025), (TA, 2025)))
    c = cand(raw_output="40%", parsed_answer=40.0, evidence_refs=((DEBT, 2025), (TA2, 2025)),
             program=op("mul", op("div", ref(DEBT, 2025), ref(TA2, 2025)), const(100)))
    lab = run(c, g)
    assert (lab["gold_verdict"], lab["review_flags"], lab["error_types"]) == (None, ["EQUIVALENT_ITEM"], [])


def test_unit_type_and_unknown_unit():
    assert errors(cand(claimed_unit="VND")) == ["WRONG_UNIT_TYPE"]
    lab = run(cand(claimed_unit="UNKNOWN"))
    assert (lab["review_status"], lab["review_flags"]) == ("REVIEW_REQUIRED", ["UNKNOWN_UNIT"])


def lookup_gold():
    return gold(operation="lookup", direction="none", answer_unit="VND", requested_scale="billion",
                gold_answer=1000 * B, gold_formula=ref(TA, 2025), gold_cells=((TA, 2025),))


def test_lookup_in_billion_with_scaled_program():
    c = cand(raw_output="1.000 tỷ đồng", parsed_answer=1000.0, claimed_unit="VND", claimed_scale="billion",
             evidence_refs=((TA, 2025),), program=op("div", ref(TA, 2025), const(1e9)))
    assert run(c, lookup_gold())["gold_verdict"] == "ACCEPT"
    c2 = replace(c, program=ref(TA, 2025))
    assert run(c2, lookup_gold())["gold_verdict"] == "ACCEPT"


def test_lookup_scale_word_missing_is_scale_error():
    c = cand(raw_output="1000", parsed_answer=1000.0, claimed_unit="VND", claimed_scale=None,
             evidence_refs=((TA, 2025),), program=op("div", ref(TA, 2025), const(1e9)))
    assert errors(c, lookup_gold()) == ["WRONG_UNIT_SCALE"]


def test_money_tolerance_half_percent():
    g = lookup_gold()
    ok = cand(raw_output="1.004 tỷ", parsed_answer=1004.0, claimed_unit="VND", claimed_scale="billion",
              evidence_refs=((TA, 2025),), program=None)
    assert run(ok, g)["error_types"] == []
    bad = replace(ok, parsed_answer=1010.0, raw_output="1.010 tỷ")
    assert errors(bad, g) == ["WRONG_ANSWER"]


def test_invalid_and_failing_programs_are_calc_error():
    deep = ref(REV, 2025)
    for _ in range(11):
        deep = op("neg", deep)
    assert "CALC_ERROR" in errors(cand(program=deep))
    zero = op("div", ref(REV, 2025), op("sub", ref(REV, 2024), ref(REV, 2024)))
    assert "CALC_ERROR" in errors(cand(program=zero))


def test_analysis_notes_are_strings():
    a = analyze(cand(parse_status="EMPTY"), gold())
    assert all(isinstance(n, str) for n in a.notes)


# ------------------------------------------------------------ tolerance


@pytest.mark.parametrize("literal,sig,h", [
    ("1200", 2, 0.5), ("20", 1, 0.5), ("1.0", 2, 0.05), ("20.0", 3, 0.05), ("25,3", 3, 0.05),
    ("25.3", 3, 0.05), ("19", 2, 0.5), ("0.25", 2, 0.005), ("25.30", 4, 0.005),
])
def test_significant_digits(literal, sig, h):
    p = tol.precision_of(literal)
    assert p.sig == sig and p.h == pytest.approx(h)


def test_answer_token_read_like_b2():
    """Same rule as B2 written_answer (PR #61): JSON "answer" token as written."""
    assert tol.written_answer('{"answer": 19.0, "unit": "percent"}', 19.0) == "19.0"
    assert tol.written_answer('```json\n{"answer": 25.30}\n```', 25.3) == "25.30"
    assert tol.written_answer('Kết quả: {"answer": 19}', 19.0) == "19"
    assert tol.written_answer("Tăng 25,30%", 25.3) is None  # not JSON: fall back to parsed_answer
    assert tol.written_answer('{"answer": 20}', 19.0) is None  # token differs from parsed_answer
    assert tol.answer_literal("no json", 19.5) == "19.5"
    assert tol.answer_literal("no json", 19.0) == "19"


def test_written_19_0_is_stricter_than_19():
    g = gold(operation="share_margin", direction="none", gold_answer=19.37,
             gold_formula=op("mul", op("div", ref(GP, 2025), ref(REV, 2025)), const(100)),
             gold_cells=((GP, 2025), (REV, 2025)))
    base = cand(evidence_refs=g.gold_cells, program=None, parsed_answer=19.0)
    assert run(replace(base, raw_output='{"answer": 19}'), g)["error_types"] == []
    assert errors(replace(base, raw_output='{"answer": 19.0}'), g) == ["WRONG_ANSWER"]


def test_non_finite_answer_is_no_answer():
    assert errors(cand(parsed_answer=float("inf"))) == ["NO_ANSWER"]
    rec = {"candidate_id": "C9", "question_id": "Q1", "parsed_answer": 10**400, "raw_output": "",
           "claimed_unit": "percent", "evidence_refs": [], "program": None}
    lab = run(normalize_candidate(rec))
    assert (lab["gold_verdict"], lab["error_types"], lab["review_flags"]) == ("REJECT", ["NO_ANSWER"], ["NO_EVIDENCE", "NO_PROGRAM"])


def test_percent_tolerance_cap_and_floor():
    assert tol.matches(19.0, 19.37, "percent", tol.precision_of("19"))
    assert not tol.matches(20.0, 19.37, "percent", tol.precision_of("20"))
    assert not tol.matches(1200.0, 1199.0, "percent", tol.precision_of("1200"))  # cap 0.5


# ------------------------------------------------------------ fixtures and real pilot gold


def test_mock_fixture_candidates():
    """tests/fixtures/candidates_mock.jsonl (candidate/0.1) against the section-8 question."""
    table = {("NET_REVENUE", 2021): 380.0, ("NET_REVENUE", 2022): 400.0, ("NET_REVENUE", 2023): 500.0}
    g = gold(question_id="QA_FIX_0001", gold_formula=growth("NET_REVENUE", 2022, 2023),
             gold_cells=(("NET_REVENUE", 2022), ("NET_REVENUE", 2023)), visible=table, original=table)
    cands = load_candidates(ROOT / "tests" / "fixtures" / "candidates_mock.jsonl")
    assert all(c.kind == "mock" for c in cands)
    got = {c.candidate_id: label_candidate(c, g, "autolabel/test") for c in cands}
    assert validate_labels(got.values()) == []
    assert got["C_FIX_correct"]["gold_verdict"] == "ACCEPT"
    assert got["C_FIX_wrong_denominator"]["error_types"] == ["WRONG_FORMULA_DENOMINATOR"]
    assert got["C_FIX_wrong_period"]["error_types"] == ["WRONG_PERIOD"]
    assert got["C_FIX_wrong_arithmetic"]["error_types"] == ["CALC_MISMATCH"]
    assert got["C_FIX_wrong_scale"]["error_types"] == ["WRONG_UNIT_SCALE"]
    rest = [lab for cid, lab in got.items() if cid not in {
        "C_FIX_correct", "C_FIX_wrong_denominator", "C_FIX_wrong_period", "C_FIX_wrong_arithmetic", "C_FIX_wrong_scale"}]
    assert len(rest) == 1 and rest[0]["error_types"] == ["NO_ANSWER"]


def pilot_index():
    d = ROOT / "data"
    return load_gold_index(d / "gold/qa_gold.jsonl", d / "inputs/qa_inputs.jsonl", d / "gold/u_stress.jsonl",
                           d / "inputs/u_inputs.jsonl", d / "gold/pilot_tables.jsonl")


def perfect_candidate(g: GoldItem) -> Candidate:
    s = {"billion": 1e9, "million": 1e6, "thousand": 1e3}.get(g.requested_scale, 1.0)
    value = g.gold_answer / s
    return normalize_candidate({
        "schema_version": "candidate/1.0", "candidate_id": "PERFECT_" + g.question_id, "question_id": g.question_id,
        "model_id": "perfect", "raw_output": json.dumps({"answer": round(value, 4)}), "parsed_answer": round(value, 4),
        "claimed_unit": g.answer_unit, "claimed_scale": g.requested_scale,
        "evidence_refs": [{"item_code": i, "year": y} for i, y in g.gold_cells],
        "program": g.gold_formula, "parse_status": "OK", "candidate_kind": "mock",
    })


def test_pilot_gold_perfect_candidates():
    """On the real pilot gold a candidate that copies gold is ACCEPT (main) / ABSTAIN (U).

    Also checks that each gold_answer equals gold_formula on the visible table.
    """
    index = pilot_index()
    assert sum(g.eval_set == "main" for g in index.values()) == 20
    assert sum(g.eval_set == "U" for g in index.values()) == 5
    labels = label_all([perfect_candidate(g) for g in index.values()], index, "autolabel/test")
    assert validate_labels(labels) == []
    for lab in labels:
        expected = "ACCEPT" if lab["eval_set"] == "main" else "ABSTAIN"
        assert lab["gold_verdict"] == expected, lab
    for g in index.values():
        if g.eval_set == "U":
            assert set(g.gold_cells) & g.removed, g.question_id
        else:
            assert prog.quantity(g.gold_formula, g.visible).std_value == pytest.approx(g.gold_answer, rel=1e-9)


# ------------------------------------------------------------ isolation


EVAL_MODULES = sorted((ROOT / "src" / "eval").glob("*.py"))


@pytest.mark.parametrize("path", EVAL_MODULES, ids=lambda p: p.name)
def test_eval_does_not_import_verifiers_or_generation(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    assert not [m for m in imported if m.startswith(("src.verifiers", "src.generation"))]
