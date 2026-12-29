"""A stalled catalog read never costs a turn already accepted, nor the time of a chat."""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from kairos import config
from kairos.core import client_tools
from kairos.core.daimon import ToolPause
from kairos.extensions.channels import openai_api
from kairos.extensions.daimones.core.hodegos import hodegos
from kairos.extensions.providers import localrouter

_AUTH = {'Authorization': 'Bearer test-secret'}
_MODEL = 'localrouter:some-model'
_TOOLS = [{'type': 'function', 'function': {'name': 'look', 'parameters': {'type': 'object', 'properties': {}}}}]


class _Net:
    """The model server's catalog, with a hand-moved clock; `errors` are raised by the next reads."""

    def __init__(self) -> None:
        self.now, self.errors, self.timeouts = 1000.0, [], []
        self.context: Any = 32000

    def get(self, url: str, **options: Any) -> httpx.Response:
        self.timeouts.append(httpx.Timeout(options['timeout']))
        if self.errors:
            raise self.errors.pop(0)
        return httpx.Response(200, request=httpx.Request('GET', url),
                              json={'data': [{'id': 'some-model', 'context_length': self.context}]})

    def expire(self) -> None:
        self.now += hodegos.CATALOGO_TTL + 1


@pytest.fixture()
def net(monkeypatch: pytest.MonkeyPatch) -> Any:
    state = _Net()
    monkeypatch.setattr(hodegos, 'httpx', SimpleNamespace(
        get=state.get, Timeout=httpx.Timeout, URL=httpx.URL, TimeoutException=httpx.TimeoutException))
    monkeypatch.setattr(hodegos, 'time', SimpleNamespace(monotonic=lambda: state.now))
    monkeypatch.setattr(config, 'localrouter_servers', lambda: {'gpu': {'base': 'http://gpu', 'key': ''}})
    monkeypatch.setattr(config, 'OPENAI_SERVE_MODELS', ())
    monkeypatch.setattr(config, 'OPENAI_API_KEY_INBOUND', 'test-secret')
    hodegos.invalida_catalogo()
    yield state
    hodegos.invalida_catalogo()


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The real channel; the engine asks for one tool, then answers with its result."""
    def advance(turn: Any, *_: Any, **__: Any) -> tuple[Any, str]:
        if turn.execution is None:
            turn.execution = SimpleNamespace(phase='work')
            return ToolPause({'id': 'call-1', 'type': 'function',
                              'function': {'name': 'look', 'arguments': '{}'}}), {}
        turn.execution.phase = 'closed'
        return f'Seen: {turn.resume_result}', {}

    monkeypatch.setattr(config, 'USO', 'modello')
    monkeypatch.setattr(openai_api.openai_engine, 'advance', advance)
    with TestClient(openai_api.create_app(), headers=_AUTH) as test_client:
        yield test_client


def _ask(client: TestClient, messages: list[dict], model: str = _MODEL) -> httpx.Response:
    return client.post('/v1/chat/completions', json={'model': model, 'messages': messages, 'tools': _TOOLS})


def _paused(client: TestClient) -> list[dict]:
    first = [{'role': 'user', 'content': 'Look.'}]
    reply = _ask(client, first)
    assert reply.status_code == 200, reply.text
    return first + [reply.json()['choices'][0]['message']]


def _down(net: _Net) -> None:
    net.expire()
    net.errors = [httpx.ReadTimeout('silent')] * 50


@pytest.mark.parametrize('answer', ['tool', 'user'])
def test_a_held_turn_continues_while_the_catalog_is_silent(net, client, answer):
    messages = _paused(client)
    _down(net)
    last = ({'role': 'tool', 'tool_call_id': messages[-1]['tool_calls'][0]['id'], 'content': 'alpha'}
            if answer == 'tool' else {'role': 'user', 'content': 'alpha'})
    reply = _ask(client, messages + [last])
    assert reply.status_code == 200, reply.text
    assert 'alpha' in reply.json()['choices'][0]['message']['content']


def test_only_the_held_turn_is_exempt(net, client):
    messages = _paused(client)
    result = {'role': 'tool', 'tool_call_id': messages[-1]['tool_calls'][0]['id'], 'content': 'alpha'}
    _down(net)
    new = _ask(client, [{'role': 'user', 'content': 'New.'}])
    assert (new.status_code, new.json()['error']['code']) == (503, 'service_unavailable')
    stranger = json.loads(json.dumps(messages + [result]).replace(result['tool_call_id'], 'call-unknown'))
    assert _ask(client, stranger).status_code == 503
    assert _ask(client, messages + [result], model='localrouter:another').status_code == 503
    # The server answers again: new requests work without a restart.
    net.errors, net.now = [], net.now + hodegos.CATALOG_FAILURE_TTL
    assert _ask(client, [{'role': 'user', 'content': 'New.'}]).status_code == 200


@pytest.mark.parametrize('stall', [httpx.ConnectTimeout, httpx.ReadTimeout])
def test_a_read_without_answer_is_tried_once_more(net, stall):
    net.errors = [stall('stalled')]
    assert [m.id for m in hodegos.catalogo('localrouter')] == ['some-model']
    net.expire()
    net.errors, net.timeouts = [stall('stalled')] * 9, []
    assert hodegos.catalogo('localrouter') == []
    # Never more than two reads; a server that accepts no connection costs the limit of one.
    assert len(net.timeouts) == 2 and sum(t.connect for t in net.timeouts) <= hodegos.CATALOG_READ_S


class _Server:
    """The transport's other end: counts metadata reads and can leave them unanswered."""

    def __init__(self) -> None:
        self.reads: list[dict] = []
        self.silent = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.reads.append(request.extensions['timeout'])
        if self.silent:
            raise httpx.ConnectTimeout('stalled')
        return httpx.Response(200, json={'data': [{'id': 'some-model', 'context_length': 16000}]})


def _chat() -> httpx.Request:
    return httpx.Request('POST', 'http://gpu/v1/chat/completions', json={},
                         extensions={'timeout': httpx.Timeout(170.0).as_dict()})


def test_context_comes_from_the_valid_catalog_without_a_read(net):
    server = _Server()
    transport = localrouter._TrasportoSegnalibro(httpx.MockTransport(server))
    hodegos.catalogo('localrouter')
    assert transport._contesto_modello(_chat(), 'some-model') == 32000
    assert server.reads == []
    # Expired: the gateway is asked again, within the limit of a metadata read.
    net.expire()
    assert transport._contesto_modello(_chat(), 'some-model') == 16000
    assert [set(t.values()) for t in server.reads] == [{hodegos.CATALOG_READ_S}]


@pytest.mark.parametrize('context', [None, 0, 'unknown'])
def test_a_catalog_without_the_context_is_not_an_answer(net, context):
    net.context = context
    hodegos.catalogo('localrouter')
    transport = localrouter._TrasportoSegnalibro(httpx.MockTransport(_Server()))
    assert transport._contesto_modello(_chat(), 'some-model') == 16000


def test_a_failed_context_read_keeps_the_last_value_and_says_why(net, caplog):
    server = _Server()
    transport = localrouter._TrasportoSegnalibro(httpx.MockTransport(server))
    assert transport._contesto_modello(_chat(), 'some-model') == 16000
    server.silent = True
    assert transport._contesto_modello(_chat(), 'some-model') == 16000
    assert transport._contesto_modello(_chat(), 'never-seen') is None
    assert 'ConnectTimeout' in caplog.text


@pytest.mark.parametrize('served, sends', [(8000, 2), (32000, 1)])
def test_a_window_the_gateway_shrank_is_read_again_after_a_refusal(net, served, sends):
    """The catalog still says 32000 when the gateway restarts serving less: the refusal sends the engine back to it."""
    hodegos.catalogo('localrouter')
    replies: list[int] = []

    def gateway(request: httpx.Request) -> httpx.Response:
        if request.method == 'GET':
            return httpx.Response(200, json={'data': [{'id': 'some-model', 'context_length': served}]})
        body = json.loads(request.content)
        if body['max_tokens'] == 1:  # the end-of-prompt checkpoint
            return httpx.Response(200, json={})
        replies.append(body['max_tokens'])
        if served == 8000 and body['max_tokens'] < 8000:
            return httpx.Response(200, json={})
        return httpx.Response(400, json={'error': 'refused'})

    transport = localrouter._TrasportoSegnalibro(httpx.MockTransport(gateway))
    chat = httpx.Request('POST', 'http://gpu/v1/chat/completions', extensions=_chat().extensions, json={
        'model': 'some-model', 'messages': [{'role': 'user', 'content': 'Hi.'}], 'max_tokens': 12000})
    token = client_tools.BRIDGE.set(client_tools.ClientBridge(tools=[]))
    try:
        reply = transport.handle_request(chat)
    finally:
        client_tools.BRIDGE.reset(token)
    assert len(replies) == sends and replies[0] == 12000
    assert reply.status_code == (200 if served == 8000 else 400)
