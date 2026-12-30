"""The Ciclope reads «modified» and «ran» from the engine record, not from its own reading (a reproduction case ~2, ~3)."""
from __future__ import annotations

from kairos.core import client_tools, proof_runs
from kairos.core.ciclo import Verdetto
from kairos.extensions.daimones.core.ciclope import ciclope, ciclope_guard

EDIT = "edit --file /repo/pkg/mod.py 3:4 << 'EOF'\n    for line in lines:\nEOF"
CALLS = [
    {'strumento': 'bash', 'argomenti': repr(((), {'command': 'grep -n pick pkg/mod.py'})), 'esito': '3: def pick'},
    {'strumento': 'bash', 'argomenti': repr(((), {'command': EDIT})), 'esito': '3|    for line in lines:'},
    {'strumento': 'bash', 'argomenti': repr(((), {'command': 'git rev-parse --show-toplevel'})), 'esito': '/repo'},
    {'strumento': 'bash', 'argomenti': repr(((), {'command': 'python /tmp/repro.py'})), 'esito': 'Pass: True'},
]


def test_step_facts_come_from_the_commands() -> None:
    assert proof_runs.step_facts(CALLS) == [
        'read only', 'write command issued for /repo/pkg/mod.py (outcome unknown)', 'read only', 'ran a program']


def test_tool_judgment_body_carries_the_engine_record(monkeypatch) -> None:
    monkeypatch.setattr(client_tools, 'protected', lambda: False)
    bodies = []
    monkeypatch.setattr(ciclope, '_chiedi_senza_tool_call',
                        lambda prompt, body, name: bodies.append(body) or ('{"outcome": "progress"}', 'm'))
    ciclope.giudica_chiamate(CALLS)
    assert '[engine record: write command issued for /repo/pkg/mod.py (outcome unknown)]' in bodies[0]
    assert '[engine record: read only]' in bodies[0].split('OUTCOME: 3: def pick')[0]
    assert '[engine record: ran a program]' in bodies[0]


def test_order_compliance_steps_carry_the_engine_record(monkeypatch) -> None:
    seen = []
    monkeypatch.setattr(ciclope, 'check_order', lambda order, steps: seen.extend(steps) or Verdetto('ignored', 'x'))
    state = {'storia_chiamate': CALLS, 'ciclope_order_step': 1, 'ciclope_order': {'stop': 'a', 'try': 'b'}}
    ciclope_guard.check_order(state)
    assert [step['engine_record'] for step in seen] == ['write command issued for /repo/pkg/mod.py (outcome unknown)', 'read only', 'ran a program']
    assert [step['step'] for step in seen] == [2, 3, 4]
