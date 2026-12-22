from __future__ import annotations

from agno.models.message import Message

from kairos.core import llm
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
