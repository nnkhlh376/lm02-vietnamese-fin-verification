"""Tests for src/verifiers/check_result.py (issue #24).

Contract: docs/FORMULA_POLICY.md v1.1 sections 5, 6, 7.
"""

import re
from pathlib import Path

import pytest

from src.verifiers.check_result import (
    ABSTAIN,
    FAIL,
    NOT_APPLICABLE,
    PASS,
    REASON_EFFECT,
    REJECT,
    UNKNOWN,
    CheckResult,
    ensure_no_gold,
)
from src.verifiers.question_spec import GoldLeakError

POLICY = Path(__file__).parents[1] / "docs" / "FORMULA_POLICY.md"


def test_reason_table_matches_policy_section_6():
    text = POLICY.read_text(encoding="utf-8")
    section = text.split("## 6. Reason codes", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `([A-Z_]+)` \| [^|]+ \| (REJECT|ABSTAIN)", section, flags=re.MULTILINE)
    assert rows, "could not read section 6"
    assert dict(rows) == dict(REASON_EFFECT)


def test_pass_and_not_applicable_carry_no_code():
    assert CheckResult("evidence", PASS).reason_codes == ()
    assert CheckResult("unit", NOT_APPLICABLE).to_dict()["reason_codes"] == []
    with pytest.raises(ValueError):
        CheckResult("evidence", PASS, ["MISSING_EVIDENCE"])
    with pytest.raises(ValueError):
        CheckResult("evidence", NOT_APPLICABLE, ["WRONG_PERIOD"])


def test_fail_needs_a_reject_code():
    r = CheckResult("period", FAIL, ["WRONG_PERIOD", "METADATA_UNKNOWN"])
    assert r.reason_codes == ("WRONG_PERIOD", "METADATA_UNKNOWN")
    with pytest.raises(ValueError):
        CheckResult("period", FAIL, ["METADATA_UNKNOWN"])
    with pytest.raises(ValueError):
        CheckResult("period", FAIL)


def test_unknown_needs_abstain_codes_only():
    assert CheckResult("evidence", UNKNOWN, ["MISSING_EVIDENCE"]).status == UNKNOWN
    with pytest.raises(ValueError):
        CheckResult("evidence", UNKNOWN)
    with pytest.raises(ValueError):
        CheckResult("evidence", UNKNOWN, ["MISSING_EVIDENCE", "EVIDENCE_NOT_FOUND"])


def test_unknown_status_code_and_flag_rejected():
    with pytest.raises(ValueError):
        CheckResult("evidence", "OK")
    with pytest.raises(ValueError):
        CheckResult("evidence", FAIL, ["NOT_A_CODE"])
    with pytest.raises(ValueError):
        CheckResult("period", PASS, flags=["NOT_A_FLAG"])
    with pytest.raises(ValueError):
        CheckResult("", PASS)


def test_scope_flag_allowed_with_pass_and_kept_in_output():
    r = CheckResult("period", PASS, flags=["SCOPE_UNVERIFIED", "SCOPE_UNVERIFIED"])
    d = r.to_dict()
    assert d == {"check": "period", "status": PASS, "reason_codes": [], "flags": ["SCOPE_UNVERIFIED"], "details": {}}


def test_duplicate_codes_collapsed_in_order():
    r = CheckResult("evidence", FAIL, ["WRONG_OPERAND_ITEM", "EVIDENCE_NOT_FOUND", "WRONG_OPERAND_ITEM"])
    assert r.reason_codes == ("WRONG_OPERAND_ITEM", "EVIDENCE_NOT_FOUND")


def test_effect_values_are_only_reject_or_abstain():
    assert set(REASON_EFFECT.values()) == {REJECT, ABSTAIN}


@pytest.mark.parametrize(
    "obj",
    [
        {"gold_answer": 1},
        {"rows": [{"item_code": "x", "Gold_Verdict": "ACCEPT"}]},
        {"meta": {"error_types": ["WRONG_PERIOD"]}},
        [{"a": ({"gold": 1},)}],
    ],
)
def test_gold_guard_finds_label_keys_at_any_depth(obj):
    with pytest.raises(GoldLeakError):
        ensure_no_gold(obj, "candidate")


def test_gold_guard_ignores_values_and_clean_input():
    ensure_no_gold({"item_name": "gold", "evidence_refs": [{"item_code": "gold_x", "year": 2024}]}, "candidate")
