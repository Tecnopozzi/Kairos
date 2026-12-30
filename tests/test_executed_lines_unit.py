"""Cure C: a check offered as proof that executes none of the changed lines."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from kairos.core import client_tools, executed_lines, guardia_uscita, proof_runs, router_engine
from kairos.core import verifica_completamento as completion
from kairos.core.client_tools import ClientBridge

from client_shell import run_sh

_SHELL = [{'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}]
_OLD = 'import os\n\n\ndef double(x):\n    """Twice."""\n    return x + 1\n\n\ndef other(x):\n    return x\n'
_NEW = _OLD.replace('x + 1', 'x * 2')
_BLIND = 'def double(x):\n    return x * 2\n\nassert double(4) == 8\nprint("ok")\n'
_REAL = 'from pkg.mod import double\n\nassert double(4) == 8\nprint("ok")\n'


def _git(repo: Path, *args: str) -> None:
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.org', *args], cwd=repo, check=True,
                   capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch) -> Path:
    (tmp_path / 'tmp').mkdir()
    monkeypatch.setenv('TMPDIR', str(tmp_path / 'tmp'))
    monkeypatch.delenv('PYTHONPATH', raising=False)
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for name in ('python3', 'python'):
        (bin_dir / name).write_text(f'#!/bin/sh\nexec {Path(sys.executable).as_posix()!r} "$@"\n')
        (bin_dir / name).chmod(0o755)
    monkeypatch.setenv('PATH', f'{bin_dir}{os.pathsep}' + os.environ['PATH'])
    monkeypatch.delenv('PYTHONDONTWRITEBYTECODE', raising=False)
    path = tmp_path / 'repo'
    (path / 'pkg').mkdir(parents=True)
    (path / 'pkg' / '__init__.py').write_text('')
    (path / 'pkg' / 'mod.py').write_text(_OLD)
    (path / 'notes.txt').write_text('a\n')
    _git(path, 'init', '-q')
    _git(path, 'add', '.')
    _git(path, 'commit', '-qm', 'base')
    (path / 'pkg' / 'mod.py').write_text(_NEW)
    return path


@pytest.fixture
def client(repo, monkeypatch):
    bridge = ClientBridge(tools=_SHELL)
    bridge.calls = []
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)

    def probe(command):
        bridge.calls.append(command)
        done = run_sh(command, cwd=repo, capture_output=True, text=True)
        text, stat = client_tools._read_diff_stat(done.stdout)
        return text

    monkeypatch.setattr(router_engine, '_client_probe', probe)
    return bridge


def _record(command: str, output: str = '', code: int = 0) -> dict:
    return {'strumento': 'bash', 'argomenti': {'command': command}, 'esito': output, 'exit_code': code}


def _history(source: str, run: str = 'python repro.py', name: str = 'repro.py') -> list[dict]:
    """The check written and red on the original code, the fix, the same check green."""
    return [_record(f"cat > {name} << 'EOF'\n{source}EOF"),
            _record(run, 'Traceback (most recent call last):\n  File "' + name + '", line 3, in <module>\n'
                         '    assert double(4) == 8\nAssertionError', 1),
            _record("sed -i 's/x + 1/x * 2/' pkg/mod.py"),
            _record(run, 'ok')]


def _fact(repo: Path, source: str, run: str = 'python repro.py', name: str = 'repro.py') -> str:
    (repo / name).parent.mkdir(exist_ok=True)
    (repo / name).write_text(source)
    history = _history(source, run, name)
    assert executed_lines.offered_checks(history), 'the check is offered as proof'
    return executed_lines.unexecuted_change_fact(history)


def _result(client) -> list:
    return list(client.completion_state['righe_eseguite'].values())


@pytest.fixture(params=['native', 'settrace'])
def tracer(request, monkeypatch):
    if request.param == 'settrace':
        source = executed_lines._TRACER
        forced = source.replace("getattr(sys, 'monitoring', None)", 'None')
        assert forced != source
        monkeypatch.setattr(executed_lines, '_TRACER', forced)
    return request.param


def test_a_check_that_rebuilds_the_logic_is_a_fact(repo, client, tracer):
    fact = _fact(repo, _BLIND)
    assert fact == ("[engine fact] the check(s) offered as proof ran on the current files and executed 0 of the 1 "
                    "changed lines (pkg/mod.py): 'python repro.py'.")
    assert _result(client) == [False]
    assert not list((repo.parent / 'tmp').iterdir()), 'nothing is left behind'


def test_importing_the_module_does_not_execute_the_changed_line(repo, client, tracer):
    assert 'executed 0 of the 1' in _fact(repo, 'import pkg.mod\n' + _BLIND)


def test_a_check_that_calls_the_changed_code_is_no_fact(repo, client, tracer):
    assert _fact(repo, _REAL) == '' and _result(client) == [True]


@pytest.mark.parametrize('run', ['PYTHONPATH=. python repro.py', 'python repro.py 2>&1 | tail -3',
                                 'python repro.py; echo "exit $?"'])
def test_the_usual_ways_to_run_a_check_are_measured(repo, client, run):
    assert _fact(repo, _REAL, run) == '' and _result(client) == [True]
    client.completion_state.clear()
    assert 'executed 0 of the 1' in _fact(repo, _BLIND, run)


def test_pytest_runs_are_measured(repo, client, tracer):
    run = 'python -m pytest -q -p no:cacheprovider test_repro.py'
    body = '\ndef test_double():\n    assert double(4) == 8\n'
    assert _fact(repo, 'from pkg.mod import double\n' + body, run, 'test_repro.py') == ''
    assert _result(client) == [True]
    client.completion_state.clear()
    assert 'executed 0 of the 1' in _fact(repo, 'def double(x):\n    return x * 2\n' + body, run, 'test_repro.py')


def test_a_subprocess_of_the_check_is_measured(repo, client, tracer):
    source = ('import subprocess, sys\nout = subprocess.run([sys.executable, "-c", '
              '"from pkg.mod import double; print(double(4))"], capture_output=True, text=True).stdout\n'
              'assert out.strip() == "8"\n')
    assert _fact(repo, source) == '' and _result(client) == [True]


def test_a_line_run_before_an_abrupt_exit_counts(repo, client, tracer):
    assert _fact(repo, _REAL + 'import os\nos._exit(0)\n') == '' and _result(client) == [True]


_UNSEEN = {
    'os._exit': _BLIND + 'import os\nos._exit(0)\n',
    'another tracer': 'import sys\nsys.settrace(lambda *a: None)\n' + _BLIND + 'sys.settrace(None)\n',
    'isolated child': 'import subprocess, sys\nsubprocess.run([sys.executable, "-I", "-c", "pass"])\n' + _BLIND,
    'child without the environment': 'import subprocess, sys\nsubprocess.run([sys.executable, "-c", "pass"], env={})\n' + _BLIND,
    'another process answers': ('import socket\nserver = socket.create_server(("127.0.0.1", 0))\n'
                                'socket.create_connection(server.getsockname()).close()\n' + _BLIND),
}
if hasattr(os, 'fork'):
    _UNSEEN['forked child'] = 'import os\npid = os.fork()\nif not pid:\n    os._exit(0)\nos.waitpid(pid, 0)\n' + _BLIND


@pytest.mark.parametrize('case', _UNSEEN)
def test_what_the_tracer_cannot_see_is_not_measured(repo, client, tracer, case):
    assert _fact(repo, _UNSEEN[case]) == '' and _result(client) == [None]


def test_a_check_that_no_longer_passes_is_not_measured(repo, client):
    assert _fact(repo, 'def double(x):\n    return x\nassert double(4) == 8\n') == '' and _result(client) == [None]
    client.completion_state.clear()
    assert _fact(repo, _BLIND + 'raise SystemExit(1)\n') == '' and _result(client) == [None], 'no exception, only a status'
    client.completion_state.clear()
    history = _history(_BLIND, 'python elsewhere.py; echo done', 'elsewhere.py')
    assert executed_lines.unexecuted_change_fact(history) == '' and _result(client) == [None]


@pytest.mark.parametrize('run', ['python -I repro.py', 'python -E repro.py', 'python repro.py > out.txt',
                                 'python repro.py && submit', 'node repro.js'])
def test_checks_that_cannot_be_run_again_are_not_offered(run):
    assert executed_lines._check_line(_record(run), []) == ''


def test_a_script_that_writes_files_is_not_run_again(repo, client):
    source = _BLIND + 'open("out.txt", "w").write("x")\n'
    assert executed_lines.offered_checks(_history(source)) == {}
    assert executed_lines._check_line(_history(source)[-1], _history(source)) == ''
    assert executed_lines._check_line(_history(_BLIND)[-1], _history(_BLIND)) == 'python repro.py'
    assert executed_lines.unexecuted_change_fact(_history(source)) == '' and client.calls == []


def test_changes_without_python_code_are_not_measured(repo, client):
    (repo / 'pkg' / 'mod.py').write_text(_OLD)
    (repo / 'notes.txt').write_text('b\n')
    assert _fact(repo, _BLIND) == ''
    assert 'righe_eseguite' not in client.completion_state
    (repo / 'notes.txt').write_text('a\n')
    # Docstrings and comments are no code to execute, even where the interpreter stores them.
    (repo / 'pkg' / 'mod.py').write_text('"""Module."""\n' + _OLD.replace('Twice.', 'Two times.') + '# end\n')
    assert _fact(repo, _BLIND) == '' and _result(client) == [None]


def test_a_statement_counts_from_any_of_its_lines_and_a_deletion_from_the_next(repo, client, tracer):
    (repo / 'pkg' / 'mod.py').write_text(_OLD.replace('return x + 1', 'return (\n        x\n        * 2\n    )'))
    assert _fact(repo, _REAL) == '' and _result(client) == [True]
    client.completion_state.clear()
    (repo / 'pkg' / 'mod.py').write_text(_OLD.replace('    """Twice."""\n', ''))
    assert _fact(repo, 'from pkg.mod import double\nassert double(4) == 5\n') == '' and _result(client) == [True]


def test_the_project_sitecustomize_still_runs(repo, client, tracer, monkeypatch):
    site = repo.parent / 'site'
    site.mkdir()
    (site / 'sitecustomize.py').write_text('import builtins\nbuiltins.project_site = True\n')
    monkeypatch.setenv('PYTHONPATH', str(site))
    chained = 'import sitecustomize\nassert project_site and "kairos-lines" not in sitecustomize.__file__\n'
    assert 'executed 0 of the 1' in _fact(repo, chained + _BLIND)
    (site / 'sitecustomize.py').write_text('raise RuntimeError("broken")\n')
    client.completion_state.clear()
    assert _fact(repo, _BLIND) == '' and _result(client) == [None]


def test_one_executed_check_is_enough(repo, client):
    (repo / 'repro.py').write_text(_BLIND)
    (repo / 'real.py').write_text(_REAL)
    first, second = _history(_BLIND), _history(_REAL, 'python real.py', 'real.py')
    history = [*first[:2], *second[:2], first[2], first[3], second[3]]
    assert len(executed_lines.offered_checks(history)) == 2
    assert executed_lines.unexecuted_change_fact(history) == ''
    assert sorted(_result(client)) == [False, True]
    assert sum('kairos-lines' in call for call in client.calls) == 1, 'both in one client step'


def test_measured_once_per_revision_and_at_most_three_times(repo, client):
    fact = _fact(repo, _BLIND)
    assert _fact(repo, _BLIND) == fact
    assert client.completion_state['changed_line_probes'] == 1
    for value in range(3, 9):
        (repo / 'pkg' / 'mod.py').write_text(_OLD.replace('x + 1', f'x * {value}'))
        last = _fact(repo, _BLIND)
    assert last == '', 'beyond the cap nothing is measured'
    assert client.completion_state['changed_line_probes'] == executed_lines.CHANGED_LINE_PROBES_CAP == 3
    assert sum('kairos-lines' in call for call in client.calls) == 3


def test_a_probe_above_the_client_limit_is_not_sent(repo, client, monkeypatch):
    monkeypatch.setattr('kairos.config.OPENAI_CLIENT_COMMAND_LIMIT', 2000)
    assert _fact(repo, _BLIND) == '' and _result(client) == [None]
    assert not any('kairos-lines' in call for call in client.calls)


def test_an_ordinary_probe_fits_a_windows_client():
    from kairos.extensions.daimones.core.ciclope.completion_locations import CLIENT_COMMAND_LIMIT

    probe = executed_lines._probe({'pkg/mod.py': ([[6, 1]], [])}, 1, ['python repro.py', 'python other.py'])
    assert len(probe) + executed_lines._STAT_ROOM <= CLIENT_COMMAND_LIMIT


def test_git_bash_gives_the_native_python_a_semicolon_list(tmp_path):
    folder = tmp_path / 'work'
    (folder / '0').mkdir(parents=True)
    (folder / '0' / 'line').write_text("printf '%s|%s' \"$PYTHONPATH\" \"$_k_pp\"\n", encoding='utf-8', newline='\n')
    shell = ("uname() { echo MINGW64_NT-10.0-26100; }\ncygpath() { printf 'W:%s' \"$2\"; }\n"
             '_k_native() { cygpath -w "$1"; }\n'
             f"PYTHONPATH=/c/lib\n_k_tmp='{folder.as_posix()}'\n" + executed_lines._RUN_CHECKS)
    assert run_sh(shell, capture_output=True, text=True).returncode == 0
    path = f'W:{folder.as_posix()}/0'
    assert (folder / '0' / 'out').read_text() == f'{path};W:/c/lib|{path};'


def test_a_clipped_diff_is_not_read():
    whole = 'diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -1 +1,2 @@\n-a\n+b\n+c\n'
    assert executed_lines.changed_python_lines(whole, []) == {'m.py': ([[1, 2]], [])}
    assert executed_lines.changed_python_lines(whole.removesuffix('+c\n'), []) == {}
    assert executed_lines.changed_python_lines(whole.removesuffix('\n+c\n'), []) == {}
    tests = whole.replace('m.py', 'tests/test_m.py')
    assert executed_lines.changed_python_lines(tests, []) == {}


def test_the_delivery_is_refused_once_and_the_judge_reads_the_fact(repo, client):
    (repo / 'repro.py').write_text(_BLIND)
    history = _history(_BLIND)
    guardia_uscita.inizia('fix double')
    turn = guardia_uscita.stato_estensioni()
    turn['completion_history'] = client.completion_state['completion_history'] = history
    assert 'executed 0 of the 1 changed lines' in router_engine._completion_facts()
    assert 'executed 0 of the 1 changed lines' in turn['engine_test_facts'], 'the short judge reads it from here'
    gap = router_engine._completion_gap('fix double', 'OUTCOME: DONE')
    assert gap.startswith('DONE rejected: [engine fact] the check(s) offered as proof ran')
    assert router_engine._completion_gap('fix double', 'OUTCOME: DONE') == ''
    history.append(_record('python -c "print(1)"', '1'))
    assert router_engine._completion_gap('fix double', 'OUTCOME: DONE') == '', 'an unrelated run does not reopen it'
    assert client.completion_state['changed_line_probes'] == 1


def _printed(repo: Path, client, source: str, *names: str) -> list[dict]:
    """The fix, then checks never run before it that only print PASS: no exit status is recorded."""
    history = [_record("sed -i 's/x + 1/x * 2/' pkg/mod.py")]
    for name in names:
        (repo / name).write_text(source)
        history.append({**_record(f"cat > {name} << 'EOF'\n{source}EOF\npython {name}", 'PASS'), 'exit_code': None})
    guardia_uscita.inizia('fix double')
    guardia_uscita.stato_estensioni()['completion_history'] = client.completion_state['completion_history'] = history
    return history


def _done(*refs: int) -> str:
    return 'OUTCOME: DONE\nREQUIREMENT_RESULTS: {"S1": ' + str(list(refs)) + '}'


def test_a_cited_proof_of_unknown_outcome_must_execute_the_change(repo, client):
    history = _printed(repo, client, _BLIND, 'copy.py')
    assert proof_runs._passed(history[-1]) is None and completion._ran_code(history[-1])
    assert router_engine._completion_gap('fix double', 'OUTCOME: DONE') == '', 'not offered as proof'
    assert "executed 0 of the 1 changed lines (pkg/mod.py): 'python copy.py'" in router_engine._completion_gap(
        'fix double', _done(2))
    assert 'executed 0 of the 1' in router_engine._completion_facts(), 'the next judge reads it before citing'
    assert router_engine._completion_gap('fix double', _done(2)) == '', 'refused once'
    assert client.completion_state['changed_line_probes'] == 1


def test_a_cited_proof_of_unknown_outcome_that_calls_the_change_closes(repo, client):
    _printed(repo, client, _REAL, 'real.py')
    assert router_engine._completion_gap('fix double', _done(2)) == '' and _result(client) == [True]


def _named(repo: Path, client, **sources: str) -> str:
    """The judge's answer to a DONE citing one check per source, in the order they ran."""
    history = []
    for name, source in sources.items():
        history = history + _printed(repo, client, source, f'{name}.py')[bool(history):]
    guardia_uscita.stato_estensioni()['completion_history'] = client.completion_state['completion_history'] = history
    return router_engine._completion_gap('fix double', _done(*range(2, len(history) + 1)))


@pytest.mark.parametrize('order', [('copy', 'real'), ('real', 'copy')])
def test_a_proof_the_tracer_cannot_see_is_not_overruled_by_a_copy(repo, client, order):
    isolated = ('import subprocess, sys\nsubprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, \'.\'); '
                'from pkg.mod import double; assert double(4) == 8"], check=True)\n')
    sources = {'copy': _BLIND, 'real': isolated}
    assert _named(repo, client, **{name: sources[name] for name in order}) == ''
    assert sorted(_result(client), key=str) == [False, None]


@pytest.mark.parametrize('run', ['python -I real.py', 'python real.py > out.txt', 'node real.js'])
def test_a_proof_that_cannot_be_run_again_is_not_overruled_by_a_copy(repo, client, run):
    history = _printed(repo, client, _BLIND, 'copy.py')
    history.append({**_record(run, 'PASS'), 'exit_code': None})
    assert executed_lines._check_line(history[-1], history) == '' and completion._ran_code(history[-1])
    assert router_engine._completion_gap('fix double', _done(2, 3)) == ''
    assert 'changed_line_probes' not in client.completion_state, 'nothing to learn from a probe'


def test_a_proof_that_writes_a_file_is_not_overruled_by_a_later_copy(repo, client):
    writer = _REAL + 'open("out.txt", "w").write("x")\n'
    assert _named(repo, client, real=writer, copy=_BLIND) == ''
    assert proof_runs.reproduction_pair(client.completion_state['completion_history'])['last_source_edit'] == 2
    assert 'changed_line_probes' not in client.completion_state


def test_a_copy_run_in_the_command_of_the_fix_is_measured(repo, client):
    _printed(repo, client, _BLIND, 'copy.py')
    history = [_record(f"cat > pkg/mod.py << 'EOF'\n{_NEW}EOF\npython copy.py", 'PASS')]
    guardia_uscita.stato_estensioni()['completion_history'] = client.completion_state['completion_history'] = history
    assert "'python copy.py'" in router_engine._completion_gap('fix double', _done(1))


@pytest.mark.parametrize('read', ['cat pkg/mod.py', 'git diff', 'mkdir -p out'])
def test_a_cited_command_that_runs_no_code_does_not_cover_a_copy(repo, client, read):
    history = _printed(repo, client, _BLIND, 'copy.py')
    history.append(_record(read, 'text'))
    assert 'executed 0 of the 1' in router_engine._completion_gap('fix double', _done(2, 3))


def test_copies_beyond_one_probe_are_all_measured(repo, client):
    gap = _named(repo, client, one=_BLIND, two=_BLIND, three=_BLIND)
    assert "'python one.py'; 'python three.py'; 'python two.py'." in gap and 'not measured' not in gap
    assert _result(client) == [False] * 3 and client.completion_state['changed_line_probes'] == 2


def test_the_real_proof_beyond_one_probe_closes(repo, client):
    assert _named(repo, client, real=_REAL, one=_BLIND, two=_BLIND) == ''
    assert _result(client) == [False, False, True]


def test_checks_beyond_the_budget_are_stated_and_refused_once(repo, client):
    client.completion_state['changed_line_probes'] = executed_lines.CHANGED_LINE_PROBES_CAP - 1
    gap = _named(repo, client, one=_BLIND, two=_BLIND, three=_BLIND)
    assert 'executed 0 of the 1' in gap and ' 1 more offered check(s) were not measured, the budget is spent.' in gap
    assert _result(client) == [False, False], 'two measured, the cap holds'
    assert client.completion_state['changed_line_probes'] == executed_lines.CHANGED_LINE_PROBES_CAP
    assert router_engine._completion_gap('fix double', _done(2, 3, 4)) == '', 'refused once'


_DELETIONS = {
    'last line of an if body, an else follows': (
        'def f(x):\n    if x > 0:\n        x += 1\n        x += 1\n    else:\n        x = 0\n    return x\n',
        '        x += 1\n        x += 1\n', '        x += 1\n', 'f(1) == 2'),
    'last line of a try body, an except follows': (
        'def f(x):\n    try:\n        y = int(x)\n        y += 1\n    except ValueError:\n        y = 0\n    return y\n',
        '        y += 1\n', '', 'f("3") == 3'),
    'a whole else at the end of the function': (
        'def f(x):\n    if x:\n        x.append(1)\n    else:\n        x.append(2)\n', '    else:\n        x.append(2)\n', '',
        'f([]) is None'),
    'the last statement, after a block not entered': (
        'def f(x):\n    if x:\n        x.append(1)\n    x.append(2)\n', '    x.append(2)\n', '', 'f([]) is None'),
    'the last statement of an except': (
        'def f(x):\n    try:\n        return int(x)\n    except ValueError:\n        x = 0\n        x += 1\n    finally:\n'
        '        pass\n    return x\n', '        x += 1\n', '', 'f("a") == 0'),
    'the last statement, after an inner function': (
        'def f(x):\n    def g():\n        return x\n    x.append(g)\n', '    x.append(g)\n', '', 'f([]) is None'),
}


@pytest.mark.parametrize('case', _DELETIONS)
def test_a_deletion_counts_for_whoever_reaches_it(repo, client, tracer, case):
    source, removed, kept, check = _DELETIONS[case]
    (repo / 'pkg' / 'mod.py').write_text(source)
    _git(repo, 'commit', '-qam', 'original')
    (repo / 'pkg' / 'mod.py').write_text(source.replace(removed, kept))
    assert _fact(repo, f'from pkg.mod import f\nassert {check}\n') == '' and _result(client) == [True]
    client.completion_state.clear()
    blind = f'import pkg.mod\n{source.replace(removed, kept)}\nassert {check}\n'
    assert 'executed 0 of the 1' in _fact(repo, blind), 'importing the module reaches no removed line'


def test_a_branch_removed_by_a_replacement_counts_for_whoever_reaches_it(repo, client, tracer):
    source = 'def f(x):\n    if x:\n        x.append(1)\n    else:\n        x.append(2)\n    \n'
    (repo / 'pkg' / 'mod.py').write_text(source)
    _git(repo, 'commit', '-qam', 'original')
    fixed = source.replace('    else:\n        x.append(2)\n', '        x.append(3)\n')
    (repo / 'pkg' / 'mod.py').write_text(fixed)
    check = 'x = []\nf(x)\nassert x == []\n'
    assert _fact(repo, 'from pkg.mod import f\n' + check) == '' and _result(client) == [True]
    client.completion_state.clear()
    assert 'executed 0 of the 1 ' in _fact(repo, 'import pkg.mod\n' + fixed + check)


def _offer(repo: Path, history: list[dict], name: str) -> None:
    (repo / name).write_text(_BLIND)
    history.append(_record(f'python {name}', 'ok'))


def test_the_same_blind_checks_are_refused_once_in_any_order(repo, client):
    checks = ('one.py', 'two.py', 'three.py')
    history = [record for name in checks for record in _history(_BLIND, f'python {name}', name)[:2]]
    history.append(_history(_BLIND)[2])
    for name in checks:
        _offer(repo, history, name)
    guardia_uscita.inizia('fix double')
    guardia_uscita.stato_estensioni()['completion_history'] = client.completion_state['completion_history'] = history
    assert 'executed 0 of the 1' in router_engine._completion_gap('fix double', 'OUTCOME: DONE')
    before = executed_lines.unexecuted_change_fact(history)
    _offer(repo, history, 'two.py')
    assert executed_lines.unexecuted_change_fact(history) == before, 'the judge reads one text for one evidence'
    assert router_engine._completion_gap('fix double', 'OUTCOME: DONE') == ''
    _offer(repo, history, 'one.py')
    assert router_engine._completion_gap('fix double', 'OUTCOME: DONE') == '', 'offered already at the refusal'
    history[:0] = _history(_BLIND, 'python new.py', 'new.py')[:2]
    _offer(repo, history, 'new.py')
    assert "'python new.py'" in router_engine._completion_gap('fix double', 'OUTCOME: DONE'), 'new evidence'


def test_rewriting_a_blind_check_is_not_a_new_revision(repo, client):
    (repo / 'repro.py').write_text(_BLIND)
    history = _history(_BLIND)
    assert executed_lines.unexecuted_change_refusal(history)
    (repo / 'repro.py').write_text(_BLIND + 'print("again")\n')
    assert executed_lines.unexecuted_change_fact(history) and not executed_lines.unexecuted_change_refusal(history)
    (repo / 'pkg' / 'mod.py').write_text(_NEW.replace('x * 2', '2 * x'))
    assert executed_lines.unexecuted_change_refusal(history), 'the source changed'


_EXTRACT = ('import ast\ntree = ast.parse({read})\nnodes = [n for n in tree.body if getattr(n, "name", "") == "double"]\n'
            'ns = {{}}\nexec(compile(ast.Module(nodes, []), "x", "exec"), ns)\nassert ns["double"](4) == 8\n')
_BY_TEXT = {
    'exec of the text': 'ns = {}\nexec(open("pkg/mod.py").read(), ns)\nassert ns["double"](4) == 8\n',
    'function extracted with ast': _EXTRACT.format(read='open("pkg/mod.py").read()'),
    'text from the loader': _EXTRACT.format(
        read='__import__("importlib.util").util.find_spec("pkg.mod").loader.get_source("pkg.mod")'),
    'text from another process': _EXTRACT.format(
        read='__import__("subprocess").check_output(["git", "show", ":pkg/mod.py"])').replace('== 8', '== 5'),
    'text given to a child': ('import subprocess, sys\ntext = open("pkg/mod.py").read()\n'
                              'subprocess.run([sys.executable, "-c", text + "\\nassert double(4) == 8"], check=True)\n'),
    'part of it in a new module': (
        'import os, sys, tempfile\nfolder = tempfile.mkdtemp()\ntext = open("pkg/mod.py").read()\n'
        'handle = os.open(folder + "/part.py", os.O_WRONLY | os.O_CREAT)\nos.write(handle, text[11:].encode())\n'
        'os.close(handle)\nsys.path.insert(0, folder)\nimport part\nassert part.double(4) == 8\n'),
}


@pytest.mark.parametrize('case', _BY_TEXT)
def test_a_source_run_from_its_text_is_not_measured(repo, client, tracer, case):
    assert _fact(repo, _BY_TEXT[case]) == '' and _result(client) == [None]


def test_a_check_that_only_reads_the_source_is_blind(repo, client, tracer):
    assert 'executed 0 of the 1' in _fact(repo, 'assert "x * 2" in open("pkg/mod.py").read()\n')


def test_a_source_fed_by_the_shell_is_not_measured(repo, client):
    source = 'import sys\nns = {}\nexec(sys.stdin.read(), ns)\nassert ns["double"](4) == 8\n'
    assert _fact(repo, source, 'python repro.py < pkg/mod.py') == '' and _result(client) == [None]


def test_a_jit_compiled_function_is_not_measured(repo, client, tracer):
    # A stand-in for numba.njit: the call never runs the Python body.
    (repo.parent / 'bin' / 'numba.py').write_text('def njit(function):\n    return lambda x: x * 2\n')
    source = f'import sys\nsys.path.insert(0, {str(repo.parent / "bin")!r})\n' + _REAL
    (repo / 'pkg' / 'mod.py').write_text(_NEW.replace('def double', 'from numba import njit\n\n\n@njit\ndef double'))
    _git(repo, 'commit', '-qam', 'jit')
    (repo / 'pkg' / 'mod.py').write_text((repo / 'pkg' / 'mod.py').read_text().replace('x * 2', '2 * x'))
    assert _fact(repo, source) == '' and _result(client) == [None]


def test_a_module_compiled_from_the_changed_source_is_not_measured(repo, client, tracer):
    # In place, or in an installed copy of the package.
    for folder in ('pkg', 'site-packages/pkg'):
        client.completion_state.clear()
        loaded = ('import os, sys, types\nmodule = types.ModuleType("pkg.mod")\n'
                  f'module.__file__ = os.path.abspath("{folder}/mod.cpython-312.so")\nsys.modules["pkg.mod"] = module\n')
        assert _fact(repo, loaded + _BLIND) == '' and _result(client) == [None]


def test_the_file_is_recognized_under_another_name(repo, client, tracer):
    def link(target, name):
        try:
            os.symlink(target, name)
        except OSError:
            pytest.skip('this user cannot create links')

    link('mod.py', repo / 'pkg' / 'alias.py')
    _git(repo, 'add', 'pkg/alias.py')
    _git(repo, 'commit', '-qm', 'alias')
    (repo / 'pkg' / 'mod.py').write_text(_NEW.replace('x * 2', '2 * x'))
    assert _fact(repo, _REAL.replace('pkg.mod', 'pkg.alias')) == '' and _result(client) == [True]
    client.completion_state.clear()
    link(repo, repo.parent / 'link')
    run = f'cd {(repo.parent / "link").as_posix()} && python repro.py'
    assert _fact(repo, _REAL, run) == '' and _result(client) == [True]


def test_two_changed_files_with_one_content_stay_apart(repo, client, tracer):
    (repo / 'pkg' / 'mod.py').write_text(_OLD)
    (repo / 'pkg' / 'copy.py').write_text(_OLD.replace('x + 1', 'x * 2').replace('return x\n', 'return 1 * x\n'))
    _git(repo, 'add', 'pkg/copy.py')
    _git(repo, 'commit', '-qm', 'copy')
    for name in ('mod.py', 'copy.py'):
        (repo / 'pkg' / name).write_text(_NEW)
    assert _fact(repo, 'from pkg.copy import other\nassert other(4) == 4\n') == '' and _result(client) == [True]


def test_an_installed_copy_of_the_changed_file_counts(repo, client, tracer):
    copy = repo.parent / 'site' / 'copied'
    copy.mkdir(parents=True)
    (copy / 'other.py').write_bytes((repo / 'pkg' / 'mod.py').read_bytes())
    source = f'import sys\nsys.path.insert(0, {str(copy)!r})\n' + _REAL.replace('pkg.mod', 'other')
    assert _fact(repo, source) == '' and _result(client) == [True]


@pytest.mark.parametrize('change', ['template', 'new empty file', 'binary', 'removed', 'renamed'])
def test_a_patch_that_also_changes_another_kind_of_source_is_not_measured(repo, client, change):
    (repo / 'pkg' / 'page.html').write_text('old\n')
    (repo / 'pkg' / 'gone.py').write_text('gone = 1\n')
    _git(repo, 'add', 'pkg/page.html', 'pkg/gone.py')
    _git(repo, 'commit', '-qm', 'more')
    if change == 'template':
        (repo / 'pkg' / 'page.html').write_text('new\n')
    elif change == 'new empty file':
        (repo / 'pkg' / 'sub').mkdir()
        (repo / 'pkg' / 'sub' / '__init__.py').write_text('')
    elif change == 'binary':
        (repo / 'zz.bin').write_bytes(b'\0\1')
    elif change == 'removed':
        (repo / 'pkg' / 'gone.py').unlink()
    else:
        _git(repo, 'mv', 'pkg/gone.py', 'pkg/moved.py')
    assert _fact(repo, _BLIND) == '' and 'righe_eseguite' not in client.completion_state


def test_prose_and_caches_do_not_stop_the_measure(repo, client):
    for name in ('README.md', 'CHANGES.rst', 'docs/guide.txt', 'changelog/12.bugfix.rst', '.github/ci.yml',
                 'tests/data.json', 'pkg/__pycache__/mod.cpython-312.pyc'):
        (repo / name).parent.mkdir(exist_ok=True)
        (repo / name).write_bytes(b'\0x\n')
    assert 'executed 0 of the 1' in _fact(repo, _BLIND)


def test_the_tracer_never_writes_into_the_program_files(repo, client, tracer):
    source = ('import os, tempfile\nfrom pkg.mod import double\nos.closerange(3, 60)\nfiles = [tempfile.TemporaryFile() for _ in range(9)]\n'
              'assert double(4) == 8\nfor file in files:\n    file.seek(0)\n    assert file.read() == b""\n')
    assert _fact(repo, source) == '' and _result(client) == [True]
    client.completion_state.clear()
    assert 'executed 0 of the 1' in _fact(repo, 'import os\nos.closerange(3, 60)\n' + _BLIND)


def test_the_measure_writes_no_bytecode_in_the_repository(repo, client):
    assert _fact(repo, _REAL) == '' and _result(client) == [True]
    assert not list(repo.rglob('__pycache__'))


def test_a_silent_failure_of_the_rerun_is_not_measured(repo, client, tracer):
    assert _fact(repo, _BLIND + 'raise SystemExit(1)\n', 'python repro.py | tail -3') == ''
    assert _result(client) == [None], 'the status before the pipe'
    client.completion_state.clear()
    assert _fact(repo, _BLIND + 'raise RuntimeError\n', 'python repro.py 2>/dev/null || true') == ''
    assert _result(client) == [None], 'an exception that only the interpreter saw'


def test_git_bash_gives_the_native_python_windows_paths(repo):
    # cygpath answers with another spelling of the same folder, so its use shows in what the check receives.
    shell = "uname() { echo MINGW64_NT-10.0-26100; }\ncygpath() { printf '%s/.' \"$2\"; }\n"
    probe = executed_lines._probe({'pkg/mod.py': ([[6, 1]], [])}, 1, ["printf '%s\\n' \"$PYTHONPATH\""])
    done = run_sh(shell + probe, cwd=repo, capture_output=True, text=True)
    assert re.search(r'(?m)^\S*kairos-lines\.\w+/0/\.$', done.stdout), done.stdout
