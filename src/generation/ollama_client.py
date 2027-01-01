"""Local Ollama adapter. Retries are limited to transient transport failures."""

import base64
import http.client
import re
from dataclasses import asdict, replace
from time import perf_counter, sleep
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from src.generation.contracts import (
    canonical_json,
    json_hash,
    schema_validator,
    strict_json,
    utc_now,
)
from src.generation.model_client import (
    GenerationConfig,
    Message,
    ModelCallError,
    ModelClient,
    ModelResponse,
)

API = "http://127.0.0.1:11434"
EXPECTED_VERSION = "0.40.22"
MODEL_TAGS = ("qwen3.5:9b", "gemma4:e4b-it-q4_K_M")
MODEL_DIGESTS = dict(zip(MODEL_TAGS, (
    "sha256:56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
    "sha256:dc35e8d9c6061baa6f0fa870975ab6932e2542b579b13ea0f199fa4bb7300c9c",
)))
TOKEN_COUNTS = ("prompt_eval_count", "prompt_eval_cached_count", "eval_count")
DURATIONS = ("total_duration", "load_duration", "prompt_eval_duration", "eval_duration")
RUNTIME_FIELDS = (*TOKEN_COUNTS, *DURATIONS, "done_reason", "latency_ms", "size_vram", "size", "context_length")
TRANSIENT_HTTP = {408, 502, 503, 504}
CONTEXT_REJECTION = re.compile(
    rb"exceed_context_size_error|prompt (?:is )?too long|exceeds? (?:the )?(?:available |maximum )?context"
    rb"|prompt is longer than the context length currently available to the model",
    re.IGNORECASE,
)
BATCH_CONFIG = GenerationConfig(temperature=0, seed=20261209, max_tokens=1024)
THINK_LEVELS = ("low", "medium", "high")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _local_request(method, path, payload, timeout):
    request = Request(
        API + path, data=None if payload is None else canonical_json(payload),
        headers={"Content-Type": "application/json"}, method=method,
    )
    with build_opener(ProxyHandler({}), _NoRedirect()).open(request, timeout=timeout) as response:
        return response.read()


class OllamaCallError(ModelCallError):
    def __init__(self, attempts, *, out_of_memory=False):
        self.attempts = attempts
        self.out_of_memory = out_of_memory
        super().__init__(attempts[-1]["error_class"])

    @property
    def context_rejected(self):
        return self.attempts[-1]["error_class"] == "ContextRejected"


class OllamaClient(ModelClient):
    provider = "ollama"

    def __init__(
        self, model_id, default_config=BATCH_CONFIG, *, num_ctx=8192, format_mode="prompt_json",
        timeout_seconds=180, retry_limit=2, retry_delay_seconds=5, request=_local_request, think=False, num_batch=None,
    ):
        super().__init__(model_id, default_config)
        if type(num_ctx) is not int or num_ctx <= self.default_config.max_tokens:
            raise ValueError("context must exceed the output token limit")
        if format_mode not in {"prompt_json", "schema"} or retry_limit not in range(3):
            raise ValueError("invalid format mode or retry limit")
        if not (think is False or think is True or (isinstance(think, str) and think in THINK_LEVELS)):
            raise ValueError("think must be a boolean or one of low, medium, high")
        if num_batch is not None and (type(num_batch) is not int or num_batch < 1):
            raise ValueError("num_batch must be a positive integer, or None for Ollama's automatic choice")
        self.think = think
        self.num_batch = num_batch
        self.num_ctx = num_ctx
        self.format_mode = format_mode
        self.timeout_seconds = timeout_seconds
        self.retry_limit = retry_limit
        self.retry_delay_seconds = retry_delay_seconds
        self._request = request
        self.output_schema = schema_validator("generator_output").schema

    def _metadata(self, path, payload=None):
        try:
            raw = self._request("GET" if payload is None else "POST", path, payload, self.timeout_seconds)
            data = strict_json(raw.decode("utf-8"))
            if not isinstance(data, dict) or "error" in data:
                raise ValueError
            return data
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            raise ModelCallError(f"Ollama metadata request failed at {path}") from None

    def _models(self, path):
        models = self._metadata(path).get("models")
        if not isinstance(models, list) or any(not isinstance(model, dict) for model in models):
            raise ModelCallError(f"Ollama did not return a model list at {path}")
        return models

    def inventory(self):
        version = self._metadata("/api/version").get("version")
        tags = self._models("/api/tags")
        matches = [entry for entry in tags if self.model_id == entry.get("name")]
        if len(matches) != 1 or matches[0].get("model") != self.model_id:
            raise ModelCallError(f"exact model tag {self.model_id} is absent or ambiguous")
        digest = matches[0].get("digest")
        digest = digest.removeprefix("sha256:") if isinstance(digest, str) else ""
        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise ModelCallError("Ollama did not return a full model digest")
        if not isinstance(version, str) or not version:
            raise ModelCallError("Ollama did not return a server version")
        return {"name": "ollama", "version": version}, "sha256:" + digest

    def describe(self):
        backend, digest = self.inventory()
        show = self._metadata("/api/show", {"model": self.model_id})
        return backend, digest, show

    def placement(self):
        models = self._models("/api/ps")
        matched = [entry for entry in models if entry.get("name") == self.model_id]
        if len(models) != 1 or len(matched) != 1:
            return None, None, None
        placement = []
        for name, minimum in (("size_vram", 0), ("size", 0), ("context_length", 1)):
            value = matched[0].get(name)
            placement.append(value if type(value) is int and value >= minimum else None)
        return tuple(placement)

    def unload(self):
        self._metadata("/api/chat", {"model": self.model_id, "messages": [], "keep_alive": 0})
        if self._models("/api/ps"):
            raise ModelCallError("Ollama still has a resident model; stop it before proceeding")

    def probe_context_guard(self):
        """Detect a server that ignores the no-truncation request using synthetic text."""
        config = replace(self.default_config, max_tokens=1)
        messages = [Message("user", " Overflow" * (2 * self.num_ctx))]
        try:
            reply = self.generate(messages, config=config)
        except OllamaCallError as error:
            return {"check": "no_truncation", "passed": error.context_rejected, "attempts": error.attempts}
        return {
            "check": "no_truncation", "passed": False, "attempts": reply.extra["attempts"],
            "raw_output": reply.text, "thinking_text": reply.extra["thinking_text"],
            "runtime": reply.extra["runtime"], "done_reason": reply.finish_reason,
        }

    def config_record(self, config=None, *, model_details=None):
        info = model_details or {}
        defaults = {}
        for line in info.get("parameters", "").splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[0] in {"top_k", "min_p", "top_p"}:
                defaults[parts[0]] = parts[1]
        return {
            **super().config_record(config),
            "think": self.think, "num_ctx": self.num_ctx, "format_mode": self.format_mode,
            **({} if self.num_batch is None else {"num_batch": self.num_batch}),
            "truncate": False, "shift": False,
            "format_schema_hash": json_hash(self.output_schema) if self.format_mode == "schema" else None,
            "quantization": info.get("details", {}).get("quantization_level"),
            "top_k": int(defaults["top_k"]) if "top_k" in defaults else None,
            "min_p": float(defaults["min_p"]) if "min_p" in defaults else None,
            "model_top_p": float(defaults["top_p"]) if "top_p" in defaults else None,
            "keep_alive": "10m", "retry_limit": self.retry_limit,
            "retry_delay_seconds": self.retry_delay_seconds, "timeout_seconds": self.timeout_seconds,
        }

    def _generate(self, request):
        config = request.config
        if config.max_tokens >= self.num_ctx:
            raise ModelCallError("context must exceed the output token limit")
        options = {"num_ctx": self.num_ctx, "num_predict": config.max_tokens, "temperature": config.temperature}
        options.update({name: value for name, value in (("seed", config.seed), ("top_p", config.top_p),
                                                        ("num_batch", self.num_batch))
                        if value is not None})
        payload = {
            "model": self.model_id, "messages": [asdict(message) for message in request.messages],
            "stream": False, "think": self.think, "truncate": False, "shift": False,
            "keep_alive": "10m", "options": options,
        }
        if self.format_mode == "schema":
            payload["format"] = self.output_schema

        attempts = []
        for number in range(1, self.retry_limit + 2):
            started, start = utc_now(), perf_counter()
            raw, status, error_class = b"", None, None
            outcome = "response"
            data = None
            try:
                raw = self._request("POST", "/api/chat", payload, self.timeout_seconds)
                status = 200
                data = strict_json(raw.decode("utf-8"))
                message = data.get("message") if isinstance(data, dict) else None
                if (
                    not isinstance(message, dict) or not isinstance(message.get("content"), str)
                    or data.get("model") != self.model_id or data.get("done") is not True
                    or not isinstance(message.get("thinking", ""), str) or "error" in data
                    or not isinstance(data.get("done_reason"), str)
                ):
                    raise ValueError
            except HTTPError as error:
                status = error.code
                try:
                    raw = error.read()
                except http.client.IncompleteRead as partial:
                    raw = partial.partial
                except (OSError, http.client.HTTPException):
                    raw = b""
                finally:
                    error.close()
                outcome = "transport_error" if status in TRANSIENT_HTTP else "backend_error"
                error_class = type(error).__name__
            except (URLError, OSError, http.client.HTTPException) as error:
                outcome, error_class = "transport_error", type(error).__name__
                if isinstance(error, http.client.IncompleteRead):
                    raw = error.partial
            except (ValueError, RecursionError) as error:
                outcome, error_class = "backend_error", type(error).__name__

            out_of_memory = outcome != "response" and any(
                phrase in raw.lower() for phrase in (b"out of memory", b"requires more system memory")
            )
            if out_of_memory:
                outcome, error_class = "backend_error", "OutOfMemory"
            elif outcome == "backend_error" and status in {400, 413, 422} and CONTEXT_REJECTION.search(raw):
                error_class = "ContextRejected"
            elapsed_ms = (perf_counter() - start) * 1000
            attempts.append({
                "attempt": number, "started_at": started, "latency_ms": elapsed_ms, "outcome": outcome,
                "http_status": status, "error_class": error_class,
                "error_body_base64": base64.b64encode(raw).decode("ascii") if raw and error_class else None,
            })
            if outcome == "response":
                runtime = {
                    name: data[name] if type(data.get(name)) is int and data[name] >= 0 else None
                    for name in (*TOKEN_COUNTS, *DURATIONS)
                }
                return ModelResponse(
                    text=message["content"], model_id=self.model_id, provider=self.provider,
                    request_fingerprint=request.fingerprint(), finish_reason=data["done_reason"],
                    usage={name: runtime[name] for name in TOKEN_COUNTS if runtime[name] is not None},
                    latency_ms=elapsed_ms,
                    extra={"runtime": runtime, "thinking_text": message.get("thinking"), "attempts": attempts},
                )
            if outcome != "transport_error" or number > self.retry_limit:
                raise OllamaCallError(attempts, out_of_memory=out_of_memory)
            sleep(self.retry_delay_seconds)
