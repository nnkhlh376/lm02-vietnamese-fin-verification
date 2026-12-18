"""Tests for src/verifiers/calculation.py: safe executor + B2 (issue #6).

Contract: docs/FORMULA_POLICY.md v1.1, sections 4 and 5. Mock candidates come from
tests/fixtures/candidates_mock.jsonl (hypothetical data, FORMULA_POLICY section 8).
Expected verdicts are declared here, not in the fixture file.
"""

import copy
import json
from pathlib import Path

import pytest

from src.verifiers.calculation import (
    MAX_DEPTH,
    MAX_LEAVES,
    GoldLeakError,
    InputError,
    answer_matches,
    cells_from_context,
    execute,
    expression_to_program,
    main,
    parse_program_json,
    run_b2,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
B = 1e9  # one tỷ in VND


def ref(code, year):
    return {"ref": {"item_code": code, "year": year}}


def const(x):
    return {"const": x}


def op(name, *args):
    return {"op": name, "args": list(args)}


def growth(code, base, cmp_, denom):
    return op("mul", op("div", op("sub", ref(code, cmp_), ref(code, base)), ref(code, denom)), const(100))


def context(rows, unit="VND"):
    return {
        "table_id": "T_FIX",
        "ticker": "FIX",
        "statement": "income_statement",
        "scope": "UNKNOWN",
        "period_type": "annual",
        "years": sorted({y for _, y, _ in rows}),
        "rows": [
            {"item_code": c, "item_name": c, "year": y, "value": v, "unit": unit} for c, y, v in rows
        ],
    }


# FORMULA_POLICY section 8 table: net revenue 2021 = 380, 2022 = 400, 2023 = 500 (tỷ VND).
FIX_CTX = context([("NET_REVENUE", 2021, 380 * B), ("NET_REVENUE", 2022, 400 * B), ("NET_REVENUE", 2023, 500 * B)])
FIX_CELLS = cells_from_context(FIX_CTX)


@pytest.fixture(scope="module")
def mock_candidates():
    with (FIXTURES / "candidates_mock.jsonl").open(encoding="utf-8") as f:
        return {c["candidate_id"]: c for c in map(json.loads, f)}


# ----------------------------------------------------------------------------- executor: ops


@pytest.mark.parametrize(
    "program, expected",
    [
        (op("add", const(2), const(3)), 5),
        (op("sub", const(2), const(3)), -1),
        (op("mul", const(2), const(3)), 6),
        (op("div", const(3), const(2)), 1.5),
        (op("neg", const(2)), -2),
    ],
    ids=["add", "sub", "mul", "div", "neg"],
)
def test_each_whitelisted_op(program, expected):
    r = execute(program, {})
    assert r.ok and r.value == pytest.approx(expected) and r.unit == "scalar"


def test_growth_tree_gives_percent():
    r = execute(growth("NET_REVENUE", 2022, 2023, 2022), FIX_CELLS)
    assert r.ok
    assert r.value == pytest.approx(25.0)
    assert r.unit == "percent"


def test_difference_divided_by_billion_keeps_money_at_billion_scale():
    r = execute(op("div", op("sub", ref("NET_REVENUE", 2023), ref("NET_REVENUE", 2022)), const(1e9)), FIX_CELLS)
    assert r.ok and r.unit == "VND"
    assert r.value == pytest.approx(100.0) and r.scale == pytest.approx(1e9)
    assert r.value_base == pytest.approx(100 * B)


def test_ratio_minus_one_is_a_valid_growth_formula():
    prog = op("mul", op("sub", op("div", ref("NET_REVENUE", 2023), ref("NET_REVENUE", 2022)), const(1)), const(100))
    r = execute(prog, FIX_CELLS)
    assert r.ok and r.value == pytest.approx(25.0) and r.unit == "percent"


def test_average_by_two_is_arithmetic_not_a_unit_conversion():
    prog = op("div", op("add", ref("NET_REVENUE", 2022), ref("NET_REVENUE", 2023)), const(2))
    r = execute(prog, FIX_CELLS)
    assert r.ok and r.unit == "VND" and r.value_base == pytest.approx(450 * B)


# ----------------------------------------------------------------------------- executor: error codes


@pytest.mark.parametrize(
    "program",
    [
        op("pow", const(2), const(3)),  # op outside whitelist
        {"op": "add", "args": [const(1)]},  # wrong arity
        {"ref": {"item_code": "NET_REVENUE", "year": True}},  # bool is not a year
        {"ref": {"item_code": "NET_REVENUE", "year": 2023, "extra": 1}},
        {"const": 1, "note": "x"},  # extra key
        {"const": "100"},  # string constant
        {"const": float("nan")},
        "1 + 1",  # string is not a tree
    ],
    ids=["op_not_whitelisted", "arity", "bool_year", "ref_extra_key", "node_extra_key", "str_const", "nan_const", "string"],
)
def test_invalid_expr(program):
    r = execute(program, FIX_CELLS)
    assert r.status == "ERROR" and r.error_code == "INVALID_EXPR"


def test_depth_and_leaf_limits_checked_before_evaluation():
    deep = const(1)
    for _ in range(MAX_DEPTH):  # MAX_DEPTH + 1 levels
        deep = op("neg", deep)
    assert execute(deep, {}).error_code == "INVALID_EXPR"

    ok = const(1)
    for _ in range(MAX_DEPTH - 1):
        ok = op("neg", ok)
    assert execute(ok, {}).ok



def _balanced_sum(n, leaf):
    """A balanced add tree with n leaves: depth ceil(log2 n) + 1, far below MAX_DEPTH."""
    if n == 1:
        return leaf
    return op("add", _balanced_sum(n // 2, leaf), _balanced_sum(n - n // 2, leaf))


def test_leaf_limit_is_checked_independently_of_depth():
    # The old test grew a chain of MAX_LEAVES + 1 leaves, which is also deeper than
    # MAX_DEPTH: it failed on depth and never exercised the leaf limit.
    assert MAX_LEAVES.bit_length() + 1 <= MAX_DEPTH
    ok = execute(_balanced_sum(MAX_LEAVES, const(1)), {})
    assert ok.ok and ok.value == MAX_LEAVES
    # MAX_LEAVES + 1 leaves; one is a missing cell, but validation fails first.
    too_wide = op("add", _balanced_sum(MAX_LEAVES, const(1)), ref("MISSING", 1999))
    r = execute(too_wide, {})
    assert r.error_code == "INVALID_EXPR" and "leaves" in r.message


def test_very_deep_json_does_not_crash():
    deep = const(1)
    for _ in range(5000):
        deep = op("neg", deep)
    assert execute(deep, {}).error_code == "INVALID_EXPR"


@pytest.mark.parametrize("text", ['{"const": NaN}', '{"const": Infinity}', '{"const": -Infinity}', "{bad json"])
def test_parse_program_json_rejects_nan_inf_and_bad_json(text):
    with pytest.raises(InputError, match="INVALID_EXPR"):
        parse_program_json(text)


def test_parse_program_json_round_trip():
    assert parse_program_json('{"const": 100}') == {"const": 100}


def test_ref_not_found():
    r = execute(ref("NET_REVENUE", 2019), FIX_CELLS)
    assert r.error_code == "REF_NOT_FOUND"


def test_div_by_zero():
    cells = cells_from_context(context([("X", 2023, 5.0), ("Y", 2023, 0.0)]))
    assert execute(op("div", ref("X", 2023), ref("Y", 2023)), cells).error_code == "DIV_BY_ZERO"


def test_non_finite_intermediate():
    assert execute(op("mul", const(1e308), const(10)), {}).error_code == "NON_FINITE"


@pytest.mark.parametrize(
    "program",
    [
        op("add", ref("NET_REVENUE", 2023), ref("MARGIN", 2023)),  # VND + percent
        op("sub", ref("NET_REVENUE", 2023), op("div", ref("NET_REVENUE", 2022), const(1e9))),  # unscaled vs tỷ
        op("mul", ref("NET_REVENUE", 2023), ref("NET_REVENUE", 2022)),  # VND x VND
        op("add", ref("NET_REVENUE", 2023), const(100)),  # bare number + VND
        op("div", ref("NET_REVENUE", 2023), ref("EPS", 2023)),  # VND / VND per share
    ],
    ids=["vnd_plus_percent", "scale_mismatch", "vnd_times_vnd", "number_plus_vnd", "vnd_over_eps"],
)
def test_unit_mismatch(program):
    ctx = context([("NET_REVENUE", 2022, 400 * B), ("NET_REVENUE", 2023, 500 * B)])
    ctx["rows"] += [
        {"item_code": "MARGIN", "item_name": "m", "year": 2023, "value": 12.5, "unit": "percent"},
        {"item_code": "EPS", "item_name": "eps", "year": 2023, "value": 2500.0, "unit": "VND_per_share"},
    ]
    r = execute(program, cells_from_context(ctx))
    assert r.error_code == "UNIT_MISMATCH"


# ----------------------------------------------------------------------------- string expressions


def test_expression_string_to_tree():
    prog = expression_to_program("(NET_REVENUE[2023] - NET_REVENUE[2022]) / NET_REVENUE[2022] * 100")
    assert prog == growth("NET_REVENUE", 2022, 2023, 2022)


def test_expression_with_declared_names():
    names = {"a": {"item_code": "NET_REVENUE", "year": 2023}, "b": {"item_code": "NET_REVENUE", "year": 2022}}
    r = execute(expression_to_program("(a - b) / b * 100", names), FIX_CELLS)
    assert r.value == pytest.approx(25.0)


@pytest.mark.parametrize(
    "expr",
    [
        "__import__('os').system('echo hi')",
        "NET_REVENUE.real",
        "abs(-1)",
        "7 % 2",
        "2 ** 10",
        "'a' + 'b'",
        "1 if True else 0",
        "a - b",  # undeclared names
        "NET_REVENUE['2023']",
        "",
    ],
)
def test_expression_rejects_anything_outside_whitelist(expr):
    with pytest.raises(InputError, match="INVALID_EXPR"):
        expression_to_program(expr)


# ----------------------------------------------------------------------------- tolerance (FORMULA_POLICY 5)


def test_percent_tolerance_point_one():
    assert answer_matches("percent", 19.369, 19.37)[0]
    assert answer_matches("percent", 19.369, 19.27)[0]  # within 0.1
    assert not answer_matches("percent", 19.369, 19.2)[0]  # h = 0.05, off by 0.17
    # a whole number "19" has h = 0.5, so it still matches 19.37 (FORMULA_POLICY 5)
    assert answer_matches("percent", 19.369, 19)[0]


def test_half_unit_of_last_digit_widens_percent_tolerance():
    # "25" for 25.4%: h = 0.5 (last digit is the units place)
    assert answer_matches("percent", 25.4, 25)[0]
    # "1,0%" for 1.04%: h = 0.05 (the trailing decimal zero is significant)
    assert answer_matches("percent", 1.04, 1.0, answer_text="1,0")[0]


def test_percent_h_is_capped_at_half_a_point():
    # "120%" has h = 0.5 at most; "100%" has one significant digit, so only 0.1
    assert answer_matches("percent", 120.4, 120)[0]
    assert not answer_matches("percent", 120.6, 120)[0]
    assert not answer_matches("percent", 100.3, 100)[0]


def test_trailing_integer_zeros_are_not_significant():
    # "20%" has one significant digit: fixed 0.1 only
    assert not answer_matches("percent", 20.4, 20)[0]
    assert answer_matches("percent", 20.4, 20.0, answer_text="20,0") == (False, 0.1, True)
    assert answer_matches("percent", 20.04, 20.0, answer_text="20,0")[0]


def test_money_uses_fixed_relative_tolerance_only():
    # "1,2 tỷ" for 1.24 tỷ is off by 3.2%: rejected (FORMULA_POLICY 5, review 12/12)
    assert not answer_matches("money", 1.24 * B, 1.2, answer_scale=B, answer_text="1,2")[0]
    # "1,0 tỷ" no longer gets a 5% window
    assert not answer_matches("money", 1.04 * B, 1.0, answer_scale=B, answer_text="1,0")[0]
    assert answer_matches("money", 1.004 * B, 1, answer_scale=B)[0]
    match, tol, _ = answer_matches("money", 1200 * B, 1200, answer_scale=B)
    assert match and tol == pytest.approx(0.005 * 1200 * B)


def test_magnitude_match_for_decrease_questions():
    match, _, signs_agree = answer_matches("money", -94.59 * B, 94.59, answer_scale=B)
    assert match and not signs_agree


# ----------------------------------------------------------------------------- B2 on FORMULA_POLICY section 8


@pytest.mark.parametrize(
    "candidate_id, verdict, codes",
    [
        ("C_FIX_correct", "ACCEPT", []),
        ("C_FIX_wrong_denominator", "ACCEPT", []),  # B2 does not check formula meaning
        ("C_FIX_wrong_period", "ACCEPT", []),
        ("C_FIX_wrong_arithmetic", "REJECT", ["CALC_MISMATCH"]),
        ("C_FIX_wrong_scale", "REJECT", ["CALC_MISMATCH"]),
        ("C_FIX_unparseable", "ABSTAIN", ["NO_PROGRAM"]),
    ],
)
def test_b2_policy_section_8(mock_candidates, candidate_id, verdict, codes):
    res = run_b2(mock_candidates[candidate_id], FIX_CTX)
    assert (res["verdict"], res["reason_codes"]) == (verdict, codes)
    assert res["method"] == "B2" and res["candidate_id"] == candidate_id


def test_b2_missing_evidence_is_calc_error(mock_candidates):
    ctx = context([("NET_REVENUE", 2023, 500 * B)])  # 2022 not visible
    res = run_b2(mock_candidates["C_FIX_correct"], ctx)
    assert (res["verdict"], res["reason_codes"]) == ("REJECT", ["CALC_ERROR"])
    assert res["details"]["executor"]["error_code"] == "REF_NOT_FOUND"


def test_b2_program_without_numeric_answer_is_rejected(mock_candidates):
    # Incomplete candidate (required output missing): REJECT, not ABSTAIN (policy v1.2 proposal).
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand["parsed_answer"] = None
    res = run_b2(cand, FIX_CTX)
    assert (res["verdict"], res["reason_codes"]) == ("REJECT", ["NO_ANSWER"])


def test_b2_difference_in_billion_and_decrease(mock_candidates):
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand.update(
        parsed_answer=100,
        claimed_unit="VND",
        claimed_scale="billion",
        program=op("sub", ref("NET_REVENUE", 2023), ref("NET_REVENUE", 2022)),
    )
    assert run_b2(cand, FIX_CTX)["verdict"] == "ACCEPT"

    # Documented B2 limitation: a positive answer matches a negative result, so B2 cannot catch a
    # wrong increase/decrease direction. signs_agree flags it; P1 checks direction.
    cand["program"] = op("sub", ref("NET_REVENUE", 2022), ref("NET_REVENUE", 2023))  # = -100 tỷ
    res = run_b2(cand, FIX_CTX)
    assert res["verdict"] == "ACCEPT" and res["details"]["signs_agree"] is False


def test_b2_percent_answer_for_money_program_is_mismatch(mock_candidates):
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand["program"] = op("sub", ref("NET_REVENUE", 2023), ref("NET_REVENUE", 2022))
    res = run_b2(cand, FIX_CTX)
    assert res["reason_codes"] == ["CALC_MISMATCH"] and "unit_conflict" in res["details"]


# Values from the pilot table CAP_income_statement_2023_2025 (source A, not PDF-verified).
CAP_CTX = context([("is_doanh_so_thuan", 2024, 550167818971.0), ("is_doanh_so_thuan", 2025, 656730325884.0)])


@pytest.mark.parametrize(
    "answer, denom_year, verdict",
    [
        (19.37, 2024, "ACCEPT"),
        (16.23, 2025, "ACCEPT"),  # wrong denominator: B2 accepts, P1 must reject
        (22, 2024, "REJECT"),  # right formula, wrong arithmetic (e2e example)
    ],
)
def test_b2_cap_growth(mock_candidates, answer, denom_year, verdict):
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand.update(parsed_answer=answer, program=growth("is_doanh_so_thuan", 2024, 2025, denom_year))
    assert run_b2(cand, CAP_CTX)["verdict"] == verdict


# ----------------------------------------------------------------------------- anti-leak


@pytest.mark.parametrize("field", ["gold_answer", "gold_formula", "gold_evidence_ids", "gold_verdict"])
def test_candidate_with_gold_field_is_rejected(mock_candidates, field):
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand[field] = 25
    with pytest.raises(GoldLeakError):
        run_b2(cand, FIX_CTX)


def test_nested_gold_field_is_rejected(mock_candidates):
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand["evidence_refs"][0]["gold_role"] = "base"
    with pytest.raises(GoldLeakError):
        run_b2(cand, FIX_CTX)


def test_label_field_is_rejected_by_closed_schema(mock_candidates):
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand["error_types"] = ["WRONG_FORMULA_DENOMINATOR"]
    with pytest.raises(InputError):
        run_b2(cand, FIX_CTX)


def test_context_with_gold_field_is_rejected(mock_candidates):
    ctx = copy.deepcopy(FIX_CTX)
    ctx["rows"][0]["gold_value"] = 1
    with pytest.raises(GoldLeakError):
        run_b2(mock_candidates["C_FIX_correct"], ctx)


def test_duplicate_cells_are_rejected():
    with pytest.raises(InputError, match="duplicate"):
        cells_from_context(context([("X", 2023, 1.0), ("X", 2023, 2.0)]))


# ----------------------------------------------------------------------------- CLI


def test_cli_runs_b2_over_a_cache(tmp_path, mock_candidates):
    cands = tmp_path / "cands.jsonl"
    cands.write_text("\n".join(json.dumps(c) for c in mock_candidates.values()), encoding="utf-8")
    inputs = tmp_path / "inputs.jsonl"
    inputs.write_text(json.dumps({"question_id": "QA_FIX_0001", "question_vi": "?", "visible_context": FIX_CTX}), encoding="utf-8")
    out = tmp_path / "out.jsonl"
    assert main(["--candidates", str(cands), "--inputs", str(inputs), "--out", str(out)]) == 0
    verdicts = [json.loads(line)["verdict"] for line in out.read_text(encoding="utf-8").splitlines()]
    assert sorted(verdicts) == sorted(["ACCEPT", "ACCEPT", "ACCEPT", "REJECT", "REJECT", "ABSTAIN"])


# ----------------------------------------------------------------- unit conversions (review of #18)


def test_times_100_converts_a_fraction_to_percent_once():
    once = execute(growth("NET_REVENUE", 2022, 2023, 2022), FIX_CELLS)
    twice = execute(op("mul", growth("NET_REVENUE", 2022, 2023, 2022), const(100)), FIX_CELLS)
    assert (once.unit, once.value, once.value_base) == ("percent", pytest.approx(25.0), pytest.approx(0.25))
    assert (twice.unit, twice.value, twice.value_base) == ("percent", pytest.approx(2500.0), pytest.approx(25.0))
    back = execute(op("div", growth("NET_REVENUE", 2022, 2023, 2022), const(100)), FIX_CELLS)
    assert (back.unit, back.value_base) == ("ratio", pytest.approx(0.25))


def test_times_100_on_money_is_arithmetic():
    r = execute(op("mul", ref("NET_REVENUE", 2023), const(100)), FIX_CELLS)
    assert r.unit == "VND" and r.value_base == pytest.approx(500 * B * 100)


def test_money_scale_factors_convert_and_undo():
    billion = execute(op("div", ref("NET_REVENUE", 2023), const(1e9)), FIX_CELLS)
    assert (billion.value, billion.scale, billion.value_base) == (pytest.approx(500), 1e9, pytest.approx(500 * B))
    back = execute(op("mul", op("div", ref("NET_REVENUE", 2023), const(1e9)), const(1e9)), FIX_CELLS)
    assert (back.scale, back.value_base) == (1.0, pytest.approx(500 * B))
    # x1e3 on VND would be a "milli-thousand" scale: arithmetic, not a conversion
    up = execute(op("mul", ref("NET_REVENUE", 2023), const(1e3)), FIX_CELLS)
    assert (up.scale, up.value_base) == (1.0, pytest.approx(500 * B * 1e3))


def test_b2_rejects_a_double_times_100_program(mock_candidates):
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand["program"] = op("mul", cand["program"], const(100))
    res = run_b2(cand, FIX_CTX)
    assert (res["verdict"], res["reason_codes"]) == ("REJECT", ["CALC_MISMATCH"])


# ----------------------------------------------------------------------------- numeric edge cases
# Three B2 defects reported in docs/GENERATION_POLICY.md section 10 (PR #60).

HUGE_INT = 10**400  # a JSON integer that no float can hold


def test_huge_integer_const_is_invalid_expr_not_overflow():
    assert execute(op("add", const(HUGE_INT), const(1)), {}).error_code == "INVALID_EXPR"
    assert execute(parse_program_json('{"const": 1' + "0" * 400 + "}"), {}).error_code == "INVALID_EXPR"


def test_huge_integer_literal_in_expression_is_rejected():
    with pytest.raises(InputError, match="INVALID_EXPR"):
        expression_to_program("1" + "0" * 400 + " + 1")


def test_huge_integer_cell_value_is_rejected():
    with pytest.raises(InputError, match="X\\[2023\\]"):
        cells_from_context(context([("X", 2023, HUGE_INT)]))


def test_huge_integer_answer_is_no_answer(mock_candidates):
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand["parsed_answer"] = HUGE_INT
    res = run_b2(cand, FIX_CTX)
    assert (res["verdict"], res["reason_codes"]) == ("REJECT", ["NO_ANSWER"])


def test_answer_overflowing_at_its_scale_is_a_mismatch(mock_candidates):
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand.update(
        parsed_answer=1e300,
        claimed_unit="VND",
        claimed_scale="billion",  # 1e300 tỷ overflows to inf in VND
        program=op("sub", ref("NET_REVENUE", 2023), ref("NET_REVENUE", 2022)),
    )
    res = run_b2(cand, FIX_CTX)
    assert (res["verdict"], res["reason_codes"]) == ("REJECT", ["CALC_MISMATCH"])
    json.dumps(res, allow_nan=False)


def test_answer_matches_never_matches_a_non_finite_value():
    inf = float("inf")
    assert not answer_matches("money", inf, 1.0)[0]
    assert not answer_matches("percent", inf, 5.0)[0]
    assert not answer_matches("money", 1.0 * B, HUGE_INT, answer_scale=B)[0]
    assert not answer_matches("percent", 19.37, HUGE_INT)[0]


def test_result_finite_in_own_scale_but_infinite_in_base_units_is_non_finite(mock_candidates):
    # 1e308 VND / 1e9 = 1e299 at scale 1e9; doubling it is still finite at that scale but
    # 2e308 VND in base units. Before the fix |1 - inf| <= inf tolerance made B2 ACCEPT.
    cells_ctx = context([("X", 2023, 1e308)])
    half = op("div", ref("X", 2023), const(1e9))
    program = op("add", half, half)
    assert execute(program, cells_from_context(cells_ctx)).error_code == "NON_FINITE"

    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand.update(parsed_answer=1, claimed_unit="VND", claimed_scale="unit", program=program,
                evidence_refs=[{"item_code": "X", "year": 2023}])
    res = run_b2(cand, cells_ctx)
    assert (res["verdict"], res["reason_codes"]) == ("REJECT", ["CALC_ERROR"])
    assert res["details"]["executor"]["error_code"] == "NON_FINITE"


def test_percent_overflowing_after_times_100_is_calc_error(mock_candidates):
    # ratio 1e307 is finite, 1e309 percent is not; the percent tolerance must not swallow it
    ctx = context([("X", 2023, 1e307), ("Y", 2023, 1.0)])
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand.update(parsed_answer=5, claimed_unit="percent", program=op("div", ref("X", 2023), ref("Y", 2023)))
    res = run_b2(cand, ctx)
    assert (res["verdict"], res["reason_codes"]) == ("REJECT", ["CALC_ERROR"])
    json.dumps(res, allow_nan=False)


def _json_raw(answer_literal, fenced=False):
    body = (
        '{"answer": ' + answer_literal + ', "unit": "percent", "scale": null, "evidence": [], '
        '"expression": null, "explanation_vi": "tăng trưởng"}'
    )
    return f"```json\n{body}\n```" if fenced else body


@pytest.mark.parametrize(
    "literal, parsed, fenced, verdict",
    [
        ("19.0", 19.0, False, "REJECT"),  # three significant digits: h = 0.05, tolerance 0.1
        ("19.0", 19.0, True, "REJECT"),  # same token inside a code fence
        ("19", 19, False, "ACCEPT"),  # two significant digits: h = 0.5
        ("19.37", 19.37, False, "ACCEPT"),
    ],
)
def test_b2_percent_precision_comes_from_the_written_answer(mock_candidates, literal, parsed, fenced, verdict):
    # CAP growth 2024 -> 2025 is 19.37%. "19.0" claims more precision than "19" (FORMULA_POLICY 5).
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand.update(
        raw_output=_json_raw(literal, fenced),
        parsed_answer=parsed,
        program=growth("is_doanh_so_thuan", 2024, 2025, 2024),
    )
    res = run_b2(cand, CAP_CTX)
    assert res["verdict"] == verdict
    assert res["details"]["answer_text"] == literal


def test_b2_ignores_a_raw_answer_that_is_not_the_parsed_answer(mock_candidates):
    # raw_output that disagrees with parsed_answer is not trusted; h falls back to parsed_answer
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand.update(raw_output=_json_raw("7.25"), parsed_answer=19,
                program=growth("is_doanh_so_thuan", 2024, 2025, 2024))
    res = run_b2(cand, CAP_CTX)
    assert res["verdict"] == "ACCEPT" and res["details"]["answer_text"] is None


@pytest.mark.parametrize(
    "raw",
    ["(500 - 400) / 400 * 100 = 25%", "{not json", '{"answer": "abc"}', "[1, 2]", "{" * 5000],
    ids=["prose", "broken_json", "string_answer", "not_an_object", "deep_nesting"],
)
def test_b2_without_a_json_answer_token_falls_back(mock_candidates, raw):
    cand = copy.deepcopy(mock_candidates["C_FIX_correct"])
    cand["raw_output"] = raw
    res = run_b2(cand, FIX_CTX)
    assert res["verdict"] == "ACCEPT" and res["details"]["answer_text"] is None
