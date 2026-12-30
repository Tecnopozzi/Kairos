"""A DONE of the judge holds while the delivered diff is the same; a new red repository test reopens it."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Callable

import pytest

from client_shell import PYTHON, SH, client_env, run_sh
from kairos import config
from kairos.core import client_tools, daimon, guardia_uscita, router_engine
from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.dedalo import dedalo  # noqa: F401
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

TOOL = {'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}
DONE = 'OUTCOME: DONE\nSIGNAL: Every case is covered.\nHYPOTHESIS: none\nDEDALO_TASK: none'
NOT_DONE = 'OUTCOME: NOT DONE\nSIGNAL: A case is missing.\nHYPOTHESIS: none\nDEDALO_TASK: Handle None as well.'
SUITE = f'{PYTHON} -m pytest -o addopts="" -q -p no:cacheprovider test_app.py'
FIX = "printf 'def sign(value):\\n    if value < 0:\\n        return -1\\n    return 1\\n' > app.py"


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if SH is None or shutil.which('git') is None:
        pytest.skip('requires a POSIX client shell and git (Git Bash on Windows)')
    for key, value in {'DEDALO_SANDBOX': False, 'TEMPO_TURNO_S': 0.0, 'OPENAI_CLIENT_STEP_LIMIT': 0,
                       'DEDALO_RESTART_CAP': 4, 'DEDALO_PRIMA_STESURA': False, 'DEDALO_FRESCO_PRIMA': False,
                       'DEMIURGO_CORREGGE_DEDALO': True, 'DEMIURGO_SCRIVE_PROMPT': False,
                       'CLIENT_RED_CHECK_FIRST': False}.items():
        monkeypatch.setattr(config, key, value)
    root = tmp_path / 'repo'
    root.mkdir()
    (root / 'app.py').write_text('def sign(value):\n    return 1\n', encoding='utf-8')
    (root / '.gitignore').write_text('*.flag\n__pycache__/\n', encoding='utf-8')
    (root / 'test_app.py').write_text(
        'import os\nfrom app import sign\n'
        'def test_negative():\n    assert sign(-2) == -1\n'
        'def test_service():\n    assert not os.path.exists("down.flag")\n', encoding='utf-8')
    for args in (['init', '-q'], ['add', '.'],
                 ['-c', 'user.name=Test', '-c', 'user.email=test@example.test', 'commit', '-qm', 'base']):
        subprocess.run(['git', *args], cwd=root, check=True, capture_output=True)
    return root


def _turn(repo: Path, second_round: list[str], replies: list[str], *, fix: str = FIX,
          request: str = 'Make sign return -1 for negative values.', check: str = SUITE,
          reason: str = '', seen: list[str] | None = None) -> tuple[int, int]:
    """One turn whose first DONE the engine sends back; returns (worker rounds, judge calls).

    `reason`: the engine guard that ends the second round. `seen` collects what the judge read.
    """
    bridge = client_tools.ClientBridge(tools=[TOOL])
    tool: Callable[..., str] = daimon._con_tetto(
        client_tools._function(bridge, TOOL['function']), {}, giudica=lambda _: None)
    workers, judges = [], [] if seen is None else seen

    def serve() -> None:
        while (event := bridge.outbox.get()) is not None:
            result = run_sh(json.loads(event[2])['command'], cwd=repo, capture_output=True, text=True,
                            env=client_env({**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}))
            bridge.inbox.put(vc.CommandOutput(result.stdout + result.stderr, result.returncode))

    server = threading.Thread(target=serve, daemon=True)
    server.start()

    def model(system: str, instruction: str, phase: str) -> str:
        if phase == 'orientamento':
            return 'HANDOFF dedalo: update app.py'
        if phase == 'C:dedalo':
            workers.append(instruction)
            for command in ([check, fix, check] if len(workers) == 1 else second_round if len(workers) == 2 else []):
                tool(command=command)
            if reason and len(workers) == 2:
                guardia_uscita.stato_estensioni()['completion_review'] = {
                    'reason': reason, 'verdict': None, 'evidence': []}
            return 'SUMMARY: sign handles negative values.'
        if phase == 'C:demiurgo':
            if judge.RESPONSE.get() is None:
                return ('KIND: code change\nCONTEXT: none\nUSER: none'
                        if system.startswith(router_engine._ANALISI_DEMIURGO[:40]) else 'HANDOFF dedalo: update app.py')
            judges.append(instruction)
            return replies[min(len(judges), len(replies)) - 1]
        return 'The update is complete.'

    token = client_tools.BRIDGE.set(bridge)
    try:
        router_engine.esegui_turno(
            guscio_a='A', contesto='B', coda_volatile='date', richiesta=request,
            prompt_empatico='D', sovracontesto='', cappello_c='C', cappello_d='D', esecutore=model,
            daimon_disponibili={'dedalo': 'Worker', 'demiurgo': 'Judge'}, daimon_eredita_ab=True)
    finally:
        client_tools.BRIDGE.reset(token)
        bridge.outbox.put(None)
        server.join(timeout=5)
    return len(workers), len(judges)


# The judge says DONE, names one more input, and would then contradict itself on the same diff.
FLIP = [DONE, NOT_DONE, NOT_DONE]
RUN = f"{PYTHON} -c 'from app import sign; print(sign(0))'"


@pytest.mark.parametrize('steps', [
    [RUN], ['cat app.py', RUN], [RUN, SUITE],
    [f"cat > /tmp/kairos_held_probe.py << 'EOF'\nprint('0 passed, 1 failed')\nEOF\n{PYTHON} /tmp/kairos_held_probe.py", RUN]],
    ids=['input', 'read', 'suite', 'red-script'])
def test_the_same_diff_is_not_judged_again_after_a_done(repo, steps):
    assert _turn(repo, steps, FLIP) == (2, 2)


@pytest.mark.parametrize('steps', [
    [RUN, "printf '# note\\n' >> app.py", SUITE],
    ['touch down.flag', SUITE]], ids=['diff-changed', 'green-test-now-red'])
def test_a_changed_diff_or_a_new_red_test_is_judged_again(repo, steps):
    workers, judges = _turn(repo, steps, FLIP)
    assert judges >= 3 and workers > 2


@pytest.mark.parametrize('reason', ['', 'client_step_budget', 'red_run_refusals'])
def test_a_red_test_never_seen_before_reaches_the_judge(repo, monkeypatch, reason):
    """No run ever showed it green, and the reviews the engine opens do not object to it by themselves."""
    monkeypatch.setattr(vc, 'ENGINE_TEST_RUNS_CAP', 1)  # Spent on the first review: the engine measures no more.
    (repo / 'test_other.py').write_text(
        'from app import sign\ndef test_fraction():\n    assert sign(-0.5) == 1\n', encoding='utf-8')
    for args in (['add', '.'], ['-c', 'user.name=Test', '-c', 'user.email=test@example.test', 'commit', '-qm', 'other']):
        subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True)
    seen: list[str] = []
    workers, judges = _turn(repo, [SUITE.replace('test_app', 'test_other'), RUN], FLIP, reason=reason, seen=seen)
    assert workers > 2 and judges >= 3
    assert 'review of this same diff, with no later pass: test_other.py::test_fraction.' in seen[2]


def test_a_tree_changed_past_the_cut_of_the_diff_is_judged_again(repo):
    """A program rewrites a new file listed after a long one: same diff text, no recorded write, another tree."""
    (repo / 'gen.py').write_text(
        'import os\nn = os.path.getsize("z.txt") if os.path.exists("z.txt") else 0\n'
        'open("a.txt", "w").write("same line\\n" * 40000)\nopen("z.txt", "w").write("x" * (n + 1))\n', encoding='utf-8')
    for args in (['add', '.'], ['-c', 'user.name=Test', '-c', 'user.email=test@example.test', 'commit', '-qm', 'gen']):
        subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True)
    generate = f'{PYTHON} gen.py'
    workers, judges = _turn(repo, [generate, RUN], FLIP, fix=f'{FIX}; {generate}')
    assert workers > 2 and judges >= 3


def test_missing_references_are_not_asked_twice_on_the_same_diff(repo):
    """DONE without references, recalled once, sent back once: after a run the same DONE closes the delivery."""
    fix = "printf 'def sign(value):\\n    return -1\\n' > app.py"
    request = 'Update sign in app.py.\n- Support negative integers.\n'
    assert _turn(repo, [RUN], [DONE, DONE, NOT_DONE], fix=fix, request=request) == (2, 2)


# What reopens a verdict, on recorded histories.

def _run(command: str, output: str = '', code: int | None = None) -> dict:
    return vc.execution_record('terminal', {'command': command},
                               output if code is None else vc.CommandOutput(output, code))


@pytest.fixture(autouse=True)
def _request():
    guardia_uscita.inizia('Change the value returned by the module.')


EDIT = _run("sed -i 's/old/new/' src/mod.py")
NODE = 'tests/test_m.py::test_a'
TESTS = 'python -m pytest tests/test_m.py -v'
GREEN = _run(TESTS, f'{NODE} PASSED\n===== 1 passed in 0.1s =====\n', 0)
RED = _run(TESTS, f'{NODE} FAILED\n===== 1 failed in 0.1s =====\n', 1)
LOST = _run(TESTS, '_____ ERROR collecting tests/test_m.py _____\nE   ModuleNotFoundError: gone\n'
            'ERROR tests/test_m.py\n!!! Interrupted: 1 error during collection !!!\n1 error in 0.1s\n', 2)
GO = 'go test ./...'


@pytest.mark.parametrize(('before', 'after', 'expected'), [
    ([EDIT, GREEN], [RED], [NODE]),
    ([EDIT, GREEN], [RED, GREEN], []),                                     # unstable, green again
    ([RED, EDIT, GREEN], [RED], []),                                       # already red on the original code
    ([EDIT], [RED], [NODE]),                                               # never green: new evidence too
    ([EDIT], [RED, GREEN], []),
    ([EDIT, RED], [RED], []),                                              # the DONE was given with this red recorded
    ([EDIT, RED, EDIT], [RED], [NODE]),                                    # still red after one more edit
    ([EDIT], [LOST], ['tests/test_m.py (ModuleNotFoundError: gone)']),
    ([EDIT], [LOST, GREEN], []),
    ([EDIT], [_run(TESTS, '/usr/bin/python: No module named pytest\n', 1)], []),
    ([EDIT], [_run(GO, 'sh: 1: go: not found\n', 127)], []),
    ([EDIT], [_run(GO, 'want ok, got: not found\nFAIL\tpkg\t0.1s\n', 1)], [GO]),
    ([EDIT, _run(GO, 'FAIL\tpkg\t0.1s\n', 1)], [_run(GO, 'FAIL\tpkg\t0.1s\n', 1)], []),
    ([_run(GO, 'FAIL\tpkg\t0.1s\n', 1), EDIT], [_run(GO, 'FAIL\tpkg\t0.1s\n', 1)], []),
    ([EDIT, GREEN], [_run('python probe.py', 'Results: 1 passed, 3 failed', 1)], []),
    ([EDIT, GREEN], [_run('cat log.txt', f'{NODE} FAILED\n1 failed in 0.1s')], []),
    ([EDIT, _run(GO, 'ok  \tpkg\t0.1s\n', 0)], [_run(GO, 'FAIL\tpkg\t0.1s\n', 1)], [GO]),
    ([EDIT, _run(GO, 'ok  \tpkg\t0.1s\n', 0)], [_run(GO, 'FAIL\tpkg\t0.1s\n', 1), _run(GO, 'ok  \tpkg\t0.1s\n', 0)], []),
], ids=['new-red', 'unstable', 'pre-existing', 'never-green', 'never-green-unstable',
        'known-red', 'red-again-after-edit', 'not-collected', 'collected-later', 'no-runner', 'no-program', 'unnamed-never-green',
        'unnamed-known', 'unnamed-pre-existing', 'script', 'read', 'unnamed-red', 'unnamed-unstable'])
def test_only_a_repository_test_not_known_red_is_new_evidence(before, after, expected):
    assert vc.tests_turned_red([*before, *after], len(before)) == expected


DIFF = 'diff --git a/src/mod.py b/src/mod.py\n--- a/src/mod.py\n+++ b/src/mod.py\n@@ -1 +1 @@\n-old\n+new\n'


@pytest.mark.parametrize(('now', 'later', 'request_text', 'diff', 'holds'), [
    ('tree', [], 'r', DIFF, True),
    ('other', [_run('ls')], 'r', DIFF, False),                             # a measured difference, no recorded write
    (None, [_run('ls')], 'r', DIFF, True),                                 # not measured, no recorded write
    (None, [_run("sed -i 's/a/b/' src/long.py")], 'r', DIFF, False),       # the cut part of the diff may differ
    ('tree', [], 'another request', DIFF, False),
    ('tree', [], 'r', DIFF + '+more\n', False)], ids=['same', 'other-tree', 'unmeasured', 'cut-diff', 'request', 'diff'])
def test_a_held_done_belongs_to_one_request_and_one_diff(now, later, request_text, diff, holds):
    history = [EDIT, GREEN]
    held = router_engine._HeldDone('r', DIFF, 'tree', len(history), DONE, router_engine._leggi_verdetto_dedalo(DONE))
    state = {'judge_done': held, 'diff_probe_fingerprint': now}
    assert (router_engine._held_done(state, request_text, diff, [*history, *later])[0] is held) is holds


# A worker's exploratory script next to green repository tests.

COUNTS = 'Results: 18 passed, 4 failed out of 22 tests\n'
SUITE_GREEN = _run('python -m pytest tests/ -q', '98 passed in 0.2s', 0)
SUITE_RED = _run('python -m pytest tests/ -q', f'FAILED {NODE}\n1 failed, 97 passed in 0.2s', 1)


def _script(path: str) -> dict:
    return _run(f"cat > {path} << 'EOF'\nfrom src.mod import f\nprint(f())\nEOF\npython {path}", COUNTS, 1)


@pytest.mark.parametrize('path', [
    'probe.py', '/repo/test_probe.py', '/tmp/tests/probe.py', 'C:/Users/me/AppData/Local/Temp/probe.py'])
@pytest.mark.parametrize('script_last', [False, True])
def test_a_red_exploratory_script_does_not_object_next_to_green_repository_tests(path, script_last):
    runs = [_script(path), SUITE_GREEN]
    assert vc.completion_failure([EDIT, *(reversed(runs) if script_last else runs)], 'done') == ''


@pytest.mark.parametrize('history', [
    [EDIT, _script('probe.py')],                                            # no repository test ran
    [EDIT, SUITE_GREEN, EDIT, _script('probe.py')],                         # it ran on an older revision
    [EDIT, _script('probe.py'), SUITE_RED],                                 # it is red
    [EDIT, _script('tests/test_new.py'), SUITE_GREEN],                      # a delivered test, not a probe
    [EDIT, _run('python tools/selfcheck.py', COUNTS, 1), SUITE_GREEN],      # a script of the repository
    [EDIT, _run('./run-checks', COUNTS, 1), SUITE_GREEN],
], ids=['no-tests', 'older-revision', 'red-tests', 'delivered-test', 'repository-script', 'program'])
def test_other_red_runs_still_object(history):
    assert vc.completion_failure(history, 'done')


def test_a_script_red_on_the_original_code_and_after_the_fix_still_objects():
    source = "cat > probe.py << 'EOF'\nfrom src.mod import f\nassert f() == 1\nEOF\npython probe.py"
    red = 'Traceback (most recent call last):\n  File "probe.py", line 2, in <module>\nAssertionError\n' + COUNTS
    history = [_run(source, red, 1), EDIT, _run('python probe.py', red, 1), SUITE_GREEN]
    assert 'probe.py' in vc.completion_failure(history, 'done')


def test_a_done_does_not_hold_while_the_engine_measures_a_new_red_test(repo):
    """The worker runs one case; the engine runs the file and finds a case the change broke."""
    (repo / 'test_app.py').write_text(
        'from app import sign\n'
        'def test_negative():\n    assert sign(-2) == -1\n'
        'def test_positive():\n    assert sign(2) == 1\n', encoding='utf-8')
    subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.test', 'commit', '-qam', 'case'],
                   cwd=repo, check=True, capture_output=True)
    check = SUITE.replace('test_app.py', 'test_app.py::test_negative')
    workers, judges = _turn(repo, [RUN, check], [DONE, NOT_DONE], check=check,
                            fix="printf 'def sign(value):\\n    return -1\\n' > app.py")
    assert workers > 2 and judges == 2
