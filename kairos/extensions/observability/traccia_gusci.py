"""Traccia JSONL integrale delle chiamate ai gusci, opt-in."""

from __future__ import annotations

import hashlib
import base64
import json
import logging
import os
import sys
import threading
from collections.abc import Iterator
from contextvars import ContextVar
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from kairos import config
from kairos.core import registries
from kairos.core.schemas import InboundMessage, OutboundMessage, UserContext
from kairos.extensions.observability import inferenze
from kairos.extensions.observability import scatole_db
from kairos.extensions.observability import registro

logger = logging.getLogger("kairos.traccia_gusci")

_REQUEST_STORY: ContextVar[list[dict[str, Any]] | None] = ContextVar("request_story", default=None)


@contextmanager
def capture_story() -> Iterator[list[dict[str, Any]]]:
    """Collect technical trace events without enabling file tracing or retaining prompts."""
    events: list[dict[str, Any]] = []
    token = _REQUEST_STORY.set(events)
    try:
        yield events
    finally:
        _REQUEST_STORY.reset(token)


_locale = threading.local()
_lock = threading.Lock()
_ultimo_cleanup: tuple[str, str] | None = None

# Limite del solo testo osservato, in byte UTF-8, per singola inferenza.
_PENSIERO_MAX_BYTES = 32_768

#: Prefisso del file: identifica la CORSA, non solo il turno.
#:
#: ⚠️ `turno_id` viene dal database della sessione, quindi due corse diverse
#: ricominciano da 1 — e un banco che si porta dietro il suo `lavoro.db` (il
#: teatrino di un utente lo fa) ricomincia SEMPRE da 1. Senza questo prefisso la
#: seconda corsa appende dentro i file della prima, e chi legge trova un turno
#: solo con due domande diverse dentro. Misurato il 18/09 alle 13:13.
def _nuovo_avvio() -> str:
    """Secondo di avvio + pid: due processi partiti nello stesso secondo non condividono i file."""
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}"


_AVVIO = _nuovo_avvio()


def cartella_scope(scope: str) -> Path:
    """Cartella esatta dello scope, senza alias NTFS né nomi di device Windows."""
    # Windows: le vecchie cartelle in chiaro non si rileggono come ripiego,
    # perché case folding e nomi riservati non garantiscono il confine C2.
    nome = hashlib.sha256(scope.encode('utf-8')).hexdigest() if sys.platform == 'win32' else (
        quote(scope, safe='-_.') or 'scope')
    return Path(config.TRACCE_ROOT) / nome


def inizia_turno(
    scope: str, turno_id: int | str, *, abilitata: bool | None = None,
) -> None:
    """Lega al thread lo scope e l'id già assegnato al turno."""
    _locale.scope = str(scope or "")
    _locale.turno_id = turno_id
    _locale.metadati = {}
    _locale.segnali_tetto = []
    _locale.abilitata = config.TRACCIA_GUSCI if abilitata is None else abilitata
    inferenze.lega_turno(turno_id)


def metadati_turno(**valori: Any) -> None:
    """Aggiunge alle righe del turno misure già calcolate dal motore."""
    correnti = dict(getattr(_locale, "metadati", {}) or {})
    correnti.update(valori)
    _locale.metadati = correnti


def fine_turno() -> None:
    """Dimentica il turno corrente, evitando riusi nel pool di thread."""
    _locale.scope = ""
    _locale.turno_id = None
    _locale.gusci = None
    _locale.sospesa = None
    _locale.metadati = None
    _locale.segnali_tetto = []
    _locale.abilitata = False
    inferenze.fine_turno()


def gusci_del_momento(spezzoni: list[tuple[str, str]] | None) -> None:
    """Lega al thread la scomposizione del prompt in gusci (A, B, C, ...).

    Il `system` salvato resta la verita' su cio' che il modello ha ricevuto;
    questo dice DOVE passano i confini, che dal testo concatenato non si
    ricavano: i gusci si uniscono con una riga vuota, come qualunque paragrafo.
    """
    _locale.gusci = [
        {"nome": str(nome), "testo": str(testo)} for nome, testo in (spezzoni or [])
    ] or None


def strumenti_agno(result: Any) -> list[dict[str, Any]] | None:
    """Gli strumenti che il daimon ha davvero chiamato, con argomenti ed esito.

    ⭐ E' la meta' della storia che il solo `risposta` non racconta: un daimon
    che «non ha fatto niente» spesso ha chiamato tre tool e ne ha ignorato il
    risultato, e le due cose si distinguono solo qui.
    """
    fuori = []
    for strumento in list(getattr(result, "tools", None) or []):
        metriche = getattr(strumento, "metrics", None)
        durata = getattr(metriche, "duration", None)
        fuori.append({
            "nome": str(getattr(strumento, "tool_name", "") or ""),
            "argomenti": getattr(strumento, "tool_args", None),
            "risultato": str(getattr(strumento, "result", "") or ""),
            "errore": bool(getattr(strumento, "tool_call_error", False)),
            "ms": round(float(durata) * 1000, 1) if durata is not None else None,
        })
    return fuori or None


@contextmanager
def cattura_testa_agno(model: Any):
    """Cattura gli schemi dopo la formattazione Agno, nell'ordine inviato."""
    testa: list[dict[str, Any]] = []
    originale = getattr(model, "_format_tools", None)
    era_locale = model is not None and "_format_tools" in vars(model)
    if not callable(originale):
        yield testa
        return

    def osservata(strumenti):
        formattati = originale(strumenti)
        testa[:] = formattati or []
        return formattati

    model._format_tools = osservata
    try:
        yield testa
    finally:
        if era_locale:
            model._format_tools = originale
        else:
            del model._format_tools


def firma_testa(strumenti: list[dict[str, Any]] | None) -> tuple[str, list[str]]:
    """Firma e nomi degli schemi effettivamente passati al provider."""
    if not strumenti:
        return "", []
    canonico = json.dumps(strumenti, sort_keys=True, ensure_ascii=False)
    nomi = [
        str(
            (strumento.get("function") or {}).get("name")
            or strumento.get("name")
            or ""
        )
        for strumento in strumenti
    ]
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()[:16], nomi


def _testo_messaggio(messaggio: Any) -> str:
    metodo = getattr(messaggio, "get_content_string", None)
    if callable(metodo):
        return metodo()
    return str(getattr(messaggio, "content", "") or "")


def materiale_agno(result: Any, prompt: str) -> tuple[str, str]:
    """System e istruzione realmente compilati da Agno per il run."""
    messaggi = list(getattr(result, "messages", None) or [])
    sistemi = [
        _testo_messaggio(m) for m in messaggi
        if str(getattr(m, "role", "")) == "system"
    ]
    utenti = [
        _testo_messaggio(m) for m in messaggi
        if str(getattr(m, "role", "")) == "user"
    ]
    return "\n\n".join(sistemi), (utenti[-1] if utenti else prompt)


def token_agno(result: Any) -> dict[str, int]:
    """Converte le metriche Agno nei tre contatori della spia inferenze."""
    metriche = getattr(result, "metrics", None)
    cache_n = int(getattr(metriche, "cache_read_tokens", 0) or 0)
    input_n = int(getattr(metriche, "input_tokens", 0) or 0)
    return {
        "cache_n": cache_n,
        "prompt_n": max(0, input_n - cache_n),
        "predicted_n": int(getattr(metriche, "output_tokens", 0) or 0),
    }


def ms_agno(result: Any, ripiego: float) -> float:
    """Durata Agno in millisecondi, o wall-clock misurato dal chiamante."""
    durata = getattr(getattr(result, "metrics", None), "duration", None)
    return round(float(durata) * 1000, 1) if durata is not None else round(ripiego, 1)


def _token_inferenza(voce: dict[str, Any] | None) -> dict[str, int] | None:
    if not voce:
        return None
    return {
        "cache_n": int(voce.get("cache_n") or 0),
        "prompt_n": int(voce.get("prompt_n") or 0),
        "predicted_n": int(voce.get("predicted_n") or 0),
    }


def enabled() -> bool:
    """Whether file tracing is on for this thread's turn (the switch judge snapshots follow too)."""
    return bool(getattr(_locale, "abilitata", config.TRACCIA_GUSCI))


def _pulisci_vecchie(radice: Path) -> None:
    """Elimina le tracce JSONL e le copie del giudice oltre la conservazione configurata."""
    global _ultimo_cleanup
    oggi = datetime.now(timezone.utc).date().isoformat()
    chiave = (str(radice.resolve()), oggi)
    if _ultimo_cleanup == chiave:
        return
    giorni = max(1, int(config.TRACCIA_GUSCI_GIORNI))
    soglia = datetime.now(timezone.utc) - timedelta(days=giorni)
    for path in (*radice.glob("*/*.jsonl"), *radice.glob("*/judge-work-*.json")):
        modificato = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        if modificato < soglia:
            path.unlink()
    _ultimo_cleanup = chiave


def _scrivi(riga: dict[str, Any], *, vuole_fase: bool = True, tipo_registro: str | None = None) -> None:
    """Accoda una riga integra. Ogni errore resta fuori dal turno."""
    story = _REQUEST_STORY.get()
    if story is not None:
        phase, cycle = inferenze.corrente()
        keys = ("tipo", "modello", "finish_reason", "nome", "dettaglio", "motivo")
        story.append({"fase": phase, "ciclo_n": cycle,
                      **{k: riga[k] for k in keys if k in riga}})
    registro.registra({**riga, "tipo": tipo_registro} if tipo_registro else riga)
    if not enabled():
        return
    fase, ciclo_n = inferenze.corrente()
    scope = str(getattr(_locale, "scope", "") or "")
    turno_id = getattr(_locale, "turno_id", None)
    if (vuole_fase and not fase) or not scope or turno_id in (None, "", 0):
        return
    sospesa = getattr(_locale, "sospesa", None)
    if sospesa is not None:
        _locale.sospesa = None
        _scrivi(sospesa, vuole_fase=False)
    try:
        radice = Path(config.TRACCE_ROOT)
        path = cartella_scope(scope) / f"{_AVVIO}-{turno_id}.jsonl"
        riga = {
            "quando": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "turno_id": turno_id,
            "fase": fase,
            "ciclo_n": ciclo_n,
            **dict(getattr(_locale, "metadati", {}) or {}),
            **riga,
        }
        with _lock:
            radice.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.parent.mkdir(mode=0o700, exist_ok=True)
            # Windows eredita le ACL della cartella: 0o600 non la rende privata.
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as file:
                file.write(json.dumps(riga, ensure_ascii=False, default=str) + "\n")
            _pulisci_vecchie(radice)
    except Exception:
        logger.exception("shell trace not written; the turn continues")


def registra(
    *,
    modello: str,
    system: str,
    istruzione: str,
    risposta: str,
    ms: float,
    inferenza: dict[str, Any] | None = None,
    token: dict[str, int] | None = None,
    strumenti: list[dict[str, Any]] | None = None,
    testa_strumenti: list[dict[str, Any]] | None = None,
    pensiero: bool | None = None,
    segnaposti_pii: int = 0,
    finish_reason: str = "unknown",
) -> None:
    """Una chiamata al modello, per intero."""
    testa_firma, testa_nomi = firma_testa(testa_strumenti)
    _scrivi({
        "tipo": "chiamata",
        "finish_reason": finish_reason,
        "modello": modello,
        "gusci": getattr(_locale, "gusci", None),
        "system": system,
        "istruzione": istruzione,
        "risposta": risposta,
        "strumenti": strumenti,
        "testa_firma": testa_firma,
        "testa_nomi": testa_nomi,
        "pensiero": pensiero,
        "segnaposti_pii": int(segnaposti_pii),
        "token": _token_inferenza(inferenza) or token or {
            "cache_n": 0, "prompt_n": 0, "predicted_n": 0,
        },
        "ms": round(float(ms), 1),
    })


def current_folder() -> Path:
    """Trace folder for the current run, including judge work-log snapshots."""
    return cartella_scope(str(getattr(_locale, "scope", "") or "unscoped"))


def judge_decision(*, p_done: float | None, decision: str, threshold: float,
                   text_verdict: str, final: str = "") -> None:
    """Record confidence and the effective decision, including guard overrides."""
    _scrivi({"tipo": "judge_decision", "p_done": p_done, "decision": decision,
             "threshold": threshold, "text_verdict": text_verdict, "final": final}, vuole_fase=False)


def registra_giudizio(*, nome: str, modello: str, raw: str, verdetto: dict[str, Any] | None,
                      utilizzabile: bool, motivo: str, tentativo: int) -> None:
    """Record every judge attempt, including rejected and empty replies."""
    _scrivi({
        "tipo": "ciclope_risposta", "nome": nome, "modello": modello,
        "tentativo": tentativo, "utilizzabile": utilizzabile,
        "motivo": registro.maschera(motivo),
        "risposta": {"raw": registro.maschera(raw[:4096]),
                     "troncata": len(raw) > 4096,
                     "verdict": registro.maschera(verdetto) if utilizzabile else None},
    })


def _pezzi_pensiero(risposta: dict[str, Any]) -> Iterator[str]:
    """Legge solo i campi testuali pubblici, mai firme o ragionamento cifrato."""
    scelte = risposta.get("choices") or []
    messaggio = (scelte[0].get("message") or {}) if scelte else risposta
    # OpenRouter può ripetere lo stesso testo nei dettagli: preferire il campo
    # completo evita di contarlo due volte; i dettagli sono solo un ripiego.
    for campo in ("reasoning_content", "reasoning"):
        testo = messaggio.get(campo)
        if isinstance(testo, str) and testo:
            yield testo
            return
    for dettaglio in messaggio.get("reasoning_details") or []:
        if not isinstance(dettaglio, dict):
            continue
        campo = {"reasoning.text": "text", "reasoning.summary": "summary"}.get(dettaglio.get("type"))
        testo = dettaglio.get(campo) if campo else None
        if isinstance(testo, str) and testo:
            yield testo
    # Anthropic nativo (anche più blocchi thinking nella stessa risposta).
    contenuto = messaggio.get("content")
    for blocco in (contenuto if isinstance(contenuto, list) else []):
        if isinstance(blocco, dict) and blocco.get("type") == "thinking":
            testo = blocco.get("thinking")
            if isinstance(testo, str) and testo:
                yield testo
    # OpenAI Responses: solo il summary già restituito, senza richiederlo.
    for elemento in risposta.get("output") or []:
        if not isinstance(elemento, dict) or elemento.get("type") != "reasoning":
            continue
        for sintesi in elemento.get("summary") or []:
            if isinstance(sintesi, dict) and sintesi.get("type") == "summary_text":
                testo = sintesi.get("text")
                if isinstance(testo, str) and testo:
                    yield testo


def registra_inferenza(*, modello: str, risposta: Any, ms: float) -> None:
    """Pensiero per risposta del provider, prima del ripristino Outis.

    Le righe ``chiamata`` restano riepiloghi di fase con il flag storico
    ``pensiero``; queste righe includono anche i giri intermedi degli strumenti.
    Il testo conserva i segnaposti del trasporto, senza accedere alla mappa PII.
    """
    try:
        from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge
        judge.capture_response(risposta)
        corpo = risposta if isinstance(risposta, dict) else {}
        testo = registro.maschera("\n".join(_pezzi_pensiero(corpo)))
        dati = testo.encode("utf-8")
        reply = {}
        if inferenze.corrente()[0] == "ciclope":
            # Keep intermediate provider replies too, before Agno can retry or reject them.
            choices = corpo.get("choices") or []
            message = (choices[0].get("message") or {}) if choices else corpo
            raw = json.dumps(registro.maschera(message), ensure_ascii=False)
            reply = {"risposta": {"raw": raw[:4096], "troncata": len(raw) > 4096}}
        _scrivi({
            "tipo": "inferenza",
            "modello": modello,
            "risposta_id": corpo.get("id"),
            "finish_reason": registro.fine_risposta(corpo),
            "pensiero": dati[:_PENSIERO_MAX_BYTES].decode("utf-8", errors="ignore"),
            "pensiero_troncato": len(dati) > _PENSIERO_MAX_BYTES,
            "ms": round(float(ms), 1),
            **reply,
        })
    except Exception:
        logger.exception("reasoning not recorded; the turn continues")


def _sorgente_scatole(tipo: str, scope: str, turno_id: Any) -> str:
    """Identifica una corsa senza usare il solo orologio del turno."""
    run_id = os.environ.get("KAIROS_RUN_ID") or os.environ.get("KAIROS_SCATOLA_CORSA") or _AVVIO
    return f"{run_id}:{quote(scope, safe='-_ .')}:{turno_id}:{tipo}".replace(" ", "")


def segnali_tetto(*, scope: str) -> list[dict[str, Any]]:
    """Copia dei soli segnali del turno corrente, vincolata allo scope."""
    if not scope or scope != getattr(_locale, "scope", ""):
        return []
    return [dict(s) for s in getattr(_locale, "segnali_tetto", [])]


def registra_limite_chiamata(voce: dict[str, Any]) -> None:
    """Misure della singola risposta del provider, anche nelle run con strumenti."""
    _registra_limiti([voce], [])


def registra_limite_uscita(voce: dict[str, Any]) -> None:
    """Misure dell'uscita consegnata, prima dei riassunti della telemetria."""
    _registra_limiti([], [voce])


def _registra_limiti(chiamate: list[dict], uscite: list[dict]) -> None:
    if identita_turno() is None:
        return
    try:
        from kairos.extensions.daimones.core.ciclope.tetto import controlla_turno
    except ImportError:
        return  # Il motore resta utilizzabile anche senza l'estensione Ciclope.
    fase, _ = inferenze.corrente()
    segnali = controlla_turno(chiamate, uscite)
    if segnali:
        segnali = [{"fase": fase, **s} for s in segnali]
        _locale.segnali_tetto.extend(segnali)
        _scrivi({"tipo": "ciclope_tetto", "segnali": segnali}, vuole_fase=False)


def registra_richiesta(
    richiesta: Any, risposta: Any, *, url: str, ms: float,
    segnalibro: bool = False, raw_richiesta: bytes | None = None,
) -> None:
    """Scatola nera: la richiesta esatta al modello e la risposta grezza.

    In un file a parte (`<turno>.scatola.jsonl`) perche' pesa: la traccia resta
    leggibile. Le righe si appaiano a quelle «chiamata» per fase e ordine.
    """
    story = _REQUEST_STORY.get()
    if story is not None:
        phase, cycle = inferenze.corrente()
        body = risposta if isinstance(risposta, dict) else {}
        model = richiesta.get("model", "") if isinstance(richiesta, dict) else ""
        event = {"tipo": "provider", "fase": phase, "ciclo_n": cycle, "modello": model,
                 "finish_reason": registro.fine_risposta(body), "segnalibro": segnalibro}
        if body.get("error"):
            event["errore"] = body["error"]
        story.append(event)
    if not url.startswith("kairos:"):  # engine notes kept in the same box are not model calls
        inferenze.record_response_usage(
            risposta, str(richiesta.get("model") or "") if isinstance(richiesta, dict) else "")
    _registra_scatola({"url": url, "ms": round(ms, 1), "richiesta": richiesta,
                       "risposta": risposta, "segnalibro": segnalibro}, raw_richiesta)


def identita_turno() -> tuple[str, str, int | str] | None:
    """Identità completa per le osservazioni degli strumenti nel thread corrente."""
    scope = str(getattr(_locale, "scope", "") or "")
    turno = getattr(_locale, "turno_id", None)
    if not scope or turno in (None, "", 0):
        return None
    corsa = os.environ.get("KAIROS_RUN_ID") or os.environ.get("KAIROS_SCATOLA_CORSA") or _AVVIO
    return corsa, scope, turno


def scatola_del_turno() -> Path | None:
    """Percorso esatto della scatola corrente, anche con run_id personalizzato."""
    identita = identita_turno()
    if identita is None:
        return None
    _, scope, turno = identita
    return cartella_scope(scope) / f"{_AVVIO}-{turno}.scatola.jsonl"


def registra_esecuzione(evento: dict[str, Any]) -> None:
    """Aggiunge un'esecuzione alla stessa scatola nera delle chiamate LLM."""
    _registra_scatola(evento)


def _registra_scatola(
    evento: dict[str, Any], raw_richiesta: bytes | None = None, *, nel_registro: bool = True,
) -> None:
    """Scrittura comune per richieste LLM ed eventi degli strumenti."""
    if nel_registro:
        registro.registra({"tipo": "modello", **evento})
    if not config.SCATOLA_NERA:
        return
    if not enabled():
        return
    fase, ciclo_n = inferenze.corrente()
    scope = str(getattr(_locale, "scope", "") or "")
    turno_id = getattr(_locale, "turno_id", None)
    if not scope or turno_id in (None, "", 0):
        return
    try:
        path = cartella_scope(scope) / f"{_AVVIO}-{turno_id}.scatola.jsonl"
        run_id = os.environ.get("KAIROS_RUN_ID") or os.environ.get("KAIROS_SCATOLA_CORSA") or _AVVIO
        riga = {
            "quando": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "turno_id": turno_id, "fase": fase or "?", "ciclo_n": ciclo_n, "run_id": run_id,
            **evento,
        }
        if raw_richiesta is not None:
            riga["richiesta_raw_b64"] = base64.b64encode(raw_richiesta).decode("ascii")
        with _lock:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as file:
                file.write(json.dumps(riga, ensure_ascii=False, default=str) + "\n")
            if getattr(config, "SCATOLE_DB", None):
                scatole_db.metti(
                    riga, sorgente=_sorgente_scatole("scatola", scope, turno_id), raw=raw_richiesta,
                )
    except Exception:
        logger.exception("black box not written; the turn continues")


def registra_scudo_pii(modello: str, quanti: int) -> None:
    """Registra solo il conteggio dello scudo per chiamate senza risposta testuale."""
    _scrivi({
        "tipo": "scudo_pii",
        "modello": str(modello),
        "segnaposti_pii": int(quanti),
    })


def registra_chiesto(testo: str) -> None:
    """Quello che l'utente ha scritto, prima che il motore lo tocchi.

    ⚠️ Non si scrive subito: resta in sospeso e tocca il disco solo quando il
    turno produce qualcos'altro. `pre_route` viene eseguito anche da chi vuole
    solo COSTRUIRE un contesto — i banchi lo fanno per leggere filone e
    briciole — e senza questa attesa ogni giro lasciava un file con dentro la
    sola domanda, di un turno mai avvenuto.
    """
    _locale.sospesa = {"tipo": "chiesto", "testo": str(testo or "")}


def registra_detto(testo: str) -> None:
    """Quello che Kairos ha davvero risposto: l'uscita, non il grezzo di una fase.

    ⚠️ Non e' la stessa cosa della risposta dell'ultima fase: il motore toglie
    i marcatori interni («DISCORSO NUOVO: ...») prima che l'utente legga. Senza
    questa riga la pagina ricostruirebbe la chat con dentro le righe tecniche.
    """
    _scrivi({"tipo": "detto", "testo": str(testo or "")}, vuole_fase=False)


def registra_strumento(
    nome: str, argomenti: Any, risultato: Any, *, errore: Any = "",
    ms: float | None = None, riepilogo: bool = False,
) -> None:
    """Una esecuzione di strumento, anche fuori da una chiamata LLM."""
    _scrivi({
        "tipo": "strumento", "nome": str(nome or ""),
        "argomenti": argomenti, "risultato": risultato, "errore": errore,
        "ms": round(float(ms), 1) if ms is not None else None,
    }, vuole_fase=False, tipo_registro="strumento_riepilogo" if riepilogo else None)


def registra_guardia(nome: str, dettaglio: str = "") -> None:
    """Una guardia del motore e' scattata: nella traccia e, se attiva, nella scatola nera.

    Il registro di produzione la riceve una volta sola (dalla traccia).
    """
    voce = {"tipo": "guardia", "nome": str(nome), "dettaglio": str(dettaglio or "")}
    _scrivi(voce, vuole_fase=False)
    _registra_scatola(voce, nel_registro=False)


def registra_scarto(motivo: str, testo: str, *, tenuto: str | None = None) -> None:
    """Cio' che il modello ha prodotto e il motore ha TOLTO.

    ⭐ E' la domanda che costa piu' tempo quando un turno va storto: il modello
    non l'ha detto, o l'ha detto e il motore l'ha buttato? Senza questa riga le
    due cose sono indistinguibili — e l'abbiamo pagata il 18/09, quando Kairos
    aveva scritto la consegna al demiurgo e il motore non la vedeva.
    """
    if not str(testo or "").strip():
        return
    _scrivi({"tipo": "scarto", "motivo": str(motivo),
             "testo": str(testo), "tenuto": tenuto})


def _pre_route(inbound: InboundMessage, ctx: UserContext) -> InboundMessage:
    scope = str(ctx.memory_scope or ctx.user_id)
    abilitata = bool(config.TRACCIA_GUSCI) or bool(
        getattr(config, "TRACCIA_GUSCI_ADMIN", True) and ctx.access == "admin"
    )
    inizia_turno(scope, ctx.extra.get("trace_run_id") or 0, abilitata=abilitata)
    registra_chiesto(inbound.text)
    return inbound


def _transform_output(outbound: OutboundMessage, _ctx: UserContext) -> OutboundMessage:
    turno_id = getattr(_locale, "turno_id", None)
    if turno_id not in (None, "", 0):
        outbound.meta["turno_id"] = int(turno_id)
    registra_detto(outbound.text)
    fine_turno()
    return outbound


registries.register_hook("pre_route", _pre_route, priority=11)
registries.register_hook("transform_output", _transform_output, priority=1100)
