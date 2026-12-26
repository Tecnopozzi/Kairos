"""A DEDALO_TASK that only says "no task" never reaches the worker, through a real turn."""
from __future__ import annotations

import json
import math
import os
import threading
from pathlib import Path

import pytest

from client_shell import PYTHON, client_env, run_sh
from kairos.core import client_tools, daimon, router_engine
from kairos.core.verifica_completamento import CommandOutput
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge
from kairos.extensions.observability import traccia_gusci
from test_citation_recall_unit import CITATIONS, REQUEST, TOOL, pytestmark, workspace  # noqa: F401

FALLBACK = 'Recheck the requested cases against the current diff.'
NONE_MARKERS = ['None.', 'none.', 'None', 'NONE', '"none"', 'N/A', '(none)', 'none']
REAL_TASK = 'None of the tests cover negative input; add one in test_app.py.'


def run_turn(repo: Path, replies: list[tuple[str, float | None]]) -> list[str]:
    """Scripted judge replies, each with an optional measured DONE probability."""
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
            reply = 'HANDOFF dedalo: update app.py'
        elif phase == 'C:dedalo':
            workers.append(instruction)
            if len(workers) == 1:
                tool(command='cat app.py test_app.py')
                check = f"{PYTHON} -c 'from app import increment; assert increment(0) == 1; assert increment(-2) == -1'"
                assert 'AssertionError' in tool(command=check)
                edited = tool(command="printf 'def increment(value):\\n    return value + 1\\n' > app.py")
                assert not edited.strip(), edited
                assert not tool(command=check).strip()
                assert '2 passed' in tool(command=
                    f'{PYTHON} -m pytest -o addopts="" -q -p no:cacheprovider test_app.py')
            else:
                tool(command='cat app.py')
            reply = 'SUMMARY: Updated increment and checked both cases.'
        elif phase == 'C:demiurgo':
            if system.startswith(router_engine._ANALISI_DEMIURGO[:40]):
                reply = 'KIND: code change\nCONTEXT: none\nUSER: none'
            elif judge.RESPONSE.get() is None:
                reply = 'HANDOFF dedalo: update app.py'
            else:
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
        else:
            reply = 'The update is complete.'
        traccia_gusci.registra(modello='scripted', system=system, istruzione=instruction,
                              risposta=reply, ms=0.0)
        return reply

    token = client_tools.BRIDGE.set(bridge)
    traccia_gusci.inizia_turno('dedalo-task-none', 1)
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
    return workers


def verdict(task: str) -> str:
    return f'OUTCOME: DONE\nSIGNAL: Both cases checked.\nHYPOTHESIS: none\nDEDALO_TASK: {task}\n{CITATIONS}'


def recall(task: str) -> str:
    return f'OUTCOME: DONE\nDEDALO_TASK: {task}\n{CITATIONS}'


@pytest.mark.parametrize('marker', NONE_MARKERS)
def test_first_judgment_none_marker_gives_the_fallback(workspace: Path, marker: str) -> None:
    workers = run_turn(workspace, [(verdict(marker), 0.6), (verdict('none'), 0.99)])
    assert len(workers) >= 2, workers
    assert FALLBACK in workers[1], workers[1]


@pytest.mark.parametrize('marker', NONE_MARKERS)
def test_citation_recall_none_marker_gives_the_fallback(workspace: Path, marker: str) -> None:
    initial = 'OUTCOME: DONE\nSIGNAL: Both cases checked.\nHYPOTHESIS: none\nDEDALO_TASK: none'
    workers = run_turn(workspace, [(initial, None), (recall(marker), 0.6), (verdict('none'), 0.99)])
    assert len(workers) >= 2, workers
    assert FALLBACK in workers[1], workers[1]


@pytest.mark.parametrize('path', ['first', 'recall'])
def test_real_task_starting_with_none_reaches_the_worker(workspace: Path, path: str) -> None:
    initial = 'OUTCOME: DONE\nSIGNAL: Both cases checked.\nHYPOTHESIS: none\nDEDALO_TASK: none'
    replies = [(verdict(REAL_TASK), 0.6)] if path == 'first' else [(initial, None), (recall(REAL_TASK), 0.6)]
    workers = run_turn(workspace, [*replies, (verdict('none'), 0.99)])
    assert len(workers) >= 2, workers
    assert REAL_TASK in workers[1], workers[1]
    assert FALLBACK not in workers[1]
