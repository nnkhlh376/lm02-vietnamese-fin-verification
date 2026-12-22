"""Tests for src/verifiers/proposed_verifier.py (issue #25).

Contract: FORMULA_POLICY v1.1 sections 5-7, PROJECT_CONTEXT 4.3, 6, 9.

Evidence, Period and Unit are the real #24 checks. Formula (#18) and Calculation (#6) are
replaced here by stand-ins (``formula_stub``, ``calc_stub``) that return what those checks are
specified to return, so each orchestrator rule is tested alone. The real checks end to end
are in tests/test_formula_check.py and tests/test_calculation_check.py. Values are hypothetical.

PROJECT_CONTEXT 9 cases covered here: 1 (all correct), 2 (wrong period/operand),
3 (wrong denominator, via formula stand-in), 4 (wrong arithmetic, via calculation
stand-in), 5 (wrong scale), 6 (missing evidence), 7 (known error plus missing metadata),
8 (UNKNOWN spec), 10 (no gold in inputs). Cases 9 and 11-15 are about data, cache, split and
gold generation, outside the verifier.
"""

import inspect
import json

import pytest

from src.verifiers.cells import program_refs, table_cells
from src.verifiers.check_result import NOT_APPLICABLE, PASS, UNKNOWN, CheckResult
from src.verifiers.proposed_verifier import (
    ABLATIONS,
    CHECK_ORDER,
    CheckContractError,
    IncompleteVerifierError,
    P1Verifier,
    default_checks,
    load_candidates,
    load_inputs,
    main,
    summarize,
)
from src.verifiers.question_spec import GoldLeakError, InputError
from tests.p1_helpers import GP, REV, candidate, context, growth_program, u_records

GROWTH_Q = "Doanh thu thuần năm 2025 của XYZ tăng bao nhiêu phần trăm so với năm 2024?"
OK_PROGRAM = growth_program(REV, 2025, REV, 2024)


# ----------------------------------------------------------------- stand-ins


def formula_stub(status=PASS, codes=()):
    def check(ctx):
        return CheckResult("formula", status, list(codes))

    return check


def calc_stub(program_value=25.0, status=PASS, codes=()):
    """Calculation contract: no program -> NO_PROGRAM; a ref the table lacks -> no code here
    (MISSING_EVIDENCE / EVIDENCE_NOT_FOUND belong to Evidence), NOT_APPLICABLE; else the
    executor value in details.program_value."""

    def check(ctx):
        program = ctx.candidate.get("program")
        if program is None:
            return CheckResult("calculation", UNKNOWN, ["NO_PROGRAM"])
        table = table_cells(ctx.visible_context)
        if any(c not in table for c in program_refs(program)):
            return CheckResult("calculation", NOT_APPLICABLE, details={"why": "REF_NOT_FOUND"})
        details = {} if program_value is None else {"program_value": program_value}
        return CheckResult("calculation", status, list(codes), details=details)

    return check


def verifier(formula=None, calculation=None, ablation="full", **kw):
    checks = default_checks(formula=formula or formula_stub(), calculation=calculation or calc_stub(**kw))
    for name in ABLATIONS[ablation]:
        checks.pop(name, None)
    return P1Verifier(checks, ablation=ablation)


def cand(program=OK_PROGRAM, unit="percent", answer=25.0, refs=None, qid="Q1"):
    c = candidate(qid, refs=refs, program=program)
    c.update(claimed_unit=unit, parsed_answer=answer)
    return c


def scoped(scope="consolidated", **meta):
    ctx = context()
    ctx["scope"] = scope
    ctx.update(meta)
    return ctx


def run(v, c, ctx, q=GROWTH_Q):
    return v.verify(c["question_id"], q, c, ctx)


# ----------------------------------------------------------------- ACCEPT


def test_case1_all_pass_accepts_main_group():
    out = run(verifier(), cand(), scoped())
    assert out["verdict"] == "ACCEPT"
    assert out["reason_codes"] == [] and out["flags"] == [] and out["report_group"] == "MAIN"
    assert out["check_results"] == {name: PASS for name in CHECK_ORDER}
    assert out["verifier_version"] == "P1_v1.0" and out["ablation"] == "full"


def test_output_carries_the_candidate_cache_key():
    # candidate/1.0 (#60) has cache_key; the evaluator checks it against the cache.
    c = cand()
    c["cache_key"] = "sha256:" + "a" * 64
    assert run(verifier(), c, scoped())["candidate_cache_key"] == c["cache_key"]
    assert run(verifier(), cand(), scoped())["candidate_cache_key"] is None  # v0.1 has none


def test_scope_unverified_accepts_but_goes_to_source_a_only():
    out = run(verifier(), cand(), context())
    assert out["verdict"] == "ACCEPT"
    assert out["flags"] == ["SCOPE_UNVERIFIED"] and out["report_group"] == "SOURCE_A_ONLY"


# ----------------------------------------------------------------- REJECT precedence


def test_case2_wrong_period_rejects():
    out = run(verifier(), cand(program=growth_program(REV, 2025, REV, 2023)), scoped())
    assert (out["verdict"], out["reason_codes"]) == ("REJECT", ["WRONG_PERIOD"])


def test_case2_wrong_operand_rejects():
    out = run(verifier(), cand(program=growth_program(GP, 2025, GP, 2024)), scoped())
    assert out["verdict"] == "REJECT" and "WRONG_OPERAND_ITEM" in out["reason_codes"]


def test_case3_wrong_denominator_from_formula_rejects():
    out = run(verifier(formula=formula_stub("FAIL", ["WRONG_FORMULA_DENOMINATOR"])), cand(answer=20.0), scoped())
    assert (out["verdict"], out["reason_codes"]) == ("REJECT", ["WRONG_FORMULA_DENOMINATOR"])


def test_case4_wrong_arithmetic_from_calculation_rejects():
    v = verifier(calculation=calc_stub(25.0, "FAIL", ["CALC_MISMATCH"]))
    out = run(v, cand(answer=30.0), scoped())
    assert (out["verdict"], out["reason_codes"]) == ("REJECT", ["CALC_MISMATCH"])


def test_case5_wrong_scale_uses_executor_value():
    out = run(verifier(program_value=25.0), cand(answer=0.25), scoped())
    assert (out["verdict"], out["reason_codes"]) == ("REJECT", ["WRONG_UNIT_SCALE"])


# Review of 8fae852, P1-1: a Calculation PASS must carry the executor value, otherwise the
# scale was never checked and ACCEPT would be unfounded.
@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), "25", True], ids=["missing", "nan", "inf", "string", "bool"])
def test_calculation_pass_without_finite_value_is_a_contract_error(value):
    def calc(ctx):
        details = {} if value is None else {"program_value": value}
        return CheckResult("calculation", PASS, details=details)

    with pytest.raises(CheckContractError, match="program_value"):
        run(verifier(calculation=calc), cand(answer=0.25), scoped())


def test_calculation_not_pass_needs_no_value():
    out = run(verifier(calculation=calc_stub(None, "FAIL", ["CALC_MISMATCH"])), cand(answer=30.0), scoped())
    assert out["verdict"] == "REJECT"
    assert out["checks"]["unit"]["details"]["scale_by_value"].startswith("not checked")


def test_evidence_fail_and_unit_unknown_rejects_with_both_codes():
    c = cand(program=growth_program(REV, 2025, REV, 2019), unit="UNKNOWN")
    out = run(verifier(), c, scoped())
    assert out["verdict"] == "REJECT"
    assert out["reason_codes"] == ["EVIDENCE_NOT_FOUND", "METADATA_UNKNOWN"]
    assert out["check_results"]["evidence"] == "FAIL" and out["check_results"]["unit"] == UNKNOWN


def test_evidence_unknown_and_period_fail_rejects_keeping_both():
    out = run(verifier(), cand(program={"const": 25}), scoped(period_type="quarterly"))
    assert out["verdict"] == "REJECT"
    assert out["reason_codes"][:2] == ["MISSING_EVIDENCE", "WRONG_PERIOD"]


def test_case7_known_error_plus_missing_metadata_rejects():
    out = run(verifier(), cand(program=growth_program(REV, 2025, REV, 2023)), scoped(scope="UNKNOWN", period_type=None))
    assert out["verdict"] == "REJECT"
    assert set(out["reason_codes"]) == {"WRONG_PERIOD", "METADATA_UNKNOWN"}


def test_scope_flag_kept_with_reject():
    out = run(verifier(), cand(program=growth_program(REV, 2025, REV, 2023)), context())
    assert out["verdict"] == "REJECT" and out["flags"] == ["SCOPE_UNVERIFIED"]
    assert out["report_group"] == "SOURCE_A_ONLY"


# ----------------------------------------------------------------- ABSTAIN


def test_one_unknown_no_fail_abstains():
    out = run(verifier(), cand(unit="UNKNOWN"), scoped())
    assert (out["verdict"], out["reason_codes"]) == ("ABSTAIN", ["METADATA_UNKNOWN"])


def test_no_program_abstains():
    out = run(verifier(), cand(program=None, refs=[(REV, 2024), (REV, 2025)]), scoped())
    assert (out["verdict"], out["reason_codes"]) == ("ABSTAIN", ["NO_PROGRAM"])


@pytest.mark.parametrize(
    "question, code",
    [
        ("Doanh thu thuần của XYZ thay đổi thế nào?", "SPEC_UNKNOWN"),
        ("ROE năm 2024 của XYZ là bao nhiêu?", "OUT_OF_SCOPE_OPERATION"),
    ],
)
def test_case8_spec_not_ok_abstains_and_runs_no_check(question, code):
    calls = []

    def spy(ctx):
        calls.append(1)
        return CheckResult("formula", PASS)

    out = run(verifier(formula=spy), cand(), scoped(), q=question)
    assert (out["verdict"], out["reason_codes"]) == ("ABSTAIN", [code])
    assert calls == []
    assert {k: v for k, v in out["check_results"].items() if k != "question_spec"} == {n: NOT_APPLICABLE for n in CHECK_ORDER[1:]}


def test_not_applicable_on_ok_spec_never_accepts():
    out = run(verifier(formula=formula_stub(NOT_APPLICABLE)), cand(), scoped())
    assert out["verdict"] == "ABSTAIN" and out["reason_codes"] == []
    assert out["not_verified"] == ["formula"]


def test_nothing_verified_never_accepts():
    def not_applicable(name):
        return lambda ctx: CheckResult(name, NOT_APPLICABLE)

    stubs = {name: not_applicable(name) for name in CHECK_ORDER[1:]}
    out = run(P1Verifier(stubs), cand(), scoped())
    assert out["verdict"] == "ABSTAIN" and out["not_verified"] == list(CHECK_ORDER[1:])


@pytest.mark.parametrize("rec", u_records(), ids=lambda r: r["question_id"])
def test_case6_u_questions_abstain_missing_evidence(rec):
    ctx = rec["visible_context"]
    from src.verifiers.question_spec import parse_question

    spec = parse_question(rec["question_id"], rec["question_vi"], ctx)
    reqs = [(r["item"]["item_code"], r["period"]["year"]) for r in spec["operand_requirements"]]
    program = (
        {"op": "sub", "args": [{"ref": {"item_code": c, "year": y}} for c, y in reqs]}
        if len(reqs) == 2
        else {"ref": {"item_code": reqs[0][0], "year": reqs[0][1]}}
    )
    c = cand(program=program, unit=spec["output_unit"], qid=rec["question_id"])
    c["claimed_scale"] = spec["requested_scale"]
    out = verifier().verify(rec["question_id"], rec["question_vi"], c, ctx)
    assert (out["verdict"], out["reason_codes"]) == ("ABSTAIN", ["MISSING_EVIDENCE"])
    assert out["report_group"] == "SOURCE_A_ONLY"


# ----------------------------------------------------------------- completeness, ablation


def test_default_checks_build_full_verifier_and_none_leaves_a_check_out():
    assert P1Verifier(default_checks()).enabled == CHECK_ORDER
    with pytest.raises(IncompleteVerifierError, match=r"\['formula'\]"):
        P1Verifier(default_checks(formula=None))
    with pytest.raises(IncompleteVerifierError, match="calculation.*formula"):
        P1Verifier(default_checks(formula=None, calculation=None))


def test_missing_any_required_check_raises():
    for name in ("formula", "evidence", "period", "calculation", "unit"):
        checks = default_checks(formula=formula_stub(), calculation=calc_stub())
        del checks[name]
        with pytest.raises(IncompleteVerifierError):
            P1Verifier(checks)


def test_ablation_must_be_named_and_is_recorded():
    v = verifier(ablation="E3-B")
    out = run(v, cand(), scoped())
    assert out["verdict"] == "ACCEPT" and "formula" not in out["check_results"]
    assert out["verifier_version"] == "P1_v1.0-E3-B" and out["ablation"] == "E3-B"
    with pytest.raises(ValueError):
        P1Verifier(default_checks(formula=formula_stub(), calculation=calc_stub()), ablation="E3-B")
    with pytest.raises(ValueError):
        P1Verifier(default_checks(formula=formula_stub(), calculation=calc_stub()), ablation="no_calc")


def test_e3_a_drops_evidence_and_period():
    out = run(verifier(ablation="E3-A"), cand(program=growth_program(REV, 2025, REV, 2023)), scoped())
    assert out["verdict"] == "ACCEPT"  # what E3-A is meant to measure


def test_check_must_return_its_own_result():
    v = verifier(formula=lambda ctx: CheckResult("evidence", PASS))
    with pytest.raises(TypeError):
        run(v, cand(), scoped())


# ----------------------------------------------------------------- gold isolation (case 10)


def test_verify_signature_has_no_gold_input():
    params = set(inspect.signature(P1Verifier.verify).parameters)
    assert params == {"self", "question_id", "question_vi", "candidate", "visible_context"}


@pytest.mark.parametrize("where", ["candidate", "context"])
def test_gold_field_anywhere_raises(where):
    c, ctx = cand(), scoped()
    if where == "candidate":
        c["error_types"] = []
    else:
        ctx["rows"][0]["gold_verdict"] = "ACCEPT"
    with pytest.raises(GoldLeakError):
        run(verifier(), c, ctx)


def test_candidate_for_other_question_raises():
    with pytest.raises(InputError):
        verifier().verify("OTHER", GROWTH_Q, cand(), scoped())


# ----------------------------------------------------------------- summary and CLI


def test_summary_rates_and_abstain_by_reason():
    v = verifier()
    outs = [
        run(v, cand(), scoped()),
        run(v, cand(), context()),
        run(v, cand(unit="UNKNOWN"), scoped()),
        run(v, cand(qid="Q2"), scoped(), q="Doanh thu thuần của XYZ thay đổi thế nào?"),
        run(v, cand(qid="Q2"), scoped(), q="Doanh thu thuần của XYZ thay đổi thế nào?"),
        run(v, cand(qid="Q3"), scoped(), q="ROE năm 2024 của XYZ là bao nhiêu?"),
    ]
    s = summarize(outs)
    assert s["n_questions"] == 3
    assert s["spec_unknown_rate"] == pytest.approx(1 / 3) and s["spec_out_of_scope_rate"] == pytest.approx(1 / 3)
    assert s["all"]["verdicts"] == {"ACCEPT": 2, "ABSTAIN": 4}
    assert s["all"]["abstain_by_reason"] == {"METADATA_UNKNOWN": 1, "SPEC_UNKNOWN": 2, "OUT_OF_SCOPE_OPERATION": 1}
    assert s["by_report_group"]["SOURCE_A_ONLY"]["n_candidates"] == 1


def test_cli_runs_full_p1(tmp_path):
    inputs = tmp_path / "in.jsonl"
    inputs.write_text(json.dumps({"question_id": "Q1", "question_vi": GROWTH_Q, "visible_context": scoped()}) + "\n", encoding="utf-8")
    cands = tmp_path / "c.jsonl"
    cands.write_text(json.dumps(cand()) + "\n", encoding="utf-8")
    out = tmp_path / "o.jsonl"
    assert main(["--inputs", str(inputs), "--candidates", str(cands), "--out", str(out)]) == 0
    (row,) = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert row["verifier_version"] == "P1_v1.0" and set(row["check_results"]) == set(CHECK_ORDER)


# ----------------------------------------------------------------- review of bc8537c


def test_spec_rate_counts_each_question_once():
    v = verifier()
    unknown_q = "Doanh thu thuần của XYZ thay đổi thế nào?"
    outs = [run(v, cand(qid="QU"), scoped(), q=unknown_q) for _ in range(3)] + [run(v, cand(), scoped())]
    s = summarize(outs)
    assert s["n_questions"] == 2 and s["spec_unknown_rate"] == pytest.approx(0.5)
    assert s["all"]["n_candidates"] == 4 and s["all"]["abstain_by_reason"] == {"SPEC_UNKNOWN": 3}


def test_summary_refuses_to_pool_full_and_ablation():
    full = run(verifier(), cand(), scoped())
    e3b = run(verifier(ablation="E3-B"), cand(), scoped())
    assert summarize([full])["verifier_version"] == "P1_v1.0"
    assert summarize([e3b])["verifier_version"] == "P1_v1.0-E3-B"
    with pytest.raises(ValueError, match="mix verifier versions"):
        summarize([full, e3b])


def test_check_exception_propagates_not_abstain():
    def broken(ctx):
        raise RuntimeError("executor bug")

    with pytest.raises(RuntimeError, match="executor bug"):
        run(verifier(calculation=broken), cand(), scoped())


# ----------------------------------------------------------------- review of 8fae852


UNKNOWN_Q = "Doanh thu thuần của XYZ thay đổi thế nào?"


# P1-2: the report group does not depend on which checks ran.
@pytest.mark.parametrize(
    "ablation, question",
    [("full", GROWTH_Q), ("E3-A", GROWTH_Q), ("E3-B", GROWTH_Q), ("E3-C", GROWTH_Q), ("full", UNKNOWN_Q), ("E3-A", UNKNOWN_Q)],
)
def test_report_group_same_for_full_ablation_and_spec_unknown(ablation, question):
    out_unknown_scope = run(verifier(ablation=ablation), cand(), context(), q=question)
    out_known_scope = run(verifier(ablation=ablation), cand(), scoped(), q=question)
    assert out_unknown_scope["report_group"] == "SOURCE_A_ONLY"
    assert out_known_scope["report_group"] == "MAIN"


def test_e3a_has_no_flag_but_keeps_source_a_only():
    out = run(verifier(ablation="E3-A"), cand(), context())
    assert out["flags"] == [] and out["report_group"] == "SOURCE_A_ONLY"


def test_asked_scope_on_unknown_table_is_main_and_abstains():
    q = "Doanh thu thuần hợp nhất năm 2025 của XYZ tăng bao nhiêu phần trăm so với năm 2024?"
    out = run(verifier(), cand(), context(), q=q)
    assert (out["verdict"], out["reason_codes"], out["report_group"]) == ("ABSTAIN", ["METADATA_UNKNOWN"], "MAIN")


def test_period_flag_disagreeing_with_group_is_a_contract_error():
    def lying_period(ctx):
        return CheckResult("period", PASS)  # no SCOPE_UNVERIFIED on an UNKNOWN-scope table

    checks = default_checks(formula=formula_stub(), calculation=calc_stub())
    checks["period"] = lying_period
    with pytest.raises(CheckContractError, match="report group"):
        run(P1Verifier(checks), cand(), context())


# P2-3: not_verified is reported whatever the verdict.
def test_not_verified_listed_next_to_abstain_code():
    c = cand(program=growth_program(REV, 2025, REV, 2019), refs=[(REV, 2025)])
    out = run(verifier(), c, _ctx_without_2024())
    assert out["verdict"] == "ABSTAIN" and out["reason_codes"] == ["MISSING_EVIDENCE"]
    assert out["check_results"]["calculation"] == NOT_APPLICABLE
    assert out["not_verified"] == ["calculation"]


def test_not_verified_listed_next_to_reject_code():
    out = run(verifier(formula=formula_stub(NOT_APPLICABLE)), cand(program=growth_program(REV, 2025, REV, 2023)), scoped())
    assert out["verdict"] == "REJECT" and out["not_verified"] == ["formula"]


def test_spec_not_ok_lists_every_downstream_check_as_not_verified():
    out = run(verifier(), cand(), scoped(), q=UNKNOWN_Q)
    assert out["not_verified"] == list(CHECK_ORDER[1:])


def test_accept_has_empty_not_verified():
    assert run(verifier(), cand(), scoped())["not_verified"] == []


def _ctx_without_2024():
    ctx = scoped()
    ctx["rows"] = [r for r in ctx["rows"] if r["year"] != 2024]
    ctx["years"] = [2023, 2025]
    return ctx


# P2-4: data integrity.
def test_summary_rejects_conflicting_spec_status_for_one_question():
    a = run(verifier(), cand(), scoped())
    b = dict(a, spec_status="UNKNOWN")
    with pytest.raises(ValueError, match="two spec statuses"):
        summarize([a, b])


def test_loaders_reject_duplicates_and_orphans(tmp_path):
    rec = {"question_id": "Q1", "question_vi": GROWTH_Q, "visible_context": scoped()}
    inputs = tmp_path / "in.jsonl"
    inputs.write_text(json.dumps(rec) + "\n" + json.dumps(rec) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate question_id"):
        load_inputs(inputs)
    inputs.write_text(json.dumps(rec) + "\n", encoding="utf-8")
    loaded = load_inputs(inputs)
    cands = tmp_path / "c.jsonl"
    cands.write_text(json.dumps(cand()) + "\n" + json.dumps(cand()) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate candidate_id"):
        load_candidates(cands, loaded)
    cands.write_text(json.dumps(cand(qid="Q9")) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown question"):
        load_candidates(cands, loaded)


# ----------------------------------------------------------------- review of #62 by Long (18/12)
# End-to-end with the real checks: each case is one Long reported on the 40 pilot candidates.

DECREASE_Q = "Doanh thu thuần năm 2025 của XYZ giảm bao nhiêu phần trăm so với năm 2024?"
LOOKUP_Q = "Doanh thu thuần năm 2025 của XYZ là bao nhiêu?"


def _real(ablation="full"):
    checks = {n: fn for n, fn in default_checks().items() if n not in ABLATIONS[ablation]}
    return P1Verifier(checks, ablation=ablation)


def _with(values):
    ctx = context()
    for row in ctx["rows"]:
        row["value"] = values.get((row["item_code"], row["year"]), row["value"])
    return ctx


def _answer(c, answer):
    c.update(parsed_answer=answer, raw_output=json.dumps({"answer": answer}))
    return c


@pytest.mark.parametrize("ablation", sorted(ABLATIONS))
def test_cli_runs_every_ablation(tmp_path, ablation):
    inputs = tmp_path / "in.jsonl"
    inputs.write_text(json.dumps({"question_id": "Q1", "question_vi": GROWTH_Q, "visible_context": scoped()}) + "\n", encoding="utf-8")
    cands = tmp_path / "c.jsonl"
    cands.write_text(json.dumps(cand()) + "\n", encoding="utf-8")
    out = tmp_path / "o.jsonl"
    assert main(["--inputs", str(inputs), "--candidates", str(cands), "--out", str(out), "--ablation", ablation]) == 0
    (row,) = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert row["ablation"] == ablation and not set(row["check_results"]) & ABLATIONS[ablation]


def test_answer_overflowing_at_its_scale_is_rejected_and_output_is_valid_json():
    c = _answer(candidate(refs=[(REV, 2025)], program={"ref": {"item_code": REV, "year": 2025}}), 1e308)
    c.update(claimed_unit="VND", claimed_scale="billion")
    out = _real().verify("Q1", LOOKUP_Q, c, context())
    assert out["verdict"] == "REJECT" and "CALC_MISMATCH" in out["reason_codes"]
    json.dumps(out, allow_nan=False)  # no Infinity anywhere in the record


def test_spec_unknown_does_not_hide_no_answer():
    c = _answer(candidate(refs=[], program=None), None)
    out = _real().verify("Q1", "Doanh thu thuần của XYZ thay đổi thế nào?", c, context())
    assert out["spec_status"] != "OK"
    assert out["verdict"] == "REJECT" and {"SPEC_UNKNOWN", "NO_PROGRAM", "NO_ANSWER"} <= set(out["reason_codes"])


def test_spec_unknown_with_an_answer_still_abstains():
    c = _answer(candidate(refs=[], program=None), 5)
    out = _real().verify("Q1", "Doanh thu thuần của XYZ thay đổi thế nào?", c, context())
    assert out["verdict"] == "ABSTAIN" and out["reason_codes"] == ["SPEC_UNKNOWN"]


@pytest.mark.parametrize("answer", [5, -5])
def test_decrease_question_on_flat_data_with_a_nonzero_answer_rejects(answer):
    # Flat data answered "giảm 0%" stays ACCEPT (0 has no sign; gold compares |answer| with
    # |gold| = 0, GOLD_POLICY v0.5): see the note on #62. Any other answer is wrong.
    ctx = _with({(REV, 2024): 500.0, (REV, 2025): 500.0})
    c = _answer(candidate(refs=[(REV, 2025), (REV, 2024)], program=growth_program(REV, 2025, REV, 2024)), answer)
    assert _real().verify("Q1", DECREASE_Q, c, ctx)["verdict"] == "REJECT"


def test_decrease_question_on_a_real_decline_still_accepts():
    ctx = _with({(REV, 2024): 500.0, (REV, 2025): 400.0})
    c = _answer(candidate(refs=[(REV, 2025), (REV, 2024)], program=growth_program(REV, 2025, REV, 2024)), 20)
    assert _real().verify("Q1", DECREASE_Q, c, ctx)["verdict"] == "ACCEPT"


@pytest.mark.parametrize("ablation", ["full", "E3-B"])
def test_zero_base_does_not_hide_an_independent_division_by_zero(ablation):
    # Both years are 0; the program divides by the compare year: an error of its own.
    ctx = _with({(REV, 2024): 0.0, (REV, 2025): 0.0})
    c = _answer(candidate(refs=[(REV, 2025), (REV, 2024)], program=growth_program(REV, 2024, REV, 2025)), 5)
    out = _real(ablation).verify("Q1", GROWTH_Q, c, ctx)
    assert out["verdict"] == "REJECT" and "CALC_ERROR" in out["reason_codes"]


def test_zero_base_alone_still_abstains():
    ctx = _with({(REV, 2024): 0.0, (REV, 2025): 0.0})
    c = _answer(candidate(refs=[(REV, 2025), (REV, 2024)], program=growth_program(REV, 2025, REV, 2024)), 5)
    out = _real().verify("Q1", GROWTH_Q, c, ctx)
    assert out["verdict"] == "ABSTAIN" and out["reason_codes"] == ["UNDEFINED_BASE_ZERO"]
