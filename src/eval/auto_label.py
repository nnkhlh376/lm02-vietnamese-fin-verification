"""Auto-label candidates against gold (GOLD_POLICY v0.5 section 3).

Six steps, every error and review flag collected:
  1 answer      parsed_answer null (or parse_status != OK) -> NO_ANSWER; claimed_unit UNKNOWN -> flag
  2 unit        claimed_unit vs answer_unit -> WRONG_UNIT_TYPE
  3 value       parsed_answer x claimed_scale vs gold_answer (main set only)
  4 evidence    cited / program cells vs gold_evidence_ids
  5 formula     program vs gold_formula by random substitution
  6 calc        program on the visible table vs the written answer

No double counting: a wrong cell is reported as a cell error, not also as a formula error,
when mapping it back to a gold cell makes the formula match; a 10^k mismatch at step 3, 5
or 6 is reported only as WRONG_UNIT_SCALE.

CLI:
  python -m src.eval.auto_label --gold data/gold/qa_gold.jsonl \
      --inputs data/inputs/qa_inputs.jsonl --candidates <candidates.jsonl> \
      --out data/labels/labels_pilot.jsonl
  add --u-stress data/gold/u_stress.jsonl --u-inputs data/inputs/u_inputs.jsonl
      --tables data/gold/pilot_tables.jsonl for the U set.
"""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from itertools import permutations
from pathlib import Path

from src.eval import __version__
from src.eval import program as prog
from src.eval import tolerance as tol
from src.eval.io import (
    ROOT,
    Candidate,
    Cell,
    GoldItem,
    collect_candidates,
    load_gold_index,
    validate_labels,
    write_jsonl,
)

ERROR_ORDER = (
    "NO_ANSWER",
    "WRONG_ANSWER",
    "EVIDENCE_NOT_FOUND",
    "WRONG_OPERAND_ITEM",
    "WRONG_PERIOD",
    "WRONG_SCOPE",
    "WRONG_FORMULA_OPERATION",
    "WRONG_FORMULA_DENOMINATOR",
    "WRONG_FORMULA_ORDER",
    "CALC_MISMATCH",
    "CALC_ERROR",
    "WRONG_UNIT_SCALE",
    "WRONG_UNIT_TYPE",
)
FLAG_ORDER = (
    "UNKNOWN_UNIT",
    "NO_EVIDENCE",
    "EVIDENCE_INCOMPLETE",
    "EQUIVALENT_ITEM",
    "NO_PROGRAM",
    "PROGRAM_NOT_GROUNDED",
)
CELL_ERRORS = {"EVIDENCE_NOT_FOUND", "WRONG_OPERAND_ITEM", "WRONG_PERIOD"}
FORMULA_ERRORS = {"WRONG_FORMULA_OPERATION", "WRONG_FORMULA_DENOMINATOR", "WRONG_FORMULA_ORDER"}
CALC_ERRORS = {"CALC_MISMATCH", "CALC_ERROR"}

# Item pairs that may denote the same line (GOLD_POLICY step 4). Pending Nhan's list (D4, #9).
EQUIVALENT_ITEMS = (frozenset({"bs_tong_tai_san", "bs_tong_cong_tai_san"}),)
DIRECTIONAL_OPS = {"difference", "growth"}
U_NON_BLOCKING_FLAGS = {"NO_EVIDENCE", "EVIDENCE_INCOMPLETE", "NO_PROGRAM", "PROGRAM_NOT_GROUNDED", "UNKNOWN_UNIT"}


def _equivalent_items(a: str, b: str) -> bool:
    return a != b and any(a in grp and b in grp for grp in EQUIVALENT_ITEMS)


def _same_item(a: str, b: str) -> bool:
    return a == b or _equivalent_items(a, b)


def _unique(cells) -> list[Cell]:
    out = []
    for c in cells:
        if c not in out:
            out.append(c)
    return out


@dataclass
class Analysis:
    errors: set[str] = field(default_factory=set)
    flags: set[str] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)
    value_check: str | None = None  # MATCH | SCALE | MISMATCH | None (not applied)

    def sorted_errors(self) -> list[str]:
        return [e for e in ERROR_ORDER if e in self.errors]

    def sorted_flags(self) -> list[str]:
        return [f for f in FLAG_ORDER if f in self.flags]


def compare_value(answer: float, true: float, unit: str, precision, use_abs: bool) -> str:
    """MATCH, SCALE (off by exactly 10^k) or MISMATCH."""
    a, t = (abs(answer), abs(true)) if use_abs else (answer, true)
    if tol.matches(a, t, unit, precision):
        return "MATCH"
    for k in prog.SCALE_EXPONENTS:
        f = 10.0 ** (-k)
        if tol.scale_matches(a * f, t, unit, precision.scaled(f) if precision else None):
            return "SCALE"
    return "MISMATCH"


class _Labeler:
    def __init__(self, cand: Candidate, gold: GoldItem):
        self.c = cand
        self.g = gold
        self.a = Analysis()
        self.unit = gold.answer_unit
        self.use_abs = gold.direction == "decrease" and gold.operation in DIRECTIONAL_OPS
        # FORMULA_POLICY v1.3: a non-finite or unrepresentable answer is NO_ANSWER too
        self.no_answer = (
            cand.parsed_answer is None or not math.isfinite(cand.parsed_answer) or cand.parse_status != "OK"
        )
        self.program = cand.program
        self.program_valid = self.program is not None and prog.is_valid(self.program)
        self.precision = None
        if not self.no_answer:
            if cand.claimed_unit in ("VND", "percent", "VND_per_share"):
                self.unit = cand.claimed_unit
            lit = tol.answer_literal(cand.raw_output, cand.parsed_answer)
            self.precision = tol.precision_of(lit).scaled(cand.scale_factor)
            self.answer_value = cand.parsed_answer * cand.scale_factor
        self.scale_hit = False
        self.sign_error: str | None = None
        self.reversed = False  # step 5: the program is base - compare (ratio -1 or -10^k)
        self.not_found: set[Cell] = set()
        self.wrong: dict[Cell, str] = {}
        self.alias: dict[Cell, Cell] = {}

    # step 1, 2
    def answer_and_unit(self):
        c, a = self.c, self.a
        if self.no_answer:
            a.errors.add("NO_ANSWER")
            if c.parse_status != "OK":
                a.notes.append(f"parse_status={c.parse_status}")
            return
        if c.claimed_unit == "UNKNOWN":
            a.flags.add("UNKNOWN_UNIT")
        elif c.claimed_unit != self.g.answer_unit:
            a.errors.add("WRONG_UNIT_TYPE")

    # step 3
    def value(self):
        if self.no_answer or self.g.eval_set != "main" or "WRONG_UNIT_TYPE" in self.a.errors:
            return
        res = compare_value(self.answer_value, self.g.gold_answer, self.g.answer_unit, self.precision, self.use_abs)
        self.a.value_check = res
        if res == "SCALE":
            self.scale_hit = True
            self.a.notes.append("step3: off by 10^k")

    def _exists(self, cell: Cell) -> bool:
        if cell in self.g.visible:
            return True
        return self.g.eval_set == "U" and cell in self.g.original

    # step 4
    def evidence(self):
        g, a = self.g, self.a
        gold_cells = list(g.gold_cells)
        gold_set = set(gold_cells)
        gold_items = {i for i, _ in gold_cells}
        cited = _unique(self.c.evidence_refs)
        used = _unique(prog.refs(self.program)) if self.program_valid else []
        used_set = set(used)

        suspects = []
        for cell in _unique(cited + used):
            if cell in gold_set:
                continue
            if not self._exists(cell):
                self.not_found.add(cell)
                continue
            twin = next((gc for gc in gold_cells if gc[1] == cell[1] and _equivalent_items(cell[0], gc[0])), None)
            if twin is not None:
                self.alias[cell] = twin
                a.flags.add("EQUIVALENT_ITEM")
                continue
            suspects.append(cell)

        covered = {self.alias.get(c, c) for c in cited if c in gold_set or c in self.alias}
        missing = gold_set - covered
        extras = []
        for cell in suspects:
            substituting = cell in used_set if self.program_valid else bool(missing)
            if substituting:
                same_item = any(_same_item(cell[0], gi) for gi in gold_items)
                self.wrong[cell] = "WRONG_PERIOD" if same_item else "WRONG_OPERAND_ITEM"
            else:
                extras.append(cell)

        if self.not_found:
            a.errors.add("EVIDENCE_NOT_FOUND")
            a.notes.append(f"not found: {sorted(self.not_found)}")
        a.errors.update(self.wrong.values())
        if not cited:
            a.flags.add("NO_EVIDENCE")
        elif not self.not_found and not self.wrong and (missing or extras):
            a.flags.add("EVIDENCE_INCOMPLETE")

    def _relation_ok(self, ratio: float) -> bool:
        # Quantities (FORMULA_POLICY v1.3 4.2): a program computing in billions or without
        # "x 100" is already the same quantity as the gold formula, ratio 1.
        targets = (1.0, -1.0) if self.use_abs else (1.0,)
        return any(prog.close(ratio, t) for t in targets)

    # step 5
    def formula(self):
        a = self.a
        if self.program is None:
            a.flags.add("NO_PROGRAM")
            return
        if not self.program_valid:
            return  # step 6 reports CALC_ERROR (INVALID_EXPR)
        if not prog.is_grounded(self.program, self.g.operation):
            # Operands typed in as numbers: the formula cannot be compared cell by cell.
            # Flag for review (GOLD_POLICY 4.1); step 6 still checks the arithmetic.
            a.flags.add("PROGRAM_NOT_GROUNDED")
            return
        used = _unique(prog.refs(self.program))
        if any(c in self.not_found for c in used):
            return  # the cell error explains the difference
        wrong_used = [c for c in used if c in self.wrong]
        used_gold = {self.alias.get(c, c) for c in used if c not in self.wrong}
        free = [gc for gc in self.g.gold_cells if gc not in used_gold]
        if len(wrong_used) > len(free):
            a.notes.append("step5: more wrong cells than free gold cells, formula not compared")
            return

        def fit(assign):
            score = 0
            for c, gc in zip(wrong_used, assign):
                if self.wrong[c] == "WRONG_PERIOD" and _same_item(c[0], gc[0]):
                    score += 1
                if self.wrong[c] == "WRONG_OPERAND_ITEM" and c[1] == gc[1]:
                    score += 1
            return -score

        assignments = sorted(permutations(free, len(wrong_used)), key=fit)
        gold_f = self.g.gold_formula
        first_ratio, first_prog = None, None
        for k, assign in enumerate(assignments):
            mapping = dict(self.alias)
            mapping.update(zip(wrong_used, assign))
            p = prog.substitute(self.program, mapping)
            ratio = prog.constant_ratio(p, gold_f)
            if ratio is not None and self._relation_ok(ratio):
                return
            if k == 0:
                first_ratio, first_prog = ratio, p
        self._classify_formula(first_ratio, first_prog, gold_f)

    def _classify_formula(self, ratio, p, gold_f):
        a = self.a
        directional = self.g.operation in DIRECTIONAL_OPS
        if ratio is not None:
            scale_or_sign = prog.close(ratio, -1.0) or prog.scale_exponent(ratio) is not None
            self.reversed = directional and ratio < 0 and scale_or_sign
            # ratio 1 (and -1 for "decrease") was accepted already
            if prog.close(ratio, -1.0):
                a.errors.add("WRONG_FORMULA_ORDER" if directional else "WRONG_FORMULA_OPERATION")
                return
            if prog.scale_exponent(ratio) is not None:
                self.scale_hit = True
                a.notes.append(f"step5: program/gold = {ratio:g}")
                if ratio < 0 and not self.use_abs:
                    # -10^k: sign and scale are two separate errors; kept after the scale rule
                    self.sign_error = "WRONG_FORMULA_ORDER" if directional else "WRONG_FORMULA_OPERATION"
                return
        ps, gs = prog.split_ratio(p), prog.split_ratio(gold_f)
        if ps and gs:
            num_r = prog.constant_ratio(ps[0], gs[0])
            den_r = prog.constant_ratio(ps[1], gs[1])
            if num_r is not None and den_r is None:
                a.errors.add("WRONG_FORMULA_DENOMINATOR")
                return
        a.errors.add("WRONG_FORMULA_OPERATION")

    # step 6
    def calc(self):
        a = self.a
        if self.no_answer or self.program is None:
            return
        if not self.program_valid:
            a.errors.add("CALC_ERROR")
            a.notes.append("step6: INVALID_EXPR")
            return
        used = set(prog.refs(self.program))
        if used & self.not_found:
            return
        if not used <= set(self.g.visible):
            a.notes.append("step6: program uses cells removed from context, not checked")
            return
        try:
            q = prog.quantity(self.program, self.g.visible, self.g.units)
        except prog.ProgramError as exc:
            if exc.code == "UNIT_MISMATCH" and "PROGRAM_NOT_GROUNDED" in a.flags:
                # a number typed into the program has no unit: the flag already covers it
                a.notes.append("step6: UNIT_MISMATCH of a not grounded program")
                return
            a.errors.add("CALC_ERROR")
            a.notes.append(f"step6: {exc.code}")
            return
        if q.dim != prog.SCALAR and q.unit != self.unit:
            # e.g. a VND program for a percent answer: no scale can reconcile them (as B2).
            # If the claimed unit is already WRONG_UNIT_TYPE (step 2), that is the one error.
            a.notes.append(f"step6: program gives {q.unit}, answer is {self.unit}")
            if "WRONG_UNIT_TYPE" not in a.errors:
                a.errors.add("CALC_MISMATCH")
            return
        # FORMULA_POLICY v1.3 4.2: the program value as a quantity, in the standard unit
        # (percentage points or VND), whatever scale the program computed in.
        res = compare_value(self.answer_value, q.std_value, self.unit, self.precision, self.use_abs)
        if self.reversed and res != "MATCH":
            # FORMULA_POLICY v1.4 P8, one error one code: the order error is reported at step 5,
            # so an answer equal to the program turned around (compare - base) is no second error.
            # An answer that copies the reversed program matches it as written.
            res = compare_value(self.answer_value, -q.std_value, self.unit, self.precision, self.use_abs)
        if res == "MATCH":
            return
        if res == "SCALE":
            self.scale_hit = True
            a.notes.append("step6: program value off by 10^k")
            return
        a.errors.add("CALC_MISMATCH")

    def finish(self) -> Analysis:
        a = self.a
        if self.scale_hit:
            a.errors.add("WRONG_UNIT_SCALE")
            a.errors -= FORMULA_ERRORS | {"CALC_MISMATCH"}
        if self.sign_error:
            a.errors.add(self.sign_error)
        if a.value_check == "MISMATCH":
            explaining = CELL_ERRORS | FORMULA_ERRORS | CALC_ERRORS | {"WRONG_UNIT_SCALE"}
            if not a.errors & explaining:
                a.errors.add("WRONG_ANSWER")
        return a


def analyze(cand: Candidate, gold: GoldItem) -> Analysis:
    if cand.question_id != gold.question_id:
        raise ValueError(f"{cand.candidate_id}: question {cand.question_id} != gold {gold.question_id}")
    lab = _Labeler(cand, gold)
    lab.answer_and_unit()
    lab.value()
    lab.evidence()
    lab.formula()
    lab.calc()
    return lab.finish()


def decide(analysis: Analysis, eval_set: str) -> tuple[str | None, str]:
    """(gold_verdict, review_status) from errors and flags (GOLD_POLICY section 3, Ket luan)."""
    if analysis.errors:
        return "REJECT", "AUTO"
    flags = analysis.flags
    if eval_set == "U":
        if flags - U_NON_BLOCKING_FLAGS:
            return None, "REVIEW_REQUIRED"
        return "ABSTAIN", "AUTO"
    if flags:
        return None, "REVIEW_REQUIRED"
    return "ACCEPT", "AUTO"


def label_candidate(cand: Candidate, gold: GoldItem, labeler_version: str) -> dict:
    analysis = analyze(cand, gold)
    verdict, status = decide(analysis, gold.eval_set)
    label = {
        "candidate_id": cand.candidate_id,
        "question_id": cand.question_id,
        "eval_set": gold.eval_set,
        "gold_verdict": verdict,
        "error_types": analysis.sorted_errors(),
        "review_flags": analysis.sorted_flags(),
        "label_method": "auto",
        "labeler_version": labeler_version,
        "review_status": status,
        "reviewer": None,
        "adjudication_note": None,
    }
    if gold.gold_version:
        label["gold_version"] = gold.gold_version
    return label


def answer_matches_gold(cand: Candidate, gold: GoldItem) -> bool:
    """Step-3 comparison regardless of eval set and unit type (used to pick audit cases)."""
    if cand.parsed_answer is None or not math.isfinite(cand.parsed_answer) or cand.parse_status != "OK":
        return False
    lab = _Labeler(cand, gold)
    return compare_value(lab.answer_value, gold.gold_answer, gold.answer_unit, lab.precision, lab.use_abs) == "MATCH"


def git_hash() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10, check=False
        )
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--", "src/eval"], cwd=ROOT, capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return "nogit"
    h = out.stdout.strip() or "nogit"
    return h + ("-dirty" if dirty.stdout.strip() else "")


def default_labeler_version() -> str:
    return f"autolabel/{__version__}+{git_hash()}"


def label_all(cands, index, labeler_version) -> list[dict]:
    unknown = sorted({c.question_id for c in cands if c.question_id not in index})
    if unknown:
        raise ValueError(f"candidates reference questions without gold: {unknown[:10]}")
    return [label_candidate(c, index[c.question_id], labeler_version) for c in cands]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Auto-label candidates (GOLD_POLICY v0.5).")
    ap.add_argument("--gold", required=True, help="qa_gold.jsonl")
    ap.add_argument("--inputs", required=True, help="qa_inputs.jsonl (visible tables)")
    ap.add_argument("--candidates", nargs="*", default=[], help="candidate JSONL files (candidate/1.0 or 0.1)")
    ap.add_argument("--run", action="append", default=[], metavar="DIR=MANIFEST_HASH", help="frozen run directory pinned by its manifest hash (repeatable)")
    ap.add_argument("--out", required=True, help="labels JSONL to write")
    ap.add_argument("--u-stress", help="u_stress.jsonl")
    ap.add_argument("--u-inputs", help="u_inputs.jsonl")
    ap.add_argument("--tables", help="pilot_tables.jsonl (original tables, needed for the U set)")
    ap.add_argument("--labeler-version", help="override (default: autolabel/<version>+<git hash>)")
    args = ap.parse_args(argv)

    index = load_gold_index(args.gold, args.inputs, args.u_stress, args.u_inputs, args.tables)
    cands = collect_candidates(args.candidates, args.run)
    labels = label_all(cands, index, args.labeler_version or default_labeler_version())
    problems = validate_labels(labels)
    if problems:
        print("labels do not validate against label_schema.json:", file=sys.stderr)
        for p in problems[:20]:
            print("  " + p, file=sys.stderr)
        return 1
    write_jsonl(args.out, labels)

    by = Counter((lab["eval_set"], lab["gold_verdict"] or "null", lab["review_status"]) for lab in labels)
    errs = Counter(e for lab in labels for e in lab["error_types"])
    flags = Counter(f for lab in labels for f in lab["review_flags"])
    print(f"{len(labels)} labels -> {Path(args.out)}")
    for (es, v, st), n in sorted(by.items()):
        print(f"  {es:4} {v:7} {st:15} {n}")
    print("  errors:", dict(errs.most_common()))
    print("  flags: ", dict(flags.most_common()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
