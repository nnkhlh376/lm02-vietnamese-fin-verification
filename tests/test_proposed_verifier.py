"""Tests for src/verifiers/proposed_verifier.py (issue #25).

Contract: FORMULA_POLICY v1.1 sections 5-7, PROJECT_CONTEXT 4.3, 6, 9.

Evidence, Period and Unit are the real #24 checks. Formula (#18) and Calculation (#6) do not
exist as P1 checks yet: the tests plug in stand-ins (``formula_stub``, ``calc_stub``) that
return what those checks are specified to return. Values are hypothetical.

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
    IncompleteVerifierError,
    P1Verifier,
    default_checks,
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
    assert out["verifier_version"] == "P1_v0.1" and out["ablation"] == "full"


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


def test_no_executor_value_means_no_invented_scale_verdict():
    out = run(verifier(program_value=None), cand(answer=0.25), scoped())
    assert out["verdict"] == "ACCEPT"  # calculation stand-in PASSes; unit cannot prove a scale error alone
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


def test_default_checks_alone_cannot_build_full_verifier():
    with pytest.raises(IncompleteVerifierError, match="calculation.*formula"):
        P1Verifier(default_checks())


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
    assert out["verifier_version"] == "P1_v0.1-E3-B" and out["ablation"] == "E3-B"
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


def test_cli_refuses_until_formula_and_calculation_exist(tmp_path, capsys):
    inputs = tmp_path / "in.jsonl"
    inputs.write_text(json.dumps({"question_id": "Q1", "question_vi": GROWTH_Q, "visible_context": scoped()}) + "\n", encoding="utf-8")
    cands = tmp_path / "c.jsonl"
    cands.write_text(json.dumps(cand()) + "\n", encoding="utf-8")
    code = main(["--inputs", str(inputs), "--candidates", str(cands), "--out", str(tmp_path / "o.jsonl")])
    assert code == 2 and "not runnable" in capsys.readouterr().err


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
    assert summarize([full])["verifier_version"] == "P1_v0.1"
    assert summarize([e3b])["verifier_version"] == "P1_v0.1-E3-B"
    with pytest.raises(ValueError, match="mix verifier versions"):
        summarize([full, e3b])


def test_check_exception_propagates_not_abstain():
    def broken(ctx):
        raise RuntimeError("executor bug")

    with pytest.raises(RuntimeError, match="executor bug"):
        run(verifier(calculation=broken), cand(), scoped())
