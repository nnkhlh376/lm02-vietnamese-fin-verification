"""Shared model client interface (issue #4, owner Long).

Every LLM call in the project (answer generator, B1 judge, an optional Question
Spec fallback) goes through a :class:`ModelClient`. Callers depend only on this
interface, so provider-specific code stays in one adapter per provider and the
generator/verifier logic never touches HTTP, SDKs or credentials.

Contract:

* Input: a sequence of chat messages (``role`` + ``content``) and a
  :class:`GenerationConfig`. The client sends exactly these messages and
  nothing else: building a prompt from allowed, visible inputs only is the
  caller's job (the input builder of issue #14), and this module never reads
  data files.
* Output: :class:`ModelResponse` with the unmodified text (stored as
  ``raw_output`` in the candidate cache) plus the metadata needed to
  reproduce the call.
* :meth:`ModelClient.config_record` gives the ``config`` object of
  ``schemas/candidate_schema.json``.
* Invalid input raises :class:`InvalidRequestError` at the public boundary
  (constructor, :meth:`ModelClient.generate`, :meth:`ModelClient.config_record`).
  Error messages name the field and the offending *type* only; they never
  repeat the rejected value, so prompt text or other payload cannot leak into
  logs through an exception.

Real provider adapters are not part of issue #4: no model or provider has been
approved yet. An adapter subclasses :class:`ModelClient`, sets ``provider``,
implements :meth:`ModelClient._generate`, and reads its API key from an
environment variable at call time (never from code or committed files).
Tests use :class:`src.generation.mock_client.MockModelClient` and make no
network calls.
"""

from __future__ import annotations

import hashlib
import json
import math
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any, ClassVar

ROLES = ("system", "user", "assistant")

# Bounds shared with $defs/generation_config in schemas/candidate_schema.json.
TEMPERATURE_MAX = 2.0
MAX_TOKENS_MAX = 2**31 - 1
SEED_MAX = 2**63 - 1

# Bumped whenever the canonical request serialization changes.
FINGERPRINT_VERSION = "request/v1"


class ModelClientError(Exception):
    """Base class for model client errors."""


class InvalidRequestError(ModelClientError, ValueError):
    """The request is malformed (bad message, bad config). Not retryable."""


class ModelCallError(ModelClientError):
    """The provider call failed (network, rate limit, server error, simulated failure)."""


def _type_name(value: object) -> str:
    return type(value).__name__


def _real(name: str, value: object, *, lo: float, hi: float, lo_open: bool = False) -> float:
    """Validate a real-valued parameter and return its canonical float.

    Canonical form: always ``float`` and never negative zero, so ``0``, ``0.0``
    and ``-0.0`` compare, serialize and fingerprint identically.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidRequestError(f"{name} must be a real number, got {_type_name(value)}")
    try:
        number = float(value)
    except OverflowError:
        raise InvalidRequestError(f"{name} is out of range") from None
    below = number <= lo if lo_open else number < lo
    if not math.isfinite(number) or below or number > hi:
        raise InvalidRequestError(
            f"{name} must be finite, {'>' if lo_open else '>='} {lo} and <= {hi}"
        )
    return number + 0.0  # -0.0 + 0.0 == +0.0


def _integer(name: str, value: object, *, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidRequestError(f"{name} must be an integer, got {_type_name(value)}")
    if not lo <= value <= hi:
        raise InvalidRequestError(f"{name} must be between {lo} and {hi}")
    return int(value)


def _non_empty_str(name: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidRequestError(f"{name} must be a non-empty string, got {_type_name(value)}")
    return value


@dataclass(frozen=True)
class Message:
    role: str
    content: str

    def __post_init__(self) -> None:
        if not isinstance(self.role, str) or self.role not in ROLES:
            raise InvalidRequestError(
                f"role must be one of {ROLES}, got a {_type_name(self.role)} outside that set"
            )
        if not isinstance(self.content, str):
            raise InvalidRequestError(
                f"message content must be a string, got {_type_name(self.content)}"
            )


@dataclass(frozen=True)
class GenerationConfig:
    """Sampling parameters. Defaults favour reproducibility (greedy decoding).

    Values are validated and stored in canonical form (real numbers as
    ``float`` without negative zero), so equal settings give equal configs.
    """

    temperature: float = 0.0
    max_tokens: int = 512
    top_p: float | None = None
    seed: int | None = None

    def __post_init__(self) -> None:
        canonical = {
            "temperature": _real("temperature", self.temperature, lo=0.0, hi=TEMPERATURE_MAX),
            "max_tokens": _integer("max_tokens", self.max_tokens, lo=1, hi=MAX_TOKENS_MAX),
            "top_p": None
            if self.top_p is None
            else _real("top_p", self.top_p, lo=0.0, hi=1.0, lo_open=True),
            "seed": None if self.seed is None else _integer("seed", self.seed, lo=0, hi=SEED_MAX),
        }
        for name, value in canonical.items():
            object.__setattr__(self, name, value)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ModelRequest:
    provider: str
    model_id: str
    messages: tuple[Message, ...]
    config: GenerationConfig

    def __post_init__(self) -> None:
        _non_empty_str("provider", self.provider)
        _non_empty_str("model_id", self.model_id)
        if not isinstance(self.messages, tuple) or not all(
            isinstance(m, Message) for m in self.messages
        ):
            raise InvalidRequestError("messages must be a tuple of Message")
        if not isinstance(self.config, GenerationConfig):
            raise InvalidRequestError(
                f"config must be a GenerationConfig, got {_type_name(self.config)}"
            )

    def fingerprint(self) -> str:
        """Stable SHA-256 identity of this request.

        Covers provider, model id, messages and canonical config, so equivalent
        requests (e.g. temperature ``0`` vs ``0.0`` vs ``-0.0``) match across
        processes and machines while any meaningful difference changes it.
        Message text is hashed exactly as given (no Unicode or whitespace
        normalization). This is request metadata for logging and tracing; the
        candidate-cache key is defined in issue #14, not here.
        """
        payload = {
            "fingerprint_version": FINGERPRINT_VERSION,
            "provider": self.provider,
            "model_id": self.model_id,
            "messages": [asdict(m) for m in self.messages],
            "config": self.config.to_dict(),
        }
        blob = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ModelResponse:
    text: str
    model_id: str
    provider: str
    request_fingerprint: str
    finish_reason: str | None = None
    usage: Mapping[str, int] | None = None
    latency_ms: float | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)


def _to_message(m: object) -> Message:
    if isinstance(m, Message):
        return m
    if isinstance(m, Mapping) and set(m) == {"role", "content"}:
        return Message(role=m["role"], content=m["content"])
    raise InvalidRequestError(
        "each message must be a Message or a mapping with exactly the keys "
        f"'role' and 'content', got {_type_name(m)}"
    )


class ModelClient(ABC):
    """Provider-independent interface for one model.

    Subclasses set ``provider`` and implement :meth:`_generate`. Callers use
    :meth:`generate` only.
    """

    provider: ClassVar[str] = ""

    def __init__(self, model_id: str, default_config: GenerationConfig | None = None) -> None:
        if not isinstance(self.provider, str) or not self.provider:
            raise TypeError(f"{type(self).__name__} must set a non-empty 'provider'")
        self.model_id = _non_empty_str("model_id", model_id)
        if default_config is None:
            default_config = GenerationConfig()
        elif not isinstance(default_config, GenerationConfig):
            raise InvalidRequestError(
                f"default_config must be a GenerationConfig or None, got {_type_name(default_config)}"
            )
        self.default_config = default_config

    def _resolve_config(self, config: GenerationConfig | None) -> GenerationConfig:
        if config is None:
            return self.default_config
        if not isinstance(config, GenerationConfig):
            raise InvalidRequestError(
                f"config must be a GenerationConfig or None, got {_type_name(config)}"
            )
        return config

    def build_request(
        self,
        messages: Iterable[Message | Mapping[str, Any]],
        config: GenerationConfig | None = None,
    ) -> ModelRequest:
        resolved = self._resolve_config(config)
        if isinstance(messages, (str, bytes, bytearray, Mapping)):
            raise InvalidRequestError(
                f"messages must be a sequence of messages, got {_type_name(messages)}"
            )
        try:
            items = list(messages)
        except TypeError:
            raise InvalidRequestError(
                f"messages must be a sequence of messages, got {_type_name(messages)}"
            ) from None
        msgs = tuple(_to_message(m) for m in items)
        if not msgs:
            raise InvalidRequestError("messages must not be empty")
        if not any(m.role == "user" for m in msgs):
            raise InvalidRequestError("messages must contain at least one 'user' message")
        return ModelRequest(self.provider, self.model_id, msgs, resolved)

    def generate(
        self,
        messages: Iterable[Message | Mapping[str, Any]],
        config: GenerationConfig | None = None,
    ) -> ModelResponse:
        """Validate the request, call the provider and check the response."""
        request = self.build_request(messages, config)
        response = self._generate(request)
        if not isinstance(response, ModelResponse) or not isinstance(response.text, str):
            raise ModelCallError(f"{type(self).__name__}._generate must return a ModelResponse")
        return response

    def config_record(self, config: GenerationConfig | None = None) -> dict[str, Any]:
        """The ``config`` object stored with a candidate (candidate_schema.json)."""
        return {"provider": self.provider, **self._resolve_config(config).to_dict()}

    @abstractmethod
    def _generate(self, request: ModelRequest) -> ModelResponse:
        """Provider-specific call. Raise :class:`ModelCallError` on failure."""
