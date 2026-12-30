"""The engine's complete green measurement of the final revision proves that the code ran."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import pytest

from client_shell import client_env, run_sh
from kairos import config
from kairos.core import client_tools, daimon, proof_runs, router_engine
from kairos.core import verifica_completamento as vc
from kairos.core.client_tools import ClientBridge
from kairos.core.verifica_completamento import CommandOutput
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge
from test_citation_recall_unit import PYTHON, REQUEST, TOOL, pytestmark, workspace  # noqa: F401

LOOK = f"{PYTHON} -c 'from app import increment; print(increment(0))'"
FIX = "printf 'def increment(value):\\n    return value + 1\\n' > app.py"
HALF = "printf 'def increment(value):\\n    return value + 1 if value else 0\\n' > app.py"
CITED = 'REQUIREMENT_RESULTS: {"1": [%d], "2": [%d]}\nREQUIREMENT_DIFF: {"S1": ["D2"]}'
JUDGE_ONLY = ('The cited results', 'none of them ran the code')
NO_TESTS = 'no_existing_tests_on_final_revision'
NO_PROOF = 'no_proof_on_final_revision'
NEW_REQUEST = ('Update app.py. Add two functions next to increment.\n'
               '- decrement subtracts one from its input.\n- describe returns the word even or odd.\n')
NEVER_RUN = ("printf 'def increment(value):\\n    return value + 1\\n\\n\\ndef decrement(value):\\n    return value\\n"
             "\\n\\ndef describe(value):\\n    return value\\n' > app.py")


def _run(command: str) -> dict:
    return {'strumento': 'bash', 'argomenti': {'command': command}, 'esito': 'some output'}


HISTORY = [_run(FIX), _run('git diff')]
DIFF = 'diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -2 +2 @@\n-    return value\n+    return value + 1\n'
DONE = 'OUTCOME: DONE\n' + CITED % (2, 2)
GREEN = {'trigger': 'T3', 'tree': 'now', 'command': None, 'line': 'python -m pytest test_app.py',
         'complete': True, 'base': [2, 2], 'now': [0, 2], 'new_red': []}


def _gap_and_review(monkeypatch, runs: list[dict]) -> tuple[str, str]:
    bridge = ClientBridge(tools=[TOOL])
    bridge.completion_state.update(diff_probe_fingerprint='now', engine_test_runs=runs)
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    return (vc.citation_gap(REQUEST, DONE, HISTORY, DIFF),
            vc.requirement_review(REQUEST, HISTORY, DIFF)
            + proof_runs.requirement_proof_review(REQUEST, HISTORY, DIFF))


def test_a_green_measurement_of_the_final_revision_satisfies_the_run_rule(monkeypatch):
    gap, review = _gap_and_review(monkeypatch, [GREEN])
    assert gap == ''
    assert NO_TESTS not in review and NO_PROOF in review, 'green repository tests are no proof of the request'
    assert 'ran_code' not in review and '"result_ref": 2' in review


@pytest.mark.parametrize('runs', [
    [],
    [{'trigger': 'T3', 'tree': 'now', 'command': None, 'none_found': True, 'complete': False, 'new_red': []}],
    [{**GREEN, 'complete': False}],
    [{**GREEN, 'now': [1, 2]}],
    [{**GREEN, 'base': [0, 2], 'now': [1, 2], 'new_red': ['test_app.py::test_zero']}],
    [{**GREEN, 'now': [0, 0]}],
    [{**GREEN, 'tree': 'before'}],
    [{**GREEN, 'trigger': 'T2', 'tree': None}],
], ids=['unmeasured', 'no-test-found', 'incomplete', 'still-red', 'regression', 'no-test-ran',
        'older-revision', 'budget-notice'])
def test_any_other_measurement_leaves_the_run_rule_in_place(monkeypatch, runs):
    gap, review = _gap_and_review(monkeypatch, runs)
    assert 'requirement 1' in gap and 'requirement 2' in gap
    assert NO_TESTS in review and '"ran_code": false' in review


def test_the_measurement_does_not_replace_a_missing_citation(monkeypatch):
    _gap_and_review(monkeypatch, [GREEN])
    assert 'Missing recorded result references' in vc.citation_gap(REQUEST, 'OUTCOME: DONE', HISTORY, DIFF)


def _turn(repo: Path, commands: list[str], verdict: str, request: str = REQUEST,
          ) -> tuple[list[str], list[str], list[str]]:
    """A real turn on a real client: every worker round runs ``commands``, the judge says ``verdict``."""
    bridge = ClientBridge(tools=[TOOL])
    tool = daimon._con_tetto(client_tools._function(bridge, TOOL['function']), {}, giudica=lambda _: None)
    instructions: list[str] = []
    materials: list[str] = []
    judges: list[str] = []

    def serve() -> None:
        while (event := bridge.outbox.get()) is not None:
            result = run_sh(json.loads(event[2])['command'], cwd=repo, capture_output=True, text=True,
                            env=client_env({**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}))
            bridge.inbox.put(CommandOutput(result.stdout + result.stderr, result.returncode))

    def model(system: str, instruction: str, phase: str) -> str:
        if phase == 'orientamento':
            return 'HANDOFF dedalo: update app.py'
        if phase == 'C:dedalo':
            instructions.append(instruction)
            materials.append(system)
            for command in commands:
                tool(command=command)
            return 'SUMMARY: Updated increment.'
        if phase == 'C:demiurgo':
            if system.startswith(router_engine._ANALISI_DEMIURGO[:40]):
                return 'KIND: code change\nCONTEXT: none\nUSER: none'
            if judge.RESPONSE.get() is None:
                return 'HANDOFF dedalo: update app.py'
            judges.append(instruction)
            return CITED % (3, 3) if RECALL in instruction else verdict
        return 'The update is complete.'

    server = threading.Thread(target=serve, daemon=True)
    server.start()
    token = client_tools.BRIDGE.set(bridge)
    try:
        router_engine.esegui_turno(
            guscio_a='stable A', contesto='stable B', coda_volatile='stable date', richiesta=request,
            prompt_empatico='D', sovracontesto='', cappello_c='C', cappello_d='D', esecutore=model,
            daimon_disponibili={'dedalo': 'Worker', 'demiurgo': 'Judge'}, daimon_eredita_ab=True)
    finally:
        client_tools.BRIDGE.reset(token)
        bridge.outbox.put(None)
        server.join(timeout=5)
    return instructions, materials, judges


RECALL = 'your DONE was not accepted'
BARE = 'OUTCOME: DONE\nSIGNAL: Both cases checked.\nHYPOTHESIS: none\nDEDALO_TASK: none'


@pytest.mark.parametrize('verdict, recalls', [(BARE + '\n' + CITED % (3, 3), 0), (BARE, 1)],
                         ids=['first-verdict', 'after-the-citation-recall'])
def test_done_citing_only_the_diff_holds_when_the_engine_measured_green(workspace, monkeypatch, verdict, recalls):  # noqa: F811,E501
    monkeypatch.setattr(config, 'DEDALO_RESTART_CAP', 3)
    workers, _, judges = _turn(workspace, [LOOK, FIX, 'git diff'], verdict)
    # The engine sends the first DONE back once for the missing reproduction. The second round leaves the
    # diff as it was: the same DONE closes the delivery without a second judgment.
    assert len(workers) == 2 and len(judges) == 1 + recalls
    assert sum(RECALL in text for text in judges) == recalls
    assert not any(JUDGE_ONLY[1] in text or NO_TESTS in text for text in judges)
    assert not any('requirement 1' in text for text in workers)


def test_the_judge_is_told_when_green_tests_leave_the_new_code_without_proof(workspace):  # noqa: F811
    """Two new wrong functions never run, repository tests green on the old one: only this warning is left."""
    _, _, judges = _turn(workspace, [LOOK, NEVER_RUN, 'git diff'], BARE, NEW_REQUEST)
    recalls = [text for text in judges if RECALL in text]
    assert recalls and all('Current: 0/2 failing.' in text for text in recalls)
    assert all(NO_PROOF in text and NO_TESTS not in text for text in recalls)


def test_a_justified_refusal_reaches_the_worker_in_its_own_terms(workspace, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, 'DEDALO_RESTART_CAP', 3)
    workers, materials, judges = _turn(workspace, [LOOK, HALF, 'git diff'], BARE + '\n' + CITED % (3, 3))
    assert any(JUDGE_ONLY[1] in text and NO_TESTS in text for text in judges), 'the judge reads its own gap'
    assert any('requirement 1: Support zero.' in text for text in workers)
    assert not any(phrase in text for text in workers + materials for phrase in JUDGE_ONLY)


def test_the_review_is_written_after_the_measurement(workspace, monkeypatch):  # noqa: F811
    """Dedalo's check reads the review first and the engine facts after it."""
    bridge = ClientBridge(tools=[TOOL])
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    probes: list[str] = []

    def probe(command: str) -> str:
        probes.append(command)
        return run_sh(command, cwd=workspace, capture_output=True, text=True, env=client_env()).stdout

    monkeypatch.setattr(router_engine, '_client_probe', probe)
    (workspace / 'app.py').write_text('def increment(value):\n    return value + 1\n', encoding='utf-8')
    bridge.completion_state['completion_history'] = HISTORY
    monkeypatch.setitem(router_engine.guardia_uscita.stato_estensioni(), 'completion_history', HISTORY)
    review = router_engine._requirement_review(REQUEST)
    assert 'Current: 0/2 failing.' in router_engine._completion_facts()
    assert NO_TESTS not in review and 'ran_code' not in review
    assert sum('pytest' in command for command in probes) == 1, 'one measurement for the same tree'
