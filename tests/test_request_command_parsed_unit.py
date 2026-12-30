"""A request's command counts as run only when an executed shell segment ran it, not when it is mentioned.

A comment, a print of the address, a branch the shell skips or another subcommand on the same
address left the gap closed before (external review C5, 23/12).
"""
from __future__ import annotations

import pytest

from kairos.core import client_tools, guardia_uscita, router_engine
from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

COMMAND = 'git clone alice@box:/srv/repo.git'
REQUEST = 'Set up the remote so I can then run:\n\n```\n$ ' + COMMAND + '\n$ cd repo\n```\n'


def _run(command: str) -> dict:
    return vc.execution_record('bash', {'command': command}, 'ok')


def _open(*commands: str) -> bool:
    return any(written == COMMAND for _, written, _ in judge.request_commands(REQUEST, [_run(c) for c in commands]))


@pytest.mark.parametrize('command', [
    '# git clone alice@box:/srv/repo.git',
    'ls /srv  # git clone alice@localhost:/srv/repo.git',
    "printf '%s\\n' 'alice@localhost:/srv/repo.git'",
    'echo git clone alice@box:/srv/repo.git',
    'false && git clone alice@localhost:/srv/repo.git',
    'false && ls && git clone alice@localhost:/srv/repo.git',
    'true || git clone alice@localhost:/srv/repo.git',
    'git ls-remote alice@localhost:/srv/repo.git',
    "cat > /tmp/notes <<'EOF'\ngit clone alice@localhost:/srv/repo.git\nEOF",
    'git commit -m "then git clone alice@box:/srv/repo.git"',
    'exit 0; git clone alice@localhost:/srv/repo.git',
    'command -v git clone alice@localhost:/srv/repo.git',
    "printf 'git clone alice@localhost:/srv/repo.git' | tee /tmp/notes",
    'sudo -u alice git ls-remote alice@localhost:/srv/repo.git',
])
def test_a_mention_leaves_the_gap_open(command):
    assert _open(command)


@pytest.mark.parametrize('command', [
    'git clone alice@box:/srv/repo.git',
    'git clone alice@localhost:/srv/repo.git /tmp/c',
    'cd /tmp && git clone alice@localhost:/srv/repo.git',
    'false || git clone alice@localhost:/srv/repo.git',
    'false && ls; git clone alice@localhost:/srv/repo.git',
    'GIT_SSH_COMMAND="ssh -o BatchMode=yes" git clone alice@localhost:/srv/repo.git',
    "bash -c 'cd /tmp && git clone alice@localhost:/srv/repo.git'",
    "bash -eu <<'SH'\ncd /tmp\ngit clone alice@localhost:/srv/repo.git\nSH",
    'ls /srv # look first\ngit clone alice@localhost:/srv/repo.git',
    'test -d /srv || exit 1; git clone alice@localhost:/srv/repo.git',
    'if [ -d /srv ]; then exit 1; fi; git clone alice@localhost:/srv/repo.git',
    'while true; do git clone alice@localhost:/srv/repo.git && break; done',
    '! git clone alice@localhost:/srv/repo.git',
    "runuser -u alice -- sh -exc 'git clone alice@localhost:/srv/repo.git' 2>&1 | tee log",
    "runuser -u alice -- env -i HOME=/srv/users/alice bash -eux <<'C' 2>&1 | tee -a log\ngit clone alice@localhost:/srv/repo.git\nC",
    "printf 'git clone alice@localhost:/srv/repo.git' | sh",
    'nice -n 5 nohup timeout -k 5 30 git clone alice@localhost:/srv/repo.git',
])
def test_a_real_run_closes_it(command):
    assert not _open(command)


def test_the_send_back_order_stays_open_after_a_print(monkeypatch):
    bridge = client_tools.ClientBridge(tools=[])
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: '[kairos] host box unresolved\n')
    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente=REQUEST))
    try:
        guardia_uscita.stato_estensioni()['completion_history'] = [_run('ls /srv')]
        assert router_engine._completion_gap(REQUEST, 'OUTCOME: DONE')
        assert bridge.completion_state.get('request_command_order_given')
        history = guardia_uscita.stato_estensioni()['completion_history']
        history.append(_run("printf '%s\\n' 'alice@localhost:/srv/repo.git'"))
        assert router_engine._request_command_order_open(REQUEST) is True
        history.append(_run('git clone alice@localhost:/srv/repo.git /tmp/c'))
        assert router_engine._request_command_order_open(REQUEST) is False
    finally:
        guardia_uscita._correnti.reset(token)


ALONE = 'The repository lives at:\n\n```\nalice@box:/srv/repo.git\n```\n'


@pytest.mark.parametrize('command, left_open', [
    ("printf '%s\\n' alice@localhost:/srv/repo.git", True),
    ('ls /srv  # alice@localhost:/srv/repo.git', True),
    ('false && git clone alice@localhost:/srv/repo.git', True),
    ('git clone alice@localhost:/srv/repo.git', False),
])
def test_an_address_shown_alone_needs_a_command_that_takes_it(command, left_open):
    assert bool(judge.request_commands(ALONE, [_run(command)])) is left_open
