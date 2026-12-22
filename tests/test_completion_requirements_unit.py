"""Blind completion checks for lot B: request requirements, declared names, no-git delivery, judge facts.

State is built here. Engine functions run for real. The only stand-in is the client
shell, which executes in a temporary folder. No model is called.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from client_shell import PYTHON, SH, client_env, python_word
from kairos.core.client_tools import BRIDGE, ClientBridge
from kairos.core.verifica_completamento import (
    DELIVERY_DIFF_PROBE,
    CommandOutput,
    enumerated_requirements,
    execution_record,
    requirement_review,
    stated_requirements,
)
from kairos.extensions.daimones.core.ciclope.ciclope_guard import (
    declared_but_absent,
    declared_identifiers,
)
from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import recorded_facts, request_shells

_SRC = 'src/widget.py'
_TEST_FILE = 'tests/test_widget.py'
_DECLARED = 'parse_widget'
_HELPER_LINE = 'return helper_line_used_in_two_places()'
_WRITE_MARK = 'WIDGET_TOKEN_VALUE = 42'
_AFTER_WRITE = 'after-write-check-ok'
_REQUEST = (
    'Change the widget helper.\n'
    '- Update build_body() to accept a timeout\n'
    '- Fix parse_widget() so it rejects empty input\n'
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

_LOGIC_FILES = (
    'kairos/core/verifica_completamento.py',
    'kairos/core/router_engine.py',
    'kairos/core/client_tools.py',
    'kairos/extensions/daimones/core/ciclope/ciclope.py',
    'kairos/extensions/daimones/core/ciclope/ciclope_guard.py',
    'kairos/extensions/daimones/core/ciclope/completion_locations.py',
    'kairos/extensions/daimones/core/ciclope/prompts_it.py',
    'kairos/extensions/daimones/core/ciclope/source_recovery.py',
    'kairos/extensions/daimones/core/ciclope/tetto.py',
    'kairos/extensions/daimones/core/demiurgo/demiurgo_giudice.py',
)

_NEEDED_BINARIES = (
    'sh', 'bash', 'dash', 'python3', 'python', 'head', 'grep', 'egrep', 'fgrep',
    'xargs', 'cat', 'ls', 'wc', 'printf', 'echo', 'env', 'uname', 'mkdir', 'rm',
    'sed', 'cut', 'tr', 'sort', 'uniq', 'chmod', 'cp', 'mv', 'touch', 'dirname',
    'basename', 'true', 'false', 'test', '[',
)


def _record(command: str, output: str, code: int = 0) -> dict[str, Any]:
    return execution_record('bash', {'command': command}, CommandOutput(output, code))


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


def _plain_folder(tmp_path: Path, files: dict[str, str]) -> Path:
    folder = tmp_path / 'plain'
    folder.mkdir()
    for relative, text in files.items():
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return folder


def _path_without_git(tmp_path: Path) -> str:
    """Copy the binaries the client still needs; leave git out of PATH."""
    if os.name == 'nt':
        return _windows_path_without_git()
    bindir = tmp_path / 'bin-no-git'
    bindir.mkdir()
    for name in _NEEDED_BINARIES:
        source = shutil.which(name)
        if not source:
            continue
        target = bindir / Path(source).name
        if target.exists():
            continue
        shutil.copy2(os.path.realpath(source), target)
        target.chmod(target.stat().st_mode | stat.S_IEXEC)
    git_name = 'git.exe' if os.name == 'nt' else 'git'
    assert not (bindir / git_name).exists()
    assert shutil.which('git', path=str(bindir)) is None
    return str(bindir)


def _windows_path_without_git() -> str:
    """Git for Windows' usr/bin holds sh and coreutils but not git; MSYS binaries need their DLLs."""
    folders = [os.path.dirname(SH or ''), os.path.dirname(sys.executable)]
    path = os.pathsep.join(folder for folder in folders if folder)
    if not SH or shutil.which('git', path=path):
        pytest.skip('no POSIX sh directory without git on this Windows host')
    return path


@contextmanager
def _client(folder: Path, request: str, *, env: dict[str, str] | None = None
            ) -> Iterator[tuple[ClientBridge, list[str]]]:
    """Bind a client whose shell runs in ``folder`` and record every command."""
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
                [SH, '-c', command], cwd=folder, capture_output=True, text=True,
                timeout=30, env=client_env(env))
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


def _worker(bridge: ClientBridge, command: str) -> str:
    return bridge.call('bash', {'command': command})


def _sync_history(bridge: ClientBridge) -> list[dict[str, Any]]:
    from kairos.core import guardia_uscita

    history = list(bridge.completion_state.get('completion_history', []))
    guardia_uscita.stato_estensioni()['completion_history'] = history
    return history


def _review(state: dict[str, Any], request: str) -> None:
    """One completion review: location measurement plus the diff probes the judge reads."""
    from kairos.core.router_engine import _completion_facts, _requirement_review
    from kairos.extensions.daimones.core.ciclope.ciclope_guard import _measure_locations

    proposal: dict[str, Any] = {'reason': 'completion'}
    _measure_locations(state, proposal)
    from kairos.core import guardia_uscita

    guardia_uscita.stato_estensioni()['completion_review'] = proposal
    _completion_facts()
    _requirement_review(request)


def _is_diff_probe(command: str) -> bool:
    return (
        'git diff' in command
        or 'git rev-parse' in command
        or 'ls-files --others' in command
        or DELIVERY_DIFF_PROBE[:40] in command
    )


def _delivery_text() -> str:
    from kairos.core import client_tools, guardia_uscita

    probed = client_tools.cached_diff_probe(DELIVERY_DIFF_PROBE)
    stored = guardia_uscita.stato_estensioni().get('delivery_diff')
    return '\n'.join(str(part) for part in (probed, stored) if part)


def _review_location_facts() -> list[dict[str, Any]]:
    from kairos.core import guardia_uscita

    proposal = guardia_uscita.stato_estensioni().get('completion_review') or {}
    found: list[dict[str, Any]] = list(proposal.get('location_facts') or [])
    for item in proposal.get('referenced_results') or []:
        if isinstance(item, dict):
            found.extend(item.get('location_facts') or [])
    return found


def _judge_packet(request: str, history: list[dict[str, Any]]) -> str:
    """Assemble the evidence the short completion judge is given, without calling a model."""
    from kairos.core import guardia_uscita
    from kairos.core.router_engine import _completion_facts, _requirement_review

    turn = guardia_uscita.stato_estensioni()
    from kairos.core.verifica_completamento import delivery_diff
    from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import judge_evidence

    diff = str(turn.get('delivery_diff') or _delivery_text())
    facts = recorded_facts(history, diff, str(turn.get('completion_test_diff') or ''))
    # As the engine does: without a repository the evidence is judge_evidence's first output.
    clean_diff, no_repository = delivery_diff()
    evidence, measured = judge_evidence(request, clean_diff, no_repository, history, False)
    facts += '\n' + measured if measured else ''
    shells = request_shells(request, evidence, facts, '')
    review = _requirement_review(request) + _completion_facts()
    proposal = turn.get('completion_review') or {}
    return '\n'.join((
        diff,
        evidence,
        facts,
        review,
        json.dumps(shells, ensure_ascii=False),
        json.dumps(proposal, ensure_ascii=False, default=str),
        requirement_review(request, history, diff),
    ))


def _judge_facts(history: list[dict[str, Any]], diff: str, request: str = _REQUEST) -> str:
    """The facts the short judge reads: recorded_facts plus the measured facts of judge_evidence."""
    from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import judge_evidence

    measured = judge_evidence(request, diff, '', history, False)[1]
    return recorded_facts(history, diff, '') + ('\n' + measured if measured else '')


def _absent(request: str, repo: Path, *, outputs: str = '') -> list[str]:
    with _client(repo, request) as (_bridge, _calls):
        state: dict[str, Any] = {
            'ciclope_written_text': '',
            'ciclope_outputs_text': outputs,
            'storia_chiamate': [],
        }
        return declared_but_absent(state)


def _requirement_blob(request: str) -> str:
    return '\n'.join((
        '\n'.join(enumerated_requirements(request)),
        '\n'.join(stated_requirements(request)),
        requirement_review(request, [], ''),
    ))


# --- (1) requirements come only from the user's own request text -----------------


def test_client_instruction_list_items_are_not_requirements() -> None:
    request = (
        '<client_instructions>\n'
        '- Always include the version string in the report\n'
        '- Run the full test suite before finishing\n'
        '1. Do not modify existing tests\n'
        '</client_instructions>\n'
        '- Fix parse_widget() so it rejects empty input\n'
    )
    blob = _requirement_blob(request)
    items = enumerated_requirements(request)
    assert 'Fix parse_widget() so it rejects empty input' in items
    assert 'Always include the version string in the report' not in blob
    assert 'Run the full test suite before finishing' not in blob
    assert 'Do not modify existing tests' not in blob


def test_metadata_label_value_lines_are_not_requirements() -> None:
    request = (
        '- OS: Ubuntu 22.04\n'
        '- Python version: 3.11\n'
        'OS: Ubuntu 22.04\n'
        'Python version: 3.11\n'
        '- Fix parse_widget() so it rejects empty input\n'
    )
    items = enumerated_requirements(request)
    assert 'Fix parse_widget() so it rejects empty input' in items
    assert 'OS: Ubuntu 22.04' not in items
    assert 'Python version: 3.11' not in items
    assert not any(item.startswith('OS:') or item.startswith('Python version:') for item in items)
    stated = '\n'.join(stated_requirements(request))
    assert 'OS: Ubuntu 22.04' not in stated
    assert 'Python version: 3.11' not in stated


def test_include_output_already_in_following_fence_is_not_a_requirement() -> None:
    request = (
        '- Include the output of python --version\n'
        '```\n'
        'Python 3.11.2\n'
        '```\n'
        '- Paste the version string\n'
        '```\n'
        '1.2.3\n'
        '```\n'
        '- Attach the interpreter version\n'
        '```\n'
        'Python 3.11.2\n'
        '```\n'
        '- Fix parse_widget() so it rejects empty input\n'
    )
    items = enumerated_requirements(request)
    blob = _requirement_blob(request)
    assert 'Fix parse_widget() so it rejects empty input' in items
    assert 'Include the output of python --version' not in items
    assert 'Paste the version string' not in items
    assert 'Attach the interpreter version' not in items
    assert 'Include the output of python --version' not in blob


def test_imperative_item_followed_by_code_example_stays_a_requirement() -> None:
    request = (
        '- Update build_body() to accept a timeout\n'
        '```python\n'
        'def build_body(timeout=30):\n'
        '    return timeout\n'
        '```\n'
        '- Fix parse_widget() so it rejects empty input\n'
    )
    items = enumerated_requirements(request)
    assert 'Update build_body() to accept a timeout' in items
    assert 'Fix parse_widget() so it rejects empty input' in items


def test_ordinary_numbered_and_bulleted_asks_stay_requirements() -> None:
    request = (
        '1. Update build_body() to accept a timeout\n'
        '2. Add a unit test for empty input\n'
        '- Fix parse_widget() so it rejects empty input\n'
        '* Document the new timeout argument\n'
    )
    items = enumerated_requirements(request)
    assert 'Update build_body() to accept a timeout' in items
    assert 'Add a unit test for empty input' in items
    assert 'Fix parse_widget() so it rejects empty input' in items
    assert 'Document the new timeout argument' in items


def test_stated_obligation_inside_client_instructions_is_not_a_requirement() -> None:
    request = (
        '<client_instructions>\n'
        'The worker must always run the tests before delivery.\n'
        '</client_instructions>\n'
        'The parser must reject empty input.\n'
    )
    stated = stated_requirements(request)
    blob = '\n'.join(stated)
    assert any('parser must reject empty input' in sentence for sentence in stated)
    assert 'worker must always run the tests' not in blob
    assert '<client_instructions>' not in blob


# --- (2) declared but absent -----------------------------------------------------


def test_prose_file_name_does_not_declare_interface_named_foo() -> None:
    request = 'Please run foo.py and also ./foo.py on the sample input.'
    names = declared_identifiers(request)
    assert 'foo' not in names
    assert 'foo.py' not in names


def test_untracked_top_level_reproduction_script_does_not_deliver_declared_function(
        tmp_path: Path) -> None:
    repo = _repo(tmp_path, {_SRC: 'VALUE = 1\n'})
    (repo / 'reproduce.py').write_text(
        f'def {_DECLARED}():\n    return 1\n', encoding='utf-8')
    request = f'# Interface\nName: {_DECLARED}\n'
    assert _DECLARED in declared_identifiers(request)
    assert _DECLARED in _absent(request, repo)


def test_function_only_in_test_file_does_not_count_as_delivered(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {
        _SRC: 'VALUE = 1\n',
        _TEST_FILE: 'def test_keep():\n    assert True\n',
    })
    (repo / _TEST_FILE).write_text(
        f'def test_keep():\n    assert True\n\ndef {_DECLARED}():\n    return 1\n',
        encoding='utf-8')
    request = f'# Interface\nName: {_DECLARED}\n'
    assert _DECLARED in _absent(request, repo)


def test_declared_function_in_tracked_source_counts_as_present(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {_SRC: 'VALUE = 1\n'})
    (repo / _SRC).write_text(
        f'VALUE = 1\n\ndef {_DECLARED}():\n    return 1\n', encoding='utf-8')
    request = f'# Interface\nName: {_DECLARED}\n'
    assert _DECLARED not in _absent(request, repo)


def test_declared_function_never_defined_is_reported_absent(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {_SRC: 'VALUE = 1\n'})
    (repo / _SRC).write_text('VALUE = 2\n', encoding='utf-8')
    request = f'# Interface\nName: {_DECLARED}\n'
    assert _DECLARED in _absent(request, repo)


def test_cat_output_of_original_file_does_not_make_declared_name_present(
        tmp_path: Path) -> None:
    original = f'def {_DECLARED}():\n    return 0\nVALUE = 1\n'
    repo = _repo(tmp_path, {_SRC: original})
    (repo / _SRC).write_text('VALUE = 2\n', encoding='utf-8')
    request = f'# Interface\nName: {_DECLARED}\n'
    assert _DECLARED in _absent(request, repo, outputs=original)


# --- (3) end of task without git -------------------------------------------------


def _assert_explicit_no_git_fact(text: str, *, missing_binary: bool) -> None:
    lowered = text.lower()
    assert text.strip(), 'the delivery diff probe must not return empty output'
    stripped = text.strip()
    assert stripped not in {'(exit 127)', '(exit 128)', 'exit 127', 'exit 128'}
    assert not (stripped.startswith('(exit ') and len(stripped) < 16)
    if missing_binary:
        assert 'git' in lowered
        assert any(word in lowered for word in (
            'not installed', 'not found', 'missing', 'unavailable', 'no git',
            'without git', 'is not available'))
    else:
        assert any(word in lowered for word in (
            'not a git', 'not a repository', 'no git repository',
            'not a git repository', 'outside a git'))


def _exercise_no_git(folder: Path, request: str, env: dict[str, str] | None,
                     *, missing_binary: bool) -> None:
    with _client(folder, request, env=env) as (bridge, calls):
        python = python_word((env or os.environ).get('PATH'))
        _worker(bridge, f"{python} -c \"open('{_SRC}','w').write('{_WRITE_MARK}\\n')\"")
        _worker(bridge, f'echo {_AFTER_WRITE}')
        history = _sync_history(bridge)
        state: dict[str, Any] = {'storia_chiamate': []}
        _review(state, request)
        first = _delivery_text()
        _assert_explicit_no_git_fact(first, missing_binary=missing_binary)
        again = _delivery_text()
        assert again == first
        mark = len(calls)
        _review(state, request)
        repeated = [command for command in calls[mark:] if _is_diff_probe(command)]
        assert repeated == [], repeated
        packet = _judge_packet(request, history)
        _assert_explicit_no_git_fact(packet, missing_binary=missing_binary)
        assert _WRITE_MARK in packet, packet
        assert _AFTER_WRITE in packet, packet
        lowered = packet.lower()
        assert 'unverifiable' not in lowered
        assert 'cannot be verified' not in lowered
        assert 'unverified just because' not in lowered


def _writes_land(monkeypatch: Any) -> None:
    """The first-edit red-run guard is a separate policy: here the write must reach the file."""
    from kairos import config

    monkeypatch.setattr(config, 'CLIENT_RED_CHECK_FIRST', False)


def test_missing_git_probe_is_explicit_and_not_repeated(tmp_path: Path, monkeypatch: Any) -> None:
    _writes_land(monkeypatch)
    folder = _repo(tmp_path, {_SRC: 'VALUE = 1\n'})
    path = _path_without_git(tmp_path)
    env = {**os.environ, 'PATH': path}
    _exercise_no_git(folder, _REQUEST, env, missing_binary=True)


def test_non_repository_probe_is_explicit_and_not_repeated(tmp_path: Path, monkeypatch: Any) -> None:
    _writes_land(monkeypatch)
    folder = _plain_folder(tmp_path, {_SRC: 'VALUE = 1\n'})
    _exercise_no_git(folder, _REQUEST, None, missing_binary=False)


# --- (4) short completion judge recorded facts -----------------------------------


def test_recorded_facts_include_nontrivial_removed_line_elsewhere(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {
        _SRC: f'VALUE = 1\ndef keep():\n    {_HELPER_LINE}\n',
        'src/other.py': f'def other():\n    {_HELPER_LINE}\n',
        _TEST_FILE: 'def test_keep():\n    assert True\n',
    })
    (repo / _SRC).write_text('VALUE = 1\ndef keep():\n    return 0\n', encoding='utf-8')
    with _client(repo, _REQUEST) as (bridge, _calls):
        _worker(bridge, f"{PYTHON} -c \"open('{_SRC}','w').write('VALUE = 1\\ndef keep():\\n    return 0\\n')\"")
        history = _sync_history(bridge)
        state: dict[str, Any] = {'storia_chiamate': []}
        _review(state, _REQUEST)
        diff = subprocess.check_output(
            ['git', 'diff', 'HEAD', '--no-ext-diff', '-U0'], cwd=repo, text=True)
        facts = _judge_facts(history, diff)
        measured = _review_location_facts()
    surviving = [
        fact for fact in measured
        if fact.get('kind') == 'removed_line_elsewhere' and fact.get('path') == 'src/other.py'
    ]
    assert surviving, measured
    lowered = facts.lower()
    assert 'src/other.py' in facts
    assert (
        'removed_line_elsewhere' in facts
        or 'still exists' in lowered
        or 'elsewhere' in lowered
        or 'removed line' in lowered
    )


def test_removed_import_tiny_or_test_line_is_not_a_location_fact(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {
        _SRC: 'import collections\nx = 1\nVALUE = 1\n',
        'src/other.py': 'import collections\nx = 1\nVALUE = 1\n',
        _TEST_FILE: f'def test_keep():\n    {_HELPER_LINE}\n',
        'src/kept.py': f'def kept():\n    {_HELPER_LINE}\n',
    })
    (repo / _SRC).write_text('VALUE = 1\n', encoding='utf-8')
    (repo / _TEST_FILE).write_text('def test_keep():\n    assert True\n', encoding='utf-8')
    with _client(repo, _REQUEST) as (bridge, _calls):
        history = _sync_history(bridge)
        state: dict[str, Any] = {'storia_chiamate': []}
        _review(state, _REQUEST)
        diff = subprocess.check_output(
            ['git', 'diff', 'HEAD', '--no-ext-diff', '-U0'], cwd=repo, text=True)
        facts = recorded_facts(history, diff, '')
        measured = _review_location_facts()
    noisy = []
    for fact in measured:
        if fact.get('kind') != 'removed_line_elsewhere':
            continue
        origin = str(fact.get('removed_from', ''))
        path = str(fact.get('path', ''))
        if origin.startswith('tests/') or path.startswith('tests/'):
            noisy.append(fact)
    assert noisy == [], noisy
    assert 'import collections' not in facts
    assert 'tests/test_widget.py' not in facts or 'removed_line_elsewhere' not in facts
    # Import lines and tiny assignments are not location facts for the judge.
    assert 'import collections' not in json.dumps(measured)
    tiny = [
        fact for fact in measured
        if fact.get('kind') == 'removed_line_elsewhere'
        and fact.get('removed_from') == _SRC
        and fact.get('path') == 'src/other.py'
    ]
    # The only shared source lines here are an import and `x = 1`; neither is non-trivial.
    assert tiny == [], tiny


def test_recorded_facts_list_each_requirement_with_delivered_token_lines(
        tmp_path: Path) -> None:
    repo = _repo(tmp_path, {_SRC: 'def build_body():\n    return 1\n\ndef parse_widget(text):\n    return text\n'})
    delivered = (
        'def build_body(timeout=30):\n    return timeout\n\n'
        'def parse_widget(text):\n    if not text:\n        raise ValueError\n    return text\n'
    )
    (repo / _SRC).write_text(delivered, encoding='utf-8')
    with _client(repo, _REQUEST) as (bridge, _calls):
        _worker(
            bridge,
            f"{PYTHON} -c \"open('src/widget.py','w').write("
            "'def build_body(timeout=30):\\n    return timeout\\n\\n"
            "def parse_widget(text):\\n    if not text:\\n        raise ValueError\\n    return text\\n')\"")
        history = _sync_history(bridge)
        state: dict[str, Any] = {'storia_chiamate': []}
        _review(state, _REQUEST)
        diff = str(__import__('kairos.core.guardia_uscita', fromlist=['stato_estensioni'])
                   .stato_estensioni().get('delivery_diff') or '')
        if not diff:
            diff = subprocess.check_output(
                ['git', 'diff', 'HEAD', '--no-ext-diff', '-U0'], cwd=repo, text=True)
        facts = _judge_facts(history, diff)
    # The short judge's recorded facts list each requirement on its own line,
    # together with the delivered lines that name its code tokens.
    assert 'Update build_body() to accept a timeout' in facts
    assert 'Fix parse_widget() so it rejects empty input' in facts
    lines = facts.splitlines()
    build_index = next(i for i, line in enumerate(lines)
                       if 'Update build_body() to accept a timeout' in line)
    parse_index = next(i for i, line in enumerate(lines)
                       if 'Fix parse_widget() so it rejects empty input' in line)
    assert build_index != parse_index
    build_window = '\n'.join(lines[build_index:build_index + 6])
    parse_window = '\n'.join(lines[parse_index:parse_index + 6])
    assert 'build_body' in build_window
    assert 'timeout' in build_window
    assert 'parse_widget' in parse_window


def test_recorded_facts_say_no_run_failed_on_original_when_true() -> None:
    history = [
        _record("python3 -c \"open('src/widget.py','w').write('VALUE = 2\\n')\"", ''),
        _record('python3 -m pytest -v tests/test_widget.py',
                'tests/test_widget.py::test_keep PASSED\n'
                '=========================== 1 passed in 0.01s ===========================\n',
                0),
    ]
    facts = _judge_facts(history, 'diff --git a/src/widget.py b/src/widget.py\n+++ b/src/widget.py\n')
    lowered = facts.lower()
    assert 'no recorded run failed on the original' in lowered or (
        'no recorded run' in lowered and 'original' in lowered and 'fail' in lowered)


def test_recorded_facts_omit_no_failure_sentence_when_original_run_failed() -> None:
    history = [
        _record('python3 -m pytest -v tests/test_widget.py',
                'tests/test_widget.py::test_keep FAILED\n'
                '=========================== 1 failed in 0.01s ===========================\n',
                1),
        _record("python3 -c \"open('src/widget.py','w').write('VALUE = 2\\n')\"", ''),
        _record('python3 -m pytest -v tests/test_widget.py',
                'tests/test_widget.py::test_keep PASSED\n'
                '=========================== 1 passed in 0.01s ===========================\n',
                0),
    ]
    facts = recorded_facts(history, 'diff --git a/src/widget.py b/src/widget.py\n+++ b/src/widget.py\n', '')
    assert 'no recorded run failed on the original' not in facts.lower()


# --- (5) generic logic -----------------------------------------------------------


def test_completion_logic_has_no_benchmark_task_strings() -> None:
    import re

    root = Path(__file__).resolve().parents[1]
    banned = re.compile(
        r'swe-?bench|[a-z0-9_.-]+__[a-z0-9_.-]+-\d+',
        re.IGNORECASE)
    hits: list[str] = []
    for relative in _LOGIC_FILES:
        text = (root / relative).read_text(encoding='utf-8')
        for match in banned.finditer(text):
            hits.append(f'{relative}: {match.group(0)}')
    assert hits == [], hits
