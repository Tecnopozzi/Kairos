"""Empty delivery remains measurable with untracked files present."""
from __future__ import annotations

import json
from types import SimpleNamespace
import threading

from kairos.extensions.channels import openai_engine as oe
from test_delivery_new_files_unit import _execution, _repo, _git
from client_shell import run_sh


def test_tracked_diff_stays_empty_with_untracked_files(tmp_path):
    repo = _repo(tmp_path / 'repo')
    _git(repo, 'restore', 'main.py')
    execution = _execution()
    check = oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    output = run_sh(check['command'].split('\n', 1)[0], cwd=repo,
                    capture_output=True, text=True).stdout
    assert 'delivery-tracked-diff: 0 tracked paths' in output
    execution.held_checks = []
    turn = SimpleNamespace(execution=execution, cancelled=threading.Event(), story=[], scope='unit',
                           resume_result=output)
    execution.bridge.outbox.put(('done', 'finished'))
    oe.advance(turn, '', RuntimeError)
    assert 'empty diff' in execution.bridge.inbox.get_nowait()


def test_new_file_only_delivery_is_not_an_empty_diff(tmp_path):
    repo = _repo(tmp_path / 'repo')
    _git(repo, 'restore', 'main.py')
    execution = _execution()
    initial = oe._initial_file_check(execution, 'bash', json.dumps({'command': 'echo'}))
    run_sh(initial['command'], cwd=repo, capture_output=True, text=True, check=True)
    (repo / 'feature.py').write_text('value = 1\n', encoding='utf-8')
    from kairos.core.verifica_completamento import execution_record
    execution.bridge.completion_state['completion_history'].append(execution_record(
        'str_replace_editor', {'command': 'create', 'path': str(repo / 'feature.py')}, 'File created'))
    check = oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    output = run_sh(check['command'], cwd=repo, capture_output=True, text=True, check=True).stdout
    execution.held_checks = []
    turn = SimpleNamespace(execution=execution, cancelled=threading.Event(), story=[], scope='unit',
                           resume_result=output)
    execution.bridge.outbox.put(('done', 'finished'))
    oe.advance(turn, '', RuntimeError)
    note = execution.bridge.inbox.get_nowait()
    assert 'feature.py' in note
    assert 'empty diff' not in note
