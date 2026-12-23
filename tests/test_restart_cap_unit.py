"""Safety cap on worker restarts when the client gives neither a step budget nor a deadline."""
from __future__ import annotations

import pytest

from kairos import config
from kairos.core.router_engine import esegui_turno

import kairos.extensions.daimones.core.dedalo.dedalo  # noqa: E402,F401


@pytest.fixture()
def clean_registries(monkeypatch):
    from kairos.core import registries

    saved = registries._capture_state()
    registries._reset_all()
    yield registries
    monkeypatch.undo()
    registries._restore_state(saved)


def _register(registries) -> None:
    from kairos.core.schemas import Capability, DaimonSpec, Result

    registries.register_daimon(DaimonSpec(
        name="dedalo", nickname="Dedalo", description="Writes code.", match_patterns=(r"code",),
        tools=("execute_task", "run_command"), system_prompt="HAT-DEDALO",
        handle=lambda task, _ctx: Result(task.id, "ok", "done"),
        strumenti_che_scrivono=("scrivi_file",),
        capabilities=(
            Capability("execute_task", "Writes files.", {"nome": "str"}),
            Capability("run_command", "Runs commands.", {"nome": "str", "comando": "str"}),
        ),
    ))
    registries.register_daimon(DaimonSpec(
        name="demiurgo", nickname="the Demiurge", description="Judges the work.", match_patterns=(),
        tools=(), system_prompt="HAT-DEMIURGO", handle=lambda task, _ctx: Result(task.id, "ok", "done"),
    ))


def _run(monkeypatch, clean_registries, cap: int) -> tuple[str, list[str]]:
    """Free policy, no step budget, no deadline; the judge never writes a readable OUTCOME."""
    from kairos.core import guardia_uscita
    from kairos.core.router_engine import _ANALISI_DEMIURGO

    _register(clean_registries)
    monkeypatch.setattr(config, "DEDALO_SANDBOX", False, raising=False)
    monkeypatch.setattr(config, "TEMPO_TURNO_S", 0.0, raising=False)
    monkeypatch.setattr(config, "OPENAI_CLIENT_STEP_LIMIT", 0, raising=False)
    monkeypatch.setattr(config, "DEDALO_RESTART_CAP", cap, raising=False)
    monkeypatch.setattr(config, "DEDALO_PRIMA_STESURA", False, raising=False)
    monkeypatch.setattr(config, "DEDALO_FRESCO_PRIMA", False, raising=False)
    monkeypatch.setattr(config, "DEMIURGO_CORREGGE_DEDALO", True, raising=False)
    monkeypatch.setattr(config, "DEMIURGO_SCRIVE_PROMPT", False, raising=False)
    phases: list[str] = []

    def executor(system: str, _instruction: str, name: str) -> str:
        phases.append(name)
        if len(phases) > 200:
            raise AssertionError("restart loop without end")
        if name == "orientamento":
            return "HANDOFF dedalo: fix the program"
        if name == "C:demiurgo" and system.startswith(_ANALISI_DEMIURGO[:40]):
            return "KIND: code fix\nCONTEXT: none\nUSER: none"
        if name == "C:dedalo":
            guardia_uscita.registra_stato_lavoro("dedalo", "app.py", True)
            guardia_uscita.registra_run("dedalo", "", [{
                "nome": "pytest", "risultato": f"exit_code=1\nFAILED test_app.py::t{len(phases)}",
                "exit_code": 1,
            }])
            return "SUMMARY: app.py changed, test still red"
        if name == "C:demiurgo":
            return "I am not sure."
        return "final answer"

    reply = esegui_turno(
        guscio_a="A", contesto="B", coda_volatile="ORA", richiesta="Fix the program in app.py.",
        prompt_empatico="D", sovracontesto="", cappello_c="C", cappello_d="D", esecutore=executor,
        daimon_disponibili={"dedalo": "HAT-DEDALO", "demiurgo": "HAT-DEMIURGO"},
        daimon_eredita_ab=True,
    )
    return reply, phases


@pytest.mark.parametrize("cap", [2, 4])
def test_unreadable_judge_without_budget_or_deadline_stops_at_restart_cap(
    monkeypatch, clean_registries, cap,
) -> None:
    reply, phases = _run(monkeypatch, clean_registries, cap)

    assert phases.count("C:dedalo") == cap + 1
    assert reply.count("could not be confirmed complete") == 1
    assert f"{cap} corrective restarts" in reply


def test_deadline_keeps_the_cap_off(monkeypatch, clean_registries) -> None:
    """With a deadline the caller's time limit governs: the cap does not stop the turn."""
    from kairos.core import router_engine

    original = router_engine._TempoDedalo.__init__
    monkeypatch.setattr(router_engine._TempoDedalo, "__init__", lambda self, _s: original(self, 3600.0))
    monkeypatch.setattr(router_engine._TempoDedalo, "motivo_stop", lambda self: "")
    with pytest.raises(AssertionError, match="restart loop without end"):
        _run(monkeypatch, clean_registries, 1)
