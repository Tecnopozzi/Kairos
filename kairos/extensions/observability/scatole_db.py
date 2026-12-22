"""Archivio SQLite deduplicato per le scatole nere e le tracce live."""

from __future__ import annotations

import atexit
import base64
import hashlib
import json
import logging
import queue
import sqlite3
import threading
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

logger = logging.getLogger("kairos.scatole_db")

SOGLIA_TESTO = 128
RIFERIMENTO = "\u0000r"
STRUMENTI = "\u0000t"

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
CREATE TABLE IF NOT EXISTS pezzo (
  id INTEGER PRIMARY KEY, impronta BLOB NOT NULL UNIQUE, byte INTEGER NOT NULL, z BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS testo (
  id INTEGER PRIMARY KEY, impronta BLOB NOT NULL UNIQUE, byte INTEGER NOT NULL,
  pezzi TEXT NOT NULL, guscio TEXT
);
CREATE TABLE IF NOT EXISTS corsa (
  id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, banco TEXT, test TEXT,
  sorgente TEXT NOT NULL UNIQUE, codice TEXT, ramo TEXT, gpu TEXT,
  inizio TEXT, fine TEXT, esito TEXT
);
CREATE TABLE IF NOT EXISTS registro_sorgente (
  percorso TEXT PRIMARY KEY, sha BLOB NOT NULL, byte INTEGER NOT NULL,
  righe INTEGER NOT NULL, chiamate INTEGER NOT NULL DEFAULT 0,
  esito TEXT NOT NULL, errore TEXT, corsa_id INTEGER REFERENCES corsa,
  importato TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS registro_sorgente_sha ON registro_sorgente(sha);
CREATE TABLE IF NOT EXISTS chiamata (
  id INTEGER PRIMARY KEY, corsa_id INTEGER NOT NULL REFERENCES corsa, n INTEGER NOT NULL,
  tipo TEXT, quando TEXT, turno TEXT, fase TEXT, ciclo_n INTEGER, segnalibro INTEGER,
  modello TEXT, ms REAL, cache_n INTEGER, prompt_n INTEGER, predicted_n INTEGER,
  prompt_ms REAL, predicted_ms REAL, finish TEXT, byte INTEGER, sha BLOB,
  scheletro BLOB, richiesta_raw BLOB, byte_exact INTEGER NOT NULL DEFAULT 0,
  UNIQUE(corsa_id, n)
);
CREATE INDEX IF NOT EXISTS chiamata_fase ON chiamata(fase, prompt_n);
CREATE TABLE IF NOT EXISTS dizionario (id INTEGER PRIMARY KEY, testo BLOB NOT NULL);
CREATE VIEW IF NOT EXISTS per_fase AS
  SELECT c.run_id, c.banco, c.test, c.id corsa_id, ch.fase,
    sum(ch.segnalibro = 0) chiamate, sum(ch.cache_n) cache_n,
    sum(ch.prompt_n) prompt_n, sum(ch.cache_n + ch.prompt_n) token_in,
    sum(ch.predicted_n) token_out, round(sum(ch.ms) / 1000.0, 1) secondi
  FROM corsa c JOIN chiamata ch ON ch.corsa_id = c.id
  GROUP BY c.id, ch.fase;
"""


def _json(valore: Any) -> str:
    """Serializza come le scatole JSONL storiche."""
    return json.dumps(valore, ensure_ascii=False, default=str)


def _paragrafi(dati: bytes) -> list[bytes]:
    """Divide sui separatori naturali, mantenendo ogni byte."""
    parti: list[bytes] = []
    inizio = 0
    while True:
        indice = dati.find(b"\n\n", inizio)
        if indice < 0:
            parti.append(dati[inizio:])
            return [parte for parte in parti if parte] or [b""]
        parti.append(dati[inizio:indice + 2])
        inizio = indice + 2


def _hash(dati: bytes) -> bytes:
    return hashlib.sha256(dati).digest()


def _riferimenti_testo(testo: str) -> list[str]:
    return [hashlib.sha256(parte).hexdigest() for parte in _paragrafi(testo.encode("utf-8"))]


class Archivio:
    """Accesso SQLite sincrono usato dallo scrittore e dalla CLI."""

    def __init__(self, percorso: str | Path, *, timeout: float = 0.5, sola_lettura: bool = False) -> None:
        self.percorso = Path(percorso)
        if sola_lettura:
            self.conn = sqlite3.connect(self.percorso.resolve().as_uri() + "?mode=ro", uri=True, timeout=timeout)
        else:
            self.percorso.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(self.percorso, timeout=timeout)
        self.conn.execute(f"PRAGMA busy_timeout = {max(1, int(timeout * 1000))}")
        if not sola_lettura:
            self.conn.executescript(SCHEMA)
        self._pezzi: dict[bytes, int] = {}
        self._testi: dict[bytes, int] = {}

    def chiudi(self) -> None:
        self.conn.close()

    def _pezzo(self, dati: bytes) -> int:
        impronta = _hash(dati)
        if impronta in self._pezzi:
            return self._pezzi[impronta]
        riga = self.conn.execute("SELECT id FROM pezzo WHERE impronta=?", (impronta,)).fetchone()
        if riga is None:
            cur = self.conn.execute(
                "INSERT INTO pezzo(impronta, byte, z) VALUES (?,?,?)",
                (impronta, len(dati), zlib.compress(dati, 6)),
            )
            identificativo = int(cur.lastrowid)
        else:
            identificativo = int(riga[0])
        self._pezzi[impronta] = identificativo
        return identificativo

    def _testo(self, testo: str, guscio: str | None = None) -> int:
        dati = testo.encode("utf-8")
        impronta = _hash(dati)
        if impronta in self._testi:
            return self._testi[impronta]
        riga = self.conn.execute("SELECT id FROM testo WHERE impronta=?", (impronta,)).fetchone()
        if riga is None:
            ids = ",".join(str(self._pezzo(parte)) for parte in _paragrafi(dati))
            cur = self.conn.execute(
                "INSERT INTO testo(impronta, byte, pezzi, guscio) VALUES (?,?,?,?)",
                (impronta, len(dati), ids, guscio),
            )
            identificativo = int(cur.lastrowid)
        else:
            identificativo = int(riga[0])
        self._testi[impronta] = identificativo
        return identificativo

    def _scheletro(self, valore: Any, chiave: str | None = None) -> Any:
        if chiave == "tools" and isinstance(valore, list) and valore:
            return {STRUMENTI: self._testo(_json(valore))}
        if isinstance(valore, str) and len(valore) >= SOGLIA_TESTO:
            return {RIFERIMENTO: self._testo(valore)}
        if isinstance(valore, dict):
            return {chiave: self._scheletro(elemento, chiave) for chiave, elemento in valore.items()}
        if isinstance(valore, list):
            return [self._scheletro(elemento) for elemento in valore]
        return valore

    def _testo_letto(self, identificativo: int) -> str:
        riga = self.conn.execute("SELECT pezzi FROM testo WHERE id=?", (identificativo,)).fetchone()
        if riga is None:
            raise KeyError(identificativo)
        ids = [int(parte) for parte in riga[0].split(",") if parte]
        dati = []
        for pezzo_id in ids:
            compresso = self.conn.execute("SELECT z FROM pezzo WHERE id=?", (pezzo_id,)).fetchone()
            if compresso is None:
                raise KeyError(pezzo_id)
            dati.append(zlib.decompress(compresso[0]))
        return b"".join(dati).decode("utf-8")

    def _rimonta(self, valore: Any) -> Any:
        if isinstance(valore, dict):
            if len(valore) == 1 and RIFERIMENTO in valore:
                return self._testo_letto(int(valore[RIFERIMENTO]))
            if len(valore) == 1 and STRUMENTI in valore:
                return json.loads(self._testo_letto(int(valore[STRUMENTI])))
            return {chiave: self._rimonta(elemento) for chiave, elemento in valore.items()}
        if isinstance(valore, list):
            return [self._rimonta(elemento) for elemento in valore]
        return valore

    def _comprimere_scheletro(self, scheletro: Any) -> bytes:
        dati = _json(scheletro).encode("utf-8")
        dizionario = self.conn.execute("SELECT testo FROM dizionario WHERE id=1").fetchone()
        if dizionario is None:
            dizionario = (dati[-32768:],)
            self.conn.execute("INSERT INTO dizionario(id, testo) VALUES (1,?)", dizionario)
        compressore = zlib.compressobj(9, zdict=dizionario[0])
        return compressore.compress(dati) + compressore.flush()

    def _decomprimere_scheletro(self, dati: bytes) -> Any:
        dizionario = self.conn.execute("SELECT testo FROM dizionario WHERE id=1").fetchone()
        if dizionario is None:
            raise ValueError("dizionario scheletro assente")
        decompressore = zlib.decompressobj(zdict=dizionario[0])
        return json.loads(decompressore.decompress(dati) + decompressore.flush())

    def _corsa(self, run_id: str, sorgente: str, banco: str = "", test: str = "") -> int:
        riga = self.conn.execute("SELECT id FROM corsa WHERE sorgente=?", (sorgente,)).fetchone()
        if riga is not None:
            return int(riga[0])
        cur = self.conn.execute(
            "INSERT INTO corsa(run_id,banco,test,sorgente,inizio) VALUES (?,?,?,?,?)",
            (run_id, banco, test, sorgente, datetime.now(timezone.utc).isoformat()),
        )
        return int(cur.lastrowid)

    def importa_righe(
        self, run_id: str, test: str, sorgente: str, righe: Iterable[dict[str, Any]], *, banco: str = "",
        riprendi: bool = False, commit: bool = True,
    ) -> int:
        """Importa righe una volta sola per sorgente e restituisce quante ne ha aggiunte."""
        if not riprendi and self.conn.execute("SELECT 1 FROM corsa WHERE sorgente=?", (sorgente,)).fetchone():
            return 0
        con_corsa = self._corsa(run_id, sorgente, banco, test)
        aggiunte = 0
        ultimo_n = int(self.conn.execute(
            "SELECT coalesce(max(n), 0) FROM chiamata WHERE corsa_id=?", (con_corsa,)
        ).fetchone()[0])
        for numero, riga in enumerate(righe, ultimo_n + 1):
            if self.conn.execute("SELECT 1 FROM chiamata WHERE corsa_id=? AND n=?", (con_corsa, numero)).fetchone():
                continue
            richiesta = riga.get("richiesta")
            risposta = riga.get("risposta")
            token = riga.get("token") or {}
            if isinstance(risposta, dict):
                timings = risposta.get("timings") or {}
                scelta = (risposta.get("choices") or [{}])[0]
            else:
                timings, scelta = {}, {}
            raw = None
            raw_b64 = riga.get("richiesta_raw_b64")
            if isinstance(raw_b64, str):
                try:
                    raw = base64.b64decode(raw_b64.encode("ascii"), validate=True)
                except ValueError:
                    raw = None
            scheletro = self._comprimere_scheletro(self._scheletro(riga))
            self.conn.execute(
                "INSERT INTO chiamata(corsa_id,n,tipo,quando,turno,fase,ciclo_n,segnalibro,modello,ms,"
                "cache_n,prompt_n,predicted_n,prompt_ms,predicted_ms,finish,byte,sha,scheletro,richiesta_raw,byte_exact) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    con_corsa, numero, riga.get("tipo", "scatola"), riga.get("quando"), str(riga.get("turno_id", "")),
                    riga.get("fase"), riga.get("ciclo_n"), int(bool(riga.get("segnalibro"))),
                    (richiesta or {}).get("model") if isinstance(richiesta, dict) else riga.get("modello"),
                    riga.get("ms"), timings.get("cache_n", token.get("cache_n", 0)),
                    timings.get("prompt_n", token.get("prompt_n", 0)), timings.get("predicted_n", token.get("predicted_n", 0)),
                    timings.get("prompt_ms"), timings.get("predicted_ms"),
                    scelta.get("finish_reason") if isinstance(scelta, dict) else None,
                    len(_json(riga).encode("utf-8")), _hash(_json(riga).encode("utf-8")), scheletro, raw, int(raw is not None),
                ),
            )
            aggiunte += 1
        if commit:
            self.conn.commit()
        return aggiunte

    def importa_file_storico(
        self, percorso: str | Path, *, run_id: str, banco: str = "", test: str = "", blocco: int = 500
    ) -> int:
        """Importa un file storico in streaming e registra anche i duplicati esatti."""
        path = Path(percorso).resolve()
        impronta = hashlib.sha256()
        byte = 0
        righe = 0
        non_valide = 0
        with path.open("rb") as file:
            for grezza in file:
                impronta.update(grezza)
                byte += len(grezza)
                if not grezza.strip():
                    continue
                try:
                    valore = json.loads(grezza)
                    if not isinstance(valore, dict):
                        raise ValueError("la riga JSON non è un oggetto")
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    non_valide += 1
                else:
                    righe += 1
        sha = impronta.digest()
        esistente = self.conn.execute(
            "SELECT sha,righe,chiamate,esito,corsa_id FROM registro_sorgente WHERE percorso=?", (str(path),)
        ).fetchone()
        if esistente is not None and esistente[0] == sha:
            return int(esistente[2])
        duplicato = self.conn.execute(
            "SELECT percorso,corsa_id FROM registro_sorgente WHERE sha=? AND esito LIKE 'importato%' ORDER BY percorso LIMIT 1",
            (sha,),
        ).fetchone()
        if duplicato is not None and esistente is None:
            motivo = f"duplicato di {duplicato[0]}"
            self.conn.execute(
                "INSERT INTO registro_sorgente(percorso,sha,byte,righe,chiamate,esito,errore,corsa_id,importato) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (str(path), sha, byte, righe, 0, motivo, None, duplicato[1], datetime.now(timezone.utc).isoformat()),
            )
            self.conn.commit()
            return int(self.conn.execute(
                "SELECT chiamate FROM registro_sorgente WHERE percorso=?", (str(path),)
            ).fetchone()[0])

        sorgente = str(path)
        gia_importate = int(esistente[1]) if esistente is not None and esistente[3].startswith("importato") else 0
        corsa_id = self._corsa(run_id, sorgente, banco, test)
        if esistente is None:
            self.conn.execute(
                "INSERT INTO registro_sorgente(percorso,sha,byte,righe,chiamate,esito,errore,corsa_id,importato) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (str(path), sha, byte, righe, 0, "in corso", None, corsa_id, datetime.now(timezone.utc).isoformat()),
            )
        else:
            self.conn.execute(
                "UPDATE registro_sorgente SET sha=?,byte=?,righe=?,chiamate=0,esito='in corso',errore=NULL,corsa_id=?,importato=? "
                "WHERE percorso=?",
                (sha, byte, righe, corsa_id, datetime.now(timezone.utc).isoformat(), str(path)),
            )
        self.conn.commit()
        aggiunte = 0
        batch: list[dict[str, Any]] = []
        lette = 0
        with path.open(encoding="utf-8") as file:
            for grezza in file:
                if not grezza.strip():
                    continue
                try:
                    valore = json.loads(grezza)
                    if not isinstance(valore, dict):
                        continue
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    continue
                if lette < gia_importate:
                    lette += 1
                    continue
                lette += 1
                batch.append(valore)
                if len(batch) >= blocco:
                    aggiunte += self.importa_righe(run_id, test, sorgente, batch, banco=banco, riprendi=True)
                    batch = []
        if batch:
            aggiunte += self.importa_righe(run_id, test, sorgente, batch, banco=banco, riprendi=True)
        errore = None if not non_valide else f"{non_valide} righe JSON non valide"
        esito = "importato" if errore is None else f"importato; errore: {errore}"
        self.conn.execute(
            "UPDATE registro_sorgente SET chiamate=?,esito=?,errore=? WHERE percorso=?",
            (self.conn.execute("SELECT count(*) FROM chiamata WHERE corsa_id=?", (corsa_id,)).fetchone()[0], esito, errore, str(path)),
        )
        self.conn.commit()
        return aggiunte

    def registro_sorgenti(self) -> list[dict[str, Any]]:
        """Restituisce il registro dei file storici importati."""
        righe = self.conn.execute("SELECT * FROM registro_sorgente ORDER BY percorso").fetchall()
        colonne = [col[0] for col in self.conn.execute("SELECT * FROM registro_sorgente LIMIT 0").description]
        return [dict(zip(colonne, riga)) for riga in righe]

    def importa_file(self, percorso: str | Path, *, run_id: str, banco: str = "", test: str = "") -> int:
        """Importa un JSONL storico, marcando i byte grezzi come non verificabili."""
        path = Path(percorso)
        with path.open(encoding="utf-8") as file:
            righe = (json.loads(riga) for riga in file if riga.strip())
            return self.importa_righe(run_id, test, str(path.resolve()), righe, banco=banco)

    def scheletro(self, identificativo: int) -> Any:
        riga = self.conn.execute("SELECT scheletro FROM chiamata WHERE id=?", (identificativo,)).fetchone()
        if riga is None:
            raise KeyError(identificativo)
        return self._decomprimere_scheletro(riga[0])

    def riga(self, identificativo: int) -> dict[str, Any]:
        return self._rimonta(self.scheletro(identificativo))

    def body_richiesta(self, identificativo: int) -> bytes | None:
        riga = self.conn.execute("SELECT richiesta_raw FROM chiamata WHERE id=?", (identificativo,)).fetchone()
        return None if riga is None else riga[0]

    def chiamata(self, identificativo: int) -> dict[str, Any]:
        riga = self.conn.execute("SELECT * FROM chiamata WHERE id=?", (identificativo,)).fetchone()
        if riga is None:
            raise KeyError(identificativo)
        return dict(zip([col[0] for col in self.conn.execute("SELECT * FROM chiamata LIMIT 0").description], riga))

    def numero_chiamate(self) -> int:
        return int(self.conn.execute("SELECT count(*) FROM chiamata").fetchone()[0])

    def numero_pezzi(self) -> int:
        return int(self.conn.execute("SELECT count(*) FROM pezzo").fetchone()[0])

    def chiama_per_run(self, run_id: str) -> list[tuple[int, str | None, int, int, int]]:
        return self.conn.execute(
            "SELECT ch.id,ch.fase,ch.cache_n,ch.prompt_n,ch.predicted_n FROM chiamata ch "
            "JOIN corsa c ON c.id=ch.corsa_id WHERE c.run_id=? ORDER BY ch.id", (run_id,),
        ).fetchall()

    def corse(self) -> list[tuple[Any, ...]]:
        return self.conn.execute("SELECT id,run_id,banco,test,sorgente FROM corsa ORDER BY id").fetchall()

    def cerca(self, fase: str, oltre: int) -> list[tuple[Any, ...]]:
        return self.conn.execute(
            "SELECT c.run_id,ch.id,ch.fase,ch.cache_n+ch.prompt_n FROM chiamata ch JOIN corsa c ON c.id=ch.corsa_id "
            "WHERE ch.fase LIKE ? AND ch.cache_n+ch.prompt_n>? ORDER BY ch.cache_n+ch.prompt_n DESC",
            (fase, oltre),
        ).fetchall()


class Scrittore:
    """Writer daemon: il chiamante fa solo `put_nowait` e non aspetta SQLite."""

    def __init__(self, percorso: str | Path, ripiego: str | Path, *, coda_n: int = 2000, timeout: float = 0.5) -> None:
        self.percorso = Path(percorso)
        self.ripiego = Path(ripiego)
        self.timeout = timeout
        self.coda: queue.Queue[tuple[dict[str, Any], str, bytes | None]] = queue.Queue(maxsize=coda_n)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._lavora, name="kairos-scatole-db", daemon=True)
        self._thread.start()

    def metti(self, riga: dict[str, Any], *, sorgente: str, raw: bytes | None = None) -> bool:
        try:
            self.coda.put_nowait((dict(riga), sorgente, raw))
            return True
        except queue.Full:
            self._scrivi_ripiego(riga, raw)
            return False

    def _scrivi_ripiego(self, riga: dict[str, Any], raw: bytes | None) -> None:
        voce = dict(riga)
        if raw is not None:
            voce["richiesta_raw_b64"] = base64.b64encode(raw).decode("ascii")
        try:
            self.ripiego.parent.mkdir(parents=True, exist_ok=True)
            with self.ripiego.open("a", encoding="utf-8") as file:
                file.write(_json(voce) + "\n")
        except Exception:
            logger.exception("black box fallback not writable")

    def _lavora(self) -> None:
        while not self._stop.is_set() or not self.coda.empty():
            try:
                primo = self.coda.get(timeout=0.05)
            except queue.Empty:
                continue
            try:
                elementi = [primo]
                while True:
                    try:
                        elementi.append(self.coda.get_nowait())
                    except queue.Empty:
                        break
                gruppi: dict[str, list[dict[str, Any]]] = {}
                for riga, sorgente, raw in elementi:
                    voce = dict(riga)
                    if raw is not None:
                        voce["richiesta_raw_b64"] = base64.b64encode(raw).decode("ascii")
                    gruppi.setdefault(sorgente, []).append(voce)
                archivio = Archivio(self.percorso, timeout=self.timeout)
                for sorgente, righe in gruppi.items():
                    archivio.importa_righe(
                        str(righe[0].get("run_id") or sorgente), "", sorgente, righe,
                        riprendi=True,
                    )
                archivio.chiudi()
            except Exception:
                logger.exception("black box write failed; saving to the fallback")
                for riga, _, raw in elementi:
                    self._scrivi_ripiego(riga, raw)
            finally:
                for _ in elementi:
                    self.coda.task_done()

    def svuota(self, timeout: float = 5.0) -> None:
        termine = time.monotonic() + timeout
        while self.coda.unfinished_tasks and time.monotonic() < termine:
            time.sleep(0.01)

    def chiudi(self) -> None:
        self._stop.set()
        self._thread.join()


_SCRITTORE: Scrittore | None = None
_SCRITTORE_LOCK = threading.Lock()


def scrittore_live(percorso: str | Path | None, ripiego: str | Path | None = None) -> Scrittore | None:
    """Restituisce il writer per processo, disattivato senza percorso DB."""
    global _SCRITTORE
    if not percorso:
        return None
    with _SCRITTORE_LOCK:
        if _SCRITTORE is None:
            path = Path(percorso)
            _SCRITTORE = Scrittore(path, ripiego or path.with_suffix(".jsonl"))
            atexit.register(_SCRITTORE.chiudi)
        return _SCRITTORE


def azzera_writer() -> None:
    """Chiude il writer globale; utile ai test e all'arresto controllato."""
    global _SCRITTORE
    with _SCRITTORE_LOCK:
        if _SCRITTORE is not None:
            _SCRITTORE.chiudi()
            _SCRITTORE = None


def metti(riga: dict[str, Any], *, sorgente: str, raw: bytes | None = None) -> bool:
    """Accoda senza I/O nel thread chiamante."""
    from kairos import config

    writer = scrittore_live(getattr(config, "SCATOLE_DB", None), getattr(config, "SCATOLE_RIPIEGO", None))
    return True if writer is None else writer.metti(riga, sorgente=sorgente, raw=raw)
