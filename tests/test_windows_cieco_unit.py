"""Test ciechi Windows: python3 rotto e tetto 8191 sulla riga di comando.

Il client finto esegue ogni comando in POSIX sh. Due vincoli della macchina
Windows, applicati solo dal client: `python3` e' uno stub che esce 9009 senza
stampare nulla; una riga oltre 8191 caratteri viene tagliata prima di `sh -c`.
Le sonde dell'engine girano dalle funzioni pubbliche. Nessun modello.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from kairos.core.client_tools import BRIDGE, ClientBridge

from client_shell import SH, client_env

_LIMITE = 8191
_SHELL = [{
    'type': 'function',
    'function': {
        'name': 'bash',
        'description': 'Run a shell command',
        'parameters': {
            'type': 'object',
            'properties': {'command': {'type': 'string', 'description': 'shell command'}},
            'required': ['command'],
        },
    },
}]
_REQUEST_CONNECT = (
    '## Interface\n\n'
    'Type: Function\n'
    'Name: connect\n'
    'Input: host, port, timeout=None\n'
)
_REQUEST_HELPER = 'The bug is in helper.py.'

pytestmark = pytest.mark.skipif(
    SH is None or shutil.which('git') is None,
    reason='le sonde sono POSIX sh e servono git')


@pytest.fixture(autouse=True)
def _no_declared_ceiling(monkeypatch):
    """No launcher declares the ceiling: the engine must learn the platform from the client."""
    from kairos import config

    monkeypatch.setattr(config, 'OPENAI_CLIENT_COMMAND_LIMIT', -1)


def _git(repo: Path, *arguments: str) -> None:
    subprocess.check_call(['git', *arguments], cwd=repo, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)


def _repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / 'pkg').mkdir()
    (path / 'pkg' / 'client.py').write_text('def connect(host, port):\n    return (host, port)\n')
    (path / 'helper.py').write_text('def helper():\n    return 1\n')
    (path / 'tests').mkdir()
    (path / 'tests' / 'test_client.py').write_text(
        'from pkg.client import connect\n\ndef test_connect():\n    assert connect("h", 1)\n')
    _git(path, 'init', '-q')
    _git(path, 'config', 'user.email', 'blind@example.test')
    _git(path, 'config', 'user.name', 'blind')
    _git(path, 'add', '.')
    _git(path, 'commit', '-qm', 'base')
    return path


def _stub_python3(bindir: Path) -> None:
    """`python3` come alias Microsoft Store: esiste, non fa nulla, esce 9009."""
    stub = bindir / 'python3'
    stub.write_text('#!/bin/sh\nexit 9009\n', encoding='utf-8')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)


def _windows_env(tmp_path: Path, *, python3_rotto: bool) -> dict[str, str]:
    """PATH del client: `python` reale; `python3` stub oppure quello di sistema; `uname` di Git Bash."""
    bindir = tmp_path / 'win-bin'
    bindir.mkdir()
    uname = bindir / 'uname'
    uname.write_text('#!/bin/sh\necho MINGW64_NT-10.0-26100\n', encoding='utf-8')
    uname.chmod(uname.stat().st_mode | stat.S_IEXEC)
    python = bindir / 'python'
    if os.name == 'nt':  # a symlink needs a privilege here: a sh wrapper runs the same interpreter
        python.write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n', encoding='utf-8')
    else:
        python.symlink_to(sys.executable)
    if python3_rotto:
        _stub_python3(bindir)
    env = os.environ.copy()
    env['PATH'] = str(bindir) + os.pathsep + env.get('PATH', '')
    tmp = tmp_path / 'client-tmp'
    tmp.mkdir()
    env['TMPDIR'] = str(tmp)
    # Resolved by the client's own sh: Windows cannot launch an extensionless script directly.
    if python3_rotto:
        ran = subprocess.run([SH, '-c', 'python3'], env=client_env(env), capture_output=True, text=True)
        # POSIX tiene solo 8 bit: 9009 diventa 49. Lo stub resta `exit 9009`.
        assert ran.returncode != 0 and ran.stdout == '' and ran.stderr == ''
    ran_py = subprocess.run([SH, '-c', "python -c 'print(1)'"], env=client_env(env),
                            capture_output=True, text=True)
    assert ran_py.returncode == 0 and ran_py.stdout.strip() == '1'
    return env


@contextmanager
def _client(repo: Path, request: str, env: dict[str, str], *, taglia: bool
            ) -> Iterator[tuple[ClientBridge, list[str]]]:
    """Client che esegue in `sh -c` senza shell=True; registra ogni riga ricevuta."""
    from kairos.core import guardia_uscita

    bridge = ClientBridge(tools=_SHELL)
    calls: list[str] = []
    stop = object()

    def loop() -> None:
        while True:
            item = bridge.outbox.get()
            if item is stop:
                break
            command = json.loads(item[2])['command']
            calls.append(command)
            eseguito = command[:_LIMITE] if taglia and len(command) > _LIMITE else command
            ran = subprocess.run(
                [SH, '-c', eseguito], cwd=repo, env=client_env(env), capture_output=True,
                text=True, timeout=60)
            output = (ran.stdout or '') + (ran.stderr or '')
            if ran.returncode:
                output += f'\n(exit {ran.returncode})\n'
            bridge.inbox.put(output)

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    token = BRIDGE.set(bridge)
    correnti = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente=request))
    try:
        # A worker's first look at the machine; the engine learns the platform from its output.
        bridge.call('bash', {'command': 'uname -s'}, heartbeat=True)
        calls.clear()
        yield bridge, calls
    finally:
        guardia_uscita._correnti.reset(correnti)
        BRIDGE.reset(token)
        bridge.outbox.put(stop)
        thread.join(timeout=5)


def _esegui_controllo(bridge: ClientBridge, execution: Any, check: dict[str, Any]) -> str:
    """Manda al client ogni comando del controllo del submit, come fa advance, e unisce le uscite."""
    comandi = [check['command'], *execution.held_checks]
    return '\n'.join(bridge.call('bash', {'command': c}, heartbeat=True) for c in comandi)


def _stato_vuoto() -> dict[str, Any]:
    return {'ciclope_written_text': '', 'ciclope_outputs_text': '',
            'storia_chiamate': [], 'verdetti_ciclope': []}


def _dopo_la_prima_modifica(bridge: ClientBridge) -> None:
    """Le wrap dell'engine scrivono in TMPDIR: senza questo il gate della prima edit le ferma."""
    bridge.completion_state['first_edit_passed'] = True


def _consegna_connect(repo: Path) -> None:
    (repo / 'pkg' / 'client.py').write_text(
        'def connect(host, port, timeout=None):\n    return (host, port)\n')


def _nessun_comando_oltre_il_tetto(calls: list[str]) -> None:
    lunghi = [len(c) for c in calls if len(c) > _LIMITE]
    assert not lunghi, f'comandi oltre {_LIMITE}: {lunghi}'


def _file_intatto(tmpdir: Path, prefisso: str, atteso: str) -> Path:
    # Scripts live in the client's private per-user directory, never loose in TMPDIR.
    assert not list(tmpdir.glob(prefisso + '-*.py'))
    trovati = sorted(tmpdir.glob('kairos-*/' + prefisso + '-*.py'))
    assert trovati, f'nessun file {prefisso}-*.py consegnato in {tmpdir}/kairos-<uid>'
    testo = trovati[0].read_text(encoding='utf-8')
    assert testo == atteso
    return trovati[0]


# --- python3 rotto, python funziona -------------------------------------------

def test_declared_but_absent_con_python3_rotto_vede_il_nome_consegnato(tmp_path):
    from kairos.extensions.daimones.core.ciclope.ciclope_guard import declared_but_absent

    repo = _repo(tmp_path / 'repo')
    _consegna_connect(repo)
    env = _windows_env(tmp_path, python3_rotto=True)
    with _client(repo, _REQUEST_CONNECT, env, taglia=False):
        assert declared_but_absent(_stato_vuoto()) == []


def test_declared_but_absent_con_python3_rotto_vede_il_nome_mancante(tmp_path):
    from kairos.extensions.daimones.core.ciclope.ciclope_guard import declared_but_absent

    repo = _repo(tmp_path / 'repo')
    env = _windows_env(tmp_path, python3_rotto=True)
    stato = _stato_vuoto()
    # Se la sonda non gira, il fallback legge il testo scritto e tace il buco.
    stato['ciclope_written_text'] = 'def connect(host, port, timeout=None):\n    return (host, port)\n'
    with _client(repo, _REQUEST_CONNECT, env, taglia=False):
        assert declared_but_absent(stato) == ['connect']


def test_source_diff_con_python3_rotto_restituisce_le_impronte(tmp_path):
    from kairos.extensions.daimones.core.ciclope.source_recovery import source_diff

    repo = _repo(tmp_path / 'repo')
    env = _windows_env(tmp_path, python3_rotto=True)
    with _client(repo, _REQUEST_CONNECT, env, taglia=False) as (bridge, _calls):
        prima = source_diff(['pkg/client.py'])
        assert isinstance(prima, dict) and 'pkg/client.py' in prima
        _consegna_connect(repo)
        bridge.call('bash', {'command': 'true'})
        dopo = source_diff(['pkg/client.py'])
        assert isinstance(dopo, dict)
        assert dopo['pkg/client.py'] and dopo['pkg/client.py'] != prima['pkg/client.py']


def test_review_locations_con_python3_rotto_restituisce_i_fatti(tmp_path):
    from kairos.extensions.daimones.core.ciclope.completion_locations import review_locations

    repo = _repo(tmp_path / 'repo')
    env = _windows_env(tmp_path, python3_rotto=True)
    with _client(repo, _REQUEST_HELPER, env, taglia=False):
        misurato = review_locations(_stato_vuoto())
        nominati = [f for f in misurato['location_facts'] if f['kind'] == 'named_unmeasured']
        assert nominati and {f['path'] for f in nominati} == {'helper.py'}
        assert 'unavailable' not in misurato['location_measurement']


def test_empty_diff_check_con_python3_rotto_ferma_il_nome_mancante(tmp_path):
    from kairos.extensions.channels.openai_engine import EngineExecution, _empty_diff_check

    repo = _repo(tmp_path / 'repo')
    env = _windows_env(tmp_path, python3_rotto=True)
    with _client(repo, _REQUEST_CONNECT, env, taglia=True) as (bridge, calls):
        bridge.terminal_contract = ('bash', 'command', 'submit')
        bridge.completion_state['completion_reproduction'] = {'completion_has_edit': True}
        execution = EngineExecution(bridge)
        execution.declared = ['connect']
        check = _empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
        assert check is not None
        esito = _esegui_controllo(bridge, execution, check)
        assert 'delivery-diff:' in esito
        assert 'declared by the request but absent' in esito
        assert 'connect' in esito
        _nessun_comando_oltre_il_tetto(calls)


def test_test_source_notice_con_python3_rotto_registra_le_sorgenti(tmp_path):
    from kairos.extensions.channels.openai_engine import (
        EngineExecution, _empty_diff_check, _test_source_notice)

    repo = _repo(tmp_path / 'repo')
    env = _windows_env(tmp_path, python3_rotto=True)
    with _client(repo, _REQUEST_CONNECT, env, taglia=False) as (bridge, _calls):
        _dopo_la_prima_modifica(bridge)
        execution = EngineExecution(bridge)
        execution.pending_command = 'pytest tests/test_client.py'
        execution.client_steps = 1
        avvolto = _test_source_notice(
            execution, 'bash', json.dumps({'command': execution.pending_command}))
        comando = json.loads(avvolto)['command']
        bridge.call('bash', {'command': comando})
        _consegna_connect(repo)
        execution.source_tests_seen = True
        bridge.terminal_contract = ('bash', 'command', 'submit')
        check = _empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
        assert check is not None
        esito = _esegui_controllo(bridge, execution, check)
        assert 'source files changed after the broadest test command' in esito
        assert 'pkg/client.py' in esito


def test_repeated_restore_con_python3_rotto_segnala_il_secondo_ripristino(tmp_path):
    from kairos.extensions.channels.openai_engine import EngineExecution, _repeated_restore_notice

    repo = _repo(tmp_path / 'repo')
    env = _windows_env(tmp_path, python3_rotto=True)
    with _client(repo, _REQUEST_CONNECT, env, taglia=False) as (bridge, _calls):
        _dopo_la_prima_modifica(bridge)
        execution = EngineExecution(bridge)

        def ripristina(passo: int) -> str:
            _consegna_connect(repo)
            execution.pending_command = 'git checkout -- pkg/client.py'
            execution.client_steps = passo
            avvolto = _repeated_restore_notice(
                execution, 'bash', json.dumps({'command': execution.pending_command}))
            return bridge.call('bash', {'command': json.loads(avvolto)['command']})

        primo = ripristina(1)
        assert 'Repeated restore' not in primo
        secondo = ripristina(2)
        assert 'Repeated restore' in secondo
        assert 'pkg/client.py' in secondo


def test_budget_notice_con_python3_rotto_nomina_la_patch_salvata(tmp_path, monkeypatch):
    from kairos import config
    from kairos.extensions.channels.openai_engine import EngineExecution, _step_budget_notice

    repo = _repo(tmp_path / 'repo')
    gitdir = Path(subprocess.check_output(
        ['git', 'rev-parse', '--absolute-git-dir'], cwd=repo, text=True).strip())
    (gitdir / 'kairos-saved-abcd1234.patch').write_text('diff --git a/x b/x\n', encoding='utf-8')
    env = _windows_env(tmp_path, python3_rotto=True)
    monkeypatch.setattr(config, 'OPENAI_CLIENT_STEP_LIMIT', 10)
    with _client(repo, _REQUEST_CONNECT, env, taglia=False) as (bridge, _calls):
        execution = EngineExecution(bridge)
        execution.client_steps = 7
        avvolto = _step_budget_notice(
            execution, 'bash', json.dumps({'command': 'git status'}))
        esito = bridge.call('bash', {'command': json.loads(avvolto)['command']})
        assert 'A saved patch is available' in esito
        assert 'kairos-saved-abcd1234.patch' in esito


# --- tetto 8191: nessuna riga oltre, contenuto consegnato intatto ---------------

def test_review_locations_oltre_il_tetto_consegna_lo_scanner_intatto(tmp_path):
    from kairos.extensions.daimones.core.ciclope import completion_locations
    from kairos.extensions.daimones.core.ciclope.completion_locations import review_locations

    repo = _repo(tmp_path / 'repo')
    env = _windows_env(tmp_path, python3_rotto=False)
    atteso = Path(completion_locations.__file__).read_text(encoding='utf-8')
    with _client(repo, _REQUEST_HELPER, env, taglia=True) as (_bridge, calls):
        misurato = review_locations(_stato_vuoto())
        _nessun_comando_oltre_il_tetto(calls)
        nominati = [f for f in misurato['location_facts'] if f['kind'] == 'named_unmeasured']
        assert nominati and {f['path'] for f in nominati} == {'helper.py'}
        _file_intatto(Path(env['TMPDIR']), 'kairos-locations', atteso)


def test_script_engine_oltre_il_tetto_arrivano_intatti_e_misurano(tmp_path):
    from kairos.extensions.channels.openai_engine import (
        EngineExecution, _TEST_SOURCE_STATE, _empty_diff_check, _test_source_notice)
    from kairos.extensions.daimones.core.ciclope.ciclope_guard import DECLARED_CHECK

    repo = _repo(tmp_path / 'repo')
    env = _windows_env(tmp_path, python3_rotto=False)
    with _client(repo, _REQUEST_CONNECT, env, taglia=True) as (bridge, calls):
        _dopo_la_prima_modifica(bridge)
        execution = EngineExecution(bridge)
        execution.pending_command = 'pytest tests/test_client.py'
        execution.client_steps = 1
        avvolto = _test_source_notice(
            execution, 'bash', json.dumps({'command': execution.pending_command}))
        bridge.call('bash', {'command': json.loads(avvolto)['command']})
        _file_intatto(Path(env['TMPDIR']), 'kairos-tests', _TEST_SOURCE_STATE)
        _consegna_connect(repo)
        execution.source_tests_seen = True
        execution.declared = ['connect']
        bridge.terminal_contract = ('bash', 'command', 'submit')
        bridge.completion_state['completion_reproduction'] = {'completion_has_edit': True}
        check = _empty_diff_check(execution, 'bash', json.dumps({'command': 'submit'}))
        assert check is not None
        esito = _esegui_controllo(bridge, execution, check)
        _nessun_comando_oltre_il_tetto(calls)
        _file_intatto(Path(env['TMPDIR']), 'kairos-declared', DECLARED_CHECK)
        assert 'source files changed after the broadest test command' in esito
        assert 'pkg/client.py' in esito
