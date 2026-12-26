"""Contratti del wheel installato senza il prodotto personale."""
from pathlib import Path
import importlib
import pkgutil


def test_engine_discovery_is_self_contained():
    import kairos
    from kairos.core.discovery import discover_extensions
    from kairos.core import registries
    result = discover_extensions()
    assert result['loaded']
    assert result['failed'] == []
    assert set(registries.snapshot()['providers']) == {'openai', 'openrouter', 'anthropic', 'google', 'groq', 'ollama', 'localrouter'}
    assert registries.snapshot()['jobs'] == []
    engine = Path(__file__).resolve().parents[1] / 'kairos'
    for module in pkgutil.walk_packages(kairos.__path__, prefix='kairos.'):
        loaded = importlib.import_module(module.name)
        assert Path(loaded.__file__).resolve().is_relative_to(engine)


def test_context_does_not_read_personal_profiles():
    from kairos.core import context
    from kairos.core.schemas import InboundMessage
    ctx = context.build_context(InboundMessage(user_id='client', channel='openai_api', text='Hello'))
    assert ctx.lang == ''
    assert ctx.display_name == 'Client'
    assert not ctx.system_prompt
    assert context.voce_di_kairos(ctx) == ['Give a clear, factual answer.']


def test_models_route_requires_key(monkeypatch):
    from fastapi.testclient import TestClient
    from kairos import config
    from kairos.extensions.channels import openai_api
    monkeypatch.setattr(config, 'OPENAI_API_KEY_INBOUND', 'unit-key')
    monkeypatch.setattr(openai_api, 'served_models', lambda: ['localrouter:unit-model'])
    with TestClient(openai_api.create_app()) as client:
        assert client.get('/v1/models').status_code == 401
        response = client.get('/v1/models', headers={'Authorization': 'Bearer unit-key'})
        assert response.status_code == 200
        assert response.json()['data'][0]['id'] == 'localrouter:unit-model'


def test_components_are_restored_with_registry_state():
    from kairos.core import registries
    saved = registries._capture_state()
    registries.register_component('unit-component', object())
    assert registries.component('unit-component') is not None
    registries._restore_state(saved)
    assert registries.component('unit-component', None) is None


def test_native_server_starts_without_shell(tmp_path):
    import os
    import socket
    import subprocess
    import sys
    import time
    import httpx
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = {**os.environ, 'KAIROS_USO': 'modello', 'KAIROS_PROJECT_DIR': str(tmp_path),
           'KAIROS_DATA_DIR': str(tmp_path / 'data'), 'KAIROS_DB_PATH': str(tmp_path / 'data/engine.db'),
           'KAIROS_OPENAI_API_KEY': 'native-test-key-01', 'KAIROS_OPENAI_HOST': '127.0.0.1',
           'KAIROS_OPENAI_PORT': str(port), 'KAIROS_LOG_FILE': str(tmp_path / 'data/engine.log')}
    child = subprocess.Popen([sys.executable, '-m', 'kairos.engine_cli'], env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(100):
            if child.poll() is not None:
                raise AssertionError(child.stdout.read())
            try:
                response = httpx.get(f'http://127.0.0.1:{port}/v1/models', timeout=.5)
                assert response.status_code == 401
                break
            # Windows answers a connect to a port not yet listening with a timeout, not a refusal.
            except (httpx.ConnectError, httpx.ConnectTimeout):
                time.sleep(.1)
        else:
            raise AssertionError('Server did not start')
    finally:
        child.terminate()
        child.wait(timeout=15)


def test_planner_is_available_to_worker_handoffs():
    from kairos.core.discovery import discover_extensions
    from kairos.core import daimon_roster
    discover_extensions()
    assert 'demiurgo' in daimon_roster.descrizioni()
