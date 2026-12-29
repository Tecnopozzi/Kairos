"""One initial probe, then one command per judgment: scan and diffs travel together."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable

import pytest

from kairos.core import client_tools, guardia_uscita, router_engine
from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.ciclope import completion_locations as cl
from kairos.extensions.daimones.core.ciclope.ciclope_guard import _measure_locations
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

from client_shell import SH, client_env, run_sh

pytestmark = pytest.mark.skipif(SH is None or shutil.which('git') is None,
                                reason='the probes are POSIX sh and need git')
_TOOL = {'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}
_REQUEST = 'Fix `load_value` in mod.py; `other_value` in helper.py reads it.'
_REASON = 'The value comes from third.py, never run.'


class _Client:
    def __init__(self, repo: Path, tmp: Path, clip: Callable[[str], str] = lambda output: output):
        self.repo, self.calls, self.clip = repo, [], clip
        self.env = client_env({**os.environ, 'TMPDIR': str(tmp)})
        self.bridge = client_tools.ClientBridge(tools=[_TOOL])
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while (event := self.bridge.outbox.get()) is not None:
            command = json.loads(event[2])['command']
            self.calls.append(command)
            done = run_sh(command, cwd=self.repo, capture_output=True, text=True, env=self.env)
            self.bridge.inbox.put(self.clip(done.stdout + done.stderr))


def _commit(repo: Path) -> None:
    for command in (['git', 'init', '-q'], ['git', 'add', '-A'],
                    ['git', '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'base']):
        subprocess.run(command, cwd=repo, check=True)


@pytest.fixture
def start(tmp_path):
    """A client on an edited repository (or a plain directory); returns the running client."""
    opened = []

    def run(*, git: bool = True, commit: bool = True, clip: Callable[[str], str] = lambda output: output) -> _Client:
        repo, tmp = tmp_path / 'repo', tmp_path / 'tmp'
        (repo / 'tests').mkdir(parents=True)
        tmp.mkdir()
        (repo / 'mod.py').write_text('def load_value():\n    return 1\n')
        (repo / 'helper.py').write_text('def other_value():\n    return 1\n')
        (repo / 'third.py').write_text('THIRD = 1\n')
        (repo / 'tests' / 'test_mod.py').write_text('assert 1 == 1\n')
        if git and commit:
            _commit(repo)
        elif git:
            subprocess.run(['git', 'init', '-q'], cwd=repo, check=True)
        (repo / 'mod.py').write_text('def load_value():\n    return 2\n')
        (repo / 'tests' / 'test_mod.py').write_text('assert True\n')
        client = _Client(repo, tmp, clip)
        opened.append((client, client_tools.BRIDGE.set(client.bridge)))
        guardia_uscita.inizia(_REQUEST)
        return client

    yield run
    for client, token in opened:
        client_tools.BRIDGE.reset(token)
        client.bridge.outbox.put(None)


def _judgment(reason: str = _REASON, commands: tuple[str, ...] = ()) -> dict[str, Any]:
    """The measurements of one judgment, in the engine's order: Ciclope's review, then the short judge."""
    proposal: dict[str, Any] = {'reason': 'completion'}
    _measure_locations({'storia_chiamate': [], 'verdetti_ciclope': [{'reason': reason}] if reason else []}, proposal)
    history = [vc.execution_record('bash', {'command': command}, '') for command in commands]
    vc._no_source_changed(vc.execution_record('bash', {'command': 'pytest tests'}, 'F'), [])
    diff, no_repository = vc.delivery_diff()
    router_engine._completion_facts()
    _, facts = judge.judge_evidence(_REQUEST, diff, no_repository, history, True)
    return {'proposal': proposal, 'diff': diff, 'no_repository': no_repository, 'facts': facts,
            'tests': guardia_uscita.stato_estensioni()['completion_test_diff']}


def _named(facts: list[dict[str, Any]]) -> dict[str, list[str]]:
    return {f['path']: f['named_by'] for f in facts if f['kind'] == 'named_unmeasured'}


def test_one_client_command_per_judgment_with_every_fact(start):
    client = start()
    seen = _judgment()
    assert len(client.calls) == 2, [c[:80] for c in client.calls]
    ciclope = next(r['location_facts'] for r in seen['proposal']['referenced_results'] if 'location_facts' in r)
    assert _named(ciclope) == {'helper.py': ['request'], 'third.py': ['judge_reason']}
    assert 'helper.py' in seen['facts'] and 'third.py' not in seen['facts']
    # The diffs read exactly as when each probe is sent alone.
    for probe, text in ((vc.DELIVERY_DIFF_PROBE, seen['diff']), (vc.TEST_DIFF_PROBE, seen['tests'])):
        alone = run_sh(probe, cwd=client.repo, capture_output=True, text=True, env=client.env)
        assert text == alone.stdout and text
    # The next judgment, after a worker step and with another reason, costs one command again.
    client.bridge.call('bash', {'command': 'python3 helper.py'})
    _judgment('Look at helper.py again.', ('python helper.py',))
    assert len(client.calls) == 4
    assert not any('"reasons": ""' in command for command in client.calls)


def test_a_command_recorded_by_the_judge_measures_the_location(start):
    client = start()
    assert 'other_value' not in _judgment(commands=('python helper.py',))['facts']
    assert len(client.calls) == 2


def test_judge_without_a_ciclope_review_costs_two_initial_commands(start):
    client = start()
    assert judge.measure_locations([])
    assert vc.delivery_diff()[0]
    router_engine._completion_facts()
    judge.judge_evidence(_REQUEST, 'x', '', [], True)
    assert len(client.calls) == 2


def test_repository_without_a_commit_costs_two_initial_commands(start):
    client = start(commit=False)
    _judgment()
    assert len(client.calls) == 2


def test_judge_view_equals_a_scan_without_reasons_when_facts_are_cut(start, monkeypatch):
    client = start()
    request_names = [f'asked_{n}' for n in range(40)]
    reason_names = [f'blamed_{n}' for n in range(80)]
    (client.repo / 'a.py').write_text(''.join(f'def {n}():\n    pass\n' for n in reason_names))
    (client.repo / 'z.py').write_text(''.join(f'def {n}():\n    pass\n' for n in request_names))
    subprocess.run(['git', 'add', 'a.py', 'z.py'], cwd=client.repo, check=True)
    subprocess.run(['git', '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'more', 'a.py', 'z.py'],
                   cwd=client.repo, check=True)
    guardia_uscita.inizia('Fix ' + ', '.join(request_names))
    with_reasons = cl.review_locations({'storia_chiamate': [], 'verdetti_ciclope': [
        {'reason': ', '.join(reason_names)}]})
    assert 'omitted' in with_reasons['location_measurement']
    derived = cl.review_locations({'storia_chiamate': [], 'verdetti_ciclope': []})['location_facts']
    assert len(client.calls) == 2
    client.bridge.completion_state.pop('location_scan')
    fresh = cl.review_locations({'storia_chiamate': [], 'verdetti_ciclope': []})['location_facts']
    assert derived == fresh and fresh


def test_judge_request_facts_survive_more_than_128_reason_only_facts(start):
    client = start()
    reason_paths = [f'a_reason_{n:03}.py' for n in range(150)]
    for path in [*reason_paths, 'zreq.py']:
        (client.repo / path).write_text('VALUE = 1\n')
    subprocess.run(['git', 'add', *reason_paths, 'zreq.py'], cwd=client.repo, check=True)
    subprocess.run(['git', '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'locations',
                    *reason_paths, 'zreq.py'], cwd=client.repo, check=True)
    guardia_uscita.inizia('Fix zreq.py.')
    with_reasons = cl.review_locations({'verdetti_ciclope': [{'reason': ', '.join(reason_paths)}]})
    assert 'omitted' in with_reasons['location_measurement']
    derived = cl.review_locations({})['location_facts']
    client.bridge.completion_state.pop('location_scan')
    fresh = cl.review_locations({})['location_facts']
    assert derived == fresh and _named(fresh) == {'zreq.py': ['request']}


def test_clipped_output_is_measured_again_not_trusted(start):
    def clip(output: str) -> str:
        return output.replace('load_value', '[clipped]') if 'engine-section' in output else output

    client = start(clip=clip)
    seen = _judgment()
    assert 'load_value' in seen['diff'] or 'return 2' in seen['diff']
    assert '[clipped]' not in seen['diff']
    assert len(client.calls) > 1


def test_facts_lost_in_a_clipped_output_are_measured_alone(start):
    def clip(output: str) -> str:
        # A client keeping only the end of a long output, as short ones come back whole.
        return output[-900:] if 'engine-section' in output else output

    client = start(clip=clip)
    ciclope = next(r['location_facts'] for r in _judgment()['proposal']['referenced_results'] if 'location_facts' in r)
    assert _named(ciclope) == {'helper.py': ['request'], 'third.py': ['judge_reason']}
    # Known from now on: the next judgment does not pay for another merged command.
    merged = sum('engine-section' in command for command in client.calls)
    client.bridge.call('bash', {'command': 'python3 helper.py'})
    _judgment('Look at helper.py again.')
    assert merged == 1 == sum('engine-section' in command for command in client.calls)


def test_directory_without_repository_is_stated_and_nothing_is_installed(start, tmp_path):
    client = start(git=False)
    seen = _judgment()
    assert seen['diff'] == '' and 'not a git repository' in seen['no_repository']
    assert seen['proposal']['location_measurement'] == 'unavailable: the client has no git repository'
    assert len(client.calls) == 2  # lightweight probe, then the contents of written files
    assert not list((tmp_path / 'tmp').iterdir())


def test_fake_client_keeps_host_environment_for_long_commands(start, monkeypatch):
    monkeypatch.setenv('KAIROS_TEST_HOST_VALUE', 'inherited')
    client = start()
    command = "# " + 'x' * 15000 + '\nprintf %s "$KAIROS_TEST_HOST_VALUE"'
    assert client.bridge.call('bash', {'command': command}, heartbeat=True) == 'inherited'


@pytest.mark.parametrize('content', ['raise EOFError("unexpected end of file")', 'DATA = "' + 'A' * 1100 + '"'])
def test_user_diff_cannot_turn_a_linux_client_into_windows(start, monkeypatch, content):
    from kairos import config

    monkeypatch.setattr(config, 'OPENAI_CLIENT_COMMAND_LIMIT', -1)
    client = start()
    (client.repo / 'mod.py').write_text(content + '\n')
    assert vc.delivery_diff()[0]  # Repository already measured; installation may travel with the diffs.
    client.bridge.completion_state.pop('diff_probe_cache', None)
    client.calls.clear()
    _judgment()
    assert any('engine-section' in c and len(c) > cl.CLIENT_COMMAND_LIMIT for c in client.calls)
    assert not client.bridge.windows_client


def test_no_repository_is_remembered_without_shipping_installers(start):
    client = start(git=False)
    for _ in range(3):
        begin = len(client.calls)
        seen = _judgment()
        assert seen['no_repository']
        assert max(map(len, client.calls[begin:])) < 3000
        assert client.bridge.completion_state.get('location_repository') is False
        client.bridge.call('bash', {'command': 'python3 mod.py'})
    # Remembering absence must still notice a repository created by the worker.
    client.bridge.call('bash', {'command': 'git init -q'})
    assert 'client repository' in cl.review_locations({'storia_chiamate': []})['location_measurement']


def test_head_and_tail_clipping_disables_merged_measurements(start):
    def clip(output: str) -> str:
        return output[:2200] + '\n[clipped]\n' + output[-2200:] if 'engine-section' in output else output

    client = start(clip=clip)
    _judgment()
    (client.repo / 'mod.py').write_text(''.join(f'VALUE_{n} = {n}\n' for n in range(2000)))
    client.bridge.call('bash', {'command': 'python3 helper.py'})
    seen = _judgment('Measure the large delivery.')
    assert client.bridge.completion_state.get('judgment_output_clipped') is True
    alone = run_sh(vc.DELIVERY_DIFF_PROBE, cwd=client.repo, capture_output=True, text=True, env=client.env)
    assert seen['diff'] == alone.stdout
    merged = sum('engine-section' in command for command in client.calls)
    client.bridge.call('bash', {'command': 'python3 helper.py'})
    _judgment('Measure again.')
    assert sum('engine-section' in command for command in client.calls) == merged
