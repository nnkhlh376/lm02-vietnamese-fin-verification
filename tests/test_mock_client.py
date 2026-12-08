"""Tests for the deterministic offline MockModelClient."""

import socket
import traceback

import pytest

from src.generation import MockModelClient
from src.generation.model_client import (
    GenerationConfig,
    InvalidRequestError,
    ModelCallError,
    ModelClient,
)

Q1 = [{"role": "user", "content": "QA_0001: Doanh thu thuần năm 2023 tăng bao nhiêu phần trăm?"}]
Q2 = [{"role": "user", "content": "QA_0002: Biên lợi nhuận gộp năm 2024 là bao nhiêu?"}]


def test_is_a_model_client_marked_mock():
    client = MockModelClient()
    assert isinstance(client, ModelClient)
    assert client.provider == "mock"
    assert client.model_id.startswith("mock")
    assert client.config_record()["provider"] == "mock"


@pytest.mark.parametrize("model_id", ["gpt-x", "qwen2.5-3b", "", "MOCK"])
def test_non_mock_model_id_rejected(model_id):
    with pytest.raises(InvalidRequestError):
        MockModelClient(model_id)


def test_deterministic_across_calls_and_instances():
    a, b = MockModelClient(), MockModelClient()
    r1, r2, r3 = a.generate(Q1), a.generate(Q1), b.generate(Q1)
    assert r1 == r2 == r3
    assert r1.text.startswith("MOCK_RESPONSE sha256:")


def test_placeholder_differs_per_request_model_and_config():
    texts = {
        MockModelClient().generate(Q1).text,
        MockModelClient().generate(Q2).text,
        MockModelClient("mock-small").generate(Q1).text,
        MockModelClient().generate(Q1, GenerationConfig(seed=1)).text,
    }
    assert len(texts) == 4


def test_temperature_does_not_break_determinism():
    cfg = GenerationConfig(temperature=1.0)
    assert MockModelClient().generate(Q1, cfg) == MockModelClient().generate(Q1, cfg)


def test_rules_first_match_wins():
    client = MockModelClient(rules=[("QA_0001", "first"), ("Doanh thu", "second")], default="dflt")
    assert client.generate(Q1).text == "first"
    assert client.generate(Q1).extra["matched_rule"] == 0
    assert client.generate([{"role": "user", "content": "Doanh thu 2022"}]).text == "second"
    other = client.generate(Q2)
    assert other.text == "dflt" and other.extra["matched_rule"] is None


def test_rules_match_system_message_too():
    client = MockModelClient(rules=[("gen_v0", "from system")])
    msgs = [{"role": "system", "content": "prompt gen_v0"}, {"role": "user", "content": "x"}]
    assert client.generate(msgs).text == "from system"


def test_fail_rules_raise_and_take_precedence():
    client = MockModelClient(rules=[("QA_0001", "ok")], fail_rules=[("QA_0001", "rate limit")])
    with pytest.raises(ModelCallError, match="rate limit"):
        client.generate(Q1)
    assert client.generate(Q2).text.startswith("MOCK_RESPONSE")
    assert len(client.calls) == 2  # failed call is still recorded


@pytest.mark.parametrize(
    "kwargs",
    [
        {"rules": [("", "x")]},
        {"rules": [("a",)]},
        {"rules": [("a", 1)]},
        {"rules": ["a"]},
        {"fail_rules": [(None, "x")]},
        {"default": 5},
    ],
)
def test_bad_settings_rejected(kwargs):
    with pytest.raises(InvalidRequestError):
        MockModelClient(**kwargs)


def test_calls_are_recorded_exactly():
    client = MockModelClient()
    client.generate(Q1)
    client.generate(Q2, GenerationConfig(max_tokens=8))
    assert [c.messages[-1].content for c in client.calls] == [Q1[0]["content"], Q2[0]["content"]]
    assert client.calls[1].config.max_tokens == 8


def test_response_metadata():
    resp = MockModelClient(default="25%").generate(Q1)
    assert resp.model_id == "mock-model" and resp.provider == "mock"
    assert resp.finish_reason == "stop" and resp.latency_ms == 0.0
    assert resp.usage == {"prompt_chars": len(Q1[0]["content"]), "completion_chars": 3}
    assert resp.request_fingerprint == MockModelClient().build_request(Q1).fingerprint()


def test_runs_fully_offline(monkeypatch):
    """No network access is possible during a mock call (no paid API calls in tests)."""

    def blocked(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    assert MockModelClient(default="ok").generate(Q1).text == "ok"


def test_does_not_read_environment(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "should-not-matter")
    with_env = MockModelClient().generate(Q1)
    monkeypatch.delenv("OPENAI_API_KEY")
    assert MockModelClient().generate(Q1) == with_env


SENTINEL = "LEAK-SENTINEL-7f3a9c"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"model_id": SENTINEL},
        {"rules": 5},
        {"rules": SENTINEL},
        {"rules": [(SENTINEL,)]},
        {"rules": [(SENTINEL, 7)]},
        {"fail_rules": [("", SENTINEL)]},
        {"default": [SENTINEL]},
        {"default_config": {"temperature": SENTINEL}},
    ],
    ids=["model_id", "rules_int", "rules_str", "rule_1tuple", "rule_non_str", "fail_rule_empty",
         "default_list", "default_config_dict"],
)
def test_rejected_settings_not_echoed(kwargs):
    with pytest.raises(InvalidRequestError) as excinfo:
        MockModelClient(**kwargs)
    rendered = "".join(traceback.format_exception(excinfo.value))
    assert SENTINEL not in str(excinfo.value) and SENTINEL not in rendered


def test_mock_fingerprint_includes_provider():
    resp = MockModelClient().generate(Q1)
    assert MockModelClient().calls == []
    request = MockModelClient().build_request(Q1)
    assert request.provider == "mock"
    assert resp.request_fingerprint == request.fingerprint()
