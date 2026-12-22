"""Formula check of P1 (issue #18).

Contract: docs/FORMULA_POLICY.md v1.3 sections 2, 2.1, 6, 7, 8; registry in
``formula_registry.py``.

Question: does the candidate's program compute the formula the question asks for, with each
operand in its role (growth: the denominator is the base period)? The check compares meaning,
not text (see ``formula_registry``), and never looks at the stated answer.

Division of work, one error -> one code (policy 8):

- which item and which year a cell is: Evidence (WRONG_OPERAND_ITEM, MISSING_EVIDENCE,
  EVIDENCE_NOT_FOUND) and Period (WRONG_PERIOD). Formula only asks which *role* each program
  cell plays, so ``(v2025 - v2023) / v2023`` for a 2024 -> 2025 growth is a correct formula
  with a wrong year: Formula PASS, Period WRONG_PERIOD;
- whether the numbers add up: Calculation; scale and unit type: Unit.

Roles of the program's cells (what the spec intends each one to be):

- growth / difference: the two cells have different years -> the one on the compare side of
  the other (by the order of the spec's base and compare years) is ``compare``. Same year:
  an exact match with a required cell decides, the other cell takes the other role;
- share_margin: by item (``part`` item, ``whole`` item), else exact match and elimination;
- otherwise the roles are unresolved and the check is NOT_APPLICABLE (Evidence/Period report
  the operands).

Rules:

1. Spec not OK, an operation outside the registry, or a requirement without a year:
   NOT_APPLICABLE.
2. Guard (policy 2.1 items 3-4), read from the visible table: growth base value 0 or
   share_margin whole value 0 -> UNDEFINED_BASE_ZERO; negative -> OUT_OF_SCOPE_OPERATION.
   Both ABSTAIN, and kept next to any error found below.
3. No program, a program with no cell, or a program the executor cannot evaluate:
   NOT_APPLICABLE (Calculation reports NO_PROGRAM, PROGRAM_NOT_GROUNDED or CALC_ERROR).
4. The program computes no assignment of the formula: WRONG_FORMULA_OPERATION.
4b. Roles are the spec's. With a wrong year a program cell has no spec role of its own, and
   is read both by chronology (both years shifted) and by the cell that is exactly the
   spec's (one year wrong); agreeing with either is the formula as asked: the wrong year is
   Period's WRONG_PERIOD, never a formula code too (#27).
5. It does, but the denominator role holds the wrong operand (growth ``(c - b) / c``,
   share ``whole / part``): WRONG_FORMULA_DENOMINATOR.
6. It does with the right roles but with the sign flipped (``k < 0``):
   - growth / difference, ``base - compare``: for a "decrease" question it is the size of
     the decrease (policy 2.1 item 2) and PASSes; otherwise the result is signed
     ``compare - base`` (policy 2.1 item 2), so WRONG_FORMULA_ORDER. B2 compares magnitudes
     and cannot see this (policy 4.3);
   - lookup / share_margin, ``-v`` or ``-part / whole``: no such formula,
     WRONG_FORMULA_OPERATION.
7. ``|k| != 1``: the program is the formula times a power of ten. With a scale constant
   (100, 1e3, 1e6, 1e9) in the program it is a misapplied scale factor, WRONG_UNIT_SCALE
   (the code the Unit check gives when the answer itself is off by a scale; the verdict
   lists it once); otherwise another formula, WRONG_FORMULA_OPERATION. Without this an
   answer that copies a wrong program (growth x100 twice answered 2500%) would pass.
8. The registry compares on synthetic draws, so a term that is negligible there can still
   matter on the real table (review of #62: growth plus ``1e-16 * (c/b)^6`` matches growth
   with k = 1 on draws where c/b is near 1, and adds 100 to the result when c/b = 1000).
   So the matched program is also run on the visible cells and compared with ``k`` times
   the formula on the cells in their roles; off by more than rounding:
   WRONG_FORMULA_OPERATION. Skipped when a cell has no value or the program cannot run on
   the table (Evidence / the guard / Calculation report those). That value is kept as
   ``details["formula_on_table"]``: an extra term below rounding of huge operands (10 VND
   on B = 10^15) cannot be told from rounding here, so the Calculation check also holds
   the answer to the formula's own result with the tolerance of FORMULA_POLICY 5.
9. Otherwise PASS. ``details["k"]`` is the factor between the program and the formula; the
   Calculation check reads it to orient the candidate's result before it checks the sign of
   the answer, and to leave a scale slip of the program to this check.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Mapping, Sequence
from typing import Any

from src.verifiers.calculation import (
    SCALE_CONSTS,
    _finite_number,
    cells_from_context,
    execute,
)
from src.verifiers.cells import check_inputs, result_from_codes
from src.verifiers.check_result import NOT_APPLICABLE, CheckContext, CheckResult
from src.verifiers.formula_registry import (
    REGISTRY,
    Formula,
    Match,
    NotAssessable,
    evaluate,
    matches,
    operations_computed,
    required_denominator_value,
)

__all__ = ["CHECK_NAME", "formula_check", "intended_roles"]

CHECK_NAME = "formula"
Cell = tuple[str, int]
_ON_TABLE_REL_TOL = 1e-9  # as the registry's k: the executor's rounding is ~1e-16
_ON_TABLE_ULPS = 64  # rounding of a short program: epsilon x operand size, a few times over
_RATIO_OPERATIONS = ("growth", "share_margin")  # result is a plain fraction, not VND


def _requirements(spec: Mapping[str, Any]) -> dict[str, tuple[str | None, Any]]:
    return {r["role"]: (r["item"]["item_code"], r["period"]["year"]) for r in spec["operand_requirements"]}


def _by_elimination(cells: Sequence[Cell], known: dict[Cell, str | None], roles: tuple[str, str]) -> dict[Cell, str] | None:
    x, y = cells
    rx, ry = known[x], known[y]
    if rx and ry:
        return {x: rx, y: ry} if rx != ry else None
    if rx or ry:
        other = roles[1] if (rx or ry) == roles[0] else roles[0]
        return {x: rx or other, y: ry or other}
    return None


def intended_roles(operation: str, spec: Mapping[str, Any], cells: Sequence[Cell]) -> dict[Cell, str] | None:
    """Which role the spec intends for each program cell of a match, or None if unresolved."""
    req = _requirements(spec)
    if operation == "lookup":
        return {cells[0]: "value"}
    x, y = cells
    if operation in ("growth", "difference"):
        base_year, compare_year = req["base"][1], req["compare"][1]
        if x[1] != y[1] and base_year != compare_year:
            later_is_compare = compare_year > base_year
            x_is_compare = (x[1] > y[1]) == later_is_compare
            return {x: "compare", y: "base"} if x_is_compare else {x: "base", y: "compare"}
        exact = {c: next((role for role, cell in req.items() if cell == c), None) for c in cells}
        return _by_elimination(cells, exact, ("compare", "base"))
    if operation == "share_margin":
        part_item, whole_item = req["part"][0], req["whole"][0]
        by_item = {c: "part" if c[0] == part_item else "whole" if c[0] == whole_item else None for c in cells}
        if x[0] == y[0]:
            return None
        return _by_elimination(cells, by_item, ("part", "whole"))
    return None


def _exact_roles(operation: str, spec: Mapping[str, Any], cells: Sequence[Cell]) -> dict[Cell, str] | None:
    """growth / difference with a wrong year: the other reading, from the cell that is
    exactly a spec cell (its role), the other cell taking the remaining role."""
    if operation not in ("growth", "difference"):
        return None
    req = _requirements(spec)
    exact = {c: next((role for role, cell in req.items() if cell == c), None) for c in cells}
    return _by_elimination(cells, exact, ("compare", "base"))


def _readings(operation: str, spec: Mapping[str, Any], cells: Sequence[Cell]) -> list[dict[Cell, str]]:
    """Rule 4b. The spec's roles for the program cells, every way they can be read. With the
    spec's own cells there is one reading. With a wrong year (Period's WRONG_PERIOD) the
    chronological one (both years shifted) and the exact one (one year wrong) can differ:
    the formula is right if it agrees with either, so the wrong year is reported once, by
    Period, and an E3-A ablation without Period does not catch it here under another code
    (#27, DEV run 22/12)."""
    out = []
    for reading in (intended_roles(operation, spec, cells), _exact_roles(operation, spec, cells)):
        if reading is not None and reading not in out:
            out.append(reading)
    return out


def _guard(operation: str, spec: Mapping[str, Any], visible_context: Mapping[str, Any]) -> tuple[list[str], dict[str, Any]]:
    role = REGISTRY[operation].denominator
    value = required_denominator_value(spec, visible_context)
    if value is None:
        return [], {}
    if value == 0:
        return ["UNDEFINED_BASE_ZERO"], {"guard": f"{role} value is 0"}
    if value < 0:
        return ["OUT_OF_SCOPE_OPERATION"], {"guard": f"{role} value is negative"}
    return [], {}


def _not_assessed(codes: list[str], details: dict[str, Any], why: str) -> CheckResult:
    details["why"] = why
    if codes:
        return result_from_codes(CHECK_NAME, codes, details=details)
    return CheckResult(CHECK_NAME, NOT_APPLICABLE, details=details)


def _has_scale_constant(program: Any) -> bool:
    stack = [program]
    while stack:
        node = stack.pop()
        if isinstance(node, Mapping):
            c = node.get("const")
            if _finite_number(c) and any(abs(c - k) <= 1e-9 * k for k in SCALE_CONSTS):
                return True
            stack.extend(node.get("args", []))
    return False


def _on_table(program: Any, formula: Formula, match: Match, visible_context: Mapping[str, Any]) -> tuple[float | None, dict[str, float] | None]:
    """Rule 8. Returns (``k`` x formula on the visible cells, or None if it cannot be
    computed; the program and that value if they differ, else None).

    None as well when the comparison cannot be made (a cell without a value, an executor
    error such as a zero base): other checks report those."""
    cells = cells_from_context(visible_context)
    values = []
    for role in formula.roles:
        cell = cells.get(match.assignment[role])
        if cell is None or cell.value is None:
            return None, None
        values.append(cell.value)
    try:
        expected = match.k * formula.compute(*values)
    except ZeroDivisionError:
        return None, None
    if not math.isfinite(expected):
        return None, None
    result = execute(program, cells)
    if not result.ok or result.value_base is None:
        return expected, None
    # A result of 0 (unchanged data, policy 2.1) has no relative scale: allow the float
    # rounding of the operands themselves (VND for difference / lookup, a fraction otherwise),
    # a few ulps, not a share of their size: 1e-9 of B = 10^15 VND would let 10^6 VND of an
    # extra term through (#62 review).
    scale = 1.0 if formula.operation in _RATIO_OPERATIONS else max(abs(v) for v in values)
    abs_tol = _ON_TABLE_ULPS * sys.float_info.epsilon * abs(match.k) * scale
    if math.isclose(result.value_base, expected, rel_tol=_ON_TABLE_REL_TOL, abs_tol=abs_tol):
        return expected, None
    return expected, {"program": result.value_base, "formula_times_k": expected}


def _roles_agree(match: Match, intended: Mapping[Cell, str]) -> bool:
    return all(intended.get(cell) == role for role, cell in match.assignment.items())


def formula_check(ctx: CheckContext) -> CheckResult:
    spec, candidate, visible_context = ctx.spec, ctx.candidate, ctx.visible_context
    check_inputs(spec, candidate, visible_context)

    operation = spec.get("operation")
    requirements = spec.get("operand_requirements") or []
    if spec.get("status") != "OK" or operation not in REGISTRY or not requirements:
        return CheckResult(CHECK_NAME, NOT_APPLICABLE, details={"why": "spec status is not OK"})
    if any(r["period"]["year"] == "UNKNOWN" for r in requirements):
        return CheckResult(CHECK_NAME, NOT_APPLICABLE, details={"why": "spec has a requirement without a year"})

    formula = REGISTRY[operation]
    codes, details = _guard(operation, spec, visible_context)
    details = {"operation": operation, "formula": formula.text, **details}

    program = candidate.get("program")
    if program is None:
        return _not_assessed(codes, details, "no program (Calculation: NO_PROGRAM)")
    try:
        ev = evaluate(program)
    except NotAssessable as exc:
        return _not_assessed(codes, details, f"program cannot be evaluated ({exc.code}); Calculation reports it")
    if not ev.cells:
        return _not_assessed(codes, details, "program uses no cell (Calculation: PROGRAM_NOT_GROUNDED)")

    found = matches(ev, formula)
    if not found:
        details["program_computes"] = operations_computed(ev)
        return result_from_codes(CHECK_NAME, [*codes, "WRONG_FORMULA_OPERATION"], details=details)

    judged = [(m, intended_roles(operation, spec, list(m.assignment.values()))) for m in found]
    agreeing = [m for m in found if any(_roles_agree(m, r) for r in _readings(operation, spec, list(m.assignment.values())))]
    if agreeing:
        # A reading under which the program is the formula as written (k = 1) is preferred:
        # a sign flip or a power of ten is then not an artefact of a wrong year.
        match = min(agreeing, key=lambda m: (m.k != 1, abs(m.k) != 1))
        details["roles"] = {role: list(cell) for role, cell in match.assignment.items()}
        details["k"] = match.k
        if match.k < 0 and operation in ("growth", "difference"):
            details["order"] = "base - compare"
            if spec.get("direction") == "decrease":
                details["note"] = "size of a decrease written as base - compare (policy 2.1)"
            else:
                codes.append("WRONG_FORMULA_ORDER")
        elif match.k < 0:
            details["note"] = f"{operation} with its sign flipped"
            codes.append("WRONG_FORMULA_OPERATION")
        if abs(match.k) != 1:
            # The executor reads x100 and money scale factors as conversions and the result at
            # a sensible scale, so a correct program has |k| = 1. A leftover power of ten is a
            # scale factor misapplied in the program (x100 twice, money x100) or, without any
            # scale constant (the same cell added 10 times), another formula.
            codes.append("WRONG_UNIT_SCALE" if _has_scale_constant(candidate["program"]) else "WRONG_FORMULA_OPERATION")
        value, off = _on_table(program, formula, match, visible_context)  # rule 8
        if value is not None:
            # The formula's own result on the table, in the program's base units: the
            # Calculation check holds the answer to it too (#62 review, 22/12).
            details["formula_on_table"] = value
        if off is not None:
            details["on_table"] = off
            if "WRONG_FORMULA_OPERATION" not in codes:
                codes.append("WRONG_FORMULA_OPERATION")
        return result_from_codes(CHECK_NAME, codes, details=details)

    resolved = [(m, intended) for m, intended in judged if intended is not None]
    if not resolved:
        return _not_assessed(codes, details, "the program's operand roles cannot be told apart; Evidence/Period report the operands")

    match, intended = resolved[0]
    details["roles"] = {role: list(cell) for role, cell in match.assignment.items()}
    details["intended"] = {intended[cell]: list(cell) for cell in match.assignment.values()}
    denominator = formula.denominator
    if denominator is not None and intended[match.assignment[denominator]] != denominator:
        codes.append("WRONG_FORMULA_DENOMINATOR")
    else:  # cannot happen for the four registry formulas; never PASS a disagreement silently
        codes.append("WRONG_FORMULA_OPERATION")
    return result_from_codes(CHECK_NAME, codes, details=details)
