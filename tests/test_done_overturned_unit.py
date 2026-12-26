"""Workers read the verdict after the engine's corrective gates, with or without a client."""
from __future__ import annotations

import pytest

from kairos import config
from kairos.core import client_tools, guardia_uscita, router_engine
from kairos.core.verifica_completamento import CommandOutput, execution_record
from kairos.extensions.observability import dedalo_esecuzioni
from test_restart_cap_unit import _register, clean_registries  # noqa: F401


@pytest.mark.parametrize("case", ["doubts", "differences", "changed-api"])
@pytest.mark.parametrize("with_client", [True, False])
def test_client_worker_reads_overturned_done(monkeypatch, clean_registries, case, with_client):
    _register(clean_registries)
    for key, value in {
        "DEMIURGO_CORREGGE_DEDALO": True, "DEMIURGO_SCRIVE_PROMPT": False,
        "DEDALO_PRIMA_STESURA": False, "DEDALO_FRESCO_PRIMA": False,
        "METODO_E5": True, "TEMPO_TURNO_S": 0, "DEDALO_RESTART_CAP": 1,
        "DEDALO_SANDBOX": True,
    }.items():
        monkeypatch.setattr(config, key, value)
    workers = []
    verdicts = []

    def executor(system, instruction, phase):
        if phase == "orientamento":
            return "HANDOFF dedalo: fix app.py"
        if phase == "C:dedalo":
            workers.append(system)
            if len(workers) == 2:
                verdicts.append(dedalo_esecuzioni.verdetto_corrente())
                raise RuntimeError("worker inspected")
            # The bridge's production parser supplies a completed reproduction pair.
            history = [execution_record("bash", {"command": command}, CommandOutput(text, code))
                       for command, text, code in [
                           ("python -c 'from app import value; assert value() == 2'", "AssertionError", 1),
                           ("sed -i 's/return 1/return 2/' app.py", "", 0),
                           ("python -c 'from app import value; assert value() == 2'", "", 0),
                       ]]
            guardia_uscita.stato_estensioni()["completion_history"] = history
            if bridge := client_tools.active():
                bridge.completion_state["completion_history"] = history
            output = {"doubts": "checked", "differences": "MISMATCH: expected 2, got 1",
                      "changed-api": "SIGNATURE CHANGED: parse(value, extra)"}[case]
            guardia_uscita.registra_stato_lavoro("dedalo", "app.py", True)
            guardia_uscita.registra_run("dedalo", output, [{
                "nome": "execute_task", "risultato": output, "exit_code": 0,
            }])
            summary = "not sure about the boundary" if case == "doubts" else "checked"
            # A handoff is a normal worker result and takes the Dedalo-turn review path.
            return f"SUMMARY: {summary}\nHANDOFF demiurgo: review app.py"
        if phase == "C:demiurgo":
            return "OUTCOME: DONE\nSIGNAL: checked\nHYPOTHESIS: none\nDEDALO_TASK: none"
        return "Finished."

    token = client_tools.BRIDGE.set(client_tools.ClientBridge(tools=[]) if with_client else None)
    try:
        with pytest.raises(router_engine.TurnoInterrotto, match="worker inspected"):
            router_engine.esegui_turno(
                guscio_a="A", contesto="B", coda_volatile="NOW", richiesta="Fix app.py.",
                prompt_empatico="D", sovracontesto="", cappello_c="C", cappello_d="D",
                esecutore=executor, daimon_disponibili={"dedalo": "Worker", "demiurgo": "Judge"},
                daimon_eredita_ab=True,
            )
    finally:
        client_tools.BRIDGE.reset(token)

    assert verdicts[0][0] == "NON FATTO", verdicts[0]
    assert "reproduction" not in verdicts[0][1], verdicts[0]
    assert "[demiurgo] OUTCOME: NOT DONE" in workers[1]
    assert "[demiurgo] OUTCOME: DONE" not in workers[1]
