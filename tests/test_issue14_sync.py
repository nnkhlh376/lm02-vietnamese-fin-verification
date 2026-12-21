"""Offline compatibility regressions for the synchronized Issue #14 worktree."""

import json
from io import BytesIO
from urllib.error import HTTPError

import pytest
from jsonschema import ValidationError

from src.generation.cache import load_frozen_run, run_path
from src.generation.contracts import (
    ROOT,
    canonical_json,
    read_candidate,
    schema_validator,
)
from src.generation.input_builder import DATASET_VERSION
from src.generation.model_client import Message
from src.generation.ollama_client import MODEL_TAGS, OllamaClient
from src.generation.parse_output import parse_output
from src.generation.run_generation import MOCK_MODEL, _health, _input_tokens, main
from src.verifiers.b2_adapter import verify_b2
from src.verifiers.calculation import GoldLeakError, InputError, run_b2


@pytest.mark.parametrize(("message", "expected"), [
    ("the prompt is longer than the context length currently available to the model", "ContextRejected"),
    ("invalid format: expected a JSON Schema object", "HTTPError"),
])
def test_tagged_context_guard_distinguishes_oversize_from_other_http_400(message, expected):
    requests = []

    def request(method, path, payload, timeout):
        requests.append(payload)
        assert method == "POST" and path == "/api/chat"
        raise HTTPError("local", 400, "bad request", {}, BytesIO(canonical_json({"error": message})))

    guard = OllamaClient(MODEL_TAGS[0], request=request).probe_context_guard()
    assert guard["passed"] is (expected == "ContextRejected")
    assert [attempt["error_class"] for attempt in guard["attempts"]] == [expected]
    assert len(requests) == 1 and requests[0]["options"]["num_predict"] == 1
    assert requests[0]["truncate"] is requests[0]["shift"] is False


@pytest.mark.parametrize("cached", [None, 0, 50])
def test_ollama_prompt_total_and_cached_telemetry(cached):
    tag = MODEL_TAGS[0]

    def request(method, path, payload, timeout):
        response = {"model": tag, "message": {"content": "{}"}, "done": True, "done_reason": "stop",
                    "prompt_eval_count": 7150, "eval_count": 10}
        if cached is not None:
            response["prompt_eval_cached_count"] = cached
        return canonical_json(response)

    response = OllamaClient(tag, request=request).generate([Message("user", "synthetic text")])
    runtime = {**response.extra["runtime"], "size_vram": 100, "size": 100, "context_length": 8192,
               "done_reason": response.finish_reason}
    record = {"input_source": "pilot", "raw_output": response.text, "thinking_text": None, "runtime": runtime,
              "config": {"num_ctx": 8192, "max_tokens": 1024}}
    assert runtime["prompt_eval_cached_count"] == cached
    assert _input_tokens(runtime) == 7150
    assert _input_tokens({**runtime, "prompt_eval_count": None}) is None
    assert _health(record, fresh=True) == ("preflight_used_cached_prefix" if cached else None)
    assert _health(record, fresh=False) is None


@pytest.fixture
def frozen_mock(tmp_path, capsys):
    assert main(["run", "--model", MOCK_MODEL, "--run-id", "b2-synthetic", "--limit", "1"], root=tmp_path) == 0
    written = json.loads(capsys.readouterr().out)
    path = run_path(tmp_path, "mock", DATASET_VERSION, "b2-synthetic")
    return load_frozen_run(path, expected_manifest_hash=written["manifest_hash"])[2][0]


@pytest.mark.parametrize(("adjustment", "verdict", "reason", "calculation_status"), [
    ({}, "ACCEPT", [], "PASS"),
    ({"parsed_answer": None}, "REJECT", ["NO_ANSWER"], "FAIL"),
    ({"program": None, "program_expr": None}, "ABSTAIN", ["NO_PROGRAM"], "UNKNOWN"),
])
def test_b2_adapter_preserves_tree_result_and_frozen_identity(frozen_mock, adjustment, verdict, reason,
                                                              calculation_status):
    candidate = {**frozen_mock, **adjustment}
    context = {"rows": [{"item_code": "is_doanh_so_thuan", "year": 2023, "value": 450e9, "unit": "VND"}]}
    result = verify_b2(candidate, context, verifier_version="b2-synthetic")
    assert result["candidate_id"] == candidate["candidate_id"]
    assert result["question_id"] == candidate["question_id"]
    assert result["candidate_cache_key"] == candidate["cache_key"]
    assert result["verdict"] == verdict and result["reason_codes"] == reason
    assert result["check_results"]["calculation"] == calculation_status
    assert all(status == "NOT_APPLICABLE" for key, status in result["check_results"].items() if key != "calculation")


def test_b2_adapter_rejects_nonfinite_details_before_serialization(frozen_mock):
    # "/ 1e9" moves 1e300 VND to the billion scale, so the result is 1e301 at scale 1e9: finite at its own
    # scale but infinite in base units. FORMULA_POLICY 4.2 (B2 fix #61): NON_FINITE, REJECT with CALC_ERROR.
    # Before #61 the infinity reached serialization; no non-finite number may reach the record.
    raw = canonical_json({
        "answer": 1, "unit": "VND", "scale": "unit", "evidence": [],
        "expression": "[synthetic_assets|2025] / 1e9 * 1e10", "explanation_vi": "",
    }).decode("utf-8")
    candidate = {**frozen_mock, **parse_output(raw), "raw_output": raw}
    assert candidate["parse_status"] == "OK"
    context = {"rows": [{"item_code": "synthetic_assets", "year": 2025, "value": 1e300, "unit": "VND"}]}
    result = verify_b2(candidate, context, verifier_version="b2-synthetic")
    assert result["verdict"] == "REJECT" and result["reason_codes"] == ["CALC_ERROR"]
    assert result["check_results"]["calculation"] == "FAIL"
    assert all(status == "NOT_APPLICABLE" for key, status in result["check_results"].items() if key != "calculation")
    assert (result["candidate_id"], result["question_id"], result["candidate_cache_key"]) == (
        candidate["candidate_id"], candidate["question_id"], candidate["cache_key"])
    [trace] = result["trace"]
    executor = json.loads(trace["detail"])["executor"]
    assert executor["status"] == "ERROR" and executor["error_code"] == "NON_FINITE" and executor["value"] is None
    json.dumps(result, allow_nan=False)  # strict JSON: raises ValueError on any NaN or infinity
    schema_validator("verifier_output").validate(result)



@pytest.mark.parametrize("version", ["candidate/0.1", "candidate/1.0"])
def test_b2_admission_uses_the_candidate_contract(frozen_mock, version):
    if version == "candidate/0.1":
        fixture = ROOT / "tests" / "fixtures" / "candidates_mock.jsonl"
        candidate = {**json.loads(fixture.read_bytes().splitlines()[0]), "program": None}
    else:
        candidate = {**frozen_mock, "program": None, "program_expr": None}
    assert candidate.get("schema_version", "candidate/0.1") == version
    result = run_b2(candidate, {"rows": []})
    assert result["candidate_id"] == candidate["candidate_id"]
    assert result["verdict"] == "ABSTAIN" and result["reason_codes"] == ["NO_PROGRAM"]
    with pytest.raises(InputError, match="versioned schema"):
        run_b2({**candidate, "schema_version": "candidate/999"}, {"rows": []})
    with pytest.raises(GoldLeakError):
        run_b2({**candidate, "gold_answer": "synthetic canary"}, {"rows": []})


def test_b2_adapter_does_not_fabricate_legacy_cache_identity():
    fixture = ROOT / "tests" / "fixtures" / "candidates_mock.jsonl"
    candidate = json.loads(fixture.read_bytes().splitlines()[0])
    assert read_candidate(candidate) is candidate
    with pytest.raises(ValueError, match="candidate/1.0 cache identity"):
        verify_b2(candidate, {}, verifier_version="b2-synthetic")


def test_b2_adapter_preserves_visible_context_isolation(frozen_mock):
    synthetic_context = {"rows": [{"item_code": "synthetic_assets", "year": 2025, "gold_answer": "canary"}]}
    with pytest.raises(GoldLeakError, match="carries a gold field"):
        verify_b2(frozen_mock, synthetic_context, verifier_version="b2-synthetic")


def test_scope_flag_and_label_vocabularies_remain_separate(frozen_mock):
    result = verify_b2(frozen_mock, {"rows": []}, verifier_version="b2-synthetic")
    validator = schema_validator("verifier_output")
    flags = ["SCOPE_UNVERIFIED"]
    validator.validate({**result, "verifier_id": "P1", "flags": flags, "verdict": "ACCEPT", "reason_codes": []})
    validator.validate({**result, "verifier_id": "P1", "flags": flags,
                        "verdict": "ABSTAIN", "reason_codes": ["PROGRAM_NOT_GROUNDED"]})
    for code in ("SCOPE_UNVERIFIED", "WRONG_ANSWER"):
        with pytest.raises(ValidationError):
            validator.validate({**result, "reason_codes": [code]})
    label = schema_validator("label").schema["properties"]
    assert "NO_ANSWER" in label["error_types"]["items"]["enum"]
    assert "PROGRAM_NOT_GROUNDED" in label["review_flags"]["items"]["enum"]
