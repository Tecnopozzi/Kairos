"""Avvisi brevi per la chat, solo in memoria e mai nel materiale del modello.

I chiamanti passano descrizioni dell'attività, mai prompt, risultati o dati
personali. Le code concluse scadono dopo 60 secondi; la pulizia è pigra.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class _Coda:
    voci: deque = field(default_factory=lambda: deque(maxlen=50))
    scadenza: float | None = None


_code: dict[str, _Coda] = {}
_lock = threading.Lock()


def _pulisci(ora: float) -> None:
    """Chiamare sotto lock: libera anche gli scope che nessuno legge più."""
    for scope in list(_code):
        scadenza = _code[scope].scadenza
        if scadenza is not None and ora >= scadenza:
            del _code[scope]


def segnala(scope: str, testo: str) -> None:
    """Accoda al massimo 120 caratteri; un avviso non interrompe mai il lavoro."""
    try:
        if not isinstance(scope, str) or not scope or not isinstance(testo, str):
            return
        if not _lock.acquire(timeout=0.05):
            return
        try:
            ora = time.time()
            coda = _code.setdefault(scope, _Coda())
            ts = max(ora, math.nextafter(coda.voci[-1]["ts"], math.inf)) if coda.voci else ora
            coda.voci.append({"ts": ts, "testo": testo[:120]})
        finally:
            _lock.release()
    except Exception:
        pass


def ultimi(scope: str, dal_ts: float = 0.0) -> list[dict]:
    """Restituisce copie delle voci successive al cursore, in ordine."""
    with _lock:
        coda = _code.get(scope)
        if coda and coda.scadenza is not None and time.time() >= coda.scadenza:
            return []
        return [dict(v) for v in coda.voci if v["ts"] > dal_ts] if coda else []


def inizia(scope: str) -> None:
    """Apre un turno con una coda vuota, senza scadenza durante il lavoro."""
    with _lock:
        _pulisci(time.time())
        _code[scope] = _Coda()


def finisci(scope: str) -> None:
    """Lascia gli avvisi leggibili per altri 60 secondi."""
    with _lock:
        ora = time.time()
        _pulisci(ora)
        if scope in _code:
            _code[scope].scadenza = ora + 60.0


def segnala_corrente(testo: str) -> None:
    """Avvisa lo scope del turno attivo; fuori dal turno non conserva nulla."""
    try:
        from kairos.core import gusci

        ctx = gusci.CTX_TURNO.get()
        if ctx is not None:
            segnala(ctx.extra.get("session_key") or ctx.memory_scope, testo)
    except Exception:
        pass
