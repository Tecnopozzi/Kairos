"""
Registry centrali di Kairos — il cuore dell'estensibilità
=================================================================
Ogni capability (tool, canale, provider, voce, hook) si registra qui a
import-time chiamando la register_*() corrispondente dal proprio file in
kairos/extensions/. Il core dispatcha tramite questi registry: MAI if/elif
sui nomi, MAI dispatch hardcoded.

Aggiungere una capability = aggiungere un file che chiama register_*().
Nessuna modifica a questo file per una nuova capability: si tocca solo per
introdurre un NUOVO TIPO di estensione.
"""

from __future__ import annotations

import inspect
import logging
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, runtime_checkable

from kairos.core.schemas import (
    ACCESS_LEVELS,
    AccessLevel,
    ChatResult,
    InboundMessage,
    OutboundMessage,
    PersonaSpec,
    UserContext,
)
from kairos.core import db as _db

logger = logging.getLogger("kairos.registries")


# ═════════════════════════════════════════════════════════════════
# 1. TOOL REGISTRY
# ═════════════════════════════════════════════════════════════════

# handler: (args, ctx) -> dict (risultato serializzabile)
ToolHandler = Callable[[dict[str, Any], UserContext], Any]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]                 # JSON Schema (function-calling)
    handler: ToolHandler
    min_access: AccessLevel = "standard"
    tags: tuple[str, ...] = ()
    domini: tuple[str, ...] = ()


_TOOLS: dict[str, ToolSpec] = {}


def register_tool(spec: ToolSpec) -> None:
    """Registra un tool. Chiamata a import-time da extensions/tools/<x>.py."""
    if spec.name in _TOOLS:
        raise ValueError(f"Tool già registrato: '{spec.name}'")
    _TOOLS[spec.name] = spec
    logger.debug("Tool registrato: %s", spec.name)


def _access_ok(have: str, need: str) -> bool:
    return ACCESS_LEVELS.index(have) >= ACCESS_LEVELS.index(need)  # type: ignore[arg-type]


def get_tools_for_access(level: AccessLevel) -> list[ToolSpec]:
    """Tool visibili a un dato livello di accesso (C2)."""
    return [t for t in _TOOLS.values() if _access_ok(level, t.min_access)]


def tools_json_schema(level: AccessLevel) -> list[dict[str, Any]]:
    """Schema function-calling dei tool ammessi per quel livello."""
    return [
        {"type": "function",
         "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
        for t in get_tools_for_access(level)
    ]


def execute_tool(name: str, args: dict[str, Any], ctx: UserContext, *, spec: ToolSpec | None = None) -> Any:
    """Dispatcher tool con controllo accesso (C2).

    Accetta anche la spec già risolta dalla testa strumenti: ne conserva
    gestore e permessi per l'intera esecuzione, pur registrando l'esito integrale.
    """
    iniziato = time.perf_counter()
    spec = spec or _TOOLS.get(name)
    if spec is None:
        risultato = {"error": f"tool sconosciuto: {name}"}
    elif not _access_ok(ctx.access, spec.min_access):
        risultato = {"error": f"access denied to '{name}' for level '{ctx.access}'"}
    else:
        try:
            from kairos.core import perimetro

            with perimetro.ambito(ctx.perimetro):
                risultato = perimetro.controlla(ctx, spec.domini, f"tool:{name}")
                if risultato is None:
                    risultato = spec.handler(args, ctx)
        except Exception as exc:
            from kairos.extensions.observability import traccia_gusci
            traccia_gusci.registra_strumento(
                name, args, {}, errore=f"{type(exc).__name__}: {exc}",
                ms=(time.perf_counter() - iniziato) * 1000,
            )
            raise
    from kairos.extensions.observability import traccia_gusci
    errore = risultato.get("error", "") if isinstance(risultato, dict) else ""
    traccia_gusci.registra_strumento(
        name, args, risultato, errore=errore,
        ms=(time.perf_counter() - iniziato) * 1000,
    )
    return risultato


# ═════════════════════════════════════════════════════════════════
# 2. CHANNEL REGISTRY
# ═════════════════════════════════════════════════════════════════

# La pipeline è sync: Callable[[InboundMessage], OutboundMessage].
Pipeline = Callable[[InboundMessage], OutboundMessage]


@runtime_checkable
class Channel(Protocol):
    name: str
    def start(self, pipeline: Pipeline) -> None: ...
    def push(self, raw_channel_id: str, outbound: OutboundMessage) -> None: ...


_CHANNELS: dict[str, Callable[[], Channel]] = {}
_ACTIVE_CHANNELS: dict[str, Channel] = {}


def register_channel(name: str, factory: Callable[[], Channel]) -> None:
    """Registra una factory di canale. Chiamata da extensions/channels/<x>.py."""
    if name in _CHANNELS:
        raise ValueError(f"Canale già registrato: '{name}'")
    _CHANNELS[name] = factory
    logger.debug("Canale registrato: %s", name)


def build_channel(name: str) -> Channel:
    if name not in _CHANNELS:
        raise KeyError(f"Canale non registrato: '{name}'")
    return _CHANNELS[name]()


def set_active_channel(name: str, channel: Channel) -> None:
    """Registra l'istanza viva di un canale, usata per push proattivi."""
    _ACTIVE_CHANNELS[name] = channel


def get_active_channel(name: str) -> Channel | None:
    """Istanza viva del canale, se avviata."""
    return _ACTIVE_CHANNELS.get(name)


def channel_names() -> list[str]:
    return list(_CHANNELS)


# ═════════════════════════════════════════════════════════════════
# 2b. PERSONA REGISTRY (specialisti invisibili)
# ═════════════════════════════════════════════════════════════════

_PERSONAS: dict[str, PersonaSpec] = {}
_SCOPED_PERSONAS: dict[str, dict[str, PersonaSpec]] = {}
_DAIMON_OWNER_SCOPES: dict[str, str] = {}
_DAIMON_SENZA_OWNER: set[str] = set()

_db.register_ddl("""
CREATE TABLE IF NOT EXISTS daimon_scope_owners (
    name TEXT PRIMARY KEY,
    scope TEXT NOT NULL
);
""")


def register_persona(spec: PersonaSpec, *, scope: str = "") -> None:
    """Registra una persona. Chiamata da extensions/daimones/<nome>.py."""
    target = _SCOPED_PERSONAS.setdefault(scope, {}) if scope else _PERSONAS
    if spec.name in target:
        raise ValueError(f"Persona già registrata: '{spec.name}'")
    if len(inspect.signature(spec.handle).parameters) != 2:
        raise ValueError(f"Persona '{spec.name}': handle deve avere firma (task, ctx)")
    from kairos.core.perimetro import proteggi_daimon

    target[spec.name] = proteggi_daimon(spec)
    logger.debug("Persona registrata: %s", spec.name)


def _current_personas() -> dict[str, PersonaSpec]:
    """Le specializzazioni del prodotto valgono solo nella sua modalita'."""
    from kairos import config

    return {**_PERSONAS, **_SCOPED_PERSONAS.get(config.USO, {})}


def get_persona(name: str) -> PersonaSpec:
    personas = _current_personas()
    if name not in personas:
        name = next((s.name for s in personas.values() if s.model_name and s.model_name == name), name)
    if name not in personas:
        raise KeyError(f"Persona non registrata: '{name}'")
    return personas[name]


def model_daimon_name(name: str) -> str:
    """Render a public handle without changing persisted routing identities."""
    try:
        spec = get_daimon(name)
    except KeyError:
        return name
    return spec.model_name or spec.name


def limita_daimon_a_scope(name: str, scope: str) -> None:
    """Rende un daimon utente eseguibile soltanto dal suo creatore."""
    if name not in _current_personas():
        raise KeyError(f"Persona non registrata: '{name}'")
    _DAIMON_OWNER_SCOPES[name] = scope
    _DAIMON_SENZA_OWNER.discard(name)
    with _db.connect() as conn:
        conn.execute(
            "INSERT INTO daimon_scope_owners(name, scope) VALUES (?, ?) "
            "ON CONFLICT(name) DO UPDATE SET scope=excluded.scope",
            (name, scope),
        )


def proprietario_daimon(name: str) -> str | None:
    """Scope proprietario del daimon, se privato."""
    owner = _DAIMON_OWNER_SCOPES.get(name)
    if owner is not None:
        return owner
    if name in _DAIMON_SENZA_OWNER:
        return None
    try:
        with _db.connect() as conn:
            tabella = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                "AND name = 'daimon_scope_owners'"
            ).fetchone()
            if tabella is None:
                return None
            riga = conn.execute(
                "SELECT scope FROM daimon_scope_owners WHERE name = ?", (name,)
            ).fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc).lower():
            raise
        return None
    if riga is None:
        _DAIMON_SENZA_OWNER.add(name)
        return None
    owner = str(riga["scope"])
    _DAIMON_OWNER_SCOPES[name] = owner
    return owner


def get_daimon_for_context(name: str, ctx: UserContext) -> PersonaSpec:
    """Restituisce il daimon solo se livello e scope autorizzano l'esecuzione."""
    spec = get_persona(name)
    if not _access_ok(ctx.access, spec.min_access):
        raise PermissionError(f"accesso negato al daimon '{name}'")
    try:
        owner = proprietario_daimon(name)
    except sqlite3.OperationalError as exc:
        raise PermissionError(
            f"impossibile verificare lo scope del daimon '{name}'"
        ) from exc
    if owner is not None and owner != ctx.memory_scope:
        raise PermissionError(f"accesso negato al daimon '{name}' per questo scope")
    from kairos.core import perimetro

    rifiuto = perimetro.controlla(ctx, spec.domini, f"daimon:{name}")
    if rifiuto is not None:
        raise PermissionError(rifiuto["error"])
    return spec


def unregister_daimon(name: str) -> None:
    """Annulla una registrazione runtime incompleta."""
    _PERSONAS.pop(name, None)
    for personas in _SCOPED_PERSONAS.values():
        personas.pop(name, None)
    _DAIMON_OWNER_SCOPES.pop(name, None)
    _DAIMON_SENZA_OWNER.discard(name)
    try:
        with _db.connect() as conn:
            conn.execute("DELETE FROM daimon_scope_owners WHERE name = ?", (name,))
    except Exception:
        pass


def persona_names() -> list[str]:
    return list(_current_personas())


def all_personas() -> list[PersonaSpec]:
    return list(_current_personas().values())


# Alias canonici "daimon" (le facoltà di Kairos). Stesso registry delle persona.
register_daimon = register_persona
get_daimon = get_persona
daimon_names = persona_names
all_daimones = all_personas


# ═════════════════════════════════════════════════════════════════
# 3. PROVIDER REGISTRY (chiave = prefix del model_id)
# ═════════════════════════════════════════════════════════════════

# build_model: (model_name) -> oggetto modello Agno (per provider OpenAI-compatible)
ModelBuilder = Callable[[str], Any]
# complete: (model_name, prompt, system) -> testo. Per provider NON-Agno (es. CLI Codex).
DirectComplete = Callable[[str, str, str], str]


@dataclass(frozen=True)
class AbbonamentoCLI:
    """Servizio tramite account CLI: sonde senza inferenza e senza eccezioni."""

    nome: str
    installato: Callable[[], bool]
    collegato: Callable[[], bool]
    modelli: Callable[[], list[str]]
    come_collegarsi: str
    sito: str
    collega: Callable[[], dict] | None = None


@dataclass(frozen=True)
class ProviderSpec:
    prefix: str                                # "openrouter", "localrouter", "codex", ...
    build_model: ModelBuilder | None = None    # via Agno (OpenAI-compatible)
    complete: DirectComplete | None = None     # via funzione diretta (CLI/SDK custom)
    supports_vision: bool = False
    supports_tools: bool = True
    abbonamento: AbbonamentoCLI | None = None

    def __post_init__(self) -> None:
        if self.build_model is None and self.complete is None:
            raise ValueError(f"Provider '{self.prefix}': serve build_model o complete")


_PROVIDERS: dict[str, ProviderSpec] = {}


def register_provider(spec: ProviderSpec) -> None:
    """Registra un provider LLM. Chiamata da extensions/providers/<x>.py."""
    if spec.prefix in _PROVIDERS:
        raise ValueError(f"Provider già registrato: '{spec.prefix}'")
    from kairos.extensions.observability.registro_modelli import osserva_provider
    _PROVIDERS[spec.prefix] = osserva_provider(spec)
    logger.debug("Provider registrato: %s", spec.prefix)


def get_provider(prefix: str) -> ProviderSpec:
    if prefix not in _PROVIDERS:
        raise KeyError(f"Provider non registrato: '{prefix}'")
    return _PROVIDERS[prefix]


def provider_prefixes() -> list[str]:
    return list(_PROVIDERS)


# ═════════════════════════════════════════════════════════════════
# 3b. PROMPT INSTRUCTION REGISTRY
# ═════════════════════════════════════════════════════════════════

PersonInstruction = Callable[[UserContext], str]

_HEAD_INSTRUCTIONS: dict[str, str] = {}
_PERSON_INSTRUCTIONS: dict[str, PersonInstruction] = {}


def register_head_instruction(name: str, text: str) -> None:
    """Registra testo universale per la testa, stabile e ordinato per nome."""
    if name in _HEAD_INSTRUCTIONS:
        raise ValueError(f"Istruzione di testa già registrata: '{name}'")
    _HEAD_INSTRUCTIONS[name] = text.strip()


def register_person_instruction(name: str, fn: PersonInstruction) -> None:
    """Registra istruzione dipendente dalla persona o dal momento."""
    if name in _PERSON_INSTRUCTIONS:
        raise ValueError(f"Istruzione di persona già registrata: '{name}'")
    _PERSON_INSTRUCTIONS[name] = fn


def head_instructions() -> list[str]:
    """Testi universali in ordine stabile per nome."""
    return [_HEAD_INSTRUCTIONS[name] for name in sorted(_HEAD_INSTRUCTIONS)]


def person_instructions(ctx: UserContext) -> list[str]:
    """Testi validi per questo contesto, in ordine stabile per nome."""
    testi = []
    for name in sorted(_PERSON_INSTRUCTIONS):
        try:
            text = (_PERSON_INSTRUCTIONS[name](ctx) or "").strip()
        except Exception:
            # Un'istruzione guasta non deve far cadere il turno di chi scrive.
            logging.getLogger("kairos.registries").warning(
                "istruzione di persona '%s' fallita", name, exc_info=True,
            )
            continue
        if text:
            testi.append(text)
    return testi


# ═════════════════════════════════════════════════════════════════
# 4. HOOK REGISTRY (plugin comportamentali, stile Hermes)
# ═════════════════════════════════════════════════════════════════

# Punti supportati. Aggiungere un punto qui è una modifica di CONTRATTO.
HOOK_POINTS: tuple[str, ...] = (
    "pre_route",         # (InboundMessage, ctx) -> InboundMessage
    "post_route",        # (RouteDecision, ctx) -> RouteDecision  (qui logga C3)
    "pre_tool",          # (dict args, ctx) -> dict args
    "tool_before_execute",  # (dict chiamata, ctx) -> dict con eventuale rifiuto prima degli effetti
    "post_tool",         # (dict result, ctx) -> dict result
    "before_delivery",   # (None, ctx) -> None (osservazione prima di D)
    "turn_end",          # (OutboundMessage, ctx) -> None (osservazione uscita definitiva)
    "transform_output",  # (OutboundMessage, ctx) -> OutboundMessage  (personalità)
    "l1_tools",          # (list[Callable], ctx) -> list[Callable]  (tool extra per L1)
    "daimon_tools",      # (list[Callable], ctx) -> list[Callable]  (tool extra per daimon)
    "daimon_run_facts",  # (dict, ctx) -> dict  (fatti meccanici da una run)
    "daimon_signal_facts",  # (dict, ctx) -> dict  (righe segnale meccanico)
    "daimon_fatto_gate",  # (dict, ctx) -> dict  (gate meccanici sul FATTO)
)


@dataclass(order=True)
class _HookEntry:
    priority: int
    fn: Callable = field(compare=False)


_HOOKS: dict[str, list[_HookEntry]] = {p: [] for p in HOOK_POINTS}


def register_hook(point: str, fn: Callable, *, priority: int = 100) -> None:
    """Registra un hook su un punto noto. Eseguiti in ordine di priorità crescente."""
    if point not in _HOOKS:
        raise ValueError(f"Hook point sconosciuto: '{point}' (validi: {HOOK_POINTS})")
    _HOOKS[point].append(_HookEntry(priority, fn))
    _HOOKS[point].sort()
    logger.debug("Hook registrato su %s (prio=%d)", point, priority)


def run_hooks(point: str, payload: Any, ctx: UserContext) -> Any:
    """Esegue gli hook di un punto in catena: ognuno può trasformare il payload.

    Un hook che ritorna None lascia il payload invariato (è un osservatore).
    """
    if point not in _HOOKS:
        raise ValueError(f"Hook point sconosciuto: '{point}'")
    for entry in _HOOKS[point]:
        try:
            out = entry.fn(payload, ctx)
            if out is not None:
                payload = out
        except Exception:
            logger.exception("Hook su '%s' fallito (ignorato)", point)
    return payload


# ═════════════════════════════════════════════════════════════════
# 5b. JOB REGISTRY (cron — task schedulati)
# ═════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class JobSpec:
    name: str
    cron: str                          # espressione cron 5 campi, es. "0 2 * * *"
    fn: Callable[[], None]             # eseguito senza argomenti
    description: str = ""


_JOBS: dict[str, JobSpec] = {}


def register_job(spec: JobSpec) -> None:
    """Registra un job schedulato. Chiamata da extensions/jobs/<x>.py."""
    esistente = _JOBS.get(spec.name)
    if esistente:
        codice_esistente = getattr(esistente.fn, "__code__", None)
        codice_nuovo = getattr(spec.fn, "__code__", None)
        stessa_funzione = esistente.fn is spec.fn or (
            codice_esistente is not None
            and codice_nuovo is not None
            and codice_esistente.co_filename == codice_nuovo.co_filename
            and codice_esistente.co_firstlineno == codice_nuovo.co_firstlineno
            and codice_esistente.co_name == codice_nuovo.co_name
        )
        if (
            esistente.cron == spec.cron
            and esistente.description == spec.description
            and stessa_funzione
        ):
            return
        raise ValueError(f"Job già registrato: '{spec.name}'")
    _JOBS[spec.name] = spec
    logger.debug("Job registrato: %s (%s)", spec.name, spec.cron)


def all_jobs() -> list[JobSpec]:
    return list(_JOBS.values())


# ═════════════════════════════════════════════════════════════════
# 5. VOICE REGISTRY (C5)
# ═════════════════════════════════════════════════════════════════

_STT: dict[str, Callable[[bytes], str]] = {}
_TTS: dict[str, Callable[[str, str], bytes]] = {}


def register_stt_provider(name: str, fn: Callable[[bytes], str]) -> None:
    """Registra uno speech-to-text. fn: (audio_bytes) -> testo."""
    if name in _STT:
        raise ValueError(f"STT già registrato: '{name}'")
    _STT[name] = fn


def register_tts_provider(name: str, fn: Callable[[str, str], bytes]) -> None:
    """Registra un text-to-speech. fn: (testo, lang) -> audio_bytes."""
    if name in _TTS:
        raise ValueError(f"TTS già registrato: '{name}'")
    _TTS[name] = fn


def get_stt(name: str) -> Callable[[bytes], str]:
    return _STT[name]


def get_tts(name: str) -> Callable[[str, str], bytes]:
    return _TTS[name]


def stt_names() -> list[str]:
    return list(_STT)


def tts_names() -> list[str]:
    return list(_TTS)


# ═════════════════════════════════════════════════════════════════
# 6. WEB ROUTER REGISTRY
# ═════════════════════════════════════════════════════════════════
# Un'estensione che deve servire una pagina o un endpoint registra qui il suo
# APIRouter, e `web.server.create_app()` li monta tutti dopo la discovery: cosi'
# il server non nomina nessuna estensione (DAIMON_E_WORKSPACE §1.2).
#
# ponytail: fuori da _reset_all/_capture_state. I router si montano una volta
# sola alla creazione dell'app; svuotarli fra un test e l'altro li perderebbe
# per sempre, perche' la registrazione avviene all'import del modulo.

_WEB_ROUTERS: list[Any] = []


def register_web_router(router: Any) -> None:
    """Registra un APIRouter servito dalla dashboard. Chiamata a import-time."""
    _WEB_ROUTERS.append(router)


def all_web_routers() -> list[Any]:
    return list(_WEB_ROUTERS)


# ═════════════════════════════════════════════════════════════════
# Reset (solo per i test — conftest lo usa tra un caso e l'altro)
# ═════════════════════════════════════════════════════════════════

def _reset_all() -> None:
    """Svuota ogni registry. Uso esclusivo: test."""
    _TOOLS.clear()
    _CHANNELS.clear()
    _ACTIVE_CHANNELS.clear()
    _PROVIDERS.clear()
    _HEAD_INSTRUCTIONS.clear()
    _PERSON_INSTRUCTIONS.clear()
    _PERSONAS.clear()
    _SCOPED_PERSONAS.clear()
    _DAIMON_OWNER_SCOPES.clear()
    _DAIMON_SENZA_OWNER.clear()
    for p in _HOOKS:
        _HOOKS[p].clear()
    _STT.clear()
    _TTS.clear()
    _JOBS.clear()
    _COMPONENTS.clear()


def _capture_state() -> dict[str, Any]:
    """Copia lo stato corrente dei registry (per ripristinarlo nei test)."""
    return {
        "components": dict(_COMPONENTS),
        "tools": dict(_TOOLS),
        "channels": dict(_CHANNELS),
        "providers": dict(_PROVIDERS),
        "head_instructions": dict(_HEAD_INSTRUCTIONS),
        "person_instructions": dict(_PERSON_INSTRUCTIONS),
        "personas": dict(_PERSONAS),
        "scoped_personas": {k: dict(v) for k, v in _SCOPED_PERSONAS.items()},
        "daimon_owner_scopes": dict(_DAIMON_OWNER_SCOPES),
        "daimon_senza_owner": set(_DAIMON_SENZA_OWNER),
        "active_channels": dict(_ACTIVE_CHANNELS),
        "hooks": {k: list(v) for k, v in _HOOKS.items()},
        "stt": dict(_STT),
        "tts": dict(_TTS),
        "jobs": dict(_JOBS),
    }


def _restore_state(state: dict[str, Any]) -> None:
    """Ripristina uno stato catturato con _capture_state. Uso esclusivo: test."""
    _reset_all()
    _COMPONENTS.update(state.get("components", {}))
    _TOOLS.update(state["tools"])
    _CHANNELS.update(state["channels"])
    _PROVIDERS.update(state["providers"])
    _HEAD_INSTRUCTIONS.update(state.get("head_instructions", {}))
    _PERSON_INSTRUCTIONS.update(state.get("person_instructions", {}))
    _PERSONAS.update(state.get("personas", {}))
    _SCOPED_PERSONAS.update({k: dict(v) for k, v in state.get("scoped_personas", {}).items()})
    _DAIMON_OWNER_SCOPES.update(state.get("daimon_owner_scopes", {}))
    _DAIMON_SENZA_OWNER.update(state.get("daimon_senza_owner", set()))
    _ACTIVE_CHANNELS.update(state.get("active_channels", {}))
    for k, v in state["hooks"].items():
        _HOOKS[k].extend(v)
    _STT.update(state["stt"])
    _TTS.update(state["tts"])
    _JOBS.update(state.get("jobs", {}))


def snapshot() -> dict[str, list[str]]:
    """Stato corrente dei registry (per diagnostica / dashboard)."""
    return {
        "tools": list(_TOOLS),
        "channels": list(_CHANNELS),
        "providers": list(_PROVIDERS),
        "personas": persona_names(),
        "hooks": {p: len(v) for p, v in _HOOKS.items()},  # type: ignore[dict-item]
        "stt": list(_STT),
        "tts": list(_TTS),
        "jobs": list(_JOBS),
    }


_COMPONENTS: dict[str, Any] = {}
_MISSING_COMPONENT = object()


def register_component(name: str, value: Any) -> None:
    """Registra un servizio opzionale del prodotto che incorpora il motore."""
    _COMPONENTS[name] = value


def component(name: str, default: Any = _MISSING_COMPONENT) -> Any:
    """Risoluzione esplicita, senza importare il prodotto dal motore."""
    if name in _COMPONENTS:
        return _COMPONENTS[name]
    if default is not _MISSING_COMPONENT:
        return default
    raise RuntimeError(f"Optional component not installed: {name}")
