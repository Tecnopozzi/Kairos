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


def _run(monkeypatch, clean_registries, cap: int, stato=None, *, instructions=None, request="Fix the program in app.py.", verdict="I am not sure.") -> tuple[str, list[str]]:
    """Free policy, no step budget, no deadline; the judge never writes a readable OUTCOME."""
    from kairos.core import guardia_uscita
    from kairos.core.router_engine import _ANALISI_DEMIURGO

    if "dedalo" not in clean_registries._PERSONAS:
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
            if instructions is not None:
                instructions.append(_instruction)
            guardia_uscita.registra_stato_lavoro("dedalo", "app.py", True)
            guardia_uscita.registra_run("dedalo", "", [{
                "nome": "pytest", "risultato": f"exit_code=1\nFAILED test_app.py::t{len(phases)}",
                "exit_code": 1,
            }])
            return "SUMMARY: app.py changed, test still red"
        if name == "C:demiurgo":
            return verdict
        return "final answer"

    reply = esegui_turno(
        guscio_a="A", contesto="B", coda_volatile="ORA", richiesta=request,
        prompt_empatico="D", sovracontesto="", cappello_c="C", cappello_d="D", esecutore=executor,
        daimon_disponibili={"dedalo": "HAT-DEDALO", "demiurgo": "HAT-DEMIURGO"},
        daimon_eredita_ab=True, stato=stato,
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


@pytest.mark.parametrize("cap", [1, 3])
def test_demiurge_written_prompt_loop_stops_at_restart_cap(monkeypatch, clean_registries, cap) -> None:
    """With DEMIURGO_SCRIVE_PROMPT the check inside the prompt preparation counts as a judgment."""
    from kairos.core import guardia_uscita
    from kairos.core.router_engine import _ANALISI_DEMIURGO, _VERIFICA_DEMIURGO

    _register(clean_registries)
    for name, value in (("DEDALO_SANDBOX", False), ("TEMPO_TURNO_S", 0.0), ("OPENAI_CLIENT_STEP_LIMIT", 0),
                        ("DEDALO_RESTART_CAP", cap), ("DEDALO_PRIMA_STESURA", False),
                        ("DEDALO_FRESCO_PRIMA", False), ("DEMIURGO_CORREGGE_DEDALO", True),
                        ("DEMIURGO_SCRIVE_PROMPT", True)):
        monkeypatch.setattr(config, name, value, raising=False)
    phases: list[str] = []

    def executor(system: str, _instruction: str, name: str) -> str:
        phases.append(name)
        if len(phases) > 300:
            raise AssertionError("restart loop without end")
        if name == "orientamento":
            return "HANDOFF demiurgo: fix the program"
        if name == "C:demiurgo" and _ANALISI_DEMIURGO[:40] in system:
            return "KIND: code fix\nCONTEXT: none\nUSER: none"
        if name == "C:demiurgo" and _VERIFICA_DEMIURGO[:40] in system:
            return "OUTCOME: NOT DONE\nREASON: the test is still red"
        if name == "C:demiurgo":
            return ("PROMPT: WHAT: make the failing test in app.py pass.\nHOW: edit app.py, run pytest.\n"
                    "LIMITS: only app.py.\nTOOLS: execute_task, run_command")
        if name == "C:dedalo":
            guardia_uscita.registra_stato_lavoro("dedalo", "app.py", True)
            guardia_uscita.registra_run("dedalo", "", [{
                "nome": "pytest", "risultato": f"exit_code=1\nFAILED test_app.py::t{len(phases)}",
                "exit_code": 1,
            }])
            return "SUMMARY: app.py changed, test still red"
        return "final answer"

    reply = esegui_turno(
        guscio_a="A", contesto="B", coda_volatile="ORA", richiesta="Fix the program in app.py.",
        prompt_empatico="D", sovracontesto="", cappello_c="C", cappello_d="D", esecutore=executor,
        daimon_disponibili={"dedalo": "HAT-DEDALO", "demiurgo": "HAT-DEMIURGO"},
        daimon_eredita_ab=True, daimon_iniziali=("demiurgo",),
    )

    assert f"{cap} corrective restarts" in reply, phases
    assert phases.count("C:dedalo") <= cap + 2


def test_interrupt_during_prompt_preparation_is_not_swallowed(monkeypatch, clean_registries) -> None:
    from kairos.core.router_engine import _ANALISI_DEMIURGO

    _register(clean_registries)
    for name, value in (("DEDALO_SANDBOX", False), ("DEDALO_PRIMA_STESURA", False),
                        ("DEDALO_FRESCO_PRIMA", False), ("DEMIURGO_CORREGGE_DEDALO", True),
                        ("DEMIURGO_SCRIVE_PROMPT", True)):
        monkeypatch.setattr(config, name, value, raising=False)

    def executor(system: str, _instruction: str, name: str) -> str:
        if name == "C:demiurgo" and _ANALISI_DEMIURGO[:40] in system:
            raise SystemExit(3)
        return "final answer"

    with pytest.raises(SystemExit):
        esegui_turno(
            guscio_a="A", contesto="B", coda_volatile="ORA", richiesta="Fix the program in app.py.",
            prompt_empatico="D", sovracontesto="", cappello_c="C", cappello_d="D", esecutore=executor,
            daimon_disponibili={"dedalo": "HAT-DEDALO", "demiurgo": "HAT-DEMIURGO"},
            daimon_eredita_ab=True, daimon_iniziali=("demiurgo",),
        )


def test_reopened_router_keeps_counting_restarts_of_the_client_turn(monkeypatch, clean_registries) -> None:
    """The OpenAI channel reopens the router on a held delivery: the cap spans every router of the turn."""
    from kairos.core import client_tools
    from kairos.core.router_engine import StatoTurno

    bridge = client_tools.ClientBridge(tools=[])
    token = client_tools.BRIDGE.set(bridge)
    try:
        rounds = 0
        for _ in range(10):
            reopen = StatoTurno(prompt_c="", eseguiti=[], orientamento_fatto=True,
                                pendenti=[("dedalo", ("engine", "Fix the program in app.py."))]) if rounds else None
            reply, phases = _run(monkeypatch, clean_registries, 4, stato=reopen)
            rounds += phases.count("C:dedalo")
            if bridge.completion_state.get("restart_cap_spent"):
                break
    finally:
        client_tools.BRIDGE.reset(token)

    assert bridge.completion_state.get("restart_cap_spent")
    assert rounds == 4 + 1
    assert "4 corrective restarts" in reply


@pytest.mark.parametrize(("e5", "task_request", "expected"), [
    (False, "Fix app.py; you have 2 hours.", False),
    (True, "Fix app.py.", False),
    (True, "Fix app.py; you have 2 hours.", True),
])
def test_external_search_after_two_rejections_requires_e5_and_explicit_long_task(
    monkeypatch, clean_registries, e5, task_request, expected,
):
    from kairos.core.router_engine import _CERCA_FUORI

    monkeypatch.setattr(config, "METODO_E5", e5)
    instructions = []
    _run(monkeypatch, clean_registries, 2, instructions=instructions, request=task_request,
         verdict="OUTCOME: NOT DONE\nSIGNAL: failing tests\nHYPOTHESIS: fix missing\nDEDALO_TASK: Fix app.py.")
    assert len(instructions) == 3
    assert all(_CERCA_FUORI not in task for task in instructions[:2])
    assert (_CERCA_FUORI in instructions[2]) is expected
