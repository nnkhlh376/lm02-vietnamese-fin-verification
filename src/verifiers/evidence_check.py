"""Evidence check of P1 (issue #24).

Contract: docs/FORMULA_POLICY.md v1.1 sections 4.1, 6 and 7.

Question: do the cells the candidate cites exist in the visible table, and are they the
items the Question Spec asks for? A number that happens to match is never enough: the check
looks only at cell references, never at values or at the answer.

Inputs: the Question Spec (``parse_question`` output), one candidate record
(``schemas/candidate_schema.json``) and the question's ``visible_context``. None of them may
carry gold/label fields.

Cited cells are the union of ``evidence_refs`` and the ``ref`` leaves of ``program``. The
cells that count as the operands the candidate *used* are the program refs whenever the
candidate has a program (even one with no ref, e.g. only constants: then nothing is used),
and ``evidence_refs`` only when ``program`` is null. An extra citation that the program does
not use is checked for existence but is not called a wrong operand.

Rules, in order:

1. Spec status is not OK, or a requirement has no year: NOT_APPLICABLE (the Question Spec
   check reports SPEC_UNKNOWN / OUT_OF_SCOPE_OPERATION).
2. A cell the spec requires is not in the visible table (``item_code`` null, the
   (item, year) row is absent, or the row is there with ``value`` null: no figure, no
   evidence): MISSING_EVIDENCE (ABSTAIN). Option (b) of #56: errors the
   candidate makes independently are still reported (rule 5), so a U question ABSTAINs
   only when the candidate makes no such error (PROJECT_CONTEXT 6 and 9 case 7). Citing a
   cell the table lacks is not EVIDENCE_NOT_FOUND here: by policy 6 that code needs the
   required cells to be present; with them missing it is missing source data.
3. The candidate cites no cell at all: MISSING_EVIDENCE -> UNKNOWN.
4. A cited cell is not in the visible table (unknown item, or a year the table does not
   have): EVIDENCE_NOT_FOUND (REJECT).
5. A used cell exists but its item is not one the spec requires: WRONG_OPERAND_ITEM (REJECT).
6. Coverage, cell by cell: a required (item, year) is not used, the item is not used with
   some other existing year either (see below), and nothing in 4-5 explains it:
   MISSING_EVIDENCE. Example: growth needs revenue 2024 and 2025, the candidate uses only
   2025.

Division of work with the Period check: a used cell with a required item and an existing
year that the spec does not ask for for that item (e.g. 2023 instead of 2024) is *not*
reported here; the Period check reports it as WRONG_PERIOD, so one error yields one code.
A year the table does not have is EVIDENCE_NOT_FOUND here (rule 4), not WRONG_PERIOD.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.verifiers.cells import (
    as_lists,
    check_inputs,
    cited_cells,
    program_refs,
    required_cells,
    result_from_codes,
    table_cells,
    used_cells,
    valued_cells,
)
from src.verifiers.check_result import NOT_APPLICABLE, CheckResult

__all__ = ["CHECK_NAME", "check_evidence", "program_refs"]

CHECK_NAME = "evidence"


def check_evidence(spec: Mapping[str, Any], candidate: Mapping[str, Any], visible_context: Mapping[str, Any]) -> CheckResult:
    check_inputs(spec, candidate, visible_context)

    requirements = spec.get("operand_requirements") or []
    if spec.get("status") != "OK" or not requirements:
        return CheckResult(CHECK_NAME, NOT_APPLICABLE, details={"why": "spec status is not OK"})
    if any(r["period"]["year"] == "UNKNOWN" for r in requirements):
        return CheckResult(CHECK_NAME, NOT_APPLICABLE, details={"why": "spec has a requirement without a year"})

    table = table_cells(visible_context)
    valued = valued_cells(visible_context)

    # Rule 2: the evidence the question needs is not in the visible table, or has no value.
    required = required_cells(spec)
    missing = [c for c in required if c[0] is None or c not in valued]
    null_valued = [c for c in missing if c in table]
    cited = cited_cells(candidate)
    used = used_cells(candidate)
    details: dict[str, Any] = {"required": as_lists(required), "cited": as_lists(cited)}
    if null_valued:
        details["null_value_required"] = as_lists(null_valued)

    # Rule 3: nothing cited.
    if not cited:
        if missing:
            details["missing_required"] = as_lists(missing)
        return result_from_codes(CHECK_NAME, ["MISSING_EVIDENCE"], details=details)

    codes: list[str] = []
    required_items = {item for item, _ in required}

    # Rule 2: the evidence the question needs is not in the visible table; keep looking for
    # independent errors (option (b), #56).
    if missing:
        codes.append("MISSING_EVIDENCE")
        details["missing_required"] = as_lists(missing)

    # Rule 4: a cited cell does not exist (only meaningful when the required cells exist).
    not_found = [c for c in cited if c not in table]
    if not_found and missing:
        details["not_in_table"] = as_lists(not_found)
    elif not_found:
        codes.append("EVIDENCE_NOT_FOUND")
        details["not_found"] = as_lists(not_found)

    # Rule 5: an existing used cell is of an item the question does not ask for.
    wrong_item = [c for c in used if c in table and c[0] not in required_items]
    if wrong_item:
        codes.append("WRONG_OPERAND_ITEM")
        details["wrong_item"] = as_lists(wrong_item)

    # Rule 6: coverage per required cell. A required item used with an existing year the
    # spec does not ask for is a period substitution, left to the Period check.
    used_in_table = {c for c in used if c in table}
    required_years: dict[str, set[int]] = {}
    for item, year in required:
        required_years.setdefault(item, set()).add(year)
    substituted = {item for item, year in used_in_table if item in required_years and year not in required_years[item]}
    uncovered = [c for c in required if c not in used_in_table and c[0] not in substituted and c not in missing]
    if uncovered:
        details["uncovered_required"] = as_lists(uncovered)
        if not codes:
            codes.append("MISSING_EVIDENCE")

    return result_from_codes(CHECK_NAME, codes, details=details)
