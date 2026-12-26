"""Catalogo e filtro dei messaggi fissi verso l'utente.

L'inglese e' la lingua madre (``config/interfaccia/en.yaml``, sezione ``messages.*``).
Ogni testo destinato alla persona passa da ``__()``: se esiste la traduzione nella
lingua dell'utente (file distribuito o locale in ``DATA_DIR/interfaccia/``) esce
tradotto, altrimenti resta inglese. Le traduzioni di ``messages.*`` le scrive il
modello in un file locale, non nel repository.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from kairos import config


def _leggi(percorso: Path) -> dict[str, str]:
    """Appiattisce un YAML a chiavi puntate → stringhe."""
    try:
        contenuto = yaml.safe_load(percorso.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    risultato: dict[str, str] = {}

    def visita(nodo: object, prefisso: str = "") -> None:
        if isinstance(nodo, dict):
            for chiave, valore in nodo.items():
                if isinstance(chiave, str):
                    visita(valore, f"{prefisso}.{chiave}" if prefisso else chiave)
        elif isinstance(nodo, str) and prefisso:
            risultato[prefisso] = nodo

    visita(contenuto)
    return risultato


def testi(lingua: str) -> dict[str, str]:
    """Unisce inglese, traduzione distribuita e traduzione locale, in quest'ordine."""
    risultato = _leggi(Path(__file__).resolve().parents[1] / "resources" / "interfaccia" / "en.yaml")
    risultato.update(_leggi(config.CONFIG_DIR / "interfaccia" / "en.yaml"))
    if not isinstance(lingua, str) or not re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", lingua):
        return risultato
    if lingua != "en":
        risultato.update(_leggi(Path(__file__).resolve().parents[1] / "resources" / "interfaccia" / f"{lingua}.yaml"))
        risultato.update(_leggi(config.CONFIG_DIR / "interfaccia" / f"{lingua}.yaml"))
    risultato.update(_leggi(config.DATA_DIR / "interfaccia" / f"{lingua}.yaml"))
    return risultato


class _Segnaposto(dict):
    def __missing__(self, nome: str) -> str:
        return "{" + nome + "}"


def t(chiave: str, lingua: str, **valori: object) -> str:
    """Restituisce il testo interpolato nella lingua richiesta.

    I testi locali li scrive anche l'utente: un segnaposto sconosciuto resta com'e' e una graffa spaiata
    lascia il testo senza interpolazione, invece di un errore 500.
    """
    testo = testi(lingua).get(chiave, chiave)
    try:
        return testo.format_map(_Segnaposto(valori))
    except (ValueError, IndexError):
        return testo


def __(chiave: str, lingua: str | None = None, **valori: object) -> str:
    """Filtro unico dei messaggi fissi verso l'utente (come ``__()`` di Laravel).

    Accetta ``messages.foo`` o ``foo`` (prefisso aggiunto). Lingua assente → quella
    dell'installazione. Traduzione assente → inglese del catalogo.
    """
    if lingua is None:
        lingua = config.lingua_predefinita()
    if not chiave.startswith("messages."):
        chiave = f"messages.{chiave}"
    return t(chiave, lingua, **valori)
