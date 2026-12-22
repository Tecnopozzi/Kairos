"""The POSIX shell and interpreter a stand-in client uses, on Linux and on Windows.

On Windows ``subprocess.run(shell=True)`` is cmd.exe, and ``bash.exe`` or ``python3.exe`` under
WindowsApps/System32 are the WSL launcher and the Microsoft Store alias, not a usable sh or Python.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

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


def posix_sh() -> str | None:
    """A real POSIX sh, or None when the host has none."""
    found = _usable(shutil.which('sh')) or _usable(shutil.which('bash'))
    if found or os.name != 'nt':
        return found
    return _git_bash()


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
