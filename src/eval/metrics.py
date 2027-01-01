"""Verifier metrics against labels (GOLD_POLICY v0.7 section 6; D-07 scoring in 6.1).

Unit: candidate. Counted set N: natural (not mock) candidates of eval_set main whose label
is ACCEPT ("correct") or REJECT ("wrong"). REVIEW_REQUIRED labels are left out and counted.

  FAR                 wrong accepted / wrong
  FRR                 correct rejected / correct
  Accepted Precision  correct accepted / ACCEPT
  Coverage            ACCEPT / N
  ABSTAIN rate        ABSTAIN / N, also on the correct and the wrong subsets

A verifier ABSTAIN stays in every denominator. A zero denominator gives "undefined"; every
metric carries its numerator and denominator.

Questions on SOURCE_A_ONLY tables (scope UNKNOWN) go to a separate "scope_unverified" table,
never into the main one. The U set gets a 3-class confusion matrix and macro-F1.
Each table is reported per verifier_id x model_id and pooled over models ("ALL").

D-07 (scoring, decided on #22):
  * candidates with no numeric answer (parse failure, structured abstention, null or infinite
    answer) stay in N with the label REJECT NO_ANSWER;
  * "numeric_only" repeats every table on the candidates with a numeric answer
    (``io.has_numeric_answer``, the labeler's own rule): a registered secondary table;
  * "candidate_counts" gives, next to N, the answer forms and parse statuses of the counted
    candidates per table and model; "no_answer_verdicts" how each verifier judged the
    NO_ANSWER candidates (B1 is not bound to reject them);
  * every verifier present must have an output for every natural, decided label: a missing
    output is a run error, never a reason to drop the candidate.
Calls that produced no candidate are not counted here yet (D-07 point 4, question (d) on #22).

B1 operational failures (verifier_output/1.1, D-09: an invalid reply or no reply) are ABSTAIN
in every table above and are counted again, on their own, in "operational_failures". The
"sensitivity_operational_as_incorrect" block is NOT a main result: its definition awaits team
approval. Reports without 1.1 outputs have neither block.

CLI:
  python -m src.eval.metrics --labels data/labels/labels_pilot.jsonl \
      --candidates <candidates.jsonl> --outputs <b2.jsonl> [<p1.jsonl> ...] \
      --gold data/gold/qa_gold.jsonl [--u-stress data/gold/u_stress.jsonl] [--with-b0] \
      --out-json outputs/metrics_pilot.json --out-md outputs/metrics_pilot.md
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from src.eval.io import (
    ANSWER_FORMS,
    Candidate,
    VerifierOutput,
    answer_form,
    collect_candidates,
    has_numeric_answer,
    load_question_meta,
    load_verifier_outputs,
    read_jsonl,
)

VERDICTS = ("ACCEPT", "REJECT", "ABSTAIN")
UNVERIFIED_LEVEL = "SOURCE_A_ONLY"
ALL_MODELS = "ALL"


def ratio(num: int, den: int) -> dict:
    return {"num": num, "den": den, "value": (num / den) if den else "undefined"}


def binary_metrics(pairs) -> dict:
    """pairs: iterable of (label_verdict in ACCEPT/REJECT, verifier_verdict)."""
    c = Counter(pairs)
    correct = sum(v for (g, _), v in c.items() if g == "ACCEPT")
    wrong = sum(v for (g, _), v in c.items() if g == "REJECT")
    n = correct + wrong
    accepted = c[("ACCEPT", "ACCEPT")] + c[("REJECT", "ACCEPT")]
    abstained = c[("ACCEPT", "ABSTAIN")] + c[("REJECT", "ABSTAIN")]
    return {
        "N": n,
        "n_correct": correct,
        "n_wrong": wrong,
        "FAR": ratio(c[("REJECT", "ACCEPT")], wrong),
        "FRR": ratio(c[("ACCEPT", "REJECT")], correct),
        "accepted_precision": ratio(c[("ACCEPT", "ACCEPT")], accepted),
        "coverage": ratio(accepted, n),
        "abstain_rate": ratio(abstained, n),
        "abstain_rate_correct": ratio(c[("ACCEPT", "ABSTAIN")], correct),
        "abstain_rate_wrong": ratio(c[("REJECT", "ABSTAIN")], wrong),
        "counts": {f"{g}->{v}": c[(g, v)] for g in ("ACCEPT", "REJECT") for v in VERDICTS},
    }


def u_metrics(pairs) -> dict:
    """3-class confusion and macro-F1 over classes present in labels or predictions."""
    c = Counter(pairs)
    classes = [k for k in VERDICTS if any(g == k or p == k for g, p in c)]
    per_class = {}
    for k in classes:
        tp = c[(k, k)]
        fp = sum(v for (g, p), v in c.items() if p == k and g != k)
        fn = sum(v for (g, p), v in c.items() if g == k and p != k)
        f1 = (2 * tp / (2 * tp + fp + fn)) if (2 * tp + fp + fn) else "undefined"
        per_class[k] = {"tp": tp, "fp": fp, "fn": fn, "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn), "f1": f1}
    f1s = [v["f1"] for v in per_class.values() if v["f1"] != "undefined"]
    return {
        "N": sum(c.values()),
        "confusion": {g: {p: c[(g, p)] for p in VERDICTS} for g in VERDICTS},
        "per_class": per_class,
        "macro_f1": (sum(f1s) / len(f1s)) if f1s else "undefined",
    }


SENSITIVITY_STATUS = "SECONDARY"  # approved in the review of #86; never replaces a primary metric
SENSITIVITY_DEFINITION = (
    "Operational failures counted as incorrect. Main tables: a failure on a wrong candidate is a false accept, on a "
    "correct candidate a false reject. U: a failure on an ABSTAIN label is a miss instead of a hit; a failure on "
    "another label is already an error."
)


def operational_counts(rows) -> dict:
    """rows: (label verdict, VerifierOutput) of one verifier and model."""
    failed = [(label, out.reply_status) for label, out in rows if out.operational_failure]
    no_reply = sum(status == "NO_REPLY" for _, status in failed)
    return {
        "rate": ratio(len(failed), len(rows)),
        "invalid_reply": len(failed) - no_reply,
        "no_reply": no_reply,
        "by_status": dict(Counter(status for _, status in failed)),
        "by_label": dict(Counter(label for label, _ in failed)),
    }


def operational_sensitivity(rows, *, u_set: bool) -> dict:
    """The failure-sensitive metrics with operational failures counted as incorrect."""
    pairs = [(label, out.verdict) for label, out in rows]
    failed = Counter(label for label, out in rows if out.operational_failure)
    if not u_set:
        m = binary_metrics(pairs)
        return {"FAR": ratio(m["FAR"]["num"] + failed["REJECT"], m["FAR"]["den"]),
                "FRR": ratio(m["FRR"]["num"] + failed["ACCEPT"], m["FRR"]["den"])}
    m = u_metrics(pairs)
    f1s = {k: v["f1"] for k, v in m["per_class"].items()}
    if failed["ABSTAIN"]:
        c = m["per_class"]["ABSTAIN"]
        tp, fn = c["tp"] - failed["ABSTAIN"], c["fn"] + failed["ABSTAIN"]
        f1s["ABSTAIN"] = 2 * tp / (2 * tp + c["fp"] + fn)
    defined = [f1 for f1 in f1s.values() if f1 != "undefined"]
    return {"macro_f1": (sum(defined) / len(defined)) if defined else "undefined",
            "hits_removed": failed["ABSTAIN"]}


def b0_outputs(cands) -> list[VerifierOutput]:
    """B0: accept every candidate."""
    return [VerifierOutput("B0", c.candidate_id, c.question_id, c.cache_key, "ACCEPT") for c in cands]


def _by_table(tracked, measure) -> dict:
    tables: dict = {"main": {}, "scope_unverified": {}, "U": {}}
    for (table, verifier, model), rows in sorted(tracked.items(), key=lambda item: item[0]):
        tables[table].setdefault(verifier, {})[model] = measure(table, rows)
    return tables


def _operational_report(outputs, tracked) -> dict:
    """Every failure is either in a table or in ``excluded_outputs``; the totals show both."""
    totals = {}
    for verifier in sorted({o.verifier_id for o in outputs if o.reply_status is not None}):
        own = [o for o in outputs if o.verifier_id == verifier]
        counted = sum(out.operational_failure for (_, v, model), rows in tracked.items()
                      if v == verifier and model == ALL_MODELS for _, out in rows)
        failed = sum(o.operational_failure for o in own)
        totals[verifier] = {"outputs": len(own), "failures": failed, "failures_in_tables": counted,
                            "failures_excluded": failed - counted}
    return {"totals": totals, "tables": _by_table(tracked, lambda _, rows: operational_counts(rows))}


def classify_output(out: VerifierOutput, lab: dict | None, cand: Candidate | None, meta: dict) -> tuple[str | None, str | None]:
    """(table, None) for an output that is counted, or (None, why it is left out).

    The one rule for the counted set N, shared by ``evaluate`` and ``src.eval.bootstrap``."""
    if lab is None or cand is None:
        return None, "no_label_or_candidate"
    if out.question_id != cand.question_id or lab["question_id"] != cand.question_id:
        return None, "question_id_mismatch"
    if out.candidate_cache_key and cand.cache_key and out.candidate_cache_key != cand.cache_key:
        return None, "cache_key_mismatch"
    if cand.kind != "natural":
        return None, "mock"
    if lab["gold_verdict"] is None:
        return None, "review_required"
    q = meta.get(cand.question_id)
    if q is None:
        return None, "no_question_meta"
    if lab["eval_set"] == "U":
        table = "U"
    elif q["verification_level"] == UNVERIFIED_LEVEL:
        table = "scope_unverified"
    else:
        table = "main"
    if table != "U" and lab["gold_verdict"] not in ("ACCEPT", "REJECT"):
        return None, "bad_main_label"
    return table, None


def _counted_candidates(labels: list[dict], cands: dict[str, Candidate], meta: dict) -> list[tuple[str, Candidate]]:
    """(table, candidate) of every label in a table, whatever the verifiers: the set N itself."""
    out = []
    for lab in labels:
        cand = cands.get(lab["candidate_id"])
        probe = VerifierOutput("_", lab["candidate_id"], lab["question_id"], cand.cache_key if cand else None, "ACCEPT")
        table, _ = classify_output(probe, lab, cand, meta)
        if table is not None:
            out.append((table, cand))
    return out


def candidate_counts(counted: list[tuple[str, Candidate]]) -> dict:
    """D-07 point 3: answer forms and parse statuses of the counted candidates, next to N."""
    groups: dict[tuple, list[Candidate]] = defaultdict(list)
    for table, cand in counted:
        groups[(table, cand.model_id)].append(cand)
        groups[(table, ALL_MODELS)].append(cand)
    tables: dict = {"main": {}, "scope_unverified": {}, "U": {}}
    for (table, model), group in sorted(groups.items()):
        forms = Counter(answer_form(c) for c in group)
        tables[table][model] = {
            "N": len(group),
            "numeric_answer": forms["numeric_answer"],
            "no_numeric_answer": len(group) - forms["numeric_answer"],
            "answer_forms": {f: forms[f] for f in ANSWER_FORMS},
            "parse_status": dict(sorted(Counter(c.parse_status for c in group).items())),
        }
    return tables


def _metric_tables(groups) -> dict:
    tables: dict = {"main": {}, "scope_unverified": {}, "U": {}}
    for (table, verifier, model), pairs in sorted(groups.items()):
        tables[table].setdefault(verifier, {})[model] = u_metrics(pairs) if table == "U" else binary_metrics(pairs)
    return tables


def evaluate(labels: list[dict], cands: dict[str, Candidate], outputs: list[VerifierOutput], meta: dict) -> dict:
    lab_by_id = {lab["candidate_id"]: lab for lab in labels}
    excluded = Counter()
    groups: dict[tuple, list] = defaultdict(list)  # (table, verifier, model) -> pairs
    numeric: dict[tuple, list] = defaultdict(list)  # same keys, candidates with a numeric answer only
    no_answer: dict[tuple, Counter] = defaultdict(Counter)  # same keys, verdicts on NO_ANSWER candidates
    tracked: dict[tuple, list] = defaultdict(list)  # same keys, outputs whose format records failures

    for out in outputs:
        lab = lab_by_id.get(out.candidate_id)
        cand = cands.get(out.candidate_id)
        table, why = classify_output(out, lab, cand, meta)
        if table is None:
            excluded[why] += 1
            continue
        pair = (lab["gold_verdict"], out.verdict)
        keys = [(table, out.verifier_id, cand.model_id), (table, out.verifier_id, ALL_MODELS)]
        for key in keys:
            groups[key].append(pair)
            if has_numeric_answer(cand):
                numeric[key].append(pair)
            else:
                no_answer[key][out.verdict] += 1
            if out.reply_status is not None:
                tracked[key].append((lab["gold_verdict"], out))

    # D-07 point 5: every natural, decided label must have an output from every verifier present
    verifiers = sorted({o.verifier_id for o in outputs})
    seen = {(o.verifier_id, o.candidate_id) for o in outputs}
    missing = Counter()
    for lab in labels:
        cand = cands.get(lab["candidate_id"])
        if cand is None or cand.kind != "natural" or lab["gold_verdict"] is None:
            continue
        for v in verifiers:
            if (v, lab["candidate_id"]) not in seen:
                missing[v] += 1
    if missing["B1"]:
        # Failures used to be left out here, which shrank B1's denominators (D-09).
        raise ValueError(f"B1 has no output for {missing['B1']} labelled candidates; export every B1 run as "
                         "verifier_output/1.1 and evaluate only the candidates it was assigned")
    if missing:
        raise ValueError(f"verifiers without an output for some labelled candidates {dict(sorted(missing.items()))}: "
                         "every verifier must have an output for every candidate (D-07 point 5); a missing output "
                         "is a run error, not a reason to leave the candidate out")

    report = {"tables": _metric_tables(groups), "numeric_only": _metric_tables(numeric),
              "candidate_counts": candidate_counts(_counted_candidates(labels, cands, meta)),
              "no_answer_verdicts": {table: {} for table in ("main", "scope_unverified", "U")},
              # kept for a stable schema: a missing output now stops the evaluation above (D-07 point 5)
              "excluded_outputs": dict(excluded), "missing_outputs": {}}
    for (table, verifier, model), verdicts in sorted(no_answer.items()):
        report["no_answer_verdicts"][table].setdefault(verifier, {})[model] = {v: verdicts[v] for v in VERDICTS}
    if any(o.reply_status is not None for o in outputs):
        report["operational_failures"] = _operational_report(outputs, tracked)
        report["sensitivity_operational_as_incorrect"] = {
            "status": SENSITIVITY_STATUS, "definition": SENSITIVITY_DEFINITION,
            "tables": _by_table(tracked, lambda table, rows: operational_sensitivity(rows, u_set=table == "U")),
        }
    report["label_counts"] = dict(Counter(
        f"{lab['eval_set']}:{lab['gold_verdict'] or 'REVIEW_REQUIRED'}" for lab in labels
    ))
    return report


def _fmt(m: dict) -> str:
    v = m["value"]
    return f"undefined ({m['num']}/{m['den']})" if v == "undefined" else f"{v:.3f} ({m['num']}/{m['den']})"


def _operational_markdown(report: dict) -> list[str]:
    lines = ["## Lỗi vận hành của verifier", "",
             "Reply không hợp lệ hoặc không có reply. Các bảng trên đã tính chúng là ABSTAIN.", ""]
    for verifier, t in report["operational_failures"]["totals"].items():
        lines.append(f"- {verifier}: {t['failures']}/{t['outputs']} output; {t['failures_in_tables']} nằm trong bảng, "
                     f"{t['failures_excluded']} thuộc output bị loại")
    lines += ["", "| Bảng | Verifier | Model | Lỗi vận hành | Reply không hợp lệ | Không có reply | Theo nhãn |",
              "|---|---|---|---|---|---|---|"]
    for table, rows in report["operational_failures"]["tables"].items():
        for verifier, by_model in rows.items():
            for model, m in by_model.items():
                lines.append(f"| {table} | {verifier} | {model} | {_fmt(m['rate'])} | {m['invalid_reply']} | "
                             f"{m['no_reply']} | {m['by_label']} |")
    lines += ["", "## Độ nhạy: tính lỗi vận hành là sai (kết quả phụ, không thay số chính)", "",
              ("Bảng chính và scope chưa xác minh: lỗi vận hành trên candidate sai tính là nhận nhầm, trên candidate "
               "đúng tính là loại nhầm. Tập U: lỗi vận hành trên nhãn ABSTAIN không còn được tính là đoán đúng."), "",
              "| Bảng | Verifier | Model | FAR | FRR | macro-F1 |", "|---|---|---|---|---|---|"]
    for table, rows in report["sensitivity_operational_as_incorrect"]["tables"].items():
        for verifier, by_model in rows.items():
            for model, m in by_model.items():
                f1 = m.get("macro_f1", "–")
                cells = [_fmt(m["FAR"]), _fmt(m["FRR"])] if "FAR" in m else ["–", "–"]
                cells.append(f1 if isinstance(f1, str) else f"{f1:.3f}")
                lines.append(f"| {table} | {verifier} | {model} | {' | '.join(cells)} |")
    return [*lines, ""]


TITLES = {"main": "Main", "scope_unverified": "Scope chưa xác minh (SOURCE_A_ONLY)", "U": "Tập U"}


def _binary_markdown(rows: dict) -> list[str]:
    if not rows:
        return ["(không có candidate)", ""]
    lines = ["| Verifier | Model | N | FAR | FRR | Acc. Precision | Coverage | ABSTAIN | ABSTAIN (đúng) | ABSTAIN (sai) |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for verifier, by_model in rows.items():
        for model, m in by_model.items():
            lines.append(
                f"| {verifier} | {model} | {m['N']} | {_fmt(m['FAR'])} | {_fmt(m['FRR'])} | "
                f"{_fmt(m['accepted_precision'])} | {_fmt(m['coverage'])} | {_fmt(m['abstain_rate'])} | "
                f"{_fmt(m['abstain_rate_correct'])} | {_fmt(m['abstain_rate_wrong'])} |"
            )
    return [*lines, ""]


def _u_markdown(rows: dict) -> list[str]:
    if not rows:
        return ["(không có candidate)", ""]
    lines = []
    for verifier, by_model in rows.items():
        for model, m in by_model.items():
            f1 = m["macro_f1"]
            f1s = f1 if f1 == "undefined" else f"{f1:.3f}"
            lines += [f"**{verifier} / {model}**: N = {m['N']}, macro-F1 = {f1s}", "",
                      "| nhãn \\ verifier | ACCEPT | REJECT | ABSTAIN |", "|---|---|---|---|"]
            for g in VERDICTS:
                row = m["confusion"][g]
                lines.append(f"| {g} | {row['ACCEPT']} | {row['REJECT']} | {row['ABSTAIN']} |")
            lines.append("")
    return lines


def _tables_markdown(tables: dict, level: str) -> list[str]:
    lines = []
    for table in ("main", "scope_unverified", "U"):
        lines += [f"{level} {TITLES[table]}", ""]
        lines += _u_markdown(tables[table]) if table == "U" else _binary_markdown(tables[table])
    return lines


def _counts_markdown(report: dict) -> list[str]:
    lines = ["## Số đếm cạnh N (D-07 điểm 3)", "",
             ("| Bảng | Model | N | Có đáp án số | Không có đáp án số | Abstention có cấu trúc | null khác | "
              "Không hữu hạn | Không parse được | parse_status |"), "|---|---|---|---|---|---|---|---|---|---|"]
    for table, by_model in report["candidate_counts"].items():
        for model, c in by_model.items():
            f = c["answer_forms"]
            status = ", ".join(f"{k} {v}" for k, v in c["parse_status"].items())
            lines.append(f"| {table} | {model} | {c['N']} | {c['numeric_answer']} | {c['no_numeric_answer']} | "
                         f"{f['structured_abstention']} | {f['other_null_answer']} | {f['non_finite_answer']} | "
                         f"{f['unparsed']} | {status} |")
    lines += ["", "## Verdict trên các candidate NO_ANSWER (D-07 f)", "",
              "| Bảng | Verifier | Model | ACCEPT | REJECT | ABSTAIN |", "|---|---|---|---|---|---|"]
    for table, rows in report["no_answer_verdicts"].items():
        for verifier, by_model in rows.items():
            for model, v in by_model.items():
                lines.append(f"| {table} | {verifier} | {model} | {v['ACCEPT']} | {v['REJECT']} | {v['ABSTAIN']} |")
    return [*lines, ""]


def to_markdown(report: dict) -> str:
    lines = _tables_markdown(report["tables"], "##")
    lines += ["## Bảng phụ: chỉ candidate có đáp án số (D-07 điểm 2)", "",
              "Kết quả phụ đã đăng ký trước. Bảng chính là bảng trên toàn N ở trên.", ""]
    lines += _tables_markdown(report["numeric_only"], "###")
    lines += _counts_markdown(report)
    if "operational_failures" in report:
        lines += _operational_markdown(report)
    lines += ["## Đếm", "", f"- Nhãn: {report['label_counts']}",
              f"- Output bị loại: {report['excluded_outputs']}",
              "- Lượt gọi không ra candidate: chưa đếm (D-07 điểm 4, chờ câu (d) trên #22)", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Verifier metrics (GOLD_POLICY section 6).")
    ap.add_argument("--labels", required=True)
    ap.add_argument("--candidates", nargs="*", default=[], help="candidate JSONL files (candidate/1.0 or 0.1)")
    ap.add_argument("--run", action="append", default=[], metavar="DIR=MANIFEST_HASH", help="frozen run directory pinned by its manifest hash (repeatable)")
    ap.add_argument("--outputs", nargs="*", default=[], help="verifier_output JSONL files")
    ap.add_argument("--gold", required=True, help="qa_gold.jsonl (verification_level)")
    ap.add_argument("--u-stress")
    ap.add_argument("--with-b0", action="store_true", help="add B0 (accept-all) outputs")
    ap.add_argument("--out-json")
    ap.add_argument("--out-md")
    args = ap.parse_args(argv)

    labels = read_jsonl(args.labels)
    cand_list = collect_candidates(args.candidates, args.run)
    outputs = load_verifier_outputs(args.outputs)
    if args.with_b0:
        if any(o.verifier_id == "B0" for o in outputs):
            ap.error("--with-b0 duplicates the B0 rows already given in --outputs; use one of them")
        outputs += b0_outputs(cand_list)
    report = evaluate(labels, {c.candidate_id: c for c in cand_list}, outputs, load_question_meta(args.gold, args.u_stress))
    md = to_markdown(report)
    if args.out_json:
        Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_json).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.out_md:
        Path(args.out_md).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_md).write_text(md, encoding="utf-8")
    if not args.out_json and not args.out_md:
        sys.stdout.reconfigure(encoding="utf-8")
        print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
