"""The client's delivery command reaches it bare, and its refusal goes back to the worker."""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from client_shell import SH, run_sh
from kairos.core import client_tools
from kairos.core.daimon import LAVORO_INTERROTTO
from kairos.core.verifica_completamento import CommandOutput
from kairos.extensions.channels import openai_engine as oe

pytestmark = pytest.mark.skipif(SH is None, reason='the stand-in client needs POSIX sh (Git Bash on Windows)')
_TOOL = {'type': 'function', 'function': {'name': 'bash', 'parameters': {
    'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}
_RECAP = (f'{LAVORO_INTERROTTO}step cap.\n[engine] commands already run before the stop (1), with the start of each '
          'output:\n- `ls` -> a\n[engine] output of the last command, whole:\n<last_output>\na\n\nb\n</last_output>')


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / 'repo'
    path.mkdir()
    for name in ('a.py', 'b.py'):
        (path / name).write_text('old\n', encoding='utf-8')
    for args in (['init', '-q'], ['add', '.'],
                 ['-c', 'user.name=T', '-c', 'user.email=t@example.test', 'commit', '-qm', 'base']):
        subprocess.run(['git', *args], cwd=path, check=True, capture_output=True)
    for name in ('a.py', 'b.py'):
        (path / name).write_text('new\n', encoding='utf-8')
    return path


class _Channel:
    """The real channel step (`advance`) with the engine's calls queued by hand."""

    def __init__(self, repo: Path, command: str = 'submit') -> None:
        self.repo, self.env = repo, {**os.environ, 'TMPDIR': str(repo.parent)}
        self.bridge = client_tools.ClientBridge(tools=[_TOOL])
        self.bridge.terminal_contract = ('bash', 'command', command)
        self.execution = oe.EngineExecution(self.bridge)
        self.turn = SimpleNamespace(execution=self.execution, resume_result='', story=[], body={},
                                    cancelled=SimpleNamespace(is_set=lambda: False))
        self.sent: list[str] = []

    def call(self, command: str) -> str:
        """One worker call: every client step it costs is run, and its result is what the worker reads."""
        self.bridge.outbox.put(('call', 'bash', json.dumps({'command': command})))
        resume = False
        while True:
            if resume and not self.execution.held_initial:
                self.bridge.outbox.put(('done', ''))  # the worker got its answer: end this exchange
            pause, _ = oe.advance(self.turn, '', RuntimeError)
            if isinstance(pause, str):
                return self._drain()
            line = json.loads(pause.call['function']['arguments'])['command']
            self.sent.append(line)
            if line == self.bridge.terminal_contract[2]:
                while not self.bridge.outbox.empty():
                    self.bridge.outbox.get()
                return 'SENT'
            done = run_sh(line, cwd=self.repo, env=self.env, capture_output=True, text=True)
            self.turn.resume_result = done.stdout + done.stderr
            resume = True

    def _drain(self) -> str:
        results = []
        while not self.bridge.inbox.empty():
            results.append(str(self.bridge.inbox.get()))
        return results[-1]


@pytest.mark.parametrize('command', ['submit', 'finish-task --now'])
def test_delivery_is_bare_after_a_discard_already_announced(repo, command):
    channel = _Channel(repo, command)
    assert 'A git command discarded' in channel.call('git checkout -- a.py')
    channel.sent.clear()
    assert channel.call(command) == 'SENT'
    assert channel.sent == [command]


def test_other_commands_keep_the_notice_and_their_exit_status(repo):
    channel = _Channel(repo)
    channel.call('git stash')
    channel.execution.initial_files_checked = True
    wrapped = oe._worker_guards(channel.execution, 'bash', json.dumps({'command': '(exit 7)'}), False)
    done = run_sh(json.loads(wrapped)['command'], cwd=repo, env=channel.env, capture_output=True, text=True)
    assert done.returncode == 7 and 'A git command discarded' in done.stdout


def test_a_discard_nobody_announced_holds_the_delivery_once(repo):
    channel = _Channel(repo)
    # `exit` ends the shell before the notice prints.
    assert 'discarded' not in channel.call('git checkout -- a.py; exit 0')
    held = channel.call('submit')
    assert held.startswith('Delivery stopped once:') and 'a.py' in held and 'git -C' in held
    assert 'submit' not in channel.sent
    channel.sent.clear()
    assert channel.call('submit') == 'SENT' and channel.sent == ['submit']


@pytest.mark.parametrize('steps_left', [1, 2])
def test_the_last_client_steps_are_the_delivery(repo, monkeypatch, steps_left):
    channel = _Channel(repo)
    channel.call('git checkout -- a.py; exit 0')
    channel.sent.clear()
    monkeypatch.setattr(oe.config, 'OPENAI_CLIENT_STEP_LIMIT', channel.execution.client_steps + steps_left)
    channel.execution.budget_state.update(budget_notified=True, budget_notified_90=True)
    assert channel.call('submit') == 'SENT' and channel.sent == ['submit']


@pytest.mark.parametrize('remaining, checked', [(0, False), (1, False), (2, True), (None, True)])
def test_the_final_checks_need_a_step_to_answer_them(remaining, checked):
    bridge = client_tools.ClientBridge(tools=[_TOOL])
    bridge.terminal_contract = ('bash', 'command', 'submit')
    bridge.completion_state['completion_reproduction'] = {'completion_has_edit': True}
    bridge.remaining_steps = remaining
    check = oe._empty_diff_check(oe.EngineExecution(bridge), 'bash', json.dumps({'command': 'submit'}))
    assert (check is not None) is checked


@pytest.mark.parametrize('answer, refused', [
    ('bash: line 3: submit: command not found\n$', True),
    ('/bin/sh: 1: submit: not found', True),
    ("'submit' is not recognized as an internal or external command", True),
    ('submit: error: the patch does not apply', True),
    (json.dumps({'exit_code': 2, 'output': 'no'}), True),
    (json.dumps({'exit_code': 0, 'output': 'error: 0 found'}), False),
    ('NOT EXECUTED: the command was blocked', True),
    ('Traceback (most recent call last):\n  File "submit", line 1', True),
    ('fatal: unable to deliver', True),
    ('  submit : The term \'submit\' is not recognized', False),
    ('submit : The term \'submit\' is not recognized as the name of a cmdlet', True),
    ('Submitted. 3 files, no errors.', False),
    ('diff --git a/a.py b/a.py\n     error: str = ""\n+raise Exception: x', False),
    ('Submission received.\ngrep: command not found handled', False),
    ('Submission received.\n+bash: submit: command not found', False),
    ('Submission received.\nTraceback (most recent call last):', False),
    ('Submission received.\nNOT EXECUTED: 0 tests', False),
    ('', False),
])
def test_client_answer_to_the_delivery(answer, refused):
    outcome = oe._delivery_outcome(client_tools.ClientBridge(tools=[_TOOL]), 'submit', answer)
    assert (outcome is not None) is refused


@pytest.mark.parametrize('text, clean', [
    (f'I fixed it.\n\n{_RECAP}', 'I fixed it.'),
    (f'I fixed it.\n\n{_RECAP}\n\nAll done.', 'I fixed it.\n\nAll done.'),
    (f'{LAVORO_INTERROTTO}step cap.\n\nThe fix is in a.py.', 'The fix is in a.py.'),
    (_RECAP, ''),
    ('A plain answer.\n\nWith two paragraphs.', 'A plain answer.\n\nWith two paragraphs.'),
])
def test_recap_never_reaches_the_client(text, clean):
    assert oe._without_recap(text) == clean


def _run_engine(monkeypatch, answers, report='The fix is in a.py.', worker=True):
    """The real `_engine` and `_close`; the router, the worker and the closing model are scripted."""
    from kairos.core import kairos_agent, llm, router_engine, router_turno

    bridge = client_tools.ClientBridge(tools=[_TOOL])
    bridge.completion_state['completion_reproduction_warned'] = True  # its one warning is not under test
    submit = [{'id': 'c', 'type': 'function', 'function': {'name': 'bash', 'arguments': '{"command": " submit\\n"}'}}]
    model = SimpleNamespace(invoke=lambda **_: SimpleNamespace(content='', tool_calls=submit))
    monkeypatch.setattr(oe, '_ensure_extensions', lambda: None)
    monkeypatch.setattr(client_tools, 'workspace_executor', lambda: 'dedalo')
    monkeypatch.setattr(oe, '_terminal_contract', lambda *a, **k: ('bash', 'command', 'submit'))
    monkeypatch.setattr(llm, 'build_model', lambda _m: model)
    monkeypatch.setattr(llm, 'con_pensiero', lambda m, *_a: m)
    monkeypatch.setattr(llm, '_preserve_finish_reason', lambda m: m)
    monkeypatch.setattr(kairos_agent, '_con_campionamento', lambda m, _s: m)
    monkeypatch.setattr(llm, 'gpu_slot', lambda _m: contextlib.nullcontext())
    delivered, orders, events, rounds = [], [], [], []

    class Client:
        def put(self, event):
            if event[0] != 'call':
                events.append(event)
                return
            command = json.loads(event[2])['command']
            if 'submit' in command:
                delivered.append(command)
                # An engine without a cap is accepted at last: the test turns red instead of hanging.
                bridge.inbox.put(answers[min(len(delivered), len(answers)) - 1]
                                 if len(delivered) < 12 else 'DELIVERED')
            else:
                bridge.inbox.put('ok')

    bridge.outbox = Client()

    def resume(order):
        orders.append(order)
        return 'Let me look:\n\n' + _RECAP

    def route(ctx, inbound, **kwargs):
        rounds.append(kwargs)
        bridge.call('bash', {'command': 'ls'})
        router_engine._ricorda_verdetto('FATTO', 'judged')
        bridge.resume_workspace = resume if worker else None
        return SimpleNamespace(text=report)

    monkeypatch.setattr(router_turno, 'esegui', route)
    turn = SimpleNamespace(scope='bare', body={'model': 'scripted', 'tools': [_TOOL]})
    try:
        oe._engine(turn, oe.EngineExecution(bridge), 'Fix it.', '')
    finally:
        client_tools.BRIDGE.set(None)
    assert events[-1][0] == 'done', events
    return SimpleNamespace(delivered=delivered, orders=orders, answer=events[-1][1], rounds=rounds)


@pytest.mark.parametrize('refusal', ['bash: submit: command not found',
                                     CommandOutput('bash: submit: command not found', 127)])
def test_a_refused_delivery_resumes_the_same_worker(monkeypatch, refusal):
    run = _run_engine(monkeypatch, [refusal, 'DELIVERED'])
    assert run.delivered == ['submit', 'submit']
    assert len(run.rounds) == 1 and len(run.orders) == 1
    assert 'bash: submit: command not found' in run.orders[0]
    # The stopped worker's report is the engine's: the client keeps the real answer.
    assert run.answer == 'The fix is in a.py.'


@pytest.mark.parametrize('refusals', [
    ['bash: submit: command not found'],
    [CommandOutput(f'attempt {n} failed', 1) for n in range(12)],
])
def test_refusals_forever_end_the_turn(monkeypatch, refusals):
    run = _run_engine(monkeypatch, refusals)
    assert len(run.delivered) == oe._DELIVERY_REFUSALS_MAX == 3
    assert run.answer.startswith('Work not delivered') and 'last_output' not in run.answer


def test_a_report_holding_the_recap_is_cleaned_on_the_way_out(monkeypatch):
    run = _run_engine(monkeypatch, ['DELIVERED'], report=f'The fix is in a.py.\n\n{_RECAP}')
    assert run.answer == 'The fix is in a.py.'
    run = _run_engine(monkeypatch, ['DELIVERED'], report=_RECAP)
    assert run.answer and 'last_output' not in run.answer and LAVORO_INTERROTTO not in run.answer


def test_blanks_around_the_delivery_command_are_dropped():
    bridge = client_tools.ClientBridge(tools=[_TOOL])
    bridge.terminal_contract = ('bash', 'command', 'submit')
    bridge.completion_state['completion_reproduction_warned'] = True  # its one warning is not under test
    bridge.inbox.put('DELIVERED')
    bridge.call('bash', {'command': ' submit\n'})
    assert json.loads(bridge.outbox.get_nowait()[2]) == {'command': 'submit'}


def test_a_refusal_with_no_worker_to_resume_starts_a_router_on_it(monkeypatch):
    run = _run_engine(monkeypatch, ['bash: submit: command not found', 'DELIVERED'], worker=False)
    assert run.delivered == ['submit', 'submit'] and len(run.rounds) == 2 and not run.orders
