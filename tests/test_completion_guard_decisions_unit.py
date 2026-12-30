"""Behaviour of the completion guards that a mutation campaign (22/12) showed unprotected.

Each test pins one decision of `verifica_completamento` or `ciclope_guard` on a recorded history
built here; the engine functions run for real, nothing of theirs is stubbed except the client and
the judge model where a test says so.
"""
from __future__ import annotations

from typing import Any

import pytest

from kairos import config
from kairos.core import client_tools, guardia_uscita
from kairos.core import verifica_completamento as vc
from kairos.core.ciclo import AVANZA, CAMBIA_STRADA, GIRA_A_VUOTO, NON_CE_LA_FACCIAMO, SEMBRA_FATTO, Verdetto
from kairos.extensions.daimones.core.ciclope import ciclope_guard as cg
from kairos.extensions.daimones.core.ciclope import source_recovery

T = 'tests/test_a.py'
X, Y, Z = f'{T}::test_x', f'{T}::test_y', f'{T}::test_z'
EDIT_SRC = "sed -i 's/1/2/' src/m.py"


def _r(command: str, output: str = '', code: int | None = None) -> dict[str, Any]:
    result = output if code is None else vc.CommandOutput(output, code)
    return vc.execution_record('bash', {'command': command}, result)


def _run(rows: list[tuple[str, str]], summary: str) -> str:
    return '\n'.join(f'{node} {state}' for node, state in rows) + f'\n========== {summary} in 0.10s ==========\n'


@pytest.fixture
def turn():
    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente='', estensioni={}))
    try:
        yield guardia_uscita.stato_estensioni()
    finally:
        guardia_uscita._correnti.reset(token)


@pytest.fixture(autouse=True)
def no_client(monkeypatch):
    monkeypatch.setattr(client_tools, 'active', lambda: None)


def _request(text: str):
    return guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente=text, estensioni={}))


# --- last_run_failure ----------------------------------------------------------------------------

def test_errors_add_to_failures_in_the_last_run():
    history = [_r(EDIT_SRC), _r(f'pytest {T}', '========== 1 failed, 2 errors in 0.10s ==========')]
    assert vc.last_run_failure(history) == 'last run: 3 failed'


def test_nonzero_exit_without_summary_is_a_failed_run():
    history = [_r(EDIT_SRC), _r('python repro.py', 'value mismatch', 1)]
    assert vc.last_run_failure(history) == 'last run: 1 failed (exit 1)'


def test_runner_outside_the_script_pattern_is_a_measured_run():
    history = [_r(EDIT_SRC), _r('jest', 'Tests:       1 failed, 2 passed, 3 total')]
    assert vc.last_run_failure(history) == 'last run: 1 failed'


def test_test_file_written_while_restoring_the_stash_is_the_work_not_pre_existing():
    red = _run([(X, 'FAILED')], '1 failed')
    history = [_r(f'pytest {T} -v', red), _r(EDIT_SRC), _r(f"git stash pop && sed -i 's/a/b/' {T}"),
               _r(f'pytest {T} -v', red)]
    assert vc.last_run_failure(history) == 'last run: 1 failed'


def test_later_script_with_exit_zero_supersedes_an_earlier_red_run():
    history = [_r(EDIT_SRC), _r(f'pytest {T}', _run([(X, 'FAILED')], '1 failed')),
               _r('python check.py', 'all good', 0)]
    assert vc.last_run_failure(history) == ''


def test_legacy_text_uses_the_last_exit_status_line():
    history = [_r(EDIT_SRC), _r('bash retry.sh', 'first try\nexit 1\nsecond try\nexit 0')]
    assert vc.last_run_failure(history) == ''


def test_red_run_without_any_edit_is_reported():
    history = [_r(f'pytest {T}', _run([(X, 'FAILED')], '1 failed'))]
    assert vc.last_run_failure(history) == 'last run: 1 failed'


def test_red_run_with_failures_beyond_the_listed_pre_existing_ones_blocks():
    history = [_r(f'pytest {T}', _run([(X, 'FAILED')], '1 failed')), _r(EDIT_SRC),
               _r(f'pytest {T}', _run([(X, 'FAILED')], '3 failed'))]
    assert vc.last_run_failure(history) == 'last run: 3 failed'


def test_error_node_red_on_base_is_pre_existing_after_the_edit():
    red = _run([(X, 'ERROR')], '1 error')
    history = [_r(f'pytest {T}', red), _r(EDIT_SRC), _r(f'pytest {T}', red)]
    assert vc.last_run_failure(history) == ''


def test_run_the_engine_cleared_on_the_original_code_is_not_a_refusal(turn):
    red = _r(f'pytest {T}', _run([(X, 'FAILED')], '1 failed'))
    history = [_r(EDIT_SRC), red]
    turn['baseline_cleared_runs'] = [[vc._red_key(red), 1]]
    assert vc.last_run_failure(history) == ''


# --- weakened_evidence ---------------------------------------------------------------------------

def _red_wide() -> list[dict[str, Any]]:
    return [_r(EDIT_SRC), _r(f'pytest {T}', _run([(X, 'FAILED'), (Y, 'PASSED'), (Z, 'PASSED')], '1 failed, 2 passed'))]


def test_traceback_without_summary_is_weakened_evidence():
    history = [_r(EDIT_SRC), _r(f'pytest {T}', 'Traceback (most recent call last):\nImportError: boom')]
    assert vc.weakened_evidence(history).startswith('weakened evidence: ')


def test_unfiltered_run_without_paths_clears_a_red_file():
    assert vc.weakened_evidence(_red_wide() + [_r('pytest', '========== 3 passed in 0.10s ==========')]) == ''


def test_filtered_green_run_does_not_clear_even_with_as_many_cases():
    history = _red_wide() + [_r(f'pytest {T} -k other', '========== 3 passed in 0.10s ==========')]
    assert vc.weakened_evidence(history) != ''


def test_directory_prefix_is_not_a_covering_path():
    history = [_r(EDIT_SRC), _r('pytest tests/test_ab.py', '========== 1 failed in 0.10s =========='),
               _r('pytest tests/test_a', '========== 5 passed in 0.10s ==========')]
    assert vc.weakened_evidence(history) != ''


def test_green_base_run_listed_by_the_engine_does_not_cover_unlisted_nodes():
    history = [_r('pytest tests', '========== 3 passed in 0.10s =========='), _r(EDIT_SRC),
               _r(f'pytest {T}', _run([(X, 'FAILED')], '1 failed'))]
    assert 'never run on the original code' not in vc.weakened_evidence(history)


def test_filtered_base_run_covers_nothing():
    history = [_r('pytest tests -k foo', '========== 3 passed in 0.10s =========='), _r(EDIT_SRC),
               _r(f'pytest {T}', _run([(X, 'FAILED')], '1 failed'))]
    assert 'never run on the original code' in vc.weakened_evidence(history)


def test_stashed_base_run_red_with_the_same_failures_clears():
    after = _run([(X, 'FAILED')], '2 failed')
    base = _run([(X, 'FAILED'), (Y, 'FAILED')], '2 failed')
    history = [_r(EDIT_SRC), _r(f'pytest {T}', after), _r(f'git stash && pytest {T}; git stash pop', base)]
    assert vc.weakened_evidence(history) == ''


def test_stashed_base_run_of_a_script_does_not_open_an_objection():
    history = [_r(EDIT_SRC), _r('python check.py', '2/2 passed'),
               _r('git stash && python check.py; git stash pop', '0/2 passed, 2 failed')]
    assert vc.weakened_evidence(history) == ''


def test_script_red_run_as_wide_replaces_the_earlier_one():
    history = [_r(EDIT_SRC), _r('python check.py', '1/2 passed, 1 failed'),
               _r('python check.py --verbose', '0/2 passed, 2 failed')]
    assert '2 failed of 2' in vc.weakened_evidence(history)


def test_script_green_run_as_wide_clears():
    history = [_r(EDIT_SRC), _r('python check.py', '1/2 passed, 1 failed'), _r('python check.py', '2/2 passed')]
    assert vc.weakened_evidence(history) == ''


def test_pytest_red_run_as_wide_replaces_the_earlier_one():
    history = _red_wide() + [_r(f'pytest {T} -v', _run([(X, 'FAILED'), (Y, 'FAILED')], '2 failed, 1 passed'))]
    assert '2 failed of 3' in vc.weakened_evidence(history)


def test_same_scope_green_run_with_fewer_cases_does_not_clear():
    history = _red_wide() + [_r(f'pytest {T}', '========== 2 passed in 0.10s ==========')]
    assert vc.weakened_evidence(history) != ''


def test_run_that_collected_no_case_does_not_clear():
    history = _red_wide() + [_r('pytest', '========== no tests ran in 0.01s ==========')]
    assert vc.weakened_evidence(history) != ''


def test_green_run_on_the_stashed_base_does_not_clear():
    history = _red_wide() + [_r(f'git stash && pytest {T}; git stash pop', '========== 3 passed in 0.10s ==========')]
    assert vc.weakened_evidence(history) != ''


def test_unlisted_failures_never_ask_for_a_baseline_run():
    history = [_r(EDIT_SRC), _r(f'pytest {T}', _run([(X, 'FAILED')], '3 failed'))]
    result = vc.weakened_evidence(history)
    assert 'never run on the original code' not in result and 'no later run of the same scope is green' in result


def test_failure_of_a_base_pass_never_asks_for_a_baseline_run():
    history = [_r(f'pytest {T} -v -k test_y', _run([(Y, 'PASSED')], '1 passed')), _r(EDIT_SRC),
               _r(f'pytest {T}', _run([(X, 'FAILED'), (Y, 'FAILED')], '2 failed'))]
    assert 'never run on the original code' not in vc.weakened_evidence(history)


# --- test_edit_gap -------------------------------------------------------------------------------

def _diff(*lines: str) -> str:
    return f'diff --git a/{T} b/{T}\n--- a/{T}\n+++ b/{T}\n@@ -1,2 +1,2 @@\n' + '\n'.join(lines) + '\n'


_CHANGED = _diff('-    assert f() == 1', '+    assert f() == 2')
EDIT_TEST = f"sed -i 's/== 1/== 2/' {T}"


def test_changed_test_file_run_after_the_last_edit_closes_the_gap():
    assert vc.test_edit_gap(_CHANGED, [_r(EDIT_TEST), _r(f'pytest {T}', '========== 3 passed in 0.10s ==========')]) == ''


def test_run_with_the_patch_stashed_does_not_verify_a_changed_test_file():
    history = [_r(EDIT_TEST), _r('git stash'), _r(f'pytest {T}', '========== 3 passed in 0.10s ==========')]
    assert vc.test_edit_gap(_CHANGED, history).startswith('DONE rejected')


def test_filtered_run_does_not_verify_a_changed_test_file():
    history = [_r(EDIT_TEST), _r(f'pytest {T} -k one', '========== 1 passed in 0.10s ==========')]
    assert vc.test_edit_gap(_CHANGED, history).startswith('DONE rejected')


def test_run_before_the_last_edit_does_not_verify_a_changed_test_file():
    history = [_r(EDIT_TEST), _r(f'pytest {T}', '========== 3 passed in 0.10s =========='), _r(EDIT_TEST)]
    assert vc.test_edit_gap(_CHANGED, history).startswith('DONE rejected')


@pytest.mark.parametrize('lines', [
    ('-    assert f() == 1', '+    pytest.skip("flaky")'),
    ('-    assert f() == 1', '+    if flaky:', '+        return'),
    ('-def test_x():', '+@pytest.mark.skip(reason="x")', '+def test_x():', '+    assert f() == 1'),
])
def test_added_suppression_of_an_existing_check_is_rejected(lines):
    history = [_r(EDIT_TEST), _r(f'pytest {T}', '========== 3 passed in 0.10s ==========')]
    assert 'changes executability' in vc.test_edit_gap(_diff(*lines), history)


def test_requested_test_exclusion_permits_a_skip():
    history = [_r(EDIT_TEST), _r(f'pytest {T}', '========== 3 passed in 0.10s ==========')]
    token = _request('Please skip the flaky network test on CI.')
    try:
        assert vc.test_edit_gap(_diff('-    assert f() == 1', '+    pytest.skip("flaky")'), history) == ''
    finally:
        guardia_uscita._correnti.reset(token)


# --- regressions ---------------------------------------------------------------------------------

def _patched(state_x: str) -> list[dict[str, Any]]:
    return [_r(f'pytest {T} -v', _run([(X, 'PASSED')], '1 passed')), _r(EDIT_SRC),
            _r(f'pytest {T} -v', _run([(X, state_x)], '1 passed'))]


def test_base_failure_that_becomes_xfail_lost_coverage():
    history = [_r(f'pytest {T} -v', _run([(X, 'FAILED')], '1 failed')), _r(EDIT_SRC),
               _r(f'pytest {T} -v', _run([(X, 'XFAIL')], '1 xfailed'))]
    assert vc.regressions(history) == [X]


@pytest.mark.parametrize('state_x', ['ERROR', 'SKIPPED'])
def test_base_pass_that_errors_or_is_skipped_is_a_regression(state_x):
    assert vc.regressions(_patched(state_x)) == [X]


def test_base_pass_deselected_from_a_complete_listing_is_a_regression():
    history = [_r(f'pytest {T} -v', _run([(X, 'PASSED'), (Y, 'PASSED')], '2 passed')), _r(EDIT_SRC),
               _r(f'pytest {T} -v', _run([(Y, 'PASSED')], '1 passed, 1 deselected'))]
    assert vc.regressions(history) == [X]


def test_more_omitted_cases_than_deselected_are_not_identified():
    history = [_r(f'pytest {T} -v', _run([(X, 'PASSED'), (Y, 'PASSED'), (Z, 'PASSED')], '3 passed')), _r(EDIT_SRC),
               _r(f'pytest {T} -v', _run([(Y, 'PASSED')], '1 passed, 1 deselected'))]
    assert vc.regressions(history) == []


def test_newest_complete_listing_decides_a_vanished_case():
    history = [_r(f'pytest {T} -v', _run([(X, 'PASSED'), (Y, 'PASSED')], '2 passed')), _r(EDIT_SRC),
               _r(f'pytest {T} -v', _run([(Y, 'PASSED')], '1 passed')), _r(EDIT_SRC),
               _r(f'pytest {T} -v', _run([(X, 'PASSED'), (Y, 'PASSED')], '2 passed'))]
    assert vc.regressions(history) == []


def test_listing_with_deselected_cases_is_not_complete():
    history = [_r(EDIT_SRC), _r(f'pytest {T} -v', _run([(Y, 'PASSED')], '1 passed, 1 deselected'))]
    assert vc._vanished(history, {X, Y}) == set()


def test_truncated_listing_is_not_complete():
    history = [_r(EDIT_SRC), _r(f'pytest {T} -v', _run([(Y, 'PASSED')], '3 passed'))]
    assert vc._vanished(history, {X, Y}) == set()


# --- removed_checks ------------------------------------------------------------------------------

def test_check_red_on_base_is_never_a_removed_check():
    history = [_r(f'pytest {T} -v', _run([(X, 'FAILED'), (Y, 'PASSED')], '1 failed, 1 passed')),
               _r(f"cat > {T} << 'EOF'\ndef test_y():\n    pass\nEOF")]
    assert vc.removed_checks(history) == []


def test_complete_run_before_the_rewrite_does_not_prove_a_removal():
    history = [_r(f'pytest {T} -v', _run([(X, 'PASSED'), (Y, 'PASSED')], '2 passed')), _r(EDIT_SRC),
               _r(f'pytest {T} -v', _run([(Y, 'PASSED')], '1 passed')), _r(EDIT_TEST)]
    assert vc.removed_checks(history) == []


def test_complete_run_on_the_stashed_base_does_not_prove_a_removal():
    history = [_r(f'pytest {T} -v', _run([(X, 'PASSED'), (Y, 'PASSED')], '2 passed')), _r(EDIT_SRC),
               _r(EDIT_TEST), _r(f'git stash && pytest {T} -v; git stash pop', _run([(Y, 'PASSED')], '1 passed'))]
    assert vc.removed_checks(history) == []


# --- completion verdict --------------------------------------------------------------------------

def _weakened_only() -> list[dict[str, Any]]:
    return _red_wide() + [_r(f'pytest {T} -k test_x', '========== 1 passed, 2 deselected in 0.10s ==========')]


def test_completion_failure_reports_weakened_evidence_when_the_last_run_is_green():
    assert vc.completion_failure(_weakened_only(), '').startswith('weakened evidence:')


def test_completion_failure_reports_a_regression_without_a_red_run():
    assert 'FACT: passed on the unmodified base' in vc.completion_failure(_patched('SKIPPED'), '')


def test_completion_notice_presents_the_same_objection_once():
    state: dict[str, Any] = {}
    history = _weakened_only()
    assert vc.completion_notice(history, '', state) != ''
    assert vc.completion_notice(history, '', state) == ''
    assert vc.completion_notice(history + [_r('python other.py', 'ok')], '', state) == ''


def test_completion_notice_presents_it_again_after_a_new_source_edit():
    state: dict[str, Any] = {}
    history = _weakened_only()
    assert vc.completion_notice(history, '', state) != ''
    assert vc.completion_notice(history + [_r("sed -i 's/2/3/' src/m.py")], '', state) != ''


def test_completion_notice_returns_when_an_edit_replaces_a_write_outside_tracked_source():
    state: dict[str, Any] = {}
    created = {**_r('echo {} > schema.json'), 'tracked_source_unchanged': True}
    history = [created, *(r for r in _weakened_only() if 'src/' not in str(r['argomenti']))]
    failure = 'last run: 1 failed'
    assert vc.completion_notice(history, '', state, failure=failure) == failure
    assert vc.completion_notice(history, '', state, failure=failure) == ''
    edited = [created, _r("sed -i 's/2/3/' src/m.py"), *history[1:]]
    assert vc.completion_notice(edited, '', state, failure=failure) == failure


def test_open_objection_is_shortened():
    text = vc.open_completion_objection('x ' * 1000)
    assert text.endswith(' …') and len(text) < len(vc.OPEN_COMPLETION_OBJECTION) + 640


def test_regression_gap_only_answers_a_pre_existing_claim():
    history = _patched('SKIPPED')
    assert vc.regression_gap(history, 'All done, tests green.') == ''
    assert vc.regression_gap(history, 'The remaining failure is pre-existing.').startswith('FACT:')


# --- Ciclope: progress, stalls, course changes ---------------------------------------------------

def _state(steps: int = 1, **extra: Any) -> dict[str, Any]:
    return {'storia_chiamate': [{'strumento': 'bash', 'argomenti': {'command': 'ls'}, 'esito': ''}] * steps, **extra}


def test_first_progress_judgment_stands():
    assert cg.progress_needs_artefact(_state(3), Verdetto(AVANZA, 'ok')).uscita == AVANZA


def test_edit_at_the_previous_judgment_is_not_new_progress():
    state = _state(5, ciclope_verdict_step=5, ciclope_last_edit=5)
    state['storia_chiamate'] = state['storia_chiamate'] * 2
    assert cg.progress_needs_artefact(state, Verdetto(AVANZA, 'ok')).uscita == GIRA_A_VUOTO


def test_a_run_since_the_previous_judgment_is_progress():
    state = _state(8, ciclope_verdict_step=5, ciclope_last_run=7)
    assert cg.progress_needs_artefact(state, Verdetto(AVANZA, 'ok')).uscita == AVANZA


_REASON = 'The worker has not yet edited src/parser.py and keeps reading the same file.'


def test_third_same_stalled_reason_changes_course(turn):
    outcomes = [cg.repeated_stall_course(Verdetto(GIRA_A_VUOTO, _REASON), 9).uscita for _ in range(3)]
    assert outcomes == [GIRA_A_VUOTO, GIRA_A_VUOTO, CAMBIA_STRADA]


def test_changed_course_takes_the_step_when_the_judge_cites_none(turn):
    for _ in range(2):
        cg.repeated_stall_course(Verdetto(GIRA_A_VUOTO, _REASON), 9)
    verdict = cg.repeated_stall_course(Verdetto(GIRA_A_VUOTO, _REASON), 9)
    assert verdict.riferimenti == (9,) and 'not done yet: edited src/parser.py' in verdict.attempt


def test_different_reason_restarts_the_stall_count(turn):
    other = 'Installation keeps failing offline: pip cannot reach the index at all.'
    outcomes = [cg.repeated_stall_course(Verdetto(GIRA_A_VUOTO, text), 9).uscita for text in (_REASON, other, _REASON)]
    assert outcomes == [GIRA_A_VUOTO] * 3


def test_progress_between_stalls_restarts_the_count(turn):
    for verdict in (Verdetto(GIRA_A_VUOTO, _REASON), Verdetto(GIRA_A_VUOTO, _REASON), Verdetto(AVANZA, 'edited')):
        cg.repeated_stall_course(verdict, 9)
    assert cg.repeated_stall_course(Verdetto(GIRA_A_VUOTO, _REASON), 9).uscita == GIRA_A_VUOTO


def test_same_reason_tolerates_a_small_rewording_only():
    assert cg._same_reason(_REASON, _REASON.replace('keeps reading', 'is still reading'))
    assert not cg._same_reason(_REASON, 'The worker has not yet run the tests of src/lexer.py after the edit.')


def test_stall_run_counts_course_changes_and_resets_on_progress(turn):
    runs = [cg.stall_run(Verdetto(outcome, 'r')) for outcome in
            (GIRA_A_VUOTO, CAMBIA_STRADA, NON_CE_LA_FACCIAMO, AVANZA, GIRA_A_VUOTO)]
    assert runs == [1, 2, 3, 0, 1]


# --- Ciclope: observe ------------------------------------------------------------------------------

def _observe(state: dict[str, Any], verdict: Verdetto, command: str = 'ls src', output: str = '') -> str:
    state['storia_chiamate'].append({'strumento': 'bash', 'argomenti': {'command': command}, 'esito': output})
    return cg.observe(state, {'command': command}, output, True, lambda signal: verdict)


def test_fourth_judgment_without_progress_goes_to_the_planner(turn, monkeypatch):
    monkeypatch.setattr(config, 'DEDALO_SANDBOX', False)
    state: dict[str, Any] = {'storia_chiamate': []}
    for n in range(3):
        _observe(state, Verdetto(GIRA_A_VUOTO, f'stalled for reason number {n} ' + 'x' * n * 30))
        assert 'completion_review' not in turn
    _observe(state, Verdetto(GIRA_A_VUOTO, 'yet another unrelated reason, ' + 'y' * 120))
    assert turn['completion_review']['reason'] == 'repeated_stalled'


def test_caged_worker_is_stopped_at_the_second_stalled_warning(monkeypatch):
    # Outside a turn only the run's own warning count can stop the worker.
    from agno.exceptions import StopAgentRun

    monkeypatch.setattr(config, 'DEDALO_SANDBOX', True)
    state: dict[str, Any] = {'storia_chiamate': []}
    assert '[Ciclope warns]' in _observe(state, Verdetto(GIRA_A_VUOTO, 'first reason about the lexer'))
    with pytest.raises(StopAgentRun):
        _observe(state, Verdetto(GIRA_A_VUOTO, 'a different reason, about the installation ' + 'z' * 80))


def test_caged_worker_course_changes_never_hand_off_to_the_planner(turn, monkeypatch):
    monkeypatch.setattr(config, 'DEDALO_SANDBOX', True)
    state: dict[str, Any] = {'storia_chiamate': []}
    for n in range(3):
        _observe(state, _order(riferimenti=(), stop=f'Stop course number {n}.', attempt=f'Try plan number {n}.'))
    _observe(state, Verdetto(GIRA_A_VUOTO, 'stalled once'))
    assert 'completion_review' not in turn


def test_second_ignored_order_starts_the_review(turn, monkeypatch):
    from kairos.extensions.daimones.core.ciclope import ciclope

    monkeypatch.setattr(ciclope, 'check_order', lambda order, steps: Verdetto('ignored', 'kept reading'))
    state: dict[str, Any] = {'storia_chiamate': [], 'ciclope_order_step': 0,
                             'ciclope_order': {'stop': 's', 'try': 't', 'references': [1], 'reason': 'r'}}
    _observe(state, Verdetto(AVANZA, 'unused'), command='python a.py')
    assert 'completion_review' not in turn
    _observe(state, Verdetto(AVANZA, 'unused'), command='python b.py')
    assert turn['completion_review']['reason'] == 'ciclope_order_ignored'


def test_third_looks_done_without_an_edit_starts_the_closing_review(turn):
    state: dict[str, Any] = {'storia_chiamate': []}
    for _ in range(2):
        _observe(state, Verdetto(SEMBRA_FATTO, 'all verified', riferimenti=(1,)))
    assert 'completion_review' not in turn
    _observe(state, Verdetto(SEMBRA_FATTO, 'all verified', riferimenti=(1,)))
    assert turn['completion_review']['reason'] == 'repeated_looks_done'


def test_an_edit_between_looks_done_restarts_the_streak(turn):
    state: dict[str, Any] = {'storia_chiamate': []}
    _observe(state, Verdetto(SEMBRA_FATTO, 'all verified', riferimenti=(1,)))
    _observe(state, Verdetto(SEMBRA_FATTO, 'all verified', riferimenti=(1,)))
    _observe(state, Verdetto(SEMBRA_FATTO, 'all verified', riferimenti=(1,)), command="sed -i 's/a/b/' src/m.py")
    assert 'completion_review' not in turn


def test_looks_done_against_a_red_run_is_recorded_as_progress(turn):
    state: dict[str, Any] = {'storia_chiamate': []}
    _observe(state, Verdetto(AVANZA, 'editing'), command=EDIT_SRC)
    _observe(state, Verdetto(SEMBRA_FATTO, 'all verified', riferimenti=(2,)), command=f'pytest {T}',
             output=_run([(X, 'FAILED')], '1 failed'))
    record = state['verdetti_ciclope'][-1]
    assert record['outcome'] == AVANZA and 'last run: 1 failed' in record['reason']


# --- Ciclope: wake signals -------------------------------------------------------------------------

def _wake(state: dict[str, Any], command: str, output: str = '') -> str:
    state.setdefault('storia_chiamate', []).append({'strumento': 'bash', 'argomenti': {'command': command}, 'esito': output})
    return cg.wake_signal(state, {'command': command}, output)


def test_restore_of_staged_and_worktree_is_a_restoration():
    state: dict[str, Any] = {'ciclope_modified_paths': {'src/a.py'}}
    assert 'file restoration' in _wake(state, 'git restore --staged --worktree src/a.py')
    assert 'file restoration' not in _wake(state, 'git restore --staged src/a.py')


def test_a_writing_command_is_an_edit_not_a_run():
    state: dict[str, Any] = {}
    _wake(state, "python -c \"open('src/a.py','w').write('x')\"")
    assert 'ciclope_last_run' not in state and state['ciclope_last_edit'] == 1


@pytest.mark.parametrize('path', ['/tmp/scratch.py', '/tmp'])
def test_scratch_write_outside_the_repository_is_not_an_edit(path):
    state: dict[str, Any] = {}
    _wake(state, f'echo x > {path}')
    assert 'ciclope_last_edit' not in state


def test_unknown_client_root_keeps_an_absolute_path_in_the_repository():
    assert cg._repository_path('/srv/users/someone/project/src/a.py') is True


def test_three_failed_actions_in_a_row_wake_the_judge():
    state: dict[str, Any] = {}
    signals = [_wake(state, f'pip install pkg{n}', 'ERROR: no network') for n in range(4)]
    assert ['three consecutive failed actions' in s for s in signals] == [False, False, True, False]


def test_same_command_three_times_wakes_the_judge():
    state: dict[str, Any] = {}
    signals = [_wake(state, 'python run.py') for _ in range(3)]
    assert ['same command' in s for s in signals] == [False, False, True]


def test_same_read_twice_wakes_the_judge():
    state: dict[str, Any] = {}
    signals = [_wake(state, 'cat src/a.py') for _ in range(2)]
    assert ['same read repeated' in s for s in signals] == [False, True]


def test_no_edit_interval_wakes_on_the_interval_step(monkeypatch):
    monkeypatch.setattr(config, 'CICLOPE_PASSI_SENZA_EDIT', 3)
    state: dict[str, Any] = {}
    signals = [_wake(state, f'ls dir{n}') for n in range(3)]
    assert ['3 steps without recorded file modification' in s for s in signals] == [False, False, True]


def test_git_apply_check_is_not_a_write():
    assert not cg.writes_files('bash', {'command': 'git apply --check fix.patch'})
    assert cg.writes_files('bash', {'command': 'git apply fix.patch'})


# --- Ciclope: orders -------------------------------------------------------------------------------

def _order(**changes: Any) -> Verdetto:
    fields = {'uscita': CAMBIA_STRADA, 'motivo': 'stuck', 'riferimenti': (3,),
              'stop': 'Stop rereading the parser.', 'attempt': 'Run pytest tests/test_parser.py.'}
    fields.update(changes)
    return Verdetto(**fields)


def test_same_order_is_delivered_once():
    state = _state(4)
    assert cg.accept_order(state, _order()) != ''
    assert cg.accept_order(state, _order()) == ''


def test_order_without_references_is_not_delivered():
    assert cg.accept_order(_state(4), _order(riferimenti=())) == ''


def test_order_whose_stop_continues_the_work_is_not_delivered():
    stop = 'Continue editing the parser.'
    assert source_recovery.continues_work(stop)
    assert cg.accept_order(_state(4), _order(stop=stop)) == ''


def test_substitution_or_a_real_command_is_not_a_noop_step():
    assert cg._noop_step({'tool': 'bash', 'arguments': {'command': 'echo hi; sleep 1'}})
    assert not cg._noop_step({'tool': 'bash', 'arguments': {'command': 'echo $(rm -rf build)'}})
    assert not cg._noop_step({'tool': 'bash', 'arguments': {'command': 'echo hi; python run.py'}})


def _ordered_state() -> dict[str, Any]:
    state = _state(3, ciclope_order={'stop': 's', 'try': 't', 'references': [1], 'reason': 'r'},
                   ciclope_order_step=1, ciclope_ignored=1)
    state['storia_chiamate'] = [{'strumento': 'bash', 'argomenti': {'command': f'python step{n}.py'}, 'esito': ''}
                                for n in range(3)]
    return state


def test_executed_order_without_a_new_diff_is_ignored(monkeypatch):
    from kairos.extensions.daimones.core.ciclope import ciclope

    monkeypatch.setattr(ciclope, 'check_order', lambda order, steps: Verdetto('executed', 'done'))
    monkeypatch.setattr(source_recovery, 'has_new_diff', lambda state: False)
    state = _ordered_state()
    assert cg.check_order(state).uscita == 'ignored' and state['ciclope_ignored'] == 2


def test_executed_order_with_a_diff_closes_it_and_resets_the_ignored_count(monkeypatch):
    from kairos.extensions.daimones.core.ciclope import ciclope

    monkeypatch.setattr(ciclope, 'check_order', lambda order, steps: Verdetto('executed', 'done'))
    monkeypatch.setattr(source_recovery, 'has_new_diff', lambda state: True)
    state = _ordered_state()
    assert cg.check_order(state).uscita == 'executed'
    assert state['ciclope_ignored'] == 0 and 'ciclope_order' not in state


def test_declared_check_without_its_marker_falls_back_to_the_recorded_writes(monkeypatch):
    monkeypatch.setattr(client_tools, 'cached_diff_probe', lambda command: 'python: not found')
    token = _request('## Interface\n\nName: connect\n')
    try:
        assert cg.declared_but_absent({'ciclope_written_text': 'def connect(host):'}) == []
    finally:
        guardia_uscita._correnti.reset(token)


def _near_step_cap(monkeypatch, command: str) -> dict[str, Any]:
    """One recorded step, three client steps left: `_final_steps_order` must decide."""
    bridge = client_tools.ClientBridge(tools=[])
    bridge.remaining_steps = 3
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    return {'storia_chiamate': [{'strumento': 'bash', 'argomenti': {'command': command}, 'esito': ''}],
            'ciclope_last_edit': 1}


def test_edit_then_test_in_the_same_step_counts_as_tested(monkeypatch):
    state = _near_step_cap(monkeypatch, "sed -i 's/a/b/' src/m.py && pytest tests/test_m.py")
    assert cg._final_steps_order(state) == ''


def test_test_then_edit_in_the_same_step_still_asks_for_tests(monkeypatch):
    state = _near_step_cap(monkeypatch, "pytest tests/test_m.py && sed -i 's/a/b/' src/m.py")
    order = cg._final_steps_order(state)
    assert 'after the last test run (step 1)' in order and 'Next: run the tests' in order
