from __future__ import annotations

import httpx
import pytest
from agno.exceptions import ModelProviderError
from agno.models.message import Message

from kairos.core import llm
from kairos.extensions.providers import openrouter
from kairos.extensions.providers.openrouter import OpenRouterGusci


def _formatta(model_id: str, messages: list[Message]) -> list[dict]:
    return OpenRouterGusci(id=model_id, api_key="test")._format_all_messages(messages)


def _segni(formati: list[dict]) -> list[int]:
    return [i for i, f in enumerate(formati)
            for b in (f["content"] if isinstance(f.get("content"), list) else [])
            if isinstance(b, dict) and "cache_control" in b]


def _storia(system: str) -> list[Message]:
    return [
        Message(role="system", content=system),
        Message(role="user", content="do the task"),
        Message(role="assistant", content="", tool_calls=[{
            "id": "call_1", "type": "function", "function": {"name": "bash", "arguments": "{\"command\":\"ls\"}"}}]),
        Message(role="tool", tool_call_id="call_1", content="a.mp4\n"),
    ]


def test_anthropic_marks_the_last_message_like_pi():
    formati = _formatta("anthropic/claude-opus-5.5", _storia("system prompt"))
    assert formati[-1]["content"] == [
        {"type": "text", "text": "a.mp4\n", "cache_control": {"type": "ephemeral"}}]
    assert _segni(formati)[0] == 0 and _segni(formati)[-1] == len(formati) - 1


def test_never_more_than_four_breakpoints():
    system = llm.SEPARATORE_GUSCI.join(f"guscio {i}" for i in range(6))
    formati = _formatta("anthropic/claude-opus-5.5", _storia(system))
    segni = _segni(formati)
    assert len(segni) == 4 and segni[-1] == len(formati) - 1


def test_self_caching_providers_untouched():
    formati = _formatta("openai/gpt-5", _storia("system prompt"))
    assert formati[-1]["content"] == "a.mp4\n" and _segni(formati) == []


def _in_flight_402(reason: str = "in_flight_budget_exhausted", retry_after: str | None = "120") -> dict:
    metadata = {"reason": reason, "limit_source": "openrouter_in_flight_budget",
                "headers": {"Retry-After": retry_after} if retry_after else {}}
    return {"error": {"message": "This request would exceed your available credits given your "
                      "current in-flight requests.", "code": 402, "metadata": metadata}}


def _model_with_replies(replies: list[httpx.Response]) -> tuple[OpenRouterGusci, list[int]]:
    """Real openai client on a mock transport: the 402 crosses the same parsing as in production."""
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return replies[min(len(calls), len(replies)) - 1]

    model = OpenRouterGusci(id="openai/gpt-5", api_key="test", base_url="http://openrouter.test/v1",
                            max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    return model, calls


_OK = {"id": "x", "object": "chat.completion", "created": 0, "model": "openai/gpt-5",
       "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "done"}}]}


def _invoke(model: OpenRouterGusci):
    return model.invoke(messages=[Message(role="user", content="hi")], assistant_message=Message(role="assistant"))


def test_in_flight_402_waits_retry_after_and_retries(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(openrouter.time, "sleep", waits.append)
    model, calls = _model_with_replies([httpx.Response(402, json=_in_flight_402(), headers={"Retry-After": "120"}),
                                        httpx.Response(402, json=_in_flight_402(retry_after="999")),
                                        httpx.Response(200, json=_OK)])
    assert _invoke(model).content == "done"
    assert len(calls) == 3 and waits == [120.0, 180.0]


def test_in_flight_402_gives_up_after_three_retries(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(openrouter.time, "sleep", waits.append)
    model, calls = _model_with_replies([httpx.Response(402, json=_in_flight_402(retry_after=None))])
    with pytest.raises(ModelProviderError):
        _invoke(model)
    assert len(calls) == 4 and waits == [30.0, 30.0, 30.0]


def test_other_402_stays_fatal(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(openrouter.time, "sleep", waits.append)
    credit = {"error": {"message": "Insufficient credits. Add more using https://openrouter.ai/settings/credits",
                        "code": 402}}
    model, calls = _model_with_replies([httpx.Response(402, json=credit)])
    with pytest.raises(ModelProviderError, match="Insufficient credits"):
        _invoke(model)
    model, calls2 = _model_with_replies([httpx.Response(402, json=_in_flight_402(reason="other"))])
    with pytest.raises(ModelProviderError):
        _invoke(model)
    assert len(calls) == 1 and len(calls2) == 1 and waits == []
