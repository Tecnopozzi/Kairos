"""A review of unchanged work reuses the last measurement and the last Ciclope verdict."""
from __future__ import annotations

import pytest

from kairos import config
from kairos.core import client_tools, guardia_uscita, router_engine
from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.ciclope import completion_locations as cl
from kairos.extensions.daimones.core.ciclope.ciclope import AVANZA, Verdetto
from kairos.extensions.daimones.core.ciclope.ciclope_guard import PERIOD, observe

from test_judgment_client_steps_unit import _commit, _judgment, pytestmark, start
from test_request_orders_and_judge_evidence_unit import _register_daimones, _with_analysis, clean_registries


def _worker(client, *commands: str) -> int:
    for command in commands:
        client.bridge.call('bash', {'command': command})
    return len(client.calls)


def test_two_reviews_of_the_same_work_measure_once(start):
    client = start()
    first = _judgment()
    sent = _worker(client, 'cat helper.py', "sed -n '1,20p' mod.py", 'grep -rn load_value . | head -5')
    second = _judgment('Still wrong: the value comes from third.py and nothing was edited.')
    assert len(client.calls) == sent
    assert 'reused' in second['proposal']['location_measurement']
    assert (second['diff'], second['tests']) == (first['diff'], first['tests'])


@pytest.mark.parametrize('command', [
    'echo "x = 1" >> mod.py', 'python3 -c "open(\'mod.py\', \'a\').write(\'x = 1\')"', "sed -i 's/2/3/' mod.py",
    "sed 's/1/3/w mod.py' helper.py", """awk '{print > "mod.py"}' helper.py""", 'git diff --output=mod.py',
    'sh change.sh', "sed -n -e '1p' -e 'w mod.py' helper.py", "sed -n 1p helper.py -e 'w mod.py'",
    """awk 'BEGIN {system("cp helper.py mod.py")}'""", 'sort -uo mod.py helper.py', 'sort --outp=mod.py helper.py',
    "find helper.py -fprintf mod.py '%p'"])
def test_changed_work_is_measured_again(start, monkeypatch, command):
    monkeypatch.setattr(config, 'CLIENT_RED_CHECK_FIRST', False)  # an edit reaches the client at once
    client = start()
    (client.repo / 'change.sh').write_text('echo "x = 1" >> mod.py\n')
    before = _judgment()['diff']
    sent = _worker(client, command)
    after = _judgment()
    assert len(client.calls) > sent
    assert 'reused' not in after['proposal']['location_measurement']
    assert after['diff'] != before


@pytest.mark.parametrize('command,read', [
    # Bash redirections, which the POSIX sh of these clients would read differently.
    ('cat helper.py &> mod.py', False), ('cat helper.py &>> mod.py', False), ('cat helper.py >| mod.py', False),
    ('cat helper.py 1> mod.py', False), ('cat helper.py 2>/dev/null', False), ('cat helper.py | tee mod.py', False),
    ('cat <<X\n$(python3 change.py)\nX', False), ("echo $'\\'' ; python3 change.py '", False),
    ('/usr/bin/awk \'BEGIN {system("cp helper.py mod.py")}\'', False), ('./cat helper.py', False),
    ("sed -ne 1p -ne 'w mod.py' helper.py", False), ('sed -n -f script.sed helper.py', False),
    ("sed -n -i 1p mod.py", False), ('awk -f script.awk helper.py', False), ('sort $OPTIONS helper.py', False),
    ('rg --pre ./change.sh x', False), ('git grep -Ovim x', False), ('tree -o mod.py', False),
    ("sed -n 1p -f script.sed helper.py", False), ("find . | xargs sed -n 'w mod.py'", False),
    ('find . -name x | xargs sort -o mod.py', False), ("find . -exec sed -n 'w mod.py' {} +", False),
    ("sed -n -e 1p -e '3,5p' helper.py | head -2", True), ("awk 'NR < 9 {print $1}' helper.py", True),
    ('git diff --stat && git log --oneline', True), ('find . -name "*.py" -exec grep -n x {} +', True),
    ('find . -name "*.py" | xargs grep -n x | sort -rn', True), ('rg --only-matching x', True)])
def test_only_a_certain_read_keeps_the_measured_tree(start, command, read):
    assert client_tools._leaves_tree(start().bridge, 'bash', {'command': command}) is read


def test_a_read_from_another_directory_is_measured_again(start):
    client = start()
    root = client.repo.as_posix()
    _judgment()
    sent = _worker(client, f'cd {root} && cat mod.py')  # the shell may have been elsewhere
    _judgment()
    assert len(client.calls) == sent + 1
    sent = _worker(client, f'cd {root} && cat helper.py')
    _judgment()
    assert len(client.calls) == sent
    sent = _worker(client, f'cd {root}/tests && cat test_mod.py')
    _judgment()
    assert len(client.calls) > sent


def test_only_a_reason_naming_a_new_location_scans_again(start):
    client = start()
    state = {'storia_chiamate': [], 'verdetti_ciclope': [{'reason': 'Look at `load_value` in mod.py.'}]}
    cl.review_locations(state)
    sent = len(client.calls)
    state['verdetti_ciclope'].append({'reason': 'The worker repeats the same check on mod.py.'})
    assert 'reused' in cl.review_locations(state)['location_measurement']
    assert len(client.calls) == sent
    state['verdetti_ciclope'].append({'reason': 'The value comes from third.py.'})
    assert 'third.py' in {f['path'] for f in cl.review_locations(state)['location_facts']}
    assert len(client.calls) == sent + 1


@pytest.mark.parametrize('reason,path', [
    ('Check release too.', 'plain.py'), ('Check Makefile too.', 'Makefile'), ('Check a b.py too.', 'a b.py'),
    ('Check foo-bar.py too.', 'foo-bar.py'), ('Check .hidden too.', '.hidden')])
def test_a_reason_naming_any_name_the_scanner_knows_scans_again(start, reason, path):
    client = start()
    (client.repo / 'plain.py').write_text('def release():\n    return 1\n')
    for name in ('Makefile', 'a b.py', 'foo-bar.py', '.hidden'):
        (client.repo / name).write_text('x = 1\n')
    _commit(client.repo)
    (client.repo / 'mod.py').write_text('def load_value():\n    return 3\n')
    state = {'storia_chiamate': [], 'verdetti_ciclope': [{'reason': 'Look at baz-bar.py and ./mod.py.'}]}
    cl.review_locations(state)
    state['verdetti_ciclope'].append({'reason': 'The worker still repeats the same check.'})
    assert 'reused' in cl.review_locations(state)['location_measurement']
    state['verdetti_ciclope'].append({'reason': reason})
    seen = cl.review_locations(state)
    assert 'reused' not in seen['location_measurement']
    assert path in {fact['path'] for fact in seen['location_facts']}


def test_without_the_repository_names_any_other_reason_scans_again(start, monkeypatch):
    client = start()
    for number in range(400):
        (client.repo / f'plain{number}').write_text('x\n')  # more names than one review may print
    state = {'storia_chiamate': [], 'verdetti_ciclope': [{'reason': 'Look at mod.py.'}]}
    cl.review_locations(state)
    assert 'reused' in cl.review_locations(state)['location_measurement']
    state['verdetti_ciclope'].append({'reason': 'Still wrong.'})
    assert 'reused' not in cl.review_locations(state)['location_measurement']


def test_a_client_that_strips_its_output_still_returns_the_measurement(start):
    client = start(clip=str.strip)
    diff = vc.delivery_diff()[0]
    client_tools.cached_diff_probe(vc.TEST_DIFF_PROBE)
    assert diff.startswith('diff --git') and 'engine-' not in diff
    sent = _worker(client, 'cat helper.py')
    assert vc.delivery_diff()[0] == diff
    assert len(client.calls) == sent


@pytest.mark.parametrize('edges', [str, str.strip])
def test_a_diff_longer_than_the_client_keeps_is_not_read_at_every_review(start, edges):
    def clip(output: str) -> str:
        output = edges(output)
        return output[:3000] + '\n[truncated]' if len(output) > 3000 else output

    client = start(clip=clip)
    (client.repo / 'new.py').write_text(''.join(f'VALUE_{n} = {n}\n' for n in range(2000)))
    vc.delivery_diff()  # its stat, at the end, is cut away
    diff = vc.delivery_diff()[0]
    assert diff.startswith('diff --git') and 'engine-first-stat' not in diff
    client_tools.cached_diff_probe(vc.TEST_DIFF_PROBE)
    sent = _worker(client, 'cat helper.py')
    assert vc.delivery_diff()[0] == diff
    assert len(client.calls) == sent
    (client.repo / 'new.py').write_text(''.join(f'OTHER_{n} = {n}\n' for n in range(2000)))
    _worker(client, 'python3 -c pass')
    assert 'OTHER_1' in vc.delivery_diff()[0]


def _observe(client, command: str, *, budget: str = '', earlier: int = 0) -> list[str]:
    """One worker step through the guard; returns the signals the Ciclope was asked about."""
    asked: list[str] = []
    output = client.bridge.call('bash', {'command': command})
    state = client.__dict__.setdefault('state', {'storia_chiamate': []})
    step = {'strumento': 'bash', 'argomenti': repr({'command': command}), 'esito': output}
    state['storia_chiamate'] += [step] * (earlier + 1)
    if budget:
        client.bridge.completion_state['budget_review_pending'] = budget

    def ask(signal: str) -> Verdetto:
        asked.append(signal)
        return Verdetto(AVANZA, 'The change is under way.')

    observe(state, {'command': command}, output, False, ask)
    return asked


@pytest.mark.parametrize('between,opens', [('cat helper.py', False), ('python3 mod.py', True)])
def test_budget_opens_no_second_review_of_reviewed_work(start, between, opens):
    client = start()
    turn = guardia_uscita.stato_estensioni()
    assert _observe(client, 'python3 helper.py', budget='100 steps used')
    assert turn.pop('completion_review')['reason'] == 'client_step_budget'
    client.bridge.completion_state['reviewed_work_step'] = client_tools.work_step(client.bridge)  # as the router does
    sent = len(client.calls)
    asked = _observe(client, between, budget='135 steps used')
    assert bool(asked) is opens
    assert ('completion_review' in turn) is opens
    assert 'budget_review_pending' not in client.bridge.completion_state
    assert opens or len(client.calls) == sent + 1


def test_a_periodic_judgment_does_not_spare_the_first_budget_review(start):
    client = start()
    turn = guardia_uscita.stato_estensioni()
    assert _observe(client, 'python3 helper.py', earlier=PERIOD - 1)
    assert 'completion_review' not in turn
    assert _observe(client, 'cat helper.py', budget='100 steps used')
    assert turn['completion_review']['reason'] == 'client_step_budget'


@pytest.mark.parametrize('answer,reviewed', [
    ('OUTCOME: DONE\nSIGNAL: observed\nHYPOTHESIS: fixed\nDEDALO_TASK:', True), ('No verdict here.', False)])
def test_only_a_demiurge_verdict_marks_the_work_as_reviewed(monkeypatch, clean_registries, answer, reviewed):
    _register_daimones()
    for key in ('DEMIURGO_CORREGGE_DEDALO', 'DEMIURGO_SCRIVE_PROMPT', 'DEDALO_PRIMA_STESURA'):
        monkeypatch.setattr(config, key, False, raising=False)
    monkeypatch.setattr('kairos.extensions.observability.dedalo_esecuzioni.restore_broken_build', lambda: [])
    monkeypatch.setattr(client_tools, 'cached_diff_probe', lambda _: 'diff --git a/mod.py b/mod.py\n+++ b/mod.py\n+y\n')
    monkeypatch.setattr(router_engine, '_client_probe', lambda _: None)
    bridge = client_tools.ClientBridge([])
    bridge.completed_calls = 7
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)

    def execute(system: str, task: str, phase: str) -> str:
        if phase == 'C:dedalo':
            guardia_uscita.stato_estensioni()['completion_review'] = {
                'reason': 'client_step_budget', 'verdict': None, 'evidence': []}
            return 'Work recorded.'
        return answer if phase == 'C:demiurgo' else 'Final answer.'

    router_engine.esegui_turno(
        guscio_a='A', contesto='B', coda_volatile='NOW', richiesta='Fix mod.py.', prompt_empatico='D',
        sovracontesto='', cappello_c='C', cappello_d='D', esecutore=_with_analysis(execute),
        daimon_disponibili={'dedalo': 'DEDALO', 'demiurgo': 'DEMIURGO'}, daimon_eredita_ab=True)
    assert bridge.completion_state.get('reviewed_work_step') == ('step 7' if reviewed else None)
