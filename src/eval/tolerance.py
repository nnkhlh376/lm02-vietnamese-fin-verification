"""Number matching tolerance (FORMULA_POLICY section 5), shared rule with B2 and P1.

percent: |answer - true| <= max(0.1, min(h, 0.5)) percentage points, where h is half a unit
         of the last digit the candidate wrote; h is used only when the written number has
         >= 2 significant digits, otherwise the fixed 0.1 applies.
money:   |answer - true| <= 0.5% x |true| after converting to VND. h is never used.

h depends on how the number is written ("19.0" differs from "19"), so the answer token is
read from raw_output exactly as B2 does (src/verifiers/calculation.py written_answer and
_half_unit_of_last_digit, PR #61). The logic is re-implemented here, not imported: the
evaluator does not import verifier code.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

PERCENT_FLOOR = 0.1
PERCENT_CAP = 0.5
MONEY_REL = 0.005
_EPS = 1e-9

_FENCE = re.compile(r"^`{3}(?:json)?[^\S\n]*\r?\n(.*?)\r?\n`{3}$", re.IGNORECASE | re.DOTALL)
# Keeps every JSON number as written: 19.0 stays "19.0", not the float 19.0.
_LITERAL_DECODER = json.JSONDecoder(parse_float=str, parse_int=str, parse_constant=str)


@dataclass(frozen=True)
class Precision:
    sig: int  # significant digits as written
    h: float  # half a unit of the last written digit

    def scaled(self, factor: float) -> Precision:
        return Precision(self.sig, self.h * abs(factor))


def precision_of(literal: str) -> Precision:
    """Significant digits and h of a written number, computed as B2 does.

    Leading zeros never count. Trailing zeros of the integer part do not count ("1200" -> 2,
    "20" -> 1); trailing zeros of the decimal part do ("1.0" -> 2, "20.0" -> 3).
    h = half a unit of the last written digit ("19" -> 0.5, "25.3" -> 0.05, "1200" -> 0.5).
    A Vietnamese decimal comma ("25,3") is accepted.
    """
    text = literal.strip().replace(" ", "")
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    try:
        d = Decimal(text)
    except InvalidOperation:
        return Precision(0, 0.0)
    if not d.is_finite():
        return Precision(0, 0.0)
    t = d.as_tuple()
    digits = "".join(map(str, t.digits)).lstrip("0")
    if t.exponent >= 0:
        digits = digits.rstrip("0")
    return Precision(len(digits), float(Decimal(5).scaleb(t.exponent - 1)))


def tolerance(true: float, unit: str, precision: Precision | None = None) -> float:
    if unit == "percent":
        if precision is not None and precision.sig >= 2:
            return max(PERCENT_FLOOR, min(precision.h, PERCENT_CAP))
        return PERCENT_FLOOR
    return MONEY_REL * abs(true)


def matches(answer: float, true: float, unit: str, precision: Precision | None = None) -> bool:
    bound = tolerance(true, unit, precision)
    return abs(answer - true) <= bound * (1 + _EPS) + 1e-12


def scale_matches(answer_scaled: float, true: float, unit: str, precision: Precision | None) -> bool:
    """Match after rescaling by 10^k, used only to detect WRONG_UNIT_SCALE.

    The fixed 0.1 floor is not applied here: on a rescaled small number it would turn
    unrelated values into "scale" errors. The bound is 0.5% relative, widened for percent
    by the rescaled h of the written number (capped at 0.5 points).
    """
    if true == 0:
        return False
    bound = MONEY_REL * abs(true)
    if unit == "percent" and precision is not None and precision.sig >= 2:
        bound = max(bound, min(precision.h, PERCENT_CAP))
    return abs(answer_scaled - true) <= bound * (1 + _EPS) + 1e-12


# ---------------------------------------------------------------- answer token from raw_output


def _finite(x) -> bool:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return False
    try:
        return math.isfinite(x)
    except OverflowError:
        return False


def written_answer(raw_output: str, parsed_answer: float) -> str | None:
    """The answer token as the model wrote it, or None (same rule as B2, PR #61).

    Top-level "answer" of the first JSON object in raw_output (inside a code fence or after
    leading text), used only when it is the same number as parsed_answer.
    """
    if not isinstance(raw_output, str) or not _finite(parsed_answer):
        return None
    text = raw_output.strip().removeprefix("\ufeff").strip()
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
        same = float(token) == float(parsed_answer)
    except (ValueError, OverflowError):
        return None
    return token if same else None


def answer_literal(raw_output: str, parsed_answer: float) -> str:
    """Literal used for h: the written token, else the shortest repr of parsed_answer (as B2)."""
    token = written_answer(raw_output, parsed_answer)
    if token is not None:
        return token
    if float(parsed_answer).is_integer() and abs(parsed_answer) < 1e15:
        return str(int(parsed_answer))
    return repr(float(parsed_answer))
