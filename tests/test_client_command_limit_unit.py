"""Engine files reach a client whose `sh -c` cuts commands at 8191 characters (Windows Git Bash)."""
from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from pathlib import Path

import pytest

from client_shell import SH, client_env, run_sh
from kairos.core import client_tools, guardia_uscita
from kairos.extensions.channels import openai_engine
from kairos.extensions.daimones.core.ciclope import completion_locations as cl

pytestmark = pytest.mark.skipif(SH is None, reason='the probes are POSIX sh')
# Measured on the 5060 (22/12/2026): `sh.exe -c` started by a native program keeps 8191 characters.
_WINDOWS_CUT = 8191
_TOOL = {'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}


def _sh(command: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([SH, '-c', command[:_WINDOWS_CUT]], cwd=cwd, capture_output=True,
                          text=True, env=client_env())


def test_client_write_rebuilds_text_through_cut_commands(tmp_path):
    # Hashes do not compress: the text needs several pieces, as the location scanner does.
    text = ''.join(f"line {hashlib.sha256(str(n).encode()).hexdigest()}: 'q' \"d\" \\b é «»\n"
                   for n in range(400))
    target = (tmp_path / 'out.txt').as_posix()
    lines = cl.client_write(target, text)
    assert len(lines) > 1
    assert all(len(line) <= cl.CLIENT_COMMAND_LIMIT for line in lines)
    for line in lines:
        assert _sh(line, tmp_path).returncode == 0
    assert Path(target).read_text(encoding='utf-8') == text
    assert not Path(target + '.b64').exists()


@pytest.mark.parametrize('name', ['_TEST_SOURCE_STATE', '_REPEATED_RESTORE', '_FINAL_TEST_CHECK'])
def test_engine_script_install_fits_and_installs(tmp_path, monkeypatch, name):
    monkeypatch.setenv('TMPDIR', str(tmp_path))
    script = getattr(openai_engine, name)
    execution = type('Execution', (), {'installed_scripts': set()})()
    install, path = openai_engine._client_script(execution, 'kairos-unit', script)
    # At least 3 KB of the ceiling stay for the worker's own command that follows the install.
    assert len(install) <= _WINDOWS_CUT - 3000
    done = _sh(install + 'cat ' + path, tmp_path)
    assert done.returncode == 0, done.stderr
    assert done.stdout == script


@pytest.fixture
def no_declared_ceiling(monkeypatch):
    monkeypatch.setattr(openai_engine.config, 'OPENAI_CLIENT_COMMAND_LIMIT', -1)


@pytest.mark.parametrize('uname', ['MINGW64_NT-10.0-26100', 'Linux', 'silent Windows'])
def test_location_probe_returns_facts_through_cut_commands(tmp_path, no_declared_ceiling, uname):
    """Git Bash cuts at 8191 and gets pieces; a Linux client gets the probe uncut, as one command.

    A Windows client no output has revealed yet is recognised by the cut itself, and asked again."""
    windows, silent = uname != 'Linux', uname.startswith('silent')
    (tmp_path / 'src').mkdir()
    shared = '    return helper_line_used_in_two_places()\n'
    (tmp_path / 'src' / 'a.py').write_text('def keep():\n' + shared)
    (tmp_path / 'src' / 'b.py').write_text('def other():\n' + shared)
    for command in (['git', 'init', '-q'], ['git', 'add', '-A'],
                    ['git', '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'base']):
        subprocess.run(command, cwd=tmp_path, check=True)
    (tmp_path / 'src' / 'a.py').write_text('def keep():\n    return 0\n')
    bridge = client_tools.ClientBridge(tools=[_TOOL])
    sent: list[str] = []

    def serve() -> None:
        while (event := bridge.outbox.get()) is not None:
            command = json.loads(event[2])['command']
            if command == 'uname -s':
                bridge.inbox.put(uname + '\n')
                continue
            sent.append(command)
            done = _sh(command, tmp_path) if windows else run_sh(
                command, cwd=tmp_path, capture_output=True, text=True)
            bridge.inbox.put(done.stdout + done.stderr)

    threading.Thread(target=serve, daemon=True).start()
    token = client_tools.BRIDGE.set(bridge)
    guardia_uscita.inizia('Change keep.')
    try:
        bridge.call('bash', {'command': 'uname -s'}, heartbeat=True)
        result = cl.review_locations({'storia_chiamate': []})
    finally:
        client_tools.BRIDGE.reset(token)
        bridge.outbox.put(None)
    if silent:
        assert bridge.windows_client
        assert [len(command) > cl.CLIENT_COMMAND_LIMIT for command in sent].count(True) == 1
    elif windows:
        assert all(len(command) <= cl.CLIENT_COMMAND_LIMIT for command in sent), [len(c) for c in sent]
    else:
        assert any(len(command) > _WINDOWS_CUT for command in sent), [len(c) for c in sent]
    assert {'kind': 'removed_line_elsewhere', 'removed_from': 'src/a.py', 'removed_line': 2,
            'path': 'src/b.py', 'line': 2} in result['location_facts'], result
