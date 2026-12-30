"""The POSIX shell and interpreter a stand-in client uses, on Linux and on Windows.

On Windows ``subprocess.run(shell=True)`` is cmd.exe, and ``bash.exe`` or ``python3.exe`` under
WindowsApps/System32 are the WSL launcher and the Microsoft Store alias, not a usable sh or Python.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

_LAUNCHERS = ('windowsapps', 'system32')


def _usable(path: str | None) -> str | None:
    if path and not any(part in path.lower() for part in _LAUNCHERS):
        return path
    return None


def _git_bash() -> str | None:
    """The sh shipped with Git for Windows, found from git itself when sh is not on PATH."""
    git = shutil.which('git')
    if not git:
        return None
    for root in (Path(git).parent.parent, Path(git).parent.parent.parent):
        for candidate in (root / 'usr' / 'bin' / 'sh.exe', root / 'bin' / 'sh.exe'):
            if candidate.is_file():
                return str(candidate)
    return None


def _unwrapped(path: str) -> str:
    """Git for Windows' bin/sh.exe is a launcher that puts its own git back on PATH; usr/bin/sh.exe is the
    shell itself and runs the command with the PATH it is given (a client without git stays without)."""
    shell = Path(path)
    inner = shell.parent.parent / 'usr' / 'bin' / shell.name
    return str(inner) if shell.parent.name.lower() == 'bin' and inner.is_file() else path


def posix_sh() -> str | None:
    """A real POSIX sh, or None when the host has none."""
    found = _usable(shutil.which('sh')) or _usable(shutil.which('bash'))
    if os.name != 'nt':
        return found
    return _unwrapped(found) if found else _git_bash()


def python_word(path: str | None = None) -> str:
    """The interpreter name a client command should use on this host's PATH."""
    return 'python3' if _usable(shutil.which('python3', path=path)) else 'python'


def client_env(env: dict[str, str] | None = None) -> dict[str, str] | None:
    """A Git Bash session has its own usr/bin (head, sed, wc) first on PATH; a bare sh.exe does not."""
    if os.name != 'nt' or not SH:
        return env
    base = dict(os.environ if env is None else env)
    base['PATH'] = os.path.dirname(SH) + os.pathsep + base.get('PATH', '')
    return base


SH = posix_sh()
PYTHON = python_word()


def run_sh(command: str, *, env: dict[str, str] | None = None, bash: bool = False,
           **kwargs) -> subprocess.CompletedProcess:
    """Run a client command in the POSIX sh, like ``shell=True`` does on Linux (``bash``: there, bash instead of sh).

    On Windows the command goes through a file: a native launcher cuts ``sh -c`` at 8191 characters
    (the client shell command-length limit), a ceiling that only the tests about it should meet.
    """
    if os.name != 'nt':
        return subprocess.run(['bash', '-c', command] if bash else command, shell=not bash, env=env, **kwargs)
    if SH is None:
        pytest.skip('no POSIX sh on this host: the client commands are POSIX')
    if kwargs.get('text'):
        kwargs.setdefault('encoding', 'utf-8')
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / 'command.sh'
        script.write_text(command, encoding='utf-8', newline='\n')
        return subprocess.run([SH, script.as_posix()], env=client_env(env), **kwargs)
