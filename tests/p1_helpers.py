"""Shared builders for the P1 check tests (issue #24). Values are hypothetical."""

import json
from pathlib import Path

from src.verifiers.question_spec import parse_question

U_INPUTS = Path(__file__).parents[1] / "data" / "inputs" / "u_inputs.jsonl"

REV = "is_doanh_so_thuan"
GP = "is_lai_gop"
TA = "bs_tong_tai_san"


def context(years=(2023, 2024, 2025)):
    items = [(REV, "Doanh số thuần"), (GP, "Lãi gộp"), (TA, "TỔNG TÀI SẢN")]
    return {
        "table_id": "X_test",
        "ticker": "XYZ",
        "statement": "income_statement",
        "scope": "UNKNOWN",
        "period_type": "annual",
        "years": list(years),
        "rows": [
            {"item_code": c, "item_name": n, "year": y, "value": 100.0 + y, "unit": "VND"} for c, n in items for y in years
        ],
    }


def ref(item, year):
    return {"ref": {"item_code": item, "year": year}}


def growth_program(item_new, year_new, item_old, year_old):
    return {
        "op": "mul",
        "args": [
            {"op": "div", "args": [{"op": "sub", "args": [ref(item_new, year_new), ref(item_old, year_old)]}, ref(item_old, year_old)]},
            {"const": 100},
        ],
    }


def candidate(qid="Q1", refs=None, program=None):
    return {
        "candidate_id": "C1",
        "question_id": qid,
        "model_id": "mock-model",
        "prompt_version": "t",
        "raw_output": "",
        "parsed_answer": 25,
        "claimed_unit": "percent",
        "claimed_scale": None,
        "evidence_refs": [{"item_code": i, "year": y} for i, y in (refs or [])],
        "program": program,
        "config": {"provider": "mock", "temperature": 0.0, "max_tokens": 8, "top_p": None, "seed": 0},
    }


GROWTH_Q = "Doanh thu thuần năm 2025 của XYZ tăng bao nhiêu phần trăm so với năm 2024?"
MARGIN_Q = "Biên lợi nhuận gộp năm 2024 của XYZ là bao nhiêu phần trăm?"


def growth_spec(ctx):
    spec = parse_question("Q1", GROWTH_Q, ctx)
    assert spec["status"] == "OK" and spec["operation"] == "growth"
    return spec


def u_records():
    return [json.loads(line) for line in U_INPUTS.read_text(encoding="utf-8").splitlines() if line.strip()]
