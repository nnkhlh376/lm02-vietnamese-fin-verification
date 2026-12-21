"""Compatibility and policy tests for the archived candidate/0.1 schema.

Covers valid/invalid candidates, gold-field exclusion and compatibility with the
issue #1 contracts (docs/FORMULA_POLICY.md v1.0, schemas/question_spec_schema.json).
All data is hypothetical fixture data.
"""

import copy
import json
import random
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, validators

from src.generation.model_client import MAX_TOKENS_MAX, SEED_MAX, TEMPERATURE_MAX

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schemas"
FIXTURES = ROOT / "tests" / "fixtures"

ISSUE4_FIELDS = [
    "raw_output",
    "parsed_answer",
    "evidence_refs",
    "program",
    "claimed_unit",
    "model_id",
    "prompt_version",
    "config",
]
GOLD_FIELDS = ["gold_answer", "gold_formula", "gold_evidence_ids", "gold_verdict", "error_types"]


def _load(name):
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def schema():
    return _load("candidate_schema_v0.1.json")


@pytest.fixture(scope="module")
def validator(schema):
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


@pytest.fixture
def valid(schema):
    return copy.deepcopy(schema["examples"][0])


def _ok(validator, doc):
    errors = list(validator.iter_errors(doc))
    assert not errors, [e.message for e in errors]


def _bad(validator, doc):
    assert list(validator.iter_errors(doc)), "expected the document to be invalid"


# --- schema itself -----------------------------------------------------------


def test_schema_is_valid_draft_2020_12(schema):
    Draft202012Validator.check_schema(schema)


def test_schema_requires_all_issue4_fields(schema):
    assert set(ISSUE4_FIELDS) <= set(schema["required"])
    assert {"candidate_id", "question_id"} <= set(schema["required"])


def test_schema_examples_validate(validator, schema):
    assert schema["examples"]
    for ex in schema["examples"]:
        _ok(validator, ex)


def test_fixture_candidates_validate_and_are_marked_mock(validator):
    lines = (FIXTURES / "candidates_mock.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 6
    for line in lines:
        doc = json.loads(line)
        _ok(validator, doc)
        assert doc["config"]["provider"] == "mock"
        assert doc["model_id"].startswith("mock")


# --- valid variants ----------------------------------------------------------


def test_unparseable_output_is_representable(validator, valid):
    valid.update(
        raw_output="không rõ",
        parsed_answer=None,
        evidence_refs=[],
        program=None,
        claimed_unit="UNKNOWN",
    )
    _ok(validator, valid)


def test_optional_fields_accepted(validator, valid):
    valid.update(
        claimed_scale="billion",
        claimed_unit="VND",
        prompt_hash="sha256:abc",
        dataset_version="qa_inputs_v0",
        created_at="2026-12-08T10:00:00+07:00",
    )
    _ok(validator, valid)


def test_lookup_program_single_ref(validator, valid):
    valid["program"] = {"ref": {"item_code": "NET_REVENUE", "year": 2023}}
    _ok(validator, valid)


def test_neg_and_const_leaves(validator, valid):
    valid["program"] = {"op": "neg", "args": [{"const": 1.5}]}
    _ok(validator, valid)


# --- invalid variants --------------------------------------------------------


@pytest.mark.parametrize("field", ISSUE4_FIELDS + ["candidate_id", "question_id"])
def test_missing_required_field_rejected(validator, valid, field):
    del valid[field]
    _bad(validator, valid)


@pytest.mark.parametrize("field", GOLD_FIELDS)
def test_gold_fields_cannot_enter_a_candidate(validator, valid, field):
    valid[field] = "leak"
    _bad(validator, valid)


def test_schema_declares_no_gold_or_label_property(schema):
    text = json.dumps(schema["properties"])
    assert not re.search(r'"gold_\w*"|"error_types"|"split"', text)


@pytest.mark.parametrize(
    "patch",
    [
        {"parsed_answer": "25"},
        {"parsed_answer": True},
        {"raw_output": None},
        {"claimed_unit": "%"},
        {"claimed_unit": "billion_VND"},
        {"claimed_scale": "ty"},
        {"model_id": ""},
        {"prompt_version": ""},
        {"evidence_refs": [{"item_code": "NET_REVENUE"}]},
        {"evidence_refs": [{"item_code": "NET_REVENUE", "year": "2023"}]},
        {"evidence_refs": [{"item_code": "", "year": 2023}]},
        {"evidence_refs": [{"item_code": "NET_REVENUE", "year": 2023, "value": 500}]},
        {"evidence_refs": {"item_code": "NET_REVENUE", "year": 2023}},
        {"config": {"temperature": 0.0, "max_tokens": 10}},
        {"config": {"provider": "mock", "temperature": -1, "max_tokens": 10}},
        {"config": {"provider": "mock", "temperature": 0, "max_tokens": 0}},
        {"schema_version": "candidate/9.9"},
        {"unexpected_field": 1},
    ],
    ids=lambda p: next(iter(p)),
)
def test_invalid_field_values_rejected(validator, valid, patch):
    valid.update(patch)
    _bad(validator, valid)


@pytest.mark.parametrize(
    "program",
    [
        {"op": "pow", "args": [{"const": 2}, {"const": 3}]},
        {"op": "add", "args": [{"const": 1}]},
        {"op": "add", "args": [{"const": 1}, {"const": 2}, {"const": 3}]},
        {"op": "neg", "args": [{"const": 1}, {"const": 2}]},
        {"op": "div", "args": [{"const": 1}, {"ref": {"item_code": "X"}}]},
        {"const": "100"},
        {"ref": {"item_code": "X", "year": 2023}, "const": 1},
        {"expr": "(500 - 400) / 400 * 100"},
        "(500 - 400) / 400 * 100",
    ],
    ids=["pow", "add_1arg", "add_3args", "neg_2args", "ref_no_year", "const_str", "mixed_leaf",
         "expr_key", "string_program"],
)
def test_invalid_programs_rejected(validator, valid, program):
    valid["program"] = program
    _bad(validator, valid)


def test_nested_invalid_node_rejected(validator, valid):
    valid["program"]["args"][0]["args"][1] = {"op": "mod", "args": [{"const": 1}, {"const": 2}]}
    _bad(validator, valid)


# --- compatibility with issue #1 contracts -----------------------------------


def test_claimed_unit_matches_question_spec_output_unit(schema):
    spec = _load("question_spec_schema.json")
    assert schema["properties"]["claimed_unit"]["enum"] == spec["properties"]["output_unit"]["enum"]


def test_claimed_scale_matches_question_spec_requested_scale(schema):
    spec = _load("question_spec_schema.json")
    assert (
        schema["properties"]["claimed_scale"]["enum"]
        == spec["properties"]["requested_scale"]["enum"]
    )


def test_program_ops_match_formula_policy_whitelist(schema):
    defs = schema["$defs"]
    ops = set(defs["binary_op"]["properties"]["op"]["enum"]) | {defs["unary_op"]["properties"]["op"]["const"]}
    assert ops == {"add", "sub", "mul", "div", "neg"}


def _formula_policy_program():
    """The JSON program example in FORMULA_POLICY.md section 4.1, verbatim."""
    text = (ROOT / "docs" / "FORMULA_POLICY.md").read_text(encoding="utf-8")
    section = text.split("### 4.1", 1)[1]
    block = re.search(r"```json\n(.*?)```", section, re.DOTALL).group(1)
    return json.loads(block)


def test_formula_policy_program_example_validates(validator, valid):
    valid["program"] = _formula_policy_program()
    _ok(validator, valid)


def test_formula_policy_example_refs_match_cell_ref_def(schema):
    cell_ref = Draft202012Validator(
        {"$defs": schema["$defs"], "$ref": "#/$defs/cell_ref"}
    )
    found = []

    def walk(node):
        if "ref" in node:
            found.append(node["ref"])
        for child in node.get("args", []):
            walk(child)

    walk(_formula_policy_program())
    assert found
    for ref in found:
        assert not list(cell_ref.iter_errors(ref))


def test_question_spec_schema_and_example_still_valid():
    spec = _load("question_spec_schema.json")
    Draft202012Validator.check_schema(spec)
    v = Draft202012Validator(spec)
    for ex in spec["examples"]:
        assert not list(v.iter_errors(ex))


# --- M1: structural allowlist, no gold/unknown keys at any depth ----------------


def _object_paths(node, path=()):
    """Yield the path of every JSON object in ``node``, including objects inside arrays."""
    if isinstance(node, dict):
        yield path
        for k, v in node.items():
            yield from _object_paths(v, (*path, k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _object_paths(v, (*path, i))


def _get(doc, path):
    for p in path:
        doc = doc[p]
    return doc


def test_every_object_schema_is_closed(schema):
    """Structural allowlist: every object-shaped subschema forbids unlisted keys.

    ``if`` subschemas are skipped: they only select which closed ``then``/``else``
    definition applies and never accept data by themselves.
    """
    open_objects = []

    def walk(node, where):
        if isinstance(node, dict):
            if "properties" in node and node.get("additionalProperties") is not False:
                open_objects.append(where)
            for k, v in node.items():
                if k not in ("examples", "if"):
                    walk(v, f"{where}/{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{where}/{i}")

    walk(schema, "#")
    assert not open_objects, open_objects


@pytest.mark.parametrize(
    "path, payload",
    [
        (("config", "gold_answer"), "leak"),
        (("config", "provider_options"), {"debug": [{"gold_formula": "leak"}]}),
        (("config", "provider_options"), {}),
        (("config", "extra"), True),
        (("evidence_refs", 0, "gold_evidence_ids"), ["leak"]),
        (("program", "args", 0, "args", 0, "args", 1, "ref", "error_types"), ["leak"]),
        (("program", "args", 1, "gold_verdict"), "ACCEPT"),
    ],
    ids=["config_gold", "config_nested_array_gold", "config_empty_options", "config_unknown",
         "evidence_ref_gold", "deep_program_ref_gold", "program_node_gold"],
)
def test_nested_injection_rejected(validator, valid, path, payload):
    _get(valid, path[:-1])[path[-1]] = payload
    _bad(validator, valid)


@pytest.mark.parametrize("key", [*GOLD_FIELDS, "unlisted_harmless_key"])
def test_injection_into_every_object_of_a_candidate_rejected(validator, valid, key):
    """Inject the key into every object the valid example contains; each must be rejected."""
    paths = list(_object_paths(valid))
    assert len(paths) > 10  # top level, config, evidence refs, program nodes, ref objects
    for path in paths:
        doc = copy.deepcopy(valid)
        _get(doc, path)[key] = "x"
        assert list(validator.iter_errors(doc)), f"{key} accepted at {path}"


@pytest.mark.parametrize("missing", ["provider", "temperature", "max_tokens", "top_p", "seed"])
def test_config_requires_exactly_config_record_fields(validator, valid, missing):
    del valid["config"][missing]
    _bad(validator, valid)


@pytest.mark.parametrize(
    "key, value, ok",
    [
        ("temperature", TEMPERATURE_MAX, True),
        ("temperature", TEMPERATURE_MAX + 0.01, False),
        ("max_tokens", MAX_TOKENS_MAX, True),
        ("max_tokens", MAX_TOKENS_MAX + 1, False),
        ("seed", SEED_MAX, True),
        ("seed", SEED_MAX + 1, False),
        ("seed", -1, False),
        ("top_p", 1, True),
        ("top_p", 0, False),
    ],
)
def test_config_bounds_match_generation_config(validator, valid, key, value, ok):
    from src.generation.model_client import GenerationConfig, InvalidRequestError

    valid["config"][key] = value
    assert (not list(validator.iter_errors(valid))) is ok
    if ok:
        GenerationConfig(**{key: value})
    else:
        with pytest.raises(InvalidRequestError):
            GenerationConfig(**{key: value})


# --- M2: program validation is linear and semantics are unchanged ---------------

# The program definitions as first proposed (plain oneOf over the four node shapes).
# Kept only as a semantic reference: validation with it is exponential in depth.
ONEOF_REFERENCE_DEFS = {
    "program_node": {"oneOf": [
        {"$ref": "#/$defs/ref_leaf"}, {"$ref": "#/$defs/const_leaf"},
        {"$ref": "#/$defs/binary_op"}, {"$ref": "#/$defs/unary_op"},
    ]},
    "cell_ref": {"type": "object", "required": ["item_code", "year"], "additionalProperties": False,
                 "properties": {"item_code": {"type": "string", "minLength": 1}, "year": {"type": "integer"}}},
    "ref_leaf": {"type": "object", "required": ["ref"], "additionalProperties": False,
                 "properties": {"ref": {"$ref": "#/$defs/cell_ref"}}},
    "const_leaf": {"type": "object", "required": ["const"], "additionalProperties": False,
                   "properties": {"const": {"type": "number"}}},
    "binary_op": {"type": "object", "required": ["op", "args"], "additionalProperties": False,
                  "properties": {"op": {"enum": ["add", "sub", "mul", "div"]},
                                 "args": {"type": "array", "minItems": 2, "maxItems": 2,
                                          "items": {"$ref": "#/$defs/program_node"}}}},
    "unary_op": {"type": "object", "required": ["op", "args"], "additionalProperties": False,
                 "properties": {"op": {"const": "neg"},
                                "args": {"type": "array", "minItems": 1, "maxItems": 1,
                                         "items": {"$ref": "#/$defs/program_node"}}}},
}


def _node_validator(defs):
    return Draft202012Validator({"$defs": defs, "$ref": "#/$defs/program_node"})


def _neg_chain(n, leaf):
    for _ in range(n):
        leaf = {"op": "neg", "args": [leaf]}
    return leaf


def _mixed_chain(n, leaf):
    for i in range(n):
        leaf = {"op": "neg", "args": [leaf]} if i % 2 else {"op": "add", "args": [leaf, {"const": i}]}
    return leaf


CONST = {"const": 1}
REF = {"ref": {"item_code": "NET_REVENUE", "year": 2023}}
MALFORMED_LEAVES = {
    "unknown_op": {"op": "pow", "args": [CONST, CONST]},
    "neg_two_args": {"op": "neg", "args": [CONST, CONST]},
    "add_one_arg": {"op": "add", "args": [CONST]},
    "op_missing_args": {"op": "sub"},
    "args_not_array": {"op": "mul", "args": CONST},
    "ref_missing_year": {"ref": {"item_code": "X"}},
    "ref_and_const": {"ref": REF["ref"], "const": 1},
    "const_string": {"const": "1"},
    "empty_object": {},
    "string_node": "1 + 1",
    "null_node": None,
}


def _random_tree(rng, depth):
    """Deterministic mix of well-formed and malformed nodes for the differential test."""
    r = rng.random()
    if depth == 0 or r < 0.25:
        return rng.choice([CONST, REF, {"const": 2.5}, *MALFORMED_LEAVES.values()])
    op = rng.choice(["add", "sub", "mul", "div", "neg", "pow", "neg", "add"])
    arity = rng.choice([1, 2, 2, 3]) if rng.random() < 0.2 else (1 if op == "neg" else 2)
    node = {"op": op, "args": [_random_tree(rng, depth - 1) for _ in range(arity)]}
    if rng.random() < 0.05:
        node["extra"] = 1
    return node


def test_program_validation_matches_oneof_reference(schema):
    """Same accept/reject decision as the original oneOf definition on 2000 small random trees."""
    new = _node_validator(schema["$defs"])
    ref = _node_validator(ONEOF_REFERENCE_DEFS)
    rng = random.Random(20261208)
    corpus = [_random_tree(rng, rng.randint(0, 3)) for _ in range(2000)]
    corpus += list(MALFORMED_LEAVES.values()) + [CONST, REF]
    n_valid = 0
    for tree in corpus:
        expected = ref.is_valid(tree)
        assert new.is_valid(tree) is expected, tree
        n_valid += expected
    assert 0 < n_valid < len(corpus)  # both outcomes exercised


@pytest.mark.parametrize("n", [1, 10, 30])
def test_deep_well_formed_programs_valid(validator, valid, n):
    for prog in (_neg_chain(n, CONST), _neg_chain(n, REF), _mixed_chain(n, REF)):
        valid["program"] = prog
        _ok(validator, valid)


@pytest.mark.parametrize("leaf", list(MALFORMED_LEAVES), ids=str)
@pytest.mark.parametrize("n", [1, 30])
def test_deep_malformed_programs_rejected(validator, valid, leaf, n):
    for prog in (_neg_chain(n, MALFORMED_LEAVES[leaf]), _mixed_chain(n, MALFORMED_LEAVES[leaf])):
        valid["program"] = prog
        _bad(validator, valid)


def _ref_descents(schema, program):
    """Number of $ref keyword evaluations to validate ``program``: a machine-independent cost."""
    count = 0
    base_ref = Draft202012Validator.VALIDATORS["$ref"]

    def counting_ref(v, ref, instance, subschema):
        nonlocal count
        count += 1
        yield from base_ref(v, ref, instance, subschema)

    counting = validators.extend(Draft202012Validator, {"$ref": counting_ref})
    list(counting({"$defs": schema["$defs"], "$ref": "#/$defs/program_node"}).iter_errors(program))
    return count


@pytest.mark.parametrize(
    "build",
    [
        lambda n: _neg_chain(n, CONST),
        lambda n: _mixed_chain(n, REF),
        lambda n: _neg_chain(n, MALFORMED_LEAVES["unknown_op"]),
        lambda n: _neg_chain(n, MALFORMED_LEAVES["neg_two_args"]),
        lambda n: _mixed_chain(n, MALFORMED_LEAVES["ref_missing_year"]),
    ],
    ids=["neg_chain", "mixed_chain", "neg_chain_bad_op", "neg_chain_bad_arity", "mixed_bad_ref"],
)
def test_program_validation_cost_is_linear(schema, build):
    """Work grows linearly with depth (the oneOf version doubled per level).

    Counts $ref evaluations instead of timing, so it is not flaky across machines.
    """
    c10, c20, c40 = (_ref_descents(schema, build(n)) for n in (10, 20, 40))
    assert c40 - c20 == pytest.approx(2 * (c20 - c10), rel=0.25), (c10, c20, c40)
    assert c40 <= 10 * 40, (c10, c20, c40)


def test_oneof_reference_cost_is_exponential():
    """Documents the defect fixed above, on a size the old schema still handles quickly."""
    c4, c8 = (_ref_descents({"$defs": ONEOF_REFERENCE_DEFS}, _neg_chain(n, CONST)) for n in (4, 8))
    assert c8 > 8 * c4
