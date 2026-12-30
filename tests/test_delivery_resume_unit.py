"""A channel continuation keeps the same delivery, using the real router and client shell."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import threading
from types import SimpleNamespace

import pytest

from client_shell import PYTHON, SH, run_sh
from kairos import config
from kairos.core import client_reads, client_tools, daimon, guardia_uscita, gusci, router_engine, router_turno
from kairos.core.proof_runs import on_original_code, reproduction_pair
from kairos.core.verifica_completamento import CommandOutput, regressions
from kairos.extensions.channels import openai_engine
from kairos.extensions.daimones.core.ciclope import ciclope_guard
from kairos.extensions.daimones.core.dedalo import dedalo, storia_file
from kairos.extensions.observability import dedalo_esecuzioni, traccia_gusci
from test_restart_cap_unit import clean_registries, _register

_TOOL = {'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}
_REQUEST = 'Fix the code in app.py.'


@pytest.fixture
def delivery(tmp_path, monkeypatch, clean_registries):
    _register(clean_registries)
    for key, value in {'DEDALO_SANDBOX': False, 'TEMPO_TURNO_S': 0.0,
                       'OPENAI_CLIENT_STEP_LIMIT': 0, 'DEDALO_PRIMA_STESURA': False,
                       'DEDALO_FRESCO_PRIMA': False, 'DEMIURGO_CORREGGE_DEDALO': False,
                       'DEMIURGO_SCRIVE_PROMPT': False}.items():
        monkeypatch.setattr(config, key, value)
    monkeypatch.setattr(config, 'TRACCIA_GUSCI', True)
    monkeypatch.setattr(config, 'TRACCE_ROOT', tmp_path / 'traces')
    repo = tmp_path / 'repo'
    repo.mkdir()
    for name, text in {'app.py': 'VALUE = 1\n', 'notes.txt': 'stable notes\n',
                       'test_app.py': 'def test_existing():\n    from app import VALUE\n    assert VALUE == 1\n'}.items():
        # newline='': the engine measures bytes, and Windows text mode would write CRLF.
        (repo / name).write_text(text, encoding='utf-8', newline='')
    for args in (['init', '-q'], ['add', '.'],
                 ['-c', 'user.name=Test', '-c', 'user.email=test@example.test', 'commit', '-qm', 'base']):
        subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True)
    return repo


def _turn(executor, state=None):
    def recorded(system, instruction, phase):
        reply = executor(system, instruction, phase)
        traccia_gusci.registra(modello='scripted', system=system, istruzione=instruction,
                              risposta=reply, ms=0.0)
        return reply

    return router_engine.esegui_turno(
        guscio_a='stable A', contesto='stable B', coda_volatile='stable date',
        richiesta=_REQUEST, prompt_empatico='D', sovracontesto='',
        cappello_c='C', cappello_d='D', esecutore=recorded,
        daimon_disponibili={'dedalo': 'Worker'}, daimon_eredita_ab=True, stato=state,
    )


@pytest.mark.skipif(SH is None, reason='the stand-in client needs POSIX sh (Git Bash on Windows)')
@pytest.mark.parametrize('first_has_tools', [True, False])
@pytest.mark.parametrize('resume_check', ['reads', 'verdict_once'])
def test_channel_resume_preserves_material_original_history_and_reads(delivery, monkeypatch, first_has_tools, resume_check):
    """Both channel reopen paths drive esegui_turno; only inference and the closing decision are scripted."""
    bridge = client_tools.ClientBridge(tools=[_TOOL])
    execution = openai_engine.EngineExecution(bridge)
    turn = SimpleNamespace(scope='resume-test', body={'model': 'scripted', 'tools': [_TOOL]})
    monkeypatch.setattr(openai_engine, '_ensure_extensions', lambda: None)
    monkeypatch.setattr(openai_engine, '_terminal_contract', lambda *a, **k: ('bash', 'command', 'submit'))
    closes = iter(['the requested check is still missing'] * 2 + [None] if first_has_tools else [None])
    monkeypatch.setattr(openai_engine, '_close', lambda *a, **k: next(closes))
    seen, snapshots = [], []
    round_number = 0

    def serve():
        while (event := bridge.outbox.get()) is not None:
            if event[0] != 'call':
                bridge.outbox.put(event)
                return
            done = run_sh(json.loads(event[2])['command'], cwd=delivery, capture_output=True, text=True,
                          env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
            bridge.inbox.put(CommandOutput(done.stdout + done.stderr, done.returncode))

    server = threading.Thread(target=serve, daemon=True)
    server.start()

    def route(ctx, inbound, **kwargs):
        nonlocal round_number
        round_number += 1
        state = kwargs.get('stato')
        if round_number >= 2:
            assert state.eseguiti == []
            assert state.prompt_c == snapshots[-1]['prompt_c']
        worker_history = {'storia_chiamate': []}

        def command(line):
            out = bridge.call('bash', {'command': line})
            record = bridge.completion_state['completion_history'][-1]
            guardia_uscita.registra_run('dedalo', '', [
                {'nome': 'bash', 'risultato': str(out), 'exit_code': record['exit_code']}])
            worker_history['storia_chiamate'].append(record)
            ciclope_guard.observe(worker_history, {'command': line}, str(out), False, lambda _: None)
            return out

        def model(system, instruction, phase):
            if phase == 'orientamento':
                return 'HANDOFF dedalo: fix the code'
            if phase == 'C:dedalo':
                seen.append((system, instruction))
                if not first_has_tools:
                    if round_number >= 2:
                        command('cat notes.txt')
                    return 'SUMMARY: inspected the workspace'
                if round_number == 1:
                    dedalo._ricorda_testa_di_inizio_turno(delivery)
                    dedalo_esecuzioni.ricorda_progetto(delivery)
                    command('cat notes.txt')
                    command(f"{PYTHON} -c 'from app import VALUE; assert VALUE == 2'")
                    command(f'{PYTHON} -m pytest -v -p no:cacheprovider test_app.py')
                    command("printf 'VALUE = 2\\n' > app.py")
                    command(f"{PYTHON} -c 'from app import VALUE; assert VALUE == 2'")
                    assert bridge.completion_state['completion_history'][1]['exit_code'] == 1
                    assert bridge.completion_state['completion_history'][-1]['exit_code'] == 0
                    command(f'{PYTHON} -m pytest -v -p no:cacheprovider test_app.py')
                    assert bridge.completion_state['completion_history'][-1]['exit_code'] == 1
                else:
                    registry = guardia_uscita.stato_estensioni()
                    dedalo._ricorda_testa_di_inizio_turno(delivery)
                    dedalo_esecuzioni.ricorda_progetto(delivery)
                    assert registry['progetti_inizio_turno'] is snapshots[0]['registro']['progetti_inizio_turno']
                    assert registry['progetti_inizio_turno'][str(delivery.resolve())]['app.py'] == snapshots[0]['original']
                    assert 'VALUE = 2' in dedalo_esecuzioni.diff_dall_inizio_turno()
                    if resume_check == 'reads':
                        assert 'stable notes' in instruction, 'reads not delivered to the worker'
                        assert instruction.index('stable notes') < instruction.index('Worker')
                        assert instruction.count('File: notes.txt') == 1
                    if resume_check == 'verdict_once':
                        assert instruction.count('the requested check is still missing') == 1
                    assert '<changes_so_far>' in instruction
                    assert instruction.index('</changes_so_far>') < instruction.index('Worker')
                    assert instruction.index('Worker') < instruction.index('[handoff from engine]')
                    assert snapshots[0]['prompt_c'] in system
                    assert 'stable date' in system
                    command(f"{PYTHON} -c 'from app import VALUE; assert VALUE == 2'")
                    history = registry['completion_history']
                    whole = bridge.completion_state['completion_history']
                    assert history == whole
                    assert on_original_code(history) == on_original_code(whole)
                    assert on_original_code(history)[:4] == [True, True, True, False]
                    assert on_original_code(history)[-1] is False
                    assert reproduction_pair(history)['red_on_original']
                    assert reproduction_pair(history)['passing_after_last_edit']
                    assert reproduction_pair(history) == reproduction_pair(whole)
                    assert regressions(history) == regressions(whole) == ['test_app.py::test_existing']
                guardia_uscita.registra_stato_lavoro('dedalo', str(delivery / 'app.py'), True)
                return 'SUMMARY: work recorded'
            return 'Report for the client'

        answer = _turn(model, state)
        saved = bridge.completion_state.get('ripresa_router')
        assert saved is not None, 'router must save delivery state before D'
        if first_has_tools:
            original = saved['registro']['progetti_inizio_turno'][str(delivery.resolve())]['app.py']
            assert original.endswith(hashlib.sha256(b'VALUE = 1\n').hexdigest())
            assert 'tempo_turno_inizio' not in saved['registro']
            assert not {key for key in guardia_uscita.stato_estensioni()
                        if key.endswith(('_turno', '_inizio_turno'))
                        and key not in dedalo_esecuzioni.CHIAVI_DELLA_CONSEGNA
                        and key not in {'riletture_annunciate_turno'}}
        snapshots.append({**saved, 'original': guardia_uscita.stato_estensioni().get(
            'progetti_inizio_turno', {}).get(str(delivery.resolve()), {}).get('app.py')})
        return SimpleNamespace(text=answer)

    monkeypatch.setattr(router_turno, 'esegui', route)
    try:
        openai_engine._engine(turn, execution, _REQUEST, '')
        server.join(timeout=10)
        event = bridge.outbox.get(timeout=10)
        if event[0] == 'error':
            raise event[1]
        assert event[0] == 'done', event
        assert round_number == (3 if first_has_tools else 2)
        assert bridge.completed_calls == (8 if first_has_tools else 2)
        assert bridge.completion_state.get('completion_probe_calls', 0) == 0
    finally:
        bridge.outbox.put(None)
        server.join(timeout=10)
        client_tools.BRIDGE.set(None)


@pytest.mark.parametrize('boundary', ['same', 'other_bridge', 'other_scope', 'other_turn', 'fresh', 'no_bridge'])
def test_interruption_restores_only_the_same_delivery(delivery, monkeypatch, boundary):
    """The real router saves on interruption and restores after its registry reset, without leaking scopes."""
    monkeypatch.setattr(config, 'DEDALO_STORIA_FILE', True)
    monkeypatch.setattr(storia_file, '_progetto', lambda: delivery)
    bridge = client_tools.ClientBridge(tools=[])
    token = client_tools.BRIDGE.set(bridge)
    traccia_gusci.inizia_turno('owner', 1)
    saved_original = None

    def interrupted(system, instruction, phase):
        nonlocal saved_original
        if phase == 'orientamento':
            return 'HANDOFF dedalo: inspect the code'
        if phase == 'C:dedalo':
            dedalo._ricorda_testa_di_inizio_turno(delivery)
            dedalo_esecuzioni.ricorda_progetto(delivery)
            saved_original = guardia_uscita.stato_estensioni()['progetti_inizio_turno']
            dedalo_esecuzioni.ricorda_ripristino(delivery)
            storia_file.annota('Before interruption', 'The original investigation.')
            guardia_uscita.stato_estensioni()['riletture_annunciate_turno'] = {'riletture_annunciate': {'x': 2}}
            raise RuntimeError('scripted interruption')
        return 'Report'

    try:
        with pytest.raises(router_engine.TurnoInterrotto, match='scripted interruption') as caught:
            _turn(interrupted)
        state = caught.value.stato
        assert 'registro' not in dataclasses.asdict(state)
        saved = bridge.completion_state.get('ripresa_router')
        assert saved is not None
        assert saved['registro']['progetti_inizio_turno'] is saved_original
        assert storia_file._CHIAVE_TURNO in saved['registro']
        if boundary == 'other_bridge':
            other = client_tools.ClientBridge(tools=[])
            other.completion_state['ripresa_router'] = saved
            client_tools.BRIDGE.set(other)
        elif boundary == 'other_scope':
            traccia_gusci.inizia_turno('another owner', 1)
        elif boundary == 'other_turn':
            traccia_gusci.inizia_turno('owner', 2)
        elif boundary == 'no_bridge':
            client_tools.BRIDGE.set(None)
        if boundary == 'fresh':
            state = None
        observed = []

        def resumed(system, instruction, phase):
            if phase == 'orientamento':
                return 'HANDOFF dedalo: inspect the code'
            if phase == 'C:dedalo':
                registry = guardia_uscita.stato_estensioni()
                observed.append(registry.get('progetti_inizio_turno'))
                if boundary == 'same':
                    assert dedalo_esecuzioni.progetti_ripristinati() == [str(delivery.resolve())]
                    storia_file.annota('After interruption', 'The continuation.')
                    journal = storia_file.percorso().read_text(encoding='utf-8')
                    assert 'The original investigation.' in journal
                    assert 'The continuation.' in journal
                else:
                    assert dedalo_esecuzioni.progetti_ripristinati() == []
                assert 'riletture_annunciate_turno' not in registry
                return 'SUMMARY: inspected the code'
            if phase == 'D':
                assert ('[WORK STOPPED:' in system) is (boundary == 'same')
            return 'Report'

        _turn(resumed, state)
        assert observed
        if boundary == 'same':
            assert observed[0] is saved_original
        else:
            assert observed[0] is None
    finally:
        traccia_gusci.fine_turno()
        client_tools.BRIDGE.reset(token)


@pytest.mark.skipif(SH is None, reason='the client needs POSIX sh')
@pytest.mark.parametrize('absolute', [False, True])
@pytest.mark.parametrize('edit', ['other', 'same', 'reread', 'unknown', 'restore', 'copy_dir',
                                   'multi_sed', 'script', 'two_writes', 'missing', 'unreadable',
                                   'external', 'empty', 'cd', 'no_read', 'truncated', 'no_python',
                                   'too_large', 'bounded', 'dedup', 'wire_budget', 'partial_wire', 'crlf',
                                   'cd_separate', 'cd_anchored', 'cd_failed', 'relative_cwd',
                                   'recursive_grep', 'transport_crlf'])
def test_remote_reads_reach_first_resumed_worker_without_host_access(delivery, monkeypatch, absolute, edit, dialect='posix'):
    """Only the shell subprocess opens repository files; the engine sees bridge replies alone."""
    monkeypatch.setattr(config, 'CLIENT_RED_CHECK_FIRST', False)
    # Diff and repository-test measurements have their own tests; keep only the read-refresh probe.
    monkeypatch.setattr(router_engine, '_client_probe', lambda *_: None)
    tool = json.loads(json.dumps(_TOOL))
    if edit == 'relative_cwd':
        tool['function']['parameters']['properties']['cwd'] = {'type': 'string'}
        tool['function']['parameters']['required'].append('cwd')
        prepared = run_sh('mkdir src && cp notes.txt app.py src/', cwd=delivery, capture_output=True, text=True)
        assert prepared.returncode == 0, prepared.stderr
    if dialect != 'posix':
        tool['function']['description'] = dialect
    bridge = client_tools.ClientBridge(tools=[tool])
    execution = openai_engine.EngineExecution(bridge)
    turn = SimpleNamespace(scope='remote-read-test', body={'model': 'scripted', 'tools': [tool]})
    monkeypatch.setattr(openai_engine, '_ensure_extensions', lambda: None)
    monkeypatch.setattr(openai_engine, '_terminal_contract', lambda *a, **k: ('bash', 'command', 'submit'))
    closes = iter(['a further check is needed', None])
    monkeypatch.setattr(openai_engine, '_close', lambda *a, **k: next(closes))
    original_open = Path.open

    def engine_open(path, *args, **kwargs):
        assert delivery not in (path, *path.parents), 'engine opened a client file'
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', engine_open)
    monkeypatch.setattr(daimon, '_impronta_file', lambda *_: pytest.fail('engine fingerprinted client files'))
    commands, probes = [], []
    if edit == 'bounded':
        monkeypatch.setattr(daimon, 'TETTO_FINESTRA_NUDO', 3 * 60)
    if edit in ('wire_budget', 'partial_wire'):
        monkeypatch.setattr(daimon, 'TETTO_FINESTRA_NUDO', 3 * 92160)
        monkeypatch.setattr(daimon, 'TETTO_RISULTATO_NUDO', 16384)
    if edit == 'no_python':
        (delivery / 'empty-bin').mkdir()

    def serve():
        client_cwd = delivery
        while (event := bridge.outbox.get()) is not None:
            if event[0] != 'call':
                bridge.outbox.put(event)
                return
            line = json.loads(event[2])['command']
            commands.append(line)
            if event[3:] == ('engine',):
                probes.append(line)
            if dialect == 'powershell':
                done = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', line],
                                      cwd=delivery, capture_output=True, text=True)
            elif dialect == 'cmd.exe':
                done = subprocess.run(['cmd.exe', '/d', '/s', '/c', line],
                                      cwd=delivery, capture_output=True, text=True)
            else:
                env = {**os.environ, 'PATH': str(delivery / 'empty-bin')} if edit == 'no_python' and event[3:] == ('engine',) else None
                call_cwd = client_cwd / json.loads(event[2]).get('cwd', '')
                done = run_sh(line, cwd=call_cwd, capture_output=True, text=True, env=env)
                if edit in ('cd_separate', 'cd_anchored', 'cd_failed') and line.startswith('cd '):
                    # The fake client remembers the directory actually entered by
                    # its shell, including a successful cd followed by failing code.
                    client_cwd = (client_cwd / shlex.split(line)[1]).resolve()
            if edit == 'truncated' and event[3:] == ('engine',):
                done.stdout = done.stdout[:30]
            if edit == 'transport_crlf' and event[3:] == ('engine',):
                done.stdout = done.stdout.replace('\n', '\r\n')
            if edit in ('wire_budget', 'partial_wire') and event[3:] == ('engine',):
                # The race client limits bytes, not Python characters. A cut must
                # preserve independently framed file records that arrived whole.
                done.stdout = done.stdout.encode('utf-8')[:(65536 if edit == 'wire_budget' else 500)].decode('utf-8', errors='ignore')
            bridge.inbox.put(json.dumps({'stdout': done.stdout, 'stderr': done.stderr, 'exit_code': done.returncode})
                             if absolute else CommandOutput(done.stdout + done.stderr, done.returncode))

    server = threading.Thread(target=serve, daemon=True)
    server.start()
    round_number = 0
    observed = []

    def route(ctx, inbound, **kwargs):
        nonlocal round_number
        round_number += 1

        def command(line):
            if dialect != 'posix' and line.startswith('cat '):
                line = ('Get-Content ' if dialect == 'powershell' else 'type ') + '.\\' + line[4:]
            out = bridge.functions()[0](command=line, **({'cwd': 'src'} if edit == 'relative_cwd' else {}))
            record = bridge.completion_state['completion_history'][-1]
            assert record['argomenti']['command'] == line
            guardia_uscita.registra_run('dedalo', '', [
                {'nome': 'bash', 'risultato': str(out), 'exit_code': record['exit_code']}])
            return out

        def model(system, instruction, phase):
            if phase == 'orientamento':
                return 'HANDOFF dedalo: inspect the code'
            if phase == 'C:dedalo':
                if round_number == 1:
                    if edit in ('cd_separate', 'cd_anchored', 'cd_failed'):
                        command("mkdir src && printf 'child notes\\n' > src/notes.txt")
                        if edit == 'cd_anchored':
                            command('cd ' + shlex.quote(delivery.as_posix()))
                        command('cd src && false' if edit == 'cd_failed' else 'cd src')
                        command('cat notes.txt')
                        command('cd ..')
                    elif edit == 'recursive_grep':
                        command('grep -rn VALUE .')
                    elif edit == 'no_read':
                        command('echo no-files-read')
                    else:
                        notes = shlex.quote((delivery / 'notes.txt').as_posix()) if absolute else 'notes.txt'
                        command(('cd ' + shlex.quote(delivery.as_posix()) + ' && ' if edit == 'cd' else '')
                                + 'cat ' + notes)
                        command('cat app.py')
                        command('cat missing.txt')
                        changes = {
                            'other': "printf 'new notes\\n' > app.py",
                            'same': "printf 'new notes\\n' > notes.txt",
                            'reread': "printf 'new notes\\n' > notes.txt && cat notes.txt",
                            'unknown': 'sh -c ' + shlex.quote("printf 'new notes\\n' > notes.txt"),
                            'restore': "printf 'new notes\\n' > notes.txt && cat notes.txt && git restore -- notes.txt",
                            'copy_dir': "mkdir incoming && printf 'new notes\\n' > incoming/notes.txt && cp incoming/notes.txt .",
                            'multi_sed': "sed -i 's/stable/new/' notes.txt app.py",
                            'script': "printf \"printf 'new notes\\\\n' > notes.txt\\n\" > fix.sh && sh fix.sh",
                            'two_writes': "printf 'new code\\n' > app.py; printf 'new notes\\n' > notes.txt",
                            'missing': 'mv notes.txt removed-notes.txt',
                            'unreadable': 'mv notes.txt removed-notes.txt && mkdir notes.txt',
                            'empty': ': > notes.txt',
                            'cd': "printf 'new notes\\n' > notes.txt",
                            'external': 'echo external-change-next',
                            'truncated': 'echo client-cuts-probe-output',
                            'no_python': 'echo interpreter-unavailable-at-probe',
                            'too_large': PYTHON + ' -c ' + shlex.quote("open('notes.txt', 'w').write('x' * 100000)"),
                            'bounded': 'echo keep-most-recent-read',
                            'dedup': 'cat notes.txt',
                            'wire_budget': PYTHON + ' -c ' + shlex.quote(
                                "open('app.py','w',encoding='utf-8').write('VALUE = 1\\n' + '\u754c' * 10000); "
                                "open('notes.txt','w',encoding='utf-8').write('stable notes\\n' + '\u754c' * 10000)"),
                            'partial_wire': PYTHON + ' -c ' + shlex.quote("open('notes.txt','w').write('x' * 10000)"),
                            'crlf': PYTHON + ' -c ' + shlex.quote("open('notes.txt','wb').write(b'new notes\\r\\nsecond line\\r\\n')"),
                            'relative_cwd': 'echo required-relative-working-directory',
                            'transport_crlf': 'echo native-newlines-in-protocol',
                        }
                        command(changes[edit])
                else:
                    observed.append(instruction)
                    if edit in ('no_read', 'cd_separate', 'cd_failed', 'recursive_grep'):
                        assert 'File: ' not in instruction
                    else:
                        if edit == 'cd_anchored':
                            assert 'child notes' in instruction
                            assert 'stable notes' not in instruction
                        elif edit == 'relative_cwd':
                            assert '[unavailable: required client cwd is relative]' in instruction
                            assert 'stable notes' not in instruction
                        elif edit == 'wire_budget':
                            assert '\u754c' * 10000 in instruction
                            assert '[unavailable: output budget exceeded]' in instruction
                        elif edit == 'partial_wire':
                            assert '[unavailable:' in instruction
                            assert 'stable notes' not in instruction
                        elif edit == 'crlf':
                            assert 'new notes\r\nsecond line\r\n' in instruction
                            assert 'stable notes' not in instruction
                        elif edit in ('missing', 'unreadable', 'truncated', 'no_python', 'too_large'):
                            assert 'unavailable' in instruction.lower()
                            assert 'stable notes' not in instruction
                            if edit == 'missing':
                                assert '[unavailable: missing]' in instruction
                            elif edit == 'unreadable':
                                assert '[unavailable: read failed]' in instruction
                            elif edit in ('truncated', 'no_python'):
                                assert 'File: app.py' in instruction
                                assert 'notes.txt' in instruction
                        elif edit == 'bounded':
                            assert 'VALUE = 1' in instruction
                            assert 'stable notes' not in instruction
                        elif edit == 'dedup':
                            assert instruction.count('stable notes') == 1
                        elif edit == 'empty':
                            assert 'File: ' in instruction and 'stable notes' not in instruction
                            assert 'empty file' in instruction
                        elif edit in ('same', 'reread', 'unknown', 'copy_dir', 'script', 'two_writes', 'external', 'cd'):
                            assert 'new notes' in instruction
                            assert 'stable notes' not in instruction
                        elif edit == 'multi_sed':
                            assert 'new notes' in instruction and 'stable notes' not in instruction
                        else:
                            assert 'stable notes' in instruction
                            if edit == 'other':
                                assert 'new notes' in instruction
                        assert ('VALUE = 1' in instruction) is (edit not in ('other', 'two_writes', 'truncated', 'no_python', 'relative_cwd', 'cd_anchored'))
                        assert 're-read at resume' in instruction
                        assert 'File: missing.txt' not in instruction
                        assert instruction.index('File: ') < instruction.index('Worker')
                    assert 'No subsequent writes' not in instruction
                    assert 'full output' not in instruction
                    assert 'a further check is needed' in instruction
                guardia_uscita.registra_stato_lavoro('dedalo', 'app.py', True)
                return 'SUMMARY: inspected the workspace'
            return 'Report for the client'

        answer = _turn(model, kwargs.get('stato'))
        if round_number == 1 and edit == 'external':
            done = run_sh("printf 'new notes\\n' > notes.txt", cwd=delivery, capture_output=True, text=True)
            assert done.returncode == 0
        return SimpleNamespace(text=answer)

    monkeypatch.setattr(router_turno, 'esegui', route)
    try:
        openai_engine._engine(turn, execution, _REQUEST, '')
        server.join(timeout=10)
        event = bridge.outbox.get(timeout=10)
        if event[0] == 'error':
            raise event[1]
        assert event[0] == 'done', event
        assert round_number == 2 and observed
        assert len(probes) == (0 if edit in ('no_read', 'cd_separate', 'cd_failed', 'recursive_grep', 'relative_cwd') else 1)
        assert len(commands) == bridge.completed_calls + len(probes)
        assert bridge.completed_calls == (1 if edit in ('no_read', 'recursive_grep') else 5 if edit == 'cd_anchored' else 4)
        assert bridge.completion_state.get('completion_probe_calls', 0) == 0
    finally:
        bridge.outbox.put(None)
        server.join(timeout=10)
        client_tools.BRIDGE.set(None)


@pytest.mark.skipif(SH is None, reason='the client needs POSIX sh')
@pytest.mark.parametrize('has_reads', [True, False])
@pytest.mark.parametrize('used', [50, 97, 132, 139, 140, 145, 146])
def test_channel_advance_counts_resume_probe_in_150_step_budget(delivery, monkeypatch, has_reads, used):
    """A real outward probe consumes one step; a resume without reads consumes none."""
    monkeypatch.setattr(config, 'OPENAI_CLIENT_STEP_LIMIT', 150)
    monkeypatch.setattr(config, 'CLIENT_RED_CHECK_FIRST', False)
    # Diff and repository-test measurements have their own tests; keep only the read-refresh probe.
    monkeypatch.setattr(router_engine, '_client_probe', lambda *_: None)
    monkeypatch.setattr(openai_engine, '_ensure_extensions', lambda: None)
    monkeypatch.setattr(openai_engine, '_terminal_contract', lambda *a, **k: ('bash', 'command', 'submit'))
    # These independent guards install scripts and measure test edits, outside this read-refresh test.
    monkeypatch.setattr(openai_engine, '_initial_file_check', lambda *a: None)
    monkeypatch.setattr(openai_engine, '_worker_guards', lambda _e, _n, args, _engine=False: args)
    closes = iter(['a further check is needed', None])
    monkeypatch.setattr(openai_engine, '_close', lambda *a, **k: next(closes))
    messages = [{'role': 'user', 'content': _REQUEST}]
    messages += [{'role': 'assistant', 'content': 'earlier work'} for _ in range(used)]
    if used >= 100:
        messages += [{'role': 'tool', 'content': f'[kairos] Client step budget: {used} steps used'}]
    turn = SimpleNamespace(scope='advance-read-test', body={'model': 'scripted', 'tools': [_TOOL],
                           'messages': messages}, execution=None, resume_result=None,
                           cancelled=threading.Event(), story=[])
    rounds, observed = [], []

    def route(ctx, inbound, **kwargs):
        rounds.append(kwargs.get('stato'))
        bridge = client_tools.active()

        def command(line):
            out = bridge.call('bash', {'command': line})
            record = bridge.completion_state['completion_history'][-1]
            guardia_uscita.registra_run('dedalo', '', [
                {'nome': 'bash', 'risultato': str(out), 'exit_code': record.get('exit_code')}])

        def model(system, instruction, phase):
            if phase == 'orientamento':
                return 'HANDOFF dedalo: inspect the code'
            if phase == 'C:dedalo':
                if len(rounds) == 1:
                    command('cat notes.txt' if has_reads else 'echo first-worker')
                    command("printf 'fresh notes\\n' > notes.txt")
                else:
                    observed.append(instruction)
                    assert ('fresh notes' in instruction) is (has_reads and used <= 139)
                    if has_reads and used > 139:
                        assert '[unavailable: refresh skipped to preserve 8 client steps for delivery]' in instruction
                    assert 'stable notes' not in instruction
                    command('echo resumed-worker')
                guardia_uscita.registra_stato_lavoro('dedalo', 'app.py', True)
                return 'SUMMARY: inspected the workspace'
            return 'Report for the client'

        return SimpleNamespace(text=_turn(model, kwargs.get('stato')))

    monkeypatch.setattr(router_turno, 'esegui', route)
    steps = []
    try:
        for _ in range(6):
            answer, _usage = openai_engine.advance(turn, '', lambda exc, _story: exc)
            if not isinstance(answer, daimon.ToolPause):
                break
            execution = turn.execution
            line = json.loads(answer.call['function']['arguments'])['command']
            steps.append((execution.client_steps, execution.bridge.remaining_steps,
                          execution.last_call[2], line))
            done = run_sh(line, cwd=delivery, capture_output=True, text=True)
            assert done.returncode == 0, done.stderr
            turn.resume_result = CommandOutput(
                'stderr: startup warning\n' + done.stdout + done.stderr
                + '\n(Current directory: /testbed, current file: none) bash-$', done.returncode)
        else:
            pytest.fail('channel failed to finish within the expected calls')
        assert len(rounds) == 2 and observed
        probe_expected = has_reads and used <= 139
        notice_expected = used in (97, 132)
        assert [s[0] for s in steps] == list(range(used + 1, used + 4 + probe_expected + notice_expected))
        assert all(s[1] == 150 - s[0] for s in steps)
        probes = [s for s in steps if s[2] and 'Client step budget:' not in s[3]]
        assert len(probes) == int(probe_expected)
        if probes:
            assert probes[0][:3] == (used + 3, 147 - used, True)
        if notice_expected:
            assert next(s[0] for s in steps if 'Client step budget:' in s[3]) == used + 3 + probe_expected
        assert turn.execution.client_steps == used + 4 + probe_expected + notice_expected
        assert turn.execution.client_steps <= 150
        assert turn.execution.bridge.completed_calls == 3
        assert len(turn.execution.bridge.completion_state['completion_history']) == 3
    finally:
        if turn.execution and turn.execution.thread:
            turn.execution.thread.join(timeout=10)
        client_tools.BRIDGE.set(None)


@pytest.mark.skipif(os.name != 'nt' or SH is None, reason='requires native Windows shells and Git Bash')
@pytest.mark.parametrize('dialect', ['powershell', 'cmd.exe'])
def test_native_windows_resume_reads_fresh_client_content(delivery, monkeypatch, dialect):
    """The same real turn and bridge run through native Windows shells on Windows CI."""
    test_remote_reads_reach_first_resumed_worker_without_host_access(
        delivery, monkeypatch, False, 'external', dialect)


@pytest.mark.parametrize('history, expected', [
    (['cd C:/Users/u/repo && cat notes.txt'], ['C:/Users/u/repo/notes.txt']),
    (['cd C:/Users/u/repo', 'cd src', 'cat notes.txt'], ['C:/Users/u/repo/src/notes.txt']),
    (['cd /srv/users/u/repo', 'cd C:/Users/u/repo && cat notes.txt'], ['C:/Users/u/repo/notes.txt']),
    (['cd /srv/users/u/repo', 'cat D:\\\\data\\\\notes.txt'], ['D:/data/notes.txt']),
])
def test_posix_client_drive_paths_are_absolute_reads(history, expected):
    """Git Bash on Windows accepts drive paths; they anchor reads like /c/... would."""
    sent = []
    bridge = SimpleNamespace(
        tools=[_TOOL], terminal_contract=None, windows_client=False, remaining_steps=None,
        last_arguments={}, call=lambda name, arguments, observation: sent.append(arguments) or '',
        completion_state={'completion_history': [
            {'argomenti': {'command': line}, 'exit_code': 0, 'esito': ''} for line in history]})
    assert [path for path, _ in client_reads.refresh(bridge, 1000, 10000)] == expected
    assert len(sent) == 1


def test_cmd_refresh_command_survives_list2cmdline_quoting(tmp_path):
    """subprocess.list2cmdline turns `"` into `\\"`, which cmd.exe hands to Python verbatim."""
    target = tmp_path / 'notes.txt'
    target.write_bytes(b'fresh notes\r\n')
    command = client_reads._command([str(target)], 1000, 10000, {'description': 'Run in cmd.exe'})
    assert '\\"' not in subprocess.list2cmdline(['cmd.exe', '/d', '/s', '/c', command])
    first, _, fallback = command.partition(' || ')
    assert first.split(' ', 2)[:2] == ['python', '-c'] and fallback.split(' ', 2)[:2] == ['python3', '-c']
    code = first.split(' ', 2)[2]
    assert ' ' not in code and '"' not in code
    done = subprocess.run([PYTHON, '-c', code], capture_output=True, text=True, check=True)
    assert json.dumps('fresh notes\r\n') in done.stdout


@pytest.mark.parametrize('count', [1, 2])
def test_refresh_survives_client_stripping_output_edges(tmp_path, count):
    """A client that strips its output removes the newlines framing the first and last record."""
    targets = []
    for index in range(count):
        target = tmp_path / f'notes{index}.txt'
        target.write_text(f'fresh {index}\n', encoding='utf-8')
        targets.append(target.as_posix())

    def call(name, arguments, observation):
        done = run_sh(arguments['command'], capture_output=True, text=True, check=True)
        return (done.stdout + done.stderr).strip()

    bridge = SimpleNamespace(
        tools=[_TOOL], terminal_contract=None, windows_client=False, remaining_steps=None,
        last_arguments={}, call=call,
        completion_state={'completion_history': [
            {'argomenti': {'command': 'cat ' + path}, 'exit_code': 0, 'esito': ''} for path in targets]})
    assert sorted(client_reads.refresh(bridge, 1000, 10000)) == [
        (path, f'fresh {index}\n') for index, path in enumerate(targets)]
