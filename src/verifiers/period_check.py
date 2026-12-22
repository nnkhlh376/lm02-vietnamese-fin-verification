"""Period/Scope check of P1 (issue #24).

Contract: docs/FORMULA_POLICY.md v1.3 sections 5, 6 and 7. Cell definitions: cells.py.

Question: are the periods and the scope of the evidence the ones the question asks for?
The check reads table metadata and the candidate's cell references, never values.

Table metadata (one rule for both fields: a known mismatch is REJECT, unknown is ABSTAIN;
missing metadata is never taken as correct):

- ``period_type``: ``annual`` passes (the spec is always annual). Missing, null or
  ``UNKNOWN``: METADATA_UNKNOWN. Any other value (e.g. quarterly): WRONG_PERIOD.
- scope. The parser copies the table scope into the spec when the question names none, so:
  * spec scope UNKNOWN: the question asks for no scope and the table scope is unknown:
    PASS with flag SCOPE_UNVERIFIED (report-only, SOURCE_A_ONLY, policy 5);
  * spec scope equals the table scope: PASS;
  * spec scope is separate/consolidated and the table scope is unknown: the question asks
    for a scope that cannot be checked: METADATA_UNKNOWN;
  * spec scope and table scope are both known and differ: WRONG_SCOPE.

  The scope's own outcome is written to ``details["scope_status"]`` (PASS, FAIL, or UNKNOWN
  for SCOPE_UNVERIFIED and for the METADATA_UNKNOWN of scope), so the scope column of
  ``verifier_output/1.0`` can be filled apart from the period (review of #62). A
  METADATA_UNKNOWN on ``period_type`` alone does not make the scope UNKNOWN.

Candidate periods: a cell the candidate *used* that exists in the table, of an item the spec
requires, with a year the spec does not ask for for that item: WRONG_PERIOD (e.g. revenue
2023 instead of 2024). Cells whose year is not in the table are EVIDENCE_NOT_FOUND and
cells of another item are WRONG_OPERAND_ITEM, both reported by the Evidence check; a
required cell the candidate never uses is MISSING_EVIDENCE there too. One error, one code.

While a required cell is missing from the visible table (the U questions), a substituted
year that exists is still WRONG_PERIOD: option (b) of #56, as in evidence_check. Table
metadata is still checked.

Ticker: the spec has no ticker. The parser marks a question that names another company than
the table as UNKNOWN (SPEC_UNKNOWN), so this check is NOT_APPLICABLE for it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.verifiers.cells import (
    as_lists,
    check_inputs,
    required_cells,
    result_from_codes,
    table_cells,
    used_cells,
)
from src.verifiers.check_result import NOT_APPLICABLE, CheckResult

__all__ = ["CHECK_NAME", "SCOPE_STATUS", "check_period"]

CHECK_NAME = "period"
SCOPE_STATUS = "scope_status"  # details key: PASS / FAIL / UNKNOWN for the scope alone

_SCOPES = frozenset({"separate", "consolidated"})
_UNKNOWN_VALUES = (None, "", "UNKNOWN")


def _period_type(context: Mapping[str, Any], codes: list[str], details: dict[str, Any]) -> None:
    period_type = context.get("period_type")
    details["table_period_type"] = period_type
    if period_type in _UNKNOWN_VALUES:
        codes.append("METADATA_UNKNOWN")
    elif period_type != "annual":
        codes.append("WRONG_PERIOD")


def _scope(spec: Mapping[str, Any], context: Mapping[str, Any], codes: list[str], flags: list[str], details: dict[str, Any]) -> None:
    spec_scope = spec.get("scope")
    table_scope = context.get("scope")
    details["spec_scope"], details["table_scope"] = spec_scope, table_scope
    table_known = table_scope in _SCOPES
    if spec_scope not in _SCOPES:
        # The question asks for no scope.
        if not table_known:
            flags.append("SCOPE_UNVERIFIED")
            details[SCOPE_STATUS] = "UNKNOWN"
        else:
            details[SCOPE_STATUS] = "PASS"
    elif not table_known:
        codes.append("METADATA_UNKNOWN")
        details[SCOPE_STATUS] = "UNKNOWN"
    elif spec_scope != table_scope:
        codes.append("WRONG_SCOPE")
        details[SCOPE_STATUS] = "FAIL"
    else:
        details[SCOPE_STATUS] = "PASS"


def check_period(spec: Mapping[str, Any], candidate: Mapping[str, Any], visible_context: Mapping[str, Any]) -> CheckResult:
    check_inputs(spec, candidate, visible_context)
    if spec.get("status") != "OK" or not spec.get("operand_requirements"):
        return CheckResult(CHECK_NAME, NOT_APPLICABLE, details={"why": "spec status is not OK"})

    codes: list[str] = []
    flags: list[str] = []
    details: dict[str, Any] = {}
    _period_type(visible_context, codes, details)
    _scope(spec, visible_context, codes, flags, details)

    required = required_cells(spec)
    if any(year == "UNKNOWN" for _, year in required):
        details["candidate_periods"] = "not checked: spec has a requirement without a year"
        return result_from_codes(CHECK_NAME, codes, flags, details)

    table = table_cells(visible_context)
    required_years: dict[str, set[int]] = {}
    for item, year in required:
        if item is not None:
            required_years.setdefault(item, set()).add(year)
    wrong = [c for c in used_cells(candidate) if c in table and c[0] in required_years and c[1] not in required_years[c[0]]]
    if wrong:
        details["wrong_period"] = as_lists(wrong)
        # Option (b), #56: a substituted year that exists in the table is an error of the
        # candidate even when a required cell is missing (PROJECT_CONTEXT 9 case 7).
        codes.append("WRONG_PERIOD")

    return result_from_codes(CHECK_NAME, codes, flags, details)
