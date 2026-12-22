"""B0 accept-all baseline (Issue #15): semantics, verifier_output/1.0 contract, integration.

Inputs are synthetic: a frozen mock run written by the generator batch CLI with the mock
model, plus variants of its first candidate. No gold, label or TEST file is read.
"""

import ast
import json
from pathlib import Path

import pytest
from jsonschema import ValidationError

from src.eval import metrics
from src.eval.io import collect_candidates, load_verifier_outputs
from src.generation import model_client, ollama_client
from src.generation.cache import RunCache, candidate_key, load_frozen_run, run_path
from src.generation.contracts import (
    ROOT,
    canonical_json,
    json_hash,
    read_verifier_output,
    schema_validator,
    sha256,
)
from src.generation.input_builder import DATASET_VERSION
from src.generation.parse_output import parse_output
from src.generation.run_generation import MOCK_MODEL
from src.generation.run_generation import main as generate
from src.verifiers import b0_accept_all
from src.verifiers.b0_accept_all import CHECK_NAMES, run_b0, verify_b0, write_outputs

RUN_ID = "b0-synthetic"
B0_SOURCE = ROOT / "src" / "verifiers" / "b0_accept_all.py"


@pytest.fixture
def frozen_run(tmp_path, capsys):
    """A complete mock run from the generator batch CLI (mock model, no network)."""
    assert generate(["run", "--model", MOCK_MODEL, "--run-id", RUN_ID, "--limit", "3"], root=tmp_path) == 0
    written = json.loads(capsys.readouterr().out)
    path = run_path(tmp_path, "mock", DATASET_VERSION, RUN_ID)
    return path, written["manifest_hash"]


@pytest.fixture
def frozen_candidate(frozen_run):
    path, digest = frozen_run
    return load_frozen_run(path, expected_manifest_hash=digest)[2][0]


def _reparsed(candidate, completion):
    raw = canonical_json(completion).decode("utf-8")
    return {**candidate, **parse_output(raw), "raw_output": raw}


BASE = {"answer": 25.0, "unit": "percent", "scale": "unit", "evidence": [{"item_code": "is_doanh_so_thuan", "year": 2024},
        {"item_code": "is_doanh_so_thuan", "year": 2025}],
        "expression": "([is_doanh_so_thuan|2025] - [is_doanh_so_thuan|2024]) / [is_doanh_so_thuan|2024] * 100",
        "explanation_vi": "synthetic"}

VARIANTS = {
    "correct_numeric": lambda c: _reparsed(c, BASE),
    "incorrect_numeric": lambda c: _reparsed(c, {**BASE, "answer": -987654.0}),
    "structured_abstention": lambda c: _reparsed(c, {"answer": None, "unit": "UNKNOWN", "scale": None,
                                                    "evidence": [], "expression": None, "explanation_vi": ""}),
    "null_parsed_answer": lambda c: _reparsed(c, {**BASE, "answer": None}),
    "parse_failure": lambda c: {**c, **parse_output("not json at all"), "raw_output": "not json at all"},
    "missing_evidence": lambda c: _reparsed(c, {**BASE, "evidence": []}),
    "missing_program": lambda c: _reparsed(c, {**BASE, "expression": None}),
    "incorrect_formula": lambda c: _reparsed(c, {**BASE, "expression":
                                                 "[is_doanh_so_thuan|2025] / [is_doanh_so_thuan|2025] * 100"}),
    "incorrect_unit_scale": lambda c: _reparsed(c, {**BASE, "unit": "VND", "scale": "billion"}),
}


# ------------------------------------------------------------------ semantics


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_b0_accepts_every_admitted_candidate(frozen_candidate, variant):
    candidate = VARIANTS[variant](frozen_candidate)
    if variant == "parse_failure":
        assert candidate["parse_status"] == "PARSE_ERROR"
    elif variant in ("structured_abstention", "null_parsed_answer"):
        assert candidate["parse_status"] == "OK" and candidate["parsed_answer"] is None
    elif variant == "missing_program":
        assert candidate["program"] is None
    else:
        assert candidate["parse_status"] == "OK"
    result = verify_b0(candidate)
    assert result["verdict"] == "ACCEPT" and result["reason_codes"] == []
    assert result["check_results"] == dict.fromkeys(CHECK_NAMES, "NOT_APPLICABLE")


def test_b0_does_not_mutate_the_candidate(frozen_candidate):
    before = canonical_json(frozen_candidate)
    verify_b0(frozen_candidate)
    assert canonical_json(frozen_candidate) == before


@pytest.mark.parametrize(("change", "error"), [
    ({"candidate_id": None}, ValidationError),
    ({"schema_version": "candidate/999"}, ValidationError),
    ({"gold_answer": "synthetic canary"}, ValidationError),
    ({"gold_verdict": "REJECT"}, ValidationError),
    ({"parse_status": "OK", "parse_error": {"code": "NO_JSON_OBJECT", "detail": None}}, ValidationError),
])
def test_malformed_records_are_not_admitted(frozen_candidate, change, error):
    with pytest.raises(error):
        verify_b0({**frozen_candidate, **change})


def test_missing_required_field_is_not_admitted(frozen_candidate):
    record = dict(frozen_candidate)
    del record["cache_key"]
    with pytest.raises(ValidationError):
        verify_b0(record)


def test_legacy_candidate_without_cache_identity_is_refused():
    fixture = ROOT / "tests" / "fixtures" / "candidates_mock.jsonl"
    legacy = json.loads(fixture.read_bytes().splitlines()[0])
    with pytest.raises(ValueError, match="candidate/1.0 cache identity"):
        verify_b0(legacy)


# ------------------------------------------------------------------ contract


def test_b0_record_matches_verifier_output_contract(frozen_candidate):
    result = verify_b0(frozen_candidate)
    schema_validator("verifier_output").validate(result)
    assert read_verifier_output(result, frozen_candidate) is result
    assert set(result) == set(schema_validator("verifier_output").schema["required"])
    assert result["schema_version"] == "verifier_output/1.0"
    assert result["verifier_id"] == "B0" and result["verifier_version"] == "B0_v1.0"
    assert (result["candidate_id"], result["question_id"], result["candidate_cache_key"]) == (
        frozen_candidate["candidate_id"], frozen_candidate["question_id"], frozen_candidate["cache_key"])
    assert result["scores"] == [] and result["llm"] is None and result["trace"] == []
    assert "flags" not in result
    json.dumps(result, allow_nan=False)



def test_b0_version_is_frozen(frozen_run, tmp_path, capsys):
    # PR #74 review: official B0 outputs are always B0_v1.0; no override exists.
    import inspect

    assert "verifier_version" not in inspect.signature(verify_b0).parameters
    assert "verifier_version" not in inspect.signature(run_b0).parameters
    spec = f"{frozen_run[0]}={frozen_run[1]}"
    with pytest.raises(SystemExit):
        b0_accept_all.main(["--run", spec, "--out", str(tmp_path / "x.jsonl"), "--verifier-version", "B0_custom"])
    assert not (tmp_path / "x.jsonl").exists()
    capsys.readouterr()
    out = tmp_path / "b0.jsonl"
    assert b0_accept_all.main(["--run", spec, "--out", str(out)]) == 0
    assert json.loads(capsys.readouterr().out)["verifier_version"] == "B0_v1.0"
    assert {json.loads(line)["verifier_version"] for line in out.read_text(encoding="utf-8").splitlines()} == {"B0_v1.0"}


def test_schema_refuses_b0_records_that_claim_a_check(frozen_candidate):
    result = verify_b0(frozen_candidate)
    validator = schema_validator("verifier_output")
    for name in CHECK_NAMES:
        with pytest.raises(ValidationError):
            validator.validate({**result, "check_results": {**result["check_results"], name: "PASS"}})


def test_b0_does_not_call_any_model(frozen_run, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("B0 must not call a model")

    monkeypatch.setattr(model_client.ModelClient, "generate", forbidden)
    monkeypatch.setattr(ollama_client, "_local_request", forbidden)
    outputs, _ = run_b0([f"{frozen_run[0]}={frozen_run[1]}"])
    assert outputs


def test_b0_module_imports_only_shared_contracts():
    tree = ast.parse(B0_SOURCE.read_text(encoding="utf-8"))
    imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    imported |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    project = {name for name in imported if name and name.startswith("src")}
    assert project == {"src.generation.cache", "src.generation.contracts"}


# ------------------------------------------------------------------ integration


def test_run_b0_emits_one_result_per_frozen_candidate(frozen_run):
    path, digest = frozen_run
    _, _, records = load_frozen_run(path, expected_manifest_hash=digest)
    outputs, summary = run_b0([f"{path}={digest}"])
    assert [o["candidate_id"] for o in outputs] == [r["candidate_id"] for r in records]
    assert summary["outputs"] == len(records) == 3 and summary["verdicts"] == {"ACCEPT": 3}
    assert summary["runs"][0]["manifest_hash"] == digest and summary["runs"][0]["run_id"] == RUN_ID
    for output, record in zip(outputs, records, strict=True):
        read_verifier_output(output, record)


def test_run_b0_pins_the_manifest_hash(frozen_run):
    path, _ = frozen_run
    with pytest.raises(ValueError, match="manifest SHA-256 mismatch"):
        run_b0([f"{path}=sha256:{'0' * 64}"])
    with pytest.raises(ValueError, match="DIR=MANIFEST_HASH"):
        run_b0([str(path)])


def test_run_b0_refuses_the_same_run_twice(frozen_run):
    spec = f"{frozen_run[0]}={frozen_run[1]}"
    with pytest.raises(ValueError, match="duplicate candidate_id"):
        run_b0([spec, spec])


def test_cli_writes_strict_jsonl_and_never_overwrites(frozen_run, tmp_path, capsys):
    spec = f"{frozen_run[0]}={frozen_run[1]}"
    out = tmp_path / "b0" / "b0.jsonl"
    assert b0_accept_all.main(["--run", spec, "--out", str(out)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["outputs"] == 3 and summary["written"] == str(out)
    blob = out.read_bytes()
    assert b"\r\n" not in blob
    rows = [json.loads(line) for line in blob.decode("utf-8").splitlines()]
    assert len(rows) == 3
    for row in rows:
        schema_validator("verifier_output").validate(row)
    assert b0_accept_all.main(["--run", spec, "--out", str(out)]) == 2
    assert out.read_bytes() == blob
    with pytest.raises(FileExistsError):
        write_outputs(out, [])


def test_cli_writes_nothing_when_admission_fails(frozen_run, tmp_path, capsys):
    out = tmp_path / "b0.jsonl"
    assert b0_accept_all.main(["--run", f"{frozen_run[0]}=sha256:{'0' * 64}", "--out", str(out)]) == 2
    assert "manifest SHA-256 mismatch" in capsys.readouterr().err
    assert not out.exists()


def test_frozen_run_files_are_unchanged(frozen_run, tmp_path):
    path, digest = frozen_run
    before = {p.name: p.read_bytes() for p in Path(path).iterdir()}
    b0_accept_all.main(["--run", f"{path}={digest}", "--out", str(tmp_path / "b0.jsonl")])
    assert {p.name: p.read_bytes() for p in Path(path).iterdir()} == before


def test_shared_b0_records_match_evaluator_b0(frozen_run, tmp_path):
    spec = f"{frozen_run[0]}={frozen_run[1]}"
    out = tmp_path / "b0.jsonl"
    outputs, _ = run_b0([spec])
    write_outputs(out, outputs)
    assert load_verifier_outputs([out]) == metrics.b0_outputs(collect_candidates(runs=[spec]))


def test_evaluator_refuses_b0_twice(frozen_run, tmp_path):
    spec = f"{frozen_run[0]}={frozen_run[1]}"
    out = tmp_path / "b0.jsonl"
    write_outputs(out, run_b0([spec])[0])
    labels = tmp_path / "labels.jsonl"
    labels.write_text("", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        metrics.main(["--labels", str(labels), "--run", spec, "--outputs", str(out),
                      "--gold", str(tmp_path / "unused.jsonl"), "--with-b0"])
    assert exc.value.code == 2


# ------------------------------------------------------------------ review fixes (F-01..F-03)


def _rows(outputs):
    return b"".join(json.dumps(o, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n" for o in outputs)


class _FailOnSecondWrite:
    """Stream wrapper: the first write succeeds, the second raises like a full disk."""

    def __init__(self, stream):
        self.stream, self.writes = stream, 0

    def write(self, data):
        self.writes += 1
        if self.writes == 2:
            raise OSError("simulated write failure")
        return self.stream.write(data)

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return self.stream.__exit__(*exc)


def test_write_failure_after_first_record_leaves_no_output(frozen_run, tmp_path, monkeypatch):
    outputs, _ = run_b0([f"{frozen_run[0]}={frozen_run[1]}"])
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    out = out_dir / "b0.jsonl"
    real_open = Path.open

    def failing_open(self, mode="r", *args, **kwargs):
        stream = real_open(self, mode, *args, **kwargs)
        return _FailOnSecondWrite(stream) if self.parent == out_dir and "x" in mode else stream

    monkeypatch.setattr(Path, "open", failing_open)
    with pytest.raises(OSError, match="simulated write failure"):
        write_outputs(out, outputs)
    assert list(out_dir.iterdir()) == []
    monkeypatch.undo()
    write_outputs(out, outputs)
    assert out.read_bytes() == _rows(outputs)
    assert [p.name for p in out_dir.iterdir()] == ["b0.jsonl"]


def test_serialization_failure_leaves_no_output(frozen_run, tmp_path):
    outputs, _ = run_b0([f"{frozen_run[0]}={frozen_run[1]}"])
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    with pytest.raises(ValueError):
        write_outputs(out_dir / "b0.jsonl", [outputs[0], {**outputs[1], "bad": float("nan")}])
    assert list(out_dir.iterdir()) == []


def test_publication_failure_leaves_no_output_and_retry_succeeds(frozen_run, tmp_path, monkeypatch):
    outputs, _ = run_b0([f"{frozen_run[0]}={frozen_run[1]}"])
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    out = out_dir / "b0.jsonl"

    def failing_link(src, dst):
        raise OSError("simulated publication failure")

    monkeypatch.setattr(b0_accept_all.os, "link", failing_link)
    with pytest.raises(OSError, match="simulated publication failure"):
        write_outputs(out, outputs)
    assert list(out_dir.iterdir()) == []
    monkeypatch.undo()
    write_outputs(out, outputs)
    assert out.read_bytes() == _rows(outputs)


def test_destination_created_just_before_publication_is_not_overwritten(frozen_run, tmp_path, monkeypatch):
    outputs, _ = run_b0([f"{frozen_run[0]}={frozen_run[1]}"])
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    out = out_dir / "b0.jsonl"
    real_link = b0_accept_all.os.link

    def racing_link(src, dst):
        Path(dst).write_bytes(b"written by another process\n")
        return real_link(src, dst)

    monkeypatch.setattr(b0_accept_all.os, "link", racing_link)
    with pytest.raises(FileExistsError):
        write_outputs(out, outputs)
    assert out.read_bytes() == b"written by another process\n"
    assert [p.name for p in out_dir.iterdir()] == ["b0.jsonl"]


def test_existing_destination_stays_byte_identical(frozen_run, tmp_path):
    outputs, _ = run_b0([f"{frozen_run[0]}={frozen_run[1]}"])
    out = tmp_path / "b0.jsonl"
    out.write_bytes(b"existing\r\nbytes")
    with pytest.raises(FileExistsError):
        write_outputs(out, outputs)
    assert out.read_bytes() == b"existing\r\nbytes"
    assert [p.name for p in tmp_path.iterdir() if p.is_file()] == ["b0.jsonl"]


@pytest.fixture
def incomplete_run(frozen_run):
    """A frozen run with stop_reason null in which one of three assignments was never attempted."""
    path, digest = frozen_run
    manifest, _, records = load_frozen_run(path, expected_manifest_hash=digest)
    identity = {**manifest["identity"], "run_id": "b0-incomplete"}
    cache = RunCache(path.parents[2], "mock", identity, manifest["assigned_inputs"], mode="run")
    for record in records[:2]:
        record = {**record, "run_id": identity["run_id"]}
        record["candidate_id"] = record["cache_key"] = candidate_key(record)
        cache.write(record["question_id"], record["attempts"], record)
    cache.freeze()
    rerun, rerun_digest, _ = load_frozen_run(cache.path, expected_manifest_hash=cache.manifest_hash)
    assert rerun["stop_reason"] is None and rerun["stats"]["unattempted"] == 1
    return cache.path, rerun_digest


def test_incomplete_run_is_refused_before_any_output(incomplete_run, tmp_path, capsys):
    spec = f"{incomplete_run[0]}={incomplete_run[1]}"
    with pytest.raises(ValueError, match="unattempted"):
        run_b0([spec])
    out = tmp_path / "out" / "b0.jsonl"
    assert b0_accept_all.main(["--run", spec, "--out", str(out)]) == 2
    assert "unattempted" in capsys.readouterr().err
    assert not out.parent.exists() or list(out.parent.iterdir()) == []


def test_recorded_backend_failure_is_a_complete_run(frozen_run):
    path, digest = frozen_run
    manifest, _, records = load_frozen_run(path, expected_manifest_hash=digest)
    identity = {**manifest["identity"], "run_id": "b0-backend-failure"}
    cache = RunCache(path.parents[2], "mock", identity, manifest["assigned_inputs"], mode="run")
    for record in records[:2]:
        record = {**record, "run_id": identity["run_id"]}
        record["candidate_id"] = record["cache_key"] = candidate_key(record)
        cache.write(record["question_id"], record["attempts"], record)
    failed = {**records[2]["attempts"][-1], "attempt": 1, "outcome": "backend_error", "http_status": 500,
              "error_class": "HTTPError", "error_body_base64": None}
    cache.write(records[2]["question_id"], [failed])
    cache.freeze()
    outputs, summary = run_b0([f"{cache.path}={cache.manifest_hash}"])
    assert summary["runs"][0]["assigned"] == 3 and summary["outputs"] == 2
    assert summary["verdicts"] == {"ACCEPT": 2}
    assert records[2]["question_id"] not in {o["question_id"] for o in outputs}


def _tampered_copy(frozen_run, tmp_path, filename, mutate):
    """Copy a frozen run, rewrite one data file, and re-pin the manifest so only the content is malformed."""
    src, _ = frozen_run
    dst = tmp_path / "tampered" / "mock" / DATASET_VERSION / RUN_ID
    dst.mkdir(parents=True)
    manifest = json.loads((src / "MANIFEST.json").read_bytes())
    for item in src.iterdir():
        blob = item.read_bytes()
        if item.name == filename:
            blob = mutate(blob)
            manifest["files"][filename] = sha256(blob)
        if item.name != "MANIFEST.json":
            (dst / item.name).write_bytes(blob)
    manifest_blob = canonical_json(manifest) + b"\n"
    (dst / "MANIFEST.json").write_bytes(manifest_blob)
    return dst, sha256(manifest_blob)


def _first_line(replacement):
    return lambda blob: b"\n".join([replacement, *blob.split(b"\n")[1:]])


MALFORMED_LINES = {
    "null": b"null",
    "array": b"[]",
    "string": b'"candidate"',
    "number": b"42",
    "object_without_identity": b'{"question_id":"F01"}',
}


@pytest.mark.parametrize("filename", ["candidates.jsonl", "attempts.jsonl"])
@pytest.mark.parametrize("kind", sorted(MALFORMED_LINES))
def test_malformed_cache_lines_give_a_controlled_error(frozen_run, tmp_path, capsys, filename, kind):
    run_dir, digest = _tampered_copy(frozen_run, tmp_path, filename, _first_line(MALFORMED_LINES[kind]))
    before = {p.name: p.read_bytes() for p in run_dir.iterdir()}
    with pytest.raises(ValueError):
        load_frozen_run(run_dir, expected_manifest_hash=digest)
    out = tmp_path / "out" / "b0.jsonl"
    assert b0_accept_all.main(["--run", f"{run_dir}={digest}", "--out", str(out)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "Traceback" not in err
    assert not out.parent.exists() or list(out.parent.iterdir()) == []
    assert {p.name: p.read_bytes() for p in run_dir.iterdir()} == before


def test_candidate_with_cache_key_but_missing_fields_is_not_accepted(frozen_run, tmp_path, capsys):
    def strip(blob):
        lines = blob.split(b"\n")
        first = json.loads(lines[0])
        lines[0] = canonical_json({"cache_key": first["cache_key"], "question_id": first["question_id"]})
        return b"\n".join(lines)

    run_dir, digest = _tampered_copy(frozen_run, tmp_path, "candidates.jsonl", strip)
    out = tmp_path / "out" / "b0.jsonl"
    assert b0_accept_all.main(["--run", f"{run_dir}={digest}", "--out", str(out)]) == 2
    assert capsys.readouterr().err.startswith("error: ")
    assert not out.parent.exists() or list(out.parent.iterdir()) == []


# ------------------------------------------------------------------ re-review fixes (F-03a..c, F-01a)


@pytest.mark.parametrize("question_id", [[], {}, 7, None, True])
def test_attempt_line_with_invalid_question_id_gives_a_controlled_error(frozen_run, tmp_path, capsys, question_id):
    def retype(blob):
        lines = blob.split(b"\n")
        lines[0] = canonical_json({**json.loads(lines[0]), "question_id": question_id})
        return b"\n".join(lines)

    run_dir, digest = _tampered_copy(frozen_run, tmp_path, "attempts.jsonl", retype)
    with pytest.raises(ValueError, match="attempt log lines"):
        load_frozen_run(run_dir, expected_manifest_hash=digest)
    out = tmp_path / "out" / "b0.jsonl"
    assert b0_accept_all.main(["--run", f"{run_dir}={digest}", "--out", str(out)]) == 2
    assert capsys.readouterr().err.startswith("error: ")
    assert not out.parent.exists() or list(out.parent.iterdir()) == []



@pytest.mark.parametrize("field", ["candidate_id", "question_id"])
def test_record_missing_an_identity_field_gives_exit_2_not_a_traceback(frozen_run, tmp_path, capsys, field):
    # PR #74 review: run_b0 read record["candidate_id"] before schema validation.
    def drop(blob):
        lines = blob.split(b"\n")
        first = json.loads(lines[0])
        del first[field]
        lines[0] = canonical_json(first)
        return b"\n".join(lines)

    run_dir, digest = _tampered_copy(frozen_run, tmp_path, "candidates.jsonl", drop)
    before = {p.name: p.read_bytes() for p in run_dir.iterdir()}
    with pytest.raises((ValueError, ValidationError)):
        run_b0([f"{run_dir}={digest}"])
    out = tmp_path / "out" / "b0.jsonl"
    assert b0_accept_all.main(["--run", f"{run_dir}={digest}", "--out", str(out)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "Traceback" not in err and "KeyError" not in err
    assert not out.parent.exists() or list(out.parent.iterdir()) == []
    assert {p.name: p.read_bytes() for p in run_dir.iterdir()} == before



def test_run_b0_validates_each_record_before_reading_its_fields(frozen_run, tmp_path, capsys, monkeypatch):
    # Independent of load_frozen_run's own checks: run_b0 must not index a record before
    # admission, so a malformed record is a ValidationError (CLI exit 2), never a KeyError.
    manifest, digest, records = load_frozen_run(frozen_run[0], expected_manifest_hash=frozen_run[1])
    broken = {key: value for key, value in records[0].items() if key != "candidate_id"}
    monkeypatch.setattr(b0_accept_all, "load_frozen_run", lambda path, expected_manifest_hash: (manifest, digest, [broken]))
    spec = f"{frozen_run[0]}={frozen_run[1]}"
    with pytest.raises(ValidationError):
        run_b0([spec])
    out = tmp_path / "out" / "b0.jsonl"
    assert b0_accept_all.main(["--run", spec, "--out", str(out)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "KeyError" not in err
    assert not out.parent.exists() or list(out.parent.iterdir()) == []


@pytest.fixture
def run_with_checks(frozen_run):
    """A complete mock run frozen with one preflight diagnostic line (real RunCache API)."""
    path, digest = frozen_run
    manifest, _, records = load_frozen_run(path, expected_manifest_hash=digest)
    identity = {**manifest["identity"], "run_id": RUN_ID}
    root = path.parents[2] / "with-checks"
    cache = RunCache(root, "mock", identity, manifest["assigned_inputs"], mode="run")
    for record in records:
        cache.write(record["question_id"], record["attempts"], record)
    cache.freeze(checks=[{"check": "synthetic_check", "passed": True, "detail": "synthetic"}])
    return cache.path, cache.manifest_hash


def test_valid_preflight_check_lines_still_load(run_with_checks):
    manifest, _, records = load_frozen_run(run_with_checks[0], expected_manifest_hash=run_with_checks[1])
    assert manifest["preflight_checks"] == {"synthetic_check": True} and len(records) == 3
    outputs, _ = run_b0([f"{run_with_checks[0]}={run_with_checks[1]}"])
    assert len(outputs) == 3


@pytest.mark.parametrize("line", [
    {"check": {}, "passed": True},
    {"check": [], "passed": True},
    {"check": "synthetic_check", "passed": "yes"},
    {"check": "synthetic_check", "passed": None},
    {"check": "synthetic_check"},
    None,
    [],
])
def test_malformed_preflight_check_line_gives_a_controlled_error(run_with_checks, tmp_path, capsys, line):
    run_dir, digest = _tampered_copy(run_with_checks, tmp_path, "preflight_checks.jsonl",
                                     lambda blob: canonical_json(line) + b"\n")
    with pytest.raises(ValueError, match="preflight check lines"):
        load_frozen_run(run_dir, expected_manifest_hash=digest)
    out = tmp_path / "out" / "b0.jsonl"
    assert b0_accept_all.main(["--run", f"{run_dir}={digest}", "--out", str(out)]) == 2
    assert capsys.readouterr().err.startswith("error: ")


def _manifest_copy(frozen_run, tmp_path, mutate):
    src, _ = frozen_run
    dst = tmp_path / "manifest-tampered" / "mock" / DATASET_VERSION / RUN_ID
    dst.mkdir(parents=True)
    for item in src.iterdir():
        if item.name != "MANIFEST.json":
            (dst / item.name).write_bytes(item.read_bytes())
    manifest = json.loads((src / "MANIFEST.json").read_bytes())
    manifest_blob = canonical_json(mutate(manifest)) + b"\n"
    (dst / "MANIFEST.json").write_bytes(manifest_blob)
    return dst, sha256(manifest_blob)


def _without(field):
    return lambda manifest: {key: value for key, value in manifest.items() if key != field}


@pytest.mark.parametrize("mutate", [
    _without("stats"), _without("identity"), _without("files"), _without("outcomes"),
    _without("manifest_version"), lambda m: {**m, "identity": {}}, lambda m: None, lambda m: [],
], ids=["no-stats", "no-identity", "no-files", "no-outcomes", "no-version", "empty-identity", "null", "array"])
def test_malformed_manifest_gives_a_controlled_error(frozen_run, tmp_path, capsys, mutate):
    run_dir, digest = _manifest_copy(frozen_run, tmp_path, mutate)
    with pytest.raises(ValueError):
        load_frozen_run(run_dir, expected_manifest_hash=digest)
    out = tmp_path / "out" / "b0.jsonl"
    assert b0_accept_all.main(["--run", f"{run_dir}={digest}", "--out", str(out)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "Traceback" not in err
    assert not out.parent.exists() or list(out.parent.iterdir()) == []


def test_cleanup_failure_after_publication_is_a_warning(frozen_run, tmp_path, monkeypatch, capsys):
    spec = f"{frozen_run[0]}={frozen_run[1]}"
    outputs, _ = run_b0([spec])
    out_dir = tmp_path / "out"
    out = out_dir / "b0.jsonl"
    real_unlink = Path.unlink

    def locked_unlink(self, *args, **kwargs):
        if self.name.endswith(".pending") and (self.parent / "b0.jsonl").exists():
            raise PermissionError("simulated Windows sharing violation")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", locked_unlink)
    leftover = write_outputs(out, outputs)
    assert out.read_bytes() == _rows(outputs)
    assert leftover is not None and leftover.exists() and leftover.name.endswith(".pending")
    real_unlink(leftover)
    out2 = out_dir / "b0-cli.jsonl"

    def locked_unlink_cli(self, *args, **kwargs):
        if self.name.endswith(".pending") and out2.exists():
            raise PermissionError("simulated Windows sharing violation")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", locked_unlink_cli)
    assert b0_accept_all.main(["--run", spec, "--out", str(out2)]) == 0
    captured = capsys.readouterr()
    assert "warning:" in captured.err and json.loads(captured.out)["outputs"] == 3
    assert len(out2.read_bytes().splitlines()) == 3


def test_cleanup_failure_before_publication_keeps_the_original_error(frozen_run, tmp_path, monkeypatch):
    outputs, _ = run_b0([f"{frozen_run[0]}={frozen_run[1]}"])
    out = tmp_path / "b0.jsonl"

    def failing_link(src, dst):
        raise OSError("simulated publication failure")

    def failing_unlink(self, *args, **kwargs):
        raise PermissionError("simulated cleanup failure")

    monkeypatch.setattr(b0_accept_all.os, "link", failing_link)
    monkeypatch.setattr(Path, "unlink", failing_unlink)
    with pytest.raises(OSError, match="simulated publication failure"):
        write_outputs(out, outputs)
    assert not out.exists()


# ------------------------------------------------------------------ manifest field types (final review)


def _with_config(**changes):
    def mutate(manifest):
        config = {**manifest["identity"]["config"], **changes}
        return {**manifest, "identity": {**manifest["identity"], "config": config}, "config_hash": json_hash(config)}
    return mutate


MALFORMED_MANIFEST_TYPES = {
    "version-list": lambda m: {**m, "manifest_version": []},
    "namespace-dict": lambda m: {**m, "namespace": {}},
    "files-null": lambda m: {**m, "files": None},
    "files-list": lambda m: {**m, "files": []},
    "assigned-null": lambda m: {**m, "assigned_inputs": None},
    "assigned-item-null": lambda m: {**m, "assigned_inputs": [None]},
    "assigned-question-list": lambda m: {**m, "assigned_inputs": [{**m["assigned_inputs"][0], "question_id": []}]},
    "assigned-no-input-hash": lambda m: {**m, "assigned_inputs": [{"question_id": "F01"}]},
    "config-null": lambda m: {**m, "identity": {**m["identity"], "config": None}, "config_hash": json_hash(None)},
    "retry-limit-string": _with_config(retry_limit="1"),
    "retry-limit-bool": _with_config(retry_limit=True),
    "preflight-checks-int": lambda m: {**m, "preflight_checks": 1},
    "preflight-checks-list": lambda m: {**m, "preflight_checks": [True]},
}


@pytest.mark.parametrize("kind", sorted(MALFORMED_MANIFEST_TYPES))
def test_malformed_manifest_field_types_give_a_controlled_error(frozen_run, tmp_path, capsys, kind):
    run_dir, digest = _manifest_copy(frozen_run, tmp_path, MALFORMED_MANIFEST_TYPES[kind])
    with pytest.raises(ValueError):
        load_frozen_run(run_dir, expected_manifest_hash=digest)
    out = tmp_path / "out" / "b0.jsonl"
    assert b0_accept_all.main(["--run", f"{run_dir}={digest}", "--out", str(out)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "Traceback" not in err
    assert not out.parent.exists() or list(out.parent.iterdir()) == []


@pytest.mark.parametrize("dataset", ["pilot", [], 7])
def test_malformed_dataset_type_without_pinned_hash_gives_a_controlled_error(frozen_run, tmp_path, dataset):
    run_dir, _ = _manifest_copy(frozen_run, tmp_path, lambda m: {**m, "dataset": dataset})
    with pytest.raises(ValueError):
        load_frozen_run(run_dir)


@pytest.mark.parametrize("value", [1, 0, "true", None])
def test_manifest_preflight_check_values_must_be_booleans(run_with_checks, tmp_path, capsys, value):
    run_dir, digest = _manifest_copy(run_with_checks, tmp_path,
                                     lambda m: {**m, "preflight_checks": {"synthetic_check": value}})
    with pytest.raises(ValueError):
        load_frozen_run(run_dir, expected_manifest_hash=digest)
    out = tmp_path / "out" / "b0.jsonl"
    assert b0_accept_all.main(["--run", f"{run_dir}={digest}", "--out", str(out)]) == 2
    assert not out.parent.exists() or list(out.parent.iterdir()) == []


@pytest.mark.parametrize("value", [1, "synthetic_check", [True]])
def test_manifest_preflight_checks_must_be_an_object(run_with_checks, tmp_path, value):
    run_dir, digest = _manifest_copy(run_with_checks, tmp_path, lambda m: {**m, "preflight_checks": value})
    with pytest.raises(ValueError):
        load_frozen_run(run_dir, expected_manifest_hash=digest)
