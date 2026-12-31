"""Runner (#30): frozen runs and B1 exports -> one output directory, DEV only by default."""

import json
import re
from pathlib import Path

import pytest

from src.eval.io import load_verifier_outputs, normalize_verifier_output
from src.generation.cache import RunCache, candidate_key, load_frozen_run, run_path
from src.generation.contracts import ROOT, json_hash, read_verifier_output, sha256
from src.generation.input_builder import DATASET_VERSION
from src.generation.run_generation import MOCK_MODEL
from src.generation.run_generation import main as generate
from src.verifiers import judge_run, runner
from src.verifiers.runner import (
    DEFAULT_VERIFIERS,
    check_published,
    load_b1,
    load_inputs,
    load_runs,
    main,
    run,
)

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
    return freeze_run(tmp_path, capsys, "runner-r1", ROWS)


def freeze_run(tmp_path, capsys, run_id, rows):
    """A frozen mock run, its candidates modelled on a generator mock record."""
    template = f"template-{run_id}"
    assert generate(["run", "--model", MOCK_MODEL, "--run-id", template, "--limit", "1"], root=tmp_path) == 0
    digest = json.loads(capsys.readouterr().out)["manifest_hash"]
    manifest, _, records = load_frozen_run(run_path(tmp_path, "mock", DATASET_VERSION, template), expected_manifest_hash=digest)
    template = records[0]
    identity = {**manifest["identity"], "run_id": run_id}
    assigned = [{"question_id": r["question_id"], "input_hash": json_hash(r)} for r in rows]
    cache = RunCache(tmp_path, "mock", identity, assigned, mode="run")
    for item in assigned:
        record = {**template, **item, "run_id": run_id}
        key = candidate_key(record)
        cache.write(item["question_id"], template["attempts"], {**record, "cache_key": key, "candidate_id": key})
    cache.freeze()
    return f"{cache.path}={cache.manifest_hash}"


def split_file(tmp_path, dev=(T1, T2), test=()):
    path = tmp_path / "split.json"
    path.write_text(json.dumps({"DEV": list(dev), "TEST": list(test)}), encoding="utf-8")
    return path


def cli(tmp_path, frozen, inputs_file, *extra, split=None):
    frozen = [frozen] if isinstance(frozen, str) else frozen
    args = [*(arg for spec in frozen for arg in ("--run", spec)), "--inputs", str(inputs_file), "--split-file", str(split or split_file(tmp_path)),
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


# ------------------------------------------------------------------ provenance and publication


def _summary(tmp_path, name="out"):
    return json.loads((tmp_path / name / "summary.json").read_text(encoding="utf-8"))


def test_manifest_covers_every_file_and_the_summary_names_its_sources(tmp_path, frozen, inputs_file, capsys):
    assert cli(tmp_path, frozen, inputs_file) == 0
    printed = json.loads(capsys.readouterr().out)
    summary = check_published(tmp_path / "out", printed["manifest_hash"])
    assert summary == _summary(tmp_path) and re.fullmatch("[0-9a-f]{40}", summary["code"]["commit"])
    assert summary["inputs"] == [{"path": str(inputs_file), "sha256": sha256(inputs_file.read_bytes())}]
    assert summary["split_map_hash"] == json_hash({T1: "DEV", T2: "DEV"})
    [entry] = summary["runs"]
    assert (entry["assigned"], entry["backend_failed_inputs"], entry["transport_exhausted_inputs"]) == (2, 0, 0)
    for change in ("edit", "extra"):
        target = tmp_path / "out" / ("B0.jsonl" if change == "edit" else "note.txt")
        before = target.read_bytes() if target.exists() else None
        target.write_bytes((before or b"") + b"\n")
        with pytest.raises(ValueError, match="differ"):
            check_published(tmp_path / "out", printed["manifest_hash"])
        target.write_bytes(before) if before is not None else target.unlink()
    check_published(tmp_path / "out", printed["manifest_hash"])


def test_repeating_a_run_changes_only_created_at(tmp_path, frozen, inputs_file, monkeypatch):
    assert cli(tmp_path, frozen, inputs_file) == 0
    for module in ("b0_accept_all", "b2_adapter", "p1_adapter"):
        monkeypatch.setattr(f"src.verifiers.{module}.utc_now", lambda: "2030-01-01T00:00:00Z")
    assert cli(tmp_path, frozen, inputs_file, "--out", str(tmp_path / "again")) == 0
    first, second = _summary(tmp_path), _summary(tmp_path, "again")
    assert first["content_sha256"] == second["content_sha256"] and set(first["content_sha256"]) == set(DEFAULT_VERIFIERS)
    for name in DEFAULT_VERIFIERS:
        assert (tmp_path / "out" / f"{name}.jsonl").read_bytes() != (tmp_path / "again" / f"{name}.jsonl").read_bytes()


def test_inputs_can_be_pinned(tmp_path, frozen, inputs_file, capsys):
    digest = sha256(inputs_file.read_bytes())
    assert cli(tmp_path, frozen, f"{inputs_file}=sha256:{'0' * 64}") == 2
    assert "differs from the pinned value" in capsys.readouterr().err and not (tmp_path / "out").exists()
    assert cli(tmp_path, frozen, f"{inputs_file}={digest}") == 0


@pytest.mark.parametrize("source", ["cache", "inputs", "split"])
def test_a_source_that_changes_during_the_run_blocks_publication(tmp_path, frozen, inputs_file, source, monkeypatch, capsys):
    split = split_file(tmp_path)
    target = {"cache": Path(frozen.rpartition("=")[0]) / "candidates.jsonl", "inputs": inputs_file, "split": split}[source]
    real = runner.run

    def run_then_change(*args, **kwargs):
        result = real(*args, **kwargs)
        if source == "split":
            split_file(tmp_path, dev=(T1,), test=(T2,))
        else:
            target.write_bytes(target.read_bytes() + b"\n")
        return result

    monkeypatch.setattr(runner, "run", run_then_change)
    assert cli(tmp_path, frozen, inputs_file, split=split) == 2
    assert capsys.readouterr().err.startswith("error: ")
    assert not (tmp_path / "out").exists() and not list(tmp_path.glob("*.pending")) and not list(tmp_path.glob(".*.pending"))


@pytest.mark.parametrize("content", [None, "other.txt"])
def test_a_directory_that_appears_during_the_run_is_never_replaced(tmp_path, frozen, inputs_file, content, monkeypatch, capsys):
    """POSIX rename would silently replace an empty directory."""
    real = runner._move_into_place

    def race(staging, out_dir):
        out_dir.mkdir()
        if content:
            (out_dir / content).write_text("theirs", encoding="utf-8")
        real(staging, out_dir)

    monkeypatch.setattr(runner, "_move_into_place", race)
    assert cli(tmp_path, frozen, inputs_file) == 2
    assert [p.name for p in (tmp_path / "out").iterdir()] == ([content] if content else [])
    assert not list(tmp_path.glob(".*.pending"))


def test_test_split_runs_no_ablation_and_needs_a_clean_commit(tmp_path, frozen, inputs_file, monkeypatch, capsys):
    locked = split_file(tmp_path, dev=("XXX",), test=(T1, T2))
    args = ("--split", "TEST", "--allow-test")
    state = {"commit": "0" * 40, "modified": False}
    monkeypatch.setattr(runner, "code_state", lambda: state)
    assert cli(tmp_path, frozen, inputs_file, *args, "--verifiers", "P1,P1-E3A", split=locked) == 2
    assert "ablations run on DEV" in capsys.readouterr().err
    for bad in ({"commit": "0" * 40, "modified": True}, {"commit": None, "modified": None}):
        state.update(bad)
        assert cli(tmp_path, frozen, inputs_file, *args, split=locked) == 2
        assert "clean checkout" in capsys.readouterr().err
    state.update(commit="0" * 40, modified=False)
    assert cli(tmp_path, frozen, f"{inputs_file}={sha256(inputs_file.read_bytes())}", *args, split=locked) == 0
    assert set(_summary(tmp_path)["verdicts"]) == {"B0", "B2", "P1"}


def test_test_split_reads_no_input_without_a_pinned_hash(tmp_path, frozen, inputs_file, monkeypatch, capsys):
    monkeypatch.setattr(runner, "code_state", lambda: {"commit": "0" * 40, "modified": False})
    monkeypatch.setattr(runner, "_hash_file", lambda *_: pytest.fail("opened an unpinned TEST input"))
    assert cli(tmp_path, frozen, inputs_file, "--split", "TEST", "--allow-test",
               split=split_file(tmp_path, dev=("XXX",), test=(T1, T2))) == 2
    assert "--inputs expects PATH=SHA256" in capsys.readouterr().err and not (tmp_path / "out").exists()


# ------------------------------------------------------------------ B1 import


def b1_export(tmp_path, capsys, specs, inputs_file, run_id="b1-r1", *, split=None, extra=()):
    """Run, freeze and export the mock judge; returns the path of the completion file."""
    split = split or split_file(tmp_path)
    runs = [arg for spec in specs for arg in ("--run", spec)]
    assert judge_run.main(["run", "--mock", *runs, "--inputs", f"{inputs_file}={sha256(inputs_file.read_bytes())}",
                           "--split-file", str(split), "--run-id", run_id, "--out-root", str(tmp_path / "judge"), *extra]) == 0
    path = tmp_path / "judge" / "mock" / run_id
    assert judge_run.main(["freeze", "--run-dir", str(path)]) == 0
    capsys.readouterr()
    assert judge_run.main(["export", "--run-dir", str(path), "--expected-manifest-hash",
                           sha256((path / "MANIFEST.json").read_bytes()), *runs,
                           "--out", str(tmp_path / f"export-{run_id}" / "verifier_outputs.jsonl")]) == 0
    return Path(json.loads(capsys.readouterr().out)["completion"])


def pin(path):
    return f"{path}={sha256(path.read_bytes())}"


def rewrite(path, change):
    """Edit the export's records and keep its hashes consistent, as a careless hand edit would."""
    marker = json.loads(path.read_text(encoding="utf-8"))
    rows = {kind: [json.loads(line) for line in (path.parent / marker[kind]["file"]).read_text(encoding="utf-8").splitlines()]
            for kind in ("verifier_outputs", "accounting")}
    change(marker, rows)
    for kind, records in rows.items():
        blob = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records).encode("utf-8")
        (path.parent / marker[kind]["file"]).write_bytes(blob)
        marker[kind]["sha256"] = sha256(blob)
    path.write_text(json.dumps(marker) + "\n", encoding="utf-8")


@pytest.mark.parametrize("reply", [None, "không phải JSON"])
def test_b1_export_is_checked_and_copied_byte_for_byte(tmp_path, frozen, inputs_file, reply, monkeypatch, capsys):
    if reply:
        monkeypatch.setattr(judge_run, "MOCK_REPLY", reply)
    completion = b1_export(tmp_path, capsys, [frozen], inputs_file)
    assert cli(tmp_path, frozen, inputs_file, "--b1", pin(completion)) == 0
    copied = tmp_path / "out" / "B1" / "b1-r1"
    assert {p.name: p.read_bytes() for p in copied.iterdir()} == {p.name: p.read_bytes() for p in completion.parent.iterdir()}
    summary = _summary(tmp_path)
    [entry] = summary["b1_exports"]
    assert entry["operational_failures"] == (2 if reply else 0) and entry["assigned"] == 2
    assert summary["verdicts"]["B1"] == ({"ABSTAIN": 2} if reply else {"ACCEPT": 2})
    # The evaluator reads the copy: the three files stay together.
    outs = load_verifier_outputs([copied / "verifier_outputs.jsonl", tmp_path / "out" / "P1.jsonl"])
    assert sorted(o.verifier_id for o in outs) == ["B1", "B1", "P1", "P1"]


def test_separate_qa_and_u_exports_cover_all_runs(tmp_path, inputs_file, capsys):
    runs = [freeze_run(tmp_path, capsys, name, [row]) for name, row in zip(("r-qa", "r-u"), ROWS, strict=True)]
    exports = [pin(b1_export(tmp_path, capsys, [spec], inputs_file, f"b1-{i}")) for i, spec in enumerate(runs)]
    assert cli(tmp_path, runs, inputs_file, "--b1", exports[0]) == 2
    assert "no B1 export covers" in capsys.readouterr().err
    assert cli(tmp_path, runs, inputs_file, "--b1", exports[0], "--b1", exports[0]) == 2
    assert "appears in two B1 exports" in capsys.readouterr().err
    assert cli(tmp_path, runs[:1], inputs_file, "--b1", exports[1]) == 2
    assert "not among the --run pins" in capsys.readouterr().err
    assert cli(tmp_path, runs, inputs_file, "--b1", exports[0], "--b1", exports[1]) == 0
    assert sorted(p.name for p in (tmp_path / "out" / "B1").iterdir()) == ["b1-0", "b1-1"]


def test_b1_exports_of_different_judges_never_mix(tmp_path, inputs_file, monkeypatch, capsys):
    runs = [freeze_run(tmp_path, capsys, name, [row]) for name, row in zip(("r-qa", "r-u"), ROWS, strict=True)]
    first = pin(b1_export(tmp_path, capsys, runs[:1], inputs_file, "b1-0"))
    second = pin(b1_export(tmp_path, capsys, runs[1:], inputs_file, "b1-1", extra=("--max-tokens", "2048")))
    assert cli(tmp_path, runs, inputs_file, "--b1", first, "--b1", second) == 2
    assert "different judge" in capsys.readouterr().err


def test_a_partial_judge_run_is_refused(tmp_path, frozen, inputs_file, capsys):
    completion = b1_export(tmp_path, capsys, [frozen], inputs_file, extra=("--limit", "1"))
    assert cli(tmp_path, frozen, inputs_file, "--b1", pin(completion)) == 2
    assert "exactly one" in capsys.readouterr().err and not (tmp_path / "out").exists()


@pytest.mark.parametrize(("change", "message"), [
    (lambda m, r: m.update(complete=False), "not a complete"),
    (lambda m, r: m.update(export_format="b1_export/1"), "not a complete"),
    (lambda m, r: m.update(split="TEST"), "the judge ran on TEST"),
    (lambda m, r: m.update(judge_run_id="../out"), "unsafe judge run ID"),
    (lambda m, r: m["by_outcome"].update(VERDICT=1), "outcome counts"),
    (lambda m, r: m.update(operational_failures=1), "outcome counts"),
    (lambda m, r: r["verifier_outputs"].pop(), "records"),
    (lambda m, r: r["verifier_outputs"].__setitem__(1, r["verifier_outputs"][0]), "exactly one"),
    (lambda m, r: r["verifier_outputs"][0].update(verdict="ABSTAIN"), "disagree"),
    (lambda m, r: r["accounting"][0].update(outcome="INVALID_OUTPUT"), "disagree"),
    (lambda m, r: r["verifier_outputs"][0].update(candidate_cache_key="sha256:" + "0" * 64), "frozen candidate"),
])
def test_an_inconsistent_b1_export_is_refused(tmp_path, frozen, inputs_file, change, message, capsys):
    completion = b1_export(tmp_path, capsys, [frozen], inputs_file)
    rewrite(completion, change)
    assert cli(tmp_path, frozen, inputs_file, "--b1", pin(completion)) == 2
    assert message in capsys.readouterr().err and not (tmp_path / "out").exists()


def test_b1_files_are_pinned_by_hash(tmp_path, frozen, inputs_file, capsys):
    completion = b1_export(tmp_path, capsys, [frozen], inputs_file)
    assert cli(tmp_path, frozen, inputs_file, "--b1", str(completion)) == 2
    assert "PATH=SHA256" in capsys.readouterr().err
    assert cli(tmp_path, frozen, inputs_file, "--b1", f"{completion}=sha256:{'0' * 64}") == 2
    assert "pinned value" in capsys.readouterr().err
    outputs = completion.parent / "verifier_outputs.jsonl"
    outputs.write_bytes(outputs.read_bytes().replace("Phản hồi".encode(), b"Phan hoi"))
    assert cli(tmp_path, frozen, inputs_file, "--b1", pin(completion)) == 2
    assert "SHA-256 differs" in capsys.readouterr().err and not (tmp_path / "out").exists()


def test_a_mock_judge_never_stands_for_b1_on_real_candidates(tmp_path, frozen, inputs_file, capsys):
    completion = b1_export(tmp_path, capsys, [frozen], inputs_file)
    candidates, runs = load_runs([frozen])
    with pytest.raises(ValueError, match="mock judge"):
        load_b1([pin(completion)], candidates, [{**runs[0], "namespace": "official"}], split="DEV")
