"""Tests for src/verifiers/formula_registry.py and src/verifiers/formula_check.py (issue #18).

Contract: FORMULA_POLICY v1.1 sections 2, 2.1, 4.1, 6, 8. Values are hypothetical.
"""

import json

import pytest

import src.verifiers.formula_registry as registry
from src.verifiers.calculation_check import calculation_check
from src.verifiers.check_result import FAIL, NOT_APPLICABLE, PASS, UNKNOWN, CheckContext
from src.verifiers.formula_check import formula_check
from src.verifiers.formula_registry import (
    REGISTRY,
    evaluate,
    is_ratio_minus_one,
    matches,
    operations_computed,
)
from src.verifiers.proposed_verifier import (
    IncompleteVerifierError,
    P1Verifier,
    default_checks,
    main,
)
from src.verifiers.question_spec import GoldLeakError, parse_question
from tests.p1_helpers import GP, REV, TA, candidate, context, ref

GROWTH_UP = "Doanh thu thuần năm 2025 của XYZ tăng bao nhiêu phần trăm so với năm 2024?"
GROWTH_DOWN = "Doanh thu thuần năm 2025 của XYZ giảm bao nhiêu phần trăm so với năm 2024?"
GROWTH_NEUTRAL = "Tốc độ tăng trưởng doanh thu thuần năm 2025 của XYZ so với năm 2024 là bao nhiêu phần trăm?"
GROWTH_LATER_BASE = "So với năm 2025, doanh thu thuần năm 2024 của XYZ giảm bao nhiêu phần trăm?"
DIFF_UP = "Doanh thu thuần năm 2025 của XYZ tăng bao nhiêu tỷ đồng so với năm 2024?"
DIFF_DOWN = "Doanh thu thuần năm 2025 của XYZ giảm bao nhiêu tỷ đồng so với năm 2024?"
DIFF_NEUTRAL = "Doanh thu thuần năm 2025 của XYZ chênh lệch bao nhiêu tỷ đồng so với năm 2024?"
MARGIN = "Biên lợi nhuận gộp năm 2024 của XYZ là bao nhiêu phần trăm?"
LOOKUP = "Doanh thu thuần của XYZ năm 2025 là bao nhiêu tỷ đồng?"


def op(name, *args):
    return {"op": name, "args": list(args)}


def const(x):
    return {"const": x}


C, P = ref(REV, 2025), ref(REV, 2024)  # compare, base of the 2024 -> 2025 questions


def growth(c, b, d):
    return op("mul", op("div", op("sub", c, b), d), const(100))


def fcheck(question, program, ctx=None):
    ctx = ctx or context()
    spec = parse_question("Q1", question, ctx)
    assert spec["status"] == "OK", spec
    return formula_check(CheckContext(spec, candidate(program=program), ctx))


def codes(result):
    return (result.status, list(result.reason_codes))


# ----------------------------------------------------------------- registry: same meaning, any text


@pytest.mark.parametrize(
    "program",
    [
        growth(C, P, P),
        op("mul", const(100), op("div", op("sub", C, P), P)),
        op("div", op("sub", C, P), P),  # no x100: percent vs fraction is the Unit check's
        op("sub", op("mul", op("div", C, P), const(100)), const(100)),  # c / b * 100 - 100
        op("mul", op("sub", op("div", C, P), const(1)), const(100)),  # (c / b - 1) * 100
        op("div", op("sub", op("mul", C, const(100)), op("mul", P, const(100))), P),
        op("div", op("mul", op("sub", C, P), const(100)), P),  # (c - b) * 100 / b
        op("mul", op("div", op("div", op("sub", C, P), const(1e9)), op("div", P, const(1e9))), const(100)),
    ],
    ids=["textbook", "100_first", "no_times_100", "ratio_times_100_minus_100", "ratio_minus_one", "scaled_operands", "times_100_in_numerator", "in_billions"],
)
def test_equivalent_growth_forms_match_with_the_right_roles(program):
    found = matches(evaluate(program), REGISTRY["growth"])
    assert any(m.assignment == {"compare": (REV, 2025), "base": (REV, 2024)} and m.k == 1 for m in found)


@pytest.mark.parametrize(
    "program, k",
    [
        (op("mul", growth(C, P, P), const(100)), 100),  # x100 twice: the second is arithmetic
        (op("mul", growth(C, P, P), const(0.01)), 0.01),
    ],
    ids=["times_100_twice", "times_0.01"],
)
def test_a_power_of_ten_slip_is_k_not_a_different_formula(program, k):
    # same formula, wrong scale: the Unit check reports it, not Formula
    (m,) = matches(evaluate(program), REGISTRY["growth"])
    assert m.k == pytest.approx(k)


@pytest.mark.parametrize(
    "program, computes",
    [
        (op("sub", C, P), ["difference"]),
        (op("mul", op("div", C, P), const(100)), ["share_margin"]),
        (op("div", op("add", C, P), const(2)), []),  # an average is not a registry formula
        (C, ["lookup"]),
    ],
    ids=["difference", "ratio", "average", "lookup"],
)
def test_what_a_program_computes(program, computes):
    assert operations_computed(evaluate(program)) == computes


def test_evaluation_is_deterministic():
    assert evaluate(growth(C, P, P)) == evaluate(growth(C, P, P))


@pytest.mark.parametrize(
    "program, expected",
    [
        (op("mul", op("sub", op("div", C, P), const(1)), const(100)), True),
        (op("sub", op("div", C, P), const(1)), True),
        (op("mul", const(100), op("sub", op("div", C, P), const(1))), True),
        (op("sub", C, const(1)), False),
        (op("div", C, const(1)), False),
        (op("mul", op("sub", op("div", C, P), const(1)), const(2)), False),
        (op("sub", op("div", ref(GP, 2025), P), const(1)), False),  # two items
        (op("sub", op("div", C, C), const(1)), False),  # one year
        (op("sub", op("div", C, P), const(2)), False),
    ],
    ids=["times_100", "bare", "100_first", "v_minus_1", "v_over_1", "times_2", "two_items", "same_year", "minus_2"],
)
def test_ratio_minus_one_shape(program, expected):
    assert is_ratio_minus_one(program) is expected


# ----------------------------------------------------------------- growth


def test_growth_correct_passes():
    r = fcheck(GROWTH_UP, growth(C, P, P))
    assert codes(r) == (PASS, [])
    assert r.details["roles"] == {"compare": [REV, 2025], "base": [REV, 2024]}


def test_growth_wrong_denominator():
    r = fcheck(GROWTH_UP, growth(C, P, C))
    assert codes(r) == (FAIL, ["WRONG_FORMULA_DENOMINATOR"])
    assert r.details["intended"]["compare"] == [REV, 2025]


def test_growth_reversed_order_for_an_increase_question():
    assert codes(fcheck(GROWTH_UP, growth(P, C, P))) == (FAIL, ["WRONG_FORMULA_ORDER"])


def test_growth_reversed_order_is_the_size_of_a_decrease():
    r = fcheck(GROWTH_DOWN, growth(P, C, P))
    assert codes(r) == (PASS, []) and "decrease" in r.details["note"]
    assert codes(fcheck(GROWTH_DOWN, growth(C, P, P))) == (PASS, [])


def test_growth_reversed_order_without_direction_is_wrong_order():
    # with no direction the result is signed compare - base (policy 2.1 item 2)
    r = fcheck(GROWTH_NEUTRAL, growth(P, C, P))
    assert codes(r) == (FAIL, ["WRONG_FORMULA_ORDER"]) and r.details["order"] == "base - compare"


def test_base_year_after_compare_year():
    # "So với năm 2025, ... năm 2024": base 2025, compare 2024
    assert codes(fcheck(GROWTH_LATER_BASE, growth(P, C, C))) == (PASS, [])
    assert codes(fcheck(GROWTH_LATER_BASE, growth(P, C, P))) == (FAIL, ["WRONG_FORMULA_DENOMINATOR"])


@pytest.mark.parametrize(
    "program, computes",
    [
        (op("sub", C, P), ["difference"]),
        (op("mul", op("div", C, P), const(100)), ["share_margin"]),
        (C, ["lookup"]),
    ],
    ids=["difference", "ratio_without_minus_one", "lookup"],
)
def test_growth_question_other_operation(program, computes):
    r = fcheck(GROWTH_UP, program)
    assert codes(r) == (FAIL, ["WRONG_FORMULA_OPERATION"]) and r.details["program_computes"] == computes


@pytest.mark.parametrize(
    "program",
    [
        growth(C, ref(REV, 2023), ref(REV, 2023)),  # wrong base year: Period's WRONG_PERIOD
        growth(P, ref(REV, 2023), ref(REV, 2023)),  # both years shifted
        growth(ref(GP, 2025), P, P),  # wrong item: Evidence's WRONG_OPERAND_ITEM
        growth(C, ref(REV, 2019), ref(REV, 2019)),  # year not in the table: Evidence
    ],
    ids=["wrong_base_year", "shifted_years", "wrong_item", "absent_year"],
)
def test_operand_errors_are_left_to_evidence_and_period(program):
    assert codes(fcheck(GROWTH_UP, program)) == (PASS, [])


def test_wrong_denominator_with_a_wrong_year_is_still_caught():
    assert codes(fcheck(GROWTH_UP, growth(C, ref(REV, 2023), C))) == (FAIL, ["WRONG_FORMULA_DENOMINATOR"])


def test_same_year_cells_with_no_exact_match_are_unresolved():
    r = fcheck(GROWTH_UP, growth(ref(GP, 2023), ref(TA, 2023), ref(TA, 2023)))
    assert r.status == NOT_APPLICABLE and "roles" in r.details["why"]


# ----------------------------------------------------------------- guard (policy 2.1)


def _with_value(item, year, value):
    ctx = context()
    for row in ctx["rows"]:
        if (row["item_code"], row["year"]) == (item, year):
            row["value"] = value
    return ctx


def test_growth_base_zero_abstains():
    r = fcheck(GROWTH_UP, growth(C, P, P), _with_value(REV, 2024, 0.0))
    assert codes(r) == (UNKNOWN, ["UNDEFINED_BASE_ZERO"])


def test_growth_negative_base_is_out_of_scope():
    assert codes(fcheck(GROWTH_UP, growth(C, P, P), _with_value(REV, 2024, -5.0))) == (UNKNOWN, ["OUT_OF_SCOPE_OPERATION"])


def test_guard_is_kept_next_to_a_formula_error():
    r = fcheck(GROWTH_UP, growth(C, P, C), _with_value(REV, 2024, 0.0))
    assert codes(r) == (FAIL, ["UNDEFINED_BASE_ZERO", "WRONG_FORMULA_DENOMINATOR"])


def test_share_whole_zero_abstains():
    r = fcheck(MARGIN, op("mul", op("div", ref(GP, 2024), ref(REV, 2024)), const(100)), _with_value(REV, 2024, 0))
    assert codes(r) == (UNKNOWN, ["UNDEFINED_BASE_ZERO"])


def test_guard_applies_without_a_program():
    assert codes(fcheck(GROWTH_UP, None, _with_value(REV, 2024, 0.0))) == (UNKNOWN, ["UNDEFINED_BASE_ZERO"])


# ----------------------------------------------------------------- difference, share, lookup


def test_difference():
    assert codes(fcheck(DIFF_UP, op("sub", C, P))) == (PASS, [])
    assert codes(fcheck(DIFF_UP, op("div", op("sub", C, P), const(1e9)))) == (PASS, [])
    assert codes(fcheck(DIFF_UP, op("sub", P, C))) == (FAIL, ["WRONG_FORMULA_ORDER"])
    assert codes(fcheck(DIFF_DOWN, op("sub", P, C))) == (PASS, [])
    assert codes(fcheck(DIFF_NEUTRAL, op("sub", P, C))) == (FAIL, ["WRONG_FORMULA_ORDER"])
    assert codes(fcheck(DIFF_UP, growth(C, P, P))) == (FAIL, ["WRONG_FORMULA_OPERATION"])


def test_share_margin():
    part, whole = ref(GP, 2024), ref(REV, 2024)
    assert codes(fcheck(MARGIN, op("mul", op("div", part, whole), const(100)))) == (PASS, [])
    assert codes(fcheck(MARGIN, op("mul", op("div", whole, part), const(100)))) == (FAIL, ["WRONG_FORMULA_DENOMINATOR"])
    assert codes(fcheck(MARGIN, op("div", op("sub", whole, part), whole))) == (FAIL, ["WRONG_FORMULA_OPERATION"])
    # whole of the wrong item (total assets): Evidence's WRONG_OPERAND_ITEM, the shape is right
    assert codes(fcheck(MARGIN, op("div", part, ref(TA, 2024)))) == (PASS, [])


def test_lookup():
    assert codes(fcheck(LOOKUP, C)) == (PASS, [])
    assert codes(fcheck(LOOKUP, op("div", C, const(1e9)))) == (PASS, [])
    assert codes(fcheck(LOOKUP, op("sub", C, P))) == (FAIL, ["WRONG_FORMULA_OPERATION"])


# ----------------------------------------------------------------- not assessable, isolation


@pytest.mark.parametrize(
    "program, why",
    [
        (None, "NO_PROGRAM"),
        (growth(const(500), const(400), const(400)), "no cell"),
        (op("add", C, const(7)), "UNIT_MISMATCH"),
    ],
    ids=["no_program", "constants_only", "not_evaluable"],
)
def test_not_assessable_programs(program, why):
    r = fcheck(GROWTH_UP, program)
    assert r.status == NOT_APPLICABLE and why in r.details["why"]


def test_spec_not_ok_is_not_applicable():
    ctx = context()
    spec = parse_question("Q1", "Doanh thu thuần của XYZ thay đổi thế nào?", ctx)
    assert spec["status"] != "OK"
    assert formula_check(CheckContext(spec, candidate(program=growth(C, P, P)), ctx)).status == NOT_APPLICABLE


def test_gold_in_candidate_is_refused():
    ctx = context()
    c = candidate(program=growth(C, P, P))
    c["gold_answer"] = 25
    with pytest.raises(GoldLeakError):
        formula_check(CheckContext(parse_question("Q1", GROWTH_UP, ctx), c, ctx))


def test_formula_check_ignores_the_answer():
    ctx = context()
    spec = parse_question("Q1", GROWTH_UP, ctx)
    results = set()
    for answer in (25.0, -3.0, None):
        c = candidate(program=growth(C, P, C))
        c["parsed_answer"] = answer
        r = formula_check(CheckContext(spec, c, ctx))
        results.add((r.status, r.reason_codes))
    assert results == {(FAIL, ("WRONG_FORMULA_DENOMINATOR",))}


# ----------------------------------------------------------------- constant 1 (#56 proposal)


RATIO_MINUS_ONE = op("mul", op("sub", op("div", C, P), const(1)), const(100))


def _calc(question, program, ctx=None):
    ctx = ctx or context()
    c = candidate(program=program)
    spec = parse_question("Q1", question, ctx)
    true = (2125 - 2124) / 2124 * 100
    c["parsed_answer"] = round(true, 2)
    return calculation_check(CheckContext(spec, c, ctx))


def test_constant_one_is_allowed_by_default_under_v1_3():
    assert registry.GROWTH_RATIO_MINUS_ONE_ALLOWED is True
    assert codes(_calc(GROWTH_UP, RATIO_MINUS_ONE)) == (PASS, [])


def test_constant_one_is_not_grounded_when_the_switch_is_off(monkeypatch):
    monkeypatch.setattr(registry, "GROWTH_RATIO_MINUS_ONE_ALLOWED", False)  # the v1.1/v1.2 rule
    assert _calc(GROWTH_UP, RATIO_MINUS_ONE).reason_codes == ("PROGRAM_NOT_GROUNDED",)
    assert codes(fcheck(GROWTH_UP, RATIO_MINUS_ONE)) == (PASS, [])  # the formula itself is right


def test_constant_one_in_the_registered_form_when_allowed(monkeypatch):
    monkeypatch.setattr(registry, "GROWTH_RATIO_MINUS_ONE_ALLOWED", True)
    r = _calc(GROWTH_UP, RATIO_MINUS_ONE)
    assert codes(r) == (PASS, []) and r.details["program_value"] == pytest.approx((2125 - 2124) / 2124 * 100)
    # anywhere else a 1 stays ungrounded
    assert "PROGRAM_NOT_GROUNDED" in _calc(GROWTH_UP, op("sub", C, const(1))).reason_codes
    assert "PROGRAM_NOT_GROUNDED" in _calc(MARGIN, op("sub", op("div", ref(GP, 2024), ref(REV, 2024)), const(1))).reason_codes


@pytest.mark.parametrize(
    "spec, program",
    [
        (GROWTH_UP, op("mul", growth(C, P, P), const(1))),  # growth times 1: not "ratio - 1"
        (GROWTH_UP, op("sub", const(1), op("div", P, C))),  # 1 - b/c
        (GROWTH_UP, op("sub", op("sub", op("div", C, P), const(1)), const(1))),  # two ones
        (GROWTH_UP, op("add", op("sub", op("div", C, P), const(1)), op("sub", C, C))),  # shape inside a bigger tree
        (DIFF_UP, op("sub", op("div", C, P), const(1))),  # registered form, but not a growth question
    ],
    ids=["times_one", "one_minus_ratio", "two_ones", "nested", "difference_question"],
)
def test_constant_one_only_in_the_registered_growth_structure(monkeypatch, spec, program):
    monkeypatch.setattr(registry, "GROWTH_RATIO_MINUS_ONE_ALLOWED", True)
    parsed = parse_question("Q1", spec, context())
    assert registry.growth_constant_one_allowed(parsed, program) is False
    assert "PROGRAM_NOT_GROUNDED" in _calc(spec, program).reason_codes


def test_constant_one_allowed_form_is_recognized_by_the_registry(monkeypatch):
    monkeypatch.setattr(registry, "GROWTH_RATIO_MINUS_ONE_ALLOWED", True)
    spec = parse_question("Q1", GROWTH_UP, context())
    swapped = op("sub", op("div", P, C), const(1))  # still growth: Formula reports the denominator
    assert registry.growth_constant_one_allowed(spec, RATIO_MINUS_ONE)
    assert registry.growth_constant_one_allowed(spec, swapped)
    assert codes(fcheck(GROWTH_UP, swapped)) == (FAIL, ["WRONG_FORMULA_DENOMINATOR"])
    monkeypatch.setattr(registry, "matches", lambda ev, formula: [])  # registry does not recognize it
    assert not registry.growth_constant_one_allowed(spec, RATIO_MINUS_ONE)


# ----------------------------------------------------------------- P1 end to end with the real formula check

B = 1e9
VALUES = {2023: 380 * B, 2024: 400 * B, 2025: 500 * B}


def policy8_table(years=(2023, 2024, 2025)):
    return {
        "table_id": "X_policy8",
        "ticker": "XYZ",
        "statement": "income_statement",
        "scope": "consolidated",
        "period_type": "annual",
        "years": list(years),
        "rows": [{"item_code": REV, "item_name": "Doanh số thuần", "year": y, "value": VALUES[y], "unit": "VND"} for y in years],
    }


def p1_cand(program, answer, unit="percent", scale=None):
    c = candidate(program=program)
    c.update(parsed_answer=answer, claimed_unit=unit, claimed_scale=scale)
    return c


@pytest.mark.parametrize(
    "program, answer, years, verdict, reason_codes",
    [
        (growth(C, P, P), 25.0, (2023, 2024, 2025), "ACCEPT", []),
        (growth(C, P, C), 20.0, (2023, 2024, 2025), "REJECT", ["WRONG_FORMULA_DENOMINATOR"]),
        (growth(C, ref(REV, 2023), ref(REV, 2023)), 31.6, (2023, 2024, 2025), "REJECT", ["WRONG_PERIOD"]),
        (growth(C, P, P), 30.0, (2023, 2024, 2025), "REJECT", ["CALC_MISMATCH"]),
        (growth(C, P, P), 0.25, (2023, 2024, 2025), "REJECT", ["WRONG_UNIT_SCALE"]),
        (growth(C, P, P), 25.0, (2023, 2025), "ABSTAIN", ["MISSING_EVIDENCE"]),
    ],
    ids=["correct", "wrong_denominator", "wrong_year", "wrong_arithmetic", "wrong_scale", "missing_evidence"],
)
def test_policy_section_8_with_the_real_formula_check(program, answer, years, verdict, reason_codes):
    """FORMULA_POLICY 8, column P1, with every check real (no stand-in)."""
    out = P1Verifier(default_checks()).verify("Q1", GROWTH_UP, p1_cand(program, answer), policy8_table(years))
    assert (out["verdict"], out["reason_codes"]) == (verdict, reason_codes), out["checks"]


def test_b2_blind_spots_are_caught_by_p1():
    v = P1Verifier(default_checks())
    # reversed order for an increase: B2 compares magnitudes and accepts -25 as 25
    out = v.verify("Q1", GROWTH_UP, p1_cand(growth(P, C, P), 25.0), policy8_table())
    assert (out["verdict"], out["reason_codes"]) == ("REJECT", ["WRONG_FORMULA_ORDER"])
    # the same program answers a decrease question correctly
    ctx = policy8_table()
    for row in ctx["rows"]:
        row["value"] = {2023: 380 * B, 2024: 500 * B, 2025: 400 * B}[row["year"]]
    out = v.verify("Q1", GROWTH_DOWN, p1_cand(growth(P, C, P), 20.0), ctx)
    assert out["verdict"] == "ACCEPT", out["checks"]


def test_default_checks_build_the_full_verifier():
    v = P1Verifier(default_checks())
    assert v.enabled == ("question_spec", "formula", "evidence", "period", "calculation", "unit")
    with pytest.raises(IncompleteVerifierError, match=r"\['formula'\]"):
        P1Verifier(default_checks(formula=None))


def test_e3_b_leaves_the_formula_check_out():
    checks = default_checks()
    del checks["formula"]
    out = P1Verifier(checks, ablation="E3-B").verify("Q1", GROWTH_UP, p1_cand(growth(C, P, C), 20.0), policy8_table())
    assert out["verdict"] == "ACCEPT" and out["verifier_version"] == "P1_v1.0-E3-B"


def test_cli_runs_full_p1(tmp_path):
    inputs = tmp_path / "in.jsonl"
    inputs.write_text(json.dumps({"question_id": "Q1", "question_vi": GROWTH_UP, "visible_context": policy8_table()}) + "\n", encoding="utf-8")
    cands = tmp_path / "c.jsonl"
    good, bad = p1_cand(growth(C, P, P), 25.0), p1_cand(growth(C, P, C), 20.0)
    bad["candidate_id"] = "C2"
    cands.write_text(json.dumps(good) + "\n" + json.dumps(bad) + "\n", encoding="utf-8")
    out = tmp_path / "o.jsonl"
    assert main(["--inputs", str(inputs), "--candidates", str(cands), "--out", str(out)]) == 0
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [(r["verdict"], r["reason_codes"]) for r in rows] == [("ACCEPT", []), ("REJECT", ["WRONG_FORMULA_DENOMINATOR"])]


# ----------------------------------------------------------------- review checklist (P1 end to end)
# Every case runs the full P1 on the policy 8 table (2024 = 400 tỷ, 2025 = 500 tỷ).

LOOKUP_Q = "Doanh thu thuần của XYZ năm 2025 là bao nhiêu tỷ đồng?"
MARGIN_Q = "Biên lợi nhuận gộp năm 2024 của XYZ là bao nhiêu phần trăm?"
DECREASING = {2023: 380 * B, 2024: 500 * B, 2025: 400 * B}


def p1_table(values=None, years=(2023, 2024, 2025)):
    ctx = policy8_table(years)
    if values:
        for row in ctx["rows"]:
            row["value"] = values[row["year"]]
    ctx["rows"].append({"item_code": GP, "item_name": "Lãi gộp", "year": 2024, "value": 100 * B, "unit": "VND"})
    return ctx


def p1(question, program, answer, unit="percent", scale=None, ctx=None):
    out = P1Verifier(default_checks()).verify("Q1", question, p1_cand(program, answer, unit, scale), ctx or p1_table())
    return out["verdict"], out["reason_codes"]


MARGIN_PROGRAM = op("mul", op("div", ref(GP, 2024), P), const(100))


@pytest.mark.parametrize(
    "question, program, answer, unit, scale, ctx, expected",
    [
        (GROWTH_UP, growth(C, P, P), 25.0, "percent", None, None, ("ACCEPT", [])),
        (GROWTH_UP, op("mul", growth(C, P, P), const(100)), 25.0, "percent", None, None, ("REJECT", ["WRONG_UNIT_SCALE"])),
        (LOOKUP_Q, op("mul", C, const(100)), 500.0, "VND", "billion", None, ("REJECT", ["WRONG_UNIT_SCALE"])),
        (GROWTH_UP, growth(C, P, P), -25.0, "percent", None, None, ("REJECT", ["CALC_MISMATCH"])),
        (LOOKUP_Q, op("neg", C), -500.0, "VND", "billion", None, ("REJECT", ["WRONG_FORMULA_OPERATION"])),
        (LOOKUP_Q, C, -500.0, "VND", "billion", None, ("REJECT", ["CALC_MISMATCH"])),
        (MARGIN_Q, op("neg", MARGIN_PROGRAM), -25.0, "percent", None, None, ("REJECT", ["WRONG_FORMULA_OPERATION"])),
        (MARGIN_Q, MARGIN_PROGRAM, -25.0, "percent", None, None, ("REJECT", ["CALC_MISMATCH"])),
        (GROWTH_NEUTRAL, growth(P, C, P), 25.0, "percent", None, None, ("REJECT", ["WRONG_FORMULA_ORDER"])),
        (GROWTH_DOWN, growth(C, P, P), 25.0, "percent", None, None, ("REJECT", ["WRONG_FORMULA_ORDER"])),
        (GROWTH_DOWN, growth(P, C, P), 20.0, "percent", None, p1_table(DECREASING), ("ACCEPT", [])),
        (GROWTH_DOWN, growth(C, P, P), 20.0, "percent", None, p1_table(DECREASING), ("ACCEPT", [])),
        (GROWTH_DOWN, growth(C, P, P), -20.0, "percent", None, p1_table(DECREASING), ("ACCEPT", [])),
        (GROWTH_UP, growth(C, P, P), 25.0, "percent", None, p1_table(years=(2023, 2025)), ("ABSTAIN", ["MISSING_EVIDENCE"])),
        (GROWTH_UP, growth(C, P, C), 20.0, "percent", None, p1_table(years=(2023, 2025)), ("REJECT", ["WRONG_FORMULA_DENOMINATOR", "MISSING_EVIDENCE"])),
    ],
    ids=[
        "growth_correct",
        "growth_times_100_twice",
        "lookup_times_100",
        "increase_answered_negative",
        "lookup_negated_program",
        "lookup_negative_answer",
        "share_negated_program",
        "share_negative_answer",
        "neutral_growth_reversed",
        "decrease_asked_data_increased",
        "decrease_as_base_minus_compare",
        "decrease_as_positive_size",
        "decrease_as_signed_result",
        "missing_evidence_only",
        "missing_evidence_and_formula_error",
    ],
)
def test_review_checklist(question, program, answer, unit, scale, ctx, expected):
    assert p1(question, program, answer, unit, scale, ctx) == expected


# A "decrease" question needs a real decline (policy 2.1 item 2: "giảm thì compare < base").
# Then the answer may be the signed result or the size of the decrease; on rising data every
# answer claims a decrease that did not happen (review of PR #62).
@pytest.mark.parametrize(
    "question, program, answer, unit, scale, ctx, expected",
    [
        (GROWTH_DOWN, growth(C, P, P), -25.0, "percent", None, None, ("REJECT", ["WRONG_FORMULA_ORDER"])),
        (GROWTH_DOWN, growth(P, C, P), 25.0, "percent", None, None, ("REJECT", ["WRONG_FORMULA_ORDER"])),  # (b - c) / b = -25
        (GROWTH_DOWN, growth(P, C, P), -25.0, "percent", None, None, ("REJECT", ["WRONG_FORMULA_ORDER"])),
        (DIFF_DOWN, op("sub", C, P), 100.0, "VND", "billion", None, ("REJECT", ["WRONG_FORMULA_ORDER"])),
        (DIFF_DOWN, op("sub", C, P), -100.0, "VND", "billion", None, ("REJECT", ["WRONG_FORMULA_ORDER"])),
        (DIFF_DOWN, op("sub", P, C), 100.0, "VND", "billion", None, ("REJECT", ["WRONG_FORMULA_ORDER"])),
        (DIFF_DOWN, op("sub", C, P), 100.0, "VND", "billion", p1_table(DECREASING), ("ACCEPT", [])),
        (DIFF_DOWN, op("sub", C, P), -100.0, "VND", "billion", p1_table(DECREASING), ("ACCEPT", [])),
        (DIFF_DOWN, op("sub", P, C), 100.0, "VND", "billion", p1_table(DECREASING), ("ACCEPT", [])),
        # -100 is the signed compare - base, the program's size form is oriented by k = -1
        (DIFF_DOWN, op("sub", P, C), -100.0, "VND", "billion", p1_table(DECREASING), ("ACCEPT", [])),
        (DIFF_DOWN, op("sub", C, P), 50.0, "VND", "billion", p1_table(DECREASING), ("REJECT", ["CALC_MISMATCH"])),
    ],
    ids=[
        "growth_signed_answer_on_rise",
        "growth_base_minus_compare_on_rise",
        "growth_base_minus_compare_negative_on_rise",
        "difference_size_on_rise",
        "difference_signed_on_rise",
        "difference_base_minus_compare_on_rise",
        "difference_size_on_decline",
        "difference_signed_on_decline",
        "difference_base_minus_compare_on_decline",
        "difference_base_minus_compare_negative_on_decline",
        "difference_wrong_size_on_decline",
    ],
)
def test_decrease_needs_a_real_decline(question, program, answer, unit, scale, ctx, expected):
    assert p1(question, program, answer, unit, scale, ctx) == expected


# NO_ANSWER (FORMULA_POLICY v1.2, #56): no usable answer is REJECT, whatever else is missing.
@pytest.mark.parametrize(
    "program, answer, ctx, expected",
    [
        (growth(C, P, P), None, None, ("REJECT", ["NO_ANSWER"])),
        (None, None, None, ("REJECT", ["NO_PROGRAM", "NO_ANSWER", "MISSING_EVIDENCE"])),  # nothing cited
        (growth(C, P, P), 10**400, None, ("REJECT", ["NO_ANSWER"])),
        (growth(C, P, P), None, p1_table(years=(2023, 2025)), ("REJECT", ["NO_ANSWER", "MISSING_EVIDENCE"])),
        (growth(C, P, P), None, p1_table({2023: 380 * B, 2024: 0.0, 2025: 500 * B}), ("REJECT", ["NO_ANSWER", "UNDEFINED_BASE_ZERO"])),
    ],
    ids=["program_no_answer", "nothing", "answer_too_large_for_a_float", "missing_evidence", "zero_base"],
)
def test_no_answer_rejects(program, answer, ctx, expected):
    verdict, reason_codes = p1(GROWTH_UP, program, answer, ctx=ctx)
    assert (verdict, sorted(reason_codes)) == (expected[0], sorted(expected[1]))


def test_required_cell_with_null_value_is_missing_evidence():
    ctx = p1_table({2023: 380 * B, 2024: None, 2025: 500 * B})
    assert p1(GROWTH_UP, growth(C, P, P), 25.0, ctx=ctx) == ("ABSTAIN", ["MISSING_EVIDENCE"])
    # a provable error is still REJECT, a null cell does not hide it
    assert p1(GROWTH_UP, growth(C, P, C), 20.0, ctx=ctx)[0] == "REJECT"


@pytest.mark.parametrize(
    "program, answer, values",
    [
        (growth(C, P, P), 10**400, None),
        (op("add", C, const(10**400)), 25.0, None),
        (op("mul", C, const(-(10**400))), 25.0, None),
        (op("div", op("sub", C, P), P), 25.0, {2023: 380 * B, 2024: 1.0, 2025: 1e307}),
    ],
    ids=["huge_answer", "huge_constant", "huge_negative_constant", "overflow_in_percent"],
)
def test_numbers_too_large_for_a_float_never_crash(program, answer, values):
    out = P1Verifier(default_checks()).verify("Q1", GROWTH_UP, p1_cand(program, answer), p1_table(values))
    json.dumps(out, allow_nan=False)
    assert out["verdict"] == "REJECT" and out["reason_codes"]


def test_review_checklist_ratio_minus_one_accepts_once_allowed(monkeypatch):
    program = op("mul", op("sub", op("div", C, P), const(1)), const(100))
    assert p1(GROWTH_UP, program, 25.0) == ("ACCEPT", [])  # FORMULA_POLICY v1.3 4.1
    monkeypatch.setattr(registry, "GROWTH_RATIO_MINUS_ONE_ALLOWED", False)
    assert p1(GROWTH_UP, program, 25.0) == ("ABSTAIN", ["PROGRAM_NOT_GROUNDED"])


def test_review_checklist_missing_evidence_and_wrong_period_rejects():
    ctx = p1_table(years=(2023, 2025))  # 2024 missing; the candidate uses 2023, which exists
    assert p1(GROWTH_UP, growth(C, ref(REV, 2023), ref(REV, 2023)), 31.6, ctx=ctx)[0] == "REJECT"


# ----------------------------------------------------------------- signs and directions in real data


def values_table(rev, gp):
    """Policy 8 shape with chosen values: rev and gp map year -> tỷ VND."""
    ctx = policy8_table()
    ctx["rows"] = [
        {"item_code": code, "item_name": name, "year": y, "value": v * B, "unit": "VND"}
        for code, name, series in ((REV, "Doanh số thuần", rev), (GP, "Lãi gộp", gp))
        for y, v in series.items()
    ]
    return ctx


GP_LOSS_TO_PROFIT = {2023: 10, 2024: -100, 2025: 50}
REV_FLAT = {2023: 380, 2024: 400, 2025: 400}
REV_DOWN = {2023: 380, 2024: 500, 2025: 400}
GP_LOOKUP_Q = "Lãi gộp của XYZ năm 2024 là bao nhiêu tỷ đồng?"
GP_DIFF_Q = "Lãi gộp năm 2025 của XYZ tăng bao nhiêu tỷ đồng so với năm 2024?"
GP_GROWTH_Q = "Lãi gộp năm 2025 của XYZ tăng bao nhiêu phần trăm so với năm 2024?"
G, GPB = ref(GP, 2025), ref(GP, 2024)


@pytest.mark.parametrize(
    "question, program, answer, unit, scale, rev, gp, expected",
    [
        # negative profit
        (GP_LOOKUP_Q, GPB, -100.0, "VND", "billion", REV_DOWN, GP_LOSS_TO_PROFIT, ("ACCEPT", [])),
        (GP_LOOKUP_Q, GPB, 100.0, "VND", "billion", REV_DOWN, GP_LOSS_TO_PROFIT, ("REJECT", ["CALC_MISMATCH"])),
        (GP_DIFF_Q, op("sub", G, GPB), 150.0, "VND", "billion", REV_DOWN, GP_LOSS_TO_PROFIT, ("ACCEPT", [])),
        (GP_DIFF_Q, op("sub", G, GPB), -150.0, "VND", "billion", REV_DOWN, GP_LOSS_TO_PROFIT, ("REJECT", ["CALC_MISMATCH"])),
        # growth from a negative base is out of scope (policy 2.1 item 3)
        (GP_GROWTH_Q, growth(G, GPB, GPB), -150.0, "percent", None, REV_DOWN, GP_LOSS_TO_PROFIT, ("ABSTAIN", ["OUT_OF_SCOPE_OPERATION"])),
        # a negative ratio is valid when signed correctly: gross margin 2024 = -100 / 500 = -20%
        (MARGIN_Q, MARGIN_PROGRAM, -20.0, "percent", None, REV_DOWN, GP_LOSS_TO_PROFIT, ("ACCEPT", [])),
        (MARGIN_Q, MARGIN_PROGRAM, 20.0, "percent", None, REV_DOWN, GP_LOSS_TO_PROFIT, ("REJECT", ["CALC_MISMATCH"])),
        # decreasing data, "increase" wording: the signed answer is right, a positive one is not
        (GROWTH_UP, growth(C, P, P), -20.0, "percent", None, REV_DOWN, GP_LOSS_TO_PROFIT, ("ACCEPT", [])),
        (GROWTH_UP, growth(C, P, P), 20.0, "percent", None, REV_DOWN, GP_LOSS_TO_PROFIT, ("REJECT", ["CALC_MISMATCH"])),
        (DIFF_DOWN, op("sub", P, C), 100.0, "VND", "billion", REV_DOWN, GP_LOSS_TO_PROFIT, ("ACCEPT", [])),
        # unchanged data: 0 has no sign, whatever the wording
        (GROWTH_UP, growth(C, P, P), 0.0, "percent", None, REV_FLAT, GP_LOSS_TO_PROFIT, ("ACCEPT", [])),
        (GROWTH_DOWN, growth(C, P, P), 0.0, "percent", None, REV_FLAT, GP_LOSS_TO_PROFIT, ("ACCEPT", [])),
        (DIFF_UP, op("sub", C, P), 0.0, "VND", "billion", REV_FLAT, GP_LOSS_TO_PROFIT, ("ACCEPT", [])),
        (GROWTH_UP, growth(C, P, P), 5.0, "percent", None, REV_FLAT, GP_LOSS_TO_PROFIT, ("REJECT", ["CALC_MISMATCH"])),
    ],
    ids=[
        "loss_lookup",
        "loss_lookup_sign_dropped",
        "loss_to_profit_difference",
        "loss_to_profit_difference_negated",
        "growth_from_negative_base",
        "negative_margin",
        "negative_margin_sign_dropped",
        "decrease_signed_answer",
        "decrease_answered_as_increase",
        "decrease_wording_base_minus_compare",
        "flat_growth_increase_wording",
        "flat_growth_decrease_wording",
        "flat_difference",
        "flat_growth_nonzero_answer",
    ],
)
def test_signs_in_real_data(question, program, answer, unit, scale, rev, gp, expected):
    assert p1(question, program, answer, unit, scale, values_table(rev, gp)) == expected


@pytest.mark.parametrize(
    "question",
    [
        "Biên lợi nhuận gộp năm 2024 của XYZ là bao nhiêu phần trăm?",
        "Biên lãi gộp năm 2024 của XYZ là bao nhiêu phần trăm?",
        "Tỷ suất lợi nhuận gộp năm 2024 của XYZ là bao nhiêu phần trăm?",
        "Lãi gộp năm 2024 của XYZ chiếm bao nhiêu phần trăm doanh thu thuần?",
    ],
)
def test_gross_margin_phrasings_give_one_spec_and_one_verdict(question):
    ctx = values_table(REV_DOWN, {2023: 10, 2024: 125, 2025: 50})
    spec = parse_question("Q1", question, ctx)
    roles = {(r["role"], r["item"]["item_code"], r["period"]["year"]) for r in spec["operand_requirements"]}
    assert (spec["status"], spec["operation"], roles) == ("OK", "share_margin", {("part", GP, 2024), ("whole", REV, 2024)})
    assert p1(question, MARGIN_PROGRAM, 25.0, ctx=ctx) == ("ACCEPT", [])


def test_share_phrasing_outside_the_registry_stays_out_of_scope():
    # "chiếm" with a pair the registry does not list (gross profit in total assets)
    ctx = p1_table()
    ctx["rows"].append({"item_code": TA, "item_name": "TỔNG TÀI SẢN", "year": 2024, "value": 900 * B, "unit": "VND"})
    spec = parse_question("Q1", "Lãi gộp năm 2024 của XYZ chiếm bao nhiêu phần trăm tổng tài sản?", ctx)
    assert spec["status"] == "OUT_OF_SCOPE"


# ----------------------------------------------------------------- rule 8: the match must hold on the table
# Counterexample from the review of #62 (Long): growth + 1e-16 * (c/b)^6. On the registry's
# synthetic draws c/b is near 1, the extra term is ~1e-15 and the registry finds growth with
# k = 1; on a table with B = 1, C = 1000 it adds 100, so the program gives 109900%, not 99900%.
def _ratio():
    return op("div", C, P)


LONG_62 = op("mul", op("add", op("div", op("sub", C, P), P),
                      op("mul", op("div", const(100), op("mul", const(1_000_000_000), const(1_000_000_000))),
                         op("mul", op("mul", op("mul", _ratio(), _ratio()), _ratio()),
                            op("mul", op("mul", _ratio(), _ratio()), _ratio())))),
             const(100))
STEEP = {2023: 1.0, 2024: 1.0, 2025: 1000.0}  # raw VND, as in the review


def test_a_term_that_vanishes_on_the_draws_is_caught_on_the_table():
    ctx = p1_table(STEEP)
    out = fcheck(GROWTH_UP, LONG_62, ctx)
    assert out.status == FAIL and out.reason_codes == ("WRONG_FORMULA_OPERATION",)
    assert out.details["on_table"]["program"] == pytest.approx(1099.0)
    assert out.details["on_table"]["formula_times_k"] == pytest.approx(999.0)
    assert p1(GROWTH_UP, LONG_62, 109900.0, ctx=ctx) == ("REJECT", ["WRONG_FORMULA_OPERATION"])


def test_the_true_growth_on_the_same_table_passes():
    ctx = p1_table(STEEP)
    assert fcheck(GROWTH_UP, growth(C, P, P), ctx).status == PASS
    assert p1(GROWTH_UP, growth(C, P, P), 99900.0, ctx=ctx) == ("ACCEPT", [])


def test_a_term_that_is_negligible_on_the_table_too_passes():
    # c/b = 1.25: the extra term is ~4e-16, far below rounding; the result is the growth.
    ctx = p1_table({2023: 380 * B, 2024: 400 * B, 2025: 500 * B})
    assert fcheck(GROWTH_UP, LONG_62, ctx).status == PASS


@pytest.mark.parametrize(
    "question, program, answer, unit, scale",
    [
        (GROWTH_DOWN, op("mul", op("sub", op("div", C, P), const(1)), const(100)), 0.0, "percent", None),
        (GROWTH_DOWN, growth(C, P, P), 0.0, "percent", None),
        (DIFF_DOWN, op("div", op("sub", op("mul", C, const(1000)), op("mul", P, const(1000))), const(1000)), 0.0, "VND", "billion"),
    ],
    ids=["ratio_minus_one", "growth", "difference_with_scale_constants"],
)
def test_unchanged_data_answered_zero_still_accepts(question, program, answer, unit, scale):
    # Policy 2.1 (21/12): a result of 0 has no relative scale; rule 8 must not reject rounding.
    ctx = p1_table({2023: 380 * B, 2024: 400 * B, 2025: 400 * B})
    assert fcheck(question, program, ctx).status == PASS
    assert p1(question, program, answer, unit, scale, ctx=ctx) == ("ACCEPT", [])


def test_an_extra_term_below_a_share_of_huge_operands_is_still_caught():
    # Long, #62 review 22/12: B = 10^15 VND, C = B + 1000. The term B * 10^-12 adds 1000 VND,
    # within 1e-9 of the operands (10^6 VND) but far above their float rounding (~0.1 VND).
    big = 1e15
    ctx = p1_table({2023: 380 * B, 2024: big, 2025: big + 1000})
    tricked = op("add", op("sub", C, P),
                 op("mul", P, op("div", const(1000), op("mul", const(1_000_000), const(1_000_000_000)))))
    out = fcheck(DIFF_UP, tricked, ctx)
    assert out.status == FAIL and out.reason_codes == ("WRONG_FORMULA_OPERATION",)
    assert out.details["on_table"]["program"] == pytest.approx(2000.0)
    assert out.details["on_table"]["formula_times_k"] == pytest.approx(1000.0)
    assert p1(DIFF_UP, tricked, 2000.0, "VND", "unit", ctx=ctx) == ("REJECT", ["WRONG_FORMULA_OPERATION"])
    assert p1(DIFF_UP, op("sub", C, P), 1000.0, "VND", "unit", ctx=ctx) == ("ACCEPT", [])


@pytest.mark.parametrize("question", [GROWTH_UP, GROWTH_DOWN])
@pytest.mark.parametrize("answer", [0.05, -0.05])
def test_unchanged_data_answered_nonzero_rejects(question, answer):
    # Policy 2.1 (21/12): on unchanged data only 0 is right; B2's tolerance does not apply.
    ctx = p1_table({2023: 380 * B, 2024: 400 * B, 2025: 400 * B})
    assert p1(question, growth(C, P, P), answer, ctx=ctx) == ("REJECT", ["CALC_MISMATCH"])


@pytest.mark.parametrize("answer", [5.0, -5.0, 0.001])
def test_unchanged_difference_answered_nonzero_rejects(answer):
    ctx = p1_table({2023: 380 * B, 2024: 400 * B, 2025: 400 * B})
    assert p1(DIFF_DOWN, op("sub", C, P), answer, "VND", "billion", ctx=ctx) == ("REJECT", ["CALC_MISMATCH"])


def test_an_extra_term_below_float_rounding_is_caught_on_the_answer():
    # Long, #62 review 22/12 (F1'): B = 10^15, C = B + 10. The extra 10 VND is below the
    # float rounding of B, so the Formula check passes; the answer (20) is held to the
    # formula's own result on the table (10) with the policy 5 tolerance.
    big = 1e15
    ctx = p1_table({2023: 380 * B, 2024: big, 2025: big + 10})
    tricked = op("add", op("sub", C, P),
                 op("mul", P, op("div", op("mul", const(100), const(100)),
                                 op("mul", const(1_000_000_000), const(1_000_000_000)))))
    assert fcheck(DIFF_UP, tricked, ctx).status == PASS
    assert p1(DIFF_UP, tricked, 20.0, "VND", "unit", ctx=ctx) == ("REJECT", ["CALC_MISMATCH"])
    assert p1(DIFF_UP, op("sub", C, P), 10.0, "VND", "unit", ctx=ctx) == ("ACCEPT", [])


@pytest.mark.parametrize("answer, expected", [(0.05, ("REJECT", ["CALC_MISMATCH"])), (0.0, ("ACCEPT", []))])
def test_unchanged_data_is_read_from_the_cells_not_the_program(answer, expected):
    # Long, #62 review 22/12 (F2'): B = C = 400 with LONG_62, whose extra term keeps the
    # program a hair off 0; the unchanged data are read from the two cells of the spec.
    ctx = p1_table({2023: 380 * B, 2024: 400 * B, 2025: 400 * B})
    assert p1(GROWTH_UP, LONG_62, answer, ctx=ctx) == expected


STEADY = {2023: 380 * B, 2024: 400 * B, 2025: 500 * B}


@pytest.mark.parametrize(
    "question, program, answer, unit, scale",
    [
        (GROWTH_UP, growth(ref(REV, 2023), P, P), -5.0, "percent", None),
        (DIFF_UP, op("sub", ref(REV, 2023), P), -20.0, "VND", "billion"),
        (DIFF_DOWN, op("sub", ref(REV, 2023), P), -20.0, "VND", "billion"),
    ],
    ids=["growth", "difference", "difference_decrease"],
)
def test_a_wrong_compare_year_is_the_period_error_only(question, program, answer, unit, scale):
    # #27, DEV 22/12: compare year 2023 instead of 2025 put the compare cell before the base
    # in time; the chronological reading alone made it a denominator / order error too.
    ctx = p1_table(STEADY)
    assert fcheck(question, program, ctx).status == PASS
    assert p1(question, program, answer, unit, scale, ctx=ctx) == ("REJECT", ["WRONG_PERIOD"])


def test_both_years_shifted_is_still_the_period_error_only():
    ctx = p1_table(STEADY)
    program = growth(P, ref(REV, 2023), ref(REV, 2023))
    assert fcheck(GROWTH_UP, program, ctx).status == PASS
    assert p1(GROWTH_UP, program, 400 / 380 * 100 - 100, ctx=ctx) == ("REJECT", ["WRONG_PERIOD"])


def test_reversed_order_on_the_spec_cells_is_still_caught():
    ctx = p1_table(STEADY)
    assert p1(DIFF_UP, op("sub", P, C), 100.0, "VND", "billion", ctx=ctx) == ("REJECT", ["WRONG_FORMULA_ORDER"])


def test_an_answer_that_follows_the_reversed_program_is_one_error():
    # #27, DEV 22/12: base - compare answered with its own negative value is the order error
    # only; an answer of the wrong sign for the right program is still CALC_MISMATCH.
    ctx = p1_table(STEADY)
    assert p1(DIFF_UP, op("sub", P, C), -100.0, "VND", "billion", ctx=ctx) == ("REJECT", ["WRONG_FORMULA_ORDER"])
    assert p1(DIFF_UP, op("sub", C, P), -100.0, "VND", "billion", ctx=ctx) == ("REJECT", ["CALC_MISMATCH"])


def test_an_ablation_drops_its_error_class_and_no_other_check_takes_it_over():
    # FORMULA_POLICY P9 (22/12, option (a)): an answer off by a scale factor is the Unit
    # check's; with Unit off (E3-C) Calculation still leaves it to Unit, so E3-C ACCEPTs what
    # B2 REJECTs. As on the 40 D3 candidates (DEV): 8 such cases.
    from src.verifiers.calculation import run_b2
    from src.verifiers.proposed_verifier import ABLATIONS

    ctx = p1_table(STEADY)
    cand = p1_cand(op("sub", C, P), 100e9, "VND", "billion")  # 100 tỷ written as 100e9 tỷ
    assert p1(DIFF_UP, op("sub", C, P), 100e9, "VND", "billion", ctx=ctx) == ("REJECT", ["WRONG_UNIT_SCALE"])
    checks = {n: f for n, f in default_checks().items() if n not in ABLATIONS["E3-C"]}
    e3c = P1Verifier(checks, ablation="E3-C").verify("Q1", DIFF_UP, cand, ctx)
    assert e3c["verdict"] == "ACCEPT"
    assert run_b2(cand, ctx)["verdict"] == "REJECT"


def _ablated(ablation, question, program, answer, unit="percent", scale=None, ctx=None):
    from src.verifiers.proposed_verifier import ABLATIONS

    checks = {n: f for n, f in default_checks().items() if n not in ABLATIONS[ablation]}
    out = P1Verifier(checks, ablation=ablation).verify("Q1", question, p1_cand(program, answer, unit, scale), ctx or p1_table(STEADY))
    return out["verdict"], out["reason_codes"]


def test_p9_a_check_keeps_its_own_rules_when_another_is_off():
    # FORMULA_POLICY P9 as implemented (review of #75): nothing is added or changed by an
    # ablation. A scale factor left in the program is the Formula check's own rule, so E3-C
    # (Unit off) still rejects it; Calculation leaves a program off by a power of ten to
    # Formula only when Formula ran, so E3-B (Formula off) reports it as CALC_MISMATCH.
    twice = op("mul", growth(C, P, P), const(100))  # x100 twice: 2500 for a 25% growth
    assert p1(GROWTH_UP, twice, 2500.0, ctx=p1_table(STEADY)) == ("REJECT", ["WRONG_UNIT_SCALE"])
    assert _ablated("E3-C", GROWTH_UP, twice, 2500.0) == ("REJECT", ["WRONG_UNIT_SCALE"])
    # The difference added up ten times, answered with the formula's own value (100 tỷ): no
    # scale constant, so P1 has Formula's WRONG_FORMULA_OPERATION alone; without Formula the
    # factor 10 is Calculation's mismatch.
    diff = op("sub", C, P)
    two = op("add", diff, diff)
    eight = op("add", op("add", two, two), op("add", two, two))
    tenfold = op("add", eight, two)  # 20 leaves, depth 5: within the executor's limits
    assert p1(DIFF_UP, tenfold, 100.0, "VND", "billion", ctx=p1_table(STEADY)) == ("REJECT", ["WRONG_FORMULA_OPERATION"])
    assert _ablated("E3-B", DIFF_UP, tenfold, 100.0, "VND", "billion") == ("REJECT", ["CALC_MISMATCH"])
