"""Source in probes does not describe the client's errors or operating system."""
from __future__ import annotations

import pytest

from test_judgment_client_steps_unit import start, _judgment, pytestmark
from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.ciclope import completion_locations as cl


@pytest.mark.parametrize('content', ['raise EOFError("unexpected end of file")', 'DATA = "' + 'A' * 1100 + '"'])
def test_tail_only_diff_is_not_a_shell_truncation_error(start, monkeypatch, content):
    from kairos import config

    monkeypatch.setattr(config, 'OPENAI_CLIENT_COMMAND_LIMIT', -1)
    client = start(clip=lambda output: output[-4000:] if 'engine-section' in output else output)
    vc.delivery_diff()
    (client.repo / 'mod.py').write_text(''.join(f'VALUE_{n} = {n}\n' for n in range(500)) + content + '\n')
    client.bridge.completion_state.pop('diff_probe_cache', None)
    _judgment()
    assert any('engine-section' in c and len(c) > cl.CLIENT_COMMAND_LIMIT for c in client.calls)
    assert not client.bridge.windows_client


@pytest.mark.parametrize('wrapped', [False, True])
def test_windows_paths_in_a_linux_diff_do_not_identify_the_client_os(start, monkeypatch, wrapped):
    from kairos import config

    monkeypatch.setattr(config, 'OPENAI_CLIENT_COMMAND_LIMIT', -1)
    client = start(clip=(lambda output: '<output>\n' + output + '</output>') if wrapped else lambda output: output)
    (client.repo / 'mod.py').write_text('# Example path: C:\\Users\\me\\x\nvalue = 2\n')
    assert 'C:\\Users\\me\\x' in _judgment()['diff']
    assert not client.bridge.windows_client


@pytest.mark.parametrize('wrapped', [False, True])
def test_windows_traceback_in_diff_context_is_not_client_error_output(start, monkeypatch, wrapped):
    from kairos import config
    from test_judgment_client_steps_unit import _commit

    monkeypatch.setattr(config, 'OPENAI_CLIENT_COMMAND_LIMIT', -1)
    client = start(clip=(lambda output: '<output>\n' + output + '</output>') if wrapped else lambda output: output)
    original = (client.repo / 'mod.py').read_text()
    traceback = 'Traceback (most recent call last):\n  File "C:\\Users\\dev\\repo\\client.py", line 3\n'
    (client.repo / 'trace.txt').write_text(traceback + original)
    _commit(client.repo)
    (client.repo / 'trace.txt').write_text(traceback + original + 'changed\n')
    assert '   File "C:' in client.bridge.call('bash', {'command': 'git diff --unified=3'})
    assert not client.bridge.windows_client


def test_cat_of_an_indented_windows_traceback_does_not_identify_the_client_os(start):
    client = start()
    (client.repo / 'trace.txt').write_text('  File "C:\\Users\\dev\\repo\\client.py", line 3\n')
    output = client.bridge.call('bash', {'command': 'cat trace.txt'})
    assert '  File "C:' in output
    assert not client.bridge.windows_client


@pytest.mark.parametrize('command', ['cat trace.txt', "'cat' trace.txt", 'cd . && cat trace.txt',
                                     'cat trace.txt | cat'])
def test_cat_of_a_complete_windows_traceback_is_still_file_content(start, command):
    client = start()
    traceback = ('Traceback (most recent call last):\n'
                 '  File "C:\\Users\\dev\\repo\\client.py", line 3\n'
                 'RuntimeError: failed\n')
    (client.repo / 'trace.txt').write_text(traceback)
    assert client.bridge.call('bash', {'command': command}) == traceback
    assert not client.bridge.windows_client


@pytest.mark.parametrize('command,windows', [('cat trace.txt', False), ('python client.py', True)])
@pytest.mark.parametrize('escaped', [False, True])
def test_historical_traceback_keeps_its_source_command(command, windows, escaped):
    import json

    from kairos.extensions.channels import openai_engine as oe
    from test_judgment_client_steps_unit import _TOOL

    traceback = ('Traceback (most recent call last):\n'
                 '  File "C:\\Users\\dev\\repo\\client.py", line 3\n'
                 'RuntimeError: failed\n')
    messages = [
        {'role': 'assistant', 'tool_calls': [{'id': 'call1', 'type': 'function', 'function': {
            'name': 'bash', 'arguments': json.dumps({'command': command})}}]},
        {'role': 'tool', 'tool_call_id': 'call1', 'content': json.dumps(traceback) if escaped else traceback},
    ]
    assert oe._windows_client(messages, [_TOOL]) is windows


def test_a_traceback_quoted_by_the_user_is_not_a_client_platform_signal():
    from kairos.extensions.channels import openai_engine as oe

    assert not oe._windows_client([{'role': 'user', 'content': (
        'Traceback (most recent call last):\n'
        '  File "C:\\Users\\dev\\repo\\client.py", line 3\n')}], [])


def test_historical_runtime_markers_remain_visible_in_client_json_metadata():
    import json

    from kairos.extensions.channels import openai_engine as oe

    output = json.dumps({'content': [{'type': 'text', 'text': 'MINGW64_NT-10.0'}]})
    assert oe._windows_client([{'role': 'tool', 'content': output}], [])
