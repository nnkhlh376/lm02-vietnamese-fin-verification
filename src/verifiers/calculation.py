"""Safe executor and baseline B2 (calculation-only), issue #6.

Contract: docs/FORMULA_POLICY.md v1.3, sections 4 (executor, B2) and 5 (units, tolerance).

The executor evaluates a candidate's program tree against the visible table only:
- leaves are ``{"ref": {"item_code", "year"}}`` (a table cell) or ``{"const": number}``;
- operators are whitelisted: add, sub, mul, div, neg. There is no ``eval`` and no
  string code execution. String expressions go through ``expression_to_program``,
  which walks the Python AST with a whitelist;
- the tree is limited to depth 10 and 20 leaves, checked before evaluation.

B2 runs the executor and compares the result with the candidate's stated answer.
It does not check whether the formula fits the question. For example, a growth rate
divided by the wrong year is still accepted when the arithmetic matches. Catching
that is the job of P1.

Units are tracked as a dimension plus a scale. The value ``v`` means ``v * scale`` in
base units (VND, VND per share, or a plain fraction for ratios). A percent is a ratio
with scale 0.01. Inside the program, multiplying or dividing by 100, 1e3, 1e6 or 1e9
moves the scale (a unit conversion), so ``(c - b) / b * 100``, ``(c - b) * 100 / b`` and
``(c * 100 - b * 100) / b`` are all 25 percent. Any other constant is plain arithmetic,
for example an average divided by 2.

The *result* must end on a scale a reader uses (FORMULA_POLICY 4.2): a ratio as a fraction
(scale 1) or a percent (0.01); money in VND, thousand, million or billion. A factor left
over is arithmetic: the value is kept and read at the nearest such scale (in log10). So
``(c - b) / b * 100 * 100`` is 2500 percent, not 25, and a money cell times 100 is 100
times the money.

Run B2 over a candidate cache:
    python -m src.verifiers.calculation --candidates CANDS.jsonl \
        --inputs data/inputs/qa_inputs.jsonl --out b2_results.jsonl
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

__all__ = [
    "ALLOWED_OPS",
    "MAX_DEPTH",
    "MAX_LEAVES",
    "Cell",
    "ExecResult",
    "GoldLeakError",
    "InputError",
    "answer_matches",
    "cells_from_context",
    "execute",
    "expression_to_program",
    "parse_program_json",
    "run_b2",
    "written_answer",
]

ALLOWED_OPS = frozenset({"add", "sub", "mul", "div", "neg"})
MAX_DEPTH = 10
MAX_LEAVES = 20
MAX_EXPR_CHARS = 2000

# Constants that act as unit conversions (FORMULA_POLICY 4.1, 4.2): x100 turns a ratio into percent;
# 1e3, 1e6, 1e9 change the money scale (thousand, million, billion).
SCALE_CONSTS = (100.0, 1e3, 1e6, 1e9)
CLAIMED_SCALE = {None: 1.0, "unit": 1.0, "thousand": 1e3, "million": 1e6, "billion": 1e9}

PERCENT_ABS_TOL = 0.1  # percentage points (FORMULA_POLICY 5)
MONEY_REL_TOL = 0.005  # 0.5% of the true value (FORMULA_POLICY 5)
PERCENT_H_CAP = 0.5  # h never widens a percent tolerance beyond 0.5 points (FORMULA_POLICY 5)

# Internal dimensions. "scalar" is a bare constant; "UNKNOWN" is a cell whose unit is not known.
_MONEY, _PER_SHARE, _RATIO, _SCALAR, _UNKNOWN = "VND", "VND_per_share", "ratio", "scalar", "UNKNOWN"
_DIMENSIONAL = (_MONEY, _PER_SHARE)
_DIMENSIONLESS = (_RATIO, _SCALAR)

_ROOT = Path(__file__).resolve().parents[2]
_CANDIDATE_SCHEMA = _ROOT / "schemas" / "candidate_schema.json"
_CONTEXT_KEYS = frozenset({"table_id", "ticker", "statement", "scope", "period_type", "years", "rows"})
_ROW_KEYS = frozenset({"item_code", "item_name", "year", "value", "unit"})


# --------------------------------------------------------------------------- errors / data


class InputError(ValueError):
    """Verifier input is malformed or not allowed (raised, never turned into a verdict)."""


class GoldLeakError(InputError):
    """Verifier input carries a gold/label field. Verifiers must never see gold."""


class _ExecError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Cell:
    value: float | None
    unit: str  # "VND", "VND_per_share", "percent" or "UNKNOWN"


@dataclass(frozen=True)
class _Q:
    value: float
    dim: str
    scale: float = 1.0


@dataclass(frozen=True)
class ExecResult:
    """Executor output (FORMULA_POLICY 4.2).

    ``value`` is in the program's own scale; ``value_base`` is ``value * scale`` in base
    units (VND, VND per share, or a fraction for ratios). ``unit`` is one of percent, ratio,
    VND, VND_per_share, scalar, UNKNOWN.
    """

    status: str
    value: float | None = None
    unit: str | None = None
    scale: float | None = None
    error_code: str | None = None
    message: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == "OK"

    @property
    def value_base(self) -> float | None:
        return None if self.value is None else self.value * self.scale

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "value": self.value,
            "unit": self.unit,
            "scale": self.scale,
            "error_code": self.error_code,
            "message": self.message,
        }


def _error(code: str, message: str) -> ExecResult:
    return ExecResult(status="ERROR", error_code=code, message=message)


# --------------------------------------------------------------------------- parsing


def _reject_constant(token: str) -> float:
    raise _ExecError("INVALID_EXPR", f"non-finite number {token} in JSON")


def parse_program_json(text: str) -> Any:
    """Parse a JSON program, rejecting NaN/Infinity (FORMULA_POLICY 4.1). Raises InputError."""
    try:
        return json.loads(text, parse_constant=_reject_constant)
    except _ExecError as e:
        raise InputError(f"INVALID_EXPR: {e}") from None
    except json.JSONDecodeError as e:
        raise InputError(f"INVALID_EXPR: {e.msg}") from None


_AST_BINOPS = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.Div: "div"}


def expression_to_program(expr: str, names: Mapping[str, Mapping[str, Any]] | None = None) -> dict:
    """Convert a string expression to a program tree using a whitelisted AST walk.

    Allowed: + - * /, unary -, int/float literals, ``code[year]`` cell references and bare
    names declared in ``names`` (name -> {"item_code", "year"}). Everything else (calls,
    attributes, %, **, comparisons, strings…) raises InputError. Nothing is executed.
    """
    if not isinstance(expr, str) or not expr.strip():
        raise InputError("INVALID_EXPR: empty expression")
    if len(expr) > MAX_EXPR_CHARS:
        raise InputError("INVALID_EXPR: expression too long")
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except (SyntaxError, ValueError) as e:
        raise InputError(f"INVALID_EXPR: {e}") from None
    names = dict(names or {})

    def conv(node: ast.AST) -> dict:
        if isinstance(node, ast.BinOp) and type(node.op) in _AST_BINOPS:
            return {"op": _AST_BINOPS[type(node.op)], "args": [conv(node.left), conv(node.right)]}
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return {"op": "neg", "args": [conv(node.operand)]}
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            if not _finite_number(node.value):
                raise InputError("INVALID_EXPR: non-finite literal")
            return {"const": node.value}
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            year = node.slice
            if isinstance(year, ast.Constant) and type(year.value) is int:
                return {"ref": {"item_code": node.value.id, "year": year.value}}
        if isinstance(node, ast.Name) and node.id in names:
            ref = names[node.id]
            return {"ref": {"item_code": ref["item_code"], "year": ref["year"]}}
        raise InputError(f"INVALID_EXPR: {type(node).__name__} not allowed")

    program = conv(tree.body)
    try:
        _validate(program)
    except _ExecError as e:
        raise InputError(f"{e.code}: {e}") from None
    return program


# --------------------------------------------------------------------------- validation


def _is_number(x: Any) -> bool:
    return type(x) in (int, float)


def _finite_number(x: Any) -> bool:
    """An int or float that is finite as a float. JSON integers have no size limit, so an int
    too large for a float (10**400) is not finite here instead of raising OverflowError."""
    if not _is_number(x):
        return False
    try:
        return math.isfinite(x)
    except OverflowError:
        return False


def _as_float(x: float) -> float:
    """``float(x)``, with an int too large for a float mapped to +/-inf instead of raising."""
    try:
        return float(x)
    except OverflowError:
        return math.inf if x > 0 else -math.inf


def _validate(program: Any) -> None:
    """Shape, whitelist, depth and leaf checks before any evaluation. Iterative, so deeply
    nested input cannot exhaust the Python stack."""
    leaves = 0
    stack = [(program, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_DEPTH:
            raise _ExecError("INVALID_EXPR", f"tree deeper than {MAX_DEPTH}")
        if not isinstance(node, dict):
            raise _ExecError("INVALID_EXPR", f"node must be an object, got {type(node).__name__}")
        keys = set(node)
        if keys == {"ref"}:
            ref = node["ref"]
            if (
                not isinstance(ref, dict)
                or set(ref) != {"item_code", "year"}
                or not isinstance(ref["item_code"], str)
                or not ref["item_code"]
                or type(ref["year"]) is not int
            ):
                raise _ExecError("INVALID_EXPR", "ref must be {item_code: str, year: int}")
            leaves += 1
        elif keys == {"const"}:
            c = node["const"]
            if not _finite_number(c):
                raise _ExecError("INVALID_EXPR", "const must be a finite number")
            leaves += 1
        elif keys == {"op", "args"}:
            op, args = node["op"], node["args"]
            if op not in ALLOWED_OPS:
                raise _ExecError("INVALID_EXPR", f"op {op!r} not in whitelist")
            arity = 1 if op == "neg" else 2
            if not isinstance(args, list) or len(args) != arity:
                raise _ExecError("INVALID_EXPR", f"{op} takes {arity} argument(s)")
            stack.extend((a, depth + 1) for a in args)
        else:
            raise _ExecError("INVALID_EXPR", f"unexpected node keys {sorted(keys)}")
        if leaves > MAX_LEAVES:
            raise _ExecError("INVALID_EXPR", f"more than {MAX_LEAVES} leaves")


# --------------------------------------------------------------------------- evaluation


_RATIO_SCALES = (1.0, 0.01)  # fraction, percent
_MONEY_SCALES = (1.0, 1e3, 1e6, 1e9)  # unit, thousand, million, billion


def _is_scale_const(q: _Q) -> bool:
    return q.dim == _SCALAR and any(math.isclose(q.value, k) for k in SCALE_CONSTS)


def _final_scale(q: _Q) -> float:
    """The scale the result is read at. A ratio ends as a fraction or a percent, money in
    VND, thousand, million or billion; any other scale left by the program's constants is
    arithmetic, read at the nearest allowed scale in log10. Other units keep their scale
    (UNKNOWN cells: the Unit check abstains on them anyway)."""
    allowed = _RATIO_SCALES if q.dim == _RATIO else _MONEY_SCALES if q.dim in _DIMENSIONAL else ()
    if not allowed or any(math.isclose(q.scale, s) for s in allowed):
        return q.scale
    return min(allowed, key=lambda s: abs(math.log10(q.scale) - math.log10(s)))


def _finite(x: float) -> float:
    if not math.isfinite(x):
        raise _ExecError("NON_FINITE", "intermediate value is NaN or infinite")
    return x


def _addsub(op: str, a: _Q, b: _Q) -> _Q:
    value = a.value + b.value if op == "add" else a.value - b.value
    if _UNKNOWN in (a.dim, b.dim):
        return _Q(value, _UNKNOWN, a.scale if a.dim != _SCALAR else b.scale)
    if a.dim == _SCALAR and b.dim == _SCALAR:
        return _Q(value, _SCALAR)
    if _SCALAR in (a.dim, b.dim):  # a bare number only combines with a dimensionless quantity
        other = b if a.dim == _SCALAR else a
        if other.dim != _RATIO:
            raise _ExecError("UNIT_MISMATCH", f"cannot {op} a bare number and {other.dim}")
        return _Q(value, _RATIO, other.scale)
    if a.dim != b.dim:
        raise _ExecError("UNIT_MISMATCH", f"cannot {op} {a.dim} and {b.dim}")
    if not math.isclose(a.scale, b.scale):
        raise _ExecError("UNIT_MISMATCH", f"cannot {op} values at different scales")
    return _Q(value, a.dim, a.scale)


def _mul(a: _Q, b: _Q) -> _Q:
    value = a.value * b.value
    if a.dim == _SCALAR and b.dim == _SCALAR:
        return _Q(value, _SCALAR)
    if _SCALAR in (a.dim, b.dim):
        k, x = (a, b) if a.dim == _SCALAR else (b, a)
        scale = x.scale / k.value if _is_scale_const(k) else x.scale
        return _Q(value, x.dim, scale)
    if _UNKNOWN in (a.dim, b.dim):
        return _Q(value, _UNKNOWN, a.scale * b.scale)
    if a.dim in _DIMENSIONAL and b.dim in _DIMENSIONAL:
        raise _ExecError("UNIT_MISMATCH", f"cannot multiply {a.dim} by {b.dim}")
    dim = a.dim if a.dim in _DIMENSIONAL else b.dim
    return _Q(value, dim, a.scale * b.scale)


def _div(a: _Q, b: _Q) -> _Q:
    if b.value == 0:
        raise _ExecError("DIV_BY_ZERO", "denominator is zero")
    value = a.value / b.value
    if b.dim == _SCALAR:
        if a.dim == _SCALAR:
            return _Q(value, _SCALAR)
        scale = a.scale * b.value if _is_scale_const(b) else a.scale
        return _Q(value, a.dim, scale)
    if _UNKNOWN in (a.dim, b.dim):
        return _Q(value, _UNKNOWN, a.scale / b.scale)
    if a.dim == _SCALAR:
        if b.dim != _RATIO:
            raise _ExecError("UNIT_MISMATCH", f"cannot divide a bare number by {b.dim}")
        return _Q(value, _RATIO, 1.0 / b.scale)
    if a.dim == b.dim:
        return _Q(value, _RATIO, a.scale / b.scale)
    if b.dim == _RATIO:
        return _Q(value, a.dim, a.scale / b.scale)
    raise _ExecError("UNIT_MISMATCH", f"cannot divide {a.dim} by {b.dim}")


def _cell_q(cell: Cell) -> _Q:
    if cell.unit == "percent":
        return _Q(cell.value, _RATIO, 0.01)
    if cell.unit in _DIMENSIONAL:
        return _Q(cell.value, cell.unit)
    return _Q(cell.value, _UNKNOWN)


def _eval(node: dict, cells: Mapping[tuple[str, int], Cell]) -> _Q:
    if "ref" in node:
        key = (node["ref"]["item_code"], node["ref"]["year"])
        cell = cells.get(key)
        if cell is None or cell.value is None:
            raise _ExecError("REF_NOT_FOUND", f"cell {key[0]}[{key[1]}] not in the visible table")
        _finite(cell.value)
        return _cell_q(cell)
    if "const" in node:
        return _Q(float(node["const"]), _SCALAR)
    op, args = node["op"], [_eval(a, cells) for a in node["args"]]
    if op == "neg":
        q = _Q(-args[0].value, args[0].dim, args[0].scale)
    elif op in ("add", "sub"):
        q = _addsub(op, *args)
    elif op == "mul":
        q = _mul(*args)
    else:
        q = _div(*args)
    _finite(q.value)
    return q


def _unit_label(q: _Q) -> str:
    if q.dim == _RATIO:
        return "percent" if math.isclose(q.scale, 0.01) else "ratio"
    return q.dim


def execute(program: Any, cells: Mapping[tuple[str, int], Cell]) -> ExecResult:
    """Validate then evaluate ``program`` on ``cells`` (visible table only). Never raises for
    bad programs: errors come back as ExecResult(status="ERROR", error_code=...)."""
    try:
        _validate(program)
        q = _eval(program, cells)
    except _ExecError as e:
        return _error(e.code, str(e))
    q = _Q(q.value, q.dim, _final_scale(q))
    # A value finite at its own scale can still overflow in base units (2e299 at scale 1e9).
    # value_base is what B2 and P1 compare, so the result is NON_FINITE (FORMULA_POLICY 4.2).
    # Checked after _final_scale: the normalized scale is the one value_base uses.
    if not math.isfinite(q.value * q.scale):
        return _error("NON_FINITE", "result is infinite in base units")
    return ExecResult(status="OK", value=q.value, unit=_unit_label(q), scale=q.scale)


# --------------------------------------------------------------------------- inputs / anti-leak


def _find_gold_key(obj: Any, path: str = "$") -> str | None:
    stack = [(obj, path)]
    while stack:
        cur, p = stack.pop()
        if isinstance(cur, Mapping):
            for k, v in cur.items():
                if isinstance(k, str) and k.lower().startswith("gold"):
                    return f"{p}.{k}"
                stack.append((v, f"{p}.{k}"))
        elif isinstance(cur, list):
            stack.extend((v, f"{p}[{i}]") for i, v in enumerate(cur))
    return None


@lru_cache(maxsize=1)
def _candidate_validator() -> Draft202012Validator:
    schema = json.loads(_CANDIDATE_SCHEMA.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def _check_candidate(candidate: Any) -> None:
    if not isinstance(candidate, Mapping):
        raise InputError("candidate must be an object")
    leak = _find_gold_key(candidate)
    if leak:
        raise GoldLeakError(f"candidate carries a gold field at {leak}")
    # candidate_schema.json is a closed allowlist at every depth, so label fields are rejected here.
    errors = sorted(_candidate_validator().iter_errors(dict(candidate)), key=lambda e: list(e.path))
    if errors:
        raise InputError(f"candidate does not match candidate_schema.json: {errors[0].message}")


def cells_from_context(visible_context: Mapping[str, Any]) -> dict[tuple[str, int], Cell]:
    """Build the cell map from a qa_inputs ``visible_context``. Rejects gold or unknown keys."""
    if not isinstance(visible_context, Mapping):
        raise InputError("visible_context must be an object")
    leak = _find_gold_key(visible_context)
    if leak:
        raise GoldLeakError(f"visible_context carries a gold field at {leak}")
    extra = set(visible_context) - _CONTEXT_KEYS
    if extra:
        raise InputError(f"visible_context has unexpected keys {sorted(extra)}")
    cells: dict[tuple[str, int], Cell] = {}
    for row in visible_context.get("rows", []):
        if (
            not isinstance(row, Mapping)
            or set(row) - _ROW_KEYS
            or not isinstance(row.get("item_code"), str)
            or type(row.get("year")) is not int
        ):
            raise InputError(f"unexpected row shape: {row!r}")
        key = (row["item_code"], row["year"])
        if key in cells:
            raise InputError(f"duplicate cell {key[0]}[{key[1]}] in visible table")
        value = row.get("value")
        if value is not None and not _is_number(value):
            raise InputError(f"cell {key[0]}[{key[1]}] value must be a number or null")
        if type(value) is int and not _finite_number(value):
            raise InputError(f"cell {key[0]}[{key[1]}] value is too large for a float")
        unit = row.get("unit")
        cells[key] = Cell(
            value=None if value is None else float(value),
            unit=unit if unit in ("VND", "VND_per_share", "percent") else "UNKNOWN",
        )
    return cells


# --------------------------------------------------------------------------- tolerance


def _half_unit_of_last_digit(answer: float, answer_text: str | None) -> float | None:
    """h in FORMULA_POLICY 5: half a unit of the last written digit, only with >= 2 significant
    digits. Uses ``answer_text`` when given (Vietnamese decimal comma accepted), otherwise the
    shortest repr of the number. Trailing zeros of the integer part are not significant ("20" has
    one significant digit); trailing zeros after the decimal point are ("1,0" has two)."""
    if answer_text is not None:
        text = answer_text.strip().replace(" ", "")
        if "," in text and "." not in text:
            text = text.replace(",", ".")
    elif not _finite_number(answer):
        return None
    elif float(answer).is_integer() and abs(answer) < 1e15:
        text = str(int(answer))
    else:
        text = repr(float(answer))
    try:
        d = Decimal(text)
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None
    digits = "".join(map(str, d.as_tuple().digits)).lstrip("0")
    if d.as_tuple().exponent >= 0:
        digits = digits.rstrip("0")
    significant = len(digits)
    if significant < 2:
        return None
    return float(Decimal(5).scaleb(d.as_tuple().exponent - 1))  # inf, not OverflowError, for 1e400


def answer_matches(
    kind: str,
    true_value: float,
    answer: float,
    *,
    answer_scale: float = 1.0,
    answer_text: str | None = None,
) -> tuple[bool, float, bool]:
    """Shared tolerance rule (FORMULA_POLICY 5).

    ``kind`` is "percent" (values in percentage points) or "money" (VND or VND per share).
    For "money", ``true_value`` is in base units and ``answer`` is as written, at
    ``answer_scale`` (for example 1e9 for "tỷ"). Comparison is by magnitude, so a positive
    answer to a "giảm" question matches a negative difference (FORMULA_POLICY 2.1). Returns
    (match, tolerance_in_base_units, signs_agree).

    A non-finite value never matches: with ``true_value`` = inf the tolerance is inf too, and
    ``|1 - inf| <= inf`` would otherwise accept any answer.
    """
    true_value = _as_float(true_value)
    a = _as_float(answer) * answer_scale
    if kind == "percent":
        h = _half_unit_of_last_digit(answer, answer_text)
        tol = max(PERCENT_ABS_TOL, min(h or 0.0, PERCENT_H_CAP))
    elif kind == "money":
        # money never uses h: "1,0 tỷ" would otherwise allow a 5% error (FORMULA_POLICY 5)
        tol = MONEY_REL_TOL * abs(true_value)
    else:
        raise ValueError(f"unknown tolerance kind {kind!r}")
    finite = math.isfinite(a) and math.isfinite(true_value)
    match = finite and abs(abs(a) - abs(true_value)) <= tol + 1e-12 * max(1.0, abs(true_value))
    signs_agree = (a >= 0) == (true_value >= 0) or a == 0 or true_value == 0
    return match, tol, signs_agree


# --------------------------------------------------------------------------- written answer

_FENCE = re.compile(r"^`{3}(?:json)?[^\S\n]*\r?\n(.*?)\r?\n`{3}$", re.IGNORECASE | re.DOTALL)
# Keeps every JSON number as the text the model wrote: 19.0 stays "19.0", not the float 19.0.
_LITERAL_DECODER = json.JSONDecoder(parse_float=str, parse_int=str, parse_constant=str)


def written_answer(candidate: Mapping[str, Any]) -> str | None:
    """The answer token as the model wrote it, for ``h`` in FORMULA_POLICY 5.

    ``parsed_answer`` is a number, so "19.0" (three significant digits, h = 0.05) and "19" (two,
    h = 0.5) both arrive as 19. The token is read from ``raw_output``: the top-level "answer" of
    its first JSON object, inside a code fence or after leading text. It is used only when it is
    the same number as ``parsed_answer``; otherwise, or for non-JSON output, returns None and
    ``h`` falls back to ``parsed_answer``.
    """
    raw, answer = candidate.get("raw_output"), candidate.get("parsed_answer")
    if not isinstance(raw, str) or not _finite_number(answer):
        return None
    text = raw.strip().removeprefix("\ufeff").strip()
    fence = _FENCE.fullmatch(text)
    if fence:
        text = fence[1].strip()
    start = text.find("{")
    if start < 0:
        return None
    try:
        output, _ = _LITERAL_DECODER.raw_decode(text, start)
    except (ValueError, RecursionError):
        return None
    token = output.get("answer") if isinstance(output, dict) else None
    if not isinstance(token, str):
        return None
    try:
        same = float(token) == float(answer)
    except (ValueError, OverflowError):
        return None
    return token if same else None


# --------------------------------------------------------------------------- B2


def _verdict(candidate: Mapping, verdict: str, codes: list[str], details: dict) -> dict:
    return {
        "method": "B2",
        "candidate_id": candidate.get("candidate_id"),
        "question_id": candidate.get("question_id"),
        "verdict": verdict,
        "reason_codes": codes,
        "details": details,
    }


def run_b2(candidate: Mapping[str, Any], visible_context: Mapping[str, Any]) -> dict:
    """B2 calculation-only verifier (FORMULA_POLICY 4.3).

    - no parseable program -> ABSTAIN, NO_PROGRAM
    - executor error -> REJECT, CALC_ERROR
    - program but no parsed numeric answer -> REJECT, NO_ANSWER. The candidate is incomplete
      (a required output is missing), which is different from ABSTAIN (not enough evidence
      to decide). Proposed for FORMULA_POLICY v1.2.
    - result differs from the stated answer beyond tolerance -> REJECT, CALC_MISMATCH
    - otherwise -> ACCEPT. B2 does not check whether the formula fits the question.

    Known limitation: the stated answer is compared by magnitude (FORMULA_POLICY 2.1), so a
    positive "giảm 20%" matches a computed -20%. B2 therefore cannot catch a wrong
    increase/decrease direction. ``details.signs_agree`` records it for analysis; the
    direction check belongs to P1 (WRONG_FORMULA_ORDER).

    Raises GoldLeakError / InputError for inputs that carry gold or break the schema.
    """
    _check_candidate(candidate)
    cells = cells_from_context(visible_context)

    program = candidate.get("program")
    if program is None:
        return _verdict(candidate, "ABSTAIN", ["NO_PROGRAM"], {})

    result = execute(program, cells)
    details: dict[str, Any] = {"executor": result.to_dict()}
    if not result.ok:
        return _verdict(candidate, "REJECT", ["CALC_ERROR"], details)

    answer = candidate.get("parsed_answer")
    if not _finite_number(answer):
        return _verdict(candidate, "REJECT", ["NO_ANSWER"], details)
    answer_text = written_answer(candidate)
    details["answer_text"] = answer_text

    claimed_unit = candidate.get("claimed_unit")
    claimed_scale = CLAIMED_SCALE.get(candidate.get("claimed_scale"), 1.0)
    percent_like = result.unit in ("percent", "ratio")

    if claimed_unit == "percent" or (claimed_unit == "UNKNOWN" and percent_like):
        if result.unit in ("VND", "VND_per_share"):
            details["unit_conflict"] = f"program gives {result.unit}, answer claims percent"
            return _verdict(candidate, "REJECT", ["CALC_MISMATCH"], details)
        true_pct = result.value_base * 100 if percent_like else result.value_base
        if not math.isfinite(true_pct):
            details["non_finite"] = "computed percent is infinite"
            return _verdict(candidate, "REJECT", ["CALC_ERROR"], details)
        match, tol, signs = answer_matches("percent", true_pct, answer, answer_text=answer_text)
        details.update(computed=true_pct, answer=answer, compared_in="percent")
    else:
        if percent_like:
            details["unit_conflict"] = f"program gives {result.unit}, answer claims {claimed_unit}"
            return _verdict(candidate, "REJECT", ["CALC_MISMATCH"], details)
        if claimed_unit in ("VND", "VND_per_share") and result.unit in _DIMENSIONAL and result.unit != claimed_unit:
            details["unit_conflict"] = f"program gives {result.unit}, answer claims {claimed_unit}"
            return _verdict(candidate, "REJECT", ["CALC_MISMATCH"], details)
        match, tol, signs = answer_matches("money", result.value_base, answer, answer_scale=claimed_scale)
        scaled = _as_float(answer) * claimed_scale
        details.update(
            computed=result.value_base,
            answer=scaled if math.isfinite(scaled) else None,  # None: overflows at its claimed scale
            compared_in="base_units",
        )

    details.update(tolerance=tol, signs_agree=signs)
    if not match:
        return _verdict(candidate, "REJECT", ["CALC_MISMATCH"], details)
    return _verdict(candidate, "ACCEPT", [], details)


# --------------------------------------------------------------------------- CLI


def _read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run B2 (calculation-only) on a candidate cache.")
    ap.add_argument("--candidates", type=Path, required=True, help="candidate cache (.jsonl)")
    ap.add_argument("--inputs", type=Path, required=True, help="qa_inputs.jsonl (question_id, visible_context)")
    ap.add_argument("--out", type=Path, required=True, help="output .jsonl, one verdict per candidate")
    args = ap.parse_args(argv)

    contexts = {}
    for row in _read_jsonl(args.inputs):
        leak = _find_gold_key(row)
        if leak:
            raise GoldLeakError(f"{args.inputs} carries a gold field at {leak}")
        contexts[row["question_id"]] = row["visible_context"]

    counts: dict[str, int] = {}
    with args.out.open("w", encoding="utf-8") as out:
        for cand in _read_jsonl(args.candidates):
            ctx = contexts.get(cand.get("question_id"))
            if ctx is None:
                raise InputError(f"no visible_context for question_id {cand.get('question_id')!r}")
            res = run_b2(cand, ctx)
            counts[res["verdict"]] = counts.get(res["verdict"], 0) + 1
            out.write(json.dumps(res, ensure_ascii=False) + "\n")
    print(json.dumps({"written": str(args.out), "verdicts": counts}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
