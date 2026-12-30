"""The submit check reaches the client below the Windows Git Bash command ceiling."""
from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import pytest

from kairos.core.client_tools import ClientBridge
from kairos.extensions.channels import openai_engine as oe
from kairos.extensions.daimones.core.ciclope.completion_locations import CLIENT_COMMAND_LIMIT

_SHELL = [{'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}]


@pytest.fixture(autouse=True)
def no_declared_ceiling(monkeypatch):
    monkeypatch.setattr(oe.config, 'OPENAI_CLIENT_COMMAND_LIMIT', -1)


def _execution(uname: str = 'MINGW64_NT-10.0-26100') -> oe.EngineExecution:
    """An execution whose client answered `uname -s` with ``uname`` (Git Bash by default)."""
    bridge = ClientBridge(tools=_SHELL)
    bridge.inbox.put(uname + '\n')
    bridge.call('bash', {'command': 'uname -s'}, heartbeat=True)
    bridge.outbox.get_nowait()
    bridge.terminal_contract = ('bash', 'command', 'submit')
    bridge.completion_state['completion_reproduction'] = {'completion_has_edit': True}
    execution = oe.EngineExecution(bridge)
    execution.declared = ['connect']
    execution.phase = 'work'
    return execution


def _command(pause: oe.ToolPause) -> str:
    return json.loads(pause.call['function']['arguments'])['command']


def test_fresh_submit_check_goes_out_in_commands_below_the_ceiling():
    execution = _execution()
    check = oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    commands = [check['command'], *execution.held_checks]
    assert len(commands) > 1
    assert all(len(command) <= CLIENT_COMMAND_LIMIT for command in commands), [len(c) for c in commands]
    sent = '\n'.join(commands)
    for name in ('kairos-tests-', 'kairos-final-tests-', 'kairos-declared-'):
        assert name in sent
    assert commands[0].startswith('git rev-parse --git-dir')


def test_installed_scripts_keep_the_check_in_one_command():
    execution = _execution()
    oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    execution.submit_checked = False
    check = oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    assert execution.held_checks == [] and len(check['command']) <= CLIENT_COMMAND_LIMIT


def test_held_submit_is_decided_on_the_output_of_every_check_call():
    execution = _execution()
    check = oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    rest = list(execution.held_checks)
    turn = SimpleNamespace(execution=execution, resume_result='delivery-diff: 0 changed paths\n',
                           cancelled=threading.Event(), story=[], scope='unit')
    for expected in rest:
        pause, _ = oe.advance(turn, '', RuntimeError)
        assert _command(pause) == expected
        assert execution.held_submit is not None
        turn.resume_result = 'later check output\n'
    execution.bridge.outbox.put(('done', 'finished'))
    answer, _ = oe.advance(turn, '', RuntimeError)
    assert answer == 'finished'
    note = execution.bridge.inbox.get_nowait()
    # The empty diff was printed by the first call only: the decision still sees it.
    assert note.startswith('Delivery stopped once: the working tree has no changes against HEAD')
    assert check['command'] != rest[0]


def test_linux_client_gets_the_submit_check_as_one_command():
    execution = _execution('Linux')
    check = oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    assert execution.held_checks == []
    assert len(check['command']) > CLIENT_COMMAND_LIMIT
    for name in ('kairos-tests-', 'kairos-final-tests-', 'kairos-declared-'):
        assert name in check['command']


def test_declared_ceiling_overrides_the_detected_platform(monkeypatch):
    monkeypatch.setattr(oe.config, 'OPENAI_CLIENT_COMMAND_LIMIT', 0)
    execution = _execution()
    oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    assert execution.held_checks == []


@pytest.mark.parametrize('output, windows', [
    ('platform win32 -- Python 3.12.0, pytest-8.0.0', True),
    ('Traceback (most recent call last):\n  File "C:\\Users\\dev\\repo\\a.py", line 3', True),
    ("'python3' is not recognized as an internal or external command", True),
    ('platform linux -- Python 3.12.0, pytest-8.0.0', False),
    ('File "/srv/users/dev/repo/a.py", line 3', False)])
def test_windows_output_markers(output, windows):
    assert oe.client_tools.windows_output(output) is windows
