"""
LLM — accesso unificato ai modelli, con fallback sui candidati
=================================================================
Due livelli:
- complete_one(model_id, ...): parla a UN modello. Se il provider è Agno
  (build_model) usa un Agno Agent; se è diretto (complete, es. CLI Codex)
  chiama la funzione del provider. Solleva su errore/status-error.
- complete_role(role, ...): prova in ordine i candidati di un ruolo
  (hodegos.catena) con fallback su errore transient.

Il core (agent, router) parla solo con questo modulo: non sa se dietro c'è
Agno, OpenRouter o una CLI.
"""

from __future__ import annotations

from kairos.core import registries as _components
from kairos.core import placeholders as _placeholders

import copy
import dataclasses
import json
import logging
import re
import threading
import time
import zlib
from collections import Counter, deque
from contextlib import contextmanager
from contextvars import ContextVar
from types import MethodType
from typing import Any, Callable, Iterator

from agno.agent import Agent

from kairos import config
from kairos.core import avanzamento, db, gusci, precedenza, registries

logger = logging.getLogger("kairos.llm")

# Anti-loop (24/11, materiale/inkling_2311/antiloop): N10/Z10/L12 su content,
# reasoning e argomenti tool. Chiude la run; NON e' guasto d'impianto.
# Guardia I2 (23-24/10): copertura n-gramma >=80% su 3 finestre, senza tool =
# impianto guasto → flag di turno. Le due restano separate.
_N10_PAROLE = 20
_N10_VOLTE = 10
_L12_MIN_CAR = 15
_L12_VOLTE = 12
_L12_FINESTRA = 40
_Z10_FINESTRA = 2000
_Z10_SOGLIA = 0.10
_Z10_PASSO = 250
_PAROLA = re.compile(r"\S+")
MOTIVO_RIPETIZIONE = "looping reply (repetition)"

_DEGENERE_MIN_UNITA = 512
_DEGENERE_COPERTURA = 0.80
_DEGENERE_NGRAM_MAX = 8
_DEGENERE_FINESTRE = 3
_DEGENERE_RE_UNITA = re.compile(r"\w+|[!-/:-@\[-`{-~]", re.UNICODE)

_INFERENZA_DEGENERE: ContextVar[bool] = ContextVar(
    "kairos_inferenza_degenere", default=False,
)


class ProviderError(RuntimeError):
    """The provider reported an error: the text comes from outside the engine."""


class InferenzaDegenere(RuntimeError):
    """Risposta inutilizzabile: stato d'inferenza corrotto (impianto, I2)."""

    def __init__(self, campione: str = "", **dettagli: Any) -> None:
        self.campione = (campione or "")[:160]
        self.dettagli = dettagli
        super().__init__(f"inferenza degenere: {self.campione!r}")


def azzera_inferenza_degenere() -> None:
    """Azzera il segnale di degenerazione (inizio turno / inizio esercizio)."""
    _INFERENZA_DEGENERE.set(False)


def inferenza_degenere_rilevata() -> bool:
    """True se in questo turno una risposta e' stata scartata come degenere."""
    return _INFERENZA_DEGENERE.get()


def _n10(testo: str) -> bool:
    """Stessa sequenza di 20 parole almeno 10 volte nel testo."""
    parole = _PAROLA.findall(testo or "")
    if len(parole) < _N10_PAROLE * _N10_VOLTE:
        return False
    conteggio: Counter[tuple[str, ...]] = Counter()
    for i in range(len(parole) - _N10_PAROLE + 1):
        g = tuple(parole[i:i + _N10_PAROLE])
        conteggio[g] += 1
        if conteggio[g] >= _N10_VOLTE:
            return True
    return False


def _l12(testo: str) -> bool:
    """Stessa riga (>=15 car.) almeno 12 volte nelle ultime 40 righe."""
    conteggio: Counter[str] = Counter()
    finestra: deque[str | None] = deque()
    for grezza in (testo or "").splitlines():
        riga = grezza.strip()
        chiave: str | None = riga if len(riga) >= _L12_MIN_CAR and re.search(r"\w", riga) else None
        finestra.append(chiave)
        if chiave is not None:
            conteggio[chiave] += 1
            if conteggio[chiave] >= _L12_VOLTE:
                return True
        if len(finestra) > _L12_FINESTRA:
            uscita = finestra.popleft()
            if uscita is not None:
                conteggio[uscita] -= 1
                if conteggio[uscita] <= 0:
                    del conteggio[uscita]
    return False


def _z10(testo: str) -> bool:
    """Compressione zlib delle ultime 2000 battute sotto 0,10 (ogni 250)."""
    t = testo or ""
    if len(t) < _Z10_FINESTRA:
        return False
    for p in range(_Z10_FINESTRA, len(t) + 1, _Z10_PASSO):
        coda = t[p - _Z10_FINESTRA:p].encode("utf-8", "ignore")
        if not coda:
            continue
        if len(zlib.compress(coda, 6)) / len(coda) < _Z10_SOGLIA:
            return True
    return False


def risposta_ripete(
    content: str = "",
    *,
    reasoning: str = "",
    argomenti: str = "",
) -> bool:
    """True se scatta RIPETIZIONE (N10 su r/c; Z10 o L12 su qualunque campo).

    Loop del modello: chiude la run. Non accende il flag d'impianto I2.
    """
    if _n10(reasoning) or _n10(content):
        return True
    for pezzo in (content, reasoning, argomenti):
        if pezzo and (_z10(pezzo) or _l12(pezzo)):
            return True
    return False


def _unita_testuali(testo: str) -> list[str]:
    return _DEGENERE_RE_UNITA.findall(testo or "")


def _copertura_ripetizione(unita: list[str]) -> float:
    """Copertura di sequenze verbali ripetute almeno tre volte di seguito (I2)."""
    if not unita:
        return 0.0
    migliore = 0.0
    for n in range(1, min(_DEGENERE_NGRAM_MAX, len(unita)) + 1):
        coperture: Counter[tuple[str, ...]] = Counter()
        i = 0
        while i + n <= len(unita):
            frammento = tuple(unita[i:i + n])
            fine = i + n
            # un solo segno ripetuto («//////», 19/11) è degenere quanto una parola
            if not (all(u.isalpha() for u in frammento)
                    or (n == 1 and not frammento[0].isalnum())):
                i += 1
                continue
            while tuple(unita[fine:fine + n]) == frammento:
                fine += n
            if fine - i >= 3 * n:
                coperture[frammento] += fine - i
                i = fine
            else:
                i += 1
        if coperture:
            migliore = max(migliore, max(coperture.values()) / len(unita))
    return migliore


def _ripetizione_su_finestre(unita: list[str]) -> bool:
    """True se la ripetizione resta sopra soglia in tre finestre consecutive."""
    if len(unita) < _DEGENERE_FINESTRE:
        return False
    chunk = len(unita) // _DEGENERE_FINESTRE
    if chunk < 1:
        return False
    for i in range(_DEGENERE_FINESTRE):
        inizio = i * chunk
        fine = len(unita) if i == _DEGENERE_FINESTRE - 1 else (i + 1) * chunk
        if _copertura_ripetizione(unita[inizio:fine]) < _DEGENERE_COPERTURA:
            return False
    return True


def risposta_inferenza_degenere(
    testo: str,
    *,
    finish_reason: str,
    ha_tool_calls: bool = False,
    reasoning_content: str = "",
    argomenti: str = "",
) -> bool:
    """True se length + ripetizione dominante I2 + niente tool (impianto guasto).

    `argomenti` e' accettato per compat chiamata; I2 non lo usa (i tool
    escludono). Il loop del modello sta in `risposta_ripete`.
    """
    del argomenti
    if ha_tool_calls:
        return False
    if str(finish_reason or "").casefold() != "length":
        return False
    materiale = "\n".join(
        pezzo for pezzo in (testo or "", reasoning_content or "") if pezzo
    )
    unita = _unita_testuali(materiale)
    if len(unita) < _DEGENERE_MIN_UNITA:
        return False
    if _copertura_ripetizione(unita) < _DEGENERE_COPERTURA:
        return False
    return _ripetizione_su_finestre(unita)


def _ha_tool_calls_risultato(result: Any) -> bool:
    # I messaggi e tools del RunOutput comprendono anche la storia della corsa.
    # Conta soltanto la risposta corrente, non strumenti eseguiti prima.
    return bool(getattr(result, "tool_calls", None))


def _reasoning_di(result: Any) -> str:
    for attr in ("reasoning_content", "reasoning"):
        val = getattr(result, attr, None)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def _argomenti_tool_di(result: Any) -> str:
    """Concatena gli arguments delle tool_call della risposta corrente."""
    pezzi: list[str] = []
    for chiamata in getattr(result, "tool_calls", None) or []:
        if isinstance(chiamata, dict):
            fn = chiamata.get("function") or {}
            args = fn.get("arguments", "") if isinstance(fn, dict) else ""
        else:
            fn = getattr(chiamata, "function", None)
            if isinstance(fn, dict):
                args = fn.get("arguments", "")
            else:
                args = getattr(fn, "arguments", None) if fn is not None else None
                if args is None:
                    args = getattr(chiamata, "arguments", "")
        if not isinstance(args, str):
            import json
            try:
                args = json.dumps(args, ensure_ascii=False)
            except (TypeError, ValueError):
                args = str(args)
        if args:
            pezzi.append(args.replace("\\n", "\n"))
    return "\n".join(pezzi)


def _segna_ripetizione(result: Any, finish_reason: str) -> None:
    """Annota la risposta: il motore chiude senza continuare/rifare."""
    try:
        dati = dict(getattr(result, "provider_data", None) or {})
    except Exception:
        dati = {}
    dati["ripetizione"] = True
    dati["motivo_fermata"] = MOTIVO_RIPETIZIONE
    if finish_reason:
        dati.setdefault("finish_reason", str(finish_reason))
    try:
        result.provider_data = dati
    except Exception:
        pass
    # Anche su RunOutput Agno (model_provider_data) per daimon._run_completa.
    try:
        model_dati = dict(getattr(result, "model_provider_data", None) or {})
        model_dati["ripetizione"] = True
        model_dati["motivo_fermata"] = MOTIVO_RIPETIZIONE
        if finish_reason:
            model_dati.setdefault("finish_reason", str(finish_reason))
        result.model_provider_data = model_dati
    except Exception:
        pass


def _togli_tool_calls(result: Any) -> None:
    """Impedisce ad Agno di eseguire tool e rilanciare il modello."""
    for attr in ("tool_calls",):
        if hasattr(result, attr):
            try:
                setattr(result, attr, None)
            except Exception:
                try:
                    setattr(result, attr, [])
                except Exception:
                    pass


def risposta_ha_ripetizione(result: Any) -> bool:
    """True se il parser ha segnato ripetizione su questa risposta."""
    dati = getattr(result, "provider_data", None) or {}
    if dati.get("ripetizione"):
        return True
    model_data = getattr(result, "model_provider_data", None) or {}
    return bool(model_data.get("ripetizione"))


def _controlla_risposta_degenere(result: Any, testo: str, finish_reason: str) -> None:
    """I2 → flag+raise; loop modello (length+RIPETIZIONE) → marca e toglie tool.

    Un loop del modello e' fermata della run, non guasto d'impianto: niente
    flag, niente InferenzaDegenere. Togliere i tool_calls evita la seconda
    richiesta HTTP di Agno nel tool-loop.
    """
    reasoning = _reasoning_di(result)
    argomenti = _argomenti_tool_di(result)
    fine = str(finish_reason or "")
    # 1) Impianto guasto (vecchia I2): solo senza tool, alza il flag.
    if risposta_inferenza_degenere(
        testo,
        finish_reason=fine,
        ha_tool_calls=_ha_tool_calls_risultato(result),
        reasoning_content=reasoning,
    ):
        _INFERENZA_DEGENERE.set(True)
        campione = (testo or reasoning or "")[:120]
        raise InferenzaDegenere(
            campione,
            finish_reason=finish_reason,
            unita=len(_unita_testuali(testo or "")),
            copertura=round(_copertura_ripetizione(_unita_testuali(testo or "")), 3),
        )
    # 2) Loop del modello: marca, spezza il tool-loop, non alzare il flag.
    if fine.casefold() != "length":
        return
    if not risposta_ripete(testo or "", reasoning=reasoning, argomenti=argomenti):
        return
    _segna_ripetizione(result, fine)
    _togli_tool_calls(result)

_PROVIDER_LOCALI = frozenset({"localrouter", "ollama"})
# Su righe proprie e senza NUL: coi NUL il modello PII lasciava in chiaro
# la prima parola del prompt (di solito il nome di chi scrive).
_SEPARATORE_PII = "\n\n<<<KAIROS_SEPARATORE_PII>>>\n\n"
_avviso_scudo_pii_emesso = False
_avviso_scudo_pii_lock = threading.Lock()
_ultima_chiamata_locale = 0.0
_riscaldamento_avviato = False
_riscaldamento_lock = threading.Lock()

db.register_ddl("""
CREATE TABLE IF NOT EXISTS kv_testa_stato (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    ultimo_scope TEXT NOT NULL DEFAULT '',
    firma_a TEXT NOT NULL DEFAULT ''
);
""")


def complete_role_accetta_testa() -> bool:
    """Compatibilità coi sostituti minimali usati da estensioni e test."""
    import inspect

    firma = inspect.signature(complete_role)
    return "tools" in firma.parameters or any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in firma.parameters.values()
    )

# Stato locale al turno/thread: il contratto storico di ``complete_role`` resta
# ("", ""), ma il solo confine web puo' distinguere quel vuoto da ogni altro.
_NO_MODEL_AVAILABLE: ContextVar[bool] = ContextVar(
    "kairos_no_model_available", default=False,
)


# Esito pubblicato al chiamante; non viene mai usato come ingresso dell'inferenza.
_ULTIMA_DIAGNOSI: ContextVar[tuple[bool, bool, str]] = ContextVar(
    "kairos_ultima_diagnosi", default=(False, False, ''),
)


@contextmanager
def _diagnosi_ruolo() -> Iterator[None]:
    """Isola i segnali operativi; pubblica solo l'esito della chiamata conclusa."""
    from kairos.extensions.daimones.core.hodegos import hodegos_protocollo
    from kairos.extensions.privacy import motore as outis

    variabili = [(_NO_MODEL_AVAILABLE, False), (outis.BLOCCO_CLOUD, False),
                 (hodegos_protocollo.ERRORE_STRUMENTI, '')]
    segni = [(var, var.set(valore)) for var, valore in variabili]
    try:
        yield
    finally:
        _ULTIMA_DIAGNOSI.set(tuple(var.get() for var, _ in variabili))
        for var, segno in reversed(segni):
            var.reset(segno)


def reset_no_model_signal() -> None:
    """Apre un turno cancellando eventuali esaurimenti del turno precedente."""
    _NO_MODEL_AVAILABLE.set(False)
    _ULTIMA_DIAGNOSI.set((False, False, ''))


def no_model_available() -> bool:
    """True se in questo turno una catena completa e' rimasta senza risposte."""
    return _ULTIMA_DIAGNOSI.get()[0]

# Marcatori di errore "transitorio": vale la pena provare il prossimo candidato.
_TRANSIENT_MARKERS = (
    "connection", "connect", "timeout", "timed out", "getaddrinfo", "blocked",
    "forbidden", "unavailable", "bad gateway", "gateway timeout", "overloaded",
    "rate limit", "429", "500", "502", "503", "504", "no route", "ssl",
    "exit", "broken pipe",
    # Cloudflare 52x/530 (tunnel del server locale giù, origin irraggiungibile) + errori
    # opachi di Agno: vanno trattati come transient → failover sul candidato dopo
    # (es. server locale spento/tunnel down → cloud), non far crashare la pipeline.
    "520", "521", "522", "523", "524", "525", "526", "527", "530",
    "tunnel", "1033", "host is", "unknown model error", "run status error",
    # binario provider non installato (es. CLI 'codex' assente sulla VPS): tratta
    # come provider non disponibile → failover al candidato dopo, non crash.
    "no such file or directory", "filenotfound",
)


class _CompletionText(str):
    """Testo con il motivo di chiusura conservato dal provider."""

    _kairos_finish_reason: str
    _kairos_system: str
    _kairos_ripetizione: bool

    def __new__(
        cls,
        value: str,
        finish_reason: str = "unknown",
        *,
        ripetizione: bool = False,
    ) -> "_CompletionText":
        instance = super().__new__(cls, value)
        instance._kairos_finish_reason = finish_reason
        instance._kairos_ripetizione = bool(ripetizione)
        return instance


def nota_pensiero_troncato(risposta: Any, motivo: str, limite: Any) -> None:
    """Records on the phase note whether this reply spent its cap on reasoning alone."""
    from kairos.core import gusci

    nota = gusci.PENSIERO_TRONCATO.get()
    if nota is None:
        return
    troncata = (
        str(motivo or "").casefold() in {"length", "max_tokens"}
        and not (getattr(risposta, "content", None) or "").strip()
        and bool(_reasoning_di(risposta))
        and not _ha_tool_calls_risultato(risposta)
    )
    nota["tetto"] = int(limite) if troncata and isinstance(limite, int) and limite > 0 else None


def riprova_pensiero_troncato(
    nota: dict, risposta: Any, rifai: Callable[[int], Any], dettaglio: str, *,
    forza_tetto_fase: bool,
) -> Any:
    """Retry at most two distinct parameter configurations without changing messages."""
    tetto = nota.pop("tetto", None)
    if not (config.RIPROVA_RAGIONAMENTO_TRONCATO and tetto
            and not (risposta or "").strip()):
        return risposta
    from kairos.core import guardia_uscita
    from kairos.extensions.daimones.core.hodegos import hodegos

    attempts = 0
    effort = None
    for step in config.REASONING_RETRY_STEPS:
        if attempts >= 2:
            break
        if step == "increase_cap":
            new_cap = min(tetto * 4, int(config.MAX_TOKENS_DEDALO))
            if new_cap <= tetto:
                continue
            tetto = new_cap
        elif step == "lower_effort":
            current = nota.get("reasoning_effort")
            if current == "low":
                continue
            effort = {"high": "medium", "medium": "low"}.get(current, "medium")
        attempts += 1
        step_detail = f"{step}:{effort if step == 'lower_effort' else tetto}"
        cap_token = (gusci.MAX_TOKENS_FASE.set(tetto)
                     if forza_tetto_fase or gusci.MAX_TOKENS_FASE.get() is not None else None)
        effort_token = hodegos.RETRY_REASONING_EFFORT.set(effort)
        nota.pop("tetto", None)
        if step == "increase_cap":
            guardia_uscita.scatto("router.ragionamento_troncato_riprova", dettaglio)
        try:
            risposta = rifai(tetto)
        except BaseException:
            guardia_uscita.scatto("router.ragionamento_scala", f"{dettaglio} {step_detail} error")
            raise
        finally:
            hodegos.RETRY_REASONING_EFFORT.reset(effort_token)
            if cap_token is not None:
                gusci.MAX_TOKENS_FASE.reset(cap_token)
        success = bool((risposta or "").strip())
        outcome = "success" if success else "empty"
        guardia_uscita.scatto("router.ragionamento_scala", f"{dettaglio} {step_detail} {outcome}")
        if success:
            guardia_uscita.scatto("router.ragionamento_scala_successo", f"{dettaglio} {step_detail} success")
            return risposta
        if not nota.pop("tetto", None):
            break
    return risposta


def _parse_response_with_finish_reason(self, provider_response, *args, **kwargs):
    """Conserva il finish_reason che Agno 2.x scarta dal ModelResponse."""
    from kairos.extensions.observability import registro, registro_modelli
    registro_modelli.risposta_grezza(self, provider_response)
    parsed = type(self)._parse_provider_response(
        self, provider_response, *args, **kwargs,
    )
    finish_reason = registro.fine_risposta(provider_response)
    if finish_reason is not None:
        provider_data = dict(getattr(parsed, "provider_data", None) or {})
        provider_data["finish_reason"] = str(finish_reason)
        parsed.provider_data = provider_data
    from kairos.core import gusci
    from kairos.extensions.observability import inferenze, traccia_gusci

    uso = getattr(provider_response, "usage", None)
    parametri = getattr(self, "request_params", None) or {}
    limite = (parametri.get("max_completion_tokens", getattr(self, "max_completion_tokens", None))
              or parametri.get("max_tokens", getattr(self, "max_tokens", None)))
    if getattr(self, "provider", "") == "LocalRouter" and gusci.MAX_TOKENS_FASE.get() is not None:
        limite = gusci.MAX_TOKENS_FASE.get()
    motivo = str(finish_reason or getattr(provider_response, "stop_reason", "") or "")
    traccia_gusci.registra_limite_chiamata({
        "modello": str(getattr(self, "id", "")),
        "predicted_n": getattr(uso, "completion_tokens", None) or getattr(uso, "output_tokens", None),
        "max_tokens": limite,
        "finish": "length" if motivo == "max_tokens" else motivo,
        "segnalibro": inferenze.corrente()[0] == "segnalibro_a",
    })
    nota_pensiero_troncato(parsed, motivo, limite)
    _controlla_risposta_degenere(
        parsed, getattr(parsed, "content", None) or "", str(finish_reason or ""),
    )
    from kairos.core import daimon
    daimon.ferma_se_troncate_in_fila(parsed, motivo)
    return parsed


REQUEST_SEED: ContextVar[int | None] = ContextVar("llm_request_seed", default=None)


def _retry_request_params(self: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
    """Change only request parameters and remember the effective effort for retries."""
    from kairos.extensions.daimones.core.hodegos import hodegos

    params = self._kairos_original_request_params(*args, **kwargs)
    provider = getattr(self, "_kairos_prefix", "") or str(getattr(self, "provider", "")).lower()
    params = hodegos.retry_request_params(params, provider)
    seed = REQUEST_SEED.get()
    if seed is not None:
        params = {**params, "seed": seed}
    note = gusci.PENSIERO_TRONCATO.get()
    if note is not None:
        body = params.get("extra_body") or {}
        note["reasoning_effort"] = (body.get("chat_template_kwargs") or {}).get(
            "reasoning_effort", body.get("reasoning_effort", params.get("reasoning_effort")),
        )
    return params


def _invoke_client_with_length_recovery(self: Any, *args: Any, **kwargs: Any) -> Any:
    """Recover a cut client-tool reply before Agno or a textual parser consumes it."""
    from agno.models.message import Message
    from kairos.core import client_tools

    reply = self._kairos_original_invoke(*args, **kwargs)
    if (client_tools.active() is None and not getattr(self, "_kairos_client_tools", False)) or not kwargs.get("tools"):
        return reply
    if (getattr(reply, "provider_data", None) or {}).get("finish_reason") not in {"length", "max_tokens"}:
        return reply
    # Reuse the thinking policy on a private copy; never change a cached model.
    retry = con_pensiero(self, False)
    if retry is self:
        retry = copy.copy(self)
    fields = {field.name for field in dataclasses.fields(self)} if dataclasses.is_dataclass(self) else set()
    for name, value in vars(self).items():
        if isinstance(value, MethodType) and value.__self__ is self:
            setattr(retry, name, MethodType(value.__func__, retry))
        elif name not in fields:
            setattr(retry, name, value)
    messages = args[0] if args else kwargs["messages"]
    messages.append(Message(role="user", content=(
        "The previous response hit the output limit. It was discarded and no tool was executed. "
        "Emit only one complete tool call with valid arguments, without analysis or commentary; "
        "if you cannot, give a short honest explanation.")))
    retry_kwargs = {**kwargs, "assistant_message": Message(role="assistant")}
    if args:
        retry_args = (messages, *args[1:])
    else:
        retry_args = ()
        retry_kwargs["messages"] = messages
    reply = retry._kairos_original_invoke(*retry_args, **retry_kwargs)
    unusable = (getattr(reply, "provider_data", None) or {}).get("finish_reason") in {"length", "max_tokens"}
    calls = []
    if not unusable:
        from jsonschema import ValidationError
        from kairos.extensions.hooks.model_artifacts import textual_tool_calls

        try:
            calls = reply.tool_calls or textual_tool_calls(str(reply.content or ""), kwargs["tools"])
            for call in calls:
                function = call["function"]
                definition = next(t["function"] for t in kwargs["tools"]
                                  if t["function"]["name"] == function["name"])
                client_tools.ClientValidator(definition["parameters"]).validate(json.loads(function["arguments"]))
            unusable = (len(calls) > 1 or any(not call.get("id") for call in calls)
                        or (not calls and not str(reply.content or "").strip()))
        except (RuntimeError, ValueError, KeyError, StopIteration, TypeError):
            unusable = True
        except ValidationError:
            unusable = True
    if unusable:
        reply.content = "I could not produce a complete tool call within the output limit. No action was executed for this reply."
        reply.tool_calls = []
        reply.provider_data = {**(reply.provider_data or {}), "finish_reason": "stop"}
    elif calls:
        reply.tool_calls = calls
        reply.content = None
    return reply


def _preserve_finish_reason(model: Any) -> Any:
    if (not getattr(model, "_kairos_finish_reason_checked", False)
            and hasattr(model, "_parse_provider_response")):
        model._parse_provider_response = MethodType(_parse_response_with_finish_reason, model)
        model._kairos_finish_reason_checked = True
        if callable(getattr(model, "invoke", None)):
            model._kairos_original_invoke = model.invoke
            model.invoke = MethodType(_invoke_client_with_length_recovery, model)
        if hasattr(model, "get_request_params"):
            model._kairos_original_request_params = model.get_request_params
            model.get_request_params = MethodType(_retry_request_params, model)
    from kairos.extensions.observability.registro_modelli import osserva_modello
    return osserva_modello(model)


def is_transient(exc: Exception) -> bool:
    """True se l'errore giustifica il passaggio al candidato successivo."""
    msg = f"{type(exc).__name__} {exc}".lower()
    return any(m in msg for m in _TRANSIENT_MARKERS)


def _pensiero_spegnibile_openrouter(nome: str) -> bool:
    """Solo dove il catalogo dichiara il ragionamento facoltativo e acceso di default.

    Senza catalogo non si manda niente, come prima del 25/09.
    Lettura via Hodegos ``catalogo`` (TTL 300 s; prima era cache eterna).
    """
    from kairos.extensions.daimones.core.hodegos import hodegos

    for riga in hodegos.catalogo("openrouter"):
        if riga.id == nome:
            ragionamento = riga.raw.get("reasoning") or {}
            return (ragionamento.get("mandatory") is False
                    and ragionamento.get("default_enabled") is True)
    return False


def con_pensiero(model: Any, acceso: bool | None, *,
                 supporta_template: bool = True, provider: str = "") -> Any:
    """Lo stesso modello, col ragionamento acceso o spento per QUESTA richiesta.
    Solo `True` lascia il pensiero acceso; `None` e `False` lo spengono.
    Per gpt-oss, che ragiona sempre, si richiede lo sforzo minimo (`low`).

    ## Perché due stati e non un tetto

    Fino al 16/08 qui c'era un tetto in token (`budget_pensiero`, tre gradini
    0/150/300) e un moltiplicatore per modello. Misurato su gemma, dieci
    formulazioni di promemoria × 3 giri per configurazione
   :

        tetto        token pensati (mediana)   promemoria salvato
        spento                   33                  0/18
        0 (troncato)             52                  1/17
        150                     211                  4/17
        300                     382                  6/18
        nessuno               1.197                 12/18   p=0,0003

    Il modello consuma **~1.200 token** per decidere di chiamare lo strumento:
    150 e 300 gli fanno pagare il ragionamento senza lasciarglielo finire. Il
    tetto intermedio non compra niente — o si pensa fino in fondo o non si pensa.

    ⚠️ **Lo zero era la trappola peggiore**: `budget_pensiero: 0` NON spegne il
    pensiero, lo **tronca** a metà. E il moltiplicatore valeva `0.0` su gemma,
    che è la produzione su tutti i ruoli: ogni turno, da quando il campo è
    collegato (11/08), è partito col ragionamento troncato e la manopola del
    router moltiplicata per zero.

    Lo spegnimento vero passa da `chat_template_kwargs: {"enable_thinking":
    false}`, che il gateway del server GPU inoltra dal 16/08. 33 token contro 52, ed
    è il più veloce di tutti i modi misurati.

    ## Quello che non c'è, di proposito

    Nessuna tabella per modello. Ne esisteva una (`PESO_PENSIERO`) ed è quella
    che ha prodotto lo `0.0`. Il bisogno di pensiero **non** è uguale fra
    modelli — sulle domande ellittiche («e l'anno scorso?») qwen3.6 passa da
    4/10 a 9/10 col pensiero, gemma fa 10/10 in entrambi i casi — ma gemma è la
    produzione su TUTTI i ruoli in `routing_chains`, e per un secondo modello i
    dati sono una classe sola. La tabella si rifà quando un secondo modello
    entra davvero in produzione, non prima.

    ## Trappole già pagate

    ⚠️ Si lavora su una **copia**: il modello arriva da `_cached_build`, che è
    condiviso fra turni e thread (il notturno gira mentre l'utente scrive).
    Scrivere sull'oggetto in cache lo farebbe colare nei turni degli altri — un
    turno di sfondo senza pensiero zittirebbe il turno dell'utente.

    ⚠️ I modelli Agno sono **dataclass**, non pydantic: niente `model_copy`. Una
    guardia `hasattr(model, "model_copy")` non fa niente **in silenzio**.

    ⚠️ Il campo giusto è **`extra_body`**: i `request_params` di Agno diventano
    argomenti Python di `Completions.create` e l'SDK solleva `unexpected
    keyword argument`. `extra_body` è l'unico che l'SDK fonde nel JSON.
    """
    if acceso or not dataclasses.is_dataclass(model):
        return model                       # acceso = nessun tetto, niente da dire
    if not any(campo.name == "extra_body" for campo in dataclasses.fields(model)):
        return model
    from kairos.extensions.daimones.core.hodegos import hodegos

    valori = hodegos.profilo(
        None, str(getattr(model, "id", "")), percorso="pensiero",
        provider=provider or getattr(model, "_kairos_prefix", ""),
        corpo=getattr(model, "extra_body", None), pensiero=acceso,
        template=supporta_template and getattr(model, "_kairos_template", True),
    ).valori
    if not valori:
        return model
    corpo = valori["extra_body"]
    copia = dataclasses.replace(model, extra_body=corpo)
    copia._kairos_prefix = getattr(model, "_kairos_prefix", provider)
    return copia


def build_model(model_id: str) -> Any:
    """Costruisce il modello Agno per un model_id con prefix-provider.
    Valido solo per provider Agno (build_model non None)."""
    from kairos.extensions.daimones.core.hodegos import hodegos
    hodegos.controlla_esclusivo(model_id)
    prefix, name = config.resolve_model_provider(model_id)
    if config.livello_sicurezza() == "blindato" and prefix not in _PROVIDER_LOCALI:
        raise RuntimeError("sicurezza blindata: modello cloud non disponibile")
    spec = registries.get_provider(prefix)
    if spec.build_model is None:
        raise RuntimeError(f"Provider '{prefix}' non espone un modello Agno")
    if prefix != "localrouter":
        from kairos.extensions.observability import inferenze

        inferenze.unpriced_model()
    model = spec.build_model(name)
    from kairos.extensions.daimones.core.hodegos import hodegos

    valori = hodegos.profilo(
        None, model_id, percorso="agno", provider=prefix,
        corpo=getattr(model, "extra_body", None),
        campi=frozenset(campo.name for campo in dataclasses.fields(model))
        if dataclasses.is_dataclass(model) else frozenset(),
    ).valori
    if valori:
        model = dataclasses.replace(model, **valori)
    model._kairos_template = prefix in {"localrouter", "ollama"}
    model._kairos_prefix = prefix
    _osserva_avanzamento(model)
    return model


# ─── Pool server locale multi-server ───
# Ogni server (config.localrouter_servers) ha il SUO lock single-flight (una
# GPU = una richiesta alla volta) e il suo stato. Un modello viene servito dal
# primo server del pool che lo OSPITA ed è libero: casa occupata + sara libera
# → si va su sara, il cloud resta l'ultima rete.
_LR_LOCKS: dict[str, threading.Lock] = {}
_LR_STATUS: dict[str, bool | None] = {}
_lr_meta_lock = threading.Lock()

def _lr_lock(name: str) -> threading.RLock:
    """Lock del server. RLock, non Lock: il daimon gira come TOOL dentro il turno
    L1, stesso thread, e deve poter rientrare nello slot che L1 tiene già aperto
    (con un Lock semplice si auto-bloccherebbe a ogni chiamata daimon)."""
    with _lr_meta_lock:
        return _LR_LOCKS.setdefault(name, threading.RLock())


# ─── Precedenza sul server locale ───
# Una GPU = un'inferenza alla volta, e il lock era non bloccante per tutti:
# vinceva chi arrivava primo. Misurato: il riassunto di sessione partiva 200 ms
# prima del turno, teneva il server GPU per 26s e il turno dell'utente veniva
# dichiarato 'unavailable' → escalato fuori dal locale (con la sua wiki dentro).
# Regola nuova: l'utente ASPETTA il lock; il lavoro di sfondo lo prende solo se
# è libero E se nessun utente sta aspettando.
_bg = threading.local()
_users_waiting = 0
_waiting_meta = threading.Lock()
_slot_tenuti = threading.local()


@contextmanager
def background() -> Iterator[None]:
    """Marca il thread come lavoro di sfondo: cede il server locale al turno utente."""
    prev = getattr(_bg, "on", False)
    _bg.on = True
    try:
        yield
    finally:
        _bg.on = prev


def is_background() -> bool:
    return bool(getattr(_bg, "on", False))


def _acquire_lr(lock: threading.RLock) -> bool:
    """Prende il lock del server secondo la precedenza del chiamante."""
    global _users_waiting
    if is_background():
        precedenza.controlla()
        return _users_waiting == 0 and lock.acquire(blocking=False)
    with _waiting_meta:
        _users_waiting += 1
    try:
        return lock.acquire(timeout=config.LR_LOCK_WAIT_S)
    finally:
        with _waiting_meta:
            _users_waiting -= 1


def _server_of(model: Any) -> str | None:
    """Il server del pool server locale dietro un modello già costruito, dal suo base_url.
    None se il modello non è del pool (cloud, ollama locale): niente slot."""
    base = str(getattr(model, "base_url", "") or "")
    if not base:
        return None
    for name, srv in config.localrouter_servers().items():
        if base.startswith(srv["base"]):
            return name
    return None


_avanzamento_invoke_lock = threading.Lock()


def _invoca_con_avanzamento(self, *args, **kwargs):
    """Ogni inferenza legge lo scope del chiamante, anche sui modelli in cache."""
    nome = str(getattr(self, "id", "modello")).rsplit("/", 1)[-1]
    avanzamento.segnala_corrente(f"chiedo a {nome}")
    prefix = getattr(self, "_kairos_prefix", "")
    if prefix and prefix not in _PROVIDER_LOCALI:
        livello = config.livello_sicurezza()
        if livello == "blindato":
            raise RuntimeError("sicurezza blindata: modello cloud unavailable")
        if livello == "protetto":
            from kairos.extensions.privacy.motore import invoca

            return invoca(self._kairos_invoke_avanzamento, *args, **kwargs)
    return self._kairos_invoke_avanzamento(*args, **kwargs)


def _osserva_avanzamento(model: Any) -> None:
    """Installa una sola volta l'osservatore, anche con run concorrenti."""
    with _avanzamento_invoke_lock:
        originale = getattr(model, "invoke", None)
        if not callable(originale) or hasattr(model, "_kairos_invoke_avanzamento"):
            return
        model._kairos_invoke_avanzamento = originale
        model.invoke = MethodType(_invoca_con_avanzamento, model)


def _avvisa_ripiego(precedente: str, prossimo: str) -> None:
    """Descrive il cambio di candidato senza esporre errori o richieste."""
    if precedente:
        _, prima = config.resolve_model_provider(precedente)
        _, dopo = config.resolve_model_provider(prossimo)
        avanzamento.segnala_corrente(
            f"{prima.rsplit('/', 1)[-1]} non risponde, provo {dopo.rsplit('/', 1)[-1]}"
        )


@contextmanager
def gpu_slot(model: Any) -> Iterator[None]:
    """Mette in fila sul server locale un run che NON passa da `_complete_localrouter`:
    L1 e i daimon costruiscono l'Agent da soli (`build_model`) e chiamavano
    `agent.run()` a lock spento, quindi risultavano invisibili — un job di
    sfondo trovava il server "libero" mentre l'utente ci stava sopra.

    Se lo slot non arriva entro l'attesa il run parte lo stesso: la coda vera
    la fa il server (`--parallel 1`), qui si decide solo la precedenza. Mai
    fermare il turno dell'utente per un lock."""
    _osserva_avanzamento(model)
    srv = _server_of(model)
    if srv is None:
        yield
        return
    lock = _lr_lock(srv)
    preso = _acquire_lr(lock)
    if not preso and is_background():
        raise precedenza.SfondoRimandato()
    if not preso:
        logger.info("server '%s' busy: run without slot (queued by the server)", srv)
    voce = [lock, preso]
    tenuti = _slot_tenuti.__dict__.setdefault("voci", [])
    tenuti.append(voce)
    try:
        yield
    finally:
        tenuti.remove(voce)
        if voce[1]:
            lock.release()


@contextmanager
def slot_ceduto() -> Iterator[None]:
    """A run parked on an external party (a client executing a tool) lends its server slots meanwhile.

    On return the slot is taken back with the usual precedence; if it does not arrive in time the run
    goes on without it, as `gpu_slot` does.
    """
    voci = [voce for voce in getattr(_slot_tenuti, "voci", []) if voce[1]]
    for voce in reversed(voci):
        voce[0].release()
        voce[1] = False
    try:
        yield
    finally:
        for voce in voci:
            voce[1] = _acquire_lr(voce[0])


def _lr_models(name: str, base: str, key: str) -> set[str]:
    """Modelli ospitati dal server (cache TTL via Hodegos). Vuoto se irraggiungibile.

    ``base``/``key`` restano nella firma per i chiamanti storici; Hodegos legge
    dal pool per ``name`` (stessi valori che passano ``_lr_candidates``).
    """
    del base, key  # risolti dal pool in hodegos.catalogo
    from kairos.extensions.daimones.core.hodegos import hodegos

    return {m.id for m in hodegos.catalogo("localrouter", server=name)}


def _lr_candidates(model_name: str) -> list[tuple[str, str, str]]:
    """(nome, base, key) dei server che ospitano il modello, in ordine di pool.
    Se nessun catalogo risponde, torna l'intero pool (si tenta comunque)."""
    servers = config.localrouter_servers()
    hosting = [(n, s["base"], s["key"]) for n, s in servers.items()
               if model_name in _lr_models(n, s["base"], s["key"])]
    return hosting or [(n, s["base"], s["key"]) for n, s in servers.items()]


def complete_on_server(server: str, model_name: str, prompt: str, system: str = "",
                       images: list[str] | None = None) -> str:
    """Come complete_one, ma PINNATO a un server specifico del pool: niente
    failover dinamico su chi risponde prima. Serve al collaudo per confrontare
    hardware diversi (es. due GPU diverse) sullo STESSO modello, deterministico."""
    from kairos.extensions.providers.localrouter import build_model_for

    srv = config.localrouter_servers().get(server)
    if not srv:
        raise RuntimeError(f"server '{server}' not in the pool")
    return _run_agno(build_model_for(srv["base"], srv["key"], model_name), prompt, system, images)


def localrouter_last_online() -> bool | None:
    """True se ALMENO un server locale ha risposto all'ultima richiesta vera;
    False se tutti falliti; None se mai provato. (Compat chiamanti singolari.)"""
    if not _LR_STATUS:
        return None
    vals = list(_LR_STATUS.values())
    if any(v is True for v in vals):
        return True
    return False if any(v is False for v in vals) else None


def localrouter_status() -> dict[str, bool | None]:
    """Stato per server: {nome: True/False/None} dall'ultima richiesta reale."""
    return dict(_LR_STATUS)


#: Separatore fra un guscio e l'altro dentro il `system`. Chi compone i gusci
#: può usarlo per dire al provider dove finisce uno e comincia il successivo;
#: chi passa una stringa normale non se ne accorge.
SEPARATORE_GUSCI = "\n<<<GUSCIO>>>\n"
#: Sul locale il materiale dopo A viaggia come messaggi user (vedi
#: `gusci_in_messaggi`): l'etichetta dice al modello che non e' una richiesta.
ETICHETTA_MATERIALE = "[MATERIAL — not a request: the task is at the bottom]"
def gusci_in_messaggi(model: Any, system: str) -> tuple[str, list[Any] | None]:
    """Sul modello locale ogni guscio diventa un messaggio: A system, poi B, B1, C0…

    Schema del 30/09, misurato con la sonda:
    il server lascia i segnalibri della KV all'inizio dell'ultimo messaggio, e
    i confini fra messaggi non cambiano quando se ne accoda un altro. Con i
    gusci in un solo system il pezzo nuovo cambiava l'ultima riga di quello
    prima e la fase ripartiva da A; a messaggi ogni fase calcola solo il suo
    pezzo nuovo e il suo compito (8.196 riusati, 483 calcolati). Il testo e'
    lo stesso: cambiano solo i confini. Fuori dal locale i gusci tornano una
    stringa sola.
    """
    if SEPARATORE_GUSCI not in (system or ""):
        return system, None
    pezzi = [p.strip() for p in system.split(SEPARATORE_GUSCI) if p.strip()]
    if not getattr(model, "kairos_gusci_in_messaggi", False):
        return "\n\n".join(pezzi), None
    from agno.models.message import Message

    # Misurato il 30/09 sul server GPU, con gli strumenti (che ci sono sempre):
    # - il template di qwen tiene SOLO il primo system: gli altri spariscono
    #   (la «parola segreta» in un secondo system non la vede, e i token non
    #   crescono aggiungendo C);
    # - da assistant il modello li prende per cose dette da lui e ne imita il
    #   formato («=== RISULTATO CICLO 2 ===» invece di lavorare);
    # - da user si vedono e vanno in cache, ma senza etichetta sembravano
    #   parole di chi scrive (Dedalo ripeteva «[registro del lavoro…]»).
    # Quindi user, con un'etichetta fissa che dice cos'e' (fissa: non rompe la
    # cache). Il compito in fondo porta la sua etichetta (`_compito`).
    return pezzi[0], [
        Message(role="user", content=f"{ETICHETTA_MATERIALE}\n{p}") for p in pezzi[1:]
    ]


def _marca_i_gusci(model: Any, system: str) -> str:
    """Se il system arriva a pezzi, li dichiara al provider come blocchi cachabili.

    I gusci sono già ordinati dal stabile al volatile (A, B, C): dare al
    fornitore un confine per ognuno significa che A resta caldo per chiunque,
    A+B per quell'utente, A+B+C finché non cambia il compito. Misurato il
    16/09 su claude-sonnet-4.6: 3.799 → 3.110 → 2.465 token riusati a seconda
    di cosa cambia.

    Il separatore è `SEPARATORE_GUSCI`. Chi non lo usa non cambia di una
    virgola: torna la stessa stringa di prima. Chi lo usa ma parla con un
    provider senza blocchi (OpenAI e DeepSeek cacheano da soli, il locale ha la
    KV-cache) lo vede ricomposto in stringa, che è esattamente ciò che serve.
    """
    if SEPARATORE_GUSCI not in (system or ""):
        return system
    pezzi = [p for p in system.split(SEPARATORE_GUSCI) if p.strip()]
    try:
        from agno.models.anthropic import SystemPromptBlock
    except ImportError:
        return "\n\n".join(pezzi)
    if not hasattr(model, "system_prompt_blocks"):
        return "\n\n".join(pezzi)
    # ⚠️ Anthropic tiene quattro breakpoint: i gusci sono tre, il quarto resta
    # libero. Marcare più spesso non conviene — ogni marcatura è anche una
    # scrittura, pagata 1,25× (misurato il 16/09).
    model.system_prompt_blocks = [
        SystemPromptBlock(text=pezzo, cache=True) for pezzo in pezzi[:4]
    ]
    return ""


def blocchi_con_cache(system: str) -> list[dict[str, Any]]:
    """Il system diviso nei confini stabili, con `cache_control` su ogni pezzo.

    Per i fornitori che cacheano solo se glielo chiedi (Anthropic, Gemini via
    OpenRouter). I confini sono i gusci se arriva `SEPARATORE_GUSCI`; se no,
    la fine del Guscio A, che `context.con_guscio_a` mette sempre in testa: A
    resta caldo per chiunque, il resto finche' non cambia. Il testo non si
    tocca: concatenati, i pezzi rifanno il system di prima.

    ⚠️ Anthropic tiene al massimo quattro breakpoint: si marcano i primi
    quattro pezzi. Sotto la soglia minima del fornitore il marcatore e'
    ignorato senza errore; qui non la si conosce, quindi non si filtra.
    """
    if SEPARATORE_GUSCI in system:
        pezzi = [p for p in system.split(SEPARATORE_GUSCI) if p.strip()]
    else:
        from kairos.core import context

        a = context.guscio_a()
        resto = system[len(a):] if system.startswith(a) else ""
        pezzi = [a, resto] if resto.strip() else [system]
    return [
        {"type": "text", "text": pezzo,
         **({"cache_control": {"type": "ephemeral"}} if i < 4 else {})}
        for i, pezzo in enumerate(pezzi)
    ]


def prosegui_agno(agent: Any, messaggi: list[Any], **kwargs: Any) -> Any:
    """Rimanda la conversazione esatta, senza reinserire system o additional_input."""
    system = getattr(agent, "system_message", None)
    aggiuntivi = getattr(agent, "additional_input", None)
    build_context = getattr(agent, "build_context", True)
    agent.system_message, agent.additional_input, agent.build_context = None, None, False
    try:
        return agent.run(messaggi, **kwargs)
    finally:
        agent.system_message, agent.additional_input, agent.build_context = system, aggiuntivi, build_context


def _rispondi_a_strumenti_vietati(agent: Any, result: Any, **kwargs: Any) -> Any:
    """Delega a Hodegos la ripresa del protocollo dopo strumenti vietati."""
    from kairos.extensions.daimones.core.hodegos.hodegos_protocollo import rispondi_a_strumenti_vietati

    return rispondi_a_strumenti_vietati(agent, result, **kwargs)


def _run_agno(model: Any, prompt: str, system: str,
              images: list[str] | None, *, tools: list[Any] | None = None,
              tool_choice: str | None = None,
              messaggi_prima: list[Any] | None = None,
              prompt_nel_tool: bool = False) -> str:
    """Un run Agno su un modello già costruito. Solleva su status error."""
    from kairos.core import ingresso
    from kairos.extensions.observability import traccia_gusci

    _preserve_finish_reason(model)
    system_effettivo = system
    if SEPARATORE_GUSCI in (system or ""):
        system_effettivo = "\n\n".join(
            pezzo for pezzo in system_effettivo.split(SEPARATORE_GUSCI) if pezzo.strip()
        )
    messaggi = None
    if messaggi_prima is not None:
        system = ""
    elif getattr(model, "kairos_gusci_in_messaggi", False):
        system, messaggi = gusci_in_messaggi(model, system)
    else:
        system = _marca_i_gusci(model, system)
    agent = Agent(
        model=model,
        system_message=system or None,
        additional_input=messaggi,
        tools=tools,
        tool_choice=tool_choice,
    )
    agno_images = None
    if images:
        from agno.media import Image
        agno_images = [Image(filepath=p) for p in images]
    def _finish_reason(result: Any) -> str:
        provider_data = getattr(result, "model_provider_data", None) or {}
        return str(provider_data.get("finish_reason") or "unknown")

    _osserva_avanzamento(model)
    with (
        ingresso.gestisci_letture(agent, getattr(model, "_kairos_guscio", "llm")),
        traccia_gusci.cattura_testa_agno(agent.model) as testa_strumenti,
    ):
        if messaggi_prima is None:
            result = agent.run(prompt, images=agno_images)
        else:
            from agno.models.message import Message
            prima = list(messaggi_prima)
            if prompt_nel_tool and prima and getattr(prima[-1], "role", None) == "tool":
                ultimo = prima[-1].model_copy(deep=True)
                ultimo.content = f"{ultimo.content}\n\n{prompt}"
                prima[-1] = ultimo
                result = agent.run(prima, images=agno_images)
            elif prompt_nel_tool and prima and getattr(prima[-1], "tool_calls", None):
                # 08/10, sonda sulla GPU locale: il Ciclope dentro una chiamata di Dedalo
                # (l'ultimo messaggio e' la chiamata a uno strumento). Come messaggio
                # user il template di qwen riscrive gli assistant precedenti: 1.049
                # token ripresi e 12.216 ricalcolati (22 s); come risposta allo
                # strumento 13.063 ripresi e 368 ricalcolati (0,8 s). R6b.
                chiamate = list(prima[-1].tool_calls or [])
                for indice, chiamata in enumerate(chiamate):
                    ultima = indice == len(chiamate) - 1
                    prima.append(Message(
                        role="tool",
                        tool_call_id=(chiamata or {}).get("id"),
                        content=prompt if ultima else "[not executed: the Ciclope is watching the run]",
                    ))
                result = agent.run(prima, images=agno_images)
            else:
                result = agent.run(
                    [*prima, Message(role="user", content=prompt)],
                    images=agno_images,
                )
        # I2: Agno puo' convertire l'eccezione del parser in RunOutput di errore.
        if inferenza_degenere_rilevata():
            raise InferenzaDegenere()
        # Loop gia' marcato in parse: niente seconda passata. Altrimenti
        # controlla ancora (RunOutput senza passare dal parser wrappato).
        if not risposta_ha_ripetizione(result):
            _controlla_risposta_degenere(
                result,
                (getattr(result, "content", None) or "").strip(),
                _finish_reason(result),
            )
        if (
            config.CONTINUA_TRONCATE
            and _finish_reason(result) == "length"
            and not risposta_ha_ripetizione(result)
        ):
            parziale = (getattr(result, "content", None) or "").strip()
            reasoning = _reasoning_di(result)
            argomenti = _argomenti_tool_di(result)
            if parziale and not risposta_ripete(
                parziale, reasoning=reasoning, argomenti=argomenti,
            ):
                logger.warning("complete_role: truncated answer, requesting the continuation")
                from agno.models.message import Message

                corsa = list(getattr(result, "messages", None) or [])
                if not corsa:
                    base = list(messaggi_prima or [])
                    if not base:
                        base.append(Message(role="user", content=prompt))
                    corsa = base
                if not corsa or getattr(corsa[-1], "role", None) != "assistant":
                    corsa = [*corsa, Message(role="assistant", content=parziale)]
                seguito = prosegui_agno(agent, corsa, images=agno_images)
                if "error" in str(getattr(seguito, "status", "")).lower():
                    raise ProviderError(seguito.content or "run status error")
                testo_seguito = getattr(seguito, "content", None) or ""
                if (
                    parziale
                    and testo_seguito.strip()
                    and not testo_seguito.strip().startswith(parziale[:200])
                ):
                    # La giuntura e' interna al testo generato, anche a un file:
                    # spazi e newline del parziale fanno parte del contenuto.
                    seguito.content = (getattr(result, "content", None) or "") + testo_seguito
                result = seguito
                _controlla_risposta_degenere(
                    result,
                    (getattr(result, "content", None) or "").strip(),
                    _finish_reason(result),
                )
        if tool_choice == "none" and _finish_reason(result) == "tool_calls":
            result = _rispondi_a_strumenti_vietati(agent, result, images=agno_images)
    from kairos.extensions.observability import inferenze
    inferenze.accumula_run(result, "complete_role")
    # Agno non solleva sugli errori provider: li segnala in status.
    if "error" in str(getattr(result, "status", "")).lower():
        raise ProviderError(result.content or "run status error")
    finish_reason = _finish_reason(result)
    ripete = risposta_ha_ripetizione(result)
    testo = _CompletionText(
        (result.content or "").strip(), finish_reason, ripetizione=ripete,
    )
    testo._kairos_system = system_effettivo
    testo._kairos_testa_strumenti = testa_strumenti
    if messaggi_prima is not None:
        testo._kairos_messages = [m.model_copy(deep=True) for m in (getattr(result, "messages", None) or [])]
    return testo


def _modello_locale_di_produzione() -> str | None:
    """Primo candidato locale del ruolo usato dal motore; None su un'installazione solo cloud."""
    from kairos.extensions.daimones.core.hodegos import hodegos

    return next((m for m in hodegos.catena("local") if _e_locale(m)), None)


def _modello_gpu_di_produzione() -> tuple[str, str, str] | None:
    """(modello LocalRouter, base, chiave) solo se il server GPU lo ospita."""
    model_id = _modello_locale_di_produzione()
    if model_id is None:
        return None
    prefix, model_name = config.resolve_model_provider(model_id)
    if prefix != "localrouter":
        return None
    servers = config.localrouter_servers()
    nome = config.SERVER_GPU or next(iter(servers), "")
    server = servers.get(nome)
    if not server:
        return None
    if model_name not in _lr_models(nome, server["base"], server["key"]):
        return None
    return model_name, server["base"], server["key"]


def _post_localrouter_kv(
    base: str, path: str, key: str, *, json: dict[str, Any],
) -> dict[str, Any]:
    import httpx

    headers = dict(config.client_headers_locale())
    key = (key or "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    risposta = httpx.post(
        base + path,
        headers=headers,
        json=json,
        timeout=120.0,
    )
    risposta.raise_for_status()
    corpo = risposta.json()
    return corpo if isinstance(corpo, dict) else {"content": corpo}


def _tools_openai(tools: list[Any]) -> list[dict[str, Any]]:
    from agno.tools.function import Function

    return [
        {"type": "function", "function": (
            tool if isinstance(tool, Function) else Function.from_callable(tool)
        ).to_dict()}
        for tool in tools
    ]


def fotografia_testa(action: str, *, testa: str) -> bool:
    """Salva/ripristina A sul solo modello locale di produzione del server GPU."""
    import os

    if os.environ.get("KAIROS_FOTOGRAFIA_A", "1").strip().lower() in {
        "0", "off", "false", "no",
    }:
        return False
    try:
        destinazione = _modello_gpu_di_produzione()
        if destinazione is None or action not in {"save", "restore"}:
            return False
        model, base, key = destinazione
        _post_localrouter_kv(
            base, "/v1/kv/slot", key,
            # Un file per versione di A: produzione, banco e teatro condividono il
            # server GPU con A diverse, e col nome fisso ognuno ripristinava quella di
            # un altro (28/09: cambio utente del banco sempre a cache 0).
            # ponytail: i file restano sul server GPU, uno per A mai vista; pulizia se il disco pesa.
            json={"model": model, "azione": action,
                  "nome": f"kairos-testa-{_firma_testa(testa)[:16]}.bin"},
        )
        logger.info("prefix snapshot %s done", action)
        return True
    except Exception as exc:
        logger.warning("prefix snapshot %s failed: %s", action, type(exc).__name__)
        return False


def _firma_testa(testa: str) -> str:
    import hashlib

    return hashlib.sha256(testa.encode("utf-8")).hexdigest()


def _leggi_stato_fotografia() -> tuple[str, str]:
    try:
        with db.connect() as conn:
            riga = conn.execute(
                "SELECT ultimo_scope, firma_a FROM kv_testa_stato WHERE id=1"
            ).fetchone()
    except Exception:
        return "", ""
    return (str(riga[0]), str(riga[1])) if riga else ("", "")


def registra_scope_fotografia(scope: str, testa: str, *, salvata: bool = False) -> None:
    """Registra ultimo scope e, solo dopo save riuscito, la firma del file."""
    try:
        with db.connect() as conn:
            if salvata:
                conn.execute(
                    "INSERT INTO kv_testa_stato (id, ultimo_scope, firma_a) VALUES (1, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET ultimo_scope=excluded.ultimo_scope, "
                    "firma_a=excluded.firma_a",
                    (scope, _firma_testa(testa)),
                )
            else:
                conn.execute(
                    "INSERT INTO kv_testa_stato (id, ultimo_scope, firma_a) VALUES (1, ?, '') "
                    "ON CONFLICT(id) DO UPDATE SET ultimo_scope=excluded.ultimo_scope",
                    (scope,),
                )
    except Exception as exc:
        logger.warning("prefix snapshot state not recorded: %s", type(exc).__name__)


def prepara_fotografia_testa(scope: str, testa: str) -> None:
    """Ripristina A al cambio scope; ogni errore degrada al turno normale."""
    import os

    if os.environ.get("KAIROS_FOTOGRAFIA_A", "1").strip().lower() in {
        "0", "off", "false", "no",
    } or _modello_gpu_di_produzione() is None:
        return
    ultimo_scope, firma_salvata = _leggi_stato_fotografia()
    firma = _firma_testa(testa)
    if firma_salvata != firma:
        scalda_testa()
        return
    if ultimo_scope and ultimo_scope != scope and not fotografia_testa("restore", testa=testa):
        scalda_testa()


def segnalibro_di_a(testa: str, ctx: Any) -> bool:
    """A inizio turno: una chiamata vera minima su A, perche' A sia sempre in cache.

    Il server tiene al massimo 32 segnalibri per slot: dopo le decine di
    chiamate di Dedalo quello alla fine di A usciva, e l'orientamento di un
    utente diverso (B diverso) ricalcolava tutto — Labirinto E del 30/09: 10
    ingressi su 13 a zero, ~9.500 token. Il segnalibro lo lascia solo una
    richiesta il cui ULTIMO messaggio comincia subito dopo A (sonda del 30/09):
    A nel system e un punto come messaggio. Se c'e' gia', costa pochi token.
    Solo modello locale; non propaga mai errori.
    """
    import os

    if os.environ.get("KAIROS_SEGNALIBRO_A", "1").strip().lower() in {
        "0", "off", "false", "no",
    }:
        return False
    try:
        from kairos.core import context
        from kairos.extensions.observability import inferenze

        # Stessa guardia della fotografia di A: solo se il server GPU ospita davvero
        # il modello (nei test e senza rete non si chiama niente).
        destinazione = _modello_gpu_di_produzione()
        if destinazione is None:
            return False
        nome = destinazione[0]
        with inferenze.etichetta("segnalibro_a"):
            _complete_localrouter(
                nome, ".", testa, None, max_tokens=1,
                tools=context.strumenti_di_testa(ctx), tool_choice="none",
            )
        return True
    except Exception as exc:
        logger.warning("shell A bookmark failed: %s", type(exc).__name__)
        return False


def scalda_testa() -> bool:
    """Scalda Guscio A e schemi sul modello locale; non propaga mai errori."""
    import os

    if os.environ.get("KAIROS_SCALDA_TESTA", "1").strip().lower() in {
        "0", "off", "false", "no",
    }:
        return False
    try:
        from kairos.core import context
        from kairos.core.schemas import UserContext

        ctx = UserContext("riscaldamento", access="bambino", memory_scope="riscaldamento")
        if _modello_locale_di_produzione() is None:
            # Installazione solo cloud: non c'e' niente da scaldare, non e' un guasto.
            logger.info("prefix warm-up skipped: no local model")
            return False
        destinazione = _modello_gpu_di_produzione()
        if destinazione is None:
            logger.warning("prefix warm-up failed: model on the GPU server unavailable")
            return False
        model, base, key = destinazione
        testa = context.guscio_a()
        _post_localrouter_kv(
            base, "/v1/kv/prefisso", key,
            json={
                "model": model,
                "messages": [{"role": "system", "content": testa}],
                "tools": _tools_openai(context.strumenti_di_testa(ctx)),
                # Il template di qwen toglie l'a capo finale del system: col
                # testo intero `fino_a` non si ritrova e il server GPU risponde 502.
                "fino_a": testa.rstrip(),
            },
        )
        if not fotografia_testa("save", testa=testa):
            return False
        ultimo_scope, _ = _leggi_stato_fotografia()
        registra_scope_fotografia(ultimo_scope, testa, salvata=True)
        logger.info("prefix warm-up done")
        return True
    except Exception as exc:
        logger.warning("prefix warm-up failed: %s", type(exc).__name__)
        return False


def _secondi_dall_ultima_inferenza() -> float | None:
    """Da `inferenze_dettaglio`, che scrivono TUTTI i processi (web, bot, job).

    ⚠️ Non basta un contatore in memoria: web e bot sono due processi, e
    l'orientamento non passa da `complete_one`. Riscaldare in mezzo a una catena
    di daimon butterebbe fuori la cache della catena.
    """
    from kairos.core import db

    try:
        with db.connect() as conn:
            riga = conn.execute(
                "SELECT (julianday('now','localtime') - julianday(MAX(quando))) * 86400 "
                "FROM inferenze_dettaglio"
            ).fetchone()
    except Exception:
        return None
    return float(riga[0]) if riga and riga[0] is not None else None


def scalda_testa_se_inattiva(secondi: float = 600.0) -> bool:
    """Scalda solo dopo un intervallo senza chiamate locali del motore."""
    if _ultima_chiamata_locale and time.monotonic() - _ultima_chiamata_locale < secondi:
        return False
    trascorsi = _secondi_dall_ultima_inferenza()
    if trascorsi is not None and trascorsi < secondi:
        return False
    return scalda_testa()


def avvia_riscaldamento() -> None:
    """Avvia una sola chiamata di riscaldamento senza bloccare il servizio."""
    global _riscaldamento_avviato
    with _riscaldamento_lock:
        if _riscaldamento_avviato:
            return
        _riscaldamento_avviato = True
    threading.Thread(
        target=scalda_testa,
        name="kairos-scalda-testa",
        daemon=True,
    ).start()


def _with_max_tokens(model: Any, max_tokens: int | None) -> Any:
    """Applica un budget per-chiamata senza cambiare il default del provider."""
    if max_tokens is not None and hasattr(model, "max_tokens"):
        model.max_tokens = max_tokens
    return model


def _complete_localrouter(model_name: str, prompt: str, system: str,
                          images: list[str] | None, max_tokens: int | None = None,
                          senza_pensiero: bool = True, *,
                          tools: list[Any] | None = None,
                          tool_choice: str | None = None,
                          messaggi_prima: list[Any] | None = None) -> str:
    """Prova i server del pool che ospitano il modello, in ordine: il primo
    LIBERO e funzionante vince. Chi aspetta e chi cede lo decide `_acquire_lr`
    (turno utente vs sfondo). Tutti occupati/rotti → solleva 'unavailable'
    (transient: la cascata passa al cloud)."""
    global _ultima_chiamata_locale
    _ultima_chiamata_locale = time.monotonic()
    from kairos.extensions.providers.localrouter import build_model_for

    cands = _lr_candidates(model_name)
    if not cands:
        raise RuntimeError("nessun server locale configurato: unavailable")
    last_exc: Exception | None = None
    for srv, base, key in cands:
        lock = _lr_lock(srv)
        if not _acquire_lr(lock):
            if is_background():
                raise precedenza.SfondoRimandato()
            last_exc = RuntimeError(f"server '{srv}' occupato: unavailable")
            continue
        try:
            model = _with_max_tokens(
                build_model_for(base, key, model_name), max_tokens)
            if images:
                # La vista col proiettore CPU richiede piu' tempo del testo.
                model.timeout = 300.0
            if senza_pensiero:
                model = con_pensiero(model, False, supporta_template=True)
            testa_kwargs = {}
            if tools is not None:
                testa_kwargs["tools"] = tools
            if tool_choice is not None:
                testa_kwargs["tool_choice"] = tool_choice
            if messaggi_prima is not None:
                testa_kwargs["messaggi_prima"] = messaggi_prima
            out = _run_agno(model, prompt, system, images, **testa_kwargs)
            _LR_STATUS[srv] = True
            if srv != cands[0][0]:
                logger.info("localrouter: '%s' served by '%s'", model_name, srv)
            return out
        except Exception as exc:
            _LR_STATUS[srv] = False
            last_exc = exc
            if not is_transient(exc):
                raise
        finally:
            lock.release()
    raise last_exc or RuntimeError("pool server locale esaurito: unavailable")


def complete_one(model_id: str, prompt: str, system: str = "",
                 images: list[str] | None = None, *,
                 max_tokens: int | None = None,
                 senza_pensiero: bool = True,
                 tools: list[Any] | None = None,
                 tool_choice: str | None = None,
                 messaggi_prima: list[Any] | None = None) -> str:
    """Una risposta da UN modello. Agno o complete diretto. Solleva su errore.

    images: lista di path a immagini locali (per i modelli con vision)."""
    def chiama(tetto: int | None) -> str:
        return _complete_one(
            model_id, prompt, system, images, max_tokens=tetto,
            senza_pensiero=senza_pensiero, tools=tools, tool_choice=tool_choice,
            messaggi_prima=messaggi_prima,
        )

    # Own note: a phase around this call does not retry it a second time.
    nota: dict = {}
    segno = gusci.PENSIERO_TRONCATO.set(nota)
    try:
        return riprova_pensiero_troncato(
            nota, chiama(max_tokens), chiama, model_id, forza_tetto_fase=False,
        )
    finally:
        gusci.PENSIERO_TRONCATO.reset(segno)


def _complete_one(model_id: str, prompt: str, system: str,
                  images: list[str] | None, *,
                  max_tokens: int | None,
                  senza_pensiero: bool,
                  tools: list[Any] | None,
                  tool_choice: str | None,
                  messaggi_prima: list[Any] | None) -> str:
    from kairos.extensions.observability import inferenze, traccia_gusci

    iniziato = time.perf_counter()
    segnalibro = inferenze.segnalibro()
    risposta = ""
    mappa_pii: dict[str, str] = {}
    try:
        from kairos.extensions.daimones.core.hodegos import hodegos
        hodegos.controlla_esclusivo(model_id)
        prefix, name = config.resolve_model_provider(model_id)
        if config.livello_sicurezza() == "blindato" and prefix not in _PROVIDER_LOCALI:
            raise RuntimeError("sicurezza blindata: modello cloud unavailable")
        testa_kwargs = {}
        if tools is not None:
            testa_kwargs["tools"] = tools
        if tool_choice is not None:
            testa_kwargs["tool_choice"] = tool_choice
        if prefix != "localrouter":
            inferenze.unpriced_model()
        if prefix == "localrouter":
            if messaggi_prima is not None:
                testa_kwargs["messaggi_prima"] = messaggi_prima
            risposta = _complete_localrouter(
                name, prompt, system, images, max_tokens, senza_pensiero,
                **testa_kwargs,
            )
        else:
            spec = registries.get_provider(prefix)
            if spec.complete is not None:
                if messaggi_prima is not None:
                    raise RuntimeError(
                        "the text provider does not keep messages: unavailable"
                    )
                avanzamento.segnala_corrente(f"chiedo a {name.rsplit('/', 1)[-1]}")
                if (config.livello_sicurezza() == "protetto"
                        and prefix not in _PROVIDER_LOCALI):
                    from kairos.extensions.privacy.motore import Trasporto

                    trasporto = Trasporto()
                    system = trasporto.proteggi(system)
                    prompt = trasporto.proteggi(prompt)
                    mappa_pii = trasporto.mappa
                risposta = spec.complete(name, prompt, system, images or []).strip()
            else:
                model = _with_max_tokens(spec.build_model(name), max_tokens)
                model._kairos_prefix = prefix
                if senza_pensiero:
                    model = con_pensiero(
                        model, False,
                        supporta_template=prefix in {"localrouter", "ollama"},
                        provider=prefix,
                    )
                if messaggi_prima is not None:
                    testa_kwargs["messaggi_prima"] = messaggi_prima
                risposta = _run_agno(model, prompt, system, images, **testa_kwargs)
        if mappa_pii:
            risposta = _ripristina_risposta(risposta, mappa_pii)
        return risposta
    finally:
        traccia_gusci.registra(
            modello=model_id,
            system=str(getattr(risposta, "_kairos_system", system)),
            istruzione=prompt,
            risposta=str(risposta),
            ms=(time.perf_counter() - iniziato) * 1000,
            inferenza=inferenze.dopo(segnalibro),
            testa_strumenti=getattr(risposta, "_kairos_testa_strumenti", None),
            pensiero=not senza_pensiero,
            segnaposti_pii=len(mappa_pii),
            finish_reason=getattr(risposta, "_kairos_finish_reason", "unknown"),
        )


def proteggi_testi_cloud(
    prompt: str, system: str,
) -> tuple[str, str, dict[str, str]]:
    """Anonimizza system e prompt insieme, così condividono la stessa mappa."""
    pii_locale = _components.component('pii_locale', _placeholders)

    if not pii_locale.disponibile():
        global _avviso_scudo_pii_emesso
        with _avviso_scudo_pii_lock:
            if not _avviso_scudo_pii_emesso:
                logger.warning("PII shield unavailable")
                _avviso_scudo_pii_emesso = True
        raise RuntimeError("PII shield unavailable: unavailable")
    protetto, mappa = pii_locale.anonimizza(system + _SEPARATORE_PII + prompt)
    users = _components.component('users')

    alias_assistente = {alias.casefold() for alias in users.assistant_aliases()}
    da_lasciare = {
        segnaposto: valore
        for segnaposto, valore in mappa.items()
        if segnaposto.lstrip("[").split("_", 1)[0].upper()
        in config.PII_TAG_NON_COPERTI
        or valore.casefold() in alias_assistente
    }
    if da_lasciare:
        protetto = pii_locale.ripristina(protetto, da_lasciare)
        mappa = {k: v for k, v in mappa.items() if k not in da_lasciare}
    system_protetto, separatore, prompt_protetto = protetto.partition(_SEPARATORE_PII)
    if not separatore:
        # Fail-closed come col modello assente: in chiaro al cloud non si manda.
        raise RuntimeError("scudo PII: separatore perso: unavailable")
    return prompt_protetto, system_protetto, mappa


def _ripristina_risposta(risposta: str, mappa: dict[str, str]) -> str:
    """Ripristina l'output conservando i metadati usati dal fallback."""
    pii_locale = _components.component('pii_locale', _placeholders)

    testo = pii_locale.ripristina(str(risposta), mappa)
    if isinstance(risposta, _CompletionText):
        ripristinata = _CompletionText(
            testo, getattr(risposta, "_kairos_finish_reason", "unknown"),
        )
        ripristinata._kairos_system = getattr(risposta, "_kairos_system", "")
        return ripristinata
    return testo


def _e_locale(model_id: str) -> bool:
    """Il modello gira su hardware nostro (server locale o VPS)? Tutto il resto — cloud,
    abbonamenti CLI — è 'fuori' e non vede i prompt marcati solo_locale."""
    prefix, _ = config.resolve_model_provider(model_id)
    return prefix in _PROVIDER_LOCALI


def _complete_candidate(model_id: str, prompt: str, system: str,
                        images: list[str] | None, max_tokens: int | None,
                        senza_pensiero: bool = True, *,
                        tools: list[Any] | None = None,
                        tool_choice: str | None = None,
                        messaggi_prima: list[Any] | None = None) -> str:
    # La diagnosi appartiene al tentativo che l'ha prodotta, non al turno intero.
    from kairos.extensions.daimones.core.hodegos import hodegos_protocollo

    segno_errore = hodegos_protocollo.ERRORE_STRUMENTI.set('')
    ctx = gusci.CTX_TURNO.get()
    if ctx is not None:
        ctx.extra.pop("errore_protocollo_strumenti", None)
    try:
        testa_kwargs = {}
        if tools is not None:
            testa_kwargs["tools"] = tools
        if tool_choice is not None:
            testa_kwargs["tool_choice"] = tool_choice
        if max_tokens is None:
            return complete_one(
                model_id, prompt, system, images,
                senza_pensiero=senza_pensiero,
                messaggi_prima=messaggi_prima, **testa_kwargs,
            )
        return complete_one(
            model_id, prompt, system, images, max_tokens=max_tokens,
            senza_pensiero=senza_pensiero,
            messaggi_prima=messaggi_prima, **testa_kwargs)
    except Exception as exc:
        exc._kairos_errore_strumenti = hodegos_protocollo.ERRORE_STRUMENTI.get()
        raise
    finally:
        hodegos_protocollo.ERRORE_STRUMENTI.reset(segno_errore)


def _usa_troncata(role: str, troncata: tuple[str, str]) -> tuple[str, str]:
    logger.warning("role=%s: chain exhausted, using the truncated answer from %s", role, troncata[1])
    _NO_MODEL_AVAILABLE.set(False)
    return troncata


def _complete_vision_macchina(
    id_macchina: str,
    motore: str,
    prompt: str,
    system: str,
    images: list[str] | None,
) -> str:
    """Vista sul computer Sinergo assegnato al ruolo occhio (lavoro `rispondi`)."""
    lavori = _components.component('lavori')

    messaggi: list[dict] = []
    if system:
        messaggi.append({"role": "system", "content": system})
    messaggi.append({"role": "user", "content": prompt})
    corpo = lavori.rispondi(
        id_macchina,
        messaggi,
        opzioni={"modello": motore, "images": list(images or [])},
    )
    if not corpo.get("ok"):
        motivo = corpo.get("motivo") or corpo.get("errore") or "rispondi"
        raise RuntimeError(str(motivo))
    return str((corpo.get("dati") or {}).get("testo") or "").strip()


@_diagnosi_ruolo()
def complete_role(role: str, prompt: str, system: str = "",
                  images: list[str] | None = None, *,
                  max_tokens: int | None = None,
                  solo_locale: bool = False,
                  senza_pensiero: bool = True,
                  valida: Callable[[str], bool] | None = None,
                  diagnostica: dict[str, str] | None = None,
                  tools: list[Any] | None = None,
                  tool_choice: str | None = None,
                  messaggi_prima: list[Any] | None = None,
                  accetta_troncata: bool = False) -> tuple[str, str]:
    """Prova i candidati di un ruolo in ordine, poi fallbackfree se esauriti.

    accetta_troncata: chi parla all'utente (Guscio D) preferisce una risposta arrivata al tetto di token a nessuna
    risposta. Arena 17/10: 6 GAIA su 23 finite in «nessuno dei modelli ha risposto» con qwen troncato a 4.000 token
    e cursor (non collegato) a seguire. La troncata si usa solo se TUTTA la catena fallisce, e con «…» in coda.
    Ritorna (testo, model_id_usato). Log silenzioso se tutto fallisce.

    solo_locale: il prompt contiene dati che NON devono uscire dal server locale (wiki
    personale, transcript). La cascata si ferma ai modelli locali: niente
    abbonamenti, niente cloud, niente fallbackfree. Se il server locale è giù non c'è
    risposta — chi chiama deve saperla gestire.

    senza_pensiero: True per default. Il pensiero si accende solo su richiesta
    esplicita (`False`). Vedi `con_pensiero`: con il pensiero acceso gemma-4
    spende tutti e 4.000 i token del budget in ragionamento e restituisce
    `content` vuoto con finish_reason=length.

    diagnostica: se fornita, conserva ultimo modello provato e ultima risposta
    non vuota anche quando `valida` le scarta tutte.
    """
    from kairos.extensions.daimones.core.hodegos import hodegos

    from kairos.extensions.daimones.core.hodegos import hodegos_protocollo
    from kairos.extensions.privacy import motore as outis

    ctx = gusci.CTX_TURNO.get()
    if ctx is not None:
        ctx.extra.pop("errore_protocollo_strumenti", None)
    risposta_configurazione = hodegos.risposta_capacita_assente(role, ctx.lang if ctx else "it")
    if risposta_configurazione:
        _NO_MODEL_AVAILABLE.set(False)
        return risposta_configurazione, ""
    solo_locale = solo_locale or config.livello_sicurezza() == "blindato"
    id_occhio: str | None = None
    motore_occhio = ""
    # Vista con occhio su macchina remota: prova prima, poi ripiega sulla cascata.
    # Computer dell'utente sul canale firmato: la via remota salta solo_locale/blindato.
    if role == hodegos.VISION_ROLE:
        id_occhio, motore_occhio = hodegos.destinazione_vista()
        if id_occhio and id_occhio != "questo":
            if diagnostica is not None:
                diagnostica["ultimo_modello"] = motore_occhio
            try:
                text = _complete_vision_macchina(
                    id_occhio, motore_occhio, prompt, system, images)
            except Exception as exc:
                logger.warning(
                    "vision model %s does not answer: %s, using the vision chain",
                    id_occhio, exc,
                )
            else:
                if text.strip():
                    if diagnostica is not None:
                        diagnostica["ultimo_testo"] = text
                    return text, motore_occhio
                logger.warning(
                    "vision model %s does not answer: empty, using the vision chain",
                    id_occhio,
                )
    cands = hodegos.catena(role)
    # Occhio su questo computer: motore scelto in testa alla catena, senza duplicati.
    if role == hodegos.VISION_ROLE and id_occhio == "questo" and motore_occhio:
        cands = [motore_occhio] + [m for m in cands if m != motore_occhio]
    if solo_locale:
        cands = [m for m in cands if _e_locale(m)]
        if not cands:
            logger.warning("role=%s local only: no local candidate in the chain", role)
            return "", ""
    if not cands:
        raise RuntimeError(f"Nessun candidato per ruolo '{role}'")

    last_exc: Exception | None = None
    troncata: tuple[str, str] | None = None
    precedente = ""
    for idx, model_id in enumerate(cands):
        _avvisa_ripiego(precedente, model_id)
        precedente = model_id
        if diagnostica is not None:
            diagnostica["ultimo_modello"] = model_id
        hodegos_protocollo.ERRORE_STRUMENTI.set('')
        try:
            text = _complete_candidate(
                model_id, prompt, system, images, max_tokens, senza_pensiero,
                tools=tools, tool_choice=tool_choice,
                messaggi_prima=messaggi_prima)
            if diagnostica is not None and text.strip():
                diagnostica["ultimo_testo"] = text
            reason = getattr(text, "_kairos_finish_reason", "unknown")
            risposta_valida = True
            if valida is not None:
                try:
                    risposta_valida = valida(text)
                except Exception:
                    risposta_valida = False
            # Loop del modello: fermata, non si prova il candidato successivo.
            if getattr(text, "_kairos_ripetizione", False):
                _NO_MODEL_AVAILABLE.set(False)
                return text, model_id
            if (not text.strip()
                    or (max_tokens is not None and reason == "length")
                    or not risposta_valida):
                state = (
                    "empty" if not text.strip()
                    else "truncated" if max_tokens is not None and reason == "length"
                    else "invalid according to the caller"
                )
                if state == "truncated" and accetta_troncata and text.strip() and troncata is None:
                    troncata = (text.rstrip() + " …", model_id)
                last_exc = RuntimeError(
                    f"{state} response: finish_reason={reason}")
                logger.warning(
                    "role=%s candidate %s answer %s: finish_reason=%s",
                    role, model_id, state, reason,
                )
                if idx < len(cands) - 1:
                    continue
                break  # ultimo candidato primario esaurito → sotto, prova fallbackfree
            if idx > 0:
                logger.info("role=%s: answered by fallback #%d (%s)", role, idx, model_id)
            _NO_MODEL_AVAILABLE.set(False)
            return text, model_id
        except Exception as exc:
            hodegos_protocollo.ERRORE_STRUMENTI.set(getattr(exc, '_kairos_errore_strumenti', ''))
            if getattr(exc, '_kairos_blocco_cloud', False):
                outis.BLOCCO_CLOUD.set(True)
            if inferenza_degenere_rilevata():
                return "", ""
            last_exc = exc
            logger.warning("role=%s candidate %s failed: %s", role, model_id, type(exc).__name__)
            if is_transient(exc) and idx < len(cands) - 1:
                continue
            break  # non transient, o ultimo candidato → sotto, prova fallbackfree

    # Catena primaria esaurita (o interrotta da un errore non transient) → fallbackfree.
    # Sciame 17/10: la troncata solo dopo il ripiego, come dice il docstring; prima vinceva su una risposta intera.
    if solo_locale and troncata is not None:
        return _usa_troncata(role, troncata)
    if solo_locale:
        logger.warning("role=%s local only: local chain exhausted, no answer", role)
        return "", ""
    fallback_queue = ([] if hodegos.modello_esclusivo()
                      else _components.component("fallback_models", lambda: [])())
    fallback_queue = hodegos.filtra_capacita_cloud(role, fallback_queue)
    for idx, model_id in enumerate(fallback_queue):
        _avvisa_ripiego(precedente, model_id)
        precedente = model_id
        if diagnostica is not None:
            diagnostica["ultimo_modello"] = model_id
        hodegos_protocollo.ERRORE_STRUMENTI.set('')
        try:
            text = _complete_candidate(
                model_id, prompt, system, images, max_tokens,
                tools=tools, tool_choice=tool_choice,
                messaggi_prima=messaggi_prima)
            if diagnostica is not None and text.strip():
                diagnostica["ultimo_testo"] = text
            reason = getattr(text, "_kairos_finish_reason", "unknown")
            if getattr(text, "_kairos_ripetizione", False):
                _NO_MODEL_AVAILABLE.set(False)
                return text, model_id
            risposta_valida = True
            if valida is not None:
                try:
                    risposta_valida = valida(text)
                except Exception:
                    risposta_valida = False
            if (not text.strip()
                    or (max_tokens is not None and reason == "length")
                    or not risposta_valida):
                state = (
                    "empty" if not text.strip()
                    else "truncated" if max_tokens is not None and reason == "length"
                    else "invalid according to the caller"
                )
                logger.warning(
                    "role=%s fallbackfree[%d] %s answer %s: finish_reason=%s",
                    role, idx, model_id, state, reason,
                )
                continue
            logger.info("role=%s: answered by fallbackfree[%d] (%s)", role, idx, model_id)
            _NO_MODEL_AVAILABLE.set(False)
            return text, model_id
        except Exception as exc:
            hodegos_protocollo.ERRORE_STRUMENTI.set(getattr(exc, '_kairos_errore_strumenti', ''))
            if getattr(exc, '_kairos_blocco_cloud', False):
                outis.BLOCCO_CLOUD.set(True)
            if inferenza_degenere_rilevata():
                return "", ""
            logger.warning("role=%s fallbackfree[%d] %s failed: %s",
                         role, idx, model_id, type(exc).__name__)
            if is_transient(exc) and idx < len(fallback_queue) - 1:
                continue
            # Non solleva: log silenzioso e prosegui al prossimo

    if troncata is not None:
        return _usa_troncata(role, troncata)
    # Tutto fallito: log silenzioso, ritorna placeholder
    logger.error("role=%s: ALL chains (policy + fallbackfree) exhausted. No answer.", role)
    _NO_MODEL_AVAILABLE.set(True)
    return "", ""
