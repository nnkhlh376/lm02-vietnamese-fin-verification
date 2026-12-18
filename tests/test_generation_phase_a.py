import base64
import copy
import json
import stat
from io import BytesIO
from urllib.error import HTTPError

import pytest
from jsonschema import ValidationError

from src.generation.cache import RunCache, candidate_key, load_frozen_run, run_path
from src.generation.contracts import (
    ROOT,
    canonical_json,
    read_candidate,
    schema_validator,
    sha256,
    strict_json,
)
from src.generation.input_builder import (
    DATASET_VERSION,
    build_input,
    load_fixture_inputs,
    validate_dev_membership,
)
from src.generation.ollama_client import MODEL_TAGS, OllamaCallError, OllamaClient
from src.generation.parse_output import parse_output
from src.generation.run_generation import MOCK_MODEL, main


def model_output(**changes):
    return json.dumps({
        "answer": 20, "unit": "percent", "scale": None,
        "evidence": [{"item_code": "wrong_item", "year": 1999}],
        "expression": "([sales|2023] - [sales|2022]) / [sales|2023] * 100",
        "explanation_vi": "Mẫu số năm 2023.", **changes,
    }, ensure_ascii=False)


def test_parser_keeps_semantic_errors_and_exact_references():
    raw = model_output(unit="VND", scale="million")
    result = parse_output(raw)
    assert result["parse_status"] == "OK"
    assert result["parsed_answer"] == 20
    assert result["claimed_unit"] == "VND" and result["claimed_scale"] == "million"
    assert result["evidence_refs"] == [{"item_code": "wrong_item", "year": 1999}]
    assert result["program"]["args"][0]["args"][1] == {"ref": {"item_code": "sales", "year": 2023}}
    assert result["explanation_vi"] == "Mẫu số năm 2023."
    assert parse_output(model_output(answer=None, expression=None))["program"] is None
    assert parse_output(model_output(expression="-(2.5e-2 + [sá|0019])"))["program"] == {
        "op": "neg", "args": [{"op": "add", "args": [
            {"const": 0.025}, {"ref": {"item_code": "sá", "year": 19}},
        ]}],
    }


@pytest.mark.parametrize(("raw", "options", "status", "detail"), [
    (" \ufeff  ", {"finish_reason": "length"}, "EMPTY", "EMPTY_OUTPUT"),
    ('{"answer":', {"finish_reason": "length"}, "TRUNCATED", "OUTPUT_TRUNCATED"),
    ('{"answer":', {"finish_reason": "length", "input_truncated": True}, "TRUNCATED", "INPUT_TRUNCATED"),
    ("unstructured", {}, "PARSE_ERROR", "NO_JSON_OBJECT"),
    ('{"answer":', {}, "PARSE_ERROR", "JSON_SYNTAX"),
    ('{"answer":1,"answer":2}', {}, "PARSE_ERROR", "JSON_SYNTAX"),
    (model_output().replace('"answer": 20', '"answer": 1e999'), {}, "PARSE_ERROR", "JSON_SYNTAX"),
    ("[]", {}, "SCHEMA_INVALID", "WRONG_TYPE"),
    ('{"answer":1}', {"strict": True}, "SCHEMA_INVALID", "MISSING_KEY"),
    (model_output(answer="25,5"), {}, "SCHEMA_INVALID", "WRONG_TYPE"),
    (model_output(unit="%"), {}, "SCHEMA_INVALID", "ENUM_VALUE"),
    (model_output(evidence=[{"item_code": "x", "year": 2024, "canary": 1}]), {}, "SCHEMA_INVALID", "EXTRA_KEY"),
    (model_output(expression="[sales|2022].value"), {}, "SCHEMA_INVALID", "EXPR_NOT_ALLOWED"),
    (model_output(expression="[sales|2022]**2"), {}, "SCHEMA_INVALID", "EXPR_SYNTAX"),
    (model_output(expression="----------1"), {}, "SCHEMA_INVALID", "EXPR_NOT_ALLOWED"),
    (model_output(expression="+".join(["(1+1+1+1)"] * 6)), {}, "SCHEMA_INVALID", "EXPR_NOT_ALLOWED"),
])
def test_parser_statuses_preserve_failure_without_partial_salvage(raw, options, status, detail):
    result = parse_output(raw, **options)
    assert result["parse_status"] == status
    assert result["parse_error"]["code"] == detail
    assert result["evidence_refs"] == []
    assert result["parsed_answer"] is result["program"] is result["program_expr"] is None


def test_logged_normalization_and_strict_probe():
    raw = " \ufeff ```json\n" + model_output() + "\n``` "
    result = parse_output(raw)
    assert result["parse_status"] == "OK"
    assert result["normalization_applied"] == ["strip_bom_whitespace", "strip_code_fence"]
    assert parse_output(raw, strict=True)["parse_status"] == "PARSE_ERROR"
    result = parse_output("Kết quả: " + model_output() + "\nHết.")
    assert result["normalization_applied"] == ["extract_first_json_object"]
    assert parse_output("{bad} " + model_output())["parse_status"] == "PARSE_ERROR"
    assert parse_output("[" + model_output() + "]")["parse_status"] == "SCHEMA_INVALID"


@pytest.mark.parametrize("level", ["root", "table", "row"])
def test_fixture_prompt_rejects_nested_leak_canaries(level):
    item = load_fixture_inputs()[0]
    data = strict_json(item.messages[1].content)
    table = data["visible_context"]
    locations = {"root": data, "table": table, "row": table["rows"][0]}
    locations[level]["gold_answer"] = "NEVER_RENDER_CANARY"
    with pytest.raises(ValueError, match="closed Phase A fixture schema") as error:
        build_input(data)
    assert "NEVER_RENDER_CANARY" not in str(error.value)
    assert "NEVER_RENDER_CANARY" not in item.messages[1].content


def test_split_guard_runs_before_touching_input(monkeypatch):
    from src.generation import input_builder

    monkeypatch.setattr(input_builder, "FIXTURE_PATH", None)
    for split in ("dev", "test", "TEST"):
        with pytest.raises(ValueError, match="hypothetical fixture only"):
            load_fixture_inputs(split=split)
    validate_dev_membership(["AAA"], dev_tickers=["AAA"], test_tickers=["BBB"])
    with pytest.raises(ValueError, match="split overlaps"):
        validate_dev_membership(["AAA"], dev_tickers=["AAA"], test_tickers=["aaa"])
    with pytest.raises(ValueError, match="outside"):
        validate_dev_membership(["BBB"], dev_tickers=["AAA"], test_tickers=["BBB"])


def test_legacy_candidates_remain_readable_without_fabricated_provenance():
    path = ROOT / "tests" / "fixtures" / "candidates_mock.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines():
        legacy = strict_json(line)
        assert read_candidate(legacy) == legacy
        with pytest.raises(ValidationError):
            schema_validator("candidate").validate(legacy)
        with pytest.raises(ValidationError):
            read_candidate({**legacy, "schema_version": "candidate/1.0"})
        unversioned = {k: v for k, v in legacy.items() if k != "schema_version"}
        assert read_candidate(unversioned) == unversioned


def test_verifier_schema_uses_only_policy_codes_and_open_scores():
    validator = schema_validator("verifier_output")
    roles = ("question_spec", "evidence", "period", "scope", "formula", "calculation", "unit")
    verdict = {
        "schema_version": "verifier_output/1.0", "verifier_id": "B2", "verifier_version": "b2-test",
        "candidate_id": "c1", "question_id": "q1", "candidate_cache_key": sha256(b"candidate"),
        "verdict": "ABSTAIN", "reason_codes": ["NO_PROGRAM"], "llm": None, "trace": [],
        "check_results": dict.fromkeys(roles, "NOT_APPLICABLE"), "created_at": "2026-12-09T01:00:00+00:00",
        "scores": [{"score_type": "test-score", "value": 7, "method_version": "v0", "calibrated": False}],
    }
    validator.validate(verdict)
    for changed in (
        {"reason_codes": ["VERIFIER_OUTPUT_INVALID"]}, {"verifier_id": "B1"},
        {"scores": [{**verdict["scores"][0], "gold_answer": 2}]},
    ):
        with pytest.raises(ValidationError):
            validator.validate({**verdict, **changed})


def test_ollama_retries_only_transport_and_preserves_raw_response():
    calls = []
    tag = MODEL_TAGS[0]
    raw = "\nthis is an invalid model answer\n"

    def request(method, path, payload, timeout):
        calls.append(copy.deepcopy(payload))
        if len(calls) == 1:
            raise TimeoutError
        if len(calls) == 2:
            raise HTTPError("local", 503, "unavailable", {}, BytesIO(b"unavailable"))
        return canonical_json({
            "model": tag, "message": {"content": raw, "thinking": "trace"}, "done": True,
            "done_reason": "length", "prompt_eval_count": 1234, "eval_count": 1024,
        })

    client = OllamaClient(tag, request=request, retry_delay_seconds=0, format_mode="schema")
    got = client.generate([{"role": "user", "content": "Câu hỏi"}])
    assert calls[0] == calls[1] == calls[2]
    assert calls[0]["think"] is False and calls[0]["stream"] is False
    assert calls[0]["options"] == {"temperature": 0.0, "num_ctx": 8192, "num_predict": 1024, "seed": 20261209}
    assert calls[0]["format"] == schema_validator("generator_output").schema
    assert got.text == raw and got.extra["thinking_text"] == "trace" and got.finish_reason == "length"
    assert got.usage["prompt_eval_count"] == 1234
    attempts = got.extra["attempts"]
    assert [attempt["outcome"] for attempt in attempts] == ["transport_error", "transport_error", "response"]
    assert base64.b64decode(attempts[1]["error_body_base64"]) == b"unavailable"


@pytest.mark.parametrize(("reply", "outcome", "count"), [
    (b"corrupt envelope", "backend_error", 1),
    (b'{"error":"out of memory"}', "backend_error", 1),
    (None, "transport_error", 3),
])
def test_ollama_keeps_terminal_failure_provenance(reply, outcome, count):
    def request(*args):
        if reply is None:
            raise ConnectionError
        return reply

    client = OllamaClient(MODEL_TAGS[0], request=request, retry_delay_seconds=0)
    with pytest.raises(OllamaCallError) as error:
        client.generate([{"role": "user", "content": "canary"}])
    attempts = error.value.attempts
    assert len(attempts) == count and attempts[-1]["outcome"] == outcome
    assert "canary" not in str(error.value)
    if reply is not None:
        assert base64.b64decode(attempts[-1]["error_body_base64"]) == reply
    assert error.value.out_of_memory == (reply == b'{"error":"out of memory"}')


def test_frozen_cache_and_migration_round_trip(tmp_path, capsys):
    args = ["run", "--model", MOCK_MODEL, "--run-id", "mock-r1"]
    assert main(args, root=tmp_path) == 0
    output = json.loads(capsys.readouterr().out)
    path = run_path(tmp_path, "mock", DATASET_VERSION, "mock-r1")
    manifest, digest, records = load_frozen_run(path, expected_manifest_hash=output["manifest_hash"])
    assert output["manifest_hash"] == digest
    assert manifest["stats"]["assigned"] == 4 and manifest["stats"]["end_to_end_success_rate"] == 0.25
    assert [r["parse_status"] for r in records] == ["OK", "PARSE_ERROR", "SCHEMA_INVALID", "EMPTY"]
    record = read_candidate(records[0])
    assert record["cache_key"] == candidate_key(dict(reversed(list(record.items()))))
    for key, value in {"run_id": "r2", "model_digest": sha256(b"different"), "input_hash": sha256(b"changed")}.items():
        assert candidate_key({**record, key: value}) != record["cache_key"]
    assert main(args, root=tmp_path) == 2
    assert load_frozen_run(path)[1] == digest
    with pytest.raises(ValueError, match="manifest SHA-256"):
        load_frozen_run(path, expected_manifest_hash=sha256(b"other"))
    candidate_file = path / "candidates.jsonl"
    candidate_file.chmod(stat.S_IREAD | stat.S_IWRITE)
    with candidate_file.open("ab") as stream:
        stream.write(b"{}\n")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        load_frozen_run(path)


def test_cache_rejects_duplicate_writes_and_namespace_mixing(tmp_path, capsys):
    assert main(["run", "--model", MOCK_MODEL, "--run-id", "base", "--limit", "1"], root=tmp_path) == 0
    path = run_path(tmp_path, "mock", DATASET_VERSION, "base")
    manifest, _, records = load_frozen_run(path)
    record = records[0]
    identity = {**manifest["identity"], "run_id": "duplicate"}
    assigned = manifest["assigned_inputs"]
    with pytest.raises(ValueError, match="fixture dataset versions"):
        RunCache(tmp_path, "official", identity, assigned, mode="run")
    wrong_bucket = RunCache(tmp_path, "fixture", identity, assigned, mode="run")
    record = {**record, "run_id": "duplicate"}
    record["candidate_id"] = record["cache_key"] = candidate_key(record)
    with pytest.raises(ValueError, match="namespace"):
        wrong_bucket.write(record["question_id"], record["attempts"], record)
    cache = RunCache(tmp_path, "mock", identity, assigned, mode="run")
    cache.write(record["question_id"], record["attempts"], record)
    with pytest.raises(FileExistsError, match="already"):
        cache.write(record["question_id"], record["attempts"], record)
    cache.freeze()
    with pytest.raises(FileExistsError, match="frozen"):
        cache.freeze()
    capsys.readouterr()


def test_real_cli_flow_with_simulated_ollama(tmp_path, monkeypatch, capsys):
    from src.generation import run_generation

    tag = MODEL_TAGS[0]
    loaded = False
    generation_calls = []
    simulate_timeout = False

    def request(method, path, payload, timeout):
        nonlocal loaded
        if path == "/api/version":
            return b'{"version":"0.40.22"}'
        if path == "/api/tags":
            return canonical_json({"models": [{"name": tag, "model": tag, "digest": "a" * 64}]})
        if path == "/api/show":
            return b'{"details":{"quantization_level":"Q4_K_M"},"thinking":{"values":[false,true]}}'
        if path == "/api/ps":
            return canonical_json({"models": [{"name": tag, "size": 100, "size_vram": 100}] if loaded else []})
        assert path == "/api/chat" and method == "POST"
        if payload["keep_alive"] == 0:
            loaded = False
            return b'{"done":true}'
        generation_calls.append(payload)
        if simulate_timeout:
            raise TimeoutError
        loaded = True
        return canonical_json({
            "model": tag, "message": {"content": model_output()}, "done": True,
            "done_reason": "stop", "prompt_eval_count": 600, "prompt_eval_cached_count": 0, "eval_count": 99,
        })

    def client(model, **kwargs):
        return OllamaClient(model, request=request, retry_delay_seconds=0, **kwargs)

    monkeypatch.setattr(run_generation, "OllamaClient", client)
    preflight = ["preflight", "--model", tag, "--run-id", "fresh"]
    batch = ["run", "--model", tag, "--run-id", "batch", "--preflight-run-id", "fresh"]
    assert main(batch, root=tmp_path) == 2
    assert generation_calls == []
    assert main(preflight, root=tmp_path) == 0
    assert len(generation_calls) == 4 and not loaded
    assert [payload["messages"][1]["content"] for payload in generation_calls] == [
        item.messages[1].content for item in load_fixture_inputs()
    ]
    assert main(batch, root=tmp_path) == 0
    path = run_path(tmp_path, "fixture", DATASET_VERSION, "batch")
    manifest, _, records = load_frozen_run(path)
    _, preflight_digest, _ = load_frozen_run(run_path(tmp_path, "fixture", DATASET_VERSION, "fresh"))
    assert manifest["preflight_manifest_hash"] == preflight_digest
    assert manifest["stats"]["end_to_end_success_rate"] == 1.0 and len(records) == 4

    simulate_timeout = True
    batch[4] = "failed-batch"
    assert main([*batch, "--limit", "1"], root=tmp_path) == 1
    path = run_path(tmp_path, "fixture", DATASET_VERSION, "failed-batch")
    manifest, _, records = load_frozen_run(path)
    assert records == [] and manifest["stats"]["transport_exhausted_inputs"] == 1
    assert manifest["stats"]["transport_failed_attempts"] == 3
    assert manifest["stats"]["end_to_end_success_rate"] == 0.0
    capsys.readouterr()


def test_schema_probe_rejects_json_that_only_passes_syntax():
    assert parse_output('{"answer":12}', strict=True)["parse_status"] == "SCHEMA_INVALID"
    assert parse_output(model_output(expression="foo()"), strict=True)["parse_status"] == "SCHEMA_INVALID"
