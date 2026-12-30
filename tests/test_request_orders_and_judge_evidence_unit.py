"""Request-command orders and completion-judge evidence reuse.

Written from the case descriptions only, without reading the cure:
1. an open request-command order is never closed by a clean signal in the delivery loop;
2. a host that resolves nowhere is ordered only for commands that read;
3. identical judge evidence reuses the verdict, and a reproduction gap that holds reaches the
   judge's facts every time it holds.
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
ANY_REJECTION = 'DONE rejected'
COMMAND = 'git clone alice@box:/srv/repo.git'
REQUEST = ('Set up the remote so I can then run:\n\n```\n$ ' + COMMAND + '\n$ cd repo\n```\n\n'
           'The login part I will handle myself.')


def _run(command: str, output: str = 'ok') -> dict:
    return vc.execution_record('bash', {'command': command}, output)


# --- shared turn harness ----------------------------------------------------------------------------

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


PLACES = {'box': 'unresolved', 'github.com': 'remote', 'prod.example.com': 'remote'}


def _probe(command: str) -> str:
    return ''.join(f'[kairos] host {h} {PLACES[h]}\n'
                   for h in re.findall(r"_k_p '?([^';\s]+)'?;", command) if h in PLACES)


DONE = 'OUTCOME: DONE\nSIGNAL: the remote is set up\nHYPOTHESIS: verified\nDEDALO_TASK: none'


def _delivery(monkeypatch, clean_registries, *, steps: int, second_history: list[dict],
              second_reply: str = 'SUMMARY: the remote is set up, all checks green.',
              first_history: list[dict] | None = None):
    """Round 1 leaves the request command unrun and the judge says DONE; round 2 reports green."""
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
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    monkeypatch.setattr(client_tools, 'protected', lambda: False)
    phases: list[str] = []
    judged: list[str] = []
    workers: list[str] = []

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
            state['completion_history'] = (first_history or [_run('ls /srv')]) if first else second_history
            guardia_uscita.registra_stato_lavoro('dedalo', '/srv/repo.git', True)
            if first:
                guardia_uscita.registra_run('dedalo', '', [{
                    'nome': 'terminal', 'argomenti': {'command': 'git ls-remote /srv/repo.git'},
                    'risultato': 'exit_code=1\nfatal: not a git repository', 'exit_code': 1}])
                return 'SUMMARY: created /srv/repo.git, the check fails.'
            guardia_uscita.registra_run('dedalo', 'ok', [{
                'nome': 'terminal', 'argomenti': {'command': 'git ls-remote /srv/repo.git'},
                'risultato': 'exit_code=0\nHEAD refs/heads/main', 'exit_code': 0}])
            return second_reply
        if phase == 'C:demiurgo':
            judged.append(task)
            return DONE
        if phase == 'D':
            return 'The remote is ready.'
        return 'Final answer.'

    answer = router_engine.esegui_turno(
        guscio_a='A', contesto='B', coda_volatile='NOW', richiesta=REQUEST, prompt_empatico='D',
        sovracontesto='', cappello_c='C', cappello_d='D', esecutore=_with_analysis(execute),
        daimon_disponibili={'dedalo': 'HAT-DEDALO', 'demiurgo': 'HAT-DEMIURGO'}, daimon_eredita_ab=True)
    return answer, phases, judged, workers, bridge


# Round 2 ends in two ways: a plain completion (the client review path) or a clean signal handed
# back to the Demiurge (the corrective path, where a clean signal can supersede a rejection).
CLEAN_HANDOFF = 'SUMMARY: the remote is set up, all checks green.\nHANDOFF demiurgo: review the remote setup'
PATHS = {'corrective': {'second_reply': CLEAN_HANDOFF}, 'client-review': {}}
NOT_RUN = [_run('ls /srv'), _run('git ls-remote /srv/repo.git')]
RUN_AFTER_ORDER = [_run('ls /srv'), _run('git clone alice@localhost:/srv/repo.git /tmp/c')]
FINDING_REVIEW_PATH = (
    'FINDING: on the client review path the judge is asked again after the last worker step '
    '(no budget left) and its DONE is delivered while the ordered request command was never run.')


@pytest.mark.parametrize('path', [
    'corrective',
    'client-review',
])
def test_1_open_order_no_budget_clean_signal_keeps_not_done(monkeypatch, clean_registries, path):
    answer, phases, _judged, workers, _bridge = _delivery(
        monkeypatch, clean_registries, steps=2, second_history=NOT_RUN, **PATHS[path])
    assert len(workers) == 2
    assert answer.startswith('OUTCOME: NOT DONE'), answer
    assert COMMAND in answer, 'the honest outcome must name the reason'
    assert 'D' not in phases


def test_1_command_run_only_before_the_order_does_not_close_it(monkeypatch, clean_registries):
    """Run once before the final-run order and never after it: the order stays open."""
    ran = [_run('git clone alice@localhost:/srv/repo.git /tmp/c')]
    answer, phases, _judged, workers, bridge = _delivery(
        monkeypatch, clean_registries, steps=2, first_history=ran, second_history=[*ran, _run('ls /tmp/c')],
        second_reply=CLEAN_HANDOFF)
    assert bridge.completion_state.get('request_command_order_given'), 'premise: an order was given'
    assert answer.startswith('OUTCOME: NOT DONE'), answer
    assert 'D' not in phases


@pytest.mark.parametrize('path', list(PATHS))
def test_1_budget_left_allows_a_new_judgement(monkeypatch, clean_registries, path):
    answer, phases, judged, _workers, _bridge = _delivery(
        monkeypatch, clean_registries, steps=8, second_history=NOT_RUN, **PATHS[path])
    second_worker = [i for i, p in enumerate(phases) if p == 'C:dedalo'][1]
    assert 'C:demiurgo' in phases[second_worker + 1:], 'a new judgement must be possible'
    assert ANY_REJECTION not in answer, 'the new DONE judgement replaces the old rejection'


@pytest.mark.parametrize('path', list(PATHS))
def test_1_command_run_as_written_after_the_order_closes_it(monkeypatch, clean_registries, path):
    answer, phases, _judged, _workers, bridge = _delivery(
        monkeypatch, clean_registries, steps=2, second_history=RUN_AFTER_ORDER, **PATHS[path])
    assert bridge.completion_state.get('request_command_order_given'), 'premise: an order was given'
    assert ANY_REJECTION not in answer and 'never run' not in answer
    assert 'D' in phases, 'the normal verdict applies and D delivers'


def test_1_unit_order_open_until_run_as_written(monkeypatch):
    """The same rule, one level down: the gap keeps refusing until the run is recorded."""
    bridge = client_tools.ClientBridge(tools=[])
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    monkeypatch.setattr(router_engine, '_client_probe', _probe)
    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente=REQUEST))
    try:
        assert router_engine._request_command_order_open(REQUEST) is False
        guardia_uscita.stato_estensioni()['completion_history'] = [_run('ls /srv')]
        assert ORDER in router_engine._completion_gap(REQUEST, 'OUTCOME: DONE')
        assert router_engine._request_command_order_open(REQUEST) is True
        guardia_uscita.stato_estensioni()['completion_history'] = NOT_RUN
        assert router_engine._request_command_order_open(REQUEST) is True
        guardia_uscita.stato_estensioni()['completion_history'] = RUN_AFTER_ORDER
        assert router_engine._request_command_order_open(REQUEST) is False
    finally:
        guardia_uscita._correnti.reset(token)


# --- case 2: hosts that resolve nowhere, this machine, another machine ------------------------------

def _gap_for(monkeypatch, command: str, places: dict[str, str]) -> tuple[str, dict]:
    bridge = client_tools.ClientBridge(tools=[])
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    monkeypatch.setattr(router_engine, '_client_probe', lambda probe: ''.join(
        f'[kairos] host {h} {places[h]}\n' for h in re.findall(r"_k_p '?([^';\s]+)'?;", probe) if h in places))
    request = f'Set up the server so I can then run:\n\n```\n$ {command}\n```\n'
    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente=request))
    try:
        guardia_uscita.stato_estensioni()['completion_history'] = [_run('ls /srv')]
        return router_engine._completion_gap(request, 'OUTCOME: DONE'), bridge.completion_state
    finally:
        guardia_uscita._correnti.reset(token)


NOWHERE = {'box': 'unresolved'}
READS = {
    'git-clone': 'git clone alice@box:/srv/repo.git',
    'git-ls-remote': 'git ls-remote alice@box:/srv/repo.git',
    'git-fetch': 'git fetch alice@box:/srv/repo.git main',
    'curl-get': 'curl http://box:8080/health',
    'wget': 'wget http://box:8080/dist.tar',
    'bare-address': 'alice@box:/srv/repo.git',
}
WRITES = {
    'git-push': 'git push alice@box:/srv/repo.git main',
    'scp': 'scp dist.tar alice@box:/srv/',
    'ssh-command': 'ssh alice@box uptime',
    'curl-delete': 'curl -X DELETE http://box:8080/items/1',
    'curl-d': 'curl -d name=x http://box:8080/items',
    'curl-data': 'curl --data name=x http://box:8080/items',
    'curl-F': 'curl -F file=@dist.tar http://box:8080/upload',
    'curl-T': 'curl -T dist.tar http://box:8080/upload',
    'sudo': 'sudo git clone alice@box:/srv/repo.git /opt/repo',
}


@pytest.mark.parametrize('command', list(READS.values()), ids=list(READS))
def test_2_read_against_a_host_that_resolves_nowhere_may_be_ordered(monkeypatch, command):
    gap, state = _gap_for(monkeypatch, command, NOWHERE)
    assert ORDER in gap and command in gap, gap
    assert state.get('request_command_order_given')


@pytest.mark.parametrize('command', list(WRITES.values()), ids=list(WRITES))
def test_2_write_against_a_host_that_resolves_nowhere_is_never_ordered(monkeypatch, command):
    gap, state = _gap_for(monkeypatch, command, NOWHERE)
    assert ANY_REJECTION not in gap and command not in gap, gap
    assert not state.get('request_command_order_given')


THIS_MACHINE = {
    'localhost-push': ('git push alice@localhost:/srv/repo.git main', {}),
    'loopback-scp': ('scp dist.tar alice@127.0.0.1:/srv/', {}),
    'localhost-rsync': ('rsync -a --delete dist/ alice@localhost:/srv/site/', {}),
    'localhost-delete': ('curl -X DELETE http://localhost:8080/items/1', {}),
    'probed-local-sudo-curl-d': ('sudo curl -d name=x http://mybox:8080/items', {'mybox': 'local'}),
}


@pytest.mark.parametrize(('command', 'places'), list(THIS_MACHINE.values()), ids=list(THIS_MACHINE))
def test_2_any_program_against_this_machine_may_be_ordered(monkeypatch, command, places):
    gap, _state = _gap_for(monkeypatch, command, places)
    assert ORDER in gap and command in gap, gap


@pytest.mark.parametrize('command', [
    'git clone git@prod.example.com:/srv/repo.git', 'curl http://prod.example.com:8080/health',
    'git push git@prod.example.com:/srv/repo.git main',
])
def test_2_another_real_machine_is_never_ordered(monkeypatch, command):
    gap, state = _gap_for(monkeypatch, command, {'prod.example.com': 'remote'})
    assert ANY_REJECTION not in gap and command not in gap, gap
    assert not state.get('request_command_order_given')


# --- case 3: judge evidence reuse and the reproduction gap that still holds --------------------------

def _bash(command: str, output: str, exit_code: int = 0) -> dict:
    return vc.execution_record("bash_terminal", {"command": command}, vc.CommandOutput(output, exit_code))


CHECK = 'python -m pytest /testbed/tests/test_queue_order.py'
RED = ('tests/test_queue_order.py F\n'
       'FAILED tests/test_queue_order.py::test_order - AssertionError\n'
       '============ 1 failed in 0.05s ============')
STILL_RED = [
    _bash("cat > /testbed/tests/test_queue_order.py << 'EOF'\nfrom package.queue import order\n"
          "def test_order():\n    assert order() == ['a', 'b']\nEOF", ""),
    _bash(CHECK, RED, 1),
    _bash("sed -i 's/x/y/' /testbed/package/queue.py", 'Fix applied successfully'),
    _bash(CHECK, RED, 1),
]
GAP_MARK = 'failed on the original code and still fail after the last source edit'
NOT_DONE_VERDICT = ('OUTCOME: NOT DONE\nSIGNAL: the check still fails\nHYPOTHESIS: the fix is incomplete\n'
                    'DEDALO_TASK: Make tests/test_queue_order.py pass.')


def test_3_premise_the_history_holds_a_reproduction_gap():
    assert GAP_MARK in vc.lacuna_riproduzione({'completion_history': STILL_RED})
    assert 'last run: 1 failed' in vc.richiamo_riproduzione({'completion_history': STILL_RED})


def _client_checks(monkeypatch, clean_registries, *, same_evidence: bool) -> list[str]:
    _register_daimones()
    for key in ('DEMIURGO_CORREGGE_DEDALO', 'DEMIURGO_SCRIVE_PROMPT', 'DEDALO_PRIMA_STESURA'):
        monkeypatch.setattr(config, key, False, raising=False)
    monkeypatch.setattr('kairos.extensions.observability.dedalo_esecuzioni.restore_broken_build', lambda: [])
    monkeypatch.setattr(client_tools, 'cached_diff_probe', lambda _: (
        'diff --git a/package/queue.py b/package/queue.py\n+++ b/package/queue.py\n+y\n'))
    monkeypatch.setattr(router_engine, '_client_probe', lambda _: None)
    monkeypatch.setattr(router_engine, '_tetto_cicli_dedalo', lambda *a, **k: 4)
    monkeypatch.setattr(router_engine, '_historical_dedalo_round_cap', lambda *a, **k: 4)
    monkeypatch.setattr(judge, 'save_log', lambda *a: None)
    if same_evidence:
        # The rerun repeats a recorded check: the measured facts the judge sees stay the same.
        monkeypatch.setattr(judge, 'recorded_facts', lambda *a: 'The same measured facts.')
    bridge = client_tools.ClientBridge([])
    bridge.remaining_steps = 90
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    monkeypatch.setattr(client_tools, 'protected', lambda: False)
    workers: list[str] = []
    judged: list[str] = []
    history = list(STILL_RED)

    def execute(system: str, task: str, phase: str) -> str:
        nonlocal history
        if phase == 'C:dedalo':
            workers.append(task)
            assert len(workers) <= 6
            if len(workers) <= 2:  # two client checks in a row, each a real client step
                bridge.completed_calls += 1
                bridge.remaining_steps -= 1
                if len(workers) == 2:
                    history = [*history, _bash(CHECK, RED, 1) if same_evidence else _bash('python -m pytest tests/test_other.py -q', '1 passed in 0.1s')]
                guardia_uscita.registra_stato_lavoro('dedalo', 'package/queue.py', True)
                guardia_uscita.registra_run('dedalo', '', [{'nome': 'terminal', 'risultato': 'check completed'}])
            state = guardia_uscita.stato_estensioni()
            state['completion_history'] = history
            bridge.completion_state = state
            state['completion_review'] = {'reason': 'client_delivery', 'verdict': None, 'evidence': []}
            return 'The recorded checks support delivery.'
        if phase == 'C:demiurgo':
            judged.append(system + '\n' + task)
            return NOT_DONE_VERDICT
        return 'Final answer.'

    router_engine.esegui_turno(
        guscio_a='A', contesto='B', coda_volatile='NOW', richiesta='Fix package/queue.py.',
        prompt_empatico='D', sovracontesto='', cappello_c='C', cappello_d='D',
        esecutore=_with_analysis(execute),
        daimon_disponibili={'dedalo': 'DEDALO', 'demiurgo': 'DEMIURGO'}, daimon_eredita_ab=True)
    assert len(workers) >= 2, 'premise: two client checks'
    return judged


def test_3_identical_judge_evidence_reuses_the_verdict(monkeypatch, clean_registries):
    judged = _client_checks(monkeypatch, clean_registries, same_evidence=True)
    assert len(judged) == 1, 'identical judge evidence must not buy a second paid judge call'
    assert 'Reproduction evidence gap:' in judged[0] and CHECK in judged[0]


def test_3_a_gap_that_still_holds_reaches_every_judgement(monkeypatch, clean_registries):
    judged = _client_checks(monkeypatch, clean_registries, same_evidence=False)
    assert len(judged) >= 2, 'premise: changed evidence gets a new judgement'
    assert all('Reproduction evidence gap:' in j and CHECK in j for j in judged)
