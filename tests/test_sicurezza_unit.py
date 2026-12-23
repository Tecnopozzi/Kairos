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
    # The /v1 routes exist only in model service; the product package in the same venv selects kairos.
    monkeypatch.setattr(config, 'USO', 'modello')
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


def test_registro_is_on_by_default_and_off_with_zero(registro, monkeypatch):
    import importlib
    from kairos import config
    monkeypatch.delenv('KAIROS_REGISTRO', raising=False)
    assert importlib.reload(config).REGISTRO is True
    monkeypatch.setenv('KAIROS_REGISTRO', '0')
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
    import contextlib
    import sqlite3
    # closing() closes the connection: executescript() returns a cursor, and closing that leaves the
    # file open, which Windows refuses to delete.
    with contextlib.closing(sqlite3.connect(empty)) as conn:
        conn.executescript(registro._SCHEMA)
    monkeypatch.setattr(registro, '_soglia', lambda: time.time() + 60)
    registro.pulisci()
    assert not path.parent.exists()
    assert not empty.parent.exists()


_LEAK = 'INTERNAL-LEAK backend at /srv/models/private key=abc123'


def _failing_engine(monkeypatch, error: Exception) -> None:
    from kairos.extensions.channels import openai_api
    monkeypatch.setattr(openai_api.config, 'OPENAI_MOTORE', 'profilo')

    def esegui_turno(**kwargs):
        from kairos.extensions.observability import traccia_gusci
        traccia_gusci.registra_richiesta({'model': 'private-backend-model'}, {'error': {'message': _LEAK}},
                                         url='http://backend/v1/chat/completions', ms=1)
        traccia_gusci.registra_guardia('terminal_contract', _LEAK)
        raise error
    monkeypatch.setattr(openai_api, 'esegui_turno', esegui_turno)


def _failure_body(response, stream: bool) -> dict:
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: {')]
    return next(e for e in events if 'error' in e) if stream else response.json()


@pytest.mark.parametrize('stream', [False, True])
def test_provider_error_reaches_client_without_backend_details(client, monkeypatch, stream):
    from kairos.core import llm
    _failing_engine(monkeypatch, llm.ProviderError(_LEAK))
    response = client.post('/v1/chat/completions', headers=AUTH, json={**_chat('hi'), 'stream': stream})
    text = response.text
    assert 'INTERNAL-LEAK' not in text and 'private-backend-model' not in text
    assert 'terminal_contract' not in text
    body = _failure_body(response, stream)
    assert body['error']['message'] == 'Upstream model error'
    assert body['kairos']['story'] and all(set(e) <= {'tipo', 'fase', 'finish_reason'} for e in body['kairos']['story'])


def test_engine_own_error_message_still_reaches_client(client, monkeypatch):
    _failing_engine(monkeypatch, RuntimeError('Active turn time limit reached'))
    response = client.post('/v1/chat/completions', headers=AUTH, json=_chat('hi'))
    assert response.json()['error']['message'] == 'Active turn time limit reached'
    assert 'INTERNAL-LEAK' not in response.text


def test_deeply_nested_json_is_a_client_error(client):
    response = client.post('/v1/chat/completions', headers=AUTH, content=b'[' * 100_000)
    assert response.status_code == 400


def test_deeply_nested_tool_schema_is_a_client_error(client):
    schema: dict = {'type': 'string'}
    for _ in range(900):  # under the JSON parser's limit, over the validators' recursion
        schema = {'not': schema}
    tool = {'type': 'function', 'function': {'name': 'f', 'parameters': {
        'type': 'object', 'properties': {'x': schema}}}}
    response = client.post('/v1/chat/completions', headers=AUTH, json={**_chat('hi'), 'tools': [tool]})
    assert response.status_code == 400
    assert response.json()['error']['message'] == 'Request nested too deeply'


def test_project_env_file_moves_data_dir_and_db_path(tmp_path):
    import os
    import subprocess
    import sys
    private = tmp_path / 'private'
    (tmp_path / '.env').write_text(
        f'KAIROS_DATA_DIR={private}\nKAIROS_DB_PATH={private / "k.db"}\n', encoding='utf-8')
    env = {k: v for k, v in os.environ.items() if k not in {'KAIROS_DATA_DIR', 'KAIROS_DB_PATH'}}
    env['KAIROS_PROJECT_DIR'] = str(tmp_path)
    out = subprocess.run([sys.executable, '-c', 'from kairos import config; print(config.DATA_DIR); print(config.DB_PATH)'],
                         env=env, capture_output=True, text=True, check=True).stdout.splitlines()
    assert out == [str(private), str(private / 'k.db')]


_REDOS_TOOL = {'name': 'f', 'parameters': {
    'type': 'object', 'required': ['x'], 'additionalProperties': False,
    'properties': {'x': {'type': 'string', 'pattern': '^(a+)+$', 'maxLength': 100}},
    'patternProperties': {'^(a+)+$': {'type': 'string'}}}}


def test_tool_schema_with_client_regex_is_accepted(client, monkeypatch):
    _fake_engine(monkeypatch)
    tool = {'type': 'function', 'function': _REDOS_TOOL}
    response = client.post('/v1/chat/completions', headers=AUTH, json={**_chat('hi'), 'tools': [tool]})
    assert response.status_code == 200


def test_client_regex_is_never_run_when_validating_arguments():
    import subprocess
    import sys
    script = f'''
from types import SimpleNamespace
from kairos.core import client_tools
calls = []
bridge = SimpleNamespace(_internal=lambda probe, message: message,
                         call=lambda name, arguments, **kw: calls.append(arguments) or 'done')
tool = client_tools._function(bridge, {_REDOS_TOOL!r})
print(tool(x='a' * 40 + '!'))
print(tool(x='a' * 200))
print(tool(x=7))
'''
    # A catastrophic regex never returns, so the check runs in a child that the timeout can kill.
    out = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True,
                         timeout=30, check=True).stdout.splitlines()
    assert out[0] == 'done'
    assert out[1].startswith('ERROR: invalid arguments for f:') and 'too long' in out[1]
    assert out[2].startswith('ERROR: invalid arguments for f:') and 'string' in out[2]
