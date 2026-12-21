"""Issue #14 fixture and pinned visible pilot ingress."""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from stat import S_ISREG

from src.generation.contracts import (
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


@dataclass(frozen=True)
class GeneratorInput:
    question_id: str
    input_hash: str
    messages: tuple[Message, ...]


@lru_cache
def _template(version):
    # Canonicalize Git checkout line endings; hash the UTF-8 bytes actually rendered.
    template = (PROMPT_DIR / f"{version}.txt").read_text(encoding="utf-8")
    expected = PILOT_PROMPT_SHA256.get(version)
    if expected is not None and sha256(template.encode("utf-8")) != expected:
        raise ValueError(f"pilot prompt SHA-256 differs from the registered {version} template")
    return template


def prompt_hash(version=PROMPT_VERSION):
    return sha256(_template(version).encode("utf-8"))


def _check_cells(table):
    cells = {(row["item_code"], row["year"]) for row in table["rows"]}
    if len(cells) != len(table["rows"]) or {year for _, year in cells} - set(table["years"]):
        raise ValueError("duplicate cells or a year outside the table")


def _render(record, version):
    return GeneratorInput(
        record["question_id"], json_hash(record),
        (Message("system", _template(version)), Message("user", canonical_json(record).decode("utf-8"))),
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
    if prompt_version not in PILOT_PROMPT_SHA256:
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


def validate_dev_membership(tickers, *, dev_tickers, test_tickers):
    """Check split metadata in memory without opening either dataset."""
    dev, test = ({ticker.upper() for ticker in split} for split in (dev_tickers, test_tickers))
    if dev & test:
        raise ValueError("company split overlaps")
    if {ticker.upper() for ticker in tickers} - dev:
        raise ValueError("a company is outside the approved DEV split")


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
