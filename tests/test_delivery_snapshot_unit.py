"""Delivered names come from actual creations during this turn."""
from __future__ import annotations

import json
from kairos.extensions.channels import openai_engine as oe
from test_delivery_new_files_unit import _execution, _repo
from client_shell import run_sh


def _worker(execution, repo, command):
    initial = oe._initial_file_check(execution, 'bash', json.dumps({'command': 'echo'}))
    if initial:
        run_sh(initial['command'], cwd=repo, capture_output=True, text=True, check=True)
    wrapped = oe._worker_guards(execution, 'bash', json.dumps({'command': command}), False)
    result = run_sh(json.loads(wrapped)['command'], cwd=repo, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    from kairos.core.verifica_completamento import execution_record
    execution.bridge.completion_state['completion_history'].append(
        execution_record('bash', {'command': command}, result.stdout + result.stderr))


def _delivery(execution, repo):
    check = oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    result = run_sh(check['command'], cwd=repo, capture_output=True, text=True)
    return result.stdout


def test_snapshot_excludes_user_files_and_outside_names(tmp_path):
    repo, execution = _repo(tmp_path / 'repo'), _execution()
    (repo / 'notes.txt').write_text('user', encoding='utf-8')
    outside = tmp_path / 'notes.txt'
    _worker(execution, repo, f"echo x > '{outside}'; echo x >> notes.txt; mkdir -p pkg; cd pkg; echo x > 'caffè notes.txt'")
    output = _delivery(execution, repo)
    assert oe._new_files_written(output, []) == ['pkg/caffè notes.txt']
    assert 'delivery-new-file: notes.txt' not in output


def test_created_files_list_is_bounded_and_follows_checks(tmp_path):
    repo, execution = _repo(tmp_path / 'repo'), _execution()
    _worker(execution, repo, 'touch ' + ' '.join(f'n{i}.txt' for i in range(100)))
    output = _delivery(execution, repo)
    names = oe._new_files_written(output, [])
    assert 0 < len(names) <= 20
    assert len(output) < 6000
    assert 'omitted' in output


def test_state_without_start_snapshot_names_nothing(tmp_path):
    repo, execution = _repo(tmp_path / 'repo'), _execution()
    assert oe._new_files_written(_delivery(execution, repo), []) == []


def test_terminal_command_reaches_client_verbatim():
    execution = _execution()
    wrapped = oe._worker_guards(execution, 'bash', json.dumps({'command': 'submit'}), False)
    assert json.loads(wrapped)['command'] == 'submit'


def test_tracked_and_total_delivery_counts_are_separate(tmp_path):
    repo, execution = _repo(tmp_path / 'repo'), _execution()
    _worker(execution, repo, 'echo x > created.py')
    output = _delivery(execution, repo)
    assert 'delivery-tracked-diff: 1 tracked paths' in output
    assert 'delivery-diff: 2 changed paths' in output


def test_user_file_created_during_task_is_not_attributed_to_worker(tmp_path):
    from kairos.core.verifica_completamento import execution_record

    repo, execution = _repo(tmp_path / 'repo'), _execution()
    command = 'echo worker > own.py'
    _worker(execution, repo, command)
    execution.bridge.completion_state['completion_history'].append(execution_record('bash', {'command': command}, ''))
    (repo / 'notes.txt').write_text('created by user during the task', encoding='utf-8')
    output = _delivery(execution, repo)
    assert oe._new_files_written(output, []) == ['own.py']
    assert 'notes.txt' not in output
    assert 'delivery-diff: 2 changed paths' in output


def test_user_creation_alone_cannot_hide_empty_tracked_delivery(tmp_path):
    from test_delivery_new_files_unit import _git

    repo, execution = _repo(tmp_path / 'repo'), _execution()
    _git(repo, 'restore', 'main.py')
    _worker(execution, repo, 'echo read-only')
    (repo / 'notes.txt').write_text('user', encoding='utf-8')
    output = _delivery(execution, repo)
    assert 'delivery-diff: 0 changed paths' in output
    assert oe._new_files_written(output, []) == []
