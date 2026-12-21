"""
Contratti dati di Kairos
=================================================================
Le dataclass scambiate tra core ed estensioni. Cambiarle qui rompe TUTTE
le estensioni → ogni modifica va coperta dai test di contratto.

Confine async/sync: questi oggetti sono il ponte. I canali (async) li
costruiscono; il core (sync) li processa.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal, TypedDict

from kairos import config
from kairos.core.perimetro import Perimetro, corrente

# Livelli di accesso (C2 — multi-user). Ordine = privilegio crescente.
AccessLevel = Literal["bambino", "standard", "admin"]
ACCESS_LEVELS: tuple[AccessLevel, ...] = ("bambino", "standard", "admin")
# Contratto: ``OutboundMessage.meta[OUTBOUND_CHOICES_META_KEY]`` contiene
# ``list[OutboundChoice]``. I canali che non lo supportano ignorano la chiave.
OUTBOUND_CHOICES_META_KEY = "choices"


class OutboundChoice(TypedDict):
    """Scelta dichiarativa mostrabile da qualunque canale che la supporti."""

    label: str
    value: str


@dataclass(frozen=True)
class UserContext:
    """Identità + permessi + scope memoria di chi sta parlando (C2).

    Costruito da core/context.py a partire da user_id del canale.
    Ogni accesso a memoria/tool passa da qui: mai leggere/scrivere fuori scope.
    """
    user_id: str                      # id stabile interno (es. "utente_demo")
    display_name: str = ""
    access: AccessLevel = "standard"
    lang: str = field(default_factory=lambda: config.lingua_predefinita())
    memory_scope: str = ""            # namespace memoria isolato per utente
    system_prompt: str = ""
    channel: str = ""                 # canale di provenienza (telegram/...)
    raw_channel_id: str = ""          # id grezzo lato canale (es. chat_id Telegram)
    extra: dict[str, Any] = field(default_factory=dict)
    perimetro: Perimetro = field(default_factory=corrente)


@dataclass
class InboundMessage:
    """Messaggio in ingresso normalizzato, indipendente dal canale."""
    user_id: str                      # id grezzo del canale (risolto poi in UserContext)
    text: str = ""
    channel: str = ""
    source: str = "user"             # user | cron | tool:<nome>
    has_image: bool = False
    has_audio: bool = False
    attachments: list[dict[str, Any]] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class OutboundMessage:
    """Risposta in uscita verso il canale."""
    text: str = ""
    audio: bytes | None = None        # se valorizzato, il canale invia anche la voce
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class RouteDecision:
    """Esito del router ibrido (C1): quale modello/azione per questa richiesta."""
    tier: str                         # local | cheap | premium | direct
    model_id: str = ""               # con prefix-provider, vuoto se azione diretta
    method: str = "classifier"       # regex | cascade-answered | cascade-escalated | ...
    reason: str = ""
    direct_tool: str = ""            # se valorizzato: esegui questo tool, salta l'LLM
    confidence: str = "medium"       # high | medium | low


@dataclass
class ChatResult:
    """Risposta normalizzata di un provider LLM."""
    text: str = ""
    model_id: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)
    raw: Any = None


@dataclass
class Task:
    """Lavoro delegato dal front a una persona specialistica."""
    id: str
    scope: str
    persona: str
    intent: str
    text: str
    attachments: list[dict[str, Any]]
    meta: dict[str, Any]
    created_at: str


@dataclass
class Result:
    """Esito interno di una persona. Non va mostrato grezzo all'utente."""
    task_id: str
    status: str
    user_message: str | None
    data: dict[str, Any] = field(default_factory=dict)


PersonaHandler = Callable[[Task, UserContext], Result]
DaimonToolBuilder = Callable[[Task, UserContext], list[Any]]


@dataclass(frozen=True)
class Capability:
    """Endpoint macchina-leggibile di un daimon (per router, wiki e Dedalo)."""
    name: str
    description: str
    input_schema: dict = field(default_factory=dict)
    output: str = ""
    examples: tuple[str, ...] = ()


@dataclass(frozen=True)
class DaimonSpec:
    """Manifest di un daimon (facoltà di Kairos). Vedi
    docs/daimones/COME_CREARE_UN_DAIMON.md. Campi base obbligatori; i nuovi hanno
    default così i daimon esistenti restano validi."""
    name: str
    description: str
    match_patterns: tuple[str, ...]      # trigger regex (routing dinamico)
    tools: tuple[str, ...]               # tag tool ammessi (subset)
    system_prompt: str
    handle: PersonaHandler               # (Task, UserContext) -> Result
    model_name: str = ""  # English handle; empty uses the registered name.
    title: str = ""
    nickname: str = ""                    # soprannome/persona (es. "il Banchiere") - obbligatorio
    skill_path: str = ""                  # Domain playbook; agents load its .en.md sibling as reference data.
    capabilities: tuple[Capability, ...] = ()   # endpoint dichiarati
    # ⛔ A chi serve questo daimon. Sta nel MANIFEST e non solo dentro `handle`
    # perche' il roster deve poterlo sapere PRIMA di annunciarlo: fino al 17/09
    # `demiurgo` e `dedalo` comparivano nel roster di chiunque e poi rispondevano
    # «riservato all'admin». Un daimon annunciato e non utilizzabile e' peggio di
    # uno assente — il guscio C gli delega il lavoro e spreca un ciclo per
    # sentirsi dire di no.
    min_access: str = "standard"         # "standard" | "admin"
    tramite: str = ""                    # le chiamate dirette passano da questo daimon
    tramite_diretto_patterns: tuple[str, ...] = ()  # eccezioni dirette dichiarative
    model_role: str = "cheap"            # catena cascata dell'agente
    pensiero: bool | None = None          # None = eredita la decisione del turno
    max_strumenti: int | None = None      # tetto di chiamate ai tool per turno; None = quello del motore
    chains: tuple[str, ...] = ()         # slot catene extra oltre al cervello (es. "estrazione")
    tables: tuple[str, ...] = ()         # tabelle possedute (prefisso dmn_<name>_)
    workspace: bool = False              # vuole data/daimones/<name>/
    services: tuple[str, ...] = ()       # servizi esterni con credenziali (chiavi in credentials.SERVICES)
    dependencies: tuple[str, ...] = ()   # moduli condivisi importati (es. "kairos.extensions.tools.dropbox_store")
    build_tools: DaimonToolBuilder | None = None  # None = handle storico
    politica: tuple[str, ...] = ()       # righe che questo daimon detta al Guscio C
    # Free policy (KAIROS_DEDALO_SANDBOX=0 or client-executed tools): the instructions without the cage.
    # "{strumenti_esecuzione}" becomes the names of the workspace tools really given. Empty = system_prompt.
    system_prompt_libero: str = ""
    description_libera: str = ""  # Free-profile catalog text; empty keeps the existing description.
    istruzioni_a_taglie: dict[str, str] = field(default_factory=dict)
    # Strumenti con cui il daimon SCRIVE davvero (file, progetti). Se risponde
    # con del codice senza averne usato nessuno, il lavoro e' solo descritto (R8b).
    strumenti_che_scrivono: tuple[str, ...] = ()
    # Istruzioni rare che il motore accoda solo quando il daimon scrive
    # `ISTRUZIONI: <taglia>`. Il manifest possiede sia i nomi sia i testi.
    model_switch_chain: str = ""         # slot alternativo da proporre dopo N richieste
    chain_defaults: dict[str, tuple[str, ...]] = field(default_factory=dict)
    domini: tuple[str, ...] = ()         # vuoto = nessuna restrizione di dominio
    # `model_switch_chain`: nome di uno slot in `chains`. Il core sa solo che
    # questa facoltà beneficia di un modello diverso; nome e catena restano nel
    # manifest, quindi togliendo il daimon sparisce anche la politica di cambio.
    # `chain_defaults`: slot -> catena di modelli di default, per gli slot
    # dichiarati in `chains`. Sta qui e non nel core perche' il core non deve
    # conoscere i daimon per nome: tolto il file, sparisce anche il suo default
    # (era `core/model_policy._SLOT_DEFAULTS['daimon:dedalo:codice']`).
    # `politica`: il punto d'innesto nel guscio che DECIDE. Ogni daimon ci scrive
    # le sue regole di instradamento («le domande su X vengono a me»), e il core le
    # impila senza sapere di chi sono (`daimon_roster.politica()`). Regola per
    # dividerle: se una riga nomina un daimon va nel daimon, se non nomina nessuno
    # resta nel core. Cosi' togliendo il file spariscono anche le sue regole.


# Alias di compatibilità: "persona" = vecchio nome, "daimon" = canonico.
PersonaSpec = DaimonSpec
DaimonHandler = PersonaHandler
