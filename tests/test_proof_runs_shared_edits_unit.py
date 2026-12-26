"""Proof facts: runs while the patch is stashed, one edit reading per call, bounded existing tests."""
from __future__ import annotations

import json
from typing import Any

import pytest

from kairos.core import proof_runs

RED = ('Traceback (most recent call last):\n  File "check.py", line 2, in <module>\n'
       '    assert f() == 2\nAssertionError\n')
CHECK = "cat > check.py << 'EOF'\nfrom pkg.mod import f\nassert f() == 2\nEOF"


def run(command: str, output: str = '', code: int = 0) -> dict[str, Any]:
    return {'strumento': 'bash', 'argomenti': {'command': command}, 'esito': output, 'exit_code': code}


FIX = run("sed -i 's/return 1/return 2/' pkg/mod.py")
STASH = run('git stash', 'Saved working directory and index state')
POP = run('git stash pop', 'Dropped refs/stash@{0}')


@pytest.mark.parametrize('written', [
    run(CHECK),
    run(CHECK.replace('check.py', '/tmp/check.py')),
    run(CHECK.replace('check.py', 'tests/test_check.py')),
    run('cd /repo && ' + CHECK),
    {'strumento': 'str_replace_editor', 'esito': '', 'exit_code': 0, 'argomenti': {
        'command': 'create', 'path': '/tmp/check.py', 'file_text': 'from pkg.mod import f\nassert f() == 2\n'}},
])
def test_check_written_during_the_stash_keeps_its_red_run(written: dict[str, Any]) -> None:
    name = written['argomenti'].get('path') or next(
        n for n in ('/tmp/check.py', 'tests/test_check.py', 'check.py') if n in written['argomenti']['command'])
    red = run(f'python {name}', RED, 1)
    history = [FIX, STASH, written, red, POP, run(f'python {name}')]
    assert proof_runs.on_original_code(history) == [False, True, True, True, False, False]
    pair = proof_runs.reproduction_pair(history)
    assert [r['step'] for r in pair['red_on_original']] == [4]


@pytest.mark.parametrize('write', [
    run("sed -i 's/return 1/return 3/' pkg/mod.py"),
    run(CHECK + "\nsed -i 's/return 1/return 3/' pkg/mod.py"),
    run(CHECK + '\n' + CHECK.replace('check.py', 'pkg/mod.py')),
    run(CHECK + '\ngit apply fix.diff'),
])
def test_source_edit_during_the_stash_still_ends_the_original_code(write: dict[str, Any]) -> None:
    history = [FIX, STASH, write, run('python check.py', RED, 1)]
    assert proof_runs.on_original_code(history)[-1] is False


def test_two_checks_written_in_one_command_do_not_end_the_original_code() -> None:
    both = run(CHECK.replace('check.py', '/tmp/check.py') + '\n' + CHECK)
    assert proof_runs.on_original_code([FIX, STASH, both, run('python check.py', RED, 1)])[-1] is True


def test_check_written_after_the_pop_runs_on_the_patch() -> None:
    history = [FIX, STASH, POP, run(CHECK), run('python check.py', RED, 1)]
    assert proof_runs.on_original_code(history) == [False, True, False, False, False]
    assert proof_runs.red_proofs(history) == []


def test_check_written_without_a_stash_or_source_edit_is_unchanged() -> None:
    assert proof_runs.on_original_code([run(CHECK), run('python check.py', RED, 1)]) == [False, False]


HISTORY = [run(CHECK), run('python check.py', RED, 1), FIX, run('python check.py'), run('pytest tests -q', '3 passed')]


@pytest.fixture()
def readings(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    real, seen = proof_runs.edit_paths, []

    def counted(history: Any) -> Any:
        seen.append(len(history))
        return real(history)

    monkeypatch.setattr(proof_runs, 'edit_paths', counted)
    return seen


@pytest.mark.parametrize('call', [
    lambda h: proof_runs.requirement_proof_facts('fix it', h),
    proof_runs.reproduction_pair, proof_runs.original_checks, proof_runs.on_original_code,
    lambda h: proof_runs.first_edit_refusal({'completion_history': h[:2]}, 'bash', FIX['argomenti']),
])
def test_edits_are_read_once_per_call(call: Any, readings: list[int]) -> None:
    call(list(HISTORY))
    assert len(readings) == 1


def test_nothing_is_kept_between_calls() -> None:
    history = [dict(r) for r in HISTORY[:2]]
    before = proof_runs.reproduction_pair(history)
    history += [FIX]
    assert (before['last_source_edit'], proof_runs.reproduction_pair(history)['last_source_edit']) == (0, 3)
    history[2] = run('ls')  # Same list, same length, other record.
    assert proof_runs.reproduction_pair(history)['last_source_edit'] == 0
    assert proof_runs._EDITS.get() is None


def test_shared_reading_is_dropped_after_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proof_runs, '_all_targets', lambda history: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        proof_runs.on_original_code(HISTORY)
    assert proof_runs._EDITS.get() is None


def _suite(name: str, failed: bool = False, pad: int = 0) -> dict[str, Any]:
    return run(f'pytest tests/{name}.py -q' + ' -k ' * bool(pad) + 'x' * pad,
               '1 failed' if failed else '1 passed', int(failed))


def test_existing_tests_are_capped_and_the_cut_is_declared() -> None:
    history = [FIX, _suite('test_old_red', failed=True), *(_suite(f'test_{i}', pad=3000) for i in range(60))]
    facts = proof_runs.requirement_proof_facts('fix it', history)
    shown = facts['existing_tests']
    assert len(shown) == 8 and facts['omitted_existing_tests'] == 53
    assert [t['step'] for t in shown] == [2, *range(56, 63)]  # The failure stays, then the latest.
    command = history[-1]['argomenti']['command']
    assert shown[-1]['command_omitted_characters'] == len(command) - 2000
    assert 'command_omitted_characters' not in shown[0]
    assert len(proof_runs.requirement_proof_review('fix it', history)) < 50_000
    json.dumps(facts)


def test_a_failure_later_passing_gives_way_to_current_results() -> None:
    history = [FIX, _suite('test_a', failed=True), _suite('test_a'), *(_suite(f'test_{i}') for i in range(7))]
    facts = proof_runs.requirement_proof_facts('fix it', history)
    assert [t['step'] for t in facts['existing_tests']] == list(range(3, 11))
    assert facts['omitted_existing_tests'] == 1


def test_few_existing_tests_are_all_shown() -> None:
    facts = proof_runs.requirement_proof_facts('fix it', [FIX, _suite('test_a', failed=True), _suite('test_a')])
    assert [t['passed'] for t in facts['existing_tests']] == [False, True]
    assert facts['omitted_existing_tests'] == 0
