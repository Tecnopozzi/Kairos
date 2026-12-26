"""Windows counterparts of POSIX behaviour: process trees, locks, paths, line endings, encodings.

What needs the real system runs on both; the Windows lock is simulated on POSIX because
``msvcrt`` exists only there.
"""
from __future__ import annotations

import errno
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from kairos.core import file_lock, proof_runs, router_engine
from kairos.extensions.channels import openai_engine
from kairos.extensions.daimones.core.ciclope.completion_locations import CLIENT_PYTHON
from kairos.extensions.daimones.core.dedalo import dedalo, shell_vera
from kairos.extensions.daimones.core.demiurgo import gate_fatto

from client_shell import SH, client_env, run_sh

# The child starts a grandchild that inherits its pipes and beats into a file while it lives.
_PARENT = """
import pathlib, subprocess, sys, time
beat = sys.argv[1]
subprocess.Popen([sys.executable, '-c',
    'import sys, time\\nwhile True:\\n    open(sys.argv[1], "a").write("x"); time.sleep(0.05)', beat])
while not pathlib.Path(beat).exists():
    time.sleep(0.02)
print('ready', flush=True)
time.sleep(float(sys.argv[2]))
"""


def _run_parent(beat: Path, seconds: float, timeout: int):
    return dedalo._run_process([sys.executable, '-c', _PARENT, str(beat), str(seconds)],
                               beat.parent, os.environ.copy(), timeout)


def _still_beating(beat: Path) -> bool:
    time.sleep(0.3)
    size = beat.stat().st_size
    time.sleep(0.5)
    return beat.stat().st_size != size


@pytest.mark.parametrize('protected', [False, True])
def test_timeout_stops_the_grandchild_and_returns(tmp_path, monkeypatch, protected):
    monkeypatch.setattr(dedalo.client_tools, 'protected', lambda: protected)
    beat = tmp_path / 'beat'
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        _run_parent(beat, 600, 3)
    assert time.monotonic() - started < 20, 'the open pipes of the grandchild held the call'
    assert not _still_beating(beat)


def test_clean_exit_leaves_no_grandchild(tmp_path, monkeypatch):
    """The grandchild holds the pipes: the call ends by its timeout, and nothing keeps running."""
    monkeypatch.setattr(dedalo.client_tools, 'protected', lambda: True)
    beat = tmp_path / 'beat'
    with pytest.raises(subprocess.TimeoutExpired):
        _run_parent(beat, 0, 3)
    assert not _still_beating(beat)


@pytest.mark.skipif(os.name == 'nt', reason='no descendant leaves a Windows job this way')
def test_descendant_that_left_the_group_cannot_hold_the_call(tmp_path, monkeypatch):
    monkeypatch.setattr(dedalo.client_tools, 'protected', lambda: True)
    pid_file = tmp_path / 'pid'
    script = ("import pathlib, subprocess, sys, time\n"
              "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True)\n"
              "pathlib.Path(sys.argv[1]).write_text(str(child.pid))\n"
              "print('partial', flush=True)\ntime.sleep(60)\n")
    started = time.monotonic()
    try:
        with pytest.raises(subprocess.TimeoutExpired) as stopped:
            dedalo._run_process([sys.executable, '-c', script, str(pid_file)], tmp_path, os.environ.copy(), 2)
        assert time.monotonic() - started < 20
        assert 'partial' in stopped.value.output
    finally:
        os.kill(int(pid_file.read_text(encoding='utf-8')), 9)


def _windows_lock(monkeypatch, failures: list[int]) -> list[int]:
    calls: list[int] = []

    def locking(fd: int, mode: int, size: int) -> None:
        calls.append(mode)
        if failures:
            raise OSError(failures.pop(0), 'locked')

    monkeypatch.setattr(file_lock, 'fcntl', None)
    monkeypatch.setattr(file_lock, 'msvcrt',
                        SimpleNamespace(LK_LOCK=1, LK_NBLCK=2, LK_UNLCK=0, locking=locking))
    return calls


def test_blocking_lock_outlives_the_ten_attempts_of_msvcrt(tmp_path, monkeypatch):
    calls = _windows_lock(monkeypatch, [errno.EDEADLK, errno.EDEADLK])
    with (tmp_path / 'lock').open('w+b') as handle:
        file_lock.lock_ex(handle)
        assert calls == [1, 1, 1]


@pytest.mark.parametrize('nonblocking, error, raised', [
    (False, errno.EACCES, PermissionError), (False, errno.EBADF, OSError),
    (True, errno.EACCES, BlockingIOError), (True, errno.EDEADLK, BlockingIOError),
])
def test_lock_errors_are_raised_not_retried(tmp_path, monkeypatch, nonblocking, error, raised):
    calls = _windows_lock(monkeypatch, [error])
    with (tmp_path / 'lock').open('w+b') as handle, pytest.raises(raised):
        file_lock.lock_ex(handle, nonblocking=nonblocking)
    assert len(calls) == 1


@pytest.mark.parametrize('path', [
    r'C:\repo\tests\test_widget.py', r'tests\test_widget.py', r'pkg\widget_test.go',
    r'C:\Users\me\AppData\Local\Temp\repro.txt', '/c/Users/me/AppData/Local/Temp/repro.txt',
    r'%TEMP%\repro.txt', r'$env:TEMP\repro.txt',
])
def test_windows_proof_paths_are_not_the_delivered_source(path):
    assert proof_runs._proof_path(path, set())


@pytest.mark.parametrize('path', [
    r'C:\repo\src\widget.py', r'src\widget.py', r'C:\repo\AppData\Local\Temperature\widget.py',
    r'C:\repo\testing\widget.py',
])
def test_windows_sources_stay_sources(path):
    assert not proof_runs._proof_path(path, set())


def _edit(path: Path, **arguments) -> str:
    done = subprocess.run([sys.executable, '-c', shell_vera._EDITOR, json.dumps({'path': str(path), **arguments})],
                          capture_output=True, env={**os.environ, 'PYTHONUTF8': '1'})
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout.decode('utf-8')


@pytest.mark.parametrize('ending', [b'\n', b'\r\n'])
def test_editor_keeps_the_line_ending_of_the_file(tmp_path, ending):
    target = tmp_path / 'widget.py'
    target.write_bytes(ending.join([b'one', b'two', b'three', b'']))
    _edit(target, command='str_replace', old_str='one\ntwo', new_str='one\n2')
    assert target.read_bytes() == ending.join([b'one', b'2', b'three', b''])
    _edit(target, command='insert', insert_line=1, new_str='added')
    assert target.read_bytes() == ending.join([b'one', b'added', b'2', b'three', b''])


def test_editor_accepts_the_line_ending_it_keeps(tmp_path):
    target = tmp_path / 'widget.py'
    target.write_bytes(b'one\r\ntwo\r\n')
    _edit(target, command='str_replace', old_str='one\r\ntwo', new_str='1\r\n2')
    assert target.read_bytes() == b'1\r\n2\r\n'


def test_editor_lists_a_directory(tmp_path):
    (tmp_path / 'b.txt').touch()
    (tmp_path / 'a').mkdir()
    assert _edit(tmp_path, command='view').split() == ['a', 'b.txt']


def test_editor_creates_files_with_line_feeds(tmp_path):
    target = tmp_path / 'new.py'
    _edit(target, command='create', file_text='one\ntwo\n')
    assert target.read_bytes() == b'one\ntwo\n'


def _repository(path: Path) -> None:
    path.mkdir()
    for arguments in (['init', '-q'], ['config', 'user.email', 't@example.com'], ['config', 'user.name', 't'],
                      ['config', 'core.autocrlf', 'false']):
        subprocess.run(['git', *arguments], cwd=path, check=True)
    (path / 'note.txt').write_bytes('città → 日本\n'.encode())
    subprocess.run(['git', 'add', '-A'], cwd=path, check=True)
    subprocess.run(['git', 'commit', '-qm', 'base'], cwd=path, check=True)


def test_committed_text_is_read_as_utf8_whatever_the_locale(tmp_path, monkeypatch):
    _repository(tmp_path / 'repo')
    # What a Windows locale does to a text pipe opened without an encoding.
    monkeypatch.setattr(subprocess, '_text_encoding', lambda: 'cp1252')
    assert gate_fatto._git_show(tmp_path / 'repo', 'HEAD', 'note.txt') == 'città → 日本\n'


@pytest.mark.skipif(SH is None or shutil.which('git') is None, reason='needs a POSIX sh and git')
def test_client_script_prints_names_outside_the_windows_code_page(tmp_path):
    repo = tmp_path / 'città-日本'
    _repository(repo)
    git_dir = Path(subprocess.check_output(['git', 'rev-parse', '--absolute-git-dir'], cwd=repo,
                                           encoding='utf-8').strip())
    (git_dir / 'kairos-saved-1.patch').write_text('patch', encoding='utf-8')
    (tmp_path / 'notice.py').write_text(openai_engine._SAVED_PATCH_NOTICE, encoding='utf-8')
    # Red without UTF-8 mode only where the locale is not UTF-8, as on every Western Windows.
    env = {k: v for k, v in (client_env() or os.environ).items() if k not in ('PYTHONIOENCODING', 'PYTHONUTF8')}
    done = subprocess.run([SH, '-c', CLIENT_PYTHON + ' ../notice.py'], cwd=repo, capture_output=True, env=env)
    assert done.returncode == 0, done.stderr
    assert 'città-日本' in done.stdout.decode('utf-8')


def _outside_temporary_directories() -> Path:
    return Path(tempfile.mkdtemp(dir='/var/tmp' if Path('/var/tmp').is_dir() else Path.home()))


@pytest.mark.skipif(os.name != 'nt' or SH is None, reason='drive letters exist on Windows only')
def test_git_bash_client_measures_drive_letter_paths(monkeypatch):
    area = _outside_temporary_directories()
    try:
        _repository(area / 'repo')
        monkeypatch.setattr(router_engine, '_client_probe', lambda command: run_sh(
            command, cwd=area, capture_output=True, text=True).stdout)
        tracked, outside = area / 'repo' / 'note.txt', area / 'other' / 'site.conf'
        for spell in (str, Path.as_posix):
            assert proof_runs._tracked_by_git([spell(tracked)]) is True
            assert proof_runs._tracked_by_git([spell(outside)], strict=True) is False
    finally:
        shutil.rmtree(area, ignore_errors=True)


@pytest.mark.skipif(os.name == 'nt' or SH is None, reason='a client without drives')
@pytest.mark.parametrize('path', [r'C:\work\mod.py', 'C:/work/mod.py', 'C:mod.py', r'pkg\mod.py'])
def test_posix_client_cannot_place_a_windows_path(tmp_path, monkeypatch, path):
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: run_sh(
        command, cwd=tmp_path, capture_output=True, text=True).stdout)
    assert proof_runs._tracked_by_git([path]) is None
