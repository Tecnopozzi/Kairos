"""Blind test for the request-command order riding the first NOT DONE correction (23/12).

Written from the case description only, without reading the cure. A client request holds a command
meant to be run (`git clone alice@box:/srv/repo.git`, host `box` resolves nowhere, the command only
reads). Round 1 never runs it as written; the judge's first verdict is NOT DONE for another gap (a
missing test). The correction of that round must also carry the order to run the request command as
written against this machine, and that order is the single send-back.
"""
from __future__ import annotations

import re

import pytest

from kairos import config
from kairos.core import client_tools, guardia_uscita, router_engine
from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge
# As in production: the real Dedalo loads before the turn.
import kairos.extensions.daimones.core.dedalo.dedalo  # noqa: F401

ORDER = 'commands meant to be run'
AS_WRITTEN = 'exactly as written against this machine'
ANY_REJECTION = 'DONE rejected'
COMMAND = 'git clone alice@box:/srv/repo.git'
PUSH = 'git push alice@box:/srv/repo.git main'
REMOTE = 'git clone git@prod.example.com:/srv/repo.git'
MISSING_TEST = 'Add a test for the remote setup in tests/test_remote.py.'


def _request(command: str) -> str:
    return ('Set up the remote so I can then run:\n\n```\n$ ' + command + '\n$ cd repo\n```\n\n'
            'The login part I will handle myself.')


def _run(command: str, output: str = 'ok') -> dict:
    return vc.execution_record('bash', {'command': command}, output)


@pytest.fixture()
def clean_registries(monkeypatch):
    from kairos.core import registries

    saved = registries._capture_state()
    registries._reset_all()
    yield registries
    monkeypatch.undo()
    registries._restore_state(saved)


def _register_daimones() -> None:
    from kairos.core import registries
    from kairos.core.schemas import Capability, DaimonSpec, Result

    registries.register_daimon(DaimonSpec(
        name='dedalo', nickname='Dedalo', description='Writes code and files.', match_patterns=(r'code',),
        tools=('execute_task', 'run_command', 'deliver_file'), system_prompt='HAT-DEDALO',
        handle=lambda task, _ctx: Result(task.id, 'ok', 'done'), strumenti_che_scrivono=('scrivi_file',),
        capabilities=(Capability('execute_task', 'Writes files.', {'nome': 'str'}),
                      Capability('run_command', 'Runs commands.', {'nome': 'str', 'comando': 'str'}),
                      Capability('deliver_file', 'Delivers a file.', {'percorso': 'str'}))))
    registries.register_daimon(DaimonSpec(
        name='demiurgo', nickname='the Demiurge', description='Judges technical work.', match_patterns=(),
        tools=(), system_prompt='HAT-DEMIURGO', handle=lambda task, _ctx: Result(task.id, 'ok', 'done')))


def _with_analysis(execute):
    def wrapped(system: str, task: str, phase: str) -> str:
        if phase == 'C:demiurgo' and system.startswith(router_engine._ANALISI_DEMIURGO[:40]):
            return 'KIND: code fix\nCONTEXT: none\nUSER: none'
        return execute(system, task, phase)
    return wrapped


PLACES = {'box': 'unresolved', 'prod.example.com': 'remote'}


def _probe(command: str) -> str:
    return ''.join(f'[kairos] host {h} {PLACES[h]}\n'
                   for h in re.findall(r"_k_p '?([^';\s]+)'?;", command) if h in PLACES)


NOT_DONE = ('OUTCOME: NOT DONE\nSIGNAL: no test covers the remote setup\nHYPOTHESIS: the setup is untested\n'
            'DEDALO_TASK: ' + MISSING_TEST)
DONE = 'OUTCOME: DONE\nSIGNAL: the remote is set up and tested\nHYPOTHESIS: verified\nDEDALO_TASK: none'


def _turn(monkeypatch, *, command: str = COMMAND, steps: int = 8, bridge_on: bool = True,
          first_history: list[dict] | None = None, later_history: list[dict] | None = None):
    """Round 1 leaves the request command unrun; judge: NOT DONE (missing test), then DONE."""
    _register_daimones()
    for key, value in {'DEMIURGO_CORREGGE_DEDALO': True, 'DEMIURGO_SCRIVE_PROMPT': False,
                       'DEDALO_PRIMA_STESURA': False, 'DEDALO_FRESCO_PRIMA': False}.items():
        monkeypatch.setattr(config, key, value, raising=False)
    monkeypatch.setattr('kairos.extensions.observability.dedalo_esecuzioni.restore_broken_build', lambda: [])
    monkeypatch.setattr(router_engine, '_client_probe', _probe)
    monkeypatch.setattr(judge, 'save_log', lambda *a: None)
    bridge = client_tools.ClientBridge([])
    bridge.remaining_steps = steps
    bridge.completion_state['completion_reproduction_warned'] = True
    monkeypatch.setattr(client_tools, 'active', lambda: bridge if bridge_on else None)
    monkeypatch.setattr(client_tools, 'protected', lambda: False)
    phases: list[str] = []
    judged: list[str] = []
    workers: list[str] = []
    finals: list[str] = []

    def execute(system: str, task: str, phase: str) -> str:
        phases.append(phase)
        assert len(phases) < 40, phases
        if phase == 'orientamento':
            return 'HANDOFF dedalo: set up the remote'
        if phase == 'C:dedalo':
            workers.append(task)
            bridge.completed_calls += 1
            bridge.remaining_steps = max(0, bridge.remaining_steps - 1)
            state = guardia_uscita.stato_estensioni()
            first = len(workers) == 1
            state['completion_history'] = (
                (first_history or [_run('git clone /srv/repo.git /tmp/c')]) if first
                else (later_history or [_run('git clone /srv/repo.git /tmp/c'), _run('pytest tests/test_remote.py')]))
            guardia_uscita.registra_stato_lavoro('dedalo', '/srv/repo.git', True)
            guardia_uscita.registra_run('dedalo', 'ok', [{
                'nome': 'terminal', 'argomenti': {'command': 'git ls-remote /srv/repo.git'},
                'risultato': 'exit_code=0\nHEAD refs/heads/main', 'exit_code': 0}])
            return 'SUMMARY: the remote is set up.' if first else 'SUMMARY: the remote is set up, test added.'
        if phase == 'C:demiurgo':
            judged.append(task)
            return NOT_DONE if len(judged) == 1 else DONE
        if phase == 'D':
            finals.append(system + '\n' + task)
            return 'The remote is ready.'
        return 'Final answer.'

    answer = router_engine.esegui_turno(
        guscio_a='A', contesto='B', coda_volatile='NOW', richiesta=_request(command), prompt_empatico='D',
        sovracontesto='', cappello_c='C', cappello_d='D', esecutore=_with_analysis(execute),
        daimon_disponibili={'dedalo': 'HAT-DEDALO', 'demiurgo': 'HAT-DEMIURGO'}, daimon_eredita_ab=True)
    return answer, phases, judged, workers, finals, bridge


NOT_RUN = [_run('git clone /srv/repo.git /tmp/c'), _run('pytest tests/test_remote.py')]
RUN_AFTER_ORDER = [_run('git clone /srv/repo.git /tmp/c'), _run('pytest tests/test_remote.py'),
                   _run('git clone alice@localhost:/srv/repo.git /tmp/c2')]


def _has_order(text: str, command: str = COMMAND) -> bool:
    return (ORDER in text or AS_WRITTEN in text) and command in text


# --- 1. the order rides the first NOT DONE correction ------------------------------------------------

def test_1_first_not_done_correction_carries_the_order(monkeypatch, clean_registries):
    _answer, _phases, judged, workers, _finals, bridge = _turn(monkeypatch, later_history=RUN_AFTER_ORDER)
    assert judged and len(workers) >= 2, 'premise: NOT DONE then a correction round'
    correction = workers[1]
    assert MISSING_TEST in correction, 'premise: the judge gap reaches the worker'
    assert _has_order(correction), correction
    assert 'localhost' in correction, 'this machine stands in for the host that resolves nowhere'
    assert bridge.completion_state.get('request_command_order_given')


# --- 2. that order is the single send-back -----------------------------------------------------------

def test_2_budget_left_judge_decides_again_without_a_second_order(monkeypatch, clean_registries):
    answer, phases, _judged, workers, _finals, _bridge = _turn(monkeypatch, steps=8, later_history=NOT_RUN)
    second_worker = [i for i, p in enumerate(phases) if p == 'C:dedalo'][1]
    assert 'C:demiurgo' in phases[second_worker + 1:], 'the judge must decide again'
    assert sum(_has_order(w) for w in workers) == 1, [_has_order(w) for w in workers]
    assert sum(w.count(ORDER) + w.count(AS_WRITTEN) for w in workers) <= 2, 'no second order text appended'
    assert ANY_REJECTION not in answer


def test_2_no_budget_open_order_keeps_not_done(monkeypatch, clean_registries):
    answer, phases, _judged, workers, _finals, _bridge = _turn(monkeypatch, steps=2, later_history=NOT_RUN)
    assert len(workers) == 2
    assert answer.startswith('OUTCOME: NOT DONE'), answer
    assert COMMAND in answer, 'the honest outcome names the command'
    assert 'D' not in phases


# --- 3. the command run as written after the order: normal verdict, D delivers -----------------------

@pytest.mark.parametrize('steps', [2, 8])
def test_3_run_as_written_after_the_order_delivers(monkeypatch, clean_registries, steps):
    answer, phases, _judged, _workers, _finals, bridge = _turn(
        monkeypatch, steps=steps, later_history=RUN_AFTER_ORDER)
    assert bridge.completion_state.get('request_command_order_given'), 'premise: an order was given'
    assert ANY_REJECTION not in answer and 'never run' not in answer
    assert 'D' in phases, 'the normal verdict applies and D delivers'


# --- 4. negatives ------------------------------------------------------------------------------------

def _assert_no_order(workers: list[str], command: str, *, correction_only: bool = False) -> None:
    assert len(workers) >= 2, 'premise: NOT DONE then a correction round'
    assert MISSING_TEST in workers[1], 'premise: the judge gap reaches the worker'
    for w in workers[1:2] if correction_only else workers:
        assert not _has_order(w, command) and ORDER not in w and AS_WRITTEN not in w, w[-600:]


def test_4_another_real_machine_gets_no_order(monkeypatch, clean_registries):
    _a, _p, _j, workers, _f, bridge = _turn(monkeypatch, command=REMOTE)
    _assert_no_order(workers, REMOTE)
    assert not bridge.completion_state.get('request_command_order_given')


def test_4_write_against_a_host_that_resolves_nowhere_gets_no_order(monkeypatch, clean_registries):
    _a, _p, _j, workers, _f, bridge = _turn(monkeypatch, command=PUSH)
    _assert_no_order(workers, PUSH)
    assert not bridge.completion_state.get('request_command_order_given')


def test_4_no_client_bridge_gets_no_order(monkeypatch, clean_registries):
    _a, _p, _j, workers, _f, _bridge = _turn(monkeypatch, bridge_on=False)
    assert workers, 'premise: the worker ran'
    assert not any(ORDER in w or AS_WRITTEN in w for w in workers), workers


def test_4_command_already_run_as_written_gets_no_order(monkeypatch, clean_registries):
    ran = [_run('git clone alice@localhost:/srv/repo.git /tmp/c')]
    _a, _p, _j, workers, _f, _bridge = _turn(
        monkeypatch, first_history=ran, later_history=[*ran, _run('pytest tests/test_remote.py')])
    # Only the NOT DONE correction is in scope: a later DONE may still get the pre-existing final-run order.
    _assert_no_order(workers, COMMAND, correction_only=True)


# --- 5. D never sees the order -----------------------------------------------------------------------

def test_5_final_answer_material_never_holds_the_order(monkeypatch, clean_registries):
    answer, phases, _j, workers, finals, _bridge = _turn(monkeypatch, later_history=RUN_AFTER_ORDER)
    assert _has_order(workers[1]), 'premise: an order was sent to the worker'
    assert 'D' in phases and finals, 'premise: D delivered'
    assert not any(ORDER in f or AS_WRITTEN in f for f in finals), 'the order is the worker task, not D material'
    assert ORDER not in answer and AS_WRITTEN not in answer
