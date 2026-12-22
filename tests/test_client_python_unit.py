"""Client probes still run where `python3` is a dead alias and only `python` works (Windows)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from client_shell import SH
from kairos.core import client_tools, guardia_uscita
from kairos.extensions.daimones.core.ciclope import ciclope_guard
from kairos.extensions.daimones.core.ciclope.completion_locations import CLIENT_PYTHON

pytestmark = pytest.mark.skipif(SH is None or os.name == 'nt',
                                reason='the stand-in python3 alias is a POSIX sh script')
_TOOL = {'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}


def _store_alias_path(tmp_path: Path) -> str:
    """PATH where `python3` behaves like the Microsoft Store alias and `python` is real."""
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    alias = bindir / 'python3'
    alias.write_text('#!/bin/sh\necho "Python was not found" >&2\nexit 49\n')
    alias.chmod(0o755)
    (bindir / 'python').symlink_to(sys.executable)
    return f'{bindir}{os.pathsep}{os.environ["PATH"]}'


def _git(cwd: Path, *arguments: str) -> None:
    subprocess.run(['git', '-c', 'user.email=a@b', '-c', 'user.name=a', *arguments], cwd=cwd,
                   check=True, stdout=subprocess.DEVNULL)


def test_client_python_word_falls_back_to_python(tmp_path):
    path = _store_alias_path(tmp_path)
    done = subprocess.run([SH, '-c', CLIENT_PYTHON + " -c 'print(6 * 7)'"],
                          capture_output=True, text=True, env={**os.environ, 'PATH': path})
    assert done.stdout.strip() == '42', done.stderr


def test_declared_check_runs_through_python_when_python3_is_an_alias(tmp_path):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src' / 'widget.py').write_text('VALUE = 1\n')
    _git(tmp_path, 'init', '-q')
    _git(tmp_path, 'add', '-A')
    _git(tmp_path, 'commit', '-qm', 'base')
    (tmp_path / 'src' / 'widget.py').write_text('VALUE = 1\n\ndef parse_widget():\n    return 1\n')
    env = {**os.environ, 'PATH': _store_alias_path(tmp_path)}
    bridge = client_tools.ClientBridge(tools=[_TOOL])

    def serve() -> None:
        while (event := bridge.outbox.get()) is not None:
            command = json.loads(event[2])['command']
            done = subprocess.run([SH, '-c', command], cwd=tmp_path, capture_output=True,
                                  text=True, env=env)
            bridge.inbox.put(done.stdout + done.stderr)

    threading.Thread(target=serve, daemon=True).start()
    token = client_tools.BRIDGE.set(bridge)
    guardia_uscita.inizia('# Interface\nName: parse_widget\n')
    try:
        state = {'ciclope_written_text': '', 'ciclope_outputs_text': '', 'storia_chiamate': []}
        assert ciclope_guard.declared_but_absent(state) == []
    finally:
        client_tools.BRIDGE.reset(token)
        bridge.outbox.put(None)
