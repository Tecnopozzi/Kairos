"""A failed catalog read is not cached as a catalog: brief wait, then a new read."""
from __future__ import annotations

from typing import Any

import httpx
import pytest

from kairos import config
from kairos.extensions.daimones.core.hodegos import hodegos


class _Net:
    """HTTP replies by host, with a hand-moved clock."""

    def __init__(self) -> None:
        self.now, self.down, self.calls = 1000.0, set(), []
        self.payload: Any = None

    def get(self, url: str, **_: Any) -> httpx.Response:
        host = httpx.URL(url).host
        if httpx.URL(url).path not in ('/props', '/api/v0/models', '/api/ps'):  # the window reads that follow a good catalog
            self.calls.append(host)
        if host in self.down:
            raise httpx.ReadTimeout('slow')
        body = {'data': [{'id': f'm-{host}'}]} if self.payload is None else self.payload
        return httpx.Response(200, json=body, request=httpx.Request('GET', url))


@pytest.fixture()
def net(monkeypatch: pytest.MonkeyPatch) -> Any:
    state = _Net()
    monkeypatch.setattr(httpx, 'get', state.get)
    monkeypatch.setattr(hodegos.time, 'monotonic', lambda: state.now)
    monkeypatch.setattr(config, 'OPENROUTER_API_BASE', 'http://or/v1')
    monkeypatch.setattr(config, 'GROQ_API_BASE', 'http://groq/v1')
    monkeypatch.setattr(config, 'localrouter_servers', lambda: {
        'a': {'base': 'http://a', 'key': ''}, 'b': {'base': 'http://b', 'key': ''}})
    hodegos.invalida_catalogo()
    yield state
    hodegos.invalida_catalogo()


def _ids(service: str, **kwargs: Any) -> list[str]:
    return [m.id for m in hodegos.catalogo(service, **kwargs)]


@pytest.mark.parametrize('service,host', [('openrouter', 'or'), ('groq', 'groq')])
def test_failure_is_retried_after_a_brief_wait(net: _Net, service: str, host: str) -> None:
    net.down = {host}
    assert _ids(service) == _ids(service) == []
    assert net.calls == [host]  # One turn asking about many models waits once.
    net.down = set()
    net.now += hodegos.CATALOG_FAILURE_TTL
    assert _ids(service) == [f'm-{host}']
    assert hodegos.CATALOG_FAILURE_TTL < hodegos.CATALOGO_TTL / 10


def test_unreadable_answer_is_a_failure(net: _Net) -> None:
    net.payload = {'data': 'error'}
    assert _ids('openrouter') == []
    net.payload = None
    net.now += hodegos.CATALOG_FAILURE_TTL
    assert _ids('openrouter') == ['m-or']


def test_a_valid_empty_catalog_is_kept(net: _Net) -> None:
    net.payload = {'data': []}
    assert _ids('openrouter') == []
    net.now += hodegos.CATALOG_FAILURE_TTL
    assert _ids('openrouter') == [] and net.calls == ['or']


def test_only_the_failed_server_of_the_pool_is_read_again(net: _Net) -> None:
    net.down = {'b'}
    assert _ids('localrouter') == ['m-a']
    net.down = set()
    net.now += hodegos.CATALOG_FAILURE_TTL
    assert _ids('localrouter') == ['m-a', 'm-b']
    assert net.calls == ['a', 'b', 'b', 'b']  # the silent read of b is tried once more, then b alone is read again


@pytest.mark.parametrize('server', [None, 'a'])
def test_a_failed_forced_read_does_not_replace_a_valid_catalog(net: _Net, server: str | None) -> None:
    before = _ids('localrouter', server=server)
    net.down = {'a', 'b'}
    assert _ids('localrouter', server=server, force=True) == []
    assert _ids('localrouter', server=server) == before


def test_capability_returns_with_the_service(net: _Net) -> None:
    net.down = {'or'}
    model = 'openrouter:maker/sees'
    assert hodegos.modello_capace(model) is False
    net.down = set()
    net.payload = {'data': [{'id': 'maker/sees', 'architecture': {'input_modalities': ['text', 'image']}}]}
    net.now += hodegos.CATALOG_FAILURE_TTL
    assert hodegos.modello_capace(model) is True
