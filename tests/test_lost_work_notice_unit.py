"""Work wiped by the worker's own git command is named with its exact, quoted restore command."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path

from kairos.core.client_tools import ClientBridge
from kairos.extensions.channels import openai_engine as oe

from client_shell import run_sh

_SHELL = [{'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}]
_HOSTILE = "a';echo PWNED;'.py"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def _repo(path: Path) -> Path:
    path.mkdir()
    _git(path, 'init', '-q')
    _git(path, 'config', 'user.email', 't@t')
    _git(path, 'config', 'user.name', 't')
    for name in ('main.py', _HOSTILE):
        (path / name).write_text('old\n', encoding='utf-8')
    _git(path, 'add', '.')
    _git(path, 'commit', '-qm', 'base')
    for name in ('main.py', _HOSTILE):
        (path / name).write_text('new\n', encoding='utf-8')
    return path


class _Client:
    def __init__(self, repo: Path, tmp: Path) -> None:
        self.repo = repo
        self.env = {**os.environ, 'TMPDIR': str(tmp)}
        self.execution = oe.EngineExecution(ClientBridge(tools=_SHELL))

    def worker(self, command: str) -> str:
        """The worker's command as the engine forwards it, run by the client's shell."""
        wrapped = oe._worker_guards(self.execution, 'bash', json.dumps({'command': command}), False)
        return self.run(json.loads(wrapped)['command'])

    def run(self, command: str) -> str:
        result = run_sh(command, cwd=self.repo, env=self.env, capture_output=True, text=True)
        return result.stdout + result.stderr


def _restore(output: str) -> str:
    line = next(line for line in output.splitlines() if line.startswith('[kairos]') and 'A git command discarded' in line)
    return line.split('To re-apply them: ', 1)[1]


def test_bare_stash_names_stash_pop_on_every_step_while_the_tree_is_empty(tmp_path):
    repo = _repo(tmp_path / 'repo')
    client = _Client(repo, tmp_path)
    first = client.worker('git stash')
    assert 'no changes against HEAD' in first
    restore = _restore(first)
    assert shlex.split(restore) == ['git', '-C', repo.as_posix(), 'stash', 'pop']
    # The engine only informs: the work is still gone until the model runs the command.
    assert _git(repo, 'diff', 'HEAD', '--name-only') == ''
    assert _restore(client.worker('ls')) == restore
    client.run(restore)
    assert (repo / 'main.py').read_text(encoding='utf-8') == 'new\n'
    assert '[kairos]' not in client.worker('ls')


def test_partial_checkout_names_quoted_files_once_and_the_apply_command_is_safe(tmp_path):
    repo = _repo(tmp_path / 'repo')
    client = _Client(repo, tmp_path)
    output = client.worker('git checkout -- ' + shlex.quote(_HOSTILE))
    restore = _restore(output)
    argv = shlex.split(restore)
    assert argv[:4] == ['git', '-C', repo.as_posix(), 'apply']
    assert argv[4] == '--include=' + _HOSTILE and argv[5].endswith('.patch') and len(argv) == 6
    assert 'main.py' not in output.split('To re-apply')[0]
    # Same missing set and a non-empty tree: said once, not at every step.
    assert '[kairos]' not in client.worker('ls')
    ran = client.run(restore)
    assert 'PWNED' not in ran
    assert (repo / _HOSTILE).read_text(encoding='utf-8') == 'new\n'


def test_empty_delivery_hold_carries_the_restore_command(tmp_path):
    repo = _repo(tmp_path / 'repo')
    client = _Client(repo, tmp_path)
    client.worker('git stash')
    bridge = client.execution.bridge
    bridge.terminal_contract = ('bash', 'command', 'submit')
    bridge.completion_state['completion_reproduction'] = {'completion_has_edit': True}
    check = oe._empty_diff_check(client.execution, 'bash', json.dumps({'command': 'submit'}))
    output = client.run('\n'.join([check['command'], *client.execution.held_checks]))
    assert 'delivery-diff: 0 changed paths' in output
    assert shlex.split(_restore(output))[-2:] == ['stash', 'pop']


def test_without_a_discarding_command_nothing_is_wrapped(tmp_path):
    client = _Client(_repo(tmp_path / 'repo'), tmp_path)
    arguments = json.dumps({'command': 'ls'})
    assert oe._worker_guards(client.execution, 'bash', arguments, False) == arguments


def _one_file_repo(path: Path) -> Path:
    """A repository where only main.py is modified: discarding it empties the tracked diff."""
    repo = _repo(path)
    (repo / _HOSTILE).write_text('old\n', encoding='utf-8')
    return repo


def _notes(output: str) -> list[str]:
    return [line for line in output.splitlines() if 'A git command discarded' in line]


def test_a_later_discard_on_a_clean_tree_keeps_naming_the_first_patch(tmp_path):
    repo = _one_file_repo(tmp_path / 'repo')
    client = _Client(repo, tmp_path)
    first = _restore(client.worker('git checkout -- main.py'))
    # Nothing left to save: this tag has no patch and must not hide the first one.
    second = client.worker('git checkout -- main.py')
    assert _restore(second) == first
    client.run(first)
    assert (repo / 'main.py').read_text(encoding='utf-8') == 'new\n'


def test_files_saved_only_in_an_older_patch_are_still_named(tmp_path):
    repo = _repo(tmp_path / 'repo')
    client = _Client(repo, tmp_path)
    client.worker('git checkout -- main.py')
    output = client.worker('git checkout -- ' + shlex.quote(_HOSTILE))
    notes = _notes(output)
    assert len(notes) == 2, output
    assert any(': main.py.' in note for note in notes)
    assert any(shlex.quote(_HOSTILE) in note.split('. They were saved')[0] for note in notes)
    for note in notes:
        client.run(_restore(note))
    for name in ('main.py', _HOSTILE):
        assert (repo / name).read_text(encoding='utf-8') == 'new\n'


def test_a_file_discarded_twice_is_restored_from_its_latest_saved_state(tmp_path):
    repo = _one_file_repo(tmp_path / 'repo')
    client = _Client(repo, tmp_path)
    client.worker('git checkout -- main.py')
    (repo / 'main.py').write_text('newer\n', encoding='utf-8')
    notes = _notes(client.worker('git checkout -- main.py'))
    assert len(notes) == 1
    client.run(_restore(notes[0]))
    assert (repo / 'main.py').read_text(encoding='utf-8') == 'newer\n'


def test_notice_survives_a_command_that_leaves_the_repository(tmp_path):
    repo = _one_file_repo(tmp_path / 'repo')
    client = _Client(repo, tmp_path)
    output = client.worker('git checkout -- main.py && cd ' + shlex.quote(str(tmp_path)))
    assert shlex.split(_restore(output))[:4] == ['git', '-C', repo.as_posix(), 'apply']
