"""Local JSON contracts and canonical encoding for Issue #14."""

import hashlib
import json
import math
import re
import sys
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[2]
FORMATS = FormatChecker()
# Hash-pinned datasets: their runs are read only with a trusted manifest digest.
G2_DEV_SPLITS = ("g2-dev-qa", "g2-dev-u")
G2_TEST_SPLITS = ("g2-test-qa", "g2-test-u")  # closed: see G2_TEST_APPROVAL in run_generation
PINNED_SPLITS = ("pilot", *G2_DEV_SPLITS, *G2_TEST_SPLITS)
PINNED_SOURCES = ("pilot", "qa_inputs")  # candidate ``input_source`` of those runs
# Records of a frozen cache. 1.1 adds config.num_batch (G2); the D3 runs keep 1.0, whose schema hash they pin.
CACHE_CANDIDATE_VERSIONS = ("candidate/1.0", "candidate/1.1")
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt](?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
    r"(?:\.[0-9]+)?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


@FORMATS.checks("date-time", raises=ValueError)
def _valid_timestamp(value):
    if not isinstance(value, str):
        return True  # JSON Schema reports the field type.
    if not TIMESTAMP.fullmatch(value):
        return False
    datetime.fromisoformat(value.upper())
    return True


def canonical_json(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def sha256(blob):
    return "sha256:" + hashlib.sha256(blob).hexdigest()


def json_hash(value):
    return sha256(canonical_json(value))


def utc_now():
    return datetime.now(UTC).isoformat()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite JSON number")
    return value


def numbers_fit_float(value):
    """Check numeric JSON leaves without converting arbitrary-size integers."""
    if type(value) in (int, float):
        return -sys.float_info.max <= value <= sys.float_info.max
    if isinstance(value, dict):
        return all(numbers_fit_float(item) for item in value.values())
    if isinstance(value, list):
        return all(numbers_fit_float(item) for item in value)
    return True


DECODER = json.JSONDecoder(
    object_pairs_hook=_unique_object, parse_float=_finite_float, parse_constant=_finite_float
)


def strict_json(text):
    value = DECODER.decode(text)
    # Also reject escaped lone surrogates that could not be stored as UTF-8.
    canonical_json(value)
    return value


@lru_cache
def schema_validator(name, version=None):
    suffix = f"_v{version}" if version else ""
    schema = strict_json((ROOT / "schemas" / f"{name}_schema{suffix}.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FORMATS)


def read_candidate(record):
    """Validate a stored record and retain its original version and fields."""
    version = record.get("schema_version", "candidate/0.1")
    if version == "candidate/0.1":
        path = ROOT / "schemas" / "candidate_schema_v0.1.json"
        Draft202012Validator(strict_json(path.read_text(encoding="utf-8"))).validate(record)
    else:
        schema_validator("candidate", "1.1" if version == "candidate/1.1" else None).validate(record)
        if not numbers_fit_float(record):
            raise ValueError("candidate numbers must fit in a finite float")
        if record["config"]["num_ctx"] <= record["config"]["max_tokens"]:
            raise ValueError("candidate context must exceed its output token limit")
    return record


def read_verifier_output(record, candidate):
    """Validate a verifier result against the candidate loaded from the frozen cache.

    B1 writes verifier_output/1.1 (D-09). Every other version is held to the 1.0 schema, whose
    hash is pinned by frozen generation manifests and must not change.
    """
    is_v11 = isinstance(record, dict) and record.get("schema_version") == "verifier_output/1.1"
    schema_validator("verifier_output", "1.1" if is_v11 else None).validate(record)
    read_candidate(candidate)
    if (
        record["question_id"] != candidate["question_id"]
        or record["candidate_id"] != candidate["candidate_id"]
        or record["candidate_cache_key"] != candidate.get("cache_key")
    ):
        raise ValueError("verifier output does not match the frozen candidate")
    return record
