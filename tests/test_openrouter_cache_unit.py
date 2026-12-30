from __future__ import annotations

import contextvars
import dataclasses
import json

import httpx
import pytest
from agno.agent import Agent
from agno.exceptions import ModelProviderError
from agno.models.message import Message

from kairos import config
from kairos.core import context, gusci, llm
from kairos.extensions.daimones.core.ciclope import ciclope
from kairos.extensions.providers import openrouter
from kairos.extensions.providers.api_http import client_api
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


def _reply(message: dict) -> httpx.Response:
    reason = "tool_calls" if message.get("tool_calls") else "stop"
    return httpx.Response(200, json={
        "id": "x", "object": "chat.completion", "created": 0, "model": "m",
        "choices": [{"index": 0, "finish_reason": reason,
                     "message": {"role": "assistant", "content": None, "refusal": None, "reasoning": None, **message}}]})


def _call(call_id: str, path: str) -> dict:
    return {"type": "function", "index": 0, "id": call_id,
            "function": {"name": "look", "arguments": json.dumps({"path": path})}}


def _run_with_ciclope(monkeypatch, model_id: str, wake_after: int, prefix: str = "call_") -> list[dict]:
    """A worker on the real OpenRouter model and transport hooks; the Ciclope wakes inside a tool call."""
    monkeypatch.setattr(openrouter, "_api_key", lambda: "test")
    monkeypatch.setattr(config, "SCATOLA_NERA", False)
    monkeypatch.setattr(config, "livello_sicurezza", lambda: "aperto")
    sent: list[dict] = []
    details = [{"type": "reasoning.encrypted", "data": "abc", "format": "f", "id": "rs_1", "index": 0}]
    worker = iter([
        {"tool_calls": [_call(prefix + "a", "1")], "reasoning_details": details},
        {"tool_calls": [_call(prefix + "b", "2"), _call(prefix + "c", "3")], "reasoning_details": details},
        {"content": "done"},
    ])

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body)
        if body.get("tool_choice") == "none":
            return _reply({"content": '{"outcome": "advance", "reason": "ok"}'})
        return _reply(next(worker))

    monkeypatch.setattr(openrouter, "client_api", lambda **_: client_api(transport=httpx.MockTransport(handler)))
    done: list[str] = []

    def look(path: str) -> str:
        """Look at a path."""
        result = f"content of {path}"
        gusci.accoda_risultato_strumento(result)
        done.append(path)
        if len(done) == wake_after:
            ciclope._chiedi_libero(ciclope._SYSTEM, "judge")
        return result

    monkeypatch.setattr(context, "strumenti_di_testa", lambda *a, **k: [look])
    model = llm.build_model("openrouter:" + model_id)
    model = dataclasses.replace(model, extra_body={"reasoning_effort": "high"}, max_tokens=9000)
    llm._osserva_avanzamento(model)

    def turn() -> None:
        gusci.ULTIMA_CHIAMATA_DAIMON.set(None)
        gusci.ULTIMA_RICHIESTA_MODELLO.set(None)
        agent = Agent(model=model, system_message="A\n\nB", tools=[look])
        assert agent.run("the task").content.endswith("done")

    contextvars.copy_context().run(turn)
    return sent


@pytest.mark.parametrize("model_id", ["openai/gpt-6.3-astra", "anthropic/claude-opus-5.5"])
@pytest.mark.parametrize("prefix", ["call_", "toolu_"])
@pytest.mark.parametrize("wake_after", [1, 2, 3])
def test_ciclope_continues_the_worker_call_on_the_cloud(monkeypatch, model_id, prefix, wake_after):
    """R6b on the wire: same parameters, same messages up to the new tool results, every call answered."""
    sent = _run_with_ciclope(monkeypatch, model_id, wake_after, prefix)
    position = next(i for i, body in enumerate(sent) if body.get("tool_choice") == "none")
    judge, following = sent[position], sent[position + 1]

    def bare(messages: list[dict]) -> list[dict]:
        """Cache marks are not content: the provider compares the text."""
        return [{**m, "content": "".join(b["text"] for b in m["content"])}
                if isinstance(m.get("content"), list) else m for m in messages]

    fixed = {key: value for key, value in judge.items() if key not in ("messages", "tool_choice")}
    assert fixed == {key: value for key, value in following.items() if key not in ("messages", "tool_choice")}
    assert judge["reasoning_effort"] == "high"
    messages, after = bare(judge["messages"]), bare(following["messages"])
    last = max(i for i, m in enumerate(messages) if m["role"] == "assistant")
    assert messages[:last + 1] == after[:last + 1]
    assert messages[last]["reasoning_details"]
    calls = [call["id"] for call in messages[last]["tool_calls"]]
    assert [m["tool_call_id"] for m in messages[last + 1:-1]] == calls
    ready = 1 if wake_after < 3 else 2  # results already in stay as the worker will see them
    assert messages[last + 1:last + 1 + ready] == after[last + 1:last + 1 + ready]
    # Inside a tool result the question reads as data, and the model answers as the worker.
    assert messages[-1]["role"] == "user"
    assert "judge" in messages[-1]["content"]


def test_protected_mode_keeps_no_placeholder_conversation(monkeypatch):
    monkeypatch.setattr(config, "SCATOLA_NERA", False)
    monkeypatch.setattr(config, "livello_sicurezza", lambda: "protetto")
    token = gusci.ULTIMA_RICHIESTA_MODELLO.set(None)
    try:
        with client_api(transport=httpx.MockTransport(lambda request: _reply({"content": "hi"}))) as client:
            client.post("https://x.test/v1/chat/completions", json={"model": "m", "messages": []})
        assert gusci.ULTIMA_RICHIESTA_MODELLO.get() is None
    finally:
        gusci.ULTIMA_RICHIESTA_MODELLO.reset(token)
