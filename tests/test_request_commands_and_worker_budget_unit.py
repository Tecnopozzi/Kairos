"""Blind tests for the lot F review (23/12): A1-A3, M1-M3, B1-B3.

Written from the review cases only, without reading the cure. B4 (Gnothi) lives in the product
repository: tests/extensions/test_review_lotto_f_b4_cieco_unit.py.
"""
from __future__ import annotations

import contextvars
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest

from kairos import config
from kairos.core import client_tools, guardia_uscita, proof_runs, router_engine
from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

from client_shell import SH, run_sh

ORDER = 'commands meant to be run'
ANY_REJECTION = 'DONE rejected'
NEVER_RUN = 'was never run'


def _run(command: str) -> dict:
    return vc.execution_record('bash', {'command': command}, 'ok')


# How the client resolves each host; anything else is unresolved here (would be "this machine").
REMOTE = {'github.com', 'prod.example.com', 'prod', 'host', 'pypi.org'}


def _probe(command: str) -> str:
    hosts = re.findall(r"_k_p '?([^';\s]+)'?;", command)
    return ''.join(f'[kairos] host {h} {"remote" if h in REMOTE else "unresolved"}\n' for h in hosts)


@pytest.fixture()
def bridge(monkeypatch):
    client = client_tools.ClientBridge(tools=[])
    monkeypatch.setattr(client_tools, 'active', lambda: client)
    monkeypatch.setattr(router_engine, '_client_probe', _probe)
    return client


def _turn(request: str):
    return guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente=request))


def _done(request: str, history: list[dict], **kwargs: Any) -> str:
    token = _turn(request)
    try:
        guardia_uscita.stato_estensioni()['completion_history'] = history
        return router_engine._completion_gap(request, 'OUTCOME: DONE', **kwargs)
    finally:
        guardia_uscita._correnti.reset(token)


def _facts(request: str, history: list[dict]) -> str:
    return judge.judge_evidence(request, '', 'No source diff exists.', history, False)[1]


REAL = ('Set up the remote so I can then run:\n\n```\n$ git clone alice@box:/srv/repo.git\n$ cd repo\n```\n\n'
        'The login part I will handle myself.')


# --- A1: text that is not a command never becomes a request command -------------------------------

NOT_COMMANDS = {
    'traceback-line': 'The app crashes at `utils.py:42` when the list is empty. Fix it.',
    'clock-time': 'The nightly job should run at `12:30` instead of midnight; change the schedule.',
    'doc-link': 'Use the stdlib as in `https://docs.python.org/3/library/re.html` to parse the dates.',
    'pasted-log': ('The worker logs this and exits:\n\n```\nERROR could not connect to 127.0.0.1:5432\n'
                   'INFO retrying in 5s\n```\n\nMake it retry forever.'),
    'python-block': ('The client is built like this:\n\n```\nBASE_URL = "http://api.internal:8000/v1"\n'
                     '# docs at https://example.com/api\nclient = Client(BASE_URL)\n```\n\nAdd a timeout.'),
    'yaml-block': ('My compose file:\n\n```\nservices:\n  cache:\n    image: redis:7\n    ports:\n'
                   '      - "6379:6379"\n```\n\nAdd a healthcheck.'),
    'ratio': 'Crop the thumbnails to ratio 16:9 and keep `ratio 16:9` as the default.',
}


@pytest.mark.parametrize('history', [[], [_run('pytest -q')]], ids=['empty', 'pytest'])
@pytest.mark.parametrize('request_text', list(NOT_COMMANDS.values()), ids=list(NOT_COMMANDS))
def test_a1_non_commands_give_no_judge_fact(monkeypatch, request_text, history):
    monkeypatch.setattr(router_engine, '_client_probe', _probe)
    assert judge.request_command_facts(request_text, history) == ''
    assert NEVER_RUN not in _facts(request_text, history)
    assert 'address shown alone' not in _facts(request_text, history)


@pytest.mark.parametrize('request_text', list(NOT_COMMANDS.values()), ids=list(NOT_COMMANDS))
def test_a1_non_commands_never_send_the_worker_back(bridge, request_text):
    gap = _done(request_text, [_run('pytest -q')])
    assert ANY_REJECTION not in gap
    assert not bridge.completion_state.get('request_command_order_given')


def test_a1_issue_with_traceback_does_not_order_utils_py_42(bridge):
    request = 'Bug report: crash at `utils.py:42`:\n\n```\nTraceback\n  File "utils.py", line 42\n```'
    gap = _done(request, [_run('pytest -q')])
    assert 'utils.py:42' not in gap and ANY_REJECTION not in gap


def test_a1_a_real_address_command_is_still_seen(bridge):
    assert 'git clone alice@box:/srv/repo.git' in _facts(REAL, [_run('ls /srv')])
    assert ORDER in _done(REAL, [_run('ls /srv')])


# --- A2: commands against another machine, or with side effects, are never ordered ----------------

REMOTE_REQUESTS = {
    'push-later': "When done I'll run `git push git@github.com:acme/app.git main`.",
    'push-block': 'I will then run:\n\n```\ngit push git@github.com:acme/app.git main\n```',
    'clone-done': 'I cloned it with `git clone git@github.com:me/repo.git`; the tests fail, fix them.',
    'pip-git': 'Then I install it with `pip install git+https://github.com/me/pkg.git`.',
    'scp-prod': 'Afterwards I deploy with `scp dist.tar deploy@prod:/srv/`.',
    'ssh-remote': 'Then I log in with `ssh user@host` and check.',
    'curl-delete': 'Cleanup is `curl -X DELETE http://prod.example.com:8080/items/1`.',
    'docker-port': 'I start it with `docker run -p 8080:80 nginx`.',
}


@pytest.mark.parametrize('request_text', list(REMOTE_REQUESTS.values()), ids=list(REMOTE_REQUESTS))
def test_a2_a_command_against_another_machine_is_never_ordered(bridge, request_text):
    gap = _done(request_text, [_run('git commit -qam fix')])
    assert ANY_REJECTION not in gap
    for word in ('github.com', 'prod', 'user@host', 'nginx'):
        assert word not in gap


def test_a2_remote_push_next_to_a_local_command_only_the_local_one_is_ordered(bridge):
    request = ("When done I'll run `git push git@github.com:acme/app.git main`, and first "
               '`curl http://box:8080/health` must answer.')
    gap = _done(request, [_run('git commit -qam fix')])
    assert 'git push' not in gap and 'github.com' not in gap
    assert '`curl http://box:8080/health` was never run' in gap


# --- A3: no client bridge = no order ---------------------------------------------------------------

@pytest.fixture()
def no_bridge(monkeypatch):
    monkeypatch.setattr(client_tools, 'active', lambda: None)
    monkeypatch.setattr(router_engine, '_client_probe', _probe)


@pytest.mark.parametrize('request_text', [
    'My server on `192.168.1.10:8080` does not answer, write me a check script.',
    'It crashes at:\n\n```\napp.py:42\n```',
    REAL,
], ids=['telegram-server', 'app-py-42', 'real-command'])
def test_a3_without_bridge_done_is_never_sent_back(no_bridge, request_text):
    assert ANY_REJECTION not in _done(request_text, [])
    assert ANY_REJECTION not in _done(request_text, [_run('ls /srv')])


def test_a3_without_bridge_or_turn_context_repeated_calls_never_order(no_bridge):
    for _ in range(3):
        gap = router_engine._completion_gap('Check `app.py:42` and `git clone alice@box:/srv/r.git`.',
                                            'OUTCOME: DONE')
        assert ANY_REJECTION not in gap


def test_a3_bridge_in_a_thread_without_copied_context_orders_at_most_once(bridge):
    """A verdict in a thread without the turn context must not repeat the single send-back."""
    def verdict() -> str:
        guardia_uscita.stato_estensioni()['completion_history'] = [_run('ls /srv')]
        return router_engine._completion_gap(REAL, 'OUTCOME: DONE')

    gaps = [contextvars.Context().run(verdict) for _ in range(3)]
    assert sum(ANY_REJECTION in g for g in gaps) <= 1


# --- M1: no send-back when no worker round is affordable -------------------------------------------

@pytest.mark.parametrize('history', [[_run('ls /srv')], [_run('git clone alice@box:/srv/repo.git /tmp/c')]],
                         ids=['never-run', 'run-as-written'])
def test_m1_no_steps_left_no_send_back(bridge, history):
    bridge.remaining_steps = 0
    assert ANY_REJECTION not in _done(REAL, history)
    assert not bridge.completion_state.get('request_command_order_given')


@pytest.mark.parametrize('history', [[_run('ls /srv')], [_run('git clone alice@box:/srv/repo.git /tmp/c')]],
                         ids=['never-run', 'run-as-written'])
def test_m1_no_room_for_another_round_no_send_back(bridge, history):
    assert ANY_REJECTION not in _done(REAL, history, room=False)
    assert not bridge.completion_state.get('request_command_order_given')


def test_m1_negative_steps_also_no_send_back(bridge):
    bridge.remaining_steps = -1
    assert ANY_REJECTION not in _done(REAL, [_run('git clone alice@box:/srv/repo.git /tmp/c')])


def test_m1_with_steps_left_the_single_send_back_remains(bridge):
    bridge.remaining_steps = 3
    assert ORDER in _done(REAL, [_run('ls /srv')])


# --- M2: the request-command facts reach the judge once per task -----------------------------------

def test_m2_judge_facts_are_said_once_per_task(bridge):
    history = [_run('ls /srv')]
    token = _turn(REAL)
    try:
        verdicts = [_facts(REAL, history) for _ in range(3)]
    finally:
        guardia_uscita._correnti.reset(token)
    assert NEVER_RUN in verdicts[0]
    assert sum(NEVER_RUN in v for v in verdicts) == 1
    assert sum(judge._WHERE_IT_STOPS[:60] in v for v in verdicts) <= 1


def test_m2_once_holds_across_turn_states_of_the_same_task(bridge):
    history = [_run('ls /srv')]
    seen = []
    for _ in range(2):
        token = _turn(REAL)
        try:
            seen.append(_facts(REAL, history))
        finally:
            guardia_uscita._correnti.reset(token)
    assert sum(NEVER_RUN in v for v in seen) == 1


# --- M3: a malformed PROMPT on the ordinary C path is not handed to Dedalo -------------------------

@pytest.fixture()
def clean_registries(monkeypatch):
    from kairos.core import registries
    import kairos.extensions.daimones.core.dedalo.dedalo  # noqa: F401

    saved = registries._capture_state()
    registries._reset_all()
    yield registries
    monkeypatch.undo()
    registries._restore_state(saved)


M3_REQUEST = 'Fix the rounding boundary in ledger.py.'
GOOD_MARK = 'patient craftsman of quiet repairs'
GOOD = (f'PROMPT:\nWHAT: You are Dedalo, a {GOOD_MARK} in an existing project.\n'
        'HOW: Reproduce the failure with the project tests, then correct the code.\n'
        'LIMITS: Preserve the public API.\nTOOLS: esegui_comando')
BAD_MARK = 'zebra lantern'
MALFORMED = {
    'truncated': f'PROMPT:\nWHAT: You are Dedalo, the {BAD_MARK} who fixes the led',
    'placeholder': (f'PROMPT:\nWHAT: You are Dedalo, the {BAD_MARK}. <describe the role here>\n'
                    'HOW: <steps>\nLIMITS: <limits>\nTOOLS: esegui_comando'),
    'prose-with-what': (f'I think the {BAD_MARK} should look at this first.\nWHAT: fix ledger\n'
                        'Then we can see how it goes.'),
    'too-long': (f'PROMPT:\nWHAT: You are Dedalo, the {BAD_MARK}. ' + 'Check every branch carefully. ' * 110
                 + '\nHOW: Run the tests, then fix.\nLIMITS: Preserve the API.\nTOOLS: esegui_comando'),
}


def _m3_run(monkeypatch, first: str, *, coda_volatile: str | None, dedalo_tools: bool):
    for key, value in {'GUSCI_NUOVI': False, 'DEMIURGO_CORREGGE_DEDALO': True, 'DEMIURGO_SCRIVE_PROMPT': True,
                       'DEDALO_PRIMA_STESURA': False, 'DEDALO_FRESCO_PRIMA': False, 'DEDALO_GIRO_NUDO': False,
                       'STRADE': False}.items():
        monkeypatch.setattr(config, key, value, raising=False)
    monkeypatch.setattr(router_engine, '_strumenti_manifest',
                        lambda nome: {'esegui_comando': object()} if dedalo_tools and nome == 'dedalo' else {})
    calls: list[tuple[str, str, str]] = []
    answers = iter([first])

    def esecutore(system: str, istruzione: str, nome: str) -> str:
        calls.append((nome, system, istruzione))
        if nome == 'orientamento':
            return 'HANDOFF demiurgo: fix the ledger bug'
        if nome == 'C:demiurgo' and system.startswith(router_engine._ANALISI_DEMIURGO[:40]):
            return 'KIND: code fix\nCONTEXT: none\nUSER: none\nBRIEF: vague'
        if nome == 'C:demiurgo' and system.startswith(router_engine._VERIFICA_DEMIURGO[:40]):
            return 'OUTCOME: DONE\nREASON: tests pass.'
        if nome == 'C:demiurgo':
            if 'OUTCOME' in istruzione and '[dedalo]' in istruzione:
                return 'OUTCOME: DONE\nREASON: tests pass.'
            return next(answers, GOOD)
        if nome == 'C:dedalo':
            return 'SUMMARY: fixed ledger.py, tests pass.'
        return 'SUMMARY: x' if nome == 'sintesi' else 'Done.'

    kwargs: dict[str, Any] = dict(
        guscio_a='A', contesto='B', richiesta=M3_REQUEST, prompt_empatico='D', sovracontesto='',
        esecutore=esecutore, daimon_disponibili={'dedalo': 'Writes code.', 'demiurgo': 'Plans.'},
        daimon_iniziali=('demiurgo',))
    if coda_volatile is not None:
        kwargs.update(coda_volatile=coda_volatile, cappello_c='C', cappello_d='D', daimon_eredita_ab=True)
    router_engine.esegui_turno(**kwargs)
    return calls


@pytest.mark.parametrize('answer', list(MALFORMED.values()), ids=list(MALFORMED))
def test_m3_the_malformed_prompts_are_invalid_for_the_dedicated_step(answer):
    body = answer.split('PROMPT:\n', 1)[-1]
    assert router_engine._prompt_dedalo_invalido(body, M3_REQUEST), 'test premise: the prompt is malformed'


@pytest.mark.parametrize(('coda_volatile', 'dedalo_tools'), [(None, True), ('ORA', False)],
                         ids=['new-shells-off', 'dedalo-without-tools'])
@pytest.mark.parametrize('answer', list(MALFORMED.values()), ids=list(MALFORMED))
def test_m3_malformed_prompt_on_ordinary_c_never_reaches_dedalo(monkeypatch, clean_registries, answer,
                                                                coda_volatile, dedalo_tools):
    calls = _m3_run(monkeypatch, answer, coda_volatile=coda_volatile, dedalo_tools=dedalo_tools)
    dedalo = [s + t for nome, s, t in calls if nome == 'C:dedalo']
    assert all(BAD_MARK not in text for text in dedalo), 'Dedalo received the malformed prompt'
    retries = [t for nome, _s, t in calls
               if nome == 'C:demiurgo' and t.rstrip().endswith(router_engine._DECISION_FORMAT_REMINDER)]
    assert retries, 'a malformed answer must get a new attempt'


@pytest.mark.parametrize(('coda_volatile', 'dedalo_tools'), [(None, True), ('ORA', False)],
                         ids=['new-shells-off', 'dedalo-without-tools'])
def test_m3_a_valid_prompt_still_starts_dedalo(monkeypatch, clean_registries, coda_volatile, dedalo_tools):
    calls = _m3_run(monkeypatch, GOOD, coda_volatile=coda_volatile, dedalo_tools=dedalo_tools)
    assert any(GOOD_MARK in s + t for nome, s, t in calls if nome == 'C:dedalo')


# --- B1/B2: the first-edit gate fails closed and asks from the edit's own directory ---------------

posix = pytest.mark.skipif(SH is None or shutil.which('git') is None, reason='needs sh and git')


@pytest.fixture()
def area() -> Any:
    root = Path(tempfile.mkdtemp(dir='/var/tmp' if Path('/var/tmp').is_dir() else Path.home()))
    yield root
    shutil.rmtree(root, ignore_errors=True)


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture()
def repo(area: Path) -> Path:
    root = area / 'repo'
    (root / 'pkg').mkdir(parents=True)
    (root / 'pkg' / 'mod.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    _git(root, 'init', '-q')
    _git(root, 'add', '.')
    _git(root, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'init')
    return root


def _client(monkeypatch: Any, cwd: Path, env: dict[str, str] | None = None) -> None:
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: run_sh(
        command, cwd=cwd, capture_output=True, text=True, env=env).stdout)
    monkeypatch.setattr(guardia_uscita, 'scatto', lambda *a, **k: None)


def _env_with_git(area: Path, git_script: str | None) -> dict[str, str]:
    bin_dir = area / 'bin'
    bin_dir.mkdir()
    for tool in ('sh', 'dirname', 'cat', 'test', 'pwd'):
        if shutil.which(tool):
            (bin_dir / tool).symlink_to(shutil.which(tool))
    if git_script is not None:
        (bin_dir / 'git').write_text('#!/bin/sh\n' + git_script, encoding='utf-8')
        (bin_dir / 'git').chmod(0o755)
    return {'PATH': str(bin_dir), 'HOME': str(area)}


def _refused(arguments: dict[str, str]) -> bool:
    return proof_runs.first_edit_refusal({'completion_history': []}, 'bash', arguments).startswith('NOT EXECUTED')


@posix
@pytest.mark.skipif(os.name == 'nt', reason='the stand-in PATH is made of symlinks and sh scripts')
@pytest.mark.parametrize('git_script', [None, 'echo "fatal: detected dubious ownership in repository at x" >&2\n'
                                               'exit 128\n'], ids=['no-git', 'dubious-ownership'])
def test_b1_git_unable_to_answer_is_unmeasured_not_untracked(monkeypatch, area, git_script):
    target = area / 'src' / 'mod.py'
    target.parent.mkdir()
    target.write_text('x = 1\n', encoding='utf-8')
    _client(monkeypatch, target.parent, _env_with_git(area, git_script))
    assert proof_runs._tracked_by_git([str(target)]) is not False
    assert _refused({'command': f"sed -i 's/1/2/' {target}"})


@posix
@pytest.mark.skipif(os.name == 'nt', reason='needs a PATH of POSIX directories')
def test_b1_tilde_path_is_resolved_in_home(monkeypatch, area, repo):
    elsewhere = area / 'elsewhere'
    elsewhere.mkdir()
    _client(monkeypatch, elsewhere, {'PATH': '/usr/bin:/bin', 'HOME': str(repo)})
    assert proof_runs._tracked_by_git(['~/pkg/mod.py']) is not False
    assert _refused({'command': "sed -i 's/return 1/return 2/' ~/pkg/mod.py"})


@posix
@pytest.mark.skipif(os.name == 'nt', reason='on Windows C: exists: there test_windows_parity_unit measures it')
def test_b1_windows_path_is_not_counted_untracked(monkeypatch, area):
    _client(monkeypatch, area)
    assert proof_runs._tracked_by_git([r'C:\work\mod.py']) is not False
    assert _refused({'command': r"sed -i 's/1/2/' 'C:\work\mod.py'"})


@posix
def test_b1_untracked_file_outside_any_repository_still_passes(monkeypatch, area):
    _client(monkeypatch, area)
    assert not _refused({'command': f'install -d -m 0755 {area / "srv" / "site"}'})


@posix
@pytest.mark.parametrize('key', ['cwd', 'workdir'])
def test_b2_relative_edit_is_asked_from_its_own_directory(monkeypatch, area, repo, key):
    elsewhere = area / 'elsewhere'
    (elsewhere / 'pkg').mkdir(parents=True)
    (elsewhere / 'pkg' / 'mod.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    _client(monkeypatch, elsewhere)  # the previous command ran outside any repository
    assert _refused({'command': "sed -i 's/return 1/return 2/' pkg/mod.py", key: str(repo)})


# --- B3: the final run shows the whole command it asks to run exactly as written ------------------

def test_b3_final_run_shows_a_long_command_whole(bridge):
    command = 'git clone alice@box:/srv/' + 'a' * 220 + '.git'
    request = f'Set up the remote so I can then run:\n\n```\n$ {command}\n```\n'
    gap = _done(request, [_run(command + ' /tmp/c')])
    assert gap.startswith('DONE rejected once')
    assert command in gap
