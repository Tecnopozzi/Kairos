"""examples/try_it: the dry run (fake local model, no network) end to end, and the usage reader."""
from __future__ import annotations

from _examples_offline import offline_network

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / 'examples' / 'try_it' / 'try_it.py'
_spec = importlib.util.spec_from_file_location('try_it', SCRIPT)
try_it = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(try_it)


def test_read_usage_shapes():
    openrouter = {'usage': {'prompt_tokens': 100, 'completion_tokens': 7, 'cost': 0.002,
                            'prompt_tokens_details': {'cached_tokens': 60, 'cache_write_tokens': 30}}}
    assert try_it.read_usage(openrouter) == {'prompt': 100, 'cached': 60, 'cache_write': 30,
                                             'completion': 7, 'reasoning': None, 'cost': 0.002}
    # Anthropic native: input_tokens excludes the cached and the cache-written part.
    anthropic = {'usage': {'input_tokens': 10, 'cache_read_input_tokens': 80,
                           'cache_creation_input_tokens': 5, 'output_tokens': 3}}
    assert try_it.read_usage(anthropic) == {'prompt': 95, 'cached': 80, 'cache_write': 5,
                                            'completion': 3, 'reasoning': None, 'cost': None}
    llama = {'usage': {'prompt_tokens': 50, 'completion_tokens': 2}, 'timings': {'cache_n': 40, 'prompt_n': 10}}
    assert try_it.read_usage(llama)['cached'] == 40
    assert try_it.read_usage({})['prompt'] is None


def test_dry_run_end_to_end(tmp_path):
    env = {k: v for k, v in os.environ.items()
           if not k.endswith('_API_KEY') and not k.endswith('_API_BASE') and not k.startswith('KAIROS_')}
    out = subprocess.run([sys.executable, str(SCRIPT), '--dry-run'], env=env, cwd=tmp_path,
                         capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.count('stub reply') == 2
    rows = {line.split()[0]: line.split() for line in out.stdout.splitlines()
            if line.startswith(('bare ', 'kairos ')) and line.split()[1].isdigit()}
    assert rows['bare'][1] == '1' and int(rows['kairos'][1]) >= 1
    # The engine wraps the prompt in its own text: its provider prompt is longer than the bare one.
    assert int(rows['kairos'][3]) > int(rows['bare'][3]) > 0


def test_meter_normalizes_reasoning_and_reserves_before_forwarding(tmp_path):
    import json
    import urllib.error
    import urllib.request
    meter = try_it.Meter('http://127.0.0.1:1', policy={'max_tokens': 7},
                         price={'in': 1, 'cached': 1, 'write': 1, 'out': 2},
                         budget=0.0, ledger=tmp_path / 'spend.jsonl', api_key='same-key')
    try:
        request = urllib.request.Request(meter.url + '/v1/chat/completions',
                    data=json.dumps({'model': 'm', 'messages': [], 'reasoning': {'enabled': False},
                                     'max_tokens': 900}).encode())
        try:
            urllib.request.urlopen(request)
        except urllib.error.HTTPError as exc:
            assert exc.code == 402
        else:
            raise AssertionError('budget must block the request')
        assert meter.calls[0]['status'] == 402
        assert meter.calls[0]['params'] == {'max_tokens': 7}
        assert meter.reserved == 0
    finally:
        meter.close()


def test_price_validation_and_cache_write_premium():
    import pytest
    for value in ('1,2', '1,2,3,nan', '-1,2,3,4', '1,2,3,inf'):
        with pytest.raises(ValueError):
            try_it.parse_price(value)
    row = {'prompt': 100, 'cached': 60, 'cache_write': 30, 'completion': 10}
    assert try_it.listed_cost(row, try_it.parse_price('2,0.2,2.5,10')) == 207 / 1e6


def test_ask_empty_choices_and_reasoning_only():
    from types import SimpleNamespace as NS
    client = NS(chat=NS(completions=NS(create=lambda **kw: NS(choices=[]))))
    assert try_it.ask(client, 'm', [], {}) == ('', 'no_choices')
    client.chat.completions.create = lambda **kw: NS(choices=[NS(message=NS(content=None), finish_reason='length')])
    assert try_it.ask(client, 'm', [], {}) == ('', 'length')


def test_fresh_create_app_and_start_discover_declared_provider(tmp_path):
    # Fresh interpreters: no earlier test/import can accidentally pre-register it.
    for entry in ('create_app', 'start'):
        code = '''
from kairos.core import registries
from kairos.extensions.channels import openai_api
assert 'openrouter' not in registries.provider_prefixes()
if ENTRY == 'create_app':
    openai_api.create_app()
else:
    import uvicorn
    uvicorn.run = lambda app, **kwargs: None
    openai_api.OpenAIChannel().start(None)
assert 'openrouter' in registries.provider_prefixes()
print('declared provider discovered')
'''.replace('ENTRY', repr(entry))
        env = try_it.engine_env('openrouter', 'fake', {
            'KAIROS_USO': 'modello', 'KAIROS_SICUREZZA': 'aperto',
            'KAIROS_SERVE_MODELS': 'openrouter:vendor/model',
            'KAIROS_OPENAI_API_KEY': 'unit-test-key-0123456789', 'KAIROS_PROJECT_DIR': str(tmp_path / entry)})
        out = subprocess.run([sys.executable, '-c', code], env=env, cwd=tmp_path,
                             capture_output=True, text=True, timeout=60)
        assert out.returncode == 0, out.stderr[-2000:]
        assert 'declared provider discovered' in out.stdout


def test_engine_minimal_env_and_failure_log(tmp_path, monkeypatch, capsys):
    import pytest
    monkeypatch.setenv('KAIROS_SERVE_MODELS', 'bad:inherited')
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'do-not-copy')
    env = try_it.engine_env('openrouter', 'selected', {})
    assert 'KAIROS_SERVE_MODELS' not in env and 'ANTHROPIC_API_KEY' not in env
    assert env['OPENROUTER_API_KEY'] == 'selected'
    # Invalid served id fails in the actual CLI, before any provider call.
    meter = try_it.Meter('http://127.0.0.1:1')
    try:
        with pytest.raises(RuntimeError, match='process exited'):
            try_it.start_engine('openrouter', '', 'selected', meter, str(tmp_path))
        assert 'cannot serve' in capsys.readouterr().err
        assert meter.calls == []
    finally:
        meter.close()


def test_direct_openai_and_local_paths_use_same_wire_policy(tmp_path):
    for provider in ('openai', 'local'):
        folder = tmp_path / provider
        folder.mkdir()
        stub, root = try_it.start_stub('--empty')
        meter = try_it.Meter(root, policy=try_it.wire_policy(provider, 12), api_key='same-key')
        engine = None
        try:
            engine, base, key, served = try_it.start_engine(
                provider, 'stub-model', 'same-key', meter, str(folder), local=provider == 'local')
            bare = try_it.OpenAI(base_url=meter.url + '/v1', api_key='same-key', max_retries=0)
            client = try_it.OpenAI(base_url=base, api_key=key, max_retries=0)
            messages = [{'role': 'user', 'content': 'hello'}]
            meter.arm = 'bare'
            assert try_it.ask(bare, 'stub-model', messages, try_it.request_options(provider, 12)) == ('', 'length')
            meter.arm = 'kairos'
            import pytest
            with pytest.raises(Exception, match='empty answer'):
                try_it.ask(client, served, messages, try_it.request_options(provider, 12))
            # The engine rejects empty provider answers, rather than silently continuing.
            assert {c['api'] for c in meter.calls} == {'chat/completions'}
            assert {c['arm'] for c in meter.calls} == {'bare', 'kairos'}
            assert all(c['params'] == try_it.wire_policy(provider, 12) for c in meter.calls)
        finally:
            try_it.stop(engine)
            try_it.stop(stub)
            meter.close()


def test_meter_tracks_empty_length_and_connection_errors(tmp_path):
    stub, root = try_it.start_stub('--empty')
    meter = try_it.Meter(root, policy={'max_tokens': 8}, price=try_it.parse_price('1,1,1,2'),
                         budget=1, ledger=tmp_path / 'spend.jsonl')
    try:
        client = try_it.OpenAI(base_url=meter.url + '/v1', api_key='unused', max_retries=0)
        assert try_it.ask(client, 'stub-model', [{'role': 'user', 'content': 'hello'}], {}) == ('', 'length')
        assert meter.calls[0]['empty'] == 1
        assert meter.calls[0]['finish_reason'] == 'length'
        reserved = meter.reserved
        assert reserved > 0
        try_it.stop(stub)
        import pytest
        with pytest.raises(Exception):
            try_it.ask(client, 'stub-model', [], {})
        assert meter.calls[-1]['status'] == 502
        assert meter.reserved > reserved
    finally:
        try_it.stop(stub)
        meter.close()
    resumed = try_it.Meter('http://127.0.0.1:1', price=try_it.parse_price('1,1,1,2'),
                           budget=1, ledger=tmp_path / 'spend.jsonl')
    try:
        assert resumed.reserved == meter.reserved
    finally:
        resumed.close()


def test_meter_forwards_identical_credentials_and_provider_pinning():
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    seen = []

    class Capture(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            seen.append((self.headers.get('Authorization'), body))
            raw = json.dumps({'choices': [{'message': {'content': 'answer'}, 'finish_reason': 'stop'}],
                              'usage': {'prompt_tokens': 100, 'completion_tokens': 5,
                                        'completion_tokens_details': {'reasoning_tokens': 2}}}).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Capture)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    pin = {'provider': {'order': ['chosen'], 'allow_fallbacks': False}}
    meter = try_it.Meter(f'http://127.0.0.1:{server.server_port}', policy=try_it.wire_policy('openrouter', 10),
                         inject=pin, api_key='selected')
    try:
        client = try_it.OpenAI(base_url=meter.url + '/v1', api_key='wrong-key', max_retries=0)
        for arm in ('bare', 'kairos'):
            meter.arm = arm
            assert try_it.ask(client, 'm', [], {'max_tokens': 100,
                'extra_body': {'reasoning': {'enabled': arm == 'bare'}, 'temperature': 0.7}}) == ('answer', 'stop')
        assert seen[0] == seen[1]
        assert seen[0][0] == 'Bearer selected'
        assert seen[0][1]['provider'] == pin['provider']
        assert seen[0][1]['max_tokens'] == 10
        totals = try_it.sum_calls(meter.calls)
        assert totals['completion'] == 10 and totals['reasoning'] == 4
    finally:
        meter.close()
        server.shutdown()
        server.server_close()


def test_openrouter_price_api_unavailable_and_current_shapes(monkeypatch):
    import io
    import json
    import urllib.error
    monkeypatch.setattr(try_it.urllib.request, 'urlopen',
                        lambda *a, **k: (_ for _ in ()).throw(urllib.error.URLError('offline')))
    assert try_it.openrouter_price('m') is None
    payload = {'data': [{'id': 'm', 'pricing': {'prompt': '0.000002', 'completion': '0.00001',
                    'input_cache_read': '0.0000002', 'input_cache_write': '0.0000025'}}]}
    monkeypatch.setattr(try_it.urllib.request, 'urlopen', lambda *a, **k: io.BytesIO(json.dumps(payload).encode()))
    import pytest
    assert try_it.openrouter_price('m') == pytest.approx({'in': 2, 'cached': 0.2, 'write': 2.5, 'out': 10})
    assert try_it.openrouter_price('unknown') is None
    payload['data'][0]['pricing']['prompt'] = '-1'
    assert try_it.openrouter_price('m') is None
