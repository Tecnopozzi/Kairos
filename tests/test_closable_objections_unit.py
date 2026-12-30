"""An objection to a completion holds only on what a run measured, and a run that answers it closes it."""
from __future__ import annotations

import pytest

from kairos.core import guardia_uscita, router_engine
from kairos.core import verifica_completamento as vc


def _run(command: str, output: str = '', code: int | None = None) -> dict:
    return vc.execution_record('terminal', {'command': command},
                               output if code is None else vc.CommandOutput(output, code))


EDIT = _run("sed -i 's/old/new/' src/mod.py")
SUITE = 'cd /repo && python -m pytest tests/ -q 2>&1 | tail -30'
FILE = 'cd /repo && python -m pytest tests/test_m.py -v'
SUMMARY = '=========================== short test summary info ============================\n'
OTHER_GREEN = _run('python -m pytest tests/test_other.py -q', '4 passed in 0.1s')


@pytest.fixture(autouse=True)
def _request():
    guardia_uscita.inizia('Change the value returned by the module.')


# 1. Not measured is not «N failed».

USAGE = ('ERROR: usage: __main__.py [options] [file_or_dir] [file_or_dir] [...]\n'
         '__main__.py: error: unrecognized arguments: --timeout=30\n  inifile: /repo/pyproject.toml\n')
CRASH = 'INTERNALERROR>     sys.exit(0)\nINTERNALERROR> SystemExit: 0\n\n===== 8 errors in 2.43s =====\n'
COLLECTION = ('ERROR tests/test_a.py\nERROR tests/test_b.py\n'
              '!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!\n===== 2 errors in 2.64s =====\n')


@pytest.mark.parametrize(('output', 'code'), [
    (USAGE, 4), (USAGE + '(exit 4)\n', None), (CRASH, 3), (COLLECTION, 2),
    ('collected 994 items / 8 errors\n===== 8 errors in 1.38s =====\n', 0),
    ('tests/test_a.py ....', 137), ('bash: line 1:  4242 Killed   python -m pytest\n', 137), ('(exit 1)\n', None),
], ids=['usage', 'usage-text', 'runner-crash', 'collection', 'collection-filtered', 'killed', 'killed-text', 'output-hidden-by-a-filter'])
def test_a_run_that_measured_no_test_is_not_n_failed_tests(output, code):
    history = [EDIT, _run(SUITE, output, code)]
    assert vc.weakened_evidence(history) == ''
    assert not any(word in vc.last_run_failure(history) for word in ('1 failed', '2 failed', '8 failed'))
    assert vc.completion_failure([*history, OTHER_GREEN], 'done') == ''


def test_a_run_that_measured_nothing_does_not_hide_an_older_red():
    red = _run(FILE, 'tests/test_m.py::test_a FAILED\n===== 1 failed, 2 passed in 0.1s =====\n', 1)
    history = [EDIT, red, _run(SUITE, USAGE, 4)]
    assert vc.last_run_failure(history).startswith('last run: 1 failed')
    assert 'tests/test_m.py' in vc.weakened_evidence(history)


def test_a_collection_error_the_change_causes_still_objects():
    broken = _run(FILE, 'ERROR collecting tests/test_m.py\nE   ImportError: cannot import name \'f\'\n'
                        '===== 1 error in 0.02s =====\n', 2)
    assert 'could not be collected' in vc.last_run_failure([EDIT, broken])
    before = _run(FILE, 'tests/test_m.py::test_a PASSED\n===== 1 passed in 0.1s =====\n', 0)
    assert 'tests/test_m.py' in vc.weakened_evidence([before, EDIT, broken, OTHER_GREEN])


@pytest.mark.parametrize('output', [
    'ERROR tests/test_m.py::test_a - fixture failed\n===== 1 error in 0.1s =====\n',
    'tests/test_m.py::test_a FAILED\n1 failed in 0.1s\n', 'FAILED tests/test_m.py::test_a\n1 failed, 3 passed in 0.1s\n'])
def test_a_measured_red_stays_red_even_when_the_process_is_then_killed(output):
    assert 'tests/test_m.py' in vc.weakened_evidence([EDIT, _run(FILE, output, 137), OTHER_GREEN])


# 2. A run that covers what was red closes it, with fewer cases too.

RED_THREE = _run(FILE, 'tests/test_m.py::test_a FAILED\ntests/test_m.py::test_b PASSED\ntests/test_m.py::test_c PASSED\n'
                       '===== 1 failed, 2 passed in 0.1s =====\n', 1)
REWRITE = _run("cat > /repo/tests/test_m.py << 'EOF'\ndef test_new():\n    pass\nEOF")


def test_fewer_cases_close_the_red_after_its_test_file_was_rewritten():
    green = _run(FILE, 'tests/test_m.py::test_new PASSED\n===== 1 passed in 0.1s =====\n', 0)
    assert vc.weakened_evidence([EDIT, RED_THREE, REWRITE, green]) == ''


def test_fewer_cases_close_the_red_when_the_red_test_itself_passes():
    green = _run(FILE, 'tests/test_m.py::test_a PASSED\ntests/test_m.py::test_b PASSED\n===== 2 passed in 0.1s =====\n', 0)
    assert vc.weakened_evidence([EDIT, RED_THREE, green]) == ''


@pytest.mark.parametrize('between', [[], [_run("cat > /repo/tests/test_z.py << 'EOF'\ndef test_z(): pass\nEOF")]])
def test_fewer_cases_without_the_red_test_do_not_close_it(between):
    green = _run(FILE, 'tests/test_m.py::test_b PASSED\n===== 1 passed in 0.1s =====\n', 0)
    assert 'tests/test_m.py' in vc.weakened_evidence([EDIT, RED_THREE, *between, green])


# 3. The same counts as the original code, when the output does not list every name.

TAIL = 'cd /repo && python -m pytest tests/test_m.py -q 2>&1 | tail -3'
COUNTS = '===== 10 failed, 1 passed, 26 errors in 2.58s =====\n'
STASHED = _run('cd /repo && git stash && python -m pytest tests/test_m.py -q 2>&1 | tail -1; git stash pop',
               COUNTS.replace('2.58', '2.61') + 'Dropped refs/stash@{0} (577a8d5)\n')


@pytest.mark.parametrize('listed', ['', 'ERROR tests/test_m.py::test_z - KeyError\n'])
def test_the_counts_of_the_original_code_clear_a_red_that_hides_its_names(listed):
    named = _run('git stash && python -m pytest tests/test_m.py::test_z -v; git stash pop',
                 'tests/test_m.py::test_z ERROR\n===== 1 error in 0.1s =====\n')
    assert vc.completion_failure([EDIT, named, STASHED, _run(TAIL, listed + COUNTS)], 'done') == ''


@pytest.mark.parametrize('output', [
    '===== 11 failed, 26 errors in 2.58s =====\n',      # other counts
    'FAILED tests/test_m.py::test_new_red\n' + COUNTS])  # a listed name not red on the original code
def test_other_counts_or_an_unknown_name_still_block(output):
    assert vc.weakened_evidence([EDIT, STASHED, _run(TAIL, output)])


def test_equal_counts_do_not_clear_the_test_the_request_is_about():
    guardia_uscita.inizia('tests/test_m.py fails, fix it.')
    assert vc.weakened_evidence([EDIT, STASHED, _run(TAIL, COUNTS)])


def test_the_engines_own_comparison_gives_the_counts(monkeypatch):
    entry = {'line': 'python -m pytest -q -rfE tests/test_m.py', 'complete': True, 'base': [36, 37]}
    monkeypatch.setattr(vc, 'stato_riproduzione', lambda: {'engine_test_runs': [entry]})
    history = [EDIT, _run(TAIL, COUNTS)]
    assert vc.weakened_evidence(history) == ''
    entry['complete'] = False
    assert vc.weakened_evidence(history)


# 4. The files of a test session run inside a test are not the repository's.

NESTED = ('E   AssertionError: assert 1 == 0\n' + SUMMARY + 'ERROR test_plugin.py\nFAILED test_inner.py::test_x\n'
          '===== 1 failed, 1 error in 0.12s =====\n' + SUMMARY
          + 'FAILED tests/test_runner.py::test_plugin - AssertionError\n===== 1 failed in 0.18s =====\n')


@pytest.mark.parametrize('command', [
    'python -m pytest tests/test_runner.py', 'python -m pytest',
    'python -m pytest tests/test_runner.py; python -m pytest tests/test_runner.py -x'])
def test_files_printed_by_a_nested_session_are_not_repository_files(command):
    objection = vc.weakened_evidence([EDIT, _run(command, NESTED)])
    assert 'tests/test_runner.py' in objection
    assert 'test_plugin.py:' not in objection and 'test_inner.py' not in objection


def test_two_sessions_in_one_command_keep_both_red_files():
    output = ''.join(SUMMARY + f'FAILED tests/test_{n}.py::test_x\n===== 1 failed in 0.1s =====\n' for n in 'ab')
    objection = vc.weakened_evidence([EDIT, _run('python -m pytest tests; python -m pytest tests -k x', output)])
    assert 'tests/test_a.py' in objection and 'tests/test_b.py' in objection


def test_a_file_reported_from_the_root_of_a_subdirectory_run_counts():
    objection = vc.weakened_evidence([EDIT, _run('cd sub && pytest tests', 'FAILED sub/tests/test_a.py::test_x\n1 failed in 0.1s')])
    assert 'sub/tests/test_a.py' in objection


# 5. A stash popped in the same command leaves the tree as it was.

DIFF = ('diff --git a/tests/test_m.py b/tests/test_m.py\n--- a/tests/test_m.py\n+++ b/tests/test_m.py\n'
        '@@ -3,0 +4,2 @@\n+def test_added():\n+    pass\n')
WHOLE_GREEN = _run(FILE, 'tests/test_m.py::test_a PASSED\n===== 1 passed in 0.1s =====\n', 0)


def test_a_stash_popped_in_the_same_command_leaves_the_patched_tree():
    compared = _run('git stash && python -m pytest tests/test_m.py -q && git stash pop', '1 passed in 0.1s')
    assert vc._base_flags([EDIT, compared, WHOLE_GREEN]) == [(False, True), (True, True), (False, True)]
    assert vc.test_edit_gap(DIFF, [EDIT, compared, WHOLE_GREEN]) == ''


@pytest.mark.parametrize('command', ['git stash', 'git stash pop && git stash', 'git stash push -m wip'])
def test_a_stash_left_in_place_still_measures_the_original_code(command):
    assert vc._base_flags([EDIT, _run(command), WHOLE_GREEN])[-1][0] is True
    assert 'no unfiltered run' in vc.test_edit_gap(DIFF, [EDIT, _run(command), WHOLE_GREEN])


# 6. Red and green on the same tree is an unstable test, not a regression.

NODE = 'tests/test_m.py::test_a'
BASE_GREEN = _run(FILE, f'{NODE} PASSED\n===== 1 passed in 0.1s =====\n')
NODE_RED = _run(FILE, f'{NODE} FAILED\n===== 1 failed in 0.1s =====\n')
SCRATCH = _run("cat > /tmp/note.py << 'EOF'\nprint(1)\nEOF")


@pytest.mark.parametrize('green', [
    _run(FILE, f'{NODE} PASSED\n===== 1 passed in 0.1s =====\n'),
    _run(f'python -m pytest {NODE} -q', '1 passed in 0.1s'),
    _run('python -m pytest tests -q', '1628 passed in 80.1s')])
def test_a_test_that_passes_on_a_rerun_of_the_same_tree_is_not_a_regression(green):
    for runs in ([green, SCRATCH, NODE_RED], [NODE_RED, green, NODE_RED]):
        assert vc.regression_fact([BASE_GREEN, EDIT, *runs]) == ''


def _suite(output: str) -> dict:
    return _run('python -m pytest tests -q', output)


ONE_RED = _suite(f'FAILED {NODE}\n1 failed, 1627 passed in 80.1s')


def test_a_test_that_passes_on_the_same_tree_does_not_hold_the_objection():
    assert vc.weakened_evidence([EDIT, _suite('1628 passed in 80.1s'), SCRATCH, ONE_RED, OTHER_GREEN]) == ''


@pytest.mark.parametrize(('between', 'red'), [
    ([EDIT], ONE_RED),                                                              # another tree
    ([SCRATCH], _suite(f'FAILED {NODE}\n2 failed, 1626 passed in 80.1s')),          # an unnamed failure
], ids=['edited', 'unnamed'])
def test_a_red_not_explained_by_the_same_tree_holds_the_objection(between, red):
    assert NODE.split('::')[0] in vc.weakened_evidence([EDIT, _suite('1628 passed in 80.1s'), *between, red, OTHER_GREEN])


def test_the_test_the_request_is_about_must_be_stable():
    guardia_uscita.inizia(f'{NODE} fails now and then, fix it.')
    assert vc.weakened_evidence([EDIT, _suite('1628 passed in 80.1s'), SCRATCH, ONE_RED, OTHER_GREEN])


def test_a_test_also_red_on_the_original_code_is_not_a_regression():
    stashed = _run('git stash && python -m pytest tests/test_m.py -v; git stash pop', NODE_RED['esito'])
    assert vc.regression_fact([BASE_GREEN, EDIT, stashed, NODE_RED]) == ''


@pytest.mark.parametrize('between', [
    [WHOLE_GREEN, EDIT],                                                 # green on another tree
    [WHOLE_GREEN, _run('git restore src/mod.py')],
    [_run('python -m pytest tests -q', '9 passed, 1 skipped in 0.1s')],  # maybe skipped there
    [_run('python -m pytest tests -k other -q', '9 passed in 0.1s')],    # maybe not selected
    [OTHER_GREEN], []])
def test_a_red_never_green_on_the_same_tree_is_still_a_regression(between):
    assert NODE in vc.regression_fact([BASE_GREEN, EDIT, *between, NODE_RED])


# 7. A worker's script red on the original code is a fact, not a requirement.

TRACE = 'Traceback (most recent call last):\n  File "{0}", line 2, in <module>\n    assert f() == 1\nAssertionError\n'


def _pair(path: str, runner: str, *, rerun: bool) -> list[dict]:
    source = 'from src.mod import f\nassert f() == 1' if runner == 'python' else (
        'from src.mod import f\ndef test_f():\n    assert f() == 1')
    red = TRACE.format(path) if runner == 'python' else f'FAILED {path}::test_f - AssertionError\n1 failed in 0.1s\n'
    history = [_run(f"cat > {path} << 'EOF'\n{source}\nEOF\n{runner} {path}", red, 1), EDIT]
    return [*history, _run(f'{runner} {path}', red, 1)] if rerun else history


@pytest.mark.parametrize('rerun', [False, True])
@pytest.mark.parametrize(('path', 'runner'), [
    ('/tmp/explore.py', 'python'), ('explore.py', 'python'), ('/tmp/test_explore.py', 'python -m pytest')])
def test_an_exploratory_script_red_on_the_original_code_is_not_required_green(path, runner, rerun):
    from kairos.core.proof_runs import reproduction_pair

    history = _pair(path, runner, rerun=rerun)
    assert reproduction_pair(history)['red_on_original'], 'the outcome stays a recorded fact'
    assert vc.lacuna_riproduzione({'completion_history': history}) == ''
    assert router_engine._reproduction_gap({}, history) == ''


@pytest.mark.parametrize('rerun', [False, True])
def test_a_repository_test_red_on_the_original_code_is_required_green(rerun):
    history = _pair('tests/test_f.py', 'python -m pytest', rerun=rerun)
    assert 'tests/test_f.py' in vc.lacuna_riproduzione({'completion_history': history})
    assert router_engine._reproduction_gap({}, history).startswith('DONE rejected')
