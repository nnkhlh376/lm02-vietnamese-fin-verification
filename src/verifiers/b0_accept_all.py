"""B0 accept-all baseline (Issue #15): direct LLM answers with no verification.

B0 ACCEPTs every candidate that passes the shared admission contract. It does not
look at the answer, evidence, program, period, scope, unit or scale. It does not
call an LLM or another verifier, and it reads no question inputs, gold or labels.
Its only input is the frozen candidate itself, which is used for identity.

Admission is the same as for B2: ``contracts.read_candidate`` validates the record
against its schema, and a shared ``verifier_output/1.0`` record requires a
``candidate/1.0`` or ``candidate/1.1`` cache identity. A malformed record raises an error and is never
ACCEPTed. An admitted record is ACCEPTed even when it has no answer, is a
structured abstention, or is a stored parse failure.

CLI, frozen runs pinned by their manifest SHA-256 (``cache.load_frozen_run``):

  python -m src.verifiers.b0_accept_all \
      --run <cache>/official/<dataset_version>/<run_id>=sha256:<manifest hash> [--run ...] \
      --out outputs/<dir>/b0.jsonl

Only complete frozen runs are admitted, as in the generator's reconciliation: a run
with a ``stop_reason`` or with unattempted assignments is refused. Assignments whose
backend or transport failure was recorded have no candidate and no B0 record.

The output file must not exist yet. Records are serialized and written to a pending
file in the same directory, then published with ``os.link`` (exclusive: it fails if
the destination exists) and the pending file is removed, as ``RunCache.freeze``
publishes a manifest. A failure leaves no output file. A run summary (manifest
hashes and counts) goes to stdout. If the pending file cannot be removed after a
successful publication (a Windows sharing violation, for example), the output is kept,
the exit status is 0 and a warning names the leftover pending file.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import uuid
from collections import Counter
from pathlib import Path

from jsonschema import ValidationError

from src.generation.cache import load_frozen_run
from src.generation.contracts import (
    CACHE_CANDIDATE_VERSIONS,
    read_candidate,
    read_verifier_output,
    utc_now,
)

VERIFIER_ID = "B0"
VERIFIER_VERSION = "B0_v1.0"
CHECK_NAMES = ("question_spec", "evidence", "period", "scope", "formula", "calculation", "unit")


def verify_b0(candidate):
    """Return the B0 ACCEPT record for one admitted record of a frozen cache.

    The version is fixed: every B0 output is ``B0_v1.0`` (PR #74 review), so a label can
    never be set by the caller.
    """
    read_candidate(candidate)
    if candidate.get("schema_version") not in CACHE_CANDIDATE_VERSIONS:
        raise ValueError("shared B0 results require a candidate/1.1 or candidate/1.0 cache identity")
    result = {
        "schema_version": "verifier_output/1.0",
        "verifier_id": VERIFIER_ID,
        "verifier_version": VERIFIER_VERSION,
        "candidate_id": candidate["candidate_id"],
        "question_id": candidate["question_id"],
        "candidate_cache_key": candidate["cache_key"],
        "verdict": "ACCEPT",
        "reason_codes": [],
        "check_results": dict.fromkeys(CHECK_NAMES, "NOT_APPLICABLE"),
        "scores": [],
        "llm": None,
        "trace": [],
        "created_at": utc_now(),
    }
    return read_verifier_output(result, candidate)


def _parse_run(spec):
    run_dir, sep, digest = spec.rpartition("=")
    if not sep or not run_dir or not digest:
        raise ValueError(f"--run expects DIR=MANIFEST_HASH, got {spec!r}")
    return Path(run_dir), digest if digest.startswith("sha256:") else "sha256:" + digest


def run_b0(run_specs):
    """B0 records for every candidate of the given frozen runs, with a provenance summary."""
    outputs, runs, seen = [], [], set()
    for spec in run_specs:
        path, expected = _parse_run(spec)
        manifest, digest, records = load_frozen_run(path, expected_manifest_hash=expected)
        if manifest.get("stop_reason"):
            raise ValueError(f"{path}: run stopped ({manifest['stop_reason']}); it is not a complete frozen run")
        if manifest["stats"]["unattempted"]:
            raise ValueError(
                f"{path}: {manifest['stats']['unattempted']} unattempted assignments; it is not a complete frozen run"
            )
        for record in records:
            # Admit first: a malformed record is a ValidationError/ValueError, never a KeyError.
            output = verify_b0(record)
            if output["candidate_id"] in seen:
                raise ValueError(f"duplicate candidate_id {output['candidate_id']!r} across runs")
            seen.add(output["candidate_id"])
            outputs.append(output)
        runs.append({
            "run_dir": str(path),
            "run_id": manifest["identity"]["run_id"],
            "model_id": manifest["identity"]["model_id"],
            "manifest_hash": digest,
            "assigned": len(manifest["assigned_inputs"]),
            "candidates": len(records),
        })
    summary = {
        "verifier_id": VERIFIER_ID,
        "verifier_version": VERIFIER_VERSION,
        "runs": runs,
        "outputs": len(outputs),
        "verdicts": dict(Counter(o["verdict"] for o in outputs)),
    }
    return outputs, summary


def write_outputs(path, outputs):
    """Publish strict JSON lines as a new file: all of it or nothing, never overwriting.

    Returns None, or the pending file left behind when it could not be removed after a
    successful publication.
    """
    path = Path(path)
    lines = [json.dumps(record, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n" for record in outputs]
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(f".{path.name}.{uuid.uuid4().hex}.pending")
    created = False
    try:
        with pending.open("xb") as stream:
            created = True
            for line in lines:
                stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(pending, path)
    except BaseException:
        # Not published: remove our own pending file; a cleanup error must not mask the original one.
        if created:
            with contextlib.suppress(OSError):
                pending.unlink(missing_ok=True)
        raise
    # Published. The destination is complete; failing to remove the pending link (for example a
    # Windows sharing violation) leaves a stray file but does not undo or invalidate the output.
    try:
        pending.unlink(missing_ok=True)
    except OSError:
        return pending
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run B0 (accept-all) on frozen candidate runs.")
    ap.add_argument("--run", action="append", required=True, metavar="DIR=MANIFEST_HASH",
                    help="frozen run directory pinned by its manifest SHA-256 (repeatable)")
    ap.add_argument("--out", type=Path, required=True, help="new output .jsonl (must not exist)")
    args = ap.parse_args(argv)
    if args.out.exists():
        print(f"error: {args.out} already exists", file=sys.stderr)
        return 2
    try:
        outputs, summary = run_b0(args.run)
        leftover = write_outputs(args.out, outputs)
    except (OSError, ValueError, ValidationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if leftover is not None:
        print(f"warning: {args.out} was published; remove the leftover pending file {leftover}", file=sys.stderr)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"written": str(args.out), **summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
