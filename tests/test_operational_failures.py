"""B1 operational failures in the evaluator (D-09): counted once, reported apart, never hidden.

Everything here is invented in memory; no gold, label or candidate file is read.
"""

import dataclasses

import pytest

from src.eval import metrics
from src.eval.io import Candidate, VerifierOutput

META = {"Q": {"verification_level": "PDF_CHECKED"}, "S": {"verification_level": "SOURCE_A_ONLY"}}


def _case(rows, verifier="B1"):
    """rows: (label, verdict, reply_status[, question, eval_set, kind]) -> evaluate() arguments."""
    labels, cands, outputs = [], {}, []
    for number, (label, verdict, status, *rest) in enumerate(rows):
        question, eval_set, kind = [*rest, *("Q", "main", "natural")[len(rest):]]
        cid = f"C{number}"
        labels.append({"candidate_id": cid, "question_id": question, "eval_set": eval_set, "gold_verdict": label})
        cands[cid] = Candidate(cid, question, "m1", "", None, "UNKNOWN", None, (), None, "OK", kind, None)
        if verdict:
            outputs.append(VerifierOutput(verifier, cid, question, None, verdict, status))
    return labels, cands, outputs, META


FAILED = ("ABSTAIN", "PARSE_ERROR")
NO_REPLY = ("ABSTAIN", "NO_REPLY")
MAIN = [
    ("REJECT", "ACCEPT", "OK"), ("REJECT", "REJECT", "OK"), ("REJECT", *FAILED), ("REJECT", *NO_REPLY),
    ("ACCEPT", "ACCEPT", "OK"), ("ACCEPT", "ABSTAIN", "OK"), ("ACCEPT", *NO_REPLY),
]


def _fraction(metric):
    return metric["num"], metric["den"]


def test_failures_stay_in_the_denominators():
    report = metrics.evaluate(*_case(MAIN))
    main = report["tables"]["main"]["B1"]["ALL"]
    assert main["N"] == 7 and report["missing_outputs"] == {}
    assert (_fraction(main["FAR"]), _fraction(main["FRR"])) == ((1, 4), (0, 3))
    assert (_fraction(main["coverage"]), _fraction(main["abstain_rate"])) == ((2, 7), (4, 7))
    # Leaving the failures out, as before D-09, inflated FAR and coverage.
    kept = metrics.binary_metrics([(label, verdict) for label, verdict, status in MAIN if status == "OK"])
    assert (_fraction(kept["FAR"]), _fraction(kept["coverage"])) == ((1, 2), (2, 4))


def test_main_tables_do_not_depend_on_the_failure_report():
    labels, cands, outputs, meta = _case(MAIN)
    plain = metrics.evaluate(labels, cands, [dataclasses.replace(o, reply_status=None) for o in outputs], meta)
    report = metrics.evaluate(labels, cands, outputs, meta)
    assert set(report) - set(plain) == {"operational_failures", "sensitivity_operational_as_incorrect"}
    assert all(report[key] == value for key, value in plain.items())
    assert "Lỗi vận hành" not in metrics.to_markdown(plain) and "Độ nhạy" not in metrics.to_markdown(plain)


def test_failures_are_reported_apart():
    rows = [*MAIN, ("REJECT", *FAILED, "S"), (None, *NO_REPLY), ("REJECT", *NO_REPLY, "Q", "main", "mock")]
    report = metrics.evaluate(*_case(rows))
    assert report["operational_failures"]["totals"] == {
        "B1": {"outputs": 10, "failures": 6, "failures_in_tables": 4, "failures_excluded": 2}}
    assert report["excluded_outputs"] == {"review_required": 1, "mock": 1}
    tables = report["operational_failures"]["tables"]
    assert tables["main"]["B1"]["ALL"] == {
        "rate": metrics.ratio(3, 7), "invalid_reply": 1, "no_reply": 2,
        "by_status": {"PARSE_ERROR": 1, "NO_REPLY": 2}, "by_label": {"REJECT": 2, "ACCEPT": 1}}
    assert tables["scope_unverified"]["B1"]["ALL"]["rate"] == metrics.ratio(1, 1) and tables["U"] == {}
    text = metrics.to_markdown(report)
    assert "B1: 6/10 output; 4 nằm trong bảng, 2 thuộc output bị loại" in text


def test_zero_failures_are_stated():
    report = metrics.evaluate(*_case([("REJECT", "REJECT", "OK")]))
    assert report["operational_failures"]["tables"]["main"]["B1"]["m1"]["rate"] == metrics.ratio(0, 1)


def test_sensitivity_counts_failures_as_incorrect_and_is_labelled():
    report = metrics.evaluate(*_case(MAIN))
    block = report["sensitivity_operational_as_incorrect"]
    assert block["status"] == "SECONDARY"
    row = block["tables"]["main"]["B1"]["ALL"]
    assert (_fraction(row["FAR"]), _fraction(row["FRR"])) == ((3, 4), (1, 3))
    assert "kết quả phụ, không thay số chính" in metrics.to_markdown(report)


def _u(*rows):
    return [(label, *result, "Q", "U") for label, result in rows]


def test_u_sensitivity_removes_the_credit_for_failures():
    rows = _u(("ABSTAIN", ("ABSTAIN", "OK")), ("ABSTAIN", NO_REPLY), ("ABSTAIN", FAILED), ("REJECT", ("REJECT", "OK")),
              ("REJECT", NO_REPLY))
    report = metrics.evaluate(*_case(rows))
    # Main rule: ABSTAIN tp3 fp1 fn0 -> 6/7, REJECT tp1 fn1 -> 2/3.
    assert report["tables"]["U"]["B1"]["ALL"]["macro_f1"] == pytest.approx((6 / 7 + 2 / 3) / 2)
    # Sensitivity: ABSTAIN tp1 fp1 fn2 -> 2/5; the failure on REJECT was already an error.
    row = report["sensitivity_operational_as_incorrect"]["tables"]["U"]["B1"]["ALL"]
    assert row == {"macro_f1": pytest.approx((2 / 5 + 2 / 3) / 2), "hits_removed": 2}


@pytest.mark.parametrize("rows", [
    _u(("REJECT", NO_REPLY)), _u(("ABSTAIN", NO_REPLY)), _u(("REJECT", NO_REPLY), ("ABSTAIN", ("ABSTAIN", "OK"))),
    _u(("ABSTAIN", FAILED), ("REJECT", ("ACCEPT", "OK"))),
])
def test_u_sensitivity_never_improves_on_the_main_value(rows):
    report = metrics.evaluate(*_case(rows))
    row = report["sensitivity_operational_as_incorrect"]["tables"]["U"]["B1"]["ALL"]
    assert row["macro_f1"] <= report["tables"]["U"]["B1"]["ALL"]["macro_f1"]


@pytest.mark.parametrize("status", ["OK", None])
def test_missing_b1_output_stops_the_evaluation(status):
    rows = [("REJECT", "REJECT", status), ("REJECT", None, None)]
    with pytest.raises(ValueError, match="B1 has no output for 1 labelled candidates"):
        metrics.evaluate(*_case(rows))
    # D-07 point 5 (#22): a missing output stops the evaluation for every verifier, not only B1
    with pytest.raises(ValueError, match=r"\{'P1': 1\}.*D-07 point 5"):
        metrics.evaluate(*_case(rows, verifier="P1"))
