"""B1 LLM-as-a-Judge (Issue #23): judge view, prompt, strict parser and verifier record.

The judge sees only the Research V1.3 section 4.4 contract: the question, the visible
table context of the same input the generator answered, and the parsed candidate fields
(answer, unit, scale, evidence_refs, program). It does not see the generator's model ID,
prompt version, raw output or explanation, any gold or label data, or another verifier's
output. B1 does not reuse P1 or B2 logic: the verdict comes from the judge model only.

Every call goes through the shared ``ModelClient``. The model's reply is parsed strictly:
after removing surrounding whitespace and at most one Markdown code fence, the reply must
be exactly one JSON object with ``verdict``, ``reason_codes`` and ``explanation_vi``.
An invalid reply is kept with its parse status and never re-requested.

Reason codes are the FORMULA_POLICY section 6 codes a judge can assign from the visible
table, combined by its section 7 order (REJECT > ABSTAIN > ACCEPT): a REJECT lists at least
one REJECT code and may also list ABSTAIN codes; an ABSTAIN lists only ABSTAIN codes; an
ACCEPT lists none. Codes defined by P1/B2 program mechanics (CALC_ERROR, NO_PROGRAM,
PROGRAM_NOT_GROUNDED) are not offered, so B1 stays an independent judge. ``scores`` is
empty. Every assigned candidate gets one verifier_output/1.1 record (D-09): a reply that did not
parse, or a call that got no reply, is recorded as ABSTAIN with only VERIFIER_OUTPUT_INVALID, an
operational code the judge itself may never return.
"""

from __future__ import annotations

import json
import re

from src.generation.contracts import (
    CACHE_CANDIDATE_VERSIONS,
    ROOT,
    canonical_json,
    json_hash,
    read_candidate,
    read_verifier_output,
    schema_validator,
    sha256,
    strict_json,
    utc_now,
)
from src.generation.model_client import Message
from src.verifiers.calculation import _find_gold_key

VERIFIER_ID = "B1"
OUTPUT_VERSION = "verifier_output/1.1"
OPERATIONAL_CODE = "VERIFIER_OUTPUT_INVALID"
NO_REPLY = "NO_REPLY"
PROMPT_VERSION = "b1_judge_vi_v1"
PROMPT_PATH = ROOT / "src" / "verifiers" / "prompts" / f"{PROMPT_VERSION}.txt"
VERDICTS = ("ACCEPT", "REJECT", "ABSTAIN")
REJECT_CODES = (
    "EVIDENCE_NOT_FOUND", "WRONG_OPERAND_ITEM", "WRONG_PERIOD", "WRONG_SCOPE", "WRONG_FORMULA_OPERATION",
    "WRONG_FORMULA_DENOMINATOR", "WRONG_FORMULA_ORDER", "CALC_MISMATCH", "WRONG_UNIT_SCALE", "WRONG_UNIT_TYPE",
    "NO_ANSWER",
)
ABSTAIN_CODES = (
    "MISSING_EVIDENCE", "METADATA_UNKNOWN", "SPEC_UNKNOWN", "OUT_OF_SCOPE_OPERATION", "UNDEFINED_BASE_ZERO",
)
REPLY_FIELDS = {"verdict", "reason_codes", "explanation_vi"}
CHECK_NAMES = ("question_spec", "evidence", "period", "scope", "formula", "calculation", "unit")
LLM_CONFIG_FIELDS = tuple(schema_validator("verifier_output").schema["$defs"]["llm_config"]["properties"])
RUNTIME_FIELDS = tuple(schema_validator("verifier_output").schema["$defs"]["runtime"]["properties"])
FENCE = re.compile(r"\A```(?:json)?[ \t]*\n(?P<body>.*)\n```\Z", re.DOTALL)


class JudgeInputError(ValueError):
    """The candidate and the visible input cannot be shown to the judge."""


def prompt_text():
    # Normalize checkout line endings; the hash covers the exact text sent.
    return PROMPT_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")


def prompt_hash():
    return sha256(prompt_text().encode("utf-8"))


def judge_view(candidate, input_record):
    """The section 4.4 view of one admitted candidate/1.0 or 1.1 record and its visible input."""
    read_candidate(candidate)
    if candidate.get("schema_version") not in CACHE_CANDIDATE_VERSIONS:
        raise JudgeInputError("B1 requires a candidate/1.1 or candidate/1.0 cache identity")
    if not isinstance(input_record, dict) or not {"question_id", "question_vi", "visible_context"} <= input_record.keys():
        raise JudgeInputError("visible input must have question_id, question_vi and visible_context")
    leak = _find_gold_key(input_record)
    if leak:
        raise JudgeInputError(f"visible input carries a gold field at {leak}")
    if input_record["question_id"] != candidate["question_id"] or json_hash(input_record) != candidate["input_hash"]:
        raise JudgeInputError("visible input is not the input this candidate answered")
    return {
        "question_vi": input_record["question_vi"],
        "visible_context": input_record["visible_context"],
        "candidate": {
            "answer": candidate["parsed_answer"],
            "unit": candidate["claimed_unit"],
            "scale": candidate["claimed_scale"],
            "evidence_refs": candidate["evidence_refs"],
            "program": candidate["program"],
        },
    }


def build_messages(view):
    return (Message("system", prompt_text()), Message("user", canonical_json(view).decode("utf-8")))


def parse_judgment(text, *, finish_reason=None):
    """Classify and parse a judge reply. Normalization is syntactic only."""
    result = {"parse_status": "OK", "parse_error": None, "verdict": None, "reason_codes": None,
              "explanation_vi": None}
    if finish_reason == "length":
        return {**result, "parse_status": "TRUNCATED", "parse_error": "OUTPUT_LIMIT"}
    body = text.strip()
    if not body:
        return {**result, "parse_status": "EMPTY", "parse_error": "EMPTY"}
    fenced = FENCE.match(body)
    if fenced:
        body = fenced.group("body").strip()
    try:
        reply = strict_json(body)
    except (ValueError, RecursionError):
        return {**result, "parse_status": "PARSE_ERROR", "parse_error": "JSON_SYNTAX"}
    if not isinstance(reply, dict):
        return {**result, "parse_status": "PARSE_ERROR", "parse_error": "NOT_AN_OBJECT"}
    problem = _reply_problem(reply)
    if problem:
        return {**result, "parse_status": "SCHEMA_INVALID", "parse_error": problem}
    return {**result, "verdict": reply["verdict"], "reason_codes": list(reply["reason_codes"]),
            "explanation_vi": reply["explanation_vi"]}


def _reply_problem(reply):
    if set(reply) != REPLY_FIELDS:
        return "FIELDS"
    verdict, codes, explanation = reply["verdict"], reply["reason_codes"], reply["explanation_vi"]
    if verdict not in VERDICTS:
        return "VERDICT"
    if not isinstance(codes, list) or not all(isinstance(code, str) for code in codes) or len(set(codes)) != len(codes):
        return "REASON_CODES"
    if not isinstance(explanation, str):
        return "EXPLANATION"
    if set(codes) - set(REJECT_CODES) - set(ABSTAIN_CODES):
        return "REASON_CODE_VOCABULARY"
    rejecting = bool(set(codes) & set(REJECT_CODES))
    implied = "REJECT" if rejecting else "ABSTAIN" if codes else "ACCEPT"
    if verdict != implied:
        return "VERDICT_REASON_MISMATCH"
    return None


def llm_config(config_record):
    """The verifier_output llm_config subset of a client config record."""
    return {name: config_record[name] for name in LLM_CONFIG_FIELDS if name in config_record}


def runtime_record(runtime):
    return {name: runtime.get(name) for name in RUNTIME_FIELDS}


def no_reply_judgment(failure, reason):
    """A judgment for a candidate whose calls all ended without a reply; ``reason`` says why."""
    return {**{key: failure[key] for key in ("candidate_id", "question_id", "candidate_cache_key")},
            "raw_output": "", "thinking_text": None, "runtime": runtime_record({}), "parse_status": NO_REPLY,
            "parse_error": reason, "verdict": None, "reason_codes": None, "explanation_vi": None}


def to_verifier_output(candidate, judgment, run, *, created_at=None):
    """verifier_output/1.1 record for any judgment, parsed or not.

    ``run`` carries verifier_version, model_id, model_digest, prompt_version, prompt_hash and
    config (the llm_config subset). Without a usable verdict the record is ABSTAIN with only
    VERIFIER_OUTPUT_INVALID, and the trace keeps the parser's or the transport's reason.
    """
    usable = judgment["parse_status"] == "OK"
    if (judgment["candidate_id"], judgment["question_id"], judgment["candidate_cache_key"]) != (
        candidate["candidate_id"], candidate["question_id"], candidate["cache_key"]
    ):
        raise ValueError("judgment does not belong to this candidate")
    record = {
        "schema_version": OUTPUT_VERSION,
        "verifier_id": VERIFIER_ID,
        "verifier_version": run["verifier_version"],
        "candidate_id": candidate["candidate_id"],
        "question_id": candidate["question_id"],
        "candidate_cache_key": candidate["cache_key"],
        "verdict": judgment["verdict"] if usable else "ABSTAIN",
        "reason_codes": judgment["reason_codes"] if usable else [OPERATIONAL_CODE],
        "check_results": dict.fromkeys(CHECK_NAMES, "NOT_APPLICABLE"),
        "scores": [],
        "llm": {
            "model_id": run["model_id"],
            "model_digest": run["model_digest"],
            "prompt_version": run["prompt_version"],
            "prompt_hash": run["prompt_hash"],
            "config": run["config"],
            "raw_output": judgment["raw_output"],
            "thinking_text": judgment["thinking_text"],
            "parse_status": judgment["parse_status"],
            "runtime": judgment["runtime"],
        },
        "trace": [{"step": "judge_explanation", "detail": judgment["explanation_vi"]} if usable
                  else {"step": "operational_failure", "detail": judgment["parse_error"]}],
        "created_at": created_at or utc_now(),
    }
    json.dumps(record, allow_nan=False)
    return read_verifier_output(record, candidate)
