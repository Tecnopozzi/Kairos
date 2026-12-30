from __future__ import annotations

from _examples_offline import offline_network

import importlib.util
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    'stub_backend', Path(__file__).resolve().parent.parent / 'examples' / '_stub' / 'stub_backend.py')
stub = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(stub)


def test_stub_lists_model_and_answers_plain_and_streamed():
    server = ThreadingHTTPServer(('127.0.0.1', 0), stub.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_address[1]}/v1'
    try:
        models = json.load(urllib.request.urlopen(f'{base}/models', timeout=10))
        assert [m['id'] for m in models['data']] == ['stub-model']

        def post(body: dict) -> bytes:
            request = urllib.request.Request(f'{base}/chat/completions', data=json.dumps(body).encode(),
                                             headers={'Content-Type': 'application/json'})
            return urllib.request.urlopen(request, timeout=10).read()

        messages = [{'role': 'user', 'content': 'Hello'}]
        reply = json.loads(post({'model': 'stub-model', 'messages': messages}))
        assert reply['choices'][0]['message']['content'] == 'stub reply (5 chars received)'
        streamed = post({'model': 'stub-model', 'messages': messages, 'stream': True}).decode()
        assert 'stub reply (5 chars received)' in streamed and streamed.endswith('data: [DONE]\n\n')
    finally:
        server.shutdown()
        server.server_close()
