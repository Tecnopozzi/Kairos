"""Chiave localrouter vuota: niente header Authorization, niente LocalProtocolError."""
from __future__ import annotations

import httpx

from kairos.core import llm
from kairos.extensions.daimones.core.hodegos import hodegos


def _via_mock(monkeypatch, metodo: str, handler) -> None:
    """Inoltra httpx.get/post a un Client con MockTransport: gli header restano quelli veri."""

    def _inoltra(url, **kwargs):
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            return getattr(client, metodo)(url, **kwargs)

    monkeypatch.setattr(httpx, metodo, _inoltra)
    if metodo == "get":
        monkeypatch.setattr(hodegos.httpx, "get", _inoltra)


def test_hodegos_chiave_vuota_niente_authorization(monkeypatch):
    visti: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        visti.append(request)
        return httpx.Response(200, json={"data": [{"id": "unit-model"}]})

    _via_mock(monkeypatch, "get", handler)
    modelli = hodegos._fetch_localrouter("casa", "http://local.test", "")
    assert [r.url.path for r in visti] == [
        "/v1/models", "/props", "/api/v0/models"]  # catalog, then the server's window
    assert not any("authorization" in r.headers for r in visti)
    assert [m.id for m in modelli] == ["unit-model"]


def test_hodegos_chiave_solo_spazi_niente_authorization(monkeypatch):
    visti: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        visti.append(request)
        return httpx.Response(200, json={"data": [{"id": "unit-model"}]})

    _via_mock(monkeypatch, "get", handler)
    modelli = hodegos._fetch_localrouter("casa", "http://local.test", "   ")
    assert [r.url.path for r in visti] == [
        "/v1/models", "/props", "/api/v0/models"]  # catalog, then the server's window
    assert not any("authorization" in r.headers for r in visti)
    assert [m.id for m in modelli] == ["unit-model"]


def test_llm_chiave_vuota_niente_authorization(monkeypatch):
    visti: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        visti.append(request)
        return httpx.Response(200, json={"ok": True})

    _via_mock(monkeypatch, "post", handler)
    corpo = llm._post_localrouter_kv(
        "http://local.test", "/v1/kv/slot", "", json={"azione": "save"})
    assert corpo == {"ok": True}
    assert len(visti) == 1
    assert "authorization" not in {k.lower() for k in visti[0].headers.keys()}
