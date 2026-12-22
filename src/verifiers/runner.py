"""Offline runner (#30): the verifiers on frozen candidate runs, one shared output per verifier.

Design agreed on #30 (Long, 22/12):

- Candidates come only from frozen runs, read with ``cache.load_frozen_run`` and pinned by
  the manifest SHA-256. A run must be complete (no ``stop_reason``, nothing unattempted),
  and a ``candidate_id`` may appear once across all runs.
- Question inputs come only from ``data/inputs`` files (question and visible table, never
  gold). Each candidate's ``input_hash`` must be the hash of the input record it is joined
  to, so a verifier sees exactly what the generator saw.
- Split guard (split of #72, by ticker): only the chosen split is run. TEST is refused unless
  ``--allow-test`` is given, which is for the final locked run after the method tag only.
  Candidates of the other split are skipped and counted.
- One ``verifier_output/1.0`` file per verifier (``<verifier_id>.jsonl``), plus
  ``summary.json``: runs, inputs, split, versions, counts and verdicts. The output directory
  must not exist; everything is written to a hidden sibling directory first and renamed into
  place, so a failure leaves no partial output.

Verifiers here: B0 (#74), B2 and P1 (full and the ablations E3-A/B/C). B1/E4 are added on
28/12 (#30): B1 by importing its Colab export, E4 in the evaluator.

  python -m src.verifiers.runner \\
      --run <cache>/official/<dataset_version>/<run_id>=sha256:<manifest hash> [--run ...] \\
      --inputs data/inputs/qa_inputs.jsonl [--inputs ...] \\
      --split DEV --verifiers B0,B2,P1,P1-E3A,P1-E3B,P1-E3C --out outputs/<new dir>
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import uuid
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from jsonschema import ValidationError

from src.generation.cache import load_frozen_run
from src.generation.contracts import ROOT, json_hash, strict_json
from src.verifiers.b0_accept_all import verify_b0
from src.verifiers.b2_adapter import B2_VERSION, verify_b2
from src.verifiers.p1_adapter import VERIFIER_IDS, verify_p1
from src.verifiers.proposed_verifier import ABLATIONS, P1Verifier, default_checks

__all__ = ["VERIFIERS", "load_inputs", "load_runs", "main", "run"]

SPLIT_FILE = ROOT / "data" / "splits" / "g2_ticker_split.json"
SPLITS = ("DEV", "TEST")
_INPUT_FIELDS = {"question_id", "question_vi", "visible_context"}
_LEAK_PREFIXES = ("gold", "error_", "label", "verdict")  # answer-key fields never reach a verifier

Verify = Callable[[Mapping[str, Any], Mapping[str, Any]], dict[str, Any]]


def _p1(ablation: str) -> Verify:
    checks = {name: fn for name, fn in default_checks().items() if name not in ABLATIONS[ablation]}
    verifier = P1Verifier(checks, ablation=ablation)
    return lambda candidate, item: verify_p1(candidate, item["question_vi"], item["visible_context"], verifier=verifier)


def _b2(candidate: Mapping[str, Any], item: Mapping[str, Any]) -> dict[str, Any]:
    return verify_b2(candidate, item["visible_context"], verifier_version=B2_VERSION)


def _verifiers() -> dict[str, Callable[[], Verify]]:
    out: dict[str, Callable[[], Verify]] = {"B0": lambda: lambda candidate, item: verify_b0(candidate), "B2": lambda: _b2}
    for ablation, verifier_id in VERIFIER_IDS.items():
        out[verifier_id] = lambda ablation=ablation: _p1(ablation)
    return out


# verifier_id -> factory. Built once per run, so P1's check set is fixed for the whole run.
VERIFIERS: dict[str, Callable[[], Verify]] = _verifiers()
DEFAULT_VERIFIERS = ("B0", "B2", "P1", "P1-E3A", "P1-E3B", "P1-E3C")


def load_split(path: Path = SPLIT_FILE) -> dict[str, str]:
    """ticker -> split, from the split file of #72; a ticker in two splits is an error."""
    data = strict_json(Path(path).read_text(encoding="utf-8"))
    out: dict[str, str] = {}
    for split in SPLITS:
        for ticker in data[split]:
            if ticker in out:
                raise ValueError(f"ticker {ticker!r} is in both {out[ticker]} and {split}")
            out[ticker] = split
    return out


def load_inputs(paths: Sequence[Path]) -> dict[str, dict[str, Any]]:
    """question_id -> input record (question and visible table only)."""
    out: dict[str, dict[str, Any]] = {}
    for path in paths:
        for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            record = strict_json(line)
            if not isinstance(record, dict) or not _INPUT_FIELDS <= record.keys():
                raise ValueError(f"{path}:{number}: an input needs question_id, question_vi and visible_context")
            leaked = sorted(k for k in record if k.startswith(_LEAK_PREFIXES))
            if leaked:
                raise ValueError(f"{path}:{number}: gold fields in a verifier input: {leaked}")
            if record["question_id"] in out:
                raise ValueError(f"{path}:{number}: duplicate question_id {record['question_id']!r}")
            out[record["question_id"]] = record
    return out


def _parse_run(spec: str) -> tuple[Path, str]:
    run_dir, sep, digest = spec.rpartition("=")
    if not sep or not run_dir or not digest:
        raise ValueError(f"--run expects DIR=MANIFEST_HASH, got {spec!r}")
    return Path(run_dir), digest if digest.startswith("sha256:") else "sha256:" + digest


def load_runs(specs: Sequence[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Candidates of complete frozen runs pinned by manifest hash, and a provenance entry per run."""
    candidates: list[dict[str, Any]] = []
    runs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for spec in specs:
        path, expected = _parse_run(spec)
        manifest, digest, records = load_frozen_run(path, expected_manifest_hash=expected)
        if manifest.get("stop_reason"):
            raise ValueError(f"{path}: run stopped ({manifest['stop_reason']}); not a complete frozen run")
        if manifest["stats"].get("unattempted"):
            raise ValueError(f"{path}: {manifest['stats']['unattempted']} unattempted assignments; not a complete frozen run")
        for record in records:
            cid = record.get("candidate_id") if isinstance(record, dict) else None
            if not isinstance(cid, str):
                raise ValueError(f"{path}: a candidate has no candidate_id")  # noqa: TRY004 - admission error, as load_frozen_run
            if cid in seen:
                raise ValueError(f"duplicate candidate_id {cid!r} across runs")
            seen.add(cid)
            candidates.append(record)
        runs.append({
            "run_dir": str(path),
            "run_id": manifest["identity"]["run_id"],
            "model_id": manifest["identity"]["model_id"],
            "manifest_hash": digest,
            "candidates": len(records),
        })
    return candidates, runs


def run(
    candidates: Sequence[Mapping[str, Any]],
    inputs: Mapping[str, Mapping[str, Any]],
    split_of: Mapping[str, str],
    *,
    split: str,
    verifier_ids: Sequence[str],
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Every chosen verifier on every candidate of ``split``. Returns outputs by verifier_id and counts."""
    unknown = [v for v in verifier_ids if v not in VERIFIERS]
    if unknown:
        raise ValueError(f"unknown verifiers {unknown}; known: {sorted(VERIFIERS)}")
    verifiers = {v: VERIFIERS[v]() for v in verifier_ids}
    outputs: dict[str, list[dict[str, Any]]] = {v: [] for v in verifier_ids}
    skipped: Counter[str] = Counter()
    for candidate in candidates:
        qid = candidate.get("question_id")
        item = inputs.get(qid)
        if item is None:
            raise ValueError(f"candidate {candidate.get('candidate_id')!r}: no input for question {qid!r}")
        if candidate.get("input_hash") != json_hash(item):
            raise ValueError(f"candidate {candidate.get('candidate_id')!r}: input_hash does not match the input of {qid!r}")
        ticker = item["visible_context"].get("ticker")
        own = split_of.get(ticker)
        if own is None:
            raise ValueError(f"question {qid!r}: ticker {ticker!r} is in no split")
        if own != split:
            skipped[own] += 1
            continue
        for verifier_id, verify in verifiers.items():
            outputs[verifier_id].append(verify(candidate, item))
    counts = {
        "candidates": len(candidates),
        "run": sum(1 for _ in outputs[verifier_ids[0]]) if verifier_ids else 0,
        "skipped_other_split": dict(skipped),
        "verdicts": {v: dict(Counter(o["verdict"] for o in rows)) for v, rows in outputs.items()},
        "versions": {v: sorted({o["verifier_version"] for o in rows}) for v, rows in outputs.items()},
    }
    return outputs, counts


def publish(out_dir: Path, outputs: Mapping[str, Sequence[Mapping[str, Any]]], summary: Mapping[str, Any]) -> None:
    """Write all files to a hidden sibling directory, then rename it to ``out_dir``: all or nothing."""
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise FileExistsError(f"{out_dir} already exists")
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = out_dir.with_name(f".{out_dir.name}.{uuid.uuid4().hex}.pending")
    staging.mkdir()
    try:
        for verifier_id, rows in outputs.items():
            with (staging / f"{verifier_id}.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
                for row in rows:
                    stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
        (staging / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
        )
        os.rename(staging, out_dir)  # fails if out_dir appeared meanwhile: never overwrites
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run verifiers on frozen candidate runs (#30).")
    ap.add_argument("--run", action="append", required=True, metavar="DIR=MANIFEST_HASH",
                    help="frozen run directory pinned by its manifest SHA-256 (repeatable)")
    ap.add_argument("--inputs", action="append", required=True, type=Path,
                    help="question input .jsonl from data/inputs (repeatable)")
    ap.add_argument("--split", choices=SPLITS, default="DEV")
    ap.add_argument("--allow-test", action="store_true",
                    help="required for --split TEST: the final locked run, after the method tag only")
    ap.add_argument("--split-file", type=Path, default=SPLIT_FILE)
    ap.add_argument("--verifiers", default=",".join(DEFAULT_VERIFIERS),
                    help=f"comma-separated, from {sorted(VERIFIERS)}")
    ap.add_argument("--out", type=Path, required=True, help="new output directory (must not exist)")
    args = ap.parse_args(argv)
    if args.split == "TEST" and not args.allow_test:
        print("error: TEST is locked; --allow-test is only for the final run after the method tag", file=sys.stderr)
        return 2
    if args.out.exists():
        print(f"error: {args.out} already exists", file=sys.stderr)
        return 2
    verifier_ids = [v.strip() for v in args.verifiers.split(",") if v.strip()]
    try:
        candidates, runs = load_runs(args.run)
        inputs = load_inputs(args.inputs)
        outputs, counts = run(candidates, inputs, load_split(args.split_file), split=args.split, verifier_ids=verifier_ids)
        summary = {
            "runner": "src.verifiers.runner",
            "split": args.split,
            "split_file": str(args.split_file),
            "runs": runs,
            "inputs": [str(p) for p in args.inputs],
            **counts,
        }
        publish(args.out, outputs, summary)
    except (OSError, ValueError, KeyError, ValidationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"written": str(args.out), **{k: summary[k] for k in ("split", "run", "skipped_other_split", "verdicts")}},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
