"""Cure B: repository tests weighed by the engine, on the current files and on the original code."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kairos.core import client_tools, router_engine
from kairos.core import verifica_completamento as completion
from kairos.core.client_tools import ClientBridge
from kairos.extensions.channels import openai_engine as oe

from client_shell import run_sh

_SHELL = [{'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}]


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def _record(command: str, output: str = '') -> dict:
    return {'strumento': 'bash', 'argomenti': {'command': command}, 'esito': output}


# 1. `pytest -q` prints no PASSED line: complete runs of the same scope compare their failures.


def test_a_quiet_run_red_only_with_the_patch_is_a_regression():
    history = [_record('python -m pytest -q tests', '3 passed in 0.1s'),
               _record("sed -i 's/a/b/' pkg/mod.py"),
               _record('python -m pytest -q tests', 'FAILED tests/test_mod.py::test_two - assert 1 == 2\n'
                                                     '1 failed, 2 passed in 0.1s')]
    assert completion.regressions(history) == ['tests/test_mod.py::test_two']


def test_quiet_runs_spare_what_was_red_already_and_the_tests_the_patch_writes():
    history = [_record('python -m pytest -q tests', 'FAILED tests/test_mod.py::test_old - x\n1 failed, 2 passed in 0.1s'),
               _record("sed -i 's/a/b/' pkg/mod.py"),
               _record("cat > tests/test_new.py << 'EOF'\ndef test_new():\n    assert 0\nEOF"),
               _record('python -m pytest -q tests', 'FAILED tests/test_mod.py::test_old - x\n'
                                                     'FAILED tests/test_new.py::test_new - y\n2 failed, 2 passed in 0.1s')]
    assert completion.regressions(history) == []


def test_an_incomplete_quiet_listing_asserts_no_regression():
    history = [_record('python -m pytest -q tests', '3 passed in 0.1s'),
               _record("sed -i 's/a/b/' pkg/mod.py"),
               _record('python -m pytest -q tests | tail -1', '2 failed, 1 passed in 0.1s')]
    assert completion.regressions(history) == []


# 2. The worker's command repeated by the engine.


def test_the_repeated_command_drops_filters_and_the_tail():
    line = completion._engine_run_line('cd sub && python -m pytest -vv -k slow tests/test_a.py::test_x 2>&1 | tail -5')
    assert line.startswith('cd sub &&')
    assert 'tail' not in line and '-k' not in line and '-vv' not in line and 'slow' not in line and '::' not in line and '2>&1' not in line
    assert line.endswith('PYTHONDONTWRITEBYTECODE=1 $_k_to python -m pytest tests/test_a.py'
                         + completion._ENGINE_TEST_OPTIONS)


# 3. The probe in a real shell.


@pytest.fixture
def repo(tmp_path, monkeypatch) -> Path:
    (tmp_path / 'tmp').mkdir()
    monkeypatch.setenv('TMPDIR', str(tmp_path / 'tmp'))
    # The client's python3 is the one with pytest.
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for name in ('python3', 'python'):
        (bin_dir / name).write_text(f'#!/bin/sh\nexec {Path(sys.executable).as_posix()!r} "$@"\n')
        (bin_dir / name).chmod(0o755)
    monkeypatch.setenv('PATH', f'{bin_dir}{os.pathsep}' + os.environ['PATH'])
    path = tmp_path / 'repo'
    (path / 'pkg').mkdir(parents=True)
    (path / 'tests').mkdir()
    (path / 'pkg' / '__init__.py').write_text('')
    (path / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 2\n')
    (path / 'pkg' / 'other.py').write_text('X = 1\n')
    (path / 'tests' / 'test_mod.py').write_text(
        'from pkg.mod import one, two\n\ndef test_one():\n    assert one() == 1\n\ndef test_two():\n    assert two() == 2\n')
    (path / 'tests' / 'test_uses.py').write_text(
        'import pkg.mod\n\ndef test_uses():\n    assert pkg.mod.one() == 1\n')
    (path / 'tests' / 'test_unrelated.py').write_text('def test_unrelated():\n    assert False\n')
    (path / 'conftest.py').write_text('')
    _git(path, 'init', '-q')
    _git(path, 'add', '.')
    _git(path, '-c', 'user.name=t', '-c', 'user.email=t@example.org', 'commit', '-qm', 'base')
    return path


@pytest.fixture
def client(repo, monkeypatch):
    bridge = ClientBridge(tools=_SHELL)
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    calls = []

    def probe(command):
        calls.append(command)
        return run_sh(command, bash=True, cwd=repo, capture_output=True, text=True).stdout

    monkeypatch.setattr(router_engine, '_client_probe', probe)
    bridge.completion_state['completion_history'] = [_record("sed -i 's/return 2/return 3/' pkg/mod.py")]
    bridge.calls = calls
    return bridge


def test_the_engine_measures_the_tests_of_the_changed_module(repo, client):
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 3\n')
    entry = completion.measure_repository_tests('T3')
    assert entry['complete'] and entry['new_red'] == ['tests/test_mod.py::test_two']
    assert 'tests/test_mod.py tests/test_uses.py' in entry['line'] and 'unrelated' not in entry['line']
    assert entry['base'] == [0, 3] and entry['now'] == [1, 3]
    assert len(client.calls) == 2, 'a new failure is launched a second time'
    assert completion.regressions(client.completion_state['completion_history']) == ['tests/test_mod.py::test_two']
    assert (repo / 'pkg' / 'mod.py').read_text().endswith('return 3\n'), 'the edits stay'
    fact = completion.engine_test_fact(entry)
    assert 'Original: 0/3 failing. Current: 1/3 failing.' in fact
    assert 'Passing on the original and failing now (1): tests/test_mod.py::test_two.' in fact


def test_a_test_failing_only_once_does_not_block(repo, client, tmp_path):
    marker = tmp_path / 'ran-once'
    (repo / 'tests' / 'test_flaky.py').write_text(
        'from pathlib import Path\nimport pkg.mod\n\ndef test_flaky():\n'
        f'    seen = Path({str(marker)!r})\n    first = not seen.exists()\n    seen.touch()\n    assert not first\n')
    _git(repo, 'add', '.')
    _git(repo, '-c', 'user.name=t', '-c', 'user.email=t@example.org', 'commit', '-qm', 'flaky')
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 2\n# edited\n')
    entry = completion.measure_repository_tests('T3')
    assert entry['complete'] and entry['new_red'] == []
    assert len(client.calls) == 2
    assert completion.regressions(client.completion_state['completion_history']) == []
    assert 'No test that passed on the original fails now.' in completion.engine_test_fact(entry)


def test_the_same_tree_is_measured_once_and_at_most_three_times(repo, client):
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 2\n# edited\n')
    first = completion.measure_repository_tests('T3')
    assert completion.measure_repository_tests('T1') is first and len(client.calls) == 1
    for step in range(5):
        client.completed_calls += 1  # a worker step: the tree may have changed
        client.completion_state.pop('diff_probe_fingerprint', None)
        completion.measure_repository_tests('T3')
    assert len(client.completion_state['engine_test_runs']) == completion.ENGINE_TEST_RUNS_CAP


def test_a_measurement_of_an_older_tree_does_not_block(repo, client):
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 3\n')
    completion.measure_repository_tests('T3')
    client.completed_calls += 1
    client.completion_state.pop('diff_probe_fingerprint', None)
    assert completion.regressions(client.completion_state['completion_history']) == []


def test_no_test_for_the_changed_file_is_a_fact(repo, client):
    (repo / 'pkg' / 'other.py').write_text('X = 2\n')
    client.completion_state['completion_history'] = [_record("sed -i 's/1/2/' pkg/other.py")]
    entry = completion.measure_repository_tests('T3')
    assert entry['none_found'] and len(client.calls) == 1
    facts = completion.judge_test_facts()
    assert 'No repository test found for the changed files.' in facts
    assert 'FACT: no repository test ran after the last source edit (recorded step 1).' in facts


def test_the_worker_hears_the_measurement_once(repo, client):
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 3\n')
    assert 'failing now (1): tests/test_mod.py::test_two' in completion.worker_test_fact()
    assert completion.worker_test_fact() == ''


def test_the_worker_command_after_the_last_edit_is_repeated(repo, client):
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 3\n')
    client.completion_state['completion_history'].append(
        _record('python -m pytest -q tests/test_uses.py::test_uses | tail -3', '1 passed in 0.1s'))
    entry = completion.measure_repository_tests('T3')
    assert entry['line'] == 'python -m pytest tests/test_uses.py' + completion._ENGINE_TEST_OPTIONS
    assert entry['complete'] and entry['new_red'] == [] and entry['now'] == [0, 1]
    assert completion.worker_test_fact() == '', 'a repository test ran after the last edit'


def test_without_a_posix_shell_nothing_is_measured(repo, client, monkeypatch):
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: None)
    assert completion.measure_repository_tests('T3') is None
    assert completion.engine_test_fact(None) == ''
    assert 'no repository test ran after the last source edit' in completion.judge_test_facts()


def test_the_judge_reads_the_measurement(repo, client):
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 3\n')
    facts = router_engine._completion_facts()
    assert '[engine fact] Repository tests measured by the engine' in facts
    assert 'FACT: passed on the unmodified base and fails with the patch' in facts


# 4. T2: the budget notice carries the measurement, the worker reads only the fact.


def test_the_budget_notice_carries_the_tests_and_returns_their_fact(repo, client, monkeypatch):
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 3\n')
    monkeypatch.setattr(oe.config, 'OPENAI_CLIENT_STEP_LIMIT', 30)
    execution = oe.EngineExecution(client)
    execution.client_steps = 20
    arguments = oe._step_budget_notice(execution, 'bash', json.dumps({'command': 'ls'}))
    command = json.loads(arguments)['command']
    assert completion._ENGINE_TESTS_BEGIN in command
    output = run_sh(command, bash=True, cwd=repo, capture_output=True, text=True).stdout
    shown = completion.read_budget_tests(client.completion_state, output)
    assert 'Client step budget' in shown and 'FAILED' not in shown and completion._BASELINE_MARK not in shown
    assert shown.endswith('Passing on the original and failing now (1): tests/test_mod.py::test_two.')
    assert client.calls == [], 'no client step of its own'
    assert completion.regressions(client.completion_state['completion_history']) == []


# 5. Second round of the review (25/12): cap, empty second launch, -x, time cap, work nodes, cut listings.


def _new_step(client):
    client.completed_calls += 1
    client.completion_state.pop('diff_probe_fingerprint', None)


def _budget_notice(repo, client, used):
    execution = oe.EngineExecution(client)
    execution.client_steps = used
    command = json.loads(oe._step_budget_notice(execution, 'bash', json.dumps({'command': 'ls'})))['command']
    return completion.read_budget_tests(client.completion_state,
                                        run_sh(command, bash=True, cwd=repo, capture_output=True, text=True).stdout)


def test_the_budget_notices_do_not_take_the_judge_measurement(repo, client, monkeypatch):
    monkeypatch.setattr(oe.config, 'OPENAI_CLIENT_STEP_LIMIT', 30)
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 2\n# edited\n')
    completion.measure_repository_tests('T1')
    for used in (20, 27):
        _budget_notice(repo, client, used)
    _new_step(client)
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 3\n')
    assert completion.judge_test_facts()
    assert [r['trigger'] for r in client.completion_state['engine_test_runs']] == ['T1', 'T2', 'T2', 'T3']
    assert completion.regressions(client.completion_state['completion_history']) == ['tests/test_mod.py::test_two']


def test_an_empty_second_launch_is_not_measured(repo, client, monkeypatch):
    real, calls = router_engine._client_probe, []

    def probe(command):
        calls.append(command)
        return real(command) if len(calls) == 1 else 'Error: command timed out after 180s\n'

    monkeypatch.setattr(router_engine, '_client_probe', probe)
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 3\n')
    entry = completion.measure_repository_tests('T3')
    fact = completion.engine_test_fact(entry)
    assert not entry['complete'] and entry['new_red'] == []
    assert 'No test that passed on the original fails now' not in fact and 'failing now' not in fact
    assert 'not measured' in fact
    assert completion.regressions(client.completion_state['completion_history']) == []


def test_exitfirst_is_dropped_from_the_repeated_command():
    line = completion._engine_run_line('python -m pytest -xvs --maxfail=2 --maxfail 3 --exitfirst -x tests')
    assert line.endswith('$_k_to python -m pytest -s tests' + completion._ENGINE_TEST_OPTIONS), line


def test_exitfirst_on_both_sides_is_not_a_new_failure(repo, client):
    (repo / 'tests' / 'test_mod.py').write_text(
        'from pkg.mod import one, two\n\ndef test_one():\n    assert one() == 9\n\ndef test_two():\n    assert two() == 9\n')
    _git(repo, 'add', '.')
    _git(repo, '-c', 'user.name=t', '-c', 'user.email=t@example.org', 'commit', '-qm', 'two reds')
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 9\n\ndef two():\n    return 2\n')
    client.completion_state['completion_history'].append(_record('python -m pytest -x tests/test_mod.py', ''))
    entry = completion.measure_repository_tests('T3')
    assert entry['complete'] and entry['new_red'] == [], entry


def test_quiet_worker_runs_with_exitfirst_are_not_compared():
    for flag in ('-x', '-xvs', '--exitfirst', '--maxfail=1', '--maxfail 1'):
        history = [_record(f'python -m pytest -q {flag} tests', 'FAILED tests/test_mod.py::test_one - x\n1 failed, 2 passed in 0.1s'),
                   _record("sed -i 's/a/b/' pkg/mod.py"),
                   _record(f'python -m pytest -q {flag} tests', 'FAILED tests/test_mod.py::test_two - y\n1 failed, 3 passed in 0.1s')]
        assert completion.regressions(history) == [], flag


def test_both_runs_of_a_probe_stay_under_the_harness_cut():
    assert 2 * completion._ENGINE_TEST_SECONDS + 15 < 180


def test_a_run_past_the_time_cap_is_not_measured(repo, client, monkeypatch):
    monkeypatch.setattr(completion, '_ENGINE_TEST_SECONDS', 1)
    # A suite that turns SIGTERM into KeyboardInterrupt still prints a summary of what ran.
    (repo / 'conftest.py').write_text('import signal\n\ndef _stop(*_):\n    raise KeyboardInterrupt\n\n'
                                      'signal.signal(signal.SIGTERM, _stop)\n')
    (repo / 'tests' / 'test_slow.py').write_text('import pkg.mod\nimport time\n\ndef test_slow():\n    time.sleep(3)\n')
    _git(repo, 'add', '.')
    _git(repo, '-c', 'user.name=t', '-c', 'user.email=t@example.org', 'commit', '-qm', 'slow')
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 3\n')
    entry = completion.measure_repository_tests('T3')
    assert not entry['complete'] and entry['new_red'] == []
    assert len(client.calls) == 1, 'a timed-out measurement launches no second run'
    assert 'not measured' in completion.engine_test_fact(entry)
    assert completion.regressions(client.completion_state['completion_history']) == []


def test_a_test_the_patch_rewrites_is_the_work_not_a_regression(repo, client):
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 2\n# edited\n')
    (repo / 'tests' / 'test_mod.py').write_text(
        'from pkg.mod import one, two\n\ndef test_one():\n    assert one() == 1\n\ndef test_two():\n    assert two() == 9\n')
    client.completion_state['completion_history'].append(_record("sed -i 's/== 2/== 9/' tests/test_mod.py"))
    entry = completion.measure_repository_tests('T3')
    assert entry['complete'] and entry['new_red'] == ['tests/test_mod.py::test_two']
    assert completion.regressions(client.completion_state['completion_history']) == []


def test_a_cut_listing_establishes_no_new_failure():
    output = ('FAILED tests/test_mod.py::test_two\n3 failed, 1 passed in 0.1s\n' + completion._BASELINE_MARK
              + '\n4 passed in 0.1s\n' + completion._BASELINE_RESTORED + '\n')
    entry = completion._engine_test_entry(None, output)
    assert not entry['complete'] and entry['new_red'] == []


# 6. Third round of the review (25/12): coloured output, the no-test fact, the two surviving mutations.


def _break(repo):
    (repo / 'pkg' / 'mod.py').write_text('def one():\n    return 1\n\ndef two():\n    return 3\n')


def test_a_coloured_terminal_still_gives_a_measurement(repo, client, monkeypatch):
    monkeypatch.setenv('PY_COLORS', '1')
    _break(repo)
    entry = completion.measure_repository_tests('T3')
    assert entry['complete'] and entry['new_red'] == ['tests/test_mod.py::test_two'], entry


def test_a_coloured_summary_is_counted():
    output = ('\x1b[31mFAILED\x1b[0m tests/test_mod.py::test_two\n'
              '\x1b[31m\x1b[1m1 failed\x1b[0m, \x1b[32m2 passed\x1b[0m\x1b[31m in 0.10s\x1b[0m\n')
    assert completion._run_units(None, output) == ({'tests/test_mod.py::test_two'}, (1, 3))


def test_an_unmeasured_probe_keeps_the_no_test_ran_fact(repo, client, monkeypatch):
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: 'Error: command timed out after 180s\n')
    _break(repo)
    facts = completion.judge_test_facts()
    assert 'not measured' in facts
    assert 'FACT: no repository test ran after the last source edit (recorded step 1).' in facts, facts


def test_a_complete_measurement_replaces_the_no_test_ran_fact(repo, client):
    _break(repo)
    facts = completion.judge_test_facts()
    assert 'Repository tests measured by the engine' in facts
    assert 'no repository test ran after the last source edit' not in facts, facts


def test_budget_notices_leave_the_cap_to_the_other_measurements(repo, client):
    _break(repo)
    client.completion_state['engine_test_runs'] = [{'trigger': 'T1'}, {'trigger': 'T1'}, {'trigger': 'T2'}]
    assert completion._ENGINE_TESTS_BEGIN in completion.budget_test_probe(client.completion_state)
    client.completion_state['engine_test_runs'].append({'trigger': 'T3'})
    assert completion.budget_test_probe(client.completion_state) == ''


def test_a_second_launch_past_the_time_cap_is_not_measured(repo, client, monkeypatch):
    real, calls = router_engine._client_probe, []

    def probe(command):
        calls.append(command)
        output = real(command)
        return output if len(calls) == 1 else output + completion._ENGINE_TEST_TIMEOUT + '\n'

    monkeypatch.setattr(router_engine, '_client_probe', probe)
    _break(repo)
    entry = completion.measure_repository_tests('T3')
    assert len(calls) == 2 and not entry['complete'] and entry['new_red'] == [], entry
    assert completion.regressions(client.completion_state['completion_history']) == []
