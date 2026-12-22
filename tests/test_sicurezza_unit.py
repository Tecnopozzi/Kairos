"""Security limits: request body and conversation cache in bytes, production log off by default."""
from __future__ import annotations

import json

import pytest

KEY = 'unit-key'
AUTH = {'Authorization': 'Bearer ' + KEY}


@pytest.fixture
def client(monkeypatch):
    from fastapi.testclient import TestClient
    from kairos import config
    from kairos.extensions.channels import openai_api
    monkeypatch.setattr(config, 'OPENAI_API_KEY_INBOUND', KEY)
    monkeypatch.setattr(openai_api, 'served_models', lambda: ['localrouter:unit-model'])
    with TestClient(openai_api.create_app()) as c:
        yield c


def _chat(content: str) -> dict:
    return {'model': 'localrouter:unit-model', 'messages': [{'role': 'user', 'content': content}]}


def test_body_over_limit_is_refused_by_content_length(client, monkeypatch):
    from kairos import config
    monkeypatch.setattr(config, 'OPENAI_MAX_BODY_BYTES', 1000)
    response = client.post('/v1/chat/completions', headers=AUTH, content=json.dumps(_chat('x' * 2000)))
    assert response.status_code == 413
    assert response.json()['error']['code'] == 'request_too_large'


def test_chunked_body_over_limit_is_refused_while_reading(client, monkeypatch):
    from kairos import config
    monkeypatch.setattr(config, 'OPENAI_MAX_BODY_BYTES', 1000)
    payload = json.dumps(_chat('x' * 2000)).encode()
    response = client.post('/v1/chat/completions', headers=AUTH,
                           content=(payload[i:i + 100] for i in range(0, len(payload), 100)))
    assert response.status_code == 413


def test_body_under_limit_is_still_parsed(client, monkeypatch):
    from kairos import config
    monkeypatch.setattr(config, 'OPENAI_MAX_BODY_BYTES', 1000)
    response = client.post('/v1/chat/completions', headers=AUTH, content=b'{not json')
    assert response.status_code == 400


def _fake_engine(monkeypatch) -> list[int]:
    from kairos.extensions.channels import openai_api
    seen: list[int] = []

    def run_turn(turn, conversation):
        seen.append(len(conversation.messages))
        conversation.messages = turn.body['messages'] + [{'role': 'assistant', 'content': 'ok'}]
        return 'ok', {}
    monkeypatch.setattr(openai_api, '_run_turn', run_turn)
    return seen


@pytest.mark.parametrize('cap, a_kept', [(50_000, False), (10_000_000, True)])
def test_conversation_cache_is_bounded_in_bytes_oldest_first(client, monkeypatch, cap, a_kept):
    from kairos import config
    monkeypatch.setattr(config, 'OPENAI_CACHE_MAX_BYTES', cap)
    seen = _fake_engine(monkeypatch)
    for conversation in ('A', 'B', 'B', 'A'):
        response = client.post('/v1/chat/completions', headers={**AUTH, 'X-Kairos-Conversazione': conversation},
                               json=_chat(conversation * 30_000))
        assert response.status_code == 200, response.text
    # A, B start empty; B is kept (newest); A survives only under the large cap.
    assert seen[:3] == [0, 0, 2]
    assert (seen[3] == 2) is a_kept


@pytest.fixture
def registro(monkeypatch, tmp_path):
    from kairos import config
    from kairos.extensions.observability import inferenze, registro, traccia_gusci
    monkeypatch.setattr(config, 'REGISTRO_ROOT', tmp_path / 'registro')
    monkeypatch.setattr(traccia_gusci, 'identita_turno', lambda: ('run', 'openai:scope', 'turn-1'))
    monkeypatch.setattr(inferenze, 'corrente', lambda: ('fase', 1))
    yield registro
    registro.chiudi()


def test_registro_is_off_by_default(registro, monkeypatch):
    import importlib
    from kairos import config
    monkeypatch.delenv('KAIROS_REGISTRO', raising=False)
    assert importlib.reload(config).REGISTRO is False
    monkeypatch.setattr(config, 'REGISTRO', False)
    registro.registra({'tipo': 'modello', 'richiesta': {'messages': [{'content': 'hello'}]}})
    registro.svuota()
    assert not registro.percorso_scope('openai:scope').exists()


def test_registro_masks_secrets_through_cliduco(registro, monkeypatch):
    from kairos import config
    from kairos.extensions.daimones.core.cliduco import cliduco
    monkeypatch.setattr(config, 'REGISTRO', True)
    known = 'known-secret-value-0123456789'
    cliduco._ricorda(known)
    try:
        registro.registra({'tipo': 'modello', 'richiesta': {'messages': [
            {'content': f'use {known} and sk-ant-abcdefghijklmnop1234 please'}]}})
        registro.svuota()
        rows = registro.elenca('openai:scope', 'turn-1')
        assert len(rows) == 1
        stored = json.dumps(registro.leggi('openai:scope', rows[0]['id']), ensure_ascii=False)
    finally:
        cliduco._VALORI_NOTI.discard(known)
    assert 'please' in stored
    assert known not in stored
    assert 'sk-ant-abcdefghijklmnop1234' not in stored


def test_registro_cleanup_removes_scopes_left_empty(registro, monkeypatch):
    import time
    from kairos import config
    monkeypatch.setattr(config, 'REGISTRO', True)
    registro.registra({'tipo': 'modello', 'richiesta': {'messages': [{'content': 'hello'}]}})
    registro.svuota()
    path = registro.percorso_scope('openai:scope')
    assert path.is_file()
    empty = registro.percorso_scope('openai:empty')
    empty.parent.mkdir(parents=True)
    import sqlite3
    sqlite3.connect(empty).executescript(registro._SCHEMA).close()
    monkeypatch.setattr(registro, '_soglia', lambda: time.time() + 60)
    registro.pulisci()
    assert not path.parent.exists()
    assert not empty.parent.exists()
