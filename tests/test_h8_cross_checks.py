"""Supplementary review tests for LM02-H8, intended for the repository's tests/ folder.

Run: python -m pytest -q tests/test_h8_cross_checks.py
Executor only: add -k executor. The remaining checks expect the full #18 branch.
Tests marked by name "option_b" assume the group adopts option (b) in #56.
No candidate or question is loaded from the evaluation split.
"""

import pytest

from src.verifiers import calculation as calc


def _sum_tree(n):
    if n == 1:
        return {"const": 1}
    return {"op": "add", "args": [_sum_tree(n // 2), _sum_tree(n - n // 2)]}


def test_executor_leaf_limit_independent_of_depth():
    assert calc.MAX_LEAVES == 20
    assert calc.MAX_LEAVES.bit_length() + 1 <= calc.MAX_DEPTH
    good = calc.execute(_sum_tree(20), {})
    assert good.ok and good.value == 20
    bad = calc.execute(_sum_tree(21), {})
    assert bad.error_code == "INVALID_EXPR", bad


@pytest.mark.parametrize("expr", ["(C-B)/B*100", "(C-B)*100/B", "100*(C-B)/B"])
@pytest.mark.parametrize("base,compare,points", [(400, 500, 25), (500, 400, -20)])
def test_executor_equivalent_growth(expr, base, compare, points):
    names = {name: {"item_code": "rev", "year": year} for name, year in [("B", 2024), ("C", 2025)]}
    cells = {
        ("rev", 2024): calc.Cell(base * 1e9, "VND"),
        ("rev", 2025): calc.Cell(compare * 1e9, "VND"),
    }
    result = calc.execute(calc.expression_to_program(expr, names), cells)
    assert result.ok and result.unit in {"ratio", "percent"}
    assert result.value_base * 100 == pytest.approx(points)


@pytest.fixture
def h8():
    # Reuse policy 8 inputs and helper functions. No check is mocked.
    from tests import test_formula_check as h

    return h


def _full(h, question, program, answer, ctx, unit="percent", scale=None):
    candidate = h.p1_cand(program, answer, unit, scale)
    return h.P1Verifier(h.default_checks()).verify("Q1", question, candidate, ctx)


@pytest.mark.parametrize("operation", ["growth", "share_margin"])
def test_full_zero_required_denominator(h8, operation):
    h = h8
    ctx = h.p1_table(values={2023: 380 * h.B, 2024: 0, 2025: 500 * h.B})
    if operation == "growth":
        question, program = h.GROWTH_UP, h.growth(h.C, h.P, h.P)
    else:
        question, program = h.MARGIN_Q, h.MARGIN_PROGRAM
    out = _full(h, question, program, 25, ctx)
    assert out["verdict"] == "ABSTAIN", out
    assert "UNDEFINED_BASE_ZERO" in out["reason_codes"]
    assert "CALC_ERROR" not in out["reason_codes"]


def test_full_zero_base_does_not_hide_independent_formula_error(h8):
    h = h8
    ctx = h.p1_table(values={2023: 380 * h.B, 2024: 0, 2025: 500 * h.B})
    out = _full(h, h.GROWTH_UP, h.growth(h.C, h.P, h.C), 100, ctx)
    assert out["verdict"] == "REJECT", out
    assert {"UNDEFINED_BASE_ZERO", "WRONG_FORMULA_DENOMINATOR"} <= set(out["reason_codes"])


@pytest.mark.parametrize("case", ["double_percent", "lookup_x100", "lookup_x10"])
def test_full_wrong_factor_even_when_arithmetic_matches(h8, case):
    h = h8
    if case == "double_percent":
        program = h.op("mul", h.growth(h.C, h.P, h.P), h.const(100))
        out = _full(h, h.GROWTH_UP, program, 2500, h.p1_table())
    else:
        if case == "lookup_x100":
            program, answer = h.op("mul", h.C, h.const(100)), 50000
        else:
            program, answer = h.C, 5000
            for _ in range(9):
                program = h.op("add", program, h.C)
        out = _full(h, h.LOOKUP_Q, program, answer, h.p1_table(), "VND", "billion")
    assert out["verdict"] == "REJECT", out
    assert set(out["reason_codes"]) & {
        "WRONG_UNIT_SCALE", "WRONG_FORMULA_OPERATION", "CALC_MISMATCH"
    }, out


@pytest.mark.parametrize("multiply_first", [False, True])
def test_full_multiplication_in_numerator(h8, multiply_first):
    h = h8
    diff = h.op("sub", h.C, h.P)
    args = (h.const(100), diff) if multiply_first else (diff, h.const(100))
    program = h.op("div", h.op("mul", *args), h.P)
    out = _full(h, h.GROWTH_UP, program, 25, h.p1_table())
    assert (out["verdict"], out["reason_codes"]) == ("ACCEPT", []), out


@pytest.mark.xfail(strict=True, reason="option (b) not adopted yet (#56): Evidence/Period still hide WRONG_PERIOD when the base is missing")
def test_full_option_b_wrong_year_with_missing_base(h8):
    h = h8
    ctx = h.policy8_table(years=(2023, 2025))
    old = h.ref(h.REV, 2023)
    out = _full(h, h.GROWTH_UP, h.growth(h.C, old, old), 31.6, ctx)
    assert out["verdict"] == "REJECT", out
    assert {"MISSING_EVIDENCE", "WRONG_PERIOD"} <= set(out["reason_codes"])
    assert "CALC_ERROR" not in out["reason_codes"]


def test_full_required_hidden_cell_only(h8):
    h = h8
    ctx = h.policy8_table(years=(2023, 2025))
    out = _full(h, h.GROWTH_UP, h.growth(h.C, h.P, h.P), 25, ctx)
    assert (out["verdict"], out["reason_codes"]) == ("ABSTAIN", ["MISSING_EVIDENCE"]), out


@pytest.mark.parametrize("answer,expected", [(-25, "ACCEPT"), (25, "REJECT")])
def test_full_negative_margin_is_valid_when_signed_correctly(h8, answer, expected):
    h = h8
    ctx = h.p1_table()
    for row in ctx["rows"]:
        if row["item_code"] == h.GP and row["year"] == 2024:
            row["value"] = -100 * h.B
    out = _full(h, h.MARGIN_Q, h.MARGIN_PROGRAM, answer, ctx)
    assert out["verdict"] == expected, out
    if expected == "REJECT":
        assert "CALC_MISMATCH" in out["reason_codes"] or "WRONG_ANSWER_SIGN" in out["reason_codes"]


def test_qspec_margin_phrasings_have_same_roles(h8):
    h = h8
    ctx = h.p1_table()
    for question in (h.MARGIN_Q, "Lãi gộp năm 2024 của XYZ chiếm bao nhiêu phần trăm doanh thu thuần?"):
        spec = h.parse_question("Q1", question, ctx)
        assert spec["status"] == "OK" and spec["operation"] == "share_margin", spec
        roles = {
            (o["role"], o["item"]["item_code"], o["period"]["year"])
            for o in spec["operand_requirements"]
        }
        assert roles == {("part", h.GP, 2024), ("whole", h.REV, 2024)}
