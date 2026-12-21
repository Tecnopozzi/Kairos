"""
annullo — esclusione opzionale per scope e fermo morbido
============================================================
Due cose piccole e generiche, nessun nome di canale o di capability:

- **lock opzionale per scope**: solo i turni esclusivi aspettano, entro un tetto configurabile;
  alla scadenza proseguono comunque, segnalando la sovrapposizione nel log;
- **fermo morbido**: `ferma(scope)` alza un evento; il motore lo guarda dove gia' decide se
  continuare (inizio fase, chiamata a strumento di un daimon) e solleva `TurnoAnnullato`.
  La chiamata al modello in volo non si interrompe (nessuno streaming): si ferma alla successiva.

⚠️ Il core e' sync: l'evento vive in una `ContextVar` del thread del turno, non serve altro.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Iterator
from contextvars import ContextVar

from kairos import config

logger = logging.getLogger(__name__)

_corrente: ContextVar[threading.Event | None] = ContextVar("kairos_annullo", default=None)
_guardia = threading.Lock()
# ponytail: un lock per scope che non si toglie mai (gli scope sono pochi); se diventassero
# migliaia, contarli e rimuoverli quando non c'e' nessuno in attesa.
_lock_scope: dict[str, threading.Lock] = {}
_eventi: dict[str, set[threading.Event]] = {}


class TurnoAnnullato(Exception):
    """Il turno e' stato fermato dall'utente: non si ritenta e non si chiude come un turno finito."""


@contextlib.contextmanager
def turno(scope: str, *, esclusivo: bool = False) -> Iterator[threading.Event]:
    """Registra il fermo; i turni esclusivi attendono lo scope entro il tetto configurato."""
    lock = None
    acquisito = False
    if esclusivo:
        with _guardia:
            lock = _lock_scope.setdefault(scope, threading.Lock())
        acquisito = lock.acquire(timeout=config.TURNO_ATTESA_LOCK_S)
        if not acquisito:
            logger.warning(
                "Scope %s: attesa lock oltre %.1f s, il turno prosegue senza esclusione",
                scope, config.TURNO_ATTESA_LOCK_S,
            )
    evento = threading.Event()
    with _guardia:
        _eventi.setdefault(scope, set()).add(evento)
    segno = _corrente.set(evento)
    try:
        yield evento
    finally:
        _corrente.reset(segno)
        with _guardia:
            _eventi[scope].remove(evento)
            if not _eventi[scope]:
                del _eventi[scope]
        if acquisito:
            lock.release()


def ferma(scope: str) -> bool:
    """Chiede di fermare i turni in corso sullo scope. False se non ce ne sono."""
    with _guardia:
        eventi = _eventi.get(scope)
        if not eventi:
            return False
        for evento in eventi:
            evento.set()
        return True


def annullato() -> bool:
    evento = _corrente.get()
    return evento is not None and evento.is_set()


def controlla() -> None:
    """Punto di fermata: solleva se il turno in corso e' stato fermato."""
    if annullato():
        raise TurnoAnnullato()
