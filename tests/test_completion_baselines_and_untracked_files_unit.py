"""Blind regression tests for the independent review of the 22/12 cures (12 findings).

Written from the case descriptions only. Each test drives the highest-level function that
produces what the judge, Ciclope or the submit gate reads. The client shell is the only
stand-in: it runs every command in a temporary directory.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from client_shell import SH, client_env
from kairos.core.client_tools import BRIDGE, ClientBridge
from kairos.core.verifica_completamento import (
    CommandOutput,
    completion_failure,
    delivery_diff,
    enumerated_requirements,
    execution_record,
    last_run_failure,
    regression_fact,
    regressions,
    removed_check_fact,
    removed_checks,
    weakened_evidence,
)

_SHELL = [{
    'type': 'function',
    'function': {
        'name': 'bash',
        'description': 'Run a shell command',
        'parameters': {
            'type': 'object',
            'properties': {'command': {'type': 'string', 'description': 'shell command'}},
            'required': ['command'],
        },
    },
}]

_DEFAULT_REQUEST = 'Fix the widget and keep the existing checks honest.'


def _record(command: str, output: str, code: int = 0) -> dict[str, Any]:
    return execution_record('bash', {'command': command}, CommandOutput(output, code))


def _pytest_out(*rows: tuple[str, str], summary: str, tail: str = '') -> str:
    body = '\n'.join(f'{node} {state}' for node, state in rows)
    return f'{body}\n{tail}=========================== {summary} ===========================\n'


def _git(repo: Path, *arguments: str) -> None:
    subprocess.check_call(['git', *arguments], cwd=repo, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)


def _repo(path: Path, files: dict[str, str], *, commit: bool = True) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, 'init', '-q')
    _git(path, 'config', 'user.email', 'blind@example.test')
    _git(path, 'config', 'user.name', 'blind')
    for relative, text in files.items():
        target = path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')
    if commit:
        _git(path, 'add', '.')
        _git(path, 'commit', '-qm', 'base')
    return path


@contextmanager
def _client(cwd: Path, request: str = _DEFAULT_REQUEST) -> Iterator[tuple[ClientBridge, list[str]]]:
    """Bind a client whose shell runs in ``cwd``; every command it receives is recorded."""
    from kairos.core import guardia_uscita

    if SH is None:
        pytest.skip('the client probes are POSIX sh')
    bridge = ClientBridge(tools=_SHELL)
    calls: list[str] = []
    stop = object()

    def loop() -> None:
        while True:
            item = bridge.outbox.get()
            if item is stop:
                break
            command = json.loads(item[2])['command']
            calls.append(command)
            ran = subprocess.run([SH, '-c', command], cwd=cwd, capture_output=True, text=True, timeout=60,
                                 env=client_env())
            output = (ran.stdout or '') + (ran.stderr or '')
            if ran.returncode:
                output += f'\n(exit {ran.returncode})\n'
            bridge.inbox.put(output)

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    token = BRIDGE.set(bridge)
    guardia_uscita.inizia(request)
    try:
        yield bridge, calls
    finally:
        BRIDGE.reset(token)
        bridge.outbox.put(stop)
        thread.join(timeout=5)


def _worker_command(bridge: ClientBridge, command: str) -> None:
    """A worker step (not an engine probe): it may change the tree."""
    bridge.completion_state['first_edit_passed'] = True
    bridge.call('bash', {'command': command})


# --- 1 (grave) a `pytest -x` run hides a regression as «removed by the patch» -------------

_X_FILE = 'tests/test_x.py'
_X_A = 'tests/test_x.py::test_a'
_X_B = 'tests/test_x.py::test_b'


def _exitfirst_history() -> list[dict[str, Any]]:
    return [
        _record(f'pytest {_X_FILE} -v', _pytest_out((_X_A, 'PASSED'), (_X_B, 'PASSED'),
                                                   summary='2 passed in 0.01s')),
        _record("sed -i 's/return 1/return 2/' src/m.py", ''),
        _record(f'pytest {_X_FILE} -v', _pytest_out((_X_A, 'FAILED'), (_X_B, 'FAILED'),
                                                   summary='2 failed in 0.01s'), 1),
        _record(f"sed -i 's/# note/# note again/' {_X_FILE}", ''),
        _record(f'pytest {_X_FILE} -v -x', _pytest_out(
            (_X_A, 'FAILED'), summary='1 failed in 0.01s',
            tail='!!!!!!!!!!!!!!!!!!!!!!!!!! stopping after 1 failures !!!!!!!!!!!!!!!!!!!!!!!!!!\n'), 1),
    ]


def test_exitfirst_run_does_not_turn_a_regression_into_a_removed_check() -> None:
    """A run stopped by `-x` is not a complete inventory of the file.

    Expected: test_b (green on base, red with the patch, still in the file) stays a regression;
    it is never reported as removed by the patch.
    """
    history = _exitfirst_history()
    assert _X_B not in removed_checks(history)
    assert _X_B in regressions(history)
    fact = removed_check_fact(history, '')
    assert _X_B not in fact, fact
    assert _X_B in regression_fact(history)


# --- 2 (grave) DECLARED_CHECK: a declared function in a NEW root file is «absent» ---------

_ADD_REQUEST = ('Add an `add` function that returns the sum of two numbers.\n\n'
                '```python\ndef add(a, b):\n    ...\n```\n')


def _absent(cwd: Path, request: str) -> list[str]:
    from kairos.extensions.daimones.core.ciclope.ciclope_guard import declared_but_absent

    with _client(cwd, request):
        return declared_but_absent({'storia_chiamate': [], 'ciclope_written_text': ''})


def test_declared_function_in_new_root_file_is_not_absent(tmp_path: Path) -> None:
    """A new untracked source file at the repository root that defines the declared name delivers it.

    Expected: declared_but_absent() returns [] (no false «absent» fact for Ciclope or the gate).
    """
    repo = _repo(tmp_path / 'repo', {'README.md': 'calc\n'})
    (repo / 'calculator.py').write_text('def add(a, b):\n    return a + b\n', encoding='utf-8')
    assert _absent(repo, _ADD_REQUEST) == []


def test_declared_function_in_repository_without_head_is_not_absent(tmp_path: Path) -> None:
    """A freshly initialised repository (no HEAD) whose only file defines the declared name.

    Expected: declared_but_absent() returns [].
    """
    repo = _repo(tmp_path / 'repo', {}, commit=False)
    (repo / 'calculator.py').write_text('def add(a, b):\n    return a + b\n', encoding='utf-8')
    assert _absent(repo, _ADD_REQUEST) == []


# --- 3 (medio) untracked fingerprint stops at the first unhashable entry ------------------

def test_untracked_change_after_nested_repo_invalidates_cached_probe(tmp_path: Path) -> None:
    """An untracked nested repository must not freeze the fingerprint of later untracked files.

    Expected: after a worker step rewrites an untracked file sorted after `sub/`, the same
    engine probe measures again and returns the new content, not the cached old one.
    """
    from kairos.core.client_tools import cached_diff_probe

    repo = _repo(tmp_path / 'repo', {'README.md': 'base\n'})
    _repo(repo / 'sub', {'dep.txt': 'dependency\n'})
    (repo / 'z.txt').write_text('first\n', encoding='utf-8')
    probe = 'cat z.txt'
    with _client(repo) as (bridge, _calls):
        assert 'first' in (cached_diff_probe(probe) or '')
        _worker_command(bridge, "printf 'second\\n' > z.txt")
        cached_diff_probe('git status --short')  # another probe re-measures the fingerprint
        again = cached_diff_probe(probe) or ''
    assert 'second' in again, again
    assert 'first' not in again, again


def test_untracked_change_after_broken_symlink_invalidates_cached_probe(tmp_path: Path) -> None:
    """Same as the nested repository, with an untracked dangling symlink before the changed file.

    Expected: the probe returns the new content of `z.txt`.
    """
    from kairos.core.client_tools import cached_diff_probe

    repo = _repo(tmp_path / 'repo', {'README.md': 'base\n'})
    try:
        (repo / 'a_link').symlink_to(repo / 'missing-target')
    except OSError as exc:
        if os.name != 'nt':
            raise
        pytest.skip(f'Windows without the symlink privilege: {exc}')
    (repo / 'z.txt').write_text('first\n', encoding='utf-8')
    with _client(repo) as (bridge, _calls):
        assert 'first' in (cached_diff_probe('cat z.txt') or '')
        _worker_command(bridge, "printf 'second\\n' > z.txt")
        cached_diff_probe('git status --short')
        again = cached_diff_probe('cat z.txt') or ''
    assert 'second' in again, again


# --- 4 (medio) without a repository the judge reads false «no such file» facts ------------

_NO_REPO = ('No source diff exists: the working directory is not a git repository, nor inside one. '
            'This is a property of the environment.')


def _no_repo_evidence(cwd: Path, history: list[dict[str, Any]]) -> str:
    from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import judge_evidence

    with _client(cwd):
        evidence, _after = judge_evidence('Produce the output file.', '', _NO_REPO, history, False)
    return evidence


def _says_missing(evidence: str, name: str) -> bool:
    return any(name in line and re.search(r'(?i)no such file|not found|missing', line)
               for line in evidence.splitlines())


def test_no_repository_cd_relative_write_shows_the_file(tmp_path: Path) -> None:
    """`cd app && python gen.py > out.txt 2>/dev/null` wrote app/out.txt; /dev/null is no write.

    Expected: the evidence shows the content of app/out.txt, never claims out.txt is missing,
    and does not present /dev/null as a written file.
    """
    work = tmp_path / 'work'
    (work / 'app').mkdir(parents=True)
    (work / 'app' / 'out.txt').write_text('generated-by-gen\n', encoding='utf-8')
    history = [_record('cd app && python gen.py > out.txt 2>/dev/null', '')]
    evidence = _no_repo_evidence(work, history)
    assert 'generated-by-gen' in evidence, evidence
    assert not _says_missing(evidence, 'out.txt'), evidence
    assert not re.search(r'(?m)^=== /dev/null', evidence), evidence


def test_no_repository_tilde_write_is_not_reported_missing(tmp_path: Path, monkeypatch: Any) -> None:
    """`echo hi > ~/notes.txt` wrote $HOME/notes.txt on the client.

    Expected: the evidence never states that ~/notes.txt does not exist; it shows its content.
    """
    home = tmp_path / 'home'
    home.mkdir()
    (home / 'notes.txt').write_text('hi-from-home\n', encoding='utf-8')
    monkeypatch.setenv('HOME', str(home))
    work = tmp_path / 'work'
    work.mkdir()
    evidence = _no_repo_evidence(work, [_record('echo hi-from-home > ~/notes.txt', '')])
    assert not _says_missing(evidence, 'notes.txt'), evidence
    assert 'hi-from-home' in evidence, evidence


def test_no_repository_unrecognised_writer_still_lists_recent_files(tmp_path: Path) -> None:
    """`ffmpeg -i in.mp4 out.mp4` writes a file no write rule recognises.

    Expected: the judge does not read «no file write recorded»; the recently modified
    out.mp4 in the working directory is listed.
    """
    work = tmp_path / 'work'
    work.mkdir()
    (work / 'out.mp4').write_bytes(b'\x00\x00\x00\x18ftypmp42' + bytes(range(256)))
    evidence = _no_repo_evidence(work, [_record('ffmpeg -i in.mp4 out.mp4', 'done')])
    assert 'no file write recorded' not in evidence, evidence
    assert 'out.mp4' in evidence, evidence


# --- 5 (medio) NO_REPOSITORY memorised for the whole conversation -------------------------

def test_no_repository_is_measured_again_after_git_init(tmp_path: Path) -> None:
    """After `git init` the directory is a repository: the stored «not a git repository» is stale.

    Expected: delivery_diff() first returns the no-repository fact; after the worker runs
    `git init` and writes app.py it returns a diff naming app.py and no fact.
    """
    work = tmp_path / 'work'
    work.mkdir()
    with _client(work) as (bridge, _calls):
        diff, fact = delivery_diff()
        assert diff == '' and 'not a git repository' in fact, (diff, fact)
        _worker_command(bridge, "git init -q && printf 'x = 1\\n' > app.py")
        diff, fact = delivery_diff()
    assert fact == '', fact
    assert 'app.py' in diff, diff


# --- 6 (medio) «Label: value» requirements dropped as metadata ----------------------------

def test_label_value_requirements_are_kept() -> None:
    """List items whose label is a verb or whose value is a specification are requirements.

    Expected: all four stay in enumerated_requirements(); «OS: Ubuntu» stays out.
    """
    wanted = [
        'Rename: `foo()` to `bar()`',
        'Add: `--verbose` flag to the CLI',
        'Default timeout: 30 seconds instead of 10',
        'Return type: `list[str]` rather than tuple',
    ]
    request = 'Please change the tool.\n\n' + '\n'.join(f'- {item}' for item in wanted) + '\n- OS: Ubuntu\n'
    found = enumerated_requirements(request)
    for item in wanted:
        assert item in found, (item, found)
    assert 'OS: Ubuntu' not in found, found


# --- 7 (medio/minore) location scan cache shared between judge and Ciclope ----------------

def test_ciclope_reasons_are_scanned_after_a_judge_scan_of_the_same_tree(tmp_path: Path) -> None:
    """The judge scans with no reasons; Ciclope then reviews the same tree with a reason naming
    `compute_total`, an untouched function no command ran.

    Expected: Ciclope's location measurement carries a named_unmeasured fact for compute_total.
    """
    from kairos.extensions.daimones.core.ciclope.ciclope_guard import _measure_locations
    from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import judge_evidence

    repo = _repo(tmp_path / 'repo', {
        'src/engine.py': 'def compute_total(items):\n    return sum(items)\n',
        'src/other.py': 'VALUE = 1\n',
    })
    (repo / 'src' / 'other.py').write_text('VALUE = 2\n', encoding='utf-8')
    with _client(repo, 'Change VALUE in src/other.py to 2.') as (_bridge, _calls):
        diff, _fact = delivery_diff()
        judge_evidence('Change VALUE in src/other.py to 2.', diff, '', [], True)
        state: dict[str, Any] = {
            'storia_chiamate': [],
            'verdetti_ciclope': [{'reason': 'compute_total is never exercised by any recorded run'}],
        }
        proposal: dict[str, Any] = {'reason': 'completion'}
        _measure_locations(state, proposal)
    facts = [fact for measured in proposal.get('referenced_results', [])
             for fact in measured.get('location_facts', [])]
    assert any(f.get('kind') == 'named_unmeasured' and f.get('name') == 'compute_total' for f in facts), (
        proposal)


# --- 8 (minore) requirement checklist matches the file path ------------------------------

def _checklist_row(request: str, diff: str) -> str:
    from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import measured_facts

    facts = measured_facts(request, diff, [], [], True)
    return next(line for line in facts.splitlines() if line.startswith('R1:'))


def test_requirement_token_in_file_path_only_is_not_a_hit() -> None:
    """A changed line of src/frobnicate.py that does not contain `frobnicate` does not name it.

    Expected: the R1 checklist row lists no delivered line (ends with «none»).
    """
    diff = ('diff --git a/src/frobnicate.py b/src/frobnicate.py\n'
            '--- a/src/frobnicate.py\n+++ b/src/frobnicate.py\n'
            '@@ -1 +1 @@\n-LIMIT = 1\n+LIMIT = 2\n')
    row = _checklist_row('Fix the module.\n\n- Add a `frobnicate` option to the parser\n', diff)
    assert row.rstrip().endswith('none'), row


def test_requirement_token_with_call_parentheses_matches_its_definition() -> None:
    """`parse_widget()` in the request is the function the diff defines as `parse_widget(text)`.

    Expected: the R1 checklist row cites the added definition line src/widget.py:1.
    """
    diff = ('diff --git a/src/widget.py b/src/widget.py\n'
            '--- a/src/widget.py\n+++ b/src/widget.py\n'
            '@@ -0,0 +1,2 @@\n+def parse_widget(text):\n+    return text.split(",")\n')
    row = _checklist_row('Fix the module.\n\n- Add a `parse_widget()` function to the parser\n', diff)
    assert 'src/widget.py:1' in row, row


# --- 9 (minore) «removed by the patch» claims a run that never happened -------------------

def test_removed_check_fact_does_not_claim_an_unrecorded_run() -> None:
    """The test file was rewritten whole by a heredoc without test_gone; no run followed.

    Expected: test_gone is reported as removed, and the fact does not say a later complete
    run no longer collects it (no such run exists).
    """
    keep, gone, path = 'checks/test_w.py::test_keep', 'checks/test_w.py::test_gone', 'checks/test_w.py'
    history = [
        _record(f'python -m pytest -v {path}', _pytest_out((keep, 'PASSED'), (gone, 'PASSED'),
                                                           summary='2 passed in 0.01s')),
        _record("sed -i 's/VALUE = 1/VALUE = 2/' src/w.py", ''),
        _record(f"cat > {path} << 'EOF'\ndef test_keep():\n    assert True\nEOF", ''),
    ]
    fact = removed_check_fact(history, '')
    assert gone in fact, fact
    assert not re.search(r'(?i)run[^.]*no longer collects', fact), fact


# --- 10 (minore) collection error compared by file only -----------------------------------

def test_new_import_error_in_a_file_that_already_failed_to_collect_blocks() -> None:
    """On base the file failed to collect for a missing third-party module; with the patch it
    fails for a different error (the patch broke the source it imports).

    Expected: the run is not classified as only pre-existing red: completion is blocked.
    """
    path = 'checks/test_w.py'

    def collection(error: str) -> str:
        return (f'_____ ERROR collecting {path} _____\nImportError while importing test module\n'
                f'E   {error}\n=========================== 1 error in 0.02s ===========================\n')

    history = [
        _record(f'python -m pytest -v {path}', collection("ModuleNotFoundError: No module named 'thirdparty_gone'"), 2),
        _record("sed -i 's/def build/def biuld/' src/w.py", ''),
        _record(f'python -m pytest -v {path}', collection("ImportError: cannot import name 'build' from 'src.w'"), 2),
    ]
    blocked = '\n'.join((last_run_failure(history), weakened_evidence(history),
                         completion_failure(history, 'done')))
    assert blocked.strip(), 'a new import error must not pass as the pre-existing one'


# --- 11 (minore) source directories named test/testing treated as tests -------------------

_CLOSE_REQUEST = ('Add a tolerance helper.\n\n'
                  '```python\ndef assert_close(a, b, tol=1e-9):\n    ...\n```\n')


def test_declared_name_delivered_under_a_testing_source_package_is_not_absent(tmp_path: Path) -> None:
    """`mylib/testing/utils.py` is library source (like numpy/testing): defining the declared
    name there delivers it.

    Expected: declared_but_absent() returns [].
    """
    repo = _repo(tmp_path / 'repo', {'mylib/__init__.py': '', 'mylib/testing/utils.py': 'X = 1\n'})
    (repo / 'mylib' / 'testing' / 'utils.py').write_text(
        'X = 1\n\n\ndef assert_close(a, b, tol=1e-9):\n    return abs(a - b) <= tol\n', encoding='utf-8')
    assert _absent(repo, _CLOSE_REQUEST) == []


def test_removed_line_still_present_in_testing_source_package_is_reported(tmp_path: Path) -> None:
    """A substantive line the diff removes from src/core.py still exists in mylib/testing/utils.py
    (library source).

    Expected: the location scan reports removed_line_elsewhere pointing at mylib/testing/utils.py.
    """
    from kairos.extensions.daimones.core.ciclope.completion_locations import review_locations

    line = '    total = compute_platform_total(items)\n'
    repo = _repo(tmp_path / 'repo', {
        'src/core.py': 'def run(items):\n' + line + '    return total\n',
        'mylib/testing/utils.py': 'def helper(items):\n' + line + '    return total\n',
    })
    (repo / 'src' / 'core.py').write_text('def run(items):\n    return sum(items)\n', encoding='utf-8')
    with _client(repo) as (_bridge, _calls):
        facts = review_locations({'verdetti_ciclope': [], 'storia_chiamate': []})['location_facts']
    assert any(f.get('kind') == 'removed_line_elsewhere' and f.get('path') == 'mylib/testing/utils.py'
               for f in facts), facts


# --- 12 (nota) a node vanishing from the newest run without a rewrite of its file ---------

def test_vanished_untouched_node_is_still_a_regression() -> None:
    """test_gone passed on base; its file was never rewritten; the newest complete run lacks it.

    Expected: it is not excused as removed by the patch, and completion stays blocked.
    """
    keep, gone, path = 'checks/test_w.py::test_keep', 'checks/test_w.py::test_gone', 'checks/test_w.py'
    history = [
        _record(f'python -m pytest -v {path}', _pytest_out((keep, 'PASSED'), (gone, 'PASSED'),
                                                           summary='2 passed in 0.01s')),
        _record("sed -i 's/VALUE = 1/VALUE = 2/' src/w.py", ''),
        _record(f'python -m pytest -v {path}', _pytest_out((keep, 'PASSED'), summary='1 passed in 0.01s')),
    ]
    assert gone not in removed_checks(history)
    blob = '\n'.join((' '.join(regressions(history)), completion_failure(history, 'done')))
    assert gone in blob, blob
