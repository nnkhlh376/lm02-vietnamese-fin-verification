"""Tests for src/verifiers/calculation_check.py and P1 end to end with the real executor (#25).

Contract: FORMULA_POLICY v1.1 sections 4.1, 4.2, 5, 8. Values follow the hypothetical example
of policy 8: net revenue 2023 = 380, 2024 = 400, 2025 = 500 (billion VND, here in VND).
End-to-end tests here plug in a PASS/FAIL formula stand-in to isolate the calculation side;
the same table with the real formula check (#18) is in tests/test_formula_check.py.
"""

import pytest

from src.verifiers import formula_registry
from src.verifiers.calculation_check import calculation_check, program_constants
from src.verifiers.check_result import (
    FAIL,
    NOT_APPLICABLE,
    PASS,
    UNKNOWN,
    CheckContext,
    CheckResult,
)
from src.verifiers.proposed_verifier import (
    IncompleteVerifierError,
    P1Verifier,
    default_checks,
)
from src.verifiers.question_spec import parse_question
from tests.p1_helpers import REV, candidate, growth_program, ref

B = 1e9
VALUES = {2023: 380 * B, 2024: 400 * B, 2025: 500 * B}
GROWTH_Q = "Doanh thu thuần năm 2025 của XYZ tăng bao nhiêu phần trăm so với năm 2024?"
DIFF_Q = "Doanh thu thuần năm 2025 của XYZ tăng bao nhiêu tỷ đồng so với năm 2024?"


def table(years=(2023, 2024, 2025)):
    return {
        "table_id": "X_policy8",
        "ticker": "XYZ",
        "statement": "income_statement",
        "scope": "consolidated",
        "period_type": "annual",
        "years": list(years),
        "rows": [{"item_code": REV, "item_name": "Doanh số thuần", "year": y, "value": VALUES[y], "unit": "VND"} for y in years],
    }


def cand(program, answer, unit="percent", scale=None):
    c = candidate(program=program)
    c.update(parsed_answer=answer, claimed_unit=unit, claimed_scale=scale)
    return c


def calc(c, ctx=None, q=GROWTH_Q):
    ctx = ctx or table()
    return calculation_check(CheckContext(parse_question("Q1", q, ctx), c, ctx))


GROWTH = growth_program(REV, 2025, REV, 2024)  # (v2025 - v2024) / v2024 * 100
GROWTH_NO_100 = {"op": "div", "args": [{"op": "sub", "args": [ref(REV, 2025), ref(REV, 2024)]}, ref(REV, 2024)]}
WRONG_DENOM = {"op": "mul", "args": [{"op": "div", "args": [{"op": "sub", "args": [ref(REV, 2025), ref(REV, 2024)]}, ref(REV, 2025)]}, {"const": 100}]}
DIFF = {"op": "sub", "args": [ref(REV, 2025), ref(REV, 2024)]}


# ----------------------------------------------------------------- calculation check alone


@pytest.mark.parametrize("program", [GROWTH, GROWTH_NO_100], ids=["times_100", "no_times_100"])
def test_growth_value_is_in_percentage_points_either_way(program):
    r = calc(cand(program, 25.0))
    assert (r.status, r.reason_codes) == (PASS, ())
    assert r.details["program_value"] == pytest.approx(25.0)
    assert r.details["program_value_unit"] == "percent_points"


def test_money_value_in_base_vnd():
    r = calc(cand(DIFF, 100.0, "VND", "billion"), q=DIFF_Q)
    assert r.status == PASS and r.details["program_value"] == pytest.approx(100 * B)


def test_no_program_abstains():
    assert calc(cand(None, 25.0)).reason_codes == ("NO_PROGRAM",)


def test_ref_absent_from_table_is_left_to_evidence():
    r = calc(cand(GROWTH, 25.0), table(years=(2023, 2025)))
    assert r.status == NOT_APPLICABLE and r.reason_codes == ()


def test_hard_coded_operand_is_not_grounded():
    # 400 tỷ copied into the program: no unit, the executor says UNIT_MISMATCH; P1 reports the
    # cause (PROGRAM_NOT_GROUNDED, ABSTAIN), not a CALC_ERROR.
    prog = {"op": "mul", "args": [{"op": "div", "args": [{"op": "sub", "args": [ref(REV, 2025), {"const": 400 * B}]}, {"const": 400 * B}]}, {"const": 100}]}
    r = calc(cand(prog, 25.0))
    assert (r.status, r.reason_codes) == (UNKNOWN, ("PROGRAM_NOT_GROUNDED",))
    assert r.details["executor"]["error_code"] == "UNIT_MISMATCH"


# Policy 4.1 allows only 100 and scale factors as constants, so "v_new / v_old - 1" (const 1)
# is PROGRAM_NOT_GROUNDED today. That is a common way to write growth: FRR risk, raised in #56.
RATIO_MINUS_1 = {"op": "mul", "args": [{"op": "sub", "args": [{"op": "div", "args": [ref(REV, 2025), ref(REV, 2024)]}, {"const": 1}]}, {"const": 100}]}


def test_ratio_minus_one_is_grounded_under_policy_v1_3():
    r = calc(cand(RATIO_MINUS_1, 25.0))
    assert (r.status, r.reason_codes) == (PASS, ())
    assert calc(cand(RATIO_MINUS_1, 30.0)).reason_codes == ("CALC_MISMATCH",)


def test_ratio_minus_one_is_not_grounded_under_v1_1_rule(monkeypatch):
    monkeypatch.setattr(formula_registry, "GROWTH_RATIO_MINUS_ONE_ALLOWED", False)
    r = calc(cand(RATIO_MINUS_1, 25.0))
    assert (r.status, r.reason_codes) == (UNKNOWN, ("PROGRAM_NOT_GROUNDED",))
    assert r.details["ungrounded_constants"] == [1.0]


def test_ungrounded_and_wrong_arithmetic_lists_both():
    r = calc(cand({"op": "add", "args": [GROWTH, {"const": 7}]}, 30.0))
    assert r.status == FAIL and set(r.reason_codes) == {"PROGRAM_NOT_GROUNDED", "CALC_MISMATCH"}


def test_scale_constants_are_grounded():
    assert program_constants(GROWTH) == [100.0]
    prog = {"op": "div", "args": [DIFF, {"const": 1e9}]}
    assert calc(cand(prog, 100.0, "VND", "billion"), q=DIFF_Q).status == PASS


def test_executor_error_rejects():
    ctx = table()
    ctx["rows"][2]["value"] = 0.0  # 2025 = 0; the program divides by it (not the base)
    r = calc(cand(WRONG_DENOM, 25.0), ctx)
    assert (r.status, r.reason_codes) == (FAIL, ("CALC_ERROR",))
    assert r.details["executor"]["error_code"] == "DIV_BY_ZERO"


def test_zero_base_is_left_to_formula():
    # policy 2.1 item 3: base 0 -> UNDEFINED_BASE_ZERO (Formula), ABSTAIN, not CALC_ERROR
    ctx = table()
    ctx["rows"][1]["value"] = 0.0  # 2024 = 0
    r = calc(cand(GROWTH, 25.0), ctx)
    assert r.status == NOT_APPLICABLE and r.details["executor"]["error_code"] == "DIV_BY_ZERO"


def test_wrong_arithmetic_rejects():
    r = calc(cand(GROWTH, 30.0))
    assert (r.status, r.reason_codes) == (FAIL, ("CALC_MISMATCH",))


def test_no_parsed_answer_never_passes():
    # FORMULA_POLICY v1.2 (#56): NO_ANSWER is REJECT. Under v1.1 this was NOT_APPLICABLE.
    r = calc(cand(GROWTH, None))
    assert (r.status, r.reason_codes) == (FAIL, ("NO_ANSWER",)) and r.details["program_value"] == pytest.approx(25.0)


@pytest.mark.parametrize("answer", [float("inf"), float("nan"), 10**400, -(10**400)], ids=["inf", "nan", "huge_int", "huge_negative_int"])
def test_an_answer_that_is_not_a_finite_float_is_no_answer(answer):
    assert calc(cand(GROWTH, answer)).reason_codes == ("NO_ANSWER",)


def test_no_program_and_no_answer_rejects():
    r = calc(cand(None, None))
    assert (r.status, r.reason_codes) == (FAIL, ("NO_PROGRAM", "NO_ANSWER"))


def test_overflow_in_percentage_points_is_calc_error():
    ctx = table()
    ctx["rows"] = [dict(r, value={2023: 380 * B, 2024: 1.0, 2025: 1e307}[r["year"]]) for r in ctx["rows"]]
    r = calc(cand(GROWTH_NO_100, 25.0), ctx)
    assert (r.status, r.reason_codes) == (FAIL, ("CALC_ERROR",)) and "program_value" not in r.details


def test_a_constant_too_large_for_a_float_is_ungrounded_not_a_crash():
    assert program_constants({"op": "add", "args": [ref(REV, 2025), {"const": 10**400}]}) == [float("inf")]
    r = calc(cand({"op": "add", "args": [ref(REV, 2025), {"const": 10**400}]}, 25.0))
    assert r.status == FAIL and set(r.reason_codes) == {"CALC_ERROR", "PROGRAM_NOT_GROUNDED"}
    assert r.details["ungrounded_constants"] == ["too large for a float"]


@pytest.mark.parametrize(
    "answer, unit, scale, note",
    [(0.25, "percent", None, "scale factor"), (100.0, "VND", "million", "scale factor"), (25.0, "VND", None, "unit type")],
    ids=["ratio_as_percent", "million_for_billion", "money_unit_on_ratio"],
)
def test_pure_unit_errors_are_left_to_unit_check(answer, unit, scale, note):
    program = DIFF if note != "unit type" and unit == "VND" else GROWTH
    q = DIFF_Q if program is DIFF else GROWTH_Q
    r = calc(cand(program, answer, unit, scale), q=q)
    assert r.status == PASS and r.details["left_to_unit"] == note


def test_program_in_vnd_with_the_asked_percent_unit_is_calc_mismatch():
    # Review of #59 (Trang): the answer claims percent, as the question asks, but the program
    # gives VND. The Unit check compares claim with spec only, so it cannot see this.
    for answer in (25.0, 100.0, -3.0):
        r = calc(cand(DIFF, answer, "percent"))
        assert (r.status, r.reason_codes) == (FAIL, ("CALC_MISMATCH",)), answer
        assert "left_to_unit" not in r.details


def test_program_in_vnd_with_the_asked_percent_unit_rejects_in_p1():
    ctx = table()
    p1 = P1Verifier(default_checks(formula=lambda c: CheckResult("formula", PASS)))
    out = p1.verify("Q1", GROWTH_Q, cand(DIFF, 25.0, "percent"), ctx)
    assert out["verdict"] == "REJECT" and "CALC_MISMATCH" in out["reason_codes"]


# ----------------------------------------------------------------- P1 end to end (formula stand-in)


def formula(status=PASS, codes=()):
    return lambda ctx: CheckResult("formula", status, list(codes))


def p1(formula_check=None):
    return P1Verifier(default_checks(formula=formula_check or formula()))


def verify(v, c, ctx=None, q=GROWTH_Q):
    return v.verify("Q1", q, c, ctx or table())


def test_default_checks_without_formula_are_incomplete():
    with pytest.raises(IncompleteVerifierError, match=r"\['formula'\]"):
        P1Verifier(default_checks(formula=None))


@pytest.mark.parametrize(
    "name, program, answer, formula_codes, ctx_years, verdict, codes",
    [
        ("correct", GROWTH, 25.0, (), (2023, 2024, 2025), "ACCEPT", []),
        ("wrong_denominator", WRONG_DENOM, 20.0, ("WRONG_FORMULA_DENOMINATOR",), (2023, 2024, 2025), "REJECT", ["WRONG_FORMULA_DENOMINATOR"]),
        ("wrong_year", growth_program(REV, 2025, REV, 2023), 31.6, (), (2023, 2024, 2025), "REJECT", ["WRONG_PERIOD"]),
        ("wrong_arithmetic", GROWTH, 30.0, (), (2023, 2024, 2025), "REJECT", ["CALC_MISMATCH"]),
        ("wrong_scale", GROWTH, 0.25, (), (2023, 2024, 2025), "REJECT", ["WRONG_UNIT_SCALE"]),
        ("missing_evidence", GROWTH, 25.0, (), (2023, 2025), "ABSTAIN", ["MISSING_EVIDENCE"]),
    ],
)
def test_policy_section_8_table(name, program, answer, formula_codes, ctx_years, verdict, codes):
    """FORMULA_POLICY 8, column P1, formula verdict from a stand-in (real one: test_formula_check)."""
    f = formula(FAIL, formula_codes) if formula_codes else formula()
    out = verify(p1(f), cand(program, answer), table(ctx_years))
    assert (out["verdict"], out["reason_codes"]) == (verdict, codes), out["checks"]


@pytest.mark.parametrize(
    "answer, unit, verdict, codes",
    [(25.0, "percent", "ACCEPT", []), (0.25, "percent", "REJECT", ["WRONG_UNIT_SCALE"]), (25.0, "UNKNOWN", "ABSTAIN", ["METADATA_UNKNOWN"])],
    ids=["25_percent", "0.25_percent", "25_no_unit"],
)
def test_three_ways_to_write_25_percent(answer, unit, verdict, codes):
    out = verify(p1(), cand(GROWTH_NO_100, answer, unit))
    assert (out["verdict"], out["reason_codes"]) == (verdict, codes)
    assert out["checks"]["calculation"]["details"]["program_value"] == pytest.approx(25.0)


def test_money_wrong_scale_and_wrong_type_end_to_end():
    v = p1()
    assert verify(v, cand(DIFF, 100.0, "VND", "billion"), q=DIFF_Q)["verdict"] == "ACCEPT"
    assert verify(v, cand(DIFF, 100_000.0, "VND", "million"), q=DIFF_Q)["verdict"] == "ACCEPT"
    off = verify(v, cand(DIFF, 100.0, "VND", "million"), q=DIFF_Q)
    assert (off["verdict"], off["reason_codes"]) == ("REJECT", ["WRONG_UNIT_SCALE"])
    typ = verify(v, cand(GROWTH, 25.0, "VND"))
    assert (typ["verdict"], typ["reason_codes"]) == ("REJECT", ["WRONG_UNIT_TYPE"])


def test_wrong_denominator_passes_b2_side():
    """B2 cannot see a wrong denominator: calculation PASSes, only formula can reject."""
    out = verify(p1(), cand(WRONG_DENOM, 20.0))
    assert out["check_results"]["calculation"] == PASS and out["verdict"] == "ACCEPT"


# ----------------------------------------------------------------- ablation E3-B (no Formula check)


def e3b():
    return P1Verifier(default_checks(formula=None), ablation="E3-B")


@pytest.mark.parametrize(
    "program, answer, verdict, codes",
    [
        (GROWTH, 25.0, "ACCEPT", []),
        (GROWTH, -25.0, "REJECT", ["CALC_MISMATCH"]),  # review of #62 (Trang): was ACCEPT
        (GROWTH_NO_100, -25.0, "REJECT", ["CALC_MISMATCH"]),
    ],
    ids=["right_sign", "increase_answered_negative", "increase_answered_negative_no_100"],
)
def test_e3b_holds_the_answer_sign_to_the_program(program, answer, verdict, codes):
    out = verify(e3b(), cand(program, answer))
    assert (out["verdict"], out["reason_codes"]) == (verdict, codes), out["checks"]
    assert out["ablation"] == "E3-B"


def test_e3b_does_not_check_the_direction_of_a_decrease_question():
    # Documented limitation: without the formula, "giảm 25%" (size of the decline) cannot be
    # told from a wrong sign, so E3-B does not check it; full P1 does (WRONG_FORMULA_ORDER).
    q = "Doanh thu thuần năm 2025 của XYZ giảm bao nhiêu phần trăm so với năm 2024?"
    out = verify(e3b(), cand(GROWTH, 25.0), q=q)
    assert out["verdict"] == "ACCEPT"
    assert "not checked" in out["checks"]["calculation"]["details"]["sign"]
