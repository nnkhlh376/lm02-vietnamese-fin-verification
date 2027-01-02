"""Pick labels for manual audit (GOLD_POLICY v0.5 section 4) and write an audit sheet.

Mandatory (100%): every REVIEW_REQUIRED label, every NO_ANSWER label, every REJECT whose
numeric answer matches gold. Random: >= 20% of the remaining AUTO labels, stratified by
company x operation x verdict, at least one per stratum. The seed is written to the
sidecar .meta.json so the sample can be redrawn.

The sheet shows question, gold, visible-table values of the gold cells and the candidate's
raw_output. It never shows B0/B1/B2/P1 results.

The recheck_* columns speed up reading (as in the pilot audit, EVAL_PILOT_D3 section 2): plain
arithmetic that does not call the labeler. recheck_answer is the answer in the gold's unit
(VND or percentage points), recheck_program the candidate's program evaluated on the table it
saw, each with its ratio to gold (a power of ten is named: a scale error); recheck_cells
compares the cited cells with the gold cells. They are hints: the auditor still decides.

CLI:
  python -m src.eval.audit_sample --labels data/labels/labels_pilot.jsonl \
      --candidates <candidates.jsonl> --gold data/gold/qa_gold.jsonl \
      --inputs data/inputs/qa_inputs.jsonl --out data/labels/audit_pilot.csv [--seed 20261216]
  (add --u-stress/--u-inputs/--tables when labels include the U set)
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

from src.eval import program as prog
from src.eval.auto_label import answer_matches_gold
from src.eval.io import (
    collect_candidates,
    has_numeric_answer,
    load_gold_index,
    read_jsonl,
)

DEFAULT_SEED = 20261216
DEFAULT_RATE = 0.20

COLUMNS = [
    "candidate_id", "question_id", "eval_set", "company", "operation", "audit_reason",
    "auto_verdict", "auto_review_status", "auto_error_types", "auto_review_flags",
    "question_vi", "gold_answer", "answer_unit", "requested_scale", "direction",
    "gold_formula", "gold_cells", "removed_cells",
    "model_id", "raw_output", "parsed_answer", "claimed_unit", "claimed_scale",
    "evidence_refs", "program",
    "recheck_answer", "recheck_answer_vs_gold", "recheck_program", "recheck_program_vs_gold", "recheck_cells",
    "audit_verdict", "audit_error_types", "reviewer", "note",
]


def mandatory_reason(label: dict, cand, gold) -> str | None:
    if label["review_status"] == "REVIEW_REQUIRED":
        return "REVIEW_REQUIRED"
    if "NO_ANSWER" in label["error_types"]:
        return "NO_ANSWER"
    if label["gold_verdict"] == "REJECT" and answer_matches_gold(cand, gold):
        return "NUMERIC_MATCH_REJECT"
    return None


def select(labels, cands, index, rate=DEFAULT_RATE, seed=DEFAULT_SEED) -> list[tuple[dict, str]]:
    """[(label, audit_reason)] in a stable order."""
    picked, strata = [], defaultdict(list)
    for lab in labels:
        cand, gold = cands[lab["candidate_id"]], index[lab["question_id"]]
        reason = mandatory_reason(lab, cand, gold)
        if reason:
            picked.append((lab, reason))
        elif lab["review_status"] == "AUTO":
            strata[(gold.company, gold.operation, lab["gold_verdict"])].append(lab)
    rng = random.Random(seed)
    for key in sorted(strata, key=lambda k: tuple(str(x) for x in k)):
        members = sorted(strata[key], key=lambda lab: lab["candidate_id"])
        n = max(1, math.ceil(rate * len(members)))
        for lab in rng.sample(members, n):
            picked.append((lab, "RANDOM_" + "|".join(str(x) for x in key)))
    return picked


def _num(x: float) -> str:
    return f"{x:.6g}"


def _vs_gold(value: float | None, gold: float) -> str:
    """Ratio to gold, naming a power of ten or a flipped sign."""
    if value is None or gold == 0 or not math.isfinite(value):
        return ""
    ratio = value / gold
    k = prog.scale_exponent(ratio)
    if k is not None:
        return f"{_num(ratio)} (10^{k}{', sign flipped' if ratio < 0 else ''})"
    if prog.close(ratio, -1.0):
        return "-1 (sign flipped)"
    return _num(ratio)


def recheck(cand, gold) -> dict:
    """The recheck_* columns (module docstring)."""
    answer = cand.parsed_answer * cand.scale_factor if has_numeric_answer(cand) else None
    program_value, program_text = None, "NO_PROGRAM"
    if cand.program is not None:
        if not prog.is_valid(cand.program):
            program_text = "INVALID_PROGRAM"
        else:
            try:
                program_value = prog.quantity(cand.program, gold.visible, gold.units).std_value
                program_text = _num(program_value)
            except prog.ProgramError as e:
                program_text = e.code
    cited, needed = set(cand.evidence_refs), set(gold.gold_cells)
    missing = " ".join(f"{i}[{y}]" for i, y in sorted(needed - cited))
    extra = " ".join(f"{i}[{y}]" for i, y in sorted(cited - needed))
    cells = "same" if not (missing or extra) else "; ".join(
        part for part in (f"missing {missing}" if missing else "", f"extra {extra}" if extra else "") if part)
    return {
        "recheck_answer": "" if answer is None else _num(answer),
        "recheck_answer_vs_gold": _vs_gold(answer, gold.gold_answer),
        "recheck_program": program_text,
        "recheck_program_vs_gold": _vs_gold(program_value, gold.gold_answer),
        "recheck_cells": cells,
    }


def _cells_text(cells, table) -> str:
    return "; ".join(f"{i}[{y}]={table.get((i, y), 'N/A')}" for i, y in cells)


def sheet_row(label, reason, cand, gold) -> dict:
    table = gold.original if gold.eval_set == "U" else gold.visible
    return {
        "candidate_id": label["candidate_id"],
        "question_id": label["question_id"],
        "eval_set": label["eval_set"],
        "company": gold.company,
        "operation": gold.operation,
        "audit_reason": reason,
        "auto_verdict": label["gold_verdict"] or "",
        "auto_review_status": label["review_status"],
        "auto_error_types": " ".join(label["error_types"]),
        "auto_review_flags": " ".join(label["review_flags"]),
        "question_vi": gold.question_vi,
        "gold_answer": gold.gold_answer,
        "answer_unit": gold.answer_unit,
        "requested_scale": gold.requested_scale or "",
        "direction": gold.direction,
        "gold_formula": prog.to_expr(gold.gold_formula),
        "gold_cells": _cells_text(gold.gold_cells, table),
        "removed_cells": " ".join(f"{i}[{y}]" for i, y in sorted(gold.removed & set(gold.gold_cells))),
        "model_id": cand.model_id,
        "raw_output": cand.raw_output,
        "parsed_answer": "" if cand.parsed_answer is None else cand.parsed_answer,
        "claimed_unit": cand.claimed_unit,
        "claimed_scale": cand.claimed_scale or "",
        "evidence_refs": " ".join(f"{i}[{y}]" for i, y in cand.evidence_refs),
        "program": prog.to_expr(cand.program) if cand.program and prog.is_valid(cand.program) else str(cand.program),
        **recheck(cand, gold),
        "audit_verdict": "",
        "audit_error_types": "",
        "reviewer": "",
        "note": "",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Draw the audit sample (GOLD_POLICY section 4).")
    ap.add_argument("--labels", required=True)
    ap.add_argument("--candidates", nargs="*", default=[], help="candidate JSONL files (candidate/1.0 or 0.1)")
    ap.add_argument("--run", action="append", default=[], metavar="DIR=MANIFEST_HASH", help="frozen run directory pinned by its manifest hash (repeatable)")
    ap.add_argument("--gold", required=True)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--u-stress")
    ap.add_argument("--u-inputs")
    ap.add_argument("--tables")
    ap.add_argument("--out", required=True, help="CSV audit sheet")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--rate", type=float, default=DEFAULT_RATE)
    args = ap.parse_args(argv)

    labels = read_jsonl(args.labels)
    cands = {c.candidate_id: c for c in collect_candidates(args.candidates, args.run)}
    index = load_gold_index(args.gold, args.inputs, args.u_stress, args.u_inputs, args.tables)
    picked = select(labels, cands, index, args.rate, args.seed)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for lab, reason in picked:
            w.writerow(sheet_row(lab, reason, cands[lab["candidate_id"]], index[lab["question_id"]]))
    meta = {
        "seed": args.seed,
        "rate": args.rate,
        "labels": str(args.labels),
        "n_labels": len(labels),
        "n_selected": len(picked),
        "n_mandatory": sum(not r.startswith("RANDOM_") for _, r in picked),
    }
    out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"{len(picked)}/{len(labels)} labels selected (seed {args.seed}) -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
