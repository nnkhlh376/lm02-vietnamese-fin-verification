"""Shared result type for the P1 checks (issue #24, used by #25 and the #15 stubs).

Contract: docs/FORMULA_POLICY.md v1.1 sections 5, 6 and 7.

Every check (Evidence, Period/Scope, Unit/Scale, ...) returns one ``CheckResult``:

- ``status`` is PASS, FAIL, UNKNOWN or NOT_APPLICABLE (section 7);
- ``reason_codes`` come from the shared table of section 6. Each code maps to the verdict
  it forces (``REASON_EFFECT``). The status must agree with the codes:
  FAIL has at least one REJECT code; UNKNOWN has codes but none of them REJECT;
  PASS and NOT_APPLICABLE have no code;
- ``flags`` are report-only markers that never change the verdict. The only one today is
  ``SCOPE_UNVERIFIED`` (section 5): the table scope is UNKNOWN and the question asked for no
  scope, so the item belongs to SOURCE_A_ONLY and must be reported apart from TEST;
- ``details`` is free JSON for debugging (which cell, which year, ...). It is not used for
  the verdict.

``ensure_no_gold`` is the gold-isolation guard every check runs on its inputs.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from src.data.label_fields import LABEL_FIELDS, LABEL_PREFIXES
from src.verifiers.question_spec import GoldLeakError

__all__ = [
    "ABSTAIN",
    "CHECK_STATUSES",
    "FAIL",
    "FLAGS",
    "NOT_APPLICABLE",
    "PASS",
    "REASON_EFFECT",
    "REJECT",
    "UNKNOWN",
    "CheckContext",
    "CheckResult",
    "ensure_no_gold",
]

PASS = "PASS"
FAIL = "FAIL"
UNKNOWN = "UNKNOWN"
NOT_APPLICABLE = "NOT_APPLICABLE"
CHECK_STATUSES = frozenset({PASS, FAIL, UNKNOWN, NOT_APPLICABLE})

REJECT = "REJECT"
ABSTAIN = "ABSTAIN"

# FORMULA_POLICY v1.1 section 6, plus NO_ANSWER of v1.2 (#56).
REASON_EFFECT: Mapping[str, str] = {
    "EVIDENCE_NOT_FOUND": REJECT,
    "WRONG_OPERAND_ITEM": REJECT,
    "WRONG_PERIOD": REJECT,
    "WRONG_SCOPE": REJECT,
    "WRONG_FORMULA_OPERATION": REJECT,
    "WRONG_FORMULA_DENOMINATOR": REJECT,
    "WRONG_FORMULA_ORDER": REJECT,
    "CALC_MISMATCH": REJECT,
    "CALC_ERROR": REJECT,
    "NO_ANSWER": REJECT,  # FORMULA_POLICY v1.2 (#56): no parsed finite answer
    "WRONG_UNIT_SCALE": REJECT,
    "WRONG_UNIT_TYPE": REJECT,
    "MISSING_EVIDENCE": ABSTAIN,
    "PROGRAM_NOT_GROUNDED": ABSTAIN,
    "METADATA_UNKNOWN": ABSTAIN,
    "SPEC_UNKNOWN": ABSTAIN,
    "OUT_OF_SCOPE_OPERATION": ABSTAIN,
    "UNDEFINED_BASE_ZERO": ABSTAIN,
    "NO_PROGRAM": ABSTAIN,
    "NO_ANSWER": REJECT,  # FORMULA_POLICY v1.2 (#56): no parsed finite answer
}

# FORMULA_POLICY v1.1 section 5. Report-only, never change the verdict.
FLAGS = frozenset({"SCOPE_UNVERIFIED"})



@dataclass(frozen=True)
class CheckResult:
    check: str
    status: str
    reason_codes: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.check, str) or not self.check:
            raise ValueError("check must be a non-empty string")
        if self.status not in CHECK_STATUSES:
            raise ValueError(f"unknown status {self.status!r}")
        # Accept lists from callers, store tuples without duplicates, keep first-seen order.
        object.__setattr__(self, "reason_codes", tuple(dict.fromkeys(self.reason_codes)))
        object.__setattr__(self, "flags", tuple(dict.fromkeys(self.flags)))
        unknown_codes = [c for c in self.reason_codes if c not in REASON_EFFECT]
        if unknown_codes:
            raise ValueError(f"unknown reason codes {unknown_codes}")
        unknown_flags = [f for f in self.flags if f not in FLAGS]
        if unknown_flags:
            raise ValueError(f"unknown flags {unknown_flags}")

        has_reject = any(REASON_EFFECT[c] == REJECT for c in self.reason_codes)
        if self.status in (PASS, NOT_APPLICABLE) and self.reason_codes:
            raise ValueError(f"{self.status} must carry no reason code, got {list(self.reason_codes)}")
        if self.status == FAIL and not has_reject:
            raise ValueError("FAIL needs at least one REJECT reason code")
        if self.status == UNKNOWN and (not self.reason_codes or has_reject):
            raise ValueError("UNKNOWN needs reason codes, none of them REJECT")

    def to_dict(self) -> dict[str, Any]:
        return {
            "check": self.check,
            "status": self.status,
            "reason_codes": list(self.reason_codes),
            "flags": list(self.flags),
            "details": dict(self.details),
        }


@dataclass(frozen=True)
class CheckContext:
    """What a check receives from the P1 verifier: the spec, the candidate, the visible
    table, and the results of the checks that ran before it."""

    spec: Mapping[str, Any]
    candidate: Mapping[str, Any]
    visible_context: Mapping[str, Any]
    results: Mapping[str, CheckResult] = field(default_factory=dict)


def ensure_no_gold(obj: Any, name: str) -> None:
    """Raise GoldLeakError if ``obj`` carries a gold/label key at any depth."""
    stack: list[Any] = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, Mapping):
            for k, v in cur.items():
                if isinstance(k, str) and (k.lower().startswith(LABEL_PREFIXES) or k.lower() in LABEL_FIELDS):
                    raise GoldLeakError(f"{name} carries a gold/label field {k!r}")
                stack.append(v)
        elif isinstance(cur, (list, tuple)):
            stack.extend(cur)
