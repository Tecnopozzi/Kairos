"""
Spia delle inferenze sul server locale — cosa la GPU ha DAVVERO fatto
=================================================================
Nasce il 30/08/2026 da un errore di misura: per confrontare il ponte a gusci
con l'agente avevo usato `usage.prompt_tokens`, che conta il prompt **intero**
compresi i token riusati dalla KV-cache. Il ponte rimanda A+B a ogni guscio,
quindi quei token venivano contati 3-4 volte pur essendo stati **calcolati una
volta sola**: il ponte sembrava costare 3,4x l'agente mentre stava rifacendo
solo una frazione del lavoro. Contavo i cartelli stradali, non la benzina.

llama.cpp lo dice da se' in ogni risposta, e il gateway del server GPU lo inoltra:

    usage.prompt_tokens = timings.cache_n + timings.prompt_n

- `cache_n`    token del prompt **riusati** (costo ~0)
- `prompt_n`   token **calcolati davvero** ← il costo vero del prefill
- `predicted_n` token generati ← la parte cara (73 tok/s contro 2.480 del prefill)
- `prompt_ms` / `predicted_ms`  quanto e' costato ciascuno dei due, dentro il modello

Registriamo anche il **wall-clock della chiamata**: la differenza fra quello e
`prompt_ms + predicted_ms` e' il tempo che NON e' inferenza (rete, tunnel,
coda del server). Sommata sui gusci di un turno da l'overhead di orchestrazione,
che e' esattamente cio' che il ponte aggiunge rispetto all'agente.

Dal 26/09: stessi aggregati anche per i cloud (via `accumula_run` su
`result.metrics.cache_read_tokens`), più riga di dettaglio per inferenza e
stima ms risparmiati (solo locale, dove c'è `prompt_ms`).

Archivio condiviso `kv_misure.db`: medie di TUTTI i Kairos (produzione, banchi,
prove) in un solo file sotto data/, cosi' i DB monouso dei banchi non perdono
le medie quando vengono buttati.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Iterator

import datetime
import logging
import math
import os
import sqlite3
import threading
import time
import traceback
from pathlib import Path
from typing import Any

from kairos import config
from kairos.core import db

logger = logging.getLogger("kairos.inferenze")

_REQUEST_USAGE: ContextVar[dict[str, Any] | None] = ContextVar("request_usage", default=None)


def empty_usage() -> dict[str, Any]:
    """Usage in the OpenAI shape the endpoint returns, all zeros."""
    return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
            "prompt_tokens_details": {"cached_tokens": 0},
            "completion_tokens_details": {"reasoning_tokens": 0}}


def usage_is_sound(value: Any, key: str = "usage") -> bool:
    """Whether SDKs and agno can add up this provider usage: objects are objects, counts finite numbers."""
    if value is None:
        return True
    if key in ("usage", "cache_creation", "server_tool_use") or key.endswith("_details"):
        return isinstance(value, dict) and all(usage_is_sound(inner, name) for name, inner in value.items())
    if key == "cost" or key.endswith("_tokens"):
        return isinstance(value, (int, float)) and math.isfinite(value)
    return True


class _Usage(dict):
    """The totals of a request; what is known about them stays off the wire."""

    pending: dict[str, Any] | None = None  # the record of the call still waiting for its reply
    unpriced = False  # a model whose calls are not seen here: no sum of costs is complete


@contextmanager
def capture_usage() -> Iterator[dict[str, Any]]:
    """Collect the provider usage of every model call of a request, retries included.

    Yields the totals plus `calls`, one record per call in order (see `sum_usage`).
    """
    usage = _Usage({**sum_usage([]), "calls": []})
    token = _REQUEST_USAGE.set(usage)
    try:
        yield usage
    finally:
        _REQUEST_USAGE.reset(token)


def _response_usage(response: dict[str, Any]) -> dict[str, Any]:
    """One response's usage in the endpoint shape; raises on malformed provider data.

    Shapes: OpenAI/OpenRouter (`prompt_tokens`), Anthropic (`input_tokens`, which excludes
    cache reads and writes), llama.cpp `timings` when `usage` or a detail is missing.
    """
    def count(value: Any) -> int:
        return 0 if value is None else int(value)

    raw = response.get("usage")
    if raw is None:
        raw = {}
    timings = response.get("timings") or {}
    prompt = raw.get("prompt_tokens")
    completion = raw.get("completion_tokens")
    cached = (raw.get("prompt_tokens_details") or {}).get("cached_tokens")
    if prompt is None and "input_tokens" in raw:
        cached = raw.get("cache_read_input_tokens")
        prompt = (count(raw["input_tokens"]) + count(cached)
                  + count(raw.get("cache_creation_input_tokens")))
        completion = raw.get("output_tokens")
    if cached is None:
        cached = timings.get("cache_n")
    prompt = int(prompt if prompt is not None else timings.get("cache_n", 0) + timings.get("prompt_n", 0))
    completion = int(completion if completion is not None else timings.get("predicted_n", 0))
    total = raw.get("total_tokens")
    details = raw.get("completion_tokens_details") or {}
    return {"prompt_tokens": prompt, "completion_tokens": completion,
              # The provider's total can hold more than the sum (Gemini compat adds reasoning).
              "total_tokens": int(total) if total is not None else prompt + completion,
              "prompt_tokens_details": {"cached_tokens": count(cached)},
              "completion_tokens_details": {"reasoning_tokens": count(details.get("reasoning_tokens"))}}


def sum_usage(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """OpenAI-style totals over calls; `cost` only when the provider priced every one of them."""
    total, costs = empty_usage(), []
    for call in calls:
        for key, value in _response_usage(call).items():
            if isinstance(value, dict):
                for inner, number in value.items():
                    total[key][inner] += number
            else:
                total[key] += value
        costs.append((call["usage"] or {}).get("cost"))
    if costs and all(isinstance(cost, (int, float)) and math.isfinite(cost) for cost in costs):
        total["cost"] = sum(costs)
    return total


def _refresh(usage: _Usage) -> None:
    usage.pop("cost", None)  # one call without a price makes the sum unknown
    usage.update(sum_usage(usage["calls"]))
    if usage.unpriced:
        usage.pop("cost", None)


def call_sent(model: str = "") -> None:
    """A model call left: it stays on record, without a price, until its reply is read.

    A timeout, a broken connection or an unreadable reply may still have been billed.
    """
    usage = _REQUEST_USAGE.get()
    if usage is None:
        return
    usage.pending = {"phase": corrente()[0], "model": model, "usage": None, "timings": None}
    usage["calls"].append(usage.pending)
    _refresh(usage)


def unpriced_model() -> None:
    """The request uses a model whose calls do not report their price here."""
    usage = _REQUEST_USAGE.get()
    if usage is not None:
        usage.unpriced = True
        _refresh(usage)


def record_response_usage(response: Any, model: str = "") -> None:
    """Count each raw provider response once, including KV bookmarks and retries.

    Runs inside the HTTP hook: malformed usage counts as zero and never fails the model call.
    """
    usage = _REQUEST_USAGE.get()
    if usage is None or not isinstance(response, dict):
        return
    raw, timings = response.get("usage"), response.get("timings")
    pending, usage.pending = usage.pending, None
    if response.get("error") and not raw and not timings:
        if pending is not None:  # refused before running: nothing was processed or billed
            usage["calls"].remove(pending)
            _refresh(usage)
        return
    try:
        _response_usage(response)
    except Exception:
        logger.warning("Provider usage not readable, counted as zero: %.200r", raw)
        raw = timings = None
    if pending is None:
        pending = {}
        usage["calls"].append(pending)
    pending.update(phase=corrente()[0], model=response.get("model") or model, usage=raw, timings=timings)
    _refresh(usage)


_locale = threading.local()
_lock = threading.Lock()
_inferenze: list[dict[str, Any]] | None = None
_colonne_path: str | None = None
# DDL di kv_misure gia' applicato su questo path (una volta per processo/path).
_kv_ddl_path: str | None = None

# Gia' contati da `registra` (localrouter) o senza metrics Agno utili (ollama).
# OpenAILike.provider = "OpenAI" (agno/models/openai/chat.py); Ollama = "Ollama".
_PROVIDER_LOCALI = frozenset({"localrouter"})

_DDL = """
CREATE TABLE IF NOT EXISTS inferenze_giorno (
    giorno TEXT NOT NULL,
    modello TEXT NOT NULL,
    guscio TEXT NOT NULL,
    chiamate INTEGER NOT NULL DEFAULT 0,
    cache_n INTEGER NOT NULL DEFAULT 0,
    prompt_n INTEGER NOT NULL DEFAULT 0,
    predicted_n INTEGER NOT NULL DEFAULT 0,
    ms_risparmiati REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (giorno, modello, guscio)
);
CREATE TABLE IF NOT EXISTS inferenze_dettaglio (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quando TEXT DEFAULT (datetime('now','localtime')),
    giorno TEXT,
    modello TEXT,
    guscio TEXT,
    cache_n INTEGER,
    prompt_n INTEGER,
    predicted_n INTEGER,
    ms_risparmiati REAL,
    turno_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_inferenze_dettaglio_giorno
    ON inferenze_dettaglio(giorno);
"""
db.register_ddl(_DDL)

_KV_DDL = """
CREATE TABLE IF NOT EXISTS kv_misure (
    giorno TEXT NOT NULL,
    origine TEXT NOT NULL,
    modello TEXT NOT NULL,
    guscio TEXT NOT NULL,
    chiamate INTEGER NOT NULL DEFAULT 0,
    cache_n INTEGER NOT NULL DEFAULT 0,
    prompt_n INTEGER NOT NULL DEFAULT 0,
    predicted_n INTEGER NOT NULL DEFAULT 0,
    ms_risparmiati REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (giorno, origine, modello, guscio)
)
"""


def _origine_misura() -> str:
    """Chi ha prodotto la misura: env, produzione, o prova:<cartella>."""
    env = os.environ.get("KAIROS_KV_ORIGINE")
    if env:
        return env
    db_path = config.DB_PATH.resolve()
    if db_path == (config.DATA_DIR / "kairos.db").resolve():
        return "produzione"
    cartella = db_path.parent.name
    if cartella == "db":
        cartella = db_path.parent.parent.name
    return f"prova:{cartella}"


def assicura_schema(conn: Any) -> None:
    """Migra in modo idempotente i DB esistenti."""
    global _colonne_path
    chiave = str(Path(config.DB_PATH).resolve())
    if _colonne_path == chiave:
        return
    cols = {r[1] for r in conn.execute("PRAGMA table_info(inferenze_giorno)").fetchall()}
    if cols and "ms_risparmiati" not in cols:
        conn.execute(
            "ALTER TABLE inferenze_giorno "
            "ADD COLUMN ms_risparmiati REAL NOT NULL DEFAULT 0"
        )
    dettaglio = {
        r[1] for r in conn.execute("PRAGMA table_info(inferenze_dettaglio)").fetchall()
    }
    if dettaglio and "turno_id" not in dettaglio:
        conn.execute("ALTER TABLE inferenze_dettaglio ADD COLUMN turno_id INTEGER")
    _colonne_path = chiave


# Nome storico interno, usato da codice e test preesistenti.
_assicura_colonne = assicura_schema


def lega_turno(turno_id: int | str | None) -> None:
    """Lega le prossime righe di dettaglio al run corrente del thread."""
    _locale.turno_id = int(turno_id or 0)


def fine_turno() -> None:
    _locale.turno_id = 0


def _scrivi_archivio(
    giorno: str,
    modello: str,
    guscio: str,
    cache_n: int,
    prompt_n: int,
    predicted_n: int,
    ms_agg: float,
) -> None:
    """UPSERT medie in kv_misure (file condiviso). Mai solleva da fuori."""
    global _kv_ddl_path
    path = Path(config.KV_MISURE_PATH)
    if path.resolve() == Path(config.DB_PATH).resolve():
        return
    origine = _origine_misura()
    conn = sqlite3.connect(str(path), timeout=10)
    try:
        # NON WAL: molti processi diversi; chiudere uno cancella -wal/-shm agli altri.
        conn.execute("PRAGMA journal_mode=DELETE")
        chiave = str(path.resolve())
        if _kv_ddl_path != chiave:
            conn.execute(_KV_DDL)
            _kv_ddl_path = chiave
        conn.execute(
            """
            INSERT INTO kv_misure
                (giorno, origine, modello, guscio, chiamate, cache_n, prompt_n,
                 predicted_n, ms_risparmiati)
            VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)
            ON CONFLICT(giorno, origine, modello, guscio) DO UPDATE SET
                chiamate = chiamate + 1,
                cache_n = cache_n + excluded.cache_n,
                prompt_n = prompt_n + excluded.prompt_n,
                predicted_n = predicted_n + excluded.predicted_n,
                ms_risparmiati = ms_risparmiati + excluded.ms_risparmiati
            """,
            (giorno, origine, modello, guscio, cache_n, prompt_n, predicted_n, ms_agg),
        )
        conn.commit()
    finally:
        conn.close()


def _accumula(
    modello: str,
    guscio: str,
    cache_n: int,
    prompt_n: int,
    predicted_n: int,
    ms_risparmiati: float | None = None,
) -> None:
    """Somma i token del giorno locale e scrive una riga di dettaglio. Mai solleva."""
    giorno = datetime.date.today().isoformat()
    ms_agg = float(ms_risparmiati) if ms_risparmiati is not None else 0.0
    try:
        with db.connect() as conn:
            assicura_schema(conn)
            conn.execute(
                """
                INSERT INTO inferenze_giorno
                    (giorno, modello, guscio, chiamate, cache_n, prompt_n,
                     predicted_n, ms_risparmiati)
                VALUES (?, ?, ?, 1, ?, ?, ?, ?)
                ON CONFLICT(giorno, modello, guscio) DO UPDATE SET
                    chiamate = chiamate + 1,
                    cache_n = cache_n + excluded.cache_n,
                    prompt_n = prompt_n + excluded.prompt_n,
                    predicted_n = predicted_n + excluded.predicted_n,
                    ms_risparmiati = ms_risparmiati + excluded.ms_risparmiati
                """,
                (giorno, modello, guscio, cache_n, prompt_n, predicted_n, ms_agg),
            )
            conn.execute(
                """
                INSERT INTO inferenze_dettaglio
                    (giorno, modello, guscio, cache_n, prompt_n, predicted_n,
                     ms_risparmiati, turno_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (giorno, modello, guscio, cache_n, prompt_n, predicted_n,
                 ms_risparmiati, int(getattr(_locale, "turno_id", 0) or 0) or None),
            )
    except Exception:
        logger.debug("inferenze_giorno accumulation failed", exc_info=True)
    try:
        _scrivi_archivio(
            giorno, modello, guscio, cache_n, prompt_n, predicted_n, ms_agg,
        )
    except Exception:
        logger.debug("kv_misure accumulation failed", exc_info=True)


def sunto(giorno: str | None = None) -> list[dict]:
    """Contatore KV-cache del giorno, per modello e guscio, più riga TOTALE.

    Args:
        giorno: data ``AAAA-MM-GG``; default = oggi locale.

    Returns:
        Lista di dict con ``modello``, ``guscio``, ``chiamate``, ``cache_n``,
        ``prompt_n``, ``predicted_n``, ``ms_risparmiati``, ``riuso``
        (cache_n / (cache_n+prompt_n) a 3 decimali). Ultima riga:
        ``modello="*"``, ``guscio="TOTALE"``.
    """
    giorno = giorno or datetime.date.today().isoformat()
    with db.connect() as conn:
        _assicura_colonne(conn)
        rows = conn.execute(
            """
            SELECT modello, guscio, chiamate, cache_n, prompt_n, predicted_n,
                   ms_risparmiati
            FROM inferenze_giorno
            WHERE giorno = ?
            ORDER BY modello, guscio
            """,
            (giorno,),
        ).fetchall()
    out: list[dict] = []
    tot_ch = tot_c = tot_p = tot_pred = 0
    tot_ms = 0.0
    for r in rows:
        cache_n = int(r["cache_n"])
        prompt_n = int(r["prompt_n"])
        den = cache_n + prompt_n
        ms = float(r["ms_risparmiati"] or 0)
        out.append({
            "modello": r["modello"],
            "guscio": r["guscio"],
            "chiamate": int(r["chiamate"]),
            "cache_n": cache_n,
            "prompt_n": prompt_n,
            "predicted_n": int(r["predicted_n"]),
            "ms_risparmiati": ms,
            "riuso": round(cache_n / den, 3) if den else 0.0,
        })
        tot_ch += int(r["chiamate"])
        tot_c += cache_n
        tot_p += prompt_n
        tot_pred += int(r["predicted_n"])
        tot_ms += ms
    den = tot_c + tot_p
    out.append({
        "modello": "*",
        "guscio": "TOTALE",
        "chiamate": tot_ch,
        "cache_n": tot_c,
        "prompt_n": tot_p,
        "predicted_n": tot_pred,
        "ms_risparmiati": tot_ms,
        "riuso": round(tot_c / den, 3) if den else 0.0,
    })
    return out


def sunto_misure(
    giorno: str | None = None,
    origine: str | None = None,
) -> list[dict]:
    """Medie KV da ``kv_misure``, raggruppate per origine+modello (gusci sommati).

    Args:
        giorno: data ``AAAA-MM-GG``; default = oggi locale.
        origine: filtro opzionale su ``origine``.

    Returns:
        Lista di dict con ``origine``, ``modello``, ``chiamate``, ``cache_n``,
        ``prompt_n``, ``predicted_n``, ``ms_risparmiati``, ``riuso``. Per ogni
        origine una riga ``modello="*"`` (TOTALE).
    """
    giorno = giorno or datetime.date.today().isoformat()
    path = Path(config.KV_MISURE_PATH)
    if not path.exists():
        return []
    conn = sqlite3.connect(str(path), timeout=10)
    try:
        conn.row_factory = sqlite3.Row
        if origine is None:
            rows = conn.execute(
                """
                SELECT origine, modello,
                       SUM(chiamate) AS chiamate,
                       SUM(cache_n) AS cache_n,
                       SUM(prompt_n) AS prompt_n,
                       SUM(predicted_n) AS predicted_n,
                       SUM(ms_risparmiati) AS ms_risparmiati
                FROM kv_misure
                WHERE giorno = ?
                GROUP BY origine, modello
                ORDER BY origine, modello
                """,
                (giorno,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT origine, modello,
                       SUM(chiamate) AS chiamate,
                       SUM(cache_n) AS cache_n,
                       SUM(prompt_n) AS prompt_n,
                       SUM(predicted_n) AS predicted_n,
                       SUM(ms_risparmiati) AS ms_risparmiati
                FROM kv_misure
                WHERE giorno = ? AND origine = ?
                GROUP BY origine, modello
                ORDER BY origine, modello
                """,
                (giorno, origine),
            ).fetchall()
    finally:
        conn.close()

    out: list[dict] = []
    per_origine: dict[str, dict[str, float | int]] = {}
    for r in rows:
        cache_n = int(r["cache_n"] or 0)
        prompt_n = int(r["prompt_n"] or 0)
        den = cache_n + prompt_n
        orig = str(r["origine"])
        out.append({
            "origine": orig,
            "modello": r["modello"],
            "chiamate": int(r["chiamate"] or 0),
            "cache_n": cache_n,
            "prompt_n": prompt_n,
            "predicted_n": int(r["predicted_n"] or 0),
            "ms_risparmiati": float(r["ms_risparmiati"] or 0),
            "riuso": round(cache_n / den, 3) if den else 0.0,
        })
        t = per_origine.setdefault(
            orig,
            {"chiamate": 0, "cache_n": 0, "prompt_n": 0, "predicted_n": 0,
             "ms_risparmiati": 0.0},
        )
        t["chiamate"] = int(t["chiamate"]) + int(r["chiamate"] or 0)
        t["cache_n"] = int(t["cache_n"]) + cache_n
        t["prompt_n"] = int(t["prompt_n"]) + prompt_n
        t["predicted_n"] = int(t["predicted_n"]) + int(r["predicted_n"] or 0)
        t["ms_risparmiati"] = float(t["ms_risparmiati"]) + float(
            r["ms_risparmiati"] or 0
        )

    # TOTALE per origine, subito dopo le sue righe modello.
    finali: list[dict] = []
    i = 0
    while i < len(out):
        orig = out[i]["origine"]
        while i < len(out) and out[i]["origine"] == orig:
            finali.append(out[i])
            i += 1
        t = per_origine[orig]
        den = int(t["cache_n"]) + int(t["prompt_n"])
        finali.append({
            "origine": orig,
            "modello": "*",
            "chiamate": int(t["chiamate"]),
            "cache_n": int(t["cache_n"]),
            "prompt_n": int(t["prompt_n"]),
            "predicted_n": int(t["predicted_n"]),
            "ms_risparmiati": float(t["ms_risparmiati"]),
            "riuso": round(int(t["cache_n"]) / den, 3) if den else 0.0,
        })
    return finali


def ultime(n: int) -> list[dict]:
    """Ultime N righe di ``inferenze_dettaglio``, dalla più recente."""
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT quando, modello, guscio, cache_n, prompt_n, predicted_n,
                   ms_risparmiati
            FROM inferenze_dettaglio
            ORDER BY id DESC
            LIMIT ?
            """,
            (int(n),),
        ).fetchall()
    out: list[dict] = []
    for r in rows:
        cache_n = int(r["cache_n"] or 0)
        prompt_n = int(r["prompt_n"] or 0)
        den = cache_n + prompt_n
        ms = r["ms_risparmiati"]
        out.append({
            "quando": r["quando"],
            "modello": r["modello"],
            "guscio": r["guscio"],
            "cache_n": cache_n,
            "prompt_n": prompt_n,
            "predicted_n": int(r["predicted_n"] or 0),
            "ms_risparmiati": None if ms is None else float(ms),
            "riuso": round(cache_n / den, 3) if den else 0.0,
        })
    return out


def dettaglio_turno(turno_id: int) -> dict[str, Any]:
    """Chiamate e totali KV del run, pronti per la chat web."""
    with db.connect() as conn:
        assicura_schema(conn)
        rows = conn.execute(
            """
            SELECT id, quando, modello, guscio, cache_n, prompt_n, predicted_n,
                   ms_risparmiati
            FROM inferenze_dettaglio
            WHERE turno_id = ?
            ORDER BY id
            """,
            (int(turno_id),),
        ).fetchall()
    chiamate = [{
        "id": int(r["id"]),
        "quando": r["quando"],
        "modello": r["modello"],
        "guscio": r["guscio"],
        "cache_n": int(r["cache_n"] or 0),
        "prompt_n": int(r["prompt_n"] or 0),
        "predicted_n": int(r["predicted_n"] or 0),
        "ms_risparmiati": (
            None if r["ms_risparmiati"] is None else float(r["ms_risparmiati"])
        ),
    } for r in rows]
    cache_n = sum(r["cache_n"] for r in chiamate)
    prompt_n = sum(r["prompt_n"] for r in chiamate)
    totale = cache_n + prompt_n
    cache_pct = round(cache_n * 100 / totale) if totale else 0
    return {
        "totali": {
            "cache_n": cache_n,
            "prompt_n": prompt_n,
            "prompt_totale": totale,
            "predicted_n": sum(r["predicted_n"] for r in chiamate),
            "cache_percentuale": cache_pct,
            "nuovi_percentuale": 100 - cache_pct if totale else 0,
        },
        "chiamate": chiamate,
    }


def accumula_run(result: Any, guscio: str) -> None:
    """Contatore KV-cache per run Agno cloud (metrics.cache_read_tokens).

    Il server GPU (`provider="LocalRouter"`, providers/localrouter.py) e' gia' contato da ``registra``:
    qui si escono per non doppio-contare. Mai solleva.
    """
    try:
        provider_raw = getattr(result, "model_provider", None)
        if str(provider_raw or "").lower() in _PROVIDER_LOCALI:
            return
        m = getattr(result, "metrics", None)
        input_tokens = int(getattr(m, "input_tokens", 0) or 0)
        if input_tokens == 0:
            return
        cache_n = int(getattr(m, "cache_read_tokens", 0) or 0)
        predicted_n = int(getattr(m, "output_tokens", 0) or 0)
        provider = str(provider_raw) if provider_raw else "?"
        model = str(getattr(result, "model", None) or "?")
        modello = f"{provider}:{model}"
        guscio_eff = getattr(_locale, "etichetta", None) or guscio or "?"
        _accumula(
            modello,
            guscio_eff,
            cache_n=cache_n,
            prompt_n=max(input_tokens - cache_n, 0),
            predicted_n=predicted_n,
            ms_risparmiati=None,
        )
    except Exception:
        logger.debug("accumula_run failed", exc_info=True)


def inizia_turno() -> None:
    """Azzera la raccolta. La chiama chi vuole misurare un turno."""
    global _inferenze
    with _lock:
        _inferenze = []


def raccolte() -> list[dict[str, Any]]:
    """Le inferenze registrate da `inizia_turno()` in poi, in ordine d'avvio."""
    with _lock:
        return sorted(_inferenze or [], key=lambda voce: voce["iniziato_a"])


def _origine() -> str:
    frame = traceback.extract_stack()[:-1]
    # Su Windows i percorsi hanno «\\»: si normalizzano prima di filtrarli.
    percorsi = [(r, r.filename.replace("\\", "/")) for r in frame]
    utili = [
        f"{r.name}@{nome.rsplit('/', 2)[-1]}:{r.lineno}"
        for r, nome in percorsi
        if "/site-packages/" not in nome
        and not nome.endswith("/observability/inferenze.py")
    ]
    return " <- ".join(utili[-8:])


def registra(
    risposta: Any,
    *,
    modello: str,
    guscio: str,
    wall_ms: float,
    iniziato_a: float | None = None,
    dettagli: dict[str, Any] | None = None,
) -> None:
    """Estrae i timings da una risposta del gateway e li accoda."""
    t = getattr(risposta, "timings", None) or {}
    guscio_eff = getattr(_locale, "etichetta", None) or guscio or "?"
    # Contatore giornaliero: gira anche a spie spente (i numeri non si perdono).
    if "cache_n" in t or "prompt_n" in t:
        cache_n = int(t.get("cache_n") or 0)
        prompt_n = int(t.get("prompt_n") or 0)
        prompt_ms = float(t.get("prompt_ms") or 0)
        ms_risp: float | None = None
        if prompt_n > 0 and prompt_ms > 0:
            ms_risp = cache_n * prompt_ms / prompt_n
        _accumula(
            modello,
            guscio_eff,
            cache_n,
            prompt_n,
            int(t.get("predicted_n") or 0),
            ms_risparmiati=ms_risp,
        )
    # Tempi grezzi disponibili al canale anche con le spie spente.
    _locale.numero = int(getattr(_locale, "numero", 0)) + 1
    _locale.ultima = {"timings": dict(t)}
    if (_inferenze is None and not config.TRACCIA_GUSCI
            and not int(getattr(_locale, "turno_id", 0) or 0)):
        return                      # spie spente: costo quasi zero
    u = getattr(risposta, "usage", None)
    dentro = float(t.get("prompt_ms") or 0) + float(t.get("predicted_ms") or 0)
    # L'etichetta di contesto vince: il tool-loop di un daimon gira DENTRO il
    # suo `with etichetta(...)`, ma il modello e' quello del daimon e porta
    # un'etichetta sua (o nessuna).
    voce = {
        "guscio": guscio_eff,
        "modello": modello,
        "iniziato_a": iniziato_a if iniziato_a is not None else time.monotonic(),
        "thread_id": threading.get_ident(),
        "origine": _origine(),
        # token
        "prompt_totale": int(getattr(u, "prompt_tokens", 0) or 0),
        "cache_n": int(t.get("cache_n") or 0),
        "prompt_n": int(t.get("prompt_n") or 0),
        "predicted_n": int(t.get("predicted_n") or 0),
        # tempi
        "prompt_ms": round(float(t.get("prompt_ms") or 0), 1),
        "predicted_ms": round(float(t.get("predicted_ms") or 0), 1),
        "dentro_il_modello_ms": round(dentro, 1),
        "wall_ms": round(wall_ms, 1),
        # quanto NON e' stato inferenza: rete, tunnel, coda
        "fuori_dal_modello_ms": round(max(0.0, wall_ms - dentro), 1),
        "finito_a": time.monotonic(),
        **(dettagli or {}),
    }
    voce["timings"] = dict(t)
    _locale.ultima = voce
    with _lock:
        if _inferenze is not None:
            _inferenze.append(voce)


def segnalibro() -> int:
    """Numero dell'ultima inferenza vista nel thread corrente."""
    return int(getattr(_locale, "numero", 0))


def dopo(numero: int) -> dict[str, Any] | None:
    """Ultima inferenza del thread, solo se successiva al segnalibro."""
    if int(getattr(_locale, "numero", 0)) <= numero:
        return None
    return getattr(_locale, "ultima", None)


import contextlib


@contextlib.contextmanager
def etichetta(nome: str, ciclo_n: int | None = None):
    """Nomina il guscio per le inferenze fatte qui dentro.

    Serve al percorso SENZA strumenti (`llm.complete_role`), che non passa da
    un Agent e quindi non puo' portarsi l'etichetta sul modello. Senza, si sa
    quante chiamate ha fatto il turno ma non quale sia l'orientamento e quale
    il Guscio D — cioe' proprio la domanda «chi consuma».
    """
    precedente = getattr(_locale, "etichetta", None)
    ciclo_precedente = getattr(_locale, "ciclo_n", None)
    if nome != precedente:
        from kairos.core import avanzamento

        if nome == "orientamento":
            avanzamento.segnala_corrente("penso a come rispondere")
        elif nome.startswith("C:"):
            avanzamento.segnala_corrente(f"lavoro con {nome.removeprefix('C:')}")
        elif nome == "D":
            avanzamento.segnala_corrente("preparo la risposta")
    _locale.etichetta = nome
    if ciclo_n is not None:
        _locale.ciclo_n = ciclo_n
    try:
        yield
    finally:
        _locale.etichetta = precedente
        _locale.ciclo_n = ciclo_precedente


def corrente() -> tuple[str, int | None]:
    """Etichetta e ciclo correnti del thread, per gli osservatori."""
    return (
        str(getattr(_locale, "etichetta", None) or ""),
        getattr(_locale, "ciclo_n", None),
    )
