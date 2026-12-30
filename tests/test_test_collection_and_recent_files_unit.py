"""Regressions for the defects found by the second independent review of the completion checks."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kairos.core import client_tools
from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.ciclope import ciclope_guard as cg
from kairos.extensions.daimones.core.dedalo import righe_nuove
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

from client_shell import SH, client_env

A, C, I = 'tests/unit/test_u.py::test_a', 'tests/unit/test_u.py::test_c', 'tests/integ/test_i.py::test_i'


def _record(command: str, output: str) -> dict:
    return vc.execution_record('bash_terminal', {'command': command}, output)


def _verbose(rows: list[tuple[str, str]], summary: str) -> str:
    return '\n'.join(f'{node} {state}' for node, state in rows) + f'\n===== {summary} in 0.10s =====\n'


def _base() -> list[dict]:
    return [_record('python -m pytest -v tests', _verbose([(A, 'PASSED'), (C, 'PASSED'), (I, 'PASSED')], '3 passed')),
            _record("sed -i 's/1/2/' src/m.py", '')]


def test_run_from_a_subdirectory_does_not_make_base_passes_vanish():
    history = _base() + [_record('cd tests/unit && python -m pytest -v', _verbose(
        [('test_u.py::test_a', 'PASSED'), ('test_u.py::test_c', 'PASSED')], '2 passed'))]
    assert vc.regressions(history) == []


def test_two_pytest_invocations_in_one_command_are_not_a_complete_listing():
    output = (f'{A} hello\nPASSED\n{C} PASSED\n===== 2 passed in 0.10s =====\n'
              + _verbose([(I, 'PASSED')], '1 passed'))
    history = _base() + [_record('python -m pytest -v -s tests/unit; python -m pytest -v tests/integ', output)]
    assert vc.regressions(history) == []


def test_run_ended_by_pytest_exit_is_not_complete():
    history = _base() + [_record('python -m pytest -v tests/unit', f'{A} PASSED\n'
                                 '!!!!!!!!!!!!! _pytest.outcomes.Exit: abort !!!!!!!!!!!!\n===== 1 passed in 0.10s =====\n')]
    assert vc.regressions(history) == []


def test_complete_listing_still_shows_a_vanished_case():
    history = _base() + [_record('python -m pytest -v tests/unit', _verbose([(A, 'PASSED')], '1 passed'))]
    assert vc.regressions(history) == [C]


def test_vanished_parses_each_run_once(monkeypatch):
    nodes = [f'tests/test_m{i // 40}.py::test_case_{i}' for i in range(200)]
    history = [_record('python -m pytest -v tests', _verbose([(n, 'PASSED') for n in nodes], '200 passed'))]
    for i in range(10):
        history += [_record(f"sed -i 's/{i}/x/' src/m.py", ''),
                    _record('python -m pytest -q tests', '.' * 200 + '\n200 passed in 1.00s\n')]
    calls = []
    parse = vc._run_listing
    monkeypatch.setattr(vc, '_run_listing', lambda record: calls.append(1) or parse(record))
    vc._vanished(history, set(nodes))
    assert len(calls) <= len(history)


def test_truncated_collection_error_is_the_same_error():
    full = ('_____ ERROR collecting tests/test_w.py _____\nE   RuntimeError: configuration value for the widget '
            'backend registry was rejected\n=== short test summary info ===\nERROR tests/test_w.py\n'
            '===== 1 error in 0.10s =====\n')
    short = ('ERROR tests/test_w.py - RuntimeError: configuration value for the widget back...\n'
             '===== 1 error in 0.10s =====\n')
    assert vc._new_units(vc._collection_units(full), vc._collection_units(short)) == set()
    assert vc._new_units(vc._collection_units(short), vc._collection_units(full)) == set()
    other = 'ERROR tests/test_w.py - ImportError: no module named widget\n===== 1 error in 0.10s =====\n'
    assert vc._new_units(vc._collection_units(other), vc._collection_units(full))


def test_environment_entries_are_metadata():
    metadata = ['Python version: `3.11.2`', 'Package version: `1.4.0`', 'Command: `foo --bar`', 'Output: none',
                'Build: 1234', 'Reproduce: yes', 'Update: 2024-01-03', 'Run: nightly', 'Format: json', 'Fix: n/a']
    asks = ['Rename: `foo()` to `bar()`', 'Default timeout: 30 seconds instead of 10']
    request = 'Please fix the crash.\n\n' + '\n'.join('- ' + item for item in metadata + asks) + '\n'
    assert vc.enumerated_requirements(request) == asks


@pytest.mark.skipif(shutil.which('git') is None, reason='needs git')
def test_new_top_level_module_next_to_a_docs_folder_delivers(tmp_path):
    for name, text in {'setup.py': 'x = 1\n', 'calc_core.py': 'def sub(a, b):\n    return a - b\n',
                       'docs/conf.py': 'project = "c"\n'}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    for command in (['git', 'init', '-q'], ['git', 'add', '-A'],
                    ['git', '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'base']):
        subprocess.run(command, cwd=tmp_path, check=True)
    (tmp_path / 'calculator.py').write_text('def add(a, b):\n    return a + b\n')
    out = subprocess.run([sys.executable, '-c', cg.DECLARED_CHECK, '--list', 'add'], cwd=tmp_path,
                         capture_output=True, text=True).stdout
    assert out.split('KAIROS_ABSENT:', 1)[1].split() == []


@pytest.mark.skipif(SH is None, reason='the probe is POSIX sh')
def test_recent_files_skip_hidden_and_dependency_folders(tmp_path):
    for name in ('.bash_history', '.config/gh/hosts.yml', 'node_modules/x/index.js', 'venv/lib/x.py', 'out.txt'):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text('secret\n' if name != 'out.txt' else 'result\n')
    output = subprocess.run([SH, '-c', judge.written_files_probe([], recent=True)], cwd=tmp_path,
                            capture_output=True, text=True, env=client_env()).stdout
    assert '=== ./out.txt\nresult' in output
    assert 'secret' not in output
    assert 'by any process' in output


def test_recent_files_are_measured_once_per_client_state(monkeypatch):
    from kairos.core import router_engine

    calls = []
    state: dict = {}
    monkeypatch.setattr(client_tools, 'active', lambda: SimpleNamespace(completion_state=state))
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: calls.append(command) or '=== ./a\nx')
    history = [_record('ffmpeg -i in.mp4 out.mp4', '')]
    for _ in range(3):
        judge.judge_evidence('Convert.', '', 'No source diff exists.', history, False)
    assert len(calls) == 1
    state.pop('written_files')  # what the bridge does on the worker's next step
    judge.judge_evidence('Convert.', '', 'No source diff exists.', history, False)
    assert len(calls) == 2


@pytest.mark.parametrize(('command', 'expected'), [
    ('cd app && python gen.py > out.txt', ['app/out.txt']),
    ('cd app && gen > a.txt; cd .. && echo x > b.txt', []),
    ('cd "my dir" && echo x > out.txt', ['my dir/out.txt']),
    ('cd $HOME/x && echo x > out.txt', []),
    ('echo x > out.txt', ['out.txt']),
])
def test_written_paths_apply_a_single_readable_cd(command, expected):
    assert judge.written_paths([_record(command, '')]) == expected


def test_new_lines_use_the_shared_test_path_rule():
    assert not righe_nuove._is_test('src/pkg/testing/helpers.py')
    assert righe_nuove._is_test('tests/unit/helpers.py')
    assert righe_nuove._is_test('pkg/conftest.py')
