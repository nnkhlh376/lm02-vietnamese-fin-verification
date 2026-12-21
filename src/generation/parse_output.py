"""Parse model text without evaluating or correcting the answer."""

import ast
import json
import re

from src.generation.contracts import (
    DECODER,
    canonical_json,
    numbers_fit_float,
    schema_validator,
    strict_json,
)

PARSER_VERSION = "parser/3"
STATUSES = ("OK", "PARSE_ERROR", "SCHEMA_INVALID", "TRUNCATED", "EMPTY")
FENCE = re.compile(r"^\x60{3}(?:json)?[^\S\n]*\r?\n(.*?)\r?\n\x60{3}$", re.IGNORECASE | re.DOTALL)
TOKEN = re.compile(
    r"(?P<ref>\[(?P<item>[^\[\]|\r\n]+)\|(?P<year>-?[0-9]+)\])"
    r"|[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?|[+*/()\-]|[ \t\n\r]+"
)
BIN_OP = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.Div: "div"}
SCHEMA_ERRORS = {
    "required": "MISSING_KEY", "type": "WRONG_TYPE", "enum": "ENUM_VALUE",
    "additionalProperties": "EXTRA_KEY",
}
JSON_STRUCTURE = re.compile(r'[\[\]{}"]')


class ExpressionError(ValueError):
    pass


def _expression_tree(expression):
    refs = {}
    parts = []
    offset = 0
    while offset < len(expression):
        token = TOKEN.match(expression, offset)
        if token is None:
            raise ExpressionError("EXPR_NOT_ALLOWED")
        offset = token.end()
        text = token[0]
        if token["ref"]:
            text = f"cell_{len(refs)}"
            try:
                year = int(token["year"])
            except ValueError:
                raise ExpressionError("EXPR_NOT_ALLOWED") from None
            if not numbers_fit_float(year):
                raise ExpressionError("EXPR_NOT_ALLOWED")
            refs[text] = {"item_code": token["item"], "year": year}
        if not text.isspace():
            parts.append(text)
        # 20 leaves plus unary operators and grouping need far fewer than this.
        if len(parts) > 512:
            raise ExpressionError("EXPR_NOT_ALLOWED")
    try:
        root = ast.parse(" ".join(parts), mode="eval").body
    except (SyntaxError, RecursionError):
        raise ExpressionError("EXPR_SYNTAX") from None
    leaves = 0

    def visit(node, depth):
        nonlocal leaves
        if depth > 10:
            raise ExpressionError("EXPR_NOT_ALLOWED")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return {"op": "neg", "args": [visit(node.operand, depth + 1)]}
        if isinstance(node, ast.BinOp) and type(node.op) in BIN_OP:
            return {
                "op": BIN_OP[type(node.op)],
                "args": [visit(node.left, depth + 1), visit(node.right, depth + 1)],
            }
        leaves += 1
        if leaves > 20:
            raise ExpressionError("EXPR_NOT_ALLOWED")
        if isinstance(node, ast.Name) and node.id in refs:
            return {"ref": refs[node.id]}
        if isinstance(node, ast.Constant):
            value = node.value
            if type(value) in (int, float) and numbers_fit_float(value):
                return {"const": value}
        raise ExpressionError("EXPR_NOT_ALLOWED")

    return visit(root, 1)


def parse_output(raw, *, input_truncated=False, finish_reason=None, strict=False):
    """Return the candidate's parse fields. Strict mode tests schema-constrained decoding."""
    changes = []

    def failure(status, code, detail=None, truncation=None):
        return {
            "parse_status": status, "parse_error": {"code": code, "detail": detail},
            "truncation": truncation, "normalization_applied": changes,
            "parsed_answer": None, "claimed_unit": "UNKNOWN", "claimed_scale": None,
            "evidence_refs": [], "program_expr": None, "program": None, "explanation_vi": None,
        }

    trimmed = raw.strip().removeprefix("\ufeff").strip()
    if not trimmed:
        return failure("EMPTY", "EMPTY_OUTPUT")
    if input_truncated:
        return failure("TRUNCATED", "INPUT_TRUNCATED", truncation="input")
    if finish_reason == "length":
        return failure("TRUNCATED", "OUTPUT_TRUNCATED", truncation="output")

    text = raw
    if not strict:
        if trimmed != raw:
            changes.append("strip_bom_whitespace")
        text = trimmed
        fence = FENCE.fullmatch(text)
        if fence:
            changes.append("strip_code_fence")
            text = fence[1].strip()
    try:
        output = strict_json(text)
    except ValueError as error:
        try:
            # Surrounding prose may contain whitespace and punctuation. A JSON
            # structural delimiter before the object makes its nesting ambiguous.
            opening = JSON_STRUCTURE.search(text)
            if strict or opening is None or opening[0] != "{":
                code = "JSON_SYNTAX" if opening else "NO_JSON_OBJECT"
                return failure("PARSE_ERROR", code)
            if not isinstance(error, json.JSONDecodeError):
                return failure("PARSE_ERROR", "JSON_SYNTAX")
            output, end = DECODER.raw_decode(text, opening.start())
            canonical_json(output)
            if JSON_STRUCTURE.search(text, end):
                return failure("PARSE_ERROR", "JSON_SYNTAX")
            changes.append("extract_first_json_object")
        except (ValueError, RecursionError):
            return failure("PARSE_ERROR", "JSON_SYNTAX")
    except RecursionError:
        return failure("PARSE_ERROR", "JSON_SYNTAX")

    error = next(schema_validator("generator_output").iter_errors(output), None)
    if error:
        field = next(iter(error.absolute_path), None)
        if error.validator == "required" and field is None:
            field = next(key for key in error.validator_value if key not in error.instance)
        return failure("SCHEMA_INVALID", SCHEMA_ERRORS.get(error.validator, "SCHEMA_CONSTRAINT"), field)
    for field in ("answer", "evidence"):
        if not numbers_fit_float(output[field]):
            return failure("SCHEMA_INVALID", "SCHEMA_CONSTRAINT", field)
    try:
        expr = output["expression"]
        program = None if expr is None else _expression_tree(expr)
    except ExpressionError as error:
        return failure("SCHEMA_INVALID", str(error), "expression")
    return {
        "parse_status": "OK", "parse_error": None, "truncation": None,
        "normalization_applied": changes, "parsed_answer": output["answer"],
        "claimed_unit": output["unit"], "claimed_scale": output["scale"],
        "evidence_refs": output["evidence"], "program_expr": expr, "program": program,
        "explanation_vi": output["explanation_vi"],
    }
