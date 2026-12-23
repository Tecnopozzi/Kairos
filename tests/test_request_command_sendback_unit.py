"""A DONE is sent back once when the request's own commands were never run as written."""
from __future__ import annotations

import re
import shutil
import subprocess

import pytest

from kairos.core import client_tools, guardia_uscita, router_engine
from kairos.core import verifica_completamento as vc

_REQUEST = ('Set up the remote so I can then run:\n\n```\n$ git clone alice@box:/srv/repo.git\n'
            '$ cd repo\n```\n\nThe login part I will handle myself.')


def _run(command: str) -> dict:
    return vc.execution_record('bash', {'command': command}, 'ok')


@pytest.fixture()
def bridge(monkeypatch):
    """The client runs the tools through the bridge; its state lasts the whole task."""
    client = client_tools.ClientBridge(tools=[])
    monkeypatch.setattr(client_tools, 'active', lambda: client)
    return client


# How the client resolves each host name; the engine asks it through the probe.
PLACES = {'box': 'unresolved', 'github.com': 'remote', 'prod.example.com': 'remote'}


def _probe(command: str) -> str:
    return ''.join(f'[kairos] host {host} {PLACES[host]}\n'
                   for host in re.findall(r"_k_p '?([^';\s]+)'?;", command) if host in PLACES)


@pytest.fixture(autouse=True)
def _turn(monkeypatch, bridge):
    monkeypatch.setattr(router_engine, '_client_probe', _probe)
    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente=_REQUEST))
    yield bridge.completion_state
    guardia_uscita._correnti.reset(token)


def _done(turn: dict, history: list[dict], request: str = _REQUEST) -> str:
    guardia_uscita.stato_estensioni()['completion_history'] = history
    return router_engine._completion_gap(request, 'OUTCOME: DONE')


def test_the_first_done_orders_the_command_once(_turn):
    history = [_run('git clone /srv/repo.git /tmp/c'), _run('ls /tmp/c')]
    gap = _done(_turn, history)
    assert gap.startswith('DONE rejected: the request shows commands meant to be run')
    assert '`git clone alice@box:/srv/repo.git` was never run as written' in gap
    assert 'put localhost (this machine) in its place' in gap
    assert 'A stop inside a part the client said they will handle is theirs' in gap
    assert 'stays running when you deliver' in gap
    # The same record at the next DONE: the order was given, the judge decides from here.
    assert 'commands meant to be run' not in _done(_turn, history + [_run('ls /srv')])


def test_no_command_in_the_request_no_order(_turn):
    request = 'Set up the remote repository under /srv so it can be cloned.'
    assert 'commands meant to be run' not in _done(_turn, [_run('git init --bare /srv/repo.git')], request)
    assert not _turn.get('request_command_order_given')


def test_the_command_already_run_as_written_gets_one_final_run(_turn):
    history = [_run('git clone alice@box:/srv/repo.git /tmp/c')]
    gap = _done(_turn, history)
    assert 'commands meant to be run' not in gap
    assert gap.startswith('DONE rejected once: the client runs these commands from the request after you deliver')
    assert '- `git clone alice@box:/srv/repo.git`' in gap
    assert 'start nothing just for this run and remove nothing after it' in gap
    assert _turn.get('request_command_order_given')
    # Once only.
    assert 'DONE rejected once' not in _done(_turn, history + [_run('ls /srv')])


def test_only_the_host_changed_counts_as_run(_turn):
    gap = _done(_turn, [_run('git clone alice@localhost:/srv/repo.git /tmp/c')])
    assert 'commands meant to be run' not in gap and gap.startswith('DONE rejected once')


def test_a_different_user_is_a_different_address(_turn):
    assert 'commands meant to be run' in _done(_turn, [_run('git clone bob@localhost:/srv/repo.git /tmp/c')])


def test_an_ipv6_loopback_host_counts_as_run(_turn):
    gap = _done(_turn, [_run('git clone alice@[::1]:/srv/repo.git /tmp/c')])
    assert 'commands meant to be run' not in gap and gap.startswith('DONE rejected once')


def test_two_done_in_the_same_task_across_calls_give_one_order(_turn):
    history = [_run('git clone /srv/repo.git /tmp/c')]
    assert 'commands meant to be run' in _done(_turn, history)
    # A later call of the same task opens a fresh turn state; the bridge keeps the task's.
    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente=_REQUEST))
    try:
        assert 'DONE rejected' not in _done(_turn, history)
    finally:
        guardia_uscita._correnti.reset(token)


def test_without_a_bridge_there_is_no_order(monkeypatch):
    monkeypatch.setattr(client_tools, 'active', lambda: None)
    turn = guardia_uscita.stato_estensioni()
    assert 'DONE rejected' not in _done(turn, [])
    assert 'DONE rejected' not in _done(turn, [_run('git clone /srv/repo.git /tmp/c')])
    assert not turn.get('request_command_order_given')


def test_a_host_that_resolves_to_another_machine_is_never_ordered(_turn):
    request = 'When you are done I will run:\n\n```\ngit push git@github.com:acme/app.git main\n```'
    assert 'DONE rejected' not in _done(_turn, [_run('git commit -qam fix')], request)
    assert not _turn.get('request_command_order_given')
    # The order still covers the commands whose host is this machine or resolves nowhere here.
    request += '\n\nand `curl http://box:8080/page`.'
    gap = _done(_turn, [_run('git commit -qam fix')], request)
    assert '`curl http://box:8080/page` was never run' in gap and 'github.com' not in gap


def test_an_unmeasured_host_is_never_ordered(_turn, monkeypatch):
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: '')
    assert 'DONE rejected' not in _done(_turn, [_run('ls /srv')])
    assert not _turn.get('request_command_order_given')


def test_a_command_the_client_says_it_already_ran_is_not_ordered(_turn):
    request = ('I already ran this and it fails:\n\n```\n$ git clone alice@box:/srv/repo.git\n```\n\n'
               'Please fix the server.')
    assert 'DONE rejected' not in _done(_turn, [_run('ls /srv')], request)
    request = 'Fix the server; `git clone alice@box:/srv/repo.git` (I tried it yesterday) hangs.'
    assert 'DONE rejected' not in _done(_turn, [_run('ls /srv')], request)


@pytest.mark.skipif(shutil.which('sh') is None or shutil.which('getent') is None, reason='needs sh and getent')
def test_the_host_probe_tells_this_machine_nowhere_and_elsewhere(monkeypatch):
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: subprocess.run(
        ['sh', '-c', command], capture_output=True, text=True).stdout)
    places = router_engine._host_places({'localhost', 'nowhere.invalid', '192.0.2.1'}, {})
    assert places == {'localhost': 'local', 'nowhere.invalid': 'unresolved', '192.0.2.1': 'remote'}


def test_no_send_back_when_the_budget_cannot_pay_another_round(_turn, bridge):
    history = [_run('git clone /srv/repo.git /tmp/c')]
    guardia_uscita.stato_estensioni()['completion_history'] = history
    assert 'DONE rejected' not in router_engine._completion_gap(_REQUEST, 'OUTCOME: DONE', room=False)
    bridge.remaining_steps = 0
    assert 'DONE rejected' not in _done(_turn, history)
    assert not _turn.get('request_command_order_given')
    # With budget again the single send-back is still available.
    bridge.remaining_steps = 5
    assert 'commands meant to be run' in _done(_turn, history)


def test_a_long_command_is_ordered_whole(_turn):
    command = 'git clone alice@box:/srv/' + 'a' * 200 + '.git'
    request = f'Set up the remote so I can then run:\n\n```\n$ {command}\n```\n'
    gap = _done(_turn, [_run('ls /srv')], request)
    assert f'The whole command: `{command}`' in gap


def test_a_host_that_resolves_nowhere_is_ordered_only_for_commands_that_read(_turn):
    request = ('When you are done I will run:\n\n```\ngit push alice@box:/srv/repo.git main\n'
               'scp build.tar alice@box:/srv/\ncurl -X DELETE http://box:8080/cache\n```')
    assert 'DONE rejected' not in _done(_turn, [_run('ls /srv')], request)
    assert not _turn.get('request_command_order_given')
    gap = _done(_turn, [_run('ls /srv')], request + '\n\nand `curl -sS http://box:8080/page`.')
    assert '`curl -sS http://box:8080/page` was never run' in gap
    assert 'git push' not in gap and 'scp' not in gap and 'DELETE' not in gap


def test_the_order_stays_open_until_the_record_shows_the_command_run(_turn):
    history = [_run('git clone /srv/repo.git /tmp/c')]
    assert 'commands meant to be run' in _done(_turn, history)
    assert router_engine._request_command_order_open(_REQUEST)
    history.append(_run('ls /tmp'))
    assert router_engine._request_command_order_open(_REQUEST)
    history.append(_run('git clone alice@localhost:/srv/repo.git /tmp/d'))
    assert not router_engine._request_command_order_open(_REQUEST)


def test_the_final_run_order_needs_a_run_after_it(_turn):
    history = [_run('git clone alice@box:/srv/repo.git /tmp/c')]
    assert _done(_turn, history).startswith('DONE rejected once')
    assert router_engine._request_command_order_open(_REQUEST)
    history.append(_run('git clone alice@box:/srv/repo.git /tmp/d'))
    assert not router_engine._request_command_order_open(_REQUEST)


def test_no_order_given_nothing_is_open(_turn):
    assert not router_engine._request_command_order_open(_REQUEST)
