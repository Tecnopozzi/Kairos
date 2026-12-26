"""Unit tests for the 24/12 router_engine fixes."""
from __future__ import annotations

import threading

import pytest

from kairos.core import annullo, router_engine as re_


def test_max_tokens_parameter_error_is_not_a_full_window():
    assert not re_._sforamento_contesto(ValueError("Invalid parameter: max_tokens must be <= 8192"))
    assert not re_._sforamento_contesto(ValueError("invalid value for max_tokens: 100000"))


def test_real_window_errors_still_detected():
    assert re_._sforamento_contesto(ValueError("This model's maximum context length is 8192 tokens"))
    assert re_._sforamento_contesto(ValueError("max_tokens + input exceeds the context window"))
    assert re_._sforamento_contesto(
        ValueError("request (17758 tokens) exceeds the available context size (16384 tokens)")
    )


def _ciclica(messaggio: str) -> Exception:
    a, b = ValueError(messaggio), RuntimeError("other")
    a.__cause__, b.__cause__ = b, a
    return a


def test_cyclic_chain_terminates():
    risultato: list[object] = []
    t = threading.Thread(
        target=lambda: risultato.extend(
            [re_._sforamento_contesto(_ciclica("boom")), re_._istruzione_nella_finestra("s", "x", _ciclica("boom"))]
        ),
        daemon=True,
    )
    t.start()
    t.join(5)
    assert risultato == [False, None]
    assert re_._sforamento_contesto(_ciclica("context_length_exceeded"))


@pytest.mark.parametrize(
    ("testo", "atteso"),
    [("you have 0,5 ore", 3), ("you have 1,5 hours", 8), ("1,000 seconds", 3), ("4,000 seconds", 8), ("2 ore", 8)],
)
def test_decimal_comma_duration(monkeypatch, testo, atteso):
    monkeypatch.setattr(re_.config, "METODO_E5", True, raising=False)
    assert re_._historical_dedalo_round_cap(testo) == atteso


def test_numero_durata():
    assert re_._numero_durata("0,5") == 0.5
    assert re_._numero_durata("1,000") == 1000
    assert re_._numero_durata("1,000.5") == 1000.5


def test_nega_cifre_true_when_denied_figure_is_recovered():
    assert re_._nega_cifre_del_ripesca(
        "I millesimi non compaiono nei dati recuperati.", "Millesimi dell'appartamento: 127"
    )


def test_nega_cifre_subject_in_another_sentence():
    assert re_._nega_cifre_del_ripesca("I millesimi? Non compaiono.", "Millesimi: 127")


def test_nega_cifre_false_when_requested_figure_is_really_missing():
    assert not re_._nega_cifre_del_ripesca(
        "Il numero di telefono dell'idraulico non compare nei dati.",
        "Preventivo della caldaia: 450 euro, 12 marzo 2026",
    )


def _fresco(monkeypatch, errore: BaseException, chiamate: list[str]):
    monkeypatch.setattr(re_.client_tools, "protected", lambda: True)
    monkeypatch.setattr(re_.config, "DEDALO_FRESCO_PRIMA", True, raising=False)
    monkeypatch.setattr(re_, "_uscita_di_errori", lambda r: True)

    def chiama() -> str:
        raise errore

    return re_._dedalo_fresco_prima(
        richiesta="error: x", originale="", chiama=chiama, scrivi=lambda r: True,
        verifica=lambda: True, ripristina=lambda: chiamate.append("ripristina"),
    )


@pytest.mark.parametrize("errore", [KeyboardInterrupt(), SystemExit(1), annullo.TurnoAnnullato("stop")])
def test_fresco_prima_lets_interrupts_pass(monkeypatch, errore):
    with pytest.raises(type(errore)):
        _fresco(monkeypatch, errore, [])


def test_fresco_prima_still_swallows_ordinary_errors(monkeypatch):
    chiamate: list[str] = []
    assert _fresco(monkeypatch, RuntimeError("x"), chiamate) is False
    assert chiamate == ["ripristina"]
