"""The HTTP guard preserves estimation room while keeping small windows usable."""
from __future__ import annotations

import json
import math

import httpx
import pytest

from kairos import config
from kairos.core import client_tools
from kairos.extensions.providers import localrouter


@pytest.mark.parametrize("window", [8192, 16000, 18000])
@pytest.mark.parametrize("kind", ["protected", "tool", "missing_metadata"])
def test_small_window_keeps_http_reserve_and_gnothi_fallback(monkeypatch, window, kind):
    from kairos.extensions.hooks import gnothi_autoanalisi as gnothi
    from kairos.extensions.daimones.core.hodegos import hodegos

    monkeypatch.setattr(config, "PROFILO", "locale")
    monkeypatch.setattr(config, "CONTESTO_TOKEN", window if kind == "missing_metadata" else 65536)
    monkeypatch.setattr(config, "MARGINE_CONTESTO_TOKEN", 4096)
    monkeypatch.setattr(config, "DEDALO_SANDBOX", True)
    monkeypatch.setattr(config, "SEGNALIBRO_FINE_PROMPT", True)
    monkeypatch.setattr(config, "SCATOLA_NERA", False)
    monkeypatch.setattr(hodegos, "catalogo", lambda *a, **k: [])
    assert gnothi._finestra("localrouter:small") == config.CONTESTO_TOKEN
    sent = []

    def server(request):
        if request.method == "GET":
            data = [] if kind == "missing_metadata" else [{"id": "small", "context_length": window}]
            return httpx.Response(200, json={"data": data})
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={})

    body = {"model": "small", "max_tokens": 256, "messages": [
        {"role": "user", "content": "x" * int((window - 2500) * config.CARATTERI_PER_TOKEN)},
    ]}
    if kind == "tool":
        body["messages"] = [
            {"role": "user", "content": "Read the log."},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "read", "type": "function",
             "function": {"name": "read", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "read", "content": body["messages"][0]["content"]},
        ]
    token = client_tools.BRIDGE.set(None)
    try:
        with localrouter._client_localrouter(transport=httpx.MockTransport(server)) as client:
            if kind == "tool":
                client.post("http://offline/v1/chat/completions", json=body)
                assert sent
                for wire in sent:
                    weight = math.ceil(len(json.dumps(wire, ensure_ascii=False).encode()) / config.CARATTERI_PER_TOKEN)
                    assert weight + config.MARGINE_CONTESTO_TOKEN + wire["max_tokens"] <= window
            else:
                with pytest.raises(localrouter.ContestoInsufficienteError):
                    client.post("http://offline/v1/chat/completions", json=body)
                assert sent == []  # Even the checkpoint must be rejected.
                # Short Gnothi pages fit even when metadata is missing.
                body["messages"] = [{"role": "user", "content": "Short trace digest."}]
                body["max_tokens"] = 1024
                assert client.post("http://offline/v1/chat/completions", json=body).status_code == 200
                assert sent
    finally:
        client_tools.BRIDGE.reset(token)


@pytest.mark.parametrize("window", [4096, 4097, 4352, 6144, 7168, 8191, 8192])
@pytest.mark.parametrize("metadata", [True, False])
def test_short_page_remains_usable_across_reserve_boundary(monkeypatch, window, metadata):
    monkeypatch.setattr(config, "PROFILO", "locale")
    monkeypatch.setattr(config, "CONTESTO_TOKEN", window)
    monkeypatch.setattr(config, "MARGINE_CONTESTO_TOKEN", 4096)
    monkeypatch.setattr(config, "SEGNALIBRO_FINE_PROMPT", True)
    monkeypatch.setattr(config, "SCATOLA_NERA", False)
    sent = []

    def server(request):
        if request.method == "GET":
            data = [{"id": "small", "context_length": window}] if metadata else []
            return httpx.Response(200, json={"data": data})
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={})

    body = {"model": "small", "max_tokens": 3200, "messages": [
        {"role": "user", "content": "Short trace digest."},
    ]}
    token = client_tools.BRIDGE.set(None)
    try:
        with localrouter._client_localrouter(transport=httpx.MockTransport(server)) as client:
            assert client.post("http://offline/v1/chat/completions", json=body).status_code == 200
        assert [wire["max_tokens"] for wire in sent] == [1, 3200]
        assert all(wire["messages"] == body["messages"] for wire in sent)
    finally:
        client_tools.BRIDGE.reset(token)


def test_eight_thousand_window_keeps_full_reserve(monkeypatch):
    monkeypatch.setattr(config, "PROFILO", "locale")
    monkeypatch.setattr(config, "CONTESTO_TOKEN", 8000)
    monkeypatch.setattr(config, "MARGINE_CONTESTO_TOKEN", 4096)
    monkeypatch.setattr(config, "DEDALO_SANDBOX", False)
    sent = []

    def server(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "small", "context_length": 8000}]})
        sent.append(request)
        return httpx.Response(200, json={})

    body = {"model": "small", "max_tokens": 1600, "messages": [
        {"role": "user", "content": "x" * int(2350 * config.CARATTERI_PER_TOKEN)},
    ]}
    token = client_tools.BRIDGE.set(None)
    try:
        with localrouter._client_localrouter(transport=httpx.MockTransport(server)) as client:
            with pytest.raises(localrouter.ContestoInsufficienteError):
                client.post("http://offline/v1/chat/completions", json=body)
        assert sent == []
    finally:
        client_tools.BRIDGE.reset(token)
