"""E4: end-to-end question answering, counted per question (plan v7 section 5.2, #35).

E1 asks how good a verifier is on the candidates it saw (``src.eval.metrics``). E4 asks what a
user gets: the generator is asked every assigned question once, the verifier decides whether
the answer is shown. Unit: one question for one generator. N is the number of assigned
questions, read from the frozen manifest, so it is the same for every verifier.

Each question falls in exactly one outcome, and the outcomes add up to N:

  <label>_<verdict>  label: correct (ACCEPT), wrong (REJECT), unsupported (ABSTAIN, U set only:
                     the table lacks the evidence); verdict: accepted, rejected, abstained
  review_required    the label is still open (GOLD_POLICY section 4)
  no_candidate       every call failed, so there is no answer to accept (D-07, point 4); the
                     question stays in N

Rates, all over N:

  correct_accepted   the end-to-end accuracy: the user is shown a correct answer
  incorrect_accepted the user is shown a wrong or unsupported answer
  accepted           the sum of both (a label still open is in neither)

"generator" holds what does not depend on the verifier: the parse statuses, the answer forms
(``io.answer_form``, as in ``candidate_counts`` of E1), how often the generator abstained by
itself (D-07, point 7), and the share of correct answers before verification. That share is
null for U: no U label is ACCEPT, so it could only be 0. Main, scope-unverified (SOURCE_A_ONLY) and U questions
stay apart as in the other tables, and "ALL" adds the question counts of all generators.

The evaluation stops when a candidate has no label, a verifier misses a candidate, or two runs
of one generator answer the same question: a silent gap would change the outcome of a question.

CLI (offline, writes the same bytes for the same files):
  python -m src.eval.e4 --run <run dir>=<manifest hash> [--run ...] \\
      --labels data/labels/<labels>.jsonl --outputs <B0.jsonl> <B2.jsonl> <P1.jsonl> ... \\
      --gold <qa_gold.jsonl> [--u-stress <u_stress.jsonl>] \\
      --out-json outputs/e4.json --out-md outputs/e4.md
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from src.eval.io import (
    ANSWER_FORMS,
    Candidate,
    VerifierOutput,
    _sha256,
    answer_form,
    load_frozen_run,
    load_question_meta,
    load_verifier_outputs,
    read_jsonl,
)
from src.eval.metrics import ALL_MODELS, UNVERIFIED_LEVEL, _fmt, ratio

LABELS = {"ACCEPT": "correct", "REJECT": "wrong", "ABSTAIN": "unsupported"}
VERDICTS = {"ACCEPT": "accepted", "REJECT": "rejected", "ABSTAIN": "abstained"}
TABLES = ("main", "scope_unverified", "U")
OUTCOMES = {  # the main set never carries ABSTAIN, the U set never ACCEPT (label_schema.json)
    table: [f"{label}_{verdict}" for label in labels for verdict in VERDICTS.values()] + ["review_required", "no_candidate"]
    for table, labels in (("main", ("correct", "wrong")), ("scope_unverified", ("correct", "wrong")),
                          ("U", ("wrong", "unsupported")))
}


@dataclass(frozen=True)
class Run:
    """One complete frozen generator run: the assigned questions and the candidates they got."""

    model_id: str
    assigned: tuple[str, ...]
    candidates: Mapping[str, Candidate]  # question_id -> candidate; a question without one is absent
    source: Mapping[str, str | int]


def load_run(spec: str) -> Run:
    """'DIR=MANIFEST_HASH' -> the run, with its assigned questions (fixed when the run started)."""
    run_dir, sep, digest = spec.rpartition("=")
    if not sep or not run_dir:
        raise ValueError(f"--run expects DIR=MANIFEST_HASH, got {spec!r}")
    blob = (Path(run_dir) / "MANIFEST.json").read_bytes()
    cands = load_frozen_run(run_dir, digest)  # checks the hash and the stop reason
    manifest = json.loads(blob.decode("utf-8"))
    if digest.strip().removeprefix("sha256:") != _sha256(blob).removeprefix("sha256:"):
        raise ValueError(f"{run_dir}: the manifest changed while it was read")
    if manifest["stats"]["unattempted"]:
        raise ValueError(f"{run_dir}: {manifest['stats']['unattempted']} assigned questions were never sent")
    identity = manifest["identity"]
    assigned = tuple(item["question_id"] for item in manifest["assigned_inputs"])
    by_question = {c.question_id: c for c in cands}
    if len(set(assigned)) != len(assigned) or len(by_question) != len(cands) or not set(by_question) <= set(assigned):
        raise ValueError(f"{run_dir}: candidates and assigned questions do not match one to one")
    if any(c.model_id != identity["model_id"] for c in cands):
        raise ValueError(f"{run_dir}: a candidate names another model than the manifest")
    # D-07, point 4: every assigned question without a candidate is a counted final failure.
    stats = manifest["stats"]
    failed = {name: stats[name] for name in ("backend_failed_inputs", "transport_exhausted_inputs")}
    if (stats["assigned"], stats["responses"]) != (len(assigned), len(cands)) or sum(failed.values()) != len(assigned) - len(cands):
        raise ValueError(f"{run_dir}: the manifest counts do not match its assigned questions and candidates")
    return Run(identity["model_id"], assigned, by_question, {
        "run_id": identity["run_id"], "dataset_version": identity["dataset_version"], "model_id": identity["model_id"],
        "namespace": manifest["namespace"], "manifest_hash": _sha256(blob), "assigned": len(assigned), **failed,
    })


def _table_of(question_id: str, meta: Mapping[str, Mapping]) -> str:
    if question_id not in meta:
        raise ValueError(f"{question_id}: the gold files do not contain this assigned question")
    if meta[question_id]["eval_set"] == "U":
        return "U"
    return "scope_unverified" if meta[question_id]["verification_level"] == UNVERIFIED_LEVEL else "main"


def _outcome(table: str, cand: Candidate | None, label: Mapping | None, out: VerifierOutput | None) -> str:
    if cand is None:
        return "no_candidate"
    if label["gold_verdict"] is None:
        return "review_required"
    outcome = f"{LABELS[label['gold_verdict']]}_{VERDICTS[out.verdict]}"
    if outcome not in OUTCOMES[table]:
        raise ValueError(f"{cand.candidate_id}: label {label['gold_verdict']} is not allowed in the {table} table")
    return outcome


def _summary(table: str, rows: Sequence[tuple[str, bool]]) -> dict:
    """rows: (outcome, operational failure) of one verifier and generator, one per assigned question."""
    counts = Counter(outcome for outcome, _ in rows)
    n = len(rows)
    correct = counts["correct_accepted"]
    incorrect = counts["wrong_accepted"] + counts["unsupported_accepted"]
    return {
        "N": n,
        "outcomes": {name: counts[name] for name in OUTCOMES[table]},
        "correct_accepted": ratio(correct, n),
        "incorrect_accepted": ratio(incorrect, n),
        "accepted": ratio(correct + incorrect, n),
        "operational_failures": sum(failed for _, failed in rows),  # already inside "*_abstained" (D-09)
    }


def _generator(table: str, rows: Sequence[tuple[Candidate | None, Mapping | None]]) -> dict:
    correct = sum(label is not None and label["gold_verdict"] == "ACCEPT" for _, label in rows)
    forms = Counter(answer_form(c) for c, _ in rows if c)
    return {
        "N": len(rows),
        "correct": None if table == "U" else ratio(correct, len(rows)),
        "self_abstained": ratio(forms["structured_abstention"], len(rows)),
        "answer_forms": {form: forms[form] for form in ANSWER_FORMS},
        "parse_status": dict(sorted(Counter(c.parse_status if c else "NO_CANDIDATE" for c, _ in rows).items())),
    }


def evaluate(runs: Sequence[Run], labels: Iterable[Mapping], outputs: Iterable[VerifierOutput],
             meta: Mapping[str, Mapping], *, allow_mock: bool = False) -> dict:
    labels = list(labels)
    label_of = {lab["candidate_id"]: lab for lab in labels}
    if len(label_of) != len(labels):
        raise ValueError("a candidate has two labels")
    verdicts: dict[str, dict[str, VerifierOutput]] = {}
    for out in outputs:
        verdicts.setdefault(out.verifier_id, {})[out.candidate_id] = out
    if not verdicts:
        raise ValueError("no verifier outputs")

    questions: list[tuple[str, str, Candidate | None]] = []  # (table, model, candidate)
    seen: set[tuple[str, str]] = set()
    for run in runs:
        for qid in run.assigned:
            if (run.model_id, qid) in seen:
                raise ValueError(f"{qid}: {run.model_id} was asked this question in two runs; E4 counts each question once")
            seen.add((run.model_id, qid))
            questions.append((_table_of(qid, meta), run.model_id, run.candidates.get(qid)))

    cands = [c for _, _, c in questions if c is not None]
    if not allow_mock and any(c.kind != "natural" for c in cands):
        raise ValueError("mock candidates never enter a result; --allow-mock is for pipeline tests")
    for cand in cands:
        lab = label_of.get(cand.candidate_id)
        if lab is None or lab["question_id"] != cand.question_id:
            raise ValueError(f"{cand.candidate_id}: no label for this candidate and question")
        if (lab["eval_set"] == "U") != (meta[cand.question_id]["eval_set"] == "U"):
            raise ValueError(f"{cand.candidate_id}: the label and the gold file disagree on the evaluation set")
    known = {c.candidate_id for c in cands}
    for verifier, by_candidate in verdicts.items():
        missing, extra = known - by_candidate.keys(), by_candidate.keys() - known
        if missing or extra:
            raise ValueError(f"{verifier}: {len(missing)} candidates have no output, {len(extra)} outputs belong to no given "
                             "run; give all runs the verifiers read, and only those")
        for cand in cands:
            out = by_candidate[cand.candidate_id]
            if out.question_id != cand.question_id or (
                    out.candidate_cache_key and cand.cache_key and out.candidate_cache_key != cand.cache_key):
                raise ValueError(f"{verifier}: the output of {cand.candidate_id} was made for another candidate")

    report: dict = {"generator": {}, "tables": {table: {} for table in TABLES}}
    models = sorted({run.model_id for run in runs})
    for table in TABLES:
        for model in [*models, ALL_MODELS]:
            own = [c for t, m, c in questions if t == table and model in (m, ALL_MODELS)]
            if not own:
                continue
            pairs = [(c, label_of[c.candidate_id] if c else None) for c in own]
            report["generator"].setdefault(table, {})[model] = _generator(table, pairs)
            for verifier in sorted(verdicts):
                rows = []
                for cand, lab in pairs:
                    out = verdicts[verifier][cand.candidate_id] if cand else None
                    rows.append((_outcome(table, cand, lab, out), bool(out and out.operational_failure)))
                report["tables"][table].setdefault(verifier, {})[model] = _summary(table, rows)
    return report


TITLES = {"main": "Tập chính", "scope_unverified": "Scope chưa xác minh (SOURCE_A_ONLY)", "U": "Tập U (thiếu bằng chứng)"}
COLUMNS = {
    "correct_accepted": "Đúng, nhận", "correct_rejected": "Đúng, từ chối", "correct_abstained": "Đúng, ABSTAIN",
    "wrong_accepted": "Sai, nhận", "wrong_rejected": "Sai, từ chối", "wrong_abstained": "Sai, ABSTAIN",
    "unsupported_accepted": "Thiếu bằng chứng, nhận", "unsupported_rejected": "Thiếu bằng chứng, từ chối",
    "unsupported_abstained": "Thiếu bằng chứng, ABSTAIN",
    "review_required": "Chờ audit", "no_candidate": "Không có candidate",
}


def _row(cells: Iterable[object]) -> str:
    return "| " + " | ".join(str(cell) for cell in cells) + " |"


def to_markdown(report: dict) -> str:
    lines = ["# E4: hỏi đáp đầu cuối, tính theo câu hỏi", "",
             "Mỗi câu hỏi được giao của mỗi model tính đúng một lần; các cột đếm cộng lại bằng N.", ""]
    if report.get("mock"):
        lines += ["**Dữ liệu mock: chỉ để kiểm pipeline, không phải kết quả.**", ""]
    for table in TABLES:
        if table not in report["generator"]:
            continue
        lines += [f"## {TITLES[table]}", "",
                  _row(["Model", "N", "Đúng trước khi kiểm", "Generator tự abstain", "Trạng thái parse"]), _row(["---"] * 5)]
        for model, g in report["generator"][table].items():
            status = ", ".join(f"{name} {count}" for name, count in g["parse_status"].items())
            correct = "—" if g["correct"] is None else _fmt(g["correct"])
            lines.append(_row([model, g["N"], correct, _fmt(g["self_abstained"]), status]))
        header = ["Verifier", "Model", "N", "Đúng và được nhận / N", "Không đúng mà được nhận / N",
                  *(COLUMNS[name] for name in OUTCOMES[table]), "Lỗi vận hành (trong ABSTAIN)"]
        lines += ["", _row(header), _row(["---"] * len(header))]
        for verifier, by_model in report["tables"][table].items():
            for model, m in by_model.items():
                lines.append(_row([verifier, model, m["N"], _fmt(m["correct_accepted"]), _fmt(m["incorrect_accepted"]),
                                   *m["outcomes"].values(), m["operational_failures"]]))
        lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="E4: end-to-end QA per question, from frozen files only.")
    ap.add_argument("--run", action="append", required=True, metavar="DIR=MANIFEST_HASH",
                    help="complete frozen generator run (repeatable)")
    ap.add_argument("--labels", required=True)
    ap.add_argument("--outputs", nargs="+", required=True, help="verifier_output JSONL files")
    ap.add_argument("--gold", required=True, help="qa_gold.jsonl (question set and verification_level)")
    ap.add_argument("--u-stress")
    ap.add_argument("--allow-mock", action="store_true", help="pipeline tests only; the report says so")
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-md", required=True)
    args = ap.parse_args(argv)
    try:
        runs = [load_run(spec) for spec in args.run]
        report = evaluate(runs, read_jsonl(args.labels), load_verifier_outputs(args.outputs),
                          load_question_meta(args.gold, args.u_stress), allow_mock=args.allow_mock)
        report["sources"] = {
            "runs": [dict(run.source) for run in runs],
            "files": {role: _sha256(Path(path).read_bytes()) for role, path in (
                ("labels", args.labels), ("gold", args.gold), ("u_stress", args.u_stress),
                *((f"outputs[{i}]", path) for i, path in enumerate(args.outputs))) if path},
        }
        if args.allow_mock:
            report["mock"] = True
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for path, text in ((args.out_json, json.dumps(report, indent=2, ensure_ascii=False) + "\n"),
                       (args.out_md, to_markdown(report))):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(text.encode("utf-8"))
    print(json.dumps({"out_json": args.out_json, "out_md": args.out_md}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
