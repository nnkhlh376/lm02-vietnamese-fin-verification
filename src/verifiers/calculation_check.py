"""Calculation check of P1, over the safe executor and B2 of #6 (issue #25).

Contract: docs/FORMULA_POLICY.md v1.3 sections 4.1, 4.2, 5, 6, 8; proposed_verifier.py.

The comparison of the stated answer with the program result is exactly B2's
(``calculation.run_b2``), so P1 and B2 share one tolerance rule (policy 5). What P1 adds:

1. ``program`` null: NO_PROGRAM -> UNKNOWN (plus NO_ANSWER, rule 5, when there is no answer either).
2. A program ``ref`` to a cell that is not in the visible table: NOT_APPLICABLE. The Evidence
   check reports it (MISSING_EVIDENCE or EVIDENCE_NOT_FOUND). B2 would say CALC_ERROR, but
   for P1 that would turn every missing-evidence question into REJECT (policy 8, last row).
3. A ``const`` other than 100 or a scale factor (1e3, 1e6, 1e9): PROGRAM_NOT_GROUNDED ->
   UNKNOWN (policy 4.1: operands must be refs, a number copied into the program is not
   grounded). The arithmetic is still checked, so a wrong result is also CALC_MISMATCH.
   The one exception (FORMULA_POLICY v1.3 section 4.1), ``v(m, t1) / v(m, t2) - 1`` for
   growth, lives in the Formula Registry (``growth_constant_one_allowed``).
4. Executor error (INVALID_EXPR, DIV_BY_ZERO, NON_FINITE, UNIT_MISMATCH): CALC_ERROR -> FAIL,
   except a division by the spec's own base/whole when that cell is 0 in the table: the
   growth/share is undefined (policy 2.1), the Formula check says UNDEFINED_BASE_ZERO, and
   this check is NOT_APPLICABLE. Only when that cell is the sole zero divisor: the program is
   run again with it set to 1, and a division by zero that remains is CALC_ERROR.
5. No parsed answer, or one that is not a finite number (``None``, inf, nan, an integer too
   large for a float such as 10**400): NO_ANSWER -> FAIL (FORMULA_POLICY v1.2, #56; the same
   code and effect as B2 and GOLD_POLICY). A candidate without an answer cannot be correct,
   whatever else is missing, so NO_ANSWER is reported even with no program (NO_PROGRAM +
   NO_ANSWER: REJECT, as noted on #56), with program refs absent from the table, or with a
   denominator of 0.
6. B2 CALC_MISMATCH: if the answer is off by a pure scale factor (10^3k for money, 100 for
   percent) or claims another unit type than the program gives, the arithmetic itself is
   right and the Unit check reports WRONG_UNIT_SCALE / WRONG_UNIT_TYPE: PASS here, with a
   note. Likewise when the program is k times the formula (Formula check, |k| != 1) and
   the answer is the formula's value: the Formula check reports the program's factor. Any other mismatch is CALC_MISMATCH -> FAIL. One error, one code (policy 8: wrong
   scale gives WRONG_UNIT_SCALE only).
7. Sign of the answer (P1 only; B2 compares magnitudes on purpose, policy 4.3). The
   candidate's growth / difference result is first oriented like the registry formula:
   times -1 when the Formula check matched it with ``k < 0`` (``base - compare``, which
   Formula already reports unless the question asks for a decrease). Lookup / share_margin
   are not oriented: a negated program is Formula's WRONG_FORMULA_OPERATION, and the answer
   is compared with the program as written, so one error gives one code. Then:
   - "decrease" question (growth / difference): the data must show a decline, result < 0
     (policy 2.1 item 2: "giảm thì compare < base"). The answer may then be the signed
     result (negative) or the size of the decrease (positive). A result > 0 means the data
     rose: any answer claims a decrease that did not happen, WRONG_FORMULA_ORDER;
   - any other question: the answer has the sign of the result, else CALC_MISMATCH.
   Growth / difference are checked only when the Formula check gave ``k`` (it is absent
   in ablation E3-B); lookup / share_margin always. A zero answer or result has no sign.

A result that is finite as a fraction but overflows in percentage points (x100) is CALC_ERROR,
as in B2.

When the executor succeeds, ``details["program_value"]`` is the program's result in base
units: VND, VND per share, or percentage points for a ratio. The executor tracks units, so
``(new - old) / old`` and ``(new - old) / old * 100`` both give 25 points for a 25% growth;
the orchestrator requires this value on PASS.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from src.verifiers.calculation import (
    CLAIMED_SCALE,
    SCALE_CONSTS,
    _as_float,
    _finite_number,
    answer_matches,
    cells_from_context,
    execute,
    run_b2,
    written_answer,
)
from src.verifiers.cells import program_refs
from src.verifiers.check_result import (
    FAIL,
    NOT_APPLICABLE,
    PASS,
    UNKNOWN,
    CheckContext,
    CheckResult,
)
from src.verifiers.formula_registry import REGISTRY, growth_constant_one_allowed

__all__ = ["CHECK_NAME", "calculation_check", "program_constants"]

CHECK_NAME = "calculation"

_ALLOWED_CONSTS = (100.0, *SCALE_CONSTS)
_MONEY_FACTORS = tuple(10.0 ** (3 * k) for k in (-3, -2, -1, 1, 2, 3))
_PERCENT_FACTORS = (100.0, 0.01)
_SAME_REL = 0.005  # only tells "same number" from "off by >= 100x"; the exact rule is B2's


def program_constants(program: Any) -> list[float]:
    out: list[float] = []
    stack = [program]
    while stack:
        node = stack.pop()
        if isinstance(node, Mapping):
            if "const" in node:
                out.append(_as_float(node["const"]))  # 10**400 -> inf, never OverflowError
            stack.extend(node.get("args", []))
    return out


def _isclose_any(x: float, targets: tuple[float, ...]) -> bool:
    return math.isfinite(x) and any(math.isclose(x, a) for a in targets)


def _close(a: float, b: float) -> bool:
    # inf <= 0.005 * inf is True: an answer that overflows at its claimed scale must never
    # look "off by a scale factor" (#62 review).
    if not (math.isfinite(a) and math.isfinite(b)):
        return False
    return abs(abs(a) - abs(b)) <= _SAME_REL * max(abs(a), abs(b))


def calculation_check(ctx: CheckContext) -> CheckResult:
    candidate, visible_context = ctx.candidate, ctx.visible_context
    program = candidate.get("program")
    # Rule 5. Decided before anything else: whatever else is wrong or missing, a candidate
    # without a usable answer is REJECT (NO_ANSWER), never ABSTAIN.
    no_answer = ["NO_ANSWER"] if not _finite_number(candidate.get("parsed_answer")) else []
    if program is None:
        return CheckResult(CHECK_NAME, FAIL if no_answer else UNKNOWN, ["NO_PROGRAM", *no_answer])

    cells = cells_from_context(visible_context)
    missing = [list(c) for c in program_refs(program) if c not in cells or cells[c].value is None]
    if missing:
        details = {"why": "program refs cells absent from the table or without a value (Evidence check)", "refs": missing}
        return CheckResult(CHECK_NAME, FAIL if no_answer else NOT_APPLICABLE, no_answer, details=details)

    codes: list[str] = []
    details: dict[str, Any] = {}
    ungrounded = [k for k in program_constants(program) if not _isclose_any(k, _ALLOWED_CONSTS)]
    if ungrounded and growth_constant_one_allowed(ctx.spec, program):
        ungrounded.remove(1.0)  # the registered growth form, exactly one constant 1
    if ungrounded:
        codes.append("PROGRAM_NOT_GROUNDED")
        details["ungrounded_constants"] = [k if math.isfinite(k) else "too large for a float" for k in ungrounded]

    result = execute(program, cells)
    details["executor"] = result.to_dict()
    if not result.ok and result.error_code == "DIV_BY_ZERO" and _only_the_base_is_zero(ctx.spec, program, cells):
        # The question's own base/whole is 0: growth or share is undefined (policy 2.1), the
        # Formula check reports UNDEFINED_BASE_ZERO (ABSTAIN). Not a calculation error.
        details["why"] = "the required denominator is 0 in the table (Formula: UNDEFINED_BASE_ZERO)"
        return CheckResult(CHECK_NAME, FAIL if no_answer else NOT_APPLICABLE, no_answer, details=details)
    if not result.ok:
        if codes and result.error_code == "UNIT_MISMATCH":
            # A number copied into the program has no unit, so the executor cannot combine it
            # with VND: the error is the missing grounding itself, not a second error.
            return _result([*no_answer, *codes], details)
        return CheckResult(CHECK_NAME, FAIL, ["CALC_ERROR", *no_answer, *codes], details=details)

    percent_like = result.unit in ("percent", "ratio")
    program_value = result.value_base * 100 if percent_like else result.value_base
    if not math.isfinite(program_value):
        # Finite as a fraction, infinite in percentage points (x100): as in B2, CALC_ERROR.
        details["non_finite"] = "program value is infinite in percentage points"
        return CheckResult(CHECK_NAME, FAIL, ["CALC_ERROR", *no_answer, *codes], details=details)
    details["program_value"] = program_value
    details["program_value_unit"] = "percent_points" if percent_like else result.unit

    if no_answer:
        details["why"] = "no parsed finite answer (FORMULA_POLICY v1.2, #56)"
        return CheckResult(CHECK_NAME, FAIL, [*no_answer, *codes], details=details)

    b2 = run_b2(candidate, visible_context)
    details["b2"] = {k: b2["details"].get(k) for k in ("computed", "answer", "compared_in", "tolerance", "signs_agree", "unit_conflict")}
    if b2["verdict"] == "REJECT" and "CALC_MISMATCH" in b2["reason_codes"]:
        if "unit_conflict" in b2["details"]:
            if _unit_check_reports_type(ctx.spec, candidate):
                details["left_to_unit"] = "unit type"
            else:
                # The claimed unit is the one asked for, but the program gives another
                # dimension (e.g. VND for a percent answer): the Unit check compares the
                # claim with the spec only and cannot see it. As B2 and gold: CALC_MISMATCH.
                codes.append("CALC_MISMATCH")
        elif _scale_off(candidate, program_value, percent_like):
            details["left_to_unit"] = "scale factor"
        elif _matches_formula_value(ctx, candidate, program_value, percent_like):
            details["left_to_formula"] = "program off by a power of ten, the answer is the formula's value"
        else:
            codes.append("CALC_MISMATCH")
    elif b2["verdict"] != "ACCEPT":
        raise RuntimeError(f"B2 gave {b2['verdict']} {b2['reason_codes']} after a successful execution")

    left = details.get("left_to_unit") or details.get("left_to_formula")
    if not codes and not left and _off_the_formula_value(ctx, candidate, b2["details"], percent_like, details):
        codes.append("CALC_MISMATCH")

    if "CALC_MISMATCH" not in codes:
        sign_code = _answer_sign_code(ctx, program_value, candidate["parsed_answer"], details)
        if sign_code:
            codes.append(sign_code)

    return _result(codes, details)


def _only_the_base_is_zero(spec: Mapping[str, Any], program: Any, cells: Mapping[Any, Any]) -> bool:
    """Rule 4: the division by zero comes from the spec's own base/whole being 0, and from
    nothing else. The program is run again with that one cell set to 1; if it still divides
    by zero, another cell is 0 too (e.g. a program that divides by the compare year when
    both years are 0) and that division is an independent CALC_ERROR (#62 review)."""
    formula = REGISTRY.get(spec.get("operation"))
    if formula is None or formula.denominator is None:
        return False
    req = next((r for r in spec.get("operand_requirements") or [] if r["role"] == formula.denominator), None)
    if req is None:
        return False
    key = (req["item"]["item_code"], req["period"]["year"])
    cell = cells.get(key)
    if cell is None or cell.value != 0:
        return False
    patched = dict(cells)
    patched[key] = replace(cell, value=1.0)
    again = execute(program, patched)
    return again.ok or again.error_code != "DIV_BY_ZERO"


def _unchanged_data(spec: Mapping[str, Any], cells: Mapping[Any, Any]) -> bool:
    """growth / difference whose compare and base cells (from the spec) hold the same value;
    for growth the base must be > 0 (policy 2.1)."""
    operation = spec.get("operation")
    if operation not in ("growth", "difference"):
        return False
    values = {}
    for req in spec.get("operand_requirements") or []:
        if req.get("role") in ("compare", "base"):
            cell = cells.get((req["item"]["item_code"], req["period"]["year"]))
            if cell is None or cell.value is None:
                return False
            values[req["role"]] = cell.value
    if set(values) != {"compare", "base"}:
        return False
    if operation == "growth" and not values["base"] > 0:
        return False
    return values["compare"] == values["base"]


def _off_the_formula_value(ctx: CheckContext, candidate: Mapping[str, Any], b2: Mapping[str, Any], percent_like: bool, details: dict[str, Any]) -> bool:
    """The answer matches the program (B2) but not the formula's own result on the table.

    The Formula check compares the program with the formula on the table only up to float
    rounding of the operands, so an extra term below it (10 VND on B = 10^15) passes there;
    the answer is held to the formula's value with the tolerance of FORMULA_POLICY 5
    (#62 review, 22/12). Only when the Formula check passes (so |k| = 1)."""
    formula = ctx.results.get("formula")
    if formula is None or formula.status != PASS:
        return False  # a formula error is the Formula check's to report, once
    value, k = formula.details.get("formula_on_table"), formula.details.get("k")
    if not isinstance(value, (int, float)) or not isinstance(k, (int, float)) or abs(k) != 1:
        return False
    answer = candidate["parsed_answer"]
    if b2.get("compared_in") == "percent":
        target = value * 100 if percent_like else value
        match, tol, _ = answer_matches("percent", target, answer, answer_text=written_answer(candidate))
    else:
        target = value
        scale = CLAIMED_SCALE.get(candidate.get("claimed_scale"), 1.0)
        match, tol, _ = answer_matches("money", target, answer, answer_scale=scale)
    if match:
        return False
    details["formula_value"] = {"value": target, "tolerance": tol, "why": "the answer matches the program but not the formula on the table"}
    return True


def _result(codes: list[str], details: dict[str, Any]) -> CheckResult:
    if any(c in ("CALC_MISMATCH", "WRONG_FORMULA_ORDER", "NO_ANSWER") for c in codes):
        return CheckResult(CHECK_NAME, FAIL, codes, details=details)
    if codes:
        return CheckResult(CHECK_NAME, UNKNOWN, codes, details=details)
    return CheckResult(CHECK_NAME, PASS, details=details)


def _answer_sign_code(ctx: CheckContext, program_value: float, answer: float, details: dict[str, Any]) -> str | None:
    """Rule 7. Returns the reason code for a wrong answer sign, or None."""
    operation, direction = ctx.spec.get("operation"), ctx.spec.get("direction")
    if answer != 0 and _unchanged_data(ctx.spec, cells_from_context(ctx.visible_context)):
        # Unchanged data (FORMULA_POLICY 2.1): only 0 is right, whatever the question asks.
        # Read from the two cells the question names, not from the program's value, which a
        # tiny extra term keeps off 0; B2's tolerance around 0 is no scale either (#62 review).
        details["sign"] = "unchanged data: the change is 0 but the answer is not"
        return "CALC_MISMATCH"
    formula = ctx.results.get("formula")
    oriented = operation in ("growth", "difference")
    if oriented and formula is None:
        # Ablation E3-B (no Formula check): the program's orientation is unknown, so the
        # answer is held to the program as written (B2's signs_agree). A "decrease" answered
        # by its size cannot be told from a wrong sign without the formula: not checked.
        if direction == "decrease":
            details["sign"] = "not checked: decrease question without the Formula check (E3-B)"
            return None
        oriented, k = False, 1
    else:
        k = formula.details.get("k") if formula is not None else None
    if oriented and not isinstance(k, (int, float)):
        return None  # orientation unknown: no formula match (the Formula check reports it)
    flip = oriented and k < 0
    result = -program_value if flip else program_value
    if answer == 0 or result == 0:
        return None
    details["oriented_result"] = result
    if oriented and direction == "decrease":
        if result > 0:
            details["sign"] = "a decrease is asked and answered but the data show an increase"
            return "WRONG_FORMULA_ORDER"
        return None  # a real decline: signed (negative) or magnitude (positive) answer
    if (answer > 0) != (result > 0):
        if flip and "WRONG_FORMULA_ORDER" in formula.reason_codes and (answer > 0) == (program_value > 0):
            # The answer is the program's own base - compare: one error, the order, which the
            # Formula check reports; not a second, calculation error (#27, DEV run 22/12).
            details["sign"] = "the answer follows the program's reversed order (Formula: WRONG_FORMULA_ORDER)"
            return None
        details["sign"] = "the answer and the result have opposite signs"
        return "CALC_MISMATCH"
    return None


def _matches_formula_value(ctx: CheckContext, candidate: Mapping[str, Any], program_value: float, percent_like: bool) -> bool:
    """The program is k times the formula (Formula check, |k| != 1) and the answer is the
    formula's value: one error, the program's factor, which the Formula check reports."""
    formula = ctx.results.get("formula")
    k = formula.details.get("k") if formula is not None else None
    if not isinstance(k, (int, float)) or abs(k) == 1:
        return False
    scale = {None: 1.0, "unit": 1.0, "thousand": 1e3, "million": 1e6, "billion": 1e9}.get(candidate.get("claimed_scale"), 1.0)
    stated = candidate["parsed_answer"] * (1.0 if percent_like else scale)
    return _close(stated * abs(k), program_value)


_KNOWN_UNITS = frozenset({"VND", "percent", "VND_per_share"})


def _unit_check_reports_type(spec: Mapping[str, Any], candidate: Mapping[str, Any]) -> bool:
    """The Unit check reports WRONG_UNIT_TYPE: claimed and asked units are known and differ."""
    want, claimed = spec.get("output_unit"), candidate.get("claimed_unit")
    return want in _KNOWN_UNITS and claimed in _KNOWN_UNITS and want != claimed


def _scale_off(candidate: Mapping[str, Any], program_value: float, percent_like: bool) -> bool:
    if program_value == 0:
        return False
    scale = {None: 1.0, "unit": 1.0, "thousand": 1e3, "million": 1e6, "billion": 1e9}.get(candidate.get("claimed_scale"), 1.0)
    stated = candidate["parsed_answer"] * (1.0 if percent_like else scale)
    factors = _PERCENT_FACTORS if percent_like else _MONEY_FACTORS
    return any(_close(stated * f, program_value) for f in factors)
