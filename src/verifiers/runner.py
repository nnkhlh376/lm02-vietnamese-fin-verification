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
  ``summary.json``: code commit, runs, inputs, split, versions, counts and verdicts, and
  ``MANIFEST.json``, written last: the SHA-256 of every other file.
- B1 is imported, never called: ``--b1 <export>.export.json=SHA256`` (repeatable, one per judge
  run). The three export files are checked against each other and against the pinned candidate
  runs, then copied byte for byte to ``B1/<judge run id>/``. With ``--b1``, every candidate must
  have a B1 record.
- The frozen runs, inputs and split file are hashed again after the verifiers ran; a change in
  between stops the runner before anything is published.
- Everything is written to a hidden sibling directory first and renamed into place, so a
  failure leaves no partial output and an existing directory is never replaced, even an empty one.
- ``created_at`` is the wall clock for B0, B2 and P1, so their files differ between two runs of
  the same command. ``content_sha256`` in the summary leaves it out and must be equal.

E3 (P1-E3A/B/C) runs on DEV only (plan v7 section 5.2). E4 is in the evaluator (``src.eval.e4``, #35).

  python -m src.verifiers.runner \\
      --run <cache>/official/<dataset_version>/<run_id>=sha256:<manifest hash> [--run ...] \\
      --inputs data/inputs/qa_inputs.jsonl[=sha256:<hash>] [--inputs ...] \\
      [--b1 <dir>/verifier_outputs.export.json=sha256:<hash>] \\
      --split DEV --out outputs/<new dir>
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import uuid
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from jsonschema import ValidationError

from src.generation.cache import SAFE_COMPONENT, load_frozen_run
from src.generation.contracts import (
    ROOT,
    canonical_json,
    json_hash,
    read_verifier_output,
    sha256,
    strict_json,
)
from src.verifiers.b0_accept_all import verify_b0
from src.verifiers.b2_adapter import B2_VERSION, verify_b2
from src.verifiers.p1_adapter import VERIFIER_IDS, verify_p1
from src.verifiers.proposed_verifier import ABLATIONS, P1Verifier, default_checks

__all__ = ["VERIFIERS", "check_published", "load_b1", "load_inputs", "load_runs", "main", "run"]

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
TEST_VERIFIERS = ("B0", "B2", "P1")  # the ablations run on DEV only
RUN_MANIFEST = "MANIFEST.json"
MANIFEST_VERSION = "verifier_run/1"
B1_EXPORT_FORMAT = "b1_export/2"
B1_ACCOUNTING_FORMAT = "b1_accounting/2"
B1_JUDGE_FIELDS = ("model_id", "model_digest", "prompt_version", "prompt_hash", "config")
CODE_PATHS = ("src", "schemas", "data/splits")
_PINNED = re.compile(r"(.+)=((?:sha256:)?[0-9a-f]{64})")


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


def _file_pin(spec: str, option: str, *, required: bool) -> tuple[Path, str | None]:
    match = _PINNED.fullmatch(str(spec))
    if match:
        return Path(match[1]), "sha256:" + match[2].removeprefix("sha256:")
    if required:
        raise ValueError(f"{option} expects PATH=SHA256, got {spec!r}")
    return Path(spec), None


def _hash_file(path: Path, expected: str | None = None) -> str:
    digest = sha256(Path(path).read_bytes())
    if expected is not None and digest != expected:
        raise ValueError(f"{path}: SHA-256 {digest} differs from the pinned value")
    return digest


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
            "namespace": manifest["namespace"],
            "dataset_version": manifest["identity"]["dataset_version"],
            "candidates": len(records),
            # Assigned questions without a candidate: no verifier sees them (D-07, scoring, point 4).
            "assigned": manifest["stats"]["assigned"],
            "backend_failed_inputs": manifest["stats"]["backend_failed_inputs"],
            "transport_exhausted_inputs": manifest["stats"]["transport_exhausted_inputs"],
        })
    return candidates, runs


def _json_lines(blob: bytes, name: str) -> list[dict[str, Any]]:
    if not blob.endswith(b"\n"):
        raise ValueError(f"{name} is empty or ends with an incomplete line")
    rows = [strict_json(line) for line in blob.decode("utf-8").split("\n")[:-1]]
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"{name}: every line must be a JSON object")
    return rows


def _same_ids(rows: Sequence[Mapping[str, Any]], expected: Mapping[str, Any], name: str) -> None:
    ids = [row.get("candidate_id") for row in rows]
    if len(ids) != len(expected) or set(ids) != set(expected):
        raise ValueError(f"{name}: {len(ids)} records for {len(expected)} candidates of its runs; "
                         "each candidate needs exactly one")


def _read_b1_export(spec: str, candidates: Sequence[Mapping[str, Any]], runs: Sequence[Mapping[str, Any]], split: str):
    """One complete B1 export: (marker, output rows, file bytes by name)."""
    path, expected = _file_pin(spec, "--b1", required=True)
    blob = path.read_bytes()
    if sha256(blob) != expected:
        raise ValueError(f"{path}: SHA-256 {sha256(blob)} differs from the pinned value")
    [marker] = _json_lines(blob, path.name)
    if marker.get("export_format") != B1_EXPORT_FORMAT or marker.get("complete") is not True or marker.get("verifier_id") != "B1":
        raise ValueError(f"{path}: not a complete {B1_EXPORT_FORMAT} of B1")
    if not SAFE_COMPONENT.fullmatch(str(marker["judge_run_id"])):
        raise ValueError(f"{path}: unsafe judge run ID")
    if marker["split"] != split:
        raise ValueError(f"{path}: the judge ran on {marker['split']}, not {split}")
    files, rows = {path.name: blob}, {}
    for kind in ("verifier_outputs", "accounting"):
        name = marker[kind]["file"]
        if Path(name).name != name or name in files:
            raise ValueError(f"{path}: unsafe or repeated file name {name!r}")
        files[name] = (path.parent / name).read_bytes()
        if sha256(files[name]) != marker[kind]["sha256"]:
            raise ValueError(f"{path.parent / name}: SHA-256 differs from {path.name}")
        rows[kind] = _json_lines(files[name], name)
        if len(rows[kind]) != marker[kind]["records"] or len(rows[kind]) != marker["assigned"]:
            raise ValueError(f"{name}: {len(rows[kind])} records, {path.name} states {marker[kind]['records']} "
                             f"of {marker['assigned']} assigned")
    pinned = {run["manifest_hash"]: run for run in runs}
    covered = [run["manifest_hash"] for run in marker["candidate_runs"]]
    if not covered or len(set(covered)) != len(covered) or not set(covered) <= pinned.keys():
        raise ValueError(f"{path}: the judge used candidate runs that are not among the --run pins")
    if marker["dataset"] == "mock" and any(pinned[digest]["namespace"] != "mock" for digest in covered):
        raise ValueError(f"{path}: a mock judge export cannot stand for B1 on real candidates")
    run_ids = {pinned[digest]["run_id"] for digest in covered}
    own = {c["candidate_id"]: c for c in candidates if c["run_id"] in run_ids}
    outputs, accounting = rows["verifier_outputs"], rows["accounting"]
    _same_ids(outputs, own, marker["verifier_outputs"]["file"])
    _same_ids(accounting, own, marker["accounting"]["file"])
    ledger = {row["candidate_id"]: row for row in accounting}
    for row in outputs:
        read_verifier_output(row, own[row["candidate_id"]])
        line = ledger[row["candidate_id"]]
        valid = row["schema_version"] == "verifier_output/1.1" and row["llm"]["parse_status"] == "OK"
        if (line.get("accounting_format") != B1_ACCOUNTING_FORMAT
                or line["judge_manifest_hash"] != marker["judge_manifest_hash"]
                or line["parse_status"] != row["llm"]["parse_status"] or (line["outcome"] == "VERDICT") != valid
                or line["verdict"] != (row["verdict"] if valid else None)):
            raise ValueError(f"{path}: accounting and verifier output disagree on {row['candidate_id']}")
    by_outcome = dict(Counter(line["outcome"] for line in accounting))
    if by_outcome != marker["by_outcome"] or len(outputs) - by_outcome.get("VERDICT", 0) != marker["operational_failures"]:
        raise ValueError(f"{path}: outcome counts differ from the accounting")
    return marker, outputs, files


def load_b1(specs: Sequence[str], candidates: Sequence[Mapping[str, Any]], runs: Sequence[Mapping[str, Any]], *, split: str):
    """Checked B1 exports covering every pinned run once: (rows, provenance entries, files to copy)."""
    rows: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []
    files: dict[str, bytes] = {}
    claimed: set[str] = set()
    judge = None
    for spec in specs:
        marker, outputs, blobs = _read_b1_export(spec, candidates, runs, split)
        covered = {run["manifest_hash"] for run in marker["candidate_runs"]}
        run_id = marker["judge_run_id"]
        if covered & claimed or any(entry["judge_run_id"] == run_id for entry in entries):
            raise ValueError(f"judge run {run_id!r}: a candidate run or judge run ID appears in two B1 exports")
        claimed |= covered
        for row in outputs:
            identity = {"verifier_version": row["verifier_version"], **{key: row["llm"][key] for key in B1_JUDGE_FIELDS}}
            if judge is not None and identity != judge:
                raise ValueError(f"judge run {run_id!r}: the B1 exports use different judge models, prompts or configurations")
            judge = identity
        rows.extend(outputs)
        files.update({f"B1/{run_id}/{name}": blob for name, blob in blobs.items()})
        [completion] = [name for name in blobs if name.endswith(".export.json")]
        entries.append({
            "judge_run_id": run_id, "dataset": marker["dataset"], "judge_manifest_hash": marker["judge_manifest_hash"],
            "completion_sha256": sha256(blobs[completion]), "candidate_runs": sorted(covered),
            "assigned": marker["assigned"], "by_outcome": marker["by_outcome"],
            "operational_failures": marker["operational_failures"],
        })
    missing = [run["run_id"] for run in runs if run["manifest_hash"] not in claimed]
    if missing:
        raise ValueError(f"no B1 export covers the candidate runs {missing}")
    return rows, entries, files


def content_hash(rows: Sequence[Mapping[str, Any]]) -> str:
    """SHA-256 of the records without ``created_at``: equal for two runs of the same command."""
    return sha256(b"".join(canonical_json({k: v for k, v in row.items() if k != "created_at"}) + b"\n" for row in rows))


def code_state() -> dict[str, Any]:
    """Commit of the running code and whether the files that decide verdicts differ from it."""
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8",
                              check=True).stdout.strip()

    try:
        return {"commit": git("rev-parse", "HEAD"), "modified": bool(git("status", "--porcelain", "--", *CODE_PATHS))}
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "modified": None}  # for example the zip archive of the submission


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


def _move_into_place(staging: Path, out_dir: Path) -> None:
    """Rename a finished directory to a new name; an existing target is never replaced.

    Windows refuses to rename onto an existing directory. POSIX replaces an empty one silently,
    so there the name is first claimed with ``mkdir``, which fails if anything has that name.
    """
    if os.name == "nt":
        os.rename(staging, out_dir)
        return
    os.mkdir(out_dir)
    try:
        os.rename(staging, out_dir)
    except BaseException:
        with contextlib.suppress(OSError):
            os.rmdir(out_dir)  # our own claim; fails, and stays, if someone wrote into it
        raise
    handle = os.open(out_dir.parent, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def publish(
    out_dir: Path,
    outputs: Mapping[str, Sequence[Mapping[str, Any]]],
    summary: Mapping[str, Any],
    files: Mapping[str, bytes] | None = None,
) -> str:
    """Write all files to a hidden sibling directory, then move it to ``out_dir``: all or nothing.

    Returns the SHA-256 of ``MANIFEST.json``, which holds the SHA-256 of every other file.
    """
    out_dir = Path(out_dir)
    if os.path.lexists(out_dir):
        raise FileExistsError(f"{out_dir} already exists")
    blobs = {
        f"{verifier_id}.jsonl": b"".join(
            json.dumps(row, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n" for row in rows)
        for verifier_id, rows in outputs.items()
    }
    blobs.update(files or {})
    blobs["summary.json"] = json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8") + b"\n"
    manifest = {"manifest_version": MANIFEST_VERSION, "files": {name: sha256(blob) for name, blob in sorted(blobs.items())}}
    blobs[RUN_MANIFEST] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = out_dir.with_name(f".{out_dir.name}.{uuid.uuid4().hex}.pending")
    staging.mkdir()
    try:
        for name, blob in blobs.items():
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(blob)
                stream.flush()
                os.fsync(stream.fileno())
        _move_into_place(staging, out_dir)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return sha256(blobs[RUN_MANIFEST])


def check_published(out_dir: Path, expected_manifest_hash: str) -> dict[str, Any]:
    """The summary of a published directory whose files all match its pinned ``MANIFEST.json``."""
    out_dir = Path(out_dir)
    blob = (out_dir / RUN_MANIFEST).read_bytes()
    if sha256(blob) != expected_manifest_hash:
        raise ValueError(f"{out_dir}: {RUN_MANIFEST} differs from the pinned SHA-256")
    manifest = strict_json(blob.decode("utf-8"))
    if manifest.get("manifest_version") != MANIFEST_VERSION:
        raise ValueError(f"{out_dir}: not a {MANIFEST_VERSION} directory")
    found = {path.relative_to(out_dir).as_posix() for path in out_dir.rglob("*") if path.is_file()} - {RUN_MANIFEST}
    if found != set(manifest["files"]):
        raise ValueError(f"{out_dir}: files differ from the manifest: {sorted(found ^ set(manifest['files']))}")
    for name, digest in manifest["files"].items():
        _hash_file(out_dir / name, digest)
    return strict_json((out_dir / "summary.json").read_text(encoding="utf-8"))


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run verifiers on frozen candidate runs (#30).")
    ap.add_argument("--run", action="append", required=True, metavar="DIR=MANIFEST_HASH",
                    help="frozen run directory pinned by its manifest SHA-256 (repeatable)")
    ap.add_argument("--inputs", action="append", required=True, metavar="PATH[=SHA256]",
                    help="question input .jsonl from data/inputs, pinned by its SHA-256 (required on TEST; repeatable)")
    ap.add_argument("--b1", action="append", default=[], metavar="EXPORT_JSON=SHA256",
                    help="completion file of a B1 export, pinned by its SHA-256 (repeatable)")
    ap.add_argument("--split", choices=SPLITS, default="DEV")
    ap.add_argument("--allow-test", action="store_true",
                    help="required for --split TEST: the final locked run, after the method tag only")
    ap.add_argument("--split-file", type=Path, default=SPLIT_FILE)
    ap.add_argument("--verifiers", help=f"comma-separated, from {sorted(VERIFIERS)}; default: all on DEV, "
                                        f"{','.join(TEST_VERIFIERS)} on TEST (B1 comes from --b1)")
    ap.add_argument("--out", type=Path, required=True, help="new output directory (must not exist)")
    args = ap.parse_args(argv)
    if args.split == "TEST" and not args.allow_test:
        print("error: TEST is locked; --allow-test is only for the final run after the method tag", file=sys.stderr)
        return 2
    if os.path.lexists(args.out):
        print(f"error: {args.out} already exists", file=sys.stderr)
        return 2
    default = TEST_VERIFIERS if args.split == "TEST" else DEFAULT_VERIFIERS
    verifier_ids = list(default) if args.verifiers is None else [v.strip() for v in args.verifiers.split(",") if v.strip()]
    try:
        code = code_state()
        if args.split == "TEST":
            if set(verifier_ids) - set(TEST_VERIFIERS):
                raise ValueError(f"TEST runs only {', '.join(TEST_VERIFIERS)} and B1; the ablations run on DEV")
            if code["commit"] is None or code["modified"]:
                raise ValueError("the TEST run needs a clean checkout of a commit")
        # code_state does not cover data/inputs, so a TEST run must name the digest of its inputs.
        pins = [_file_pin(spec, "--inputs", required=args.split == "TEST") for spec in args.inputs]
        input_hashes = [_hash_file(path, expected) for path, expected in pins]
        split_of = load_split(args.split_file)
        candidates, runs = load_runs(args.run)
        b1_rows, b1_entries, b1_files = load_b1(args.b1, candidates, runs, split=args.split) if args.b1 else ([], [], {})
        inputs = load_inputs([path for path, _ in pins])
        outputs, counts = run(candidates, inputs, split_of, split=args.split, verifier_ids=verifier_ids)
        if b1_rows:
            if counts["run"] != len(b1_rows):
                raise ValueError(f"B1 has {len(b1_rows)} records, the other verifiers {counts['run']}")
            counts["verdicts"]["B1"] = dict(Counter(row["verdict"] for row in b1_rows))
            counts["versions"]["B1"] = sorted({row["verifier_version"] for row in b1_rows})
        summary = {
            "runner": "src.verifiers.runner",
            "code": code,
            "python": platform.python_version(),
            "split": args.split,
            "split_file": str(args.split_file),
            "split_map_hash": json_hash(split_of),  # the mapping, so line endings do not matter (as in judge_run)
            "runs": runs,
            "inputs": [{"path": str(path), "sha256": digest}
                       for (path, _), digest in zip(pins, input_hashes, strict=True)],
            "b1_exports": b1_entries,
            **counts,
            "content_sha256": {name: content_hash(rows) for name, rows in {**outputs, **({"B1": b1_rows} if b1_rows else {})}.items()},
        }
        # Nothing the verifiers read may have changed while they ran.
        if load_runs(args.run)[1] != runs:
            raise ValueError("a frozen candidate run changed while the verifiers ran")
        for (path, _), digest in zip(pins, input_hashes, strict=True):
            _hash_file(path, digest)
        if load_split(args.split_file) != split_of:
            raise ValueError("the split file changed while the verifiers ran")
        manifest_hash = publish(args.out, outputs, summary, b1_files)
        check_published(args.out, manifest_hash)
    except (OSError, ValueError, KeyError, TypeError, ValidationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"written": str(args.out), "manifest_hash": manifest_hash, **{k: summary[k] for k in ("split", "run", "skipped_other_split", "verdicts")}},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
