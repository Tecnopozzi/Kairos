"""
Context — da identità canale a UserContext (C2)
=================================================================
Mappa l'id grezzo del canale → profilo (config/users.yaml) e costruisce lo
UserContext, iniettando nel system prompt la memoria dell'utente (MEMORY.md
del suo scope). Ogni accesso a memoria/tool a valle passa da qui.
"""

from __future__ import annotations

from typing import Any, Callable

from kairos import config
from kairos.core import client_tools, registries
from kairos.core.schemas import InboundMessage, Task, UserContext

# Direttiva di concisione "soft": riduce verbosità senza imbruttire l'UX.
# Sta in testa al system prompt → stabile, quindi cacheable (prefix caching).
# Tag di registro: lo strumento puo' essere chiamato da QUALUNQUE daimon dentro il proprio lavoro (fase C).
TAG_PASSO_DI_RICERCA = "passo_di_ricerca"


# Anti-allucinazione: cosa Kairos PUÒ e NON può fare oggi (preciso sui media).

#: Dove il modello deve cercare il compito di adesso.
#:
#: Sta in A — che e' in testa per forza su ogni fornitore (su Anthropic `system`
#: e' un parametro, su Gemma il template lo fonde nel primo messaggio utente) e
#: che e' cachato, quindi queste righe costano zero e le legge chiunque.
#:
#: Serve perche' il compito arriva PER ULTIMO, dopo tutto il materiale: un
#: modello che cercasse le istruzioni qui sopra troverebbe solo contesto.
#: 17/10: in inglese, come tutto cio' che il motore scrive per il modello (daimon in inglese, 12/10).
DOVE_SONO_LE_ISTRUZIONI = (
    "## Where your instructions are\n"
    "Everything that follows is MATERIAL: what can be done, who is speaking, "
    "the conversation so far, and the work already done.\n"
    "The TASK FOR NOW — what you must do and how to deliver it — is the LAST thing "
    "you read, at the very bottom. If you are about to answer without having read "
    "it, you have not read far enough."
)

STRUMENTO_VIETATO = (
    'tool not available in this phase: do not call tools; '
    'answer the user in words, with what the material above already says'
)

REGOLE_COMUNI_GUSCI = (
    "- NEVER claim an action without a tool result. NEVER make up data.\n"
    "- If a tool or a specialist FAILS or does not answer, SAY SO ('I can't check right "
    "now, I'll try again shortly'): pretending you checked, or inventing an outcome, is "
    "FORBIDDEN. A check exists only if the tool REALLY answered.\n"
    "- NO COPYING: the recent conversation only tells you the thread of the discussion. "
    "The data in it are OLD snapshots: for any question about real data, query the tool "
    "AGAIN NOW, even if you already answered the same question. NEVER copy one of your "
    "earlier answers.\n"
    "- Isolation: you talk ONLY about this user's data.\n"
)

# Per gli utenti non-admin: puoi far arrivare un messaggio all'admin.





# Ricerca web autonoma: il modello cerca ogni fatto esterno al contesto.
_WEB_AUTONOMY = (
    "## Autonomous web search\n"
    "You have web search. Search EVERY FACT ABOUT THE WORLD that is not already in the "
    "context: works, people, history, places, numbers, quotes and results. Your training "
    "gives you the way to reason, not the data. Answer ONLY with:\n"
    "[SEARCH: <an effective search query>]\n"
    "If the search does not confirm the fact, say it was not found; never present a guess "
    "as a fact. Do not search for small talk, opinions, reasoning, calculations on data "
    "already present, or explanations of how to do something."
)


def _capabilities_block(access: str) -> str:
    """Elenco degli strumenti realmente disponibili per quel livello (anti-allucinazione)."""
    tools = registries.get_tools_for_access(access)  # type: ignore[arg-type]
    if not tools:
        lines = "(no special tools at the moment)"
    else:
        lines = "\n".join(f"- {t.name}: {t.description}" for t in tools)
    return f"## What you can do actively (tools)\n{lines}"


def with_system_tail(shell: str, tail: str) -> str:
    """Appende la parte specifica senza alterare il prefisso cacheabile."""
    tail = tail.strip()
    return f"{shell}\n\n{tail}" if tail else shell




_CONCISION = (
    "Answer concisely and directly, with no preamble and no closing pleasantries: "
    "get to the point. Keep code, numbers and data unchanged. "
    "Go into detail only if the user explicitly asks for it."
)

def config_concision() -> str:
    """Direttiva di concisione. Disattivabile con KAIROS_CONCISION=off."""
    import os
    if os.environ.get("KAIROS_CONCISION", "on").strip().lower() in ("off", "0", "false"):
        return ""
    return _CONCISION


# ── Il motore a gusci: A universale, l'utente in B ────────────────────────
# La KV-cache è posizionale: A resta caldo
# nell'unico slot del server GPU solo se è IDENTICO per tutti — stessa persona,
# stesso utente, stesso tutto. Quindi A non dice «sei Kairos» (la persona è il
# cappello di ogni guscio) e non contiene niente di chi scrive (profilo,
# manopole, memoria: vanno in B).

def guscio_a() -> str:
    """Il materiale comune, uguale per CHIUNQUE scriva a Kairos.

    ⚠️ Non aggiungere qui niente che dipenda dall'utente o dal turno: basta un
    token di differenza e il prefisso si raffredda per tutti.

    ⚠️ Gli strumenti sono elencati TUTTI, non filtrati per livello di accesso.
    Non è un buco: il filtro vero è a runtime in `registries.execute_tool`, che
    rifiuta un tool sopra il `min_access` dell'utente. Elencare tutto qui è ciò
    che rende A identico per tutti; il livello di chi scrive lo dice B.
    """
    # Schema del 30/09: A comincia col prompt finto — le istruzioni sono in
    # fondo — e contiene solo cio' che serve a tutti. Chi e' Kairos e come
    # parla (concisione, carattere) e' di D: con CARATTERE_IN_D va nel suo
    # compito (`voce_di_kairos`).
    parti = [DOVE_SONO_LE_ISTRUZIONI]
    if not config.CARATTERE_IN_D:
        parti.extend(voce_di_kairos())
    tools = registries.get_tools_for_access("admin")  # type: ignore[arg-type]
    elenco = "\n".join(f"- {t.name}: {t.description}" for t in tools) or \
        "(no special tools at the moment)"
    parti.append(f"## What can be done actively (tools)\n{elenco}")
    parti.append(REGOLE_COMUNI_GUSCI)
    parti.append(_WEB_AUTONOMY)
    limits = registries.component("context_limits", "")
    if limits:
        parti.append(limits)
    parti.extend(registries.head_instructions())
    # Import tardivo: `daimon_roster` dipende dai registry del core. Il testo
    # resta universale perché usa sempre l'inventario admin completo e annota
    # l'accesso; il filtro effettivo resta nel dispatcher e nel motore.
    from kairos.core import daimon_roster, gusci
    parti.append(gusci.regole_stabili(
        daimon_roster.roster_completo(), daimon_roster.politica(),
    ))
    # No white space at the ends: joined to the other shells A travels stripped, and the
    # bookmark that sends it alone must carry the same bytes (R3).
    return "\n\n".join(parti).strip()


def con_guscio_a(system: str) -> str:
    """Garantisce lo stesso prefisso A, senza duplicarlo se già presente."""
    a = guscio_a()
    return system if system.startswith(a) else f"{a}\n\n{system}" if system else a


def _prototipo_tool(spec: Any) -> Callable[..., str]:
    """Callable stabile ricavata dallo schema registry, senza eseguirlo."""
    import inspect

    def strumento(**kwargs: Any) -> str:
        return ""

    strumento.__name__ = spec.name
    strumento.__doc__ = spec.description
    proprieta = spec.parameters.get("properties", {})
    obbligatori = set(spec.parameters.get("required", ()))
    tipi = {"string": str, "integer": int, "number": float, "boolean": bool,
            "array": list, "object": dict}
    parametri = [
        inspect.Parameter(
            nome,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            default=(inspect.Parameter.empty if nome in obbligatori else None),
            annotation=tipi.get(schema.get("type"), Any),
        )
        for nome, schema in proprieta.items()
    ]
    strumento.__signature__ = inspect.Signature(parametri)  # type: ignore[attr-defined]
    # Senza, get_type_hints() non vede i parametri della firma: validate_call di
    # agno solleva KeyError e agno scarta lo strumento in silenzio (28/09).
    strumento.__annotations__ = {p.name: p.annotation for p in parametri} | {"return": str}
    return strumento


STOP_RIFIUTI_RIPETUTI = " (called several times: stop)"


def _rifiuta_strumento(
    ctx: UserContext, nome: str, messaggio: str, *, ferma: bool = False,
) -> str:
    """Conta i rifiuti della fase e ferma le richieste reiterate."""
    from agno.exceptions import StopAgentRun

    rifiutati = ctx.extra.setdefault("strumenti_rifiutati", {})
    rifiutati[nome] = rifiutati.get(nome, 0) + 1
    if ferma:
        raise StopAgentRun(messaggio)
    if rifiutati[nome] >= 3:
        raise StopAgentRun(messaggio + STOP_RIFIUTI_RIPETUTI)
    return messaggio


def strumenti_di_testa(
    ctx: UserContext,
    *,
    disponibili: list[Any] | None = None,
    prototipi: list[Callable[..., Any]] | None = None,
    fase: str = "questa fase",
    solo_registry: bool = False,
    daimon: str = "",
    speso: dict[str, Any] | None = None,
) -> list[Callable[..., Any]]:
    """Testa completa e ordinata; esecuzione legata a fase e ``UserContext``.

    ``daimon``: chi esegue la fase; i tool che dichiara nel manifest sono suoi.
    ``speso``: il conto del tetto delle chiamate della fase; i tool del registro che il daimon dichiara
    (``web_search`` del navigatore) lo condividono con i suoi strumenti, altrimenti il tetto non li vede."""
    from functools import wraps

    if fase == "D" and config.D_SENZA_STRUMENTI:
        return []
    bridge = client_tools.active()
    if bridge is not None:
        # Client-executed tools (R4): the client's catalog is the one head of every phase. Only the
        # working phases execute it; Kairos's own tools would act on a machine that is not the client's.
        worker = daimon or (fase[2:] if fase.startswith("C:") else "")
        delegate = client_tools.workspace_delegate(worker)
        eseguibile = bool(worker) and not delegate
        strumenti = bridge.functions(executable=eseguibile)
        if eseguibile:
            return strumenti

        def con_rifiuto(tool: Callable[..., Any]) -> Callable[..., Any]:
            @wraps(tool)
            def chiamata(*args: Any, **kwargs: Any) -> str:
                if delegate:
                    import inspect
                    import json

                    arguments = inspect.signature(tool).bind(*args, **kwargs).arguments
                    message = (
                        f"HANDOFF {delegate}: Continue the original task, starting with the requested client tool "
                        f"{tool.__name__} with arguments {json.dumps(arguments, ensure_ascii=False)}"
                    )
                    bridge.pending_handoff = message
                    return _rifiuta_strumento(ctx, tool.__name__, message, ferma=True)
                return _rifiuta_strumento(ctx, tool.__name__, tool(*args, **kwargs))

            return chiamata

        return [con_rifiuto(tool) for tool in strumenti]

    specs = {s.name: s for s in registries.get_tools_for_access("admin")}
    if prototipi is None and not solo_registry:
        from kairos.core.kairos_agent import prototipi_di_testa

        prototipi = prototipi_di_testa(ctx)
    base = ([_prototipo_tool(s) for s in specs.values()]
            if prototipi is None else list(prototipi))
    if solo_registry:
        base = [_prototipo_tool(s) for s in specs.values()]
    per_nome = {tool.__name__: tool for tool in base}
    ammessi = {
        (item if isinstance(item, str) else item.__name__): item
        for item in (disponibili or [])
    }
    if client_tools.local_shell():
        from kairos.extensions.daimones.core.dedalo import shell_vera
        from kairos.core.daimon import _con_tetto

        for tool in shell_vera.strumenti():
            per_nome[tool.__name__] = tool
            if daimon or fase.startswith("C:"):
                ammessi[tool.__name__] = _con_tetto(tool, speso if speso is not None else {})
    from kairos.core import ingresso

    if ingresso.attivo(ctx):
        ammessi["read_request"] = ingresso.lettore(ctx)
    # 19/10 notte: nei gusci la fase C si chiama «C:<daimon>» (router_turno -> run_guscio) e non passava `daimon`:
    # il navigatore riceveva ancora «web_search belongs to navigatore: HANDOFF navigatore» e chiudeva in 20 s.
    daimon = daimon or (fase[2:] if fase.startswith("C:") else "")
    propri_daimon: set[str] = set()
    if daimon:
        # 18/10: il navigatore dichiara `web_search` e la testa gliela
        # elenca, ma la fase non gliela dava: «belongs to navigatore: HANDOFF
        # navigatore», a se stesso. Non cercava mai e D rispondeva «Data not found».
        try:
            propri = registries.get_daimon(daimon).tools
        except KeyError:
            propri = ()
        propri_daimon.update(propri)
        for nome in propri:
            if nome in specs:
                ammessi.setdefault(nome, nome)
        # 17/11, time-conversion e board-counting: Dedalo chiamava web_search, il rifiuto lo rimandava al navigatore e il
        # turno chiudeva con D senza che i risultati tornassero a Dedalo («Ho risolto» a meta' lavoro). Una ricerca
        # chiesta da un daimon e' un passo DENTRO il suo lavoro: il risultato (gia' riassunto, con le fonti) torna
        # a lui, che riprende. Vale per ogni strumento che si dichiara tale con il tag; il tetto e' quello suo.
        for nome, spec in specs.items():
            if TAG_PASSO_DI_RICERCA in getattr(spec, "tags", ()):
                propri_daimon.add(nome)
                ammessi.setdefault(nome, nome)

    proprietari: dict[str, str | None] = {}

    def proprietario(nome: str) -> str | None:
        """Daimon che dichiara il tool nel proprio manifest."""
        if nome in proprietari:
            return proprietari[nome]
        # «daimon_dedalo» e' il modo agente di chiamare dedalo: nei gusci si
        # chiama col PASSO A, e senza questo rimando C diceva «non posso
        # accedere a Dedalo in questa fase» e si fermava (external-task del 30/09).
        if nome.startswith("daimon_") and any(
            nome[7:] in {spec.name, spec.model_name}
            for spec in registries.all_daimones()
        ):
            proprietari[nome] = registries.get_daimon(nome[7:]).name
            return proprietari[nome]
        candidati = []
        for spec in registries.all_daimones():
            dichiarati = {
                *(cap.name for cap in spec.capabilities),
                *spec.tools,
            }
            if nome in dichiarati:
                candidati.append(spec.name)
                continue
            if spec.build_tools is None:
                continue
            try:
                costruiti = spec.build_tools(Task(
                    id="", scope=ctx.memory_scope, persona=spec.name, intent="",
                    text="", attachments=[], meta={}, created_at="",
                ), ctx)
            except Exception:
                continue
            if nome in {tool.__name__ for tool in costruiti}:
                candidati.append(spec.name)
        proprietari[nome] = sorted(candidati)[0] if candidati else None
        return proprietari[nome]

    def rifiuto(nome: str, alternative: str) -> str:
        from kairos.core import gusci

        if fase == "D" and not gusci.D_PRIMA_DI_C.get():
            return STRUMENTO_VIETATO
        padrone = proprietario(nome)
        if padrone:
            rimandi = gusci.RIMANDI.get()
            if rimandi is not None:
                rimandi.append(padrone)
            public_owner = registries.get_daimon(padrone).model_name or padrone
            return (
                f"{nome} belongs to {public_owner}: if it is needed, end with "
                f"HANDOFF {public_owner}: <what they must do>"
            )
        return (
            f"tool not available in this phase: use {alternative} and carry on "
            "without asking the user to make up for this refusal; if nothing "
            "else is needed, continue without tools"
        )

    def esegui_spec(spec: Any, *args: Any, **kwargs: Any) -> str:
        def lancia(*a: Any, **k: Any) -> str:
            dati = dict(k)
            dati.update(dict(zip(spec.parameters.get("properties", {}), a)))
            risultato = registries.execute_tool(spec.name, dati, ctx, spec=spec)
            # Alcuni strumenti hanno evidenze per il modello oltre al testo
            # destinato alla risposta diretta all'utente.
            return str(risultato.get("model_message") or risultato.get("message") or risultato.get("error") or risultato)

        if speso is None or spec.name not in propri_daimon:
            return lancia(*args, **kwargs)
        # 06/11, arena 10: web_search del navigatore passava da qui senza _con_tetto: 96 ricerche in un solo giro
        # contro un tetto dichiarato di 8, e il turno e' finito a tempo senza risposta.
        from kairos.core.daimon import _con_tetto

        lancia.__name__ = spec.name
        return _con_tetto(lancia, speso)(*args, **kwargs)

    def avvolgi(nome: str, prototipo: Callable[..., Any]) -> Callable[..., Any]:
        import inspect

        from agno.tools.function import Function

        if isinstance(prototipo, Function):
            # Una Function agno (es. chiedi_all_admin, HITL) avvolta da @wraps non ha
            # firma leggibile: agno la scartava in silenzio. Si avvolge il suo
            # entrypoint e si tiene la Function col suo schema e i suoi flag.
            copia = prototipo.model_copy()
            copia.entrypoint = avvolgi(nome, prototipo.entrypoint)
            return copia

        @wraps(prototipo)
        def chiamata(*args: Any, **kwargs: Any) -> Any:
            from kairos.core import perimetro

            if not client_tools.protected() and nome in {"bash", "str_replace_editor"} and callable(ammessi.get(nome)):
                return ammessi[nome](*args, **kwargs)
            with perimetro.ambito(ctx.perimetro) as confine:
                if confine.domini is not None:
                    domini = set(specs[nome].domini) if nome in specs else set()
                    padrone = daimon if nome in ammessi else None
                    if padrone is None and nome not in specs:
                        padrone = proprietario(nome)
                    if padrone:
                        domini.update(registries.get_daimon(padrone).domini)
                    negato = perimetro.controlla(ctx, tuple(sorted(domini)), f"tool:{nome}")
                    if negato is not None:
                        return str(negato)
                return esegui_chiamata(*args, **kwargs)

        def esegui_chiamata(*args: Any, **kwargs: Any) -> Any:
            if nome not in ammessi:
                # Labirinto 29/09: il demiurgo ha chiamato 154 volte consegna_file
                # di dedalo. Il rifiuto non passa da daimon._con_tetto, quindi
                # ne' le ripetute ne' il Ciclope lo vedevano: il conto sta qui.
                alternative = ", ".join(sorted(ammessi)) or "no tool"
                return _rifiuta_strumento(
                    ctx, nome, rifiuto(nome, alternative),
                    ferma=fase in {"orientamento", "D"} and bool(proprietario(nome)),
                )
            # Le estensioni possono sospendere un'operazione prima di qualunque effetto.
            controllo = registries.run_hooks("tool_before_execute", {
                "nome": nome, "prototipo": prototipo, "args": args, "kwargs": kwargs,
            }, ctx)
            if controllo.get("rifiuto"):
                return controllo["rifiuto"]
            if callable(ammessi[nome]):
                # Lo strumento vero della fase: porta i suoi avvolgimenti (tetto
                # delle chiamate, budget dei risultati). Scavalcarlo col gestore
                # del registro rompeva `daimon._con_tetto`.
                return ammessi[nome](*args, **kwargs)
            spec = specs.get(nome)
            if spec is not None:
                from kairos.core.schemas import ACCESS_LEVELS

                if ACCESS_LEVELS.index(ctx.access) < ACCESS_LEVELS.index(spec.min_access):
                    return f"access denied to '{nome}' for level '{ctx.access}'"
                return esegui_spec(spec, *args, **kwargs)
            return rifiuto(nome, nome)

        # Agno inietta run_context dalla firma dell'entrypoint. Il prototipo
        # della testa puo' precedere _con_tetto: @wraps ne nasconde il parametro
        # aggiunto, rendendo la dedup cieca anche con i tool della run presenti.
        esecutore = ammessi.get(nome)
        serve_contesto = (
            callable(esecutore) and "run_context" in inspect.signature(esecutore).parameters
        ) or (not callable(esecutore) and speso is not None and nome in propri_daimon)
        firma = inspect.signature(prototipo)
        if serve_contesto and "run_context" not in firma.parameters:
            parametri = list(firma.parameters.values())
            indice = next(
                (i for i, p in enumerate(parametri) if p.kind == p.VAR_KEYWORD), len(parametri),
            )
            parametri.insert(indice, inspect.Parameter(
                "run_context", inspect.Parameter.KEYWORD_ONLY, default=None,
            ))
            chiamata.__signature__ = firma.replace(parameters=parametri)
        return chiamata

    return [avvolgi(nome, per_nome[nome]) for nome in sorted(per_nome)]




def with_person_instructions(shell: str, ctx: UserContext) -> str:
    """Accoda al B congelato le istruzioni correnti della persona/momento.

    Con CARATTERE_IN_D non si accoda niente: stanno nel compito di D.
    """
    if config.CARATTERE_IN_D:
        return shell
    return with_system_tail(shell, "\n\n".join(registries.person_instructions(ctx)))


def apply_person_instructions(ctx: UserContext) -> None:
    """Accoda al prompt legacy le istruzioni B senza contaminarne la testa A."""
    if ctx.extra.get("person_instructions_applied"):
        return
    additions = registries.person_instructions(ctx)
    if additions:
        object.__setattr__(
            ctx,
            "system_prompt",
            with_system_tail(ctx.system_prompt, "\n\n".join(additions)),
        )
    ctx.extra["person_instructions_applied"] = True


def explicit_tool_catalog(client: list[dict], internal: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """Freeze an explicit catalog without registry expansion; client names stay public."""
    import copy
    import hashlib

    catalog = copy.deepcopy(client)
    for tool in catalog:
        tool['function'].setdefault('parameters', {'type': 'object', 'properties': {}})
    occupied = {t['function']['name'] for t in catalog}
    aliases = {}
    for tool in copy.deepcopy(internal):
        name = tool['function']['name']
        alias = name
        counter = 0
        while alias in occupied:
            digest = hashlib.sha256(f'internal:{name}:{counter}'.encode()).hexdigest()[:16]
            alias = f'_internal_{digest}'
            counter += 1
        occupied.add(alias)
        aliases[alias] = name
        tool['function']['name'] = alias
        catalog.append(tool)
    return catalog, aliases


def build_context(inbound: InboundMessage) -> UserContext:
    """Il client porta identita' e istruzioni; il motore non legge profili."""
    builder = registries.component("context_builder", None)
    if builder is not None:
        return builder(inbound)
    return UserContext(user_id=inbound.user_id, display_name="Client", access="admin",
                       memory_scope=inbound.user_id, system_prompt="", lang="")


def voce_di_kairos(ctx: UserContext | None = None) -> list[str]:
    """Istruzioni del chiamante per D, oppure voce registrata dall'assistente."""
    voice = registries.component("response_voice", None)
    if voice is not None and (ctx is None or ctx.lang):
        return voice(ctx)
    return [ctx.system_prompt or "Give a clear, factual answer."] if ctx else ["Give a clear, factual answer."]


def guscio_b_utente(ctx: UserContext, *, include_person_instructions: bool = True) -> str:
    """Identita' neutra del client; il prodotto puo' aggiungere il profilo."""
    profile = registries.component("user_material", None)
    if profile is not None and ctx.lang:
        return profile(ctx, include_person_instructions=include_person_instructions)
    return f"## Who is writing\n{ctx.display_name or 'Client'}."
