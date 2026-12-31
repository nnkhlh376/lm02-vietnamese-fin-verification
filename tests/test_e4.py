"""E4 per question (#35), hand-computed on invented runs, and the whole pipeline on mock data."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.eval import auto_label, e4, metrics
from src.eval.io import Candidate, VerifierOutput, load_verifier_outputs
from src.generation.cache import RunCache, candidate_key, load_frozen_run, run_path
from src.generation.contracts import ROOT, json_hash, sha256
from src.generation.input_builder import DATASET_VERSION
from src.generation.parse_output import parse_output
from src.generation.run_generation import MOCK_MODEL
from src.generation.run_generation import main as generate
from src.verifiers import judge_run, runner

FX = ROOT / "tests" / "fixtures" / "eval"


def cand(model, qid, status="OK", kind="natural"):
    return Candidate(f"{model}-{qid}", qid, model, "", 1.0, "VND", None, (), None, status, kind, f"key-{model}-{qid}")


def make_run(model, assigned, missing=(), **kwargs):
    return e4.Run(model, tuple(assigned), {q: cand(model, q, **kwargs) for q in assigned if q not in missing}, {})


def label(candidate_id, verdict, eval_set="main"):
    return {"candidate_id": candidate_id, "question_id": candidate_id.partition("-")[2], "eval_set": eval_set, "gold_verdict": verdict}


def output(verifier, candidate_id, verdict, reply_status=None):
    return VerifierOutput(verifier, candidate_id, candidate_id.partition("-")[2], f"key-{candidate_id}", verdict, reply_status)


META = {
    **{q: {"eval_set": "main", "verification_level": "PDF_VERIFIED"} for q in ("Q1", "Q2", "Q3", "Q4", "Q5")},
    "S1": {"eval_set": "main", "verification_level": "SOURCE_A_ONLY"},
    "U1": {"eval_set": "U", "verification_level": "PDF_VERIFIED"},
    "U2": {"eval_set": "U", "verification_level": "PDF_VERIFIED"},
}


@pytest.fixture
def case():
    """m1: Q1 correct, Q2 wrong, Q3 correct, Q4 review, Q5 no candidate, S1 wrong. m2: Q1 wrong, U1/U2."""
    runs = [make_run("m1", ["Q1", "Q2", "Q3", "Q4", "Q5", "S1"], missing=["Q5"]), make_run("m2", ["Q1", "U1", "U2"])]
    labels = [label("m1-Q1", "ACCEPT"), label("m1-Q2", "REJECT"), label("m1-Q3", "ACCEPT"), label("m1-Q4", None),
              label("m1-S1", "REJECT"), label("m2-Q1", "REJECT"), label("m2-U1", "ABSTAIN", "U"), label("m2-U2", "REJECT", "U")]
    verdicts = {"m1-Q1": "ACCEPT", "m1-Q2": "ACCEPT", "m1-Q3": "ABSTAIN", "m1-Q4": "ACCEPT", "m1-S1": "REJECT",
                "m2-Q1": "REJECT", "m2-U1": "ABSTAIN", "m2-U2": "ACCEPT"}
    outputs = [output("P1", cid, v, "NO_REPLY" if cid == "m1-Q3" else None) for cid, v in verdicts.items()]
    outputs += [output("B0", cid, "ACCEPT") for cid in verdicts]
    return runs, labels, outputs


def test_every_assigned_question_is_counted_once(case):
    report = e4.evaluate(*case, META)
    p1 = report["tables"]["main"]["P1"]
    assert {k: v for k, v in p1["m1"]["outcomes"].items() if v} == {
        "correct_accepted": 1, "wrong_accepted": 1, "correct_abstained": 1, "review_required": 1, "no_candidate": 1}
    assert p1["m1"]["correct_accepted"] == {"num": 1, "den": 5, "value": 0.2}
    assert p1["m1"]["accepted"]["num"] == 2 and p1["m1"]["operational_failures"] == 1
    assert p1["ALL"]["N"] == 6 and p1["ALL"]["outcomes"]["wrong_rejected"] == 1
    b0 = report["tables"]["main"]["B0"]["ALL"]
    assert (b0["correct_accepted"]["num"], b0["incorrect_accepted"]["num"], b0["outcomes"]["no_candidate"]) == (2, 2, 1)
    assert report["tables"]["scope_unverified"]["P1"]["m1"]["outcomes"]["wrong_rejected"] == 1
    u = report["tables"]["U"]["P1"]["m2"]
    assert u["outcomes"]["unsupported_abstained"] == 1 and u["incorrect_accepted"] == {"num": 1, "den": 2, "value": 0.5}
    for by_verifier in report["tables"].values():
        for by_model in by_verifier.values():
            assert all(sum(m["outcomes"].values()) == m["N"] for m in by_model.values())
    forms = {"numeric_answer": 4, "structured_abstention": 0, "other_null_answer": 0, "non_finite_answer": 0, "unparsed": 0}
    assert report["generator"]["main"]["m1"] == {
        "N": 5, "correct": {"num": 2, "den": 5, "value": 0.4}, "self_abstained": {"num": 0, "den": 5, "value": 0.0},
        "answer_forms": forms, "parse_status": {"NO_CANDIDATE": 1, "OK": 4}}
    text = e4.to_markdown(report)
    assert "Không có candidate" in text and "0.200 (1/5)" in text and "mock" not in text


def test_generator_abstentions_on_u_are_counted_apart(case):
    """D-07, point 7. Same rule as candidate_counts of E1: a bare null answer is not a structured abstention."""
    runs, labels, outputs = case
    u1, u2 = (runs[1].candidates[q] for q in ("U1", "U2"))
    runs[1] = replace(runs[1], candidates={**runs[1].candidates, "U1": replace(u1, parsed_answer=None, claimed_unit="UNKNOWN"),
                                           "U2": replace(u2, parsed_answer=None)})
    labels[-2] = label("m2-U1", "REJECT", "U")  # NO_ANSWER
    report = e4.evaluate(runs, labels, outputs, META)
    u = report["generator"]["U"]["m2"]
    assert u["self_abstained"] == {"num": 1, "den": 2, "value": 0.5} and u["answer_forms"]["other_null_answer"] == 1
    assert u["correct"] is None and u["parse_status"] == {"OK": 2}
    assert "| m2 | 2 | — | 0.500 (1/2) | OK 2 |" in e4.to_markdown(report)


def test_a_run_without_any_candidate_still_counts(case):
    runs, labels, outputs = case
    report = e4.evaluate([*runs, make_run("m3", ["Q1", "Q2"], missing=["Q1", "Q2"])], labels, outputs, META)
    assert report["tables"]["main"]["P1"]["m3"]["outcomes"]["no_candidate"] == 2


@pytest.mark.parametrize(("change", "message"), [
    (lambda r, la, o: r.append(make_run("m2", ["Q1"])), "asked this question in two runs"),
    (lambda r, la, o: r.append(make_run("m3", ["Q9"], missing=["Q9"])), "do not contain this assigned question"),
    (lambda r, la, o: la.pop(), "no label"),
    (lambda r, la, o: la.append(la[0]), "two labels"),
    (lambda r, la, o: la.__setitem__(0, label("m1-Q1", "ACCEPT", "U")), "disagree on the evaluation set"),
    (lambda r, la, o: la.__setitem__(0, label("m1-Q1", "ABSTAIN")), "not allowed in the main table"),
    (lambda r, la, o: o.pop(), "B0: 1 candidates have no output"),
    (lambda r, la, o: o.append(output("P1", "m9-Q1", "ACCEPT")), "1 outputs belong to no given run"),
    (lambda r, la, o: o.__setitem__(0, replace(o[0], candidate_cache_key="other")), "another candidate"),
    (lambda r, la, o: o.clear(), "no verifier outputs"),
    (lambda r, la, o: r.__setitem__(1, make_run("m2", ["Q1", "U1", "U2"], kind="mock")), "mock candidates"),
])
def test_gaps_stop_the_evaluation(case, change, message):
    runs, labels, outputs = case
    change(runs, labels, outputs)
    with pytest.raises(ValueError, match=message):
        e4.evaluate(runs, labels, outputs, META)


# ------------------------------------------------------------------ the pipeline on mock data


THIRD = "Q_FX_3"  # a copy of Q_FX_1 whose call fails


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def write(path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return path


@pytest.fixture
def mock_case(tmp_path, capsys):
    """The evaluator's invented questions, a frozen mock run on them, the gold and a DEV split."""
    rows, gold = read(FX / "qa_inputs.jsonl"), read(FX / "qa_gold.jsonl")
    inputs = write(tmp_path / "inputs.jsonl", [*rows, {**rows[0], "question_id": THIRD}])
    gold_path = write(tmp_path / "gold.jsonl", [*gold, {**gold[0], "question_id": THIRD}])
    split = tmp_path / "split.json"
    split.write_text(json.dumps({"DEV": ["FXA"], "TEST": ["LOCKD"]}), encoding="utf-8")

    assert generate(["run", "--model", MOCK_MODEL, "--run-id", "template", "--limit", "1"], root=tmp_path) == 0
    digest = json.loads(capsys.readouterr().out)["manifest_hash"]
    manifest, _, records = load_frozen_run(run_path(tmp_path, "mock", DATASET_VERSION, "template"), expected_manifest_hash=digest)
    identity = {**manifest["identity"], "run_id": "smoke"}
    assigned = [{"question_id": r["question_id"], "input_hash": json_hash(r)} for r in read(inputs)]
    cache = RunCache(tmp_path, "mock", identity, assigned, mode="run")
    growth = "([FX_NET_REVENUE|2025] - [FX_NET_REVENUE|2024]) / [FX_NET_REVENUE|2024] * 100"
    replies = {"Q_FX_1": json.dumps({"answer": 25, "unit": "percent", "scale": None, "expression": growth, "explanation_vi": "Mock.",
                                     "evidence": [{"item_code": "FX_NET_REVENUE", "year": y} for y in (2024, 2025)]}),
               "Q_FX_2": "không phải JSON"}
    for item in assigned:
        reply = replies.get(item["question_id"])
        if reply is None:
            failed = {**records[0]["attempts"][0], "outcome": "backend_error", "error_class": "ModelCallError"}
            cache.write(item["question_id"], [failed])
            continue
        record = {**records[0], **item, "run_id": "smoke", "raw_output": reply, **parse_output(reply, finish_reason="stop")}
        key = candidate_key(record)
        cache.write(item["question_id"], record["attempts"], {**record, "cache_key": key, "candidate_id": key})
    cache.freeze()
    return f"{cache.path}={cache.manifest_hash}", inputs, gold_path, split


def pipeline(tmp_path, case, name, capsys):
    """Verifiers, judge, labels, E1 metrics and E4 from one frozen run. Offline, no model."""
    spec, inputs, gold, split = case
    out = tmp_path / name
    assert runner.main(["--run", spec, "--inputs", str(inputs), "--split-file", str(split), "--out", str(out)]) == 0
    judge = out.with_name(f"{name}-b1") / "mock" / "b1"
    pinned = f"{inputs}={sha256(inputs.read_bytes())}"
    assert judge_run.main(["run", "--mock", "--run", spec, "--inputs", pinned, "--split-file", str(split),
                           "--run-id", "b1", "--out-root", str(judge.parents[1])]) == 0
    assert judge_run.main(["freeze", "--run-dir", str(judge)]) == 0
    b1 = judge / "verifier_outputs.jsonl"
    assert judge_run.main(["export", "--run-dir", str(judge), "--run", spec, "--out", str(b1),
                           "--expected-manifest-hash", sha256((judge / "MANIFEST.json").read_bytes())]) == 0
    labels = tmp_path / f"{name}-labels.jsonl"
    assert auto_label.main(["--gold", str(gold), "--inputs", str(inputs), "--run", spec, "--out", str(labels),
                            "--labeler-version", "test"]) == 0
    outputs = [str(out / f"{v}.jsonl") for v in ("B0", "B2", "P1")] + [str(b1)]
    common = ["--run", spec, "--labels", str(labels), "--gold", str(gold), "--outputs", *outputs]
    assert metrics.main([*common, "--out-json", str(tmp_path / f"{name}-e1.json")]) == 0
    capsys.readouterr()
    assert e4.main(common + ["--out-json", str(tmp_path / f"{name}-e4.json"), "--out-md", str(tmp_path / f"{name}-e4.md")]) == 2
    assert "mock candidates" in capsys.readouterr().err and not (tmp_path / f"{name}-e4.json").exists()
    assert e4.main([*common, "--allow-mock", "--out-json", str(tmp_path / f"{name}-e4.json"),
                    "--out-md", str(tmp_path / f"{name}-e4.md")]) == 0
    return outputs


def test_pipeline_runs_offline_and_repeats(tmp_path, capsys, mock_case):
    outputs = pipeline(tmp_path, mock_case, "one", capsys)
    pipeline(tmp_path, mock_case, "two", capsys)
    first, second = (json.loads((tmp_path / f"{n}-e4.json").read_text(encoding="utf-8")) for n in ("one", "two"))
    assert first["mock"] is True and first["tables"] == second["tables"] and first["generator"] == second["generator"]
    main, unverified = first["tables"]["main"], first["tables"]["scope_unverified"]
    assert set(main) == {o.verifier_id for o in load_verifier_outputs(outputs)} == {"B0", "B1", "B2", "P1"}
    for verifier, by_model in main.items():  # Q_FX_1 is answered correctly, Q_FX_3 has no candidate
        assert by_model["ALL"]["N"] == 2 and by_model["ALL"]["outcomes"]["no_candidate"] == 1
        # P1 rejects: the invented item codes are not in its registry.
        shown = {"num": 0, "den": 2, "value": 0.0} if verifier == "P1" else {"num": 1, "den": 2, "value": 0.5}
        assert by_model["ALL"]["correct_accepted"] == shown
    assert main["P1"]["ALL"]["outcomes"]["correct_rejected"] == 1
    assert unverified["B0"]["ALL"]["outcomes"]["wrong_accepted"] == 1 and unverified["P1"]["ALL"]["accepted"]["num"] == 0
    assert first["generator"]["scope_unverified"]["ALL"]["parse_status"] == {"PARSE_ERROR": 1}
    assert "Dữ liệu mock" in (tmp_path / "one-e4.md").read_text(encoding="utf-8")


def test_a_run_must_be_pinned_and_complete(tmp_path, mock_case):
    path, _, digest = mock_case[0].rpartition("=")
    run = e4.load_run(f"{path}={digest}")
    assert len(run.assigned) == 3 and len(run.candidates) == 2 and run.source["manifest_hash"] == digest
    assert {k: run.source[k] for k in ("assigned", "backend_failed_inputs", "transport_exhausted_inputs")} == {
        "assigned": 3, "backend_failed_inputs": 1, "transport_exhausted_inputs": 0}
    with pytest.raises(ValueError, match="expects DIR"):
        e4.load_run(path)
    with pytest.raises(ValueError, match="manifest SHA-256"):
        e4.load_run(f"{path}=sha256:{'0' * 64}")


def test_manifest_counts_must_explain_every_missing_candidate(tmp_path, mock_case):
    """The no-candidate slots of E4 are the final failures of the manifest (D-07, point 4)."""
    frozen = Path(mock_case[0].rpartition("=")[0])  # read-only, so the edited manifests go to a copy
    path = tmp_path / "edited" / "MANIFEST.json"
    path.parent.mkdir()
    (path.parent / "candidates.jsonl").write_bytes((frozen / "candidates.jsonl").read_bytes())
    manifest = json.loads((frozen / "MANIFEST.json").read_text(encoding="utf-8"))
    for change in ({"backend_failed_inputs": 0}, {"responses": 3}, {"assigned": 2}):
        path.write_text(json.dumps({**manifest, "stats": {**manifest["stats"], **change}}), encoding="utf-8")
        with pytest.raises(ValueError, match="manifest counts"):
            e4.load_run(f"{path.parent}={sha256(path.read_bytes())}")
