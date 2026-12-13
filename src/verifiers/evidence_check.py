"""Evidence check of P1 (issue #24).

Contract: docs/FORMULA_POLICY.md v1.1 sections 4.1, 6 and 7.

Question: do the cells the candidate cites exist in the visible table, and are they the
items the Question Spec asks for? A number that happens to match is never enough: the check
looks only at cell references, never at values or at the answer.

Inputs: the Question Spec (``parse_question`` output), one candidate record
(``schemas/candidate_schema.json``) and the question's ``visible_context``. None of them may
carry gold/label fields.

Cited cells are the union of ``evidence_refs`` and the ``ref`` leaves of ``program``. The
cells that count as the operands the candidate *used* are the program refs when the program
has any, otherwise ``evidence_refs`` (an extra citation that the program does not use is
checked for existence but is not called a wrong operand).

Rules, in order:

1. Spec status is not OK, or a requirement has no year: NOT_APPLICABLE (the Question Spec
   check reports SPEC_UNKNOWN / OUT_OF_SCOPE_OPERATION).
2. A cell the spec requires is not in the visible table (``item_code`` null, or the
   (item, year) row is absent): MISSING_EVIDENCE -> UNKNOWN, whatever the candidate cites.
   No other evidence code is added: with the evidence missing the verifier cannot judge the
   candidate's citations (this makes the 5 U questions of #52 ABSTAIN, as #24 requires).
3. The candidate cites no cell at all: MISSING_EVIDENCE -> UNKNOWN.
4. A cited cell is not in the visible table: EVIDENCE_NOT_FOUND (REJECT).
5. A used cell exists but its item is not one the spec requires: WRONG_OPERAND_ITEM (REJECT).
6. A required item is not used at all and nothing in 4-5 explains it: MISSING_EVIDENCE.

A used cell with the right item but the wrong year is *not* reported here: the Period check
reports it as WRONG_PERIOD, so one error yields one code.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from src.verifiers.check_result import FAIL, NOT_APPLICABLE, PASS, REASON_EFFECT, REJECT, UNKNOWN, CheckResult, ensure_no_gold
from src.verifiers.question_spec import InputError

__all__ = ["CHECK_NAME", "check_evidence", "program_refs"]

CHECK_NAME = "evidence"

Cell = tuple[str, int]


def _cell(ref: Any, where: str) -> Cell:
    if not isinstance(ref, Mapping) or set(ref) != {"item_code", "year"}:
        raise InputError(f"{where}: a cell ref must have exactly item_code and year, got {ref!r}")
    item, year = ref["item_code"], ref["year"]
    if not isinstance(item, str) or not item or isinstance(year, bool) or not isinstance(year, int):
        raise InputError(f"{where}: bad cell ref {ref!r}")
    return item, year


def program_refs(program: Any) -> list[Cell]:
    """All ``ref`` leaves of a program tree, left to right, duplicates kept."""
    if program is None:
        return []
    out: list[Cell] = []
    stack: list[Any] = [program]
    while stack:
        node = stack.pop()
        if not isinstance(node, Mapping):
            raise InputError(f"program: node must be an object, got {node!r}")
        if "ref" in node:
            out.append(_cell(node["ref"], "program"))
        elif "args" in node:
            args = node["args"]
            if not isinstance(args, list):
                raise InputError("program: args must be a list")
            stack.extend(reversed(args))
        elif "const" not in node:
            raise InputError(f"program: unknown node {node!r}")
    return out


def _table_cells(context: Mapping[str, Any]) -> set[Cell]:
    rows = context.get("rows")
    if not isinstance(rows, list):
        raise InputError("visible_context.rows must be a list")
    return {_cell({"item_code": r.get("item_code"), "year": r.get("year")}, "visible_context.rows") for r in rows}


def _unique(cells: Iterable[Cell]) -> list[Cell]:
    return list(dict.fromkeys(cells))


def _as_lists(cells: Iterable[Cell]) -> list[list[Any]]:
    return [[item, year] for item, year in cells]


def _result(codes: list[str], details: dict[str, Any]) -> CheckResult:
    if not codes:
        status = PASS
    elif any(REASON_EFFECT[c] == REJECT for c in codes):
        status = FAIL
    else:
        status = UNKNOWN
    return CheckResult(CHECK_NAME, status, codes, details=details)


def check_evidence(spec: Mapping[str, Any], candidate: Mapping[str, Any], visible_context: Mapping[str, Any]) -> CheckResult:
    for obj, name in ((spec, "spec"), (candidate, "candidate"), (visible_context, "visible_context")):
        if not isinstance(obj, Mapping):
            raise InputError(f"{name} must be an object")
        ensure_no_gold(obj, name)
    if spec.get("question_id") != candidate.get("question_id"):
        raise InputError(f"spec is for {spec.get('question_id')!r} but candidate is for {candidate.get('question_id')!r}")

    requirements = spec.get("operand_requirements") or []
    if spec.get("status") != "OK" or not requirements:
        return CheckResult(CHECK_NAME, NOT_APPLICABLE, details={"why": "spec status is not OK"})
    if any(r["period"]["year"] == "UNKNOWN" for r in requirements):
        return CheckResult(CHECK_NAME, NOT_APPLICABLE, details={"why": "spec has a requirement without a year"})

    table = _table_cells(visible_context)

    # Rule 2: the evidence the question needs is not in the visible table.
    required: list[tuple[str | None, int]] = _unique((r["item"]["item_code"], r["period"]["year"]) for r in requirements)
    missing = [c for c in required if c[0] is None or c not in table]
    if missing:
        return _result(
            ["MISSING_EVIDENCE"],
            {"required": _as_lists(required), "missing_required": _as_lists(missing)},
        )

    declared = [_cell(r, "evidence_refs") for r in (candidate.get("evidence_refs") or [])]
    in_program = program_refs(candidate.get("program"))
    cited = _unique(declared + in_program)
    used = _unique(in_program) if in_program else _unique(declared)
    details: dict[str, Any] = {"required": _as_lists(required), "cited": _as_lists(cited)}

    # Rule 3: nothing cited.
    if not cited:
        return _result(["MISSING_EVIDENCE"], details)

    codes: list[str] = []
    required_items = {item for item, _ in required}

    # Rule 4: a cited cell does not exist.
    not_found = [c for c in cited if c not in table]
    if not_found:
        codes.append("EVIDENCE_NOT_FOUND")
        details["not_found"] = _as_lists(not_found)

    # Rule 5: an existing used cell is of an item the question does not ask for.
    wrong_item = [c for c in used if c in table and c[0] not in required_items]
    if wrong_item:
        codes.append("WRONG_OPERAND_ITEM")
        details["wrong_item"] = _as_lists(wrong_item)

    # Rule 6: a required item is never used, with no wrong cell to explain it.
    used_items = {c[0] for c in used if c in table}
    uncovered = sorted(required_items - used_items)
    if uncovered:
        details["uncovered_items"] = uncovered
        if not codes:
            codes.append("MISSING_EVIDENCE")

    return _result(codes, details)
