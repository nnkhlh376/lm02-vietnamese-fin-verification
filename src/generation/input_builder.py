"""Fixture, pinned visible pilot (Issue #14) and pinned G2 DEV ingress."""

import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from stat import S_ISREG

from src.generation.contracts import (
    G2_DEV_SPLITS,
    G2_TEST_SPLITS,
    ROOT,
    canonical_json,
    json_hash,
    schema_validator,
    sha256,
    strict_json,
)
from src.generation.model_client import Message

PROMPT_VERSION = "gen_v1"
DATASET_VERSION = "fixture_qa_1"
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "qa_inputs_phase_a.jsonl"
PILOT_PROMPT_VERSION = "gen_pilot_v1"
PILOT_EXPERIMENT_PROMPT_VERSION = "gen_pilot_v2"
PILOT_PROMPT_SHA256 = {
    PILOT_PROMPT_VERSION: "sha256:f33a900fcd4df5a2f39f6b7b2026d258a39679d9d9e5408cc3ce24ae6efc6698",
    PILOT_EXPERIMENT_PROMPT_VERSION: "sha256:40e7d9b1d64631ba7aad717b70eee21c6894a49d5322e4822ccefea09cc01cda",
}
PILOT_PATH = ROOT / "data" / "inputs" / "qa_inputs.jsonl"
PILOT_REVISION = "01398f3184e7b3d9f5285b876ee4ceedb1034d96"
PILOT_VERSION = "pilot_pr52_01398f3184e7"
PILOT_SHA256 = "sha256:e70b6bafc8a9fa8fd945b0b0a29e003eeb46c7f8c252605bfc8456eb112d7a4a"
PILOT_TICKERS = ("CAP", "PVC", "FRT", "TDP", "SMC", "THT", "HAH", "PGN", "ADC", "VRE")
PILOT_STATEMENTS = ("income_statement", "balance_sheet")
PILOT_OPERATIONS = {"lookup": 4, "difference": 4, "growth": 4, "share_margin": 8}
PROMPT_DIR = ROOT / "src" / "generation" / "prompts"

G2_PROMPT_VERSION = "gen_v3"
# Kept apart from PILOT_PROMPT_SHA256: consumers use that mapping to recognize D3 runs.
G2_PROMPT_SHA256 = {
    G2_PROMPT_VERSION: "sha256:2a80e41654adaeddfdcad2ecd18a1def9f51b2b65b6bb338382fd7573b8e5255",
}
PROMPT_SHA256 = {**PILOT_PROMPT_SHA256, **G2_PROMPT_SHA256}
SPLIT_PATH = ROOT / "data" / "splits" / "g2_ticker_split.json"


@dataclass(frozen=True)
class G2Dataset:
    path: Path
    sha256: str | None  # None: not pinned yet, so the file is never opened
    assigned: int
    id_pattern: str

    @property
    def version(self):
        if self.sha256 is None:
            raise ValueError("the G2 TEST exports are not pinned")
        return f"g2_{self.path.stem.replace('_inputs', '')}_{self.sha256.removeprefix('sha256:')[:12]}"


G2_DATASETS = dict(zip(G2_DEV_SPLITS, (
    G2Dataset(ROOT / "data" / "inputs" / "g2" / "qa_inputs_dev.jsonl",
              "sha256:592416d9a736b9ef5a80ea160ca196d6ede65f4b36692fa393b055bc18470a03", 72, r"QA_G[0-9]{4}"),
    G2Dataset(ROOT / "data" / "inputs" / "g2" / "u_inputs_dev.jsonl",
              "sha256:964fe6613948a98a0c8eb4a9fc9d95ed47b37654a660168c0d03c0e8a36dadf6", 144, r"U_[CY][0-9]{4}"),
), strict=True))
# TEST is locked twice: the team has not published the SHA-256 of these files, and run_generation.G2_TEST_APPROVAL
# is None. Do not compute the digests here; copy them from the team's TEST decision in a reviewed commit.
G2_TEST_DATASETS = dict(zip(G2_TEST_SPLITS, (
    G2Dataset(ROOT / "data" / "inputs" / "g2" / "qa_inputs_test.jsonl", None, 96, r"QA_G[0-9]{4}"),
    G2Dataset(ROOT / "data" / "inputs" / "g2" / "u_inputs_test.jsonl", None, 192, r"U_[CY][0-9]{4}"),
), strict=True))


@dataclass(frozen=True)
class GeneratorInput:
    question_id: str
    input_hash: str
    messages: tuple[Message, ...]


@lru_cache
def _template(version):
    # Canonicalize Git checkout line endings; hash the UTF-8 bytes actually rendered.
    template = (PROMPT_DIR / f"{version}.txt").read_text(encoding="utf-8")
    expected = PROMPT_SHA256.get(version)
    if expected is not None and sha256(template.encode("utf-8")) != expected:
        kind = "pilot" if version in PILOT_PROMPT_SHA256 else "G2"
        raise ValueError(f"{kind} prompt SHA-256 differs from the registered {version} template")
    return template


def prompt_hash(version=PROMPT_VERSION):
    return sha256(_template(version).encode("utf-8"))


def _check_cells(table):
    cells = {(row["item_code"], row["year"]) for row in table["rows"]}
    if len(cells) != len(table["rows"]) or {year for _, year in cells} - set(table["years"]):
        raise ValueError("duplicate cells or a year outside the table")


def _visible(record, version):
    """What the model reads. G2 prompts omit the fields that reveal the question set.

    A question ID names QA or U. A U table with a year removed keeps the three-year table ID.
    The input hash still covers the full record.
    """
    if version not in G2_PROMPT_SHA256:
        return record
    table = {key: value for key, value in record["visible_context"].items() if key != "table_id"}
    return {"question_vi": record["question_vi"], "visible_context": table}


def _render(record, version):
    user = canonical_json(_visible(record, version)).decode("utf-8")
    return GeneratorInput(
        record["question_id"], json_hash(record), (Message("system", _template(version)), Message("user", user)),
    )


def build_input(record):
    error = next(schema_validator("fixture_qa_input").iter_errors(record), None)
    if error:
        raise ValueError("input violates the closed Phase A fixture schema")
    _check_cells(record["visible_context"])
    return _render(record, PROMPT_VERSION)


def _pilot_operation(question):
    if "chiếm" in question or "biên lợi nhuận" in question.lower():
        return "share_margin"
    if "so với" in question:
        return "growth" if "phần trăm" in question else "difference"
    return "lookup"


def _read_input(path):
    if path.resolve() != path:
        raise ValueError("input must be an unaliased repository file")
    status = path.stat()
    if not S_ISREG(status.st_mode) or status.st_nlink != 1:
        raise ValueError("input must be a regular, unaliased repository file")
    return path.read_bytes()


def load_pilot_inputs(*, prompt_version=PILOT_PROMPT_VERSION):
    """Validate the exact reviewed export before rendering or calling a backend."""
    if prompt_version not in PROMPT_SHA256:
        raise ValueError("unknown pilot prompt version")
    blob = _read_input(PILOT_PATH)
    if sha256(blob) != PILOT_SHA256:
        raise ValueError("pilot input SHA-256 differs from the approved PR #52 export")
    validator = schema_validator("pilot_qa_input")
    expected = {
        f"QA_P{index:04d}": (ticker, statement)
        for index, (ticker, statement) in enumerate(
            ((ticker, statement) for ticker in PILOT_TICKERS for statement in PILOT_STATEMENTS), 1
        )
    }
    records = {}
    operations = Counter()
    for number, line in enumerate(blob.decode("utf-8").splitlines(), 1):
        try:
            record = strict_json(line)
            if not validator.is_valid(record):
                raise ValueError
            qid, table = record["question_id"], record["visible_context"]
            ticker, statement = table["ticker"], table["statement"]
            if qid in records or expected.get(qid) != (ticker, statement):
                raise ValueError
            if table["table_id"] != f"{ticker}_{statement}_2023_2025":
                raise ValueError
            _check_cells(table)
            operations[_pilot_operation(record["question_vi"])] += 1
            records[qid] = record
        except (ValueError, RecursionError):
            raise ValueError(f"invalid approved pilot input on line {number}") from None
    if records.keys() != expected.keys() or operations != PILOT_OPERATIONS:
        raise ValueError("pilot roster or operation counts do not match the approved export")
    provenance = {
        "source_path": "data/inputs/qa_inputs.jsonl", "source_revision": PILOT_REVISION,
        "source_sha256": PILOT_SHA256, "split": "pilot", "verification_level": "SOURCE_A_ONLY",
        "scope": "UNKNOWN", "pdf_spot_check": "NOT_DONE",
        "company_tickers": list(PILOT_TICKERS), "operation_counts": dict(operations),
        "input_schema_sha256": json_hash(validator.schema),
    }
    return [_render(records[qid], prompt_version) for qid in expected], provenance


def validate_dev_membership(tickers, *, dev_tickers, test_tickers, company_split="DEV"):
    """Check split metadata in memory without opening either dataset."""
    dev, test = ({ticker.upper() for ticker in split} for split in (dev_tickers, test_tickers))
    if dev & test:
        raise ValueError("company split overlaps")
    if {ticker.upper() for ticker in tickers} - (dev if company_split == "DEV" else test):
        raise ValueError(f"a company is outside the approved {company_split} split")


def _load_split_map():
    data = strict_json(_read_input(SPLIT_PATH).decode("utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("version"), str) or any(
        not isinstance(data.get(name), list) or not data[name]
        or any(not isinstance(ticker, str) or not re.fullmatch(r"[A-Z0-9]+", ticker) for ticker in data[name])
        for name in ("DEV", "TEST")
    ):
        raise ValueError("company split must list uppercase DEV and TEST tickers")
    return data


def load_g2_dev_inputs(split, *, prompt_version=G2_PROMPT_VERSION):
    """Validate a pinned G2 DEV export and its company split before rendering or calling a backend."""
    dataset = G2_DATASETS.get(split)
    if dataset is None:
        raise ValueError("G2 generation accepts the pinned DEV question sets only")
    return _load_g2_inputs(split, dataset, "DEV", prompt_version)


def load_g2_test_inputs(split, *, prompt_version=G2_PROMPT_VERSION):
    """The TEST exports, with the checks of DEV. Refused before any file is opened until their digests are pinned.

    Callers must hold the recorded TEST approval (run_generation._require_g2_approval).
    """
    dataset = G2_TEST_DATASETS.get(split)
    if dataset is None or any(item.sha256 is None for item in G2_TEST_DATASETS.values()):
        raise ValueError("the G2 TEST exports are not pinned")
    return _load_g2_inputs(split, dataset, "TEST", prompt_version)


def _load_g2_inputs(split, dataset, company_split, prompt_version):
    if prompt_version not in G2_PROMPT_SHA256:
        raise ValueError(f"G2 {company_split} inputs require a registered G2 prompt")
    blob = _read_input(dataset.path)
    if sha256(blob) != dataset.sha256:
        hint = ""
        if sha256(blob.replace(b"\r\n", b"\n")) == dataset.sha256:
            hint = "; Git converted its line endings, so delete the file and check it out again"
        raise ValueError(f"{split} input SHA-256 differs from the reviewed export{hint}")
    validator = schema_validator("g2_qa_input")
    records = {}
    for number, line in enumerate(blob.decode("utf-8").splitlines(), 1):
        try:
            record = strict_json(line)
            if not validator.is_valid(record):
                raise ValueError
            qid, table = record["question_id"], record["visible_context"]
            if qid in records or not re.fullmatch(dataset.id_pattern, qid):
                raise ValueError
            if table["table_id"] != f"{table['ticker']}_{table['statement']}_2023_2025":
                raise ValueError
            _check_cells(table)
            records[qid] = record
        except (ValueError, RecursionError):
            raise ValueError(f"invalid {split} input on line {number}") from None
    if len(records) != dataset.assigned:
        raise ValueError(f"{split} must contain {dataset.assigned} questions")
    tickers = sorted({record["visible_context"]["ticker"] for record in records.values()})
    company = _load_split_map()
    validate_dev_membership(tickers, dev_tickers=company["DEV"], test_tickers=company["TEST"], company_split=company_split)
    provenance = {
        "source_path": f"data/inputs/g2/{dataset.path.name}", "source_sha256": dataset.sha256,
        "split": split, "company_split": company_split, "company_split_version": company["version"],
        # Same definition as the verifier runs: the hash of ticker -> split.
        "split_map_hash": json_hash({ticker: name for name in ("DEV", "TEST") for ticker in company[name]}),
        "company_tickers": tickers, "input_schema_sha256": json_hash(validator.schema),
    }
    return [_render(record, prompt_version) for record in records.values()], provenance


def load_fixture_inputs(*, split="fixture", with_source=False):
    if split != "fixture":
        raise ValueError("Phase A generation accepts the checked-in hypothetical fixture only")
    blob = _read_input(FIXTURE_PATH)
    records = []
    for number, line in enumerate(blob.decode("utf-8").splitlines(), 1):
        try:
            records.append(build_input(strict_json(line)))
        except (ValueError, RecursionError):
            raise ValueError(f"invalid hypothetical input on line {number}") from None
    if not records or len({item.question_id for item in records}) != len(records):
        raise ValueError("fixture is empty or repeats question IDs")
    if with_source:
        return records, {
            "split": "fixture", "source_path": str(FIXTURE_PATH.relative_to(ROOT)).replace("\\", "/"),
            "source_sha256": sha256(blob),
        }
    return records
