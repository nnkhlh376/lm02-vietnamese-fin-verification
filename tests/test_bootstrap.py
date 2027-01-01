"""Paired bootstrap (src/eval/bootstrap.py, #34; GOLD_POLICY section 6, D-07 on #22).

Made-up candidates; every expected value below is computed by hand or by metrics.binary_metrics.
"""

import json
import random

import pytest

from src.eval import bootstrap as bs
from src.eval.io import Candidate, VerifierOutput
from src.eval.metrics import binary_metrics


def cand(cid, qid, model="m1", answer=1.0, status="OK", kind="natural"):
    return Candidate(cid, qid, model, "", answer, "percent", None, (), None, status, kind, None)


def label(cid, qid, verdict, eval_set="main"):
    return {"candidate_id": cid, "question_id": qid, "eval_set": eval_set, "gold_verdict": verdict}


def out(verifier, cid, qid, verdict):
    return VerifierOutput(verifier, cid, qid, None, verdict)


def meta_for(qids, company=lambda q: "C" + q[-1], level="FIXTURE_VERIFIED"):
    return {q: {"eval_set": "main", "company": company(q), "operation": "growth", "verification_level": level} for q in qids}


def world(n_questions=30, p1=None, b2=None, models=("m1", "m2"), seed=1):
    """Each question has one candidate per model; the label is random, verdicts come from rules."""
    rng = random.Random(seed)
    cands, labels, outputs, qids = {}, [], [], []
    for i in range(n_questions):
        qid = f"Q{i:03d}"
        qids.append(qid)
        for m in models:
            cid = f"{qid}_{m}"
            gold = "ACCEPT" if rng.random() < 0.4 else "REJECT"
            cands[cid] = cand(cid, qid, m)
            labels.append(label(cid, qid, gold))
            for v, rule in (("P1", p1), ("B2", b2)):
                outputs.append(out(v, cid, qid, rule(gold, rng) if rule else gold))
    return labels, cands, outputs, meta_for(qids)


def rows_of(labels, cands, outputs, meta, verifiers=("P1", "B2")):
    return bs.paired_rows(labels, cands, outputs, meta, list(verifiers), "main")


# ---------------------------------------------------------------- definitions


def test_point_values_equal_binary_metrics():
    labels, cands, outputs, meta = world(p1=lambda g, r: r.choice(bs.VERDICTS))
    rows = rows_of(labels, cands, outputs, meta)
    rep = bs.bootstrap(rows, ["P1", "B2"], [("P1", "B2")], n_boot=50)
    ref = binary_metrics([(r.label, r.verdicts["P1"]) for r in rows])
    for m in bs.METRICS:
        got = rep["verifiers"]["P1"][m]
        assert (got["num"], got["den"]) == (ref[m]["num"], ref[m]["den"])
        assert got["point"] == pytest.approx(ref[m]["value"])


def test_quantile_matches_linear_interpolation():
    assert bs.quantile([0.0, 10.0], 0.25) == 2.5
    assert bs.quantile([1.0, 2.0, 3.0, 4.0, 5.0], 0.5) == 3.0


def test_same_seed_same_result_and_seed_changes_it():
    labels, cands, outputs, meta = world(p1=lambda g, r: r.choice(bs.VERDICTS))
    rows = rows_of(labels, cands, outputs, meta)
    a = bs.bootstrap(rows, ["P1", "B2"], [("P1", "B2")], n_boot=200, seed=7)
    b = bs.bootstrap(rows, ["P1", "B2"], [("P1", "B2")], n_boot=200, seed=7)
    c = bs.bootstrap(rows, ["P1", "B2"], [("P1", "B2")], n_boot=200, seed=8)
    assert a == b
    assert a["differences"]["P1 - B2"]["FAR"]["ci"] != c["differences"]["P1 - B2"]["FAR"]["ci"]


def test_resample_draws_as_many_clusters_with_replacement():
    rng = random.Random(0)
    draw = bs.resample(list("abcde"), rng)
    assert len(draw) == 5 and set(draw) <= set("abcde")


def test_candidates_of_a_question_move_together():
    # one correct and one wrong candidate per question: every replicate keeps n_correct == n_wrong,
    # so FAR's and FRR's denominators stay equal (they would not under candidate resampling)
    cands, labels, outputs = {}, [], []
    for i in range(20):
        qid = f"Q{i:02d}"
        for m, gold in (("m1", "ACCEPT"), ("m2", "REJECT")):
            cid = f"{qid}_{m}"
            cands[cid] = cand(cid, qid, m)
            labels.append(label(cid, qid, gold))
            outputs += [out("P1", cid, qid, "ACCEPT"), out("B2", cid, qid, "ACCEPT")]
    rows = rows_of(labels, cands, outputs, meta_for([f"Q{i:02d}" for i in range(20)]))
    groups = {}
    for r in rows:
        groups.setdefault(r.question_id, []).append(r)
    rng = random.Random(3)
    for _ in range(100):
        drawn = bs.resample(sorted(groups), rng)
        vec = [0] * 6
        for k in drawn:
            for i, c in enumerate(bs._vector(groups[k], "P1")):
                vec[i] += c
        fr = bs.metric_fractions(vec)
        assert fr["FAR"][1] == fr["FRR"][1] == len(drawn)


# ---------------------------------------------------------------- differences and direction


def test_identical_verifiers_give_no_difference():
    labels, cands, outputs, meta = world()  # P1 and B2 both copy the label
    rows = rows_of(labels, cands, outputs, meta)
    rep = bs.bootstrap(rows, ["P1", "B2"], [("P1", "B2")], n_boot=100)
    d = rep["differences"]["P1 - B2"]["FAR"]
    assert d["point"] == 0 and d["ci"] == [0.0, 0.0]
    assert rep["far_direction"]["P1 - B2"] == bs.NO_DIFFERENCE


def test_clearly_lower_far_is_conclusive():
    # B2 accepts everything, P1 is right: FAR 0 vs 1
    labels, cands, outputs, meta = world(b2=lambda g, r: "ACCEPT")
    rep = bs.bootstrap(rows_of(labels, cands, outputs, meta), ["P1", "B2"], [("P1", "B2")], n_boot=200)
    d = rep["differences"]["P1 - B2"]["FAR"]
    assert d["point"] == -1.0 and d["ci"][1] < 0
    assert rep["far_direction"]["P1 - B2"] == bs.LOWER


def test_small_noisy_difference_is_inconclusive():
    labels, cands, outputs, meta = world(n_questions=10, p1=lambda g, r: "ACCEPT" if r.random() < 0.5 else g,
                                         b2=lambda g, r: "ACCEPT" if r.random() < 0.45 else g, seed=5)
    rep = bs.bootstrap(rows_of(labels, cands, outputs, meta), ["P1", "B2"], [("P1", "B2")], n_boot=500)
    assert rep["far_direction"]["P1 - B2"] == bs.INCONCLUSIVE


def test_undefined_metric_has_no_interval():
    cands = {"a": cand("a", "Q1"), "b": cand("b", "Q2")}
    labels = [label("a", "Q1", "ACCEPT"), label("b", "Q2", "ACCEPT")]  # no wrong candidate: FAR undefined
    outputs = [out(v, c, q, "ACCEPT") for v in ("P1", "B2") for c, q in (("a", "Q1"), ("b", "Q2"))]
    rep = bs.bootstrap(rows_of(labels, cands, outputs, meta_for(["Q1", "Q2"])), ["P1", "B2"], [("P1", "B2")], n_boot=50)
    far = rep["verifiers"]["P1"]["FAR"]
    assert far["point"] is None and far["ci"] is None and far["n_valid"] == 0
    assert rep["far_direction"]["P1 - B2"] == bs.UNDEFINED


@pytest.mark.parametrize("a, b, pa, pb, expected", [
    (bs.LOWER, bs.LOWER, -0.1, -0.2, "CONCLUDED_LOWER"),
    (bs.HIGHER, bs.HIGHER, 0.1, 0.2, "CONCLUDED_HIGHER"),
    (bs.LOWER, bs.INCONCLUSIVE, -0.1, -0.05, "NOT_CONCLUDED"),
    (bs.LOWER, bs.HIGHER, -0.1, 0.1, "DIRECTIONS_DIFFER"),
    (bs.INCONCLUSIVE, bs.INCONCLUSIVE, -0.1, 0.1, "DIRECTIONS_DIFFER"),  # opposite signs are always said
    (bs.NO_DIFFERENCE, bs.NO_DIFFERENCE, 0.0, 0.0, bs.NO_DIFFERENCE),
    (bs.NO_DIFFERENCE, bs.LOWER, 0.0, -0.1, "NOT_CONCLUDED"),
])
def test_rq2_direction_d07c(a, b, pa, pb, expected):
    def table(direction, far, cov):
        return {"differences": {"P1 - B2": {"FAR": {"point": far}, "coverage": {"point": cov}}},
                "far_direction": {"P1 - B2": direction}}
    r = bs.rq2_direction(table(a, pa, 0.05), table(b, pb, -0.02))["P1 - B2"]
    assert r["rq2"] == expected
    assert r["coverage_gap"] == {"all": 0.05, "numeric_only": -0.02}  # always reported


# ---------------------------------------------------------------- counted set


def test_missing_output_is_a_run_error():
    labels, cands, outputs, meta = world(n_questions=3)
    outputs = [o for o in outputs if not (o.verifier_id == "B2" and o.candidate_id == "Q001_m1")]
    with pytest.raises(ValueError, match="B2"):
        rows_of(labels, cands, outputs, meta)


def test_duplicate_output_is_rejected():
    labels, cands, outputs, meta = world(n_questions=2)
    with pytest.raises(ValueError, match="two outputs"):
        rows_of(labels, cands, outputs + [outputs[0]], meta)


def test_counted_set_is_the_one_of_metrics():
    labels, cands, outputs, meta = world(n_questions=4)
    cands["Q000_m1"] = cand("Q000_m1", "Q000", kind="mock")  # mock: left out
    labels[2]["gold_verdict"] = None  # REVIEW_REQUIRED: left out
    rows = rows_of(labels, cands, outputs, meta)
    assert {r.candidate_id for r in rows} == {lab["candidate_id"] for lab in labels} - {"Q000_m1", labels[2]["candidate_id"]}


def test_scope_unverified_rows_are_their_own_table():
    labels, cands, outputs, _ = world(n_questions=3)
    meta = meta_for(["Q000", "Q001", "Q002"], level="SOURCE_A_ONLY")
    assert rows_of(labels, cands, outputs, meta) == []
    assert len(bs.paired_rows(labels, cands, outputs, meta, ["P1", "B2"], "scope_unverified")) == 6


def test_numeric_only_drops_no_answer_candidates():
    labels, cands, outputs, meta = world(n_questions=4)
    cands["Q000_m1"] = cand("Q000_m1", "Q000", answer=None)  # structured abstention
    cands["Q001_m2"] = cand("Q001_m2", "Q001", status="PARSE_ERROR")
    rep = bs.run_all(labels, cands, outputs, meta, [("P1", "B2")], n_boot=20)
    main = rep["tables"]["main"]
    assert main["all"]["ALL"]["question_id"]["n_rows"] == 8
    assert main["numeric_only"]["ALL"]["question_id"]["n_rows"] == 6
    assert set(main["rq2"]) == {"P1 - B2"}


def test_company_cluster_is_flagged_when_few():
    labels, cands, outputs, meta = world(n_questions=12)  # companies C0..C9 from the last digit
    rows = rows_of(labels, cands, outputs, meta)
    rep = bs.bootstrap(rows, ["P1", "B2"], [("P1", "B2")], cluster="company", n_boot=20)
    assert rep["n_clusters"] == 10 and not rep["few_clusters"]
    meta4 = meta_for(list(meta), company=lambda q: "C" + str(int(q[1:]) % 4))
    rep4 = bs.bootstrap(rows_of(labels, cands, outputs, meta4), ["P1", "B2"], [("P1", "B2")], cluster="company", n_boot=20)
    assert rep4["n_clusters"] == 4 and rep4["few_clusters"]


def test_comparison_with_absent_verifier_is_skipped():
    labels, cands, outputs, meta = world(n_questions=3)
    rep = bs.run_all(labels, cands, outputs, meta, None, n_boot=10)  # default P1-B1, P1-B2; no B1 here
    assert rep["comparisons"] == ["P1 - B2"] and rep["skipped_comparisons"] == ["P1 - B1"]


# ---------------------------------------------------------------- CLI


def test_cli_writes_json_and_markdown(tmp_path):
    labels, cands, outputs, meta = world(n_questions=6, b2=lambda g, r: "ACCEPT")
    gold = [{"question_id": q, "company": m["company"], "operation": "growth", "verification_level": m["verification_level"]}
            for q, m in meta.items()]
    cand_recs = [{"schema_version": "candidate/1.0", "candidate_id": c.candidate_id, "question_id": c.question_id,
                  "model_id": c.model_id, "candidate_kind": "natural", "parse_status": "OK", "raw_output": "{}",
                  "parsed_answer": 1.0, "claimed_unit": "percent", "claimed_scale": None, "evidence_refs": [],
                  "program": None} for c in cands.values()]
    files = {"gold.jsonl": gold, "labels.jsonl": labels, "cands.jsonl": cand_recs}
    for v in ("P1", "B2"):
        files[f"{v}.jsonl"] = [{"verifier_id": v, "candidate_id": o.candidate_id, "question_id": o.question_id,
                                "verdict": o.verdict} for o in outputs if o.verifier_id == v]
    for name, recs in files.items():
        (tmp_path / name).write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    p = lambda n: str(tmp_path / n)
    assert bs.main(["--labels", p("labels.jsonl"), "--gold", p("gold.jsonl"), "--candidates", p("cands.jsonl"),
                    "--outputs", p("P1.jsonl"), p("B2.jsonl"), "--compare", "P1:B2", "--n-boot", "50",
                    "--out-json", p("bs.json"), "--out-md", p("bs.md")]) == 0
    rep = json.loads((tmp_path / "bs.json").read_text(encoding="utf-8"))
    assert rep["tables"]["main"]["rq2"]["P1 - B2"]["rq2"] == "CONCLUDED_LOWER"
    assert "P1 - B2 (quy tắc cùng chiều D-07 c): kết luận" in (tmp_path / "bs.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------- review of #97


@pytest.mark.parametrize("ci, expected", [
    ([-0.3, 0.0], bs.INCONCLUSIVE),  # an endpoint at exactly 0 is not conclusive
    ([0.0, 0.2], bs.INCONCLUSIVE),
    ([-0.3, -0.01], bs.LOWER),
    ([0.01, 0.2], bs.HIGHER),
])
def test_interval_touching_zero_is_inconclusive(ci, expected):
    point = (ci[0] + ci[1]) / 2
    assert bs.far_direction({"point": point, "ci": ci}) == expected


def test_company_cluster_is_always_marked_secondary():
    labels, cands, outputs, meta = world(n_questions=12)  # 10 companies: not "few", still secondary
    rep = bs.run_all(labels, cands, outputs, meta, [("P1", "B2")], n_boot=20)
    by_cluster = rep["tables"]["main"]["all"]["ALL"]
    assert by_cluster["company"]["secondary"] and not by_cluster["company"]["few_clusters"]
    assert not by_cluster["question_id"]["secondary"]
    md = bs.to_markdown(rep)
    assert "10 cụm (phân tích phụ, độ nhạy theo doanh nghiệp)" in md
    assert "cụm (ít cụm)" not in md


def test_intervals_on_fewer_than_b_replicates_are_listed():
    # one wrong candidate among 12 questions: many replicates draw no wrong candidate, FAR has no value there
    cands, labels, outputs = {}, [], []
    for i in range(12):
        qid, cid = f"Q{i:03d}", f"Q{i:03d}_m1"
        cands[cid] = cand(cid, qid)
        labels.append(label(cid, qid, "REJECT" if i == 0 else "ACCEPT"))
        outputs += [out("P1", cid, qid, "REJECT"), out("B2", cid, qid, "ACCEPT")]
    rows = rows_of(labels, cands, outputs, meta_for([f"Q{i:03d}" for i in range(12)]))
    rep = bs.bootstrap(rows, ["P1", "B2"], [("P1", "B2")], n_boot=200)
    n = rep["verifiers"]["P1"]["FAR"]["n_valid"]
    assert 0 < n < 200
    assert f"P1 FAR {n}/200" in bs._short_intervals(rep)
    assert all("coverage" not in s for s in bs._short_intervals(rep))  # N never 0: always B replicates
