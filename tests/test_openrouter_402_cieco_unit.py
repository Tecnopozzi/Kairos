"""Blind test: OpenRouter in-flight budget 402 is waited out; other errors are not."""
from __future__ import annotations


import httpx
import pytest
from agno.models.message import Message

from kairos.extensions.providers import openrouter as provider
from kairos.extensions.providers.openrouter import OpenRouterGusci

_IN_FLIGHT = {"error": {
    "message": "This request would exceed your available credits given your current in-flight "
               "requests. Retry after in-flight requests settle, or add credits.",
    "code": 402,
    "metadata": {"reason": "in_flight_budget_exhausted", "limit_source": "openrouter_in_flight_budget",
                 "headers": {"Retry-After": "120"}}}}
_OK = {"id": "gen-1", "object": "chat.completion", "created": 1, "model": "openai/gpt-5",
       "choices": [{"index": 0, "finish_reason": "stop",
                    "message": {"role": "assistant", "content": "model answer"}}],
       "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}}


def _err(status: int, body: dict, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(status, json=body, headers=headers or {})


def _in_flight() -> httpx.Response:
    return _err(402, _IN_FLIGHT, {"Retry-After": "120"})


class _Server:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        r = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        return r() if callable(r) else httpx.Response(r.status_code, content=r.content, headers=r.headers)


@pytest.fixture
def sleeps(monkeypatch):
    waited: list[float] = []
    monkeypatch.setattr(provider.time, "sleep", lambda s: waited.append(float(s)))
    return waited


def _invoke(server: _Server):
    model = OpenRouterGusci(id="openai/gpt-5", api_key="test", max_retries=0,
                            http_client=httpx.Client(transport=httpx.MockTransport(server)))
    return model.invoke(messages=[Message(role="user", content="hi")],
                        assistant_message=Message(role="assistant"))


def test_in_flight_402_waits_and_retries_then_succeeds(sleeps):
    server = _Server([_in_flight, _in_flight, lambda: httpx.Response(200, json=_OK)])
    resp = _invoke(server)
    assert resp.content == "model answer"
    assert server.calls == 3
    assert len(sleeps) == 2
    # about Retry-After (120 s), capped at a few minutes
    assert all(60 <= s <= 300 for s in sleeps), sleeps


def test_in_flight_402_forever_fails_after_bounded_attempts(sleeps):
    server = _Server([_in_flight])
    with pytest.raises(Exception):
        _invoke(server)
    assert 2 <= server.calls <= 10, server.calls
    assert sleeps and all(s <= 300 for s in sleeps)
    assert sum(sleeps) <= 30 * 60


def test_in_flight_retry_after_is_capped(sleeps):
    huge = lambda: _err(402, {"error": {**_IN_FLIGHT["error"], "metadata": {
        **_IN_FLIGHT["error"]["metadata"], "headers": {"Retry-After": "86400"}}}},
        {"Retry-After": "86400"})
    server = _Server([huge, lambda: httpx.Response(200, json=_OK)])
    assert _invoke(server).content == "model answer"
    assert sleeps and max(sleeps) <= 300, sleeps


@pytest.mark.parametrize("body", [
    {"error": {"message": "Insufficient credits", "code": 402}},
    {"error": {"message": "Insufficient credits", "code": 402, "metadata": {"reason": "other_reason"}}},
])
def test_other_402_fails_at_once(sleeps, body):
    server = _Server([lambda: _err(402, body, {"Retry-After": "120"})])
    with pytest.raises(Exception):
        _invoke(server)
    assert server.calls == 1
    assert sleeps == []


@pytest.mark.parametrize("status", [400, 500])
def test_other_errors_not_retried_by_402_logic(sleeps, status):
    server = _Server([lambda: _err(status, {"error": {"message": "boom", "code": status}})])
    with pytest.raises(Exception):
        _invoke(server)
    assert server.calls == 1
    assert sleeps == []
