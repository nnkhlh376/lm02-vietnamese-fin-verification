"""Tests for schemas/label_schema.json (draft v0.4, issue #3). Hypothetical data only."""

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

SCHEMA = json.loads(
    (Path(__file__).resolve().parents[1] / "schemas" / "label_schema.json").read_text(encoding="utf-8")
)
VALIDATOR = Draft202012Validator(SCHEMA)


def _label(**changes):
    doc = copy.deepcopy(SCHEMA["examples"][0])
    doc.update(changes)
    return doc


def test_schema_and_example_are_valid():
    Draft202012Validator.check_schema(SCHEMA)
    assert VALIDATOR.is_valid(_label())


@pytest.mark.parametrize(
    "changes",
    [
        {"gold_verdict": "ACCEPT", "error_types": []},
        {"eval_set": "U", "gold_verdict": "ABSTAIN", "error_types": []},
        {"eval_set": "U"},
        {"gold_verdict": None, "error_types": [], "review_status": "REVIEW_REQUIRED", "review_flags": ["NO_EVIDENCE"]},
        {"gold_verdict": None, "error_types": [], "review_status": "REVIEW_REQUIRED", "review_flags": ["NO_PROGRAM", "NO_EVIDENCE"]},
        {"review_status": "AUDITED", "reviewer": "reviewer_a", "label_method": "manual"},
        {"review_status": "AUDITED", "reviewer": "reviewer_a", "label_method": "auto"},
        {"review_status": "ADJUDICATED", "reviewer": "reviewer_a", "adjudication_note": "note"},
        {"gold_verdict": "ACCEPT", "error_types": [], "review_status": "AUDITED", "reviewer": "reviewer_a", "review_flags": ["NO_EVIDENCE"]},
        {"gold_version": "gold_pilot/0.1"},
        {"error_types": ["NO_ANSWER"]},
        {"eval_set": "U", "error_types": ["NO_ANSWER"]},
        {"gold_verdict": None, "error_types": [], "review_status": "REVIEW_REQUIRED", "review_flags": ["PROGRAM_NOT_GROUNDED"]},
        {"eval_set": "U", "gold_verdict": "ABSTAIN", "error_types": [], "review_flags": ["NO_EVIDENCE", "NO_PROGRAM"]},
        {"review_flags": ["NO_EVIDENCE"]},
    ],
)
def test_valid_labels(changes):
    assert VALIDATOR.is_valid(_label(**changes))


@pytest.mark.parametrize(
    "changes",
    [
        {"error_types": []},
        {"gold_verdict": "ACCEPT"},
        {"gold_verdict": None},
        {"review_status": "REVIEW_REQUIRED"},
        {"gold_verdict": None, "error_types": [], "review_status": "REVIEW_REQUIRED"},
        {"review_status": "AUDITED"},
        {"review_status": "ADJUDICATED", "reviewer": "reviewer_a"},
        {"error_types": ["NOT_A_CODE"]},
        {"review_flags": ["NOT_A_FLAG"]},
        {"review_flags": ["NO_PARSED_ANSWER"]},
        {"review_flags": ["HARDCODED_CONSTANTS"]},
        {"review_status": "PENDING_REVIEW"},
        {"review_flags": ["NO_EVIDENCE", "NO_EVIDENCE"]},
        {"gold_verdict": "ABSTAIN", "error_types": []},
        {"eval_set": "U", "gold_verdict": "ACCEPT", "error_types": []},
        {"eval_set": "dev"},
        {"label_method": "manual"},
        {"labeler_version": ""},
        {"gold_verdict": "ACCEPT", "error_types": [], "review_flags": ["NO_EVIDENCE"]},
        {"eval_set": "U", "gold_verdict": "ABSTAIN", "error_types": [], "review_flags": ["EQUIVALENT_ITEM"]},
        {"unexpected_field": 1},
    ],
)
def test_invalid_labels(changes):
    assert not VALIDATOR.is_valid(_label(**changes))


@pytest.mark.parametrize("field", ["review_status", "eval_set", "review_flags", "labeler_version"])
def test_missing_field_is_invalid(field):
    doc = _label()
    del doc[field]
    assert not VALIDATOR.is_valid(doc)
