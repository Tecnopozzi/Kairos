"""Engine probes reuse their measurement while the client's working tree is unchanged."""
from __future__ import annotations

import json
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from kairos.core import client_tools

from client_shell import SH, client_env

pytestmark = pytest.mark.skipif(SH is None or shutil.which('git') is None,
                                reason='the probes are POSIX sh and need git')

# A terminal client that prints its own prompt line after every output.
_TRAILER = '(Current directory: /testbed, current file: none) bash-$'
_TOOL = {'type': 'function', 'function': {'name': 'bash_terminal', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}


def _repo(path: Path) -> Path:
    for command in (['git', 'init', '-q'], ['git', 'add', '-A'],
                    ['git', '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'base']):
        if command[1] == 'add':
            (path / 'mod.py').write_text('value = 1\n')
            (path / 'helper.py').write_text('def helper():\n    return 1\n')
        subprocess.run(command, cwd=path, check=True)
    return path


def _sh(repo: Path, command: str) -> tuple[str, int]:
    done = subprocess.run([SH, '-c', command], cwd=repo, capture_output=True, text=True, env=client_env())
    return done.stdout + done.stderr, done.returncode


class _Client:
    """Runs every emitted call in the repository, as a terminal harness would."""

    def __init__(self, repo: Path):
        self.repo, self.calls = repo, []
        self.bridge = client_tools.ClientBridge(tools=[_TOOL])
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while True:
            event = self.bridge.outbox.get()
            if event is None:
                return
            command = json.loads(event[2])['command']
            self.calls.append(command)
            self.bridge.inbox.put(_sh(self.repo, command)[0] + _TRAILER)

    def close(self) -> None:
        self.bridge.outbox.put(None)


@pytest.fixture
def client(tmp_path):
    client = _Client(_repo(tmp_path))
    token = client_tools.BRIDGE.set(client.bridge)
    yield client
    client_tools.BRIDGE.reset(token)
    client.close()


def test_fingerprint_survives_a_client_trailer():
    output, fingerprint = client_tools._read_diff_stat(
        'out\n[engine-diff-stat]\nabc\n[/engine-diff-stat]\n' + _TRAILER)
    assert fingerprint is not None
    assert output == 'out' + _TRAILER


@pytest.mark.parametrize('before, after', [('', ''), ('\n', '\n'), ('out\n', ''), ('', '\nout\n'), ('\n\n', '\n\n')])
def test_stat_newlines_are_optional_only_at_the_edges(before, after):
    block = '[engine-diff-stat]\nabc\n[/engine-diff-stat]'
    output, fingerprint = client_tools._read_diff_stat(before + block + after)
    assert fingerprint is not None
    assert output == before[:-1] + after[1:]
    assert client_tools._read_diff_stat('x' + block)[1] is None
    first = client_tools._FIRST_STAT_OUTPUT
    block = block.replace('diff-stat', 'first-stat').replace('abc', 'a' * 40)
    assert first.sub('', before + block + after) == before[:-1] + after[1:]
    assert first.search('x' + block) is None


def test_fingerprint_tells_apart_edits_of_the_same_size(tmp_path):
    repo = _repo(tmp_path)

    def measure() -> str | None:
        output, status = _sh(repo, client_tools._with_diff_stat('echo kept; (exit 3)'))
        assert status == 3 and output.startswith('kept\n')
        return client_tools._read_diff_stat(output)[1]

    clean = measure()
    (repo / 'mod.py').write_text('value = 2\n')
    two = measure()
    (repo / 'mod.py').write_text('value = 3\n')
    three = measure()
    (repo / 'new.py').write_text('a = 1\n')
    untracked = measure()
    (repo / 'new.py').write_text('a = 2\n')
    assert len({clean, two, three, untracked, measure()}) == 5


def test_repeated_probe_is_answered_from_the_cache_until_a_worker_step(client):
    probe = 'git diff HEAD'
    first = client_tools.cached_diff_probe(probe)
    assert client_tools.cached_diff_probe(probe) == first
    assert client_tools.cached_diff_probe('git status --short') is not None
    assert len(client.calls) == 2
    client.bridge.call('bash_terminal', {'command': 'python3 mod.py'})
    client_tools.cached_diff_probe('git diff HEAD --stat')  # measures the tree again
    assert client_tools.cached_diff_probe(probe) == first
    assert len(client.calls) == 4
    (client.repo / 'mod.py').write_text('value = 9\n')  # what a worker's script may do
    client.bridge.call('bash_terminal', {'command': 'python3 -c pass'})
    assert '+value = 9' in client_tools.cached_diff_probe(probe)
    assert len(client.calls) == 6


def test_tracking_probe_is_reused_until_the_repository_changes(client):
    from kairos.core import proof_runs

    assert proof_runs._tracked_by_git(['mod.py']) is True
    assert proof_runs._tracked_by_git(['mod.py']) is True
    assert len(client.calls) == 1
    assert proof_runs._tracked_by_git(['new.py']) is False
    assert proof_runs._tracked_by_git(['new.py']) is False
    assert len(client.calls) == 2
    client.bridge.call('bash_terminal', {'command': 'python3 mod.py'})
    client_tools.cached_diff_probe('git status --short')
    assert proof_runs._tracked_by_git(['new.py']) is False
    assert len(client.calls) == 4
    (client.repo / 'new.py').write_text('value = 2\n')
    subprocess.run(['git', 'add', 'new.py'], cwd=client.repo, check=True)
    client.bridge.call('bash_terminal', {'command': 'python3 mod.py'})
    assert proof_runs._tracked_by_git(['new.py']) is True
    assert proof_runs._tracked_by_git(['new.py']) is True
    assert len(client.calls) == 6


def test_location_scan_is_reused_while_the_tree_is_unchanged(client):
    from kairos.core import guardia_uscita
    from kairos.extensions.daimones.core.ciclope.completion_locations import review_locations

    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente='The bug is in helper.py.'))
    try:
        state = {'storia_chiamate': [], 'verdetti_ciclope': []}
        named = [f for f in review_locations(state)['location_facts'] if f['kind'] == 'named_unmeasured']
        assert named and {f['path'] for f in named} == {'helper.py'}
        scanned = len(client.calls)
        again = review_locations(state)
        assert again['location_facts'] == named and 'reused' in again['location_measurement']
        assert len(client.calls) == scanned
        client.bridge.call('bash_terminal', {'command': 'python3 helper.py'})
        state['storia_chiamate'].append({'strumento': 'bash_terminal',
                                         'argomenti': repr({'command': 'python3 helper.py'})})
        assert review_locations(state)['location_facts'] == []
        assert len(client.calls) == scanned + 2  # the worker step and the new measurement
        (client.repo / 'mod.py').write_text('value = 5\n')
        client.bridge.call('bash_terminal', {'command': 'python3 -c pass'})
        assert 'reused' not in review_locations(state)['location_measurement']
        assert len(client.calls) == scanned + 4
    finally:
        guardia_uscita._correnti.reset(token)


def test_fingerprint_reads_untracked_files_after_an_unreadable_one(tmp_path):
    repo = _repo(tmp_path)
    (repo / 'sub').mkdir()
    subprocess.run(['git', 'init', '-q'], cwd=repo / 'sub', check=True)
    (repo / 'sub' / 'f.txt').write_text('x\n')
    (repo / 'z.txt').write_text('one\n')

    def measure() -> str | None:
        return client_tools._read_diff_stat(_sh(repo, client_tools._with_diff_stat('true'))[0])[1]

    before = measure()
    (repo / 'z.txt').write_text('two\n')
    assert before is not None and measure() != before


def test_location_scan_is_not_reused_for_other_judge_reasons(client):
    from kairos.core import guardia_uscita
    from kairos.extensions.daimones.core.ciclope.completion_locations import review_locations

    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente='Fix the value.'))
    try:
        assert review_locations({'storia_chiamate': [], 'verdetti_ciclope': []})['location_facts'] == []
        located = review_locations({'storia_chiamate': [], 'verdetti_ciclope': [
            {'reason': 'The value comes from helper.py, never run.'}]})
        assert {f['path'] for f in located['location_facts'] if f['kind'] == 'named_unmeasured'} == {'helper.py'}
    finally:
        guardia_uscita._correnti.reset(token)
