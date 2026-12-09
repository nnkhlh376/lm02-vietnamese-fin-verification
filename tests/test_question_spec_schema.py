"""Tests for schemas/question_spec_schema.json (contract v1.1)."""
import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

SCHEMA = json.loads((Path(__file__).parents[1] / "schemas" / "question_spec_schema.json").read_text(encoding="utf-8"))
V = Draft202012Validator(SCHEMA)


def op(role, year=2023, name="Doanh thu thuần"):
    return {"role": role, "item": {"item_name_vi": name, "item_code": None}, "period": {"year": year}}


def spec(**kw):
    s = copy.deepcopy(SCHEMA["examples"][0])
    s.update(kw)
    return s


def ok(s):
    return not list(V.iter_errors(s))


def test_schema_is_valid():
    Draft202012Validator.check_schema(SCHEMA)


def test_example_valid():
    assert ok(SCHEMA["examples"][0])


@pytest.mark.parametrize("operation,roles", [
    ("lookup", ["value"]),
    ("difference", ["base", "compare"]),
    ("growth", ["base", "compare"]),
    ("share_margin", ["part", "whole"]),
])
def test_ok_valid_per_operation(operation, roles):
    assert ok(spec(operation=operation, operand_requirements=[op(r) for r in roles]))


def test_ok_with_unknown_operation_rejected():
    assert not ok(spec(operation="UNKNOWN", operand_requirements=[]))


def test_ok_with_empty_operands_rejected():
    assert not ok(spec(operand_requirements=[]))


def test_ok_wrong_roles_rejected():
    assert not ok(spec(operation="growth", operand_requirements=[op("part"), op("whole")]))


def test_ok_duplicate_role_rejected():
    assert not ok(spec(operation="growth", operand_requirements=[op("base"), op("base")]))


def test_ok_too_many_operands_rejected():
    assert not ok(spec(operation="lookup", operand_requirements=[op("value"), op("value")]))


def test_ok_unknown_year_rejected():
    assert not ok(spec(operand_requirements=[op("base", "UNKNOWN"), op("compare")]))


def test_free_text_year_rejected():
    assert not ok(spec(status="UNKNOWN", operand_requirements=[op("base", "yesterday")]))


def test_unknown_status_allows_partial_spec():
    s = spec(status="UNKNOWN", operation="UNKNOWN", operand_requirements=[op("value", "UNKNOWN")],
             unknown_fields=["operation", "period"])
    assert ok(s)


def test_out_of_scope_allows_empty_operands():
    assert ok(spec(status="OUT_OF_SCOPE", operation="UNKNOWN", operand_requirements=[]))


def test_llm_parser_requires_provenance():
    assert not ok(spec(parser={"method": "llm", "version": "0.1"}))
