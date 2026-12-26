"""The bridge and channel preserve client commands and results."""
from __future__ import annotations

import json
import pytest
from kairos.core.verifica_completamento import execution_record
from kairos.extensions.channels import openai_engine as oe
from test_delivery_new_files_unit import _execution
from client_shell import run_sh


@pytest.mark.parametrize('command', ['ls', "cat > app.py <<'EOF'\nx = 1\n", "python3 - <<'EOF'\nprint(42)\n", 'pytest tests/test_mod.py'])
def test_bridge_and_guards_preserve_worker_command(tmp_path, command):
    execution = _execution()
    bridge = execution.bridge
    seen = []
    class Shell:
        def put(self, event):
            args = oe._worker_guards(execution, event[1], event[2], False)
            received = json.loads(args)['command']
            seen.append(received)
            if command.startswith('pytest'):
                bridge.inbox.put(json.dumps({'output': '1 passed', 'exit_code': 0}))
            else:
                result = run_sh(received, cwd=tmp_path, capture_output=True, text=True)
                bridge.inbox.put(result.stdout.strip())
    bridge.outbox = Shell()
    result = bridge.call('bash', {'command': command})
    if not command.startswith('pytest'):
        assert seen == [command]
    else:
        assert 'engine-command-exit-' not in seen[0]
        assert '_k_created_rc' not in seen[0]
    assert execution.pending_command == command
    assert 'engine-command-exit-' not in str(result)
    if command.startswith('cat'):
        assert (tmp_path / 'app.py').read_text() == 'x = 1\n'
    if command.startswith('python3'):
        assert result == '42'
    if command.startswith('pytest'):
        oe._record_test_run(execution, result)
        assert len(execution.test_runs) == 1
        assert execution_record('bash', {}, result)['exit_code'] == 0


@pytest.mark.parametrize('arguments', [{'restart': True}, {'command': 'C-c', 'is_input': True}])
def test_controls_reach_client_without_scripts(arguments):
    execution = _execution()
    assert json.loads(oe._worker_guards(execution, 'bash', json.dumps(arguments), False)) == arguments


def test_channel_snapshots_once_then_replays_worker_calls(tmp_path):
    import threading
    from types import SimpleNamespace
    from test_delivery_new_files_unit import _repo, _git

    repo, execution = _repo(tmp_path / 'repo'), _execution()
    _git(repo, 'restore', 'main.py')
    (repo / 'user.py').write_text('user\n')
    turn = SimpleNamespace(execution=execution, cancelled=threading.Event(), story=[], scope='unit', resume_result='')
    command = 'echo q > n1.py; exit 3'
    execution.bridge.outbox.put(('call', 'bash', json.dumps({'command': command})))
    pause, _ = oe.advance(turn, '', RuntimeError)
    probe = json.loads(pause.call['function']['arguments'])['command']
    assert '--before' in probe and command not in probe
    assert execution.bridge.inbox.get_nowait() == ''  # Reply to the previous fake step.
    turn.resume_result = run_sh(probe, cwd=repo, capture_output=True, text=True).stdout
    pause, _ = oe.advance(turn, '', RuntimeError)
    received = json.loads(pause.call['function']['arguments'])['command']
    assert received == command
    assert execution.bridge.inbox.empty()
    result = run_sh(received, cwd=repo, capture_output=True, text=True)
    assert result.returncode == 3
    execution.bridge.completion_state['completion_history'].append(
        execution_record('bash', {'command': command}, result.stdout + result.stderr))
    turn.resume_result = result.stdout
    execution.bridge.outbox.put(('call', 'bash', json.dumps({'command': 'ls'})))
    pause, _ = oe.advance(turn, '', RuntimeError)
    assert json.loads(pause.call['function']['arguments'])['command'] == 'ls'
    check = oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    output = run_sh(check['command'], cwd=repo, capture_output=True, text=True).stdout
    assert oe._new_files_written(output, []) == ['n1.py']


def test_channel_snapshots_before_editor_creates_first_file(tmp_path):
    import threading
    from types import SimpleNamespace
    from test_delivery_new_files_unit import _repo, _git

    repo, execution = _repo(tmp_path / 'repo'), _execution()
    _git(repo, 'restore', 'main.py')
    editor = {'command': 'create', 'path': str(repo / 'feature.py'), 'file_text': 'value = 1\n'}
    execution.bridge.tools.append({'type': 'function', 'function': {
        'name': 'str_replace_editor', 'parameters': {'type': 'object', 'properties': {
            'command': {'type': 'string'}, 'path': {'type': 'string'}}}}})
    turn = SimpleNamespace(execution=execution, cancelled=threading.Event(), story=[], scope='unit', resume_result='')
    execution.bridge.outbox.put(('call', 'str_replace_editor', json.dumps(editor)))
    pause, _ = oe.advance(turn, '', RuntimeError)
    assert pause.call['function']['name'] == 'bash'
    probe = json.loads(pause.call['function']['arguments'])['command']
    assert '--before' in probe
    turn.resume_result = run_sh(probe, cwd=repo, capture_output=True, text=True, check=True).stdout
    execution.bridge.inbox.get_nowait()
    pause, _ = oe.advance(turn, '', RuntimeError)
    assert pause.call['function']['name'] == 'str_replace_editor'
    assert json.loads(pause.call['function']['arguments']) == editor
    (repo / 'feature.py').write_text(editor['file_text'], encoding='utf-8')
    execution.bridge.completion_state['completion_history'].append(
        execution_record('str_replace_editor', editor, 'File created successfully'))
    turn.resume_result = 'File created successfully'
    execution.bridge.outbox.put(('call', 'bash', json.dumps({'command': 'submit'})))
    pause, _ = oe.advance(turn, '', RuntimeError)
    check = json.loads(pause.call['function']['arguments'])['command']
    turn.resume_result = run_sh(check, cwd=repo, capture_output=True, text=True, check=True).stdout
    execution.bridge.inbox.get_nowait()
    execution.bridge.outbox.put(('done', 'finished'))
    oe.advance(turn, '', RuntimeError)
    note = execution.bridge.inbox.get_nowait()
    assert 'feature.py' in note
    assert 'empty diff' not in note


@pytest.mark.parametrize('arguments', [{'command': 'C-c', 'is_input': True}, {'restart': True}])
def test_initial_snapshot_preserves_terminal_controls(arguments):
    execution = _execution()
    assert oe._initial_file_check(execution, 'bash', json.dumps(arguments)) is None
    assert execution.initial_files_checked is False
    assert execution.installed_scripts == set()
    assert oe._initial_file_check(execution, 'bash', json.dumps({'command': 'ls'})) is not None
