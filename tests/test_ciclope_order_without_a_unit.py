"""The isolated order check shares only the tool head with Dedalo, not Guscio A (DIAGNOSI_ORDINE_CICLOPE_2412)."""
from __future__ import annotations

from kairos.core import context, gusci, llm
from kairos.core.schemas import UserContext
from kairos.extensions.daimones.core.ciclope import ciclope

ORDER = {"stop": "rerunning the same grep", "try": "edit pkg/mod.py"}
STEPS = [{"step": 4, "command": "sed -n 1,20p pkg/mod.py", "outcome": "def pick"},
         {"step": 5, "command": "python -m pytest", "outcome": "1 passed"}]
MARKER = "the zebra-violet sentence"


def _capture(monkeypatch) -> list[dict]:
    calls: list[dict] = []

    def complete_role(role, prompt, system="", **kw):
        calls.append({"prompt": prompt, "system": system, "tools": kw.get("tools"), "kw": kw})
        return '{"compliance": "executed", "reason": "step 5 edits and runs"}', "m"

    monkeypatch.setattr(llm, "complete_role", complete_role)
    return calls


def _in_dedalo_phase():
    return [
        (gusci.MATERIALE, gusci.MATERIALE.set(f"{context.guscio_a()}\n\n[work] {MARKER}")),
        (gusci.ULTIMA_RICHIESTA_MODELLO, gusci.ULTIMA_RICHIESTA_MODELLO.set(
            [{"role": "system", "content": context.guscio_a()}, {"role": "user", "content": MARKER}])),
    ]


def test_order_check_system_has_no_guscio_a(monkeypatch) -> None:
    calls = _capture(monkeypatch)
    tokens = _in_dedalo_phase()
    try:
        verdict = ciclope.check_order(ORDER, STEPS)
    finally:
        for variable, token in reversed(tokens):
            variable.reset(token)
    assert verdict is not None and verdict.uscita == "executed"
    (call,) = calls
    a = context.guscio_a()
    assert a.strip() and a.strip() not in call["system"]
    assert call["system"].startswith("Order compliance")
    assert MARKER not in call["system"] + call["prompt"]
    assert "rerunning the same grep" in call["prompt"] and "python -m pytest" in call["prompt"]
    assert "messaggi_prima" not in call["kw"]
    assert call["kw"]["tool_choice"] == "none"
    head = context.strumenti_di_testa(UserContext("ciclope", access="bambino", memory_scope="ciclope"))
    assert [t.__name__ for t in call["tools"]] == [t.__name__ for t in head]


def test_order_check_retry_also_has_no_guscio_a(monkeypatch) -> None:
    calls = _capture(monkeypatch)
    replies = iter(["not json", '{"compliance": "ignored", "reason": "step 4 only reads"}'])
    original = llm.complete_role

    def flaky(role, prompt, system="", **kw):
        original(role, prompt, system, **kw)
        return next(replies), "m"

    monkeypatch.setattr(llm, "complete_role", flaky)
    verdict = ciclope.check_order(ORDER, STEPS)
    assert verdict is not None and verdict.uscita == "ignored"
    assert len(calls) == 2
    assert all(context.guscio_a().strip() not in c["system"] for c in calls)


def test_ordinary_judgment_outside_a_phase_keeps_guscio_a(monkeypatch) -> None:
    calls = _capture(monkeypatch)
    ciclope._chiedi_libero(ciclope._SYSTEM, "body")
    assert calls[0]["system"].startswith(context.guscio_a())
