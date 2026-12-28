"""P1 written as verifier_output/1.0 (p1_adapter.py; schema of PR #60, mapping agreed on #62)."""

import json

import pytest
from jsonschema import ValidationError

from src.eval.io import normalize_verifier_output
from src.generation.contracts import schema_validator
from src.verifiers.p1_adapter import COLUMNS, to_verifier_output, verify_p1
from src.verifiers.proposed_verifier import ABLATIONS, P1Verifier, default_checks, main
from tests.p1_helpers import REV, ref

KEY = "sha256:" + "ab" * 32
GROWTH_UP = "Doanh thu thuần năm 2025 của XYZ tăng bao nhiêu phần trăm so với năm 2024?"
C, P = ref(REV, 2025), ref(REV, 2024)


def op(name, *args):
    return {"op": name, "args": list(args)}


def const(x):
    return {"const": x}


GROWTH = op("mul", op("div", op("sub", C, P), P), const(100))


def table(scope="UNKNOWN", values=(400e9, 500e9)):
    return {
        "table_id": "XYZ_is", "ticker": "XYZ", "statement": "income_statement", "scope": scope,
        "period_type": "annual", "years": [2024, 2025],
        "rows": [
            {"item_code": REV, "item_name": "Doanh thu thuần", "year": y, "value": v, "unit": "VND"}
            for y, v in zip((2024, 2025), values)
        ],
    }


def candidate(program=GROWTH, answer=25.0, question_id="Q1"):
    """A candidate/1.0 record as a frozen cache stores it (fields as in the D3 pilot runs)."""
    return {
        "schema_version": "candidate/1.0", "candidate_id": KEY, "cache_key": KEY, "question_id": question_id,
        "model_id": "mock-p1-adapter", "prompt_version": "synthetic", "prompt_hash": "sha256:" + "0" * 64,
        "dataset_version": "synthetic_p1_adapter", "raw_output": "{}", "parsed_answer": answer,
        "claimed_unit": "percent", "claimed_scale": None,
        "evidence_refs": [{"item_code": REV, "year": 2025}, {"item_code": REV, "year": 2024}],
        "program": program, "program_expr": "synthetic", "explanation_vi": "",
        "config": {"format_mode": "prompt_json", "format_schema_hash": None, "keep_alive": "10m", "max_tokens": 1024,
                   "min_p": None, "model_top_p": 0.95, "num_ctx": 24576, "provider": "mock", "quantization": "Q4_K_M",
                   "retry_delay_seconds": 5, "retry_limit": 2, "seed": 20261209, "shift": False, "temperature": 0.0,
                   "think": False, "timeout_seconds": 180, "top_k": 20, "top_p": None, "truncate": False},
        "created_at": "2026-12-22T00:00:00+00:00", "model_digest": "sha256:" + "0" * 64, "run_id": "synthetic",
        "input_hash": "sha256:" + "1" * 64, "candidate_kind": "mock", "input_source": "pilot",
        "backend": {"name": "mock", "version": "synthetic"}, "parse_status": "OK", "parse_error": None,
        "truncation": None, "normalization_applied": [], "parser_version": "parser/3", "thinking_text": None,
        "request_attempts": 1,
        "attempts": [{"attempt": 1, "error_body_base64": None, "error_class": None, "http_status": 200, "latency_ms": 1.0,
                      "outcome": "response", "started_at": "2026-12-22T00:00:00+00:00"}],
        "runtime": {"context_length": None, "done_reason": "stop", "eval_count": None, "eval_duration": None,
                    "latency_ms": None, "load_duration": None, "prompt_eval_cached_count": None,
                    "prompt_eval_count": None, "prompt_eval_duration": None, "size": None, "size_vram": None,
                    "total_duration": None},
    }


def run(cand=None, question=GROWTH_UP, ctx=None, ablation="full"):
    cand = cand or candidate()
    checks = {n: f for n, f in default_checks().items() if n not in ABLATIONS[ablation]}
    verifier = P1Verifier(checks, ablation=ablation)
    return verify_p1(cand, question, ctx or table(), verifier=verifier)


def test_full_p1_is_a_valid_shared_record():
    out = run()
    schema_validator("verifier_output").validate(out)
    json.dumps(out, allow_nan=False)
    assert (out["schema_version"], out["verifier_id"], out["verifier_version"]) == ("verifier_output/1.0", "P1", "P1_v1.0")
    assert (out["candidate_id"], out["question_id"], out["candidate_cache_key"]) == (KEY, "Q1", KEY)
    assert (out["verdict"], out["reason_codes"], out["scores"], out["llm"]) == ("ACCEPT", [], [], None)
    assert set(out["check_results"]) == set(COLUMNS)
    assert not {"checks", "report_group", "not_verified", "spec_status", "ablation"} & set(out)


@pytest.mark.parametrize(
    "scope, scope_status, flags",
    [("UNKNOWN", "UNKNOWN", ["SCOPE_UNVERIFIED"]), ("consolidated", "PASS", [])],
)
def test_scope_column_comes_from_the_period_check(scope, scope_status, flags):
    out = run(ctx=table(scope))
    assert out["check_results"]["scope"] == scope_status and out["flags"] == flags
    assert out["check_results"]["period"] == "PASS" and out["verdict"] == "ACCEPT"


def test_wrong_scope_fails_the_scope_column():
    q = "Doanh thu thuần hợp nhất năm 2025 của XYZ tăng bao nhiêu phần trăm so với năm 2024?"
    out = run(question=q, ctx=table("separate"))
    assert out["verdict"] == "REJECT" and "WRONG_SCOPE" in out["reason_codes"]
    assert (out["check_results"]["period"], out["check_results"]["scope"]) == ("FAIL", "FAIL")


def test_trace_keeps_every_check_result():
    cand = candidate()
    raw = P1Verifier(default_checks()).verify("Q1", GROWTH_UP, cand, table())
    out = to_verifier_output(raw, cand, created_at="2026-12-22T00:00:00+00:00")
    steps = [s["step"] for s in out["trace"]]
    assert steps == ["question_spec", "formula", "evidence", "period", "calculation", "unit", "p1"]
    for s in out["trace"][:-1]:
        assert json.loads(s["detail"]) == json.loads(json.dumps(raw["checks"][s["step"]]))
    assert json.loads(out["trace"][-1]["detail"]) == {"spec_status": "OK", "not_verified": [], "ablation": "full"}
    assert out["created_at"] == "2026-12-22T00:00:00+00:00"


def test_long_counterexample_rejects_with_the_formula_column_failed():
    ratio = op("div", C, P)
    cube = op("mul", op("mul", ratio, ratio), ratio)
    tiny = op("div", const(100), op("mul", const(1_000_000_000), const(1_000_000_000)))
    program = op("mul", op("add", op("div", op("sub", C, P), P), op("mul", tiny, op("mul", cube, cube))), const(100))
    out = run(candidate(program, 109900.0), ctx=table(values=(1.0, 1000.0)))
    assert (out["verdict"], out["reason_codes"]) == ("REJECT", ["WRONG_FORMULA_OPERATION"])
    assert out["check_results"]["formula"] == "FAIL"
    formula = json.loads(next(s["detail"] for s in out["trace"] if s["step"] == "formula"))
    assert formula["details"]["on_table"]["program"] == pytest.approx(1099.0)


def test_spec_not_ok_leaves_every_check_not_applicable():
    out = run(question="Doanh thu thuần của XYZ thay đổi thế nào?")
    assert out["verdict"] == "ABSTAIN" and out["reason_codes"] == ["SPEC_UNKNOWN"]
    assert out["check_results"]["question_spec"] == "UNKNOWN"
    assert all(out["check_results"][c] == "NOT_APPLICABLE" for c in COLUMNS if c != "question_spec")


def test_spec_not_ok_and_no_answer_still_rejects():
    out = run(candidate(answer=None), question="Doanh thu thuần của XYZ thay đổi thế nào?")
    assert out["verdict"] == "REJECT" and "NO_ANSWER" in out["reason_codes"]
    assert out["check_results"]["calculation"] == "FAIL" and out["check_results"]["scope"] == "NOT_APPLICABLE"


@pytest.mark.parametrize(
    "ablation, verifier_id, left_out",
    [
        ("E3-A", "P1-E3A", {"evidence", "period", "scope"}),
        ("E3-B", "P1-E3B", {"formula"}),
        ("E3-C", "P1-E3C", {"unit"}),
    ],
)
def test_ablations_have_their_own_id_and_columns(ablation, verifier_id, left_out):
    out = run(ablation=ablation)
    assert out["verifier_id"] == verifier_id and out["verifier_version"] == f"P1_v1.0-{ablation}"
    assert {c for c in COLUMNS if out["check_results"][c] == "NOT_APPLICABLE"} == left_out
    assert json.loads(out["trace"][-1]["detail"])["ablation"] == ablation


def test_the_evaluator_reads_the_record():
    out = run()
    read = normalize_verifier_output(out)
    assert (read.verifier_id, read.candidate_id, read.candidate_cache_key, read.verdict) == ("P1", KEY, KEY, "ACCEPT")


def test_candidate_without_frozen_identity_is_refused():
    legacy = {k: v for k, v in candidate().items() if k not in ("cache_key",)}
    with pytest.raises(ValidationError, match="cache_key"):
        verify_p1(legacy, GROWTH_UP, table())
    old = {"candidate_id": "c1", "question_id": "Q1", "model_id": "m", "prompt_version": "t", "raw_output": "",
           "parsed_answer": 25, "claimed_unit": "percent", "claimed_scale": None, "evidence_refs": [],
           "program": GROWTH, "config": {"provider": "mock", "temperature": 0.0, "max_tokens": 8, "top_p": None, "seed": 0}}
    with pytest.raises(ValueError, match="candidate/1.0"):
        verify_p1(old, GROWTH_UP, table())


def test_cli_writes_the_shared_records(tmp_path, capsys):
    inputs, cands = tmp_path / "inputs.jsonl", tmp_path / "cands.jsonl"
    inputs.write_text(json.dumps({"question_id": "Q1", "question_vi": GROWTH_UP, "visible_context": table()}, ensure_ascii=False) + "\n", encoding="utf-8")
    cands.write_text(json.dumps(candidate()) + "\n", encoding="utf-8")
    detailed, shared = tmp_path / "p1.jsonl", tmp_path / "p1_shared.jsonl"
    argv = ["--inputs", str(inputs), "--candidates", str(cands), "--out", str(detailed), "--verifier-output", str(shared)]
    assert main(argv) == 0
    [rec] = [json.loads(line) for line in shared.read_text(encoding="utf-8").splitlines()]
    schema_validator("verifier_output").validate(rec)
    assert rec["verifier_id"] == "P1" and rec["verdict"] == "ACCEPT"
    assert json.loads(detailed.read_text(encoding="utf-8"))["report_group"] == "SOURCE_A_ONLY"  # detailed output unchanged
