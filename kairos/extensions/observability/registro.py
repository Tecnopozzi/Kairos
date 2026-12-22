"""Registro di produzione per scope: scrittura in coda, letture C2, scadenza reale."""
from __future__ import annotations

import atexit
import hashlib
import json
import logging
import queue
import re
import threading
import time
import uuid
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from kairos import config
from kairos.extensions.observability import scatole_db

logger = logging.getLogger("kairos.registro")
_MASCHERA = "[MASCHERATO]"
_SEGRETO = re.compile(r"(?:authorization|proxy_authorization|api_?key|access_token|refresh_token|id_token|token|password|secret|cookie|set_cookie)$", re.I)
_CREDENZIALI_URL = re.compile(r"([a-z][a-z0-9+.-]*://)[^/\s@]+:[^/\s@]+@", re.I)
_CHIAVE_URL = re.compile(r"([?&]key=)[^&#\s\"']+", re.I)
_ASSEGNAZIONE = re.compile(
    r'''(?ix)(\b(?:authorization|proxy-authorization)\s*[:=]\s*["']?)(?:bearer\s+|basic\s+)?[^\s,"'\r\n}]+|'''
    r'''(\b(?:[\w-]*(?:api[_-]?key|access[_-]?token|refresh[_-]?token|token|password|secret))\s*[=:]\s*["']?)[^\s&,"'\r\n}]+|'''
    r'''(--(?:api[_-]?key|token|password|secret)\s+)[^\s"']+'''
)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS registro (
 id TEXT PRIMARY KEY, chiamata_id INTEGER NOT NULL UNIQUE, scope TEXT NOT NULL,
 turno TEXT NOT NULL, tipo TEXT NOT NULL, ts REAL NOT NULL,
 finish_reason TEXT, tokens_in INTEGER, tokens_out INTEGER, ms REAL
);
CREATE INDEX IF NOT EXISTS registro_turno ON registro(scope, turno, ts);
CREATE INDEX IF NOT EXISTS registro_scadenza ON registro(ts);
"""


def maschera(valore: Any) -> Any:
    """Rimuove credenziali annidate e assegnazioni nei testi, prima della coda."""
    if isinstance(valore, dict):
        fuori = {}
        for k, v in valore.items():
            if k == "richiesta_raw_b64":
                continue
            contatori = (k == "token" and isinstance(v, dict)
                         and set(v) <= {"cache_n", "prompt_n", "predicted_n"}
                         and all(isinstance(n, (int, float)) for n in v.values()))
            sensibile = _SEGRETO.search(str(k).replace("-", "_")) and not contatori
            fuori[str(k)] = _MASCHERA if sensibile else maschera(v)
        return fuori
    if isinstance(valore, (list, tuple)):
        return [maschera(v) for v in valore]
    if isinstance(valore, bytes):
        valore = valore.decode("utf-8", "replace")
    if isinstance(valore, str):
        try:
            contenuto = json.loads(valore)
        except (ValueError, TypeError):
            contenuto = None
        if isinstance(contenuto, (dict, list)):
            return json.dumps(maschera(contenuto), ensure_ascii=False)
        from kairos.extensions.daimones.core.cliduco import cliduco
        testo = _ASSEGNAZIONE.sub(lambda m: next(g for g in m.groups() if g is not None) + _MASCHERA, valore)
        # The scheme pattern restarts at every letter: quadratic on long words (100 KB of output = minutes).
        # Without "://" and "@" it cannot match, so the scan is skipped with the same result.
        if "://" in testo and "@" in testo:
            testo = _CREDENZIALI_URL.sub(lambda m: m[1] + _MASCHERA + "@", testo)
        return cliduco.oscura(_CHIAVE_URL.sub(lambda m: m[1] + _MASCHERA, testo))
    if valore is None or isinstance(valore, (int, float, bool)):
        return valore
    metodo = getattr(valore, "model_dump", None)
    return maschera(metodo(mode="python") if callable(metodo) else str(valore))


def percorso_scope(scope: str) -> Path:
    """Il digest evita traversal, collisioni di escape e nomi utente su disco."""
    return Path(config.REGISTRO_ROOT) / hashlib.sha256(scope.encode()).hexdigest() / "registro.sqlite"


def fine_risposta(risposta: Any) -> str:
    """Uniforma i motivi di chiusura OpenAI, Anthropic e Gemini."""
    if not isinstance(risposta, dict):
        metodo = getattr(risposta, "model_dump", None)
        if callable(metodo):
            risposta = metodo(mode="python")
        else:
            scelte = getattr(risposta, "choices", None) or getattr(risposta, "candidates", None) or []
            fine = getattr(scelte[0], "finish_reason", None) if scelte else None
            risposta = {"stop_reason": fine or getattr(risposta, "stop_reason", None)}
    scelta = (risposta.get("choices") or risposta.get("candidates") or [{}])[0]
    fine = scelta.get("finish_reason") or scelta.get("finishReason") or risposta.get("stop_reason")
    fine = str(getattr(fine, "value", fine) or "unknown")
    return {"max_tokens": "length", "MAX_TOKENS": "length", "end_turn": "stop"}.get(fine, fine)


def _metriche(riga: dict[str, Any]) -> dict[str, Any]:
    risposta = riga.get("risposta")
    if not isinstance(risposta, dict):
        return {}
    uso = risposta.get("usage") or risposta.get("usage_metadata") or risposta.get("usageMetadata") or {}
    tempi = risposta.get("timings") or {}
    return {"finish_reason": fine_risposta(risposta),
            "tokens_in": uso.get("prompt_tokens", uso.get("input_tokens", uso.get("prompt_token_count", uso.get("promptTokenCount")))),
            "tokens_out": uso.get("completion_tokens", uso.get("output_tokens", uso.get("candidates_token_count", uso.get("candidatesTokenCount")))),
            "token": {"cache_n": tempi.get("cache_n", 0), "prompt_n": tempi.get("prompt_n", uso.get("prompt_tokens", uso.get("input_tokens", 0))),
                      "predicted_n": tempi.get("predicted_n", uso.get("completion_tokens", uso.get("output_tokens", 0)))}}


def _soglia() -> float:
    return time.time() - max(0.001, float(config.REGISTRO_ORE)) * 3600


def _apri_lettura(scope: str) -> scatole_db.Archivio | None:
    path = percorso_scope(scope)
    if not scope or not path.is_file():
        return None
    archivio = scatole_db.Archivio(path, sola_lettura=True)
    if not archivio.conn.execute("SELECT 1 FROM sqlite_master WHERE name='registro' AND type='table'").fetchone():
        archivio.chiudi()
        return None
    return archivio


def elenca(scope: str, turno_id: int | str, tipi: tuple[str, ...] = (), *, offset: int = 0, limite: int = 100) -> list[dict[str, Any]]:
    """Metadati paginati del solo scope richiesto, senza ricostruire i body."""
    archivio = _apri_lettura(scope)
    if archivio is None:
        return []
    try:
        sql = "SELECT id,tipo,finish_reason,tokens_in,tokens_out,ms FROM registro WHERE scope=? AND turno=? AND ts>=?"
        params: list[Any] = [scope, str(turno_id), _soglia()]
        if tipi:
            sql += " AND tipo IN (" + ",".join("?" for _ in tipi) + ")"
            params.extend(tipi)
        sql += " ORDER BY ts, rowid LIMIT ? OFFSET ?"
        params.extend([max(1, min(int(limite), 100)), max(0, int(offset))])
        cur = archivio.conn.execute(sql, params)
        return [dict(zip([c[0] for c in cur.description], r)) for r in cur]
    finally:
        archivio.chiudi()


def leggi(scope: str, identificativo: str) -> dict[str, Any] | None:
    """Ricostruisce una voce soltanto dopo il controllo SQL dello scope e dell'età."""
    archivio = _apri_lettura(scope)
    if archivio is None:
        return None
    try:
        riga = archivio.conn.execute(
            "SELECT chiamata_id FROM registro WHERE id=? AND scope=? AND ts>=?",
            (identificativo, scope, _soglia()),
        ).fetchone()
        return None if riga is None else archivio.riga(riga[0])
    finally:
        archivio.chiudi()


def _scrivi(scope: str, riga: dict[str, Any], ts: float) -> None:
    path = percorso_scope(scope)
    path.parent.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    archivio = scatole_db.Archivio(path)
    # Limite Windows: chmod non imposta ACL private; REGISTRO_ROOT deve essere
    # in una cartella privata del profilo, anche per SQLite journal e ripieghi.
    path.chmod(0o600)
    try:
        archivio.conn.executescript(_SCHEMA)
        identificativo = riga["registro_id"]
        archivio.conn.execute("BEGIN IMMEDIATE")
        if archivio.conn.execute("SELECT 1 FROM registro WHERE id=?", (identificativo,)).fetchone():
            return
        archivio.importa_righe(str(riga.get("run_id", "")), "", identificativo, [riga], commit=False)
        ch = archivio.conn.execute("SELECT id FROM chiamata WHERE corsa_id=(SELECT id FROM corsa WHERE sorgente=?)", (identificativo,)).fetchone()[0]
        archivio.conn.execute("INSERT INTO registro VALUES (?,?,?,?,?,?,?,?,?,?)", (
            identificativo, ch, scope, str(riga["turno_id"]), riga.get("tipo", "modello"), ts,
            riga.get("finish_reason"), riga.get("tokens_in"), riga.get("tokens_out"), riga.get("ms"),
        ))
        archivio.conn.commit()
    finally:
        archivio.chiudi()


def _ripiega(scope: str, riga: dict[str, Any], ts: float) -> None:
    """Ripiego già mascherato, scritto solo dal worker quando SQLite fallisce."""
    cartella = percorso_scope(scope).parent / "ripiego"
    cartella.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = cartella / (str(riga["registro_id"]) + ".json")
    with path.open("x", encoding="utf-8") as file:
        path.chmod(0o600)
        json.dump({"scope": scope, "evento": riga, "ts": ts}, file, ensure_ascii=False)


def _pulisci() -> None:
    """Scadenza anche negli scope inattivi; libera riferimenti, dizionario e pagine."""
    for path in Path(config.REGISTRO_ROOT).glob("*/ripiego/*.json"):
        try:
            voce = json.loads(path.read_text(encoding="utf-8"))
            if voce["ts"] >= _soglia():
                _scrivi(voce["scope"], voce["evento"], voce["ts"])
            path.unlink(missing_ok=True)
        except Exception:
            logger.exception("Log fallback not yet importable")
    for path in Path(config.REGISTRO_ROOT).glob("*/registro.sqlite"):
        archivio = scatole_db.Archivio(path)
        conn = archivio.conn
        vuoto = False
        try:
            conn.executescript(_SCHEMA)
            if not conn.execute("SELECT 1 FROM registro WHERE ts<? LIMIT 1", (_soglia(),)).fetchone():
                vuoto = not conn.execute("SELECT 1 FROM registro LIMIT 1").fetchone()
                continue
            conn.execute("PRAGMA secure_delete=ON")
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM registro WHERE ts<?", (_soglia(),))
            conn.execute("DELETE FROM chiamata WHERE id NOT IN (SELECT chiamata_id FROM registro)")
            conn.execute("DELETE FROM corsa WHERE id NOT IN (SELECT corsa_id FROM chiamata)")
            # Il dizionario zlib contiene l'inizio della prima voce: va sostituito
            # anche se rimangono altre chiamate che lo usavano.
            dizionario = conn.execute("SELECT testo FROM dizionario WHERE id=1").fetchone()
            conn.execute("DELETE FROM dizionario")
            testi: set[int] = set()
            def riferimenti(v: Any) -> None:
                if isinstance(v, dict):
                    for k, e in v.items():
                        if k in (scatole_db.RIFERIMENTO, scatole_db.STRUMENTI):
                            testi.add(int(e))
                        else:
                            riferimenti(e)
                elif isinstance(v, list):
                    for e in v:
                        riferimenti(e)
            for identificativo, compresso in conn.execute("SELECT id,scheletro FROM chiamata"):
                dec = zlib.decompressobj(zdict=dizionario[0])
                scheletro = json.loads(dec.decompress(compresso) + dec.flush())
                riferimenti(scheletro)
                conn.execute("UPDATE chiamata SET scheletro=? WHERE id=?",
                             (archivio._comprimere_scheletro(scheletro), identificativo))
            conn.execute("CREATE TEMP TABLE testi_vivi(id INTEGER PRIMARY KEY)")
            conn.executemany("INSERT INTO testi_vivi VALUES (?)", ((i,) for i in testi))
            conn.execute("DELETE FROM testo WHERE id NOT IN (SELECT id FROM testi_vivi)")
            pezzi = {int(p) for r in conn.execute("SELECT pezzi FROM testo") for p in r[0].split(",") if p}
            conn.execute("CREATE TEMP TABLE pezzi_vivi(id INTEGER PRIMARY KEY)")
            conn.executemany("INSERT INTO pezzi_vivi VALUES (?)", ((i,) for i in pezzi))
            conn.execute("DELETE FROM pezzo WHERE id NOT IN (SELECT id FROM pezzi_vivi)")
            conn.commit()
            vuoto = not conn.execute("SELECT 1 FROM registro LIMIT 1").fetchone()
            if not vuoto:
                conn.execute("VACUUM")
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            archivio.chiudi()
            if vuoto:
                _cancella_scope(path)


def _cancella_scope(path: Path) -> None:
    """A scope with no rows left leaves no file, journal or folder behind."""
    try:
        for nome in (path.name, path.name + "-wal", path.name + "-shm", path.name + "-journal"):
            (path.parent / nome).unlink(missing_ok=True)
        path.parent.rmdir()
    except OSError:
        # Windows refuses to unlink a file a reader holds open; a non-empty folder still has
        # fallbacks in ripiego/. Both are retried at the next minute's cleanup.
        pass


class _Scrittore:
    """Un thread per processo: nessun accesso al disco sul thread del turno."""
    def __init__(self) -> None:
        self.coda: queue.Queue = queue.Queue()
        self.thread = threading.Thread(target=self._lavora, name="kairos-registro", daemon=True)
        self.thread.start()

    def _lavora(self) -> None:
        prossima_pulizia = 0.0
        while True:
            try:
                voce = self.coda.get(timeout=1)
            except queue.Empty:
                voce = ()
            try:
                if voce is None:
                    return
                if voce:
                    try:
                        _scrivi(*voce)
                    except Exception:
                        _ripiega(*voce)
                        raise
                if time.monotonic() >= prossima_pulizia:
                    _pulisci()
                    prossima_pulizia = time.monotonic() + 60
            except Exception:
                logger.exception("Production log not written or not rotated")
            finally:
                if voce != ():
                    self.coda.task_done()


_writer: _Scrittore | None = None
_lock = threading.Lock()


def avvia() -> None:
    """Avvia anche a registro inattivo, per applicare la scadenza dopo un riavvio."""
    global _writer
    with _lock:
        if _writer is None:
            _writer = _Scrittore()


def registra(evento: dict[str, Any]) -> None:
    """Congela e maschera una voce del turno corrente; mai bloccare il turno."""
    if not config.REGISTRO:
        return
    from kairos.extensions.observability import traccia_gusci, inferenze
    identita = traccia_gusci.identita_turno()
    if identita is None:
        return
    global _writer
    try:
        corsa, scope, turno = identita
        fase, ciclo = inferenze.corrente()
        voce = maschera({"quando": datetime.fromtimestamp(time.time(), timezone.utc).isoformat(),
                        "registro_id": uuid.uuid4().hex,
                        **_metriche(evento), **evento, "scope": scope, "run_id": corsa, "turno_id": turno,
                        "fase": fase or "?", "ciclo_n": ciclo})
        with _lock:
            if _writer is None:
                _writer = _Scrittore()
            _writer.coda.put_nowait((scope, voce, time.time()))
    except Exception:
        logger.exception("Production log not queued")


def svuota() -> None:
    """Attende solo nelle verifiche o durante l'arresto, mai dal turno."""
    if _writer is not None:
        _writer.coda.join()


def pulisci() -> None:
    """Esegue subito la manutenzione; il writer la esegue ogni minuto."""
    svuota()
    _pulisci()


def chiudi() -> None:
    """Scarica la coda prima dell'uscita del processo."""
    global _writer
    with _lock:
        if _writer is not None:
            _writer.coda.put(None)
            _writer.thread.join()
            _writer = None


atexit.register(chiudi)
