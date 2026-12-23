"""Cattura ogni inferenza Agno prima del parser, incluse quelle poi scartate."""
from __future__ import annotations

import inspect
import json
import logging
import time
from contextvars import ContextVar
from functools import wraps
from typing import Any

from kairos.extensions.observability import registro

_corrente: ContextVar[dict | None] = ContextVar("registro_inferenza", default=None)
logger = logging.getLogger("kairos.registro_modelli")


def _stato_http(exc: BaseException) -> dict:
    """Codice HTTP dell'errore (502, 524...) quando l'SDK lo porta; senza, niente chiave."""
    codice = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    return {"status_http": codice} if isinstance(codice, int) else {}


class _LogAgno(logging.Handler):
    """Le righe di Agno che scartano in silenzio qualcosa entrano nel registro del turno."""
    def emit(self, record: logging.LogRecord) -> None:
        try:
            testo = record.getMessage()
            if testo.startswith("Could not add tool"):
                registro.registra({"tipo": "log_agno", "livello": record.levelname, "messaggio": testo})
        except Exception:
            logger.exception("Agno log line not recorded")


for _nome in ("agno", "agno-team"):
    if not any(isinstance(h, _LogAgno) for h in logging.getLogger(_nome).handlers):
        logging.getLogger(_nome).addHandler(_LogAgno())


def _prima_http(request: Any) -> None:
    request.extensions["registro_inizio"] = time.perf_counter()


def _dopo_http(response: Any) -> None:
    from kairos.extensions.observability import traccia_gusci
    if traccia_gusci.identita_turno() is None or response.request.method != "POST":
        return
    try:
        response.read()
        _registra_http(response)
    except Exception:
        logger.exception("HTTP observation unavailable")


async def _prima_http_async(request: Any) -> None:
    _prima_http(request)


async def _dopo_http_async(response: Any) -> None:
    from kairos.extensions.observability import traccia_gusci
    if traccia_gusci.identita_turno() is None or response.request.method != "POST":
        return
    try:
        await response.aread()
        _registra_http(response)
    except Exception:
        logger.exception("Async HTTP observation unavailable")


def _registra_http(response: Any) -> None:
    request = response.request
    try:
        richiesta = json.loads(request.content)
    except (ValueError, UnicodeError):
        richiesta = request.content.decode("utf-8", "replace")
    try:
        risposta = response.json()
    except ValueError:
        risposta = response.text
    stato = _corrente.get()
    if stato is not None:
        stato["wire"] = True
    registro.registra({"tipo": "modello", "richiesta": richiesta, "risposta": risposta,
        "url": str(request.url), "headers": dict(request.headers), "status_http": response.status_code,
        "ms": round((time.perf_counter() - request.extensions.get("registro_inizio", time.perf_counter())) * 1000, 3)})


def _osserva_client(client: Any) -> Any:
    import httpx
    # SDK OpenAI/Anthropic/Groq; Google usa un contenitore API interno.
    api = getattr(client, "_api_client", None)
    candidati = (getattr(client, "_client", None), getattr(api, "_httpx_client", None),
                 getattr(api, "_async_httpx_client", None))
    for http in candidati:
        if not isinstance(http, (httpx.Client, httpx.AsyncClient)):
            continue
        asincrono = isinstance(http, httpx.AsyncClient)
        for evento, hook in (("request", _prima_http_async if asincrono else _prima_http),
                             ("response", _dopo_http_async if asincrono else _dopo_http)):
            hooks = http.event_hooks.setdefault(evento, [])
            if hook not in hooks:
                hooks.append(hook)
    return client


def _richiesta(model: Any, metodo: Any, args: tuple, kwargs: dict) -> dict:
    valori = inspect.signature(metodo).bind(*args, **kwargs).arguments
    # Il materiale mutabile Agno va fotografato PRIMA dell'inferenza: dopo
    # contiene anche il messaggio appena generato e i risultati degli strumenti.
    return registro.maschera({"model": getattr(model, "id", ""),
        "parametri": {k: getattr(model, k, None) for k in ("max_tokens", "temperature", "top_p", "extra_body")},
        **{k: v for k, v in valori.items() if k not in {"assistant_message", "run_response"}}})


def risposta_grezza(model: Any, risposta: Any) -> None:
    """Chiamato prima di ogni parsing; non dipende dall'esito del turno."""
    corrente = _corrente.get()
    if corrente is None:
        return
    corrente["registrata"] = True
    metodo = getattr(risposta, "model_dump", None)
    corpo = metodo(mode="python") if callable(metodo) else risposta
    from kairos.extensions.observability import traccia_gusci

    # Prima del parser e di Outis, anche quando il registro ha già il body HTTP.
    traccia_gusci.registra_inferenza(
        modello=str(getattr(model, "id", "")), risposta=corpo,
        ms=(time.perf_counter() - corrente["inizio"]) * 1000,
    )
    # LocalRouter conserva già il body effettivo sul filo, anche per i checkpoint.
    if corrente.get("wire") or getattr(model, "provider", "") == "LocalRouter":
        return
    registro.registra({"tipo": "modello", "richiesta": corrente["richiesta"], "risposta": corpo,
                       "ms": round((time.perf_counter() - corrente["inizio"]) * 1000, 3)})


def osserva_modello(model: Any) -> Any:
    """Avvolge le invocazioni sincrone e asincrone una sola volta per istanza."""
    if (getattr(model, "_kairos_registro", False)
            or not any(callable(getattr(model, n, None)) for n in ("invoke", "ainvoke"))):
        return model
    if getattr(model, "provider", "") != "LocalRouter":
        for nome_client in ("get_client", "get_async_client"):
            originale_client = getattr(model, nome_client, None)
            if callable(originale_client):
                def avvolgi_client(metodo):
                    @wraps(metodo)
                    def osservato(*args, **kwargs):
                        return _osserva_client(metodo(*args, **kwargs))
                    return osservato
                setattr(model, nome_client, avvolgi_client(originale_client))
    for nome in ("invoke", "ainvoke"):
        originale = getattr(model, nome, None)
        if not callable(originale):
            continue
        def prepara(metodo, firma):
            def inizia(args, kwargs):
                try:
                    richiesta = _richiesta(model, firma, args, kwargs)
                except Exception:
                    logger.exception("Agno request not serialisable")
                    richiesta = {"model": getattr(model, "id", ""), "errore_registro": "richiesta non serializzabile"}
                stato = {"richiesta": richiesta, "inizio": time.perf_counter(), "registrata": False}
                return stato, _corrente.set(stato)
            def errore(stato, exc):
                registro.registra({"tipo": "errore_modello" if stato["registrata"] else "modello",
                    "richiesta": stato["richiesta"], "risposta": None,
                    "errore": f"{type(exc).__name__}: {exc}", **_stato_http(exc),
                    "ms": round((time.perf_counter() - stato["inizio"]) * 1000, 3)})
            if inspect.iscoroutinefunction(metodo):
                @wraps(metodo)
                async def asincrona(*args, **kwargs):
                    stato, token = inizia(args, kwargs)
                    try:
                        return await metodo(*args, **kwargs)
                    except Exception as exc:
                        errore(stato, exc)
                        raise
                    finally:
                        _corrente.reset(token)
                return asincrona
            @wraps(metodo)
            def sincrona(*args, **kwargs):
                stato, token = inizia(args, kwargs)
                try:
                    return metodo(*args, **kwargs)
                except Exception as exc:
                    errore(stato, exc)
                    raise
                finally:
                    _corrente.reset(token)
            return sincrona
        # A generic (*args, **kwargs) wrapper (llm length recovery) would hide the argument names.
        setattr(model, nome, prepara(originale, getattr(model, f"_kairos_original_{nome}", originale)))
    model._kairos_registro = True
    return model


def osserva_provider(spec: Any) -> Any:
    """Strumenta il punto comune di tutti i provider registrati, anche CLI."""
    from dataclasses import replace
    modifiche = {}
    if spec.build_model is not None:
        @wraps(spec.build_model)
        def costruisci(*args, **kwargs):
            from kairos.core import llm
            return llm._preserve_finish_reason(spec.build_model(*args, **kwargs))
        modifiche["build_model"] = costruisci
    if spec.complete is not None:
        @wraps(spec.complete)
        def completa(model_name, prompt, system="", images=None):
            inizio = time.perf_counter()
            risposta, errore, stato = None, "", {}
            try:
                risposta = spec.complete(model_name, prompt, system, images or [])
                return risposta
            except Exception as exc:
                errore, stato = f"{type(exc).__name__}: {exc}", _stato_http(exc)
                raise
            finally:
                registro.registra({"tipo": "modello", "richiesta": {"model": f"{spec.prefix}:{model_name}",
                    "system": system, "prompt": prompt, "images": images or []}, "risposta": risposta,
                    "finish_reason": getattr(risposta, "_kairos_finish_reason", "unknown"),
                    "errore": errore, **stato, "ms": round((time.perf_counter() - inizio) * 1000, 3)})
        modifiche["complete"] = completa
    return replace(spec, **modifiche)
