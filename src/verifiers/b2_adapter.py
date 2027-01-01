"""Wrap B2's calculation result for a candidate from a verified frozen cache."""

from src.generation.contracts import (
    CACHE_CANDIDATE_VERSIONS,
    canonical_json,
    read_candidate,
    read_verifier_output,
    utc_now,
)
from src.verifiers.calculation import run_b2

B2_VERSION = "B2_v1.0"  # frozen 22/12/2026 (#27, tag method-v1.0): calculation.py + FORMULA_POLICY v1.4

CALCULATION_STATUS = {"ACCEPT": "PASS", "REJECT": "FAIL", "ABSTAIN": "UNKNOWN"}


def verify_b2(candidate, visible_context, *, verifier_version=B2_VERSION):
    """Run B2 on the stored program tree and join its result to the frozen identity."""
    read_candidate(candidate)
    if candidate.get("schema_version") not in CACHE_CANDIDATE_VERSIONS:
        raise ValueError("shared B2 results require a candidate/1.1 or candidate/1.0 cache identity")

    calculation = run_b2(candidate, visible_context)
    checks = dict.fromkeys(("question_spec", "evidence", "period", "scope", "formula", "unit"), "NOT_APPLICABLE")
    checks["calculation"] = CALCULATION_STATUS[calculation["verdict"]]
    result = {
        "schema_version": "verifier_output/1.0",
        "verifier_id": calculation["method"],
        "verifier_version": verifier_version,
        "candidate_id": calculation["candidate_id"],
        "question_id": calculation["question_id"],
        "candidate_cache_key": candidate["cache_key"],
        "verdict": calculation["verdict"],
        "reason_codes": calculation["reason_codes"],
        "check_results": checks,
        "scores": [],
        "llm": None,
        "trace": [{"step": "calculation", "detail": canonical_json(calculation["details"]).decode("utf-8")}],
        "created_at": utc_now(),
    }
    return read_verifier_output(result, candidate)
