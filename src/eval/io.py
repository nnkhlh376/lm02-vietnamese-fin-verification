"""Readers and writers for the evaluator.

Formats:
- gold: data/gold/qa_gold.jsonl, data/gold/u_stress.jsonl, data/gold/pilot_tables.jsonl
- visible tables: data/inputs/qa_inputs.jsonl, data/inputs/u_inputs.jsonl
- candidates: candidate/1.0 (PR #60), candidate/1.1 (G2, explicit num_batch), candidate/0.1 still accepted
- verifier outputs: verifier_output/1.0 (PR #60); verifier_output/1.1 for B1 (D-09), with its export file
- labels: schemas/label_schema.json

The candidate reader is local on purpose: the evaluator does not depend on generator code.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
LABEL_SCHEMA_PATH = ROOT / "schemas" / "label_schema.json"
B1_OUTPUT_SCHEMA_PATH = ROOT / "schemas" / "verifier_output_schema_v1.1.json"

Cell = tuple[str, int]

SCALE_FACTORS = {None: 1.0, "unit": 1.0, "thousand": 1e3, "million": 1e6, "billion": 1e9}
CANDIDATE_VERSIONS = {None, "candidate/0.1", "candidate/1.0", "candidate/1.1"}
B1_OUTPUT_VERSION = "verifier_output/1.1"
VERIFIER_OUTPUT_VERSIONS = {None, "verifier_output/1.0", B1_OUTPUT_VERSION}


def read_jsonl(path: str | Path) -> list[dict]:
    records = []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{lineno}: invalid JSON ({exc})") from exc
    return records


def write_jsonl(path: str | Path, records: Iterable[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(rec, ensure_ascii=False) + "\n" for rec in records)


def cell_of(ref: dict) -> Cell:
    return (str(ref["item_code"]), int(ref["year"]))


def table_cells(rows: Iterable[dict]) -> dict[Cell, float]:
    """Map (item_code, year) -> value. Rows with a null value are treated as absent."""
    cells = {}
    for row in rows:
        if row.get("value") is None:
            continue
        cells[(str(row["item_code"]), int(row["year"]))] = float(row["value"])
    return cells


# ---------------------------------------------------------------- gold


@dataclass(frozen=True)
class GoldItem:
    """Everything auto-label needs for one question as candidates see it.

    question_id is the id candidates carry: QA_... for the main set, the U case id
    (U_...) for the U set. Formula, answer and evidence of a U case come from its
    base question.
    """

    question_id: str
    eval_set: str  # "main" | "U"
    base_question_id: str
    table_id: str
    company: str
    question_vi: str
    operation: str
    direction: str
    answer_unit: str
    requested_scale: str | None
    gold_answer: float
    gold_formula: dict
    gold_cells: tuple[Cell, ...]
    verification_level: str
    gold_version: str | None
    visible: dict[Cell, float]
    original: dict[Cell, float]
    units: dict[Cell, str] = field(default_factory=dict)  # row unit of the visible cells

    @property
    def removed(self) -> set[Cell]:
        """Cells of the original table that are not visible (U set)."""
        return set(self.original) - set(self.visible)


def _gold_item(qid, eval_set, base, visible_rows, original) -> GoldItem:
    cells = []
    for ev in base["gold_evidence_ids"]:
        c = cell_of(ev)
        if c not in cells:
            cells.append(c)
    visible = table_cells(visible_rows)
    return GoldItem(
        question_id=qid,
        eval_set=eval_set,
        base_question_id=base["question_id"],
        table_id=base["table_id"],
        company=base.get("company", ""),
        question_vi=base.get("question_vi", ""),
        operation=base["operation"],
        direction=base.get("direction") or "none",
        answer_unit=base["answer_unit"],
        requested_scale=base.get("requested_scale"),
        gold_answer=float(base["gold_answer"]),
        gold_formula=base["gold_formula"],
        gold_cells=tuple(cells),
        verification_level=base.get("verification_level", "UNKNOWN"),
        gold_version=base.get("qa_generation_version"),
        visible=visible,
        units={(str(r["item_code"]), int(r["year"])): r["unit"] for r in visible_rows if r.get("unit")},
        original=original if original is not None else dict(visible),
    )


def load_gold_index(
    qa_gold: str | Path,
    qa_inputs: str | Path,
    u_stress: str | Path | None = None,
    u_inputs: str | Path | None = None,
    tables: str | Path | None = None,
) -> dict[str, GoldItem]:
    """Index gold by the question_id candidates carry (main and U)."""
    gold = {g["question_id"]: g for g in read_jsonl(qa_gold)}
    visible = {r["question_id"]: r["visible_context"] for r in read_jsonl(qa_inputs)}
    full = {}
    if tables is not None:
        full = {t["table_id"]: table_cells(t["rows"]) for t in read_jsonl(tables)}

    index: dict[str, GoldItem] = {}
    for qid, g in gold.items():
        if qid not in visible:
            raise ValueError(f"{qid}: no visible table in {qa_inputs}")
        index[qid] = _gold_item(qid, "main", g, visible[qid]["rows"], full.get(g["table_id"]))

    if u_stress is not None:
        if u_inputs is None or tables is None:
            raise ValueError("the U set needs u_inputs and tables (original table for removed cells)")
        u_visible = {r["question_id"]: r["visible_context"] for r in read_jsonl(u_inputs)}
        for case in read_jsonl(u_stress):
            cid = case["case_id"]
            base = gold.get(case["base_question_id"])
            if base is None:
                raise ValueError(f"{cid}: base question {case['base_question_id']} not in {qa_gold}")
            if cid not in u_visible:
                raise ValueError(f"{cid}: no visible table in {u_inputs}")
            if base["table_id"] not in full:
                raise ValueError(f"{cid}: table {base['table_id']} not in {tables}")
            index[cid] = _gold_item(cid, "U", base, u_visible[cid]["rows"], full[base["table_id"]])
    return index


def load_question_meta(qa_gold: str | Path, u_stress: str | Path | None = None) -> dict[str, dict]:
    """Light per-question metadata for metrics and audit (no tables needed)."""
    meta = {}
    gold = {g["question_id"]: g for g in read_jsonl(qa_gold)}
    for qid, g in gold.items():
        meta[qid] = {
            "eval_set": "main",
            "company": g.get("company", ""),
            "operation": g["operation"],
            "verification_level": g.get("verification_level", "UNKNOWN"),
        }
    if u_stress is not None:
        for case in read_jsonl(u_stress):
            base = gold[case["base_question_id"]]
            meta[case["case_id"]] = {
                "eval_set": "U",
                "company": base.get("company", ""),
                "operation": base["operation"],
                "verification_level": base.get("verification_level", "UNKNOWN"),
            }
    return meta


# ---------------------------------------------------------------- candidates


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    question_id: str
    model_id: str
    raw_output: str
    parsed_answer: float | None
    claimed_unit: str
    claimed_scale: str | None
    evidence_refs: tuple[Cell, ...]
    program: dict | None
    parse_status: str
    kind: str  # "natural" | "mock"
    cache_key: str | None

    @property
    def scale_factor(self) -> float:
        return SCALE_FACTORS.get(self.claimed_scale, 1.0)


def has_numeric_answer(cand: Candidate) -> bool:
    """A finite numeric answer from a parse OK (else NO_ANSWER: GOLD_POLICY step 1, D-07).

    The one definition shared by the labeler and the "numeric answers only" table."""
    return cand.parse_status == "OK" and cand.parsed_answer is not None and math.isfinite(cand.parsed_answer)


ANSWER_FORMS = ("numeric_answer", "structured_abstention", "other_null_answer", "non_finite_answer", "unparsed")


def answer_form(cand: Candidate) -> str:
    """Form of a candidate's answer, for the counts next to N (D-07 point 3).

    The names follow the ``answer_forms`` of the generation reconcile (GENERATION_POLICY), which
    the evaluator does not import. Two differences: the evaluator sees parsed cells only, and a
    parse OK with an infinite answer is ``non_finite_answer`` (NO_ANSWER, GOLD_POLICY step 1), so
    ``numeric_answer`` is exactly ``has_numeric_answer``."""
    if cand.parse_status != "OK":
        return "unparsed"
    if cand.parsed_answer is not None:
        return "numeric_answer" if math.isfinite(cand.parsed_answer) else "non_finite_answer"
    if cand.claimed_unit == "UNKNOWN" and cand.claimed_scale is None and cand.program is None and not cand.evidence_refs:
        return "structured_abstention"
    return "other_null_answer"


def _candidate_kind(rec: dict) -> str:
    kind = rec.get("candidate_kind")
    if kind in ("natural", "mock"):
        return kind
    provider = (rec.get("config") or {}).get("provider", "")
    if provider == "mock" or str(rec.get("model_id", "")).startswith("mock"):
        return "mock"
    return "natural"


def normalize_candidate(rec: dict) -> Candidate:
    version = rec.get("schema_version")
    if version not in CANDIDATE_VERSIONS:
        raise ValueError(f"{rec.get('candidate_id')}: unsupported schema_version {version!r}")
    answer = rec.get("parsed_answer")
    if isinstance(answer, bool):
        answer = None
    if answer is not None:
        try:
            answer = float(answer)
        except OverflowError:  # JSON int too large for a float (e.g. 10**400): NO_ANSWER later
            answer = math.inf if answer > 0 else -math.inf
    refs = []
    for ref in rec.get("evidence_refs") or []:
        try:
            refs.append(cell_of(ref))
        except (KeyError, TypeError, ValueError):
            continue
    return Candidate(
        candidate_id=rec["candidate_id"],
        question_id=rec["question_id"],
        model_id=rec.get("model_id", ""),
        raw_output=rec.get("raw_output") or "",
        parsed_answer=answer,
        claimed_unit=rec.get("claimed_unit") or "UNKNOWN",
        claimed_scale=rec.get("claimed_scale"),
        evidence_refs=tuple(refs),
        program=rec.get("program"),
        # candidate/0.1 has no parse_status: a record that parsed is treated as OK
        parse_status=rec.get("parse_status") or "OK",
        kind=_candidate_kind(rec),
        cache_key=rec.get("cache_key"),
    )


def load_candidates(path: str | Path) -> list[Candidate]:
    cands = [normalize_candidate(r) for r in read_jsonl(path)]
    seen = set()
    for c in cands:
        if c.candidate_id in seen:
            raise ValueError(f"duplicate candidate_id {c.candidate_id} in {path}")
        seen.add(c.candidate_id)
    return cands


def _sha256(blob: bytes) -> str:
    return "sha256:" + hashlib.sha256(blob).hexdigest()


def load_frozen_run(run_dir: str | Path, expected_manifest_hash: str) -> list[Candidate]:
    """Candidates of one frozen generation run (GENERATION_POLICY section 3).

    Pins MANIFEST.json to the hash shared with the cache, checks candidates.jsonl against the
    hash recorded in the manifest, and refuses a run with a non-empty stop_reason. A light
    re-implementation of the checks the evaluator needs, so it does not import src.generation.
    """
    run_dir = Path(run_dir)
    blob = (run_dir / "MANIFEST.json").read_bytes()
    digest = _sha256(blob)
    if expected_manifest_hash.strip() not in (digest, digest.removeprefix("sha256:")):
        raise ValueError(f"{run_dir}: manifest SHA-256 {digest} != expected {expected_manifest_hash}")
    manifest = json.loads(blob.decode("utf-8"))
    if manifest.get("stop_reason"):
        raise ValueError(f"{run_dir}: run stopped ({manifest['stop_reason']}), review before labelling")
    cand_blob = (run_dir / "candidates.jsonl").read_bytes()
    recorded = (manifest.get("files") or {}).get("candidates.jsonl")
    if recorded != _sha256(cand_blob):
        raise ValueError(f"{run_dir}: candidates.jsonl does not match the manifest")
    return load_candidates(run_dir / "candidates.jsonl")


def collect_candidates(files=(), runs=()) -> list[Candidate]:
    """Candidates from plain JSONL files and from frozen runs given as 'DIR=MANIFEST_HASH'."""
    cands = []
    for f in files:
        cands.extend(load_candidates(f))
    for spec in runs:
        run_dir, sep, digest = spec.rpartition("=")
        if not sep or not run_dir:
            raise ValueError(f"--run expects DIR=MANIFEST_HASH, got {spec!r}")
        cands.extend(load_frozen_run(run_dir, digest))
    if not cands:
        raise ValueError("no candidates: give --candidates FILE or --run DIR=MANIFEST_HASH")
    seen = set()
    for c in cands:
        if c.candidate_id in seen:
            raise ValueError(f"duplicate candidate_id {c.candidate_id} across inputs")
        seen.add(c.candidate_id)
    return cands


# ---------------------------------------------------------------- verifier outputs


@dataclass(frozen=True)
class VerifierOutput:
    verifier_id: str
    candidate_id: str
    question_id: str
    candidate_cache_key: str | None
    verdict: str
    # verifier_output/1.1 only: the judge's parse status. None: the format records no failures.
    reply_status: str | None = None

    @property
    def operational_failure(self) -> bool:
        """The verifier gave no usable verdict (VERIFIER_OUTPUT_INVALID, D-09)."""
        return self.reply_status not in (None, "OK")


@lru_cache
def _b1_output_validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(B1_OUTPUT_SCHEMA_PATH.read_text(encoding="utf-8")))


def verifier_id_of(rec: dict) -> str:
    """Name a verifier's rows are grouped by. ``verifier_id`` if present; else
    ``verifier_version`` (P1 writes "P1_v1.0", or "P1_v1.0-E3-A" for an ablation, so
    ablations stay apart); else ``method`` (B2 writes "B2")."""
    for key in ("verifier_id", "verifier_version", "method"):
        value = rec.get(key)
        if isinstance(value, str) and value:
            return value
    raise ValueError(f"{rec.get('candidate_id')}: no verifier_id, verifier_version or method")


def normalize_verifier_output(rec: dict) -> VerifierOutput:
    if "accounting_format" in rec:
        raise ValueError(f"{rec.get('candidate_id')}: an accounting line is not a verifier output")
    version = rec.get("schema_version")
    if version not in VERIFIER_OUTPUT_VERSIONS:
        raise ValueError(f"{rec.get('candidate_id')}: unsupported schema_version {version!r}")
    if rec["verdict"] not in ("ACCEPT", "REJECT", "ABSTAIN"):
        raise ValueError(f"{rec.get('candidate_id')}: bad verdict {rec['verdict']!r}")
    if version == B1_OUTPUT_VERSION:
        error = next(_b1_output_validator().iter_errors(rec), None)
        if error:
            raise ValueError(f"{rec.get('candidate_id')}: violates {version}: {error.message[:200]}")
    return VerifierOutput(
        verifier_id=verifier_id_of(rec),
        candidate_id=rec["candidate_id"],
        question_id=rec["question_id"],
        candidate_cache_key=rec.get("candidate_cache_key"),
        verdict=rec["verdict"],
        reply_status=rec["llm"]["parse_status"] if version == B1_OUTPUT_VERSION else None,
    )


def _check_b1_export(path: Path, outs: list[VerifierOutput]) -> None:
    """A B1 file must be the complete one its export published (``<stem>.export.json``)."""
    marker_path = path.with_name(path.stem + ".export.json")
    if not marker_path.is_file():
        raise ValueError(f"{path}: no {marker_path.name}; keep the B1 export files together")
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    if marker.get("export_format") != "b1_export/2" or marker.get("complete") is not True:
        raise ValueError(f"{marker_path}: not a complete b1_export/2")
    if marker["verifier_outputs"]["sha256"] != _sha256(path.read_bytes()):
        raise ValueError(f"{path}: SHA-256 differs from {marker_path.name}")
    counts = (len(outs), sum(o.operational_failure for o in outs))
    if counts != (marker["assigned"], marker["operational_failures"]):
        raise ValueError(f"{path}: {counts[0]} records, {counts[1]} operational failures; {marker_path.name} "
                         f"has {marker['assigned']} assigned, {marker['operational_failures']}")


def load_verifier_outputs(paths: Iterable[str | Path]) -> list[VerifierOutput]:
    outs = []
    versions = defaultdict(set)
    for p in paths:
        records = read_jsonl(p)
        part = [normalize_verifier_output(r) for r in records]
        if any(o.reply_status is not None for o in part):
            _check_b1_export(Path(p), part)
        for rec, out in zip(records, part, strict=True):
            versions[out.verifier_id].add(rec.get("schema_version"))
        outs.extend(part)
    seen = set()
    for o in outs:
        key = (o.verifier_id, o.candidate_id)
        if key in seen:
            raise ValueError(f"duplicate verifier output {key}")
        seen.add(key)
    for verifier_id, found in versions.items():
        if B1_OUTPUT_VERSION in found and len(found) > 1:
            raise ValueError(f"{verifier_id}: {B1_OUTPUT_VERSION} mixed with an older version; export every run again")
    return outs


# ---------------------------------------------------------------- labels


def label_validator() -> Draft202012Validator:
    schema = json.loads(LABEL_SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def validate_labels(labels: Iterable[dict]) -> list[str]:
    """Return one message per schema violation (empty list: all labels valid)."""
    validator = label_validator()
    problems = []
    for lab in labels:
        for err in validator.iter_errors(lab):
            problems.append(f"{lab.get('candidate_id')}: {err.message}")
    return problems
