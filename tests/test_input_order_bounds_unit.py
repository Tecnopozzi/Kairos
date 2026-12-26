"""Reruns have at most two rounds and a local budget that reserves delivery steps."""
from __future__ import annotations

import pytest
from kairos.core import client_tools, guardia_uscita, router_engine as re
from test_untested_input_unit import DIFF, NAMED, _session, _run


@pytest.mark.parametrize('remaining', [0, 1, 2, 3, 4, 5, 6, 7])
def test_few_steps_never_start_an_input_order(monkeypatch, remaining):
    bridge, token = _session(monkeypatch, DIFF)
    try:
        bridge.remaining_steps = remaining
        assert re._untested_input(True) == ('', '')
    finally:
        guardia_uscita._correnti.reset(token)


def test_only_one_corrective_round_even_after_many_reads(monkeypatch):
    bridge, token = _session(monkeypatch, DIFF)
    try:
        re._order_untested_input('rows', NAMED)
        history = guardia_uscita.stato_estensioni()['completion_history']
        history.extend(_run('cat pkg/mod.py') for _ in range(140))
        assert re._untested_input(True) == ('', '')
        assert bridge.completion_state['untested_input_status'] == 'expired'
        assert re._untested_input(True) == ('', '')
    finally:
        guardia_uscita._correnti.reset(token)


@pytest.mark.parametrize('command', ['rm /tmp/x', 'git add -A', 'mkdir x', 'sort a', 'type a.py',
                                     'Get-Content a.py', 'python t.py'])
def test_housekeeping_reads_and_previous_command_are_not_new_input(monkeypatch, command):
    bridge, token = _session(monkeypatch, DIFF)
    try:
        re._order_untested_input('rows', NAMED)
        guardia_uscita.stato_estensioni()['completion_history'].append(_run(command))
        re._untested_input(True)
        assert bridge.completion_state['untested_input_status'] != 'run observed'
        re._untested_input(True)
        assert bridge.completion_state['untested_input_status'] == 'expired'
    finally:
        guardia_uscita._correnti.reset(token)


def test_different_program_input_is_observed(monkeypatch):
    bridge, token = _session(monkeypatch, DIFF)
    try:
        re._order_untested_input('rows', NAMED)
        guardia_uscita.stato_estensioni()['completion_history'].append(_run('./build/app new.txt'))
        assert re._untested_input(True) == ('', '')
        assert bridge.completion_state['untested_input_status'] == 'run observed'
    finally:
        guardia_uscita._correnti.reset(token)


def test_order_ceases_when_conditions_disappear(monkeypatch):
    bridge, token = _session(monkeypatch, DIFF)
    try:
        re._order_untested_input('rows', NAMED)
        guardia_uscita.stato_estensioni()['delivery_diff'] = ''
        assert re._untested_input(True) == ('', '')
    finally:
        guardia_uscita._correnti.reset(token)


def test_bridge_hands_back_control_before_order_can_spend_all_steps(monkeypatch):
    from kairos.core import daimon
    bridge, token = _session(monkeypatch, DIFF)
    try:
        bridge.tools = [{'type': 'function', 'function': {'name': 'bash', 'parameters': {
            'type': 'object', 'properties': {'command': {'type': 'string'}}}}}]
        bridge.remaining_steps = 140
        re._order_untested_input('rows', NAMED)
        bridge.completed_calls += 4
        class HandBack(Exception):
            pass
        monkeypatch.setattr(daimon, 'ferma_corsa', lambda note: (_ for _ in ()).throw(HandBack(note)))
        # The old bridge would reach the outbox and wait: the fake fails immediately instead.
        monkeypatch.setattr(bridge.outbox, 'put', lambda event: pytest.fail('budget locale ignorato'))
        with pytest.raises(HandBack):
            bridge.call('bash', {'command': 'cat pkg/mod.py'})
        assert bridge.outbox.empty()
    finally:
        guardia_uscita._correnti.reset(token)


def test_bridge_reserves_delivery_steps_before_local_calls_are_spent(monkeypatch):
    from kairos.core import daimon
    bridge, token = _session(monkeypatch, DIFF)
    try:
        bridge.tools = [{'type': 'function', 'function': {'name': 'bash', 'parameters': {
            'type': 'object', 'properties': {'command': {'type': 'string'}}}}}]
        re._order_untested_input('rows', NAMED)
        bridge.remaining_steps = 4
        class HandBack(Exception):
            pass
        monkeypatch.setattr(daimon, 'ferma_corsa', lambda note: (_ for _ in ()).throw(HandBack(note)))
        monkeypatch.setattr(bridge.outbox, 'put', lambda event: pytest.fail('riserva di consegna ignorata'))
        with pytest.raises(HandBack):
            bridge.call('bash', {'command': 'cat pkg/mod.py'})
    finally:
        guardia_uscita._correnti.reset(token)
