"""Tests for schemas/label_schema.json (draft v0.1, issue #3). Hypothetical data only."""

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
        {"gold_verdict": "ABSTAIN", "error_types": []},
        {"gold_verdict": None, "error_types": [], "review_status": "REVIEW_REQUIRED"},
        {"review_status": "AUDITED", "reviewer": "reviewer_a", "label_method": "manual"},
        {"review_status": "ADJUDICATED", "reviewer": "reviewer_a", "adjudication_note": "note"},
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
        {"review_status": "AUDITED"},
        {"review_status": "ADJUDICATED", "reviewer": "reviewer_a"},
        {"error_types": ["NOT_A_CODE"]},
        {"unexpected_field": 1},
    ],
)
def test_invalid_labels(changes):
    assert not VALIDATOR.is_valid(_label(**changes))


def test_missing_field_is_invalid():
    doc = _label()
    del doc["review_status"]
    assert not VALIDATOR.is_valid(doc)
