"""Fixes from the independent review of engine lot D (23/12)."""
from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

SECRET = "Error code: 401 Incorrect API key provided: sk-ZZZZ at 10.77.0.9:8088"


# --- 1: provider text never reaches the client --------------------------------------------------

def test_daimon_run_error_status_raises_provider_error():
    from kairos.core import daimon, llm

    agent = SimpleNamespace(model=SimpleNamespace(), tools=[],
                            run=lambda *_a, **_k: SimpleNamespace(status="error", content=SECRET,
                                                                  model_provider_data={}))
    with pytest.raises(llm.ProviderError):
        daimon.run_daimon_agent(agent, "hi", name="C:test")


@pytest.mark.parametrize("make", [
    lambda: __import__("kairos.core.llm", fromlist=["x"]).ProviderError(SECRET),
    lambda: _chained(httpx.ConnectError(SECRET), explicit=True),
    lambda: _chained(httpx.ConnectError(SECRET), explicit=False),
])
def test_engine_failure_hides_upstream_text(make):
    from kairos.extensions.channels.openai_api import EngineFailure

    assert str(EngineFailure(make(), [])) == "Upstream model error"


def test_engine_failure_keeps_engine_text():
    from kairos.extensions.channels.openai_api import EngineFailure

    assert str(EngineFailure(RuntimeError("engine said no"), [])) == "engine said no"


def _chained(cause: BaseException, *, explicit: bool) -> BaseException:
    try:
        try:
            raise cause
        except BaseException as exc:
            if explicit:
                raise RuntimeError(str(exc)) from exc
            raise RuntimeError(str(exc))
    except RuntimeError as wrapped:
        return wrapped


# --- 4: a verdict recorded after a clean signal is never skipped -------------------------------

def test_every_recorded_verdict_supersedes_the_snapshot():
    from kairos.core import guardia_uscita
    from kairos.core.router_engine import _ricorda_verdetto
    from kairos.extensions.observability import dedalo_esecuzioni

    guardia_uscita._correnti.set(guardia_uscita._Fatti())
    _ricorda_verdetto("NON FATTO", "same reason")
    snapshot = dedalo_esecuzioni.verdetto_corrente()
    _ricorda_verdetto("NON FATTO", "same reason")
    assert dedalo_esecuzioni.verdetto_corrente() is not snapshot


def test_not_done_after_a_clean_signal_reaches_the_delivery(monkeypatch):
    """Rejection, clean round without judgment, then a fresh NOT DONE: D carries OUTCOME: NOT DONE."""
    from kairos import config
    from kairos.core import guardia_uscita, registries
    from kairos.core.router_engine import _ricorda_verdetto
    import test_d3_cieco_unit as d3

    monkeypatch.setattr(config, "DEDALO_PRIMA_STESURA", False, raising=False)
    monkeypatch.setattr(config, "DEDALO_FRESCO_PRIMA", False, raising=False)
    monkeypatch.setattr(config, "DEMIURGO_CORREGGE_DEDALO", True, raising=False)
    monkeypatch.setattr(config, "DEMIURGO_SCRIVE_PROMPT", False, raising=False)
    saved = registries._capture_state()
    registries._reset_all()
    try:
        d3._registra_dedalo(None)
        # Stands for any engine gate that records NOT DONE after the clean round (cap, review, gate).
        registries.register_hook("before_delivery", lambda *_a: _ricorda_verdetto("NON FATTO", "LATE-GATE"))
        fasi: list[str] = []

        def esecutore(_system: str, _istruzione: str, nome: str) -> str:
            fasi.append(nome)
            if nome == "orientamento":
                return "HANDOFF dedalo: correggi il programma"
            if nome == "C:dedalo" and fasi.count("C:dedalo") == 1:
                guardia_uscita.registra_stato_lavoro("dedalo", "app.py", True)
                guardia_uscita.registra_run("dedalo", "", [
                    {"nome": "pytest", "risultato": "exit_code=1\nFAILED t", "exit_code": 1}])
                return "SUMMARY: red"
            if nome == "C:demiurgo":
                return d3._verdetto_rifiuto("wrong value", "pytest exit_code=1.", "Fix app.py.")
            if nome == "C:dedalo":
                guardia_uscita.registra_stato_lavoro("dedalo", "app.py", True)
                guardia_uscita.registra_run("dedalo", "ok", [
                    {"nome": "pytest", "risultato": "exit_code=0\n1 passed", "exit_code": 0}])
                return "SUMMARY: green"
            if nome == "D":
                return "All done."
            raise AssertionError(nome)

        risposta = d3._lancia(esecutore, "Correggi il programma in app.py.")
    finally:
        registries._restore_state(saved)

    assert risposta.startswith("OUTCOME: NOT DONE"), risposta
    assert "LATE-GATE" in risposta


# --- 5: patternProperties value types are still validated -------------------------------------

_PATTERN_SCHEMA = {"type": "object", "properties": {"name": {"type": "string"}},
                   "patternProperties": {"^x": {"type": "integer"}, "(a+)+$": {"type": "integer"}},
                   "additionalProperties": False}


def test_pattern_properties_values_keep_their_types():
    from kairos.core.client_tools import ClientValidator

    validator = ClientValidator(_PATTERN_SCHEMA)
    assert validator.is_valid({"name": "a", "xa": 1})
    assert not validator.is_valid({"xa": "notint"})
    assert not validator.is_valid({"name": 3})


@pytest.mark.parametrize("extra, valid", [({}, True), ({"additionalProperties": True}, True),
                                          ({"additionalProperties": {"type": "integer"}}, True),
                                          ({"additionalProperties": {"type": "string"}}, False),
                                          ({"additionalProperties": False}, False)])
def test_pattern_properties_keep_additional_properties_meaning(extra, valid):
    """A key outside `properties` and outside the pattern schemas follows additionalProperties."""
    from kairos.core.client_tools import ClientValidator

    schema = {"type": "object", "properties": {"a": {"type": "string"}},
              "patternProperties": {"^x-": {"type": "string"}}, **extra}
    assert ClientValidator(schema).is_valid({"a": "q", "count": 5}) is valid


def test_pattern_properties_regex_never_runs():
    import time

    from kairos.core.client_tools import ClientValidator

    started = time.monotonic()
    assert ClientValidator(_PATTERN_SCHEMA).is_valid({"a" * 40 + "!": 1})
    assert time.monotonic() - started < 1
