"""Regressions for the defects found by the independent review of the 22/12 cures."""
from __future__ import annotations

from kairos.core import verifica_completamento as vc


def _record(command: str, output: str) -> dict:
    return vc.execution_record('bash_terminal', {'command': command}, output)


def _run(*lines: str, summary: str, stop: str = '') -> str:
    return '\n'.join(lines) + stop + f'\n============================== {summary} in 0.10s ==============================\n'


def test_run_stopped_at_first_failure_is_not_a_complete_run():
    pytest = 'cd /repo && python -m pytest tests/test_x.py -v'
    history = [
        _record(pytest, _run('tests/test_x.py::test_a PASSED', 'tests/test_x.py::test_b PASSED', summary='2 passed')),
        _record("sed -i 's/a/b/' /repo/src/m.py", ''),
        _record(pytest, _run('tests/test_x.py::test_a FAILED', 'tests/test_x.py::test_b FAILED', summary='2 failed')),
        _record("sed -i 's/x/y/' /repo/tests/test_x.py", ''),
        _record(pytest + ' -x', _run('tests/test_x.py::test_a FAILED', summary='1 failed',
                                     stop='\n!!!!!!!!!!!!!!!!!!!!!!!!!! stopping after 1 failures !!!!!!!!!!!!!!!!!!!!!!!!!!')),
    ]
    assert vc.removed_checks(history) == []
    assert vc.regressions(history) == ['tests/test_x.py::test_a', 'tests/test_x.py::test_b']


def test_label_value_items_that_ask_a_change_stay_requirements():
    items = ['Rename: `foo()` to `bar()`', 'Add: `--verbose` flag to the CLI',
             'Default timeout: 30 seconds instead of 10', 'Return type: `list[str]` rather than tuple']
    request = 'Please change the tool.\n\n' + '\n'.join('- ' + item for item in items) + '\n- OS: Ubuntu\n'
    assert vc.enumerated_requirements(request) == items


def test_requirement_checklist_matches_changed_text_not_the_path():
    from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

    diff = ('diff --git a/src/gadget.py b/src/gadget.py\n--- a/src/gadget.py\n+++ b/src/gadget.py\n'
            '@@ -3,0 +4,2 @@\n+VALUE = 2\n+    return parse_widget(x)\n')
    facts = judge.measured_facts('- Support `gadget`\n- Call `parse_widget()` there\n', diff, [], [], True)
    assert 'R1: Support `gadget` | delivered lines naming `gadget`: none' in facts
    assert 'R2: Call `parse_widget()` there | delivered lines naming `parse_widget()`: src/gadget.py:5' in facts


def _collection(error: str = '') -> str:
    section = ('_____ ERROR collecting tests/test_w.py _____\nImportError while importing test module\n'
               f'E   {error}\n') if error else ''
    return section + 'ERROR tests/test_w.py\n=========================== 1 error in 0.02s ===========================\n'


def test_collection_error_is_compared_by_its_error_when_both_sides_show_it():
    pytest = 'python -m pytest -v tests/test_w.py'
    base = _record(pytest, _collection("ModuleNotFoundError: No module named 'dep'"))
    edit = _record("sed -i 's/a/b/' src/w.py", '')
    same = [base, edit, _record(pytest, _collection("ModuleNotFoundError: No module named 'dep'"))]
    other = [base, edit, _record(pytest, _collection("ImportError: cannot import name 'build'"))]
    untold = [_record(pytest + ' --tb=no', _collection()), edit, other[-1]]
    assert vc.completion_failure(same, 'done') == '' and vc.weakened_evidence(same) == ''
    assert vc.weakened_evidence(other) != ''
    assert vc.weakened_evidence(untold) == ''  # the base run did not print its error: same file, same red


def test_removed_check_fact_names_the_text_proof_when_no_run_followed():
    history = [
        _record('python -m pytest -v tests/test_w.py', _run('tests/test_w.py::test_keep PASSED',
                                                             'tests/test_w.py::test_gone PASSED', summary='2 passed')),
        _record("sed -i 's/1/2/' src/w.py", ''),
        _record("cat > tests/test_w.py << 'EOF'\ndef test_keep():\n    pass\nEOF", ''),
    ]
    fact = vc.removed_check_fact(history, '')
    assert 'wrote its test file whole, and that text no longer defines it' in fact
    assert 'complete run' not in fact
