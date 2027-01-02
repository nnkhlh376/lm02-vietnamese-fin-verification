"""B1 LLM-as-a-Judge (Issue #23): parser, judge view, verifier record and resumable runs.

All model calls use MockModelClient or a stub request function; no network. Candidates come
from a mock run of the generator batch CLI over the checked-in hypothetical fixture. No gold,
label or TEST file is read: split tests put invented records under tickers of a temporary split file.
"""

import json
import shutil
from pathlib import Path

import pytest
from jsonschema import ValidationError

from src.eval.io import load_verifier_outputs
from src.generation import run_generation
from src.generation.cache import load_frozen_run, run_path
from src.generation.contracts import (
    ROOT,
    canonical_json,
    json_hash,
    read_verifier_output,
    schema_validator,
    sha256,
)
from src.generation.input_builder import DATASET_VERSION, G2_DATASETS
from src.generation.mock_client import MockModelClient
from src.generation.model_client import (
    GenerationConfig,
    Message,
    ModelCallError,
    ModelResponse,
)
from src.generation.ollama_client import OllamaClient
from src.generation.run_generation import MOCK_MODEL
from src.generation.run_generation import main as generate
from src.verifiers import judge_run, llm_judge
from src.verifiers.llm_judge import (
    JudgeInputError,
    build_messages,
    judge_view,
    parse_judgment,
    to_verifier_output,
)

FIXTURE = ROOT / "tests" / "fixtures" / "qa_inputs_phase_a.jsonl"
ACCEPT = '{"verdict":"ACCEPT","reason_codes":[],"explanation_vi":"Đúng."}'
REJECT = '{"verdict":"REJECT","reason_codes":["WRONG_PERIOD"],"explanation_vi":"Sai kỳ."}'
ABSTAIN = '{"verdict":"ABSTAIN","reason_codes":["MISSING_EVIDENCE"],"explanation_vi":"Thiếu dữ liệu."}'


@pytest.fixture
def cand_run(tmp_path, capsys):
    root = tmp_path / "cache"
    assert generate(["run", "--model", MOCK_MODEL, "--run-id", "b1-cands", "--limit", "3"], root=root) == 0
    digest = json.loads(capsys.readouterr().out)["manifest_hash"]
    path = run_path(root, "mock", DATASET_VERSION, "b1-cands")
    return path, digest


@pytest.fixture
def specs(cand_run):
    return [f"{cand_run[0]}={cand_run[1]}"], f"{FIXTURE}={sha256(FIXTURE.read_bytes())}"


@pytest.fixture
def candidates(cand_run):
    return load_frozen_run(cand_run[0], expected_manifest_hash=cand_run[1])[2]


@pytest.fixture
def inputs():
    rows = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {row["question_id"]: row for row in rows}


# ------------------------------------------------------------------ parser


@pytest.mark.parametrize(("text", "verdict", "codes"), [
    (ACCEPT, "ACCEPT", []),
    (REJECT, "REJECT", ["WRONG_PERIOD"]),
    (ABSTAIN, "ABSTAIN", ["MISSING_EVIDENCE"]),
    ("  \n" + ACCEPT + "\n ", "ACCEPT", []),
    ("```json\n" + REJECT + "\n```", "REJECT", ["WRONG_PERIOD"]),
    ("```\n" + ACCEPT + "\n```", "ACCEPT", []),
    ('{"verdict":"REJECT","reason_codes":["WRONG_PERIOD","MISSING_EVIDENCE"],"explanation_vi":""}', "REJECT",
     ["WRONG_PERIOD", "MISSING_EVIDENCE"]),
    ('{"verdict":"ABSTAIN","reason_codes":["SPEC_UNKNOWN","METADATA_UNKNOWN"],"explanation_vi":""}', "ABSTAIN",
     ["SPEC_UNKNOWN", "METADATA_UNKNOWN"]),
    ('{"verdict":"REJECT","reason_codes":["NO_ANSWER"],"explanation_vi":""}', "REJECT", ["NO_ANSWER"]),
])
def test_valid_replies_parse(text, verdict, codes):
    result = parse_judgment(text, finish_reason="stop")
    assert result["parse_status"] == "OK" and result["parse_error"] is None
    assert result["verdict"] == verdict and result["reason_codes"] == codes


@pytest.mark.parametrize(("text", "finish", "status", "error"), [
    ("", "stop", "EMPTY", "EMPTY"),
    ("   \n", "stop", "EMPTY", "EMPTY"),
    (ACCEPT, "length", "TRUNCATED", "OUTPUT_LIMIT"),
    ("Tôi nghĩ là ACCEPT", "stop", "PARSE_ERROR", "JSON_SYNTAX"),
    (ACCEPT + " Giải thích thêm.", "stop", "PARSE_ERROR", "JSON_SYNTAX"),
    ("Kết quả: " + ACCEPT, "stop", "PARSE_ERROR", "JSON_SYNTAX"),
    ("[" + ACCEPT + "]", "stop", "PARSE_ERROR", "NOT_AN_OBJECT"),
    ('{"verdict":"ACCEPT","verdict":"REJECT","reason_codes":[],"explanation_vi":""}', "stop", "PARSE_ERROR",
     "JSON_SYNTAX"),
    ('{"verdict":"ACCEPT","reason_codes":[],"explanation_vi":"","confidence":0.9}', "stop", "SCHEMA_INVALID",
     "FIELDS"),
    ('{"verdict":"ACCEPT","reason_codes":[]}', "stop", "SCHEMA_INVALID", "FIELDS"),
    ('{"verdict":"accept","reason_codes":[],"explanation_vi":""}', "stop", "SCHEMA_INVALID", "VERDICT"),
    ('{"verdict":"REJECT","reason_codes":"WRONG_PERIOD","explanation_vi":""}', "stop", "SCHEMA_INVALID",
     "REASON_CODES"),
    ('{"verdict":"REJECT","reason_codes":["WRONG_PERIOD","WRONG_PERIOD"],"explanation_vi":""}', "stop",
     "SCHEMA_INVALID", "REASON_CODES"),
    ('{"verdict":"ACCEPT","reason_codes":[],"explanation_vi":null}', "stop", "SCHEMA_INVALID", "EXPLANATION"),
    ('{"verdict":"REJECT","reason_codes":["SPEC_UNKNOWN"],"explanation_vi":""}', "stop", "SCHEMA_INVALID",
     "VERDICT_REASON_MISMATCH"),
    ('{"verdict":"REJECT","reason_codes":["CALC_ERROR"],"explanation_vi":""}', "stop", "SCHEMA_INVALID",
     "REASON_CODE_VOCABULARY"),
    ('{"verdict":"ABSTAIN","reason_codes":["NO_PROGRAM"],"explanation_vi":""}', "stop", "SCHEMA_INVALID",
     "REASON_CODE_VOCABULARY"),
    ('{"verdict":"ABSTAIN","reason_codes":["PROGRAM_NOT_GROUNDED"],"explanation_vi":""}', "stop", "SCHEMA_INVALID",
     "REASON_CODE_VOCABULARY"),
    ('{"verdict":"ABSTAIN","reason_codes":["VERIFIER_OUTPUT_INVALID"],"explanation_vi":""}', "stop",
     "SCHEMA_INVALID", "REASON_CODE_VOCABULARY"),
    ('{"verdict":"REJECT","reason_codes":["WRONG_ANSWER"],"explanation_vi":""}', "stop", "SCHEMA_INVALID",
     "REASON_CODE_VOCABULARY"),
    ('{"verdict":"ABSTAIN","reason_codes":["WRONG_PERIOD"],"explanation_vi":""}', "stop", "SCHEMA_INVALID",
     "VERDICT_REASON_MISMATCH"),
    ('{"verdict":"ABSTAIN","reason_codes":["WRONG_PERIOD","MISSING_EVIDENCE"],"explanation_vi":""}', "stop",
     "SCHEMA_INVALID", "VERDICT_REASON_MISMATCH"),
    ('{"verdict":"ACCEPT","reason_codes":["WRONG_PERIOD"],"explanation_vi":""}', "stop", "SCHEMA_INVALID",
     "VERDICT_REASON_MISMATCH"),
    ('{"verdict":"ACCEPT","reason_codes":["MISSING_EVIDENCE"],"explanation_vi":""}', "stop", "SCHEMA_INVALID",
     "VERDICT_REASON_MISMATCH"),
    ('{"verdict":"REJECT","reason_codes":[],"explanation_vi":""}', "stop", "SCHEMA_INVALID",
     "VERDICT_REASON_MISMATCH"),
    ('{"verdict":"ABSTAIN","reason_codes":[],"explanation_vi":""}', "stop", "SCHEMA_INVALID",
     "VERDICT_REASON_MISMATCH"),
    ('{"verdict":"ACCEPT","reason_codes":[],"explanation_vi":"x"}\n{"verdict":"REJECT"}', "stop",
     "PARSE_ERROR", "JSON_SYNTAX"),
    ('{"verdict":NaN,"reason_codes":[],"explanation_vi":""}', "stop", "PARSE_ERROR", "JSON_SYNTAX"),
])
def test_invalid_replies_are_classified_not_repaired(text, finish, status, error):
    result = parse_judgment(text, finish_reason=finish)
    assert (result["parse_status"], result["parse_error"]) == (status, error)
    assert result["verdict"] is None and result["reason_codes"] is None


def test_judge_codes_belong_to_the_shared_vocabulary():
    shared = set(schema_validator("verifier_output").schema["properties"]["reason_codes"]["items"]["enum"])
    assert set(llm_judge.REJECT_CODES) | set(llm_judge.ABSTAIN_CODES) <= shared


# ------------------------------------------------------------------ judge view


def test_view_shows_only_the_section_4_4_contract(candidates, inputs):
    candidate = {**candidates[0], "raw_output": "RAW-CANARY", "explanation_vi": "EXPLANATION-CANARY"}
    view = judge_view(candidate, inputs[candidate["question_id"]])
    assert set(view) == {"question_vi", "visible_context", "candidate"}
    assert set(view["candidate"]) == {"answer", "unit", "scale", "evidence_refs", "program"}
    system, user = build_messages(view)
    assert system.role == "system" and user.role == "user"
    for hidden in ("RAW-CANARY", "EXPLANATION-CANARY", candidate["model_id"], candidate["prompt_version"],
                   candidate["cache_key"], candidate["run_id"]):
        assert hidden not in user.content and hidden not in system.content
    assert json.loads(user.content) == view


def test_view_requires_the_exact_input_the_candidate_answered(candidates, inputs):
    candidate = candidates[0]
    record = json.loads(json.dumps(inputs[candidate["question_id"]]))
    record["visible_context"]["rows"][0]["value"] += 1
    with pytest.raises(JudgeInputError, match="not the input"):
        judge_view(candidate, record)
    other = next(qid for qid in inputs if qid != candidate["question_id"])
    with pytest.raises(JudgeInputError, match="not the input"):
        judge_view(candidate, inputs[other])


@pytest.mark.parametrize("where", ["root", "row"])
def test_view_refuses_gold_fields_in_visible_input(candidates, inputs, where):
    candidate = candidates[0]
    record = json.loads(json.dumps(inputs[candidate["question_id"]]))
    if where == "root":
        record["gold_answer"] = "canary"
    else:
        record["visible_context"]["rows"][0]["gold_answer"] = "canary"
    with pytest.raises(JudgeInputError, match="gold field"):
        judge_view(candidate, record)


def test_view_refuses_malformed_or_legacy_candidates(candidates, inputs):
    candidate = candidates[0]
    with pytest.raises(ValidationError):
        judge_view({**candidate, "gold_verdict": "REJECT"}, inputs[candidate["question_id"]])
    legacy = json.loads((ROOT / "tests" / "fixtures" / "candidates_mock.jsonl").read_bytes().splitlines()[0])
    with pytest.raises(JudgeInputError, match="candidate/1.0"):
        judge_view(legacy, inputs.get(legacy["question_id"], {}))


# ------------------------------------------------------------------ verifier record


RUN = {"verifier_version": "B1_test", "model_id": "mock-b1-judge", "model_digest": json_hash({"m": 1}),
       "prompt_version": llm_judge.PROMPT_VERSION, "prompt_hash": llm_judge.prompt_hash(),
       "config": {"provider": "mock", "temperature": 0.0, "max_tokens": 4096, "top_p": None, "seed": 1,
                  "think": "low", "num_ctx": 32768, "format_mode": "prompt_json"}}


def _judgment(candidate, text, finish="stop"):
    return {"candidate_id": candidate["candidate_id"], "question_id": candidate["question_id"],
            "candidate_cache_key": candidate["cache_key"], "raw_output": text, "thinking_text": "suy nghĩ",
            "runtime": llm_judge.runtime_record({"done_reason": finish, "latency_ms": 1.0}),
            **parse_judgment(text, finish_reason=finish)}


@pytest.mark.parametrize("text", [ACCEPT, REJECT, ABSTAIN])
def test_verifier_record_contract(candidates, text):
    candidate = candidates[0]
    record = to_verifier_output(candidate, _judgment(candidate, text), RUN)
    schema_validator("verifier_output", "1.1").validate(record)
    assert record["schema_version"] == "verifier_output/1.1"
    assert record["verifier_id"] == "B1" and record["verdict"] == json.loads(text)["verdict"]
    assert record["reason_codes"] == json.loads(text)["reason_codes"]
    assert (record["candidate_id"], record["question_id"], record["candidate_cache_key"]) == (
        candidate["candidate_id"], candidate["question_id"], candidate["cache_key"])
    assert set(record["check_results"].values()) == {"NOT_APPLICABLE"} and record["scores"] == []
    assert record["llm"]["raw_output"] == text and record["llm"]["parse_status"] == "OK"
    assert record["llm"]["thinking_text"] == "suy nghĩ"
    json.dumps(record, allow_nan=False)


def _no_reply(candidate):
    return llm_judge.no_reply_judgment(_judgment(candidate, ""), "TRANSPORT_EXHAUSTED")


@pytest.mark.parametrize(("text", "finish", "status", "reason"), [
    ("not json", "stop", "PARSE_ERROR", "JSON_SYNTAX"),
    ('{"verdict":"ABSTAIN","reason_codes":["VERIFIER_OUTPUT_INVALID"],"explanation_vi":""}', "stop",
     "SCHEMA_INVALID", "REASON_CODE_VOCABULARY"),
    (ACCEPT, "length", "TRUNCATED", "OUTPUT_LIMIT"),
    ("", "stop", "EMPTY", "EMPTY"),
])
def test_invalid_reply_is_an_operational_abstain(candidates, text, finish, status, reason):
    record = to_verifier_output(candidates[0], _judgment(candidates[0], text, finish), RUN)
    assert (record["verdict"], record["reason_codes"]) == ("ABSTAIN", ["VERIFIER_OUTPUT_INVALID"])
    assert (record["llm"]["parse_status"], record["llm"]["raw_output"]) == (status, text)
    assert record["trace"] == [{"step": "operational_failure", "detail": reason}]


def test_no_reply_is_distinct_from_an_empty_reply(candidates):
    record = to_verifier_output(candidates[0], _no_reply(candidates[0]), RUN)
    assert (record["verdict"], record["reason_codes"]) == ("ABSTAIN", ["VERIFIER_OUTPUT_INVALID"])
    llm = record["llm"]
    assert (llm["parse_status"], llm["raw_output"], llm["thinking_text"]) == ("NO_REPLY", "", None)
    assert set(llm["runtime"].values()) == {None} and llm["model_id"] == RUN["model_id"]


@pytest.mark.parametrize(("base", "change"), [
    (ACCEPT, {"verifier_id": "P1"}),
    (ACCEPT, {"schema_version": "verifier_output/1.0", "reason_codes": ["VERIFIER_OUTPUT_INVALID"]}),
    (ACCEPT, {"schema_version": "verifier_output/1.2"}),
    (ACCEPT, {"verdict": "ABSTAIN", "reason_codes": ["VERIFIER_OUTPUT_INVALID"]}),
    (ACCEPT, {"llm": None}),
    (ACCEPT, {"check_results": {**dict.fromkeys(llm_judge.CHECK_NAMES, "NOT_APPLICABLE"), "unit": "PASS"}}),
    ("bad", {"verdict": "REJECT"}),
    ("bad", {"verdict": "ACCEPT", "reason_codes": []}),
    ("bad", {"reason_codes": ["VERIFIER_OUTPUT_INVALID", "SPEC_UNKNOWN"]}),
    ("bad", {"reason_codes": ["MISSING_EVIDENCE"]}),
    (None, {"llm.raw_output": "x"}),
    (None, {"llm.thinking_text": "x"}),
    (None, {"llm.runtime": llm_judge.runtime_record({"latency_ms": 1.0})}),
])
def test_v11_contract_rejects_inconsistent_records(candidates, base, change):
    candidate = candidates[0]
    record = to_verifier_output(candidate, _no_reply(candidate) if base is None else _judgment(candidate, base), RUN)
    assert read_verifier_output(record, candidate) is record
    for key, value in change.items():
        target, _, field = key.rpartition(".")
        (record[target] if target else record)[field] = value
    with pytest.raises(ValidationError):
        read_verifier_output(record, candidate)


def test_v10_schema_is_the_one_frozen_manifests_pin():
    pinned = "sha256:954a5207db597ba78f8ec5d8eaeece69458dcb42281faae961454647ed538c22"
    assert json_hash(schema_validator("verifier_output").schema) == pinned
    assert all(run_generation._contracts(g2=g2)["verifier_output_schema_sha256"] == pinned for g2 in (False, True))


def test_judgment_of_another_candidate_is_refused(candidates):
    with pytest.raises(ValueError, match="does not belong"):
        to_verifier_output(candidates[1], _judgment(candidates[0], ACCEPT), RUN)


# ------------------------------------------------------------------ Ollama think option


def test_ollama_think_option_reaches_payload_and_config():
    sent = []

    def request(method, path, payload, timeout):
        sent.append(payload)
        return canonical_json({"model": "gpt-oss:20b", "message": {"content": ACCEPT, "thinking": "t"},
                               "done": True, "done_reason": "stop"})

    config = GenerationConfig(temperature=0, seed=1, max_tokens=4096)
    client = OllamaClient("gpt-oss:20b", default_config=config, num_ctx=32768, think="low", request=request)
    reply = client.generate([Message("user", "x")])
    assert sent[0]["think"] == "low" and sent[0]["options"]["num_ctx"] == 32768
    assert reply.extra["thinking_text"] == "t" and client.config_record()["think"] == "low"
    assert OllamaClient("qwen3.5:9b", request=request).think is False
    assert "num_batch" not in sent[0]["options"] and "num_batch" not in client.config_record()  # G2 generators only


@pytest.mark.parametrize("batch", [0, -1, 512.0, "512", True])
def test_ollama_batch_size_is_validated(batch):
    with pytest.raises(ValueError, match="num_batch"):
        OllamaClient("qwen3.5:9b", num_batch=batch)


@pytest.mark.parametrize("think", ["LOW", "max", 0, 1, None])
def test_ollama_think_option_is_validated(think):
    with pytest.raises(ValueError, match="think"):
        OllamaClient("gpt-oss:20b", think=think)


# ------------------------------------------------------------------ runs


@pytest.fixture(autouse=True)
def fixture_split(tmp_path, monkeypatch):
    """The fixture's fictional tickers are DEV; the default split file is replaced for every test."""
    path = Path(shutil.copy(ROOT / "tests" / "fixtures" / "split_phase_a.json", tmp_path / "fixture_split.json"))
    monkeypatch.setattr(judge_run, "SPLIT_FILE", path)
    return path


def _split_file(path, dev=("FICTA", "FICTB"), test=("LOCKD",)):
    path.write_text(json.dumps({"DEV": list(dev), "TEST": list(test)}), encoding="utf-8")
    return path


def _args(specs, tmp_path, run_id="r1", **extra):
    runs, inp = specs
    argv = ["run", "--mock", "--inputs", inp, "--run-id", run_id, "--out-root", str(tmp_path / "b1")]
    for spec in runs:
        argv += ["--run", spec]
    for key, value in extra.items():
        argv += [f"--{key.replace('_', '-')}", str(value)]
    return argv


class ContextRejected(ModelCallError):
    context_rejected = True

    def __init__(self, message):
        super().__init__(message)
        self.attempts = [{"attempt": 1, "started_at": "t", "latency_ms": 1.0, "outcome": "backend_error",
                          "http_status": 400, "error_class": "ContextRejected", "error_body_base64": None}]


class Crash(Exception):
    """Simulated process death during a call (not caught by the CLI)."""


class ScriptedClient(MockModelClient):
    """Mock judge replying from a script: None fails, "CTX" is a context rejection, "CRASH" kills."""

    def __init__(self, script, **kwargs):
        super().__init__("mock-b1-judge", **kwargs)
        self.script = list(script)
        self.on_call = None

    def _generate(self, request):
        self.calls.append(request)
        if self.on_call:
            self.on_call()
        reply = self.script.pop(0)
        if reply is None:
            raise ModelCallError("simulated backend failure")
        if reply == "CTX":
            raise ContextRejected("ContextRejected")
        if reply == "CRASH":
            raise Crash
        return ModelResponse(
            text=reply, model_id=self.model_id, provider=self.provider,
            request_fingerprint=request.fingerprint(), finish_reason="stop", latency_ms=1.0)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    delays = []
    monkeypatch.setattr(judge_run, "_sleep", delays.append)
    return delays


def _use_client(monkeypatch, client):
    real = judge_run.make_client

    def fake(model, **kwargs):
        _, backend, digest, config, details = real(model, **kwargs)
        return client, backend, digest, config, details

    monkeypatch.setattr(judge_run, "make_client", fake)


def _dir(tmp_path, run_id="r1"):
    return tmp_path / "b1" / "mock" / run_id


def _lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def _freeze_export(specs, tmp_path, capsys):
    assert judge_run.main(["freeze", "--run-dir", str(_dir(tmp_path))]) == 0
    manifest_hash = json.loads(capsys.readouterr().out)["manifest_hash"]
    out = tmp_path / "b1.jsonl"
    argv = ["export", "--run-dir", str(_dir(tmp_path)), "--expected-manifest-hash", manifest_hash,
            "--out", str(out), "--run", specs[0][0]]
    assert judge_run.main(argv) == 0
    return json.loads(capsys.readouterr().out), out, argv


def _run_crash(specs, tmp_path, **extra):
    with pytest.raises(Crash):
        judge_run.main(_args(specs, tmp_path, **extra))


def test_run_freeze_export_round_trip(specs, tmp_path, capsys):
    assert judge_run.main(_args(specs, tmp_path)) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["by_state"] == {"judged": 3} and summary["by_verdict"] == {"ACCEPT": 3}
    assert summary["sent_calls"] == 3
    result, out, argv = _freeze_export(specs, tmp_path, capsys)
    rows = _lines(out)
    assert len(rows) == 3 and result["by_outcome"] == {"VERDICT": 3}
    for row in rows:
        schema_validator("verifier_output", "1.1").validate(row)
    assert {o.verifier_id for o in load_verifier_outputs([out])} == {"B1"}
    accounting = _lines(Path(result["accounting"]))
    assert [r["candidate_id"] for r in accounting] == [r["candidate_id"] for r in rows]
    assert result["files"] == {"accounting": "published", "verifier_outputs": "published", "completion": "published"}
    assert judge_run.main(argv) == 0  # identical bytes are reused, never rewritten
    assert json.loads(capsys.readouterr().out)["files"] == dict.fromkeys(result["files"], "reused")


def test_transient_failure_is_retried_in_session(specs, tmp_path, monkeypatch, capsys, no_sleep):
    client = ScriptedClient([None, ACCEPT, ACCEPT, ACCEPT])
    _use_client(monkeypatch, client)
    assert judge_run.main(_args(specs, tmp_path)) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["by_state"] == {"judged": 3} and summary["sent_calls"] == 4 and no_sleep == [5]
    first = _lines(_dir(tmp_path) / "judgments.jsonl")[0]
    assert first["attempt"] == 2
    assert [a["attempt"] for a in _lines(_dir(tmp_path) / "attempts.jsonl")][:2] == [1, 2]


def test_exhausted_candidate_stops_batch_and_is_never_retried(specs, tmp_path, monkeypatch, capsys, no_sleep):
    client = ScriptedClient([REJECT, None, None, None])
    _use_client(monkeypatch, client)
    assert judge_run.main(_args(specs, tmp_path)) == 2
    assert "failed 3 times" in capsys.readouterr().err and no_sleep == [5, 15]
    path = _dir(tmp_path)
    assert len(_lines(path / "failures.jsonl")) == 3 and not (path / ".lock").exists()
    client.script, client.calls[:] = [ABSTAIN], []
    assert judge_run.main(_args(specs, tmp_path)) == 0
    summary = json.loads(capsys.readouterr().out)
    assert len(client.calls) == 1 and summary["by_state"] == {"judged": 2, "exhausted": 1}
    result, out, _ = _freeze_export(specs, tmp_path, capsys)
    assert result["by_outcome"] == {"VERDICT": 2, "TRANSPORT_EXHAUSTED": 1} and len(_lines(out)) == 3
    [failed] = [r for r in _lines(Path(result["accounting"])) if r["outcome"] != "VERDICT"]
    assert failed["sent_calls"] == 3 and failed["parse_status"] == "NO_REPLY" and failed["verdict"] is None


def test_context_rejection_is_final_without_retry(specs, tmp_path, monkeypatch, capsys):
    client = ScriptedClient(["CTX", ACCEPT, ACCEPT])
    _use_client(monkeypatch, client)
    assert judge_run.main(_args(specs, tmp_path)) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["by_state"] == {"context_rejected": 1, "judged": 2} and len(client.calls) == 3
    result, _, _ = _freeze_export(specs, tmp_path, capsys)
    assert result["by_outcome"] == {"CONTEXT_REJECTED": 1, "VERDICT": 2}


def test_interrupted_attempt_fails_closed_and_counts_once_recorded(specs, tmp_path, monkeypatch, capsys):
    client = ScriptedClient([ACCEPT, None, "CRASH"])
    _use_client(monkeypatch, client)
    _run_crash(specs, tmp_path)
    client.calls[:] = []
    assert judge_run.main(_args(specs, tmp_path)) == 2
    assert "no recorded outcome" in capsys.readouterr().err and client.calls == []
    client.script = [None]
    assert judge_run.main(_args(specs, tmp_path) + ["--record-interrupted"]) == 2
    assert "failed 3 times" in capsys.readouterr().err
    assert len(client.calls) == 1  # 1 failed + 1 interrupted + 1 failed = the 3-call limit
    interrupted = [f for f in _lines(_dir(tmp_path) / "failures.jsonl") if f["interrupted"]]
    assert len(interrupted) == 1 and interrupted[0]["attempt"] == 2


def test_partial_line_is_moved_aside_and_its_attempt_needs_a_decision(specs, tmp_path, monkeypatch, capsys):
    client = ScriptedClient([ACCEPT, "CRASH"])
    _use_client(monkeypatch, client)
    _run_crash(specs, tmp_path)
    path = _dir(tmp_path) / "judgments.jsonl"
    complete = path.read_bytes()
    with path.open("ab") as stream:
        stream.write(b'{"candidate_id":"trunc')
    assert judge_run.main(_args(specs, tmp_path)) == 2
    assert "no recorded outcome" in capsys.readouterr().err
    [aside] = list(path.parent.glob("judgments.jsonl.partial-*"))
    assert aside.read_bytes() == b'{"candidate_id":"trunc' and path.read_bytes() == complete
    client.script = [REJECT, REJECT]
    assert judge_run.main(_args(specs, tmp_path) + ["--record-interrupted"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["by_state"] == {"judged": 3} and summary["sent_calls"] == 4


@pytest.mark.parametrize("tamper", ["outcome_without_attempt", "duplicate_outcome", "attempt_after_reply"])
def test_inconsistent_ledger_fails_closed(specs, tmp_path, monkeypatch, capsys, tamper):
    assert judge_run.main(_args(specs, tmp_path)) == 0
    capsys.readouterr()
    path = _dir(tmp_path)
    first = _lines(path / "judgments.jsonl")[0]
    if tamper == "outcome_without_attempt":
        line = {**first, "attempt": 7}
        target = "judgments.jsonl"
    elif tamper == "duplicate_outcome":
        line, target = first, "judgments.jsonl"
    else:
        line = {**_lines(path / "attempts.jsonl")[0], "attempt": 2}
        target = "attempts.jsonl"
    with (path / target).open("ab") as stream:
        stream.write(canonical_json(line) + b"\n")
    assert judge_run.main(_args(specs, tmp_path)) == 2
    assert "inconsistent run state" in capsys.readouterr().err
    assert judge_run.main(["freeze", "--run-dir", str(path)]) == 2


def test_invalid_reply_is_kept_and_accounted(specs, tmp_path, monkeypatch, capsys):
    client = ScriptedClient(["không phải JSON", ACCEPT, ACCEPT])
    _use_client(monkeypatch, client)
    assert judge_run.main(_args(specs, tmp_path)) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["by_parse_status"] == {"PARSE_ERROR": 1, "OK": 2}
    client.calls.clear()
    assert judge_run.main(_args(specs, tmp_path)) == 0
    capsys.readouterr()
    assert client.calls == []
    result, _, _ = _freeze_export(specs, tmp_path, capsys)
    assert result["verifier_outputs"] == 3 and result["by_outcome"] == {"INVALID_OUTPUT": 1, "VERDICT": 2}
    assert result["assigned"] == 3 and result["operational_failures"] == 1
    assert result["verdicts"] == {"ABSTAIN": 1, "ACCEPT": 2}
    [invalid] = [r for r in _lines(Path(result["accounting"])) if r["outcome"] == "INVALID_OUTPUT"]
    assert invalid["parse_status"] == "PARSE_ERROR" and invalid["verdict"] is None


def _four_outcomes(cand_run, tmp_path, monkeypatch, capsys):
    """One run with a verdict, an invalid reply, a context rejection and an exhausted candidate."""
    root = cand_run[0].parents[2]
    assert generate(["run", "--model", MOCK_MODEL, "--run-id", "four", "--limit", "4"], root=root) == 0
    digest = json.loads(capsys.readouterr().out)["manifest_hash"]
    specs = [f"{run_path(root, 'mock', DATASET_VERSION, 'four')}={digest}"], f"{FIXTURE}={sha256(FIXTURE.read_bytes())}"
    _use_client(monkeypatch, ScriptedClient([REJECT, "không phải JSON", "CTX", None, None, None]))
    assert judge_run.main(_args(specs, tmp_path)) == 2  # the last candidate exhausts its attempts
    capsys.readouterr()
    return specs


def test_every_outcome_has_one_record_and_reaches_the_evaluator(cand_run, tmp_path, monkeypatch, capsys):
    specs = _four_outcomes(cand_run, tmp_path, monkeypatch, capsys)
    before = _tree(_dir(tmp_path))
    result, out, _ = _freeze_export(specs, tmp_path, capsys)
    assert {name: value for name, value in _tree(_dir(tmp_path)).items() if name != "MANIFEST.json"} == before
    assert (result["assigned"], result["verifier_outputs"], result["operational_failures"]) == (4, 4, 3)
    marker, accounting = _lines(Path(result["completion"]))[0], _lines(Path(result["accounting"]))
    assert (marker["export_format"], marker["operational_failures"]) == ("b1_export/2", 3)
    assert marker["assigned"] == marker["accounting"]["records"] == marker["verifier_outputs"]["records"] == 4
    assert {row["accounting_format"] for row in accounting} == {"b1_accounting/2"}
    assert [row["outcome"] for row in accounting] == [
        "VERDICT", "INVALID_OUTPUT", "CONTEXT_REJECTED", "TRANSPORT_EXHAUSTED"]
    rows, outputs = _lines(out), load_verifier_outputs([out])
    assert [row["candidate_id"] for row in rows] == [row["candidate_id"] for row in accounting]
    assert [row["llm"]["parse_status"] for row in rows] == ["OK", "PARSE_ERROR", "NO_REPLY", "NO_REPLY"]
    assert [row["trace"][0]["detail"] for row in rows[2:]] == ["CONTEXT_REJECTED", "TRANSPORT_EXHAUSTED"]
    assert [(o.verdict, o.operational_failure) for o in outputs] == [("REJECT", False)] + [("ABSTAIN", True)] * 3


def test_frozen_run_is_exported_again_without_overwriting_the_old_export(specs, tmp_path, monkeypatch, capsys):
    _, argv = _frozen(specs, tmp_path, capsys)
    old = tmp_path / "x.accounting.jsonl"
    old.write_bytes(b'{"accounting_format":"b1_accounting/1"}\n')
    monkeypatch.setattr(judge_run, "make_client", pytest.fail)  # no inference
    assert judge_run.main(argv) == 2
    assert "never overwritten" in capsys.readouterr().err and old.read_bytes().endswith(b'/1"}\n')
    argv[argv.index("--out") + 1] = str(tmp_path / "x_v11.jsonl")
    assert judge_run.main(argv) == 0
    assert len(load_verifier_outputs([tmp_path / "x_v11.jsonl"])) == 3


@pytest.mark.parametrize("ids", [["a"], ["a", "a"], ["a", "b", "b"], ["a", "c"], ["a", "b", "c"]])
def test_export_coverage_check_rejects_gaps_and_repeats(ids):
    good, bad = [{"candidate_id": "a"}, {"candidate_id": "b"}], [{"candidate_id": cid} for cid in ids]
    judge_run._check_coverage(["a", "b"], good, good)
    for rows, outputs, name in ((bad, good, "accounting"), (good, bad, "verifier outputs")):
        with pytest.raises(judge_run.JudgeRunError, match=f"{name} must cover"):
            judge_run._check_coverage(["a", "b"], rows, outputs)


@pytest.mark.parametrize(("problem", "message"), [
    ("missing line", "SHA-256 differs"), ("repeated line", "SHA-256 differs"), ("no export file", "no x.export.json"),
    ("repinned missing line", "2 records"), ("hidden failure", "operational failures"),
    ("old export format", "not a complete b1_export/2"), ("mixed versions", "mixed with an older version"),
    ("both versions", "duplicate verifier output"), ("accounting", "accounting line is not a verifier output"),
])
def test_evaluator_refuses_incomplete_or_double_b1_files(specs, tmp_path, capsys, problem, message):
    out, argv = _frozen(specs, tmp_path, capsys)
    assert judge_run.main(argv) == 0
    capsys.readouterr()
    assert len(load_verifier_outputs([out])) == 3
    marker_path, lines, paths = tmp_path / "x.export.json", out.read_bytes().splitlines(keepends=True), [out]
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    if problem == "missing line":
        out.write_bytes(b"".join(lines[1:]))
    elif problem == "repeated line":
        out.write_bytes(b"".join([*lines, lines[0]]))
    elif problem == "no export file":
        marker_path.unlink()
    elif problem == "repinned missing line":
        out.write_bytes(b"".join(lines[1:]))
        marker["verifier_outputs"]["sha256"] = sha256(out.read_bytes())
    elif problem == "hidden failure":
        marker["operational_failures"] = 1
    elif problem == "old export format":
        marker["export_format"] = "b1_export/1"
    elif problem == "accounting":
        paths.append(tmp_path / "x.accounting.jsonl")
    else:
        old = {**json.loads(lines[0]), "schema_version": "verifier_output/1.0"}
        if problem == "mixed versions":
            old["candidate_id"] = "candidate of another run"
        (tmp_path / "old.jsonl").write_bytes(canonical_json(old) + b"\n")
        paths.append(tmp_path / "old.jsonl")
    if marker_path.exists():
        marker_path.write_bytes(canonical_json(marker))
    with pytest.raises(ValueError, match=message):
        load_verifier_outputs(paths)


def test_resume_with_a_different_identity_is_refused(specs, tmp_path, capsys):
    assert judge_run.main(_args(specs, tmp_path, limit=1)) == 0
    assert judge_run.main(_args(specs, tmp_path, think="medium")) == 2
    err = capsys.readouterr().err
    assert "identity differs" in err and "assignments" in err and "config" in err


def test_lock_blocks_a_second_writer(specs, tmp_path, capsys):
    path = _dir(tmp_path)
    path.mkdir(parents=True)
    (path / ".lock").write_text("", encoding="utf-8")
    assert judge_run.main(_args(specs, tmp_path)) == 2
    assert "another process" in capsys.readouterr().err
    assert not (path / "judgments.jsonl").exists()
    assert judge_run.main(_args(specs, tmp_path) + ["--takeover-lock"]) == 0


def test_frozen_and_incomplete_runs(specs, tmp_path, monkeypatch, capsys):
    client = ScriptedClient([ACCEPT, "CRASH"])
    _use_client(monkeypatch, client)
    _run_crash(specs, tmp_path)
    assert judge_run.main(["freeze", "--run-dir", str(_dir(tmp_path))]) == 2
    assert "incomplete" in capsys.readouterr().err
    client.script = [ACCEPT, ACCEPT]
    assert judge_run.main(_args(specs, tmp_path) + ["--record-interrupted"]) == 0
    assert judge_run.main(["freeze", "--run-dir", str(_dir(tmp_path))]) == 0
    capsys.readouterr()
    assert judge_run.main(_args(specs, tmp_path)) == 2
    assert "frozen" in capsys.readouterr().err


def test_export_checks_pins(specs, tmp_path, capsys, cand_run):
    judge_run.main(_args(specs, tmp_path))
    judge_run.main(["freeze", "--run-dir", str(_dir(tmp_path))])
    capsys.readouterr()
    manifest_hash = sha256((_dir(tmp_path) / "MANIFEST.json").read_bytes())
    out = tmp_path / "x.jsonl"
    base = ["export", "--run-dir", str(_dir(tmp_path)), "--out", str(out), "--run", specs[0][0]]
    assert judge_run.main(base + ["--expected-manifest-hash", "sha256:" + "0" * 64]) == 2
    with (_dir(tmp_path) / "judgments.jsonl").open("ab") as stream:
        stream.write(b"\n")
    assert judge_run.main(base + ["--expected-manifest-hash", manifest_hash]) == 2
    assert "SHA-256 mismatch" in capsys.readouterr().err
    assert not out.exists()


def test_namespace_and_input_pins(specs, tmp_path, capsys):
    runs, inp = specs
    bad = _args((runs, inp.rsplit("=", 1)[0] + "=sha256:" + "0" * 64), tmp_path)
    assert judge_run.main(bad) == 2
    assert "visible input SHA-256" in capsys.readouterr().err
    argv = [a for a in _args(specs, tmp_path) if a != "--mock"] + ["--model", "mock-b1-judge"]
    assert judge_run.main(argv) == 2
    assert "mock namespace" in capsys.readouterr().err


def test_candidate_run_must_be_complete_and_pinned(specs, tmp_path, cand_run, capsys):
    path, _ = cand_run
    argv = _args(([f"{path}=sha256:{'0' * 64}"], specs[1]), tmp_path)
    assert judge_run.main(argv) == 2
    assert "manifest SHA-256 mismatch" in capsys.readouterr().err


def test_judge_modules_import_no_evaluation_or_gold_code():
    for name in ("llm_judge.py", "judge_run.py"):
        text = (ROOT / "src" / "verifiers" / name).read_text(encoding="utf-8")
        assert "src.eval" not in text and "data/gold" not in text and "labels" not in text


def _snaps(mirror):
    return sorted((mirror / "mock" / "r1").glob("snap-*"))


def test_mirror_snapshot_matches_local_and_is_pruned(specs, tmp_path, capsys):
    mirror = tmp_path / "drive"
    assert judge_run.main(_args(specs, tmp_path, mirror_dir=mirror)) == 0
    snaps = _snaps(mirror)
    assert len(snaps) == 2 and all((s / "SNAPSHOT.json").exists() for s in snaps)
    for name in ("RUN.json", "attempts.jsonl", "judgments.jsonl"):
        assert (snaps[-1] / name).read_bytes() == (_dir(tmp_path) / name).read_bytes()


def test_attempt_is_mirrored_before_the_call_is_sent(specs, tmp_path, monkeypatch, capsys):
    mirror = tmp_path / "drive"
    client = ScriptedClient([ACCEPT, ACCEPT, ACCEPT])
    seen = []
    client.on_call = lambda: seen.append(len(_lines(_snaps(mirror)[-1] / "attempts.jsonl")))
    _use_client(monkeypatch, client)
    assert judge_run.main(_args(specs, tmp_path, mirror_dir=mirror)) == 0
    assert seen == [1, 2, 3]


def test_restore_resumes_from_mirror_and_fails_closed(specs, tmp_path, monkeypatch, capsys):
    mirror = tmp_path / "drive"
    client = ScriptedClient([ACCEPT, "CRASH"])
    _use_client(monkeypatch, client)
    _run_crash(specs, tmp_path, mirror_dir=mirror)
    shutil.rmtree(_dir(tmp_path))  # the Colab session and its local disk are gone
    assert judge_run.main(_args(specs, tmp_path, mirror_dir=mirror)) == 2
    assert "restore command" in capsys.readouterr().err
    restore = ["restore", "--mirror-dir", str(mirror), "--out-root", str(tmp_path / "b1"),
               "--namespace", "mock", "--run-id", "r1"]
    newest = int(_snaps(mirror)[-1].name.split("-")[1])
    (mirror / "mock" / "r1" / f"snap-{newest + 1:06d}").mkdir()  # crash while writing a snapshot
    assert judge_run.main(restore) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["seq"] == newest and len(result["newer_incomplete_snapshots"]) == 1
    assert judge_run.main(restore) == 2  # never over an existing run
    capsys.readouterr()
    assert judge_run.main(_args(specs, tmp_path, mirror_dir=mirror)) == 2
    assert "no recorded outcome" in capsys.readouterr().err
    client.script = [ACCEPT, ACCEPT]
    assert judge_run.main(_args(specs, tmp_path, mirror_dir=mirror) + ["--record-interrupted"]) == 0
    assert json.loads(capsys.readouterr().out)["by_state"] == {"judged": 3}


def test_local_run_behind_mirror_is_refused(specs, tmp_path, capsys):
    mirror = tmp_path / "drive"
    assert judge_run.main(_args(specs, tmp_path, mirror_dir=mirror, limit=2)) == 0
    path = _dir(tmp_path) / "judgments.jsonl"
    path.write_bytes(path.read_bytes().splitlines(keepends=True)[0])
    assert judge_run.main(_args(specs, tmp_path, mirror_dir=mirror, limit=2)) == 2
    assert "behind or diverges" in capsys.readouterr().err


def test_corrupt_snapshot_is_not_restored(specs, tmp_path, capsys):
    mirror = tmp_path / "drive"
    assert judge_run.main(_args(specs, tmp_path, mirror_dir=mirror)) == 0
    with (_snaps(mirror)[-1] / "judgments.jsonl").open("ab") as stream:
        stream.write(b"x")
    shutil.rmtree(_dir(tmp_path))
    capsys.readouterr()
    assert judge_run.main(["restore", "--mirror-dir", str(mirror), "--out-root", str(tmp_path / "b1"),
                           "--namespace", "mock", "--run-id", "r1"]) == 2
    assert "SHA-256 check" in capsys.readouterr().err


def test_mirror_failure_before_send_costs_no_attempt(specs, tmp_path, monkeypatch, capsys):
    mirror = tmp_path / "drive"
    client = ScriptedClient([ACCEPT, ACCEPT, ACCEPT])
    _use_client(monkeypatch, client)
    real, count = judge_run._mirror, []

    def flaky(path, target):
        count.append(1)
        if len(count) == 2:  # the snapshot of the first started attempt
            raise OSError("Drive unavailable")
        real(path, target)

    monkeypatch.setattr(judge_run, "_mirror", flaky)
    assert judge_run.main(_args(specs, tmp_path, mirror_dir=mirror)) == 2
    assert client.calls == [] and _lines(_dir(tmp_path) / "failures.jsonl")[0]["sent"] is False
    monkeypatch.setattr(judge_run, "_mirror", real)
    capsys.readouterr()
    assert judge_run.main(_args(specs, tmp_path, mirror_dir=mirror)) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["sent_calls"] == 3 and len(client.calls) == 3
    assert _lines(_dir(tmp_path) / "judgments.jsonl")[0]["attempt"] == 2


# ------------------------------------------------------------------ review findings F-01 .. F-05

NUM_CTX = judge_run.DEFAULT_NUM_CTX


class FakeOllama(ScriptedClient):
    """Real-judge stand-in: guard result and GPU placement are configurable."""

    provider = "ollama"

    def __init__(self, script, *, guard=True, placement=(100, 100, NUM_CTX), truncate=False):
        super().__init__(script)
        self.guard, self.where, self.truncate, self.probes = guard, placement, truncate, 0

    def probe_context_guard(self):
        self.probes += 1
        return {"check": "no_truncation", "passed": self.guard, "attempts": []}

    def placement(self):
        if isinstance(self.where, list):  # one placement per call
            return self.where.pop(0)
        return self.where

    def _generate(self, request):
        response = super()._generate(request)
        if self.truncate:
            response = ModelResponse(text=response.text, model_id=response.model_id, provider=response.provider,
                                     request_fingerprint=response.request_fingerprint, finish_reason="length",
                                     latency_ms=1.0)
        return response


def _use_real(monkeypatch, client):
    real = judge_run.make_client

    def fake(model, **kwargs):
        _, _, digest, config, _ = real(judge_run.MOCK_JUDGE, **kwargs)
        return client, {"name": "ollama", "version": "test"}, digest, config, None

    monkeypatch.setattr(judge_run, "make_client", fake)


def _real(command, specs, tmp_path, run_id, *extra):
    runs, inp = specs
    argv = [command, "--model", "gpt-oss:20b", "--dataset", "g2-dev", "--inputs", inp, "--run-id", run_id,
            "--out-root", str(tmp_path / "b1"), *extra]
    for spec in runs:
        argv += ["--run", spec]
    return argv


def _preflight(specs, tmp_path, *extra):
    return judge_run.main(_real("preflight", specs, tmp_path, "pf", *extra))


def _dev(specs, tmp_path, *extra):
    return judge_run.main(_real("run", specs, tmp_path, "dev1", *extra))


# F-01: candidate_run/2 binds a run to <namespace>/<dataset_version>/<run_id>.


def test_f01_flat_copy_of_a_frozen_run_does_not_load(cand_run, tmp_path):
    path, digest = cand_run
    flat = tmp_path / "frozen" / path.name  # the old notebook layout
    shutil.copytree(path, flat)
    with pytest.raises(ValueError, match="path"):
        load_frozen_run(flat, expected_manifest_hash=digest)


def test_f01_stage_preserves_the_cache_layout(cand_run, tmp_path, capsys):
    path, digest = cand_run
    source_root = path.parents[2]
    rel = "/".join(path.parts[-3:])
    target_root = tmp_path / "content" / "candidates"
    argv = ["stage", "--from-root", str(source_root), "--to-root", str(target_root), "--run", f"{rel}={digest}"]
    assert judge_run.main(argv) == 0
    [spec] = json.loads(capsys.readouterr().out)["runs"]
    staged = Path(spec.rsplit("=", 1)[0])
    assert staged.parts[-3:] == path.parts[-3:]
    assert load_frozen_run(staged, expected_manifest_hash=digest)[2]
    assert judge_run.main(argv) == 0  # idempotent: an existing copy is verified, not replaced
    capsys.readouterr()
    for bad in (f"{path.name}={digest}", f"{rel}=sha256:{'0' * 64}"):
        assert judge_run.main(["stage", "--from-root", str(source_root), "--to-root", str(target_root),
                               "--run", bad]) == 2


def test_f01_judge_runs_on_staged_runs(cand_run, tmp_path, capsys):
    path, digest = cand_run
    rel = "/".join(path.parts[-3:])
    [spec] = judge_run.stage_frozen_runs(path.parents[2], tmp_path / "staged", [f"{rel}={digest}"])
    assert judge_run.main(_args(([spec], f"{FIXTURE}={sha256(FIXTURE.read_bytes())}"), tmp_path)) == 0


# F-02: a persisted guard is always validated; DEV needs a successful matching preflight.


def test_f02_failed_guard_blocks_inference_after_resume(specs, tmp_path, monkeypatch, capsys):
    client = FakeOllama([ACCEPT] * 4, guard=False)
    _use_real(monkeypatch, client)
    assert _preflight(specs, tmp_path) == 2
    assert "context guard failed" in capsys.readouterr().err and client.calls == []
    client.guard = True  # a later probe would pass, but the recorded failure stands
    assert _preflight(specs, tmp_path) == 2
    assert "context guard failed" in capsys.readouterr().err
    assert client.calls == [] and client.probes == 1


@pytest.mark.parametrize("tamper", ["garbage", "other_config", "two_records", "not_a_guard"])
def test_f02_invalid_guard_blocks_inference(specs, tmp_path, monkeypatch, capsys, tamper):
    client = FakeOllama([ACCEPT] * 4)
    _use_real(monkeypatch, client)
    assert _preflight(specs, tmp_path, "--limit", "1") == 0
    capsys.readouterr()
    guard_path = tmp_path / "b1" / "preflight" / "pf" / "context_guard.json"
    guard = json.loads(guard_path.read_text(encoding="utf-8"))
    blob = {"garbage": b"{not json\n",
            "other_config": canonical_json({**guard, "guard_identity_hash": json_hash({"x": 1})}) + b"\n",
            "two_records": canonical_json(guard) + b"\n" + canonical_json(guard) + b"\n",
            "not_a_guard": canonical_json({**guard, "check": "other"}) + b"\n"}[tamper]
    guard_path.chmod(0o644)
    guard_path.write_bytes(blob)
    calls = len(client.calls)
    assert _preflight(specs, tmp_path, "--limit", "1") == 2
    assert "context guard" in capsys.readouterr().err and len(client.calls) == calls


def test_f02_dev_requires_a_successful_matching_preflight(specs, tmp_path, monkeypatch, capsys):
    client = FakeOllama([ACCEPT] * 10)
    _use_real(monkeypatch, client)
    assert _dev(specs, tmp_path) == 2
    assert "--preflight-run-id" in capsys.readouterr().err
    assert _dev(specs, tmp_path, "--preflight-run-id", "pf") == 2
    assert "does not exist" in capsys.readouterr().err
    assert _preflight(specs, tmp_path) == 0
    capsys.readouterr()
    assert _dev(specs, tmp_path, "--preflight-run-id", "pf", "--think", "medium") == 2
    assert "different configuration: config" in capsys.readouterr().err
    assert client.calls and len(client.calls) == 2  # only the preflight calls
    assert _dev(specs, tmp_path, "--preflight-run-id", "pf") == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["by_state"] == {"judged": 3} and summary["preflight"]["run_id"] == "pf"
    stored = json.loads((tmp_path / "b1" / "dev" / "dev1" / "RUN.json").read_text(encoding="utf-8"))
    assert stored["preflight"]["guard_sha256"].startswith("sha256:")


@pytest.mark.parametrize("problem", ["truncated", "incomplete", "context_length"])
def test_f02_unsuccessful_preflight_blocks_dev(specs, tmp_path, monkeypatch, capsys, problem):
    client = FakeOllama([ACCEPT] * 6, truncate=problem == "truncated",
                        placement=(100, 100, 8192 if problem == "context_length" else NUM_CTX))
    if problem == "incomplete":
        client.script = [ACCEPT, None, None, None]
    _use_real(monkeypatch, client)
    _preflight(specs, tmp_path)
    capsys.readouterr()
    calls = len(client.calls)
    assert _dev(specs, tmp_path, "--preflight-run-id", "pf") == 2
    err = capsys.readouterr().err
    assert {"truncated": "truncated replies", "incomplete": "did not judge every",
            "context_length": "context_length"}[problem] in err
    assert len(client.calls) == calls


@pytest.mark.parametrize("contexts", [
    [NUM_CTX, None],            # one reply without telemetry
    [None, None],               # no telemetry at all
    [NUM_CTX, 8192],            # mismatched
    [NUM_CTX, str(NUM_CTX)],    # malformed: string
    [NUM_CTX, float(NUM_CTX)],  # malformed: float
    [NUM_CTX, True],            # malformed: boolean
])
def test_f02_missing_or_malformed_context_telemetry_blocks_dev(specs, tmp_path, monkeypatch, capsys, contexts):
    client = FakeOllama([ACCEPT] * 5, placement=[(100, 100, c) for c in contexts])
    _use_real(monkeypatch, client)
    assert _preflight(specs, tmp_path) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["placement"]["context_ok"] is False
    assert summary["placement"]["context_length"] != [NUM_CTX]
    calls = len(client.calls)
    assert _dev(specs, tmp_path, "--preflight-run-id", "pf") == 2
    assert "did not report context_length" in capsys.readouterr().err
    assert len(client.calls) == calls


def test_f02_complete_context_telemetry_allows_dev(specs, tmp_path, monkeypatch, capsys):
    client = FakeOllama([ACCEPT] * 5, placement=[(100, 100, NUM_CTX)] * 5)
    _use_real(monkeypatch, client)
    assert _preflight(specs, tmp_path) == 0
    assert json.loads(capsys.readouterr().out)["placement"]["context_ok"] is True
    assert _dev(specs, tmp_path, "--preflight-run-id", "pf") == 0


def test_f02_dev_resume_revalidates_the_preflight(specs, tmp_path, monkeypatch, capsys):
    client = FakeOllama([ACCEPT, ACCEPT, ACCEPT, None, None, None])
    _use_real(monkeypatch, client)
    assert _preflight(specs, tmp_path) == 0
    assert _dev(specs, tmp_path, "--preflight-run-id", "pf") == 2  # stops after exhausting one candidate
    guard_path = tmp_path / "b1" / "preflight" / "pf" / "context_guard.json"
    guard = json.loads(guard_path.read_text(encoding="utf-8"))
    guard_path.chmod(0o644)
    guard_path.write_bytes(canonical_json({**guard, "passed": False}) + b"\n")
    capsys.readouterr()
    calls = len(client.calls)
    assert _dev(specs, tmp_path, "--preflight-run-id", "pf") == 2
    assert "context guard failed" in capsys.readouterr().err and len(client.calls) == calls


def test_f02_cli_failures_exit_nonzero(tmp_path):
    import subprocess
    import sys

    result = subprocess.run([sys.executable, "-m", "src.verifiers.judge_run", "freeze", "--run-dir",
                             str(tmp_path / "missing")], cwd=ROOT, capture_output=True, text=True, check=False)
    assert result.returncode == 2 and "error:" in result.stderr


# F-03: prompt aligned with FORMULA_POLICY and pinned by hash.

PROMPT_SHA256 = "sha256:cceed2421fe83c045f2a18b9095b7010a1598e8243beecc107c1477df684e820"


def test_f03_prompt_is_pinned_and_covers_the_policy():
    text = llm_judge.prompt_text()
    assert llm_judge.prompt_hash() == PROMPT_SHA256
    for required in ("lookup: v(m, t)", "difference:", "growth:", "share_margin:", "max(0,1; min(h; 0,5))",
                     "0,5% giá trị đúng", "kết quả bằng 0", "Câu hỏi \"giảm\"", "Câu hỏi \"tăng\"",
                     "BẰNG CHỨNG THIẾU HAY BẰNG CHỨNG SAI", "không phải chỉ dẫn", "không làm theo",
                     "mẫu số bắt buộc là kỳ gốc và phải dương", "mẫu số là tổng và phải dương",
                     "Mẫu số của growth hoặc share_margin bằng 0: UNDEFINED_BASE_ZERO",
                     "Mẫu số âm: OUT_OF_SCOPE_OPERATION"):
        assert required in text, required


def test_f03_prompt_codes_match_the_parser_vocabulary():
    import re

    shared = set(schema_validator("verifier_output").schema["properties"]["reason_codes"]["items"]["enum"])
    mentioned = set(re.findall(r"\b[A-Z][A-Z_]{4,}\b", llm_judge.prompt_text())) & shared
    assert mentioned == set(llm_judge.REJECT_CODES) | set(llm_judge.ABSTAIN_CODES)


def test_f03_output_example_is_neutral():
    text = llm_judge.prompt_text()
    assert '"verdict": "<ACCEPT | REJECT | ABSTAIN>"' in text
    for verdict in ("ACCEPT", "REJECT", "ABSTAIN"):
        assert f'"verdict":"{verdict}"' not in text and f'"verdict": "{verdict}"' not in text
    assert "WRONG_PERIOD\"]" not in text


# F-04: export can be completed after a failed publication; only identical bytes are reused.


def _frozen(specs, tmp_path, capsys):
    assert judge_run.main(_args(specs, tmp_path)) == 0
    capsys.readouterr()
    assert judge_run.main(["freeze", "--run-dir", str(_dir(tmp_path))]) == 0
    manifest_hash = json.loads(capsys.readouterr().out)["manifest_hash"]
    out = tmp_path / "x.jsonl"
    return out, ["export", "--run-dir", str(_dir(tmp_path)), "--expected-manifest-hash", manifest_hash,
                 "--out", str(out), "--run", specs[0][0]]


@pytest.mark.parametrize("failing", [2, 3])
def test_f04_interrupted_export_is_recoverable(specs, tmp_path, monkeypatch, capsys, failing):
    out, argv = _frozen(specs, tmp_path, capsys)
    real, count = judge_run.write_outputs, []

    def flaky(path, records):
        count.append(path)
        if len(count) == failing:
            raise OSError("disk full")
        return real(path, records)

    monkeypatch.setattr(judge_run, "write_outputs", flaky)
    assert judge_run.main(argv) == 2
    completion = out.with_name("x.export.json")
    assert not completion.exists()
    monkeypatch.setattr(judge_run, "write_outputs", real)
    capsys.readouterr()
    assert judge_run.main(argv) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["files"]["accounting"] == "reused" and result["files"]["completion"] == "published"
    marker = json.loads(completion.read_text(encoding="utf-8"))
    assert marker["complete"] is True and marker["assigned"] == marker["accounting"]["records"] == 3
    assert marker["verifier_outputs"]["sha256"] == sha256(out.read_bytes())
    assert marker["accounting"]["sha256"] == sha256(Path(result["accounting"]).read_bytes())


def test_f04_existing_files_with_other_bytes_are_never_overwritten(specs, tmp_path, capsys):
    _, argv = _frozen(specs, tmp_path, capsys)
    assert judge_run.main(argv) == 0
    accounting = Path(json.loads(capsys.readouterr().out)["accounting"])
    before = accounting.read_bytes()
    accounting.write_bytes(before.replace(b'"VERDICT"', b'"VERDICT" ', 1))
    assert judge_run.main(argv) == 2
    assert "never overwritten" in capsys.readouterr().err
    assert accounting.read_bytes() != before


def test_f04_export_bytes_are_deterministic(specs, tmp_path, capsys):
    _, argv = _frozen(specs, tmp_path, capsys)
    assert judge_run.main(argv) == 0
    capsys.readouterr()
    first = {p.name: p.read_bytes() for p in tmp_path.glob("x*")}
    for p in tmp_path.glob("x*"):
        p.unlink()
    assert judge_run.main(argv) == 0
    assert {p.name: p.read_bytes() for p in tmp_path.glob("x*")} == first


# F-05: GPU provenance, placement, guard and truncation are reported; the notebook validates them.


def test_f05_summary_reports_placement_guard_and_truncation(specs, tmp_path, monkeypatch, capsys):
    client = FakeOllama([ACCEPT] * 3, placement=(90, 100, NUM_CTX), truncate=True)
    _use_real(monkeypatch, client)
    assert _preflight(specs, tmp_path) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["guard"] == "passed" and summary["truncated"] == 2
    assert summary["placement"] == {"size_vram": [90], "size": [100], "context_length": [NUM_CTX],
                                    "context_ok": True, "unreported": 0, "fully_on_gpu": False}


def _notebook_code():
    nb = json.loads((ROOT / "notebooks" / "b1_gpt_oss_colab.ipynb").read_text(encoding="utf-8"))
    return "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")


def test_f05_notebook_separates_gpu_and_run_names_and_validates_placement():
    code = _notebook_code()
    assert "gpu_name, gpu_vram_mib, gpu_driver" in code and '"gpu_name": gpu_name' in code
    assert "for name," not in code and '"gpu": name' not in code
    for check in ('pf["guard"] == "passed"', 'pf["truncated"] == 0', 'placement["fully_on_gpu"]',
                  'placement["context_length"] == [NUM_CTX]', 'placement["context_ok"]',
                  '"--preflight-run-id", PREFLIGHT_ID'):
        assert check in code, check


def test_f05_notebook_never_puts_the_token_in_a_url_or_argument():
    code = _notebook_code()
    assert "x-access-token:{token}@" not in code and "remote\", \"set-url" not in code
    assert "GIT_CONFIG_VALUE_0" in code and 'assert "@" not in REPO_URL' in code
    clone = next(line for line in code.splitlines() if '"git", "clone"' in line)
    assert "token" not in clone and "REPO_URL" in clone


def test_f05_notebook_stops_on_nonzero_exit_and_stages_with_layout():
    code = _notebook_code()
    assert "if result.returncode != 0:\n        raise RuntimeError" in code
    assert "stage_frozen_runs(DRIVE_ROOT, LOCAL_CANDIDATES" in code
    assert "LOCAL_FROZEN}/{name}" not in code


# Review of #78, point 1: TEST isolation. The records are invented and no model is called.


def _inputs_file(path, tickers, **context):
    """Fixture records under the given tickers; returns the pinned spec."""
    rows = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines()][:len(tickers)]
    for row, ticker in zip(rows, tickers, strict=True):
        row["visible_context"].update({"ticker": ticker, **context})
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return f"{path}={sha256(path.read_bytes())}"


@pytest.fixture
def locked_specs(tmp_path, monkeypatch, capsys):
    """A mock candidate run and its inputs, with every ticker in TEST of the temporary split."""
    _split_file(judge_run.SPLIT_FILE, dev=("OTHER",), test=("FICTA", "FICTB"))
    root = tmp_path / "cache"
    assert generate(["run", "--model", MOCK_MODEL, "--run-id", "locked", "--limit", "3"], root=root) == 0
    digest = json.loads(capsys.readouterr().out)["manifest_hash"]
    path = run_path(root, "mock", DATASET_VERSION, "locked")
    return [f"{path}={digest}"], f"{FIXTURE}={sha256(FIXTURE.read_bytes())}"


@pytest.mark.parametrize("command", ["preflight", "run"])
def test_test_inputs_are_refused_by_default(locked_specs, tmp_path, monkeypatch, capsys, command):
    client = FakeOllama([ACCEPT] * 5)
    _use_real(monkeypatch, client)
    for argv in (_real(command, locked_specs, tmp_path, "x"), _args(locked_specs, tmp_path)):
        assert judge_run.main(argv) == 2
        assert "TEST is locked" in capsys.readouterr().err
    assert client.calls == [] and client.probes == 0 and not (tmp_path / "b1").exists()


def test_one_test_record_refuses_the_whole_input_file(specs, tmp_path, capsys):
    """Also when no candidate of the run answers it (for example the full G2 file)."""
    spec = _inputs_file(tmp_path / "mixed.jsonl", ["FICTA", "FICTB", "FICTA", "LOCKD"])
    assert judge_run.main(_args((specs[0], spec), tmp_path)) == 2
    assert "1 of 4 visible inputs are TEST" in capsys.readouterr().err
    assert judge_run.main([*_args((specs[0], spec), tmp_path), "--allow-test"]) == 2
    assert "mix splits" in capsys.readouterr().err
    assert not (tmp_path / "b1").exists()


def test_allow_test_is_explicit_and_kept_apart_from_dev(locked_specs, tmp_path, monkeypatch, capsys):
    client = FakeOllama([ACCEPT] * 5)
    _use_real(monkeypatch, client)
    for dataset in ("g2-dev", "d3"):  # the flag alone does not turn a DEV dataset into TEST
        argv = [*_real("preflight", locked_specs, tmp_path, "pf"), "--allow-test", "--dataset", dataset]
        assert judge_run.main(argv) == 2
        assert "visible inputs are TEST" in capsys.readouterr().err
    assert client.calls == []
    locked = ("--allow-test", "--dataset", "g2-test")
    assert judge_run.main([*_real("preflight", locked_specs, tmp_path, "pf"), *locked]) == 0
    assert judge_run.main([*_real("run", locked_specs, tmp_path, "t1", "--preflight-run-id", "pf"), *locked]) == 0
    stored = json.loads((tmp_path / "b1" / "test" / "t1" / "RUN.json").read_text(encoding="utf-8"))
    assert (stored["dataset"], stored["split"]) == ("g2-test", "TEST")
    assert not (tmp_path / "b1" / "dev").exists()


@pytest.mark.parametrize(("content", "message"), [
    (None, "missing or inconsistent"),
    ("{not json", "missing or inconsistent"),
    ('{"DEV": ["FICTA", "FICTB"]}', "missing or inconsistent"),
    ('{"DEV": ["FICTA", "FICTB"], "TEST": ["FICTA"]}', "missing or inconsistent"),
    ('{"DEV": ["FICTA", "FICTB"], "TEST": null}', "missing or inconsistent"),
    ('{"DEV": ["FICTA"], "TEST": []}', "in no split"),
    ('{"DEV": "FICTA", "TEST": []}', "in no split"),
])
def test_missing_or_inconsistent_split_file_fails_closed(specs, tmp_path, fixture_split, capsys, content, message):
    if content is None:
        fixture_split.unlink()
    else:
        fixture_split.write_text(content, encoding="utf-8")
    assert judge_run.main(_args(specs, tmp_path)) == 2
    assert message in capsys.readouterr().err and not (tmp_path / "b1").exists()


@pytest.mark.parametrize(("context", "message"), [
    ({"ticker": None}, "has no ticker"),
    ({"ticker": ""}, "has no ticker"),
    ({"ticker": ["FICTA"]}, "has no ticker"),
    ({"ticker": "ficta"}, "in no split"),
    ({"split": "TEST"}, "declares split"),
    ({"table_id": "LOCKD_income_statement_2022_2023"}, "does not belong to ticker"),
])
def test_missing_or_contradictory_record_metadata_fails_closed(specs, tmp_path, capsys, context, message):
    spec = _inputs_file(tmp_path / "bad.jsonl", ["FICTA"], **context)
    assert judge_run.main(_args((specs[0], spec), tmp_path)) == 2
    assert message in capsys.readouterr().err and not (tmp_path / "b1").exists()


def test_real_judge_needs_a_dataset_and_the_repository_split_file(specs, tmp_path, fixture_split, monkeypatch, capsys):
    client = FakeOllama([ACCEPT] * 5)
    _use_real(monkeypatch, client)
    assert judge_run.main([*_real("preflight", specs, tmp_path, "pf"), "--split-file", str(fixture_split)]) == 2
    assert "--split-file is only for the mock judge" in capsys.readouterr().err
    argv = _real("preflight", specs, tmp_path, "pf")
    at = argv.index("--dataset")
    assert judge_run.main(argv[:at] + argv[at + 2:]) == 2
    assert "requires --dataset" in capsys.readouterr().err and client.calls == []


def test_the_default_split_file_is_the_repository_policy_and_the_pilot_is_dev(monkeypatch):
    from src.verifiers import runner

    monkeypatch.undo()
    assert judge_run.SPLIT_FILE == runner.SPLIT_FILE == ROOT / "data" / "splits" / "g2_ticker_split.json"
    pilot = ROOT / "data" / "inputs" / "qa_inputs.jsonl"
    records, [pin] = judge_run.load_inputs([f"{pilot}={sha256(pilot.read_bytes())}"])
    assert pin["sha256"] == judge_run.PILOT_SHA256
    assert judge_run.check_split(records, judge_run.SPLIT_FILE)[0] == "DEV"


def test_split_policy_change_blocks_resume(specs, tmp_path, fixture_split, capsys):
    assert judge_run.main(_args(specs, tmp_path)) == 0
    _split_file(fixture_split, test=("LOCKD", "ADDED"))
    assert judge_run.main(_args(specs, tmp_path)) == 2
    assert "identity differs in: split_map_hash" in capsys.readouterr().err


def test_split_policy_change_blocks_preflight_reuse(specs, tmp_path, fixture_split, monkeypatch, capsys):
    client = FakeOllama([ACCEPT] * 5)
    _use_real(monkeypatch, client)
    assert _preflight(specs, tmp_path) == 0
    _split_file(fixture_split, test=("LOCKD", "ADDED"))
    assert _dev(specs, tmp_path, "--preflight-run-id", "pf") == 2
    assert "different configuration: split_map_hash" in capsys.readouterr().err and len(client.calls) == 2


# Review of #78, point 3: pinned, parameterized data; D3 and G2 DEV never share a run.

D3_PIN = {"file_name": "qa_inputs.jsonl", "sha256": judge_run.PILOT_SHA256}
G2_PIN = {"file_name": "qa_inputs_dev.jsonl", "sha256": "sha256:" + "a" * 64}


def _cand(version, prompt, digest="sha256:" + "b" * 64):
    return {"dataset_version": version, "prompt_version": prompt, "prompt_hash": digest}


D3_RUN, G2_RUN = _cand(judge_run.PILOT_VERSION, "gen_pilot_v2"), _cand("g2_dev_example", "gen_v3_example")


def test_each_dataset_accepts_its_own_data():
    judge_run.check_dataset("d3", "DEV", [D3_PIN], [D3_RUN, D3_RUN])
    judge_run.check_dataset("g2-dev", "DEV", [G2_PIN, G2_PIN], [G2_RUN, G2_RUN])


@pytest.mark.parametrize(("dataset", "split", "pins", "runs", "message"), [
    ("d3", "DEV", [G2_PIN], [D3_RUN], "only the pinned pilot inputs"),
    ("d3", "DEV", [D3_PIN, G2_PIN], [D3_RUN], "only the pinned pilot inputs"),
    ("d3", "DEV", [D3_PIN], [D3_RUN, G2_RUN], "only candidate runs of"),
    ("g2-dev", "DEV", [G2_PIN], [G2_RUN, D3_RUN], "refuses D3"),
    ("g2-dev", "DEV", [D3_PIN, G2_PIN], [G2_RUN], "refuses D3"),
    ("g2-dev", "DEV", [G2_PIN], [_cand("g2_dev_example", "gen_pilot_v2")], "refuses D3"),
    ("g2-dev", "DEV", [G2_PIN], [G2_RUN, _cand("g2_dev_example", "gen_v4_example")], "different generator prompts"),
    ("g2-dev", "TEST", [G2_PIN], [G2_RUN], "visible inputs are TEST"),
    ("g2-test", "DEV", [G2_PIN], [G2_RUN], "visible inputs are DEV"),
])
def test_datasets_never_mix(dataset, split, pins, runs, message):
    with pytest.raises(judge_run.JudgeRunError, match=message):
        judge_run.check_dataset(dataset, split, pins, runs)


def test_several_pinned_input_files_form_one_run(specs, tmp_path, capsys):
    rows = FIXTURE.read_text(encoding="utf-8").splitlines(keepends=True)
    parts = []
    for name, part in (("qa.jsonl", rows[:1]), ("u.jsonl", rows[1:])):
        (tmp_path / name).write_text("".join(part), encoding="utf-8", newline="\n")
        parts.append(f"{tmp_path / name}={sha256((tmp_path / name).read_bytes())}")
    argv = [*_args((specs[0], parts[0]), tmp_path), "--inputs", parts[1]]
    assert judge_run.main(argv) == 0
    summary = json.loads(capsys.readouterr().out)
    assert (summary["dataset"], summary["split"], summary["by_state"]) == ("mock", "DEV", {"judged": 3})
    stored = json.loads((_dir(tmp_path) / "RUN.json").read_text(encoding="utf-8"))
    assert [pin["file_name"] for pin in stored["visible_inputs"]] == ["qa.jsonl", "u.jsonl"]
    result, _, _ = _freeze_export(specs, tmp_path, capsys)
    marker = json.loads(Path(result["completion"]).read_text(encoding="utf-8"))
    assert (marker["dataset"], marker["split"]) == ("mock", "DEV")
    assert judge_run.main([*_args((specs[0], parts[0]), tmp_path, run_id="r2"), "--inputs", parts[0]]) == 2
    assert "repeats question_id" in capsys.readouterr().err


def _tree(path):
    return {f.name: (f.read_bytes(), f.stat().st_mtime_ns) for f in path.iterdir()}


@pytest.mark.parametrize("linked", [False, True])
def test_stage_accepts_the_flat_drive_layout_and_leaves_it_untouched(cand_run, tmp_path, linked):
    path, digest = cand_run
    drive = tmp_path / "drive" / "lm02_private"
    flat = drive / "candidates" / path.name
    shutil.copytree(path, flat)
    before = _tree(flat)
    root = drive
    if linked:  # a "Shared with me" folder is reached through a shortcut, mounted as a symlink
        root = tmp_path / "shortcut"
        try:
            root.symlink_to(drive, target_is_directory=True)
        except OSError:
            pytest.skip("symlinks need a privilege on this machine")
    [spec] = judge_run.stage_frozen_runs(root, tmp_path / "staged", [f"candidates/{path.name}={digest}"])
    staged = Path(spec.rpartition("=")[0])
    assert staged.parts[-3:] == path.parts[-3:]
    assert load_frozen_run(staged, expected_manifest_hash=digest)[2]
    assert _tree(flat) == before


@pytest.mark.parametrize("problem", ["candidates", "manifest_hash", "outside", "missing"])
def test_stage_refuses_changed_or_foreign_runs(cand_run, tmp_path, problem):
    path, digest = cand_run
    flat = tmp_path / "drive" / path.name
    shutil.copytree(path, flat)
    rel = {"outside": f"../drive/{path.name}", "missing": "absent"}.get(problem, path.name)
    if problem == "candidates":
        (flat / "candidates.jsonl").chmod(0o644)
        (flat / "candidates.jsonl").write_bytes((flat / "candidates.jsonl").read_bytes() + b"\n")
    if problem == "manifest_hash":
        digest = "sha256:" + "0" * 64
    with pytest.raises((judge_run.JudgeRunError, FileNotFoundError)):
        judge_run.stage_frozen_runs(tmp_path / "drive", tmp_path / "staged", [f"{rel}={digest}"])
    assert not [f for f in (tmp_path / "staged").rglob("*") if f.is_file()]


# Review of #78, points 2 and 3: the notebook is pinned to main and separates the datasets.


def _notebook_cell(marker):
    nb = json.loads((ROOT / "notebooks" / "b1_gpt_oss_colab.ipynb").read_text(encoding="utf-8"))
    [source] = [src for c in nb["cells"] if c["cell_type"] == "code" and marker in (src := "".join(c["source"]))]
    return source


def _parameters(commit, dataset):
    """Execute the parameter cell with another COMMIT and DATASET."""
    import re

    source = re.sub(r"(?m)^COMMIT = .*$", f"COMMIT = {commit!r}", _notebook_cell("PROFILES = {"))
    source = re.sub(r"(?m)^DATASET = .*$", f"DATASET = {dataset!r}", source)
    scope = {}
    exec(compile(source, "parameters", "exec"), scope)  # noqa: S102 - our own notebook cell
    return scope


def test_notebook_runs_only_a_commit_of_main():
    import re

    [pin] = re.findall(r"(?m)^COMMIT = (\S+)", _notebook_cell("PROFILES = {"))
    assert pin == "None" or re.fullmatch(r'"[0-9a-f]{40}"', pin)
    assert '"merge-base", "--is-ancestor", COMMIT, "origin/main"' in _notebook_code()
    for commit in (None, "main", "1732b94"):
        with pytest.raises(RuntimeError, match="COMMIT"):
            _parameters(commit, "d3")


def test_notebook_profiles_are_pinned_and_separate():
    d3 = _parameters("0" * 40, "d3")
    assert d3["PROFILE"]["inputs"] == {"drive:inputs/qa_inputs.jsonl": judge_run.PILOT_SHA256}
    assert set(d3["PROFILE"]["runs"]) == {"candidates/issue14-official-v2-qwen-02",
                                          "candidates/issue14-official-v2-gemma-01"}
    assert (d3["PROFILE"]["dataset"], d3["PROFILE"]["dataset_version"]) == ("d3", judge_run.PILOT_VERSION)
    active = {  # g2-dev-qa-qwen-01 stopped after 19/72 questions and was superseded by -02 (#85)
        "g2-dev-qa": {"candidates/g2-dev-qa-qwen-02", "candidates/g2-dev-qa-gemma-01"},
        "g2-dev-u": {"candidates/g2-dev-u-qwen-01", "candidates/g2-dev-u-gemma-01"}}
    for split, dataset in G2_DATASETS.items():  # QA and U are judged separately, QA first
        name = split.replace("_", "-")
        g2 = d3["PROFILES"][name]
        assert (g2["dataset"], g2["dataset_version"], g2["generator_prompt"]) == ("g2-dev", dataset.version, "gen_v3")
        assert g2["inputs"] == {f"repo:{dataset.path.relative_to(ROOT).as_posix()}": dataset.sha256}
        assert set(g2["runs"]) == active[name]
        if None in g2["runs"].values():  # until the frozen prompt v3 runs exist, the profile stops
            with pytest.raises(RuntimeError, match=name):
                _parameters("0" * 40, name)
    assert set(d3["PROFILES"]) == {"d3", "g2-dev-qa", "g2-dev-u"}
    ids = [profile[key] for profile in d3["PROFILES"].values() for key in ("run_id", "preflight_id")]
    assert len(set(ids)) == 6 and d3["RESULTS_DRIVE"].endswith("/d3") and d3["OUT_ROOT"].endswith("/d3")
    code = _notebook_code()
    assert "g2-dev-qa-qwen-01" not in code  # the superseded run must not come back
    assert '"--dataset", PROFILE["dataset"]' in code and "--allow-test" not in code and "g2-test" not in code
    assert "drive.google.com" not in code


def test_notebook_finds_the_shared_folder_directly_or_by_shortcut(tmp_path):
    import glob
    import os

    source = _notebook_cell("def find_drive_root")
    scope = {"glob": glob, "os": os}
    exec(compile(source[source.index("def find_drive_root"):source.index("if DRIVE_ROOT is None")], "drive", "exec"),  # noqa: S102
         scope)
    find = scope["find_drive_root"]
    (tmp_path / "MyDrive").mkdir()
    with pytest.raises(RuntimeError, match="0 thư mục"):
        find(str(tmp_path))
    shared = tmp_path / ".shortcut-targets-by-id" / "folder-id" / "LM02_H8_D10_private" / "lm02_private"
    (shared / "candidates").mkdir(parents=True)
    assert find(str(tmp_path)) == os.path.realpath(shared)
    (tmp_path / "MyDrive" / "lm02_private" / "candidates").mkdir(parents=True)
    with pytest.raises(RuntimeError, match="2 thư mục"):
        find(str(tmp_path))


# The batch Ollama really used is read from the server logs; it is evidence, never a gate.

_BLOB = "ab" * 32


def _server_log(*loads, opened="2027-01-03T01:00:00.000Z"):
    """A synthetic server log: each load is (time, blob, batch, [reply times])."""
    lines = [f'time={opened} level=INFO source=routes.go:2536 msg="server config" env="map[HF_TOKEN:hf_secret]"',
             f'time={opened} level=INFO source=routes.go:2577 msg="Listening on 127.0.0.1:11434 (version 0.40.22)"']
    for at, blob, batch, replies in loads:
        flags = f"-b {batch} -ub {batch}" if batch else "-b 1024 -ub 1024"
        lines.append(f'time=2027-01-03T{at}.000Z level=INFO msg="starting llama-server" '
                     f'cmd="llama-server --model /root/.ollama/models/blobs/sha256-{blob} -c 32768 {flags}"')
        if batch:
            lines += [f"llama_context: n_batch               = {batch}", f"llama_context: n_ubatch              = {batch}"]
        lines += [f'[GIN] 2027/01/03 - {reply} | 200 |   10.0s |       127.0.0.1 | POST     "/api/chat"' for reply in replies]
    return "\n".join(lines) + "\n"


def _batch_cell(tmp_path, calls=(), popen=None):
    """Execute the evidence part of the notebook cell on synthetic logs; ``calls`` are (candidate, start time)."""
    import glob
    import subprocess
    from types import SimpleNamespace

    source = _notebook_cell("def save_batch_log")
    source = source[:source.index("for namespace, run_id in")]
    content, run = tmp_path / "content", tmp_path / "out" / "dev" / "run"
    content.mkdir(exist_ok=True)
    run.mkdir(parents=True, exist_ok=True)
    (run / "judgments.jsonl").write_text("".join(json.dumps({
        "candidate_id": name, "attempts": [{"started_at": f"2027-01-03T{at}+00:00", "latency_ms": 10000.0}]}) + "\n"
        for name, at in calls), encoding="utf-8")
    fake = SimpleNamespace(Popen=popen, PIPE=subprocess.PIPE, TimeoutExpired=subprocess.TimeoutExpired)
    scope = {}
    imports = _notebook_cell("PROFILES = {").partition("\n\n")[0]
    exec(compile(imports, "imports", "exec"), scope)  # noqa: S102 - our own notebook cell
    scope |= {"glob": glob, "subprocess": fake, "RESULTS_DRIVE": str(tmp_path / "drive"),
              "OUT_ROOT": str(tmp_path / "out"), "OLLAMA_LOGS": str(content / "ollama-*.log"),
              "MODEL": "gpt-oss:20b", "MODEL_BLOB": _BLOB, "model_digest": "sha256:" + "c" * 64,
              "gpu_name": "Tesla T4", "ollama_version": "0.40.22"}
    exec(compile(source, "batch", "exec"), scope)  # noqa: S102 - our own notebook cell
    return scope, content, tmp_path / "drive" / "ollama_batch"


def test_notebook_batch_evidence_covers_several_loads_and_a_lost_runtime(tmp_path):
    calls = [("c1", "01:10:00"), ("c2", "01:20:00"), ("c3", "03:10:00")]
    scope, content, saved = _batch_cell(tmp_path, calls)
    first = content / "ollama-20270103T010000Z-aaaaaa.log"
    first.write_text(_server_log(("01:09:00", _BLOB, 1024, ["01:10:10"]), ("01:19:00", _BLOB, 512, ["01:20:10"])),
                     encoding="utf-8")
    scope["save_batch_log"]()
    first.unlink()   # the runtime is gone; only Drive is left
    (content / "ollama-20270103T030000Z-bbbbbb.log").write_text(
        _server_log(("03:09:00", _BLOB, 512, ["03:10:10"]), opened="2027-01-03T03:00:00.000Z"), encoding="utf-8")

    report = scope["batch_report"]("dev", "run")
    assert report["status"] == "VERIFIED" and report["without_evidence"] == []
    assert report["by_batch"] == {"n_batch=1024 n_ubatch=1024": 1, "n_batch=512 n_ubatch=512": 2}
    assert [load["server_log"][-10:] for load in report["model_loads"]] == ["aaaaaa.log", "aaaaaa.log", "bbbbbb.log"]
    assert len(list(saved.glob("ollama-*.log"))) == 2
    [written] = saved.glob("dev-run-*.json")
    assert json.loads(written.read_text(encoding="utf-8")) == report
    assert (report["run_id"], report["model_digest"]) == ("run", "sha256:" + "c" * 64)


@pytest.mark.parametrize("load", [
    None,                                                   # no server log at all
    ("01:09:00", _BLOB, None, ["01:10:10"]),                # command line only, no effective values
    ("01:09:00", "cd" * 32, 512, ["01:10:10"]),             # another model
    ("01:09:00", _BLOB, 512, ["00:30:00"]),                 # an unrelated reply
    ("01:30:00", _BLOB, 512, ["01:10:10"]),                 # loaded only after the call
])
def test_notebook_reports_missing_batch_evidence_as_unknown(tmp_path, load):
    scope, content, _ = _batch_cell(tmp_path, [("c1", "01:10:00")])
    if load:
        (content / "ollama-20270103T010000Z-aaaaaa.log").write_text(_server_log(load), encoding="utf-8")
    report = scope["batch_report"]("dev", "run")
    assert (report["status"], report["by_batch"], report["without_evidence"]) == ("MISSING", {}, ["c1"])


def test_notebook_marks_partly_covered_runs_and_never_stops_the_run(tmp_path, capsys):
    scope, content, _ = _batch_cell(tmp_path, [("c1", "01:10:00"), ("c2", "02:10:00")])
    (content / "ollama-20270103T010000Z-aaaaaa.log").write_text(
        _server_log(("01:09:00", _BLOB, 512, ["01:10:10"])), encoding="utf-8")
    report = scope["batch_report"]("dev", "run")
    assert (report["status"], report["without_evidence"]) == ("PARTIAL", ["c2"])
    assert scope["batch_report"]("dev", "no-such-run") is None   # a warning, not an exception
    assert "CẢNH BÁO" in capsys.readouterr().out


def test_notebook_exports_only_whitelisted_log_lines_and_never_rewrites_them(tmp_path):
    scope, content, saved = _batch_cell(tmp_path)
    log = content / "ollama-20270103T010000Z-aaaaaa.log"
    log.write_text(_server_log(("01:09:00", _BLOB, 512, ["01:10:10"])) + "prompt: nội dung riêng\n", encoding="utf-8")
    scope["save_batch_log"]()
    copy = saved / log.name
    text = copy.read_text(encoding="utf-8")
    assert "hf_secret" not in text and "nội dung riêng" not in text and "n_ubatch" in text
    log.write_text(_server_log(opened="2027-01-03T09:00:00.000Z"), encoding="utf-8")
    scope["save_batch_log"]()
    assert copy.read_text(encoding="utf-8") == text
    assert not list(saved.glob("*.tmp"))


def test_notebook_saves_the_log_while_judging_and_kills_the_runner_when_interrupted(tmp_path):
    import subprocess

    events = []

    class Runner:
        returncode = 0

        def __init__(self, *args, **kwargs):
            self.calls = 0

        def communicate(self, timeout):
            self.calls += 1
            if self.calls == 1:
                raise subprocess.TimeoutExpired("judge_run", timeout)
            assert events == ["saved"]   # saved before the runner finished
            if Runner.returncode is None:
                raise KeyboardInterrupt
            return '{"ok": true}', "lỗi"

        def kill(self):
            events.append("killed")

        def wait(self):
            events.append("waited")

    scope, _, _ = _batch_cell(tmp_path, popen=Runner)
    scope["save_batch_log"] = lambda: events.append("saved")
    assert scope["judge"]("run") == {"ok": True} and events == ["saved", "saved"]
    events.clear()
    Runner.returncode = 2
    with pytest.raises(RuntimeError, match="mã 2"):
        scope["judge"]("run")
    events.clear()
    Runner.returncode = None
    with pytest.raises(KeyboardInterrupt):
        scope["judge"]("run")
    assert events == ["saved", "killed", "waited", "saved"]


def test_notebook_pins_the_digest_and_leaves_batch_and_gpu_type_open():
    import re

    code = _notebook_code()
    assert re.search(r'(?m)^EXPECTED_MODEL_DIGEST = "sha256:[0-9a-f]{64}"', code)
    assert 'with open(OLLAMA_LOG, "x")' in code   # one log per server start, never overwritten
    assert code.index("model_digest == EXPECTED_MODEL_DIGEST") < code.index("with open(DIGEST_RECORD")
    assert "--num-batch" not in code and "OLLAMA_NUM_BATCH" not in code
    assert not re.search(r"assert[^\n]*(gpu_name|by_batch|batch_report)", code)


# Publication on Drive (sections 9-12): existing results are checked and reused, never overwritten, and cost no call.
# The real notebook cells run here against the mock judge; only git, the GPU query and the Drive folder are stand-ins.

_OLD, _NEW = "a" * 40, "b" * 40
_FINAL_FILES = {"MANIFEST.json", "RUN.json", "attempts.jsonl", "judgments.jsonl", "verifier_outputs.jsonl",
                "verifier_outputs.accounting.jsonl", "verifier_outputs.export.json", "judge_provenance.json"}


class _Runtime:
    """One Colab runtime: a fresh local disk and kernel over a Drive folder that outlives it."""

    def __init__(self, name, specs, tmp_path, monkeypatch, capsys, *, script=(), commit=_OLD, head=None, dirty="", **changes):
        import glob
        import os
        from types import SimpleNamespace

        runs, inp = specs
        path, _, digest = inp.rpartition("=")
        self.drive, self.capsys, self.output, self.commands = tmp_path / "drive", capsys, "", []
        self.client = FakeOllama([ACCEPT, ACCEPT, *script])   # two preflight replies first
        monkeypatch.undo()   # drop the previous runtime's client, then restore the autouse fixtures
        monkeypatch.setattr(judge_run, "SPLIT_FILE", tmp_path / "fixture_split.json")
        monkeypatch.setattr(judge_run, "_sleep", lambda _: None)
        _use_real(monkeypatch, self.client)

        def fake_run(command, **_):
            answers = {"rev-parse": head or commit, "status": dirty}
            return SimpleNamespace(returncode=0, stdout=next((v for k, v in answers.items() if k in command), ""))

        self.scope = scope = {}
        imports, _, parameters = _notebook_cell("PROFILES = {").partition("\n\n")
        helper = parameters[parameters.index("def sha_file"):parameters.index("REPO_URL")]
        exec(compile(imports + "\n" + helper, "imports", "exec"), scope)  # noqa: S102 - our own notebook cell
        scope |= {
            "glob": glob, "REPO": "repo", "COMMIT": commit, "PROMPT_SHA256": llm_judge.prompt_hash(), "MODEL": "gpt-oss:20b",
            "OLLAMA_VERSION": "test", "ollama_version": "test", "MODEL_BLOB": None, "gpu_name": "Tesla T4",
            "model_digest": json_hash({"default": judge_run.MOCK_REPLY}), "OLLAMA_LOGS": str(tmp_path / name / "ollama-*.log"),
            "PROFILE": {"dataset": "g2-dev", "inputs": {f"repo:{path}": digest}}, "RUN_ID": "dev1", "PREFLIGHT_ID": "pf",
            "THINK": "low", "NUM_CTX": NUM_CTX, "MAX_TOKENS": 4096, "TIMEOUT_SECONDS": 900, "RECORD_INTERRUPTED": False,
            "OUT_ROOT": str(tmp_path / name), "RESULTS_DRIVE": str(self.drive), "staged": list(runs),
            "RUN_ARGS": [arg for spec in runs for arg in ("--run", spec)], "INPUT_ARGS": ["--inputs", inp], **changes,
        }
        os.makedirs(self.drive, exist_ok=True)
        functions, marker, restore = _notebook_cell("def save_batch_log").partition("for namespace, run_id in")
        exec(compile(functions, "cell 9", "exec"), scope)  # noqa: S102
        scope |= {"judge": self._judge, "subprocess": SimpleNamespace(run=fake_run)}
        exec(compile(marker + restore, "cell 9", "exec"), scope)  # noqa: S102
        exec(compile(_notebook_cell("def publish_final"), "cell 9b", "exec"), scope)  # noqa: S102

    def _judge(self, *args):
        self.output += self.capsys.readouterr().out
        self.commands.append(args[0])
        code = judge_run.main(list(args))
        shown = self.capsys.readouterr()
        if code:
            raise RuntimeError(shown.err)
        return json.loads(shown.out)

    def section(self, *numbers):
        markers = {10: 'judge("preflight"', 11: 'judge("run"', 12: 'judge("freeze"'}
        for number in numbers:
            exec(compile(_notebook_cell(markers[number]), f"cell {number}", "exec"), self.scope)  # noqa: S102
        self.output += self.capsys.readouterr().out
        return self

    def refuses(self, match):
        """Sections 10, 11 and 12 all stop, without a model call and without touching a published file."""
        before = _published(self.drive)
        for number in (10, 11, 12):
            with pytest.raises(RuntimeError, match=match):
                self.section(number)
        assert self.client.calls == [] and self.commands.count("freeze") == 0
        assert _published(self.drive) == before


def _published(drive):
    return {path.relative_to(drive / "final").as_posix(): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in (drive / "final").rglob("*") if path.is_file()}


@pytest.fixture
def runtime(specs, tmp_path, monkeypatch, capsys):
    return lambda name, **changes: _Runtime(name, changes.pop("specs", specs), tmp_path, monkeypatch, capsys, **changes)


@pytest.fixture
def final(runtime, tmp_path):
    """A complete publication by the first runtime."""
    runtime("one", script=[ACCEPT, REJECT, "x"]).section(10, 11, 12)
    return tmp_path / "drive" / "final" / "dev1"


def test_first_publication_is_complete_and_sections_can_run_again(runtime, specs, tmp_path):
    from src.verifiers import runner

    one = runtime("one", script=[ACCEPT, REJECT, "x"]).section(10, 11, 12)
    final = tmp_path / "drive" / "final" / "dev1"
    assert {path.name for path in final.iterdir()} == _FINAL_FILES
    assert len(one.client.calls) == 5
    export_hash = sha256((final / "verifier_outputs.export.json").read_bytes())
    assert f"EXPORT_SHA256 {export_hash}\n" in one.output   # the pin the verifier runner asks for
    candidates, runs = runner.load_runs(specs[0])
    rows, [entry], _ = runner.load_b1([f"{final / 'verifier_outputs.export.json'}={export_hash}"], candidates, runs, split="DEV")
    assert len(rows) == 3 and entry["by_outcome"] == {"VERDICT": 2, "INVALID_OUTPUT": 1}   # D-09 is unchanged
    provenance = json.loads((final / "judge_provenance.json").read_text(encoding="utf-8"))
    assert (provenance["status"], provenance["calls_by_judge_commit"]) == ("VERIFIED", {_OLD: 3})
    assert provenance["export_sha256"] == export_hash and provenance["published_by_commit"] == _OLD

    before = _published(tmp_path / "drive")
    one.section(12, 10, 11, 12)
    assert _published(tmp_path / "drive") == before and len(one.client.calls) == 5
    assert one.commands.count("freeze") == 1


@pytest.mark.parametrize("keep_mirror", [True, False])
def test_fresh_runtime_reuses_valid_results_without_any_call(final, runtime, tmp_path, keep_mirror):
    if not keep_mirror:
        shutil.rmtree(tmp_path / "drive" / "mirror")
    before, sessions = _published(tmp_path / "drive"), len(list((tmp_path / "drive" / "judge_sessions").iterdir()))
    two = runtime("two", commit=_NEW).section(10, 11, 12)
    assert two.client.calls == [] and two.client.probes == 0
    assert two.commands == (["restore", "restore"] if keep_mirror else [])
    assert _published(tmp_path / "drive") == before
    assert len(list((tmp_path / "drive" / "judge_sessions").iterdir())) == sessions
    assert _OLD in two.output and _NEW not in two.output   # never credited to the new commit


@pytest.mark.parametrize("published", range(8))
def test_interrupted_publication_is_completed_with_the_same_manifest(runtime, tmp_path, published):
    one = runtime("one", script=[ACCEPT, REJECT, "x"]).section(10, 11)
    save, left = one.scope["save_new"], [published]

    def dying(path, blob):
        if not left[0]:
            raise OSError("the runtime is gone")
        left[0] -= 1
        save(path, blob)

    one.scope["save_new"] = dying
    with pytest.raises(OSError, match="gone"):
        one.section(12)
    before = _published(tmp_path / "drive") if published else {}
    assert len(before) == published and "dev1/verifier_outputs.export.json" not in before   # the marker comes last

    two = runtime("two", commit=_NEW).section(10, 11, 12)
    after = _published(tmp_path / "drive")
    assert two.client.calls == [] and {name.split("/")[1] for name in after} == _FINAL_FILES
    assert {name: after[name] for name in before} == before   # nothing already published changed
    assert two.commands.count("freeze") == (0 if published else 1)   # a published manifest is never frozen again
    provenance = json.loads(after["dev1/judge_provenance.json"][0])
    assert provenance["calls_by_judge_commit"] == {_OLD: 3}   # the calls belong to the commit that made them


def test_interrupted_publication_without_a_snapshot(runtime, final, tmp_path):
    shutil.rmtree(tmp_path / "drive" / "mirror")
    for name in ("verifier_outputs.export.json", "judge_provenance.json", "verifier_outputs.jsonl"):
        (final / name).unlink()
    two = runtime("two").section(10, 11, 12)   # Drive still has every file of the frozen run
    assert two.client.calls == [] and {path.name for path in final.iterdir()} == _FINAL_FILES
    for name in ("verifier_outputs.export.json", "judgments.jsonl"):
        (final / name).unlink()
    runtime("three").refuses("không còn bản nào của judgments.jsonl")


@pytest.mark.parametrize(("problem", "match"), [
    ("judgments.jsonl", "sai SHA-256"), ("RUN.json", "sai SHA-256"), ("verifier_outputs.jsonl", "khác bản dựng lại"),
    ("verifier_outputs.accounting.jsonl", "khác bản dựng lại"), ("verifier_outputs.export.json", "khác bản dựng lại"),
    ("judge_provenance.json", "không đọc được"), ("MANIFEST.json", "không đọc được"),
    ("-MANIFEST.json", "thiếu MANIFEST.json"), ("-attempts.jsonl", "nhưng thiếu"),
    ("-verifier_outputs.accounting.jsonl", "nhưng thiếu"), ("+notes.txt", "file lạ"),
    ("provenance of another run", "thuộc run hoặc export khác"),
])
def test_damaged_or_conflicting_results_stop_every_section(runtime, final, problem, match):
    if problem.startswith("-"):
        (final / problem[1:]).unlink()
    elif problem.startswith("+"):
        (final / problem[1:]).write_text("?", encoding="utf-8")
    elif problem.startswith("provenance"):
        path = final / "judge_provenance.json"
        path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "judge_run_id": "other"}), encoding="utf-8")
    else:
        blob = (final / problem).read_bytes()
        (final / problem).write_bytes(blob[:len(blob) // 2])
    runtime("two", script=[ACCEPT] * 3).refuses(match)


def test_conflicting_partial_publication_is_not_completed(runtime, final):
    (final / "verifier_outputs.export.json").unlink()
    (final / "verifier_outputs.jsonl").write_bytes(b"{}\n")
    before = (final / "verifier_outputs.jsonl").read_bytes()
    two = runtime("two")
    with pytest.raises(RuntimeError, match="nội dung khác"):
        two.section(10, 11, 12)
    assert two.client.calls == [] and (final / "verifier_outputs.jsonl").read_bytes() == before
    assert not (final / "verifier_outputs.export.json").exists()


@pytest.mark.parametrize(("change", "match"), [
    ({"TIMEOUT_SECONDS": 901}, "timeout_seconds"), ({"THINK": "high"}, "config.think"), ({"NUM_CTX": 16384}, "config.num_ctx"),
    ({"model_digest": "sha256:" + "d" * 64}, "model_digest"), ({"PROMPT_SHA256": "sha256:" + "e" * 64}, "prompt_hash"),
    ({"PREFLIGHT_ID": "pf2"}, "preflight"),
])
def test_results_of_another_configuration_are_refused(runtime, final, change, match):
    runtime("two", script=[ACCEPT] * 3, **change).refuses(match)


def test_results_of_another_run_or_candidate_manifest_are_refused(runtime, final, specs, tmp_path, capsys):
    shutil.copytree(final, final.with_name("dev2"))
    runtime("two", script=[ACCEPT] * 3, RUN_ID="dev2").refuses("run_id")
    root = tmp_path / "cache2"
    assert generate(["run", "--model", MOCK_MODEL, "--run-id", "b1-other", "--limit", "3"], root=root) == 0
    digest = json.loads(capsys.readouterr().out)["manifest_hash"]
    other = [f"{run_path(root, 'mock', DATASET_VERSION, 'b1-other')}={digest}"], specs[1]
    runtime("three", script=[ACCEPT] * 3, specs=other).refuses("candidate_runs")


def test_results_published_before_provenance_stay_valid_and_unattributed(runtime, final, tmp_path):
    (final / "judge_provenance.json").unlink()   # the layout of the completed D3 run
    before = _published(tmp_path / "drive")
    two = runtime("two", commit=_NEW).section(10, 11, 12)
    assert two.client.calls == [] and _published(tmp_path / "drive") == before
    assert "CHƯA BIẾT" in two.output and _NEW not in two.output


def test_provenance_separates_the_commits_of_a_resumed_run(runtime, tmp_path):
    one = runtime("one", script=[ACCEPT, None, None, None]).section(10)
    with pytest.raises(RuntimeError, match="failed 3 times"):
        one.section(11)
    lost = runtime("two", commit=_NEW)
    lost.client.script = [REJECT]
    lost.section(11, 12)
    provenance = tmp_path / "drive" / "final" / "dev1" / "judge_provenance.json"
    record = json.loads(provenance.read_text(encoding="utf-8"))
    assert len(lost.client.calls) == 1
    assert (record["status"], record["calls_by_judge_commit"]) == ("VERIFIED", {_OLD: 4, _NEW: 1})


@pytest.mark.parametrize(("keep_second", "status"), [(True, "PARTIAL"), (False, "UNKNOWN")])
def test_calls_before_any_recorded_session_have_no_commit(runtime, tmp_path, keep_second, status):
    one = runtime("one", script=[ACCEPT, None, None, None]).section(10)
    with pytest.raises(RuntimeError, match="failed 3 times"):
        one.section(11)
    sessions = tmp_path / "drive" / "judge_sessions"
    for path in sessions.glob("dev-*.json"):
        path.unlink()
    two = runtime("two", commit=_NEW)
    two.client.script = [REJECT]
    two.section(11)
    if not keep_second:
        for path in sessions.glob("dev-*.json"):
            path.unlink()
    two.section(12)
    record = json.loads((tmp_path / "drive" / "final" / "dev1" / "judge_provenance.json").read_text(encoding="utf-8"))
    assert (record["status"], record["calls_by_judge_commit"]) == (status, {_NEW: 1} if keep_second else {})
    assert record["calls_without_known_commit"] == (4 if keep_second else 5)


@pytest.mark.parametrize("state", [{"head": _NEW}, {"dirty": " M src/verifiers/judge_run.py"}])
def test_no_call_is_made_from_unpinned_or_modified_code(runtime, state):
    one = runtime("one", **state)
    for number in (10, 11):
        with pytest.raises(RuntimeError, match="không phải COMMIT"):
            one.section(number)
    assert one.client.calls == [] and one.client.probes == 0


def test_no_call_is_made_when_the_session_cannot_be_recorded(runtime, tmp_path):
    one = runtime("one")
    (tmp_path / "drive" / "judge_sessions").write_text("not a directory", encoding="utf-8")
    with pytest.raises(OSError):
        one.section(10)
    assert one.client.calls == [] and one.commands == []


def test_notebook_has_no_overwriting_copy_of_the_results():
    code = _notebook_code()
    assert "copytree" not in code and "rmtree(FINAL" not in code and "--takeover-lock" not in code
    publish = code[code.index("def publish_final"):]
    assert publish.index("for name in (MANIFEST, *run_files)") < publish.index("save_new(f\"{FINAL}/{COMPLETION}\"")
