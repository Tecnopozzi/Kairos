"""Blind tests for the second review of batch C (22/12), written from the case descriptions only."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from kairos.core import client_tools
from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.ciclope import ciclope_guard as cg
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

from client_shell import SH, client_env

needs_git = pytest.mark.skipif(shutil.which('git') is None, reason='needs git')
needs_sh = pytest.mark.skipif(SH is None, reason='the probes are POSIX sh')

A, C, I = 'tests/unit/test_u.py::test_a', 'tests/unit/test_u.py::test_c', 'tests/integ/test_i.py::test_i'
EDIT = "sed -i 's/1/2/' src/m.py"


def _rec(command: str, output: str, code: int = 0) -> dict:
    return vc.execution_record('bash', {'command': command}, vc.CommandOutput(output, code))


def _verbose(rows: list[tuple[str, str]], summary: str) -> str:
    return '\n'.join(f'{node} {status}' for node, status in rows) + f'\n===== {summary} =====\n'


def _git(path: Path) -> None:
    for command in (['git', 'init', '-q'], ['git', 'add', '-A'],
                    ['git', '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'base']):
        subprocess.run(command, cwd=path, check=True)


# --- vanished tests: green tests never become regressions ---------------------------------

def _green_base() -> dict:
    return _rec('python -m pytest -v tests', _verbose([(A, 'PASSED'), (C, 'PASSED'), (I, 'PASSED')], '3 passed in 0.1s'))


def test_pytest_from_a_subdirectory_lists_relative_ids_and_is_no_regression():
    history = [_green_base(), _rec(EDIT, ''),
               _rec('cd tests/unit && python -m pytest -v',
                    _verbose([('test_u.py::test_a', 'PASSED'), ('test_u.py::test_c', 'PASSED')], '2 passed in 0.1s'))]
    assert vc.regressions(history) == []
    assert 'regression' not in vc.completion_failure(history, 'done')


def test_two_pytest_invocations_in_one_command_are_no_regression():
    history = [_green_base(), _rec(EDIT, ''),
               _rec('python -m pytest -q tests/unit && python -m pytest -v tests/integ',
                    '..' + ' ' * 70 + '[100%]\n2 passed in 0.05s\n' + _verbose([(I, 'PASSED')], '1 passed in 0.1s'))]
    assert vc.regressions(history) == []
    failure = vc.completion_failure(history, 'done')
    assert A not in failure and C not in failure


def test_two_invocations_with_a_print_splitting_a_verbose_line_are_no_regression():
    history = [_green_base(), _rec(EDIT, ''),
               _rec('python -m pytest -v -s tests/unit; python -m pytest -v tests/integ',
                    f'{A} hello\nPASSED\n{C} PASSED\n=== 2 passed in 0.1s ===\n'
                    + _verbose([(I, 'PASSED')], '1 passed in 0.1s'))]
    assert vc.regressions(history) == []


def test_pytest_exit_output_is_an_interrupted_run():
    history = [_rec('python -m pytest -v tests/unit', _verbose([(A, 'PASSED'), (C, 'PASSED')], '2 passed in 0.1s')),
               _rec(EDIT, ''),
               _rec('python -m pytest -v tests/unit',
                    f'{A} PASSED\n!!!!!!!!!!!!! _pytest.outcomes.Exit: abort !!!!!!!!!!!!\n==== 1 passed in 0.1s ====\n')]
    assert vc.regressions(history) == []


def test_a_test_really_gone_from_a_complete_run_of_its_file_is_still_found():
    """Control: the narrowing must keep the true case (same ids, one run, one summary)."""
    history = [_rec('python -m pytest -v tests/unit', _verbose([(A, 'PASSED'), (C, 'PASSED')], '2 passed in 0.1s')),
               _rec(EDIT, ''),
               _rec('python -m pytest -v tests/unit', _verbose([(A, 'PASSED')], '1 passed in 0.1s'))]
    assert vc.regressions(history) == [C]


def _parses(monkeypatch, nodes_per_file: int) -> int:
    """Outputs read by one `regressions` call: 2 test files, 20 non-verbose runs with the patch."""
    nodes = [f'tests/test_m{f}.py::test_case_{i}' for f in range(2) for i in range(nodes_per_file)]
    base = '\n'.join(f'{n} PASSED' for n in nodes) + f'\n==== {len(nodes)} passed in 9.0s ====\n'
    quiet = '.' * 79 + f'\n==== {len(nodes)} passed in 9.0s ====\n'
    history = [_rec('python -m pytest -v tests', base), _rec(EDIT, '')]
    for i in range(20):
        history += [_rec('python -m pytest -q tests', quiet), _rec(f"sed -i 's/{i}/x/' src/m.py", '')]
    calls = []
    real = vc._clean_output
    monkeypatch.setattr(vc, '_clean_output', lambda record, *a, **k: calls.append(1) or real(record, *a, **k))
    assert vc.regressions(history) == []
    return len(calls)


def test_vanished_detection_does_not_reparse_every_run_per_node(monkeypatch):
    few, many = _parses(monkeypatch, 1), _parses(monkeypatch, 100)
    assert few > 0
    # 100 times the nodes in the same two files: the outputs read must not grow with the nodes.
    assert many <= few + 42, (few, many)


# --- collection error: truncated short line vs full section -------------------------------

_MSG = 'RuntimeError: configuration value for the widget backend registry was rejected by the loader because of reasons'
_SHORT = ('=========================== short test summary info ============================\n'
          'ERROR tests/test_w.py - RuntimeError: configuration value for the widget back...\n'
          '!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!\n'
          '=============================== 1 error in 0.08s ===============================\n')
_FULL = ('==================================== ERRORS ====================================\n'
         '______________________ ERROR collecting tests/test_w.py _______________________\n'
         'tests/test_w.py:1: in <module>\n    raise RuntimeError(...)\n'
         f'E   {_MSG}\n' + _SHORT)
_RUN = 'python -m pytest -v tests/test_w.py'


def test_collection_error_truncated_on_base_and_full_after_is_the_same_error():
    truncated = [_rec(_RUN + ' -rfE --tb=no', _SHORT), _rec("sed -i 's/a/b/' src/w.py", ''), _rec(_RUN, _FULL)]
    same_text = [_rec(_RUN, _FULL), _rec("sed -i 's/a/b/' src/w.py", ''), _rec(_RUN, _FULL)]
    # The same error must be judged as when both sides print it whole: pre-existing, not new.
    assert vc.weakened_evidence(truncated) == vc.weakened_evidence(same_text)
    assert vc.completion_failure(truncated, 'done') == vc.completion_failure(same_text, 'done')


def test_a_different_collection_error_is_still_new():
    """Control: another error in the same file stays a new red."""
    other = _FULL.replace(_MSG, 'ImportError: cannot import name widget').replace(
        'RuntimeError: configuration value for the widget back...', 'ImportError: cannot import name widget')
    history = [_rec(_RUN + ' -rfE --tb=no', _SHORT), _rec("sed -i 's/a/b/' src/w.py", ''), _rec(_RUN, other)]
    same = [_rec(_RUN, _FULL), _rec("sed -i 's/a/b/' src/w.py", ''), _rec(_RUN, _FULL)]
    assert vc.completion_failure(history, 'done') != vc.completion_failure(same, 'done')


# --- DECLARED_CHECK on a flat repository with docs/conf.py --------------------------------

@needs_git
def test_flat_repo_with_sphinx_conf_delivers_a_new_root_module(tmp_path):
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'setup.py').write_text('x = 1\n')
    (tmp_path / 'calc_core.py').write_text('def sub(a, b):\n    return a - b\n')
    (tmp_path / 'docs' / 'conf.py').write_text('project = "c"\n')
    _git(tmp_path)
    (tmp_path / 'calculator.py').write_text('def add(a, b):\n    return a + b\n')
    out = subprocess.run([sys.executable, '-c', cg.DECLARED_CHECK, '--list', 'add'], cwd=tmp_path,
                         capture_output=True, text=True).stdout
    assert out.split('KAIROS_ABSENT:', 1)[1].split() == []


# --- requirements: environment entries are not requirements -------------------------------

_ENVIRONMENT = ['OS: Ubuntu 22.04', 'Python version: `3.11.2`', 'Python version: 3.11', 'Package version: `1.4.0`',
                'Output: none', 'Build: 1234', 'Reproduce: yes', 'Install: pip', 'Update: 2024-01-03',
                'Run: nightly', 'Format: json', 'Fix: n/a']
_REAL = ['Rename: `foo()` to `bar()`', 'Return type: `list` rather than `tuple`',
         'Default timeout: 30 seconds instead of 10']


def test_environment_entries_are_not_requirements():
    request = 'Please fix the crash.\n\n' + '\n'.join('- ' + item for item in _ENVIRONMENT + _REAL) + '\n'
    assert vc.enumerated_requirements(request) == _REAL


# --- no repository: the recent-files probe -------------------------------------------------

def _sh(cwd: Path, command: str) -> str:
    done = subprocess.run([SH, '-c', command], cwd=cwd, capture_output=True, text=True, env=client_env())
    return done.stdout + done.stderr


def _tree(root: Path) -> None:
    for name in ('.git/index', 'node_modules/pkg/index.js', '.venv/lib/site.py', 'venv/lib/site.py',
                 '__pycache__/m.cpython-312.pyc', '.pytest_cache/v/cache', '.cache/pip/x', '.bash_history',
                 'app/.env.local'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('SECRET\n')
    (root / 'venv' / 'pyvenv.cfg').write_text('home = /usr/bin\n')
    (root / 'app' / 'out.txt').write_text('RESULT\n')


@needs_sh
def test_recent_files_probe_skips_tool_dirs_caches_virtualenvs_and_dotfiles(tmp_path):
    _tree(tmp_path)
    output = _sh(tmp_path, judge.written_files_probe([], recent=True))
    assert 'RESULT' in output
    assert 'SECRET' not in output, output
    for name in ('.git', 'node_modules', 'venv', '__pycache__', '.pytest_cache', '.cache', '.bash_history', '.env.local'):
        assert name not in output, name


@needs_sh
# Git for Windows ships an MSYS strace.exe with other options and output: only Linux strace is meant.
@pytest.mark.skipif(not sys.platform.startswith('linux') or shutil.which('strace') is None,
                    reason='needs Linux strace to see the directories opened')
def test_recent_files_probe_does_not_descend_into_skipped_dirs(tmp_path):
    _tree(tmp_path)
    log = tmp_path.parent / f'{tmp_path.name}.strace'
    done = subprocess.run(['strace', '-f', '-qq', '-e', 'trace=openat,open', '-o', str(log),
                           SH, '-c', judge.written_files_probe([], recent=True)],
                          cwd=tmp_path, capture_output=True, text=True)
    if done.returncode != 0 and 'ptrace' in done.stderr:
        pytest.skip('ptrace not permitted')
    opened = log.read_text()
    assert 'RESULT' in done.stdout  # the probe ran
    for name in ('.git', 'node_modules', '.venv', 'venv', '__pycache__', '.cache'):
        assert f'"{name}"' not in opened and f'/{name}"' not in opened and f'./{name}/' not in opened, name


_TOOL = {'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}


class _Client:
    """A terminal client that runs each probe in `cwd` and records it."""

    def __init__(self, cwd: Path):
        self.cwd, self.calls = cwd, []
        self.bridge = client_tools.ClientBridge(tools=[_TOOL])
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while (event := self.bridge.outbox.get()) is not None:
            command = json.loads(event[2])['command']
            self.calls.append(command)
            self.bridge.inbox.put(_sh(self.cwd, command))


@needs_sh
def test_recent_files_probe_is_not_rerun_when_nothing_changed(tmp_path):
    (tmp_path / 'mod.py').write_text('VALUE = 42\n')
    client = _Client(tmp_path)
    token = client_tools.BRIDGE.set(client.bridge)
    try:
        # A write whose target the command does not spell: only the recent listing can show it.
        history = [_rec("python3 - <<'EOF'\nopen('mod.py', 'w').write('VALUE = 42\\n')\nEOF", '')]
        first, _ = judge.judge_evidence('Set VALUE.', '', 'No source diff exists.', history, False)
        second, _ = judge.judge_evidence('Set VALUE.', '', 'No source diff exists.', history, False)
    finally:
        client_tools.BRIDGE.reset(token)
        client.bridge.outbox.put(None)
    assert 'VALUE = 42' in first and 'VALUE = 42' in second
    assert len(client.calls) == 1, client.calls


# --- new-lines facts: test-file classification ---------------------------------------------

@needs_git
def test_new_lines_classify_testing_package_helpers_as_source(tmp_path):
    from kairos.extensions.daimones.core.dedalo import righe_nuove

    files = {'pkg/mod.py': 'x = 1\n', 'testing/helpers.py': 'y = 1\n', 'testing/test_h.py': 'z = 1\n',
             'pkg/test_m.py': 'w = 1\n', 'tests/test_t.py': 'v = 1\n'}
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    _git(tmp_path)
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=tmp_path, capture_output=True, text=True).stdout.strip()
    for name, text in files.items():
        (tmp_path / name).write_text(text + 'added = 2\n')
    assert set(righe_nuove.added_lines(tmp_path, head)) == {'pkg/mod.py', 'testing/helpers.py'}
