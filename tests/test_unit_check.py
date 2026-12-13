"""Tests for src/verifiers/unit_check.py (issue #24).

Contract: docs/FORMULA_POLICY.md v1.1 sections 5, 6. Values are hypothetical.
"""

import pytest

from src.verifiers.check_result import FAIL, NOT_APPLICABLE, PASS, UNKNOWN
from src.verifiers.question_spec import GoldLeakError, InputError, parse_question
from src.verifiers.unit_check import check_unit, load_unit_audit
from tests.p1_helpers import (
    GP,
    REV,
    TA,
    candidate,
    context,
    growth_program,
    growth_spec,
    u_records,
)

AUDIT = {
    code: {"item_code": code, "scale": "VND", "verification_status": "FROM_DICTIONARY_NOT_PDF_VERIFIED"} for code in (REV, GP, TA)
}
OK_GROWTH = growth_program(REV, 2025, REV, 2024)
DIFF_Q = "Doanh thu thuần năm 2025 của XYZ tăng bao nhiêu tỷ đồng so với năm 2024?"


def money_spec(ctx):
    spec = parse_question("Q1", DIFF_Q, ctx)
    assert (spec["status"], spec["output_unit"], spec["requested_scale"]) == ("OK", "VND", "billion")
    return spec


def cand(unit, scale=None, answer=25.0, program=OK_GROWTH):
    c = candidate(program=program)
    c.update(claimed_unit=unit, claimed_scale=scale, parsed_answer=answer)
    return c


def run(spec, c, ctx, **kw):
    kw.setdefault("unit_audit", AUDIT)
    return check_unit(spec, c, ctx, **kw)


# ------------------------------------------------------------------ PASS


def test_percent_matching_program_passes():
    ctx = context()
    r = run(growth_spec(ctx), cand("percent", answer=25.0), ctx, program_value=25.0)
    assert (r.status, r.reason_codes) == (PASS, ())


@pytest.mark.parametrize(
    "scale, answer",
    [("billion", 1234.5), ("million", 1_234_500.0), ("thousand", 1_234_500_000.0), (None, 1_234_500_000_000.0), ("unit", 1_234_500_000_000.0)],
)
def test_equivalent_money_scales_pass(scale, answer):
    ctx = context()
    r = run(money_spec(ctx), cand("VND", scale, answer), ctx, program_value=1_234_500_000_000.0)
    assert r.status == PASS, r.details
    assert r.details.get("scale_differs_from_requested", False) == (scale != "billion")


def test_no_program_value_checks_type_only():
    ctx = context()
    r = run(money_spec(ctx), cand("VND", "billion", 1.0), ctx)
    assert r.status == PASS and r.details["scale_by_value"].startswith("not checked")


def test_magnitude_comparison_like_calculation():
    ctx = context()
    r = run(money_spec(ctx), cand("VND", "billion", 1234.5), ctx, program_value=-1_234_500_000_000.0)
    assert r.status == PASS


# ------------------------------------------------------------------ WRONG_UNIT_SCALE


def test_ratio_written_as_percent_rejects():
    # Policy section 8: right formula, answer 0,25 declared as percent.
    ctx = context()
    r = run(growth_spec(ctx), cand("percent", answer=0.25), ctx, program_value=25.0)
    assert (r.status, r.reason_codes) == (FAIL, ("WRONG_UNIT_SCALE",))
    assert r.details["scale_factor_off"] == 100.0


@pytest.mark.parametrize(
    "scale, answer, factor",
    [("million", 1234.5, 1e3), (None, 1234.5, 1e9), ("billion", 1_234_500.0, 1e-3), ("thousand", 1234.5, 1e6)],
    ids=["million_for_billion", "bare_dong", "billion_label_on_millions", "thousand"],
)
def test_money_off_by_scale_factor_rejects(scale, answer, factor):
    ctx = context()
    r = run(money_spec(ctx), cand("VND", scale, answer), ctx, program_value=1_234_500_000_000.0)
    assert (r.status, r.reason_codes) == (FAIL, ("WRONG_UNIT_SCALE",))
    assert r.details["scale_factor_off"] == pytest.approx(factor)


def test_scale_word_on_percent_rejects():
    ctx = context()
    r = run(growth_spec(ctx), cand("percent", "billion", 25.0), ctx, program_value=25.0)
    assert (r.status, r.reason_codes) == (FAIL, ("WRONG_UNIT_SCALE",))


# ------------------------------------------------------------------ not a unit error


def test_wrong_value_without_scale_factor_is_left_to_calculation():
    ctx = context()
    r = run(growth_spec(ctx), cand("percent", answer=30.0), ctx, program_value=25.0)
    assert r.status == PASS and "Calculation" in r.details["scale_by_value"]


def test_wrong_formula_with_right_unit_is_not_a_unit_error():
    # 20% from a wrong denominator: consistent with its own program.
    ctx = context()
    r = run(growth_spec(ctx), cand("percent", answer=20.0), ctx, program_value=20.0)
    assert r.status == PASS


def test_missing_times_100_is_formula_not_unit():
    ctx = context()
    r = run(growth_spec(ctx), cand("percent", answer=0.25), ctx, program_value=0.25)
    assert r.status == PASS


# ------------------------------------------------------------------ WRONG_UNIT_TYPE


@pytest.mark.parametrize("unit", ["VND", "VND_per_share"])
def test_money_answer_to_percent_question_rejects(unit):
    ctx = context()
    r = run(growth_spec(ctx), cand(unit, answer=25.0), ctx, program_value=25.0)
    assert (r.status, r.reason_codes) == (FAIL, ("WRONG_UNIT_TYPE",))


def test_percent_answer_to_money_question_rejects():
    ctx = context()
    r = run(money_spec(ctx), cand("percent", answer=27.4), ctx)
    assert (r.status, r.reason_codes) == (FAIL, ("WRONG_UNIT_TYPE",))


# ------------------------------------------------------------------ METADATA_UNKNOWN


def test_claimed_unit_unknown_abstains():
    ctx = context()
    r = run(growth_spec(ctx), cand("UNKNOWN", answer=25.0), ctx, program_value=25.0)
    assert (r.status, r.reason_codes) == (UNKNOWN, ("METADATA_UNKNOWN",))


def test_spec_unit_unknown_abstains():
    ctx = context()
    spec = growth_spec(ctx)
    spec["output_unit"] = "UNKNOWN"
    r = run(spec, cand("percent"), ctx, program_value=25.0)
    assert (r.status, r.reason_codes) == (UNKNOWN, ("METADATA_UNKNOWN",))


@pytest.mark.parametrize(
    "audit_entry, row_unit",
    [(None, "VND"), ({"item_code": REV, "scale": "UNKNOWN"}, "VND"), ({"item_code": REV, "scale": "VND"}, "UNKNOWN"),
     ({"item_code": REV, "scale": "VND"}, None), ({"item_code": REV, "scale": "VND_per_share"}, "VND")],
    ids=["not_in_audit", "audit_unknown", "row_unknown", "row_missing", "disagree"],
)
def test_source_unit_unknown_abstains(audit_entry, row_unit):
    ctx = context()
    for row in ctx["rows"]:
        if row["item_code"] == REV and row["year"] == 2024:
            row["unit"] = row_unit
    audit = {k: v for k, v in AUDIT.items() if k != REV}
    if audit_entry:
        audit[REV] = audit_entry
    r = run(growth_spec(context()), cand("percent"), ctx, program_value=25.0, unit_audit=audit)
    assert (r.status, r.reason_codes) == (UNKNOWN, ("METADATA_UNKNOWN",))
    assert r.details["source_unit_problems"][0]["cell"][0] == REV


def test_unit_unknown_source_listed_with_reject():
    ctx = context()
    audit = {k: v for k, v in AUDIT.items() if k != REV}
    r = run(growth_spec(ctx), cand("percent", answer=0.25), ctx, program_value=25.0, unit_audit=audit)
    assert r.status == FAIL and set(r.reason_codes) == {"METADATA_UNKNOWN", "WRONG_UNIT_SCALE"}


def test_used_wrong_item_source_also_checked():
    ctx = context()
    audit = {k: v for k, v in AUDIT.items() if k != GP}
    r = run(growth_spec(ctx), cand("percent", program=growth_program(GP, 2025, GP, 2024)), ctx, program_value=25.0, unit_audit=audit)
    assert "METADATA_UNKNOWN" in r.reason_codes


# ------------------------------------------------------------------ EPS / per share


def test_per_share_takes_no_scale_and_no_factor():
    ctx = context()
    spec = money_spec(ctx)
    spec["output_unit"], spec["requested_scale"] = "VND_per_share", None
    assert run(spec, cand("VND_per_share", "thousand", 3.5), ctx).reason_codes == ("WRONG_UNIT_SCALE",)
    r = run(spec, cand("VND_per_share", None, 3.5), ctx, program_value=3500.0)
    assert r.status == PASS and "Calculation" in r.details["scale_by_value"]


def test_eps_question_is_out_of_scope_in_pilot():
    ctx = context()
    spec = parse_question("Q1", "EPS năm 2024 của XYZ là bao nhiêu đồng?", ctx)
    assert spec["status"] == "OUT_OF_SCOPE"
    assert run(spec, cand("VND_per_share"), ctx).status == NOT_APPLICABLE


# ------------------------------------------------------------------ inputs and real data


def test_bad_claimed_scale_and_gold_raise():
    ctx = context()
    with pytest.raises(InputError):
        run(growth_spec(ctx), cand("percent", "lakh"), ctx)
    with pytest.raises(GoldLeakError):
        run(growth_spec(ctx), {**cand("percent"), "gold_answer": 25}, ctx)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 0.0])
def test_non_finite_or_zero_program_value_not_checked(value):
    ctx = context()
    r = run(growth_spec(ctx), cand("percent", answer=0.25), ctx, program_value=value)
    assert r.status == PASS and r.details["scale_by_value"].startswith("not checked")


def test_real_audit_loads_and_covers_pilot_items():
    audit = load_unit_audit()
    for item in (REV, GP, TA, "bs_no_phai_tra", "bs_tong_cong_nguon_von", "is_lai_lo_thuan_sau_thue"):
        assert audit[item]["scale"] == "VND"
    assert audit["is_lai_co_ban_tren_co_phieu"]["scale"] == "UNKNOWN"


@pytest.mark.parametrize("rec", u_records(), ids=lambda r: r["question_id"])
def test_u_questions_have_known_source_units(rec):
    """Unit adds no code on the U questions: their ABSTAIN comes from MISSING_EVIDENCE only."""
    ctx = rec["visible_context"]
    spec = parse_question(rec["question_id"], rec["question_vi"], ctx)
    c = candidate(rec["question_id"])
    c.update(claimed_unit=spec["output_unit"], claimed_scale=spec["requested_scale"])
    r = check_unit(spec, c, ctx)
    assert (r.status, r.reason_codes) == (PASS, ())
