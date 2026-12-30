"""Blind tests for the lot E review cures (engine side), written from the case descriptions only.

1. The Windows client command ceiling is applied once the client's own output shows Windows.
2. patternProperties: matching keys validated, additionalProperties false still refuses the rest.
4. The judge's order to the worker never reaches shell D's [WORK NOT CONFIRMED] material.
6. Explicit language requests in rispondimi/rispondete/risponda/scrivimi/scrivete/scriva forms.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from kairos import config
from kairos.core.client_tools import ClientBridge, ClientValidator
from kairos.extensions.channels import openai_engine as oe

# As in production: the real Dedalo is loaded before the turn (and before registries are reset).
import kairos.extensions.daimones.core.dedalo.dedalo  # noqa: E402,F401

_GIT_BASH_CEILING = 8191
_SHELL = [{'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}]

_WINDOWS_OUTPUTS = [
    'MINGW64_NT-10.0-19045 HOST 3.4.10-87d57229.x86_64 2024-02-14 20:17 UTC x86_64 Msys\n',
    'MSYS_NT-10.0-22631 HOST 3.5.4.x86_64 2024-08-25 16:52 UTC x86_64 Msys\n',
    '============ test session starts ============\n'
    'platform win32 -- Python 3.12.4, pytest-8.3.2, pluggy-1.5.0\nrootdir: /c/work/repo\n',
    'Traceback (most recent call last):\n  File "C:\\Users\\dev\\repo\\pkg\\client.py", line 3\n',
    "'python3' is not recognized as an internal or external command,\n"
    'operable program or batch file.\n',
]
_LINUX_OUTPUTS = [
    'Linux host 6.8.0-142-generic #142-Ubuntu SMP x86_64 GNU/Linux\n',
    '============ test session starts ============\n'
    'platform linux -- Python 3.12.4, pytest-8.3.2, pluggy-1.5.0\nrootdir: /srv/users/dev/repo\n',
    'Traceback (most recent call last):\n  File "/srv/users/dev/repo/pkg/client.py", line 3\n',
    'sh: 1: python3: not found\n',
]


def _default_limit() -> int:
    """The ceiling setting a launcher gets when it sets no environment variable."""
    env = {k: v for k, v in os.environ.items() if k != 'KAIROS_OPENAI_CLIENT_COMMAND_LIMIT'}
    out = subprocess.run([sys.executable, '-c', 'from kairos import config; print(config.OPENAI_CLIENT_COMMAND_LIMIT)'],
                         capture_output=True, text=True, env=env, check=True,
                         cwd=Path(__file__).resolve().parents[1])
    return int(out.stdout.strip().splitlines()[-1])


@pytest.fixture
def launcher_default(monkeypatch):
    monkeypatch.setattr(config, 'OPENAI_CLIENT_COMMAND_LIMIT', _default_limit())


def _bridge_after_output(output: str) -> ClientBridge:
    """A bridge whose client ran one ordinary command and printed ``output``."""
    bridge = ClientBridge(tools=_SHELL)

    def serve() -> None:
        bridge.outbox.get()
        bridge.inbox.put(output)

    threading.Thread(target=serve, daemon=True).start()
    assert bridge.call('bash', {'command': 'uname -a; python -m pytest -q'}) is not None
    return bridge


def _submit_check_commands(bridge: ClientBridge) -> list[str]:
    bridge.terminal_contract = ('bash', 'command', 'submit')
    bridge.completion_state['completion_reproduction'] = {'completion_has_edit': True}
    execution = oe.EngineExecution(bridge)
    execution.declared = ['connect']
    execution.phase = 'work'
    check = oe._empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
    return [check['command'], *execution.held_checks]


# ---------------------------------------------------------------- item 1

@pytest.mark.parametrize('output', _WINDOWS_OUTPUTS)
def test_windows_output_splits_submit_check_below_git_bash_ceiling(launcher_default, output):
    commands = _submit_check_commands(_bridge_after_output(output))
    assert len(commands) > 1
    assert all(len(c) <= _GIT_BASH_CEILING for c in commands), [len(c) for c in commands]
    sent = '\n'.join(commands)
    for name in ('kairos-tests-', 'kairos-final-tests-', 'kairos-declared-'):
        assert name in sent


@pytest.mark.parametrize('output', _LINUX_OUTPUTS)
def test_linux_output_sends_submit_check_whole(launcher_default, output):
    commands = _submit_check_commands(_bridge_after_output(output))
    assert len(commands) == 1
    assert len(commands[0]) > _GIT_BASH_CEILING


def test_no_client_output_yet_sends_check_whole(launcher_default):
    commands = _submit_check_commands(ClientBridge(tools=_SHELL))
    assert len(commands) == 1


def test_env_zero_means_no_ceiling_even_on_windows(monkeypatch):
    monkeypatch.setattr(config, 'OPENAI_CLIENT_COMMAND_LIMIT', 0)
    commands = _submit_check_commands(_bridge_after_output(_WINDOWS_OUTPUTS[0]))
    assert len(commands) == 1 and len(commands[0]) > _GIT_BASH_CEILING


def test_env_explicit_ceiling_applies_on_linux_output(monkeypatch):
    monkeypatch.setattr(config, 'OPENAI_CLIENT_COMMAND_LIMIT', 6000)
    commands = _submit_check_commands(_bridge_after_output(_LINUX_OUTPUTS[0]))
    assert len(commands) > 1
    assert all(len(c) <= 6000 for c in commands), [len(c) for c in commands]


def test_env_variable_is_read_at_import():
    env = dict(os.environ, KAIROS_OPENAI_CLIENT_COMMAND_LIMIT='0')
    out = subprocess.run([sys.executable, '-c', 'from kairos import config; print(config.OPENAI_CLIENT_COMMAND_LIMIT)'],
                         capture_output=True, text=True, env=env, check=True,
                         cwd=Path(__file__).resolve().parents[1])
    assert out.stdout.strip().splitlines()[-1] == '0'
    assert _default_limit() != 0, 'unset variable must not mean "no ceiling": detection must stay on'


def test_location_writes_follow_the_same_ceiling(launcher_default):
    from kairos.extensions.daimones.core.ciclope import completion_locations as cl

    assert cl.client_command_limit(_bridge_after_output(_LINUX_OUTPUTS[0])) == 0
    windows = cl.client_command_limit(_bridge_after_output(_WINDOWS_OUTPUTS[2]))
    assert 0 < windows <= _GIT_BASH_CEILING


# ---------------------------------------------------------------- item 2

_MIXED = {
    'type': 'object',
    'properties': {'a': {'type': 'string'}},
    'patternProperties': {'^x-': {'type': 'string'}},
}


def test_pattern_key_with_valid_value_is_accepted():
    assert ClientValidator(_MIXED).is_valid({'a': 'q', 'x-trace': 'id'})


def test_pattern_key_with_invalid_value_is_refused():
    assert not ClientValidator(_MIXED).is_valid({'a': 'q', 'x-trace': 5})


def test_unmatched_key_passes_when_additional_properties_default():
    assert ClientValidator(_MIXED).is_valid({'a': 'q', 'count': 5})


def test_unmatched_key_passes_when_additional_properties_true():
    assert ClientValidator({**_MIXED, 'additionalProperties': True}).is_valid({'a': 'q', 'count': 5})


def test_unmatched_key_refused_when_additional_properties_false():
    schema = {**_MIXED, 'additionalProperties': False}
    assert not ClientValidator(schema).is_valid({'a': 'q', 'count': 5})
    assert ClientValidator(schema).is_valid({'a': 'q', 'x-trace': 'id'})


def test_unmatched_key_checked_against_additional_properties_schema():
    schema = {**_MIXED, 'additionalProperties': {'type': 'integer'}}
    assert ClientValidator(schema).is_valid({'a': 'q', 'count': 5})
    assert not ClientValidator(schema).is_valid({'a': 'q', 'count': 'five'})


def test_declared_property_still_validated():
    assert not ClientValidator(_MIXED).is_valid({'a': 1, 'x-trace': 'id'})


# ---------------------------------------------------------------- item 4

_HYPOTHESIS = 'the function returns the wrong value'
_WORKER_ORDER = 'ORDINE-AL-WORKER-93 rewrite app.py and rerun pytest'
_LAST_VALUE = 'VALUE-E4-PRINTED-61'


@pytest.fixture()
def clean_registries(monkeypatch):
    from kairos.core import registries

    saved = registries._capture_state()
    registries._reset_all()
    yield registries
    monkeypatch.undo()
    registries._restore_state(saved)


def _register_dedalo() -> None:
    from kairos.core import registries
    from kairos.core.schemas import Capability, DaimonSpec, Result

    registries.register_daimon(DaimonSpec(
        name='dedalo', nickname='Dedalo', description='Writes code and files.',
        match_patterns=(r'codice',), tools=('execute_task', 'run_command', 'deliver_file'),
        system_prompt='HAT-DEDALO', handle=lambda task, _ctx: Result(task.id, 'ok', 'done'),
        strumenti_che_scrivono=('scrivi_file',),
        capabilities=(
            Capability('execute_task', 'Writes files.', {'nome': 'str'}),
            Capability('run_command', 'Runs commands.', {'nome': 'str', 'comando': 'str'}),
            Capability('deliver_file', 'Delivers a file.', {'percorso': 'str'}),
        ),
    ))
    registries.register_daimon(DaimonSpec(
        name='demiurgo', nickname='il Demiurgo', description='Judges technical work.',
        match_patterns=(), tools=(), system_prompt='HAT-DEMIURGO',
        handle=lambda task, _ctx: Result(task.id, 'ok', 'done'),
    ))


def _material_d_after_red_judged_then_green(monkeypatch, past_cap: bool = False) -> str:
    """Red round, NOT DONE verdict with a worker order, then a green round: what D receives."""
    from kairos.core import guardia_uscita
    from kairos.core.router_engine import _ANALISI_DEMIURGO, esegui_turno

    _register_dedalo()
    monkeypatch.setattr(config, 'DEDALO_PRIMA_STESURA', False, raising=False)
    monkeypatch.setattr(config, 'DEDALO_FRESCO_PRIMA', False, raising=False)
    monkeypatch.setattr(config, 'DEMIURGO_CORREGGE_DEDALO', True, raising=False)
    monkeypatch.setattr(config, 'DEMIURGO_SCRIVE_PROMPT', False, raising=False)
    phases: list[str] = []
    material_d = ''

    def executor(system: str, _instruction: str, name: str) -> str:
        nonlocal material_d
        phases.append(name)
        if len(phases) > 30:
            raise AssertionError(phases)
        if name == 'C:demiurgo' and system.startswith(_ANALISI_DEMIURGO[:40]):
            return 'KIND: code fix\nCONTEXT: none\nUSER: none'
        if name == 'orientamento':
            return 'HANDOFF dedalo: fix the program'
        if name == 'C:dedalo' and phases.count('C:dedalo') == 1:
            guardia_uscita.registra_stato_lavoro('dedalo', 'app.py', True)
            guardia_uscita.registra_run('dedalo', '', [{
                'nome': 'pytest', 'risultato': 'exit_code=1\nFAILED test_app.py::test_value',
                'exit_code': 1}])
            return 'SUMMARY: app.py changed but test red'
        if name == 'C:demiurgo':
            return ('OUTCOME: NOT DONE\nSIGNAL: pytest returned exit_code=1 on test_app.py::test_value.\n'
                    f'HYPOTHESIS: {_HYPOTHESIS}\nDEDALO_TASK: {_WORKER_ORDER}')
        if name == 'C:dedalo':
            if past_cap:
                # Past the corrective-cycle cap the stored verdict carries the judge's order for the worker.
                from kairos.extensions.observability.dedalo_esecuzioni import ricorda_verdetto

                ricorda_verdetto('NON FATTO', f'{_HYPOTHESIS}\nNext step for the worker: {_WORKER_ORDER}')
            guardia_uscita.registra_stato_lavoro('dedalo', 'app.py', True)
            guardia_uscita.registra_run('dedalo', _LAST_VALUE, [
                {'nome': 'pytest', 'risultato': 'exit_code=0\n1 passed', 'exit_code': 0},
                {'nome': 'esegui_comando', 'risultato': _LAST_VALUE, 'exit_code': 0}])
            return 'SUMMARY: ' + _LAST_VALUE
        if name == 'D':
            material_d = system
            return _LAST_VALUE
        raise AssertionError(name)

    esegui_turno(
        guscio_a='A', contesto='B', coda_volatile='ORA', richiesta='Correggi il programma in app.py.',
        prompt_empatico='D', sovracontesto='', cappello_c='C', cappello_d='D', esecutore=executor,
        daimon_disponibili={'dedalo': 'HAT-DEDALO', 'demiurgo': 'HAT-DEMIURGO'}, daimon_eredita_ab=True,
    )

    assert 'D' in phases
    return material_d


def _not_confirmed_block(material: str) -> str:
    start = material.index('[WORK NOT CONFIRMED')
    return material[start:material.index(']', start) + 1]


@pytest.mark.parametrize('past_cap', [False, True])
def test_judge_order_stays_out_of_work_not_confirmed_block(monkeypatch, clean_registries, past_cap):
    block = _not_confirmed_block(_material_d_after_red_judged_then_green(monkeypatch, past_cap))
    # The judge's reason is kept, the order meant for the worker is not.
    assert _HYPOTHESIS in block
    assert 'ORDINE-AL-WORKER-93' not in block
    assert 'Next step for the worker' not in block


def test_judge_order_never_reaches_d_material(monkeypatch, clean_registries):
    assert 'ORDINE-AL-WORKER-93' not in _material_d_after_red_judged_then_green(monkeypatch)


# ---------------------------------------------------------------- item 6

_ITALIAN_TAIL = 'per favore, la richiesta è questa: come si configura il server della posta e perché non parte?'


@pytest.mark.parametrize('verb', ['rispondimi', 'rispondete', 'risponda', 'scrivimi', 'scrivete', 'scriva',
                                  'Rispondimi', 'SCRIVIMI'])
def test_explicit_italian_verb_forms_ask_for_english(verb):
    from kairos.core.router_engine import _lingua_richiesta

    assert _lingua_richiesta(f'{verb} in inglese, {_ITALIAN_TAIL}') == 'English'


@pytest.mark.parametrize('verb', ['rispondimi', 'rispondete', 'risponda', 'scrivimi', 'scrivete', 'scriva'])
def test_explicit_italian_request_over_english_prose(verb):
    from kairos.core.router_engine import _lingua_richiesta

    text = (f'{verb} sempre in italiano. How do I configure the mail server and why does it not start '
            'when the machine boots up in the morning?')
    assert _lingua_richiesta(text) == 'Italian'


def test_descriptive_risponde_is_not_a_language_request():
    from kairos.core.router_engine import _lingua_richiesta

    assert _lingua_richiesta(f'Il programma risponde in inglese, {_ITALIAN_TAIL}') == 'Italian'


def test_descriptive_risponde_does_not_override_english_prose():
    from kairos.core.router_engine import _lingua_richiesta

    text = ('The bot risponde in italiano to everyone, and I want to know why it does that and how '
            'I can change the setting for the users of the English channel.')
    assert _lingua_richiesta(text) == 'English'
