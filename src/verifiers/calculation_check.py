"""Calculation check of P1, over the safe executor and B2 of #6 (issue #25).

Contract: docs/FORMULA_POLICY.md v1.1 sections 4.1, 4.2, 5, 6, 8; proposed_verifier.py.

The comparison of the stated answer with the program result is exactly B2's
(``calculation.run_b2``), so P1 and B2 share one tolerance rule (policy 5). What P1 adds:

1. ``program`` null: NO_PROGRAM -> UNKNOWN.
2. A program ``ref`` to a cell that is not in the visible table: NOT_APPLICABLE. The Evidence
   check reports it (MISSING_EVIDENCE or EVIDENCE_NOT_FOUND). B2 would say CALC_ERROR, but
   for P1 that would turn every missing-evidence question into REJECT (policy 8, last row).
3. A ``const`` other than 100 or a scale factor (1e3, 1e6, 1e9): PROGRAM_NOT_GROUNDED ->
   UNKNOWN (policy 4.1: operands must be refs, a number copied into the program is not
   grounded). The arithmetic is still checked, so a wrong result is also CALC_MISMATCH.
   The one exception proposed on #56, ``v(m, t1) / v(m, t2) - 1`` for growth, lives in the
   Formula Registry (``growth_constant_one_allowed``) and is off until the team agrees.
4. Executor error (INVALID_EXPR, DIV_BY_ZERO, NON_FINITE, UNIT_MISMATCH): CALC_ERROR -> FAIL,
   except a division by the spec's own base/whole when that cell is 0 in the table: the
   growth/share is undefined (policy 2.1), the Formula check says UNDEFINED_BASE_ZERO, and
   this check is NOT_APPLICABLE.
5. No parsed answer: NOT_APPLICABLE, so the verdict cannot be ACCEPT. B2 uses NO_ANSWER, a
   code proposed for FORMULA_POLICY v1.2 (#56) and not in v1.1; P1 will use it once v1.2 is
   merged.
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
   - "decrease" question (growth / difference): a positive answer is the size of the
     decrease and needs a result < 0; positive answer and result > 0 claims a decrease
     the data does not show: WRONG_FORMULA_ORDER (policy 2.1 item 2). A negative answer
     is the signed result (or, for a result > 0, a negative decrease) and is accepted;
   - any other question: the answer has the sign of the result, else CALC_MISMATCH.
   Growth / difference are checked only when the Formula check gave ``k`` (it is absent
   in ablation E3-B); lookup / share_margin always. A zero answer or result has no sign.

When the executor succeeds, ``details["program_value"]`` is the program's result in base
units: VND, VND per share, or percentage points for a ratio. The executor tracks units, so
``(new - old) / old`` and ``(new - old) / old * 100`` both give 25 points for a 25% growth;
the orchestrator requires this value on PASS.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from src.verifiers.calculation import SCALE_CONSTS, cells_from_context, execute, run_b2
from src.verifiers.cells import program_refs
from src.verifiers.check_result import (
    FAIL,
    NOT_APPLICABLE,
    PASS,
    UNKNOWN,
    CheckContext,
    CheckResult,
)
from src.verifiers.formula_registry import (
    growth_constant_one_allowed,
    required_denominator_value,
)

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
                out.append(float(node["const"]))
            stack.extend(node.get("args", []))
    return out


def _close(a: float, b: float) -> bool:
    return abs(abs(a) - abs(b)) <= _SAME_REL * max(abs(a), abs(b))


def calculation_check(ctx: CheckContext) -> CheckResult:
    candidate, visible_context = ctx.candidate, ctx.visible_context
    program = candidate.get("program")
    if program is None:
        return CheckResult(CHECK_NAME, UNKNOWN, ["NO_PROGRAM"])

    cells = cells_from_context(visible_context)
    missing = [list(c) for c in program_refs(program) if c not in cells or cells[c].value is None]
    if missing:
        return CheckResult(CHECK_NAME, NOT_APPLICABLE, details={"why": "program refs cells absent from the table (Evidence check)", "refs": missing})

    codes: list[str] = []
    details: dict[str, Any] = {}
    ungrounded = [k for k in program_constants(program) if not any(math.isclose(k, a) for a in _ALLOWED_CONSTS)]
    if ungrounded and growth_constant_one_allowed(ctx.spec, program):
        ungrounded.remove(1.0)  # the registered growth form, exactly one constant 1
    if ungrounded:
        codes.append("PROGRAM_NOT_GROUNDED")
        details["ungrounded_constants"] = ungrounded

    result = execute(program, cells)
    details["executor"] = result.to_dict()
    if not result.ok and result.error_code == "DIV_BY_ZERO" and required_denominator_value(ctx.spec, visible_context) == 0:
        # The question's own base/whole is 0: growth or share is undefined (policy 2.1), the
        # Formula check reports UNDEFINED_BASE_ZERO (ABSTAIN). Not a calculation error.
        details["why"] = "the required denominator is 0 in the table (Formula: UNDEFINED_BASE_ZERO)"
        return CheckResult(CHECK_NAME, NOT_APPLICABLE, details=details)
    if not result.ok:
        if codes and result.error_code == "UNIT_MISMATCH":
            # A number copied into the program has no unit, so the executor cannot combine it
            # with VND: the error is the missing grounding itself, not a second error.
            return CheckResult(CHECK_NAME, UNKNOWN, codes, details=details)
        return CheckResult(CHECK_NAME, FAIL, ["CALC_ERROR", *codes], details=details)

    percent_like = result.unit in ("percent", "ratio")
    program_value = result.value_base * 100 if percent_like else result.value_base
    details["program_value"] = program_value
    details["program_value_unit"] = "percent_points" if percent_like else result.unit

    answer = candidate.get("parsed_answer")
    if answer is None or not math.isfinite(answer):
        details["why"] = "no parsed answer (NO_ANSWER, FORMULA_POLICY v1.2 pending)"
        if codes:
            return CheckResult(CHECK_NAME, UNKNOWN, codes, details=details)
        return CheckResult(CHECK_NAME, NOT_APPLICABLE, details=details)

    b2 = run_b2(candidate, visible_context)
    details["b2"] = {k: b2["details"].get(k) for k in ("computed", "answer", "compared_in", "tolerance", "signs_agree", "unit_conflict")}
    if b2["verdict"] == "REJECT" and "CALC_MISMATCH" in b2["reason_codes"]:
        if "unit_conflict" in b2["details"]:
            details["left_to_unit"] = "unit type"
        elif _scale_off(candidate, program_value, percent_like):
            details["left_to_unit"] = "scale factor"
        elif _matches_formula_value(ctx, candidate, program_value, percent_like):
            details["left_to_formula"] = "program off by a power of ten, the answer is the formula's value"
        else:
            codes.append("CALC_MISMATCH")
    elif b2["verdict"] != "ACCEPT":
        raise RuntimeError(f"B2 gave {b2['verdict']} {b2['reason_codes']} after a successful execution")

    if "CALC_MISMATCH" not in codes:
        sign_code = _answer_sign_code(ctx, program_value, candidate["parsed_answer"], details)
        if sign_code:
            codes.append(sign_code)

    if any(c in ("CALC_MISMATCH", "WRONG_FORMULA_ORDER") for c in codes):
        return CheckResult(CHECK_NAME, FAIL, codes, details=details)
    if codes:
        return CheckResult(CHECK_NAME, UNKNOWN, codes, details=details)
    return CheckResult(CHECK_NAME, PASS, details=details)


def _answer_sign_code(ctx: CheckContext, program_value: float, answer: float, details: dict[str, Any]) -> str | None:
    """Rule 7. Returns the reason code for a wrong answer sign, or None."""
    operation, direction = ctx.spec.get("operation"), ctx.spec.get("direction")
    formula = ctx.results.get("formula")
    k = formula.details.get("k") if formula is not None else None
    if operation in ("growth", "difference") and not isinstance(k, (int, float)):
        return None  # orientation unknown (no formula match, or ablation E3-B)
    flip = operation in ("growth", "difference") and k < 0
    result = -program_value if flip else program_value
    if answer == 0 or result == 0:
        return None
    details["oriented_result"] = result
    if operation in ("growth", "difference") and direction == "decrease":
        if answer > 0 and result > 0:
            details["sign"] = "a decrease is claimed but the result is an increase"
            return "WRONG_FORMULA_ORDER"
        return None
    if (answer > 0) != (result > 0):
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


def _scale_off(candidate: Mapping[str, Any], program_value: float, percent_like: bool) -> bool:
    if program_value == 0:
        return False
    scale = {None: 1.0, "unit": 1.0, "thousand": 1e3, "million": 1e6, "billion": 1e9}.get(candidate.get("claimed_scale"), 1.0)
    stated = candidate["parsed_answer"] * (1.0 if percent_like else scale)
    factors = _PERCENT_FACTORS if percent_like else _MONEY_FACTORS
    return any(_close(stated * f, program_value) for f in factors)
