"""Proxy reale su loopback; aritmetica verificata con contatori noti."""
import json
from pathlib import Path
import re
import httpx
import pytest

import run as proof


def test_autogen_saved_requests_and_system_handover(tmp_path):
    capture = proof.record()
    path = tmp_path / 'requests.json'
    path.write_text(json.dumps(capture))
    calls = json.loads(path.read_text())['arms'].get('autogen', [])
    assert len(calls) == 40
    assert capture['versions']['autogen-agentchat'] == '0.7.5'
    assert capture['versions']['autogen-ext'] == '0.7.5'
    saved = json.loads((Path(__file__).parent / 'requests.json').read_text())
    assert len(saved['arms']['autogen']) == 40
    for index, call in enumerate(calls):
        role = list(proof.role_proof.ROLES)[index % 4]
        assert call['turn'] == index // 4 + 1 and call['role'] == role
        messages = call['body']['messages']
        assert messages[0] == {'role': 'system', 'content': proof.role_proof.ROLES[role]}
        assert all(m['role'] != 'developer' for m in messages)
        assert any(m.get('content') == capture['script'][0]['request'] for m in messages)
        if call['turn'] > 1:
            assert any(m.get('content') == capture['script'][0]['writer'] for m in messages)
    assert calls[0]['body']['messages'][0] != calls[1]['body']['messages'][0]
    assert saved['arms']['autogen'] == calls


def test_proxy_preserves_body_and_script():
    body = {"model": "capture", "messages": [{"role": "user", "content": "hello"}],
            "tools": [{"type": "function", "function": {"name": "handoff", "parameters": {}}}]}
    reply = {"content": "script", "tool_calls": [{"id": "one", "type": "function",
             "function": {"name": "handoff", "arguments": "{}"}}]}
    with proof.Proxy([reply]) as proxy, httpx.Client(trust_env=False) as client:
        response = client.post(proxy.url + "/chat/completions", json=body)
        assert response.status_code == 200
        assert response.json()["choices"][0]["message"]["tool_calls"] == reply["tool_calls"]
        assert proxy.bodies == [body]
        assert client.post(proxy.url + "/chat/completions", json=body).status_code == 500


def test_replay_exact_bodies_and_math(tmp_path):
    body = {"model": "capture", "messages": [{"role": "system", "content": "fixed"}],
            "tools": [], "max_tokens": 16, "temperature": 0}
    capture = {"versions": {}, "arms": {arm: [{"turn": 1, "role": "writer", "body": body}]
               for arm in ("openai_agents", "kairos", "plain_bare", "plain_kairos")}}
    samples = [(100, 10, 90, 45), (120, 80, 40, 20), (50, 30, 20, 10), (60, 20, 40, 20)]
    def respond(_body):
        prompt, cache, processed, ms = samples.pop(0)
        return {"usage": {"prompt_tokens": prompt, "completion_tokens": 1,
                          "prompt_tokens_details": {"cached_tokens": 7}},
                "timings": {"cache_n": cache, "prompt_n": processed, "prompt_ms": ms}}
    with proof.Proxy(measure=respond) as server:
        result = proof.replay(capture, server.url, "real", dry_run=True)
        assert server.bodies == [{**body, "model": "real"}] * 4
    arms = result["totals"]["arms"]
    assert arms["openai_agents"]["prompt_tokens"] == 100
    assert arms["openai_agents"]["cached_tokens"] == 10
    assert arms["openai_agents"]["recomputed_tokens"] == 90
    assert arms["openai_agents"]["prompt_ms"] == 45
    assert arms["openai_agents"]["ratio_recomputed_over_kairos"] == 2.25
    assert result["totals"]["ratio_plain_bare_over_plain_kairos"] == 0.5
    assert result["dry_run"] is True
    assert len(result["calls"]) == 4


def test_missing_counters_do_not_claim_a_ratio():
    records = [{"arm": arm, "wall_s": 0.1, "usage": None, "timings": None}
               for arm in ("openai_agents", "kairos")]
    result = proof.compute(records)
    assert result["arms"]["openai_agents"]["ratio_recomputed_over_kairos"] is None


def test_replay_failure_keeps_partial_records():
    capture = {"versions": {}, "arms": {"kairos": [
        {"turn": 1, "role": "worker", "body": {"model": "m", "messages": []}}] * 2}}
    with proof.Proxy([{"content": "one"}]) as server:
        result = proof.replay(capture, server.url, "m", dry_run=True)
    assert result["error"] and len(result["calls"]) == 1
    assert result["totals"]["arms"]["kairos"]["ratio_recomputed_over_kairos"] is None


@pytest.mark.parametrize('arm,driver,count', [
    ('openai_agents', proof.record_openai, 4),
    ('langgraph', proof.record_langgraph, 7),
    ('agno', proof.record_agno, 7),
])
def test_real_framework_consumes_script_and_changes_head(arm, driver, count):
    script = proof.conversation(2)
    replies, labels = proof.scripted_replies(arm, script)
    with proof.local_only(), proof.Proxy(replies) as server:
        driver(server.url, script)
        assert len(server.bodies) == count * 2 and not server.replies
        for (turn, role), body in zip(labels, server.bodies):
            assert proof.role_proof.ROLES[role] in body['messages'][0]['content']
            if turn == 2:
                assert any(m['role'] == 'user' and m.get('content') == script[0]['request']
                           for m in body['messages'])
                assert any(m['role'] == 'assistant' and m.get('content') == script[0]['writer']
                           for m in body['messages'])
        assert server.bodies[0]['messages'][0] != server.bodies[1]['messages'][0]
        assert script[0]['request'] in json.dumps(server.bodies[1]['messages'])


def test_record_blocks_external_network():
    import socket
    with proof.local_only(), socket.socket() as sock, pytest.raises(RuntimeError, match='record forbids'):
        sock.connect(('192.0.2.1', 9))


@pytest.mark.parametrize('arm,driver', [
    ('openai_agents', proof.record_openai), ('langgraph', proof.record_langgraph),
    ('agno', proof.record_agno), ('autogen', proof.record_autogen),
])
def test_final_history_keeps_only_closed_exchanges(arm, driver):
    script = proof.conversation(3)
    # Il router del copione è identico: etichettarlo distingue lavoro passato e corrente.
    for turn, step in enumerate(script, 1):
        step['router'] += f' (turn {turn})'
    replies, labels = proof.scripted_replies(arm, script)
    with proof.local_only(), proof.Proxy(replies) as server:
        driver(server.url, script, history_mode='final')
    assert len(server.bodies) == len(labels) and not server.replies
    for (turn, role), body in zip(labels, server.bodies):
        text = '\n'.join(m.get('content') or '' for m in body['messages']).replace('\\n', '\n')
        for past in script[:turn - 1]:
            assert past['request'] in text and past['writer'] in text
            assert all(past[internal] not in text for internal in ('router', 'worker', 'reviewer'))
        # Il lavoro corrente continua ad arrivare ai ruoli successivi.
        if role == 'writer':
            assert script[turn - 1]['worker'] in text
            assert script[turn - 1]['reviewer'] in text


def stable(value):
    """The exact text of a capture, minus what LangGraph draws at random in every process: tool-call UUIDs and tool order."""
    value = json.loads(json.dumps(value))
    for calls in value.values():
        for call in calls:
            call['body'].get('tools', []).sort(key=lambda tool: tool['function']['name'])
    seen = {}
    return re.sub(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}',
                  lambda match: seen.setdefault(match[0], f'uuid-{len(seen)}'), json.dumps(value, indent=2))


def test_one_user_reproduces_the_saved_capture():
    saved = json.loads((Path(__file__).parent / 'requests.json').read_text())
    capture = proof.record(turns=10, users=1)
    assert list(capture) == ['proof', 'history', 'versions', 'engine', 'turns', 'script', 'arms']
    assert json.dumps(capture['script']) == json.dumps(saved['script'])
    # Compared as a boolean: a diff of two 5 MB strings would take pytest minutes.
    same = stable(capture['arms']) == stable(saved['arms'])
    assert same


def test_two_users_share_the_system_prompt_and_nothing_after_it():
    capture = proof.record(turns=2, users=2)
    assert capture['users'] == 2 and len(capture['scripts']) == 2
    alone = proof.record_user(capture['scripts'][1], 'native')
    for arm, calls in capture['arms'].items():
        one, two = ([call for call in calls if call['user'] == user] for user in (1, 2))
        assert len(one) == len(two) == len(calls) / 2
        assert [(c['turn'], c['role']) for c in one] == [(c['turn'], c['role']) for c in two]
        for left, right in zip(one, two):
            left, right = left['body']['messages'], right['body']['messages']
            assert left[0]['role'] == 'system' and left[0] == right[0]
            assert left[1]['role'] == 'user' and left[1] != right[1]
        # The second user is a conversation of their own: recorded alone it is the same.
        same = stable({arm: [{k: v for k, v in c.items() if k != 'user'} for c in two]}) == stable({arm: alone[arm]})
        assert same, arm
    first, second = capture['scripts']
    for left, right in zip(first, second):
        assert all(left[key] != right[key] for key in ('request', 'worker', 'reviewer', 'writer'))


def test_replay_interleaves_users_and_reports_each_one():
    def call(user, turn, role):
        return {'user': user, 'turn': turn, 'role': role,
                'body': {'model': 'capture', 'messages': [{'role': 'user', 'content': f'{user}/{turn}/{role}'}]}}
    # Stored as recorded: all of user 1, then all of user 2. The roles are not in alphabetical order.
    calls = [call(user, turn, role) for user in (1, 2) for turn in (1, 2) for role in ('router', 'worker', 'reviewer')]
    capture = {'versions': {}, 'users': 2, 'arms': {'agno': calls, 'kairos': calls}}

    def respond(body):
        user = int(body['messages'][0]['content'][0])
        return {'usage': {'prompt_tokens': 10 * user}, 'timings': {'cache_n': 0, 'prompt_n': 10 * user, 'prompt_ms': 1}}
    with proof.Proxy(measure=respond) as server:
        result = proof.replay(capture, server.url, 'real', dry_run=True)
        order = [body['messages'][0]['content'] for body in server.bodies]
    assert order == ['1/1/router', '1/1/worker', '1/1/reviewer', '2/1/router', '2/1/worker', '2/1/reviewer',
                     '1/2/router', '1/2/worker', '1/2/reviewer', '2/2/router', '2/2/worker', '2/2/reviewer'] * 2
    assert result['users'] == 2
    assert [row['user'] for row in result['calls'][:7]] == [1, 1, 1, 2, 2, 2, 1]
    total = result['totals']['arms']['agno']
    assert total['recomputed_tokens'] == 180 and total['ratio_recomputed_over_kairos'] == 1
    assert {user: row['recomputed_tokens'] for user, row in total['users'].items()} == {1: 60, 2: 120}
