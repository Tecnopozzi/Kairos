"""Precedenza fra processi: turni con lease e job rimandati persistenti.

SQLite locale vale anche su Windows: nessun flock o lock condiviso msvcrt.
Un processo morto smette di rinnovare il lease; non blocca Aion per sempre.
"""
from __future__ import annotations

import threading
import time
import uuid
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager

from kairos import config

_DDL = """
CREATE TABLE IF NOT EXISTS aion_turni (id TEXT PRIMARY KEY, scade REAL NOT NULL);
CREATE TABLE IF NOT EXISTS aion_precedenza (id INTEGER PRIMARY KEY, ultimo REAL NOT NULL);
CREATE TABLE IF NOT EXISTS aion_rimandati (nome TEXT PRIMARY KEY);
"""


class SfondoRimandato(BaseException):
    """Controllo di flusso: supera i ripieghi e i catch Exception dei job/Agno."""


@contextmanager
def _connessione() -> Iterator[sqlite3.Connection]:
    """Schema disponibile anche prima del bootstrap (turni e banchi isolati)."""
    # DB di coordinamento locale, separato dai dati dei job. Su Windows gli
    # handle si chiudono esplicitamente; nessun requisito di lock condivisi.
    with closing(sqlite3.connect(config.aion_stato_path(), timeout=0.5)) as conn:
        conn.executescript(_DDL)
        with conn:
            yield conn


def _rinnova(segno: str) -> None:
    with _connessione() as conn:
        conn.execute("DELETE FROM aion_turni WHERE scade < ?", (time.time(),))
        conn.execute("INSERT OR REPLACE INTO aion_turni VALUES (?, ?)",
                     (segno, time.time() + 30))
        conn.execute("INSERT OR REPLACE INTO aion_precedenza VALUES (1, ?)", (time.time(),))


@contextmanager
def turno_utente() -> Iterator[None]:
    """Segnala subito, rinnova ogni 5s e chiude anche su errore, per ogni turno."""
    segno = uuid.uuid4().hex
    fine = threading.Event()
    _rinnova(segno)
    def rinnova() -> None:
        while not fine.wait(5):
            _rinnova(segno)
    thread = threading.Thread(target=rinnova, name="aion-turno", daemon=True)
    thread.start()
    try:
        yield
    finally:
        fine.set()
        thread.join()
        with _connessione() as conn:
            conn.execute("DELETE FROM aion_turni WHERE id=?", (segno,))
            conn.execute("INSERT OR REPLACE INTO aion_precedenza VALUES (1, ?)", (time.time(),))


def utente_attivo(*, da: float | None = None) -> bool:
    """Turno vivo o pausa dopo l'ultimo turno (orologio comune ai processi)."""
    now = time.time()
    with _connessione() as conn:
        vivo = conn.execute("SELECT 1 FROM aion_turni WHERE scade > ?", (now,)).fetchone()
        ultimo = conn.execute("SELECT ultimo FROM aion_precedenza WHERE id=1").fetchone()
    return bool(vivo or (ultimo and (now - ultimo[0] < config.AION_PAUSA_UTENTE_S
                                    or (da is not None and ultimo[0] >= da))))


def controlla() -> None:
    """Non avviare o proseguire inferenze locali durante la precedenza utente."""
    if utente_attivo():
        raise SfondoRimandato()


def rimanda_job(nome: str) -> None:
    with _connessione() as conn:
        conn.execute("INSERT OR IGNORE INTO aion_rimandati VALUES (?)", (nome,))


def chiudi_job(nome: str) -> None:
    with _connessione() as conn:
        conn.execute("DELETE FROM aion_rimandati WHERE nome=?", (nome,))


def job_rimandati() -> set[str]:
    with _connessione() as conn:
        return {r[0] for r in conn.execute("SELECT nome FROM aion_rimandati")}
