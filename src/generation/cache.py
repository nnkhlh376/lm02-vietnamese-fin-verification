"""Immutable run caches shared by B0, B1, B2 and P1."""

import os
import re
import stat
from collections import Counter
from datetime import datetime
from threading import Lock

from src.generation.contracts import (
    CACHE_CANDIDATE_VERSIONS,
    FORMATS,
    PINNED_SOURCES,
    PINNED_SPLITS,
    canonical_json,
    json_hash,
    read_candidate,
    schema_validator,
    sha256,
    strict_json,
    utc_now,
)
from src.generation.parse_output import STATUSES

IDENTITY_FIELDS = (
    "dataset_version", "input_hash", "question_id", "model_id", "model_digest",
    "backend", "prompt_version", "prompt_hash", "config", "run_id",
)
COMMON_FIELDS = tuple(field for field in IDENTITY_FIELDS if field not in {"question_id", "input_hash"})
FILES = ("candidates.jsonl", "attempts.jsonl")
CHECKS_FILE = "preflight_checks.jsonl"
MANIFEST_FIELDS = {"manifest_version", "namespace", "identity", "config_hash", "assigned_inputs", "files", "stats"}
MANIFEST_V2_FIELDS = {"started_at", "frozen_at", "assignment_list_hash", "outcomes", "preflight_checks"}
NAMESPACES = {"mock", "fixture", "official", "preflight"}
TRUSTED_NAMESPACES = {"official", "preflight"}
SAFE_COMPONENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}")
WINDOWS_DEVICE = re.compile(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$")


def candidate_key(record):
    return json_hash({"key_version": "cache/1", **{key: record[key] for key in IDENTITY_FIELDS}})


def run_path(root, namespace, dataset_version, run_id):
    if namespace not in NAMESPACES or any(
        not SAFE_COMPONENT.fullmatch(part) or WINDOWS_DEVICE.fullmatch(part)
        for part in (dataset_version, run_id)
    ):
        raise ValueError("invalid cache namespace, dataset version, or run ID")
    if namespace == "official" and dataset_version.lower().startswith("fixture_"):
        raise ValueError("fixture dataset versions are reserved for nonofficial runs")
    path = root / namespace / dataset_version / run_id
    if path.resolve() != path.absolute():
        raise ValueError("cache path must be unaliased")
    return path


def _namespace(record):
    if record["candidate_kind"] == "mock":
        return "mock"
    return "fixture" if record["input_source"] == "fixture" else "official"


def _lines(blob):
    return [strict_json(line) for line in blob.decode("utf-8").split("\n") if line]


def _check_attempts(attempts):
    validator = schema_validator("candidate").evolve(schema={
        "$ref": "#/$defs/attempt", "$defs": schema_validator("candidate").schema["$defs"]
    })
    if not 1 <= len(attempts) <= 3:
        raise ValueError("attempts must contain one initial request and at most two retries")
    for number, attempt in enumerate(attempts, 1):
        validator.validate(attempt)
        if attempt["attempt"] != number:
            raise ValueError("attempts are out of order")
    if any(attempt["outcome"] != "transport_error" for attempt in attempts[:-1]):
        raise ValueError("attempts can only follow a transport failure")


def _check_candidate(record, entry, expected, namespace):
    if record.get("schema_version") not in CACHE_CANDIDATE_VERSIONS:
        raise ValueError("run caches require candidate/1.0 or candidate/1.1 records")
    read_candidate(record)
    expected_namespace = _namespace(record)
    if namespace == "preflight" and record["input_source"] in PINNED_SOURCES and expected_namespace == "official":
        expected_namespace = "preflight"
    if (
        expected_namespace != namespace or record["request_attempts"] != len(entry["attempts"])
        or record["attempts"] != entry["attempts"] or record["cache_key"] != entry["cache_key"]
        or record["candidate_id"] != entry["cache_key"] or candidate_key(record) != entry["cache_key"]
        or any(record[key] != expected[key] for key in IDENTITY_FIELDS)
    ):
        raise ValueError("candidate does not match its cache identity, namespace or attempt log")


def _summarize(assigned, records, logs):
    statuses = Counter(record["parse_status"] for record in records)
    attempts = Counter(attempt["outcome"] for log in logs for attempt in log["attempts"])
    final = Counter(log["attempts"][-1]["outcome"] for log in logs)
    attempt_count = sum(attempts.values())
    return {
        "assigned": assigned, "responses": len(records), "unattempted": assigned - len(logs),
        "by_parse_status": {status: statuses[status] for status in STATUSES},
        "attempt_count": attempt_count, "transport_failed_attempts": attempts["transport_error"],
        "transport_failure_rate": attempts["transport_error"] / attempt_count if attempt_count else None,
        "transport_exhausted_inputs": final["transport_error"],
        "backend_failed_inputs": final["backend_error"], "backend_failed_attempts": attempts["backend_error"],
        "end_to_end_success_rate": statuses["OK"] / assigned,
    }


def _assignments(identity, assigned):
    return {
        item["question_id"]: {**identity, "question_id": item["question_id"], "input_hash": item["input_hash"]}
        for item in assigned
    }


def _outcomes(assigned, records, logs):
    by_question = {record["question_id"]: record["parse_status"] for record in records}
    terminal = {entry["question_id"]: entry["attempts"][-1]["outcome"] for entry in logs}
    return {
        qid: by_question.get(qid, terminal.get(qid, "unattempted"))
        for qid in assigned
    }


class RunCache:
    """A single writer owns a new directory. An unfinished run cannot be reopened."""

    def __init__(
        self, root, namespace, identity, assigned, *, mode, preflight_manifest_hash=None,
        host=None, dataset=None, contracts=None, full_roster_gate=None, official_admission=None,
    ):
        self.identity = {key: identity[key] for key in COMMON_FIELDS}
        self.assigned = _assignments(self.identity, assigned)
        if not self.assigned or len(self.assigned) != len(assigned):
            raise ValueError("run assignments must have unique question IDs")
        self.namespace = namespace
        self.mode = mode
        self.preflight_manifest_hash = preflight_manifest_hash
        self.host = host
        self.dataset = dataset
        self.contracts = contracts
        self.full_roster_gate = full_roster_gate
        self.official_admission = official_admission
        self.assignment_list = strict_json(canonical_json(assigned).decode("utf-8"))
        self.started_at = utc_now()
        self.manifest_hash = None
        self.records, self.logs = [], []
        self.keys = set()
        self.sealed = False
        self.lock = Lock()
        self.path = run_path(root, namespace, identity["dataset_version"], identity["run_id"])
        self.path.mkdir(parents=True, exist_ok=False)
        for filename in FILES:
            (self.path / filename).touch(exist_ok=False)

    def _require_open(self):
        if self.sealed or (self.path / "MANIFEST.json").exists():
            raise FileExistsError("run is frozen")

    def write(self, question_id, attempts, record=None):
        with self.lock:
            self._require_open()
            expected = self.assigned[question_id]
            key = candidate_key(expected)
            if key in self.keys:
                raise FileExistsError("assignment already has an outcome")
            _check_attempts(attempts)
            if len(attempts) > self.identity["config"]["retry_limit"] + 1:
                raise ValueError("attempt count exceeds the configured retry limit")
            entry = {"question_id": question_id, "cache_key": key, "attempts": attempts}
            if (record is not None) != (attempts[-1]["outcome"] == "response"):
                raise ValueError("completed responses must have one candidate record")
            if record is not None:
                _check_candidate(record, entry, expected, self.namespace)
            blobs = ((FILES[1], canonical_json(entry)),)
            if record is not None:
                blobs += ((FILES[0], canonical_json(record)),)
            try:
                for filename, blob in blobs:
                    with (self.path / filename).open("ab") as stream:
                        stream.write(blob + b"\n")
            except OSError:
                # A partial append is evidence of an interrupted run. A retry
                # must reserve a new run directory before issuing more requests.
                self.sealed = True
                raise
            self.keys.add(key)
            # Track the serialized data rather than references callers can mutate.
            self.logs.append(strict_json(blobs[0][1].decode("utf-8")))
            if record is not None:
                self.records.append(strict_json(blobs[1][1].decode("utf-8")))

    def freeze(self, *, stop_reason=None, checks=()):
        with self.lock:
            self._require_open()
            self.sealed = True
            files = list(FILES)
            if checks:
                with (self.path / CHECKS_FILE).open("xb") as stream:
                    for check in checks:
                        stream.write(canonical_json(check) + b"\n")
                files.append(CHECKS_FILE)
            manifest = {
                "manifest_version": "candidate_run/2", "started_at": self.started_at,
                "frozen_at": utc_now(), "namespace": self.namespace,
                "mode": self.mode, "preflight_manifest_hash": self.preflight_manifest_hash, "host": self.host,
                "dataset": self.dataset, "contracts": self.contracts,
                "identity": self.identity, "config_hash": json_hash(self.identity["config"]),
                "assigned_inputs": self.assignment_list, "assignment_list_hash": json_hash(self.assignment_list),
                "files": {filename: sha256((self.path / filename).read_bytes()) for filename in files},
                "stats": _summarize(len(self.assigned), self.records, self.logs), "stop_reason": stop_reason,
                "outcomes": _outcomes(self.assigned, self.records, self.logs),
                "preflight_checks": {check["check"]: check["passed"] for check in checks},
            }
            if self.full_roster_gate is not None:
                manifest["full_roster_gate"] = self.full_roster_gate
            if self.official_admission is not None:
                manifest["official_admission"] = self.official_admission
            for filename in files:
                _read_only(self.path / filename)
            # Publish the complete manifest with exclusive creation on the same filesystem.
            pending, final = self.path / ".manifest.pending", self.path / "MANIFEST.json"
            manifest_blob = canonical_json(manifest) + b"\n"
            with pending.open("xb") as stream:
                stream.write(manifest_blob)
                stream.flush()
                os.fsync(stream.fileno())
            os.link(pending, final)
            pending.unlink()
            _read_only(final)
            self.manifest_hash = sha256(manifest_blob)
            return final


def _read_only(path):
    path.chmod(stat.S_IREAD)


def load_frozen_run(path, *, expected_manifest_hash=None):
    """Verify the bytes read. Pilot, G2 and preflight consumers must pin the digest."""
    if expected_manifest_hash is None and path.parent.parent.name in TRUSTED_NAMESPACES:
        raise ValueError("a trusted manifest SHA-256 is required")
    manifest_blob = (path / "MANIFEST.json").read_bytes()
    digest = sha256(manifest_blob)
    if expected_manifest_hash is not None and expected_manifest_hash != digest:
        raise ValueError("manifest SHA-256 mismatch")
    manifest = strict_json(manifest_blob.decode("utf-8"))
    # Required top-level fields first, so a malformed manifest gives an admission error, not a KeyError.
    if not isinstance(manifest, dict) or not MANIFEST_FIELDS <= manifest.keys():
        raise ValueError("manifest must be a JSON object with the required run fields")
    # Types before membership tests, set conversion and indexing.
    if not (
        isinstance(manifest["manifest_version"], str) and isinstance(manifest["namespace"], str)
        and isinstance(manifest["files"], dict) and all(isinstance(value, str) for value in manifest["files"].values())
        and isinstance(manifest["assigned_inputs"], list)
        and all(
            isinstance(item, dict) and isinstance(item.get("question_id"), str) and isinstance(item.get("input_hash"), str)
            for item in manifest["assigned_inputs"]
        )
        and isinstance(manifest.get("dataset"), (dict, type(None)))
    ):
        raise ValueError("manifest run fields have invalid types")
    version = manifest["manifest_version"]
    if version not in {"candidate_run/1", "candidate_run/2"} or manifest["namespace"] not in NAMESPACES:
        raise ValueError("unsupported run manifest")
    if version == "candidate_run/2" and not MANIFEST_V2_FIELDS <= manifest.keys():
        raise ValueError("manifest must be a JSON object with the required run fields")
    if version == "candidate_run/2" and not (
        isinstance(manifest["preflight_checks"], dict)
        and all(isinstance(value, bool) for value in manifest["preflight_checks"].values())
    ):
        raise ValueError("manifest preflight_checks must map check names to booleans")
    if expected_manifest_hash is None and (
        manifest["namespace"] in TRUSTED_NAMESPACES or (manifest.get("dataset") or {}).get("split") in PINNED_SPLITS
    ):
        raise ValueError("a trusted manifest SHA-256 is required")
    identity = manifest["identity"]
    if not isinstance(identity, dict) or set(identity) != set(COMMON_FIELDS) or (
        manifest["config_hash"] != json_hash(identity["config"])
        or not isinstance(identity["config"], dict) or type(identity["config"].get("retry_limit")) is not int
    ):
        raise ValueError("manifest config or identity mismatch")
    if version == "candidate_run/2" and (
        path.parts[-3:] != (manifest["namespace"], identity["dataset_version"], identity["run_id"])
        or manifest["assignment_list_hash"] != json_hash(manifest["assigned_inputs"])
    ):
        raise ValueError("manifest path or assignment hash mismatch")
    if version == "candidate_run/2":
        timestamps = (manifest["started_at"], manifest["frozen_at"])
        if (
            not all(isinstance(value, str) and FORMATS.conforms(value, "date-time") for value in timestamps)
            or datetime.fromisoformat(timestamps[0].upper()) > datetime.fromisoformat(timestamps[1].upper())
        ):
            raise ValueError("invalid manifest timestamps")
    assigned = _assignments(identity, manifest["assigned_inputs"])
    if not assigned or len(assigned) != len(manifest["assigned_inputs"]):
        raise ValueError("invalid manifest assignments")
    content = {}
    expected_files = set(FILES)
    if version == "candidate_run/2" and manifest["preflight_checks"]:
        expected_files.add(CHECKS_FILE)
    if set(manifest["files"]) != expected_files:
        raise ValueError("manifest file list mismatch")
    for filename in sorted(expected_files):
        blob = (path / filename).read_bytes()
        if sha256(blob) != manifest["files"][filename]:
            raise ValueError(f"SHA-256 mismatch for {filename}")
        content[filename] = _lines(blob)
    if CHECKS_FILE in content:
        checks = content[CHECKS_FILE]
        if not all(
            isinstance(check, dict) and isinstance(check.get("check"), str) and isinstance(check.get("passed"), bool)
            for check in checks
        ):
            raise ValueError("preflight check lines must be JSON objects with a string check and a boolean passed")
        if len(checks) != len(manifest["preflight_checks"]) or (
            {check["check"]: check["passed"] for check in checks} != manifest["preflight_checks"]
        ):
            raise ValueError("manifest preflight checks do not match recorded diagnostics")

    records, logs = (content[filename] for filename in FILES)
    # Structure before field access, so a malformed line gives an admission error, not a TypeError.
    if not all(isinstance(record, dict) and isinstance(record.get("cache_key"), str) for record in records):
        raise ValueError("candidate lines must be JSON objects with a cache_key")
    if not all(
        isinstance(entry, dict) and isinstance(entry.get("cache_key"), str)
        and isinstance(entry.get("attempts"), list)
        and isinstance(entry.get("question_id"), str) and entry["question_id"] in assigned
        for entry in logs
    ):
        raise ValueError("attempt log lines must be JSON objects with an assigned question_id, cache_key and attempts")
    by_key = {record["cache_key"]: record for record in records}
    if len(by_key) != len(records):
        raise ValueError("duplicate candidate key")
    seen = set()
    for entry in logs:
        expected = assigned[entry["question_id"]]
        key = entry["cache_key"]
        if key in seen or key != candidate_key(expected):
            raise ValueError("duplicate or invalid attempt key")
        seen.add(key)
        _check_attempts(entry["attempts"])
        if len(entry["attempts"]) > identity["config"]["retry_limit"] + 1:
            raise ValueError("attempt count exceeds the configured retry limit")
        record = by_key.pop(key, None)
        if (record is not None) != (entry["attempts"][-1]["outcome"] == "response"):
            raise ValueError("missing or unexpected candidate for attempt")
        if record is not None:
            _check_candidate(record, entry, expected, manifest["namespace"])
    if by_key or manifest["stats"] != _summarize(len(assigned), records, logs):
        raise ValueError("manifest counts do not match cache contents")
    if version == "candidate_run/2" and manifest["outcomes"] != _outcomes(assigned, records, logs):
        raise ValueError("manifest outcomes do not match cache contents")
    return manifest, digest, records
