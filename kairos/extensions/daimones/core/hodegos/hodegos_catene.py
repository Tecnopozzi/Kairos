"""Hodegos — le catene per ruolo e i ripieghi (tappa 5, prima ``core/model_policy.py``).

Ogni "ruolo" (tier o capability) ha una LISTA ORDINATA di candidati. Il
chiamante li prova in ordine: se uno non è disponibile (provider non
configurato, oppure errore a runtime), si passa al successivo.

Fuori da Hodegos nessuno legge queste funzioni direttamente: la porta e'
``hodegos.catena(ruolo, fonte=...)`` (e ``hodegos.per_ruolo`` per le ``Scelta``).

Pattern da Meccan-IA (_policy_runtime_candidates + fallback nel loop):
- filtro leggero a monte: provider con chiavi configurate
- la disponibilità VERA emerge dal tentativo (vedi core/agent + core/llm)

Esempio: server GPU spento → 'local' prova qwen3.6 sul LocalRouter (fallisce) →
`candidates()` appende FALLBACK_ROLE (groq) → se anche quello fallisce,
`complete_role` prova la coda OpenRouter free (fallbackfree). Nessuna config
da cambiare.

Default nel codice; override via env CSV (es. KAIROS_MODELS_LOCAL="a,b,c").
"""

from __future__ import annotations

from kairos.core import registries as _components

import logging
import os
import sqlite3
import time
from contextvars import ContextVar

from kairos import config
from kairos.core import db, model_switch

REQUEST_MODEL: ContextVar[str] = ContextVar("hodegos_request_model", default="")
# 'role:<name>' references being expanded right now, outermost first: a name seen twice is a cycle.
_RESOLVING: ContextVar[tuple[str, ...]] = ContextVar("hodegos_resolving", default=())
# A chain about to be saved, read in place of its DB row while save_chain validates it.
_PENDING: ContextVar[dict[str, list[str]]] = ContextVar("hodegos_pending", default={})
_DB_ATTEMPTS = 3
_DB_RETRY_SECONDS = 0.5


class ChainCycleError(ValueError):
    """A chain refers back to itself through 'role:<name>' entries."""

logger = logging.getLogger("kairos.hodegos.catene")

# Le catene possono essere ridefinite a runtime dalla dashboard (persistite in
# DB). Precedenza: DB > env (KAIROS_MODELS_*) > default del codice.
_DDL = """
CREATE TABLE IF NOT EXISTS routing_chains (
    role     TEXT NOT NULL,
    position INTEGER NOT NULL,
    model_id TEXT NOT NULL,
    PRIMARY KEY (role, position)
);
"""
db.register_ddl(_DDL)

_MIGRAZIONE_A_DEDALO = """
INSERT OR IGNORE INTO routing_chains (role, position, model_id)
SELECT REPLACE(role, 'daimon:coder', 'daimon:dedalo'), position, model_id
FROM routing_chains
WHERE role = 'daimon:coder' OR role LIKE 'daimon:coder:%';
DELETE FROM routing_chains
WHERE role = 'daimon:coder' OR role LIKE 'daimon:coder:%';
"""
db.register_ddl(_MIGRAZIONE_A_DEDALO)

# Ruoli LLM noti. (tts/stt verranno gestiti dal voice registry in C5.)
TIERS: tuple[str, ...] = ("local", "cheap", "premium")
# Le cinque code configurabili. I nomi storici restano un contratto di
# compatibilita' per i chiamanti, non cinque pannelli aggiuntivi in dashboard.
ROUTING_QUEUES: tuple[str, ...] = (
    "pensiero", "notturno", "vista", "guardia", "riserva",
)
QUEUE_ALIASES: dict[str, tuple[str, ...]] = {
    "pensiero": ("cheap", "local", "chat", "premium", "memory", "agent", "collaudo"),
    "notturno": ("wiki",),
    "vista": ("vision", "ocr"),
    "guardia": ("guard",),
    "riserva": ("fallback",),
}
_ALIAS_TO_QUEUE = {
    alias: queue for queue, aliases in QUEUE_ALIASES.items() for alias in aliases
}
# Ruolo speciale per le immagini in INGRESSO (analisi): solo modelli con vision.
VISION_ROLE = "vision"
# Ruolo speciale per la GENERAZIONE di immagini (uscita). Non sono modelli chat
# Agno: il tool image_gen instrada per provider verso l'API immagini giusta.
IMAGE_ROLE = "image"

# La voce "codex:" e' un segnaposto: viene risolta dalla CLI a lettura,
# solo nei default. Le scelte esplicite nel DB mantengono il loro slug.
# Default: ogni ruolo è una catena di fallback. Primo = preferito.
#
# Filosofia (hardware: server locale con GPU da 12GB VRAM, Ollama + LM Studio, SSD
# veloce per swap modelli — un modello in VRAM alla volta, quantizzato):
#   - se il server locale è acceso va LUI per primo (gratis, privato)
#   - rete di sicurezza nei default: FALLBACK_ROLE (groq BYOK), non Gemini
#   - cavallo di lavoro locale chat = qwen3.6-35b-a3b su LM Studio
#   - vista usa lo stesso qwen3.6 della chat, con mmproj; OCR resta glm-ocr
#   - premium = stesso locale poi abbonamenti/cloud
#     (un 12GB non gira un vero modello di frontiera: il cloud resta necessario)
#
# Questi default scattano SOLO quando manca l'override DB (stato già anomalo):
# devono essere un sistema vivo-degradato (locale → cloud), non uno specchio
# secco della coda DB che muore se il locale è giù. L'uso è loggato WARNING
# (raw_chain): degradare sì, in silenzio no.
# Ruolo speciale: l'ultima rete, comune a tutti. Vedi `candidates()`.
FALLBACK_ROLE = "riserva"

_DEFAULTS: dict[str, list[str]] = {
    "pensiero": [
        "localrouter:lmstudio:qwen3.6-35b-a3b",
        "cursor:auto",
        "codex:",
    ],
    "notturno": [
        "localrouter:lmstudio:qwen3.6-35b-a3b",
    ],
    "vista": [
        "localrouter:lmstudio:qwen3.6-35b-a3b",
        "localrouter:lmstudio:google/gemma-4-12b-qat",
        "localrouter:lmstudio:qwen/qwen3-vl-8b",
        "codex:",
    ],
    "guardia": [
        "llama-guard3:1b",
    ],
    "riserva": [
        "groq:openai/gpt-oss-20b",
    ],
}

# Contratto di compatibilita': non sono piu' code configurabili, ma conservano
# default/env e righe DB storiche finche' la nuova coda non viene salvata.
_LEGACY_DEFAULTS: dict[str, list[str]] = {
    # Gerarchia di gratuità: LocalRouter (server locale) e Codex (abbonamento GPT) gratis;
    # rete finale nei default = FALLBACK_ROLE (groq), appendata da candidates().
    # (Google rimosso: free tier 20 req/giorno, di fatto inutile.)
    #
    # basico/veloce (saluti, classifier): qwen3.6 sul server locale; NIENTE Codex (lento).
    "local": [
        "localrouter:lmstudio:qwen3.6-35b-a3b",
    ],
    # MEMORIA: qwen3.6 via LocalRouter; rete finale = FALLBACK_ROLE / fallbackfree.
    # Il compiler usa sotto-batch e riconosce output vuoto/troncato, quindi il
    # locale può fallire in modo esplicito e lasciare proseguire la cascata.
    "memory": [
        "localrouter:lmstudio:qwen3.6-35b-a3b",
    ],
    # conversazione normale: server locale PRIMO quando è acceso (gratis/privato) —
    # qwen3.6-35b-a3b, poi gli abbonamenti (cursor/codex); rete cloud via
    # FALLBACK_ROLE / fallbackfree, non in coda qui.
    "cheap": [
        "localrouter:lmstudio:qwen3.6-35b-a3b",
        "cursor:auto",
        "codex:",
    ],
    # I GUSCI PARLANTI (sintesi, Guscio D): puntano alla catena di `cheap`
    # invece di elencare modelli propri, cosi' D usa lo STESSO modello con cui
    # ha appena lavorato C e il turno non paga un caricamento (45-106 s sul
    # server GPU, che tiene un solo modello caldo). Deciso dall'admin il 14/09/2026: il
    # modello fra C e D non cambia mai da solo — cambia solo se il daimon lo
    # chiede all'utente e l'utente accetta (`model_switch`).
    # Il ruolo esiste perche' i gusci lo chiedevano gia' per nome: prima non
    # era in questa tabella e `raw_chain` ripiegava ZITTA sulla costante
    # `cheap`, scavalcando la catena salvata in DB.
    "chat": ["role:cheap"],
    # frontiera (codice/analisi): stessa coda di cheap — qwen3.6 è il cavallo
    # di lavoro chat in VRAM; più testa = abbonamenti, poi cloud via
    # FALLBACK_ROLE / fallbackfree.
    "premium": [
        "localrouter:lmstudio:qwen3.6-35b-a3b",
        "cursor:auto",
        "codex:",
    ],
    # IMMAGINI: qwen3.6 con mmproj su CPU, poi le riserve locali e Codex.
    # Il modello di produzione ha il proiettore immagini. Anche l'alias storico
    # mantiene lo stesso ordine della coda vista, da cui eredita il default.
    "vision": [
        "localrouter:lmstudio:qwen3.6-35b-a3b",
        "localrouter:lmstudio:google/gemma-4-12b-qat",
        "localrouter:lmstudio:qwen/qwen3-vl-8b",
        "codex:",
    ],
    # OCR: glm-ocr via chat recupera quasi tutti i documenti che la pipeline
    # /process degrada; qwen-vl resta il secondo tentativo locale.
    "ocr": [
        "localrouter:lmstudio:glm-ocr",
        "localrouter:lmstudio:qwen/qwen3-vl-8b",
    ],
    # GENERAZIONE IMMAGINI (uscita) — DISABILITATO (2026-07-09).
    # Non c'è alternativa free: OpenRouter image-models sono pagati, no model
    # image-capable free nel catalogo. Tool image_gen ritorna None.
    # Riabilitare quando: SD/Flux sul server locale (localrouter) oppure fallback free trovato.
    "image": [],
    # GUARDIA di sicurezza (netguard): classifica contenuto web non-fidato
    # SAFE/UNSAFE. Cascata failover come gli altri ruoli:
    #  1) Llama Guard 1B (classificatore safety, NON il cavallo chat)
    #  2) rete cloud via FALLBACK_ROLE / fallbackfree (niente Gemini in coda)
    # Le entry locali si attivano quando il modello è installato lì (altrimenti
    # build fallisce e si scende). Editabile da DB come ogni catena.
    # Llama Guard 3 1B — severo (topic-censura anche 'difesa/armi': falsi positivi
    # su annunci Leonardo). Scelta dell'admin: tenerlo severo, ma netguard ora
    # comunica SEMPRE i link bloccati → decide lui se aprirli comunque.
    "guard": [
        "llama-guard3:1b",
    ],
    # CERVELLO AGENTE (daimon con workflow multi-step autonomi):
    # stesso cavallo di lavoro di cheap (già caldo in VRAM, zero swap).
    "agent": [
        "localrouter:lmstudio:qwen3.6-35b-a3b",
        "cursor:auto",
        "codex:",
    ],
    # COLLAUDO (giudice del collaudatore: valutazioni LLM-as-judge sui test
    # dove il check deterministico non basta). La propone/aggiorna lui stesso
    # come tutte le catene (routing_suggestions.md). Gratis prima; rete finale
    # via FALLBACK_ROLE / fallbackfree.
    "collaudo": [
        "localrouter:lmstudio:qwen3.6-35b-a3b",
    ],
    # WIKI SEMANTICA — la memoria personale, e per questo resta IN CASA.
    #
    # ⛔ Deciso dall'admin il 19/09/2026. Prima la catena in DB era
    # `openrouter:anthropic/claude-sonnet-4.6`: il materiale piu' personale che
    # Kairos possiede — episodi, ricordi, fatti dell'utente — usciva di casa a
    # ogni notte. Su un assistente che si propone a chi NON vuole dare i suoi
    # dati alle big tech, era la contraddizione piu' grossa che avevamo.
    #
    # Il cavallo locale resta l'unico. Se un giorno servisse la riserva cloud,
    # la si riaccende qui e la si dichiara all'utente — non di nascosto:
    #     "openrouter:anthropic/claude-sonnet-4.6",   # <- fuori casa
    "wiki": [
        "localrouter:lmstudio:qwen3.6-35b-a3b",
    ],
    # Rete minima BYOK per installazione vergine: Groq e' OpenAI-compatible e
    # richiede una sola chiave. Appendata da candidates() a ogni ruolo.
    "fallback": [
        "groq:openai/gpt-oss-20b",
    ],
}

def slot_default(role: str) -> list[str] | None:
    """Catena di default che il DAIMON dichiara per uno dei suoi slot.

    `daimon:<nome>:<slot>` → `DaimonSpec.chain_defaults[<slot>]`. Vive nel
    manifest e non qui perché il core non deve conoscere i daimon per nome
   : tolto il file del daimon sparisce anche
    il suo default, invece di restare una voce orfana in un dizionario.

    Uno slot senza default dichiarato eredita dal cervello del daimon
    (`daimon:<nome>`) e poi dal suo `model_role`.
    """
    parti = role.split(":")
    if len(parti) < 3 or parti[0] != "daimon":
        return None
    from kairos.core import registries
    try:
        spec = registries.get_daimon(parti[1])
    except KeyError:
        return None
    slot = ":".join(parti[2:])
    dichiarati = getattr(spec, "chain_defaults", {})
    if slot not in dichiarati:
        return None
    catena = dichiarati[slot]
    if isinstance(catena, str):
        # `chain_defaults={"codice": "modello"}` invece di `("modello",)`: la
        # virgola mancante nella tupla da un elemento. `list()` su una stringa
        # itera sui CARATTERI e la cascata del daimon diventa N model_id da un
        # carattere, in silenzio. Stesso difetto gia' visto su `politica`.
        logger.warning(
            "daimon '%s': chain_defaults['%s'] is a string, not a tuple "
            "(missing comma?); treating it as a one-model chain",
            parti[1], slot)
        catena = (catena,)
    # `slot not in` e non `if catena`: una catena dichiarata VUOTA e' una scelta
    # («questo slot non ha default»), non un'assenza. Stesso inciampo gia'
    # documentato per MODEL_LISTS con la catena immagini disabilitata.
    return list(catena)


def _from_env(role: str) -> list[str] | None:
    raw = os.environ.get(f"KAIROS_MODELS_{role.upper()}", "").strip()
    if not raw:
        return None
    return [m.strip() for m in raw.split(",") if m.strip()]


# Liste effettive: env override > default.
MODEL_LISTS: dict[str, list[str]] = {
    role: (_from_env(role) or list(default))
    for role, default in {**_DEFAULTS, **_LEGACY_DEFAULTS}.items()
}


def _provider_configured(model_id: str) -> bool:
    """Check leggero: il provider del model_id ha le chiavi configurate?
    (La disponibilità vera del backend emerge poi dal tentativo.)"""
    prefix, _ = config.resolve_model_provider(model_id)
    checker = _components.component("provider_checks", {}).get(prefix)
    if checker is not None:
        return checker()
    if prefix == "localrouter":
        return bool(config.localrouter_servers())
    if prefix == "openrouter":
        if config.OPENROUTER_API_KEY:
            return True
        from kairos.core import credentials
        return credentials.configured("openrouter", "openrouter_provider")
    if prefix == "groq":
        if config.GROQ_API_KEY:
            return True
        from kairos.core import credentials
        return credentials.configured("groq", "groq_provider")
    if prefix == "anthropic":
        if config.ANTHROPIC_API_KEY:
            return True
        from kairos.core import credentials
        return credentials.configured("anthropic", "anthropic_provider")
    if prefix == "openai":
        if config.OPENAI_API_KEY:
            return True
        from kairos.core import credentials
        return credentials.configured("openai", "openai_provider")
    if prefix == "google":
        if config.GOOGLE_API_KEYS:
            return True
        from kairos.core import credentials
        return credentials.configured("google", "google_provider")
    return True  # ollama locale: sempre tentato


# A cosa serve ogni gruppo (mostrato in dashboard).
ROLE_INFO: dict[str, str] = {
    "pensiero": "The turn model: conversation, reasoning, live memory and the daimones' brain.",
    "notturno": 'Deferred wiki work, when nobody is waiting for an answer.',
    "vista": "Foto e documenti. I vecchi ruoli vision e OCR restano distinti se usano modelli diversi.",
    "guardia": "Classificatore di sicurezza per contenuti web non fidati.",
    "riserva": 'Last shared fallback, used when the requested queue does not respond.',
    "local": 'Fast and free: greetings, confirmations, router classification and trivial questions. The first level — it answers when the task is simple.',
    "cheap": "Conversazione normale: domande, spiegazioni, chiacchiere. Il livello di default.",
    "premium": "Frontiera: scrittura codice, analisi complesse, ragionamento multi-step.",
    "vision": "Immagini: analisi di foto e screenshot (solo modelli con vision).",
    "ocr": "OCR documenti: trascrizione integrale via modelli vision locali "
           "quando la pipeline dedicata restituisce testo degradato.",
    "image": "Generazione immagini: crea immagini da una descrizione "
             "(disabilitata nei default; GPT/Google se riabilitata).",
    "memory": "Estrazione fatti/profilo: qwen3.6 locale prima; rete finale via "
              "FALLBACK_ROLE (groq) e/o coda OpenRouter free; output vuoti o "
              "troncati attivano il failover.",
    "guard": 'Guard (netguard): classifies untrusted web content as SAFE/UNSAFE. Local Llama Guard first, cloud as fallback.',
    "agent": 'Brain for daimones with autonomous multi-step workflows: multiple model and tool rounds, not a single response.',
    "collaudo": 'Test runner judge: LLM-as-judge evaluations for tests where deterministic checks are insufficient. Free only.',
    "chat": "Speaking shells (synthesis and Shell D, which answers the user): empty = follows the 'cheap' chain, so the turn keeps the same model across shells. Fill it only to give the voice a different model: on the GPU server this costs a load (45-106 s) per turn.",
    "fallback": 'Last shared fallback: triggered when a chain exhausts its candidates. Installation uses Groq as the first BYOK key.',
}

def all_roles() -> list[str]:
    """Code gestibili: le cinque code pubbliche + le catene
    per daimon: 'daimon:<nome>' (cervello, vuota = eredita dal model_role) e
    'daimon:<nome>:<slot>' per gli slot extra dichiarati nel manifest."""
    from kairos.core import registries
    out = [*ROUTING_QUEUES]
    for d in registries.all_daimones():
        out.append(f"daimon:{d.name}")
        out.extend(f"daimon:{d.name}:{s}" for s in d.chains)
    return out


def canonical_role(role: str) -> str:
    """Nome della nuova coda cui appartiene un ruolo storico."""
    return _ALIAS_TO_QUEUE.get(role, role)


def is_known_role(role: str) -> bool:
    """Accetta sia le cinque code sia i nomi pubblici precedenti."""
    return role in MODEL_LISTS or (
        role.startswith("daimon:") and role in all_roles()
    )


def _db_chain(role: str) -> list[str] | None:
    """Catena del ruolo dal DB (None se non personalizzata).

    A DB error is retried briefly, then raised: falling back to the code default would
    switch the model chain without anyone knowing.
    """
    pending = _PENDING.get()
    if role in pending:
        return pending[role] or None
    for attempt in range(1, _DB_ATTEMPTS + 1):
        try:
            with db.connect() as conn:
                rows = conn.execute(
                    "SELECT model_id FROM routing_chains WHERE role = ? ORDER BY position",
                    (role,)).fetchall()
            return [r["model_id"] for r in rows] or None
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc):
                return None  # DB not initialised yet: nothing was ever saved.
            error = exc
        except sqlite3.Error as exc:
            error = exc
        logger.warning("chain '%s': DB read failed (attempt %d/%d): %s",
                       role, attempt, _DB_ATTEMPTS, error)
        if attempt < _DB_ATTEMPTS:
            time.sleep(_DB_RETRY_SECONDS)
    raise RuntimeError(f"chain '{role}': cannot read routing_chains ({error}); "
                       "not falling back to the code default") from error


def saved_chain(role: str) -> list[str] | None:
    """Catena salvata in DB COSÌ COM'È (refs 'role:<nome>' non espansi) — per
    la UI, che deve distinguere 'punta alla catena cheap' da 'lista esplicita'."""
    if role == "ocr":
        saved_ocr = _db_chain(role)
        if saved_ocr:
            return saved_ocr
    canonical = canonical_role(role)
    saved = _db_chain(canonical) or _db_chain(role)
    if saved or role not in ROUTING_QUEUES:
        return saved
    return _db_chain(QUEUE_ALIASES[role][0])


def _expand_refs(chain: list[str], *, resolve_dynamic: bool = True) -> list[str]:
    """Espande le voci 'role:<nome>' (riferimento a una catena L1) nei modelli
    di quella catena. Un daimon può così puntare a una coda esistente invece di
    elencare modelli propri: cambi la coda, il daimon segue. I ref valgono SOLO
    verso i ruoli L1 (nuovi o legacy): niente ref a daimon = niente cicli."""
    resolvers = _components.component("dynamic_models", {})
    out: list[str] = []
    seen: set[str] = set()
    for entry in chain:
        if entry.startswith("role:"):
            target = entry[5:]
            stack = _RESOLVING.get()
            if target in stack:
                raise ChainCycleError(
                    "chain reference cycle: " + " -> ".join(f"role:{r}" for r in (*stack, target))
                    + "; save a chain of models for one of these roles")
            token = _RESOLVING.set((*stack, target))
            try:
                models = raw_chain(target, resolve_dynamic=resolve_dynamic) if target in MODEL_LISTS else []
            finally:
                _RESOLVING.reset(token)
        elif entry in resolvers:
            models = resolvers[entry]() if resolve_dynamic else []
        else:
            models = [entry]
        for mid in models:
            if mid not in seen:
                seen.add(mid)
                out.append(mid)
    return out


def default_chain(role: str, *, resolve_dynamic: bool = True) -> list[str]:
    """Default/env con riferimenti risolti, senza sostituirli con scelte DB."""
    return _expand_refs(MODEL_LISTS.get(role, []), resolve_dynamic=resolve_dynamic)


def exclusive_model() -> str:
    """Vincolo esplicito di processo, senza modificare le catene persistite."""
    selected = REQUEST_MODEL.get()
    if selected:
        return selected
    model_id = os.environ.get("KAIROS_MODEL_ONLY", "").strip()
    if model_id:
        provider, name = config.resolve_model_provider(model_id)
        if provider not in {"openai", "anthropic", "openrouter", "groq", "google"} or not name or "," in name:
            raise ValueError("KAIROS_MODEL_ONLY richiede un solo modello API con prefisso")
    return model_id


def check_exclusive_model(model_id: str) -> None:
    """Blocca anche i chiamanti con modello esplicito prima di qualsiasi rete."""
    selected = exclusive_model()
    if selected and model_id != selected:
        raise RuntimeError("modello escluso da KAIROS_MODEL_ONLY")


def solo_cloud_installato() -> bool:
    """Installazione conclusa senza backend locale scelto (mai una sonda)."""
    if exclusive_model() or not _db_chain("__installato__") or config.localrouter_servers():
        return False
    if os.environ.get("OLLAMA_HOST", "").strip():
        return False
    try:
        with db.connect() as conn:
            rows = conn.execute("SELECT model_id FROM routing_chains").fetchall()
        return not any(config.resolve_model_provider(r["model_id"])[0] in {"ollama", "localrouter"}
                       for r in rows if r["model_id"] != "1" and not r["model_id"].startswith("role:"))
    except Exception:
        return False


def raw_chain(role: str, *, resolve_dynamic: bool = True) -> list[str]:
    """Catena effettiva (DB > env > default), SENZA filtro provider — per la UI.

    Ereditarietà daimon (decisione dell'admin 2026-07-11: i ruoli restano per L1,
    il daimon si personalizza solo quando serve):
    - 'daimon:<nome>:<slot>' → default dichiarato dal daimon (slot_default) →
      'daimon:<nome>' (il cervello)
    - 'daimon:<nome>' → catena del model_role del daimon (ignoto → cheap).
    Le voci 'role:<nome>' salvate (daimon che punta a una coda L1) vengono
    espanse nei modelli della coda. Con resolve_dynamic=False si omettono
    le scelte dinamiche che richiedono una sonda al catalogo del provider."""
    selected = exclusive_model()
    if selected:
        return [selected]
    canonical = canonical_role(role)
    if role == "ocr":
        # Non e' ancora fondibile con vision: il DB vivo usa glm-ocr qui e
        # gemma per le immagini. La coda vista resta quella di vision.
        saved_ocr = _db_chain(role)
        if saved_ocr:
            return _expand_refs(saved_ocr, resolve_dynamic=resolve_dynamic)
    saved = _db_chain(canonical)
    if saved:
        return _expand_refs(saved, resolve_dynamic=resolve_dynamic)
    # Migrazione senza sorprese: finche' la nuova coda non viene salvata, un
    # chiamante storico conserva il SUO override. Serve soprattutto a OCR,
    # che oggi usa glm-ocr mentre vision usa gemma.
    saved = _db_chain(role)
    if saved:
        return _expand_refs(saved, resolve_dynamic=resolve_dynamic)
    if solo_cloud_installato():
        from kairos.extensions.daimones.core.hodegos import hodegos

        pensiero = saved_chain("pensiero") or []
        if canonical == "pensiero":
            return _expand_refs(pensiero, resolve_dynamic=resolve_dynamic)
        if role in {"vista", "vision", "ocr", "image"}:
            capacita = "image" if role == "image" else "vision"
            return [m for m in raw_chain("pensiero", resolve_dynamic=resolve_dynamic)
                    if hodegos.modello_capace(m, capacita)]
        return raw_chain("pensiero", resolve_dynamic=resolve_dynamic)
    if role.startswith("daimon:"):
        suo = slot_default(role)
        if suo is not None:
            logger.warning(
                "chain '%s': no DB override, using the daimon default", role)
            return suo if resolve_dynamic else _expand_refs(suo, resolve_dynamic=False)
        parts = role.split(":")
        if len(parts) >= 3:
            return raw_chain(f"daimon:{parts[1]}", resolve_dynamic=resolve_dynamic)
        from kairos.core import registries
        try:
            parent = registries.get_daimon(parts[1]).model_role
        except KeyError:
            parent = "cheap"
        return raw_chain(parent, resolve_dynamic=resolve_dynamic)
    if role in ROUTING_QUEUES:
        # La card nuova mostra il rappresentante deliberato della vecchia
        # famiglia (cheap, wiki, vision, ...), senza fingere che eventuali
        # override divergenti siano gia' stati fusi.
        representative = QUEUE_ALIASES[role][0]
        inherited = _db_chain(representative)
        if inherited:
            return _expand_refs(inherited, resolve_dynamic=resolve_dynamic)
        # Anche i vecchi override via KAIROS_MODELS_* restano visibili. Un env
        # col nome nuovo, se presente, ha invece precedenza sul rappresentante.
        if _from_env(role) is None:
            return raw_chain(representative, resolve_dynamic=resolve_dynamic)
    if role in MODEL_LISTS:
        # anche se VUOTA (es. image disabilitato): [] or cheap ripiegava su
        # cheap e la dashboard mostrava modelli chat nella catena immagini
        if MODEL_LISTS[role]:
            logger.warning(
                "chain '%s': no DB override, using the code default", role)
        # `_expand_refs` anche qui: un default puo' essere un ref ('chat' punta
        # a 'cheap'), e senza espansione tornerebbe la stringa 'role:cheap'
        # come se fosse un model_id.
        return default_chain(role, resolve_dynamic=resolve_dynamic)
    logger.warning(
        "chain '%s': UNKNOWN role, falling back to the 'cheap' constant. "
        "The caller is bypassing the chain saved in the DB.", role)
    return default_chain("cheap", resolve_dynamic=resolve_dynamic)


def save_chain(role: str, model_ids: list[str], *, _interno: bool = False) -> list[str]:
    """Salva (o azzera) la catena di un ruolo nel DB. Deduplica, preserva l'ordine.
    Lista vuota → torna al default del codice. Accetta voci 'role:<nome>' (ref a
    una coda L1, scartate se il target non è un ruolo L1). Ritorna la catena
    effettiva risultante."""
    if str(role).startswith("__") and not _interno:
        raise ValueError("ruolo interno non modificabile")
    # Le API vecchie continuano a funzionare, ma scrivono la coda nuova. OCR e'
    # l'unica eccezione: non si puo' fondere con vision senza cambiare modello.
    target_role = role if role == "ocr" else canonical_role(role)
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in model_ids:
        mid = str(raw or "").strip()
        if mid.startswith("role:") and mid[5:] not in MODEL_LISTS:
            continue
        if mid and mid not in seen:
            seen.add(mid)
            cleaned.append(mid)
    # Resolve the new chain before writing it: a row that refers back to itself, directly or
    # through other roles, would break every following turn.
    # shortcut: with KAIROS_MODEL_ONLY/REQUEST_MODEL set raw_chain returns early and nothing is checked.
    token = _PENDING.set({**_PENDING.get(), target_role: cleaned})
    try:
        raw_chain(role, resolve_dynamic=False)
    except ChainCycleError as exc:
        raise ValueError(f"chain '{target_role}' not saved: {exc}") from exc
    finally:
        _PENDING.reset(token)
    with db.connect() as conn:
        conn.execute("DELETE FROM routing_chains WHERE role = ?", (target_role,))
        for i, mid in enumerate(cleaned):
            conn.execute(
                "INSERT INTO routing_chains (role, position, model_id) VALUES (?, ?, ?)",
                (target_role, i, mid))
    logger.info("chain '%s' updated: %d models", target_role, len(cleaned))
    return raw_chain(role)


def destinazione_vision() -> tuple[str | None, str]:
    """Dove va la vista (foto/OCR via ruolo vision): (id_macchina|None, model_id).

    Se il ruolo macchina `occhio` e' assegnato → quella macchina e quel motore.
    Altrimenti → (None, primo candidato vision di oggi). Punto unico di
    risoluzione: lo usano model_for_tier e complete_role (non candidates).
    """
    selected = exclusive_model()
    if selected:
        return None, selected
    elenco = _components.component('elenco', None)

    assegnata = elenco.assegnazione_motore("occhio") if elenco is not None else None
    if assegnata is not None:
        return assegnata[0], assegnata[1]
    cands = _catena_ruolo(VISION_ROLE)
    return None, (cands[0] if cands else "" if solo_cloud_installato() else MODEL_LISTS["cheap"][0])


def _catena_ruolo(role: str, sicurezza: str | None = None) -> list[str]:
    """Catena runtime di un ruolo (fallback incluso), senza leggere l'occhio.

    ``sicurezza`` sostituisce il livello globale solo per questa lettura."""
    selected = exclusive_model()
    if selected:
        return [selected]
    raw = runtime_chain(role)
    if canonical_role(role) != FALLBACK_ROLE:
        # La coda `fallback` scatta SOLO quando un ruolo ha esaurito i suoi
        # pretendenti: e' l'ultima rete, e sta in DB come tutte le altre invece
        # di essere una coda cloud appesa in fondo a ogni ruolo.
        # Deciso dall'admin il 10/09/2026.
        raw = raw + [m for m in runtime_chain(FALLBACK_ROLE) if m not in raw]
    from kairos.extensions.daimones.core.hodegos import hodegos

    raw = hodegos.filtra_capacita_cloud(role, raw)
    if (sicurezza or config.livello_sicurezza()) == "blindato":
        from kairos.core.llm import _e_locale

        raw = [m for m in raw if _e_locale(m)]
    out = [m for m in raw if _provider_configured(m)]
    return out or raw  # se nessuno configurato, ritorna comunque la lista grezza


def candidates(role: str, sicurezza: str | None = None) -> list[str]:
    """Lista ordinata dei candidati CONFIGURATI per un ruolo (uso runtime).

    Nessun pre-check di disponibilità: il server locale si prova ALLA RICHIESTA e, se non
    risponde, complete_role fa failover al candidato successivo (cloud). Ruolo
    sconosciuto → candidati di 'cheap'. La macchina remota dell'occhio la gestisce
    solo complete_role, prima di questa cascata — qui la catena vision resta intatta.
    """
    return _catena_ruolo(role, sicurezza)


# Le catene testuali generali a cui `model_switch` antepone il modello accettato
# (con quelle dei daimon); vista, OCR, guardia e notturno restano intatte.
_RUOLI_GENERALI = frozenset({"local", "cheap", "premium", "memory", "agent", "collaudo", "chat"})


def runtime_chain(role: str) -> list[str]:
    """Catena grezza con l'eventuale modello temporaneo di ``model_switch`` anteposto."""
    selected = exclusive_model()
    if selected:
        return [selected]
    chain = raw_chain(role)
    active = model_switch.active_model()
    if not active or (role not in _RUOLI_GENERALI and not role.startswith("daimon:")):
        return chain
    return [active, *(m for m in chain if m != active)]


def model_for_tier(tier: str) -> str:
    """Primo candidato di un tier (intenzione di routing, per logging)."""
    if tier == VISION_ROLE:
        return destinazione_vision()[1]
    cands = candidates(tier)
    return cands[0] if cands else MODEL_LISTS["cheap"][0]
