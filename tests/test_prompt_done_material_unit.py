"""The prompt planner's completion goes through the shared verdict projection."""
from __future__ import annotations

import pytest

from kairos import config
from kairos.core import client_tools, guardia_uscita, router_engine
from test_restart_cap_unit import _register, clean_registries  # noqa: F401


@pytest.mark.parametrize("with_client", [True, False])
def test_prompt_done_does_not_publish_raw_judge_fields(monkeypatch, clean_registries, with_client):
    _register(clean_registries)
    for key, value in {
        "DEMIURGO_CORREGGE_DEDALO": True, "DEMIURGO_SCRIVE_PROMPT": True,
        "DEDALO_PRIMA_STESURA": False, "DEDALO_FRESCO_PRIMA": False,
        "METODO_E5": False, "TEMPO_TURNO_S": 0,
    }.items():
        monkeypatch.setattr(config, key, value)
    raw = ("OUTCOME: DONE\nSIGNAL: Checked app.py.\n"
           "HYPOTHESIS: None required.\nDEDALO_TASK: None needed.")
    published = []
    original = router_engine.Turno.pota

    def observe(self, shell, material):
        original(self, shell, material)
        if shell == "C":
            published.append(material)

    monkeypatch.setattr(router_engine.Turno, "pota", observe)

    def executor(system, instruction, phase):
        if phase == "orientamento":
            return "HANDOFF demiurgo: fix app.py"
        if phase == "C:demiurgo":
            if router_engine._ANALISI_DEMIURGO[:40] in system:
                return "KIND: code fix\nCONTEXT: none\nUSER: none"
            if router_engine._VERIFICA_DEMIURGO[:40] in system:
                return raw
            return ("PROMPT: WHAT: fix app.py.\nHOW: edit and check app.py.\n"
                    "LIMITS: only app.py.\nTOOLS: execute_task, run_command")
        if phase == "C:dedalo":
            guardia_uscita.registra_stato_lavoro("dedalo", "app.py", True)
            guardia_uscita.registra_run("dedalo", "1 passed", [{
                "nome": "run_command", "risultato": "exit_code=0\n1 passed", "exit_code": 0,
            }])
            return "SUMMARY: app.py checked.\nHANDOFF demiurgo: review app.py"
        return "Finished."

    token = client_tools.BRIDGE.set(client_tools.ClientBridge(tools=[]) if with_client else None)
    try:
        router_engine.esegui_turno(
            guscio_a="A", contesto="B", coda_volatile="NOW", richiesta="Fix app.py.",
            prompt_empatico="D", sovracontesto="", cappello_c="C", cappello_d="D",
            esecutore=executor, daimon_disponibili={"dedalo": "Worker", "demiurgo": "Judge"},
            daimon_eredita_ab=True, daimon_iniziali=("demiurgo",),
        )
    finally:
        client_tools.BRIDGE.reset(token)

    judged = [material for material in published if "[demiurgo] OUTCOME:" in material]
    assert judged, "the prompt planner's DONE must reach C"
    assert "[demiurgo] OUTCOME: DONE\nSIGNAL: Checked app.py." in judged[-1]
    assert raw not in judged[-1]
    assert "HYPOTHESIS:" not in judged[-1]
    assert "DEDALO_TASK:" not in judged[-1]
