"""Program trees for the evaluator (FORMULA_POLICY v1.1 section 4.1).

Own small executor, independent of src/verifiers/calculation.py, so that gold-side
labels do not share code with the verifiers they score. Leaves: {"ref": {item_code, year}}
and {"const": n}; ops: add, sub, mul, div (2 args), neg (1 arg); depth <= 10, <= 20 leaves.

Formula comparison substitutes random values into the cells and compares the ratio
program / gold_formula across trials (GOLD_POLICY section 3, step 5).
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping

Cell = tuple[str, int]

BINARY_OPS = ("add", "sub", "mul", "div")
MAX_DEPTH = 10
MAX_LEAVES = 20
GROUNDED_CONSTS = (100.0, 1e3, 1e6, 1e9)
SCALE_EXPONENTS = (2, -2, 3, -3, 6, -6, 9, -9)
TRIALS = 8
_REL = 1e-6


class ProgramError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def _is_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def validate(node) -> None:
    """Raise ProgramError('INVALID_EXPR') unless node is a well-formed tree within limits."""
    leaves = 0

    def walk(n, depth):
        nonlocal leaves
        if depth > MAX_DEPTH:
            raise ProgramError("INVALID_EXPR", "depth > 10")
        if not isinstance(n, dict):
            raise ProgramError("INVALID_EXPR", "node is not an object")
        if "op" in n:
            args = n.get("args")
            if set(n) != {"op", "args"} or not isinstance(args, list):
                raise ProgramError("INVALID_EXPR", "bad operator node")
            arity = 2 if n["op"] in BINARY_OPS else 1 if n["op"] == "neg" else None
            if arity is None or len(args) != arity:
                raise ProgramError("INVALID_EXPR", f"op {n['op']!r}")
            for a in args:
                walk(a, depth + 1)
        elif "ref" in n:
            ref = n["ref"]
            if (
                set(n) != {"ref"}
                or not isinstance(ref, dict)
                or not isinstance(ref.get("item_code"), str)
                or not isinstance(ref.get("year"), int)
                or isinstance(ref.get("year"), bool)
            ):
                raise ProgramError("INVALID_EXPR", "bad ref")
            leaves += 1
        elif "const" in n:
            if set(n) != {"const"} or not _is_number(n["const"]) or not math.isfinite(n["const"]):
                raise ProgramError("INVALID_EXPR", "bad const")
            leaves += 1
        else:
            raise ProgramError("INVALID_EXPR", "unknown node")
        if leaves > MAX_LEAVES:
            raise ProgramError("INVALID_EXPR", "more than 20 leaves")

    walk(node, 1)


def is_valid(node) -> bool:
    try:
        validate(node)
    except ProgramError:
        return False
    return True


def refs(node) -> list[Cell]:
    """Cells referenced by a valid tree, in order, with repeats."""
    if "ref" in node:
        return [(node["ref"]["item_code"], int(node["ref"]["year"]))]
    if "op" in node:
        return [c for a in node["args"] for c in refs(a)]
    return []


def consts(node) -> list[float]:
    if "const" in node:
        return [float(node["const"])]
    if "op" in node:
        return [c for a in node["args"] for c in consts(a)]
    return []


def _is_ratio_minus_one(node) -> bool:
    """sub(div(ref_t1, ref_t2), const 1): same item, two different years."""
    if node.get("op") != "sub":
        return False
    left, right = node["args"]
    if "const" not in right or not math.isclose(float(right["const"]), 1.0):
        return False
    if left.get("op") != "div" or not all("ref" in a for a in left["args"]):
        return False
    (i1, y1), (i2, y2) = (refs(a)[0] for a in left["args"])
    return i1 == i2 and y1 != y2


def _strip_scale(node):
    """Drop outer multiplications/divisions by 100 or a scale factor (and neg)."""
    n = node
    while "op" in n:
        op, args = n["op"], n["args"]
        if op == "neg" or op == "mul" and _is_grounded_const(args[1]):
            n = args[0]
        elif op == "mul" and _is_grounded_const(args[0]):
            n = args[1]
        elif op == "div" and _is_grounded_const(args[1]):
            n = args[0]
        else:
            break
    return n


def _is_grounded_const(node) -> bool:
    return "const" in node and any(math.isclose(float(node["const"]), g) for g in GROUNDED_CONSTS)


def is_grounded(node, operation: str | None = None) -> bool:
    """FORMULA_POLICY 4.1: operands come through ref; const only 100 or 1e3/1e6/1e9.

    Single exception (v1.3): for a growth question, the whole program, once outer x/÷ by 100
    or a scale factor are removed, is v(m, t1) / v(m, t2) - 1. A const 1 anywhere else
    (1 - b/c, x 1, two 1s, or a difference/share/lookup question) stays not grounded.
    """
    if not refs(node):
        return False
    if all(any(math.isclose(c, g) for g in GROUNDED_CONSTS) for c in consts(node)):
        return True
    return operation == "growth" and _is_ratio_minus_one(_strip_scale(node))


def evaluate(node, values: Mapping[Cell, float]) -> float:
    """Evaluate a valid tree. Raises ProgramError REF_NOT_FOUND, DIV_BY_ZERO or NON_FINITE."""
    if "const" in node:
        return float(node["const"])
    if "ref" in node:
        cell = (node["ref"]["item_code"], int(node["ref"]["year"]))
        if cell not in values:
            raise ProgramError("REF_NOT_FOUND", f"{cell}")
        return float(values[cell])
    args = [evaluate(a, values) for a in node["args"]]
    op = node["op"]
    if op == "neg":
        out = -args[0]
    elif op == "add":
        out = args[0] + args[1]
    elif op == "sub":
        out = args[0] - args[1]
    elif op == "mul":
        out = args[0] * args[1]
    else:
        if args[1] == 0:
            raise ProgramError("DIV_BY_ZERO")
        out = args[0] / args[1]
    if not math.isfinite(out):
        raise ProgramError("NON_FINITE")
    return out


def substitute(node, mapping: Mapping[Cell, Cell]):
    """Copy of the tree with ref cells renamed by mapping."""
    if "ref" in node:
        cell = (node["ref"]["item_code"], int(node["ref"]["year"]))
        item, year = mapping.get(cell, cell)
        return {"ref": {"item_code": item, "year": year}}
    if "op" in node:
        return {"op": node["op"], "args": [substitute(a, mapping) for a in node["args"]]}
    return dict(node)


def constant_ratio(p, f, seed: int = 0, trials: int = TRIALS) -> float | None:
    """p / f if it is the same constant for every random substitution, else None."""
    cells = sorted(set(refs(p)) | set(refs(f)))
    rng = random.Random(seed)
    ratios = []
    for _ in range(trials):
        vals = {c: rng.uniform(10.0, 1000.0) for c in cells}
        try:
            pv, fv = evaluate(p, vals), evaluate(f, vals)
        except ProgramError:
            return None
        if fv == 0:
            continue
        ratios.append(pv / fv)
    if not ratios:
        return None
    r0 = ratios[0]
    if all(math.isclose(r, r0, rel_tol=_REL, abs_tol=1e-12) for r in ratios):
        return r0
    return None


def close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=_REL, abs_tol=1e-12)


def scale_exponent(ratio: float) -> int | None:
    """k if |ratio| == 10^k with k in {+-2, +-3, +-6, +-9}, else None."""
    for k in SCALE_EXPONENTS:
        if close(abs(ratio), 10.0**k):
            return k
    return None


def split_ratio(node):
    """(numerator, denominator) of the main division, ignoring constant factors and neg.

    Used to tell WRONG_FORMULA_DENOMINATOR from other formula errors. None if the tree
    has no such division.
    """
    n = node
    while "op" in n:
        op, args = n["op"], n["args"]
        if op == "neg" or op == "mul" and "const" in args[1]:
            n = args[0]
        elif op == "mul" and "const" in args[0]:
            n = args[1]
        elif op == "div" and "const" in args[1]:
            n = args[0]
        elif op == "div":
            return args[0], args[1]
        else:
            return None
    return None


def to_expr(node) -> str:
    """Readable infix form for audit sheets."""
    if node is None:
        return ""
    if "const" in node:
        c = node["const"]
        return str(int(c)) if float(c).is_integer() else str(c)
    if "ref" in node:
        return f"{node['ref']['item_code']}[{node['ref']['year']}]"
    a = [to_expr(x) for x in node["args"]]
    if node["op"] == "neg":
        return f"-({a[0]})"
    sym = {"add": "+", "sub": "-", "mul": "*", "div": "/"}[node["op"]]
    return f"({a[0]} {sym} {a[1]})"
