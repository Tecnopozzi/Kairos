"""Completion checks replayed on worker histories shaped like recorded client sessions."""
from __future__ import annotations

from kairos.core import verifica_completamento as vc


def _record(command: str, output: str) -> dict:
    return vc.execution_record('bash_terminal', {'command': command}, output)


_RED = ('tests/test_other.py::test_dep FAILED\n'
        'FAILED tests/test_other.py::test_dep - ModuleNotFoundError: No module named \'missing_dep\'\n'
        '============================== 1 failed in 0.80s ===============================\n')


def _edited_history() -> list[dict]:
    return [
        _record("sed -i 's/old/new/' /repo/pkg/mod.py", ''),
        _record('cd /repo && python -m pytest tests/test_other.py -v 2>&1 | tail -40', _RED),
    ]


def test_failure_red_on_stashed_base_clears_weakened_evidence():
    history = _edited_history()
    assert 'never run on the original code' in vc.weakened_evidence(history)
    history.append(_record(
        'cd /repo && git stash && python -m pytest tests/test_other.py::test_dep -v 2>&1; git stash pop',
        _RED + 'Dropped refs/stash@{0} (577a8d5)\n'))
    assert vc.weakened_evidence(history) == ''
    assert vc.completion_failure(history, '') == ''


def test_test_written_by_the_patch_stays_an_objection_after_a_base_run():
    history = [_record("cat > /repo/tests/test_other.py << 'EOF'\ndef test_dep():\n    import missing_dep\nEOF", ''),
               *_edited_history()]
    history.append(_record(
        'cd /repo && git stash && python -m pytest tests/test_other.py::test_dep -v 2>&1; git stash pop', _RED))
    assert vc.weakened_evidence(history).startswith('weakened evidence:')


def _run(*lines: str, summary: str) -> str:
    return '\n'.join(lines) + f'\n============================== {summary} in 0.10s ==============================\n'


_WHOLE = "cat > /repo/tests/test_m.py << 'EOF'\ndef test_a():\n    pass\ndef test_new():\n    pass\nEOF"
_BODY_EDIT = "sed -i 's/ValueError/TypeError/' /repo/tests/test_m.py"
_READD = "cat >> /repo/tests/test_m.py << 'EOF'\ndef test_old():\n    pass\nEOF"


def _toqito_shaped(*writes: str, later: str = '') -> list[dict]:
    pytest = 'cd /repo && python -m pytest tests/test_m.py -v 2>&1'
    history = [
        _record(pytest, _run('tests/test_m.py::test_a PASSED', 'tests/test_m.py::test_old PASSED', summary='2 passed')),
        _record("sed -i 's/raise ValueError/return compute()/' /repo/pkg/mod.py", ''),
        _record(pytest, _run('tests/test_m.py::test_a PASSED', 'tests/test_m.py::test_old FAILED',
                             summary='1 failed, 1 passed')),
        *(_record(write, '') for write in writes),
    ]
    # `| tail` keeps only the summary: the run no longer lists which cases it collected.
    listed = () if '| tail' in later else ('tests/test_m.py::test_a PASSED', 'tests/test_m.py::test_new PASSED')
    history.append(_record(pytest + later, _run(*listed, summary='2 passed')))
    return history


_OLD = 'tests/test_m.py::test_old'
_DIFF = ('diff --git a/tests/test_m.py b/tests/test_m.py\n--- a/tests/test_m.py\n+++ b/tests/test_m.py\n'
         '@@ -3,2 +3,2 @@\n-def test_old():\n-    pytest.raises(ValueError, f)\n+def test_new():\n+    pass\n')


def test_check_removed_by_the_patch_is_not_a_failure_but_a_fact():
    history = _toqito_shaped(_WHOLE)
    assert vc.regressions(history) == []
    assert vc.regression_fact(history) == ''
    assert vc.removed_checks(history) == [_OLD]
    fact = vc.removed_check_fact(history, _DIFF)
    assert 'removed by the patch' in fact and _OLD in fact and '-def test_old():' in fact


def test_rewritten_file_without_the_check_counts_even_when_the_run_is_truncated():
    assert vc.removed_checks(_toqito_shaped(_WHOLE, later=' | tail -3')) == [_OLD]


def test_complete_run_without_the_check_counts_cases_with_spaces_in_their_ids():
    history = _toqito_shaped(_READD)
    history[-1] = _record(history[-1]['argomenti']['command'], _run(
        'tests/test_m.py::test_a PASSED', 'tests/test_m.py::test_new[rho1-Cannot infer dimensions] PASSED',
        summary='2 passed'))
    assert vc.removed_checks(history) == [_OLD]


def test_check_still_failing_or_only_filtered_out_stays_a_regression():
    assert vc.regressions(_toqito_shaped()) == [_OLD]
    assert vc.regressions(_toqito_shaped(_BODY_EDIT, later=' -k test_a')) == [_OLD]
    assert vc.regressions(_toqito_shaped(_WHOLE, _READD, later=' | tail -3')) == [_OLD]


def test_short_judge_receives_the_removal_with_its_lines():
    from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice

    facts = demiurgo_giudice.recorded_facts(_toqito_shaped(_WHOLE), _DIFF, '')
    assert 'removed by the patch: ' + _OLD in facts and '-    pytest.raises(ValueError, f)' in facts
