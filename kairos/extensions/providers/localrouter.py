"""
Provider LocalRouter — modelli sui server locale (pool multi-macchina) via tunnel.
Endpoint OpenAI-compatible. Prefix model_id: "localrouter:<model>".

Il SERVER che serve la richiesta lo sceglie core/llm: il primo del pool che
ospita il modello. Le chiamate dirette fanno anche failover a runtime; i modelli
cacheati/long-lived (L1 e daimon) nascono gia' sul candidato corretto. Se tutti
i server locale sono spenti le chiamate falliscono: la cascata degrada al cloud.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import time
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable

import httpx
from agno.models.openai.like import OpenAILike

from kairos import config
from kairos.core import client_tools
from kairos.core.registries import ProviderSpec, register_provider
from kairos.extensions.observability import inferenze

logger = logging.getLogger("kairos.providers.localrouter")

_VISTA_LAVORO_RIDUCIBILE: ContextVar[str] = ContextVar("vista_lavoro_riducibile", default="")


@contextmanager
def vista_lavoro_riducibile(inizio_compito: str) -> Iterator[None]:
    """Allow a temporary judgment view to shrink work without replacing the live run."""
    token = _VISTA_LAVORO_RIDUCIBILE.set(inizio_compito)
    try:
        yield
    finally:
        _VISTA_LAVORO_RIDUCIBILE.reset(token)


def _view_work(messages: list[dict[str, Any]], marker: str) -> list[dict[str, Any]]:
    """Remove the temporary judge task, preserving the exact work bytes."""
    work = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, str) and marker in content:
            if content.startswith(marker):
                continue
            content = content.partition("\n\n" + marker)[0]
            message = {**message, "content": content}
        work.append(message)
    return work


# Solo gateway locale: 502/520/524 e idle del tunnel. Non 429/500 generici
# (quelli restano a is_transient per la cascata cloud). Una sola riprova,
# attesa da retry_after (tetto 30 s) — altrimenti un utente Telegram aspetta
# minuti per una richiesta che non puo' riuscire.
_IMPIANTO_MARKER = ("502", "520", "524", "upstream_idle")
_ATTESA_DEFAULT_S = 10.0
_ATTESA_TETTO_S = 30.0
_RIPROVE_IMPIANTO = 1  # una sola riprova = 2 tentativi in tutto
_SONDA_RITORNO_S = 30.0
# Il gateway ha annullato la chat (HTTP 200 + error.type=cancelled, dopo ~150-180 s):
# rimandare lo stesso prompt la rifa' annullare, e raddoppia l'attesa.
_ANNULLATA_MARKER = "cancelled"

# Il banco legge questo: riprove esaurite → esercizio GUASTO, non ROSSO.
_riprove_impianto_esaurite = False


class ContestoInsufficienteError(RuntimeError):
    """Il corpo protetto non entra nemmeno riducendo l'uscita."""

    def __init__(self, messaggio: str):
        super().__init__(f"ContestoInsufficienteError: {messaggio}")


def riprove_impianto_esaurite() -> bool:
    """True se l'ultima invoke locale ha esaurito le riprove d'impianto."""
    return _riprove_impianto_esaurite


def azzera_riprove_impianto() -> None:
    """Azzera il segnale di guasto (inizio turno / inizio processo)."""
    global _riprove_impianto_esaurite
    _riprove_impianto_esaurite = False


def e_guasto_impianto(exc: BaseException) -> bool:
    """True solo per i 5xx/idle del tunnel locale, non per 429/500 cloud.

    Agno avvolge InternalServerError in ModelProviderError («Unknown model
    error»): si guarda anche la causa e l'eventuale status_code.
    """
    if isinstance(exc, ContestoInsufficienteError):
        return False
    corrente: BaseException | None = exc
    visto: set[int] = set()
    while corrente is not None and id(corrente) not in visto:
        visto.add(id(corrente))
        msg = f"{type(corrente).__name__} {corrente}".lower()
        # Agno da' status_code=502 a OGNI ModelProviderError: «cancelled» va
        # escluso prima del controllo sullo status.
        if _ANNULLATA_MARKER in msg:
            return False
        if any(m in msg for m in _IMPIANTO_MARKER):
            return True
        status = getattr(corrente, "status_code", None)
        if status in (502, 520, 524):
            return True
        corrente = getattr(corrente, "__cause__", None) or getattr(
            corrente, "__context__", None,
        )
    return False


def attesa_impianto(exc: BaseException) -> float:
    """Secondi di attesa: retry_after da body/header della causa, altrimenti default."""

    def _num(val: object) -> float | None:
        try:
            return float(val)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None

    corrente: BaseException | None = exc
    visto: set[int] = set()
    while corrente is not None and id(corrente) not in visto:
        visto.add(id(corrente))
        body = getattr(corrente, "body", None)
        if isinstance(body, dict):
            n = _num(body.get("retry_after"))
            if n is not None:
                return min(max(n, 0.0), _ATTESA_TETTO_S)
        resp = getattr(corrente, "response", None)
        if resp is not None:
            try:
                data = resp.json()
            except Exception:
                data = None
            if isinstance(data, dict):
                n = _num(data.get("retry_after"))
                if n is not None:
                    return min(max(n, 0.0), _ATTESA_TETTO_S)
            headers = getattr(resp, "headers", None) or {}
            n = _num(headers.get("retry-after") or headers.get("Retry-After"))
            if n is not None:
                return min(max(n, 0.0), _ATTESA_TETTO_S)
        corrente = getattr(corrente, "__cause__", None) or getattr(
            corrente, "__context__", None,
        )
    return min(_ATTESA_DEFAULT_S, _ATTESA_TETTO_S)


def _aspetta_ritorno(vivo, scadenza: float) -> bool:
    """True only if the server was seen down and then came back before the deadline."""
    visto_giu = False
    while True:
        if vivo():
            return visto_giu
        visto_giu = True
        resta = scadenza - time.monotonic()
        if resta <= 0:
            return False
        time.sleep(min(_SONDA_RITORNO_S, resta))


def con_riprova_impianto(azione, vivo=None):
    """Retry plant failures: once after a short wait; then, given `vivo`, wait for a down server to return.

    A server whose health is fine keeps the old behavior (raise, failover):
    only a real outage (tunnel or gateway down) makes the turn wait.
    """
    global _riprove_impianto_esaurite
    scadenza = time.monotonic() + config.ATTESA_RITORNO_IMPIANTO_S
    riprove = 0
    while True:
        try:
            return azione()
        except Exception as exc:
            if not e_guasto_impianto(exc):
                raise
            if riprove < _RIPROVE_IMPIANTO:
                riprove += 1
                attesa = attesa_impianto(exc)
                logger.warning(
                    "backend failure (%s), retrying in %.0fs",
                    type(exc).__name__, attesa,
                )
                time.sleep(attesa)
                continue
            if vivo is not None and _aspetta_ritorno(vivo, scadenza):
                logger.warning("backend: server is back, retrying the same call")
                riprove = 0
                continue
            _riprove_impianto_esaurite = True
            logger.warning(
                "backend still failing (%s) after %d attempts",
                type(exc).__name__, riprove + 1,
            )
            raise


class _OpenAILikeMisurato(OpenAILike):
    """Come OpenAILike, ma annota cosa la GPU ha davvero fatto.

    Il gateway del server GPU inoltra i `timings` di llama.cpp e il client openai li
    conserva in `model_extra`. Da lì si legge quanti token sono stati
    RICALCOLATI (`prompt_n`) e quanti solo riusati dalla cache (`cache_n`):
    `usage.prompt_tokens` li somma e da solo non distingue il lavoro vero dalle
    ripetizioni. Vedi `extensions/observability/inferenze.py`.

    ⚠️ I timings si prendono in `_parse_provider_response`, l'ultimo punto in
    cui la risposta grezza esiste: `invoke()` la converte in `ModelResponse` di
    Agno e i campi extra spariscono. `invoke()` serve solo per il wall-clock.

    Se nessuno sta misurando, `registra()` esce subito: costo zero in esercizio.
    """

    #: Sul locale i gusci viaggiano un messaggio ciascuno (`llm.gusci_in_messaggi`):
    #: i segnalibri della KV cadono sui confini fra messaggi.
    kairos_gusci_in_messaggi = True


    def _server_vivo(self) -> bool:
        """Health of the gateway behind this model, read through the same tunnel."""
        try:
            base = str(self.base_url).rstrip("/").removesuffix("/v1")
            client = self.http_client if isinstance(self.http_client, httpx.Client) else httpx
            return client.get(base + "/health", headers=config.client_headers_locale(),
                              timeout=15).status_code == 200
        except httpx.HTTPError:
            return False

    def _parse_provider_response(self, response, **kwargs):
        self._ultima_grezza = response      # prima che Agno la converta
        parsed = super()._parse_provider_response(response, **kwargs)
        message = response.choices[0].message
        content = message.content
        if isinstance(content, str) and "</think>" in content and not content.lstrip().startswith("<think>"):
            # Agno treats any closing marker as reasoning, even inside quoted text.
            # Only a leading block is inline reasoning; otherwise keep the server's fields.
            parsed.content = content
            reasoning = getattr(message, "reasoning_content", None)
            parsed.reasoning_content = reasoning if reasoning is not None else getattr(message, "reasoning", None)
        return parsed

    def _format_message(self, message, compress_tool_results: bool = False):
        """Una chiamata con argomenti JSON rotti non torna al server com'e'.

        Il modello a volte chiude male gli argomenti (codice lungo dentro una
        stringa, max_tokens a meta'): Agno li rimanda nella storia e llama.cpp
        rifiuta TUTTA la richiesta con HTTP 500 «Failed to parse tool call
        arguments as JSON» — il turno cadeva (Labirinto e external-task del 30/09).
        Si rimandano vuoti: l'errore resta nel messaggio dello strumento, e il
        modello puo' riprovare.
        """
        formato = super()._format_message(message, compress_tool_results)
        for chiamata in formato.get("tool_calls") or []:
            funzione = chiamata.get("function") if isinstance(chiamata, dict) else None
            if not isinstance(funzione, dict) or not isinstance(funzione.get("arguments"), str):
                continue
            try:
                json.loads(funzione["arguments"] or "{}")
            except ValueError:
                funzione["arguments"] = "{}"
        return formato

    def get_request_params(self, *args, **kwargs):
        from kairos.core import gusci

        params = super().get_request_params(*args, **kwargs)
        tetto = gusci.MAX_TOKENS_FASE.get()
        if tetto is not None:
            params["max_tokens"] = tetto
        temperatura = gusci.TEMPERATURA_FASE.get()
        if temperatura is not None:
            params["temperature"] = temperatura
        from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge
        if judge.RESPONSE.get() is not None:
            # 20 is the OpenAI API ceiling; Ollama and LM Studio reject more with HTTP 400.
            params.update(logprobs=True, top_logprobs=20)
        # Percorso stream+antiloop (spento di default): solo fasi con strumenti.
        # Prima di accenderlo: verificare che local model server smetta di generare alla
        # chiusura del client (vedi referto antiloop).
        if config.ANTILOOP_STREAM and gusci.MAX_TOKENS_FASE.get() is not None:
            params["stream"] = True
            params["stream_options"] = {"include_usage": True}
        if config.LLM_CALL_TIMEOUT_S > 0:
            params["timeout"] = config.LLM_CALL_TIMEOUT_S
        tetto_server = getattr(self, "_kairos_tetto_server", None)
        if tetto_server:
            params["max_tokens"] = min(params.get("max_tokens") or tetto_server, tetto_server)
        return params

    def invoke(self, *args, **kwargs):
        from kairos.core import gusci

        gusci.ULTIMO_MODELLO_LOCALE.set(self)
        self._ultima_grezza = None
        inizio = time.monotonic()
        messages = args[0] if args else kwargs.get("messages", [])
        tools = kwargs.get("tools")
        if tools is None and len(args) > 3:
            tools = args[3]
        tools = tools or []
        # Non canonizzare: qui interessa l'identita' byte-per-byte del payload,
        # compreso l'ordine delle chiavi nello schema.
        tools_json = json.dumps(tools, ensure_ascii=False, default=str)
        dettagli = {
            "server": str(self.base_url),
            "ruoli": [str(getattr(m, "role", "?")) for m in messages],
            "caratteri_messaggi": [
                len(str(getattr(m, "content", "") or "")) for m in messages
            ],
            "tools_n": len(tools),
            "tools_hash": hashlib.sha256(tools_json.encode()).hexdigest()[:12],
            "tool_choice": str(kwargs.get("tool_choice")),
            "tool_names": [
                str((t.get("function") or {}).get("name") or "?")
                for t in tools if isinstance(t, dict)
            ],
        }
        try:
            # max_retries=0 sul client: qui si riprova SOLO i 5xx/idle del
            # tunnel, una volta, con attesa da retry_after (tetto 30 s).
            # (super() non vive in una lambda: va catturato sul metodo legato.)
            invoca = super().invoke

            def invoca_locale():
                try:
                    return invoca(*args, **kwargs)
                except Exception as exc:
                    # OpenAI maschera qualunque errore di client.send come
                    # APIConnectionError; Agno gli assegna perfino status 502.
                    # Riprendere la causa PRIMA del retry d'impianto.
                    causa = exc
                    viste = set()
                    while causa is not None and id(causa) not in viste:
                        if isinstance(causa, ContestoInsufficienteError):
                            raise causa
                        viste.add(id(causa))
                        causa = causa.__cause__ or causa.__context__
                    raise

            return con_riprova_impianto(invoca_locale, vivo=self._server_vivo)
        finally:
            grezza = getattr(self, "_ultima_grezza", None)
            if grezza is not None:
                inferenze.registra(
                    grezza,
                    modello=str(self.id),
                    guscio=str(getattr(self, "_kairos_guscio", "") or "?"),
                    wall_ms=(time.monotonic() - inizio) * 1000,
                    iniziato_a=inizio,
                    dettagli=dettagli,
                )


class _TrasportoSegnalibro(httpx.BaseTransport):
    """Aggiunge il checkpoint di fine prompt davanti alle generazioni locali."""

    def __init__(self, trasporto, osserva=None):
        self._trasporto = trasporto
        self._osserva = osserva
        self._prefisso = threading.local()
        self._contesti: dict[tuple[str, str], int] = {}  # last context read, by endpoint and model

    def _contesto_modello(self, richiesta: httpx.Request, modello: str, *, fresh: bool = False) -> int | None:
        """The context the gateway really serves, never the theoretical one.

        It comes before every chat, so it must not cost one: the valid catalog answers first, a read
        has the limit of a metadata read instead of the chat's, and a failed one keeps the last value.
        ``fresh`` skips the catalog and asks the gateway.
        """
        from kairos.extensions.daimones.core.hodegos import hodegos

        chiave = (str(richiesta.url), modello)
        if not fresh and (noto := hodegos.cached_context(richiesta.url, modello)) is not None:
            self._contesti[chiave] = noto
            return noto
        headers = httpx.Headers(richiesta.headers)
        headers.pop("content-length", None)
        headers.pop("transfer-encoding", None)
        metadati = httpx.Request(
            "GET", richiesta.url.copy_with(
                path=richiesta.url.path.removesuffix("chat/completions") + "models",
            ), headers=headers, extensions={
                **richiesta.extensions, "timeout": httpx.Timeout(hodegos.CATALOG_READ_S).as_dict()},
        )
        try:
            risposta = self._trasporto.handle_request(metadati)
            try:
                risposta.read()
                risposta.request = metadati
                risposta.raise_for_status()
                voci = risposta.json().get("data", [])
            finally:
                risposta.close()
            for voce in hodegos.with_windows(voci, self._ask(richiesta, headers), modello):
                if voce.get("id") == modello and (contesto := hodegos.finestra_servita(voce)):
                    self._contesti[chiave] = contesto
                    return contesto
        except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
            logger.warning("effective context unavailable for %r (%s)", modello, type(exc).__name__)
        return self._contesti.get(chiave)

    def _ask(self, richiesta: httpx.Request, headers: httpx.Headers) -> Callable[..., Any]:
        """The server's native endpoints, read through the transport of the chat (see ``with_windows``)."""
        from kairos.extensions.daimones.core.hodegos import hodegos

        base = richiesta.url.path.removesuffix("/chat/completions").removesuffix("/v1")
        short = {**richiesta.extensions, "timeout": httpx.Timeout(hodegos.CATALOG_READ_S).as_dict()}

        def ask(path: str, body: dict[str, Any] | None = None) -> Any:
            domanda = httpx.Request(
                "GET" if body is None else "POST", richiesta.url.copy_with(path=base + path),
                headers=headers, json=body, extensions=short if body is None else richiesta.extensions)
            risposta = self._trasporto.handle_request(domanda)
            try:
                risposta.read()
                risposta.request = domanda
                return risposta.raise_for_status().json()
            except (httpx.HTTPStatusError, ValueError):
                return None
            finally:
                risposta.close()

        return ask

    def _window_shrank(self, richiesta: httpx.Request, risposta: httpx.Response) -> bool:
        """Whether a refused chat was sized for a window the gateway no longer serves.

        The catalog stays valid for minutes: a gateway restarted with a smaller window would
        refuse every chat until it expires. The stale catalog is dropped here.
        """
        from kairos.extensions.daimones.core.hodegos import hodegos

        # 500 too: some servers answer a context overflow with it.
        if risposta.status_code not in (400, 413, 500):
            return False
        model = str(json.loads(richiesta.content).get("model") or "")
        used = self._contesti.get((str(richiesta.url), model))
        if used is None:
            return False
        now = self._contesto_modello(richiesta, model, fresh=True)
        if now is None or now >= used:
            return False
        logger.warning("context of %r shrank from %d to %d: resizing the refused call", model, used, now)
        hodegos.invalida_catalogo()
        return True

    def _limita_contesto(
        self, richiesta: httpx.Request, *, consenti_taglio: bool = True,
    ) -> tuple[httpx.Request, tuple[list[dict[str, Any]], list[dict[str, Any]]]]:
        """Limit new tool results; a scoped judgment view can also shrink old work.

        Local budgets reuse measured prompt usage plus new message bytes when
        the prefix is unchanged, otherwise estimate the entire JSON body.
        Output can shrink as well; cloud budgets retain their byte limit.
        """
        corpo = json.loads(richiesta.content)
        recovery_enabled = client_tools.protected() or client_tools.active() is not None
        if not recovery_enabled:
            consenti_taglio = False
        vista = _VISTA_LAVORO_RIDUCIBILE.get() if recovery_enabled else None
        contesto = self._contesto_modello(richiesta, str(corpo.get("model") or ""))
        contesto = config.finestra_contesto(contesto)
        margine = config.MARGINE_CONTESTO_TOKEN if contesto is None else config.margine_contesto(contesto)
        campo_uscita = "max_completion_tokens" if corpo.get("max_completion_tokens") is not None else "max_tokens"
        limite = corpo.get(campo_uscita)
        uscita = int(8000 if limite is None else limite)
        if contesto is not None and uscita < 1:
            raise ContestoInsufficienteError('output budget not limited: context not guaranteed')
        if contesto is not None and limite is None:
            corpo[campo_uscita] = uscita
        originali = corpo.get("messages") or []
        from kairos.core import gusci
        from kairos.core.daimon import TETTO_RISULTATO_NUDO

        # La fase fresca ha gia' prodotto una vista piu' ampia: applicare qui
        # il tetto ordinario ne nasconde il centro anche senza un overflow.
        tetto_risultato = (
            TETTO_RISULTATO_NUDO if gusci.TESTA_NUDA.get()
            else config.DAIMON_TETTO_RISULTATO
        )
        view_key = (str(richiesta.url), inferenze.corrente()[0], vista)
        precedenti, inviati = (
            getattr(self._prefisso, "views", {}).get(view_key, ([], [])) if vista
            else getattr(self._prefisso, "valore", ([], []))
        )
        comuni = 0
        usage = getattr(self._prefisso, "usage", {})
        ignored = {"messages", "max_tokens", "max_completion_tokens", "stream",
                   "tool_choice", "response_format"}
        live = None
        if vista:
            # The judge extends the live run (R6b): the longest measured live body
            # that prefixes this work is the KV prefix the server already holds.
            candidates = [
                value for key, value in usage.items()
                if len(key) == 2 and key[0] == str(richiesta.url)
                and originali[:len(value[0].get("messages") or [])] == value[0].get("messages")
                and {k: v for k, v in corpo.items() if k not in ignored}
                == {k: v for k, v in value[0].items() if k not in ignored}
            ]
            live = max(candidates, key=lambda value: len(value[0]["messages"]), default=None)
        protetti = len(live[0]["messages"]) if live else 0
        if vista:
            # Reuse the entire reduced copy, including any removed call groups,
            # unless it alters the live prefix the server holds.
            if (precedenti and originali[:len(precedenti)] == precedenti
                    and inviati[:protetti] == originali[:protetti]):
                comuni = len(precedenti)
            messaggi = [*(inviati if comuni else []), *originali[comuni:]]
        else:
            while (comuni < min(len(originali), len(precedenti))
                   and originali[comuni] in (precedenti[comuni], inviati[comuni])):
                comuni += 1
            if not recovery_enabled:
                comuni = 0
            messaggi = [*inviati[:comuni], *originali[comuni:]]
        corpo["messages"] = messaggi

        usage_key = view_key if vista else (str(richiesta.url), inferenze.corrente()[0])
        previous_usage = usage.get(usage_key)

        def peso() -> int:
            # Le immagini contano a forfait: i loro byte in base64 non sono token di testo.
            immagini = 0

            def senza_immagini(valore):
                nonlocal immagini
                if isinstance(valore, dict):
                    if valore.get("type") == "image_url":
                        immagini += 1
                        return {"type": "image_url"}
                    return {k: senza_immagini(v) for k, v in valore.items()}
                if isinstance(valore, list):
                    return [senza_immagini(v) for v in valore]
                return valore

            measured_tokens = 0
            estimated = corpo
            if config.PROFILO == "locale" and live is not None and messaggi[:protetti] == live[0]["messages"]:
                # Live usage counts the prefix; the judge's own tail is estimated whole.
                measured_tokens = live[1]
                estimated = messaggi[protetti:]
            elif config.PROFILO == "locale" and previous_usage is not None:
                previous_body, prompt_tokens = previous_usage
                previous_messages = previous_body.get("messages") or []
                ignored = {"messages", "max_tokens", "max_completion_tokens"}
                # Usage belongs only to this phase, endpoint and unchanged prompt prefix.
                current_work = _view_work(messaggi, vista) if vista else messaggi
                if (current_work[:len(previous_messages)] == previous_messages
                        and {k: v for k, v in corpo.items() if k not in ignored}
                        == {k: v for k, v in previous_body.items() if k not in ignored}):
                    measured_tokens = prompt_tokens
                    estimated = current_work[len(previous_messages):]
                    if vista:
                        # Previous usage includes its task; count the new task conservatively.
                        estimated.extend(
                            m["content"].partition(vista)[2]
                            for m in messaggi if isinstance(m.get("content"), str)
                            and vista in m["content"]
                        )
            byte = len(json.dumps(senza_immagini(estimated), ensure_ascii=False).encode("utf-8"))
            forfait = immagini * config.TOKEN_PER_IMMAGINE
            if config.PROFILO == "locale":
                rapporto = config.CARATTERI_PER_TOKEN
                return (measured_tokens + math.ceil(byte / rapporto)
                        + margine + uscita + forfait)
            return byte + 2048 + uscita + forfait

        # Il prefisso resta protetto: prima di rifiutarlo si puo' ancora
        # cedere parte della risposta (mai aumentare un tetto gia' piccolo).
        minimo_uscita = min(uscita, 512)
        # Preserve the live prefix by giving up output room before compacting the judge's copy.
        while (recovery_enabled and (not vista or protetti) and contesto is not None
               and peso() > contesto and uscita > minimo_uscita):
            uscita = max(minimo_uscita, uscita - (peso() - contesto))
            corpo[campo_uscita] = uscita
            if "max_tokens" in corpo:
                corpo["max_tokens"] = uscita

        if vista and consenti_taglio and contesto is not None and peso() > contesto:
            # A full live prefix must not silence the judge. Compact only its
            # temporary copy; the worker's saved messages and usage stay intact.
            # Once the copy changes, measured usage of the full prefix is invalid.
            live = previous_usage = None
            protetti = 0

        # Un log ridotto lascia spazio alla prossima chiamata e al suo esito.
        tetto_taglio = contesto
        if contesto is not None:
            tetto_taglio = contesto - min(contesto // 8, 4096)
        if consenti_taglio and (contesto is None or peso() > contesto):
            indici = list(range(comuni, len(messaggi)))
            if vista:
                # Only the judge's copy is reduced, never the live prefix the server holds.
                indici = sorted(
                    range(protetti, len(messaggi)),
                    key=lambda i: len(str(messaggi[i].get("content") or "")),
                    reverse=True,
                )
            for indice in indici:
                messaggio = messaggi[indice]
                testo = messaggio.get("content")
                if messaggio.get("role") != "tool" or not isinstance(testo, str):
                    continue
                coda = ""
                if vista and vista in testo:
                    testo, separatore, resto = testo.partition(vista)
                    coda = separatore + resto
                if vista and len(testo) <= 512:
                    continue
                # Senza contesto noto vale solo il tetto gia' usato dai daimon,
                # in caratteri: nessuna finestra ipotetica puo' fermare la chat.
                if contesto is None and len(testo) <= tetto_risultato:
                    continue
                messaggi[indice] = {**messaggio}
                # Testa e coda conservano l'inizio del log e l'ultimo esito;
                # il taglio e' dichiarato e non altera id o argomenti tool.
                def riduci(n: int) -> str:
                    if n >= len(testo):
                        return testo + coda
                    meta = n // 2
                    avviso = (f"\n[... {len(testo) - n} characters removed]\n" if vista
                              else f"\n[…omessi {len(testo) - n} caratteri per il contesto…]\n")
                    return (testo[:meta] + avviso
                            + (testo[-(n - meta):] if n - meta else "") + coda)

                # Keep a readable new observation, including short errors in full.
                # If it cannot fit, recover old work below or stop; never send an empty read.
                basso = min(512, len(testo))
                alto = len(testo)
                while basso < alto:
                    medio = (basso + alto + 1) // 2
                    messaggi[indice]["content"] = riduci(medio)
                    entra = (len(messaggi[indice]["content"]) <= tetto_risultato
                             if contesto is None else peso() <= tetto_taglio)
                    if entra:
                        basso = medio
                    else:
                        alto = medio - 1
                messaggi[indice]["content"] = riduci(basso)
                if contesto is not None and peso() <= tetto_taglio:
                    break
        if vista and consenti_taglio and contesto is not None and peso() > contesto:
            # Drop complete old calls and their results, never a dangling tool id.
            # Keep the last group: it can contain the judge's instructions (R14).
            gruppi: list[list[dict[str, Any]]] = []
            for messaggio in messaggi:
                if messaggio.get("role") == "tool" and gruppi and gruppi[-1][0].get("tool_calls"):
                    gruppi[-1].append(messaggio)
                else:
                    gruppi.append([messaggio])
            # Groups that touch the live prefix stay: dropping one would lose the KV prefix.
            posizione, liberi = 0, []
            for gruppo in gruppi:
                if posizione >= protetti:
                    liberi.append(gruppo)
                posizione += len(gruppo)
            lavoro = [g for g in liberi if g[0].get("role") == "assistant"]
            omesse = 0
            avviso = {"role": "assistant", "content": ""}
            for gruppo in lavoro[:-1]:
                indice = next(i for i, g in enumerate(gruppi) if g is gruppo)
                omesse += len(gruppo[0].get("tool_calls") or []) or 1
                gruppi.pop(indice)
                if not any(g[0] is avviso for g in gruppi):
                    gruppi.insert(indice, [avviso])
                avviso["content"] = f"[... {omesse} calls removed]"
                messaggi = [m for g in gruppi for m in g]
                corpo["messages"] = messaggi
                if peso() <= tetto_taglio:
                    break
        # R5/R11: a sent prefix is immutable. Let the caller archive complete
        # steps explicitly (LavoroPrecedente) instead of silently rewriting old
        # tool bodies on every call as the conversation grows.
        if contesto is not None and peso() > contesto:
            raise ContestoInsufficienteError(
                f"contesto insufficiente: budget conservativo di corpo protetto e uscita "
                f"{peso()}, disponibili {contesto}; invio fermato"
            )
        contenuto = json.dumps(corpo, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = httpx.Headers(richiesta.headers)
        headers.pop("content-length", None)
        headers.pop("transfer-encoding", None)
        limitata = httpx.Request(
            richiesta.method, richiesta.url, headers=headers, content=contenuto,
            extensions=dict(richiesta.extensions),
        )
        return limitata, (originali, messaggi)

    def _invia(self, richiesta: httpx.Request) -> httpx.Response:
        """Sfondo: SSE interrompibile. Anti-loop stream: SSE + rilevatore."""
        from kairos.core import llm
        if (richiesta.method == "POST"
                and richiesta.url.path.endswith("/chat/completions")):
            try:
                inviato = str(json.loads(richiesta.content).get("model") or "")
            except (ValueError, AttributeError):
                inviato = ""
            inferenze.call_sent(inviato)
            if client_tools.protected() and config.ANTILOOP_STREAM and not richiesta.extensions.get("kairos_segnalibro"):
                from kairos.extensions.providers.aion_stream import risposta_antiloop
                return risposta_antiloop(self._trasporto, richiesta)
            if llm.is_background():
                from kairos.extensions.providers.aion_stream import risposta_interrompibile
                return risposta_interrompibile(self._trasporto, richiesta)
        return self._trasporto.handle_request(richiesta)

    def handle_request(self, richiesta):
        prefisso, originale = None, richiesta
        if richiesta.method == "POST" and richiesta.url.path.endswith("/chat/completions"):
            richiesta, prefisso = self._limita_contesto(richiesta)
        if self._genera(richiesta):
            try:
                from kairos.core import gusci

                corpo = json.loads(richiesta.content or b"{}")
                if not _VISTA_LAVORO_RIDUCIBILE.get():
                    gusci.ULTIMA_RICHIESTA_MODELLO.set(list(corpo.get("messages") or []))
                    gusci.ULTIMO_TRASPORTO_LOCALE.set(self)
                    gusci.ULTIMA_RICHIESTA_HTTP.set(richiesta)
            except (TypeError, ValueError):
                pass
            if config.SEGNALIBRO_FINE_PROMPT:
                self._lascia_segnalibro(richiesta)
        risposta = self._invia(richiesta)
        # Ends by itself: a second pass needs a window smaller than the one just read.
        if prefisso is not None and self._window_shrank(richiesta, risposta):
            risposta.close()
            return self.handle_request(originale)
        risposta.extensions.setdefault("kairos_richiesta_effettiva", richiesta)
        if (prefisso is not None and risposta.status_code < 400
                and (not _VISTA_LAVORO_RIDUCIBILE.get()
                     or client_tools.protected() or client_tools.active() is not None)):
            vista = (_VISTA_LAVORO_RIDUCIBILE.get()
                     if client_tools.protected() or client_tools.active() is not None else "")
            if vista:
                views = getattr(self._prefisso, "views", {})
                key = (str(richiesta.url), inferenze.corrente()[0], vista)
                views[key] = tuple(_view_work(messages, vista) for messages in prefisso)
                self._prefisso.views = views
            elif not _VISTA_LAVORO_RIDUCIBILE.get():
                self._prefisso.valore = prefisso
            try:
                risposta.read()
                prompt_tokens = (risposta.json().get("usage") or {}).get("prompt_tokens")
                if isinstance(prompt_tokens, int) and prompt_tokens > 0:
                    usage = getattr(self._prefisso, "usage", {})
                    key = (str(richiesta.url), inferenze.corrente()[0])
                    body = json.loads(richiesta.content)
                    if vista:
                        key = (*key, vista)
                        body["messages"] = _view_work(body.get("messages") or [], vista)
                    usage[key] = (body, prompt_tokens)
                    self._prefisso.usage = usage
            except (ValueError, TypeError, AttributeError):
                # Missing usage (including SSE) keeps the conservative fallback.
                pass
        if self._genera(richiesta) and not _VISTA_LAVORO_RIDUCIBILE.get():
            self._conserva_prosecuzione(risposta)
        return risposta

    @staticmethod
    def _conserva_prosecuzione(risposta) -> None:
        """Accoda alla richiesta il messaggio che il server ha appena generato.

        Il tool che segue puo' chiamare il Ciclope prima che Agno costruisca la
        richiesta successiva. Conservare il solo ingresso costringerebbe allora
        il server a tornare indietro rispetto ai token dell'assistant (R6b/R11).
        """
        try:
            from kairos.core import gusci

            risposta.read()
            corpo = risposta.json()
            messaggio = (corpo.get("choices") or [{}])[0].get("message")
            precedente = gusci.ULTIMA_RICHIESTA_MODELLO.get()
            if precedente is not None and isinstance(messaggio, dict):
                # Agno rinumera gli id restituiti da llama.cpp in base alla
                # posizione nella run. Il prompt successivo contiene questi
                # id, non quelli casuali della risposta HTTP grezza.
                gia = sum(
                    len(m.get("tool_calls") or [])
                    for m in precedente if isinstance(m, dict)
                )
                messaggio = {**messaggio}
                if messaggio.get("tool_calls"):
                    messaggio["tool_calls"] = [
                        {**chiamata, "id": f"call_{gia + indice:035x}"}
                        for indice, chiamata in enumerate(messaggio["tool_calls"])
                    ]
                gusci.ULTIMA_RICHIESTA_MODELLO.set([*precedente, messaggio])
        except (AttributeError, TypeError, ValueError):
            # Una risposta guasta verra' gestita dal client OpenAI. Qui non si
            # deve trasformare un errore del modello in un errore del trasporto.
            pass

    @staticmethod
    def _genera(richiesta) -> bool:
        if (richiesta.method != "POST"
                or not richiesta.url.path.endswith("/chat/completions")
                or richiesta.extensions.get("kairos_segnalibro")):
            return False
        try:
            corpo = json.loads(richiesta.content or b"{}")
            massimo = corpo.get("max_completion_tokens", corpo.get("max_tokens"))
            return massimo is None or int(massimo) > 1
        except (TypeError, ValueError):
            return False

    def _lascia_segnalibro(self, richiesta) -> None:
        try:
            corpo = json.loads(richiesta.content or b"{}")
            corpo["max_tokens"] = 1
            if "max_completion_tokens" in corpo:
                corpo["max_completion_tokens"] = 1
            corpo["stream"] = False
            contenuto = json.dumps(
                corpo, ensure_ascii=False, separators=(",", ":"),
            ).encode("utf-8")
            headers = httpx.Headers(richiesta.headers)
            headers.pop("content-length", None)
            headers.pop("transfer-encoding", None)
            segnalibro = httpx.Request(
                richiesta.method, richiesta.url, headers=headers, content=contenuto,
                extensions={**richiesta.extensions, "kairos_segnalibro": True},
            )
            segnalibro.extensions["kairos_inizio"] = time.monotonic()
            risposta = self._invia(segnalibro)
            try:
                risposta.request = segnalibro
                risposta.read()
                if self._osserva is not None:
                    self._osserva(risposta)
                risposta.raise_for_status()
            finally:
                risposta.close()
        except Exception as exc:
            logger.warning("end-of-prompt bookmark failed: %s", type(exc).__name__)

    def lascia_segnalibro_prosecuzione(self, richiesta, messaggi) -> None:
        """Checkpoint dopo l'assistant e il risultato tool, prima del Ciclope."""
        try:
            corpo = json.loads(richiesta.content or b"{}")
            corpo["messages"] = messaggi
            headers = httpx.Headers(richiesta.headers)
            headers.pop("content-length", None)
            headers.pop("transfer-encoding", None)
            prosecuzione = httpx.Request(
                richiesta.method, richiesta.url, headers=headers,
                content=json.dumps(corpo, ensure_ascii=False, separators=(",", ":")).encode(),
                extensions=dict(richiesta.extensions),
            )
            # Il checkpoint non puo' cambiare il lavoro che il Ciclope riceve.
            prosecuzione, _ = self._limita_contesto(prosecuzione, consenti_taglio=False)
            self._lascia_segnalibro(prosecuzione)
        except Exception as exc:
            logger.warning("continuation bookmark failed: %s", type(exc).__name__)

    def close(self) -> None:
        self._trasporto.close()


def _client_localrouter(*, transport=None):
    """Client locale con R11 e, quando richiesta, scatola nera sul filo.

    Si registra sul filo, dopo Agno e il client openai: e' cio' che il server ha
    ricevuto davvero, byte per byte, non una ricostruzione.
    """
    import httpx

    from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco
    from kairos.extensions.observability import inferenze, traccia_gusci

    def _prima(richiesta: httpx.Request) -> None:
        # Cliduco sul filo (dopo Outis sui messaggi): togli chiavi dal body.
        _cliduco.gancio_httpx(richiesta)
        richiesta.extensions["kairos_inizio"] = time.monotonic()

    def _dopo(risposta: httpx.Response) -> None:
        effettiva = risposta.extensions.get("kairos_richiesta_effettiva", risposta.request)
        if not effettiva.url.path.endswith("/chat/completions"):
            return
        risposta.read()
        try:
            richiesta = json.loads(effettiva.content or b"{}")
        except ValueError:
            richiesta = (effettiva.content or b"").decode("utf-8", "replace")
        try:
            corpo = risposta.json()
        except ValueError:
            corpo = risposta.text
        if risposta.status_code >= 500:
            inferenze.call_sent()  # a failed server may still have billed: its error reply is no proof
        traccia_gusci.registra_richiesta(
            richiesta, corpo, url=str(effettiva.url),
            ms=(time.monotonic() - effettiva.extensions.get("kairos_inizio", time.monotonic())) * 1000,
            segnalibro=bool(effettiva.extensions.get("kairos_segnalibro")),
            raw_richiesta=effettiva.content,
        )

    osserva = _dopo
    avvolto = _TrasportoSegnalibro(transport or httpx.HTTPTransport(), osserva=osserva)
    hooks = {"request": [_prima], "response": [_dopo]}
    return httpx.Client(timeout=110.0, transport=avvolto, event_hooks=hooks)


def build_model_for(base: str, key: str, model_name: str) -> OpenAILike:
    """Modello Agno legato a UNO specifico server locale del pool.

    Cloudflare davanti al tunnel blocca lo User-Agent del client openai-python
    (403 "request blocked"): forziamo un UA non filtrato, come Meccan-IA via
    httpx. Gli X-Client-* fanno risultare Kairos nell'audit log del server.
    """
    # Campionamento, pensiero, tetti e timeout li decide Hodegos (tappa 4).
    from kairos.extensions.daimones.core.hodegos import hodegos

    valori = hodegos.profilo(None, f"localrouter:{model_name}", percorso="localrouter",
                             provider="localrouter").valori
    modello = _OpenAILikeMisurato(
        # Nome proprio: `inferenze.accumula_run` esclude questi run (li conta
        # gia' `registra` dai timings di llama.cpp). Col default «OpenAI»
        # sparivano anche Groq (OpenAILike) e OpenAI vero.
        provider="LocalRouter",
        id=model_name,
        api_key=key or "sk-local",
        base_url=base + "/v1",
        default_headers=config.client_headers_locale(),
        **valori,


        http_client=_client_localrouter(),
    )
    modello._kairos_tetto_server = config.localrouter_tetto_token(base)
    return modello


def _build_model(model_name: str) -> OpenAILike:
    """Primo server del pool che dichiara di ospitare il modello."""
    from kairos.core import llm

    candidati = llm._lr_candidates(model_name)
    if not candidati:
        return build_model_for("", "", model_name)
    _, base, key = candidati[0]
    return build_model_for(base, key, model_name)


register_provider(ProviderSpec(
    prefix="localrouter",
    build_model=_build_model,
    supports_vision=False,
    supports_tools=True,
))
