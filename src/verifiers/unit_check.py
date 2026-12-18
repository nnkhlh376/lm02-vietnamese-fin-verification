"""Unit/Scale check of P1 (issue #24).

Contract: docs/FORMULA_POLICY.md v1.3 sections 5 and 6. Cell definitions: cells.py.

Question: are the units and scale words of the answer, and of the cells it rests on, the
ones the question asks for? The check does not judge the formula or recompute the answer.

1. Source cells (required cells present in the table, plus used cells present in the
   table). The unit of a cell comes from ``unit_audit`` (Nhân, column ``scale``) and must
   agree with the row's ``unit``. Item missing from the audit, audit scale ``UNKNOWN``, row
   unit missing/``UNKNOWN``, or the two disagreeing: METADATA_UNKNOWN. The audit's
   ``verification_status`` (today FROM_DICTIONARY_NOT_PDF_VERIFIED for every currency item)
   is recorded in ``details`` but is not by itself UNKNOWN: the unit is known, its PDF
   cross-check is not done yet.
2. Unit type: ``claimed_unit`` against the spec's ``output_unit``.
   Spec unit UNKNOWN or claimed unit UNKNOWN: METADATA_UNKNOWN (a unit that cannot be shown
   is not assumed). Different known units (VND vs percent vs VND_per_share): WRONG_UNIT_TYPE.
3. Scale word. ``percent`` and ``VND_per_share`` take no scale word (EPS is never
   multiplied by 1e3/1e6/1e9, policy 5); a scale word other than null/unit on them is
   WRONG_UNIT_SCALE. For VND any scale word is fine *by itself*: "51 082 868 triệu" answers
   "bao nhiêu tỷ đồng" correctly. Taking the claimed scale literally (null = no scale word =
   đồng) is what step 4 checks.
4. Scale by value, only when ``program_value`` is given (the executor's result for the
   candidate's own program, in base units: VND or percentage points; the P1 orchestrator
   passes it). The stated answer in base units is ``parsed_answer x scale``. If it matches
   ``program_value`` the scale is consistent. If it matches only after a pure scale factor
   (10^3k for money, 100 for percent vs ratio), the candidate computed right and wrote the
   wrong scale: WRONG_UNIT_SCALE. Otherwise the numbers just differ: no unit code, that is
   CALC_MISMATCH for the Calculation check. Matching here only detects a factor; the exact
   tolerance of policy 5 is applied by the Calculation check (calculation.answer_matches).
   Comparison is by magnitude, as in calculation.py (policy 2.1).

The executor of #6 tracks units, so a growth program with or without "* 100" gives the same
ratio and calculation_check reports it as 25 percentage points; an answer "0,25%" is then
off by 100 and is WRONG_UNIT_SCALE here, with or without "* 100" in the program.
"""

from __future__ import annotations

import csv
import math
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.verifiers.calculation import _finite_number
from src.verifiers.cells import (
    check_inputs,
    required_cells,
    result_from_codes,
    table_cells,
    used_cells,
)
from src.verifiers.check_result import NOT_APPLICABLE, CheckResult
from src.verifiers.question_spec import InputError

__all__ = ["CHECK_NAME", "DEFAULT_UNIT_AUDIT", "SCALE_FACTOR", "check_unit", "load_unit_audit"]

CHECK_NAME = "unit"

DEFAULT_UNIT_AUDIT = Path(__file__).resolve().parents[2] / "data" / "audit" / "unit_audit.csv"

# question_spec_schema requested_scale / candidate_schema claimed_scale vocabulary.
SCALE_FACTOR: Mapping[Any, float] = {None: 1.0, "unit": 1.0, "thousand": 1e3, "million": 1e6, "billion": 1e9}

_UNITS = frozenset({"VND", "percent", "VND_per_share"})
_NO_SCALE_WORD = (None, "unit")
_MONEY_FACTORS = tuple(10.0 ** (3 * k) for k in (-3, -2, -1, 1, 2, 3))
_PERCENT_FACTORS = (100.0, 0.01)
# Only to tell "same number" from "off by a scale factor"; factors are >= 100 apart.
_SAME_REL = 0.005


@lru_cache(maxsize=4)
def _load(path: str) -> Mapping[str, Mapping[str, str]]:
    with open(path, encoding="utf-8", newline="") as fh:
        return {row["item_code"]: dict(row) for row in csv.DictReader(fh)}


def load_unit_audit(path: Path | str = DEFAULT_UNIT_AUDIT) -> Mapping[str, Mapping[str, str]]:
    """``unit_audit.csv`` keyed by item_code (unique in the file)."""
    return _load(str(path))


def _source_units(
    cells: list[tuple[str, int]],
    context: Mapping[str, Any],
    audit: Mapping[str, Mapping[str, str]],
    codes: list[str],
    details: dict[str, Any],
) -> None:
    row_unit = {(r["item_code"], r["year"]): r.get("unit") for r in context["rows"]}
    problems: list[dict[str, Any]] = []
    status: dict[str, str] = {}
    for item, year in cells:
        entry = audit.get(item)
        audit_unit = entry.get("scale") if entry else None
        unit = row_unit.get((item, year))
        if entry:
            status[item] = entry.get("verification_status", "")
        if audit_unit in (None, "", "UNKNOWN") or unit in (None, "", "UNKNOWN") or audit_unit != unit:
            problems.append({"cell": [item, year], "row_unit": unit, "audit_unit": audit_unit})
    if status:
        details["audit_verification_status"] = status
    if problems:
        details["source_unit_problems"] = problems
        codes.append("METADATA_UNKNOWN")


def _close(a: float, b: float) -> bool:
    if not (math.isfinite(a) and math.isfinite(b)):
        return False
    return abs(abs(a) - abs(b)) <= _SAME_REL * max(abs(a), abs(b))


def check_unit(
    spec: Mapping[str, Any],
    candidate: Mapping[str, Any],
    visible_context: Mapping[str, Any],
    *,
    program_value: float | None = None,
    unit_audit: Mapping[str, Mapping[str, str]] | None = None,
) -> CheckResult:
    check_inputs(spec, candidate, visible_context)
    if spec.get("status") != "OK" or not spec.get("operand_requirements"):
        return CheckResult(CHECK_NAME, NOT_APPLICABLE, details={"why": "spec status is not OK"})
    audit = load_unit_audit() if unit_audit is None else unit_audit

    codes: list[str] = []
    details: dict[str, Any] = {}

    # 1. Source cells.
    table = table_cells(visible_context)
    sources = [c for c in required_cells(spec) if c in table]
    sources += [c for c in used_cells(candidate) if c in table and c not in sources]
    _source_units(sources, visible_context, audit, codes, details)

    # 2. Unit type.
    want = spec.get("output_unit")
    claimed = candidate.get("claimed_unit")
    claimed_scale = candidate.get("claimed_scale")
    details.update(output_unit=want, claimed_unit=claimed, requested_scale=spec.get("requested_scale"), claimed_scale=claimed_scale)
    if claimed_scale not in SCALE_FACTOR:
        raise InputError(f"candidate: unknown claimed_scale {claimed_scale!r}")
    if want not in _UNITS or claimed not in _UNITS:
        codes.append("METADATA_UNKNOWN")
        return result_from_codes(CHECK_NAME, codes, details=details)
    if claimed != want:
        codes.append("WRONG_UNIT_TYPE")
        return result_from_codes(CHECK_NAME, codes, details=details)

    # 3. Scale word.
    if want != "VND" and claimed_scale not in _NO_SCALE_WORD:
        codes.append("WRONG_UNIT_SCALE")
        return result_from_codes(CHECK_NAME, codes, details=details)
    if claimed_scale != spec.get("requested_scale"):
        details["scale_differs_from_requested"] = True

    # 4. Scale by value.
    answer = candidate.get("parsed_answer")
    if program_value is None or answer is None:
        details["scale_by_value"] = "not checked: no program value or no parsed answer"
    elif not (_finite_number(answer) and math.isfinite(program_value)) or program_value == 0:
        details["scale_by_value"] = "not checked: non-finite or zero program value"
    else:
        stated = answer * SCALE_FACTOR[claimed_scale]
        if not math.isfinite(stated):
            # e.g. 1e308 billion: the answer overflows at its claimed scale. Calculation
            # reports CALC_MISMATCH (as B2); nothing is written that JSON cannot hold.
            details["scale_by_value"] = "not checked: the answer overflows at its claimed scale"
            return result_from_codes(CHECK_NAME, codes, details=details)
        details["stated_base_value"] = stated
        if not _close(stated, program_value):
            factors = {"VND": _MONEY_FACTORS, "percent": _PERCENT_FACTORS}.get(want, ())  # EPS: no factor
            factor = next((f for f in factors if _close(stated * f, program_value)), None)
            if factor is not None:
                details["scale_factor_off"] = factor
                codes.append("WRONG_UNIT_SCALE")
            else:
                details["scale_by_value"] = "values differ by no scale factor (Calculation check)"

    return result_from_codes(CHECK_NAME, codes, details=details)
