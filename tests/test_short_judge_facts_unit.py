"""The short completion judge receives the facts the engine already measured."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from kairos.core import client_tools
from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.ciclope import completion_locations as cl
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

from client_shell import SH, client_env

needs_git = pytest.mark.skipif(shutil.which('git') is None or SH is None,
                               reason='the scan and the probes need git and POSIX sh')

_SHARED = ('import os\n'
           'def detect(cfg):\n'
           '    parts = cfg.get_platform().rsplit("-", 1)\n'
           '    if len(parts) > 1:\n'
           '        return parts[-1]\n')


def _repo(path: Path) -> Path:
    (path / 'src').mkdir()
    (path / 'tests').mkdir()
    for name in ('src/ini.py', 'src/toml.py', 'tests/test_ini.py'):
        (path / name).write_text(_SHARED)
    for command in (['git', 'init', '-q'], ['git', 'add', '-A'],
                    ['git', '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'base']):
        subprocess.run(command, cwd=path, check=True)
    (path / 'src' / 'ini.py').write_text('def detect(cfg):\n    return None\n')
    return path


@needs_git
def test_removed_line_elsewhere_only_for_logic_lines_outside_tests(tmp_path, monkeypatch):
    monkeypatch.chdir(_repo(tmp_path))
    facts = [f for f in cl.scan('', '', []) if f['kind'] == 'removed_line_elsewhere']
    # Lines 1, 4 and 5 are an import, a bare condition and a bare return; tests/ copies are no twin.
    assert {(f['removed_line'], f['path'], f['line']) for f in facts} == {(3, 'src/toml.py', 3)}


def test_location_facts_become_sentences_and_plain_words_are_dropped():
    located = [
        {'kind': 'removed_line_elsewhere', 'removed_from': 'src/ini.py', 'removed_line': 3,
         'path': 'src/toml.py', 'line': 3},
        {'kind': 'named_unmeasured', 'path': 'src/api.py', 'line': 9, 'name': 'build', 'scope': 'Loader'},
        {'kind': 'named_unmeasured', 'path': 'src/api.py', 'line': 20, 'name': 'expand_factors', 'scope': ''},
        {'kind': 'untouched_sibling', 'path': 'src/io.py', 'line': 7, 'name': 'read_async', 'scope': 'Reader',
         'edited': 'read'},
    ]
    facts = judge.measured_facts('', '', [], located, reproduction_reported=True)
    assert 'removes at src/ini.py:3 still exists unchanged at src/toml.py:3' in facts
    assert 'expand_factors (src/api.py:20)' in facts and 'build' not in facts
    assert 'Reader.read is edited; its sibling Reader.read_async (src/io.py:7) is not' in facts


_DIFF = ('diff --git a/src/schema.py b/src/schema.py\n--- a/src/schema.py\n+++ b/src/schema.py\n'
         '@@ -4,0 +5,2 @@\n+    "explicit": {"type": "boolean"},\n+    # non-explicit specs stay eligible for gc\n')


def test_listed_requirements_are_matched_by_code_token_against_delivered_lines():
    request = ('Acceptance criteria:\n- Groups accept an `explicit` key\n'
               '- Non-explicit specs stay eligible for `tool gc`\n- `tool pack` keeps the group semantics\n'
               '- Specs in explicit groups keep their default settings\n')
    facts = judge.measured_facts(request, _DIFF, [], [], reproduction_reported=True)
    rows = facts.split('\n')[1:]
    assert rows[0] == 'R1: Groups accept an `explicit` key | delivered lines naming `explicit`: src/schema.py:5, src/schema.py:6'
    assert rows[1].endswith('naming `tool gc`: src/schema.py:6')
    assert rows[2].endswith('naming `tool pack`: none')
    assert rows[3].endswith('no code token to match: cite the hunk that implements it')


def _record(command: str, output: str, code: int | None = None) -> dict:
    record = vc.execution_record('bash', {'command': command}, output)
    if code is not None:
        record['exit_code'] = code
    return record


def test_missing_reproduction_is_stated_unless_already_reported():
    history = [_record("sed -i 's/a/b/' src/mod.py", ''), _record('python -m pytest tests -q', '3 passed in 0.1s', 0)]
    stated = 'no recorded run failed (failing test or non-zero exit) on the original code'
    assert stated in judge.measured_facts('', '', history, [], reproduction_reported=False)
    assert stated not in judge.measured_facts('', '', history, [], reproduction_reported=True)
    assert judge.measured_facts('', '', history[1:], [], reproduction_reported=False) == ''


_TOOL = {'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}


class _Client:
    def __init__(self, cwd: Path, path: str | None = None):
        self.cwd, self.calls, self.path = cwd, [], path
        self.bridge = client_tools.ClientBridge(tools=[_TOOL])
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while (event := self.bridge.outbox.get()) is not None:
            command = json.loads(event[2])['command']
            self.calls.append(command)
            env = {**os.environ, 'PATH': self.path} if self.path is not None else None
            done = subprocess.run([SH, '-c', command], cwd=self.cwd, capture_output=True,
                                  text=True, env=client_env(env))
            self.bridge.inbox.put(done.stdout + done.stderr)


@pytest.fixture
def bridge():
    clients = []

    def connect(cwd: Path, path: str | None = None) -> _Client:
        client = _Client(cwd, path)
        clients.append((client, client_tools.BRIDGE.set(client.bridge)))
        return client
    yield connect
    for client, token in reversed(clients):
        client_tools.BRIDGE.reset(token)
        client.bridge.outbox.put(None)


@needs_git
def test_judge_evidence_with_a_repository_adds_the_measured_facts(tmp_path, bridge):
    from kairos.core import guardia_uscita

    bridge(_repo(tmp_path))
    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente='Fix `detect`.'))
    try:
        diff, fact = vc.delivery_diff()
        assert fact == '' and '-    parts = cfg.get_platform()' in diff
        evidence, facts = judge.judge_evidence('- Make `detect` return `None`\n', diff, '', [], True)
    finally:
        guardia_uscita._correnti.reset(token)
    assert evidence == diff
    assert 'still exists unchanged at src/toml.py:3' in facts
    assert 'R1: Make `detect` return `None` | delivered lines naming `detect`, `None`: src/ini.py:2' in facts


@needs_git
def test_judge_evidence_without_git_shows_written_files_and_their_results(tmp_path, bridge):
    script = tmp_path / 'analyze.py'
    script.write_text('print("frames 53 62")\n')
    sh_dir = tmp_path / 'bin'
    sh_dir.mkdir()
    search = (client_env() or os.environ)['PATH']  # Git for Windows keeps them beside its sh
    for tool in ('head', 'grep', 'wc', 'cat'):
        shutil.copy(shutil.which(tool, path=search), sh_dir)  # a copy, not a symlink: no privilege needed on Windows
    client = bridge(tmp_path, path=str(sh_dir))
    diff, fact = vc.delivery_diff()
    assert diff == '' and 'git is not installed' in fact
    history = [vc.execution_record('write', {'path': str(script), 'content': '...'}, f'Successfully wrote to {script}'),
               _record(f'python3 {script}', 'frames 53 62\n')]
    evidence, facts = judge.judge_evidence('Write the analyzer.', diff, fact, history, False)
    assert evidence.startswith('No source diff exists: git is not installed.')
    assert f'=== {script}\nprint("frames 53 62")' in evidence
    assert facts.startswith('Results recorded from the last file write (result 1) on:') and 'frames 53 62' in facts
    assert len(client.calls) == 2  # one delivery probe, one content probe
    assert vc.delivery_diff() == ('', fact) and len(client.calls) == 2
