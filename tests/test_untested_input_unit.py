"""A DONE on a changed condition waits for one more input, named by the judge and run after the order.

a reproduction case: the judge answered «all cases covered» in 5/5 runs; 4 were wrong on an input never run.
"""
from __future__ import annotations

from kairos.core import client_tools, guardia_uscita, router_engine
from kairos.core import verifica_completamento as vc

DIFF = ('diff --git a/pkg/mod.py b/pkg/mod.py\n--- a/pkg/mod.py\n+++ b/pkg/mod.py\n'
        '@@ -3 +3,3 @@ def pick(lines):\n-    line = lines[0]\n+    for line in lines:\n'
        '+        if "Tool" in line:\n+            break\n'
        'diff --git a/tests/test_mod.py b/tests/test_mod.py\n--- a/tests/test_mod.py\n+++ b/tests/test_mod.py\n'
        '@@ -1 +1 @@\n-x = 1\n+if True: x = 2\n')
NAMED = router_engine._VerdettoDedalo('NON FATTO', '', '', "Run pick(['Tool info', 'Tool 1.2']).")


def _run(command: str) -> dict:
    return vc.execution_record('bash', {'command': command}, 'ok')


def _session(monkeypatch, diff: str):
    bridge = client_tools.ClientBridge(tools=[])
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente='fix pick'))
    guardia_uscita.stato_estensioni().update(delivery_diff=diff, completion_history=[_run('python t.py')])
    return bridge, token


def test_only_source_conditions_are_counted() -> None:
    assert router_engine._changed_conditions(DIFF) == ['pkg/mod.py:4 +        if "Tool" in line:']


def test_the_order_observes_runs_without_repeating_the_send_back(monkeypatch) -> None:
    bridge, token = _session(monkeypatch, DIFF)
    try:
        kind, rows = router_engine._untested_input(True)
        assert kind == 'new' and 'pkg/mod.py:4' in rows
        order = router_engine._order_untested_input(rows, NAMED)
        assert "pick(['Tool info', 'Tool 1.2'])" in order
        history = guardia_uscita.stato_estensioni()['completion_history']
        assert router_engine._untested_input(True) == ('open', order)
        assert bridge.completion_state['untested_input_status'] == 'pending'
        history.append(_run('echo done'))
        history.append(_run('cat pkg/mod.py'))
        assert router_engine._untested_input(True) == ('', '')
        assert bridge.completion_state['untested_input_status'] == 'expired'
        history.append(_run("python -c 'from pkg.mod import pick; print(pick([\"Tool info\", \"Tool 1.2\"]))'"))
        assert router_engine._untested_input(True) == ('', '')
    finally:
        guardia_uscita._correnti.reset(token)


def test_a_judge_that_names_nothing_gets_the_generic_ask(monkeypatch) -> None:
    bridge, token = _session(monkeypatch, DIFF)
    try:
        done = router_engine._VerdettoDedalo('FATTO', '', '', 'none')
        assert router_engine._UNTESTED_INPUT_FALLBACK in router_engine._order_untested_input('rows', done)
    finally:
        guardia_uscita._correnti.reset(token)


def test_no_condition_or_no_round_left_holds_nothing(monkeypatch) -> None:
    plain = DIFF.split('diff --git a/tests')[0].replace('+        if "Tool" in line:\n', '+        x = line\n')
    bridge, token = _session(monkeypatch, plain)
    try:
        assert router_engine._untested_input(True) == ('', '')
        guardia_uscita.stato_estensioni()['delivery_diff'] = DIFF
        assert router_engine._untested_input(False) == ('', '')
    finally:
        guardia_uscita._correnti.reset(token)
