"""New untracked files written in the task are counted and shown to the worker before delivery (a reproduction case)."""
from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

from kairos.core.client_tools import ClientBridge
from kairos.core.verifica_completamento import execution_record
from kairos.extensions.channels import openai_engine as oe

from client_shell import run_sh

_SHELL = [{'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}]
WRITE = "cat > test_repro.py << 'EOF'\nprint(1)\nEOF\npython test_repro.py"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True)


def _repo(path: Path) -> Path:
    path.mkdir()
    _git(path, 'init', '-q')
    _git(path, 'config', 'user.email', 't@t')
    _git(path, 'config', 'user.name', 't')
    (path / 'main.py').write_text('old\n', encoding='utf-8')
    _git(path, 'add', '.')
    _git(path, 'commit', '-qm', 'base')
    (path / 'main.py').write_text('new\n', encoding='utf-8')
    (path / 'test_repro.py').write_text('print(1)\n', encoding='utf-8')  # written by the worker below
    (path / 'notes_of_the_user.txt').write_text('mine\n', encoding='utf-8')  # there before the task
    return path


def _execution() -> oe.EngineExecution:
    bridge = ClientBridge(tools=_SHELL)
    bridge.terminal_contract = ('bash', 'command', 'submit')
    bridge.completion_state['completion_reproduction'] = {'completion_has_edit': True}
    bridge.completion_state['completion_history'] = [
        execution_record('bash', {'command': WRITE}, '1'),
        execution_record('bash', {'command': "sed -i 's/old/new/' main.py"}, '')]
    execution = oe.EngineExecution(bridge)
    execution.phase = 'work'
    return execution


def _observed_delivery(tmp_path):
    repo, execution = _repo(tmp_path / 'repo'), _execution()
    initial = oe._initial_file_check(execution, 'bash', json.dumps({'command': 'echo'}))
    if initial:
        run_sh(initial['command'], cwd=repo, capture_output=True, text=True, check=True)
    wrapped = oe._worker_guards(execution, 'bash', json.dumps({'command': 'echo x > worker_repro.py'}), False)
    run_sh(json.loads(wrapped)['command'], cwd=repo, capture_output=True, text=True, check=True)
    execution.bridge.completion_state['completion_history'].append(
        execution_record('bash', {'command': 'echo x > worker_repro.py'}, ''))
    check = oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    output = run_sh(check['command'], cwd=repo, capture_output=True, text=True, check=True).stdout
    return execution, output


def test_the_check_counts_new_files_and_the_worker_sees_only_its_own(tmp_path):
    execution, output = _observed_delivery(tmp_path)
    assert 'delivery-diff: 2 changed paths' in output
    assert 'delivery-new-file: worker_repro.py' in output
    assert oe._new_files_written(output, execution.bridge.completion_state['completion_history']) == ['worker_repro.py']


def test_the_held_submit_names_the_new_files_once(tmp_path):
    execution, output = _observed_delivery(tmp_path)
    execution.held_checks = []
    turn = SimpleNamespace(execution=execution, cancelled=threading.Event(), story=[], scope='unit',
                           resume_result=output)
    execution.bridge.outbox.put(('done', 'finished'))
    oe.advance(turn, '', RuntimeError)
    note = execution.bridge.inbox.get_nowait()
    assert note.startswith('Delivery stopped once: these new files were created inside the repository')
    assert 'worker_repro.py' in note and 'notes_of_the_user.txt' not in note
