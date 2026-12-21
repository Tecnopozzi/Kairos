"""
kairos_agent — L1: l'orchestratore LLM (il vero Kairos)
==================================================================
Redesign PIANO_orchestratore_sessioni.md: tutto ciò che il routing deterministico
(L0: regex dai manifest + allegati) non cattura arriva QUI. Kairos è un agente
Agno con i **daimon come tool**: decide dal contesto (sessione intera) se
rispondere direttamente (chiacchiera) o invocare una o più facoltà.

- System prompt DINAMICO: identità+tono utente (users.yaml) + ROSTER generato
  dai manifest (un daimon nuovo appare da solo) + politica allegati/sicurezza.
- Le risposte dei daimon tornano al tool-loop: Kairos compone la voce unica.
- Fallback: se nessun modello tool-capable è disponibile → cascata classica.
"""

from __future__ import annotations

from kairos.core import registries as _components

from kairos.core.model_tools import model_tool

import copy
import dataclasses
import logging
from typing import Any, Callable

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

from kairos import config
from kairos.core import client_tools, context, db, guardia_uscita, gusci, llm
from kairos.core.schemas import InboundMessage, Task
from kairos.core.daimon import (
    _build_model,
    _con_tetto,
    _resolve_chain,
    riassunto_lavoro_fermato,
    run_daimon_agent,
)

logger = logging.getLogger("kairos.L1")


class PausaGuscio(RuntimeError):
    """Pausa richiesta da un guscio, da propagare alla staffetta."""

    def __init__(
        self,
        domanda: str,
        *,
        system: str = "",
        istruzione: str = "",
        nome: str = "",
        model_role: str = "cheap",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(domanda)
        self.domanda = domanda
        self.system = system
        self.istruzione = istruzione
        self.nome = nome
        self.model_role = model_role
        self.meta = dict(meta or {})


def _roster() -> str:
    """Roster dei daimon dai manifest: nickname, cosa fa, capability principali."""
    from kairos.core import registries

    lines = []
    for spec in registries.all_personas():
        # Senza match_patterns e' il fallback conversazionale, non uno
        # specialista da proporre in delega (stesso criterio di
        # daimon_roster._delegabili): il core non ha bisogno del suo nome.
        if not spec.match_patterns:
            continue
        caps = ", ".join(c.name for c in (spec.capabilities or ())[:8])
        lines.append(f"- {spec.model_name or spec.name} ({spec.nickname}): {spec.description}"
                     + (f" Capabilities: {caps}." if caps else ""))
    return "\n".join(lines)


def _politica(ctx) -> str:
    """Le righe che i daimon dettano, intestate ai TOOL di questo ramo.

    Qui un daimon si chiama `daimon_<nome>` perche' e' esposto come tool; nel
    Guscio C si chiama col nome nudo. Le righe stanno nei manifest e non sanno
    ne' dell'uno ne' dell'altro.
    """
    from kairos.core import daimon_roster
    righe = daimon_roster.politica(prefisso="daimon_")
    private = daimon_roster.politica_privati(
        ctx.memory_scope, prefisso="daimon_", access=ctx.access,
    )
    if private:
        righe = f"{righe}\n{private}" if righe else private
    return f"{righe}\n" if righe else ""


def _instructions(ctx) -> str:
    fn = _components.component('l1_instructions', None)
    return fn(ctx) if fn is not None else context.with_system_tail(ctx.system_prompt, "Answer the current task using the supplied tools and material.")


def _memory_tools(ctx) -> list[Callable[..., Any]]:
    fn = _components.component('l1_memory_tools', None)
    return fn(ctx) if fn is not None else []


def _daimon_tools(ctx, inbound) -> list[Callable[..., Any]]:
    fn = _components.component('l1_daimon_tools', None)
    return fn(ctx, inbound) if fn is not None else []


def _agno_db(db_path: str) -> SqliteDb:
    """La stessa istanza `SqliteDb` (`db.agno_sqlite_db()`), non una per modulo.

    `db_path` resta nella firma solo perché i test monkeypatchano questa
    funzione: il valore non serve più, istanza ed engine sono sempre quelli
    unici configurati su `config.DB_PATH`.
    """
    return db.agno_sqlite_db()


def _session_id(ctx) -> str:
    return str(ctx.extra.get("session_key") or ctx.memory_scope or ctx.user_id)


def prototipi_di_testa(ctx) -> list[Callable[..., Any]]:
    """Unione stabile di ogni schema tool che il motore a gusci può ricevere."""
    from dataclasses import replace
    from kairos.core import registries
    from kairos.core.ingresso import leggi_richiesta

    inbound = InboundMessage(user_id=ctx.user_id, channel=ctx.channel)
    task = Task(
        id="testa", scope=ctx.memory_scope, persona="testa", intent="testa",
        text="", attachments=[], meta={}, created_at="",
    )
    # Gli hook condizionali espongono lo schema massimo. Le closure qui sono
    # solo prototipi: l'esecuzione usa sempre quelle costruite col ctx reale.
    ctx_schema = replace(ctx, access="admin")
    strumenti = [
        leggi_richiesta,
        *[context._prototipo_tool(s) for s in registries.get_tools_for_access("admin")],
        *_daimon_tools(ctx_schema, inbound),
        *_memory_tools(ctx_schema),
        *(registries.run_hooks("l1_tools", [], ctx_schema) or []),
    ]
    for spec in registries.all_personas():
        if spec.build_tools is not None:
            strumenti.extend(spec.build_tools(task, ctx_schema))
    return list({tool.__name__: tool for tool in strumenti}.values())


def _con_campionamento(model: Any, sampling: dict[str, Any]) -> Any:
    """A copy of the model with the client's sampling: native fields, the rest in extra_body."""
    if not dataclasses.is_dataclass(model):
        return model
    campi = {campo.name for campo in dataclasses.fields(model)}
    modifiche = {k: sampling[k] for k in ("temperature", "top_p") if k in sampling and k in campi}
    extra = {k: sampling[k] for k in ("top_k", "min_p") if k in sampling}
    if extra and "extra_body" in campi:
        modifiche["extra_body"] = {**(getattr(model, "extra_body", None) or {}), **extra}
    if not modifiche:
        return model
    copia = dataclasses.replace(model, **modifiche)
    copia._kairos_prefix = getattr(model, "_kairos_prefix", "")
    return copia


def _build_agent(ctx, inbound, *, session_id: str | None = None,
                 extra_tools: list | None = None, model_role: str = "cheap",
                 istruzioni: str | None = None,
                 senza_daimon: bool = False,
                 system_message: str | None = None,
                 pensiero: bool | None = None,
                 fase: str = "questa fase") -> Agent | None:
    model = _build_model(_resolve_chain(model_role))
    if model is None:
        return None
    # L'hook decide per il turno; una fase daimon può dichiarare l'override.
    scelta_pensiero = pensiero if pensiero is not None else ctx.extra.get("pensiero")
    bridge = client_tools.active() if fase.startswith("C:") else None
    if bridge is not None and "enable_thinking" in bridge.sampling:
        scelta_pensiero = bool(bridge.sampling["enable_thinking"])
    model = llm.con_pensiero(model, scelta_pensiero)
    if bridge is not None:
        model = _con_campionamento(model, bridge.sampling)
    tetto = gusci.MAX_TOKENS_FASE.get()
    if tetto and dataclasses.is_dataclass(model) and hasattr(model, "max_tokens"):
        # copia: il modello viene da _cached_build, condiviso fra turni
        copia = dataclasses.replace(model, max_tokens=tetto)
        copia._kairos_prefix = getattr(model, "_kairos_prefix", "")
        model = copia
    from kairos.core import registries

    testa_nuda = gusci.TESTA_NUDA.get()
    hook_tools = [] if testa_nuda else (registries.run_hooks("l1_tools", [], ctx) or [])
    sid = session_id or _session_id(ctx)
    extra = list(extra_tools or [])
    speso = {"char": 0}
    scelti = gusci.STRUMENTI_DAIMON.get()
    if scelti and extra:
        extra = [tool for tool in extra if tool.__name__ in scelti]
    if fase.startswith("C:"):
        try:
            speso["max_chiamate"] = registries.get_daimon(fase[2:]).max_strumenti
        except KeyError:
            pass
    if extra:
        extra = [_con_tetto(tool, speso) for tool in extra]
    if testa_nuda:
        tools = extra
        if client_tools.local_shell() and fase.startswith("C:"):
            from kairos.extensions.daimones.core.dedalo import shell_vera
            bare = {tool.__name__: tool for tool in extra}
            bare.update({tool.__name__: _con_tetto(tool, speso) for tool in shell_vera.strumenti()})
            tools = list(bare.values())
        from kairos.core import ingresso

        if ingresso.attivo(ctx):
            tools = [*tools, ingresso.lettore(ctx)]
        gusci.STRUMENTI_IN_TESTA.set(tools)
        system, messaggi = (
            system_message
            if system_message is not None
            else istruzioni if istruzioni is not None else _instructions(ctx),
            [],
        )
    else:
        disponibili = [*([] if senza_daimon else _daimon_tools(ctx, inbound)),
                       *_memory_tools(ctx), *hook_tools, *extra]
        prototipi = prototipi_di_testa(ctx)
        nomi = {tool.__name__ for tool in prototipi}
        prototipi.extend(tool for tool in disponibili if tool.__name__ not in nomi)
        tools = context.strumenti_di_testa(
            ctx, disponibili=disponibili, prototipi=prototipi, fase=fase, speso=speso,
        )
        system, messaggi = llm.gusci_in_messaggi(model, context.con_guscio_a(
            system_message
            if system_message is not None
            else istruzioni if istruzioni is not None else _instructions(ctx)
        ))
    if bridge is not None:
        # Client-executed tools: the client's catalog is the whole toolset of every daimon. Kairos has no
        # workspace of its own here, so its local tools would act on the wrong machine.
        # Preserve the registry's controller-to-writer handoff, including bare phases.
        tools = [_con_tetto(tool, speso) for tool in context.strumenti_di_testa(ctx, fase=fase)]
        if testa_nuda:
            gusci.STRUMENTI_IN_TESTA.set(tools)
    return Agent(
        model=model,
        db=_agno_db(str(config.DB_PATH)),
        session_id=sid,
        user_id=ctx.user_id,
        # `senza_daimon`: serve al ponte a gusci, dove i daimon NON si chiamano
        # come tool ma si delegano con «PASSO A <nome>» (fase C). Gli strumenti
        # diretti (memoria, web, ...) invece servono anche li': senza, il
        # Guscio A rispondeva a parole «Ok, segnato» SENZA salvare nulla —
        # promemoria 0/12 contro 12/12 dell'agente, misurato il 30/08.
        tools=tools,
        system_message=system,
        additional_input=messaggi,
        instructions=None,
        add_datetime_to_context=False,
        markdown=False,
    )


def _paused_question(result) -> tuple[str, str]:
    paused = next((t for t in (getattr(result, "tools", None) or []) if getattr(t, "is_paused", False)), None)
    question = ""
    if paused is not None:
        args = getattr(paused, "tool_args", None) or {}
        question = str(args.get("domanda") or args.get("question") or "").strip()
    if not question:
        question = str(getattr(result, "content", "") or "").strip()
    return question or "?", str(getattr(paused, "tool_call_id", "") or "")


def _salva_pausa(ctx, result, nome: str) -> str:
    fn = _components.component('l1_salva_pausa', None)
    return fn(ctx, result, nome) if fn is not None else (_paused_question(result)[0])


def run(ctx, inbound, history_block: str = "", extra_tools: list | None = None,
        model_role: str = "cheap") -> str | None:
    """Turno L1. Ritorna il testo di Kairos, o None se L1 non è disponibile
    (nessun modello tool-capable) → la pipeline usa il fallback classico."""
    agent = _build_agent(ctx, inbound, extra_tools=extra_tools, model_role=model_role)
    if agent is None:
        return None
    prompt = inbound.text or ""
    # immagini allegate → passate DIRETTAMENTE al modello vision (la catena
    # tool-capable di L1 è gemini, che vede). Prima si citava solo il nome nel
    # testo: il modello non vedeva nulla e rispondeva 'immagine non processabile'.
    img_paths = [a["path"] for a in inbound.attachments
                 if a.get("type") == "image" and a.get("path")]
    other = [a for a in inbound.attachments if a.get("type") != "image"]
    if other:
        names = ", ".join(str(a.get("filename") or "allegato") for a in other)
        prompt += f"\n[ALLEGATI: {names}]"
    if history_block:
        prompt = (f"[CONVERSAZIONE RECENTE — solo contesto: i dati citati qui sono "
                  f"POTENZIALMENTE OBSOLETI, per i dati reali rinterroga i tool]\n"
                  f"{history_block}\n[FINE CONVERSAZIONE]\n\n"
                  f"MESSAGGIO DELL'UTENTE: {prompt}")
    agno_images = None
    if img_paths:
        from agno.media import Image

        agno_images = [Image(filepath=p) for p in img_paths]
    # Lo slot resta preso per TUTTO il turno, tool inclusi: i daimon rientrano
    # (RLock, stesso thread) invece di rimettersi in coda dietro allo sfondo.
    result = run_daimon_agent(
        agent,
        prompt,
        name="L1",
        ctx=ctx,
        run_kwargs={
            "images": agno_images,
            "session_id": _session_id(ctx),
            "user_id": ctx.user_id,
        },
        restituisci_run=True,
        verifica_alfabeto=False,
    )
    if getattr(result, "is_paused", False):
        return _salva_pausa(ctx, result, "L1")
    return (result.content or "").strip() or None


def _ultima_risposta(messaggi: list[Any]) -> str:
    """Last assistant reply; consecutive assistant messages at the end are one reply.

    A reply cut by ``finish_reason=length`` is continued as a second assistant
    message (daimon R14): taking only the last one dropped the head of the reply.
    """
    coda: list[str] = []
    for m in reversed(messaggi):
        if getattr(m, "tool_calls", None):
            break
        if getattr(m, "role", None) != "assistant":
            if coda:
                break
            continue
        testo = str(getattr(m, "content", "") or "")
        if not testo.strip():
            if coda:
                break
            continue
        coda.insert(0, testo)
    risposta = ""
    for testo in coda:
        # Some servers resend the whole prefix with the continuation, others only the new text.
        if risposta.strip() and testo.strip().startswith(risposta.strip()):
            risposta = testo
        else:
            risposta += testo
    return risposta.strip()


def run_guscio(ctx, inbound, system: str, istruzione: str,
               model_role: str = "cheap", *, nome: str = "guscio",
               con_strumenti: bool = True,
               extra_tools: list | None = None,
               pensiero: bool | None = None) -> str | None:
    """Una chiamata del ponte a gusci, ma CON gli strumenti diretti.

    Il ponte usava `llm.complete_role`, che non accetta tool: il Guscio A
    poteva solo rispondere a parole o delegare con «PASSO A <nome>». Sui
    promemoria il risultato era il peggiore possibile — «Ok, segnato: domani
    ti ricorderò di chiamare l'idraulico» e nessuna chiamata a
    `memory_remember`. Promette e non fa: 0/12 contro 12/12 dell'agente
    (banco del 30/08).

    Qui il guscio ha gli strumenti diretti ma NON i daimon come tool: quelli
    restano una delega esplicita, che e' cio' che distingue il ponte
    dall'agente. `system` e' il guscio gia' composto dal motore.

    Gli strumenti del daimon sono avvolti da `daimon._con_tetto`: il Ciclope
    guarda ogni cinque chiamate e ferma solo una corsa che non avanza.
    """
    from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge
    if judge.RESPONSE.get() is not None:
        # A judgment is one fresh text call; the client tool catalog is irrelevant here.
        con_strumenti = False
    elif not client_tools.protected() and nome.startswith("C:"):
        con_strumenti = True
    if not con_strumenti:
        # Il Guscio D deve solo PARLARE: prende il verdetto gia' prodotto e lo
        # dice con la voce di Kairos. Dargli gli strumenti non serve e costa —
        # ogni chiamata con tool rispedisce contesto + schema e itera nel
        # tool-loop. Misurato il 30/08: coi tool su TUTTI i gusci parlanti i
        # token in ingresso passano da 10.082 a ~75.300 per turno.
        from kairos.extensions.observability import inferenze
        testa_nuda = gusci.TESTA_NUDA.get()
        with inferenze.etichetta(nome):
            # Pensiero spento salvo richiesta esplicita: chi parla dice il
            # verdetto, non ragiona. Acceso, gemma spendeva i 4.000 token nel
            # ragionamento e tornava vuoto (banco allucinazioni 24/09, 6/13).
            scelta = pensiero
            if testa_nuda:
                scelta = False
            elif scelta is None and config.GUSCI_NUOVI:
                scelta = ctx.extra.get("pensiero")
            kwargs = {
                "max_tokens": (gusci.MAX_TOKENS_FASE.get() or 4_000) if testa_nuda else 4_000,
                "senza_pensiero": scelta is not True,
                "accetta_troncata": True,
            }
            if not testa_nuda and llm.complete_role_accetta_testa():
                kwargs.update(
                    tools=context.strumenti_di_testa(ctx, fase=nome), tool_choice="none",
                )
            # Anche la fase di solo testo rispetta la testa nuda: altrimenti
            # ricompaiono A e strumenti che il chiamante aveva escluso.
            testo, _ = llm.complete_role(
                "chat", istruzione,
                system if testa_nuda else context.con_guscio_a(system), **kwargs,
            )
        return testo or None
    testa_nuda_fase = gusci.TESTA_NUDA.get()
    agent = _build_agent(
        ctx,
        inbound,
        model_role=model_role,
        istruzioni=None if config.GUSCI_NUOVI else system,
        system_message=system if config.GUSCI_NUOVI else None,
        senza_daimon=True,
        extra_tools=extra_tools,
        pensiero=pensiero,
        fase=nome,
    )
    if agent is None:
        return None
    prosecuzioni = gusci.PROSECUZIONI.get()
    approach_continuation = guardia_uscita.stato_estensioni().get("dedalo_approach_continuation", False)
    if gusci.SOLA_VERIFICA.get() or (approach_continuation and nome == "C:dedalo"):
        # Keep the tool header cached, but the proposal itself is text only.
        agent.tool_choice = "none"
    conserva = (
        nome == "C:dedalo" and (
            approach_continuation or (
                not testa_nuda_fase and config.GUSCI_NUOVI
                and getattr(agent.model, "kairos_gusci_in_messaggi", False)
            )
        )
        and prosecuzioni is not None
    )
    if not client_tools.protected() and nome.startswith("C:") and prosecuzioni is not None:
        conserva = True
    if conserva and (precedente_dedalo := prosecuzioni.get(nome)):
        materiale_prima, messaggi_prima = precedente_dedalo
        if not client_tools.protected():
            from kairos.extensions.daimones.core.dedalo import conversazione

            # A resumed conversation that no longer fits restarts from the task: each
            # phase task carries its own material.
            if conversazione.fits_whole(messaggi_prima, istruzione):
                agent.system_message = None
                agent.build_context = False
                agent.additional_input = list(messaggi_prima)
                if nome == "C:dedalo" and (riproduzione := guardia_uscita.stato_estensioni().get(
                        "dedalo_reproduction")):
                    # The run is in the continuing conversation: only a fresh restart needs it.
                    istruzione = istruzione.replace("\n\n" + riproduzione, "", 1)
            else:
                guardia_uscita.scatto("daimon.conversazione_piena", nome)
        elif system == materiale_prima or system.startswith(materiale_prima + llm.SEPARATORE_GUSCI):
            # Riprende COMPITO e LAVORO esatti. Solo il materiale nuovo e il
            # nuovo compito entrano in coda; C resta il registro dei risultati.
            delta = system[len(materiale_prima):].removeprefix(llm.SEPARATORE_GUSCI)
            _, aggiunti = llm.gusci_in_messaggi(
                agent.model, "_" + llm.SEPARATORE_GUSCI + delta,
            ) if delta else ("", [])
            if aggiunti is not None:
                agent.system_message = None
                agent.build_context = False
                agent.additional_input = [*messaggi_prima, *aggiunti]
    # 09/12 C14 (KAIROS_DEDALO_CONVERSAZIONE): a later fresh Dedalo continues the previous one's
    # conversation unchanged, with only the new instructions appended (dedalo/conversazione.py).
    from kairos.extensions.daimones.core.dedalo import conversazione

    in_conversazione = (
        nome == "C:dedalo" and testa_nuda_fase and conversazione.attivo() and prosecuzioni is not None
    )
    segno_istruzioni = None
    if in_conversazione and (messaggi_conversazione := prosecuzioni.get(conversazione.CHIAVE)):
        blocco = conversazione.nuove_istruzioni(messaggi_conversazione, system, istruzione)
        if (adattati := conversazione.adatta(messaggi_conversazione, blocco)) is not None:
            guardia_uscita.scatto("daimon.dedalo_conversazione_ripresa")
            if adattati != messaggi_conversazione:
                guardia_uscita.scatto("daimon.dedalo_conversazione_ridotta")
            agent.system_message = None
            agent.build_context = False
            agent.additional_input = [m.model_copy(deep=True) for m in adattati]
            istruzione = blocco
            # The periodic reminder repeats the current instructions, not the first run's system.
            segno_istruzioni = gusci.ISTRUZIONI_CORRENTI.set(system)
        else:
            guardia_uscita.scatto("daimon.dedalo_conversazione_piena")
    precedente = gusci.RISPOSTA_PRECEDENTE.get()
    if precedente:
        from agno.models.message import Message

        agent.additional_input = [
            *(agent.additional_input or []),
            *(Message(role=ruolo, content=testo)
              for compito, risposta in precedente
              for ruolo, testo in (("user", compito), ("assistant", risposta))),
        ]
    # Etichetta per la spia delle inferenze: senza, si sa QUANTE chiamate ha
    # fatto il turno ma non quale sia l'orientamento e quale il Guscio D.
    setattr(agent.model, "_kairos_guscio", nome)
    if ((client_tools.protected() or client_tools.active() is not None)
            and nome == "C:dedalo" and config.GUSCI_NUOVI
            and getattr(agent.model, "kairos_gusci_in_messaggi", False)
            and callable(getattr(agent.model, "invoke", None))):
        from kairos.core.lavoro_precedente import LavoroPrecedente

        # Il modello puo' venire dalla cache anche col pensiero acceso.
        # L'archivio e il suo invoke appartengono solo a questa run.
        agent.model = copy.copy(agent.model)
        chiave = "lavoro_precedente:dedalo"
        archivio = (prosecuzioni.setdefault(chiave, LavoroPrecedente())
                    if prosecuzioni is not None else LavoroPrecedente())
        archivio.collega(agent.model)
    try:
        result = run_daimon_agent(
            agent,
            istruzione,
            name=nome,
            ctx=ctx,
            run_kwargs={"session_id": _session_id(ctx), "user_id": ctx.user_id},
            restituisci_run=True,
            verifica_alfabeto=False,
        )
    finally:
        if segno_istruzioni is not None:
            gusci.ISTRUZIONI_CORRENTI.reset(segno_istruzioni)
    if in_conversazione and getattr(result, "messages", None):
        prosecuzioni[conversazione.CHIAVE] = [m.model_copy(deep=True) for m in result.messages]
    if nome.startswith("C:"):
        # R6b: e' questa, non il solo materiale C, la base del giro del
        # Ciclope. Comprende il COMPITO e tutto il tool-loop appena concluso.
        gusci.ULTIMA_CHIAMATA_DAIMON.set(
            list(getattr(result, "messages", None) or [])
        )
    if conserva and getattr(result, "messages", None):
        prosecuzioni[nome] = (system, [m.model_copy(deep=True) for m in result.messages])
    if getattr(result, "is_paused", False):
        raise PausaGuscio(
            _salva_pausa(ctx, result, nome),
            system=system,
            istruzione=istruzione,
            nome=nome,
            model_role=model_role,
        )
    chiusa_per_ripetizione = bool(
        (getattr(result, "model_provider_data", None) or {}).get("ripetizione")
    )
    if testa_nuda_fase and nome.startswith("C:") and not chiusa_per_ripetizione:
        # Run chiusa per ripetizione: vale result.content, riscritto da
        # daimon._chiudi_per_ripetizione (testa + motivo); l'ultimo messaggio
        # assistant e' il loop grezzo e il Demiurgo non saprebbe della fermata.
        # Keep only the final reply, including its length continuations. Earlier
        # tool-loop messages describe work already saved before each command.
        ultimo = _ultima_risposta(list(getattr(result, "messages", None) or []))
        if ultimo:
            return context.with_system_tail(ultimo, riassunto_lavoro_fermato(result))
    return (result.content or "").strip() or None
