"""Paired bootstrap confidence intervals for verifier metrics (GOLD_POLICY section 6, #34).

Unit: candidate, the counted set N of ``src.eval.metrics`` (one shared rule,
``metrics.classify_output``). Every verifier compared must have an output for every
candidate of N (D-07 point 5): a missing output is a run error, never a reason to drop
the candidate.

Resampling. A replicate draws clusters with replacement, as many as there are, and keeps
every candidate of a drawn cluster, with the verdicts of *all* verifiers on it. So the
verifiers are compared on the same candidates in every replicate (paired).
  * primary: cluster = question_id (the two models' candidates of a question move together);
  * secondary: cluster = company (GOLD_POLICY section 6). DEV has 12 companies and TEST 16, so
    this is a sensitivity check only, and the report always says so; it also flags fewer than
    10 clusters.

For each verifier: FAR, FRR, Accepted Precision, Coverage, ABSTAIN rate, each with its point
value, numerator / denominator and a percentile interval. For each comparison "A - B" (default
P1-B1 and P1-B2): the paired difference of every metric. A replicate where a metric has a
zero denominator gives no value for it; ``n_valid`` says how many replicates did, and the
Markdown lists every interval built on fewer than B replicates.

Subsets (D-07, decided on #22): "all" is N; "numeric_only" keeps the candidates with a
numeric answer (``io.has_numeric_answer``, the labeler's own NO_ANSWER rule).

Direction of RQ2 (D-07 (c), wording on #22): per table, the sign of the paired FAR
difference. A difference of exactly 0 is "no difference"; a table whose interval contains 0,
an endpoint equal to 0 included, is "not conclusive"; RQ2 is concluded only when both tables are conclusive in the same
direction, and is always reported with the coverage gap of each table.

CLI:
  python -m src.eval.bootstrap --labels data/labels/labels_dev.jsonl --gold <qa_gold.jsonl> \
      --run DIR=MANIFEST_HASH [--run ...] --outputs <B2.jsonl> <P1.jsonl> [<B1.jsonl> ...] \
      [--compare P1:B1 --compare P1:B2] [--n-boot 2000] [--seed 20261216] \
      --out-json outputs/bootstrap_dev.json --out-md outputs/bootstrap_dev.md
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from src.eval.io import (
    Candidate,
    VerifierOutput,
    collect_candidates,
    has_numeric_answer,
    load_question_meta,
    load_verifier_outputs,
    read_jsonl,
)
from src.eval.metrics import ALL_MODELS, VERDICTS, b0_outputs, classify_output

METRICS = ("FAR", "FRR", "accepted_precision", "coverage", "abstain_rate")
BINARY_TABLES = ("main", "scope_unverified")
SUBSETS = ("all", "numeric_only")
CLUSTERS = ("question_id", "company")
DEFAULT_COMPARISONS = (("P1", "B1"), ("P1", "B2"))
DEFAULT_SEED = 20261216
DEFAULT_N_BOOT = 2000
FEW_CLUSTERS = 10

# direction of a paired FAR difference A - B
LOWER, HIGHER, NO_DIFFERENCE, INCONCLUSIVE, UNDEFINED = "LOWER", "HIGHER", "NO_DIFFERENCE", "INCONCLUSIVE", "UNDEFINED"


def pair_name(a: str, b: str) -> str:
    """Key of the paired difference A - B (spaces: verifier ids such as P1-E3C hold hyphens)."""
    return f"{a} - {b}"


@dataclass
class Row:
    """One counted candidate and the verdict of every verifier on it."""

    candidate_id: str
    question_id: str
    company: str
    model_id: str
    label: str  # ACCEPT (correct) | REJECT (wrong)
    numeric: bool
    verdicts: dict[str, str] = field(default_factory=dict)


# ---------------------------------------------------------------- rows


def paired_rows(
    labels: list[dict],
    cands: dict[str, Candidate],
    outputs: list[VerifierOutput],
    meta: dict,
    verifiers: list[str],
    table: str,
) -> list[Row]:
    """Rows of one binary table with a verdict of every verifier; raises if one is missing."""
    if table not in BINARY_TABLES:
        raise ValueError(f"bootstrap covers the binary tables {BINARY_TABLES}, not {table!r}")
    rows: dict[str, Row] = {}
    for lab in labels:
        cand = cands.get(lab["candidate_id"])
        probe = VerifierOutput("_", lab["candidate_id"], lab["question_id"], cand.cache_key if cand else None, "ACCEPT")
        if classify_output(probe, lab, cand, meta)[0] != table:
            continue
        rows[cand.candidate_id] = Row(
            cand.candidate_id, cand.question_id, meta[cand.question_id]["company"], cand.model_id,
            lab["gold_verdict"], has_numeric_answer(cand),
        )
    lab_by_id = {lab["candidate_id"]: lab for lab in labels}
    for out in outputs:
        if out.verifier_id not in verifiers or out.candidate_id not in rows:
            continue
        got, _ = classify_output(out, lab_by_id.get(out.candidate_id), cands.get(out.candidate_id), meta)
        if got != table:
            continue  # e.g. a cache key mismatch: it then counts as missing below
        row = rows[out.candidate_id]
        if out.verifier_id in row.verdicts:
            raise ValueError(f"{out.verifier_id} has two outputs for {out.candidate_id}")
        row.verdicts[out.verifier_id] = out.verdict
    missing = {v: sum(v not in r.verdicts for r in rows.values()) for v in verifiers}
    missing = {v: n for v, n in missing.items() if n}
    if missing:
        raise ValueError(f"table {table}: verifiers without an output for some counted candidates {missing} "
                         "(D-07: every verifier must have an output for every candidate)")
    return sorted(rows.values(), key=lambda r: r.candidate_id)


# ---------------------------------------------------------------- metrics on count vectors


def _slot(label: str, verdict: str) -> int:
    return (0 if label == "ACCEPT" else 3) + VERDICTS.index(verdict)


def _vector(rows: list[Row], verifier: str) -> list[int]:
    vec = [0] * 6
    for r in rows:
        vec[_slot(r.label, r.verdicts[verifier])] += 1
    return vec


def metric_fractions(vec: list[int]) -> dict[str, tuple[int, int]]:
    """(numerator, denominator) of each metric, as ``metrics.binary_metrics`` defines them.

    vec: counts of (label, verdict) in the order ACCEPT x VERDICTS, then REJECT x VERDICTS."""
    correct, wrong = sum(vec[:3]), sum(vec[3:])
    accepted = vec[0] + vec[3]
    n = correct + wrong
    return {
        "FAR": (vec[3], wrong),
        "FRR": (vec[1], correct),
        "accepted_precision": (vec[0], accepted),
        "coverage": (accepted, n),
        "abstain_rate": (vec[2] + vec[5], n),
    }


def _values(vec: list[int]) -> dict[str, float | None]:
    return {k: (num / den if den else None) for k, (num, den) in metric_fractions(vec).items()}


# ---------------------------------------------------------------- bootstrap


def quantile(sorted_values: list[float], p: float) -> float:
    """Linear interpolation between order statistics (numpy's default)."""
    pos = (len(sorted_values) - 1) * p
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def _interval(values: list[float], level: float) -> list[float] | None:
    if not values:
        return None
    s = sorted(values)
    tail = (1 - level) / 2
    return [quantile(s, tail), quantile(s, 1 - tail)]


def resample(keys: list, rng: random.Random) -> list:
    """Clusters drawn with replacement, as many as there are."""
    return [keys[rng.randrange(len(keys))] for _ in keys]


def bootstrap(
    rows: list[Row],
    verifiers: list[str],
    comparisons: list[tuple[str, str]],
    *,
    cluster: str = "question_id",
    n_boot: int = DEFAULT_N_BOOT,
    seed: int = DEFAULT_SEED,
    level: float = 0.95,
) -> dict:
    if cluster not in CLUSTERS:
        raise ValueError(f"cluster must be one of {CLUSTERS}")
    groups: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        groups[getattr(r, cluster)].append(r)
    keys = sorted(groups)
    per_cluster = {k: {v: _vector(groups[k], v) for v in verifiers} for k in keys}

    point_vec = {v: _vector(rows, v) for v in verifiers}
    point = {v: _values(point_vec[v]) for v in verifiers}
    reps: dict[str, dict[str, list[float]]] = {v: {m: [] for m in METRICS} for v in verifiers}
    diffs: dict[str, dict[str, list[float]]] = {pair_name(a, b): {m: [] for m in METRICS} for a, b in comparisons}

    rng = random.Random(seed)
    for _ in range(n_boot if keys else 0):
        drawn = resample(keys, rng)
        vals = {}
        for v in verifiers:
            vec = [0] * 6
            for k in drawn:
                for i, c in enumerate(per_cluster[k][v]):
                    vec[i] += c
            vals[v] = _values(vec)
            for m in METRICS:
                if vals[v][m] is not None:
                    reps[v][m].append(vals[v][m])
        for a, b in comparisons:
            for m in METRICS:
                if vals[a][m] is not None and vals[b][m] is not None:
                    diffs[pair_name(a, b)][m].append(vals[a][m] - vals[b][m])

    fractions = {v: metric_fractions(point_vec[v]) for v in verifiers}
    out_verifiers = {
        v: {m: {"point": point[v][m], "num": fractions[v][m][0], "den": fractions[v][m][1],
                "ci": _interval(reps[v][m], level), "n_valid": len(reps[v][m])} for m in METRICS}
        for v in verifiers
    }
    out_diffs = {}
    for a, b in comparisons:
        name = pair_name(a, b)
        out_diffs[name] = {}
        for m in METRICS:
            pa, pb = point[a][m], point[b][m]
            out_diffs[name][m] = {"point": None if pa is None or pb is None else pa - pb,
                                  "ci": _interval(diffs[name][m], level), "n_valid": len(diffs[name][m])}
    report = {
        "cluster": cluster, "n_clusters": len(keys), "n_rows": len(rows), "n_boot": n_boot, "seed": seed,
        "level": level, "secondary": cluster != "question_id", "few_clusters": len(keys) < FEW_CLUSTERS,
        "verifiers": out_verifiers, "differences": out_diffs,
        "far_direction": {name: far_direction(d["FAR"]) for name, d in out_diffs.items()},
    }
    return report


def far_direction(diff: dict) -> str:
    """D-07 (c): direction of a paired FAR difference A - B in one table.

    An interval that contains 0, an endpoint equal to 0 included (e.g. [-0.3, 0.0]), is not
    conclusive."""
    point, ci = diff["point"], diff["ci"]
    if point is None or ci is None:
        return UNDEFINED
    if point == 0:
        return NO_DIFFERENCE
    if ci[0] <= 0 <= ci[1]:
        return INCONCLUSIVE
    return LOWER if point < 0 else HIGHER


def rq2_direction(all_n: dict, numeric_only: dict) -> dict:
    """D-07 (c): RQ2 is concluded only when the table on N and the numeric-only table are both
    conclusive in the same direction; always reported with each table's coverage gap."""
    out = {}
    for name in all_n["differences"]:
        a, b = all_n["far_direction"][name], numeric_only["far_direction"][name]
        pa, pb = all_n["differences"][name]["FAR"]["point"], numeric_only["differences"][name]["FAR"]["point"]
        if pa and pb and (pa < 0) != (pb < 0):
            verdict = "DIRECTIONS_DIFFER"
        elif a == b and a in (LOWER, HIGHER):
            verdict = f"CONCLUDED_{a}"
        elif a == b == NO_DIFFERENCE:
            verdict = NO_DIFFERENCE
        else:
            verdict = "NOT_CONCLUDED"
        out[name] = {
            "rq2": verdict,
            "far_direction": {"all": a, "numeric_only": b},
            "coverage_gap": {"all": all_n["differences"][name]["coverage"]["point"],
                             "numeric_only": numeric_only["differences"][name]["coverage"]["point"]},
        }
    return out


# ---------------------------------------------------------------- report


def run_all(
    labels: list[dict],
    cands: dict[str, Candidate],
    outputs: list[VerifierOutput],
    meta: dict,
    comparisons: list[tuple[str, str]] | None = None,
    *,
    n_boot: int = DEFAULT_N_BOOT,
    seed: int = DEFAULT_SEED,
    level: float = 0.95,
) -> dict:
    present = sorted({o.verifier_id for o in outputs})
    asked = list(comparisons) if comparisons is not None else list(DEFAULT_COMPARISONS)
    usable = [(a, b) for a, b in asked if a in present and b in present]
    skipped = [pair_name(a, b) for a, b in asked if (a, b) not in usable]
    report = {"verifiers": present, "comparisons": [pair_name(a, b) for a, b in usable], "skipped_comparisons": skipped,
              "tables": {}}
    for table in BINARY_TABLES:
        base = paired_rows(labels, cands, outputs, meta, present, table)
        if not base:
            continue
        models = [ALL_MODELS, *sorted({r.model_id for r in base})]
        report["tables"][table] = {}
        for subset in SUBSETS:
            subset_rows = base if subset == "all" else [r for r in base if r.numeric]
            per = {}
            for model in models:
                rows = subset_rows if model == ALL_MODELS else [r for r in subset_rows if r.model_id == model]
                per[model] = {c: bootstrap(rows, present, usable, cluster=c, n_boot=n_boot, seed=seed, level=level)
                              for c in CLUSTERS}
            report["tables"][table][subset] = per
        all_q = report["tables"][table]["all"][ALL_MODELS]["question_id"]
        num_q = report["tables"][table]["numeric_only"][ALL_MODELS]["question_id"]
        report["tables"][table]["rq2"] = rq2_direction(all_q, num_q)
    return report


def _num(x: float | None, pct: bool = True) -> str:
    if x is None:
        return "undefined"
    return f"{x * 100:.1f}" if pct else f"{x:.3f}"


def _cell(m: dict) -> str:
    ci = "" if m["ci"] is None else f" [{_num(m['ci'][0])}, {_num(m['ci'][1])}]"
    return f"{_num(m['point'])}{ci} ({m['num']}/{m['den']})"


def _diff_cell(d: dict) -> str:
    ci = "" if d["ci"] is None else f" [{_num(d['ci'][0])}, {_num(d['ci'][1])}]"
    return f"{_num(d['point'])}{ci}"


RQ2_VI = {
    "CONCLUDED_LOWER": "kết luận: FAR của A thấp hơn B trên cả hai bảng",
    "CONCLUDED_HIGHER": "kết luận: FAR của A cao hơn B trên cả hai bảng",
    "DIRECTIONS_DIFFER": "hai bảng khác chiều: báo cả hai, không kết luận",
    NO_DIFFERENCE: "không khác biệt (chênh lệch FAR bằng 0 trên cả hai bảng)",
    "NOT_CONCLUDED": "chưa kết luận được (ít nhất một bảng có khoảng tin cậy chứa 0)",
}


def _short_intervals(bs: dict) -> list[str]:
    """Intervals built on fewer than B replicates (0 < n_valid < B), as "P1 FAR 1987/2000"."""
    out = []
    for kind in ("verifiers", "differences"):
        for name, by_metric in bs[kind].items():
            for m in METRICS:
                n = by_metric[m]["n_valid"]
                if 0 < n < bs["n_boot"]:
                    out.append(f"{name} {m} {n}/{bs['n_boot']}")
    return out


def to_markdown(report: dict) -> str:
    titles = {"main": "Main", "scope_unverified": "Scope chưa xác minh (SOURCE_A_ONLY)"}
    lines = ["Số liệu là phần trăm; khoảng tin cậy percentile trong ngoặc vuông; (tử/mẫu) là giá trị điểm.", ""]
    if report["skipped_comparisons"]:
        lines += [f"Bỏ qua so sánh thiếu verifier: {', '.join(report['skipped_comparisons'])}", ""]
    for table, body in report["tables"].items():
        lines += [f"## {titles[table]}", ""]
        for name, r in body["rq2"].items():
            gap = r["coverage_gap"]
            lines.append(f"- {name} (quy tắc cùng chiều D-07 c): {RQ2_VI[r['rq2']]}. Hướng FAR: N = {r['far_direction']['all']}, "
                         f"chỉ đáp án số = {r['far_direction']['numeric_only']}. Chênh coverage: N = {_num(gap['all'])}, "
                         f"chỉ đáp án số = {_num(gap['numeric_only'])}.")
        lines.append("")
        for subset in SUBSETS:
            for model, by_cluster in body[subset].items():
                for cluster, bs in by_cluster.items():
                    head = f"### {subset} / {model} / cụm {cluster}"
                    note = ""
                    if bs["secondary"]:
                        note = " (phân tích phụ, độ nhạy theo doanh nghiệp" + (", ít cụm" if bs["few_clusters"] else "") + ")"
                    elif bs["few_clusters"]:
                        note = " (ít cụm)"
                    lines += [head, "", f"N = {bs['n_rows']}, {bs['n_clusters']} cụm{note}, B = {bs['n_boot']}, seed {bs['seed']}.", "",
                              "| Verifier | FAR | FRR | Acc. Precision | Coverage | ABSTAIN |", "|---|---|---|---|---|---|"]
                    for v, m in bs["verifiers"].items():
                        lines.append(f"| {v} | " + " | ".join(_cell(m[k]) for k in METRICS) + " |")
                    if bs["differences"]:
                        lines += ["", "| Chênh lệch ghép cặp | FAR | FRR | Acc. Precision | Coverage | ABSTAIN | Hướng FAR |",
                                  "|---|---|---|---|---|---|---|"]
                        for name, d in bs["differences"].items():
                            lines.append(f"| {name} | " + " | ".join(_diff_cell(d[k]) for k in METRICS)
                                         + f" | {bs['far_direction'][name]} |")
                    short = _short_intervals(bs)
                    if short:
                        lines += ["", (f"Khoảng tin cậy dựng trên ít hơn B = {bs['n_boot']} lần lặp (mẫu số bằng 0 ở các lần "
                                       f"còn lại; ghi lại trong Results): {'; '.join(short)}.")]
                    lines.append("")
    return "\n".join(lines)


def _comparison(text: str) -> tuple[str, str]:
    a, sep, b = text.partition(":")
    if not sep or not a or not b:
        raise argparse.ArgumentTypeError("use A:B, e.g. P1:B2")
    return a, b


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Paired bootstrap intervals for verifier metrics (GOLD_POLICY section 6).")
    ap.add_argument("--labels", required=True)
    ap.add_argument("--gold", required=True, help="qa_gold.jsonl (company, verification_level)")
    ap.add_argument("--candidates", nargs="*", default=[], help="candidate JSONL files")
    ap.add_argument("--run", action="append", default=[], metavar="DIR=MANIFEST_HASH", help="frozen run (repeatable)")
    ap.add_argument("--outputs", nargs="*", default=[], help="verifier_output JSONL files")
    ap.add_argument("--with-b0", action="store_true", help="add B0 (accept-all) outputs")
    ap.add_argument("--compare", action="append", type=_comparison, metavar="A:B",
                    help="paired difference A - B (repeatable; default P1:B1 and P1:B2)")
    ap.add_argument("--n-boot", type=int, default=DEFAULT_N_BOOT)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--level", type=float, default=0.95)
    ap.add_argument("--out-json")
    ap.add_argument("--out-md")
    args = ap.parse_args(argv)

    labels = read_jsonl(args.labels)
    cand_list = collect_candidates(args.candidates, args.run)
    outputs = load_verifier_outputs(args.outputs)
    if args.with_b0:
        if any(o.verifier_id == "B0" for o in outputs):
            ap.error("--with-b0 duplicates the B0 rows already given in --outputs")
        outputs += b0_outputs(cand_list)
    report = run_all(labels, {c.candidate_id: c for c in cand_list}, outputs, load_question_meta(args.gold),
                     args.compare, n_boot=args.n_boot, seed=args.seed, level=args.level)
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
