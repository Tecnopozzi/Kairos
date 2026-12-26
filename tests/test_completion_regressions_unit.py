"""Blind completion checks for lot A: pre-existing reds, fewer review probes, removed tests.

State is built here. Engine functions run for real. The only stand-in is the client
shell, which executes in a temporary git repository.
"""
from __future__ import annotations

import json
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
    completion_notice,
    execution_record,
    last_run_failure,
    regression_fact,
    regressions,
    richiamo_riproduzione,
    weakened_evidence,
)

_NODE = 'checks/test_widget.py::test_payload'
_KEEP = 'checks/test_widget.py::test_keep'
_GONE = 'checks/test_widget.py::test_gone'
_TEST_FILE = 'checks/test_widget.py'
_SRC = 'src/widget.py'
_EDIT = "python -c \"open('src/widget.py','w').write('VALUE = 2\\n')\""
_REQUEST = 'Change the widget value and keep the existing checks honest.'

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


def _record(command: str, output: str, code: int = 0) -> dict[str, Any]:
    return execution_record('bash', {'command': command}, CommandOutput(output, code))


def _pytest_out(*rows: tuple[str, str], summary: str) -> str:
    body = '\n'.join(f'{node} {state}' for node, state in rows)
    return f'{body}\n=========================== {summary} ===========================\n'


def _red_node() -> str:
    return _pytest_out((_NODE, 'FAILED'), summary='1 failed in 0.01s')


def _green_node() -> str:
    return _pytest_out((_NODE, 'PASSED'), summary='1 passed in 0.01s')


def _missing_module() -> str:
    return (
        f'ERROR collecting {_TEST_FILE}\n'
        'ImportError while importing test module\n'
        "E   ModuleNotFoundError: No module named 'thirdparty_gone'\n"
        '=========================== 1 error in 0.02s ===========================\n'
    )


def _complete_pair() -> str:
    return _pytest_out((_KEEP, 'PASSED'), (_GONE, 'PASSED'), summary='2 passed in 0.01s')


def _complete_keep_only() -> str:
    return _pytest_out((_KEEP, 'PASSED'), summary='1 passed in 0.01s')


def _closed(history: list[dict[str, Any]], node: str = _NODE) -> None:
    """The node must not count as a last-run failure or as weakened evidence."""
    last = last_run_failure(history)
    weak = weakened_evidence(history)
    failure = completion_failure(history, 'The recorded checks are complete.')
    blob = '\n'.join((last, weak, failure))
    assert last == '', last
    assert weak == '', weak
    assert 'last run' not in blob
    assert 'weakened evidence' not in blob
    if node:
        assert node not in blob
    state: dict[str, Any] = {}
    assert completion_notice(history, 'done', state, failure=failure) == ''
    assert completion_notice(history, 'done', state, failure=failure) == ''


def _blocks(history: list[dict[str, Any]]) -> None:
    last = last_run_failure(history)
    weak = weakened_evidence(history)
    failure = completion_failure(history, 'The recorded checks are complete.')
    assert last or weak or failure, 'a patch-only red must still block completion'
    assert 'last run' in (last or failure) or 'weakened evidence' in (weak or failure)


def _git(repo: Path, *arguments: str) -> None:
    subprocess.check_call(['git', *arguments], cwd=repo, stdout=subprocess.DEVNULL)


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    repo = tmp_path / 'repo'
    repo.mkdir()
    _git(repo, 'init', '-q')
    _git(repo, 'config', 'user.email', 'blind@example.test')
    _git(repo, 'config', 'user.name', 'blind')
    for relative, text in files.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    _git(repo, 'add', '.')
    _git(repo, 'commit', '-qm', 'base')
    return repo


@contextmanager
def _client(repo: Path) -> Iterator[tuple[ClientBridge, list[str]]]:
    """Bind a client whose shell runs in ``repo`` and record every command."""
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
            ran = subprocess.run(
                [SH, '-c', command], cwd=repo, capture_output=True, text=True, timeout=30,
                env=client_env())
            output = (ran.stdout or '') + (ran.stderr or '')
            if ran.returncode:
                output += f'\n(exit {ran.returncode})\n'
            bridge.inbox.put(output)

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    token = BRIDGE.set(bridge)
    guardia_uscita.inizia(_REQUEST)
    try:
        yield bridge, calls
    finally:
        BRIDGE.reset(token)
        bridge.outbox.put(stop)
        thread.join(timeout=5)


def _review(state: dict[str, Any]) -> None:
    """One completion review: location measurement plus the diff probes the judge reads."""
    from kairos.core.router_engine import _completion_facts, _requirement_review
    from kairos.extensions.daimones.core.ciclope.ciclope_guard import _measure_locations

    proposal: dict[str, Any] = {'reason': 'completion'}
    _measure_locations(state, proposal)
    _completion_facts()
    _requirement_review(_REQUEST)


def _kinds(command: str) -> list[str]:
    # One client command carries the scan and the diffs of a judgment.
    if 'kairos-locations' in command or 'completion-location-facts' in command:
        return ['location'] + ['diff'] * ('git diff HEAD' in command)
    if 'git restore' in command or ('git stash' in command and 'kairos-baseline' in command):
        return ['restore']
    if 'git diff' in command:
        return ['diff']
    return []


def _probe_kinds(commands: list[str]) -> list[str]:
    return [kind for command in commands for kind in _kinds(command)]


def _judge_text(history: list[dict[str, Any]]) -> str:
    from kairos.core.router_engine import _completion_facts

    listed = ' '.join(regressions(history))
    return '\n'.join(filter(None, (listed, regression_fact(history), _completion_facts())))


# --- (1) a node red on the patch and red on the untouched base ---------------------


def test_history_red_on_base_and_patch_does_not_block_done() -> None:
    history = [
        _record(f'python -m pytest -v {_TEST_FILE}', _red_node(), 1),
        _record(_EDIT, ''),
        _record(f'python -m pytest -v {_TEST_FILE}', _red_node(), 1),
    ]
    _closed(history)


def test_stashed_base_rerun_red_closes_the_objection() -> None:
    history = [
        _record(_EDIT, ''),
        _record(f'python -m pytest -v {_TEST_FILE}', _red_node(), 1),
        _record(
            f'git stash && python -m pytest -v {_TEST_FILE}; git stash pop',
            _red_node(), 1),
    ]
    _closed(history)
    again = completion_failure(history, 'done')
    assert again == ''
    assert _NODE not in again


def test_missing_module_red_on_base_and_patch_does_not_block_done() -> None:
    history = [
        _record(f'python -m pytest -v {_TEST_FILE}', _missing_module(), 2),
        _record(_EDIT, ''),
        _record(f'python -m pytest -v {_TEST_FILE}', _missing_module(), 2),
    ]
    _closed(history, node=_TEST_FILE)


def test_never_run_on_base_may_ask_once_then_closes_after_red_baseline() -> None:
    history = [
        _record(_EDIT, ''),
        _record(f'python -m pytest -v {_TEST_FILE}', _red_node(), 1),
    ]
    asked = '\n'.join((
        last_run_failure(history),
        weakened_evidence(history),
        completion_failure(history, 'done'),
    ))
    # Asking once to measure the untouched base is allowed; treating it as already closed is not.
    assert asked.strip(), 'a node never run on the base must still be an open check'
    history.extend([
        _record('git stash', ''),
        _record(f'python -m pytest -v {_TEST_FILE}', _red_node(), 1),
        _record('git stash pop', ''),
    ])
    _closed(history)


def test_engine_base_run_red_closes_last_run_and_weakened_evidence(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {
        _SRC: 'VALUE = 1\n',
        _TEST_FILE: 'import thirdparty_gone\n\ndef test_payload():\n    assert True\n',
    })
    (repo / _SRC).write_text('VALUE = 2\n', encoding='utf-8')
    ran = subprocess.run(
        f'python -m pytest -v {_TEST_FILE}',
        shell=True, cwd=repo, capture_output=True, text=True, timeout=30)
    red = (ran.stdout or '') + (ran.stderr or '')
    history = [
        _record(_EDIT, ''),
        _record(f'python -m pytest -v {_TEST_FILE}', red, ran.returncode or 1),
    ]
    with _client(repo) as (bridge, calls):
        bridge.completion_state['completion_history'] = history
        bridge.completion_state['completion_has_edit'] = True
        asked = False
        for _ in range(4):
            gap = richiamo_riproduzione(bridge.completion_state)
            text = gap or ''
            if 'original' in text.lower() or 'stash' in text.lower() or 'base' in text.lower():
                asked = True
            if any('kairos-baseline' in command for command in calls):
                asked = True
            if not last_run_failure(history) and not weakened_evidence(history):
                break
        assert asked or calls, 'the engine never measured or asked for the untouched base'
        _closed(history, node=_TEST_FILE)
        later = richiamo_riproduzione(bridge.completion_state) or ''
        assert 'last run' not in later
        assert 'weakened evidence' not in later


def test_red_with_patch_and_green_on_base_still_blocks() -> None:
    history = [
        _record(f'python -m pytest -v {_TEST_FILE}', _green_node(), 0),
        _record(_EDIT, ''),
        _record(f'python -m pytest -v {_TEST_FILE}', _red_node(), 1),
    ]
    _blocks(history)


def test_stashed_base_green_and_patch_red_still_blocks() -> None:
    history = [
        _record(_EDIT, ''),
        _record(f'python -m pytest -v {_TEST_FILE}', _red_node(), 1),
        _record(
            f'git stash && python -m pytest -v {_TEST_FILE}; git stash pop',
            _green_node(), 0),
    ]
    _blocks(history)


# --- (2) identical working-tree diff does not repeat review probes -----------------


def test_second_review_identical_diff_issues_no_new_location_or_diff_restore_probes(
        tmp_path: Path) -> None:
    repo = _repo(tmp_path, {_SRC: 'VALUE = 1\n', _TEST_FILE: 'def test_keep():\n    assert True\n'})
    (repo / _SRC).write_text('VALUE = 2\n', encoding='utf-8')
    with _client(repo) as (_bridge, calls):
        state: dict[str, Any] = {'storia_chiamate': []}
        _review(state)
        first = list(calls)
        assert 'location' in _probe_kinds(first)
        assert 'diff' in _probe_kinds(first)
        mark = len(calls)
        _review(state)
        repeated = _probe_kinds(calls[mark:])
        assert repeated == [], repeated


def test_one_byte_change_repeats_location_and_diff_restore_probes(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {_SRC: 'VALUE = 1\n', _TEST_FILE: 'def test_keep():\n    assert True\n'})
    (repo / _SRC).write_text('VALUE = 2\n', encoding='utf-8')
    with _client(repo) as (bridge, calls):
        state: dict[str, Any] = {'storia_chiamate': []}
        _review(state)
        _review(state)
        mark = len(calls)
        # The tree changes through a client command, as in a real run (lot A, second round);
        # the earlier edit to VALUE = 2 was written directly, so the first-edit gate is already passed.
        bridge.completion_state['first_edit_passed'] = True
        bridge.call('bash', {'command': "python -c \"open('src/widget.py','w').write('VALUE = 3\\n')\""})
        _review(state)
        kinds = _probe_kinds(calls[mark:])
        assert 'location' in kinds, kinds
        assert 'diff' in kinds, kinds


# --- (3) a node present in the last complete run and absent in the newest ----------


def test_removed_test_is_described_as_removed_by_the_patch(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {
        _SRC: 'VALUE = 1\n',
        _TEST_FILE: 'def test_keep():\n    assert True\n\ndef test_gone():\n    assert True\n',
    })
    (repo / _SRC).write_text('VALUE = 2\n', encoding='utf-8')
    (repo / _TEST_FILE).write_text('def test_keep():\n    assert True\n', encoding='utf-8')
    history = [
        _record(f'python -m pytest -v {_TEST_FILE}', _complete_pair(), 0),
        _record(_EDIT, ''),
        _record(
            "python -c \"open('checks/test_widget.py','w').write("
            "'def test_keep():\\n    assert True\\n')\"",
            ''),
        _record(f'python -m pytest -v {_TEST_FILE}', _complete_keep_only(), 0),
    ]
    with _client(repo) as (bridge, _calls):
        from kairos.core import guardia_uscita

        bridge.completion_state['completion_history'] = history
        guardia_uscita.stato_estensioni()['completion_history'] = history
        text = _judge_text(history)
    assert _GONE in text, text
    lowered = text.lower()
    assert 'removed' in lowered and 'patch' in lowered, text
    assert 'def test_gone' in text, text
    assert 'fails with the patch' not in text


@pytest.mark.skip(reason='beyond lot A scope: new block, not requested')
def test_absent_untouched_node_is_still_reported_as_a_regression(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {
        _SRC: 'VALUE = 1\n',
        _TEST_FILE: 'def test_keep():\n    assert True\n\ndef test_gone():\n    assert True\n',
    })
    (repo / _SRC).write_text('VALUE = 2\n', encoding='utf-8')
    history = [
        _record(f'python -m pytest -v {_TEST_FILE}', _complete_pair(), 0),
        _record(_EDIT, ''),
        _record(f'python -m pytest -v {_TEST_FILE}', _complete_keep_only(), 0),
    ]
    with _client(repo) as (bridge, _calls):
        from kairos.core import guardia_uscita

        bridge.completion_state['completion_history'] = history
        guardia_uscita.stato_estensioni()['completion_history'] = history
        text = _judge_text(history)
        listed = regressions(history)
    blob = text + '\n' + ' '.join(listed)
    assert _GONE in blob, blob
    assert 'removed by the patch' not in blob.lower()
    failure = completion_failure(history, 'done')
    assert failure, 'an untouched node that vanished from the newest run must still block'
