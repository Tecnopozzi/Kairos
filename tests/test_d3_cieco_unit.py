"""Test cieco D3: rifiuto del pianificatore, ultimo giro meccanicamente verde.

Atteso dopo la cura: il turno arriva alla fase D, D vede il risultato vero
dell'ultimo giro, la risposta non e' il NOT DONE del rifiuto vecchio e dice
che il compito non risulta confermato. Controllo: se il budget finisce
sull'ultimo giro ancora rosso o senza strumenti, resta il NOT DONE del motore
e D non viene chiamata.
"""
from __future__ import annotations

import pytest

from kairos import config
from kairos.core.router_engine import esegui_turno

# Come in produzione: il Dedalo vero si carica prima del turno.
import kairos.extensions.daimones.core.dedalo.dedalo  # noqa: E402,F401

VALORE_ULTIMO_GIRO = "VALORE-D3-STAMPATO-17"
MOTIVO_VALORE = "la funzione restituisce il valore sbagliato"
MOTIVO_NESSUNA_ESECUZIONE = "nessuna esecuzione"
NON_CONFERMATO = "the task is not confirmed as complete"


@pytest.fixture()
def clean_registries(monkeypatch):
    """Stesso isolamento dei test del ciclo: registry vuoti, poi ripristino."""
    from kairos.core import registries

    saved = registries._capture_state()
    registries._reset_all()
    yield registries
    monkeypatch.undo()
    registries._restore_state(saved)


@pytest.fixture(autouse=True)
def _ciclo_senza_prima_stesura(monkeypatch):
    """Il caso parte dal lavoro dell'esecutore, non dalla prima stesura."""
    monkeypatch.setattr(config, "DEDALO_PRIMA_STESURA", False, raising=False)
    monkeypatch.setattr(config, "DEDALO_FRESCO_PRIMA", False, raising=False)


def _con_analisi(esecutore):
    """Il Demiurgo in due passi; l'analisi la risponde il finto qui."""
    from kairos.core.router_engine import _ANALISI_DEMIURGO

    def avvolto(system: str, istruzione: str, nome: str) -> str:
        if nome == "C:demiurgo" and system.startswith(_ANALISI_DEMIURGO[:40]):
            return "KIND: code fix\nCONTEXT: none\nUSER: none"
        return esecutore(system, istruzione, nome)

    return avvolto


def _registra_dedalo(clean_registries) -> None:
    from kairos.core import registries
    from kairos.core.schemas import Capability, DaimonSpec, Result

    registries.register_daimon(DaimonSpec(
        name="dedalo",
        nickname="Dedalo",
        description="Scrive codice e file.",
        match_patterns=(r"codice",),
        tools=("execute_task", "run_command", "deliver_file"),
        system_prompt="CAPPELLO-DEDALO",
        handle=lambda task, _ctx: Result(task.id, "ok", "fatto"),
        strumenti_che_scrivono=("scrivi_file",),
        capabilities=(
            Capability("execute_task", "Scrive file.", {"nome": "str"}),
            Capability("run_command", "Esegue comandi.", {"nome": "str", "comando": "str"}),
            Capability("deliver_file", "Consegna file.", {"percorso": "str"}),
        ),
    ))
    registries.register_daimon(DaimonSpec(
        name="demiurgo",
        nickname="il Demiurgo",
        description="Giudica il lavoro tecnico.",
        match_patterns=(),
        tools=(),
        system_prompt="CAPPELLO-DEMIURGO",
        handle=lambda task, _ctx: Result(task.id, "ok", "fatto"),
    ))


def _verdetto_rifiuto(motivo: str, segnale: str, compito: str) -> str:
    return (
        f"OUTCOME: NOT DONE\n"
        f"SIGNAL: {segnale}\n"
        f"HYPOTHESIS: {motivo}\n"
        f"DEDALO_TASK: {compito}"
    )


def _lancia(esecutore, richiesta: str) -> str:
    return esegui_turno(
        guscio_a="A", contesto="B", coda_volatile="ORA",
        richiesta=richiesta, prompt_empatico="D", sovracontesto="",
        cappello_c="C", cappello_d="D", esecutore=_con_analisi(esecutore),
        daimon_disponibili={"dedalo": "CAPPELLO-DEDALO", "demiurgo": "CAPPELLO-DEMIURGO"},
        daimon_eredita_ab=True,
    )


def test_dopo_correzione_verde_d_vede_ultimo_giro(monkeypatch, clean_registries) -> None:
    """Rosso, rifiuto, poi verde: D e' chiamata e vede il valore stampato."""
    from kairos.core import guardia_uscita

    _registra_dedalo(clean_registries)
    monkeypatch.setattr(config, "DEMIURGO_CORREGGE_DEDALO", True, raising=False)
    monkeypatch.setattr(config, "DEMIURGO_SCRIVE_PROMPT", False, raising=False)
    fasi: list[str] = []
    materiale_d = ""

    def esecutore(system: str, _istruzione: str, nome: str) -> str:
        nonlocal materiale_d
        fasi.append(nome)
        if nome == "orientamento":
            return "HANDOFF dedalo: correggi il programma"
        if nome == "C:dedalo" and fasi.count("C:dedalo") == 1:
            guardia_uscita.registra_stato_lavoro("dedalo", "app.py", True)
            guardia_uscita.registra_run(
                "dedalo", "",
                [{
                    "nome": "pytest",
                    "risultato": "exit_code=1\nFAILED test_app.py::test_valore\nassert 1 == 2",
                    "exit_code": 1,
                }],
            )
            return "SUMMARY: app.py modificato ma test rosso"
        if nome == "C:demiurgo":
            return _verdetto_rifiuto(
                MOTIVO_VALORE,
                "pytest ha restituito exit_code=1 su test_app.py::test_valore.",
                "Correggi app.py e rilancia pytest, poi stampa il valore.",
            )
        if nome == "C:dedalo":
            guardia_uscita.registra_stato_lavoro("dedalo", "app.py", True)
            guardia_uscita.registra_run(
                "dedalo", VALORE_ULTIMO_GIRO,
                [
                    {"nome": "pytest", "risultato": "exit_code=0\n1 passed", "exit_code": 0},
                    {
                        "nome": "esegui_comando",
                        "risultato": VALORE_ULTIMO_GIRO,
                        "exit_code": 0,
                    },
                ],
            )
            return "SUMMARY: " + VALORE_ULTIMO_GIRO
        if nome == "D":
            materiale_d = system
            return VALORE_ULTIMO_GIRO
        raise AssertionError(nome)

    risposta = _lancia(esecutore, "Correggi il programma in app.py.")

    assert "D" in fasi
    assert VALORE_ULTIMO_GIRO in materiale_d
    assert VALORE_ULTIMO_GIRO in risposta
    assert not risposta.startswith("OUTCOME: NOT DONE")
    assert MOTIVO_VALORE not in risposta
    assert MOTIVO_NESSUNA_ESECUZIONE not in risposta
    assert NON_CONFERMATO in risposta


@pytest.mark.parametrize("ultimo_giro", ["rosso", "senza_strumenti"])
def test_controllo_budget_ultimo_giro_ancora_fallito_resta_not_done(
    monkeypatch, clean_registries, ultimo_giro,
) -> None:
    """Budget finito sull'ultimo giro ancora fallito: NOT DONE del motore, D assente."""
    from kairos.core import guardia_uscita

    _registra_dedalo(clean_registries)
    monkeypatch.setattr(config, "DEMIURGO_CORREGGE_DEDALO", True, raising=False)
    monkeypatch.setattr(config, "DEMIURGO_SCRIVE_PROMPT", False, raising=False)
    fasi: list[str] = []
    motivo = MOTIVO_VALORE if ultimo_giro == "rosso" else MOTIVO_NESSUNA_ESECUZIONE

    def esecutore(_system: str, _istruzione: str, nome: str) -> str:
        fasi.append(nome)
        if len(fasi) > 20:
            raise AssertionError("ciclo senza stop: " + str(fasi))
        if nome == "orientamento":
            return "HANDOFF dedalo: correggi il programma"
        if nome == "C:dedalo":
            if ultimo_giro == "rosso":
                guardia_uscita.registra_stato_lavoro("dedalo", "app.py", True)
                guardia_uscita.registra_run(
                    "dedalo", "",
                    [{
                        "nome": "pytest",
                        "risultato": "exit_code=1\nFAILED test_app.py::test_valore",
                        "exit_code": 1,
                    }],
                )
                return "SUMMARY: test ancora rosso"
            guardia_uscita.registra_run("dedalo", "verifica solo dichiarata", [])
            return "SUMMARY: verifica solo dichiarata"
        if nome == "C:demiurgo":
            segnale = (
                "pytest ha restituito exit_code=1."
                if ultimo_giro == "rosso"
                else "tools in last run: NONE"
            )
            return _verdetto_rifiuto(motivo, segnale, "Rifai il controllo e correggi.")
        if nome == "D":
            return "D non doveva partire."
        raise AssertionError(nome)

    risposta = _lancia(esecutore, "Correggi il programma in app.py.")

    assert "D" not in fasi
    assert risposta.startswith("OUTCOME: NOT DONE")
    assert motivo in risposta
