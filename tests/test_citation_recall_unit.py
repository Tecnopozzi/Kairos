"""Citation repairs run through a real turn and a POSIX client, without model services."""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from client_shell import PYTHON, SH, client_env, run_sh
from kairos import config
from kairos.core import client_tools, daimon, router_engine
from kairos.core.verifica_completamento import CommandOutput
from kairos.extensions.daimones.core.dedalo import dedalo  # noqa: F401
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge
from kairos.extensions.observability import traccia_gusci

pytestmark = pytest.mark.skipif(SH is None or shutil.which('git') is None,
                                reason='requires a POSIX client shell and git (Git Bash on Windows)')

TOOL = {'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}
REQUEST = ('Update app.py. The increment function must add one to its input.\n'
           '- Support zero.\n- Support negative integers.\n')
DONE = 'OUTCOME: DONE\nSIGNAL: Both cases checked.\nHYPOTHESIS: none\nDEDALO_TASK: none'


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key, value in {'DEDALO_SANDBOX': False, 'TEMPO_TURNO_S': 0.0,
                       'OPENAI_CLIENT_STEP_LIMIT': 0, 'DEDALO_RESTART_CAP': 1,
                       'DEDALO_PRIMA_STESURA': False, 'DEDALO_FRESCO_PRIMA': False,
                       'DEMIURGO_CORREGGE_DEDALO': True, 'DEMIURGO_SCRIVE_PROMPT': False,
                       'TRACCIA_GUSCI': True, 'TRACCE_ROOT': tmp_path / 'traces'}.items():
        monkeypatch.setattr(config, key, value)
    repo = tmp_path / 'repo'
    repo.mkdir()
    (repo / 'app.py').write_text('def increment(value):\n    return value\n', encoding='utf-8')
    (repo / 'test_app.py').write_text(
        'from app import increment\n'
        'def test_zero():\n    assert increment(0) == 1\n'
        'def test_negative():\n    assert increment(-2) == -1\n', encoding='utf-8')
    for args in (['init', '-q'], ['add', '.'],
                 ['-c', 'user.name=Test', '-c', 'user.email=test@example.test', 'commit', '-qm', 'base']):
        subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True)
    return repo


def run_turn(repo: Path, followup: str, *, initial: str = DONE,
             later: str | None = None, followup_p_done: float | None = None,
             ) -> tuple[str, list[str], list[str]]:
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
                reply = initial if len(judges) == 1 else (
                    followup if len(judges) == 2 or later is None else later)
                if len(judges) == 2 and followup_p_done is not None:
                    judge.capture_response({'content': reply, 'completion_probabilities': [
                        {'token': 'OUTCOME: '},
                        {'token': 'DONE', 'top_logprobs': [
                            {'token': 'DONE', 'logprob': math.log(followup_p_done)},
                            {'token': 'NOT', 'logprob': math.log(1 - followup_p_done)}]},
                        {'token': reply.removeprefix('OUTCOME: DONE')},
                    ]})
        else:
            reply = 'The update is complete.'
        traccia_gusci.registra(modello='scripted', system=system, istruzione=instruction,
                              risposta=reply, ms=0.0)
        return reply

    token = client_tools.BRIDGE.set(bridge)
    traccia_gusci.inizia_turno('citation-recall', 1)
    try:
        reply = router_engine.esegui_turno(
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
    return reply, workers, judges


CITATIONS = 'REQUIREMENT_RESULTS: {"1": [5], "2": [5]}\nREQUIREMENT_DIFF: {"S1": ["D1"]}'


@pytest.mark.parametrize(('followup', 'later'), [
    (CITATIONS, CITATIONS), (CITATIONS, DONE), (DONE + '\n' + CITATIONS, None),
], ids=['citations-only', 'later-done-without-citations', 'complete-reply'])
def test_citation_supplement_closes_without_another_format_call(
    workspace: Path, followup: str, later: str | None,
) -> None:
    reply, workers, judges = run_turn(workspace, followup, later=later)
    assert len(workers) == 1, workers
    assert len(judges) == 2, judges
    assert reply == 'The update is complete.'


def test_recall_replaces_old_citations_and_keeps_omitted_fields(workspace: Path) -> None:
    initial = DONE + '\nREQUIREMENT_RESULTS: {"2": [5]}\nREQUIREMENT_DIFF: {"S1": ["D2"]}'
    reply, workers, judges = run_turn(workspace, CITATIONS.splitlines()[0], initial=initial)
    assert len(workers) == 1
    assert len(judges) == 2
    assert reply == 'The update is complete.'


@pytest.mark.parametrize('followup, missing', [
    (DONE, ('requirement 1', 'requirement 2')),
    (CITATIONS.replace('[5]', '[99]', 1), ('requirement 1',)),
], ids=['missing-citations', 'nonexistent-result'])
def test_invalid_supplement_reports_only_current_gaps(
    workspace: Path, followup: str, missing: tuple[str, ...],
) -> None:
    _, workers, _ = run_turn(workspace, followup)
    assert len(workers) == 2
    assert all(item in workers[1] for item in missing)
    if len(missing) == 1:
        assert 'requirement 2:' not in workers[1]


def test_recall_can_change_the_decision_to_not_done(workspace: Path) -> None:
    order = 'Check the remaining boundary input.'
    _, workers, judges = run_turn(workspace, 'OUTCOME: NOT DONE\nDEDALO_TASK: ' + order)
    assert len(workers) == 2
    assert order in workers[1]
    assert 'Missing recorded result references' not in workers[1]
    assert len(judges) >= 2


@pytest.mark.parametrize('refusal', [
    '**OUTCOME**: NOT DONE', 'The checks failed.',
])
def test_unparsed_refusal_with_citations_requires_format_repair(
    workspace: Path, refusal: str,
) -> None:
    order = 'Investigate the failed check.'
    _, workers, judges = run_turn(
        workspace, refusal + '\n' + CITATIONS,
        later='OUTCOME: NOT DONE\nDEDALO_TASK: ' + order,
    )
    assert len(workers) == 2
    assert order in workers[1]
    assert router_engine._RICHIAMO_FORMATO_VERDETTO in judges[2]


def test_under_threshold_recall_without_task_gives_worker_a_correction(workspace: Path) -> None:
    _, workers, _ = run_turn(
        workspace, 'OUTCOME: DONE\n' + CITATIONS, followup_p_done=0.6,
    )
    assert len(workers) == 2
    assert router_engine._COMPITO_ASSENTE in workers[1]


def test_not_done_recall_does_not_inherit_the_previous_task(workspace: Path) -> None:
    old_order = 'Obsolete correction from the previous decision.'
    _, workers, _ = run_turn(
        workspace, 'OUTCOME: NOT DONE\n' + CITATIONS,
        initial=DONE.replace('DEDALO_TASK: none', 'DEDALO_TASK: ' + old_order),
    )
    assert len(workers) == 2
    assert old_order not in workers[1]


INVESTIGATE = '\nDEDALO_TASK: Investigate zero.'


@pytest.mark.parametrize('refusal', [
    '**OUTCOME**: NOT DONE\n' + CITATIONS + INVESTIGATE,
    'The checks failed for zero.\n' + CITATIONS,
    CITATIONS + '\nSIGNAL: zero is not handled' + INVESTIGATE,
    'Outcome: NOT DONE\n' + CITATIONS + INVESTIGATE,
    'NOT DONE: negative input is not covered\n' + CITATIONS,
], ids=['bold-outcome', 'prose', 'signal-after-citations', 'title-case-outcome', 'bare-not-done-reason'])
def test_unparsed_refusal_then_citations_only_reopens(workspace: Path, refusal: str) -> None:
    _, workers, _ = run_turn(workspace, refusal, later=CITATIONS)
    assert len(workers) == 2, workers


def test_under_threshold_none_task_before_citations_gives_worker_a_correction(workspace: Path) -> None:
    _, workers, _ = run_turn(workspace, DONE + '\n' + CITATIONS, followup_p_done=0.6)
    assert len(workers) == 2
    assert router_engine._COMPITO_ASSENTE in workers[1]
    assert 'REQUIREMENT_RESULTS' not in workers[1]


def test_citation_line_with_prose_is_not_a_citation(workspace: Path) -> None:
    order = 'Cover the zero input.'
    _, workers, _ = run_turn(
        workspace, CITATIONS + '\nREQUIREMENT_DIFF: NOT DONE, zero is not covered',
        later='OUTCOME: NOT DONE\nDEDALO_TASK: ' + order,
    )
    assert len(workers) == 2
    assert order in workers[1]


def test_not_done_without_task_does_not_claim_a_missing_verdict(workspace: Path) -> None:
    _, workers, _ = run_turn(workspace, 'OUTCOME: NOT DONE\n' + CITATIONS)
    assert len(workers) == 2
    assert router_engine._MOTIVO_VERDETTO_MANCANTE not in workers[1], workers[1]
