"""The endpoint reports the provider's cost and, on request, the usage of each model call (M166, defect 3)."""
from __future__ import annotations

import pytest
from test_context_window_unit import MODEL, server  # noqa: F401

from kairos import config
from kairos.extensions.channels import openai_api, openai_engine
from kairos.extensions.observability import inferenze

ASK = [{"role": "user", "content": "hello"}]


def _priced(prompt: int, cached: int, cost: float | None) -> dict:
    usage = {"prompt_tokens": prompt, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": cached}}
    return usage if cost is None else {**usage, "cost": cost}


def test_cost_and_calls_are_the_providers(server, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "SEGNALIBRO_FINE_PROMPT", True)  # two model calls for one answer
    first, second = _priced(100, 0, 0.25), _priced(100, 96, 0.5)
    server.usage = [first, second]
    usage = server.ask(ASK, usage={"calls": True})["usage"]
    assert len(server.prompts) == 2
    assert usage["cost"] == 0.75
    assert (usage["prompt_tokens"], usage["completion_tokens"]) == (200, 10)
    assert usage["prompt_tokens_details"] == {"cached_tokens": 96}
    assert [call["usage"] for call in usage["calls"]] == [first, second]
    assert {call["model"] for call in usage["calls"]} == {MODEL}


def test_a_partial_cost_is_not_reported_and_calls_are_opt_in(server, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "SEGNALIBRO_FINE_PROMPT", True)
    server.usage = [_priced(100, 0, 0.25), _priced(100, 96, None)]
    usage = server.ask(ASK)["usage"]
    assert usage["prompt_tokens"] == 200 and "cost" not in usage and "calls" not in usage


def test_stream_carries_the_cost(server):  # noqa: F811
    from fastapi.testclient import TestClient

    server.usage = [_priced(100, 0, 0.25)]
    with TestClient(openai_api.create_app()) as client:
        text = client.post("/v1/chat/completions", headers={"Authorization": "Bearer unit-key"}, json={
            "model": f"localrouter:{MODEL}", "messages": ASK, "stream": True,
            "stream_options": {"include_usage": True}}).text
    assert '"cost": 0.25' in text


@pytest.mark.parametrize("value", [True, {"other": True}, {"calls": 1}])
def test_unknown_usage_options_are_refused(value):
    assert "usage" in (openai_api._validate({"model": "m", "messages": list(ASK), "usage": value}) or "")


def test_each_response_of_a_tool_turn_reports_only_its_own_calls():
    execution = openai_engine.EngineExecution(None)
    with inferenze.capture_usage() as execution.usage:
        inferenze.record_response_usage({"usage": _priced(100, 0, 0.25)}, "m")
        first = openai_engine._usage(execution)
        inferenze.record_response_usage({"error": {"message": "refused"}}, "m")
        inferenze.record_response_usage({"usage": _priced(300, 100, 0.5)}, "m")
        second = openai_engine._usage(execution)
    assert (first["cost"], second["cost"]) == (0.25, 0.5)
    assert (second["prompt_tokens"], len(second["calls"])) == (300, 1)


def test_llama_server_timings_stand_in_for_missing_details():
    total = inferenze.sum_usage([{"usage": {"prompt_tokens": 100, "completion_tokens": 1},
                                  "timings": {"cache_n": 60, "prompt_n": 40}}])
    assert total["prompt_tokens_details"]["cached_tokens"] == 60


@pytest.mark.parametrize("first", [
    "drop", (200, b"<html>gateway</html>"), (502, b"<html>bad gateway</html>"),
    (500, b'{"error": {"message": "died halfway"}}')])
def test_a_call_that_left_without_a_price_leaves_no_total(server, monkeypatch, first):  # noqa: F811
    """The end-of-prompt bookmark fails, the answer is priced: the sum would be partial."""
    monkeypatch.setattr(config, "SEGNALIBRO_FINE_PROMPT", True)
    server.usage = [first, _priced(100, 0, 0.5)]
    usage = server.ask(ASK, usage={"calls": True})["usage"]
    assert "cost" not in usage and usage["prompt_tokens"] == 100
    assert [call["usage"] is None for call in usage["calls"]][0] is True and len(usage["calls"]) >= 2


def test_a_refused_call_costs_nothing(server, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "SEGNALIBRO_FINE_PROMPT", True)
    server.usage = [(400, b'{"error": {"message": "bad request"}}'), _priced(100, 0, 0.5)]
    usage = server.ask(ASK, usage={"calls": True})["usage"]
    assert usage["cost"] == 0.5 and len(usage["calls"]) == 1


@pytest.mark.parametrize("path", ["agno", "direct"])
def test_a_model_seen_nowhere_here_leaves_no_total(monkeypatch, path):
    from kairos.core import llm
    from kairos.extensions.providers import ollama  # noqa: F401  registers the provider

    monkeypatch.setattr(llm, "_run_agno", lambda *_a, **_k: "an answer")
    execution = openai_engine.EngineExecution(None)
    with inferenze.capture_usage() as execution.usage:
        inferenze.record_response_usage({"usage": _priced(100, 0, 0.25)}, "m")
        if path == "agno":
            llm.build_model("ollama:small")
        else:
            llm.complete_one("ollama:small", "hello")
        assert "cost" not in execution.usage and "cost" not in openai_engine._usage(execution)
        inferenze.record_response_usage({"usage": _priced(100, 0, 0.25)}, "m")
        assert "cost" not in execution.usage and "cost" not in openai_engine._usage(execution)


def test_engine_notes_are_not_model_calls():
    from kairos.extensions.observability import traccia_gusci

    with inferenze.capture_usage() as usage:
        traccia_gusci.registra_richiesta({"tipo": "strade_v2"}, {"ok": True}, url="kairos:strade_v2", ms=0.0)
        traccia_gusci.registra_richiesta({"model": "asked"}, {"usage": _priced(1, 0, 0.5)},
                                         url="http://server/v1/chat/completions", ms=0.0)
    assert [call["model"] for call in usage["calls"]] == ["asked"] and usage["cost"] == 0.5
