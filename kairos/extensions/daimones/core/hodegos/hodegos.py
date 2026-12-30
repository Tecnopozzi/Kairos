"""Hodegos — il routing dell'inferenza.

CODICE:
  __init__.py   dichiara il package scoperto da ``pkgutil.walk_packages``
  hodegos.py    catena(), per_ruolo(), salva_catena(), profilo(), profilo_costruito(), accesso(),
                cambia(), catalogo() + dataclass congelate Scelta, Profilo, ProfiloRichiesta,
                Accesso, ModelloCatalogo; input_context() measures the turn window
  hodegos_protocollo.py  rispondi_a_strumenti_vietati(): recupero del protocollo dopo rifiuti Agno
  hodegos_catene.py  catene per ruolo e ripieghi: default, env KAIROS_MODELS_*, tabella
                routing_chains, riserva, modello temporaneo, KAIROS_MODEL_ONLY, livello blindato

=================================================================
Tappa 1 (``the routing policy`` §5.4): ricostruisce le scelte di oggi
chiamando le funzioni attuali. Nessuna richiesta HTTP nuova.

Tappa 3: ``catalogo(servizio)`` e' l'unico lettore di ``/v1/models`` e
``/models``. I formati in uscita dei chiamanti restano quelli di prima;
cambia solo da dove arrivano i dati grezzi. TTL = 300 s (il piu' corto fra
le cache di oggi: model_catalog/_lr_models a 300 s, pensiero OpenRouter
senza scadenza).

Tappa 4: ``profilo(ruolo, model_id, ...)`` e' l'unico posto che decide i
parametri della richiesta (campionamento, pensiero, tetti, timeout). I quattro
costruttori di prima (``localrouter.build_model_for``, ``llm.build_model``,
``llm.con_pensiero``, ``learning._configure_memory_model``) lo chiamano e ne
applicano i ``valori``. Il profilo di default replica quello di prima, comprese
le divergenze fra i percorsi (the routing policy, sezione del 25/11).
``profilo_costruito`` (la tappa 1) costruisce il modello e ne descrive i campi.

Tappa 6: profili per modello come dato (``config.PROFILI_MODELLI``, da
``config/profili_modelli.yaml``), applicati da ``profilo()`` sopra i default della
tappa 4; senza profilo la richiesta e' identica. Precedenze sopra ``profilo_modello``.

Tappa 5: le catene e i ripieghi stanno in ``hodegos_catene.py`` (prima
``core/model_policy.py``, tolto). Fuori da Hodegos le catene si leggono SOLO da
``catena(ruolo, fonte=...)``; si scrivono da ``salva_catena``/``cambia``.

⚠️ La chiave NON sta mai in un campo di ``Accesso``: ``repr``/``str``/log non la
mostrano, si ottiene solo con ``Accesso.chiave()`` (che chiama Cliduco).
"""

from __future__ import annotations

from kairos.core import registries as _components

import dataclasses
import fnmatch
import logging
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

import httpx

from kairos import config
from kairos.core import credentials, db, llm, model_switch
from kairos.extensions.daimones.core.hodegos import hodegos_catene as _catene

# Il core legge le catene da qui (router, llm, daimon): togliere Hodegos ferma Kairos.
INFRASTRUTTURA_CONDIVISA = True

# Costanti delle catene, per chi le nomina da fuori.
TIERS = _catene.TIERS
ROUTING_QUEUES = _catene.ROUTING_QUEUES
QUEUE_ALIASES = _catene.QUEUE_ALIASES
ROLE_INFO = _catene.ROLE_INFO
VISION_ROLE = _catene.VISION_ROLE
FALLBACK_ROLE = _catene.FALLBACK_ROLE

logger = logging.getLogger("kairos.hodegos")

_SERVIZI_CON_CHIAVE = ("groq", "openrouter", "openai", "anthropic", "google")

# Google: lista nota (come model_catalog su main). Codex: CLI live (elenco_modelli).
_GOOGLE_NOTI = (
    "google:gemini-2.5-flash", "google:gemini-2.5-pro", "google:gemini-2.5-flash-lite",
)

# TTL piu' corto fra quelli di oggi (model_catalog e llm._lr_models = 300 s).
CATALOGO_TTL = 300.0
# A failed read is not a catalog: remembered only long enough that one turn asking about many
# models does not wait for the same dead server at each of them.
CATALOG_FAILURE_TTL = 10.0
# Limit of one metadata read. A read without answer is tried once more: a lost handshake or a single
# silent reply often succeeds on a new socket. A server that accepts no connection (half the limit
# each) costs no more than one read; one that accepts and stays silent costs two.
CATALOG_READ_S = 8.0


@dataclass(frozen=True)
class ModelloCatalogo:
    """Una riga del catalogo di un servizio (live o lista nota)."""

    id: str
    model_id: str
    servizio: str
    server: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


# (expiry, models, whether the service answered)
_catalogo_cache: dict[tuple[str, str | None], tuple[float, list[ModelloCatalogo], bool]] = {}
_catalogo_lock = threading.Lock()


@dataclass(frozen=True)
class Scelta:
    """Una voce di catena: il model_id e cio' che oggi se ne deduce."""

    model_id: str
    provider: str
    nome: str
    locale: bool
    configurato: bool


@dataclass(frozen=True)
class Profilo:
    """Parametri di chiamata di un modello, senza chiavi."""

    model_id: str
    provider: str
    nome: str
    classe: str
    locale: bool
    template: bool
    server: str | None
    base_url: str | None
    header: dict[str, str] = field(default_factory=dict)
    extra_headers: dict[str, str] = field(default_factory=dict)
    temperature: float | None = None
    top_p: float | None = None
    top_k: int | None = None
    min_p: float | None = None
    cache_prompt: bool | None = None
    max_tokens: int | None = None
    max_completion_tokens: int | None = None
    extra_body: dict[str, Any] = field(default_factory=dict)
    timeout: float | None = None
    max_retries: int | None = None


@dataclass(frozen=True)
class Accesso:
    """Dove sta un servizio di inferenza. La chiave si chiede con ``chiave()``."""

    servizio: str
    base_url: str | None
    sorgente: str

    def chiave(self) -> str:
        """La chiave al momento dell'uso, dalle stesse strade dei provider."""
        return _chiave(self.servizio)


def _scelta(model_id: str) -> Scelta:
    provider, nome = config.resolve_model_provider(model_id)
    return Scelta(
        model_id=model_id,
        provider=provider,
        nome=nome,
        locale=llm._e_locale(model_id),
        configurato=_catene._provider_configured(model_id),
    )


Fonte = Literal["candidati", "runtime", "grezza", "default", "salvata", "db"]


def catena(
    ruolo: str,
    *,
    fonte: Fonte = "candidati",
    dinamica: bool = True,
    sicurezza: str | None = None,
) -> list[str]:
    """L'unica porta di lettura delle catene: i ``model_id`` del ruolo, in ordine.

    Args:
        ruolo: coda (``pensiero``…), ruolo storico (``cheap``…), ``daimon:<nome>[:slot]``.
        fonte: ``candidati`` = runtime + riserva, filtrata per livello e provider configurati
            (cio' che prova ``complete_role``); ``runtime`` = grezza col modello temporaneo
            di ``model_switch`` in testa; ``grezza`` = DB > env > default, senza filtri;
            ``default`` = env/default del codice, senza DB; ``salvata`` = la riga DB come
            la vede la dashboard, riferimenti ``role:`` non espansi (``[]`` se assente);
            ``db`` = la riga DB di quel nome esatto (``[]`` se assente).
        dinamica: ``False`` omette le voci che chiedono il catalogo a un provider
            (``codex:``); vale per ``grezza`` e ``default``.
        sicurezza: livello (``blindato``…) al posto di quello globale, solo per ``candidati``.
    """
    if fonte == "candidati":
        if sicurezza is None:
            return _catene.candidates(ruolo)
        return _catene.candidates(ruolo, sicurezza=sicurezza)
    if sicurezza is not None:
        raise ValueError("sicurezza vale solo per la fonte 'candidati'")
    if fonte == "runtime":
        return _catene.runtime_chain(ruolo)
    if fonte == "grezza":
        return _catene.raw_chain(ruolo) if dinamica else _catene.raw_chain(ruolo, resolve_dynamic=False)
    if fonte == "default":
        return _catene.default_chain(ruolo, resolve_dynamic=dinamica)
    if fonte == "salvata":
        return _catene.saved_chain(ruolo) or []
    if fonte == "db":
        return _catene._db_chain(ruolo) or []
    raise ValueError(f"fonte sconosciuta: {fonte}")


def salva_catena(ruolo: str, modelli: list[str], *, interno: bool = False) -> list[str]:
    """Salva (lista vuota = azzera) la catena in ``routing_chains``; ritorna la grezza nuova."""
    return _catene.save_chain(ruolo, modelli, _interno=interno)


def finestra_servita(riga: Any, props: Any = None) -> int:
    """Window a server declares for a loaded model, 0 when it does not say.

    `riga` is the model's entry in /v1/models, `props` the llama-server /props body.
    The training size (`n_ctx_train`) is not the window: the server may run with less.
    """
    riga = riga if isinstance(riga, dict) else {}
    props = props if isinstance(props, dict) else {}
    for fonte, campo in ((riga, "context_length"), (riga, "max_model_len"), (riga.get("meta"), "n_ctx"),
                         (props.get("default_generation_settings"), "n_ctx")):
        try:
            valore = int((fonte or {}).get(campo) or 0)
        except (AttributeError, TypeError, ValueError):
            continue
        if valore > 0:
            return valore
    return 0


# (endpoint, list in its body, model name, window of the loaded model): LM Studio, Ollama.
_NATIVE_LISTS = (("/api/v0/models", "data", "id", "loaded_context_length"),
                 ("/api/ps", "models", "name", "context_length"))


def with_windows(rows: list[Any], ask: Callable[..., Any], load: str = "") -> list[Any]:
    """The rows of /v1/models, with the window the server declares only outside that list.

    ``ask(path, body=None)`` returns the server's JSON (POST when there is a body), None when refused.
    llama-server speaks for its only model in /props; LM Studio and Ollama only for models already in
    memory, so a row still out of it gets ``loaded: False``. ``load`` names the model about to be
    used: if the server lists it, a one-token chat brings it in first, as its real chat would.
    """
    known = {row.get("id") for row in rows if isinstance(row, dict)}
    if not known or any(finestra_servita(row) for row in rows):
        return rows
    if len(rows) == 1 and isinstance(rows[0], dict) and (window := finestra_servita({}, ask("/props"))):
        return [{**rows[0], "context_length": window}]
    for path, field_list, name, field_window in _NATIVE_LISTS:
        def windows() -> dict[Any, Any] | None:
            body = ask(path)
            found = body.get(field_list) if isinstance(body, dict) else None
            return None if not isinstance(found, list) else {
                m.get(name): m.get(field_window) for m in found
                if isinstance(m, dict) and m.get("state") != "not-loaded"}

        loaded = windows()
        if loaded is None:
            continue
        if load in known and load not in loaded:
            ask("/v1/chat/completions", {
                "model": load, "messages": [{"role": "user", "content": "."}], "max_tokens": 1})
            loaded = windows() or {}
        return [row if not isinstance(row, dict)
                else {**row, "context_length": loaded[row.get("id")]} if row.get("id") in loaded
                else {**row, "loaded": False} for row in rows]
    return rows


def _measured(model_id: str, *, force: bool = False) -> list[ModelloCatalogo]:
    """Catalog rows of a model about to be used, loaded first where only then its window is known."""
    rows = [m for m in catalogo("localrouter", force=force) if m.model_id == model_id]
    waiting = [m for m in rows if m.raw.get("loaded") is False]
    if not waiting:
        return rows
    pool = config.localrouter_servers()
    for row in waiting:
        if (cfg := pool.get(row.server or "")) is None:
            continue
        models = _fetch_localrouter(row.server, cfg["base"], cfg["key"], load=row.id)
        if models is not None:
            _store_catalog(("localrouter", row.server), models, True)
    with _catalogo_lock:
        _catalogo_cache.pop(("localrouter", None), None)
    return [m for m in catalogo("localrouter") if m.model_id == model_id]


def tetto_storia(model_id: str, *, lavoro: bool = False) -> int | None:
    """Tokens the prompt may take before old exchanges leave it, from the model's own window.

    With `lavoro` half of the window stays free for the calls and results the turn adds after
    the history, but never less room than the fixed ceiling gives when the window holds it. None (the router's fixed ceiling applies) when the operator set that ceiling,
    or when neither the server nor the operator says how large the window is.
    """
    if config.ROUTER_TETTO_IMPOSTATO or not model_id.startswith("localrouter:"):
        return None
    servite = [finestra_servita(m.raw) for m in _measured(model_id)]
    finestra = (config.finestra_contesto(min(servite)) if servite and min(servite)
                else config.CONTESTO_CONFIGURATO)
    if not finestra:
        return None
    return max(finestra // 2, min(config.ROUTER_TETTO_TOKEN, finestra)) if lavoro else finestra


def input_context(ruoli: list[str]) -> int | None:
    """Measured context window of the models heading the turn's chains.

    Uses gateway metadata and, on the local profile, the configured capacity
    the HTTP guard uses when the measure is missing. The minimum across roles
    and servers keeps one view for all phases. On the cloud without a reliable
    measure the input keeps the historical threshold.
    """
    scelti = set()
    for ruolo in sorted(set(ruoli)):
        modelli = catena(ruolo, fonte="runtime")
        if not modelli or not modelli[0].startswith("localrouter:"):
            return None
        scelti.add(modelli[0])
    # The window can change after a reload: bypass the catalog TTL.
    limiti = []
    for modello in sorted(scelti):
        voci = _measured(modello, force=not limiti)
        if not voci:
            return None
        for voce in voci:
            limite = config.finestra_contesto(finestra_servita(voce.raw))
            if limite is None:
                return None
            limiti.append(limite)
    return min(limiti) if limiti else None


def ruoli() -> list[str]:
    """Le cinque code piu' le catene ``daimon:<nome>[:slot]`` dei daimon registrati."""
    return _catene.all_roles()


def ruoli_con_default() -> list[str]:
    """I ruoli che hanno un default nel codice (code e nomi storici)."""
    return list(_catene.MODEL_LISTS)


def coda_di(ruolo: str) -> str:
    """La coda pubblica cui appartiene un nome storico (``cheap`` → ``pensiero``)."""
    return _catene.canonical_role(ruolo)


def ruolo_noto(ruolo: str) -> bool:
    return _catene.is_known_role(ruolo)


def default_del_daimon(ruolo: str) -> list[str] | None:
    """Default dichiarato dal manifest per ``daimon:<nome>:<slot>`` (None se non dichiarato)."""
    return _catene.slot_default(ruolo)


def configurato(model_id: str) -> bool:
    """Il provider del ``model_id`` ha chiavi/binari? (la disponibilita' vera la dice il tentativo)."""
    return _catene._provider_configured(model_id)


def modello_esclusivo() -> str:
    """``KAIROS_MODEL_ONLY``, se impostato (stringa vuota altrimenti)."""
    return _catene.exclusive_model()


def controlla_esclusivo(model_id: str) -> None:
    """Solleva se ``KAIROS_MODEL_ONLY`` esclude ``model_id``."""
    _catene.check_exclusive_model(model_id)


def destinazione_vista() -> tuple[str | None, str]:
    """(macchina dell'occhio o None, model_id) per foto e OCR."""
    return _catene.destinazione_vision()


def modello_per_tier(tier: str) -> str:
    """Primo candidato di un tier del router (per il log della decisione)."""
    return _catene.model_for_tier(tier)


def per_ruolo(
    ruolo: str,
    *,
    solo_locale: bool = False,
    sicurezza: str | None = None,
    fonte: Literal["candidati", "runtime", "grezza"] = "candidati",
) -> list[Scelta]:
    """Catena ordinata del ruolo come ``Scelta`` (fonti: vedi ``catena``)."""
    ids = catena(ruolo, fonte=fonte, sicurezza=sicurezza if fonte == "candidati" else None)
    scelte = [_scelta(m) for m in ids]
    if solo_locale:
        scelte = [s for s in scelte if s.locale]
    return scelte


def _modello(model_id: str, percorso: str, server: str | None) -> tuple[Any, str | None]:
    if percorso == "llm":
        return llm.build_model(model_id), None
    if percorso != "localrouter":
        raise ValueError(f"percorso sconosciuto: {percorso}")
    from kairos.extensions.providers import localrouter

    provider, nome = config.resolve_model_provider(model_id)
    if provider != "localrouter":
        raise ValueError(f"percorso 'localrouter' su provider '{provider}'")
    if server is not None:
        # Server nominato: si costruisce anche se non ospita il modello (come
        # fa la fotografia); la scelta del server che lo ospita e' di `llm`.
        pool = config.localrouter_servers()
        if server not in pool:
            raise ValueError(f"server '{server}' is not in the pool")
        return localrouter.build_model_for(pool[server]["base"], pool[server]["key"], nome), server
    candidati = llm._lr_candidates(nome)
    if not candidati:
        return localrouter.build_model_for("", "", nome), None
    srv, base, key = candidati[0]
    return localrouter.build_model_for(base, key, nome), srv


def profilo_costruito(
    model_id: str,
    *,
    pensiero: bool | None = None,
    max_tokens: int | None = None,
    percorso: Literal["llm", "localrouter"] = "llm",
    server: str | None = None,
    supporta_template: bool = True,
) -> Profilo:
    """Parametri che produce il costruttore del percorso scelto (modello costruito).

    Propaga le stesse eccezioni di ``build_model`` (blindato, codex/cursor).
    """
    provider, nome = config.resolve_model_provider(model_id)
    modello, srv = _modello(model_id, percorso, server)
    if pensiero is not None:
        modello = llm.con_pensiero(
            modello, pensiero, supporta_template=supporta_template, provider=provider)
    if max_tokens is not None and dataclasses.is_dataclass(modello):
        modello = dataclasses.replace(modello, max_tokens=max_tokens)
    grezzo = getattr(modello, "extra_body", None)
    # None resta None: e' lo stato del modello di oggi (rilettura col cieco della tappa 1).
    corpo = dict(grezzo or {})
    return Profilo(
        model_id=model_id,
        provider=provider,
        nome=nome,
        classe=f"{type(modello).__module__}.{type(modello).__qualname__}",
        locale=llm._e_locale(model_id),
        template=bool(getattr(modello, "_kairos_template", percorso == "localrouter")),
        server=srv,
        base_url=getattr(modello, "base_url", None),
        header=dict(getattr(modello, "default_headers", None) or {}),
        extra_headers=dict(getattr(modello, "extra_headers", None) or {}),
        temperature=getattr(modello, "temperature", None),
        top_p=getattr(modello, "top_p", None),
        top_k=corpo.get("top_k"),
        min_p=corpo.get("min_p"),
        cache_prompt=corpo.get("cache_prompt"),
        max_tokens=getattr(modello, "max_tokens", None),
        max_completion_tokens=getattr(modello, "max_completion_tokens", None),
        extra_body=None if grezzo is None else corpo,
        timeout=getattr(modello, "timeout", None),
        max_retries=getattr(modello, "max_retries", None),
    )








_LOCALE_MAX_TOKENS = 8000
_LOCALE_TIMEOUT_S = 170.0
_LOCALE_MAX_RETRIES = 0
# Ruoli che spengono il pensiero sul template a prescindere da provider e richiesta
# (prima in ``learning._configure_memory_model``): anche su un cloud con extra_body.
_RUOLI_PENSIERO_SEMPRE_SPENTO = frozenset({"memory"})


@dataclass(frozen=True)
class ProfiloRichiesta:
    """Cosa il costruttore imposta sul modello: solo le chiavi di ``valori``."""

    ruolo: str | None
    model_id: str
    provider: str
    percorso: str
    valori: dict[str, Any] = field(default_factory=dict)


# Tappa 6: profili per modello (config.PROFILI_MODELLI, da config/profili_modelli.yaml).
# Precedenza, dal piu' forte:
#   1. regole di ruolo (``memory``: pensiero sempre spento) e ``max_tokens=`` passato dal
#      chiamante per la singola chiamata (i tetti per ruolo KAIROS_MAX_TOKENS_*);
#   2. variabili d'ambiente scritte: KAIROS_TEMPERATURA (temperature),
#      KAIROS_CAMPIONAMENTO_LOCALE (top_p, top_k, min_p);
#   3. profilo del modello;
#   4. default di Hodegos (tappa 4).
# Senza profilo per il modello la richiesta e' identica a quella della tappa 4.
_PROVIDER_TEMPLATE = frozenset({"localrouter", "ollama"})


def profilo_modello(model_id: str, provider: str | None = None) -> dict[str, Any]:
    """Profilo del modello: prima il nome esatto, poi il primo glob nell'ordine del file.

    Si confrontano due forme: l'id col prefisso del provider (``localrouter:lmstudio:x``)
    e il nome senza (``lmstudio:x``). ``provider`` serve quando ``model_id`` e' gia'
    senza prefisso (percorso ``pensiero``: l'``id`` del modello Agno).
    """
    profili = config.PROFILI_MODELLI
    if not profili:
        return {}
    if provider is None:
        provider, _ = config.resolve_model_provider(model_id)
    if provider and model_id.startswith(f"{provider}:"):
        forme: tuple[str, ...] = (model_id, model_id[len(provider) + 1:])
    elif provider:
        forme = (f"{provider}:{model_id}", model_id)
    else:
        forme = (model_id,)
    for forma in forme:
        if forma in profili:
            return profili[forma]
    for modello, campi in profili.items():
        if any(fnmatch.fnmatchcase(forma, modello) for forma in forme):
            return campi
    return {}


RETRY_REASONING_EFFORT: ContextVar[str | None] = ContextVar("retry_reasoning_effort", default=None)




RESPONSE_SCHEMA: ContextVar[dict[str, Any] | None] = ContextVar("hodegos_response_schema", default=None)
# Only OpenAI-compatible APIs that honour response_format json_schema.
_PROVIDER_SCHEMA = frozenset({"localrouter", "openai"})


def retry_request_params(params: dict[str, Any], provider: str) -> dict[str, Any]:
    """Apply the call-scoped retry effort using the provider's existing field layout."""
    schema = RESPONSE_SCHEMA.get()
    if schema is not None and provider in _PROVIDER_SCHEMA:
        params = {**params, "response_format": {
            "type": "json_schema", "json_schema": {"name": "verdict", "schema": schema}}}
    effort = RETRY_REASONING_EFFORT.get()
    if effort is None:
        return params
    body = dict(params.get("extra_body") or {})
    template = provider in _PROVIDER_TEMPLATE or "chat_template_kwargs" in body
    return {**params, "extra_body": _corpo_con_profilo(
        body, {"reasoning_effort": effort}, template,
    )}


def _corpo_con_profilo(corpo: dict[str, Any], prof: dict[str, Any], template: bool) -> dict[str, Any]:
    """``extra_body`` con top_k/min_p, pensiero e reasoning_effort del profilo.

    ``reasoning_effort`` su un modello a template va SOLO in ``chat_template_kwargs``:
    llama.cpp trasforma il campo in cima in ``enable_thinking`` e il template torna al
    suo default (issue ggml-org/llama.cpp#32753, materiale/inkling_2311/RICERCA_INKLING.md).
    Sugli altri provider va nel campo ``reasoning_effort`` dell'API OpenAI.
    """
    nuovo = dict(corpo)
    if not config.CAMPIONAMENTO_DA_ENV:
        nuovo.update((k, prof[k]) for k in ("top_k", "min_p") if k in prof)
    if template:
        kwargs = dict(nuovo.get("chat_template_kwargs") or {})
        kwargs.update((k, prof[k]) for k in ("enable_thinking", "reasoning_effort") if k in prof)
        if kwargs:
            nuovo["chat_template_kwargs"] = kwargs
    elif "reasoning_effort" in prof:
        nuovo["reasoning_effort"] = prof["reasoning_effort"]
    return nuovo


def _campi_con_profilo(valori: dict[str, Any], prof: dict[str, Any], campi: frozenset[str]) -> None:
    """temperature/top_p/max_tokens del profilo, dove l'env non li ha scritti."""
    if "max_tokens" in prof and "max_tokens" in campi:
        valori["max_tokens"] = prof["max_tokens"]
    if "temperature" in prof and "temperature" in campi and not config.TEMPERATURA_DA_ENV:
        valori["temperature"] = prof["temperature"]
    if "top_p" in prof and "top_p" in campi and not config.CAMPIONAMENTO_DA_ENV:
        valori["top_p"] = prof["top_p"]


def _valori_locale() -> dict[str, Any]:
    campionamento = config.CAMPIONAMENTO_LOCALE or {}
    corpo = {k: campionamento[k] for k in ("top_k", "min_p", "cache_prompt") if k in campionamento}



    corpo["chat_template_kwargs"] = {"preserve_thinking": True}
    return {
        "max_tokens": _LOCALE_MAX_TOKENS,
        # Divergenza conservata: qui KAIROS_TEMPERATURA vuota = None (temperatura del
        # server), nel percorso ``agno`` = 0,7; e senza campionamento resta la temperatura.
        "temperature": config.TEMPERATURA_LOCALE,
        "top_p": campionamento.get("top_p"),
        "extra_body": corpo,
        "timeout": config.LLM_CALL_TIMEOUT_S or _LOCALE_TIMEOUT_S,
        "max_retries": _LOCALE_MAX_RETRIES,
    }


def _valori_locale_profilo(model_id: str) -> dict[str, Any]:
    valori = _valori_locale()
    prof = profilo_modello(model_id, "localrouter")
    if prof:
        _campi_con_profilo(valori, prof, frozenset({"max_tokens", "temperature", "top_p"}))
        valori["extra_body"] = _corpo_con_profilo(valori["extra_body"], prof, template=True)
    return valori


def _valori_agno_profilo(model_id: str, provider: str, corpo: dict[str, Any] | None,
                         campi: frozenset[str]) -> dict[str, Any]:
    valori = _valori_agno(provider, corpo, campi)
    prof = profilo_modello(model_id, provider)
    if not prof:
        return valori
    _campi_con_profilo(valori, prof, campi)
    if "extra_body" in campi:
        prima = valori.get("extra_body", corpo)
        nuovo = _corpo_con_profilo(dict(prima or {}), prof, template=provider in _PROVIDER_TEMPLATE)
        if nuovo != (prima or {}):
            valori["extra_body"] = nuovo
    return valori


def _valori_agno(provider: str, corpo: dict[str, Any] | None, campi: frozenset[str]) -> dict[str, Any]:
    campionamento = config.CAMPIONAMENTO_LOCALE
    if provider not in llm._PROVIDER_LOCALI or not campionamento:
        return {}
    nuovo = dict(corpo or {})
    nuovo.update(top_k=campionamento["top_k"], min_p=campionamento["min_p"])
    if "cache_prompt" in campionamento:
        nuovo["cache_prompt"] = campionamento["cache_prompt"]
    valori: dict[str, Any] = {"extra_body": nuovo}
    valori.update((k, campionamento[k]) for k in ("temperature", "top_p") if k in campi)
    return valori


def _valori_pensiero(ruolo: str | None, nome: str, provider: str, corpo: dict[str, Any] | None,
                     acceso: bool | None, template: bool) -> dict[str, Any]:
    nuovo = dict(corpo or {})
    if ruolo in _RUOLI_PENSIERO_SEMPRE_SPENTO:
        kwargs = dict(nuovo.get("chat_template_kwargs") or {})
        kwargs["enable_thinking"] = False
        nuovo["chat_template_kwargs"] = kwargs
        return {"extra_body": nuovo}
    prof = profilo_modello(nome, provider)
    if "enable_thinking" in prof:
        acceso = prof["enable_thinking"]
    valori = _valori_pensiero_base(nome, provider, nuovo, acceso, template)
    if prof and valori:
        valori["extra_body"] = _corpo_con_profilo(valori["extra_body"], prof, template)
    return valori


def _valori_pensiero_base(nome: str, provider: str, nuovo: dict[str, Any],
                          acceso: bool | None, template: bool) -> dict[str, Any]:
    if acceso:
        return {}
    if "gpt-oss" in nome.lower():
        # Il template non spegne gpt-oss: il ragionamento e' obbligatorio.
        nuovo["reasoning_effort"] = "low"
    elif provider == "openrouter":



        if not llm._pensiero_spegnibile_openrouter(nome):
            return {}
        nuovo["reasoning"] = {"enabled": False}
    elif template:
        kwargs = dict(nuovo.get("chat_template_kwargs") or {})
        kwargs["enable_thinking"] = False
        nuovo["chat_template_kwargs"] = kwargs
    else:
        return {}
    return {"extra_body": nuovo}


def profilo(
    ruolo: str | None,
    model_id: str,
    *,
    percorso: Literal["localrouter", "agno", "pensiero"] = "agno",
    provider: str | None = None,
    corpo: dict[str, Any] | None = None,
    campi: frozenset[str] = frozenset(),
    pensiero: bool | None = None,
    template: bool = True,
) -> ProfiloRichiesta:
    """Parametri della richiesta per ``model_id`` nel percorso del costruttore.

    Args:
        ruolo: ruolo della chiamata; oggi conta solo ``memory`` (pensiero sempre spento).
        model_id: id con prefisso; nel percorso ``pensiero`` l'``id`` del modello Agno.
        percorso: ``localrouter`` = tutti i campi di ``build_model_for``; ``agno`` =
            campionamento sopra il modello del registro (``llm.build_model``);
            ``pensiero`` = ``extra_body`` per spegnere il ragionamento (``con_pensiero``).
        provider: prefisso gia' noto (``None`` = da ``model_id``).
        corpo: ``extra_body`` attuale del modello, su cui si costruisce il nuovo.
        campi: campi del modello Agno (``agno``: temperature/top_p solo se esistono).
        pensiero: ``True`` lo lascia acceso; ``None``/``False`` lo spengono.
        template: il modello legge ``chat_template_kwargs``.

    Returns:
        ``valori`` vuoto = il costruttore non tocca niente.
    """
    if provider is None:
        provider, _ = config.resolve_model_provider(model_id)
    if percorso == "localrouter":
        valori = _valori_locale_profilo(model_id)
    elif percorso == "agno":
        valori = _valori_agno_profilo(model_id, provider, corpo, campi)
    elif percorso == "pensiero":
        valori = _valori_pensiero(ruolo, model_id, provider, corpo, pensiero, template)
    else:
        raise ValueError(f"percorso sconosciuto: {percorso}")
    return ProfiloRichiesta(ruolo=ruolo, model_id=model_id, provider=provider,
                            percorso=percorso, valori=valori)


def _server_lr(servizio: str) -> tuple[str | None, dict[str, str]]:
    """(nome, {base, key}) del server nominato, o il default del pool."""
    pool = config.localrouter_servers()
    _, _, nome = servizio.partition(":")
    if nome:
        if nome not in pool:
            raise KeyError(servizio)
        return nome, pool[nome]
    if pool:
        primo = next(iter(pool))
        return primo, pool[primo]
    return None, {"base": config.LOCALROUTER_API_BASE, "key": config.LOCALROUTER_API_KEY}


def accesso(servizio: str) -> Accesso:
    """Base e sorgente della chiave di un servizio di inferenza.

    Servizi: groq, openrouter, openai, anthropic, google, ollama, localrouter,
    localrouter:<server del pool>.
    """
    if servizio == "ollama":
        return Accesso(servizio, config.OLLAMA_HOST + "/v1", "fisso:'ollama' (dummy)")
    if servizio == "localrouter" or servizio.startswith("localrouter:"):
        nome, cfg = _server_lr(servizio)
        base = cfg["base"] + "/v1"
        if nome:
            return Accesso(servizio, base, f"yaml localrouters:{nome}")
        return Accesso(servizio, base, "config.LOCALROUTER_API_KEY / default 'sk-local'")
    if servizio not in _SERVIZI_CON_CHIAVE:
        raise KeyError(servizio)
    if servizio == "google":
        from kairos.extensions.providers import google

        sorgente = ("config.GOOGLE_API_KEYS (pool, next_google_key)"
                    if config.GOOGLE_API_KEYS else "credentials:google")
        return Accesso(servizio, google._BASE_URL, sorgente)
    attr = credentials.SERVICES[servizio]["api_key"]
    if credentials.configured(servizio, f"{servizio}_provider"):
        sorgente = f"credentials:{servizio} -> config.{attr}"
    else:
        sorgente = f"config.{attr}"
    base = {"groq": config.GROQ_API_BASE, "openrouter": config.OPENROUTER_API_BASE}.get(servizio)
    return Accesso(servizio, base, sorgente)


def _chiave(servizio: str) -> str:
    """Delega a Cliduco: Hodegos non tiene chiavi."""
    from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco

    return _cliduco.chiave(servizio)


def cambia(ruolo: str, model_id: str, *, temporaneo: bool = False) -> None:
    """Mette ``model_id`` in testa al ruolo.

    Definitivo: riscrive la catena in ``routing_chains`` (``salva_catena``).
    Temporaneo: stato di ``model_switch`` (vale per i ruoli generali e i daimon,
    come ``catena(fonte="runtime")``; ``ruolo`` non serve a scegliere).
    ``model_switch`` non ha un setter pubblico: la riga e' quella di ``answer``.
    """
    if not temporaneo:
        resto = [m for m in catena(ruolo, fonte="grezza") if m != model_id]
        salva_catena(ruolo, [model_id, *resto])
        return
    adesso = model_switch._iso(model_switch._utc())
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO model_switch_state "
            "(singleton, active_model, home_model, activated_at, last_specialist_at) "
            "VALUES (1, ?, ?, ?, ?) "
            "ON CONFLICT(singleton) DO UPDATE SET active_model=excluded.active_model, "
            "home_model=excluded.home_model, activated_at=excluded.activated_at, "
            "last_specialist_at=excluded.last_specialist_at",
            (model_id, model_switch._home_model(), adesso, adesso),
        )


def invalida_catalogo() -> None:
    """Svuota la cache del catalogo (test e ``get_catalog(force=True)``)."""
    with _catalogo_lock:
        _catalogo_cache.clear()


def _cached_catalog(key: tuple[str, str | None]) -> tuple[list[ModelloCatalogo], bool] | None:
    with _catalogo_lock:
        hit = _catalogo_cache.get(key)
        return (list(hit[1]), hit[2]) if hit and time.monotonic() < hit[0] else None


def cached_context(chat_url: httpx.URL, model: str) -> int | None:
    """Context of a model from the still valid catalog of the server behind `chat_url`; never reads the network."""
    for name, cfg in config.localrouter_servers().items():
        if httpx.URL(cfg["base"].rstrip("/") + "/v1/chat/completions") != chat_url:
            continue
        models, _ = _cached_catalog(("localrouter", name)) or ([], False)
        value = next((m.raw.get("context_length") for m in models if m.id == model), None)
        return value if isinstance(value, int) and value > 0 else None
    return None


def _store_catalog(key: tuple[str, str | None], models: list[ModelloCatalogo], answered: bool) -> None:
    """Keep a read; a failed one lasts briefly and never replaces a catalog that is still valid."""
    now = time.monotonic()
    with _catalogo_lock:
        hit = _catalogo_cache.get(key)
        if not answered and hit and hit[2] and now < hit[0]:
            return
        _catalogo_cache[key] = (now + (CATALOGO_TTL if answered else CATALOG_FAILURE_TTL), list(models), answered)


def _modelli_noti(servizio: str, prefissi: tuple[str, ...]) -> list[ModelloCatalogo]:
    out: list[ModelloCatalogo] = []
    for model_id in prefissi:
        _, _, nome = model_id.partition(":")
        out.append(ModelloCatalogo(
            id=nome, model_id=model_id, servizio=servizio, raw={}))
    return out


_warned_servers: set[str] = set()


def _fetch_localrouter(server: str, base: str, key: str, *, load: str = "") -> list[ModelloCatalogo] | None:
    """Models served by one server; None when it gave no readable catalog. ``load``: see ``with_windows``."""
    headers = dict(config.client_headers_locale())
    key = (key or "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    def read() -> httpx.Response:
        return httpx.get(
            base.rstrip("/") + "/v1/models",
            headers=headers,
            timeout=httpx.Timeout(CATALOG_READ_S, connect=CATALOG_READ_S / 2),
        )

    try:
        try:
            r = read()
        except httpx.TimeoutException:
            r = read()
        r.raise_for_status()
        righe = r.json().get("data", [])
    except Exception as exc:
        logger.warning("localrouter catalog '%s' unavailable (%s)", server, type(exc).__name__)
        return None
    out: list[ModelloCatalogo] = []
    if not isinstance(righe, list):
        return None

    def ask(path: str, body: dict[str, Any] | None = None) -> Any:
        url = base.rstrip("/") + path
        r = (httpx.get(url, timeout=CATALOG_READ_S, headers=headers) if body is None else
             httpx.post(url, timeout=config.LLM_CALL_TIMEOUT_S or _LOCALE_TIMEOUT_S, headers=headers, json=body))
        try:
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPStatusError, ValueError):
            return None

    try:
        righe = with_windows(righe, ask, load)
    except httpx.HTTPError as exc:
        logger.debug("window of '%s' not read (%s)", server, type(exc).__name__)
    else:
        silent = [r["id"] for r in righe if isinstance(r, dict) and r.get("id") and r.get("loaded") is not False]
        if (silent and not config.CONTESTO_CONFIGURATO and base not in _warned_servers
                and not any(finestra_servita(r) for r in righe)):
            _warned_servers.add(base)
            logger.warning(
                "model server '%s' does not declare the context window of %s: assuming %d tokens. "
                "Set KAIROS_CONTESTO_TOKEN to its real window, or long chats may be cut or refused.",
                server, ", ".join(map(str, silent[:3])), config.CONTESTO_TOKEN)
    for riga in righe:
        if not isinstance(riga, dict):
            continue
        mid = riga.get("id")
        if isinstance(mid, str) and mid:
            out.append(ModelloCatalogo(
                id=mid,
                model_id=f"localrouter:{mid}",
                servizio="localrouter",
                server=server,
                raw=dict(riga),
            ))
    return out


def _fetch_groq() -> list[ModelloCatalogo] | None:
    """Live catalog of the key used for inference; None when it could not be read."""
    try:
        r = httpx.get(
            config.GROQ_API_BASE + "/models",
            headers={"Authorization": f"Bearer {accesso('groq').chiave()}"},
            timeout=10.0,
        )
        r.raise_for_status()
        righe = r.json().get("data", [])
        return [ModelloCatalogo(id=riga["id"], model_id=f"groq:{riga['id']}",
                               servizio="groq", raw=dict(riga))
                for riga in righe if isinstance(riga, dict) and riga.get("id")]
    except Exception:
        logger.warning("groq catalog unavailable")
        return None


def modello_capace(model_id: str, capacita: str = "vision") -> bool:
    """Capacita' del MODELLO: collaudo, metadati live, lista nota datata.

    Un flag del provider non descrive tutti i suoi modelli. Le modalita'
    OpenRouter distinguono ingresso (vision/OCR) da uscita (image).
    """
    try:
        with db.connect() as conn:
            presente = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='dmn_collaudo_models'"
            ).fetchone()
            row = (conn.execute(
                "SELECT capabilities FROM dmn_collaudo_models WHERE model_id=?",
                (model_id,),
            ).fetchone() if presente else None)
        if row and capacita in (row["capabilities"] or "").split(","):
            return True
    except Exception:
        pass
    if capacita == "vision" and model_id in config.MODELLI_VISION_NOTI:
        return True
    servizio, nome = config.resolve_model_provider(model_id)
    try:
        modelli = catalogo(servizio)
    except KeyError:
        modelli = []
    raw = next((m.raw for m in modelli if m.model_id == model_id), {})
    campo = "output_modalities" if capacita == "image" else "input_modalities"
    arch = raw.get("architecture") or {}
    if capacita in raw.get("capabilities", []):
        return True
    if campo in arch or campo in raw:
        return "image" in arch.get(campo, raw.get(campo, []))
    # Il catalogo OpenRouter descrive anche i modelli serviti direttamente.
    # Solo identita' esatta: nessuna deduzione dal nome della famiglia/provider.
    if servizio in {"groq", "openai", "anthropic", "google"}:
        identita = nome if "/" in nome else f"{servizio}/{nome}"
        raw = next((m.raw for m in catalogo("openrouter") if m.id == identita), {})
        return "image" in (raw.get("architecture") or {}).get(campo, [])
    return False


def filtra_capacita_cloud(ruolo: str, modelli: list[str]) -> list[str]:
    """Anche le riserve rispettano la capacita', senza cambiare il routing GPU."""
    if not _catene.solo_cloud_installato() or ruolo not in {"vista", "vision", "ocr", "image"}:
        return modelli
    capacita = "image" if ruolo == "image" else "vision"
    return [m for m in modelli if modello_capace(m, capacita)]


def risposta_capacita_assente(ruolo: str, lingua: str = "it") -> str:
    """Risposta di configurazione, distinta da un guasto dei modelli."""
    if not _catene.solo_cloud_installato() or ruolo not in {"vista", "vision", "ocr", "image"}:
        return ""
    if ruolo in {"vista", "vision", "ocr"}:
        elenco = _components.component('elenco', None)

        if elenco is not None and elenco.assegnazione_motore("occhio") is not None:
            return ""
    if catena(ruolo):
        return ""
    from kairos.core.messaggi import t as default_translation
    t = getattr(_components.component("interfaccia", None), "t", default_translation)

    return t("motore.generazione_assente" if ruolo == "image" else "motore.vista_assente", lingua)


def _fetch_openrouter() -> list[ModelloCatalogo] | None:
    """Live OpenRouter catalog; None when it could not be read."""
    headers: dict[str, str] = {}
    # Stessa porta dei consumatori (tappa 2): Cliduco via accesso(), non solo env.
    key = (accesso("openrouter").chiave() or "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        r = httpx.get(
            config.OPENROUTER_API_BASE.rstrip("/") + "/models",
            headers=headers,
            timeout=10.0,
        )
        r.raise_for_status()
        righe = r.json().get("data", [])
    except Exception as exc:
        logger.warning("openrouter catalog unavailable: %s", exc)
        return None
    out: list[ModelloCatalogo] = []
    if not isinstance(righe, list):
        return None
    for riga in righe:
        if not isinstance(riga, dict):
            continue
        mid = riga.get("id")
        if isinstance(mid, str) and mid:
            out.append(ModelloCatalogo(
                id=mid,
                model_id=f"openrouter:{mid}",
                servizio="openrouter",
                raw=dict(riga),
            ))
    return out


def _pezzo_localrouter(
    nome: str, base: str, key: str, *, force: bool,
) -> tuple[list[ModelloCatalogo], bool]:
    """One server of the pool and whether it answered; reuses its own cache while valid."""
    chiave = ("localrouter", nome)
    if not force and (hit := _cached_catalog(chiave)) is not None:
        return hit
    pezzo = _fetch_localrouter(nome, base, key)
    _store_catalog(chiave, pezzo or [], pezzo is not None)
    return pezzo or [], pezzo is not None


def _leggi_catalogo(
    servizio: str, server: str | None, *, force: bool = False,
) -> tuple[list[ModelloCatalogo], bool]:
    """The models read and whether every source answered."""
    catalog = _components.component("provider_catalogs", {}).get(servizio)
    if catalog is not None:
        return _modelli_noti(servizio, catalog()), True
    if servizio == "google":
        return _modelli_noti("google", _GOOGLE_NOTI), True
    if servizio in ("openrouter", "groq"):
        letto = _fetch_openrouter() if servizio == "openrouter" else _fetch_groq()
        return letto or [], letto is not None
    if servizio != "localrouter":
        raise KeyError(servizio)
    pool = config.localrouter_servers()
    if server is not None:
        if server not in pool:
            logger.warning("localrouter catalog: server '%s' not in the pool", server)
            return [], True
        cfg = pool[server]
        return _pezzo_localrouter(server, cfg["base"], cfg["key"], force=force)
    out: list[ModelloCatalogo] = []
    answered = True
    for nome, cfg in pool.items():
        pezzo, ok = _pezzo_localrouter(nome, cfg["base"], cfg["key"], force=force)
        out.extend(pezzo)
        answered = answered and ok
    return out, answered


def catalogo(
    servizio: str,
    *,
    server: str | None = None,
    force: bool = False,
) -> list[ModelloCatalogo]:
    """Modelli noti o live per un servizio di inferenza.

    ``localrouter``: ``GET {base}/v1/models`` (un server, o tutti se ``server``
    e' None). ``openrouter``/``groq``: ``GET {base}/models``. ``codex``/``google``: liste
    note unificate. Cache per ``(servizio, server)`` con ``CATALOGO_TTL``;
    a failed read lasts only ``CATALOG_FAILURE_TTL``.
    Un giro su tutti i server riusa i pezzi gia' in cache per singolo server
    (e viceversa): stessa chiave di servizio/server, stessa richiesta HTTP.
    """
    chiave = (servizio, server)
    if not force and (hit := _cached_catalog(chiave)) is not None:
        return hit[0]
    letto, answered = _leggi_catalogo(servizio, server, force=force)
    # A failed server of the pool already has its own brief entry: a second one would add to its wait.
    if answered or servizio != "localrouter":
        _store_catalog(chiave, letto, answered)
    return list(letto)
