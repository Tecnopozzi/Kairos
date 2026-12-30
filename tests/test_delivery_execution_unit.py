"""Delivery and first-edit observations through real turns and a POSIX client."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from client_shell import PYTHON, SH, run_sh
from kairos import config
from kairos.core import client_tools, daimon, router_engine
from kairos.core.schemas import DaimonSpec, Result
from kairos.core.verifica_completamento import CommandOutput, last_run_failure
from kairos.extensions.observability import traccia_gusci
from test_restart_cap_unit import clean_registries

pytestmark = pytest.mark.skipif(SH is None, reason='requires POSIX sh (Git Bash on Windows)')
_TOOL = {'type': 'function', 'function': {'name': 'bash_terminal', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}
_PREFIXES = ['PYTHONPATH=src ', 'env PYTHONPATH=src ', 'export PYTHONPATH=src; ']


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: Any, clean_registries: Any) -> Path:
    for name in ('dedalo', 'demiurgo'):
        clean_registries.register_daimon(DaimonSpec(
            name=name, nickname=name, description='Scripted test role', match_patterns=(),
            tools=('bash_terminal',) if name == 'dedalo' else (), system_prompt='Test role',
            strumenti_che_scrivono=('bash_terminal',) if name == 'dedalo' else (),
            handle=lambda task, ctx: Result(task.id, 'ok', 'done')))
    for key, value in {'DEDALO_SANDBOX': False, 'TEMPO_TURNO_S': 0.0,
                       'DEDALO_PRIMA_STESURA': False, 'DEDALO_FRESCO_PRIMA': False,
                       'DEMIURGO_CORREGGE_DEDALO': False, 'DEMIURGO_SCRIVE_PROMPT': False,
                       'CLIENT_RED_CHECK_FIRST': True}.items():
        monkeypatch.setattr(config, key, value)
    monkeypatch.setattr(config, 'TRACCIA_GUSCI', True)
    monkeypatch.setattr(config, 'TRACCE_ROOT', tmp_path / 'traces')
    repo = tmp_path / 'repo'
    (repo / 'src' / 'widget').mkdir(parents=True)
    (repo / 'src' / 'widget' / '__init__.py').write_text('VALUE = 1\n', encoding='utf-8')
    (repo / 'src' / 'widget' / '__main__.py').write_text(
        'from widget import VALUE\nprint(VALUE)\n', encoding='utf-8')
    (repo / 'test_widget.py').write_text(
        'def test_value():\n    from widget import VALUE\n    assert VALUE == 2\n', encoding='utf-8')
    (repo / 'fix.sh').write_text("sed -i 's/VALUE = 1/VALUE = 2/' src/widget/__init__.py\n", encoding='utf-8')
    (repo / 'check.sh').write_text(f'{PYTHON} -m widget\n', encoding='utf-8')
    (repo / 'crash.py').write_text('from widget import VALUE\nraise RuntimeError(VALUE)\n', encoding='utf-8')
    for args in (['init', '-q'], ['add', '.'],
                 ['-c', 'user.name=Test', '-c', 'user.email=test@example.test', 'commit', '-qm', 'base']):
        subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True)
    return repo


def _turn(repo: Path, commands: list[str], *, structured: bool = False, terminal_prompt: bool = False,
          executions: list[tuple[str, int]] | None = None, clip_probes: bool = False,
          histories: list[list[dict[str, Any]]] | None = None) -> tuple[list[str], list[str], str]:
    """Only inference is scripted; the bridge records real client outputs itself."""
    bridge = client_tools.ClientBridge(tools=[_TOOL])
    bridge.terminal_contract = ('bash_terminal', 'command', 'submit')
    sent: list[str] = []
    answers: list[str] = []
    worker_calls = 0
    last_failure = ''

    class Client:
        def put(self, event: tuple[Any, ...]) -> None:
            command = json.loads(event[2])['command']
            sent.append(command)
            if command == 'submit':
                bridge.inbox.put('DELIVERED')
                return
            result = run_sh(command, cwd=repo, capture_output=True, text=True, timeout=30,
                            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
            output = result.stdout + result.stderr
            if clip_probes and event[-1] == 'engine':
                output = output.split('\n', 1)[0] + '\n'
            if executions is not None:
                executions.append((command, result.returncode))
            if terminal_prompt:
                output += f'\n(Current directory: {repo.as_posix()}, current file: none) bash-$'
            bridge.inbox.put(CommandOutput(output, result.returncode) if structured else output)

    bridge.outbox = Client()
    token = client_tools.BRIDGE.set(bridge)
    traccia_gusci.inizia_turno('delivery-execution', 1)

    def model(system: str, instruction: str, phase: str) -> str:
        nonlocal worker_calls
        if phase == 'orientamento':
            return 'HANDOFF dedalo: repair the source'
        if phase == 'C:dedalo':
            worker_calls += 1
            assert worker_calls == 1, 'a completed repair was sent back to the worker'
            def run(prompt: str) -> SimpleNamespace:
                nonlocal last_failure
                tools = []
                for command in commands:
                    if command == 'submit':
                        last_failure = last_run_failure(bridge.completion_state.get('completion_history', []))
                    result = bridge.call('bash_terminal', {'command': command}, review_completion=False)
                    answers.append(str(result))
                    tools.append(SimpleNamespace(tool_name='bash_terminal', tool_args={'command': command},
                                                 result=result, tool_call_error=False))
                return SimpleNamespace(content='SUMMARY: recorded observations', tools=tools,
                                       model_provider_data={'finish_reason': 'stop'},
                                       messages=[SimpleNamespace(role='system', content=system),
                                                 SimpleNamespace(role='user', content=prompt)])
            agent = SimpleNamespace(model=SimpleNamespace(id='scripted'), tools=[], run=run)
            return daimon.run_daimon_agent(agent, instruction, phase)
        if phase == 'C:demiurgo':
            return 'OUTCOME: DONE\nSIGNAL: recorded run\nHYPOTHESIS: repaired\nDEDALO_TASK: none'
        return 'The repair is complete.'

    def recorded_model(system: str, instruction: str, phase: str) -> str:
        answer = model(system, instruction, phase)
        if phase != 'C:dedalo':
            traccia_gusci.registra(modello='scripted', system=system, istruzione=instruction,
                                  risposta=answer, ms=0.0)
        return answer

    try:
        router_engine.esegui_turno(
            guscio_a='stable A', contesto='stable B', richiesta='Fix the widget source.',
            prompt_empatico='D', sovracontesto='', esecutore=recorded_model,
            daimon_disponibili={'dedalo': 'Worker', 'demiurgo': 'Judge'}
            if config.DEMIURGO_CORREGGE_DEDALO else {'dedalo': 'Worker'}, daimon_eredita_ab=True)
    finally:
        traccia_gusci.fine_turno()
        client_tools.BRIDGE.reset(token)
        if histories is not None:
            histories.append(bridge.completion_state.get('completion_history', []))
    return answers, sent, last_failure


def _python(source: str) -> str:
    return f'{PYTHON} -c {shlex.quote(source)}'


_OBSERVE = 'from widget import VALUE; print(VALUE)'
_REPRO = 'PYTHONPATH=src ' + _python('from widget import VALUE; assert VALUE == 2; print(VALUE)')
_EDIT = "sed -i 's/VALUE = 1/VALUE = 2/' src/widget/__init__.py"
_BAD = _python('import missing_throwaway_module')


@pytest.mark.parametrize('prefix', _PREFIXES)
@pytest.mark.parametrize('run', ['inline', 'module', 'pytest', 'script'])
def test_new_repo_run_replaces_throwaway_failure(workspace: Path, prefix: str, run: str) -> None:
    check = {'inline': _python(_OBSERVE), 'module': f'{PYTHON} -m widget',
             'pytest': f'{PYTHON} -m pytest -q -p no:cacheprovider test_widget.py',
             'script': 'bash check.sh'}[run]
    answers, sent, last_failure = _turn(workspace, [
        'cat src/widget/__init__.py', _REPRO, _EDIT, _REPRO,
        _BAD, prefix + check, 'submit'])
    assert 'Traceback' in answers[-3]
    assert not any(a.startswith('NOT EXECUTED:') for a in answers), answers
    assert answers[-1] == 'DELIVERED', answers[-1]
    assert sent[-1] == 'submit'
    assert last_failure == ''


@pytest.mark.parametrize('structured', [False, True])
def test_same_check_without_a_summary_replaces_its_old_failure(workspace: Path, structured: bool) -> None:
    check = _python('import os; print(os.environ["KAIROS_CHECK_VALUE"])')
    answers, _, last_failure = _turn(workspace, [_REPRO, _EDIT, _REPRO, check,
                                  'KAIROS_CHECK_VALUE=PASS ' + check, 'submit'], structured=structured)
    assert 'KeyError' in answers[-3]
    assert answers[-2] == 'PASS\n'
    assert answers[-1] == 'DELIVERED', answers[-1]
    assert last_failure == ''


@pytest.mark.parametrize('last', ['pytest', 'source_traceback', 'read', 'print'])
def test_latest_red_remains_blocked_and_is_the_one_cited(workspace: Path, last: str) -> None:
    latest = {'pytest': f'PYTHONPATH=src {PYTHON} -m pytest -q -p no:cacheprovider test_widget.py',
              'source_traceback': f'PYTHONPATH=src {PYTHON} crash.py',
              'read': 'cat src/widget/__init__.py', 'print': _python('print(42)')}[last]
    answers, sent, _ = _turn(workspace, [_BAD, latest, 'submit'])
    assert answers[-1].startswith('OUTCOME: NOT DONE'), answers[-1]
    assert 'last run' in answers[-1]
    assert (latest if last in ('pytest', 'source_traceback') else _BAD) in answers[-1]
    assert 'submit' not in sent


@pytest.mark.parametrize('prefix', _PREFIXES)
def test_env_runtime_observation_allows_first_source_edit(workspace: Path, prefix: str) -> None:
    answers, sent, _ = _turn(workspace, [prefix + _python(_OBSERVE), _EDIT])
    assert answers[0] == '1\n'
    assert _EDIT in sent, answers
    assert 'VALUE = 2' in (workspace / 'src/widget/__init__.py').read_text(encoding='utf-8')


@pytest.mark.parametrize('prior', ['bash fix.sh', 'env FLAG=x bash fix.sh'])
def test_measured_source_diff_allows_followup_edit(workspace: Path, prior: str) -> None:
    followup = "sed -i 's/VALUE = 2/VALUE = 3/' src/widget/__init__.py"
    answers, sent, _ = _turn(workspace, [prior, followup])
    assert followup in sent, answers
    assert 'VALUE = 3' in (workspace / 'src/widget/__init__.py').read_text(encoding='utf-8')


@pytest.mark.parametrize('prior', ['', "printf note > note.txt", _python('raise RuntimeError(1)'),
    'env FLAG=x ' + _python("raise RuntimeError(1); open('src/widget/__init__.py', 'w').write('VALUE = 2')"),
    'env FLAG=x ' + _python("s=open('src/widget/__init__.py').read(); open('src/widget/__init__.py', 'w').write(s)")])
def test_empty_source_diff_keeps_first_edit_guard(workspace: Path, prior: str) -> None:
    answers, sent, _ = _turn(workspace, ([prior] if prior else []) + [_EDIT])
    assert answers[-1].startswith('NOT EXECUTED:'), answers
    assert _EDIT not in sent
    assert 'VALUE = 1' in (workspace / 'src/widget/__init__.py').read_text(encoding='utf-8')


def test_last_traceback_in_modified_source_stays_blocked(workspace: Path) -> None:
    edit = _python("open('src/widget/__init__.py', 'w').write('raise ValueError(42)\\n')")
    latest = f'PYTHONPATH=src {PYTHON} -m widget'
    answers, sent, _ = _turn(workspace, [
        f'PYTHONPATH=src {_python(_OBSERVE)}', edit, _BAD, latest, 'submit'])
    assert 'src/widget/__init__.py' in answers[-2].replace('\\', '/')
    assert 'ValueError: 42' in answers[-2]
    assert latest in answers[-1]
    assert answers[-1].startswith('OUTCOME: NOT DONE')
    assert 'submit' not in sent


def test_measured_status_identifies_a_run_without_a_known_executable(workspace: Path) -> None:
    latest = "check_widget() { echo 'check failed'; return 7; }; check_widget"
    answers, _, _ = _turn(workspace, [_BAD, latest, 'submit'], structured=True)
    assert latest in answers[-1]
    assert '(exit 7)' in answers[-1]


def test_judges_done_accepts_latest_text_only_repo_run(workspace: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(config, 'DEMIURGO_CORREGGE_DEDALO', True)
    answers, _, last_failure = _turn(workspace, [
        _REPRO, _EDIT, _REPRO, _BAD,
        f'PYTHONPATH=src {PYTHON} -m widget', 'submit'], terminal_prompt=True)
    assert answers[-1] == 'DELIVERED', answers
    assert last_failure == ''


@pytest.mark.parametrize('prefix', [*_PREFIXES, 'export PYTHONPATH=src && '])
@pytest.mark.parametrize('latest', ['inline', 'module', 'pytest', 'red_pytest'])
def test_prompt_client_uses_latest_run_after_edit(workspace: Path, prefix: str, latest: str) -> None:
    check = {'inline': _python(_OBSERVE), 'module': f'{PYTHON} -m widget',
             'pytest': f'{PYTHON} -m pytest -q -p no:cacheprovider test_widget.py',
             'red_pytest': f'{PYTHON} -m pytest -q -p no:cacheprovider test_widget.py'}[latest]
    if latest == 'red_pytest':
        (workspace / 'test_widget.py').write_text(
            'import os\ndef test_value():\n    from widget import VALUE\n'
            '    assert VALUE == int(os.environ.get("WIDGET_EXPECTED", "2"))\n', encoding='utf-8')
        check = 'WIDGET_EXPECTED=99 ' + check
    commands = [_REPRO, _EDIT, _REPRO,
                f'PYTHONPATH=src {PYTHON} -m pytest -q -p no:cacheprovider test_widget.py',
                _BAD, prefix + check, 'submit']
    commands = [f'cd {shlex.quote(workspace.as_posix())} && {c}' if c != 'submit' else c for c in commands]
    answers, sent, failure = _turn(workspace, commands, terminal_prompt=True)
    assert not any(a.startswith('NOT EXECUTED:') for a in answers), answers
    assert 'VALUE = 2' in (workspace / 'src/widget/__init__.py').read_text(encoding='utf-8')
    if latest == 'red_pytest':
        assert answers[-1].startswith('OUTCOME: NOT DONE'), answers[-1]
        assert commands[-2] in answers[-1], answers[-1]
        assert 'submit' not in sent
    else:
        assert answers[-1] == 'DELIVERED', answers[-1]
        assert failure == ''


@pytest.mark.parametrize('prefix', _PREFIXES[:2])
@pytest.mark.parametrize('crash', [False, True])
def test_prompt_client_script_side_effect_is_measured_before_next_edit(
        workspace: Path, prefix: str, crash: bool) -> None:
    source = ("s=open('missing.py').read(); " if crash else "s=open('src/widget/__init__.py').read(); ")
    source += "open('src/widget/__init__.py','w').write(s.replace('VALUE = 1','VALUE = 2')); print('applied')"
    first = f'cd {shlex.quote(workspace.as_posix())} && ' + prefix + _python(source)
    followup = f"cd {shlex.quote(workspace.as_posix())} && sed -i 's/VALUE = 2/VALUE = 3/' src/widget/__init__.py"
    executions: list[tuple[str, int]] = []
    answers, sent, _ = _turn(workspace, ['cat src/widget/__init__.py', first, followup],
                             terminal_prompt=True, executions=executions)
    assert (first, 1 if crash else 0) in executions, answers
    if crash:
        assert 'Traceback' in answers[1]
        assert followup not in sent
        assert answers[-1].startswith('NOT EXECUTED:'), answers
    else:
        assert followup in sent, answers
        assert 'VALUE = 3' in (workspace / 'src/widget/__init__.py').read_text(encoding='utf-8')


@pytest.mark.parametrize('edit', ['bash fix.sh', 'env FLAG=x bash fix.sh'])
@pytest.mark.parametrize('check', ['inline', 'module'])
def test_prompt_client_measures_source_written_by_an_opaque_program(
        workspace: Path, edit: str, check: str) -> None:
    failure = _python('import json; json.loads("{")')
    latest = 'PYTHONPATH=src ' + (_python(_OBSERVE) if check == 'inline' else f'{PYTHON} -m widget')
    answers, _, last_failure = _turn(workspace, [edit, failure, latest, 'submit'], terminal_prompt=True)
    assert 'VALUE = 2' in (workspace / 'src/widget/__init__.py').read_text(encoding='utf-8')
    assert last_failure == '', answers[-1]
    # This scenario has no red-before/green-after proof; that independent guard stays active.
    assert 'last run' not in answers[-1], answers[-1]


def test_prompt_client_latest_source_crash_overrides_a_repaired_reproduction(workspace: Path) -> None:
    latest = f'PYTHONPATH=src {PYTHON} crash.py'
    answers, sent, failure = _turn(workspace, [_REPRO, _EDIT, _REPRO, _BAD, latest, 'submit'],
                                  terminal_prompt=True)
    assert failure
    assert answers[-1].startswith('OUTCOME: NOT DONE'), answers[-1]
    assert latest in answers[-1]
    assert 'submit' not in sent


@pytest.mark.parametrize('prefix', ['', 'env FLAG=x ' + _python('print(42)') + ' && '])
def test_prompt_client_known_script_write_retains_first_edit_guard(workspace: Path, prefix: str) -> None:
    source = "open('src/widget/__init__.py','w').write('VALUE = 2\\n')"
    script = f"cat > tests_write.py <<'PY'\n{source}\nPY"
    command = prefix + f'{PYTHON} tests_write.py'
    answers, sent, _ = _turn(workspace, [script, command], terminal_prompt=True)
    assert answers[-1].startswith('NOT EXECUTED:'), answers
    assert command not in sent


def test_prompt_client_clipped_diff_cannot_claim_no_source_changed(workspace: Path) -> None:
    answers, sent, failure = _turn(workspace, ['bash fix.sh', _BAD, 'submit'],
                                  terminal_prompt=True, clip_probes=True)
    assert 'VALUE = 2' in (workspace / 'src/widget/__init__.py').read_text(encoding='utf-8')
    assert failure
    assert answers[-1].startswith('OUTCOME: NOT DONE'), answers[-1]
    assert 'No file of the repository has changed yet' not in answers[-1], answers[-1]
    assert 'submit' not in sent


def test_prompt_client_tracked_red_script_is_still_a_repository_change(workspace: Path) -> None:
    edit = 'env FLAG=x ' + _python("open('crash.py','w').write('raise RuntimeError(42)\\n')")
    latest = f'{PYTHON} crash.py'
    answers, sent, failure = _turn(workspace, [edit, latest, 'submit'], terminal_prompt=True)
    assert 'RuntimeError: 42' in answers[-2]
    assert failure
    assert answers[-1].startswith('OUTCOME: NOT DONE'), answers[-1]
    assert latest in answers[-1]
    assert 'No file of the repository has changed yet' not in answers[-1], answers[-1]
    assert 'submit' not in sent


@pytest.mark.parametrize('prior', ['', 'printf note > ../note.txt',
    'env FLAG=x ' + _python("s=open('src/widget/__init__.py').read(); open('src/widget/__init__.py','w').write(s)")])
def test_prompt_client_empty_diff_keeps_first_edit_guard(workspace: Path, prior: str) -> None:
    answers, sent, _ = _turn(workspace, ([prior] if prior else []) + [_EDIT], terminal_prompt=True)
    assert answers[-1].startswith('NOT EXECUTED:'), answers
    assert _EDIT not in sent


_REPRO_SCRIPT = """import os, sys, time
from widget import VALUE
mode = os.environ.get('MODE', '')
if mode == 'crash':
    raise RuntimeError(VALUE)
if mode == 'mismatch':
    print('mismatch: expected 2 got 3'); sys.exit(1)
if mode == 'killed':
    print('Killed', file=sys.stderr); sys.exit(137)
if mode == 'segv':
    print('Segmentation fault (core dumped)', file=sys.stderr); sys.exit(139)
if mode == 'hang':
    time.sleep(30)
if mode == 'quiet':
    sys.exit(1)
print('PASS')
"""


@pytest.mark.parametrize('rerun', ['MODE=mismatch', 'MODE=killed', 'MODE=segv', 'MODE=quiet',
                                   'MODE=hang timeout 1', 'cd elsewhere &&'])
def test_text_only_rerun_without_proven_success_keeps_its_red(workspace: Path, rerun: str) -> None:
    (workspace / 'repro.py').write_text(_REPRO_SCRIPT, encoding='utf-8')
    (workspace / 'elsewhere').mkdir()
    (workspace / 'elsewhere' / 'repro.py').write_text("print('PASS')\n", encoding='utf-8')
    red = f'MODE=crash PYTHONPATH=src {PYTHON} repro.py'
    answers, sent, failure = _turn(workspace, [
        _REPRO, _EDIT, _REPRO, red, f'{rerun} PYTHONPATH=src {PYTHON} repro.py', 'submit'], terminal_prompt=True)
    assert "RuntimeError: 2" in answers[3]
    assert failure
    assert answers[-1].startswith('OUTCOME: NOT DONE'), answers[-1]
    assert red in answers[-1], answers[-1]
    assert 'submit' not in sent


def test_text_only_rerun_printing_success_replaces_its_red(workspace: Path) -> None:
    (workspace / 'repro.py').write_text(_REPRO_SCRIPT, encoding='utf-8')
    answers, _, failure = _turn(workspace, [
        _REPRO, _EDIT, _REPRO, f'MODE=crash PYTHONPATH=src {PYTHON} repro.py',
        f'PYTHONPATH=src {PYTHON} repro.py', 'submit'], terminal_prompt=True)
    assert answers[-2].startswith('PASS'), answers[-2]
    assert failure == ''
    assert answers[-1] == 'DELIVERED', answers[-1]


@pytest.mark.parametrize('latest', [_python('import widget; print(widget.VALUE)'), f'{PYTHON} -m widget'])
@pytest.mark.parametrize('red', ['pytest', 'repro'])
def test_repo_run_does_not_retire_a_red_that_ran_repo_code(workspace: Path, latest: str, red: str) -> None:
    (workspace / 'repro_assert.py').write_text(
        'from widget import VALUE\nassert VALUE == 2, VALUE\n', encoding='utf-8')
    edit = "sed -i 's/VALUE = 2/VALUE = 3/' src/widget/__init__.py"
    red_run = (f'PYTHONPATH=src {PYTHON} -m pytest -q -p no:cacheprovider test_widget.py' if red == 'pytest'
               else f'PYTHONPATH=src {PYTHON} repro_assert.py')
    latest = 'PYTHONPATH=src ' + latest
    answers, sent, failure = _turn(workspace, [_REPRO, _EDIT, _REPRO, edit, red_run, latest, 'submit'], terminal_prompt=True)
    assert answers[-2].startswith('3'), answers[-2]
    assert failure
    assert answers[-1].startswith('OUTCOME: NOT DONE'), answers[-1]
    assert red_run in answers[-1], answers[-1]
    assert 'submit' not in sent


@pytest.mark.parametrize('verdict', ['FATTO', 'NON FATTO'])
@pytest.mark.parametrize('refusal', ['red_guard', 'reproduction_gap', 'internal_cap', 'input_budget'])
def test_refused_closing_submit_resumes_the_worker(workspace: Path, monkeypatch: Any, verdict: str,
                                                   refusal: str) -> None:
    """A judgment, then the engine refuses the closing submit: the worker resumes, the turn survives.

    red_guard: the repeated-red guard; reproduction_gap: a missing reproduction (NOT DONE);
    internal_cap: the same refusal reaching the limit of engine answers in a row;
    input_budget: an additional input round whose step budget is spent.
    """
    import contextlib

    from kairos.core import kairos_agent, llm
    from kairos.core.verifica_completamento import richiamo_riproduzione
    from kairos.extensions.channels import openai_engine

    (workspace / 'test_keep.py').write_text(
        'def test_small():\n    from widget import VALUE\n    assert VALUE < 3\n', encoding='utf-8')
    for args in (['add', '.'], ['-c', 'user.name=Test', '-c', 'user.email=test@example.test',
                                'commit', '-qm', 'keep']):
        subprocess.run(['git', *args], cwd=workspace, check=True, capture_output=True)
    bridge = client_tools.ClientBridge(tools=[_TOOL])
    execution = openai_engine.EngineExecution(bridge)
    turn = SimpleNamespace(scope='closure-guard', body={'model': 'scripted', 'tools': [_TOOL]})
    monkeypatch.setattr(openai_engine, '_ensure_extensions', lambda: None)
    monkeypatch.setattr(openai_engine, '_terminal_contract', lambda *a, **k: ('bash_terminal', 'command', 'submit'))
    submit = [{'id': 'c1', 'type': 'function', 'function': {
        'name': 'bash_terminal', 'arguments': json.dumps({'command': 'submit'})}}]
    closing = SimpleNamespace(invoke=lambda **_: SimpleNamespace(content='', tool_calls=submit))
    monkeypatch.setattr(llm, 'build_model', lambda _model: closing)
    monkeypatch.setattr(llm, 'con_pensiero', lambda model, *_a, **_k: model)
    monkeypatch.setattr(llm, '_preserve_finish_reason', lambda model: model)
    monkeypatch.setattr(kairos_agent, '_con_campionamento', lambda model, _sampling: model)
    monkeypatch.setattr(llm, 'gpu_slot', lambda _model: contextlib.nullcontext())
    if refusal == 'internal_cap':
        monkeypatch.setattr(config, 'CLIENT_INTERNAL_ANSWERS_MAX', 1)
    delivered, events, resumed, rounds = [], [], [], []

    class Client:
        def put(self, event: tuple[Any, ...]) -> None:
            if event[0] != 'call':
                events.append(event)
                return
            command = json.loads(event[2])['command']
            if command == 'submit':
                delivered.append(command)
                bridge.inbox.put('DELIVERED')
                return
            result = run_sh(command, cwd=workspace, capture_output=True, text=True, timeout=60,
                            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
            bridge.inbox.put(CommandOutput(result.stdout + result.stderr, result.returncode))

    bridge.outbox = Client()
    red = f'PYTHONPATH=src {PYTHON} -m pytest -q -p no:cacheprovider test_keep.py'

    def route(ctx: Any, inbound: Any, **kwargs: Any) -> SimpleNamespace:
        rounds.append(kwargs.get('stato'))
        if len(rounds) == 1:
            # Green after the edit only for red_guard; otherwise the reproduction stays missing.
            check = 'VALUE != 1' if refusal in {'red_guard', 'input_budget'} else 'VALUE == 2'
            bridge.call('bash_terminal', {'command': "cat > test_repro.py << 'EOF'\nfrom widget import VALUE\n"
                                                     f'def test_repro():\n    assert {check}\nEOF'})
            repro = f'PYTHONPATH=src {PYTHON} -m pytest -q -p no:cacheprovider test_repro.py'
            bridge.call('bash_terminal', {'command': repro})
            bridge.call('bash_terminal', {'command': "sed -i 's/VALUE = 1/VALUE = 3/' src/widget/__init__.py"})
            bridge.call('bash_terminal', {'command': repro})
            if refusal != 'input_budget':
                bridge.call('bash_terminal', {'command': red})
            for _ in range(2 if refusal != 'input_budget' else 0):  # two submits already refused on the same red run
                richiamo_riproduzione(bridge.completion_state)
            router_engine._ricorda_verdetto(verdict, 'judged')
        else:
            bridge.call('bash_terminal', {'command': 'git status --short'})
            router_engine._ricorda_verdetto('FATTO', 'judged again')
        if refusal == 'input_budget' and (verdict == 'FATTO' or len(rounds) > 1):
            # Spent by the time of the closing submit, after the worker's last call of the round.
            bridge.completion_state['untested_input_budget'] = {
                'start': bridge.completed_calls, 'calls': 0, 'reserve': 0}

        def resume(order: str) -> str:
            resumed.append(order)
            return 'SUMMARY: resumed'

        bridge.resume_workspace = resume
        return SimpleNamespace(text='Report')

    from kairos.core import router_turno

    monkeypatch.setattr(router_turno, 'esegui', route)
    try:
        openai_engine._engine(turn, execution, 'Fix the widget source.', '')
    finally:
        client_tools.BRIDGE.set(None)
    kind, payload = events[-1]
    if kind == 'error':
        raise payload
    # The first closing submit never reached the client: the worker ran again.
    assert resumed or len(rounds) > 1
    if refusal == 'red_guard':
        assert resumed and 'Red only with the changes' in resumed[0]
        assert delivered == ['submit']
    elif refusal == 'input_budget':
        assert resumed and 'step budget' in resumed[0]
        assert delivered == ['submit']
    else:
        orders = resumed + [str(r.pendenti) for r in rounds[1:]]
        assert any('Delivery stopped once: OUTCOME: NOT DONE' in order for order in orders), orders
    assert 'VALUE = 3' in (workspace / 'src' / 'widget' / '__init__.py').read_text(encoding='utf-8')


def test_chained_closing_submit_holds_delivery(workspace: Path, monkeypatch: Any) -> None:
    """A closing `submit && echo done` never reaches the client: delivery is held once, then plain submit."""
    import contextlib

    from kairos.core import kairos_agent, llm
    from kairos.extensions.channels import openai_engine

    bridge = client_tools.ClientBridge(tools=[_TOOL])
    execution = openai_engine.EngineExecution(bridge)
    turn = SimpleNamespace(scope='closure-chain', body={'model': 'scripted', 'tools': [_TOOL]})
    monkeypatch.setattr(openai_engine, '_ensure_extensions', lambda: None)
    monkeypatch.setattr(openai_engine, '_terminal_contract', lambda *a, **k: ('bash_terminal', 'command', 'submit'))
    closings: list[str] = []

    def invoke(**_: Any) -> SimpleNamespace:
        command = 'submit && echo done' if not closings else 'submit'
        closings.append(command)
        return SimpleNamespace(content='', tool_calls=[{'id': 'c1', 'type': 'function', 'function': {
            'name': 'bash_terminal', 'arguments': json.dumps({'command': command})}}])

    monkeypatch.setattr(llm, 'build_model', lambda _model: SimpleNamespace(invoke=invoke))
    monkeypatch.setattr(llm, 'con_pensiero', lambda model, *_a, **_k: model)
    monkeypatch.setattr(llm, '_preserve_finish_reason', lambda model: model)
    monkeypatch.setattr(kairos_agent, '_con_campionamento', lambda model, _sampling: model)
    monkeypatch.setattr(llm, 'gpu_slot', lambda _model: contextlib.nullcontext())
    delivered, events, resumed = [], [], []

    class Client:
        def put(self, event: tuple[Any, ...]) -> None:
            if event[0] != 'call':
                events.append(event)
                return
            command = json.loads(event[2])['command']
            delivered.append(command)
            bridge.inbox.put('DELIVERED' if command == 'submit' else CommandOutput('ok\n', 0))

    bridge.outbox = Client()

    def route(ctx: Any, inbound: Any, **kwargs: Any) -> SimpleNamespace:
        bridge.call('bash_terminal', {'command': 'git status --short'})
        router_engine._ricorda_verdetto('FATTO', 'judged')

        def resume(order: str) -> str:
            resumed.append(order)
            return 'SUMMARY: resumed'

        bridge.resume_workspace = resume
        return SimpleNamespace(text='Report')

    from kairos.core import router_turno

    monkeypatch.setattr(router_turno, 'esegui', route)
    try:
        openai_engine._engine(turn, execution, 'Fix the widget source.', '')
    finally:
        client_tools.BRIDGE.set(None)
    kind, payload = events[-1]
    if kind == 'error':
        raise payload
    assert closings == ['submit && echo done', 'submit']
    assert resumed and 'whole command' in resumed[0], resumed
    assert delivered[-1] == 'submit' and delivered.count('submit') == 1, delivered
    assert not any('&&' in command for command in delivered), delivered


_NEW_FILE = "cat > schema.json << 'EOF'\n{}\nEOF"  # untracked


@pytest.mark.parametrize('prior', [
    _NEW_FILE,
    _python("p = 'note' + '.txt'; open(p, 'w').write('x')"),  # unnamed destination
])
@pytest.mark.parametrize('check', [_REPRO, 'PYTHONPATH=src ' + _python(_OBSERVE)])
def test_write_outside_tracked_source_keeps_later_checks_on_the_original_code(
        workspace: Path, prior: str, check: str) -> None:
    answers, sent, _ = _turn(workspace, [prior, check, _EDIT], terminal_prompt=True)
    assert sent[-1] == _EDIT and prior in sent, answers
    assert 'VALUE = 2' in (workspace / 'src/widget/__init__.py').read_text(encoding='utf-8')


def test_red_check_after_a_new_file_still_counts_at_delivery(workspace: Path) -> None:
    from kairos.core.proof_runs import reproduction_pair

    histories: list[list[dict[str, Any]]] = []
    answers, _, _ = _turn(workspace, [_NEW_FILE, _REPRO, _EDIT, _REPRO, 'submit'],
                          structured=True, histories=histories)
    pair = reproduction_pair(histories[0])
    assert [run['step'] for run in pair['red_on_original']] == [2]
    assert pair['last_source_edit'] == 3 and len(pair['passing_after_last_edit']) == 1
    assert answers[-1].startswith('DELIVERED'), answers[-1]


def test_new_file_without_any_check_does_not_open_the_first_edit(workspace: Path) -> None:
    answers, sent, _ = _turn(workspace, [_NEW_FILE, _EDIT], terminal_prompt=True)
    assert _NEW_FILE in sent and _EDIT not in sent
    assert answers[-1].startswith('NOT EXECUTED:'), answers


_COMPUTED_SOURCE = _python("p = 'src/widget/' + '__init__.py'; open(p, 'w').write('VALUE = 3\\n')")


@pytest.mark.parametrize('between', [[], ['cat src/widget/__init__.py'], ['git checkout -- src']])
def test_unknown_write_that_changed_source_ends_the_original_code(workspace: Path, between: list[str]) -> None:
    from kairos.core.proof_runs import on_original_code, reproduction_pair

    edit = "sed -i 's/VALUE = [13]/VALUE = 2/' src/widget/__init__.py"
    histories: list[list[dict[str, Any]]] = []
    answers, sent, _ = _turn(workspace, [_COMPUTED_SOURCE, *between, _REPRO, edit, _REPRO],
                             structured=True, histories=histories)
    assert edit in sent, answers
    assert not any(on_original_code(histories[0])), answers
    assert reproduction_pair(histories[0])['red_on_original'] == []


def test_regression_after_an_unknown_source_write_is_not_preexisting(workspace: Path) -> None:
    from kairos.core.verifica_completamento import regressions

    (workspace / 'test_widget.py').write_text(
        'def test_value():\n    from widget import VALUE\n    assert VALUE < 3\n', encoding='utf-8')
    subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.test', 'commit', '-qam', 'keep'],
                   cwd=workspace, check=True, capture_output=True)
    suite = f'PYTHONPATH=src {PYTHON} -m pytest -q -p no:cacheprovider test_widget.py'
    edit = "sed -i 's/VALUE = 3/VALUE = 4/' src/widget/__init__.py"
    histories: list[list[dict[str, Any]]] = []
    answers, sent, _ = _turn(workspace, [suite, _COMPUTED_SOURCE, suite, edit, suite],
                             structured=True, histories=histories)
    assert edit in sent, answers
    assert regressions(histories[0]), answers


def test_replacement_file_moved_onto_source_ends_the_original_code_at_the_move(workspace: Path) -> None:
    from kairos.core.proof_runs import reproduction_pair

    create = "cat > replacement.txt << 'EOF'\nVALUE = 2\nEOF"
    move = 'mv replacement.txt src/widget/__init__.py'
    histories: list[list[dict[str, Any]]] = []
    answers, _, _ = _turn(workspace, ['PYTHONPATH=src ' + _python(_OBSERVE), create, _REPRO, move, _REPRO, 'submit'],
                          structured=True, histories=histories)
    pair = reproduction_pair(histories[0])
    assert [run['step'] for run in pair['red_on_original']] == [3], answers
    assert pair['last_source_edit'] == 4 and len(pair['passing_after_last_edit']) == 1
    assert answers[-1].startswith('DELIVERED'), answers[-1]


def test_write_committed_by_the_same_command_ends_the_original_code(workspace: Path) -> None:
    from kairos.core.proof_runs import on_original_code

    commit = _COMPUTED_SOURCE + ' && git -c user.name=Test -c user.email=test@example.test commit -qam change'
    histories: list[list[dict[str, Any]]] = []
    answers, _, _ = _turn(workspace, [commit, _REPRO, _EDIT.replace('= 1', '= 3')], structured=True, histories=histories)
    assert not any(on_original_code(histories[0])), answers


def test_named_write_in_another_repository_ends_the_original_code(workspace: Path) -> None:
    from kairos.core.proof_runs import reproduction_pair

    other = workspace.parent / 'other'
    other.mkdir()
    (other / 'mod.txt').write_text('1\n', encoding='utf-8')
    for args in (['init', '-q'], ['add', '.'],
                 ['-c', 'user.name=Test', '-c', 'user.email=test@example.test', 'commit', '-qm', 'base']):
        subprocess.run(['git', *args], cwd=other, check=True, capture_output=True)
    histories: list[list[dict[str, Any]]] = []
    answers, _, _ = _turn(workspace, [
        'PYTHONPATH=src ' + _python(_OBSERVE), "cat > ../other/mod.txt << 'EOF'\n2\nEOF", _REPRO, _EDIT, _REPRO],
        structured=True, histories=histories)
    assert reproduction_pair(histories[0])['red_on_original'] == [], answers


_BELOW = "mkdir -p scratch && cd scratch && cat > notes.json <<'EOF'\n{}\nEOF"


def test_new_file_after_a_cd_does_not_open_the_first_edit(workspace: Path) -> None:
    answers, sent, _ = _turn(workspace, [_BELOW, _EDIT], terminal_prompt=True)
    assert _BELOW in sent and _EDIT not in sent, answers
    assert answers[-1].startswith('NOT EXECUTED:'), answers


def test_check_after_a_new_file_below_a_cd_is_on_the_original_code(workspace: Path) -> None:
    from kairos.core.proof_runs import reproduction_pair

    histories: list[list[dict[str, Any]]] = []
    answers, sent, _ = _turn(workspace, [_BELOW, _REPRO, _EDIT, _REPRO], structured=True, histories=histories)
    assert _EDIT in sent, answers
    assert [run['step'] for run in reproduction_pair(histories[0])['red_on_original']] == [2], answers


_UNMEASURED = _python("p = 'note' + '.txt'; open(p, 'w').write('x')") + ' && cd "$PWD"'


@pytest.mark.parametrize('clip_probes', [False, True])
def test_unmeasured_write_waits_for_a_check_and_never_blocks_for_good(workspace: Path, clip_probes: bool) -> None:
    from kairos.core.proof_runs import on_original_code

    prior = _NEW_FILE if clip_probes else _UNMEASURED
    histories: list[list[dict[str, Any]]] = []
    answers, sent, _ = _turn(workspace, [prior, _EDIT, _REPRO, _EDIT], structured=True,
                             clip_probes=clip_probes, histories=histories)
    assert ('could not be measured' in answers[1]) == clip_probes, answers
    assert answers[1].startswith('NOT EXECUTED:') and sent.count(_EDIT) == 1, answers
    assert not any(on_original_code(histories[0])[1:]), answers  # Delivery keeps the unmeasured write as a boundary.


def test_missing_measurement_is_asked_again_at_the_next_step(workspace: Path, monkeypatch: Any) -> None:
    from kairos.core.proof_runs import reproduction_pair

    real, replies = client_tools.cached_diff_probe, []

    def first_lost(command: str) -> str | None:
        replies.append(command)
        return None if len(replies) == 1 else real(command)

    monkeypatch.setattr(client_tools, 'cached_diff_probe', first_lost)
    histories: list[list[dict[str, Any]]] = []
    answers, sent, _ = _turn(workspace, [_NEW_FILE, _REPRO, _EDIT, _REPRO], structured=True, histories=histories)
    assert _EDIT in sent, answers
    assert [run['step'] for run in reproduction_pair(histories[0])['red_on_original']] == [2], answers


def test_late_clean_diff_does_not_clear_a_reverted_write(workspace: Path, monkeypatch: Any) -> None:
    from kairos.core.proof_runs import on_original_code

    real, replies = client_tools.cached_diff_probe, []

    def first_lost(command: str) -> str | None:
        replies.append(command)
        return None if len(replies) == 1 else real(command)

    monkeypatch.setattr(client_tools, 'cached_diff_probe', first_lost)
    histories: list[list[dict[str, Any]]] = []
    answers, _, _ = _turn(workspace, [_COMPUTED_SOURCE, 'git checkout -- src', _REPRO, _EDIT],
                          structured=True, histories=histories)
    assert not any(on_original_code(histories[0])), answers


@pytest.mark.parametrize('commands, opens', [
    (["sed -i 's/old/new/' src/m.py"], True),
    (["cat > notes.json <<'EOF'\n{}\nEOF"], False),
    (["cat > notes.json <<'EOF'\n{}\nEOF", "sed -i 's/{}/[]/' notes.json"], False),
    (["cat > notes.json <<'EOF'\n{}\nEOF\nsed -i 's/a/b/' /tmp/x.txt"], False),
])
def test_without_measurement_only_an_in_place_edit_opens_the_gate(
        monkeypatch: Any, commands: list[str], opens: bool) -> None:
    from kairos.core.proof_runs import first_edit_refusal

    monkeypatch.setattr(client_tools, 'cached_diff_probe', lambda _: None)
    monkeypatch.setattr(router_engine, '_client_probe', lambda _: None)
    history = [{'strumento': 'bash', 'argomenti': {'command': c}, 'esito': ''} for c in commands]
    refusal = first_edit_refusal({'completion_history': history}, 'bash', {'command': "sed -i 's/1/2/' src/n.py"})
    assert (refusal == '') == opens, refusal
