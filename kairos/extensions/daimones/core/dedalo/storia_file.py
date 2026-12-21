"""Fresh Dedalo's history in a file (prototype, switch KAIROS_DEDALO_STORIA_FILE, off by default).

The same model run bare (one linear history) solves tasks Kairos fails. A fresh
Dedalo starts from the Demiurgo's prompt and loses its previous actions, the full tool results and the
verdicts. With the switch on, everything is appended to one file inside the project, excluded from the
delivery like the probes (.git/info/exclude); the prompt keeps only the instructions, the request and one
line naming the file; the first tool call of every later fresh Dedalo is answered with the file (in code).
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from kairos import config

logger = logging.getLogger("kairos.daimon.dedalo.storia")

NOME_FILE = ".kairos_dedalo_history.md"
_CHIAVE_TURNO = "dedalo_storia_file"
_CHIAVE_EVENTI = "dedalo_storia_eventi"


def attivo() -> bool:
    return bool(getattr(config, "DEDALO_STORIA_FILE", False))


def _progetto() -> Path | None:
    """The project Dedalo works on: the fixed destination, else the only project touched in the turn."""
    from kairos.core import guardia_uscita

    from . import dedalo

    try:
        destinazione = dedalo._destinazione_canonica()
    except ValueError:
        destinazione = None
    if destinazione is not None:
        return destinazione if destinazione.is_dir() else None
    progetti = [Path(p) for p in guardia_uscita.stato_estensioni().get("progetti_inizio_turno", {})]
    return progetti[0] if len(progetti) == 1 and progetti[0].is_dir() else None


def percorso() -> Path | None:
    """The history file of the current turn; None when the switch is off or no project is known."""
    if not attivo():
        return None
    from kairos.core import guardia_uscita

    if guardia_uscita._correnti.get() is None:
        return None  # Outside a turn there is no history to keep.
    stato = guardia_uscita.stato_estensioni()
    if stato.get(_CHIAVE_TURNO):
        return Path(stato[_CHIAVE_TURNO])
    progetto = _progetto()
    if progetto is None:
        return None
    from . import dedalo

    dedalo._escludi_generati(progetto)
    file = progetto / NOME_FILE
    # A new turn starts a new history: the previous turn's file is not this task.
    file.write_text(f"# Dedalo history — {datetime.now():%Y-%m-%d %H:%M}\n", encoding="utf-8")
    stato[_CHIAVE_TURNO] = str(file)
    stato[_CHIAVE_EVENTI] = 0
    return file


def annota(titolo: str, testo: str, *, evento: bool = True) -> None:
    """Append one section, uncut. Never raises: the history must not break a run."""
    try:
        file = percorso()
        if file is None:
            return
        with open(file, "a", encoding="utf-8") as f:
            f.write(f"\n## {titolo}\n{testo.rstrip()}\n")
        if evento:
            from kairos.core import guardia_uscita

            stato = guardia_uscita.stato_estensioni()
            stato[_CHIAVE_EVENTI] = stato.get(_CHIAVE_EVENTI, 0) + 1
    except OSError:
        logger.warning("dedalo history: section not written", exc_info=True)


def annota_richiesta(richiesta: str) -> None:
    """The original request, verbatim, once per turn (it also stays in the prompt)."""
    from kairos.core import guardia_uscita

    stato = guardia_uscita.stato_estensioni()
    if not attivo() or stato.get("dedalo_storia_richiesta"):
        return
    annota("Original request (verbatim)", richiesta, evento=False)
    if stato.get(_CHIAVE_TURNO):
        stato["dedalo_storia_richiesta"] = True


def riga_prompt() -> str:
    """The one line the fresh Dedalo prompt carries instead of its lost history."""
    file = percorso()
    if file is None:
        return ""
    return (f"[history] Everything done so far in this task (your previous actions, full tool results, "
            f"verdicts) is in the file {file.name} at the project root: read it before acting.")


def da_leggere_prima() -> str:
    """The file content to serve as the first action of a fresh Dedalo; empty if nothing happened yet."""
    from kairos.core import guardia_uscita

    file = percorso()
    if file is None or not guardia_uscita.stato_estensioni().get(_CHIAVE_EVENTI):
        return ""
    try:
        return file.read_text(encoding="utf-8")
    except OSError:
        return ""
