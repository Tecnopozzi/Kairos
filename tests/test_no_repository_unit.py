"""Completion evidence on a client without git or outside a repository."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from kairos.core import client_tools
from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

from client_shell import SH, client_env

pytestmark = pytest.mark.skipif(SH is None, reason='the probes are POSIX sh')
_TOOL = {'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}


def _sh(cwd: Path, command: str, path: str | None = None) -> str:
    env = {'PATH': path} if path is not None else None
    done = subprocess.run([SH, '-c', command], cwd=cwd, capture_output=True, text=True, env=client_env(env))
    return done.stdout + done.stderr + (f'\n\nCommand exited with code {done.returncode}' if done.returncode else '')


def test_probe_states_that_git_is_missing(tmp_path):
    output = _sh(tmp_path, vc.DELIVERY_DIFF_PROBE, path=str(tmp_path / 'empty-bin'))
    assert 'exited with code' not in output
    assert 'git is not installed' in vc.no_repository_fact(output)


@pytest.mark.skipif(shutil.which('git') is None, reason='needs git')
def test_probe_states_that_the_directory_is_not_a_repository(tmp_path):
    output = _sh(tmp_path, vc.DELIVERY_DIFF_PROBE)
    assert 'not a git repository, nor inside one' in vc.no_repository_fact(output)


@pytest.mark.skipif(shutil.which('git') is None, reason='needs git')
def test_probe_in_a_repository_is_still_the_diff(tmp_path):
    (tmp_path / 'a.py').write_text('x = 1\n')
    for command in (['git', 'init', '-q'], ['git', 'add', '-A'],
                    ['git', '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'base']):
        subprocess.run(command, cwd=tmp_path, check=True)
    (tmp_path / 'a.py').write_text('x = 2\n')
    output = _sh(tmp_path, vc.DELIVERY_DIFF_PROBE)
    assert '+x = 2' in output and vc.no_repository_fact(output) == ''


class _Client:
    """A terminal client whose shell has no git on its PATH."""

    def __init__(self, cwd: Path):
        self.cwd, self.calls = cwd, []
        self.bridge = client_tools.ClientBridge(tools=[_TOOL])
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while (event := self.bridge.outbox.get()) is not None:
            command = json.loads(event[2])['command']
            self.calls.append(command)
            self.bridge.inbox.put(_sh(self.cwd, command, path=str(self.cwd / 'empty-bin')))


@pytest.fixture
def client(tmp_path):
    client = _Client(tmp_path)
    token = client_tools.BRIDGE.set(client.bridge)
    yield client
    client_tools.BRIDGE.reset(token)
    client.bridge.outbox.put(None)


def test_missing_git_is_measured_once_per_conversation(client):
    from kairos.extensions.daimones.core.ciclope.completion_locations import review_locations

    diff, fact = vc.delivery_diff()
    assert diff == '' and 'git is not installed' in fact
    assert len(client.calls) == 1
    assert vc.delivery_diff() == ('', fact)
    located = review_locations({'storia_chiamate': [], 'verdetti_ciclope': []})
    assert located['location_facts'] == [] and 'no git repository' in located['location_measurement']
    assert len(client.calls) == 1


def _record(tool: str, arguments: dict, output: str) -> dict:
    return vc.execution_record(tool, arguments, output)


def _history(app: Path) -> list[dict]:
    script = app / 'analyze.py'
    return [
        _record('bash', {'command': f'cd {app} && python3 -c "print(1)"'}, '1\n'),
        _record('write', {'path': str(script), 'content': 'print("v1")\n'}, f'Successfully wrote to {script}'),
        _record('bash', {'command': f"cat > {app}/check.py <<'EOF'\nprint('ok')\nEOF"}, ''),
        _record('edit', {'path': str(script), 'edits': [{'oldText': 'v1', 'newText': 'v2'}]},
                f'Successfully replaced 1 block(s) in {script}.'),
        _record('bash', {'command': f'cd {app} && python3 analyze.py && cat out.toml'}, 'value = 3\n'),
        _record('bash', {'command': f"cd {app} && python3 - <<'EOF'\np = 'analyze.py'\n"
                                    "s = open(p).read()\nopen(p, 'w').write(s.replace('v2', 'v3'))\nEOF"}, ''),
        _record('bash', {'command': f'cd {app} && python3 analyze.py'}, 'v3\n'),
    ]


def test_judge_sees_written_files_and_results_after_the_last_write(tmp_path):
    history = _history(tmp_path)
    assert judge.written_paths(history) == [str(tmp_path / 'analyze.py'), f'{tmp_path}/check.py']
    after = judge.results_after_last_write(history)
    assert after.startswith('Results recorded from the last file write (result 6) on: [6]')
    assert json.dumps(f'cd {tmp_path} && python3 analyze.py') + ' (exit_code=None): "v3"' in after
    assert '[5]' not in after


def test_written_files_probe_prints_current_content(tmp_path):
    (tmp_path / 'analyze.py').write_text('print("v2")\n')
    (tmp_path / 'blob.bin').write_bytes(b'\x00\x01\x02')
    paths = [str(tmp_path / 'analyze.py'), str(tmp_path / 'gone.py'), str(tmp_path / 'blob.bin')]
    output = _sh(tmp_path, judge.written_files_probe(paths))
    assert f'=== {paths[0]}\nprint("v2")' in output
    assert f'=== {paths[1]} (not found from the client working directory)' in output
    assert re.search(r'=== \S*blob\.bin \(binary, *3 bytes\)', output)  # BSD wc pads the count


def test_known_missing_repository_skips_the_other_git_probes(client):
    from kairos.core import guardia_uscita
    from kairos.core.router_engine import _completion_facts, _completion_gap

    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente='Write the analyzer.'))
    try:
        vc.delivery_diff()
        assert len(client.calls) == 1
        _completion_facts()
        assert _completion_gap('Write the analyzer.', 'OUTCOME: DONE') == ''
        assert len(client.calls) == 1
    finally:
        guardia_uscita._correnti.reset(token)


def test_written_files_probe_lists_recent_files_when_a_write_has_no_path(tmp_path):
    (tmp_path / 'pkg').mkdir()
    (tmp_path / 'pkg' / 'mod.py').write_text('VALUE = 42\n')
    (tmp_path / '.git').mkdir()
    (tmp_path / '.git' / 'index').write_text('internal\n')
    output = _sh(tmp_path, judge.written_files_probe([], recent=True))
    assert 'files modified in the last' in output
    assert '=== ./pkg/mod.py\nVALUE = 42' in output
    assert 'internal' not in output
    assert 'files modified in the last' not in _sh(tmp_path, judge.written_files_probe(['pkg/mod.py']))


def test_judge_without_repository_shows_files_of_a_write_without_literal_path(tmp_path, monkeypatch):
    from kairos.core import router_engine

    (tmp_path / 'mod.py').write_text('VALUE = 42\n')
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: _sh(tmp_path, command))
    history = [_record('bash', {'command': "python3 - <<'EOF'\np = 'mod.py'\nopen(p, 'w').write('VALUE = 42\\n')\nEOF"}, '')]
    assert judge.written_paths(history) == []
    evidence, _ = judge.judge_evidence('Set VALUE.', '', 'No source diff exists.', history, False)
    assert '=== ./mod.py\nVALUE = 42' in evidence
    assert 'no file write recorded' not in evidence


def test_written_paths_follow_cd_and_skip_devices():
    history = [_record('bash', {'command': 'cd app && python gen.py > out.txt 2>/dev/null'}, '')]
    assert judge.written_paths(history) == ['app/out.txt']


def test_written_files_probe_expands_the_home_directory(tmp_path):
    home = tmp_path / 'home'
    home.mkdir()
    (home / 'notes.txt').write_text('hi\n')
    env = client_env({'HOME': str(home), 'PATH': '/usr/bin:/bin'})
    output = subprocess.run([SH, '-c', judge.written_files_probe(['~/notes.txt'])], cwd=tmp_path,
                            capture_output=True, text=True, env=env).stdout
    # Git Bash rewrites a Windows HOME as /c/...: the probe prints the home the shell sees.
    seen = subprocess.run([SH, '-c', 'printf %s "$HOME"'], capture_output=True, text=True, env=env).stdout
    assert '=== ~/notes.txt\nhi' in output or f'=== {seen}/notes.txt\nhi' in output


def test_judge_without_repository_lists_files_written_by_any_tool(tmp_path, monkeypatch):
    from kairos.core import router_engine

    (tmp_path / 'out.mp4').write_bytes(b'\x00\x01')
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: _sh(tmp_path, command))
    history = [_record('bash', {'command': 'ffmpeg -i in.mp4 out.mp4'}, '')]
    evidence, _ = judge.judge_evidence('Convert the video.', '', 'No source diff exists.', history, False)
    assert './out.mp4 (binary' in evidence


@pytest.mark.skipif(shutil.which('git') is None, reason='needs git')
def test_missing_repository_is_measured_again_after_a_worker_step(tmp_path):
    class _GitClient(_Client):
        def _serve(self) -> None:
            while (event := self.bridge.outbox.get()) is not None:
                self.bridge.inbox.put(_sh(self.cwd, json.loads(event[2])['command']))

    client = _GitClient(tmp_path)
    token = client_tools.BRIDGE.set(client.bridge)
    try:
        assert 'not a git repository' in vc.delivery_diff()[1]
        (tmp_path / 'a.py').write_text('x\n')
        client.bridge.call('bash', {'command': 'git init -q'})
        diff, fact = vc.delivery_diff()
        assert fact == '' and '+x' in diff
    finally:
        client_tools.BRIDGE.reset(token)
        client.bridge.outbox.put(None)
