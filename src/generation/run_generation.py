"""Metadata inspection, preflight, generation and cache verification for the D3 pilot and G2 DEV."""

import argparse
import csv
import json
import os
import platform
import re
import subprocess
import sys
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from jsonschema import ValidationError

from src.generation.cache import (
    COMMON_FIELDS,
    NAMESPACES,
    RunCache,
    candidate_key,
    load_frozen_run,
    run_path,
)
from src.generation.contracts import (
    PINNED_SOURCES,
    PINNED_SPLITS,
    ROOT,
    json_hash,
    schema_validator,
    sha256,
    strict_json,
    utc_now,
)
from src.generation.input_builder import (
    DATASET_VERSION,
    G2_DATASETS,
    G2_PROMPT_SHA256,
    G2_PROMPT_VERSION,
    G2_TEST_DATASETS,
    PILOT_EXPERIMENT_PROMPT_VERSION,
    PILOT_PROMPT_VERSION,
    PILOT_VERSION,
    PROMPT_SHA256,
    PROMPT_VERSION,
    load_fixture_inputs,
    load_g2_dev_inputs,
    load_g2_test_inputs,
    load_pilot_inputs,
    prompt_hash,
)
from src.generation.mock_client import MockModelClient
from src.generation.model_client import ModelCallError
from src.generation.ollama_client import (
    BATCH_CONFIG,
    EXPECTED_VERSION,
    MODEL_DIGESTS,
    MODEL_TAGS,
    RUNTIME_FIELDS,
    OllamaCallError,
    OllamaClient,
)
from src.generation.parse_output import PARSER_VERSION, parse_output

CACHE_ROOT = ROOT / "data" / "cache" / "candidates"
OFFICIAL_PILOT_ENABLED = True
V2_ROSTER_CONTEXT = 24576
V2_QWEN_GATE_QUESTION = "QA_P0016"
MIN_OUTPUT_HEADROOM = 256
# Sent with every G2 request. Without it Ollama picks 512 or 1024 from the free VRAM it reads at each model load,
# and the same prompt can then give different text (docs/G2_DEV_GENERATION.md §4). D3 ran with the automatic choice.
G2_NUM_BATCH = 512
LOCKED_REGISTRY_VERSION = "official_run_registry/2"
G2_REGISTRY_VERSION = "official_run_registry/3"
# The team's decision of 30 December 2026. None blocks every real-model G2 command. The digests are written out
# rather than derived, so a changed prompt or input invalidates the approval. Change this only in a reviewed commit.
# "max_budget_exceptions" ({split: count per preflight}) turns on the bounded output-budget rule of
# docs/PREFLIGHT_OUTPUT_BUDGET.md. Without it, one truncated output fails a preflight, as for D3.
# The reference is the revision of 1 January 2027 that pins num_batch=512. It keeps decisions 1-4 and 6 of the first
# approval comment and decision 5 as revised on 30 December 2026.
G2_DEV_APPROVAL = {
    "d05_approval_ref": "https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/85#issuecomment-8273069577",
    "custodian": "Linh",
    "min_parsed_ok": 324,  # of 432; docs/G2_DEV_GENERATION.md §1 adds a manual floor of 108/144 for QA
    "max_budget_exceptions": {"g2-dev-qa": 3, "g2-dev-u": 7},  # 5% of 72 and 144, rounded down
    "prompt_hash": "sha256:2a80e41654adaeddfdcad2ecd18a1def9f51b2b65b6bb338382fd7573b8e5255",
    "source_sha256": {
        "g2-dev-qa": "sha256:592416d9a736b9ef5a80ea160ca196d6ede65f4b36692fa393b055bc18470a03",
        "g2-dev-u": "sha256:964fe6613948a98a0c8eb4a9fc9d95ed47b37654a660168c0d03c0e8a36dadf6",
    },
}
# TEST generation needs a separate team decision after the method is frozen. While this is None, no command opens a
# TEST file, not even with the mock model. The decision fills the same fields as above, for the two TEST splits, and
# the SHA-256 in input_builder.G2_TEST_DATASETS. docs/G2_DEV_GENERATION.md §7 lists what the team still has to set.
G2_TEST_APPROVAL = None
MANIFEST_SHA256 = re.compile(r"sha256:[0-9a-f]{64}")
MOCK_MODEL = "mock-phase-a"
MOCK_RULES = (
    (
        '"question_id":"F01"',
        ('{"answer":450,"unit":"VND","scale":"billion",'
         '"evidence":[{"item_code":"is_doanh_so_thuan","year":2023}],'
         '"expression":"[is_doanh_so_thuan|2023]","explanation_vi":"Giá trị năm 2023."}'),
    ),
    ('"question_id":"F02"', 'không phải JSON'),
    ('"question_id":"F03"', '{"answer":"25"}'),
)


def _mock_config(client, num_ctx, num_batch):
    return {
        **client.config_record(), "think": False, "num_ctx": num_ctx, "format_mode": "prompt_json",
        **({} if num_batch is None else {"num_batch": num_batch}),
        "format_schema_hash": None, "quantization": None, "top_k": None, "min_p": None,
        "model_top_p": None, "keep_alive": "0", "retry_limit": 0, "retry_delay_seconds": None,
        "timeout_seconds": None,
    }


def _configure(model, format_mode, *, num_ctx, max_tokens, pilot, num_batch=None):
    initial = replace(BATCH_CONFIG, max_tokens=max_tokens)
    if num_ctx <= max_tokens:
        raise ValueError("context must exceed the output token limit")
    if model == MOCK_MODEL:
        client = MockModelClient(model, rules=MOCK_RULES, default="", default_config=initial)
        digest = json_hash({"rules": MOCK_RULES, "default": ""})
        return client, {"name": "mock", "version": "phase_a/1"}, digest, _mock_config(client, num_ctx, num_batch), None
    client = OllamaClient(model, default_config=initial, num_ctx=num_ctx, format_mode=format_mode,
                          num_batch=num_batch)
    backend, digest, show = client.describe()
    config = client.config_record(model_details=show)
    if backend["version"] != EXPECTED_VERSION:
        raise ModelCallError(f"expected Ollama {EXPECTED_VERSION}, found {backend['version']}")
    if config["quantization"] != "Q4_K_M":
        raise ModelCallError("installed model does not advertise Q4_K_M")
    if pilot and digest != MODEL_DIGESTS[model]:
        raise ModelCallError("installed model digest differs from the reviewed pilot model")
    values = (show.get("thinking") or {}).get("values", [])
    if not any(value is False for value in values):
        raise ModelCallError("installed model does not advertise think=false; review preflight settings")
    return client, backend, digest, config, {
        "advertised_parameters": show.get("parameters"),
        "template_sha256": json_hash(show.get("template")),
    }


def _hardware():
    fields = ("name", "driver_version", "memory.total")
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=" + ",".join(fields), "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=15, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        raise ModelCallError("could not capture NVIDIA GPU and driver metadata") from None
    try:
        gpus = [
            {"name": name.strip(), "driver_version": driver.strip(), "memory_mib": int(memory)}
            for name, driver, memory in csv.reader(result.stdout.splitlines())
        ]
    except ValueError:
        raise ModelCallError("invalid NVIDIA GPU and driver metadata") from None
    if not gpus:
        raise ModelCallError("no NVIDIA GPUs reported")
    return gpus


def _is_g2(split):
    return split in G2_DATASETS or split in G2_TEST_DATASETS


def _phase(split):
    return "TEST" if split in G2_TEST_DATASETS else "DEV"


def _g2_datasets(phase):
    return G2_TEST_DATASETS if phase == "TEST" else G2_DATASETS


def _g2_loader(phase):
    return load_g2_test_inputs if phase == "TEST" else load_g2_dev_inputs


def _dataset(split, prompt_version=None):
    if split == "pilot":
        prompt_version = prompt_version or PILOT_PROMPT_VERSION
        inputs, source = load_pilot_inputs(prompt_version=prompt_version)
        return inputs, source, PILOT_VERSION, prompt_version
    if _is_g2(split):
        prompt_version = prompt_version or G2_PROMPT_VERSION
        if _phase(split) == "TEST":
            _require_g2_approval("TEST")  # also for render, validate-inputs and the mock model
        inputs, source = _g2_loader(_phase(split))(split, prompt_version=prompt_version)
        return inputs, source, _g2_datasets(_phase(split))[split].version, prompt_version
    if prompt_version is not None:
        raise ValueError("prompt selection requires a pinned split")
    inputs, source = load_fixture_inputs(split=split, with_source=True)
    return inputs, source, DATASET_VERSION, PROMPT_VERSION


def _assignment(item):
    return {
        "question_id": item.question_id, "input_hash": item.input_hash,
        "messages_hash": json_hash([asdict(message) for message in item.messages]),
    }


def _contracts(*, g2):
    return {
        "parser_version": PARSER_VERSION,
        "candidate_schema_sha256": json_hash(schema_validator("candidate", "1.1" if g2 else None).schema),
        "generator_output_schema_sha256": json_hash(schema_validator("generator_output").schema),
        "verifier_output_schema_sha256": json_hash(schema_validator("verifier_output").schema),
    }


def _input_tokens(runtime):
    # Ollama 0.40.22 includes cache hits in this total and reports those hits separately.
    return runtime["prompt_eval_count"]


def _has_cell_reference(program):
    return program is not None and ("ref" in program or any(_has_cell_reference(arg) for arg in program.get("args", [])))


def _answer_form(record):
    if record["parse_status"] != "OK":
        return "unparsed"
    if record["parsed_answer"] is not None:
        return "numeric_answer"
    if (record["claimed_unit"] == "UNKNOWN" and record["claimed_scale"] is None
            and record["program"] is None and not record["evidence_refs"]):
        return "structured_abstention"
    return "other_null_answer"


def _health(record, *, fresh):
    runtime = record["runtime"]
    config = record["config"]
    tokens = _input_tokens(runtime)
    if not tokens:
        return "missing_prompt_token_count"
    if fresh and runtime["prompt_eval_cached_count"]:
        return "preflight_used_cached_prefix"
    context = runtime["context_length"]
    if context is not None and context < config["num_ctx"]:
        return "active_context_shorter_than_requested"
    if record["input_source"] in PINNED_SOURCES and context != config["num_ctx"]:
        return "effective_context_unconfirmed"
    if (record["thinking_text"] or "").strip() or "<think>" in record["raw_output"].lower():
        return "unexpected_thinking_output"
    if not runtime["size"] or runtime["size_vram"] != runtime["size"]:
        return "gpu_placement_unconfirmed"
    if tokens >= config["num_ctx"] - config["max_tokens"]:
        return "input_budget_exceeded"
    if runtime["done_reason"] == "length":
        return "output_truncated"
    if runtime["done_reason"] != "stop" or not runtime["eval_count"] or runtime["eval_count"] > config["max_tokens"]:
        return "output_token_budget_unconfirmed"
    return None


def _budget_exception(record):
    """The model used its output budget up or finished with less than the required headroom."""
    return record["config"]["max_tokens"] - record["runtime"]["eval_count"] < MIN_OUTPUT_HEADROOM


def _natural_truncation(record):
    """The model spent the whole output budget; a shorter cut points to the context or the server instead."""
    runtime = record["runtime"]
    return runtime["done_reason"] == "length" and runtime["eval_count"] == record["config"]["max_tokens"]


def _budget_limit(approval, split):
    """Approved budget exceptions per preflight of one split, or None for the strict rule."""
    limits = approval.get("max_budget_exceptions")
    if limits is None:
        return None
    datasets = _g2_datasets(_phase(split))
    if not isinstance(limits, dict) or limits.keys() != datasets.keys() or any(
        type(limit) is not int or not 0 <= limit < datasets[name].assigned for name, limit in limits.items()
    ):
        raise ValueError(f"max_budget_exceptions requires one count below the roster size for each G2 {_phase(split)} split")
    return limits[split]


def _comparable_host(host, *, g2):
    """Ollama 0.40.22 reorders advertised parameters between server starts, so G2 compares names and values."""
    if not g2:
        return host  # The frozen D3 runs keep their original comparison.
    runtime = host["model_runtime"]
    lines = sorted(" ".join(line.split()) for line in (runtime["advertised_parameters"] or "").splitlines())
    return {**host, "model_runtime": {**runtime, "advertised_parameters": lines}}


def _require_g2_approval(phase):
    approval = G2_TEST_APPROVAL if phase == "TEST" else G2_DEV_APPROVAL
    if approval is None:
        raise ValueError(f"G2 {phase} generation is blocked until the team approval is recorded in G2_{phase}_APPROVAL")
    if (approval["prompt_hash"] != prompt_hash(G2_PROMPT_VERSION)
            or approval["source_sha256"] != {split: item.sha256 for split, item in _g2_datasets(phase).items()}):
        raise ValueError(f"the recorded G2 {phase} approval covers a different prompt or dataset")
    return approval


def _require_preflight(root, args, identity, assignments, dataset, contracts, host):
    pilot = args.split == "pilot"
    namespace = "preflight" if pilot else "fixture"
    path = run_path(root, namespace, identity["dataset_version"], args.preflight_run_id)
    manifest, digest, records = load_frozen_run(path, expected_manifest_hash=args.preflight_manifest_hash)
    config_fields = set(COMMON_FIELDS) - {"run_id"}
    covered = {r["question_id"]: _input_tokens(r["runtime"]) for r in records}
    prior_assignments = {item["question_id"]: item for item in manifest["assigned_inputs"]}
    if (
        manifest["mode"] != "preflight" or manifest["namespace"] != namespace or manifest["stop_reason"]
        or any(manifest["identity"][key] != identity[key] for key in config_fields)
        or any(item != prior_assignments.get(item["question_id"]) or item["question_id"] not in covered
               for item in assignments)
        or manifest.get("dataset") != dataset or manifest.get("contracts") != contracts
        or any(_health(record, fresh=True) for record in records)
        or (pilot and (
            manifest["host"] != host or manifest["preflight_checks"] != {
                "no_truncation": True, "deterministic_repeat": True,
            }
        ))
    ):
        raise ValueError("preflight did not cover the same dataset, messages, model and configuration")
    return digest, covered


def _require_v2_roster_gate(root, probe, assignments, dataset, contracts):
    probe_id, expected_hash = probe
    path = run_path(root, "preflight", PILOT_VERSION, probe_id)
    manifest, digest, rows = load_frozen_run(path, expected_manifest_hash=expected_hash)
    identity = manifest["identity"]
    config = identity["config"]
    expected = [item for item in assignments if item["question_id"] == V2_QWEN_GATE_QUESTION]
    if (
        manifest["mode"] != "preflight" or manifest["namespace"] != "preflight" or manifest["stop_reason"]
        or manifest["assigned_inputs"] != expected or manifest.get("dataset") != dataset
        or manifest.get("contracts") != contracts or identity["model_id"] != MODEL_TAGS[0]
        or identity["model_digest"] != MODEL_DIGESTS[MODEL_TAGS[0]]
        or identity["backend"] != {"name": "ollama", "version": EXPECTED_VERSION}
        or identity["prompt_version"] != PILOT_EXPERIMENT_PROMPT_VERSION
        or identity["prompt_hash"] != prompt_hash(PILOT_EXPERIMENT_PROMPT_VERSION)
        or config["format_mode"] != "prompt_json" or config["num_ctx"] != V2_ROSTER_CONTEXT
        or config["max_tokens"] != BATCH_CONFIG.max_tokens or config["temperature"] != BATCH_CONFIG.temperature
        or config["seed"] != BATCH_CONFIG.seed or config["think"] is not False
        or config["truncate"] is not False or config["shift"] is not False
        or manifest["preflight_checks"] != {"no_truncation": True, "deterministic_repeat": True}
        or len(rows) != 1 or rows[0]["parse_status"] != "OK" or not _has_cell_reference(rows[0]["program"])
        or _health(rows[0], fresh=True) or config["max_tokens"] - rows[0]["runtime"]["eval_count"] < MIN_OUTPUT_HEADROOM
    ):
        raise ValueError(f"v2 full-roster preflight requires a passing Qwen {V2_QWEN_GATE_QUESTION} syntax probe")
    return {"qwen_probe_run_id": probe_id,
            "qwen_probe_manifest_hash": digest, "qwen_probe_question_id": V2_QWEN_GATE_QUESTION}


def _generate_record(client, item, identity, *, fresh, split):
    started = utc_now()
    response = client.generate(item.messages)
    runtime = {field: response.extra.get("runtime", {}).get(field) for field in RUNTIME_FIELDS}
    runtime.update(latency_ms=response.latency_ms, done_reason=response.finish_reason)
    if client.provider == "ollama":
        try:
            runtime["size_vram"], runtime["size"], runtime["context_length"] = client.placement()
        except (ModelCallError, ValueError, AttributeError, TypeError):
            pass  # Keep the completed model response even when GPU telemetry is unavailable.
    attempts = response.extra.get("attempts") or [{
        "attempt": 1, "started_at": started, "latency_ms": response.latency_ms,
        "outcome": "response", "error_class": None, "http_status": None, "error_body_base64": None,
    }]
    tokens = _input_tokens(runtime)
    config = identity["config"]
    record = {
        **identity, "schema_version": "candidate/1.1" if "num_batch" in config else "candidate/1.0", "question_id": item.question_id,
        "input_hash": item.input_hash, "candidate_kind": "mock" if client.provider == "mock" else "natural",
        "input_source": "qa_inputs" if _is_g2(split) else split, "raw_output": response.text, "thinking_text": response.extra.get("thinking_text"),
        "created_at": utc_now(), "parser_version": PARSER_VERSION, "request_attempts": len(attempts),
        "attempts": attempts, "runtime": runtime,
        **parse_output(
            response.text, finish_reason=response.finish_reason,
            input_truncated=tokens is not None and tokens >= config["num_ctx"] - config["max_tokens"],
            strict=config["format_mode"] == "schema",
        ),
    }
    record["candidate_id"] = record["cache_key"] = candidate_key(record)
    stop = _health(record, fresh=fresh) if client.provider == "ollama" else None
    return record, attempts, stop


def _repeat_check(client, item, first, identity, *, split):
    client.unload()
    try:
        repeat, _, health = _generate_record(client, item, identity, fresh=True, split=split)
    except OllamaCallError as error:
        return {"check": "deterministic_repeat", "passed": False, "attempts": error.attempts}
    passed = (
        health is None and repeat["parse_status"] == "OK"
        and repeat["raw_output"] == first["raw_output"]
        and _input_tokens(repeat["runtime"]) == _input_tokens(first["runtime"])
    )
    return {
        "check": "deterministic_repeat", "passed": passed, "question_id": item.question_id,
        "first_output_sha256": sha256(first["raw_output"].encode("utf-8")), "repeat": repeat,
    }


def _run(args, root):
    preflight = args.command == "preflight"
    pinned = args.split in PINNED_SPLITS
    g2 = _is_g2(args.split)
    real = args.model != MOCK_MODEL
    scan = preflight and args.context_scan
    question_id = args.question_id if preflight else None
    v2_roster = args.v2_roster if preflight else None
    official = real and pinned and not preflight
    if scan and (not pinned or args.limit is not None or question_id or args.format_mode != "prompt_json"):
        raise ValueError("context scan requires the entire pinned roster in prompt-JSON mode")
    if question_id and (args.split != "pilot" or args.limit is not None):
        raise ValueError("question selection requires pilot preflight without a limit")
    if args.prompt_version == PILOT_EXPERIMENT_PROMPT_VERSION and not (question_id or v2_roster or official):
        raise ValueError("gen_pilot_v2 requires a single-question pilot preflight or a verified full-roster gate")
    if args.split == "pilot" and args.prompt_version in G2_PROMPT_SHA256 and not question_id:
        raise ValueError("a G2 prompt on the pilot is limited to a single-question preflight")
    if v2_roster and (
        not scan or args.prompt_version != PILOT_EXPERIMENT_PROMPT_VERSION
        or args.num_ctx != V2_ROSTER_CONTEXT or args.max_tokens != BATCH_CONFIG.max_tokens
    ):
        raise ValueError("v2 full-roster mode requires a gen_pilot_v2 context scan at 24576/1024")
    if real and not preflight and not args.preflight_run_id:
        raise ValueError("real generation requires a matching prompt-JSON preflight")
    if official and (args.limit is not None or not args.preflight_manifest_hash):
        raise ValueError("official generation requires every assignment and a trusted preflight SHA-256")
    if official and not g2 and not OFFICIAL_PILOT_ENABLED:
        raise ValueError("official pilot generation is blocked pending preflight verification and team approval")
    if not official and not preflight and any((args.registry, args.expected_registry_hash, args.d05_approval_ref)):
        raise ValueError("official admission options require a real pilot or G2 run")
    budget_limit = None
    if g2 and real:
        budget_limit = _budget_limit(_require_g2_approval(_phase(args.split)), args.split)
        if preflight and not scan:
            raise ValueError(f"G2 {_phase(args.split)} preflight requires the full-roster context scan")
        if (args.num_ctx, args.max_tokens) != (V2_ROSTER_CONTEXT, BATCH_CONFIG.max_tokens):
            raise ValueError(f"G2 {_phase(args.split)} generation requires the approved 24576/1024 context and output budget")
    inputs, dataset, dataset_version, prompt_version = _dataset(args.split, args.prompt_version)
    if question_id:
        inputs = [item for item in inputs if item.question_id == question_id]
        if not inputs:
            raise ValueError("question ID is outside the approved pilot roster")
    if pinned and preflight and args.limit is not None:
        inputs = sorted(inputs, key=lambda item: -len(item.messages[-1].content.encode("utf-8")))
    inputs = inputs[:args.limit]
    assignments = [_assignment(item) for item in inputs]
    contracts = _contracts(g2=g2)
    roster_gate = _require_v2_roster_gate(root, v2_roster, assignments, dataset, contracts) if v2_roster else None
    admission = locked_preflight = None
    if official:
        admission, locked_preflight = _admit_official_run(root, args, dataset, assignments, contracts)
    client, backend, digest, config, model_runtime = _configure(
        args.model, args.format_mode, num_ctx=args.num_ctx, max_tokens=args.max_tokens, pilot=pinned,
        num_batch=G2_NUM_BATCH if g2 else None,
    )
    identity = {
        "dataset_version": dataset_version, "model_id": args.model, "model_digest": digest,
        "backend": backend, "prompt_version": prompt_version, "prompt_hash": prompt_hash(prompt_version),
        "config": config, "run_id": args.run_id,
    }
    namespace = "official" if official else ("preflight" if real and pinned else "fixture" if real else "mock")
    path = run_path(root, namespace, dataset_version, args.run_id)
    if path.exists():
        raise FileExistsError("run ID already exists")
    host = {
        "platform": platform.platform(), "python": platform.python_version(),
        "gpus": _hardware() if real and pinned else [],
        "model_runtime": model_runtime,
        "client_ollama_environment": {
            name: os.environ.get(name) for name in (
                "OLLAMA_CONTEXT_LENGTH", "OLLAMA_MAX_LOADED_MODELS", "OLLAMA_NUM_PARALLEL",
                "OLLAMA_FLASH_ATTENTION", "OLLAMA_KV_CACHE_TYPE",
            )
        },
    }
    prior, expected_tokens = (None, {})
    if official:
        preflight_manifest, prior, rows = locked_preflight
        if (any(identity[key] != preflight_manifest["identity"][key] for key in COMMON_FIELDS if key != "run_id")
                or _comparable_host(host, g2=g2) != _comparable_host(preflight_manifest["host"], g2=g2)):
            raise ValueError("live official model, configuration or host differs from the locked preflight")
        expected_tokens = {row["question_id"]: _input_tokens(row["runtime"]) for row in rows}
    elif real and not preflight:
        prior, expected_tokens = _require_preflight(root, args, identity, assignments, dataset, contracts, host)
    cache = RunCache(
        root, namespace, identity, assignments, mode=args.command, preflight_manifest_hash=prior,
        host=host, dataset=dataset, contracts=contracts, full_roster_gate=roster_gate, official_admission=admission,
    )
    stop = None
    scan_failure = None
    checks = []
    repeat_basis = None
    fresh = preflight or pinned
    try:
        if real:
            client.unload()
        if pinned and preflight:
            guard = client.probe_context_guard()
            checks.append(guard)
            if not guard["passed"]:
                error_class = guard["attempts"][-1]["error_class"]
                stop = "out_of_memory" if error_class == "OutOfMemory" else "no_truncation_guard_unconfirmed"
            else:
                client.unload()
        for index, item in enumerate(inputs if stop is None else []):
            if real and fresh and index:
                client.unload()
            try:
                record, attempts, health = _generate_record(client, item, identity, fresh=fresh, split=args.split)
            except OllamaCallError as error:
                cache.write(item.question_id, error.attempts)
                if error.out_of_memory:
                    stop = "out_of_memory"
                    break
                if scan and error.context_rejected:
                    scan_failure = scan_failure or "context_rejected"
                continue
            cache.write(item.question_id, attempts, record)
            if official and _input_tokens(record["runtime"]) != expected_tokens[item.question_id]:
                stop = health or "prompt_token_count_changed_since_preflight"
                break
            if scan and health in {"input_budget_exceeded", "output_truncated"}:
                if budget_limit is None or health != "output_truncated" or not _natural_truncation(record):
                    scan_failure = scan_failure or health
                continue
            if health and health != "output_truncated":
                stop = health
                break
            if preflight and (health or (config["format_mode"] == "schema" and record["parse_status"] != "OK")):
                stop = health or "structured_output_failed_full_validation"
                break
            if pinned and preflight and repeat_basis is None and record["parse_status"] == "OK":
                repeat_basis = item, record
        if preflight and budget_limit is not None and not (stop or scan_failure):
            exceptions = [record["question_id"] for record in cache.records if _budget_exception(record)]
            checks.append({"check": "output_budget", "passed": len(exceptions) <= budget_limit, "limit": budget_limit,
                           "minimum_headroom": MIN_OUTPUT_HEADROOM, "question_ids": exceptions})
            if len(exceptions) > budget_limit:
                scan_failure = "output_budget_exceptions_exceeded"
        if pinned and preflight and not (stop or scan_failure):
            check = (
                _repeat_check(client, *repeat_basis, identity, split=args.split)
                if repeat_basis else {"check": "deterministic_repeat", "passed": False, "reason": "no_schema_valid_output"}
            )
            checks.append(check)
            if not check["passed"]:
                stop = "deterministic_repeat_failed"
        if real and client.inventory() != (backend, digest):
            stop = "model_or_backend_changed"
    except ModelCallError:
        stop = stop or "ollama_control_request_failed"
    finally:
        if real:
            try:
                client.unload()
            except ModelCallError:
                stop = stop or "ollama_unload_failed"

    stop = stop or scan_failure
    if preflight and any(log["attempts"][-1]["outcome"] != "response" for log in cache.logs):
        stop = stop or "preflight_assignment_failed"
    manifest = cache.freeze(stop_reason=stop, checks=checks)
    verified, manifest_hash, _ = load_frozen_run(manifest.parent, expected_manifest_hash=cache.manifest_hash)
    _print({"manifest": str(manifest), "manifest_hash": manifest_hash,
            "stop_reason": stop, "stats": verified["stats"]})
    return 1 if stop or verified["stats"]["transport_exhausted_inputs"] or verified["stats"]["backend_failed_inputs"] else 0


def _is_sha256(value):
    return isinstance(value, str) and MANIFEST_SHA256.fullmatch(value) is not None


def _official_lock_hash(registry):
    return json_hash({key: value for key, value in registry.items() if key != "runs"})


def _check_pins(pins):
    if not isinstance(pins, dict) or pins.keys() != MODEL_DIGESTS.keys() or any(
        not isinstance(pin, dict) or set(pin) != {"run_id", "manifest_hash"}
        or not isinstance(pin["run_id"], str) or not _is_sha256(pin["manifest_hash"])
        for pin in pins.values()
    ):
        raise ValueError("locked registry requires exactly two preflight pins")


def _slot(run):
    """A registered run fills one dataset and model; pilot registries name no dataset."""
    return run.get("dataset_version", PILOT_VERSION), run["model_id"]


def _check_registered_runs(runs, *, versions, run_fields, locked, reconciling):
    slots = {(version, model) for version in versions for model in MODEL_DIGESTS}
    active = {}
    by_id = {}
    seen = set()
    for run in runs:
        if not isinstance(run, dict) or set(run) != run_fields:
            raise ValueError("invalid official registry entry")
        run_id, digest = run["run_id"], run["manifest_hash"]
        slot = _slot(run)
        if (
            not isinstance(run_id, str) or run_id.casefold() in seen
            or not all(isinstance(part, str) for part in slot) or slot not in slots
            or (digest is not None and not _is_sha256(digest))
        ):
            raise ValueError("invalid or duplicate official registry identity")
        seen.add(run_id.casefold())
        by_id[run_id] = run
        if locked:
            admission_hash = run["admission_registry_sha256"]
            allocated = digest is not None or run["supersession"] is not None
            if (allocated and not _is_sha256(admission_hash)) or (not allocated and admission_hash is not None):
                raise ValueError("registered runs require the launch registry digest when finalized or superseded")
        if run["supersession"] is None:
            if slot in active or (reconciling and digest is None):
                raise ValueError("registry requires one active run per model, frozen for reconciliation")
            active[slot] = run_id
    if active.keys() != slots:
        raise ValueError("registry requires one active run per model, frozen for reconciliation")
    for run in runs:
        approval = run["supersession"]
        if approval is not None and (
            not isinstance(approval, dict) or set(approval) != {"replacement_run_id", "approval_ref", "reason"}
            or any(not isinstance(approval[key], str) or not approval[key].strip() for key in ("approval_ref", "reason"))
            or not isinstance(approval["replacement_run_id"], str) or approval["replacement_run_id"] not in by_id
            or _slot(by_id[approval["replacement_run_id"]]) != _slot(run)
        ):
            raise ValueError("superseded runs require an approval reference, reason and registered same-model replacement")
    resolved = set(active.values())
    for run_id in by_id:
        chain = set()
        while run_id not in resolved:
            if run_id in chain:
                raise ValueError("official run supersessions contain a cycle")
            chain.add(run_id)
            run_id = by_id[run_id]["supersession"]["replacement_run_id"]
        resolved.update(chain)


def _registry_phase(registry):
    """DEV, unless the TEST gate is open and the registry names exactly the two TEST question sets."""
    if G2_TEST_APPROVAL is None or not isinstance(registry["preflights"], dict):
        return "DEV"
    return "TEST" if registry["preflights"].keys() == {item.version for item in G2_TEST_DATASETS.values()} else "DEV"


def _check_g2_registry(registry):
    """The registry repeats the reviewed approval; it cannot set its own criteria or custodian."""
    if set(registry) != {
        "version", "d05_approval_ref", "custodian", "acceptance", "prompt_version", "prompt_hash", "model_digests",
        "split_map_hash", "datasets", "preflights", "runs",
    } or not isinstance(registry["runs"], list):
        raise ValueError("invalid official run registry")
    phase = _registry_phase(registry)
    approval = _require_g2_approval(phase)
    datasets = _g2_datasets(phase)
    versions = [item.version for item in datasets.values()]
    if registry["prompt_version"] != G2_PROMPT_VERSION or registry["prompt_hash"] != approval["prompt_hash"]:
        raise ValueError("locked registry has the wrong prompt identity")
    if registry["model_digests"] != MODEL_DIGESTS:
        raise ValueError("locked registry has the wrong model digests")
    criteria = {
        "assigned": sum(item.assigned for item in datasets.values()) * len(MODEL_DIGESTS),
        "min_parsed_ok": approval["min_parsed_ok"],
    }
    if approval.get("max_budget_exceptions") is not None:
        criteria["max_budget_exceptions"] = approval["max_budget_exceptions"]
    if (registry["acceptance"] != criteria or registry["custodian"] != approval["custodian"]
            or registry["d05_approval_ref"] != approval["d05_approval_ref"]):
        raise ValueError("registry approval, custodian or acceptance criteria differ from the reviewed decision")
    if not isinstance(registry["preflights"], dict) or registry["preflights"].keys() != set(versions):
        raise ValueError(f"G2 registry requires preflight pins for both {phase} question sets")
    for pins in registry["preflights"].values():
        _check_pins(pins)
    return versions


def _official_registry(path, expected_hash, *, reconciling):
    blob = path.read_bytes()
    if sha256(blob) != expected_hash:
        raise ValueError("official registry SHA-256 mismatch")
    registry = strict_json(blob.decode("utf-8"))
    version = registry.get("version") if isinstance(registry, dict) else None
    run_fields = {"run_id", "model_id", "manifest_hash", "supersession"}
    if version == G2_REGISTRY_VERSION:
        versions = _check_g2_registry(registry)
        run_fields.update(("dataset_version", "admission_registry_sha256"))
        _check_registered_runs(registry["runs"], versions=versions, run_fields=run_fields,
                               locked=True, reconciling=reconciling)
        return registry
    locked = version == LOCKED_REGISTRY_VERSION
    fields = {"version", "dataset_version", "runs"}
    if locked:
        fields.update(("dataset_source_sha256", "assignment_list_hash", "prompt_version", "prompt_hash",
                       "d05_approval_ref", "preflights"))
    if (version not in ("official_run_registry/1", LOCKED_REGISTRY_VERSION) or set(registry) != fields
            or registry["dataset_version"] != PILOT_VERSION or not isinstance(registry["runs"], list)):
        raise ValueError("invalid official run registry")
    if not locked and not reconciling:
        raise ValueError("official launch requires a locked v2 registry")
    if locked:
        reference = registry["d05_approval_ref"]
        if not isinstance(reference, str) or not reference.strip():
            raise ValueError("locked registry requires a D-05 approval reference")
        _check_pins(registry["preflights"])
        run_fields.add("admission_registry_sha256")
    _check_registered_runs(registry["runs"], versions=[PILOT_VERSION], run_fields=run_fields,
                           locked=locked, reconciling=reconciling)
    return registry


def _output_budget_met(rows, budget_limit):
    if budget_limit is None:
        return not any(_health(row, fresh=True) or _budget_exception(row) for row in rows)
    for row in rows:
        health = _health(row, fresh=True)
        if health and not (health == "output_truncated" and _natural_truncation(row)):
            return False
    return sum(map(_budget_exception, rows)) <= budget_limit


def _approved_preflight(root, registry, version, model, pin, assignments, dataset, contracts, *, budget_limit=None):
    path = run_path(root, "preflight", version, pin["run_id"])
    manifest, digest, rows = load_frozen_run(path, expected_manifest_hash=pin["manifest_hash"])
    identity = manifest["identity"]
    config = identity["config"]
    if (
        manifest["mode"] != "preflight" or manifest["namespace"] != "preflight" or manifest["stop_reason"]
        or manifest["assigned_inputs"] != assignments or manifest["dataset"] != dataset
        or manifest["contracts"] != contracts or len(rows) != len(assignments)
        or identity["model_id"] != model or identity["model_digest"] != MODEL_DIGESTS[model]
        or identity["backend"] != {"name": "ollama", "version": EXPECTED_VERSION}
        or identity["prompt_version"] != registry["prompt_version"] or identity["prompt_hash"] != registry["prompt_hash"]
        or config["num_ctx"] != V2_ROSTER_CONTEXT or config["max_tokens"] != BATCH_CONFIG.max_tokens
        or config.get("num_batch") != (G2_NUM_BATCH if registry["version"] == G2_REGISTRY_VERSION else None)
        or config["temperature"] != BATCH_CONFIG.temperature or config["seed"] != BATCH_CONFIG.seed
        or config["quantization"] != "Q4_K_M" or config["format_mode"] != "prompt_json"
        or config["think"] is not False or config["truncate"] is not False or config["shift"] is not False
        or manifest["preflight_checks"] != {
            "no_truncation": True, "deterministic_repeat": True,
            **({} if budget_limit is None else {"output_budget": True}),
        }
        or not _output_budget_met(rows, budget_limit)
    ):
        raise ValueError("approved preflight differs from the locked model, roster, prompt, or configuration")
    return manifest, digest, rows


def _locked_preflights(root, registry, rosters, contracts):
    """Verified preflights by dataset version and model."""
    if registry["version"] == G2_REGISTRY_VERSION:
        return _g2_locked_preflights(root, registry, rosters, contracts)
    assignments, dataset = rosters[PILOT_VERSION]
    if (registry["prompt_version"] != PILOT_EXPERIMENT_PROMPT_VERSION
            or registry["prompt_hash"] != prompt_hash(PILOT_EXPERIMENT_PROMPT_VERSION)):
        raise ValueError("locked registry has the wrong prompt identity")
    if (dataset["split"] != "pilot" or registry["dataset_source_sha256"] != dataset["source_sha256"]
            or registry["assignment_list_hash"] != json_hash(assignments) or len(assignments) != 20):
        raise ValueError("locked registry has the wrong pilot split, dataset or assignment roster")
    preflights = {}
    gate = None
    for model, pin in registry["preflights"].items():
        preflight = _approved_preflight(root, registry, PILOT_VERSION, model, pin, assignments, dataset, contracts)
        proof = preflight[0].get("full_roster_gate")
        if (not isinstance(proof, dict) or not isinstance(proof.get("qwen_probe_run_id"), str)
                or not _is_sha256(proof.get("qwen_probe_manifest_hash")) or (gate is not None and proof != gate)):
            raise ValueError("approved preflights require the same verified v2 roster gate")
        gate = proof
        preflights[PILOT_VERSION, model] = preflight
    if gate != _require_v2_roster_gate(
        root, (gate["qwen_probe_run_id"], gate["qwen_probe_manifest_hash"]), assignments, dataset, contracts,
    ):
        raise ValueError("approved preflights have invalid v2 roster gate provenance")
    return preflights


def _g2_rosters(phase):
    """Both question sets: every G2 admission and reconciliation checks all assignments of the phase."""
    _require_g2_approval(phase)
    rosters = {}
    for split, item in _g2_datasets(phase).items():
        inputs, dataset = _g2_loader(phase)(split)
        rosters[item.version] = [_assignment(entry) for entry in inputs], dataset
    return rosters


def _g2_locked_preflights(root, registry, rosters, contracts):
    datasets = {
        version: {"source_sha256": dataset["source_sha256"], "assignment_list_hash": json_hash(assignments),
                  "assigned": len(assignments)}
        for version, (assignments, dataset) in rosters.items()
    }
    if registry["datasets"] != datasets or any(
        dataset["split_map_hash"] != registry["split_map_hash"] for _, dataset in rosters.values()
    ):
        raise ValueError("locked registry has the wrong G2 split, dataset or assignment roster")
    phase = _registry_phase(registry)
    limits = {item.version: _budget_limit(_require_g2_approval(phase), split) for split, item in _g2_datasets(phase).items()}
    preflights = {
        (version, model): _approved_preflight(root, registry, version, model, pin, *rosters[version], contracts,
                                              budget_limit=limits[version])
        for version, pins in registry["preflights"].items() for model, pin in pins.items()
    }
    for model in MODEL_DIGESTS:
        settings = [
            ({key: manifest["identity"][key] for key in COMMON_FIELDS if key not in {"run_id", "dataset_version"}},
             _comparable_host(manifest["host"], g2=True))
            for manifest, _, _ in (preflights[version, model] for version in rosters)
        ]
        if settings[0] != settings[1]:
            raise ValueError("QA and U preflights of one model differ in configuration or host")
    return preflights


def _official_inventory(root, versions):
    return {
        (version, entry.name) for version in versions
        for directory in [root / "official" / version] if directory.exists() for entry in directory.iterdir()
    }


def _registered(registry):
    return {(run.get("dataset_version", PILOT_VERSION), run["run_id"]) for run in registry["runs"]}


def _admit_official_run(root, args, dataset, assignments, contracts):
    if not (args.registry and _is_sha256(args.expected_registry_hash) and args.d05_approval_ref):
        raise ValueError("official launch requires a trusted registry SHA-256 and a D-05 approval reference")
    registry = _official_registry(args.registry, args.expected_registry_hash, reconciling=False)
    g2 = _is_g2(args.split)
    if (registry["version"] == G2_REGISTRY_VERSION) != g2 or (g2 and _registry_phase(registry) != _phase(args.split)):
        raise ValueError("registry does not cover the requested split")
    version = _g2_datasets(_phase(args.split))[args.split].version if g2 else PILOT_VERSION
    if args.d05_approval_ref != registry["d05_approval_ref"]:
        raise ValueError("D-05 approval reference differs from the locked registry")
    if args.prompt_version != registry["prompt_version"]:
        raise ValueError("requested prompt differs from the locked registry")
    entry = next((entry for entry in registry["runs"] if entry["run_id"] == args.run_id), None)
    if (entry is None or _slot(entry) != (version, args.model)
            or entry["supersession"] is not None or entry["manifest_hash"] is not None):
        raise ValueError("run ID must be pre-registered and pending for the requested model")
    pin = (registry["preflights"][version] if g2 else registry["preflights"])[args.model]
    if (args.preflight_run_id, args.preflight_manifest_hash) != (pin["run_id"], pin["manifest_hash"]):
        raise ValueError("requested preflight differs from the approved pin")
    rosters = _g2_rosters(_phase(args.split)) if g2 else {PILOT_VERSION: (assignments, dataset)}
    preflight = _locked_preflights(root, registry, rosters, contracts)[version, args.model]
    config = preflight[0]["identity"]["config"]
    if (args.num_ctx, args.max_tokens) != (config["num_ctx"], config["max_tokens"]):
        raise ValueError("requested context or output budget differs from the locked registry")
    if _official_inventory(root, rosters) - _registered(registry):
        raise ValueError("official cache contains an unregistered run ID")
    return {
        "d05_approval_ref": args.d05_approval_ref, "registry_sha256": args.expected_registry_hash,
        "lock_sha256": _official_lock_hash(registry),
    }, preflight


def _reconcile(root, registry, registry_hash):
    registry = _official_registry(registry, registry_hash, reconciling=True)
    runs = registry["runs"]
    g2 = registry["version"] == G2_REGISTRY_VERSION
    datasets = _g2_datasets(_registry_phase(registry)) if g2 else {}
    versions = [item.version for item in datasets.values()] if g2 else [PILOT_VERSION]
    if _official_inventory(root, versions) != _registered(registry):
        raise ValueError("official cache inventory differs from the trusted run registry")
    locked = registry["version"] != "official_run_registry/1"
    prompt_version = registry["prompt_version"] if locked else PILOT_PROMPT_VERSION
    if g2:
        rosters = _g2_rosters(_registry_phase(registry))
    else:
        if locked and prompt_version != PILOT_EXPERIMENT_PROMPT_VERSION:
            raise ValueError("locked registry has the wrong prompt identity")
        inputs, dataset = load_pilot_inputs(prompt_version=prompt_version)
        rosters = {PILOT_VERSION: ([_assignment(item) for item in inputs], dataset)}
    contracts = _contracts(g2=g2) if locked else None
    preflights = _locked_preflights(root, registry, rosters, contracts) if locked else None
    lock_hash = _official_lock_hash(registry) if locked else None
    input_source = "qa_inputs" if g2 else "pilot"
    pairs = []
    manifests = []
    superseded = []
    answer_forms = Counter(dict.fromkeys((
        "numeric_answer", "structured_abstention", "other_null_answer", "unparsed", "no_response",
    ), 0))
    clean = True
    for run in runs:
        run_id, model, approved_hash = (run[key] for key in ("run_id", "model_id", "manifest_hash"))
        version = _slot(run)[0]
        assignments, dataset = rosters[version]
        path = run_path(root, "official", version, run_id)
        if not path.is_dir():
            raise ValueError("registered official run directory is missing")
        if approved_hash is None:
            if (path / "MANIFEST.json").exists():
                raise ValueError("frozen superseded runs require their manifest SHA-256")
            superseded.append({**run, "status": "interrupted"})
            continue
        manifest, digest, records = load_frozen_run(path, expected_manifest_hash=approved_hash)
        identity = manifest["identity"]
        if (
            identity["model_id"] != model or identity["model_digest"] != MODEL_DIGESTS[model]
            or identity["prompt_version"] != prompt_version or identity["prompt_hash"] != prompt_hash(prompt_version)
            or manifest["namespace"] != "official" or manifest["mode"] != "run" or manifest.get("dataset") != dataset
            or manifest["assigned_inputs"] != assignments or not manifest["preflight_manifest_hash"]
            or identity["run_id"] != run_id or identity["dataset_version"] != version
            or any(record["input_source"] != input_source or record["candidate_kind"] != "natural" for record in records)
        ):
            raise ValueError("run does not match the approved model and assignments")
        if locked:
            preflight, prior_digest, _ = preflights[version, model]
            if (manifest["preflight_manifest_hash"] != prior_digest or manifest["contracts"] != contracts
                    or _comparable_host(manifest["host"], g2=g2) != _comparable_host(preflight["host"], g2=g2)
                    or any(identity[key] != preflight["identity"][key] for key in COMMON_FIELDS if key != "run_id")):
                raise ValueError("official run differs from the locked preflight identity")
            if manifest.get("official_admission") != {
                "d05_approval_ref": registry["d05_approval_ref"], "registry_sha256": run["admission_registry_sha256"],
                "lock_sha256": lock_hash,
            }:
                raise ValueError("official run approval or launch registry identity differs from the trusted registry")
        named = {"dataset_version": version} if g2 else {}
        forms_by_question = dict.fromkeys(manifest["outcomes"], "no_response")
        forms_by_question.update((record["question_id"], _answer_form(record)) for record in records)
        run_forms = dict.fromkeys(answer_forms, 0)
        run_forms.update(Counter(forms_by_question.values()))
        summary = {**named, "run_id": run_id, "manifest_hash": digest, "model_id": model, "answer_forms": run_forms,
                   "stats": manifest["stats"], "stop_reason": manifest["stop_reason"]}
        if run["supersession"] is not None:
            superseded.append({**summary, "status": "frozen", "supersession": run["supersession"]})
            continue
        manifests.append(summary)
        answer_forms.update(run_forms)
        clean &= not manifest["stop_reason"] and not manifest["stats"]["unattempted"]
        pairs.extend({**named, "question_id": qid, "model_id": model, "outcome": outcome,
                      "answer_form": forms_by_question[qid]}
                     for qid, outcome in manifest["outcomes"].items())
    if _official_inventory(root, versions) != _registered(registry):
        raise ValueError("official cache inventory changed during reconciliation")
    ok = sum(pair["outcome"] == "OK" for pair in pairs)
    minimum = registry["acceptance"]["min_parsed_ok"] if g2 else 30
    by_dataset = {"by_dataset": {
        split: {
            "dataset_version": item.version,
            "assigned": sum(pair["dataset_version"] == item.version for pair in pairs),
            "parsed_ok": sum(pair["dataset_version"] == item.version and pair["outcome"] == "OK" for pair in pairs),
        }
        for split, item in datasets.items()
    }} if g2 else {}
    _print({"assigned": len(pairs), "parsed_ok": ok, "answer_forms": dict(answer_forms), "proposed_minimum": minimum,
            "all_assignments_attempted_and_no_stop": clean, "meets_proposed_count": clean and ok >= minimum,
            "registry_sha256": registry_hash, **by_dataset, "runs": manifests, "superseded_runs": superseded,
            "pairs": pairs})
    return 0 if clean and ok >= minimum else 1


def _print(payload):
    print(json.dumps(payload, indent=2, allow_nan=False))


def _positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def main(argv=None, *, root: Path = CACHE_ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    render = commands.add_parser("render", help="show the exact system and user messages")
    render.add_argument("--split", choices=("fixture", *PINNED_SPLITS), default="fixture")
    render.add_argument("--prompt-version", choices=PROMPT_SHA256)
    validate = commands.add_parser("validate-inputs", help="validate a pinned dataset without contacting Ollama")
    validate.add_argument("--split", choices=PINNED_SPLITS, default="pilot")
    validate.add_argument("--prompt-version", choices=PROMPT_SHA256)
    commands.add_parser("inventory", help="read Ollama version and model metadata without inference")
    for name in ("preflight", "run"):
        command = commands.add_parser(name)
        command.add_argument("--model", choices=MODEL_TAGS if name == "preflight" else (*MODEL_TAGS, MOCK_MODEL),
                             required=True)
        command.add_argument("--run-id", required=True)
        command.add_argument("--limit", type=_positive_int)
        command.add_argument("--split", choices=("fixture", *PINNED_SPLITS), default="fixture")
        command.add_argument("--num-ctx", type=_positive_int, default=8192)
        command.add_argument("--max-tokens", type=_positive_int, default=1024)
        if name == "preflight":
            command.add_argument("--prompt-version", choices=PROMPT_SHA256)
            command.add_argument("--format-mode", choices=("prompt_json", "schema"), default="prompt_json")
            command.add_argument("--context-scan", action="store_true",
                                 help="measure the full pinned roster through budget and context rejections")
            command.add_argument("--question-id", help="probe one approved pilot question by ID")
            command.add_argument("--v2-roster", nargs=2, metavar=("QWEN_PROBE_RUN_ID", "SHA256"),
                                 help="require a passing frozen Qwen syntax probe for the v2 context scan")
            command.set_defaults(preflight_run_id=None)
        else:
            command.add_argument("--preflight-run-id")
            command.add_argument("--preflight-manifest-hash")
            command.add_argument("--prompt-version", choices=PROMPT_SHA256)
            command.add_argument("--registry", type=Path)
            command.add_argument("--expected-registry-hash")
            command.add_argument("--d05-approval-ref")
            command.set_defaults(format_mode="prompt_json")
    verify = commands.add_parser("verify", help="verify a frozen run before consuming it")
    verify.add_argument("--namespace", choices=sorted(NAMESPACES), required=True)
    verify.add_argument("--dataset-version", default=DATASET_VERSION)
    verify.add_argument("--run-id", required=True)
    verify.add_argument("--expected-manifest-hash")
    reconcile = commands.add_parser("reconcile", help="account for every assignment of a trusted registry")
    reconcile.add_argument("--registry", type=Path, required=True)
    reconcile.add_argument("--expected-registry-hash", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "reconcile":
            return _reconcile(root, args.registry, args.expected_registry_hash)
        if args.command == "verify":
            path = run_path(root, args.namespace, args.dataset_version, args.run_id)
            manifest, digest, records = load_frozen_run(path, expected_manifest_hash=args.expected_manifest_hash)
            _print({
                "manifest_hash": digest, **manifest,
                "response_checks": [
                    {"question_id": record["question_id"], "parse_status": record["parse_status"],
                     "runtime": record["runtime"], "truncation": record["truncation"],
                     "prompt_tokens": _input_tokens(record["runtime"]), "answer_form": _answer_form(record),
                     "has_cell_reference": _has_cell_reference(record["program"])}
                    for record in records
                ],
            })
            return 0
        if args.command in {"render", "validate-inputs"}:
            inputs, dataset, version, prompt_version = _dataset(args.split, args.prompt_version)
            assignments = [_assignment(item) for item in inputs]
            if args.command == "validate-inputs":
                _print({"dataset": dataset, "dataset_version": version, "prompt_version": prompt_version,
                        "prompt_hash": prompt_hash(prompt_version), "assigned_inputs": assignments,
                        "assignment_list_hash": json_hash(assignments)})
            else:
                _print([{
                    **assignment, "prompt_hash": prompt_hash(prompt_version),
                    "messages": [asdict(message) for message in item.messages],
                } for item, assignment in zip(inputs, assignments)])
            return 0
        if args.command == "inventory":
            _print([
                {"tag": tag, "backend": backend, "digest": digest,
                 "quantization": show.get("details", {}).get("quantization_level"),
                 "capabilities": show.get("capabilities"), "thinking": show.get("thinking"),
                 "modelfile_parameters": show.get("parameters")}
                for tag in MODEL_TAGS for backend, digest, show in [OllamaClient(tag).describe()]
            ])
            return 0
        return _run(args, root)
    except (OSError, ValueError, KeyError, ModelCallError, ValidationError) as error:
        # JSON Schema exception messages can contain the full invalid record.
        message = "cache record violates its contract" if isinstance(error, ValidationError) else str(error)
        print(f"Generation command failed: {message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
