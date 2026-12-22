"""Companion checks for LM02-H8 PR 62 (62a6b4e).

Place in tests/ and run python -m pytest -q tests/test_h8_pr62_review.py.
Uses synthetic inputs only. The tests named policy assume the proposed #56
NO_ANSWER rule and the convention that "decrease" accepts a signed result or
a positive magnitude only for an actual decline. The rounding tests target #61.
A failure here can be a pending policy choice, not necessarily a regression.
"""

import json

import pytest

from src.verifiers.proposed_verifier import P1Verifier, default_checks, summarize
from tests import test_formula_check as h


def verify(c, q=h.GROWTH_UP, table=None):
    out = P1Verifier(default_checks()).verify("Q1", q, c, table or h.p1_table())
    json.dumps(out, allow_nan=False)
    return out


def growth(answer):
    return h.p1_cand(h.growth(h.C, h.P, h.P), answer)


@pytest.mark.parametrize("answer", [-25, 25])
def test_policy_no_claimed_decrease_on_rising_data(answer):
    out = verify(growth(answer), h.GROWTH_DOWN)
    assert out["verdict"] != "ACCEPT", out


def test_policy_difference_no_claimed_decrease_on_rising_data():
    c = h.p1_cand(h.op("sub", h.C, h.P), -100, "VND", "billion")
    assert verify(c, h.DIFF_DOWN)["verdict"] != "ACCEPT"


@pytest.mark.parametrize("answer", [-20, 20])
def test_policy_real_decrease_both_conventions(answer):
    out = verify(growth(answer), h.GROWTH_DOWN, h.p1_table(h.DECREASING))
    assert out["verdict"] == "ACCEPT", out


def test_null_base_has_a_reason():
    ctx = h.p1_table(values={2023: 380e9, 2024: None, 2025: 500e9})
    out = verify(growth(25), table=ctx)
    assert out["verdict"] == "ABSTAIN"
    assert "MISSING_EVIDENCE" in out["reason_codes"]
    assert "UNSPECIFIED" not in summarize([out])["all"]["abstain_by_reason"]


def test_policy_no_answer_when_program_exists():
    out = verify(growth(None))
    assert (out["verdict"], out["reason_codes"]) == ("REJECT", ["NO_ANSWER"])


@pytest.mark.parametrize("case", ["answer", "constant", "percent_conversion"])
def test_numeric_anomaly_does_not_stop_batch(case):
    c, ctx = growth(25), h.p1_table()
    if case == "answer":
        c["parsed_answer"] = 10**400
    elif case == "constant":
        c["program"] = h.op("add", h.C, h.const(10**400))
    else:
        ctx = h.p1_table(values={2023: 380e9, 2024: 1.0, 2025: 1e307})
        c["program"] = h.op("div", h.op("sub", h.C, h.P), h.P)
    out = verify(c, table=ctx)
    assert out["verdict"] == "REJECT" and out["reason_codes"], out


@pytest.mark.parametrize("token,expected", [("19", "ACCEPT"), ("19.0", "REJECT")])
def test_rounding_after_pr61(token, expected):
    # Exact growth 19.37%. Integer "19" has a wider rounding allowance than "19.0".
    c = growth(19)
    c["raw_output"] = '{"answer":' + token + '}'
    ctx = h.p1_table(values={2023: 380e9, 2024: 400e9, 2025: 477.48e9})
    assert verify(c, table=ctx)["verdict"] == expected
