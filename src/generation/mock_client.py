"""Deterministic, offline mock of :class:`ModelClient` (issue #4).

Lets the generator, parser, B1 judge and evaluator be developed and tested
without GPUs, API keys or paid calls.

Behaviour:

* The response is a pure function of the request (messages and config) and
  of the mock's own settings. It never reads files, environment variables or
  the network, and never uses randomness or the clock.
* Routing: the first rule whose substring occurs in the prompt text decides
  the response. Prompt text is all message contents joined with newlines.
  ``fail_rules`` are checked before ``rules`` and raise
  :class:`ModelCallError`, to test error handling.
* No rule matches: ``default`` if given, otherwise a placeholder that
  contains the request fingerprint (deterministic, and different for
  different requests).
* Every request is appended to :attr:`MockModelClient.calls`, so tests can
  assert exactly what a caller sent to the model.
* ``model_id`` must start with ``mock`` and ``provider`` is ``"mock"``, so a
  mock output can never be mistaken for a natural candidate of a real model.
"""

from __future__ import annotations

from collections.abc import Iterable

from src.generation.model_client import (
    GenerationConfig,
    InvalidRequestError,
    ModelCallError,
    ModelClient,
    ModelRequest,
    ModelResponse,
)

MOCK_PREFIX = "mock"


def _rule_list(rules: Iterable[tuple[str, str]] | None, name: str) -> tuple[tuple[str, str], ...]:
    # Error messages give the position and type only, never the rule text.
    if rules is None:
        return ()
    if isinstance(rules, (str, bytes, bytearray)):
        raise InvalidRequestError(f"{name} must be a sequence of pairs, got {type(rules).__name__}")
    try:
        out = tuple(rules)
    except TypeError:
        raise InvalidRequestError(
            f"{name} must be a sequence of pairs, got {type(rules).__name__}"
        ) from None
    for i, rule in enumerate(out):
        if (
            not isinstance(rule, tuple)
            or len(rule) != 2
            or not all(isinstance(x, str) for x in rule)
            or not rule[0]
        ):
            raise InvalidRequestError(
                f"{name}[{i}] must be a (non-empty substring, text) pair of strings"
            )
    return out


class MockModelClient(ModelClient):
    provider = "mock"

    def __init__(
        self,
        model_id: str = "mock-model",
        *,
        rules: Iterable[tuple[str, str]] | None = None,
        default: str | None = None,
        fail_rules: Iterable[tuple[str, str]] | None = None,
        default_config: GenerationConfig | None = None,
    ) -> None:
        if not isinstance(model_id, str) or not model_id.startswith(MOCK_PREFIX):
            raise InvalidRequestError(f"mock model_id must be a string starting with {MOCK_PREFIX!r}")
        if default is not None and not isinstance(default, str):
            raise InvalidRequestError(f"default must be a string or None, got {type(default).__name__}")
        super().__init__(model_id, default_config)
        self.rules = _rule_list(rules, "rules")
        self.fail_rules = _rule_list(fail_rules, "fail_rules")
        self.default = default
        self.calls: list[ModelRequest] = []

    @staticmethod
    def prompt_text(request: ModelRequest) -> str:
        return "\n".join(m.content for m in request.messages)

    def _generate(self, request: ModelRequest) -> ModelResponse:
        self.calls.append(request)
        prompt = self.prompt_text(request)
        fingerprint = request.fingerprint()

        for needle, error_message in self.fail_rules:
            if needle in prompt:
                raise ModelCallError(f"simulated failure: {error_message}")

        matched = None
        text = None
        for i, (needle, response) in enumerate(self.rules):
            if needle in prompt:
                matched, text = i, response
                break
        if text is None:
            text = self.default if self.default is not None else f"MOCK_RESPONSE {fingerprint}"

        return ModelResponse(
            text=text,
            model_id=self.model_id,
            provider=self.provider,
            request_fingerprint=fingerprint,
            finish_reason="stop",
            usage={"prompt_chars": len(prompt), "completion_chars": len(text)},
            latency_ms=0.0,
            extra={"matched_rule": matched},
        )
