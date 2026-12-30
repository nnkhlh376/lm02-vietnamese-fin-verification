"""Runner (#30): frozen runs -> one verifier_output/1.0 file per verifier, DEV only by default."""

import json

import pytest

from src.eval.io import normalize_verifier_output
from src.generation.cache import RunCache, candidate_key, load_frozen_run, run_path
from src.generation.contracts import ROOT, json_hash, read_verifier_output
from src.generation.input_builder import DATASET_VERSION
from src.generation.run_generation import MOCK_MODEL
from src.generation.run_generation import main as generate
from src.verifiers.runner import DEFAULT_VERIFIERS, load_inputs, load_runs, main, run

PILOT_INPUTS = ROOT / "data" / "inputs" / "qa_inputs.jsonl"


def _pilot_rows():
    rows, tickers = [], []
    for line in PILOT_INPUTS.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        ticker = record["visible_context"]["ticker"]
        if ticker not in tickers:
            rows.append(record)
            tickers.append(ticker)
        if len(rows) == 2:
            return rows, tickers
    raise AssertionError("the pilot has two tickers")


ROWS, (T1, T2) = _pilot_rows()


@pytest.fixture
def inputs_file(tmp_path):
    path = tmp_path / "inputs.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in ROWS), encoding="utf-8")
    return path


@pytest.fixture
def frozen(tmp_path, capsys):
    """A frozen mock run of two pilot questions, its candidates modelled on a generator mock record."""
    assert generate(["run", "--model", MOCK_MODEL, "--run-id", "template", "--limit", "1"], root=tmp_path) == 0
    digest = json.loads(capsys.readouterr().out)["manifest_hash"]
    manifest, _, records = load_frozen_run(run_path(tmp_path, "mock", DATASET_VERSION, "template"), expected_manifest_hash=digest)
    template = records[0]
    identity = {**manifest["identity"], "run_id": "runner-r1"}
    assigned = [{"question_id": r["question_id"], "input_hash": json_hash(r)} for r in ROWS]
    cache = RunCache(tmp_path, "mock", identity, assigned, mode="run")
    for item in assigned:
        record = {**template, **item, "run_id": "runner-r1"}
        key = candidate_key(record)
        cache.write(item["question_id"], template["attempts"], {**record, "cache_key": key, "candidate_id": key})
    cache.freeze()
    return f"{cache.path}={cache.manifest_hash}"


def split_file(tmp_path, dev=(T1, T2), test=()):
    path = tmp_path / "split.json"
    path.write_text(json.dumps({"DEV": list(dev), "TEST": list(test)}), encoding="utf-8")
    return path


def cli(tmp_path, frozen, inputs_file, *extra, split=None):
    args = ["--run", frozen, "--inputs", str(inputs_file), "--split-file", str(split or split_file(tmp_path)),
            "--out", str(tmp_path / "out"), *extra]
    return main(args)


def test_every_verifier_writes_valid_shared_records(tmp_path, frozen, inputs_file, capsys):
    assert cli(tmp_path, frozen, inputs_file) == 0
    out = tmp_path / "out"
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    candidates = {c["candidate_id"]: c for c in load_runs([frozen])[0]}
    assert summary["split"] == "DEV" and summary["run"] == len(candidates) == 2
    assert summary["versions"]["P1"] == ["P1_v1.0"] and summary["versions"]["P1-E3A"] == ["P1_v1.0-E3-A"]
    assert summary["versions"]["B2"] == ["B2_v1.0"] and summary["versions"]["B0"] == ["B0_v1.0"]
    assert summary["verdicts"]["B0"] == {"ACCEPT": 2}
    for verifier_id in DEFAULT_VERIFIERS:
        rows = [json.loads(line) for line in (out / f"{verifier_id}.jsonl").read_text(encoding="utf-8").splitlines()]
        assert len(rows) == 2 and {r["verifier_id"] for r in rows} == {verifier_id}
        for row in rows:
            read_verifier_output(row, candidates[row["candidate_id"]])
            normalize_verifier_output(row)
        assert sum(summary["verdicts"][verifier_id].values()) == 2
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".pending")]


def test_candidates_of_the_other_split_are_skipped_and_counted(tmp_path, frozen, inputs_file):
    assert cli(tmp_path, frozen, inputs_file, split=split_file(tmp_path, dev=(T1,), test=(T2,))) == 0
    summary = json.loads((tmp_path / "out" / "summary.json").read_text(encoding="utf-8"))
    assert summary["run"] == 1 and summary["skipped_other_split"] == {"TEST": 1}


def test_test_split_is_locked_without_allow_test(tmp_path, frozen, inputs_file, capsys):
    assert cli(tmp_path, frozen, inputs_file, "--split", "TEST") == 2
    assert "locked" in capsys.readouterr().err and not (tmp_path / "out").exists()


def test_existing_output_is_never_overwritten(tmp_path, frozen, inputs_file, capsys):
    (tmp_path / "out").mkdir()
    assert cli(tmp_path, frozen, inputs_file) == 2
    assert "already exists" in capsys.readouterr().err


def test_a_wrong_manifest_hash_is_refused(tmp_path, frozen, inputs_file, capsys):
    path = frozen.rpartition("=")[0]
    assert cli(tmp_path, f"{path}=sha256:{'0' * 64}", inputs_file) == 2
    assert "SHA-256" in capsys.readouterr().err and not (tmp_path / "out").exists()


def test_an_input_that_differs_from_the_generator_input_is_refused(tmp_path, frozen, inputs_file):
    inputs = load_inputs([inputs_file])
    first = next(iter(inputs))
    inputs[first] = {**inputs[first], "question_vi": inputs[first]["question_vi"] + " "}
    candidates, _ = load_runs([frozen])
    split_of = {T1: "DEV", T2: "DEV"}
    with pytest.raises(ValueError, match="input_hash"):
        run(candidates, inputs, split_of, split="DEV", verifier_ids=["P1"])


def test_a_ticker_in_no_split_is_refused(tmp_path, frozen, inputs_file, capsys):
    assert cli(tmp_path, frozen, inputs_file, split=split_file(tmp_path, dev=(T1,))) == 2
    assert "in no split" in capsys.readouterr().err


def test_unknown_verifier_is_refused(tmp_path, frozen, inputs_file, capsys):
    assert cli(tmp_path, frozen, inputs_file, "--verifiers", "P1,B9") == 2
    assert "unknown verifiers" in capsys.readouterr().err


def test_the_same_run_twice_is_a_duplicate(tmp_path, frozen, inputs_file, capsys):
    args = ["--run", frozen, "--run", frozen, "--inputs", str(inputs_file),
            "--split-file", str(split_file(tmp_path)), "--out", str(tmp_path / "out")]
    assert main(args) == 2
    assert "duplicate candidate_id" in capsys.readouterr().err


def test_the_repository_split_has_no_ticker_twice():
    from src.verifiers.runner import SPLIT_FILE, load_split

    split = load_split()
    spec = json.loads(SPLIT_FILE.read_text(encoding="utf-8"))
    assert sorted(set(split.values())) == ["DEV", "TEST"] and len(split) == len(spec["DEV"]) + len(spec["TEST"])


def test_an_input_file_with_gold_fields_is_refused(tmp_path):
    path = tmp_path / "leak.jsonl"
    path.write_text(json.dumps({"question_id": "Q", "question_vi": "?", "visible_context": {}, "gold_answer": 1}) + "\n",
                    encoding="utf-8")
    with pytest.raises(ValueError, match="gold fields"):
        load_inputs([path])
