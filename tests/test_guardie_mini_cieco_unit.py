"""Blind tests for two small guard cures (22/12), written from the case description only.

1. The course change after three identical stalled judgments keeps a file name or version intact
   in the next-step order; a sentence-ending period still ends the captured phrase.
2. Near the client step cap, an edit and a test run in the same recorded step count as tested
   when the command runs the edit first, as untested when it runs the tests first, and as tested
   when the command text does not show the order.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from kairos.core import client_tools, guardia_uscita
from kairos.core import verifica_completamento as vc
from kairos.core.ciclo import CAMBIA_STRADA, GIRA_A_VUOTO, Verdetto
from kairos.extensions.daimones.core.ciclope import ciclope_guard as cg


@pytest.fixture(autouse=True)
def turn():
    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente='', estensioni={}))
    try:
        yield guardia_uscita.stato_estensioni()
    finally:
        guardia_uscita._correnti.reset(token)


def _course_change(reason: str) -> Verdetto:
    for _ in range(2):
        assert cg.repeated_stall_course(Verdetto(GIRA_A_VUOTO, reason), 4).uscita == GIRA_A_VUOTO
    verdict = cg.repeated_stall_course(Verdetto(GIRA_A_VUOTO, reason), 4)
    assert verdict.uscita == CAMBIA_STRADA
    return verdict


# --- 1. next-step order keeps file names and versions ---------------------------------------------

def test_course_change_order_keeps_the_file_extension():
    verdict = _course_change('The worker has not yet edited src/parser.py and keeps reading.')
    assert 'edited src/parser.py' in verdict.attempt


def test_course_change_order_ends_the_phrase_at_the_sentence_period():
    verdict = _course_change('The worker has not yet edited src/parser.py and keeps reading.')
    assert verdict.attempt.endswith('edited src/parser.py and keeps reading.')
    assert '..' not in verdict.attempt


def test_course_change_order_keeps_a_dotted_version():
    verdict = _course_change('The worker did not pin requests to version 2.31.0 before running.')
    assert 'pin requests to version 2.31.0 before running.' in verdict.attempt
    assert '..' not in verdict.attempt


def test_course_change_order_stops_at_a_period_followed_by_a_new_sentence():
    verdict = _course_change('The worker has not yet edited src/parser.py. It keeps reading the tests.')
    assert 'edited src/parser.py' in verdict.attempt
    assert 'It keeps reading' not in verdict.attempt


# --- 2. edit and test run in the same recorded step ------------------------------------------------

T = 'tests/test_a.py'
EDIT = "sed -i 's/1/2/' src/m.py"


def _r(command: str, output: str = '') -> dict[str, Any]:
    return vc.execution_record('bash', {'command': command}, output)


def _final_order(monkeypatch, commands: list[str], last_edit: int) -> str:
    monkeypatch.setattr(client_tools, 'active', lambda: SimpleNamespace(remaining_steps=2))
    state = {'storia_chiamate': [_r(command, '1 passed') for command in commands], 'ciclope_last_edit': last_edit}
    return cg._final_steps_order(state)


def test_edit_then_tests_in_one_step_counts_as_tested(monkeypatch):
    order = _final_order(monkeypatch, ['ls', f'{EDIT} && pytest {T}'], last_edit=2)
    assert order == ''


def test_tests_then_edit_in_one_step_still_asks_for_the_tests(monkeypatch):
    order = _final_order(monkeypatch, ['ls', f'pytest {T} && {EDIT}'], last_edit=2)
    assert 'run the tests' in order


def test_same_step_without_visible_order_counts_as_tested(monkeypatch):
    order = _final_order(monkeypatch, ['ls', f'pytest {T}'], last_edit=2)
    assert order == ''


def test_edit_after_an_earlier_test_run_asks_for_the_tests(monkeypatch):
    order = _final_order(monkeypatch, [f'pytest {T}', EDIT], last_edit=2)
    assert 'run the tests' in order and 'step 1' in order


def test_test_run_after_the_edit_step_needs_no_order(monkeypatch):
    assert _final_order(monkeypatch, [EDIT, f'pytest {T}'], last_edit=1) == ''
