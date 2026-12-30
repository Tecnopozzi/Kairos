"""The endpoint's usage sums provider-reported tokens for cloud providers too, black box off."""
from __future__ import annotations

import logging
import socket
from types import SimpleNamespace

import httpx
import httpx2
import pytest
from agno.models.message import Message
from fastapi.testclient import TestClient

from kairos import config
from kairos.extensions.observability import inferenze
from kairos.extensions.providers import anthropic, google, groq, ollama, openai, openrouter


def _openai_body(usage: dict) -> dict:
    return {"id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "ok"}}],
            "usage": usage}


_OPENAI = _openai_body({"prompt_tokens": 100, "completion_tokens": 7, "total_tokens": 107,
                        "prompt_tokens_details": {"cached_tokens": 60}})
# OpenRouter adds cost and cache writes to the OpenAI shape.
_OPENROUTER = _openai_body({"prompt_tokens": 50, "completion_tokens": 5, "total_tokens": 55, "cost": 0.001,
                            "prompt_tokens_details": {"cached_tokens": 40, "cache_write_tokens": 10}})
# Anthropic: input_tokens excludes cache reads and writes.
_ANTHROPIC = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-x",
              "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "stop_sequence": None,
              "usage": {"input_tokens": 10, "output_tokens": 4,
                        "cache_read_input_tokens": 80, "cache_creation_input_tokens": 20}}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise OSError("network disabled in unit tests")
    connect = socket.socket.connect

    def loopback_only(self, address):
        # On Windows asyncio builds its own wake-up socket pair by connecting to 127.0.0.1.
        return connect(self, address) if address[0] in ("127.0.0.1", "::1") else refuse()
    monkeypatch.setattr(socket.socket, "connect", loopback_only)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.fixture
def wire(monkeypatch):
    """Every httpx transport answers from here: no network, whichever client the provider builds."""
    bodies: list[dict] = []
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request",
                        lambda self, request: httpx.Response(200, json=bodies[0]))
    # anthropic>=1.17 ships its own httpx fork.
    monkeypatch.setattr(httpx2.HTTPTransport, "handle_request",
                        lambda self, request: httpx2.Response(200, json=bodies[0]))
    monkeypatch.setattr(config, "SCATOLA_NERA", False)
    return bodies


def _totals(usage: dict) -> dict:
    return {key: value for key, value in usage.items() if key != 'calls'}


def _invoke(module, name: str, monkeypatch) -> None:
    if hasattr(module, "_api_key"):
        monkeypatch.setattr(module, "_api_key", lambda: "test-key")
    else:
        from kairos.extensions.daimones.core.cliduco import cliduco
        monkeypatch.setattr(cliduco, "chiave", lambda _provider: "test-key")
    module._build_model(name).invoke(messages=[Message(role="user", content="hi")],
                                     assistant_message=Message(role="assistant"))


@pytest.mark.parametrize("module", [openai, openrouter, groq, google, ollama])
def test_openai_shapes_are_summed_over_calls(module, wire, monkeypatch):
    wire.append(_OPENROUTER if module is openrouter else _OPENAI)
    expected = wire[0]["usage"]
    with inferenze.capture_usage() as usage:
        _invoke(module, "m", monkeypatch)
        _invoke(module, "m", monkeypatch)
    assert usage["prompt_tokens"] == 2 * expected["prompt_tokens"]
    assert usage["completion_tokens"] == 2 * expected["completion_tokens"]
    assert usage["total_tokens"] == 2 * expected["total_tokens"]
    assert usage["prompt_tokens_details"]["cached_tokens"] == 2 * expected["prompt_tokens_details"]["cached_tokens"]


def test_anthropic_shape_counts_cache_reads_and_writes_in_prompt(wire, monkeypatch):
    wire.append(_ANTHROPIC)
    with inferenze.capture_usage() as usage:
        _invoke(anthropic, "claude-x", monkeypatch)
        _invoke(anthropic, "claude-x", monkeypatch)
    assert _totals(usage) == {"prompt_tokens": 220, "completion_tokens": 8, "total_tokens": 228,
                     "prompt_tokens_details": {"cached_tokens": 160},
                     "completion_tokens_details": {"reasoning_tokens": 0}}


def test_no_capture_no_count(wire, monkeypatch):
    wire.append(_OPENAI)
    _invoke(openai, "m", monkeypatch)
    with inferenze.capture_usage() as usage:
        pass
    assert usage["total_tokens"] == 0


@pytest.mark.parametrize("reasoning", [0, 25])
@pytest.mark.parametrize("total, expected", [(40, 40), (0, 0), (None, 15)])
def test_provider_total_and_reasoning_are_kept(total, expected, reasoning, wire, monkeypatch):
    # Gemini compat: total includes reasoning, so it is larger than prompt + completion.
    wire.append(_openai_body({"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": total,
                              "completion_tokens_details": {"reasoning_tokens": reasoning}}))
    with inferenze.capture_usage() as usage:
        _invoke(google, "gemini-x", monkeypatch)
        _invoke(google, "gemini-x", monkeypatch)
    assert usage["total_tokens"] == 2 * expected
    assert usage["completion_tokens_details"]["reasoning_tokens"] == 2 * reasoning


@pytest.mark.parametrize("black_box", [False, True])
@pytest.mark.parametrize("bad", ["not a dict", [], 0, ["x"], {"prompt_tokens": "abc"},
                                 {"total_tokens": "abc"}, {"completion_tokens": []},
                                 {"prompt_tokens": 9, "prompt_tokens_details": {"cached_tokens": []}},
                                 {"completion_tokens_details": {"reasoning_tokens": "abc"}},
                                 {"prompt_tokens": 1, "prompt_tokens_details": "x"},
                                 {"input_tokens": 2, "cache_read_input_tokens": "x"}])
def test_malformed_usage_counts_zero_logs_and_never_fails_the_call(bad, black_box, caplog, monkeypatch):
    from kairos.extensions.providers.api_http import client_api

    monkeypatch.setattr(config, "SCATOLA_NERA", black_box)
    body = {"choices": [{"message": {"content": "ok"}}], "usage": bad}
    client = client_api(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body)))
    with caplog.at_level(logging.WARNING, logger="kairos.inferenze"), inferenze.capture_usage() as usage:
        inferenze.record_response_usage({"usage": {"prompt_tokens": 3, "completion_tokens": 1}})
        response = client.post("https://provider.test/v1/chat/completions", json={"model": "m"})
    assert response.status_code == 200 and response.json() == {"choices": body["choices"]}
    assert _totals(usage) == {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4,
                     "prompt_tokens_details": {"cached_tokens": 0},
                     "completion_tokens_details": {"reasoning_tokens": 0}}
    assert "usage not readable" in caplog.text


# "12" and cost are readable by our counter but break the sums agno makes.
@pytest.mark.parametrize("bad", ["not a dict", {"prompt_tokens": "12", "completion_tokens": 1, "total_tokens": 13},
                                 {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2,
                                  "completion_tokens_details": "x"},
                                 {"input_tokens": 1, "output_tokens": 1, "server_tool_use": "x"}])
@pytest.mark.parametrize("module", [openai, openrouter, groq, google, ollama, anthropic])
def test_malformed_usage_never_reaches_the_sdk(module, bad, wire, monkeypatch):
    wire.append({**(_ANTHROPIC if module is anthropic else _OPENAI), "usage": bad})
    with inferenze.capture_usage():
        _invoke(module, "m", monkeypatch)


def test_sound_usage_and_black_box_body_are_left_untouched(monkeypatch):
    from kairos.extensions.observability import traccia_gusci
    from kairos.extensions.providers.api_http import client_api

    recorded = []
    monkeypatch.setattr(config, "SCATOLA_NERA", True)
    monkeypatch.setattr(traccia_gusci, "registra_richiesta", lambda _request, body, **_kw: recorded.append(body))
    bodies = [_OPENROUTER, _openai_body("broken")]
    replies = iter(bodies)
    client = client_api(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=next(replies))))
    answers = [client.post("https://provider.test/v1/chat/completions", json={"model": "m"}).json() for _ in bodies]
    assert answers[0] == _OPENROUTER
    assert "usage" not in answers[1]
    assert recorded == bodies


@pytest.mark.parametrize("module, sdk", [(openrouter, "openai"), (groq, "openai"), (google, "openai"),
                                         (ollama, "openai"), (anthropic, "anthropic")])
def test_observed_client_keeps_the_sdk_connection_defaults(module, sdk, monkeypatch):
    import importlib

    sdk = importlib.import_module(sdk)
    plain = (sdk.Anthropic if module is anthropic else sdk.OpenAI)(api_key="test-key")
    if hasattr(module, "_api_key"):
        monkeypatch.setattr(module, "_api_key", lambda: "test-key")
    else:
        from kairos.extensions.daimones.core.cliduco import cliduco
        monkeypatch.setattr(cliduco, "chiave", lambda _provider: "test-key")
    client = module._build_model("m").get_client()
    assert client._client.event_hooks["response"], "the client is not observed"
    assert client._client.follow_redirects is plain._client.follow_redirects is True
    assert client._client.timeout == plain._client.timeout
    # OpenRouter has always set its own limit.
    assert client.timeout == (180 if module is openrouter else plain.timeout)


@pytest.mark.parametrize("black_box", [False, True])
def test_redirected_call_is_followed_and_observed_once(black_box, monkeypatch):
    from openai import DefaultHttpxClient

    from kairos.extensions.observability import traccia_gusci
    from kairos.extensions.providers.api_http import client_api

    recorded = []
    monkeypatch.setattr(config, "SCATOLA_NERA", black_box)
    monkeypatch.setattr(traccia_gusci, "registra_richiesta", lambda _request, body, **_kw: recorded.append(body))

    def reply(request):
        if request.url.path.startswith("/old"):
            return httpx.Response(307, headers={"location": "/v1/chat/completions"})
        return httpx.Response(200, json=_OPENAI)

    client = client_api(transport=httpx.MockTransport(reply), client_class=DefaultHttpxClient)
    assert client.post("https://provider.test/old/chat/completions", json={"model": "m"}).json() == _OPENAI
    assert recorded == ([_OPENAI] if black_box else [])


_SHELL = {"type": "function", "function": {"name": "shell", "description": "Run a shell command",
          "parameters": {"type": "object", "properties": {"command": {"type": "string"}},
                         "required": ["command"]}}}


@pytest.mark.parametrize("mode", ["profilo", "intero"])
def test_tool_turn_reports_usage_of_every_call(mode, wire, monkeypatch, tmp_path):
    """Sums the real provider calls, before and after the tool pause."""
    from kairos.core import client_tools, router_turno, llm
    from kairos.core.daimon import ToolPause
    from kairos.extensions.channels import openai_api, openai_engine
    from kairos.extensions.daimones.core.demiurgo import demiurgo_client

    first = _openai_body({"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 135,
                         "prompt_tokens_details": {"cached_tokens": 40},
                         "completion_tokens_details": {"reasoning_tokens": 25}})
    second = _openai_body({"prompt_tokens": 205, "completion_tokens": 7, "total_tokens": 240,
                          "prompt_tokens_details": {"cached_tokens": 200},
                          "completion_tokens_details": {"reasoning_tokens": 28}})
    wire.append(first)

    def invoke(body):
        wire[0] = body
        _invoke(google, "gemini-x", monkeypatch)

    def esegui(ctx, inbound, **_kwargs):
        invoke(first)
        result = client_tools.active().call("shell", {"command": "ls"})
        invoke(second)
        invoke(second)
        return SimpleNamespace(text="done after " + result)

    class Worker:
        def advance(self, model, result, limit):
            if result is None:
                invoke(first)
                return ToolPause(call={"id": "internal", "type": "function",
                                      "function": {"name": "shell", "arguments": '{"command":"ls"}'}})
            invoke(second)
            invoke(second)
            return "done after " + result

    monkeypatch.setattr(config, "OPENAI_MOTORE", mode)
    monkeypatch.setattr(config, "USO", "modello")
    monkeypatch.setattr(config, "OPENAI_API_KEY_INBOUND", "unit-key")
    monkeypatch.setattr(config, "OPENAI_SERVE_MODELS", ())
    monkeypatch.setattr(config, "TRACCE_ROOT", str(tmp_path / "tracce"))
    monkeypatch.setattr(config, "REGISTRO", False)
    monkeypatch.setattr(openai_api, "served_models", lambda: ["google:gemini-x"])
    monkeypatch.setattr(router_turno, "esegui", esegui)
    monkeypatch.setattr(demiurgo_client, "prepare_client_work", lambda *a: (Worker(), ""))
    monkeypatch.setattr(llm, "complete_one", lambda *a, **k: "done after a.txt")
    monkeypatch.setattr(openai_engine, "_ensure_extensions", lambda: None)
    monkeypatch.setattr(openai_engine, "_close", lambda *a, **k: None)
    # Snapshot probes do not invoke the provider and are outside usage accounting.
    monkeypatch.setattr(openai_engine, "_initial_file_check", lambda *a: None)
    monkeypatch.setattr(openai_engine, "_worker_guards", lambda execution, name, arguments, engine: arguments)
    body = {"model": "google:gemini-x", "tools": [_SHELL],
            "messages": [{"role": "user", "content": "list the files"}]}
    with TestClient(openai_api.create_app(), headers={"Authorization": "Bearer unit-key"}) as client:
        pause = client.post("/v1/chat/completions", json=body)
        assert pause.status_code == 200, pause.text
        usage_one = pause.json()["usage"]
        assert usage_one == first["usage"]
        message = pause.json()["choices"][0]["message"]
        body["messages"].extend([message, {"role": "tool", "tool_call_id": message["tool_calls"][0]["id"],
                                             "content": "a.txt"}])
        answer = client.post("/v1/chat/completions", json=body)
        assert answer.status_code == 200, answer.text
        assert answer.json()["choices"][0]["message"]["content"] == "done after a.txt"
        usage_two = answer.json()["usage"]
        assert usage_two == {"prompt_tokens": 410, "completion_tokens": 14, "total_tokens": 480,
                             "prompt_tokens_details": {"cached_tokens": 400},
                             "completion_tokens_details": {"reasoning_tokens": 56}}
        assert usage_one["total_tokens"] + usage_two["total_tokens"] == 615
