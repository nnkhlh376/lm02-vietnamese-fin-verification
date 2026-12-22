"""P1 proposed verifier: runs the checks and aggregates one verdict (issue #25).

Contract: docs/FORMULA_POLICY.md v1.3 sections 5, 6, 7; PROJECT_CONTEXT.md 4.2, 4.3, 6, 9.

Input: ``question_id``, ``question_vi``, one candidate record and the question's
``visible_context``. No gold/label field may be present; the verifier has no parameter for
one. The Question Spec is built here from the question and the visible metadata.

Checks, run in this order (later checks may read earlier results through ``CheckContext``):

    question_spec -> formula -> evidence -> period -> calculation -> unit

``unit`` reads the executor value from ``calculation``: the Calculation check must put the
value of the candidate's own program, in base units (VND, VND per share, or percentage
points), in ``details["program_value"]`` when the executor succeeds. The orchestrator never
computes a value itself and never invents one. A Calculation result of PASS without a finite
``program_value`` is a broken Calculation adapter: ``CheckContractError`` is raised, the run
stops (no ACCEPT whose value was never checked).

Errors: an exception raised by a check (a bug, a malformed candidate, an executor fault)
is never turned into a verdict or a reason code; it propagates, so a broken run stops
instead of shifting FAR/FRR silently.

Verdict (policy 7): any REJECT code -> REJECT; else any ABSTAIN code -> ABSTAIN; else
ACCEPT only if *every* enabled check returned PASS. A check that returns NOT_APPLICABLE on a
question whose spec is OK means nothing was verified for that part: the verdict is ABSTAIN
(no reason code), never ACCEPT. Every reason code and flag of every check is kept in the
output. ``not_verified`` lists every enabled check that did not run to a result
(NOT_APPLICABLE), whatever the verdict, so "checked and found an error" stays apart from
"could not check" in error analysis. When the spec is not OK no check runs, except that a
candidate without a finite answer still gets NO_ANSWER (REJECT, policy 6): an unknown spec
never turns a missing answer into ABSTAIN.

Completeness: a verifier must be built with a check for each of formula, evidence, period,
calculation and unit (question_spec is built in). Missing checks raise
``IncompleteVerifierError``: there is no silent skip. The only way to leave checks out is a
named ablation of PROJECT_CONTEXT 6 (E3-A: evidence+period, E3-B: formula, E3-C: unit), and
the ablation name is written in every output.

Report group (policy 5): ``SOURCE_A_ONLY`` when the question asks for no scope and the table
scope is not known (the spec scope is then UNKNOWN), else ``MAIN``. It is computed from the
spec and the table, not from any check, so it is the same for full P1 and every ablation and
for questions whose spec is not OK. Such outputs must not enter TEST, FAR, FRR or coverage.
When the Period check runs, its SCOPE_UNVERIFIED flag must agree (checked).

Checks: formula (#18, formula_check.py), evidence, period and unit (#24), calculation
(calculation_check.py, over the executor of #6). ``default_checks()`` builds the full P1.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from src.verifiers.calculation import _finite_number
from src.verifiers.calculation_check import calculation_check
from src.verifiers.check_result import (
    ABSTAIN,
    FAIL,
    NOT_APPLICABLE,
    PASS,
    REASON_EFFECT,
    REJECT,
    UNKNOWN,
    CheckContext,
    CheckResult,
    ensure_no_gold,
)
from src.verifiers.evidence_check import check_evidence
from src.verifiers.formula_check import formula_check
from src.verifiers.period_check import check_period
from src.verifiers.question_spec import InputError, parse_question
from src.verifiers.unit_check import check_unit

__all__ = [
    "ABLATIONS",
    "ACCEPT",
    "CHECK_ORDER",
    "VERIFIER_VERSION",
    "CheckContext",
    "CheckContractError",
    "IncompleteVerifierError",
    "P1Verifier",
    "aggregate",
    "default_checks",
    "load_candidates",
    "load_inputs",
    "question_spec_result",
    "report_group",
    "summarize",
]

VERIFIER_VERSION = "P1_v1.0"  # frozen 22/12/2026 (#27, tag method-v1.0)
ACCEPT = "ACCEPT"

CHECK_ORDER = ("question_spec", "formula", "evidence", "period", "calculation", "unit")
_PLUGGED = frozenset(CHECK_ORDER) - {"question_spec"}

# PROJECT_CONTEXT 6, E3 (three groups, fixed in v7). "full" is the real P1. An ablation only
# stops its checks; the others keep their own rules unchanged (FORMULA_POLICY P9): Calculation
# leaves an answer off by a scale factor to Unit even in E3-C, while Formula still reports a
# scale factor left in the program, and without Formula (E3-B) Calculation reports a program
# off by a power of ten itself.
ABLATIONS: Mapping[str, frozenset[str]] = {
    "full": frozenset(),
    "E3-A": frozenset({"evidence", "period"}),
    "E3-B": frozenset({"formula"}),
    "E3-C": frozenset({"unit"}),
}

SOURCE_A_ONLY = "SOURCE_A_ONLY"
MAIN = "MAIN"


class IncompleteVerifierError(ValueError):
    """A required check is missing and no ablation says so."""


class CheckContractError(RuntimeError):
    """A check returned a result that breaks its contract with the orchestrator."""


def report_group(spec: Mapping[str, Any]) -> str:
    """Policy 5, independent of which checks run. The parser sets spec scope to the asked
    scope, else to the table scope when known, else UNKNOWN."""
    return SOURCE_A_ONLY if spec.get("scope") not in ("separate", "consolidated") else MAIN


CheckFn = Callable[[CheckContext], CheckResult]


def question_spec_result(spec: Mapping[str, Any]) -> CheckResult:
    status = spec.get("status")
    if status == "OK":
        return CheckResult("question_spec", PASS)
    if status == "OUT_OF_SCOPE":
        return CheckResult("question_spec", UNKNOWN, ["OUT_OF_SCOPE_OPERATION"])
    return CheckResult("question_spec", UNKNOWN, ["SPEC_UNKNOWN"], details={"unknown_fields": list(spec.get("unknown_fields") or [])})


# ----------------------------------------------------------------- adapters for #24 checks


def _evidence(ctx: CheckContext) -> CheckResult:
    return check_evidence(ctx.spec, ctx.candidate, ctx.visible_context)


def _period(ctx: CheckContext) -> CheckResult:
    return check_period(ctx.spec, ctx.candidate, ctx.visible_context)


def _unit(ctx: CheckContext) -> CheckResult:
    calc = ctx.results.get("calculation")
    value = calc.details.get("program_value") if calc is not None else None
    return check_unit(ctx.spec, ctx.candidate, ctx.visible_context, program_value=value)


def default_checks(*, formula: CheckFn | None = formula_check, calculation: CheckFn | None = calculation_check) -> dict[str, CheckFn]:
    """All P1 checks: formula (#18), the #24 checks and calculation over the #6 executor.
    Passing None leaves a check out, and ``P1Verifier`` will then refuse to build a full
    verifier (only a named ablation may leave checks out)."""
    checks: dict[str, CheckFn] = {"evidence": _evidence, "period": _period, "unit": _unit}
    if formula is not None:
        checks["formula"] = formula
    if calculation is not None:
        checks["calculation"] = calculation
    return checks


# ----------------------------------------------------------------- verdict


def aggregate(results: Mapping[str, CheckResult], enabled: Iterable[str]) -> dict[str, Any]:
    """Policy 7. ``enabled``: checks that had to run for this verifier configuration."""
    codes = list(dict.fromkeys(c for name in CHECK_ORDER if name in results for c in results[name].reason_codes))
    flags = list(dict.fromkeys(f for name in CHECK_ORDER if name in results for f in results[name].flags))
    effects = {REASON_EFFECT[c] for c in codes}
    enabled = set(enabled)
    # FAIL and UNKNOWN always carry a code (CheckResult), so "not PASS and no code" is a
    # check that did not reach a result: NOT_APPLICABLE or absent.
    not_verified = [
        name for name in CHECK_ORDER if name in enabled and (name not in results or (results[name].status != PASS and not results[name].reason_codes))
    ]
    if REJECT in effects:
        verdict = REJECT
    elif ABSTAIN in effects:
        verdict = ABSTAIN
    else:
        verdict = ABSTAIN if not_verified else ACCEPT
    return {"verdict": verdict, "reason_codes": codes, "flags": flags, "not_verified": not_verified}


class P1Verifier:
    def __init__(self, checks: Mapping[str, CheckFn], *, ablation: str = "full") -> None:
        if ablation not in ABLATIONS:
            raise ValueError(f"unknown ablation {ablation!r}; known: {sorted(ABLATIONS)}")
        disabled = ABLATIONS[ablation]
        unknown = set(checks) - _PLUGGED
        if unknown:
            raise ValueError(f"unknown checks {sorted(unknown)}")
        clash = disabled & set(checks)
        if clash:
            raise ValueError(f"ablation {ablation} disables {sorted(clash)} but they were given")
        missing = _PLUGGED - disabled - set(checks)
        if missing:
            raise IncompleteVerifierError(f"missing required checks {sorted(missing)} (ablation {ablation})")
        self._checks = dict(checks)
        self.ablation = ablation
        self.enabled = tuple(name for name in CHECK_ORDER if name == "question_spec" or name in self._checks)

    @property
    def version(self) -> str:
        return VERIFIER_VERSION if self.ablation == "full" else f"{VERIFIER_VERSION}-{self.ablation}"

    def verify(self, question_id: str, question_vi: str, candidate: Mapping[str, Any], visible_context: Mapping[str, Any]) -> dict[str, Any]:
        for obj, name in ((candidate, "candidate"), (visible_context, "visible_context")):
            if not isinstance(obj, Mapping):
                raise InputError(f"{name} must be an object")
            ensure_no_gold(obj, name)
        if candidate.get("question_id") != question_id:
            raise InputError(f"candidate is for {candidate.get('question_id')!r}, not {question_id!r}")

        spec = parse_question(question_id, question_vi, visible_context)
        results: dict[str, CheckResult] = {"question_spec": question_spec_result(spec)}
        if spec["status"] == "OK":
            for name in self.enabled[1:]:
                ctx = CheckContext(spec, candidate, visible_context, dict(results))
                result = self._checks[name](ctx)
                if not isinstance(result, CheckResult) or result.check != name:
                    raise TypeError(f"check {name!r} must return a CheckResult named {name!r}, got {result!r}")
                if name == "calculation" and result.status == PASS:
                    value = result.details.get("program_value")
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                        raise CheckContractError(f"calculation PASSed without a finite program_value (got {value!r})")
                results[name] = result
        else:
            for name in self.enabled[1:]:
                results[name] = CheckResult(name, NOT_APPLICABLE, details={"why": f"spec status {spec['status']}"})
            # Policy 6 (v1.3): a candidate without an answer cannot be correct, whatever else
            # is unknown, so an unknown spec never turns NO_ANSWER into ABSTAIN (#62 review).
            if not _finite_number(candidate.get("parsed_answer")):
                codes = (["NO_PROGRAM"] if candidate.get("program") is None else []) + ["NO_ANSWER"]
                results["calculation"] = CheckResult(
                    "calculation", FAIL, codes, details={"why": f"spec status {spec['status']}; no parsed finite answer"}
                )

        agg = aggregate(results, self.enabled)
        group = report_group(spec)
        period_ran = "period" in results and results["period"].status != NOT_APPLICABLE
        if period_ran and ("SCOPE_UNVERIFIED" in agg["flags"]) != (group == SOURCE_A_ONLY):
            raise CheckContractError(f"period flags {agg['flags']} disagree with report group {group}")
        return {
            "question_id": question_id,
            "candidate_id": candidate.get("candidate_id"),
            # candidate/1.0 (#60) carries cache_key; copied so the evaluator can check the cache.
            "candidate_cache_key": candidate.get("cache_key"),
            "verdict": agg["verdict"],
            "reason_codes": agg["reason_codes"],
            "flags": agg["flags"],
            "report_group": group,
            "check_results": {name: results[name].status for name in self.enabled},
            "checks": {name: results[name].to_dict() for name in self.enabled},
            "spec_status": spec["status"],
            "not_verified": agg["not_verified"],
            "verifier_version": self.version,
            "ablation": self.ablation,
        }


# ----------------------------------------------------------------- run-level numbers


def summarize(outputs: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Counts for the report (PROJECT_CONTEXT 6): verdicts, Spec UNKNOWN rate, ABSTAIN by
    reason, per report group.

    Units: spec rates are per unique question (the spec depends only on the question);
    verdicts and abstain_by_reason are per candidate. One summary covers one verifier
    version: mixing full P1 with an E3 ablation raises ValueError, so their FAR/coverage
    can never be pooled by accident."""
    rows = list(outputs)
    versions = {r["verifier_version"] for r in rows}
    if len(versions) > 1:
        raise ValueError(f"outputs mix verifier versions {sorted(versions)}; summarize each separately")
    spec_by_question: dict[str, str] = {}
    for r in rows:
        if spec_by_question.setdefault(r["question_id"], r["spec_status"]) != r["spec_status"]:
            raise ValueError(f"question {r['question_id']} has two spec statuses")
    n_q = len(spec_by_question)
    spec_counts = Counter(spec_by_question.values())

    def block(subset: list[Mapping[str, Any]]) -> dict[str, Any]:
        abstain = Counter()
        for r in subset:
            if r["verdict"] == ABSTAIN:
                abstain_codes = [c for c in r["reason_codes"] if REASON_EFFECT[c] == ABSTAIN] or ["UNSPECIFIED"]
                abstain.update(abstain_codes)
        return {
            "n_candidates": len(subset),
            "verdicts": dict(Counter(r["verdict"] for r in subset)),
            "abstain_by_reason": dict(abstain),
        }

    return {
        "verifier_version": next(iter(versions), None),
        "n_questions": n_q,
        "spec_status_counts": dict(spec_counts),
        "spec_unknown_rate": (spec_counts.get("UNKNOWN", 0) / n_q) if n_q else None,
        "spec_out_of_scope_rate": (spec_counts.get("OUT_OF_SCOPE", 0) / n_q) if n_q else None,
        "all": block(rows),
        "by_report_group": {g: block([r for r in rows if r["report_group"] == g]) for g in (MAIN, SOURCE_A_ONLY)},
    }


# ----------------------------------------------------------------- CLI


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_inputs(path: Path) -> dict[str, dict[str, Any]]:
    """qa_inputs by question_id; a duplicate id is a data error, never a silent overwrite."""
    inputs: dict[str, dict[str, Any]] = {}
    for rec in _jsonl(path):
        if rec["question_id"] in inputs:
            raise ValueError(f"duplicate question_id {rec['question_id']!r} in {path}")
        inputs[rec["question_id"]] = rec
    return inputs


def load_candidates(path: Path, inputs: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Candidates in file order; duplicate candidate_id or unknown question_id raise."""
    seen: set[str] = set()
    out = []
    for cand in _jsonl(path):
        if cand["candidate_id"] in seen:
            raise ValueError(f"duplicate candidate_id {cand['candidate_id']!r} in {path}")
        if cand["question_id"] not in inputs:
            raise ValueError(f"candidate {cand['candidate_id']!r} is for unknown question {cand['question_id']!r}")
        seen.add(cand["candidate_id"])
        out.append(cand)
    return out


def main(argv: list[str] | None = None) -> int:
    """Run P1 over a candidate cache; exit 2 if the verifier cannot be built."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--inputs", type=Path, required=True, help="qa_inputs jsonl (question_id, question_vi, visible_context)")
    ap.add_argument("--candidates", type=Path, required=True, help="candidate cache jsonl")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--ablation", default="full", choices=sorted(ABLATIONS))
    ap.add_argument(
        "--verifier-output",
        type=Path,
        help="also write verifier_output/1.0 records (p1_adapter); needs candidate/1.0 from a frozen cache",
    )
    args = ap.parse_args(argv)
    checks = {name: fn for name, fn in default_checks().items() if name not in ABLATIONS[args.ablation]}
    try:
        verifier = P1Verifier(checks, ablation=args.ablation)
    except IncompleteVerifierError as exc:
        print(f"P1 not runnable yet: {exc}", file=sys.stderr)
        return 2
    inputs = load_inputs(args.inputs)
    outputs, shared = [], []
    if args.verifier_output is not None:
        from src.verifiers.p1_adapter import to_verifier_output  # imports this module

    for cand in load_candidates(args.candidates, inputs):
        q = inputs[cand["question_id"]]
        outputs.append(verifier.verify(q["question_id"], q["question_vi"], cand, q["visible_context"]))
        if args.verifier_output is not None:
            shared.append(to_verifier_output(outputs[-1], cand))
    args.out.write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in outputs), encoding="utf-8")
    if args.verifier_output is not None:
        args.verifier_output.write_text(
            "".join(json.dumps(o, ensure_ascii=False, allow_nan=False) + "\n" for o in shared), encoding="utf-8"
        )
    print(json.dumps(summarize(outputs), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
