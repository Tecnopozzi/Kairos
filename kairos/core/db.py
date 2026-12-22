"""
DB — SQLite unificato di Kairos
=================================================================
Un solo file DB (config.DB_PATH). Ogni modulo che ha bisogno di tabelle
registra il proprio blocco DDL con register_ddl(); init_db() li applica
tutti (CREATE TABLE IF NOT EXISTS → auto-migrate idempotente).

Pattern ereditato da Meccan-IA: DDL per modulo, schema creato a startup.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from kairos import config

logger = logging.getLogger("kairos.db")

_DDL_BLOCKS: list[str] = []
_lock = threading.Lock()


def register_ddl(ddl: str) -> None:
    """Registra un blocco DDL (uno o più CREATE TABLE/INDEX IF NOT EXISTS).

    Va chiamato a import-time dai moduli che possiedono tabelle, così che
    init_db() crei tutto lo schema in un colpo.
    """
    _DDL_BLOCKS.append(ddl)


def ddl_checkpoint() -> int:
    """Posizione ripristinabile prima dell'import runtime di un'estensione."""
    return len(_DDL_BLOCKS)


def rollback_ddl(checkpoint: int) -> None:
    """Dimentica i DDL registrati dopo un import runtime fallito."""
    del _DDL_BLOCKS[checkpoint:]


_custode_lock = threading.Lock()
_custodi: dict[str, sqlite3.Connection] = {}


def _tieni_vivo_il_wal(path: Path) -> None:
    """Una connessione aperta per tutta la vita del processo, su quel file.

    ⛔ SQLite cancella `-shm` quando si chiude l'ULTIMA connessione al file.
    Se in quell'istante un'altra connessione sta aprendo o scrivendo, la
    corsa fra chi cancella e chi rimappa da' `disk I/O error` — confermato
    con un repro CPU-only (thread che scrive + thread che clona senza
    chiudere, come faceva un banco di prova). Una
    connessione sempre viva fa si' che l'ultima non si chiuda mai.

    ⚠️ `sqlite3.connect()` da solo NON basta: SQLite mappa `-wal`/`-shm` solo
    al primo accesso REALE a una tabella, non all'apertura della connessione.
    Confermato con un repro isolato il 19/09: un custode che si limitava a
    `connect()` (anche con un `SELECT 1`, che e' solo un'espressione costante
    e non tocca il file) lasciava cancellare `-shm` non appena l'ultima ALTRA
    connessione si chiudeva — la guardia c'era ma non proteggeva niente. Una
    query reale (qui su `sqlite_master`, sempre presente) costringe SQLite ad
    attaccarsi davvero al WAL.
    """
    chiave = str(path)
    if chiave in _custodi:
        return
    with _custode_lock:
        if chiave not in _custodi:
            conn = sqlite3.connect(chiave, check_same_thread=False)
            conn.execute("SELECT count(*) FROM sqlite_master")
            _custodi[chiave] = conn


_agno_db_lock = threading.Lock()
_agno_db_instance: Any = None
_agno_db_file: list[str] = [""]


def agno_sqlite_db(db_path: str | None = None) -> Any:
    """L'unico `agno.db.sqlite.SqliteDb` (un solo engine/pool) su config.DB_PATH.

    ⛔ `kairos_agent.py` e `learning.py` costruivano ciascuno il proprio
    `SqliteDb` sullo stesso file: due pool di connessioni SQLAlchemy
    scoordinati, più le connessioni sqlite3 dirette di `connect()` sopra.
    Al momento di un `chiedi_all_admin` (pausa + ripresa) scrivevano insieme e
    una delle scritture falliva — tre teatrini morti il 19/09 a caccia di un
    `disk I/O error` mai confermato nel testo del log (vedi commit che ha
    aggiunto il messaggio vero a questi errori). Condividere il solo engine
    non basta: istanze distinte ricostruiscono le proprie `Table`. Condividendo
    `SqliteDb`, anche engine, pool e registry delle tabelle restano unici.
    """
    global _agno_db_instance
    atteso = str(db_path or config.DB_PATH)
    if _agno_db_instance is None:
        with _agno_db_lock:
            if _agno_db_instance is None:
                from agno.db.sqlite import SqliteDb

                _agno_db_instance = SqliteDb(db_file=atteso)
                _agno_db_file[0] = atteso
    # ⚠️ Chi chiede un file DIVERSO da quello gia' aperto sta per creare il
    # secondo pool che abbiamo appena finito di togliere: meglio saperlo subito
    # che inseguire un `disk I/O error` per tre giorni.
    if _agno_db_file[0] != atteso:
        logger.warning("Agno db already open on %s: ignoring %s",
                       _agno_db_file[0], atteso)
    return _agno_db_instance


def guarda_chi_cancella_lo_shm(path: Path | str, ogni: float = 0.5) -> None:
    """Sorveglia `-shm` e, quando sparisce, stampa gli stack di TUTTI i thread.

    ⛔ Non ripara niente: serve a smettere di indovinare. Dal 17/09 il
    `disk I/O error` e' tornato dopo QUATTRO riparazioni diverse — il pragma
    per connessione, l'engine Agno condiviso, il custode del WAL, il terzo pool
    in `dialogo_l1` — e ogni volta la firma era la stessa: `-shm=no` mentre il
    file e il `-wal` ci sono. In WAL quell'indice sparisce quando si chiude
    l'ULTIMA connessione: qui si guarda **chi** stava facendo cosa in
    quell'istante, invece di dedurlo.

    Si accende con `KAIROS_SPIA_SHM=1`: spenta non costa niente.
    """
    import faulthandler
    import sys
    import threading
    import time

    shm = Path(str(path) + "-shm")

    def _occhio() -> None:
        c_era = shm.exists()
        while True:
            time.sleep(ogni)
            adesso = shm.exists()
            if c_era and not adesso:
                logger.error("WARNING: -shm VANISHED on %s — stacks of all threads:", path)
                faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
            c_era = adesso

    threading.Thread(target=_occhio, name="spia-shm", daemon=True).start()
    logger.info("WARNING -shm present on %s", path)


def _diagnosi(path: Path | str) -> str:
    """Cosa c'era intorno al database nel momento in cui ha smesso di aprirsi.

    ⛔ Non ripara niente: serve a non ricominciare da capo la prossima volta.
    Il 19/09 tre teatrini sono morti con `disk I/O error` e abbiamo speso ore a
    guardare un disco che aveva 40 GB liberi. Un errore che non dice dove
    guardare costa piu' del guasto.
    """
    import os
    import shutil

    p = Path(path)
    pezzi = [f"esiste={p.is_file()}"]
    try:
        if p.is_file():
            pezzi.append(f"byte={p.stat().st_size}")
        for suffisso in ("-wal", "-shm"):
            fratello = Path(str(p) + suffisso)
            pezzi.append(f"{suffisso}={'si' if fratello.exists() else 'no'}")
        pezzi.append(f"cartella_scrivibile={os.access(p.parent, os.W_OK)}")
        libero = shutil.disk_usage(p.parent if p.parent.exists() else Path.cwd()).free
        pezzi.append(f"liberi_MB={libero // 1_000_000}")
        # Windows non ha /proc: il conteggio degli handle richiederebbe psutil.
        fd = Path("/proc/self/fd")
        pezzi.append(f"fd_aperti={len(os.listdir(fd)) if fd.is_dir() else 'n/d'}")
    except Exception as exc:                     # la diagnosi non deve mai rompere
        pezzi.append(f"diagnosi_incompleta={type(exc).__name__}")
    return " ".join(pezzi)


@contextmanager
def connect(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Connessione SQLite con row_factory a dict-like e foreign keys on.

    ⛔ Qui NON si tocca `journal_mode`. E' una proprieta' del FILE, non della
    connessione: si scrive una volta (`init_db`) e resta. Rifarlo a ogni
    `connect()` non serve a niente e, quando un'altra connessione tiene il
    database, **fallisce** — e SQLite non lo chiama «occupato», lo chiama
    `disk I/O error`.

    ⚠️ Toglierlo da qui e' comunque giusto, ma **non e' la cura** del guasto
    che stiamo inseguendo: provato il 19/09, su un file gia' in WAL il PRAGMA
    ripetuto NON fallisce nemmeno con un'altra connessione che tiene il lock
    (fallisce solo se si CAMBIA modalita'). Il guasto vero — tre teatrini morti
    con `disk I/O error` dopo un `chiedi_all_admin` — resta senza spiegazione, ed
    e' per questo che qui sotto c'e' una diagnosi invece di una pezza.
    """
    path = db_path or config.DB_PATH
    try:
        conn = sqlite3.connect(path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")   # questa si', e' per connessione
    except sqlite3.Error as exc:
        # ⛔ Il 19/09 questa riga non citava MAI il messaggio vero dell'eccezione
        # (`disk I/O error` vs `database is locked` sono errori diversi con
        # cause diverse): tre teatrini morti e zero indizi su QUALE fosse.
        # Il thread conta perche' il sospetto e' un Future del SHARED_POOL mai
        # atteso: l'eccezione si perde li', e questa e' l'unica riga che resta.
        logger.error("DB cannot be opened [%s] (%s): %s — %s",
                      threading.current_thread().name, exc, path, _diagnosi(path))
        raise
    try:
        yield conn
        conn.commit()
    except sqlite3.Error as exc:
        logger.error("DB error while in use [%s] (%s): %s — %s",
                      threading.current_thread().name, exc, path, _diagnosi(path))
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    """Applica tutti i blocchi DDL registrati. Idempotente."""
    with _lock, connect(db_path) as conn:
        # Il WAL si imposta QUI, una volta sola: resta scritto nel file e vale
        # per tutte le connessioni che verranno, anche quelle di Agno.
        conn.execute("PRAGMA journal_mode = WAL")
        for ddl in _DDL_BLOCKS:
            conn.executescript(ddl)
    path = Path(db_path) if db_path else config.DB_PATH
    _tieni_vivo_il_wal(path)
    if os.environ.get("KAIROS_SPIA_SHM", "").strip() in {"1", "si", "true", "True"}:
        guarda_chi_cancella_lo_shm(path)
    logger.info("DB initialised: %s (%d DDL blocks)", path, len(_DDL_BLOCKS))
