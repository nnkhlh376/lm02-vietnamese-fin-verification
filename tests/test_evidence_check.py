"""Tests for src/verifiers/evidence_check.py (issue #24).

Contract: docs/FORMULA_POLICY.md v1.1 sections 4.1, 6, 7. Table values are hypothetical
(the check never reads values). Specs come from the real parser so the test follows the
spec contract, except where a hand-made spec is needed for an edge case.
"""

import pytest

from src.verifiers.check_result import FAIL, NOT_APPLICABLE, PASS, UNKNOWN
from src.verifiers.evidence_check import check_evidence, program_refs
from src.verifiers.question_spec import GoldLeakError, InputError, parse_question
from tests.p1_helpers import (
    GP,
    MARGIN_Q,
    REV,
    TA,
    candidate,
    context,
    growth_program,
    growth_spec,
    ref,
    u_records,
)

# ------------------------------------------------------------------ PASS


def test_correct_program_and_refs_pass():
    ctx = context()
    cand = candidate(refs=[(REV, 2024), (REV, 2025)], program=growth_program(REV, 2025, REV, 2024))
    r = check_evidence(growth_spec(ctx), cand, ctx)
    assert r.status == PASS and r.reason_codes == ()


def test_refs_only_without_program_pass():
    ctx = context()
    r = check_evidence(growth_spec(ctx), candidate(refs=[(REV, 2024), (REV, 2025)]), ctx)
    assert r.status == PASS


def test_program_only_without_evidence_refs_pass():
    ctx = context()
    r = check_evidence(growth_spec(ctx), candidate(program=growth_program(REV, 2025, REV, 2024)), ctx)
    assert r.status == PASS


def test_extra_declared_cell_not_used_by_program_is_not_wrong_item():
    ctx = context()
    cand = candidate(refs=[(REV, 2024), (REV, 2025), (TA, 2025)], program=growth_program(REV, 2025, REV, 2024))
    assert check_evidence(growth_spec(ctx), cand, ctx).status == PASS


def test_wrong_year_is_left_to_period_check():
    ctx = context()
    cand = candidate(refs=[(REV, 2023), (REV, 2025)], program=growth_program(REV, 2025, REV, 2023))
    r = check_evidence(growth_spec(ctx), cand, ctx)
    assert r.status == PASS


# ------------------------------------------------------------------ MISSING_EVIDENCE


def test_required_year_absent_from_table_abstains_even_if_cited():
    ctx = context(years=(2023, 2025))
    cand = candidate(refs=[(REV, 2024), (REV, 2025)], program=growth_program(REV, 2025, REV, 2024))
    r = check_evidence(growth_spec(ctx), cand, ctx)
    assert r.status == UNKNOWN
    assert r.reason_codes == ("MISSING_EVIDENCE",)
    assert r.details["missing_required"] == [[REV, 2024]]


def test_required_cell_with_null_value_is_missing_evidence():
    # the row is there but carries no figure: no evidence (review of PR #62)
    ctx = context()
    for row in ctx["rows"]:
        if (row["item_code"], row["year"]) == (REV, 2024):
            row["value"] = None
    cand = candidate(refs=[(REV, 2024), (REV, 2025)], program=growth_program(REV, 2025, REV, 2024))
    r = check_evidence(growth_spec(ctx), cand, ctx)
    assert (r.status, r.reason_codes) == (UNKNOWN, ("MISSING_EVIDENCE",))
    assert r.details["missing_required"] == r.details["null_value_required"] == [[REV, 2024]]


def test_required_item_absent_from_table_abstains():
    ctx = context()
    spec = growth_spec(ctx)
    for req in spec["operand_requirements"]:
        req["item"]["item_code"] = None
    r = check_evidence(spec, candidate(refs=[("NOT_A_ROW", 2024), ("NOT_A_ROW", 2025)]), ctx)
    assert (r.status, r.reason_codes) == (UNKNOWN, ("MISSING_EVIDENCE",))
    # option (b), #56: another item that does exist in the table is an independent error
    r = check_evidence(spec, candidate(refs=[(REV, 2024), (REV, 2025)]), ctx)
    assert r.reason_codes == ("MISSING_EVIDENCE", "WRONG_OPERAND_ITEM")


def test_missing_evidence_keeps_independent_errors():
    # option (b), #56: the wrong item exists in the table, so it is still an error (REJECT);
    # the cell the table lacks is missing data, not EVIDENCE_NOT_FOUND (policy 6)
    ctx = context(years=(2023, 2025))
    cand = candidate(refs=[(GP, 2025), ("NOT_A_ROW", 2025)], program=growth_program(GP, 2025, "NOT_A_ROW", 2024))
    r = check_evidence(growth_spec(ctx), cand, ctx)
    assert r.reason_codes == ("MISSING_EVIDENCE", "WRONG_OPERAND_ITEM")


def test_no_cell_cited_abstains():
    ctx = context()
    prog = {"op": "mul", "args": [{"op": "div", "args": [{"const": 100}, {"const": 400}]}, {"const": 100}]}
    for cand in (candidate(), candidate(program=prog)):
        r = check_evidence(growth_spec(ctx), cand, ctx)
        assert (r.status, r.reason_codes) == (UNKNOWN, ("MISSING_EVIDENCE",))


def test_required_item_never_used_abstains():
    ctx = context()
    spec = parse_question("Q1", MARGIN_Q, ctx)
    assert spec["operation"] == "share_margin"
    r = check_evidence(spec, candidate(refs=[(GP, 2024)]), ctx)
    assert (r.status, r.reason_codes) == (UNKNOWN, ("MISSING_EVIDENCE",))
    assert r.details["uncovered_required"] == [[REV, 2024]]


# Review of 2455e27, point 2: a program with no ref uses no cell, whatever evidence_refs say.
def test_constant_only_program_does_not_borrow_evidence_refs():
    ctx = context()
    cand = candidate(refs=[(REV, 2024), (REV, 2025)], program={"const": 25})
    r = check_evidence(growth_spec(ctx), cand, ctx)
    assert (r.status, r.reason_codes) == (UNKNOWN, ("MISSING_EVIDENCE",))
    assert r.details["uncovered_required"] == [[REV, 2024], [REV, 2025]]


def test_null_program_falls_back_to_evidence_refs():
    ctx = context()
    assert check_evidence(growth_spec(ctx), candidate(refs=[(REV, 2024), (REV, 2025)], program=None), ctx).status == PASS


# Review of 2455e27, point 3: a growth question needs both years, not only the item.
@pytest.mark.parametrize(
    "program",
    [
        growth_program(REV, 2025, REV, 2025),
        {"op": "mul", "args": [{"op": "div", "args": [{"op": "sub", "args": [ref(REV, 2025), {"const": 400}]}, {"const": 400}]}, {"const": 100}]},
    ],
    ids=["same_year_twice", "base_as_constant"],
)
def test_growth_with_base_year_missing_abstains(program):
    ctx = context()
    r = check_evidence(growth_spec(ctx), candidate(refs=[(REV, 2025)], program=program), ctx)
    assert (r.status, r.reason_codes) == (UNKNOWN, ("MISSING_EVIDENCE",))
    assert r.details["uncovered_required"] == [[REV, 2024]]


def test_growth_refs_only_one_year_abstains():
    ctx = context()
    r = check_evidence(growth_spec(ctx), candidate(refs=[(REV, 2025)]), ctx)
    assert (r.status, r.reason_codes) == (UNKNOWN, ("MISSING_EVIDENCE",))


def test_existing_other_year_is_period_not_evidence():
    # 2023 exists in the table: substitution for 2024, the Period check gives WRONG_PERIOD.
    ctx = context()
    cand = candidate(program=growth_program(REV, 2025, REV, 2023))
    r = check_evidence(growth_spec(ctx), cand, ctx)
    assert r.status == PASS and "uncovered_required" not in r.details


def test_year_absent_from_table_is_evidence_not_found_not_period():
    ctx = context(years=(2024, 2025))
    cand = candidate(program=growth_program(REV, 2025, REV, 2023))
    r = check_evidence(growth_spec(ctx), cand, ctx)
    assert (r.status, r.reason_codes) == (FAIL, ("EVIDENCE_NOT_FOUND",))
    assert r.details["not_found"] == [[REV, 2023]]


# ------------------------------------------------------------------ REJECT codes


def test_cited_cell_not_in_table_rejects():
    ctx = context()
    cand = candidate(refs=[(REV, 2024), (REV, 2025), (REV, 2019)])
    r = check_evidence(growth_spec(ctx), cand, ctx)
    assert (r.status, r.reason_codes) == (FAIL, ("EVIDENCE_NOT_FOUND",))
    assert r.details["not_found"] == [[REV, 2019]]


def test_invented_item_code_rejects():
    ctx = context()
    cand = candidate(program=growth_program("NET_REVENUE", 2025, "NET_REVENUE", 2024))
    r = check_evidence(growth_spec(ctx), cand, ctx)
    assert r.status == FAIL and r.reason_codes == ("EVIDENCE_NOT_FOUND",)


def test_wrong_item_in_program_rejects_even_with_right_refs_declared():
    ctx = context()
    cand = candidate(refs=[(REV, 2024), (REV, 2025)], program=growth_program(GP, 2025, GP, 2024))
    r = check_evidence(growth_spec(ctx), cand, ctx)
    assert (r.status, r.reason_codes) == (FAIL, ("WRONG_OPERAND_ITEM",))
    assert r.details["wrong_item"] == [[GP, 2025], [GP, 2024]]


def test_share_with_wrong_denominator_item_rejects():
    ctx = context()
    spec = parse_question("Q1", MARGIN_Q, ctx)
    prog = {"op": "mul", "args": [{"op": "div", "args": [ref(GP, 2024), ref(TA, 2024)]}, {"const": 100}]}
    r = check_evidence(spec, candidate(program=prog), ctx)
    assert (r.status, r.reason_codes) == (FAIL, ("WRONG_OPERAND_ITEM",))


def test_both_reject_codes_listed():
    ctx = context()
    prog = growth_program(GP, 2025, REV, 2019)
    r = check_evidence(growth_spec(ctx), candidate(program=prog), ctx)
    assert r.status == FAIL
    assert set(r.reason_codes) == {"EVIDENCE_NOT_FOUND", "WRONG_OPERAND_ITEM"}


# ------------------------------------------------------------------ NOT_APPLICABLE and inputs


def test_spec_not_ok_is_not_applicable():
    ctx = context()
    spec = parse_question("Q1", "ROE năm 2024 của XYZ là bao nhiêu?", ctx)
    assert spec["status"] != "OK"
    assert check_evidence(spec, candidate(refs=[(REV, 2024)]), ctx).status == NOT_APPLICABLE


def test_gold_in_any_input_raises():
    ctx = context()
    spec = growth_spec(ctx)
    cand = candidate(refs=[(REV, 2024), (REV, 2025)])
    with pytest.raises(GoldLeakError):
        check_evidence(spec, {**cand, "gold_verdict": "ACCEPT"}, ctx)
    with pytest.raises(GoldLeakError):
        check_evidence({**spec, "error_types": []}, cand, ctx)
    with pytest.raises(GoldLeakError):
        check_evidence(spec, cand, {**ctx, "gold_answer": 1})


def test_question_id_mismatch_raises():
    ctx = context()
    with pytest.raises(InputError):
        check_evidence(growth_spec(ctx), candidate(qid="OTHER"), ctx)


@pytest.mark.parametrize("bad", [{"item_code": "x"}, {"item_code": "x", "year": "2024"}, {"item_code": "", "year": 2024}])
def test_malformed_ref_raises(bad):
    ctx = context()
    cand = candidate()
    cand["evidence_refs"] = [bad]
    with pytest.raises(InputError):
        check_evidence(growth_spec(ctx), cand, ctx)


def test_program_refs_order_and_consts():
    prog = growth_program(REV, 2025, REV, 2024)
    assert program_refs(prog) == [(REV, 2025), (REV, 2024), (REV, 2024)]
    assert program_refs(None) == []
    assert program_refs({"const": 1}) == []


def test_check_does_not_read_values():
    ctx = context()
    cand = candidate(refs=[(REV, 2024), (REV, 2025)])
    before = check_evidence(growth_spec(ctx), cand, ctx).to_dict()
    for row in ctx["rows"]:
        row["value"] = -1.0
    assert check_evidence(growth_spec(ctx), cand, ctx).to_dict() == before


# ------------------------------------------------------------------ the 5 U questions (#52)


def test_u_file_has_five_questions():
    assert len(u_records()) == 5


@pytest.mark.parametrize("rec", u_records(), ids=lambda r: r["question_id"])
def test_u_questions_abstain_with_missing_evidence(rec):
    ctx = rec["visible_context"]
    spec = parse_question(rec["question_id"], rec["question_vi"], ctx)
    assert spec["status"] == "OK"
    reqs = [(r["item"]["item_code"], r["period"]["year"]) for r in spec["operand_requirements"]]
    present = [(c, y) for c, y in reqs if c is not None and y in ctx["years"]]

    # What a model would plausibly do: cite every required cell, cite only what exists, or cite nothing.
    attempts = [candidate(rec["question_id"], refs=reqs), candidate(rec["question_id"], refs=present), candidate(rec["question_id"])]
    for cand in attempts:
        r = check_evidence(spec, cand, ctx)
        assert (r.status, r.reason_codes) == (UNKNOWN, ("MISSING_EVIDENCE",)), cand["evidence_refs"]
