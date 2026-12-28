"""Tests for src/verifiers/period_check.py (issue #24).

Contract: docs/FORMULA_POLICY.md v1.1 sections 5, 6, 7. Values are hypothetical; the check
never reads them.
"""

import pytest

from src.verifiers.check_result import FAIL, NOT_APPLICABLE, PASS, UNKNOWN
from src.verifiers.evidence_check import check_evidence
from src.verifiers.period_check import check_period
from src.verifiers.question_spec import GoldLeakError, InputError, parse_question
from tests.p1_helpers import (
    GP,
    REV,
    candidate,
    context,
    growth_program,
    growth_spec,
    u_records,
)

OK_PROGRAM = growth_program(REV, 2025, REV, 2024)


def with_meta(ctx, **meta):
    out = dict(ctx)
    for key, value in meta.items():
        if value is ...:
            out.pop(key, None)
        else:
            out[key] = value
    return out


# ------------------------------------------------------------------ candidate periods


def test_right_years_pass_with_scope_flag():
    ctx = context()
    r = check_period(growth_spec(ctx), candidate(program=OK_PROGRAM), ctx)
    assert (r.status, r.reason_codes, r.flags) == (PASS, (), ("SCOPE_UNVERIFIED",))


def test_existing_other_year_is_wrong_period():
    ctx = context()
    r = check_period(growth_spec(ctx), candidate(program=growth_program(REV, 2025, REV, 2023)), ctx)
    assert (r.status, r.reason_codes) == (FAIL, ("WRONG_PERIOD",))
    assert r.details["wrong_period"] == [[REV, 2023]]


def test_wrong_period_from_evidence_refs_when_no_program():
    ctx = context()
    r = check_period(growth_spec(ctx), candidate(refs=[(REV, 2023), (REV, 2025)]), ctx)
    assert r.reason_codes == ("WRONG_PERIOD",)


def test_lookup_with_wrong_year():
    ctx = context()
    spec = parse_question("Q1", "Doanh thu thuần năm 2024 của XYZ là bao nhiêu tỷ đồng?", ctx)
    assert spec["operation"] == "lookup"
    assert check_period(spec, candidate(refs=[(REV, 2025)]), ctx).reason_codes == ("WRONG_PERIOD",)
    assert check_period(spec, candidate(refs=[(REV, 2024)]), ctx).status == PASS


def test_extra_declared_cell_with_other_year_is_ignored_when_program_present():
    ctx = context()
    r = check_period(growth_spec(ctx), candidate(refs=[(REV, 2023), (REV, 2024), (REV, 2025)], program=OK_PROGRAM), ctx)
    assert r.status == PASS


# One error, one code: these belong to the Evidence check.
@pytest.mark.parametrize(
    "cand",
    [
        candidate(program=growth_program(REV, 2025, REV, 2019)),  # year not in table: EVIDENCE_NOT_FOUND
        candidate(program=growth_program(GP, 2025, GP, 2023)),  # other item: WRONG_OPERAND_ITEM
        candidate(program=growth_program(REV, 2025, REV, 2025)),  # base never used: MISSING_EVIDENCE
        candidate(program={"const": 25}),
        candidate(),
    ],
    ids=["year_not_in_table", "other_item", "base_missing", "const_only", "no_refs"],
)
def test_no_overlap_with_evidence_codes(cand):
    ctx = context()
    spec = growth_spec(ctx)
    period = check_period(spec, cand, ctx)
    evidence = check_evidence(spec, cand, ctx)
    assert period.status == PASS
    assert evidence.status in (FAIL, UNKNOWN)


def test_reviewer_table_wrong_year_existing_vs_absent():
    # Spec needs 2024 and 2025; table has 2023-2025 or only 2024-2025.
    full = context()
    short = context(years=(2024, 2025))
    cand = candidate(program=growth_program(REV, 2025, REV, 2023))
    assert check_period(growth_spec(full), cand, full).reason_codes == ("WRONG_PERIOD",)
    assert check_evidence(growth_spec(full), cand, full).status == PASS
    assert check_period(growth_spec(short), cand, short).status == PASS
    assert check_evidence(growth_spec(short), cand, short).reason_codes == ("EVIDENCE_NOT_FOUND",)


# ------------------------------------------------------------------ period_type


@pytest.mark.parametrize("value", [..., None, "", "UNKNOWN"], ids=["absent", "null", "empty", "UNKNOWN"])
def test_unknown_period_type_abstains(value):
    ctx = with_meta(context(), period_type=value)
    r = check_period(growth_spec(context()), candidate(program=OK_PROGRAM), ctx)
    assert (r.status, r.reason_codes) == (UNKNOWN, ("METADATA_UNKNOWN",))


def test_non_annual_table_is_wrong_period():
    ctx = with_meta(context(), period_type="quarterly")
    r = check_period(growth_spec(context()), candidate(program=OK_PROGRAM), ctx)
    assert (r.status, r.reason_codes) == (FAIL, ("WRONG_PERIOD",))


def test_non_annual_and_wrong_year_list_one_code():
    ctx = with_meta(context(), period_type="quarterly")
    r = check_period(growth_spec(context()), candidate(program=growth_program(REV, 2025, REV, 2023)), ctx)
    assert r.reason_codes == ("WRONG_PERIOD",)


# ------------------------------------------------------------------ scope


def scoped_spec(table_scope, question):
    ctx = with_meta(context(), scope=table_scope)
    return parse_question("Q1", question, ctx), ctx


Q_PLAIN = "Doanh thu thuần năm 2025 của XYZ tăng bao nhiêu phần trăm so với năm 2024?"
Q_CONSOLIDATED = "Doanh thu thuần hợp nhất năm 2025 của XYZ tăng bao nhiêu phần trăm so với năm 2024?"
Q_SEPARATE = "Theo báo cáo riêng, doanh thu thuần năm 2025 của XYZ tăng bao nhiêu phần trăm so với năm 2024?"


@pytest.mark.parametrize(
    "table_scope, question, expected",
    [
        ("UNKNOWN", Q_PLAIN, (PASS, (), ("SCOPE_UNVERIFIED",))),
        (..., Q_PLAIN, (PASS, (), ("SCOPE_UNVERIFIED",))),
        ("consolidated", Q_PLAIN, (PASS, (), ())),
        ("separate", Q_PLAIN, (PASS, (), ())),
        ("consolidated", Q_CONSOLIDATED, (PASS, (), ())),
        ("separate", Q_SEPARATE, (PASS, (), ())),
        ("UNKNOWN", Q_CONSOLIDATED, (UNKNOWN, ("METADATA_UNKNOWN",), ())),
        ("UNKNOWN", Q_SEPARATE, (UNKNOWN, ("METADATA_UNKNOWN",), ())),
        ("separate", Q_CONSOLIDATED, (FAIL, ("WRONG_SCOPE",), ())),
        ("consolidated", Q_SEPARATE, (FAIL, ("WRONG_SCOPE",), ())),
    ],
)
def test_scope_rules(table_scope, question, expected):
    spec, ctx = scoped_spec(table_scope, question)
    assert spec["status"] == "OK", spec
    r = check_period(spec, candidate(program=OK_PROGRAM), ctx)
    assert (r.status, r.reason_codes, r.flags) == expected


# The scope's own status for the scope column of verifier_output/1.0 (p1_adapter, review of #62).
@pytest.mark.parametrize(
    "table_scope, question, expected_status",
    [
        ("UNKNOWN", Q_PLAIN, "UNKNOWN"),
        ("consolidated", Q_PLAIN, "PASS"),
        ("consolidated", Q_CONSOLIDATED, "PASS"),
        ("UNKNOWN", Q_CONSOLIDATED, "UNKNOWN"),
        ("separate", Q_CONSOLIDATED, "FAIL"),
    ],
)
def test_scope_status_is_reported_apart_from_the_period(table_scope, question, expected_status):
    spec, ctx = scoped_spec(table_scope, question)
    r = check_period(spec, candidate(program=OK_PROGRAM), ctx)
    assert r.details["scope_status"] == expected_status


def test_unknown_period_type_does_not_make_the_scope_unknown():
    ctx = with_meta(context(), period_type="UNKNOWN", scope="consolidated")
    r = check_period(growth_spec(ctx), candidate(program=OK_PROGRAM), ctx)
    assert r.reason_codes == ("METADATA_UNKNOWN",) and r.details["scope_status"] == "PASS"


def test_scope_flag_kept_next_to_reject_code():
    ctx = context()
    r = check_period(growth_spec(ctx), candidate(program=growth_program(REV, 2025, REV, 2023)), ctx)
    assert r.to_dict()["flags"] == ["SCOPE_UNVERIFIED"] and r.status == FAIL


# ------------------------------------------------------------------ not applicable, inputs


def test_spec_not_ok_is_not_applicable():
    ctx = context()
    spec = parse_question("Q1", "ROE năm 2024 của XYZ là bao nhiêu?", ctx)
    assert check_period(spec, candidate(program=OK_PROGRAM), ctx).status == NOT_APPLICABLE


def test_other_company_is_left_to_question_spec():
    ctx = context()
    spec = parse_question("Q1", "Doanh thu thuần năm 2025 của ABC tăng bao nhiêu phần trăm so với năm 2024?", ctx)
    assert spec["status"] == "UNKNOWN"
    assert check_period(spec, candidate(program=OK_PROGRAM), ctx).status == NOT_APPLICABLE


def test_gold_and_join_guard():
    ctx = context()
    spec = growth_spec(ctx)
    with pytest.raises(GoldLeakError):
        check_period(spec, {**candidate(program=OK_PROGRAM), "gold_answer": 25}, ctx)
    with pytest.raises(InputError):
        check_period(spec, candidate(qid="OTHER"), ctx)


def test_check_does_not_read_values():
    ctx = context()
    cand = candidate(program=growth_program(REV, 2025, REV, 2023))
    before = check_period(growth_spec(ctx), cand, ctx).to_dict()
    for row in ctx["rows"]:
        row["value"] = 0.0
    assert check_period(growth_spec(ctx), cand, ctx).to_dict() == before


# ------------------------------------------------------------------ U questions (#52)


@pytest.mark.parametrize("rec", u_records(), ids=lambda r: r["question_id"])
def test_u_questions_substitute_year_is_wrong_period(rec):
    """Option (b), #56: citing only what the question needs passes; an existing substitute
    year for the missing one is WRONG_PERIOD (REJECT), not hidden by the missing cell."""
    ctx = rec["visible_context"]
    spec = parse_question(rec["question_id"], rec["question_vi"], ctx)
    reqs = [(c, y) for c, y in ((r["item"]["item_code"], r["period"]["year"]) for r in spec["operand_requirements"])]
    substitute = [(c, y if y in ctx["years"] else next(t for t in ctx["years"] if t not in [yy for _, yy in reqs])) for c, y in reqs]
    r = check_period(spec, candidate(rec["question_id"], refs=reqs), ctx)
    assert (r.status, r.reason_codes, r.flags) == (PASS, (), ("SCOPE_UNVERIFIED",))
    r = check_period(spec, candidate(rec["question_id"], refs=substitute), ctx)
    if substitute != reqs:
        assert (r.status, r.reason_codes) == ("FAIL", ("WRONG_PERIOD",)) and r.details["wrong_period"]
