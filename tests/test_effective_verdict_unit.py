"""The worker reads the effective verdict once: material, system and instruction agree, through a real turn."""
from __future__ import annotations

import json
import math
import os
import re
import threading
from pathlib import Path

import pytest

from client_shell import PYTHON, client_env, run_sh
from kairos import config
from kairos.core import client_tools, daimon, router_engine
from kairos.core.verifica_completamento import CommandOutput
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge
from kairos.extensions.observability import dedalo_esecuzioni, traccia_gusci
from test_citation_recall_unit import CITATIONS, REQUEST, TOOL, pytestmark, workspace  # noqa: F401

UNCITED = 'OUTCOME: DONE\nSIGNAL: Both cases checked.\nHYPOTHESIS: none\nDEDALO_TASK: none'
ACCEPTED = (UNCITED + '\n' + CITATIONS, 0.99)
REASON = 'increment ignores negatives'
TASK = 'None of the tests cover negative input; add one in test_app.py.'
FALLBACK = 'Recheck the requested cases against the current diff.'

Reply = tuple[str, float | None]


def run_turn(repo: Path, replies: list[Reply], *, new_evidence: bool = False) -> tuple[list[str], list[str], int]:
    """Whole worker messages (system + instruction), judge instructions and client steps of one turn."""
    bridge = client_tools.ClientBridge(tools=[TOOL])
    tool = daimon._con_tetto(client_tools._function(bridge, TOOL['function']), {}, giudica=lambda _: None)
    workers: list[str] = []
    judges: list[str] = []

    def serve() -> None:
        while (event := bridge.outbox.get()) is not None:
            result = run_sh(json.loads(event[2])['command'], cwd=repo, capture_output=True,
                            text=True, env=client_env({**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}))
            bridge.inbox.put(CommandOutput(result.stdout + result.stderr, result.returncode))

    server = threading.Thread(target=serve, daemon=True)
    server.start()

    def model(system: str, instruction: str, phase: str) -> str:
        if phase == 'orientamento':
            return 'HANDOFF dedalo: update app.py'
        if phase == 'C:dedalo':
            workers.append(system + '\n=====\n' + instruction)
            if len(workers) == 1:
                tool(command='cat app.py test_app.py')
                check = f"{PYTHON} -c 'from app import increment; assert increment(0) == 1; assert increment(-2) == -1'"
                tool(command=check)
                tool(command="printf 'def increment(value):\\n    return value + 1\\n' > app.py")
                tool(command=check)
                tool(command=f'{PYTHON} -m pytest -o addopts="" -q -p no:cacheprovider test_app.py')
            elif new_evidence:
                tool(command=f'{PYTHON} -m pytest -o addopts="" -q -p no:cacheprovider '
                             f'--maxfail={len(workers)} test_app.py')
            else:
                tool(command='cat app.py')
            return 'SUMMARY: Updated increment and checked both cases.'
        if phase != 'C:demiurgo':
            return 'The update is complete.'
        if system.startswith(router_engine._ANALISI_DEMIURGO[:40]):
            return 'KIND: code change\nCONTEXT: none\nUSER: none'
        if judge.RESPONSE.get() is None:
            return 'HANDOFF dedalo: update app.py'
        judges.append(instruction)
        reply, p_done = replies[min(len(judges), len(replies)) - 1]
        if p_done is not None:
            judge.capture_response({'content': reply, 'completion_probabilities': [
                {'token': 'OUTCOME: '},
                {'token': 'DONE', 'top_logprobs': [
                    {'token': 'DONE', 'logprob': math.log(p_done)},
                    {'token': 'NOT', 'logprob': math.log(1 - p_done)}]},
                {'token': reply.removeprefix('OUTCOME: DONE')},
            ]})
        return reply

    token = client_tools.BRIDGE.set(bridge)
    traccia_gusci.inizia_turno('effective-verdict', 1)
    try:
        router_engine.esegui_turno(
            guscio_a='stable A', contesto='stable B', coda_volatile='stable date',
            richiesta=REQUEST, prompt_empatico='D', sovracontesto='',
            cappello_c='C', cappello_d='D', esecutore=model,
            daimon_disponibili={'dedalo': 'Worker', 'demiurgo': 'Judge'}, daimon_eredita_ab=True,
        )
    finally:
        client_tools.BRIDGE.reset(token)
        traccia_gusci.fine_turno()
        bridge.outbox.put(None)
        server.join(timeout=5)
    return workers, judges, bridge.completed_calls


def not_done(*fields: str) -> str:
    return '\n'.join(('OUTCOME: NOT DONE', 'SIGNAL: Negative input fails.', *fields))


def assert_coherent(message: str) -> None:
    """No standing DONE and no line that only says none, labelled or not."""
    assert not re.search(r'(?mi)^.*OUTCOME\W*DONE', message), message
    bare = [line for line in message.splitlines() if re.fullmatch(
        r'(?:[\W_]*[A-Z_]+[*_]*:)?[\W_]*(?:none|n/a)(?:\s+required|\s*\([^)]*\))?[\W_]*', line.strip(), re.I)]
    assert not bare, message
    assert not re.search(r'(?m)^SIGNAL:\s*$', message), message


NO_TASK: dict[str, Reply] = {
    'under-threshold': (f'{UNCITED}\n{CITATIONS}', 0.6),
    'under-threshold-none-required': (f'{UNCITED} required.\n{CITATIONS}', 0.6),
    'not-done-none': (not_done('HYPOTHESIS: none', 'DEDALO_TASK: None.'), None),
    'not-done-bold': (not_done('**HYPOTHESIS**: None.', '**DEDALO_TASK**: **None required.**'), None),
    'not-done-no-field': (not_done(), None),
    'not-done-reason-only': (not_done('HYPOTHESIS: ' + REASON), None),
}


@pytest.mark.parametrize('path', ['first', 'recall'])
@pytest.mark.parametrize('reply', NO_TASK.values(), ids=NO_TASK)
def test_without_a_task_the_worker_reads_one_neutral_fallback(workspace: Path, reply: Reply, path: str) -> None:
    replies = [reply] if path == 'first' else [(UNCITED, None), reply]
    workers, judges, steps = run_turn(workspace, [*replies, ACCEPTED])
    assert (len(workers), len(judges), steps) == (2, len(replies), 6)
    assert_coherent(workers[1])
    assert '[demiurgo] OUTCOME: NOT DONE' in workers[1]
    assert workers[1].count(FALLBACK) == 1
    assert workers[1].endswith(FALLBACK)
    for internal in ('DEDALO_TASK', 'HYPOTHESIS', 'demiurgo verdict'):
        assert internal not in workers[1], workers[1]
    assert workers[1].count(REASON) == (REASON in reply[0])


def test_the_verdict_stays_effective_in_later_rounds(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, 'DEDALO_RESTART_CAP', 3)
    workers, _, _ = run_turn(workspace, [
        NO_TASK['under-threshold'], NO_TASK['not-done-reason-only'], ACCEPTED], new_evidence=True)
    assert len(workers) == 3
    assert_coherent(workers[2])
    assert workers[2].count('[demiurgo] OUTCOME: NOT DONE') == 2
    assert workers[2].count(REASON) == 1


@pytest.mark.parametrize('p_done', [None, 0.6])
def test_real_task_and_its_reason(workspace: Path, p_done: float | None) -> None:
    fields = ('HYPOTHESIS: ' + REASON, 'DEDALO_TASK: ' + TASK)
    reply = not_done(*fields) if p_done is None else '\n'.join(('OUTCOME: DONE', *fields, CITATIONS))
    workers, _, steps = run_turn(workspace, [(reply, p_done), ACCEPTED])
    assert (len(workers), steps) == (2, 6)
    assert_coherent(workers[1])
    assert workers[1].split('\n=====\n')[1].count(TASK) == 1
    assert workers[1].count(REASON) == 1
    assert FALLBACK not in workers[1]


@pytest.mark.parametrize('task', [REASON, f'Fix it: {REASON}.'], ids=['same-text', 'quoted'])
def test_task_that_carries_the_reason_is_not_repeated(workspace: Path, task: str) -> None:
    reply = not_done('HYPOTHESIS: ' + REASON, 'DEDALO_TASK: ' + task)
    workers, _, _ = run_turn(workspace, [(reply, None), ACCEPTED])
    assert workers[1].count(REASON) == 1
    assert workers[1].endswith(task)


@pytest.mark.parametrize('p_done', [None, 0.99])
def test_refused_done_states_its_reason_once(
        workspace: Path, monkeypatch: pytest.MonkeyPatch, p_done: float | None) -> None:
    monkeypatch.setattr(dedalo_esecuzioni, 'diff_dall_inizio_turno', lambda _: '+    return value + 1')
    workers, judges, steps = run_turn(workspace, [(UNCITED, p_done), (UNCITED, p_done), ACCEPTED])
    assert (len(workers), len(judges), steps) == (2, 2, 6)
    assert_coherent(workers[1])
    assert workers[1].count('Missing recorded result references') == 1
    assert '[demiurgo] OUTCOME: NOT DONE\nSIGNAL: The proposed completion was refused.' in workers[1]
    assert '<changes_so_far>' in workers[1]


def test_unreadable_verdict_gives_the_same_fallback(workspace: Path) -> None:
    workers, _, _ = run_turn(workspace, [('The checks look fine.', None), ('Still fine.', None), ACCEPTED])
    assert len(workers) == 2
    assert workers[1].endswith(FALLBACK)
    assert 'demiurgo verdict' not in workers[1]
    assert workers[1].count('no valid OUTCOME line') == 1


@pytest.mark.parametrize('p_done', [None, 0.99])
def test_accepted_done_costs_no_extra_round(workspace: Path, p_done: float | None) -> None:
    workers, judges, steps = run_turn(workspace, [(ACCEPTED[0], p_done)])
    assert (len(workers), len(judges), steps) == (1, 1, 5)
    assert dedalo_esecuzioni.verdetto_non_fatto() is None


@pytest.mark.parametrize('first', [(UNCITED, None), NO_TASK['not-done-reason-only']], ids=['refused-done', 'not-done'])
def test_past_the_cap_the_stored_verdict_states_the_reason_once(
        workspace: Path, monkeypatch: pytest.MonkeyPatch, first: Reply) -> None:
    stored: list[str] = []
    monkeypatch.setattr(router_engine, '_tetto_cicli_dedalo', lambda *_, **__: 1)
    monkeypatch.setattr(router_engine, '_ricorda_verdetto', lambda _, reason: stored.append(reason))
    run_turn(workspace, [first])
    reason = 'Missing recorded result references' if first[0] == UNCITED else REASON
    assert stored[-1].count(reason) == 1, stored


def test_signal_equal_to_the_reason_is_not_repeated(workspace: Path) -> None:
    workers, _, _ = run_turn(workspace, [(f'OUTCOME: NOT DONE\nSIGNAL: {REASON}\nHYPOTHESIS: {REASON}', None), ACCEPTED])
    assert workers[1].count(REASON) == 1
