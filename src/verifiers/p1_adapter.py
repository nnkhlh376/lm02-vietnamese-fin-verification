"""Write P1's result as ``verifier_output/1.0`` (schemas/verifier_output_schema.json, PR #60).

P1 (``proposed_verifier.P1Verifier.verify``) returns a detailed record for error analysis.
This module turns it into the shared record every verifier writes, so the evaluator (#66)
and the runner read B0/B1/B2/P1 the same way. P1's logic and verdict are unchanged.

Mapping, as agreed with Long in the review of #62:

- ``verifier_id``: ``P1`` for full P1, ``P1-E3A`` / ``P1-E3B`` / ``P1-E3C`` for an ablation.
  ``verifier_version`` keeps P1's own version string (``P1_v1.0``, ``P1_v1.0-E3-A``).
- ``check_results``: the seven columns of the schema. ``scope`` comes from the Period check's
  ``details["scope_status"]``; a check that did not run (spec not OK, or left out by the
  ablation) is NOT_APPLICABLE.
- ``trace``: one step per check, in P1's order, with the check's full result as canonical
  JSON (status, codes, flags, details), then a ``p1`` step with ``spec_status``,
  ``not_verified`` and ``ablation``. Nothing of the detailed record is dropped except
  ``report_group``: the evaluator reads the scope group from the gold's
  ``verification_level`` (GOLD_POLICY), not from the verifier.
- ``scores`` is empty and ``llm`` is null: P1 has no score and calls no model.

Only a ``candidate/1.0`` or ``candidate/1.1`` record from a frozen cache can be written: the shared output needs
its ``cache_key`` (``read_verifier_output`` checks it against the candidate), as for B2.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.generation.contracts import (
    CACHE_CANDIDATE_VERSIONS,
    canonical_json,
    read_candidate,
    read_verifier_output,
    utc_now,
)
from src.verifiers.check_result import NOT_APPLICABLE
from src.verifiers.period_check import SCOPE_STATUS
from src.verifiers.proposed_verifier import CHECK_ORDER, P1Verifier, default_checks

__all__ = ["SCHEMA_VERSION", "VERIFIER_IDS", "to_verifier_output", "verify_p1"]

SCHEMA_VERSION = "verifier_output/1.0"
VERIFIER_IDS = {"full": "P1", "E3-A": "P1-E3A", "E3-B": "P1-E3B", "E3-C": "P1-E3C"}
COLUMNS = ("question_spec", "evidence", "period", "scope", "formula", "calculation", "unit")


def _scope_status(checks: Mapping[str, Mapping[str, Any]]) -> str:
    period = checks.get("period")
    if period is None or period["status"] == NOT_APPLICABLE:
        return NOT_APPLICABLE
    status = period["details"].get(SCOPE_STATUS)
    if status is None:  # the Period check ran but never reached the scope: a contract break
        raise ValueError("period check result has no scope_status")
    return status


def _trace(raw: Mapping[str, Any]) -> list[dict[str, str]]:
    steps = [
        {"step": name, "detail": canonical_json(raw["checks"][name]).decode("utf-8")}
        for name in CHECK_ORDER
        if name in raw["checks"]
    ]
    summary = {"spec_status": raw["spec_status"], "not_verified": raw["not_verified"], "ablation": raw["ablation"]}
    steps.append({"step": "p1", "detail": canonical_json(summary).decode("utf-8")})
    return steps


def to_verifier_output(raw: Mapping[str, Any], candidate: Mapping[str, Any], *, created_at: str | None = None) -> dict[str, Any]:
    """The ``verifier_output/1.0`` record of one P1 result, validated against the schema and
    against the frozen candidate it was computed for."""
    if raw["ablation"] not in VERIFIER_IDS:
        raise ValueError(f"unknown ablation {raw['ablation']!r}")
    checks = raw["checks"]
    columns = {name: NOT_APPLICABLE for name in COLUMNS}
    columns.update({name: checks[name]["status"] for name in checks})
    columns["scope"] = _scope_status(checks)
    record = {
        "schema_version": SCHEMA_VERSION,
        "verifier_id": VERIFIER_IDS[raw["ablation"]],
        "verifier_version": raw["verifier_version"],
        "candidate_id": raw["candidate_id"],
        "question_id": raw["question_id"],
        "candidate_cache_key": raw["candidate_cache_key"],
        "verdict": raw["verdict"],
        "reason_codes": list(raw["reason_codes"]),
        "flags": list(raw["flags"]),
        "check_results": columns,
        "scores": [],
        "llm": None,
        "trace": _trace(raw),
        "created_at": created_at or utc_now(),
    }
    return read_verifier_output(record, candidate)


def verify_p1(
    candidate: Mapping[str, Any],
    question_vi: str,
    visible_context: Mapping[str, Any],
    *,
    verifier: P1Verifier | None = None,
) -> dict[str, Any]:
    """Run P1 (full unless ``verifier`` is an ablation) and return ``verifier_output/1.0``."""
    read_candidate(candidate)
    if candidate.get("schema_version") not in CACHE_CANDIDATE_VERSIONS:
        raise ValueError("shared P1 results require a candidate/1.1 or candidate/1.0 cache identity")
    verifier = verifier or P1Verifier(default_checks())
    raw = verifier.verify(candidate["question_id"], question_vi, candidate, visible_context)
    return to_verifier_output(raw, candidate)
