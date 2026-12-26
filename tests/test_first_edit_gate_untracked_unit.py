"""First-edit gate: only changes of source tracked by git wait for a failing check on the original code."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest

from kairos.core import guardia_uscita, proof_runs, router_engine

from client_shell import SH, run_sh


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True)


# The probe is POSIX sh: a PowerShell/cmd client gets none (covered by the unmeasured test).
posix = pytest.mark.skipif(SH is None or shutil.which('git') is None, reason='needs sh and git')
posix_path = pytest.mark.skipif(os.name == 'nt', reason='the stand-in PATH is made of POSIX directories and links')


@pytest.fixture()
def tmp_path() -> Any:
    """Outside /tmp (and the Windows temporary directory): the gate treats it as the worker's scratch area, never as source."""
    root = Path(tempfile.mkdtemp(dir='/var/tmp' if Path('/var/tmp').is_dir() else Path.home()))
    yield root
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path / 'repo'
    (root / 'pkg').mkdir(parents=True)
    (root / 'pkg' / 'mod.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    _git(root, 'init', '-q')
    _git(root, 'add', '.')
    _git(root, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'init')
    return root


def _client_in(monkeypatch: Any, cwd: Path | None, env: dict[str, str] | None = None) -> None:
    """The client's shell runs the engine probe from cwd; None = no POSIX probe (PowerShell client)."""
    def probe(command: str) -> str | None:
        if cwd is None:
            return None
        return run_sh(command, cwd=cwd, capture_output=True, text=True, env=env).stdout
    monkeypatch.setattr(router_engine, '_client_probe', probe)
    monkeypatch.setattr(guardia_uscita, 'scatto', lambda *a, **k: None)


def _refusal(command: str) -> str:
    state: dict[str, Any] = {'completion_history': []}
    return proof_runs.first_edit_refusal(state, 'bash', {'command': command})


@posix
def test_system_path_outside_any_repository_is_not_refused(tmp_path: Path, monkeypatch: Any) -> None:
    workspace = tmp_path / 'app'
    workspace.mkdir()
    _client_in(monkeypatch, workspace)
    target = tmp_path / 'srv' / 'site'
    assert _refusal(f'install -d -m 0755 {target}') == ''


@posix
def test_system_file_written_by_redirection_is_not_refused(tmp_path: Path, monkeypatch: Any, repo: Path) -> None:
    _client_in(monkeypatch, repo)  # the client sits in a repository, the file is outside it
    target = tmp_path / 'etc' / 'site.conf'
    assert _refusal(f"echo 'listen 8080;' > {target}") == ''


@posix
def test_tracked_source_in_repository_without_red_proof_is_still_refused(monkeypatch: Any, repo: Path) -> None:
    _client_in(monkeypatch, repo)
    refusal = _refusal(f"sed -i 's/return 1/return 2/' {repo / 'pkg' / 'mod.py'}")
    assert refusal.startswith('NOT EXECUTED: this command changes')
    assert 'a source file' in refusal


@posix
def test_tracked_source_by_absolute_path_from_outside_the_repository_is_refused(
        tmp_path: Path, monkeypatch: Any, repo: Path) -> None:
    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    _client_in(monkeypatch, elsewhere)
    assert _refusal(f"sed -i 's/return 1/return 2/' {repo / 'pkg' / 'mod.py'}").startswith('NOT EXECUTED:')


@posix
def test_relative_edit_after_cd_inside_repository_is_refused(monkeypatch: Any, repo: Path) -> None:
    _client_in(monkeypatch, repo)
    assert _refusal("cd pkg && sed -i 's/return 1/return 2/' mod.py").startswith('NOT EXECUTED:')


def test_unmeasured_client_keeps_refusing_system_edits(tmp_path: Path, monkeypatch: Any) -> None:
    _client_in(monkeypatch, None)
    assert _refusal(f'install -d -m 0755 {tmp_path / "srv"}').startswith('NOT EXECUTED:')


def _fake_git(tmp_path: Path, script: str | None) -> dict[str, str]:
    """A PATH with sh and dirname, and git replaced by script (None = no git at all)."""
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for tool in ('sh', 'dirname'):
        (bin_dir / tool).symlink_to(shutil.which(tool))
    if script is not None:
        (bin_dir / 'git').write_text('#!/bin/sh\n' + script, encoding='utf-8')
        (bin_dir / 'git').chmod(0o755)
    return {'PATH': str(bin_dir), 'HOME': str(tmp_path)}


@posix
@posix_path
@pytest.mark.parametrize('git', [None, 'echo "fatal: detected dubious ownership in repository" >&2; exit 128'],
                         ids=['git-missing', 'dubious-ownership'])
def test_git_that_cannot_answer_keeps_the_gate_closed(tmp_path: Path, monkeypatch: Any, git: str | None) -> None:
    target = tmp_path / 'app' / 'mod.py'
    target.parent.mkdir()
    target.write_text('x = 1\n', encoding='utf-8')
    _client_in(monkeypatch, target.parent, _fake_git(tmp_path, git))
    assert _refusal(f"sed -i 's/1/2/' {target}").startswith('NOT EXECUTED:')


@posix
@posix_path
def test_tilde_path_is_asked_from_the_home_directory(tmp_path: Path, monkeypatch: Any, repo: Path) -> None:
    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    _client_in(monkeypatch, elsewhere, {'PATH': '/usr/bin:/bin', 'HOME': str(repo)})
    assert _refusal("sed -i 's/return 1/return 2/' ~/pkg/mod.py").startswith('NOT EXECUTED:')


@posix
@pytest.mark.skipif(os.name == 'nt', reason='on Windows C: exists: there test_windows_parity_unit measures it')
def test_windows_path_is_unmeasured_and_refused(tmp_path: Path, monkeypatch: Any) -> None:
    _client_in(monkeypatch, tmp_path)
    assert _refusal(r"sed -i 's/1/2/' 'C:\\work\\mod.py'").startswith('NOT EXECUTED:')


@posix
def test_relative_path_is_asked_from_the_edit_calls_own_directory(
        tmp_path: Path, monkeypatch: Any, repo: Path) -> None:
    elsewhere = tmp_path / 'elsewhere'
    (elsewhere / 'pkg').mkdir(parents=True)
    (elsewhere / 'pkg' / 'mod.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    _client_in(monkeypatch, elsewhere)  # the previous command ran outside any repository
    state: dict[str, Any] = {'completion_history': []}
    edit = {'command': "sed -i 's/return 1/return 2/' pkg/mod.py", 'cwd': str(repo)}
    assert proof_runs.first_edit_refusal(state, 'bash', edit).startswith('NOT EXECUTED:')
    # A directory the client cannot enter is unmeasured: the gate stays closed.
    edit['cwd'] = str(tmp_path / 'missing')
    assert proof_runs.first_edit_refusal(state, 'bash', edit).startswith('NOT EXECUTED:')
