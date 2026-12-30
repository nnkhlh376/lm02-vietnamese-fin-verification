"""Resumable B1 judge runs over frozen candidate caches (Issue #23).

Layout: ``<out-root>/<namespace>/<run_id>/`` with

* ``RUN.json``: run identity (judge model and digest, backend, prompt version and hash,
  decoding config, transport attempt limit, pinned visible-input SHA-256, pinned candidate
  runs, ordered assignments). Created once; a resumed run must present the same identity.
* ``attempts.jsonl``: one ``started`` line per model call, written (and mirrored) before
  the call is sent.
* ``judgments.jsonl``: one line per completed reply, tied to its attempt: request
  fingerprint, raw reply, thinking trace, runtime, parse status and parsed fields. A
  completed reply ends the candidate, whatever its parse status; it is never re-requested
  and no call is ever repeated for quality.
* ``failures.jsonl``: calls that ended without a reply, tied to their attempt.
* ``MANIFEST.json`` (``freeze``): file hashes and counts. A frozen run cannot be resumed.

Transport policy: at most ``TRANSPORT_ATTEMPTS`` (3) sent calls per candidate, counted
across resumes from ``attempts.jsonl``. Failed calls are retried in the same session after
a short delay. A context rejection is deterministic and ends the candidate at once. When a
candidate exhausts its attempts the batch stops; resuming continues with the next one.

Fail-closed recovery: every line is written with one write, then flushed and fsynced. An
incomplete last line is moved to ``<file>.partial-<uuid>`` and the file truncated to its
last complete line. A started attempt without an outcome is ambiguous (the reply may have
been produced and lost), so the run refuses to continue until ``--record-interrupted``
records it as a failed, counted attempt. Any other inconsistency (an outcome without a
started attempt, two outcomes for one attempt, an attempt after a completed reply, more
than the limit) stops the run.

``--mirror-dir`` writes a complete snapshot of the run files to a second directory (for
example Google Drive on Colab) after every change, and before each call is sent. A snapshot
is complete only once its ``SNAPSHOT.json`` (file hashes) is in place. ``restore`` copies
the newest complete snapshot into an empty local run directory; a run whose local files are
not an extension of the newest snapshot, or that is missing while the mirror has snapshots,
is refused. A real-judge preflight also records the no-truncation context guard in
``context_guard.json``.

Split guard: every record of every ``--inputs`` file is placed by ticker with
``runner.load_split`` (the split policy of #72), before any candidate, model or run file is
touched. One TEST record refuses the whole command unless ``--allow-test`` is given, which is
for the final locked run after the method tag only. A missing or inconsistent split file, a
record without a ticker, a ticker in no split, or a record whose own metadata contradicts the
split file is an error. A real judge always uses the repository split file.

Dataset guard: a real run names its ``--dataset`` (``d3``: the pilot regression set;
``g2-dev``: official G2 DEV; ``g2-test``: locked). Pinned inputs and candidate runs must belong
to it, so D3 and G2 never share a run; dataset and split are part of the run identity, of the
preflight match and of the export completion file.

``export`` writes one verifier_output/1.1 record and one accounting line for every assigned
candidate of a frozen run (D-09). An invalid reply or a call without a reply is ABSTAIN with
VERIFIER_OUTPUT_INVALID. Export stops unless the assignments, the accounting and the records
name the same candidates once each. The records are the only source of verdicts; the accounting
explains them. A run frozen before D-09 is exported again under a new file name, without inference.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

from jsonschema import ValidationError

from src.generation.cache import SAFE_COMPONENT, load_frozen_run, run_path
from src.generation.contracts import (
    canonical_json,
    json_hash,
    sha256,
    strict_json,
    utc_now,
)
from src.generation.input_builder import (
    PILOT_PROMPT_SHA256,
    PILOT_SHA256,
    PILOT_VERSION,
)
from src.generation.mock_client import MockModelClient
from src.generation.model_client import GenerationConfig, ModelCallError
from src.generation.ollama_client import THINK_LEVELS, OllamaClient
from src.verifiers.b0_accept_all import write_outputs
from src.verifiers.llm_judge import (
    OUTPUT_VERSION,
    PROMPT_VERSION,
    VERIFIER_ID,
    build_messages,
    judge_view,
    llm_config,
    no_reply_judgment,
    parse_judgment,
    prompt_hash,
    runtime_record,
    to_verifier_output,
)
from src.verifiers.runner import SPLIT_FILE, load_split

RUN_FORMAT = "b1_judge_run/1"
NAMESPACES = ("mock", "preflight", "dev", "test")
DATASET_SPLITS = {"d3": "DEV", "g2-dev": "DEV", "g2-test": "TEST"}
VERIFIER_VERSION = "B1_v0.1"
JUDGE_MODEL = "gpt-oss:20b"
MOCK_JUDGE = "mock-b1-judge"
MOCK_REPLY = '{"verdict":"ACCEPT","reason_codes":[],"explanation_vi":"Phản hồi giả lập."}'
SEED = 20261209
DEFAULT_THINK = "low"
DEFAULT_NUM_CTX = 32768
DEFAULT_MAX_TOKENS = 4096
TIMEOUT_SECONDS = 900
TRANSPORT_ATTEMPTS = 3
RETRY_DELAYS = (5, 15)
JUDGMENTS, FAILURES, ATTEMPTS, RUN_FILE, MANIFEST, LOCK, GUARD, SNAPSHOT = (
    "judgments.jsonl", "failures.jsonl", "attempts.jsonl", "RUN.json", "MANIFEST.json", ".lock",
    "context_guard.json", "SNAPSHOT.json",
)
LOGS = (ATTEMPTS, JUDGMENTS, FAILURES)
GUARD_KEYS = ("model_id", "model_digest", "backend", "config")
PREFLIGHT_KEYS = (
    "verifier_id", "verifier_version", "model_id", "model_digest", "backend", "model_details", "prompt_version",
    "prompt_hash", "config", "transport_attempt_limit", "timeout_seconds", "dataset", "split", "split_map_hash",
    "visible_inputs", "candidate_runs",
)
SAFE_FILE = re.compile(r"[a-z_]+\.jsonl")
SNAPSHOT_DIR = re.compile(r"snap-(\d{6})")
_sleep = time.sleep
VOLATILE = ("created_at", "host")


class JudgeRunError(ValueError):
    """A judge run cannot start, resume, freeze or export."""


# ------------------------------------------------------------------ inputs


def _pin(spec, what):
    path, sep, digest = spec.rpartition("=")
    if not sep or not path or not digest:
        raise JudgeRunError(f"{what} expects PATH=SHA256, got {spec!r}")
    return Path(path), digest if digest.startswith("sha256:") else "sha256:" + digest


def load_inputs(specs):
    """Visible inputs by question_id from JSONL files, each pinned by its SHA-256."""
    records, pins = {}, []
    for spec in specs:
        path, expected = _pin(spec, "--inputs")
        blob = path.read_bytes()
        if sha256(blob) != expected:
            raise JudgeRunError(f"{path.name}: visible input SHA-256 differs from the pinned value")
        for number, line in enumerate(blob.decode("utf-8").splitlines(), 1):
            if not line.strip():
                continue
            where = f"{path.name}: visible input line {number}"
            try:
                record = strict_json(line)
            except (ValueError, RecursionError):
                raise JudgeRunError(f"{where} is not strict JSON") from None
            if not isinstance(record, dict) or not isinstance(record.get("question_id"), str):
                raise JudgeRunError(f"{where} has no question_id")
            if record["question_id"] in records:
                raise JudgeRunError(f"{where} repeats question_id {record['question_id']!r}")
            records[record["question_id"]] = record
        pins.append({"file_name": path.name, "sha256": expected})
    return records, pins


def _split_of_record(record, split_of):
    """The split of one visible input by its ticker; contradictory metadata is an error."""
    qid, context = record["question_id"], record.get("visible_context")
    ticker = context.get("ticker") if isinstance(context, dict) else None
    if not isinstance(ticker, str) or not ticker:
        raise JudgeRunError(f"question {qid!r} has no ticker, so its split is unknown")
    split = split_of.get(ticker)
    if split is None:
        raise JudgeRunError(f"question {qid!r}: ticker {ticker!r} is in no split")
    # table_id is "<ticker>_<statement>_<years>" in the project exports.
    table = context.get("table_id")
    table_ticker = table.split("_")[0] if isinstance(table, str) else ticker
    if table_ticker != ticker and table_ticker in split_of:
        raise JudgeRunError(f"question {qid!r}: table {table!r} does not belong to ticker {ticker!r}")
    for holder in (record, context):
        if "split" in holder and holder["split"] != split:
            raise JudgeRunError(f"question {qid!r} declares split {holder['split']!r}, the split file says {split}")
    return split


def check_split(inputs, split_file, *, allow_test=False):
    """``(split, split map hash)`` of the visible inputs; TEST is refused unless explicitly allowed."""
    try:
        split_of = load_split(split_file)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise JudgeRunError(f"split file {split_file} is missing or inconsistent: {exc!r}") from exc
    if not inputs:
        raise JudgeRunError("no visible inputs")
    found = Counter(_split_of_record(record, split_of) for record in inputs.values())
    if found["TEST"] and not allow_test:
        raise JudgeRunError(f"{found['TEST']} of {len(inputs)} visible inputs are TEST; TEST is locked: "
                            "--allow-test is only for the final run after the method tag")
    if len(found) != 1:
        raise JudgeRunError(f"visible inputs mix splits {dict(found)}; a judge run covers one split")
    # The mapping, not the file bytes: independent of checkout line endings and notes.
    return next(iter(found)), json_hash(split_of)


def check_dataset(dataset, split, input_pins, candidate_runs):
    """The pinned inputs and candidate runs belong to the named dataset (D3 and G2 never mix)."""
    if DATASET_SPLITS[dataset] != split:
        raise JudgeRunError(f"dataset {dataset} is {DATASET_SPLITS[dataset]}, but the visible inputs are {split}")
    if dataset == "d3":
        if any(pin["sha256"] != PILOT_SHA256 for pin in input_pins):
            raise JudgeRunError("dataset d3 accepts only the pinned pilot inputs")
        if any(run["dataset_version"] != PILOT_VERSION for run in candidate_runs):
            raise JudgeRunError(f"dataset d3 accepts only candidate runs of {PILOT_VERSION}")
        return
    if any(pin["sha256"] == PILOT_SHA256 for pin in input_pins) or any(
        run["dataset_version"] == PILOT_VERSION or run["prompt_version"] in PILOT_PROMPT_SHA256
        for run in candidate_runs
    ):
        raise JudgeRunError(f"dataset {dataset} refuses D3 pilot inputs, candidate runs and generator prompts")
    prompts = {(run["prompt_version"], run["prompt_hash"]) for run in candidate_runs}
    if len(prompts) != 1:
        raise JudgeRunError(f"candidate runs of {dataset} use different generator prompts: {sorted(prompts)}")


def load_candidates(run_specs):
    """Candidates of complete frozen runs pinned by manifest SHA-256 (as for B0)."""
    candidates, runs, seen = [], [], set()
    for spec in run_specs:
        path, expected = _pin(spec, "--run")
        manifest, digest, records = load_frozen_run(path, expected_manifest_hash=expected)
        if manifest.get("stop_reason") or manifest["stats"]["unattempted"]:
            raise JudgeRunError(f"{path}: not a complete frozen run")
        for record in records:
            if record["candidate_id"] in seen:
                raise JudgeRunError(f"duplicate candidate_id {record['candidate_id']!r} across runs")
            seen.add(record["candidate_id"])
            candidates.append(record)
        identity = manifest["identity"]
        runs.append({"run_id": identity["run_id"], "model_id": identity["model_id"], "namespace": manifest["namespace"],
                     "dataset_version": identity["dataset_version"], "prompt_version": identity["prompt_version"],
                     "prompt_hash": identity["prompt_hash"], "manifest_hash": digest, "candidates": len(records)})
    return candidates, runs


def stage_frozen_runs(source_root, dest_root, specs):
    """Copy frozen runs to ``<namespace>/<dataset_version>/<run_id>``; returns ``--run`` specs.

    candidate_run/2 manifests bind a run to that path. The source may be stored flat or under a
    symlink (a Drive shortcut), where ``load_frozen_run`` cannot open it, so each ``DIR=SHA256``
    is checked by its manifest hash and the target path comes from that manifest; the copy is
    then fully verified. The source is only read.
    """
    staged = []
    for spec in specs:
        rel, expected = _pin(spec, "--run")
        if rel.is_absolute() or ".." in rel.parts:
            raise JudgeRunError(f"{rel} must be a directory below the source root")
        source = Path(source_root) / rel
        blob = (source / MANIFEST).read_bytes()
        if sha256(blob) != expected:
            raise JudgeRunError(f"{rel}: manifest SHA-256 mismatch at the source")
        try:
            manifest = strict_json(blob.decode("utf-8"))
            identity, files = manifest["identity"], sorted(manifest["files"])
            target = run_path(Path(dest_root).resolve(), manifest["namespace"], identity["dataset_version"],
                              identity["run_id"])
        except (KeyError, TypeError) as exc:
            raise JudgeRunError(f"{rel}: not a candidate run manifest") from exc
        if not all(SAFE_FILE.fullmatch(name) for name in files):
            raise JudgeRunError(f"{rel}: unsafe file name in the manifest")
        if not target.exists():
            pending = target.with_name(f".{target.name}.staging-{uuid.uuid4().hex}")
            pending.mkdir(parents=True)
            try:
                for name in (MANIFEST, *files):
                    shutil.copyfile(source / name, pending / name)
                    if name != MANIFEST and sha256((pending / name).read_bytes()) != manifest["files"][name]:
                        raise JudgeRunError(f"{rel}: SHA-256 mismatch for {name}")
                os.rename(pending, target)
            except BaseException:
                shutil.rmtree(pending, ignore_errors=True)
                raise
        load_frozen_run(target, expected_manifest_hash=expected)
        staged.append(f"{target}={expected}")
    return staged


def _views(candidates, inputs):
    views = {}
    for candidate in candidates:
        record = inputs.get(candidate["question_id"])
        if record is None:
            raise JudgeRunError(f"no visible input for {candidate['question_id']}")
        views[candidate["cache_key"]] = judge_view(candidate, record)
    return views


# ------------------------------------------------------------------ judge client


def make_client(model, *, num_ctx, max_tokens, think, timeout_seconds):
    """Client, backend, model digest and full config record for the judge model."""
    config = GenerationConfig(temperature=0, seed=SEED, max_tokens=max_tokens)
    if model == MOCK_JUDGE:
        client = MockModelClient(model, default=MOCK_REPLY, default_config=config)
        record = {**client.config_record(), "think": think, "num_ctx": num_ctx, "format_mode": "prompt_json"}
        return client, {"name": "mock", "version": "b1/1"}, json_hash({"default": MOCK_REPLY}), record, None
    client = OllamaClient(model, default_config=config, num_ctx=num_ctx, format_mode="prompt_json",
                          timeout_seconds=timeout_seconds, think=think, retry_limit=0)
    backend, digest, show = client.describe()
    details = {"capabilities": show.get("capabilities"), "template_sha256": json_hash(show.get("template")),
               "advertised_parameters": show.get("parameters"), "details": show.get("details")}
    return client, backend, digest, client.config_record(model_details=show), details


def _call(client, messages):
    """One sent call: (reply fields, None) or (None, failure). The runner owns retries."""
    started = utc_now()
    try:
        response = client.generate(messages)
    except ModelCallError as error:
        attempts = getattr(error, "attempts", None) or [{
            "attempt": 1, "started_at": started, "latency_ms": None, "outcome": "backend_error",
            "http_status": None, "error_class": type(error).__name__, "error_body_base64": None,
        }]
        return None, {"http_attempts": attempts, "context_rejected": bool(getattr(error, "context_rejected", False))}
    runtime = dict(response.extra.get("runtime") or {})
    runtime.update(latency_ms=response.latency_ms, done_reason=response.finish_reason)
    if client.provider == "ollama":
        try:
            runtime["size_vram"], runtime["size"], runtime["context_length"] = client.placement()
        except (ModelCallError, ValueError, TypeError):
            pass  # Keep the completed reply when GPU telemetry is unavailable.
    attempts = response.extra.get("attempts") or [{
        "attempt": 1, "started_at": started, "latency_ms": response.latency_ms, "outcome": "response",
        "http_status": None, "error_class": None, "error_body_base64": None,
    }]
    return {"request_fingerprint": response.request_fingerprint, "raw_output": response.text,
            "thinking_text": response.extra.get("thinking_text"), "runtime": runtime_record(runtime),
            "attempts": attempts, "finish_reason": response.finish_reason}, None


# ------------------------------------------------------------------ run store


def _identity(record):
    return {key: value for key, value in record.items() if key not in VOLATILE}


def _append_line(path, record):
    blob = canonical_json(record) + b"\n"
    with path.open("ab") as stream:
        stream.write(blob)
        stream.flush()
        os.fsync(stream.fileno())


def _recover_partial(path):
    """Move an incomplete last line aside and truncate to the last complete line."""
    if not path.exists():
        return None
    blob = path.read_bytes()
    if not blob or blob.endswith(b"\n"):
        return None
    keep = blob.rfind(b"\n") + 1
    aside = path.with_name(f"{path.name}.partial-{uuid.uuid4().hex}")
    with aside.open("xb") as stream:
        stream.write(blob[keep:])
        stream.flush()
        os.fsync(stream.fileno())
    with path.open("r+b") as stream:
        stream.truncate(keep)
        stream.flush()
        os.fsync(stream.fileno())
    return aside


def _read_lines(path):
    if not path.exists():
        return []
    return [strict_json(line) for line in path.read_bytes().decode("utf-8").splitlines() if line]


def run_dir(out_root, namespace, run_id):
    if namespace not in NAMESPACES or not SAFE_COMPONENT.fullmatch(run_id):
        raise JudgeRunError("invalid namespace or run ID")
    return Path(out_root) / namespace / run_id


# ------------------------------------------------------------------ attempt ledger


def _ledger(path, assignments):
    """Per-candidate state from the logs; raises on any inconsistent or ambiguous state.

    Returns ``(states, orphan)``: ``states[key] = (state, sent, line)`` with state one of
    ``pending``, ``judged``, ``exhausted``, ``context_rejected``; ``orphan`` is the
    ``(key, attempt)`` of a started call without an outcome, or None.
    """
    order = set(assignments)
    started = {}
    for line in _read_lines(path / ATTEMPTS):
        key, number = line.get("candidate_cache_key"), line.get("attempt")
        if key not in order or line.get("event") != "started":
            raise JudgeRunError(f"inconsistent run state: unexpected attempt record for {key!r}")
        if number != len(started.get(key, [])) + 1:
            raise JudgeRunError(f"inconsistent run state: attempt numbers of {key} are not consecutive")
        started.setdefault(key, []).append(number)
    outcomes = {}
    for kind, name in (("reply", JUDGMENTS), ("failure", FAILURES)):
        for line in _read_lines(path / name):
            slot = (line.get("candidate_cache_key"), line.get("attempt"))
            if slot[1] not in started.get(slot[0], ()):
                raise JudgeRunError(f"inconsistent run state: {name} has an outcome without a started attempt "
                                    f"for {slot[0]!r}")
            if slot in outcomes:
                raise JudgeRunError(f"inconsistent run state: two outcomes for attempt {slot[1]} of {slot[0]}")
            outcomes[slot] = (kind, line)
    states, orphans = {}, []
    for key in assignments:
        numbers, sent, state, last = started.get(key, []), 0, "pending", None
        for number in numbers:
            if state != "pending":
                raise JudgeRunError(f"inconsistent run state: attempt {number} of {key} follows a final outcome")
            outcome = outcomes.get((key, number))
            if outcome is None:
                orphans.append((key, number))
                continue
            kind, last = outcome
            sent += 1 if kind == "reply" or last.get("sent", True) else 0
            if kind == "reply":
                state = "judged"
            elif last.get("context_rejected"):
                state = "context_rejected"
            elif sent >= TRANSPORT_ATTEMPTS:
                state = "exhausted"
        if sent > TRANSPORT_ATTEMPTS:
            raise JudgeRunError(f"inconsistent run state: {key} has more than {TRANSPORT_ATTEMPTS} sent calls")
        states[key] = (state, sent, last)
    if len(orphans) > 1 or (orphans and orphans[0][1] != started[orphans[0][0]][-1]):
        raise JudgeRunError(f"inconsistent run state: started attempts without outcomes: {orphans}")
    return states, (orphans[0] if orphans else None)


# ------------------------------------------------------------------ mirror snapshots


def _run_files(path):
    return sorted(f for f in path.iterdir() if f.is_file() and not f.name.startswith("."))


def _snapshots(target):
    complete, incomplete = [], []
    if target.is_dir():
        for entry in target.iterdir():
            match = SNAPSHOT_DIR.fullmatch(entry.name)
            if match and entry.is_dir():
                (complete if (entry / SNAPSHOT).is_file() else incomplete).append((int(match[1]), entry))
    return sorted(complete), sorted(incomplete)


def _mirror_target(mirror, namespace, run_id):
    return Path(mirror) / namespace / run_id


def _write_synced(path, blob):
    with path.open("xb") as stream:
        stream.write(blob)
        stream.flush()
        os.fsync(stream.fileno())


def _mirror(path, mirror):
    """Write a complete snapshot of the run files; SNAPSHOT.json is published last."""
    if mirror is None:
        return
    target = _mirror_target(mirror, path.parent.name, path.name)
    target.mkdir(parents=True, exist_ok=True)
    complete, incomplete = _snapshots(target)
    seq = max((number for number, _ in complete + incomplete), default=0) + 1
    snap = target / f"snap-{seq:06d}"
    snap.mkdir()
    files = {}
    for source in _run_files(path):
        blob = source.read_bytes()
        _write_synced(snap / source.name, blob)
        files[source.name] = sha256(blob)
    marker = snap / f".{SNAPSHOT}.tmp"
    _write_synced(marker, canonical_json({"seq": seq, "files": files, "written_at": utc_now()}) + b"\n")
    os.replace(marker, snap / SNAPSHOT)
    for number, entry in complete + incomplete:
        if number < seq - 1:
            shutil.rmtree(entry)


def _verified_snapshot(snap):
    record = strict_json((snap / SNAPSHOT).read_text(encoding="utf-8"))
    names = {f.name for f in _run_files(snap)} - {SNAPSHOT}
    if not isinstance(record, dict) or set(record.get("files", {})) != names:
        raise JudgeRunError(f"mirror snapshot {snap} does not match its SNAPSHOT.json")
    blobs = {name: (snap / name).read_bytes() for name in names}
    if any(sha256(blob) != record["files"][name] for name, blob in blobs.items()):
        raise JudgeRunError(f"mirror snapshot {snap} fails its SHA-256 check")
    return blobs


def _check_mirror(path, mirror):
    """Refuse a local run that is missing, behind or divergent from its newest snapshot."""
    complete, _ = _snapshots(_mirror_target(mirror, path.parent.name, path.name))
    if not complete:
        return
    if not (path / RUN_FILE).exists():
        raise JudgeRunError("the mirror holds snapshots of this run but the local run is missing; "
                            "use the restore command first")
    for name, blob in _verified_snapshot(complete[-1][1]).items():
        local = path / name
        current = local.read_bytes() if local.exists() else None
        appended = name in LOGS and current is not None and current.startswith(blob)
        if current != blob and not appended:
            raise JudgeRunError(f"local {name} is behind or diverges from mirror snapshot {complete[-1][0]}")


def restore(mirror, out_root, namespace, run_id):
    """Copy the newest complete mirror snapshot into an empty local run directory."""
    path = run_dir(out_root, namespace, run_id)
    if path.exists() and any(path.iterdir()):
        raise JudgeRunError(f"{path} is not empty; restore only into a missing or empty run directory")
    complete, incomplete = _snapshots(_mirror_target(mirror, namespace, run_id))
    if not complete:
        raise JudgeRunError("the mirror has no complete snapshot of this run")
    seq, snap = complete[-1]
    blobs = _verified_snapshot(snap)
    path.mkdir(parents=True, exist_ok=True)
    for name, blob in blobs.items():
        _write_synced(path / name, blob)
    return {"run_dir": str(path), "restored_from": str(snap), "seq": seq, "files": sorted(blobs),
            "newer_incomplete_snapshots": [str(entry) for number, entry in incomplete if number > seq]}


# ------------------------------------------------------------------ context guard and preflight


def _guard_identity(identity):
    return json_hash({key: identity[key] for key in GUARD_KEYS})


def _validate_guard(path, identity):
    """The persisted no-truncation guard must exist, parse, pass and match the configuration."""
    target = path / GUARD
    if not target.exists():
        raise JudgeRunError(f"context guard {target} is missing")
    blob = target.read_bytes()
    try:
        [guard] = [strict_json(line) for line in blob.decode("utf-8").splitlines() if line]
    except (ValueError, RecursionError, UnicodeDecodeError):
        raise JudgeRunError(f"context guard {target} is not a single strict JSON record") from None
    if not isinstance(guard, dict) or guard.get("check") != "no_truncation" or type(guard.get("passed")) is not bool:
        raise JudgeRunError(f"context guard {target} is not a no_truncation record")
    if guard.get("guard_identity_hash") != _guard_identity(identity):
        raise JudgeRunError(f"context guard {target} was recorded for another model or configuration")
    if not guard["passed"]:
        raise JudgeRunError("context guard failed: the server did not reject an oversized prompt; "
                            "inference is blocked for this configuration")
    return sha256(blob)


def _guard_status(path):
    try:
        lines = _read_lines(path / GUARD)
    except (ValueError, RecursionError, UnicodeDecodeError):
        return "invalid"
    if not lines:
        return "absent"
    if len(lines) != 1 or not isinstance(lines[0], dict) or type(lines[0].get("passed")) is not bool:
        return "invalid"
    return "passed" if lines[0]["passed"] else "failed"


def _check_preflight(out_root, run_id, identity):
    """A completed, configuration-matching preflight with a passing guard and no truncation."""
    if not run_id:
        raise JudgeRunError("a DEV run requires --preflight-run-id naming a successful preflight")
    path = run_dir(out_root, "preflight", run_id)
    if not (path / RUN_FILE).exists():
        raise JudgeRunError(f"preflight {path} does not exist")
    if (path / LOCK).exists():
        raise JudgeRunError(f"preflight {path} is locked by a writer")
    run_blob = (path / RUN_FILE).read_bytes()
    stored = strict_json(run_blob.decode("utf-8"))
    changed = [key for key in PREFLIGHT_KEYS if stored.get(key) != identity.get(key)]
    if changed:
        raise JudgeRunError(f"preflight {run_id} used a different configuration: {', '.join(changed)}")
    guard_sha = _validate_guard(path, identity)
    for name in LOGS:
        blob = (path / name).read_bytes() if (path / name).exists() else b""
        if blob and not blob.endswith(b"\n"):
            raise JudgeRunError(f"preflight {name} ends with an incomplete line")
    states, orphan = _ledger(path, stored["assignments"])
    if orphan is not None or any(state != "judged" for state, _, _ in states.values()):
        raise JudgeRunError(f"preflight {run_id} did not judge every assigned candidate: "
                            f"{dict(Counter(state for state, _, _ in states.values()))}")
    lines = [line for _, _, line in states.values()]
    if any(line["parse_status"] == "TRUNCATED" for line in lines):
        raise JudgeRunError(f"preflight {run_id} has truncated replies; raise max_tokens or num_ctx")
    if not _context_ok(lines, identity["config"].get("num_ctx")):
        contexts = [line["runtime"].get("context_length") for line in lines]
        raise JudgeRunError(f"preflight {run_id} did not report context_length {identity['config'].get('num_ctx')} "
                            f"for every reply: {contexts}; ran with context_length values "
                            f"not num_ctx {identity['config'].get('num_ctx')}")
    return {"run_id": run_id, "run_sha256": sha256(run_blob), "guard_sha256": guard_sha}


# ------------------------------------------------------------------ run


def judge(args):
    """Start or resume a run; returns a summary dict."""
    if args.model == MOCK_JUDGE and args.namespace != "mock":
        raise JudgeRunError("the mock judge writes only to the mock namespace")
    if args.model != MOCK_JUDGE and args.namespace == "mock":
        raise JudgeRunError("a real judge never writes to the mock namespace")
    if args.model != MOCK_JUDGE and args.split_file is not None:
        raise JudgeRunError("--split-file is only for the mock judge; a real judge uses the repository split file")
    if args.model != MOCK_JUDGE and args.dataset is None:
        raise JudgeRunError(f"a real judge requires --dataset, one of {', '.join(DATASET_SPLITS)}")
    inputs, input_pins = load_inputs(args.inputs)
    split, split_map_hash = check_split(inputs, args.split_file or SPLIT_FILE, allow_test=args.allow_test)
    if args.namespace == "dev" and split == "TEST":
        args.namespace = "test"
    candidates, candidate_runs = load_candidates(args.run)
    if args.dataset is not None:
        check_dataset(args.dataset, split, input_pins, candidate_runs)
    if args.largest_first:
        candidates.sort(key=lambda c: -len(canonical_json(inputs.get(c["question_id"], {}))))
    if args.limit is not None:
        candidates = candidates[:args.limit]
    views = _views(candidates, inputs)
    client, backend, digest, config, details = make_client(
        args.model, num_ctx=args.num_ctx, max_tokens=args.max_tokens, think=args.think,
        timeout_seconds=args.timeout_seconds,
    )
    if args.expected_model_digest and digest != args.expected_model_digest:
        raise JudgeRunError(f"judge model digest {digest} differs from the pinned value")
    identity = {
        "run_format": RUN_FORMAT, "namespace": args.namespace, "run_id": args.run_id,
        "verifier_id": VERIFIER_ID, "verifier_version": VERIFIER_VERSION, "model_id": args.model,
        "model_digest": digest, "backend": backend, "model_details": details,
        "prompt_version": PROMPT_VERSION, "prompt_hash": prompt_hash(), "config": config,
        "transport_attempt_limit": TRANSPORT_ATTEMPTS, "timeout_seconds": args.timeout_seconds,
        "dataset": args.dataset or "mock", "split": split, "split_map_hash": split_map_hash,
        "visible_inputs": input_pins, "candidate_runs": candidate_runs,
        "assignments": [c["cache_key"] for c in candidates],
    }
    if args.namespace in ("dev", "test"):
        identity["preflight"] = _check_preflight(args.out_root, args.preflight_run_id, identity)
    path = run_dir(args.out_root, args.namespace, args.run_id)
    path.mkdir(parents=True, exist_ok=True)
    if (path / MANIFEST).exists():
        raise JudgeRunError(f"{path} is frozen")
    lock = path / LOCK
    if args.takeover_lock:
        lock.unlink(missing_ok=True)
    try:
        lock.open("x").close()
    except FileExistsError:
        raise JudgeRunError(f"{lock} exists: another process may be writing; use --takeover-lock only "
                            "after checking that none is") from None
    try:
        if args.mirror_dir is not None:
            _check_mirror(path, args.mirror_dir)
        return _judge_locked(path, identity, candidates, views, client, args)
    finally:
        lock.unlink(missing_ok=True)


def _judge_locked(path, identity, candidates, views, client, args):
    mirror = args.mirror_dir
    run_file = path / RUN_FILE
    if run_file.exists():
        stored = strict_json(run_file.read_text(encoding="utf-8"))
        if _identity(stored) != identity:
            changed = sorted(k for k in set(stored) | set(identity)
                             if k not in VOLATILE and stored.get(k) != identity.get(k))
            raise JudgeRunError(f"resumed run identity differs in: {', '.join(changed)}")
    else:
        record = {**identity, "created_at": utc_now(),
                  "host": {"platform": platform.platform(), "python": platform.python_version()}}
        write_outputs(run_file, [record])
        _mirror(path, mirror)
    if args.namespace == "preflight":
        if not (path / GUARD).exists():
            guard = {**client.probe_context_guard(), "guard_identity_hash": _guard_identity(identity),
                     "recorded_at": utc_now()}
            write_outputs(path / GUARD, [guard])
            _mirror(path, mirror)
        _validate_guard(path, identity)
    recovered = [str(aside) for aside in map(_recover_partial, (path / name for name in LOGS)) if aside]
    states, orphan = _ledger(path, identity["assignments"])
    by_key = {c["cache_key"]: c for c in candidates}
    if orphan is not None:
        key, number = orphan
        if not args.record_interrupted:
            raise JudgeRunError(
                f"attempt {number} for {by_key[key]['candidate_id']} was started but has no recorded outcome: "
                "the call may have produced a reply that was lost. Rerun with --record-interrupted to record "
                "it as a failed attempt that counts toward the limit.")
        _append_line(path / FAILURES, {**_base(by_key[key]), "attempt": number, "sent": True,
                                       "interrupted": True, "context_rejected": False, "http_attempts": [],
                                       "failed_at": utc_now()})
        recovered.append(f"interrupted attempt {number} of {key} recorded")
        states, orphan = _ledger(path, identity["assignments"])
    if recovered:
        _mirror(path, mirror)
    judged = 0
    for candidate in candidates:
        key = candidate["cache_key"]
        state, sent, _ = states[key]
        retried = False
        while state == "pending":
            if retried:
                _sleep(RETRY_DELAYS[min(sent, len(RETRY_DELAYS)) - 1])
            number = len(_read_attempts(path, key)) + 1
            _append_line(path / ATTEMPTS, {**_base(candidate), "event": "started", "attempt": number,
                                           "started_at": utc_now()})
            try:
                _mirror(path, mirror)
            except OSError:
                _append_line(path / FAILURES, {**_base(candidate), "attempt": number, "sent": False,
                                               "interrupted": False, "context_rejected": False,
                                               "http_attempts": [], "failed_at": utc_now()})
                raise
            reply, failure = _call(client, build_messages(views[key]))
            if failure is None:
                parsed = parse_judgment(reply["raw_output"], finish_reason=reply.pop("finish_reason"))
                _append_line(path / JUDGMENTS, {**_base(candidate), "attempt": number, **reply, **parsed,
                                                "judged_at": utc_now()})
                judged += 1
            else:
                _append_line(path / FAILURES, {**_base(candidate), "attempt": number, "sent": True,
                                               "interrupted": False, **failure, "failed_at": utc_now()})
            _mirror(path, mirror)
            state, sent, _ = _ledger(path, identity["assignments"])[0][key]
            retried = True
        if retried and state == "exhausted":
            raise JudgeRunError(f"judge calls for {candidate['candidate_id']} failed {TRANSPORT_ATTEMPTS} times; "
                                "the batch stopped. Check the backend; resuming continues with the next candidate")
    return _summary(path, identity, judged, recovered)


def _base(candidate):
    return {"candidate_id": candidate["candidate_id"], "question_id": candidate["question_id"],
            "candidate_cache_key": candidate["cache_key"], "candidate_run_id": candidate["run_id"]}


def _read_attempts(path, key):
    return [line for line in _read_lines(path / ATTEMPTS) if line["candidate_cache_key"] == key]


def _counts(path, identity):
    states, orphan = _ledger(path, identity["assignments"])
    lines = _read_lines(path / JUDGMENTS)
    return {
        "assigned": len(identity["assignments"]),
        "by_state": dict(Counter(state for state, _, _ in states.values())),
        "sent_calls": sum(sent for _, sent, _ in states.values()),
        "failed_calls": len(_read_lines(path / FAILURES)),
        "by_parse_status": dict(Counter(line["parse_status"] for line in lines)),
        "by_verdict": dict(Counter(line["verdict"] for line in lines if line["verdict"])),
        "truncated": sum(line["parse_status"] == "TRUNCATED" for line in lines),
    }, states, orphan


def _context_ok(lines, num_ctx):
    """Every reply reports an integer context_length equal to num_ctx; missing values never pass."""
    return bool(lines) and type(num_ctx) is int and all(
        type(line["runtime"].get("context_length")) is int and line["runtime"]["context_length"] == num_ctx
        for line in lines)


def _placement(lines, num_ctx=None):
    """Observed GPU placement and context length from the judged calls."""
    runtimes = [line["runtime"] for line in lines]
    observed = {name: sorted({r.get(name) for r in runtimes} - {None}) for name in ("size_vram", "size")}
    # context_length keeps missing (None) and malformed values so that they stay visible.
    distinct = {repr(r.get("context_length")): r.get("context_length") for r in runtimes}
    observed["context_length"] = [distinct[key] for key in sorted(distinct)]
    return {**observed, "context_ok": _context_ok(lines, num_ctx),
            "unreported": sum(r.get("size_vram") is None or r.get("size") is None for r in runtimes),
            "fully_on_gpu": bool(runtimes) and all(
                r.get("size_vram") is not None and r.get("size_vram") == r.get("size") for r in runtimes)}


def _summary(path, identity, judged, recovered):
    counts, _, _ = _counts(path, identity)
    lines = _read_lines(path / JUDGMENTS)
    return {"run_dir": str(path), "dataset": identity["dataset"], "split": identity["split"],
            "judged_now": judged, **counts, "recovered": recovered,
            "guard": _guard_status(path), "preflight": identity.get("preflight"),
            "placement": _placement(lines, identity["config"].get("num_ctx")),
            "max_prompt_tokens": max((line["runtime"]["prompt_eval_count"] or 0 for line in lines), default=None),
            "max_output_tokens": max((line["runtime"]["eval_count"] or 0 for line in lines), default=None)}


def freeze(path):
    path = Path(path)
    identity = strict_json((path / RUN_FILE).read_text(encoding="utf-8"))
    if (path / LOCK).exists():
        raise JudgeRunError("the run is locked by a writer")
    for name in LOGS:
        blob = (path / name).read_bytes() if (path / name).exists() else b""
        if blob and not blob.endswith(b"\n"):
            raise JudgeRunError(f"{name} ends with an incomplete line; resume the run before freezing")
    counts, states, orphan = _counts(path, identity)
    if orphan is not None or any(state == "pending" for state, _, _ in states.values()):
        pending = sum(state == "pending" for state, _, _ in states.values())
        raise JudgeRunError(f"run is incomplete: {pending} of {counts['assigned']} candidates pending"
                            + (", one interrupted attempt unrecorded" if orphan else ""))
    files = {f.name: sha256(f.read_bytes()) for f in _run_files(path) if f.name != MANIFEST}
    manifest = {
        "manifest_version": RUN_FORMAT, "run_id": identity["run_id"], "namespace": identity["namespace"],
        "identity_hash": json_hash(_identity(identity)), "files": files, "frozen_at": utc_now(),
        "counts": counts,
    }
    write_outputs(path / MANIFEST, [manifest])
    return {"manifest": str(path / MANIFEST), "manifest_hash": sha256((path / MANIFEST).read_bytes()), **counts}


def load_frozen_judge_run(path, expected_manifest_hash):
    path = Path(path)
    blob = (path / MANIFEST).read_bytes()
    if sha256(blob) != expected_manifest_hash:
        raise JudgeRunError("judge run manifest SHA-256 differs from the pinned value")
    manifest = strict_json(blob.decode("utf-8").strip())
    if not isinstance(manifest, dict) or manifest.get("manifest_version") != RUN_FORMAT:
        raise JudgeRunError("unsupported judge run manifest")
    for name, digest in manifest["files"].items():
        if sha256((path / name).read_bytes()) != digest:
            raise JudgeRunError(f"SHA-256 mismatch for {name}")
    identity = strict_json((path / RUN_FILE).read_text(encoding="utf-8"))
    if json_hash(_identity(identity)) != manifest["identity_hash"]:
        raise JudgeRunError("judge run identity does not match its manifest")
    return manifest, identity, _read_lines(path / JUDGMENTS)


ACCOUNTING_FORMAT = "b1_accounting/2"
EXPORT_FORMAT = "b1_export/2"


def _check_coverage(assigned, rows, outputs):
    """Assignments, accounting and verifier outputs name the same candidates, once each."""
    for name, ids in (("accounting", [row["candidate_id"] for row in rows]),
                      ("verifier outputs", [output["candidate_id"] for output in outputs])):
        repeated = sorted(cid for cid, count in Counter(ids).items() if count > 1)
        if repeated or set(ids) != set(assigned) or len(ids) != len(assigned):
            raise JudgeRunError(f"{name} must cover each assigned candidate exactly once: {len(ids)} records for "
                                f"{len(assigned)} assigned, repeated {repeated}")


def export(path, expected_manifest_hash, run_specs, out, accounting=None):
    """One verifier_output/1.1 record and one accounting line per assigned candidate."""
    manifest, identity, _ = load_frozen_judge_run(path, expected_manifest_hash)
    candidates, runs = load_candidates(run_specs)
    pinned = [(r["run_id"], r["manifest_hash"]) for r in identity["candidate_runs"]]
    if [(r["run_id"], r["manifest_hash"]) for r in runs] != pinned:
        raise JudgeRunError("candidate runs differ from those the judge run pinned")
    by_key = {c["cache_key"]: c for c in candidates}
    states, orphan = _ledger(Path(path), identity["assignments"])
    if orphan is not None or any(state == "pending" for state, _, _ in states.values()):
        raise JudgeRunError("frozen judge run is incomplete")
    run = {"verifier_version": identity["verifier_version"], "model_id": identity["model_id"],
           "model_digest": identity["model_digest"], "prompt_version": identity["prompt_version"],
           "prompt_hash": identity["prompt_hash"], "config": llm_config(identity["config"])}
    accounting = Path(accounting) if accounting else Path(out).with_name(Path(out).stem + ".accounting.jsonl")
    outputs, rows = [], []
    for key in identity["assignments"]:
        candidate, (state, sent, line) = by_key[key], states[key]
        if state == "judged" and line["parse_status"] == "OK":
            outcome = "VERDICT"
        else:
            outcome = {"judged": "INVALID_OUTPUT", "exhausted": "TRANSPORT_EXHAUSTED",
                       "context_rejected": "CONTEXT_REJECTED"}[state]
        judgment = line if state == "judged" else no_reply_judgment(line, outcome)
        outputs.append(to_verifier_output(candidate, judgment, run, created_at=manifest["frozen_at"]))
        rows.append({
            "accounting_format": ACCOUNTING_FORMAT, "verifier_id": VERIFIER_ID,
            "verifier_version": identity["verifier_version"], "judge_manifest_hash": expected_manifest_hash,
            "candidate_id": candidate["candidate_id"], "question_id": candidate["question_id"],
            "candidate_cache_key": key, "outcome": outcome, "sent_calls": sent,
            "verdict": line["verdict"] if outcome == "VERDICT" else None,
            "reason_codes": line["reason_codes"] if outcome == "VERDICT" else None,
            "parse_status": judgment["parse_status"], "parse_error": judgment["parse_error"],
        })
    if len(rows) != manifest["counts"]["assigned"]:
        raise JudgeRunError("the frozen run counts another number of assigned candidates")
    _check_coverage([by_key[key]["candidate_id"] for key in identity["assignments"]], rows, outputs)
    completion = Path(out).with_name(Path(out).stem + ".export.json")
    published = {}
    published["accounting"] = _publish(accounting, rows)
    published["verifier_outputs"] = _publish(out, outputs)
    by_outcome = dict(Counter(row["outcome"] for row in rows))
    operational = len(rows) - by_outcome.get("VERDICT", 0)
    marker = {
        "export_format": EXPORT_FORMAT, "complete": True, "verifier_id": VERIFIER_ID,
        "judge_run_id": identity["run_id"], "judge_manifest_hash": expected_manifest_hash,
        "dataset": identity["dataset"], "split": identity["split"],
        "candidate_runs": identity["candidate_runs"], "exported_as_of": manifest["frozen_at"],
        "verifier_outputs": {"file": Path(out).name, "sha256": published["verifier_outputs"][1],
                             "records": len(outputs), "schema_version": OUTPUT_VERSION},
        "accounting": {"file": accounting.name, "sha256": published["accounting"][1], "records": len(rows)},
        "assigned": len(rows), "by_outcome": by_outcome, "operational_failures": operational,
    }
    published["completion"] = _publish(completion, [marker])
    return {"written": str(out), "accounting": str(accounting), "completion": str(completion),
            "files": {name: state for name, (state, _) in published.items()}, "assigned": len(rows),
            "verifier_outputs": len(outputs), "by_outcome": by_outcome,
            "operational_failures": operational,
            "verdicts": dict(Counter(o["verdict"] for o in outputs))}


def _jsonl_bytes(records):
    """The exact bytes write_outputs publishes for these records."""
    return b"".join(json.dumps(r, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n" for r in records)


def _publish(path, records):
    """Publish atomically, or reuse an existing file only if its bytes are identical."""
    path, blob = Path(path), _jsonl_bytes(records)
    if path.exists():
        if path.read_bytes() != blob:
            raise JudgeRunError(f"{path} exists with different content; it is never overwritten")
        return "reused", sha256(blob)
    write_outputs(path, records)
    return "published", sha256(blob)


# ------------------------------------------------------------------ CLI


def _think(value):
    if value in ("true", "false"):
        return value == "true"
    if value in THINK_LEVELS:
        return value
    raise argparse.ArgumentTypeError("expected low, medium, high, true or false")


def _positive(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def main(argv=None):
    ap = argparse.ArgumentParser(description="B1 LLM-as-a-Judge over frozen candidate runs.")
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("preflight", "run"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--run", action="append", required=True, metavar="DIR=MANIFEST_HASH")
        cmd.add_argument("--inputs", action="append", required=True, metavar="PATH=SHA256",
                         help="visible inputs JSONL (repeatable)")
        cmd.add_argument("--dataset", choices=tuple(DATASET_SPLITS), help="required for a real judge")
        cmd.add_argument("--allow-test", action="store_true",
                         help="required for TEST inputs: the final locked run, after the method tag only")
        cmd.add_argument("--split-file", type=Path, help="mock judge only; default: the repository split file")
        cmd.add_argument("--run-id", required=True)
        cmd.add_argument("--out-root", type=Path, default=Path("outputs") / "b1")
        cmd.add_argument("--model", default=JUDGE_MODEL, choices=(JUDGE_MODEL, MOCK_JUDGE))
        cmd.add_argument("--expected-model-digest")
        cmd.add_argument("--think", type=_think, default=DEFAULT_THINK)
        cmd.add_argument("--num-ctx", type=_positive, default=DEFAULT_NUM_CTX)
        cmd.add_argument("--max-tokens", type=_positive, default=DEFAULT_MAX_TOKENS)
        cmd.add_argument("--timeout-seconds", type=_positive, default=TIMEOUT_SECONDS)
        cmd.add_argument("--limit", type=_positive, default=2 if name == "preflight" else None)
        cmd.add_argument("--mock", action="store_true", help="use the mock judge and the mock namespace")
        cmd.add_argument("--takeover-lock", action="store_true")
        cmd.add_argument("--mirror-dir", type=Path, help="write a snapshot of the run here after every change")
        cmd.add_argument("--record-interrupted", action="store_true",
                         help="record a started attempt without an outcome as a failed, counted attempt")
        if name == "run":
            cmd.add_argument("--preflight-run-id", help="successful preflight required before a DEV run")
    frz = sub.add_parser("freeze")
    frz.add_argument("--run-dir", type=Path, required=True)
    exp = sub.add_parser("export")
    exp.add_argument("--run-dir", type=Path, required=True)
    exp.add_argument("--expected-manifest-hash", required=True)
    exp.add_argument("--run", action="append", required=True, metavar="DIR=MANIFEST_HASH")
    exp.add_argument("--out", type=Path, required=True)
    exp.add_argument("--accounting", type=Path, help="default: <out stem>.accounting.jsonl")
    stg = sub.add_parser("stage")
    stg.add_argument("--from-root", type=Path, required=True, help="candidate cache root holding the frozen runs")
    stg.add_argument("--to-root", type=Path, required=True)
    stg.add_argument("--run", action="append", required=True, metavar="DIR=SHA256",
                     help="run directory below --from-root, flat or in the cache layout")
    rst = sub.add_parser("restore")
    rst.add_argument("--mirror-dir", type=Path, required=True)
    rst.add_argument("--out-root", type=Path, default=Path("outputs") / "b1")
    rst.add_argument("--namespace", choices=NAMESPACES, required=True)
    rst.add_argument("--run-id", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command in ("preflight", "run"):
            args.largest_first = args.command == "preflight"
            args.preflight_run_id = getattr(args, "preflight_run_id", None)
            if args.mock:
                args.model, args.namespace = MOCK_JUDGE, "mock"
            else:
                args.namespace = "preflight" if args.command == "preflight" else "dev"
            if args.num_ctx <= args.max_tokens:
                raise JudgeRunError("--num-ctx must exceed --max-tokens")
            summary = judge(args)
        elif args.command == "freeze":
            summary = freeze(args.run_dir)
        elif args.command == "stage":
            summary = {"runs": stage_frozen_runs(args.from_root, args.to_root, args.run)}
        elif args.command == "restore":
            summary = restore(args.mirror_dir, args.out_root, args.namespace, args.run_id)
        else:
            summary = export(args.run_dir, args.expected_manifest_hash, args.run, args.out, args.accounting)
    except (OSError, ValueError, ValidationError, ModelCallError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
