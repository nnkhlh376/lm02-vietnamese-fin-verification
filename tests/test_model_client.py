"""Tests for the shared ModelClient interface (src/generation/model_client.py)."""

import hashlib
import json
import math
import traceback
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from src.generation.model_client import (
    MAX_TOKENS_MAX,
    SEED_MAX,
    TEMPERATURE_MAX,
    GenerationConfig,
    InvalidRequestError,
    Message,
    ModelCallError,
    ModelClient,
    ModelRequest,
    ModelResponse,
)

ROOT = Path(__file__).resolve().parents[1]
USER = [{"role": "user", "content": "Doanh thu thuần năm 2023 là bao nhiêu?"}]


class EchoClient(ModelClient):
    """Minimal adapter used to test the base-class contract."""

    provider = "echo"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.seen = []

    def _generate(self, request):
        self.seen.append(request)
        return ModelResponse(
            text=request.messages[-1].content,
            model_id=self.model_id,
            provider=self.provider,
            request_fingerprint=request.fingerprint(),
        )


def test_base_class_is_abstract():
    with pytest.raises(TypeError):
        ModelClient("x")


def test_subclass_without_provider_rejected():
    class NoProvider(ModelClient):
        def _generate(self, request):  # pragma: no cover
            raise AssertionError

    with pytest.raises(TypeError):
        NoProvider("x")


@pytest.mark.parametrize("model_id", ["", "   ", None, 3])
def test_model_id_required(model_id):
    with pytest.raises(InvalidRequestError):
        EchoClient(model_id)


def test_generate_passes_messages_through_unchanged():
    client = EchoClient("echo-1")
    msgs = [{"role": "system", "content": "Bạn là trợ lý."}, *USER]
    resp = client.generate(msgs)
    assert resp.text == USER[0]["content"]
    assert resp.model_id == "echo-1" and resp.provider == "echo"
    sent = client.seen[0]
    assert [(m.role, m.content) for m in sent.messages] == [(m["role"], m["content"]) for m in msgs]
    assert sent.config == GenerationConfig()


def test_message_objects_and_dicts_are_equivalent():
    client = EchoClient("echo-1")
    a = client.build_request(USER)
    b = client.build_request([Message("user", USER[0]["content"])])
    assert a == b


@pytest.mark.parametrize(
    "messages",
    [
        [],
        "just a string",
        {"role": "user", "content": "x"},
        [{"role": "system", "content": "no user turn"}],
        [{"role": "tool", "content": "x"}],
        [{"role": "user", "content": 5}],
        [{"role": "user"}],
        [{"role": "user", "content": "x", "gold": "y"}],
        [("user", "x")],
    ],
    ids=["empty", "str", "dict", "no_user", "bad_role", "non_str", "no_content", "extra_key", "tuple"],
)
def test_malformed_messages_rejected(messages):
    with pytest.raises(InvalidRequestError):
        EchoClient("echo-1").generate(messages)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"temperature": -0.1},
        {"temperature": float("nan")},
        {"temperature": "0"},
        {"temperature": True},
        {"max_tokens": 0},
        {"max_tokens": 1.5},
        {"top_p": 0},
        {"top_p": 1.5},
        {"seed": 1.0},
        {"seed": True},
    ],
    ids=lambda k: f"{next(iter(k))}={next(iter(k.values()))!r}",
)
def test_invalid_config_rejected(kwargs):
    with pytest.raises(InvalidRequestError):
        GenerationConfig(**kwargs)


def test_invalid_request_error_is_value_error():
    assert issubclass(InvalidRequestError, ValueError)


def test_per_call_config_overrides_default():
    client = EchoClient("echo-1", default_config=GenerationConfig(temperature=0.7))
    client.generate(USER)
    client.generate(USER, GenerationConfig(temperature=0.0, seed=1))
    assert client.seen[0].config.temperature == 0.7
    assert client.seen[1].config == GenerationConfig(temperature=0.0, seed=1)


def test_bad_adapter_response_is_reported():
    class Broken(EchoClient):
        def _generate(self, request):
            return "plain string"

    with pytest.raises(ModelCallError):
        Broken("b").generate(USER)


def test_fingerprint_is_stable_and_sensitive():
    cfg = GenerationConfig()
    base = ModelRequest("p", "m", (Message("user", "a"),), cfg)
    assert base.fingerprint() == ModelRequest("p", "m", (Message("user", "a"),), GenerationConfig()).fingerprint()
    assert base.fingerprint().startswith("sha256:") and len(base.fingerprint()) == 7 + 64
    variants = [
        ModelRequest("p2", "m", base.messages, cfg),
        ModelRequest("p", "m2", base.messages, cfg),
        ModelRequest("p", "m", (Message("user", "b"),), cfg),
        ModelRequest("p", "m", (Message("system", "a"),), cfg),
        ModelRequest("p", "m", base.messages, GenerationConfig(temperature=0.5)),
        ModelRequest("p", "m", base.messages, GenerationConfig(seed=1)),
    ]
    assert len({base.fingerprint(), *(v.fingerprint() for v in variants)}) == 7


def test_fingerprint_known_value():
    """Pins the serialization so fingerprints stay comparable across versions and machines."""
    req = ModelRequest("p", "m", (Message("user", "Doanh thu"),), GenerationConfig())
    blob = json.dumps(
        {
            "config": {"max_tokens": 512, "seed": None, "temperature": 0.0, "top_p": None},
            "fingerprint_version": "request/v1",
            "messages": [{"content": "Doanh thu", "role": "user"}],
            "model_id": "m",
            "provider": "p",
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    assert req.fingerprint() == "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


def test_config_record_matches_candidate_schema():
    schema = json.loads((ROOT / "schemas" / "candidate_schema.json").read_text(encoding="utf-8"))
    v = Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/generation_config"})
    client = EchoClient("echo-1")
    for cfg in (None, GenerationConfig(temperature=0.3, max_tokens=64, top_p=0.9, seed=7)):
        record = client.config_record(cfg)
        assert record["provider"] == "echo"
        assert not list(v.iter_errors(record)), record


# --- m1: public-boundary validation -------------------------------------------

SENTINEL = "LEAK-SENTINEL-7f3a9c"


def _assert_no_echo(excinfo):
    rendered = "".join(traceback.format_exception(excinfo.value))
    for text in (str(excinfo.value), repr(excinfo.value), rendered):
        assert SENTINEL not in text


@pytest.mark.parametrize(
    "config",
    [{"temperature": 0.0}, {"SENTINEL": SENTINEL}, SENTINEL, 0, [GenerationConfig()]],
    ids=["dict", "dict_sentinel", "str", "int", "list"],
)
def test_non_config_rejected_at_every_entry_point(config):
    client = EchoClient("echo-1")
    for call in (
        lambda: client.generate(USER, config),
        lambda: client.build_request(USER, config),
        lambda: client.config_record(config),
        lambda: EchoClient("echo-1", default_config=config),
    ):
        with pytest.raises(InvalidRequestError) as excinfo:
            call()
        _assert_no_echo(excinfo)
    assert client.seen == []  # nothing reached the provider


def test_none_config_means_default():
    cfg = GenerationConfig(temperature=0.4)
    client = EchoClient("echo-1", default_config=cfg)
    assert client.default_config is cfg
    assert client.build_request(USER, None).config is cfg
    assert client.config_record(None) == client.config_record(cfg)
    assert EchoClient("echo-1", default_config=None).default_config == GenerationConfig()


@pytest.mark.parametrize(
    "messages",
    [5, None, 3.5, SENTINEL, SENTINEL.encode(), bytearray(b"x"), {"role": "user", "content": SENTINEL}],
    ids=["int", "none", "float", "str", "bytes", "bytearray", "mapping"],
)
def test_non_sequence_messages_rejected(messages):
    with pytest.raises(InvalidRequestError) as excinfo:
        EchoClient("echo-1").generate(messages)
    _assert_no_echo(excinfo)


def test_message_iterables_accepted():
    client = EchoClient("echo-1")
    as_list = client.build_request(USER)
    assert client.build_request(tuple(USER)) == as_list
    assert client.build_request(m for m in USER) == as_list


@pytest.mark.parametrize(
    "bad_message",
    [
        {"role": SENTINEL, "content": "x"},
        {"role": "user", "content": "x", SENTINEL: SENTINEL},
        {"role": "user", "content": [SENTINEL]},
        {"role": ["user"], "content": SENTINEL},
        (SENTINEL, SENTINEL),
        SENTINEL,
    ],
    ids=["bad_role", "extra_key", "list_content", "list_role", "tuple", "str"],
)
def test_rejected_messages_are_not_echoed(bad_message):
    with pytest.raises(InvalidRequestError) as excinfo:
        EchoClient("echo-1").generate([{"role": "user", "content": "ok"}, bad_message])
    _assert_no_echo(excinfo)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"temperature": SENTINEL},
        {"max_tokens": SENTINEL},
        {"top_p": SENTINEL},
        {"seed": SENTINEL},
        {"temperature": 2.0001},
        {"temperature": 1e308},
        {"temperature": 10**400},
        {"temperature": -1e-12},
        {"temperature": float("inf")},
        {"max_tokens": 2**31},
        {"max_tokens": 10**30},
        {"max_tokens": -5},
        {"top_p": float("inf")},
        {"top_p": float("nan")},
        {"top_p": -0.0},
        {"top_p": 10**400},
        {"seed": -1},
        {"seed": 2**63},
        {"seed": 10**400},
    ],
    ids=lambda k: f"{next(iter(k))}-{type(next(iter(k.values()))).__name__}-{len(str(next(iter(k.values()))))}",
)
def test_invalid_or_oversized_numbers_rejected_consistently(kwargs):
    with pytest.raises(InvalidRequestError) as excinfo:
        GenerationConfig(**kwargs)
    assert type(excinfo.value) is InvalidRequestError
    _assert_no_echo(excinfo)
    # Never echoes a rejected number either (e.g. a 400-digit integer).
    assert str(next(iter(kwargs.values()))) not in str(excinfo.value)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"temperature": TEMPERATURE_MAX},
        {"temperature": 0},
        {"max_tokens": 1},
        {"max_tokens": MAX_TOKENS_MAX},
        {"top_p": 1},
        {"top_p": 1e-9},
        {"seed": 0},
        {"seed": SEED_MAX},
    ],
)
def test_boundary_values_accepted(kwargs):
    GenerationConfig(**kwargs)


def test_rejected_model_id_not_echoed():
    with pytest.raises(InvalidRequestError) as excinfo:
        EchoClient(" " * 3)
    _assert_no_echo(excinfo)


def test_model_request_validates_its_fields():
    msgs = (Message("user", "a"),)
    for args in (
        ("", "m", msgs, GenerationConfig()),
        ("p", "", msgs, GenerationConfig()),
        ("p", "m", [Message("user", "a")], GenerationConfig()),
        ("p", "m", ({"role": "user", "content": SENTINEL},), GenerationConfig()),
        ("p", "m", msgs, {"temperature": 0}),
    ):
        with pytest.raises(InvalidRequestError) as excinfo:
            ModelRequest(*args)
        _assert_no_echo(excinfo)


# --- m2: fingerprint canonicalization ----------------------------------------


_DEFAULT_MSGS = (Message("user", "a"),)


def _fp(config, provider="p", model_id="m", messages=_DEFAULT_MSGS):
    return ModelRequest(provider, model_id, messages, config).fingerprint()


@pytest.mark.parametrize(
    "variants",
    [
        [{"temperature": 0}, {"temperature": 0.0}, {"temperature": -0.0}, {}],
        [{"temperature": 1}, {"temperature": 1.0}],
        [{"top_p": 1}, {"top_p": 1.0}],
    ],
    ids=["temperature_zero", "temperature_one", "top_p_one"],
)
def test_equivalent_numbers_give_identical_configs_and_fingerprints(variants):
    configs = [GenerationConfig(**v) for v in variants]
    assert len({_fp(c) for c in configs}) == 1
    assert len({json.dumps(c.to_dict(), sort_keys=True) for c in configs}) == 1
    assert all(c == configs[0] for c in configs)


def test_canonical_zero_is_positive_float():
    cfg = GenerationConfig(temperature=-0.0)
    assert type(cfg.temperature) is float
    assert math.copysign(1.0, cfg.temperature) == 1.0
    assert type(GenerationConfig(temperature=1).temperature) is float
    assert type(GenerationConfig(top_p=1).top_p) is float


@pytest.mark.parametrize(
    "a, b",
    [
        ({"temperature": 0.0}, {"temperature": 0.1}),
        ({"temperature": 0.0}, {"temperature": 1e-9}),
        ({"seed": None}, {"seed": 0}),
        ({"top_p": None}, {"top_p": 1.0}),
        ({"max_tokens": 512}, {"max_tokens": 513}),
    ],
)
def test_meaningfully_different_configs_differ(a, b):
    assert _fp(GenerationConfig(**a)) != _fp(GenerationConfig(**b))


def test_message_text_is_not_normalized():
    """Different code-point sequences are different prompts to a model (e.g. NFC vs NFD Vietnamese)."""
    nfc, nfd = "Doanh thu thu\u1ea7n", "Doanh thu thu\u00e2\u0300n"
    assert _fp(GenerationConfig(), messages=(Message("user", nfc),)) != _fp(
        GenerationConfig(), messages=(Message("user", nfd),)
    )


def test_provider_identity_is_kept():
    class OtherProvider(EchoClient):
        provider = "other"

    a, b = EchoClient("shared-model"), OtherProvider("shared-model")
    ra, rb = a.generate(USER), b.generate(USER)
    assert (ra.provider, rb.provider) == ("echo", "other")
    assert ra.request_fingerprint != rb.request_fingerprint
    assert a.seen[0].provider == "echo"
    assert a.config_record()["provider"] == "echo"
