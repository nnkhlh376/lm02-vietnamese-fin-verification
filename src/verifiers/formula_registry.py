"""Formula Registry of P1 (issue #18).

Contract: docs/FORMULA_POLICY.md v1.1 sections 2 (operations and operand roles), 2.1
(conventions), 4.1 (constants in a program).

The registry says, for each in-scope operation, which operand roles it has and what the
formula computes from them:

    operation      roles            formula                          denominator
    lookup         value            v(value)                         -
    difference     compare, base    v(compare) - v(base)             -
    growth         compare, base    (v(compare) - v(base)) / v(base)  base
    share_margin   part, whole      v(part) / v(whole)               whole

Which (part, whole) pairs ``share_margin`` accepts is decided by the Question Spec (policy 2.2,
``question_spec.py``): a spec with a pair outside the registry is OUT_OF_SCOPE before any
check runs.

How a program is compared with a formula: by meaning, not by text. ``(c - b) / b * 100``,
``100 * (c - b) / b``, ``c / b * 100 - 100`` and ``(c / b - 1) * 100`` are one growth formula.
The program runs on the safe executor of #6 over synthetic cell values (``N_DRAWS`` fixed
random draws, the same on every run). It matches a formula for an assignment of its cells to
the formula's roles when ``program / formula`` is the same constant ``k`` on every draw and
``k`` is +/-10^n. The executor turns every x100 and every scale factor 1e3, 1e6, 1e9 into a
unit conversion, so the result is in base units and ``k`` only carries a sign (read for the
direction, policy 2.1) or a power of ten written as plain arithmetic, e.g. x0.01 (a scale
slip: the Unit check's WRONG_UNIT_SCALE, not a formula error). Any other ``k``, for example
the 2 of an average, is a different formula.

The registry never reads real cell values or the stated answer; ``formula_check.py`` reads
the table only for the base/whole guard of policy 2.1.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from itertools import permutations
from typing import Any

from src.verifiers.calculation import SCALE_CONSTS, _finite_number, execute
from src.verifiers.calculation import Cell as ExecCell
from src.verifiers.cells import Cell, program_refs, unique

__all__ = [
    "GROWTH_RATIO_MINUS_ONE_ALLOWED",
    "N_DRAWS",
    "REGISTRY",
    "Evaluated",
    "Formula",
    "Match",
    "NotAssessable",
    "evaluate",
    "growth_constant_one_allowed",
    "is_ratio_minus_one",
    "matches",
    "operations_computed",
    "required_denominator_value",
]


@dataclass(frozen=True)
class Formula:
    operation: str
    roles: tuple[str, ...]
    compute: Callable[..., float]  # positional arguments in ``roles`` order, base units
    denominator: str | None
    text: str


REGISTRY: Mapping[str, Formula] = {
    "lookup": Formula("lookup", ("value",), lambda v: v, None, "v(value)"),
    "difference": Formula("difference", ("compare", "base"), lambda c, b: c - b, None, "v(compare) - v(base)"),
    "growth": Formula("growth", ("compare", "base"), lambda c, b: (c - b) / b, "base", "(v(compare) - v(base)) / v(base) x 100"),
    "share_margin": Formula("share_margin", ("part", "whole"), lambda p, w: p / w, "whole", "v(part) / v(whole) x 100"),
}

N_DRAWS = 4
_SEED = 18
_LOW, _HIGH = 10.0, 1000.0
_SAME_K = 1e-9  # relative; the executor's rounding is ~1e-16
_MAX_POWER = 12

# FORMULA_POLICY 4.1 allows only 100 and scale factors as constants, so (c / b - 1) * 100 is
# PROGRAM_NOT_GROUNDED today. The structured exception proposed on #56 is implemented here and
# off until the team agrees; turning it on is this one line (tests cover both settings).
GROWTH_RATIO_MINUS_ONE_ALLOWED = False


class NotAssessable(Exception):
    """The program cannot be evaluated on synthetic cells (executor error code in ``code``)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Evaluated:
    """A program evaluated on ``N_DRAWS`` synthetic draws of its distinct cells."""

    cells: tuple[Cell, ...]
    draws: tuple[Mapping[Cell, float], ...]
    values: tuple[float, ...]  # base units: VND, or a plain fraction for a ratio


@dataclass(frozen=True)
class Match:
    assignment: Mapping[str, Cell]  # role -> program cell
    k: float  # program = k * formula, k = +/-10^n


def evaluate(program: Any) -> Evaluated:
    """Run ``program`` on synthetic VND cells. Raises NotAssessable on an executor error."""
    cells = tuple(unique(program_refs(program)))
    rng = random.Random(_SEED)
    draws, values = [], []
    for _ in range(N_DRAWS):
        draw = {c: rng.uniform(_LOW, _HIGH) for c in cells}
        result = execute(program, {c: ExecCell(v, "VND") for c, v in draw.items()})
        if not result.ok:
            raise NotAssessable(result.error_code)
        draws.append(draw)
        values.append(result.value_base)
    return Evaluated(cells, tuple(draws), tuple(values))


def _constant_ratio(ev: Evaluated, formula: Formula, combo: tuple[Cell, ...]) -> float | None:
    ratios = []
    for draw, value in zip(ev.draws, ev.values):
        expected = formula.compute(*(draw[c] for c in combo))
        if expected == 0 or not math.isfinite(expected):
            return None
        ratios.append(value / expected)
    k = ratios[0]
    if k == 0 or not all(math.isclose(r, k, rel_tol=_SAME_K) for r in ratios):
        return None
    power = math.log10(abs(k))
    if abs(power - round(power)) > 1e-9 or abs(round(power)) > _MAX_POWER:
        return None
    return math.copysign(10.0 ** round(power), k)


def matches(ev: Evaluated, formula: Formula) -> list[Match]:
    """Every assignment of distinct program cells to the formula's roles under which the
    program is ``k`` times the formula. Cells left out must cancel (the draws vary them)."""
    out = []
    for combo in permutations(ev.cells, len(formula.roles)):
        k = _constant_ratio(ev, formula, combo)
        if k is not None:
            out.append(Match(dict(zip(formula.roles, combo)), k))
    return out


def operations_computed(ev: Evaluated) -> list[str]:
    """The registry operations the program computes under some assignment (error analysis)."""
    return [name for name, formula in REGISTRY.items() if matches(ev, formula)]


def required_denominator_value(spec: Mapping[str, Any], visible_context: Mapping[str, Any]) -> float | None:
    """Table value of the cell the spec puts in the denominator (growth base, share whole),
    or None when the operation has no denominator or the cell has no numeric value."""
    formula = REGISTRY.get(spec.get("operation"))
    if formula is None or formula.denominator is None:
        return None
    req = next((r for r in spec.get("operand_requirements") or [] if r["role"] == formula.denominator), None)
    if req is None:
        return None
    key = (req["item"]["item_code"], req["period"]["year"])
    value = next((r.get("value") for r in visible_context.get("rows") or [] if (r.get("item_code"), r.get("year")) == key), None)
    return None if isinstance(value, bool) or not isinstance(value, (int, float)) else value


# ----------------------------------------------------------------- growth as ratio - 1


def _is_scale_const(node: Any) -> bool:
    return (
        isinstance(node, Mapping)
        and set(node) == {"const"}
        and _finite_number(node["const"])  # 10**400 would make isclose raise OverflowError
        and any(math.isclose(node["const"], k) for k in SCALE_CONSTS)
    )


def _strip_scale(node: Any) -> Any:
    while isinstance(node, Mapping) and node.get("op") in ("mul", "div") and len(node.get("args", ())) == 2:
        left, right = node["args"]
        if _is_scale_const(right):
            node = left
        elif node["op"] == "mul" and _is_scale_const(left):
            node = right
        else:
            break
    return node


def _ref(node: Any) -> tuple[str, int] | None:
    if isinstance(node, Mapping) and set(node) == {"ref"} and isinstance(node["ref"], Mapping):
        return node["ref"].get("item_code"), node["ref"].get("year")
    return None


def is_ratio_minus_one(program: Any) -> bool:
    """``v(m, t1) / v(m, t2) - 1``, optionally times 100 or a scale factor: the only place the
    #56 proposal lets a constant 1 into a program. Same item, two different years."""
    node = _strip_scale(program)
    if not (isinstance(node, Mapping) and node.get("op") == "sub" and len(node.get("args", ())) == 2):
        return False
    ratio, one = node["args"]
    if not (isinstance(one, Mapping) and set(one) == {"const"} and type(one["const"]) in (int, float) and one["const"] == 1):
        return False
    if not (isinstance(ratio, Mapping) and ratio.get("op") == "div" and len(ratio.get("args", ())) == 2):
        return False
    a, b = (_ref(x) for x in ratio["args"])
    return a is not None and b is not None and a[0] == b[0] and a[1] != b[1]


def growth_constant_one_allowed(spec: Mapping[str, Any], program: Any) -> bool:
    """Whether the Calculation check may treat one constant 1 as grounded (#56 proposal).

    Only when all of these hold: the switch is on; the question is a growth question; the
    whole program (up to scale factors) is ``v(m, t1) / v(m, t2) - 1``, so the 1 is the one of
    "ratio - 1" and nowhere else; and the registry's growth formula recognizes the program
    (``matches`` finds an assignment). A 1 anywhere else, a 1 in a difference / share /
    lookup program, or a shape the registry does not match stays PROGRAM_NOT_GROUNDED.
    Which years and which scale the program uses is the Formula check's business, not this
    one's: ``v(m, base) / v(m, compare) - 1`` is still a growth structure, and Formula
    reports its denominator."""
    if not (GROWTH_RATIO_MINUS_ONE_ALLOWED and spec.get("operation") == "growth" and is_ratio_minus_one(program)):
        return False
    try:
        return bool(matches(evaluate(program), REGISTRY["growth"]))
    except NotAssessable:
        return False
