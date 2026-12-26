"""Defects found by the independent review of lot G: every case runs the real client commands in a shell."""
from __future__ import annotations

import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from kairos.core import client_tools, router_engine
from kairos.core import verifica_completamento as completion
from kairos.core.client_tools import ClientBridge
from kairos.extensions.channels import openai_engine as oe

from client_shell import run_sh

_SHELL = [{'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}]
posix_only = pytest.mark.skipif(os.name == 'nt', reason='POSIX modes, signals or venv layout')


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def _commit(repo: Path) -> None:
    _git(repo, 'add', '.')
    _git(repo, '-c', 'user.name=t', '-c', 'user.email=t@example.org', 'commit', '-qm', 'base')


@pytest.fixture
def repo(tmp_path, monkeypatch) -> Path:
    (tmp_path / 'tmp').mkdir()
    monkeypatch.setenv('TMPDIR', str(tmp_path / 'tmp'))
    path = tmp_path / 'repo'
    path.mkdir()
    _git(path, 'init', '-q')
    (path / '.gitignore').write_text('build/\n.venv/\n')
    (path / 'value.txt').write_text('base\n')
    _commit(path)
    (path / 'value.txt').write_text('working\n')
    return path


def _base(repo: Path, line: str, cd: str = '') -> str:
    done = run_sh(completion._BASELINE_PROBE.format(cd=cd, line=line), bash=True, cwd=repo,
                  capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.partition(completion._BASELINE_MARK)[2]


# 1. The measurement on the original code


def test_original_code_sees_ignored_files_without_touching_them(repo):
    (repo / 'build').mkdir()
    (repo / 'build' / 'ext.so').write_text('compiled\n')
    base = _base(repo, 'cat value.txt build/ext.so; if grep -q base value.txt; then echo overwritten > build/ext.so; fi')
    assert 'base\ncompiled\n' in base and completion._BASELINE_RESTORED in base
    assert (repo / 'build' / 'ext.so').read_text() == 'compiled\n'
    assert not list((repo.parent / 'tmp').iterdir())


def test_a_regression_beside_an_ignored_extension_is_not_already_red(repo, monkeypatch):
    """The original is green with its compiled file: the engine must not call the red pre-existing."""
    (repo / 'build').mkdir()
    (repo / 'build' / 'ext.py').write_text('VALUE = 1\n')
    (repo / 'app.py').write_text('RESULT = 1\n')
    (repo / 'test_app.py').write_text(
        'import sys\nsys.path.insert(0, "build")\n'
        'def test_app():\n    import ext, app\n    assert app.RESULT == ext.VALUE\n')
    _commit(repo)
    (repo / 'app.py').write_text('RESULT = 2\n')
    line = shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest -q -p no:cacheprovider test_app.py'
    bridge = ClientBridge(tools=[])
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: run_sh(
        command, bash=True, cwd=repo, capture_output=True, text=True).stdout)
    state = bridge.completion_state
    state.update(completion_reproduction_warned=True, completion_history=[
        {'strumento': 'bash', 'argomenti': {'command': "sed -i 's/1/2/' app.py"}, 'esito': ''},
        {'strumento': 'bash', 'argomenti': {'command': line}, 'esito': '1 failed in 0.1s'}])
    for _ in range(3):
        completion.richiamo_riproduzione(state)
    assert 'Red only with the changes: test_app.py::test_app' in state.get('red_run_handover', '')
    assert state['baseline_red_units'] == []


def test_an_absolute_cd_still_measures_the_original_code(repo):
    line = f'cd {shlex.quote(repo.as_posix())} && cat value.txt'
    base = _base(repo, line, cd=f'cd {shlex.quote(repo.as_posix())}\n')
    assert 'base\n' in base and 'working' not in base


@posix_only
def test_a_cd_through_a_symlink_still_measures_the_original_code(repo):
    link = repo.parent / 'link'
    link.symlink_to(repo, target_is_directory=True)
    base = _base(repo, f'cd {link} && cat value.txt', cd=f'cd {link}\n')
    assert 'base\n' in base and 'working' not in base


@posix_only
@pytest.mark.parametrize('call', ['.venv/bin/show', '{repo}/.venv/bin/show', 'show'])
def test_an_editable_install_in_the_repo_venv_imports_the_original_code(repo, call, monkeypatch):
    (repo / 'src').mkdir()
    (repo / 'src' / 'pkg_review_g.py').write_text('VALUE = "ORIGINAL"\n')
    _commit(repo)
    (repo / 'src' / 'pkg_review_g.py').write_text('VALUE = "CURRENT"\n')
    subprocess.run([sys.executable, '-m', 'venv', '--without-pip', str(repo / '.venv')], check=True)
    site, = (repo / '.venv').glob('lib/python*/site-packages')
    (site / 'editable.pth').write_text(f'{repo}/src\n')
    script = repo / '.venv' / 'bin' / 'show'
    script.write_text(f'#!{repo}/.venv/bin/python\nimport pkg_review_g\nprint(pkg_review_g.VALUE)\n')
    script.chmod(0o755)
    monkeypatch.setenv('PATH', f'{repo}/.venv/bin{os.pathsep}' + os.environ['PATH'])
    base = _base(repo, call.format(repo=repo))
    assert 'ORIGINAL' in base and 'CURRENT' not in base
    assert (site / 'editable.pth').read_text() == f'{repo}/src\n'


@posix_only
def test_ignored_files_over_the_ceiling_give_no_measurement(repo):
    (repo / 'build').mkdir()
    (repo / 'build' / 'large').write_text('x')
    tools = repo.parent / 'tools'
    tools.mkdir()
    (tools / 'du').write_text('#!/bin/sh\necho "99999999 x"\n')
    (tools / 'du').chmod(0o755)
    line = 'echo RAN'
    done = subprocess.run(['bash', '-c', completion._BASELINE_PROBE.format(cd='', line=line)], cwd=repo,
                          env={**os.environ, 'PATH': f'{tools}{os.pathsep}' + os.environ['PATH']},
                          capture_output=True, text=True)
    base = done.stdout.partition(completion._BASELINE_MARK)[2]
    assert 'not measured' in base and 'RAN' not in base and completion._BASELINE_RESTORED not in base


# 5. Worktree records of the user


def test_the_users_missing_worktree_record_survives_the_probe(repo):
    moved = repo.parent / 'external-disk'
    _git(repo, 'worktree', 'add', '-q', '--detach', str(moved), 'HEAD')
    shutil.rmtree(moved)
    _base(repo, 'cat value.txt')
    assert moved.as_posix() in _git(repo, 'worktree', 'list')


@posix_only
@pytest.mark.parametrize('folder_left', [True, False])
def test_a_killed_probe_is_removed_by_the_next_one_only(repo, folder_left):
    ready = repo.parent / 'ready'
    # The second run of the line, inside the original tree, stays alive until it is killed.
    line = f'if grep -q base value.txt; then touch {ready}; sleep 60; fi'
    probe = completion._BASELINE_PROBE.format(cd='', line=line)
    running = subprocess.Popen(['bash', '-c', probe], cwd=repo, start_new_session=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(200):
            if ready.exists():
                break
            try:
                running.wait(0.05)
            except subprocess.TimeoutExpired:
                pass
        assert ready.exists()
        live = _git(repo, 'worktree', 'list')
        assert len(live.splitlines()) == 2
        _base(repo, 'cat value.txt')
        assert _git(repo, 'worktree', 'list') == live, 'a probe still running keeps its tree'
    finally:
        os.killpg(running.pid, 9)
        running.wait()
    if not folder_left:
        shutil.rmtree(repo.parent / 'tmp')
        (repo.parent / 'tmp').mkdir()
    _base(repo, 'cat value.txt')
    assert len(_git(repo, 'worktree', 'list').splitlines()) == 1
    assert not list((repo.parent / 'tmp').iterdir())


# 2. and 4. The worker's own command


def _worker(repo: Path, command: str) -> subprocess.CompletedProcess:
    """The command as the engine forwards it once a patch was saved, under the usual umask 022."""
    execution = oe.EngineExecution(ClientBridge(tools=_SHELL))
    execution.saved_patches.append('deadbeef')
    wrapped = json.loads(oe._worker_guards(execution, 'bash', json.dumps({'command': command}), False))['command']
    return run_sh('umask 022\n' + wrapped, bash=True, cwd=repo, capture_output=True, text=True)


@posix_only
@pytest.mark.parametrize('command', [
    'mkdir newpkg && echo x > newpkg/mod.py',
    'mkdir newpkg && echo x > newpkg/mod.py && git checkout -- value.txt',
    'python3 -m pytest --version; mkdir newpkg && echo x > newpkg/mod.py',
])
def test_the_engine_umask_does_not_reach_the_workers_files(repo, command):
    done = _worker(repo, command + '; umask')
    assert '0022' in done.stdout.splitlines(), done.stdout + done.stderr
    assert stat.S_IMODE((repo / 'newpkg').stat().st_mode) == 0o755
    assert stat.S_IMODE((repo / 'newpkg' / 'mod.py').stat().st_mode) == 0o644


@posix_only
def test_files_restored_by_the_worker_keep_its_umask_and_engine_databases_stay_private(repo):
    done = _worker(repo, 'python3 -m pytest --version; git checkout -- value.txt')
    assert (repo / 'value.txt').read_text() == 'base\n', done.stderr
    assert stat.S_IMODE((repo / 'value.txt').stat().st_mode) == 0o644
    databases = list((repo.parent / 'tmp').glob('kairos-*.sqlite3'))
    assert {p.name.split('-')[1] for p in databases} == {'tests', 'restores'}
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in databases)


@pytest.mark.parametrize('prefix', ['', 'git checkout -- value.txt\n'])
def test_an_unclosed_heredoc_runs_as_the_worker_wrote_it(repo, prefix):
    done = _worker(repo, prefix + "cat > f.py <<'EOF'\nprint(1)\n  EOF")
    assert done.returncode == 0, done.stderr
    assert (repo / 'f.py').read_text().splitlines() == ['print(1)', '  EOF']
