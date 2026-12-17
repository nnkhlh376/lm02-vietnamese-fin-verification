"""Cell helpers shared by the P1 checks (issue #24).

One definition of "cited", "used" and "required" cells, so the Evidence and Period checks
cannot drift apart (FORMULA_POLICY v1.1 section 4.1, candidate_schema.json cell_ref):

- a cell is ``(item_code, year)``; ticker, statement and scope come from the table;
- *cited* cells: ``evidence_refs`` plus the ``ref`` leaves of ``program``;
- *used* cells: the program refs whenever ``program`` is not null (a program with only
  constants uses no cell), else ``evidence_refs``;
- *required* cells: ``(item_code, year)`` of the spec's operand requirements, item_code may
  be None (item not in the visible table).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from src.verifiers.check_result import (
    FAIL,
    PASS,
    REASON_EFFECT,
    REJECT,
    UNKNOWN,
    CheckResult,
    ensure_no_gold,
)
from src.verifiers.question_spec import InputError

__all__ = [
    "Cell",
    "as_lists",
    "check_inputs",
    "cited_cells",
    "declared_cells",
    "program_refs",
    "required_cells",
    "result_from_codes",
    "table_cells",
    "unique",
    "used_cells",
    "valued_cells",
]

Cell = tuple[str, int]


def _cell(ref: Any, where: str) -> Cell:
    if not isinstance(ref, Mapping) or set(ref) != {"item_code", "year"}:
        raise InputError(f"{where}: a cell ref must have exactly item_code and year, got {ref!r}")
    item, year = ref["item_code"], ref["year"]
    if not isinstance(item, str) or not item or isinstance(year, bool) or not isinstance(year, int):
        raise InputError(f"{where}: bad cell ref {ref!r}")
    return item, year


def unique(cells: Iterable[Any]) -> list[Any]:
    return list(dict.fromkeys(cells))


def as_lists(cells: Iterable[tuple[Any, Any]]) -> list[list[Any]]:
    return [[item, year] for item, year in cells]


def check_inputs(spec: Any, candidate: Any, visible_context: Any) -> None:
    """Shape, gold-isolation and join-key guard every check runs first."""
    for obj, name in ((spec, "spec"), (candidate, "candidate"), (visible_context, "visible_context")):
        if not isinstance(obj, Mapping):
            raise InputError(f"{name} must be an object")
        ensure_no_gold(obj, name)
    if spec.get("question_id") != candidate.get("question_id"):
        raise InputError(f"spec is for {spec.get('question_id')!r} but candidate is for {candidate.get('question_id')!r}")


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


def table_cells(context: Mapping[str, Any]) -> set[Cell]:
    rows = context.get("rows")
    if not isinstance(rows, list):
        raise InputError("visible_context.rows must be a list")
    return {_cell({"item_code": r.get("item_code"), "year": r.get("year")}, "visible_context.rows") for r in rows}


def valued_cells(context: Mapping[str, Any]) -> set[Cell]:
    """Table cells that carry a number. A row with ``value`` null names a cell but gives no
    evidence: the table has no figure for it."""
    cells = set()
    for r in context.get("rows") or []:
        value = r.get("value")
        if type(value) in (int, float):
            cells.add(_cell({"item_code": r.get("item_code"), "year": r.get("year")}, "visible_context.rows"))
    return cells


def declared_cells(candidate: Mapping[str, Any]) -> list[Cell]:
    return [_cell(r, "evidence_refs") for r in (candidate.get("evidence_refs") or [])]


def cited_cells(candidate: Mapping[str, Any]) -> list[Cell]:
    return unique(declared_cells(candidate) + program_refs(candidate.get("program")))


def used_cells(candidate: Mapping[str, Any]) -> list[Cell]:
    if candidate.get("program") is not None:
        return unique(program_refs(candidate["program"]))
    return unique(declared_cells(candidate))


def required_cells(spec: Mapping[str, Any]) -> list[tuple[str | None, Any]]:
    return unique((r["item"]["item_code"], r["period"]["year"]) for r in spec.get("operand_requirements") or [])


def result_from_codes(check: str, codes: list[str], flags: list[str] | None = None, details: dict | None = None) -> CheckResult:
    """FAIL if any REJECT code, UNKNOWN if only ABSTAIN codes, else PASS."""
    if not codes:
        status = PASS
    elif any(REASON_EFFECT[c] == REJECT for c in codes):
        status = FAIL
    else:
        status = UNKNOWN
    return CheckResult(check, status, codes, flags or (), details or {})
