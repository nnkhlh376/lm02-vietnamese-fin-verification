"""Offline checks for the pinned Issue #14 engineering pilot."""

import copy
import json
import stat
from io import BytesIO
from urllib.error import HTTPError

import pytest
from jsonschema import ValidationError

from src.generation import input_builder, run_generation
from src.generation.cache import RunCache, candidate_key, load_frozen_run, run_path
from src.generation.contracts import (
    canonical_json,
    read_candidate,
    read_verifier_output,
    schema_validator,
    sha256,
    strict_json,
)
from src.generation.input_builder import PILOT_SHA256, PILOT_VERSION
from src.generation.ollama_client import (
    EXPECTED_VERSION,
    MODEL_DIGESTS,
    MODEL_TAGS,
    OllamaClient,
)
from src.generation.parse_output import parse_output
from src.generation.run_generation import MOCK_MODEL, main

COMPLETION = {
    "answer": None, "unit": "UNKNOWN", "scale": None, "evidence": [], "expression": None, "explanation_vi": "",
}
INVALID = canonical_json({**COMPLETION, "evidence": [{"item_code": "", "year": 2025}]}).decode()


def test_empty_evidence_identifier_and_nested_object_remain_failures():
    parsed = parse_output(INVALID)
    assert parsed["parse_status"] == "SCHEMA_INVALID"
    assert parsed["parse_error"] == {"code": "SCHEMA_CONSTRAINT", "detail": "evidence"}
    assert parsed["parsed_answer"] is None and parsed["evidence_refs"] == []
    valid = canonical_json(COMPLETION).decode()
    assert parse_output("Model output: [" + valid + "]")["parse_status"] == "PARSE_ERROR"
    assert parse_output("Model output: " + valid + " [" + valid + "]")["parse_status"] == "PARSE_ERROR"
    assert parse_output("Model output: " + valid + "\nEnd.")["parse_status"] == "OK"


@pytest.mark.parametrize(("change", "status", "code"), [
    ({"answer": 10**400}, "SCHEMA_INVALID", "SCHEMA_CONSTRAINT"),
    ({"answer": -(10**400)}, "SCHEMA_INVALID", "SCHEMA_CONSTRAINT"),
    ({"expression": str(10**400)}, "SCHEMA_INVALID", "EXPR_NOT_ALLOWED"),
    ({"expression": "1e9999"}, "SCHEMA_INVALID", "EXPR_NOT_ALLOWED"),
    ({"expression": f"[asset|{10**400}]"}, "SCHEMA_INVALID", "EXPR_NOT_ALLOWED"),
    ({"evidence": [{"item_code": "asset", "year": 10**400}]}, "SCHEMA_INVALID", "SCHEMA_CONSTRAINT"),
    ({"answer": "OVERFLOW_MARKER"}, "PARSE_ERROR", "JSON_SYNTAX"),
])
def test_extreme_numeric_response_is_preserved(change, status, code, monkeypatch, tmp_path, capsys):
    raw = canonical_json({**COMPLETION, **change}).decode().replace('"OVERFLOW_MARKER"', "1e9999")
    monkeypatch.setattr(run_generation, "MOCK_RULES", (('"question_id":"F01"', raw),))
    run = _cli(["run", "--model", MOCK_MODEL, "--run-id", "numeric"], tmp_path, capsys)
    path = run_path(tmp_path, "mock", input_builder.DATASET_VERSION, "numeric")
    manifest, _, rows = load_frozen_run(path, expected_manifest_hash=run["manifest_hash"])
    first = rows[0]
    assert first["raw_output"] == raw and first["parse_status"] == status
    assert first["parse_error"]["code"] == code
    assert first["parsed_answer"] is None and first["program"] is None and first["evidence_refs"] == []
    assert manifest["stats"]["responses"] == 4 and manifest["stats"]["unattempted"] == 0


def test_candidate_reader_guards_numeric_payload_without_rounding(frozen_candidate):
    number = 9007199254740993
    parsed = parse_output(canonical_json({**COMPLETION, "answer": number, "expression": str(number)}).decode())
    assert parsed["parsed_answer"] == parsed["program"]["const"] == number
    assert isinstance(parsed["parsed_answer"], int)
    with pytest.raises(ValueError, match="finite float"):
        read_candidate({**frozen_candidate, "parsed_answer": 10**400})


def test_official_visible_data_at_cli(capsys, monkeypatch):
    monkeypatch.setattr(run_generation, "OllamaClient", pytest.fail)
    assert main(["validate-inputs"]) == 0
    payload = json.loads(capsys.readouterr().out)
    dataset = payload["dataset"]
    assert dataset["source_sha256"] == PILOT_SHA256
    assert dataset["operation_counts"] == {"lookup": 4, "difference": 4, "growth": 4, "share_margin": 8}
    assert len(dataset["company_tickers"]) == 10
    assert (dataset["split"], dataset["verification_level"], dataset["scope"], dataset["pdf_spot_check"]) == (
        "pilot", "SOURCE_A_ONLY", "UNKNOWN", "NOT_DONE",
    )
    assert [item["question_id"] for item in payload["assigned_inputs"]] == [
        f"QA_P{i:04d}" for i in range(1, 21)
    ]
    assert main(["render", "--split", "pilot"]) == 0
    rendered = json.loads(capsys.readouterr().out)
    original = [strict_json(line) for line in input_builder.PILOT_PATH.read_text(encoding="utf-8").splitlines()]
    assert [strict_json(item["messages"][1]["content"]) for item in rendered] == original
    assert sum(len(record["visible_context"]["rows"]) for record in original) == 4200
    assert all("1000000000" in item["messages"][0]["content"] for item in rendered)


@pytest.mark.parametrize("change", ["root", "context", "cell", "table", "duplicate", "year", "ticker", "qid", "text"])
def test_official_cli_rejects_tampering_before_render_or_inference(change, monkeypatch, tmp_path, capsys):
    rows = [strict_json(line) for line in input_builder.PILOT_PATH.read_text(encoding="utf-8").splitlines()]
    row = rows[0]
    table = row["visible_context"]
    cell = table["rows"][0]
    canary = "PILOT_SENTINEL_NEVER_RENDER"
    if change in {"root", "context", "cell"}:
        {"root": row, "context": table, "cell": cell}[change]["gold_answer"] = canary
    elif change == "table":
        table["table_id"] = "FRT_income_statement_2023_2025"
    elif change == "duplicate":
        table["rows"].append(cell)
    elif change == "year":
        cell["year"] = 2022
    elif change == "ticker":
        table.update(ticker="OUTSIDE", table_id="OUTSIDE_income_statement_2023_2025")
    elif change == "qid":
        row["question_id"] = "QA_P9999"
    else:
        row["question_vi"] += canary
    blob = b"\n".join(map(canonical_json, rows)) + b"\n"
    path = tmp_path / "qa_inputs.jsonl"
    path.write_bytes(blob)
    monkeypatch.setattr(input_builder, "PILOT_PATH", path)
    if change != "text":
        # Exercise the schema and roster after admission; allowed-text tampering
        # is covered separately by the real pinned SHA check.
        monkeypatch.setattr(input_builder, "PILOT_SHA256", sha256(blob))
    monkeypatch.setattr(run_generation, "OllamaClient", pytest.fail)
    assert main(["render", "--split", "pilot"]) == 2
    result = capsys.readouterr()
    assert not result.out and canary not in result.err
    assert ("SHA-256" if change == "text" else "line 1") in result.err
    monkeypatch.setattr(run_generation, "_configure", pytest.fail)
    assert main(["run", "--split", "pilot", "--model", MOCK_MODEL, "--run-id", "canary"], root=tmp_path) == 2
    result = capsys.readouterr()
    assert not result.out and canary not in result.err
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("split", ["dev", "test", "u", "DEV", "TEST"])
def test_cli_rejects_other_splits_before_opening_files(split, monkeypatch, tmp_path):
    monkeypatch.setattr(input_builder, "PILOT_PATH", None)
    monkeypatch.setattr(input_builder, "FIXTURE_PATH", None)
    with pytest.raises(SystemExit, match="2"):
        main(["run", "--split", split, "--model", MOCK_MODEL, "--run-id", "guard"], root=tmp_path)
    assert list(tmp_path.iterdir()) == []


def _reply(model, text, tokens=600, done_reason="stop"):
    return canonical_json({
        "model": model, "message": {"content": text}, "done": True, "done_reason": done_reason,
        "prompt_eval_count": tokens, "prompt_eval_cached_count": 0, "eval_count": 50,
    })


@pytest.fixture
def simulated_ollama(monkeypatch):
    state = {"phase": "preflight", "calls": [], "resident": None, "failed_once": False, "guard": True,
             "output": canonical_json(COMPLETION).decode(), "tokens": 600, "repeat_output": None,
             "per_question_tokens": {}, "per_question_output": {}, "effective_context": "requested",
             "done_reasons": {}, "guard_oom": False}

    def request(method, path, payload, timeout):
        if path == "/api/version":
            return canonical_json({"version": EXPECTED_VERSION})
        if path == "/api/tags":
            return canonical_json({
                "models": [{"name": tag, "model": tag, "digest": digest} for tag, digest in MODEL_DIGESTS.items()],
            })
        if path == "/api/show":
            return b'{"details":{"quantization_level":"Q4_K_M"},"thinking":{"values":[false,true]}}'
        if path == "/api/ps":
            loaded = state["resident"]
            models = [{"name": loaded[0], "size": 100, "size_vram": 100, "context_length": loaded[1]}] if loaded else []
            return canonical_json({"models": models})
        assert method == "POST" and path == "/api/chat"
        if payload["keep_alive"] == 0:
            state["resident"] = None
            return b'{"done":true}'
        assert state["resident"] is None
        assert all(payload[name] is False for name in ("think", "stream", "truncate", "shift"))
        model, ctx = payload["model"], payload["options"]["num_ctx"]
        if payload["options"]["num_predict"] == 1:
            if state["guard_oom"]:
                raise HTTPError("local", 500, "oom", {}, BytesIO(b'{"error":"out of memory"}'))
            if state["guard"]:
                raise HTTPError(
                    "local", 400, "excess", {}, BytesIO(b'{"error":"prompt exceeds the available context size"}'),
                )
            state["resident"] = (model, ctx)
            return _reply(model, state["output"])
        qid = strict_json(payload["messages"][1]["content"])["question_id"]
        repeated = (model, qid) in state["calls"]
        state["calls"].append((model, qid))
        tokens = state["per_question_tokens"].get(qid, state["tokens"])
        if tokens is None:
            raise HTTPError("local", 400, "excess", {}, BytesIO(b'{"error":"prompt exceeds available context"}'))
        if "format" in payload:
            assert payload["format"] == schema_validator("generator_output").schema
        text = state["per_question_output"].get(qid, state["output"])
        if repeated and state["repeat_output"]:
            text = state["repeat_output"]
        if state["phase"] == "run" and model == MODEL_TAGS[0]:
            if qid == "QA_P0001":
                if not state["failed_once"]:
                    state["failed_once"] = True
                    raise TimeoutError
                text = INVALID
            elif qid == "QA_P0002":
                raise HTTPError("local", 422, "backend", {}, BytesIO(b"test backend failure"))
        effective = ctx if state["effective_context"] == "requested" else state["effective_context"]
        state["resident"] = (model, effective)
        return _reply(model, text, tokens, state["done_reasons"].get(qid, "stop"))

    def client(model, **kwargs):
        return OllamaClient(model, request=request, retry_delay_seconds=0, **kwargs)

    monkeypatch.setattr(run_generation, "OllamaClient", client)
    # Keep gate-state tests independent of the reviewed launch constant.
    monkeypatch.setattr(run_generation, "OFFICIAL_PILOT_ENABLED", False)
    monkeypatch.setattr(run_generation, "_hardware", lambda: [{"name": "Test GPU", "driver_version": "1", "memory_mib": 12000}])
    return state


def _cli(args, root, capsys, expected=0):
    assert main(args, root=root) == expected
    result = capsys.readouterr()
    return json.loads(result.out) if result.out else result.err


def test_v2_changes_only_the_system_messages_and_prompt_dependent_hashes(tmp_path, capsys):
    v1 = _cli(["validate-inputs"], tmp_path, capsys)
    v2 = _cli(["validate-inputs", "--prompt-version", "gen_pilot_v2"], tmp_path, capsys)
    assert v1["prompt_version"] == "gen_pilot_v1"
    assert v2["prompt_version"] == "gen_pilot_v2"
    assert v1["dataset"] == v2["dataset"] and v1["dataset_version"] == v2["dataset_version"] == PILOT_VERSION
    assert v2["dataset"]["source_sha256"] == PILOT_SHA256
    assert v1["assignment_list_hash"] == "sha256:81b4f40466c2caf06174d4400569a5129c4a821aae8c4341aaea73b2de1dba48"
    assert v2["assignment_list_hash"] == "sha256:001d4abb75ca8fa4c70c8cf5786dc8e89898805b17bdb2d5a0ac6772f25f0e89"
    assert v1["prompt_hash"] == input_builder.PILOT_PROMPT_SHA256["gen_pilot_v1"]
    assert v2["prompt_hash"] == input_builder.PILOT_PROMPT_SHA256["gen_pilot_v2"]

    render = ["render", "--split", "pilot"]
    original = _cli(render, tmp_path, capsys)
    refined = _cli([*render, "--prompt-version", "gen_pilot_v2"], tmp_path, capsys)
    assert len(original) == len(refined) == 20
    for old, new in zip(original, refined, strict=True):
        assert (old["question_id"], old["input_hash"]) == (new["question_id"], new["input_hash"])
        assert old["messages"][1] == new["messages"][1]
        assert old["messages"][0] != new["messages"][0]
        assert old["messages_hash"] != new["messages_hash"]
    text = refined[0]["messages"][0]["content"]
    example = next(line for line in text.splitlines() if line.startswith('{"answer":25,'))
    parsed = parse_output(example, strict=True)
    assert parsed["parse_status"] == "OK"
    assert parsed["evidence_refs"] == [
        {"item_code": "demo_no_phai_tra", "year": 2025}, {"item_code": "demo_tong_tai_san", "year": 2025},
    ]
    assert parsed["program"]["args"][0]["args"] == [{"ref": cell} for cell in parsed["evidence_refs"]]


def test_modified_pilot_prompt_fails_its_registered_digest(tmp_path, capsys, monkeypatch):
    (tmp_path / "gen_pilot_v2.txt").write_text("changed prompt", encoding="utf-8")
    input_builder._template.cache_clear()
    monkeypatch.setattr(input_builder, "PROMPT_DIR", tmp_path)
    assert "pilot prompt SHA-256 differs" in _cli(["validate-inputs", "--prompt-version", "gen_pilot_v2"],
                                                 tmp_path, capsys, 2)


@pytest.mark.parametrize("mode", ["prompt_json", "schema"])
def test_targeted_v2_probe_freezes_the_variant_identity(simulated_ollama, tmp_path, capsys, mode, monkeypatch):
    model = MODEL_TAGS[1]
    qid = "QA_P0010"
    simulated_ollama["output"] = canonical_json({**COMPLETION, "expression": "[demo_no_phai_tra|2025]"}).decode()
    args = ["preflight", "--split", "pilot", "--model", model, "--run-id", "refinement", "--prompt-version",
            "gen_pilot_v2", "--num-ctx", "24576", "--max-tokens", "1024", "--format-mode", mode]
    assert "requires a single-question" in _cli(args, tmp_path, capsys, 2)
    assert not simulated_ollama["calls"]
    result = _cli([*args, "--question-id", qid], tmp_path, capsys)
    path = run_path(tmp_path, "preflight", PILOT_VERSION, "refinement")
    manifest, _, records = load_frozen_run(path, expected_manifest_hash=result["manifest_hash"])
    assert simulated_ollama["calls"] == [(model, qid), (model, qid)]
    assert manifest["preflight_checks"] == {"no_truncation": True, "deterministic_repeat": True}
    assert records[0]["program"] == {"ref": {"item_code": "demo_no_phai_tra", "year": 2025}}
    expected, _ = input_builder.load_pilot_inputs(prompt_version="gen_pilot_v2")
    assert manifest["assigned_inputs"] == [run_generation._assignment(item) for item in expected if item.question_id == qid]
    identity = manifest["identity"]
    assert identity["prompt_version"] == "gen_pilot_v2" and identity["prompt_hash"] == input_builder.prompt_hash("gen_pilot_v2")
    assert records[0]["cache_key"] != candidate_key({**records[0], "prompt_version": "gen_pilot_v1",
                                                   "prompt_hash": input_builder.prompt_hash("gen_pilot_v1")})
    assert identity["config"]["num_ctx"] == 24576 and identity["config"]["max_tokens"] == 1024

    run = ["run", "--split", "pilot", "--model", model, "--run-id", "disallowed", "--num-ctx", "24576",
           "--preflight-run-id", "refinement", "--preflight-manifest-hash", result["manifest_hash"]]
    assert "official pilot generation is blocked" in _cli(run, tmp_path, capsys, 2)
    monkeypatch.setattr(run_generation, "OFFICIAL_PILOT_ENABLED", True)
    assert "requires a trusted registry" in _cli(run, tmp_path, capsys, 2)
    assert not (tmp_path / "official").exists()


def _v2_roster_args(model, run_id):
    return ["preflight", "--split", "pilot", "--model", model, "--run-id", run_id,
            "--prompt-version", "gen_pilot_v2", "--num-ctx", "24576", "--max-tokens", "1024"]


@pytest.mark.parametrize(("question", "expression"), [
    ("QA_P0015", "[demo_sales|2024]"), ("QA_P0016", None), ("QA_P0016", "100"),
])
def test_v2_roster_rejects_ineligible_qwen_probe(simulated_ollama, tmp_path, capsys, question, expression):
    simulated_ollama["output"] = canonical_json({**COMPLETION, "expression": expression}).decode()
    single = _v2_roster_args(MODEL_TAGS[0], "probe")
    prior = _cli([*single, "--question-id", question], tmp_path, capsys)
    roster = _v2_roster_args(MODEL_TAGS[1], "roster")
    initial_calls = simulated_ollama["calls"].copy()
    args = [*roster, "--context-scan", "--v2-roster", "probe", prior["manifest_hash"]]
    assert "requires a passing Qwen QA_P0016 syntax probe" in _cli(args, tmp_path, capsys, 2)
    assert simulated_ollama["calls"] == initial_calls
    assert not run_path(tmp_path, "preflight", PILOT_VERSION, "roster").exists()


def test_v2_roster_freezes_40_unique_assignments_and_keeps_official_blocked(simulated_ollama, tmp_path, capsys):
    simulated_ollama["output"] = canonical_json({**COMPLETION, "answer": 100, "unit": "VND",
                                                "expression": "[demo_sales|2024]"}).decode()
    single = _v2_roster_args(MODEL_TAGS[0], "probe")
    qwen = _cli([*single, "--question-id", "QA_P0016"], tmp_path, capsys)
    simulated_ollama["per_question_output"] = {
        "QA_P0001": canonical_json(COMPLETION).decode(), "QA_P0002": INVALID,
        "QA_P0003": canonical_json({**COMPLETION, "expression": "100"}).decode(),
    }
    pairs = set()
    for index, model in enumerate(MODEL_TAGS):
        run_id = f"roster-{index}"
        args = [*_v2_roster_args(model, run_id), "--context-scan"]
        assert "verified full-roster gate" in _cli(args, tmp_path, capsys, 2)
        gate = ["--v2-roster", "probe", qwen["manifest_hash"]]
        assert "manifest SHA-256 mismatch" in _cli([*args, *gate[:-1], sha256(b"other")], tmp_path, capsys, 2)
        run = _cli([*args, *gate], tmp_path, capsys)
        verify = ["verify", "--namespace", "preflight", "--dataset-version", PILOT_VERSION, "--run-id", run_id,
                  "--expected-manifest-hash", run["manifest_hash"]]
        frozen = _cli(verify, tmp_path, capsys)
        assert frozen["full_roster_gate"] == {
            "qwen_probe_run_id": "probe",
            "qwen_probe_manifest_hash": qwen["manifest_hash"], "qwen_probe_question_id": "QA_P0016",
        }
        assert frozen["preflight_checks"] == {"no_truncation": True, "deterministic_repeat": True}
        assert frozen["stats"]["responses"] == len(frozen["assigned_inputs"]) == 20
        assert frozen["stats"]["unattempted"] == 0
        results = {row["question_id"]: row for row in frozen["response_checks"]}
        assert results["QA_P0001"]["parse_status"] == "OK" and not results["QA_P0001"]["has_cell_reference"]
        assert results["QA_P0001"]["answer_form"] == "structured_abstention"
        assert results["QA_P0002"]["answer_form"] == "unparsed"
        assert results["QA_P0003"]["answer_form"] == "other_null_answer"
        assert results["QA_P0004"]["answer_form"] == "numeric_answer" and results["QA_P0004"]["has_cell_reference"]
        pairs.update((model, qid) for qid in frozen["outcomes"])
        official = ["run", "--split", "pilot", "--model", model, "--run-id", f"official-{index}",
                    "--preflight-run-id", run_id, "--preflight-manifest-hash", run["manifest_hash"]]
        assert "official pilot generation is blocked" in _cli(official, tmp_path, capsys, 2)
    assert len(pairs) == 40 and not (tmp_path / "official").exists()


def _write_registry(path, registry):
    blob = canonical_json(registry)
    path.write_bytes(blob)
    return ["reconcile", "--registry", str(path), "--expected-registry-hash", sha256(blob)]


def test_historical_v1_reconciliation(simulated_ollama, tmp_path, capsys):
    ledger = []
    for index, model in enumerate(MODEL_TAGS):
        prior_id = f"legacy-preflight-{index}"
        result = _cli(["preflight", "--split", "pilot", "--model", model, "--run-id", prior_id], tmp_path, capsys)
        preflight, digest, rows = load_frozen_run(run_path(tmp_path, "preflight", PILOT_VERSION, prior_id),
                                                  expected_manifest_hash=result["manifest_hash"])
        run_id = f"legacy-run-{index}"
        identity = {**preflight["identity"], "run_id": run_id}
        cache = RunCache(tmp_path, "official", identity, preflight["assigned_inputs"], mode="run",
                         preflight_manifest_hash=digest, dataset=preflight["dataset"])
        for row in rows:
            record = {**row, **identity}
            record["cache_key"] = record["candidate_id"] = candidate_key(record)
            cache.write(record["question_id"], record["attempts"], record)
        cache.freeze()
        ledger.append({"run_id": run_id, "model_id": model, "manifest_hash": cache.manifest_hash, "supersession": None})
    registry = {"version": "official_run_registry/1", "dataset_version": PILOT_VERSION, "runs": ledger}
    report = _cli(_write_registry(tmp_path / "legacy-registry.json", registry), tmp_path, capsys)
    assert report["assigned"] == report["parsed_ok"] == 40


def _pending_entry(run_id, model):
    return {"run_id": run_id, "model_id": model, "manifest_hash": None,
            "supersession": None, "admission_registry_sha256": None}


@pytest.fixture
def official_registration(simulated_ollama, tmp_path, capsys):
    simulated_ollama["output"] = canonical_json({**COMPLETION, "expression": "[synthetic_sales|2024]"}).decode()
    probe = _cli([*_v2_roster_args(MODEL_TAGS[0], "test-probe"), "--question-id", "QA_P0016"], tmp_path, capsys)
    pins = {}
    for index, model in enumerate(MODEL_TAGS):
        run_id = f"test-preflight-{index}"
        result = _cli([*_v2_roster_args(model, run_id), "--context-scan", "--v2-roster", "test-probe",
                       probe["manifest_hash"]], tmp_path, capsys)
        pins[model] = {"run_id": run_id, "manifest_hash": result["manifest_hash"]}
    inputs = _cli(["validate-inputs", "--prompt-version", "gen_pilot_v2"], tmp_path, capsys)
    return {
        "version": "official_run_registry/2", "dataset_version": PILOT_VERSION,
        "dataset_source_sha256": PILOT_SHA256, "assignment_list_hash": inputs["assignment_list_hash"],
        "prompt_version": inputs["prompt_version"], "prompt_hash": inputs["prompt_hash"],
        "d05_approval_ref": "Synthetic approval fixture", "preflights": pins,
        "runs": [_pending_entry(f"pilot-{i}", model) for i, model in enumerate(MODEL_TAGS)],
    }


def _official_args(path, registry, run_id, model):
    pin = registry["preflights"][model]
    return ["run", "--split", "pilot", "--model", model, "--run-id", run_id, "--prompt-version", "gen_pilot_v2",
            "--num-ctx", "24576", "--d05-approval-ref", registry["d05_approval_ref"], "--preflight-run-id", pin["run_id"],
            "--preflight-manifest-hash", pin["manifest_hash"], *_write_registry(path, registry)[1:]]


def test_official_registry_template_cannot_authorize_launch(tmp_path, capsys, monkeypatch):
    path = input_builder.ROOT / "docs" / "ISSUE_14_OFFICIAL_REGISTRY_TEMPLATE.json"
    blob = path.read_bytes()
    template = strict_json(blob.decode("utf-8"))
    entry = template["runs"][0]
    model = entry["model_id"]
    pin = template["preflights"][model]

    def unexpected_backend(*args, **kwargs):
        pytest.fail("public launch template reached backend setup")

    monkeypatch.setattr(run_generation, "OFFICIAL_PILOT_ENABLED", True)
    monkeypatch.setattr(run_generation, "_configure", unexpected_backend)
    args = ["run", "--split", "pilot", "--model", model, "--run-id", entry["run_id"],
            "--prompt-version", template["prompt_version"], "--num-ctx", "24576",
            "--d05-approval-ref", template["d05_approval_ref"], "--preflight-run-id", pin["run_id"],
            "--preflight-manifest-hash", pin["manifest_hash"], "--registry", str(path),
            "--expected-registry-hash", sha256(blob)]
    assert "invalid official run registry" in _cli(args, tmp_path, capsys, 2)
    assert not (tmp_path / "official").exists()


@pytest.mark.parametrize(("target", "value", "error"), [
    ("--prompt-version", "gen_pilot_v1", "requested prompt differs"),
    ("--num-ctx", "32768", "context or output budget differs"),
    ("--model", MODEL_TAGS[1], "pre-registered and pending for the requested model"),
    ("--preflight-manifest-hash", sha256(b"wrong preflight"), "requested preflight differs"),
    ("--d05-approval-ref", "Wrong approval fixture", "D-05 approval reference differs"),
    ("--run-id", "unregistered", "pre-registered and pending"),
    ("--expected-registry-hash", sha256(b"wrong registry"), "official registry SHA-256 mismatch"),
    ("assignment_list_hash", sha256(b"wrong roster"), "wrong pilot split, dataset or assignment roster"),
    ("dataset_source_sha256", sha256(b"wrong input"), "wrong pilot split, dataset or assignment roster"),
    ("prompt_hash", sha256(b"wrong prompt"), "wrong prompt identity"),
    ("other-preflight-pin", sha256(b"wrong other preflight"), "manifest SHA-256 mismatch"),
    ("swapped-preflight", None, "approved preflight differs from the locked model"),
])
def test_official_admission_rejects_wrong_lock_before_configuration(
    official_registration, target, value, error, tmp_path, capsys, monkeypatch,
):
    monkeypatch.setattr(run_generation, "OFFICIAL_PILOT_ENABLED", True)

    def unexpected_backend(*args, **kwargs):
        pytest.fail("invalid admission reached backend setup")

    monkeypatch.setattr(run_generation, "_configure", unexpected_backend)
    registry = official_registration
    if target == "other-preflight-pin":
        registry["preflights"][MODEL_TAGS[1]]["manifest_hash"] = value
    elif target == "swapped-preflight":
        registry["preflights"][MODEL_TAGS[1]] = registry["preflights"][MODEL_TAGS[0]].copy()
    elif not target.startswith("--"):
        registry[target] = value
    command = _official_args(tmp_path / "registration.json", registry, "pilot-0", MODEL_TAGS[0])
    if target.startswith("--"):
        command[command.index(target) + 1] = value
    assert error in _cli(command, tmp_path, capsys, 2)
    assert not (tmp_path / "official").exists()


def test_official_admission_rejects_live_model_identity_drift(
    official_registration, simulated_ollama, tmp_path, capsys, monkeypatch,
):
    configure = run_generation._configure

    def replaced_model(*args, **kwargs):
        client, backend, _, config, metadata = configure(*args, **kwargs)
        return client, backend, sha256(b"different live weights"), config, metadata

    monkeypatch.setattr(run_generation, "OFFICIAL_PILOT_ENABLED", True)
    monkeypatch.setattr(run_generation, "_configure", replaced_model)
    before = simulated_ollama["calls"].copy()
    command = _official_args(tmp_path / "registration.json", official_registration, "pilot-0", MODEL_TAGS[0])
    assert "live official model, configuration or host differs" in _cli(command, tmp_path, capsys, 2)
    assert simulated_ollama["calls"] == before and not (tmp_path / "official").exists()


def test_simulated_pilot_freezes_invalid_retry_and_reconciles_all_pairs(
    official_registration, simulated_ollama, tmp_path, capsys, monkeypatch,
):
    registry = official_registration
    ledger = tmp_path / "registration.json"
    command = _official_args(ledger, registry, "pilot-0", MODEL_TAGS[0])
    assert "official pilot generation is blocked" in _cli(command, tmp_path, capsys, 2)
    monkeypatch.setattr(run_generation, "OFFICIAL_PILOT_ENABLED", True)
    simulated_ollama["per_question_output"] = {
        "QA_P0003": canonical_json({**COMPLETION, "answer": 100, "unit": "VND"}).decode(),
        "QA_P0004": canonical_json(COMPLETION).decode(),
    }
    runs = registry["runs"]
    for index, entry in enumerate(runs):
        run_id, model = entry["run_id"], entry["model_id"]
        run_args = _official_args(ledger, registry, run_id, model)
        simulated_ollama["phase"] = "run"
        run = _cli(run_args, tmp_path, capsys, 1 if index == 0 else 0)
        path = run_path(tmp_path, "official", PILOT_VERSION, run_id)
        with pytest.raises(ValueError, match="trusted"):
            load_frozen_run(path)
        manifest, digest, rows = load_frozen_run(path, expected_manifest_hash=run["manifest_hash"])
        assert manifest["preflight_manifest_hash"] == registry["preflights"][model]["manifest_hash"]
        assert manifest["assignment_list_hash"] == registry["assignment_list_hash"]
        assert manifest["official_admission"]["d05_approval_ref"] == registry["d05_approval_ref"]
        assert manifest["official_admission"]["registry_sha256"] == run_args[-1]
        assert manifest["stop_reason"] is None and manifest["stats"]["unattempted"] == 0
        if index == 0:
            assert rows[0]["raw_output"] == INVALID and rows[0]["parse_status"] == "SCHEMA_INVALID"
            assert [attempt["outcome"] for attempt in rows[0]["attempts"]] == ["transport_error", "response"]
            assert manifest["outcomes"]["QA_P0002"] == "backend_error"
            assert rows[-1]["question_id"] == "QA_P0020"
        entry.update(manifest_hash=digest, admission_registry_sha256=run_args[-1])
    args = _write_registry(ledger, registry)
    report = _cli(args, tmp_path, capsys)
    assert report["assigned"] == len(report["pairs"]) == 40
    assert report["parsed_ok"] == 38 and report["meets_proposed_count"]
    assert report["answer_forms"] == {
        "numeric_answer": 2, "structured_abstention": 2, "other_null_answer": 34,
        "unparsed": 1, "no_response": 1,
    }
    qwen = next(run for run in report["runs"] if run["model_id"] == MODEL_TAGS[0])
    assert qwen["answer_forms"] == {
        "numeric_answer": 1, "structured_abstention": 1, "other_null_answer": 16,
        "unparsed": 1, "no_response": 1,
    }
    qwen_pairs = {pair["question_id"]: pair for pair in report["pairs"] if pair["model_id"] == MODEL_TAGS[0]}
    assert (qwen_pairs["QA_P0004"]["outcome"], qwen_pairs["QA_P0004"]["answer_form"]) == ("OK", "structured_abstention")
    assert qwen_pairs["QA_P0002"]["answer_form"] == "no_response"
    assert len({(pair["model_id"], pair["question_id"]) for pair in report["pairs"]}) == 40
    assert report["registry_sha256"] == args[-1] and report["superseded_runs"] == []
    stale_blob = ledger.read_bytes()
    ledger.write_bytes(stale_blob + b"\n")
    assert "registry SHA-256 mismatch" in _cli(args, tmp_path, capsys, 2)
    for field, value, error in (
        ("d05_approval_ref", "Different synthetic approval", "approval or launch registry identity differs"),
        ("assignment_list_hash", sha256(b"other roster"), "wrong pilot split, dataset or assignment roster"),
        ("prompt_hash", sha256(b"other prompt"), "wrong prompt identity"),
    ):
        assert error in _cli(_write_registry(ledger, {**registry, field: value}), tmp_path, capsys, 2)
    wrong_entry = {**runs[0], "admission_registry_sha256": sha256(b"different launch registry")}
    assert "approval or launch registry identity differs" in _cli(
        _write_registry(ledger, {**registry, "runs": [wrong_entry, runs[1]]}), tmp_path, capsys, 2,
    )

    replacement = "pilot-0-replacement"
    simulated_ollama["phase"] = "replacement"
    approval = {"replacement_run_id": replacement, "approval_ref": "Synthetic supersession fixture", "reason": "Test rerun"}
    runs[0]["supersession"] = approval
    runs.append(_pending_entry(replacement, MODEL_TAGS[0]))
    rerun_args = _official_args(ledger, registry, replacement, MODEL_TAGS[0])
    rerun = _cli(rerun_args, tmp_path, capsys)
    runs[-1].update(manifest_hash=rerun["manifest_hash"], admission_registry_sha256=rerun_args[-1])
    ledger.write_bytes(stale_blob)
    assert "inventory differs" in _cli(args, tmp_path, capsys, 2)
    interrupted = run_path(tmp_path, "official", PILOT_VERSION, "interrupted")
    interrupted.mkdir()
    runs.append({**_pending_entry(interrupted.name, MODEL_TAGS[0]), "admission_registry_sha256": args[-1],
                 "supersession": {**approval, "approval_ref": ""}})
    assert "require an approval" in _cli(_write_registry(ledger, registry), tmp_path, capsys, 2)
    runs[-1]["supersession"] = {**approval, "replacement_run_id": "pilot-0"}
    runs[0]["supersession"] = {**approval, "replacement_run_id": interrupted.name}
    assert "contain a cycle" in _cli(_write_registry(ledger, registry), tmp_path, capsys, 2)
    runs[0]["supersession"] = approval
    args = _write_registry(ledger, registry)
    report = _cli(args, tmp_path, capsys)
    assert report["assigned"] == report["parsed_ok"] == 40
    assert report["answer_forms"] == {
        "numeric_answer": 2, "structured_abstention": 2, "other_null_answer": 36,
        "unparsed": 0, "no_response": 0,
    }
    assert {entry["status"] for entry in report["superseded_runs"]} == {"frozen", "interrupted"}
    assert {entry["run_id"] for entry in report["superseded_runs"]} == {"pilot-0", interrupted.name}
    path = run_path(tmp_path, "official", PILOT_VERSION, "pilot-0") / "attempts.jsonl"
    path.chmod(stat.S_IREAD | stat.S_IWRITE)
    with path.open("ab") as stream:
        stream.write(b"{}\n")
    assert "SHA-256 mismatch for attempts" in _cli(args, tmp_path, capsys, 2)


@pytest.mark.parametrize(
    ("state_override", "mode", "stop"),
    [
        ({"guard": False}, "prompt_json", "no_truncation_guard_unconfirmed"),
        ({"guard_oom": True}, "prompt_json", "out_of_memory"),
        ({"tokens": 7168}, "prompt_json", "input_budget_exceeded"),
        ({"effective_context": None}, "prompt_json", "effective_context_unconfirmed"),
        ({"effective_context": 4096}, "prompt_json", "active_context_shorter_than_requested"),
        ({"output": INVALID}, "schema", "structured_output_failed_full_validation"),
        ({"repeat_output": canonical_json({**COMPLETION, "explanation_vi": "test change"}).decode()},
         "prompt_json", "deterministic_repeat_failed"),
    ],
)
def test_preflight_stops_and_freezes_failed_checks(simulated_ollama, state_override, mode, stop, tmp_path, capsys):
    simulated_ollama.update(state_override)
    result = _cli(
        ["preflight", "--split", "pilot", "--model", MODEL_TAGS[0], "--run-id", "unsafe",
         "--format-mode", mode, "--limit", "1"],
        tmp_path, capsys, 1,
    )
    assert result["stop_reason"] == stop
    manifest, _, records = load_frozen_run(
        run_path(tmp_path, "preflight", PILOT_VERSION, "unsafe"), expected_manifest_hash=result["manifest_hash"],
    )
    if stop in {"no_truncation_guard_unconfirmed", "out_of_memory"}:
        assert not records and manifest["preflight_checks"] == {"no_truncation": False}
        assert "preflight_checks.jsonl" in manifest["files"]
    else:
        assert len(records) == 1


def test_context_scan_preserves_full_roster_and_exact_counts(simulated_ollama, tmp_path, capsys):
    simulated_ollama.update(per_question_tokens={"QA_P0001": None, "QA_P0002": 7168},
                            done_reasons={"QA_P0003": "length"})
    command = ["preflight", "--split", "pilot", "--model", MODEL_TAGS[0], "--context-scan"]
    small = _cli([*command, "--run-id", "small"], tmp_path, capsys, 1)
    assert small["stop_reason"] == "context_rejected"
    assert small["stats"]["responses"] == 19 and small["stats"]["unattempted"] == 0
    simulated_ollama.update(per_question_tokens={"QA_P0001": 19200}, done_reasons={})
    large = _cli([*command, "--run-id", "larger", "--num-ctx", "24576", "--max-tokens", "2048"], tmp_path, capsys)
    verified = _cli(["verify", "--namespace", "preflight", "--dataset-version", PILOT_VERSION,
                     "--run-id", "larger", "--expected-manifest-hash", large["manifest_hash"]], tmp_path, capsys)
    assert verified["response_checks"][0]["prompt_tokens"] == 19200
    assert len(verified["response_checks"]) == 20 and verified["preflight_checks"]["deterministic_repeat"]
    probe = _cli(["preflight", "--split", "pilot", "--model", MODEL_TAGS[0], "--question-id", "QA_P0001",
                  "--run-id", "schema-probe", "--format-mode", "schema", "--num-ctx", "24576"], tmp_path, capsys)
    path = run_path(tmp_path, "preflight", PILOT_VERSION, "schema-probe")
    manifest, _, _ = load_frozen_run(path, expected_manifest_hash=probe["manifest_hash"])
    assert [row["question_id"] for row in manifest["assigned_inputs"]] == ["QA_P0001"]


def test_old_backend_preflight_cannot_authorize_run(simulated_ollama, tmp_path, capsys, monkeypatch):
    model = MODEL_TAGS[0]
    client = run_generation.OllamaClient

    def old_client(model, **kwargs):
        result = client(model, **kwargs)
        request = result._request

        def old_request(method, path, payload, timeout):
            if path == "/api/version":
                return b'{"version":"0.40.21"}'
            return request(method, path, payload, timeout)

        result._request = old_request
        return result

    args = ["preflight", "--split", "pilot", "--model", model, "--run-id", "old-backend"]
    with monkeypatch.context() as patch:
        patch.setattr(run_generation, "OllamaClient", old_client)
        assert "expected Ollama 0.40.22" in _cli(args, tmp_path, capsys, 2)
        assert not list(tmp_path.iterdir())
        patch.setattr(run_generation, "EXPECTED_VERSION", "0.40.21")
        old = _cli(args, tmp_path, capsys)

    upstream_args = ["run", "--split", "pilot", "--model", model, "--run-id", "old-prior",
                     "--preflight-run-id", "old-backend", "--preflight-manifest-hash", old["manifest_hash"]]
    monkeypatch.setattr(run_generation, "OFFICIAL_PILOT_ENABLED", True)
    assert "requires a trusted registry" in _cli(upstream_args, tmp_path, capsys, 2)
    assert not (tmp_path / "official").exists()


@pytest.fixture
def frozen_candidate(tmp_path, capsys):
    result = _cli(["run", "--model", MOCK_MODEL, "--run-id", "schema", "--limit", "1"], tmp_path, capsys)
    path = run_path(tmp_path, "mock", input_builder.DATASET_VERSION, "schema")
    return load_frozen_run(path, expected_manifest_hash=result["manifest_hash"])[2][0]


@pytest.mark.parametrize("verifier", ["B0", "B1", "B2", "P1"])
def test_verifier_schema_positive_and_candidate_join(verifier, frozen_candidate):
    check_names = ("question_spec", "evidence", "period", "scope", "formula", "calculation", "unit")
    checks = dict.fromkeys(check_names, "PASS" if verifier == "P1" else "NOT_APPLICABLE")
    if verifier == "B2":
        checks["calculation"] = "PASS"
    llm = None
    if verifier == "B1":
        llm = {
            "model_id": "test-judge", "model_digest": sha256(b"weights"), "prompt_version": "test",
            "prompt_hash": sha256(b"prompt"), "raw_output": "ACCEPT", "thinking_text": None,
            "parse_status": "OK", "config": {
                key: frozen_candidate["config"][key] for key in ("provider", "temperature", "max_tokens", "top_p", "seed")
            },
            "runtime": frozen_candidate["runtime"],
        }
    verdict = {
        "schema_version": "verifier_output/1.0", "verifier_id": verifier, "verifier_version": "v1-test",
        "candidate_id": frozen_candidate["candidate_id"], "question_id": frozen_candidate["question_id"],
        "candidate_cache_key": frozen_candidate["cache_key"], "verdict": "ACCEPT", "reason_codes": [],
        "check_results": checks, "scores": [], "llm": llm, "trace": [], "created_at": "2026-12-09T00:13:42Z",
    }
    assert read_verifier_output(verdict, frozen_candidate) == verdict
    for field in ("candidate_id", "question_id", "candidate_cache_key"):
        with pytest.raises(ValueError, match="frozen candidate"):
            read_verifier_output({**verdict, field: sha256(b"other")}, frozen_candidate)
    with pytest.raises(ValidationError):
        read_verifier_output({**verdict, "created_at": "2026-02-30T00:13:42Z"}, frozen_candidate)


@pytest.mark.parametrize(("field", "value"), [
    ("error_class", "TimeoutError"), ("http_status", 400), ("error_body_base64", "AA=="),
    ("started_at", "2026-12-09T00:00:00"), ("outcome", "backend_error"),
])
def test_timestamp_and_attempt_outcome_consistency(frozen_candidate, field, value):
    record = copy.deepcopy(frozen_candidate)
    record["attempts"][0][field] = value
    with pytest.raises(ValidationError):
        schema_validator("candidate").validate(record)
