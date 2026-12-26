"""Declared served model ids (KAIROS_SERVE_MODELS / kairos-engine --serve-model)."""
from __future__ import annotations

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from kairos import config
from kairos.core import registries
from kairos.extensions.channels import openai_api

CLOUD = 'openrouter:vendor/cloud-model'


@pytest.fixture
def catalog(monkeypatch):
    from kairos.extensions.daimones.core.hodegos import hodegos
    monkeypatch.setattr(config, 'localrouter_servers', lambda: {'gpu': {'base': 'http://x', 'key': 'k'}})
    monkeypatch.setattr(hodegos, 'catalogo', lambda provider, server: [SimpleNamespace(id='local-model'),
                                                                       SimpleNamespace(id='kairos')])


def test_served_without_option_is_the_catalog(catalog, monkeypatch):
    monkeypatch.setattr(config, 'OPENAI_SERVE_MODELS', ())
    assert openai_api.served_models() == ['localrouter:local-model']


def test_served_with_option_adds_declared_ids(catalog, monkeypatch):
    monkeypatch.setattr(config, 'OPENAI_SERVE_MODELS', (CLOUD, 'google:gemini-2.5-flash'))
    assert openai_api.served_models() == ['google:gemini-2.5-flash', 'localrouter:local-model', CLOUD]


def test_env_var_is_parsed(monkeypatch):
    env = {'KAIROS_SERVE_MODELS': f' {CLOUD} ,, google:g ,{CLOUD}'}
    out = subprocess.run([sys.executable, '-c', 'from kairos import config; print(config.OPENAI_SERVE_MODELS)'],
                         env={**os.environ, **env}, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == repr((CLOUD, '', 'google:g'))


@pytest.fixture
def open_security(monkeypatch):
    monkeypatch.setattr(config, 'LIVELLO_SICUREZZA', 'aperto')


@pytest.mark.parametrize('bad', ['gpt-x', 'qwen2.5:3b', 'openrouter:', 'openrouter:kairos', 'codex-x:gpt',
                                 'nope:model', '', 'openrouter:vendor/a b', 'localrouter:m', 'ollama:m'])
def test_invalid_ids_are_rejected(open_security, bad):
    with pytest.raises(ValueError, match='cannot serve'):
        openai_api.check_served_models([CLOUD, bad])


def test_valid_ids_pass(open_security):
    openai_api.check_served_models([CLOUD, 'google:gemini-2.5-flash', 'anthropic:claude'])


def test_accepted_prefixes_come_from_the_registry(open_security, monkeypatch):
    openai_api.check_served_models([CLOUD])
    monkeypatch.setattr(registries, 'provider_prefixes', lambda: ['google', 'localrouter'])
    with pytest.raises(ValueError, match='provider one of google '):
        openai_api.check_served_models([CLOUD])


@pytest.mark.parametrize('level, needle', [('protetto', 'needs a PII filter'), ('blindato', 'refuses every cloud')])
def test_security_mode_that_refuses_every_call_stops_start(monkeypatch, level, needle):
    monkeypatch.setattr(config, 'LIVELLO_SICUREZZA', level)
    with pytest.raises(ValueError, match=needle):
        openai_api.check_served_models([CLOUD])
    monkeypatch.setattr(config, 'USO', 'modello')
    monkeypatch.setattr(config, 'OPENAI_SERVE_MODELS', (CLOUD,))
    with pytest.raises(ValueError, match='KAIROS_SICUREZZA=aperto'):
        openai_api.create_app()


def _cli(tmp_path, *argv, **env):
    full = {**os.environ, 'KAIROS_USO': 'modello', 'KAIROS_OPENAI_API_KEY': 'unit-key-0123456789', 'KAIROS_PROJECT_DIR': str(tmp_path),
            'KAIROS_DATA_DIR': str(tmp_path / 'data'), 'KAIROS_DB_PATH': str(tmp_path / 'data/engine.db'),
            'KAIROS_SERVE_MODELS': '', **env}
    return subprocess.run([sys.executable, '-m', 'kairos.engine_cli', *argv],
                          env=full, capture_output=True, text=True, timeout=300)


def test_cli_stops_on_invalid_id(tmp_path):
    out = _cli(tmp_path, '--serve-model', f'{CLOUD},gpt-x', KAIROS_SICUREZZA='aperto')
    assert out.returncode == 1
    assert "kairos-engine: cannot serve 'gpt-x'" in out.stderr


def test_cli_stops_when_security_refuses_cloud(tmp_path):
    out = _cli(tmp_path, '--serve-model', CLOUD, KAIROS_SICUREZZA='protetto')
    assert out.returncode == 1
    assert 'set KAIROS_SICUREZZA=aperto' in out.stderr and 'Traceback' not in out.stderr


@pytest.fixture
def client(catalog, monkeypatch):
    monkeypatch.setattr(config, 'USO', 'modello')
    monkeypatch.setattr(config, 'OPENAI_API_KEY_INBOUND', 'unit-key')
    monkeypatch.setattr(config, 'OPENAI_MOTORE', 'profilo')
    monkeypatch.setattr(config, 'LIVELLO_SICUREZZA', 'aperto')
    monkeypatch.setattr(config, 'OPENAI_SERVE_MODELS', (CLOUD,))
    with TestClient(openai_api.create_app(), headers={'Authorization': 'Bearer unit-key'}) as client:
        yield client


def test_models_lists_declared_ids(client):
    data = client.get('/v1/models').json()['data']
    assert [(m['id'], m['owned_by']) for m in data] == [('localrouter:local-model', 'localrouter'),
                                                         (CLOUD, 'openrouter')]


def test_declared_id_is_routed_to_its_provider(client, monkeypatch):
    calls = []
    saved = registries._capture_state()
    registries._PROVIDERS.pop('openrouter', None)
    registries.register_provider(registries.ProviderSpec(
        prefix='openrouter', complete=lambda name, prompt, system, images: calls.append(name) or 'cloud answer'))
    # The text turn reaches the provider through its D executor, as the real engine does.
    monkeypatch.setattr(openai_api, 'esegui_turno', lambda **kw: kw['esecutore']('system', 'instruction', 'D'))
    try:
        response = client.post('/v1/chat/completions',
                               json={'model': CLOUD, 'messages': [{'role': 'user', 'content': 'Hello'}]})
    finally:
        registries._restore_state(saved)
    assert response.status_code == 200, response.text
    assert response.json()['choices'][0]['message']['content'] == 'cloud answer'
    assert calls == ['vendor/cloud-model']


def test_unknown_id_is_still_rejected(client):
    response = client.post('/v1/chat/completions',
                           json={'model': 'openrouter:vendor/other', 'messages': [{'role': 'user', 'content': 'Hi'}]})
    assert response.status_code == 404
    assert response.json()['error']['code'] == 'model_not_found'


def test_catalog_down_serves_declared_and_answers_503_for_local_ids(client, monkeypatch):
    monkeypatch.setattr(config, 'localrouter_servers', lambda: {})
    assert [m['id'] for m in client.get('/v1/models').json()['data']] == [CLOUD]
    response = client.post('/v1/chat/completions',
                           json={'model': 'localrouter:local-model', 'messages': [{'role': 'user', 'content': 'Hi'}]})
    assert response.status_code == 503
    assert response.json()['error']['code'] == 'service_unavailable'


def test_catalog_error_without_declared_ids_is_503(client, monkeypatch):
    monkeypatch.setattr(config, 'OPENAI_SERVE_MODELS', ())
    def down():
        raise OSError('catalog down')
    monkeypatch.setattr(config, 'localrouter_servers', down)
    assert client.get('/v1/models').status_code == 503


@pytest.mark.parametrize('value', [f'{CLOUD},', f'{CLOUD},,google:g'])
def test_env_empty_pieces_are_refused_like_the_flag(tmp_path, value):
    out = _cli(tmp_path, KAIROS_SICUREZZA='aperto', KAIROS_SERVE_MODELS=value)
    assert out.returncode == 1
    assert "kairos-engine: cannot serve ''" in out.stderr


def test_catalog_down_undeclared_cloud_id_is_404(client, monkeypatch):
    monkeypatch.setattr(config, 'localrouter_servers', lambda: {})
    response = client.post('/v1/chat/completions',
                           json={'model': 'openrouter:x', 'messages': [{'role': 'user', 'content': 'Hi'}]})
    assert response.status_code == 404
    assert response.json()['error']['code'] == 'model_not_found'
