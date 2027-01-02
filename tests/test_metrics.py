"""Metrics (GOLD_POLICY v0.5 section 6), audit sample (section 4) and the CLI chain.

Fixture: tests/fixtures/eval (made-up numbers). Expected labels:
  C_FX_01 Q1 m1 ACCEPT        C_FX_05 Q1 m2 REJECT WRONG_PERIOD
  C_FX_02 Q1 m1 REJECT DENOM  C_FX_06 Q1 m2 REJECT NO_ANSWER (TRUNCATED)
  C_FX_03 Q1 m1 REVIEW (NO_EVIDENCE)   C_FX_07 Q2 m2 REJECT CALC_MISMATCH
  C_FX_04 Q2 m1 ACCEPT        C_FX_08 Q1 mock ACCEPT
Q1 is in the main table, Q2 is SOURCE_A_ONLY ("scope chua xac minh").
"""

import csv
import json
from pathlib import Path

import pytest

from src.eval import audit_sample, auto_label, metrics
from src.eval.io import (
    VerifierOutput,
    collect_candidates,
    load_candidates,
    load_gold_index,
    load_question_meta,
    normalize_verifier_output,
    read_jsonl,
)

FX = Path(__file__).resolve().parent / "fixtures" / "eval"


def value(m):
    return m["value"]


# ------------------------------------------------------------ pure metric functions


def test_binary_metrics_hand_computed():
    pairs = [("ACCEPT", "ACCEPT"), ("ACCEPT", "REJECT"), ("ACCEPT", "ABSTAIN"),
             ("REJECT", "ACCEPT"), ("REJECT", "REJECT"), ("REJECT", "REJECT"), ("REJECT", "ABSTAIN")]
    m = metrics.binary_metrics(pairs)
    assert (m["N"], m["n_correct"], m["n_wrong"]) == (7, 3, 4)
    assert m["FAR"] == {"num": 1, "den": 4, "value": 0.25}
    assert m["FRR"] == {"num": 1, "den": 3, "value": pytest.approx(1 / 3)}
    assert m["accepted_precision"] == {"num": 1, "den": 2, "value": 0.5}
    assert m["coverage"] == {"num": 2, "den": 7, "value": pytest.approx(2 / 7)}
    # ABSTAIN stays in the denominators and is not counted as REJECT
    assert m["abstain_rate"]["num"] == 2 and m["abstain_rate"]["den"] == 7
    assert m["abstain_rate_correct"]["num"] == 1 and m["abstain_rate_wrong"]["num"] == 1


def test_no_accept_gives_undefined_precision():
    m = metrics.binary_metrics([("ACCEPT", "ABSTAIN"), ("REJECT", "REJECT")])
    assert m["accepted_precision"] == {"num": 0, "den": 0, "value": "undefined"}
    assert value(m["coverage"]) == 0.0


def test_no_wrong_candidates_gives_undefined_far():
    m = metrics.binary_metrics([("ACCEPT", "ACCEPT")])
    assert m["FAR"]["value"] == "undefined" and m["FRR"]["value"] == 0.0


def test_u_metrics_confusion_and_macro_f1():
    pairs = [("ABSTAIN", "ABSTAIN"), ("ABSTAIN", "ACCEPT"), ("REJECT", "REJECT"), ("REJECT", "ABSTAIN")]
    m = metrics.u_metrics(pairs)
    assert m["confusion"]["ABSTAIN"]["ACCEPT"] == 1
    # ABSTAIN: tp1 fp1 fn1 -> 0.5; REJECT: tp1 fp0 fn1 -> 2/3; ACCEPT (predicted only): tp0 fp1 -> 0
    assert m["per_class"]["ACCEPT"]["f1"] == 0.0
    assert m["macro_f1"] == pytest.approx((0.5 + 2 / 3 + 0.0) / 3)


def test_reads_b2_and_p1_output_records():
    """Field names as the verifiers write them today: B2 (src/verifiers/calculation.py,
    "method") and P1 (proposed_verifier.py, "verifier_version", ablation in the name)."""
    b2 = {"method": "B2", "candidate_id": "C1", "question_id": "Q1", "verdict": "REJECT",
          "reason_codes": ["CALC_MISMATCH"], "details": {}}
    p1 = {"question_id": "Q1", "candidate_id": "C1", "verdict": "ABSTAIN", "reason_codes": [],
          "verifier_version": "P1_v0.1-E3-A", "ablation": "E3-A"}
    assert normalize_verifier_output(b2).verifier_id == "B2"
    assert normalize_verifier_output(p1).verifier_id == "P1_v0.1-E3-A"
    with pytest.raises(ValueError, match="no verifier_id"):
        normalize_verifier_output({"candidate_id": "C1", "question_id": "Q1", "verdict": "ACCEPT"})


def test_cache_key_mismatch_and_review_required_are_excluded():
    cands = {c.candidate_id: c for c in load_candidates(FX / "candidates.jsonl")}
    labels = [{"candidate_id": "C_FX_01", "question_id": "Q_FX_1", "eval_set": "main", "gold_verdict": "ACCEPT"},
              {"candidate_id": "C_FX_03", "question_id": "Q_FX_1", "eval_set": "main", "gold_verdict": None}]
    outs = [VerifierOutput("B2", "C_FX_01", "Q_FX_1", "sha256:" + "0" * 64, "ACCEPT"),
            VerifierOutput("B2", "C_FX_03", "Q_FX_1", None, "ACCEPT")]
    rep = metrics.evaluate(labels, cands, outs, load_question_meta(FX / "qa_gold.jsonl"))
    assert rep["excluded_outputs"] == {"cache_key_mismatch": 1, "review_required": 1}
    assert rep["tables"]["main"] == {}


# ------------------------------------------------------------ fixture chain


@pytest.fixture()
def fx_labels(tmp_path):
    out = tmp_path / "labels.jsonl"
    rc = auto_label.main(["--gold", str(FX / "qa_gold.jsonl"), "--inputs", str(FX / "qa_inputs.jsonl"),
                          "--candidates", str(FX / "candidates.jsonl"), "--out", str(out),
                          "--labeler-version", "autolabel/test"])
    assert rc == 0
    return out


def test_fixture_labels(fx_labels):
    got = {lab["candidate_id"]: lab for lab in read_jsonl(fx_labels)}
    assert {k: (v["gold_verdict"], v["error_types"]) for k, v in got.items()} == {
        "C_FX_01": ("ACCEPT", []),
        "C_FX_02": ("REJECT", ["WRONG_FORMULA_DENOMINATOR"]),
        "C_FX_03": (None, []),
        "C_FX_04": ("ACCEPT", []),
        "C_FX_05": ("REJECT", ["WRONG_PERIOD"]),
        "C_FX_06": ("REJECT", ["NO_ANSWER"]),
        "C_FX_07": ("REJECT", ["CALC_MISMATCH"]),
        "C_FX_08": ("ACCEPT", []),
    }
    assert got["C_FX_03"]["review_flags"] == ["NO_EVIDENCE"]
    assert all(lab["gold_version"] == "fixture/0.1" for lab in got.values())


def test_fixture_metrics_hand_computed(fx_labels, tmp_path):
    out_json, out_md = tmp_path / "m.json", tmp_path / "m.md"
    rc = metrics.main(["--labels", str(fx_labels), "--candidates", str(FX / "candidates.jsonl"),
                       "--outputs", str(FX / "verifier_outputs_b2.jsonl"), "--gold", str(FX / "qa_gold.jsonl"),
                       "--with-b0", "--out-json", str(out_json), "--out-md", str(out_md)])
    assert rc == 0
    rep = json.loads(out_json.read_text(encoding="utf-8"))
    main = rep["tables"]["main"]

    # main = Q1, natural, decided: C01 correct/ACCEPT, C02 wrong/ACCEPT, C05 wrong/ACCEPT, C06 wrong/ABSTAIN
    b2 = main["B2"]["ALL"]
    assert (b2["N"], b2["n_correct"], b2["n_wrong"]) == (4, 1, 3)
    assert (b2["FAR"]["num"], b2["FAR"]["den"]) == (2, 3)
    assert (b2["FRR"]["num"], b2["FRR"]["den"]) == (0, 1)
    assert (b2["accepted_precision"]["num"], b2["accepted_precision"]["den"]) == (1, 3)
    assert (b2["coverage"]["num"], b2["coverage"]["den"]) == (3, 4)
    assert (b2["abstain_rate"]["num"], b2["abstain_rate_wrong"]["num"], b2["abstain_rate_wrong"]["den"]) == (1, 1, 3)

    # per model: fx-model-2 has no correct candidate -> FRR undefined
    assert main["B2"]["fx-model-2"]["FRR"] == {"num": 0, "den": 0, "value": "undefined"}
    assert main["B2"]["fx-model-1"]["FAR"]["value"] == 1.0

    # B0 accepts everything: FAR 3/3, coverage 4/4
    b0 = main["B0"]["ALL"]
    assert b0["FAR"]["value"] == 1.0 and b0["coverage"]["value"] == 1.0 and b0["FRR"]["value"] == 0.0

    # Q2 is SOURCE_A_ONLY: separate table, never in main
    su = rep["tables"]["scope_unverified"]["B2"]["ALL"]
    assert (su["N"], su["FAR"]["value"], su["FRR"]["value"]) == (2, 0.0, 0.0)

    # mock and REVIEW_REQUIRED left out, counted (B0 and B2 each)
    assert rep["excluded_outputs"] == {"mock": 2, "review_required": 2}
    assert rep["missing_outputs"] == {}
    md = out_md.read_text(encoding="utf-8")
    assert "Scope chưa xác minh" in md and "undefined (0/0)" in md


def test_fixture_d07_numeric_only_and_counts(fx_labels, tmp_path):
    """D-07 (scoring, #22): the numeric-only table, the counts next to N, the NO_ANSWER verdicts."""
    out_json = tmp_path / "m.json"
    assert metrics.main(["--labels", str(fx_labels), "--candidates", str(FX / "candidates.jsonl"),
                         "--outputs", str(FX / "verifier_outputs_b2.jsonl"), "--gold", str(FX / "qa_gold.jsonl"),
                         "--with-b0", "--out-json", str(out_json), "--out-md", str(tmp_path / "m.md")]) == 0
    rep = json.loads(out_json.read_text(encoding="utf-8"))

    # C06 (TRUNCATED, NO_ANSWER) stays in N but leaves the numeric-only table: C01 correct, C02 and C05 wrong
    b2 = rep["numeric_only"]["main"]["B2"]["ALL"]
    assert (b2["N"], b2["FAR"]["num"], b2["FAR"]["den"], b2["coverage"]["num"], b2["coverage"]["den"]) == (3, 2, 2, 3, 3)
    assert rep["tables"]["main"]["B2"]["ALL"]["N"] == 4
    assert rep["numeric_only"]["scope_unverified"]["B2"]["ALL"]["N"] == 2
    # B0: FAR is 100% on both tables; what the NO_ANSWER case dilutes is its Accepted Precision (D-07 a)
    assert rep["tables"]["main"]["B0"]["ALL"]["accepted_precision"]["value"] == 1 / 4
    assert rep["numeric_only"]["main"]["B0"]["ALL"]["accepted_precision"]["value"] == 1 / 3

    counts = rep["candidate_counts"]["main"]
    assert counts["ALL"]["N"] == 4 and counts["ALL"]["numeric_answer"] == 3 and counts["ALL"]["no_numeric_answer"] == 1
    assert counts["ALL"]["answer_forms"]["unparsed"] == 1
    assert counts["ALL"]["parse_status"] == {"OK": 3, "TRUNCATED": 1}
    assert counts["fx-model-1"]["N"] == 2 and counts["fx-model-2"]["parse_status"] == {"OK": 1, "TRUNCATED": 1}
    assert rep["candidate_counts"]["scope_unverified"]["ALL"]["N"] == 2

    na = rep["no_answer_verdicts"]["main"]
    assert na["B2"]["ALL"] == {"ACCEPT": 0, "REJECT": 0, "ABSTAIN": 1}
    assert na["B0"]["fx-model-2"] == {"ACCEPT": 1, "REJECT": 0, "ABSTAIN": 0}
    assert "fx-model-1" not in na["B2"]

    md = (tmp_path / "m.md").read_text(encoding="utf-8")
    assert "chỉ candidate có đáp án số" in md and "Số đếm cạnh N" in md and "NO_ANSWER (D-07 f)" in md


def test_missing_output_of_any_verifier_stops_the_evaluation():
    """D-07 point 5: B2, P1 and the E3 variants are held to the rule B1 already had."""
    cands = {c.candidate_id: c for c in load_candidates(FX / "candidates.jsonl")}
    labels = [{"candidate_id": cid, "question_id": "Q_FX_1", "eval_set": "main", "gold_verdict": "REJECT"}
              for cid in ("C_FX_02", "C_FX_05")]
    outs = [VerifierOutput("P1-E3C", "C_FX_02", "Q_FX_1", None, "ACCEPT"),
            VerifierOutput("P1-E3C", "C_FX_05", "Q_FX_1", None, "ACCEPT"),
            VerifierOutput("B2", "C_FX_02", "Q_FX_1", None, "ACCEPT")]
    with pytest.raises(ValueError, match=r"\{'B2': 1\}"):
        metrics.evaluate(labels, cands, outs, load_question_meta(FX / "qa_gold.jsonl"))
    rep = metrics.evaluate(labels, cands, outs[:2], load_question_meta(FX / "qa_gold.jsonl"))
    assert rep["missing_outputs"] == {}


@pytest.mark.parametrize("fields, form", [
    ({}, "numeric_answer"),
    ({"parse_status": "PARSE_ERROR"}, "unparsed"),
    ({"parsed_answer": None, "claimed_unit": "UNKNOWN", "program": None, "evidence_refs": ()}, "structured_abstention"),
    ({"parsed_answer": None}, "other_null_answer"),  # null answer that still cites cells and a program
    ({"parsed_answer": float("inf")}, "non_finite_answer"),
])
def test_answer_form_matches_has_numeric_answer(fields, form):
    import dataclasses

    from src.eval.io import answer_form, has_numeric_answer

    base = {c.candidate_id: c for c in load_candidates(FX / "candidates.jsonl")}["C_FX_01"]
    cand = dataclasses.replace(base, **fields)
    assert answer_form(cand) == form
    assert has_numeric_answer(cand) == (form == "numeric_answer")


def test_audit_sample(fx_labels, tmp_path):
    out = tmp_path / "audit.csv"
    rc = audit_sample.main(["--labels", str(fx_labels), "--candidates", str(FX / "candidates.jsonl"),
                            "--gold", str(FX / "qa_gold.jsonl"), "--inputs", str(FX / "qa_inputs.jsonl"),
                            "--out", str(out), "--seed", "7"])
    assert rc == 0
    with open(out, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    reasons = {r["candidate_id"]: r["audit_reason"] for r in rows}
    assert reasons["C_FX_03"] == "REVIEW_REQUIRED"
    assert reasons["C_FX_06"] == "NO_ANSWER"
    # every stratum (company x operation x verdict) of the remaining AUTO labels has >= 1 sample
    strata = {r["audit_reason"] for r in rows if r["audit_reason"].startswith("RANDOM_")}
    assert strata == {"RANDOM_FXA|growth|ACCEPT", "RANDOM_FXA|growth|REJECT",
                      "RANDOM_FXA|share_margin|ACCEPT", "RANDOM_FXA|share_margin|REJECT"}
    # the sheet never shows verifier results
    assert not any("B2" in k or "verifier" in k for k in rows[0])
    meta = json.loads(out.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["seed"] == 7
    # same seed, same sample
    out2 = tmp_path / "audit2.csv"
    audit_sample.main(["--labels", str(fx_labels), "--candidates", str(FX / "candidates.jsonl"),
                       "--gold", str(FX / "qa_gold.jsonl"), "--inputs", str(FX / "qa_inputs.jsonl"),
                       "--out", str(out2), "--seed", "7"])
    assert out2.read_text(encoding="utf-8-sig") == out.read_text(encoding="utf-8-sig")


def test_numeric_match_reject_goes_to_audit():
    """A REJECT whose number matches gold (e.g. right answer, wrong cited cell) is audited 100%."""
    index = load_gold_index(FX / "qa_gold.jsonl", FX / "qa_inputs.jsonl")
    cands = {c.candidate_id: c for c in load_candidates(FX / "candidates.jsonl")}
    lab = {"candidate_id": "C_FX_01", "question_id": "Q_FX_1", "eval_set": "main", "gold_verdict": "REJECT",
           "error_types": ["EVIDENCE_NOT_FOUND"], "review_flags": [], "review_status": "AUTO"}
    picked = audit_sample.select([lab], cands, index)
    assert picked == [(lab, "NUMERIC_MATCH_REJECT")]


def test_audit_sheet_recheck_columns():
    """The recheck_* hints: answer and program in the gold's unit, ratio to gold, cited cells."""
    import dataclasses

    index = load_gold_index(FX / "qa_gold.jsonl", FX / "qa_inputs.jsonl")
    cand = {c.candidate_id: c for c in load_candidates(FX / "candidates.jsonl")}["C_FX_01"]
    gold = index["Q_FX_1"]  # growth, gold 25 percent from 400 and 500 billion VND
    assert audit_sample.recheck(cand, gold) == {
        "recheck_answer": "25", "recheck_answer_vs_gold": "1",
        "recheck_program": "25", "recheck_program_vs_gold": "1", "recheck_cells": "same",
    }
    assert audit_sample.recheck(dataclasses.replace(cand, parsed_answer=2500), gold)["recheck_answer_vs_gold"] == "100 (10^2)"
    assert audit_sample.recheck(dataclasses.replace(cand, parsed_answer=-25), gold)["recheck_answer_vs_gold"] == "-1 (sign flipped)"
    missing = {"ref": {"item_code": "FX_NET_REVENUE", "year": 2022}}
    got = audit_sample.recheck(dataclasses.replace(
        cand, parsed_answer=None, program=missing, evidence_refs=(("FX_NET_REVENUE", 2025), ("FX_GROSS_PROFIT", 2025))), gold)
    assert got["recheck_answer"] == "" and got["recheck_answer_vs_gold"] == ""
    assert got["recheck_program"] == "REF_NOT_FOUND" and got["recheck_program_vs_gold"] == ""
    assert got["recheck_cells"] == "missing FX_NET_REVENUE[2024]; extra FX_GROSS_PROFIT[2025]"
    assert audit_sample.recheck(dataclasses.replace(cand, program=None), gold)["recheck_program"] == "NO_PROGRAM"
    assert audit_sample.recheck(dataclasses.replace(cand, program={"op": "pow"}), gold)["recheck_program"] == "INVALID_PROGRAM"


# ------------------------------------------------------------ frozen runs (GENERATION_POLICY 3)


def make_run(tmp_path, stop_reason=None, tamper=False):
    import hashlib

    run = tmp_path / "preflight" / "pilot" / "run1"
    run.mkdir(parents=True)
    blob = (FX / "candidates.jsonl").read_bytes()
    (run / "candidates.jsonl").write_bytes(blob)
    files = {"candidates.jsonl": "sha256:" + hashlib.sha256(blob).hexdigest()}
    manifest = json.dumps({"files": files, "stop_reason": stop_reason}).encode()
    (run / "MANIFEST.json").write_bytes(manifest)
    if tamper:
        (run / "candidates.jsonl").write_bytes(blob + b"\n")
    return run, "sha256:" + hashlib.sha256(manifest).hexdigest()


def test_frozen_run_is_pinned_by_manifest_hash(tmp_path):
    run, digest = make_run(tmp_path)
    assert len(collect_candidates(runs=[f"{run}={digest}"])) == 8
    with pytest.raises(ValueError, match="manifest SHA-256"):
        collect_candidates(runs=[f"{run}=sha256:{'0' * 64}"])


def test_frozen_run_rejects_tampered_or_stopped_runs(tmp_path):
    run, digest = make_run(tmp_path / "a", tamper=True)
    with pytest.raises(ValueError, match="does not match the manifest"):
        collect_candidates(runs=[f"{run}={digest}"])
    run, digest = make_run(tmp_path / "b", stop_reason="backend_error")
    with pytest.raises(ValueError, match="run stopped"):
        collect_candidates(runs=[f"{run}={digest}"])


def test_auto_label_cli_reads_frozen_run(tmp_path):
    run, digest = make_run(tmp_path)
    out = tmp_path / "labels.jsonl"
    rc = auto_label.main(["--gold", str(FX / "qa_gold.jsonl"), "--inputs", str(FX / "qa_inputs.jsonl"),
                          "--run", f"{run}={digest}", "--out", str(out), "--labeler-version", "autolabel/test"])
    assert rc == 0 and len(read_jsonl(out)) == 8
