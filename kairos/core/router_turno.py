"""Ponte isolato fra motore del router e daimon esecutivi."""

# Compromesso voluto: passando da handle(), il daimon ricostruisce il proprio
# prompt e non eredita il Guscio A byte per byte. La cache L1↔daimon resta quindi
# parziale, ma un daimon che usa davvero i suoi tool vale più di un guscio
# perfettamente condiviso che non esegue nulla.

from __future__ import annotations

from kairos.core import registries as _components

import os

import dataclasses
import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from kairos import config
from kairos.core import (avanzamento, chat_session, client_tools, context, daimon, daimon_roster, gusci, ingresso,
                         kairos_agent, llm, registries)
from kairos.core.context import with_system_tail
from kairos.core.router_engine import (
    MARCATORI_QUADRE,
    MARCATORI_RIGA,
    StatoTurno,
    TurnoInterrotto,
    esegui_turno,
)
from kairos.core.schemas import (
    InboundMessage,
    OutboundMessage,
    Result,
    Task,
    UserContext,
)
from kairos.extensions.hooks.model_artifacts import ripulisci

logger = logging.getLogger("kairos.router_turno")


def _input_context(
    ctx: UserContext, richiesta: str, precedente: str | None, lavori: dict[str, str],
) -> int | None:
    """Measure once, before fixing the view shared by all phases."""
    if not any(ingresso.voluminoso(s) for s in (richiesta, precedente)):
        return None
    from kairos.extensions.daimones.core.hodegos import hodegos

    ruoli = {"cheap", "chat"}
    ruoli.update(registries.get_daimon_for_context(nome, ctx).model_role for nome in lavori)
    return hodegos.input_context(sorted(ruoli))


def _tetto_storia() -> int | None:
    """History ceiling of the model answering this turn; None keeps the router's fixed one."""
    from kairos.extensions.daimones.core.hodegos import hodegos

    modelli = hodegos.catena("chat", fonte="runtime")
    return hodegos.tetto_storia(modelli[0], lavoro=True) if modelli else None


def _esegui_cerca_scritto(nome: str, testo: str | None, strumenti: list) -> str | None:
    """Esegue il «[CERCA: …]» scritto dal daimon che sa navigare invece di chiamare lo strumento.

    17/10 (GAIA rigiocate sul VPS): il navigatore risponde col marcatore che il Guscio A
    insegna a tutti, nessuno lo esegue e il turno finisce in «lo strumento non ha prodotto
    un risultato». Come i file scritti nel testo da Dedalo: il modello lo scrive, il motore
    lo fa.
    """
    from kairos.core import guardia_uscita
    from kairos.core.router_engine_it import CAPACITA_DEL_CERCA, CERCA_QUADRE

    cerche = [c.group(1).strip() for c in CERCA_QUADRE.finditer(testo or "")][:3]
    naviga = next((s for s in strumenti if s.__name__ == CAPACITA_DEL_CERCA), None)
    if not cerche or naviga is None or not guardia_uscita.ultimo_daimon_senza_strumenti(nome):
        return testo
    esiti, trovati = [], []
    for query in cerche:
        esito = naviga(query)
        try:
            dati = json.loads(esito)
        except ValueError:
            dati = {}
        esiti.append({"nome": CAPACITA_DEL_CERCA, "risultato": esito, "errore": not dati.get("ok")})
        if dati.get("ok"):
            trovati.append(f"{query}: {dati['data']['testo']}" if len(cerche) > 1 else str(dati["data"]["testo"]))
    guardia_uscita.registra_run(nome, "\n".join(e["risultato"] for e in esiti), esiti)
    return "\n\n".join(trovati) if trovati else testo

PROMPT_EMPATICO = "Give a clear, factual answer."
_RUOLO_MODELLO = "chat"
_RISPOSTA_CONFUSA = "I got confused while answering, please try again."
# Tetto locale: i modelli reasoning consumano token prima della risposta; non
# alziamo il default globale perché gli altri chiamanti hanno budget propri.
#: Tetto di token per chiamata del ponte. ⚠️ Conta ANCHE il ragionamento:
#: col pensiero acceso, la notte del 20/09, 9 turni su 42 sono tornati vuoti
#: con finish_reason=length — il modello aveva speso tutto il tetto a pensare.
#: Si alza dall'ambiente per poterlo misurare senza toccare il codice.
_MAX_TOKENS = int(os.environ.get("KAIROS_MAX_TOKENS_TURNO", "4000"))


#: Cosa legge l'utente quando non c'e' un modello che risponda. Deve dire la
#: verita' e dove guardare: e' il primo messaggio che incontra chi ha appena
#: installato Kairos con una chiave sbagliata o il gateway di casa spento.
#: Testo inglese fisso: le gare SWE lo riconoscono per prefisso.
NESSUN_MODELLO = (
    "I can't think: none of the configured models answered. "
    "Check the key in the configurator (/installazione) or the local "
    "gateway if you use one; the logs show the line «TUTTE le catene ... "
    "esaurite»."
)

#: Mostrato solo dopo un blocco effettivo al confine Outis nel turno corrente.
SCUDO_ASSENTE = (
    "I can't think: Outis stopped a cloud destination because the shield model "
    "that removes personal data is missing. Install it from the configurator "
    "(/installazione, step «Proteggo i tuoi dati»)."

)


def _msg_turno(chiave: str, **valori: object) -> str:
    from kairos.core.messaggi import __ as msg
    ctx = gusci.CTX_TURNO.get()
    lingua = (ctx.lang or "en") if ctx is not None else None
    return msg(chiave, lingua, **valori)


def nessun_modello() -> str:
    """Il messaggio di catena esaurita, con la causa vera quando e' lo scudo."""
    ctx = gusci.CTX_TURNO.get()
    if ctx is not None:
        if ctx.extra.get("outis_cloud_bloccato"):
            return _msg_turno("router.scudo_assente")
        if ctx.extra.get("errore_protocollo_strumenti"):
            return _msg_turno("router.non_completo")
    else:
        _, blocco_cloud, errore_strumenti = llm._ULTIMA_DIAGNOSI.get()
        if blocco_cloud:
            return _msg_turno("router.scudo_assente")
        if errore_strumenti:
            return _msg_turno("router.non_completo")
    return _msg_turno("router.nessun_modello")


_ELEMENTI_MARKUP = {
    "html", "head", "body", "title", "meta", "link", "style", "script",
    "main", "header", "footer", "nav", "section", "article", "aside",
    "div", "span", "p", "a", "img", "ul", "ol", "li", "table", "tr",
    "td", "th", "form", "label", "input", "button",
}


def protocollo_interno(testo: str) -> bool:
    """Riconosce una risposta composta soltanto da protocollo interno."""
    marcatori_riga = "|".join(
        re.escape(nome)
        for nome in sorted(
            MARCATORI_RIGA,
            key=len,
            reverse=True,
        )
    )
    marcatori_quadre = "|".join(
        re.escape(nome)
        for nome in sorted(MARCATORI_QUADRE, key=len, reverse=True)
    )
    riga_marcatore = re.compile(
        rf"^\s*(?:(?:{marcatori_riga})(?=\s*:|\s*$)(?:\s*:.*)?"
        # ']' opzionale: un [INOLTRA:/[CERCA: troncato resta protocollo (M6).
        rf"|\[\s*(?:{marcatori_quadre})(?=\s*:|\s*\]|\s*$)(?:\s*:.*?)?(?:\s*\]|\s*$)"
            r"|(?:CERCA|(?-i:SEARCH))(?=\s*:|\s*$)(?:\s*:.*)?)\s*$",
    )
    nomi_tool = registries.snapshot()["tools"]
    tool = re.compile(
        rf"^\s*(?:{'|'.join(re.escape(nome) for nome in nomi_tool)})"
        r"\s*(?:\(.*\))?\s*[.,;:!?]*\s*$",
        re.IGNORECASE,
    ) if nomi_tool else None
    segnaposto = re.compile(r"<([a-zàèéìòù]+)>\s*[.,;:!?]*")

    def _segnaposto_protocollo(riga: str) -> bool:
        trovato = segnaposto.fullmatch(riga)
        return bool(trovato and trovato.group(1) not in _ELEMENTI_MARKUP)

    righe = [riga.strip() for riga in testo.splitlines() if riga.strip()]
    return bool(righe) and all(
        riga_marcatore.fullmatch(riga)
        or re.fullmatch(r"RISOLVI\s+TU\b.*", riga)
        or _segnaposto_protocollo(riga)
        or (tool is not None and tool.fullmatch(riga))
        for riga in righe
    )


def _task(
    ctx: UserContext,
    inbound: InboundMessage,
    nome: str,
    istruzione: str,
    prompt_c: str,
    history: str,
) -> Task:
    """Costruisce il lavoro sincrono consegnato al daimon."""
    return Task(
        id=str(uuid.uuid4()),
        scope=ctx.memory_scope,
        persona=nome,
        intent=istruzione,
        text=with_system_tail(inbound.text, prompt_c),
        attachments=list(inbound.attachments),
        meta={
            **inbound.meta,
            "channel": ctx.channel,
            "raw_channel_id": ctx.raw_channel_id,
            "history": history,
            # la domanda dell'utente alla lettera: chi cerca risponde a quella, non solo alla sua query (17/10)
            "richiesta_utente": inbound.text,
        },
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def _verdetto(result: Result) -> str:
    """Riduce un Result senza messaggio a una riga utile al motore."""
    if result.user_message and result.user_message.strip():
        return result.user_message
    errore = result.data.get("error")
    return f"{result.status}: {errore}" if errore else result.status


def _ricorda_daimon_fallito(nome: str, result: Result) -> None:
    """A failed daimon records NOT DONE, so whoever speaks next cannot report the work as done."""
    from kairos.core import guardia_uscita
    from kairos.extensions.observability import dedalo_esecuzioni

    # Only the daimon knows whether it ran: without its word it may have done part of the work.
    what = "did not start" if result.data.get("not_started") else "stopped before finishing"
    guardia_uscita.scatto("router.daimon_fallito", nome)
    dedalo_esecuzioni.ricorda_verdetto("NON FATTO", f"The work {what}: {_verdetto(result)}")


def _ciclope():
    """Il giudice dei cicli, se il daimon c'e'.

    ⛔ Import tardivo e tollerante, non una dipendenza del core: togliendo la
    cartella del ciclope il turno continua a funzionare — semplicemente il
    ciclo non si accende e restano i contatori di sempre. E' la stessa regola
    che vale per ogni daimon: si toglie e tutto regge.
    """
    try:
        from kairos.extensions.daimones.core.ciclope import ciclope
    except ImportError:
        logger.warning("progress watcher (ciclope) missing: long jobs keep the fixed step cap")
        return None
    return ciclope.giudica


def fine_turno(ctx: UserContext) -> None:
    """Allunga la KV locale col solo scambio appena consegnato; mai solleva."""
    if not config.FINE_TURNO:
        return
    try:
        modello = llm._modello_locale_di_produzione()
        if modello is None or not llm._e_locale(modello):
            return
        scope = ctx.extra.get("session_key") or ctx.memory_scope
        argomenti = [
            scope,
            context.guscio_b_utente(ctx, include_person_instructions=False),
        ]
        if ctx.extra.get("filone"):
            argomenti.append(ctx.extra["filone"])
        congelata, b1 = chat_session.blocchi_gusci(*argomenti)
        congelata = context.with_person_instructions(congelata, ctx)
        # Stessi confini dell'orientamento (un messaggio per guscio sul locale):
        # se no il segnalibro di fine turno non combacia col turno dopo.
        system = f"{context.guscio_a()}{llm.SEPARATORE_GUSCI}{congelata.strip()}"
        if b1 and b1.strip():
            system = f"{system}{llm.SEPARATORE_GUSCI}{b1.strip()}"
        from kairos.extensions.observability import inferenze

        with inferenze.etichetta("fine_turno"):
            llm.complete_one(
                modello,
                "ok",
                system,
                max_tokens=1,
                senza_pensiero=True,
                tools=context.strumenti_di_testa(ctx),
                tool_choice="none",
            )
    except Exception:
        logger.debug("local end of turn failed", exc_info=True)


def avvia_fine_turno(ctx: UserContext) -> None:
    """Parte a chiusura della pipeline e non ne trattiene il thread."""
    if not config.FINE_TURNO:
        return
    threading.Thread(target=fine_turno, args=(ctx,), daemon=True).start()


def _sovracontesto(ctx: UserContext) -> str:
    """Materiale volatile accodato dopo B1 e ripreso dal Guscio D.

    Fino all'12/08 qui c'era solo data e ora, e il materiale vero (`ritorni sul
    filone`, `era fermo da N giorni`) viaggiava in coda al Guscio B perché il
    ponte non era collegato a nessuno. Ora resta nella coda volatile: mai nel
    prefisso stabile A+B+B1.
    """
    righe = []
    materiale = str(ctx.extra.get("sovracontesto") or "").strip()
    if materiale:
        righe.append(materiale)
    wiki_materiale = str(ctx.extra.get("wiki_materiale") or "").strip()
    if wiki_materiale and not config.GUSCI_NUOVI:
        righe.append(f"[Personal wiki — published facts]\n{wiki_materiale}")
    for p in ctx.extra.get("pendenze") or []:
        righe.append(f"[Left pending: {p['cosa']}]")
    return "\n".join(righe)


def _cerca_discorso(scope: str, di_cosa: str) -> str:
    """Il contesto del discorso che C ha chiesto, o "" se non lo trova.

    Non inventa una ricerca nuova: usa i pezzi che ci sono gia' — i filoni
    etichettati sui turni e `contesto_filone`, che monta il contesto di UN
    discorso a budget di token. Il confronto e' sulle parole, non sull'etichetta
    esatta: C descrive il discorso a parole sue («quel dominio che cercavo»),
    non conosce i nomi dei filoni.
    """
    parole = {p for p in re.findall(r"\w+", di_cosa.lower()) if len(p) > 3}
    if not parole:
        return ""
    noti: dict[str, int] = {}
    for turno in chat_session.tutti_i_turni(scope):
        nome = turno.get("filone")
        if not nome:
            continue
        etichetta = set(re.findall(r"\w+", str(nome).lower()))
        noti[nome] = max(noti.get(nome, 0), len(parole & etichetta))
    migliore = max(noti, key=lambda n: noti[n], default=None)
    if migliore is None or noti[migliore] == 0:
        return ""
    blocco, _troncati = chat_session.contesto_filone(scope, migliore, di_cosa)
    if blocco:
        logger.info("context switch: «%s» -> thread «%s»", di_cosa, migliore)
    return blocco


def esegui(
    ctx: UserContext,
    inbound: InboundMessage,
    **kwargs: Any,
) -> OutboundMessage:
    """Esegue un turno completo; vedi `_esegui`.

    Fissa chi vive il turno per chi lavora dentro una fase senza passare dal
    motore (Ciclope, Dedalo che scrive): rifanno la stessa testa di strumenti.
    """
    scope = ctx.extra.get("session_key") or ctx.memory_scope
    avanzamento.inizia(scope)
    ctx.extra.pop("outis_cloud_bloccato", None)
    ctx.extra.pop("errore_protocollo_strumenti", None)
    ctx.extra.pop("catena_esaurita", None)
    segno = gusci.CTX_TURNO.set(ctx)
    segno_ultima = gusci.ULTIMA_CHIAMATA_DAIMON.set(None)
    segno_richiesta = gusci.ULTIMA_RICHIESTA_MODELLO.set(None)
    try:
        from kairos.core import perimetro

        with perimetro.ambito(ctx.perimetro):
            return _esegui(ctx, inbound, **kwargs)
    finally:
        gusci.ULTIMA_RICHIESTA_MODELLO.reset(segno_richiesta)
        gusci.ULTIMA_CHIAMATA_DAIMON.reset(segno_ultima)
        gusci.CTX_TURNO.reset(segno)
        avanzamento.finisci(scope)


def _esegui(
    ctx: UserContext,
    inbound: InboundMessage,
    *,
    history: str | None = None,
    registra_turno: bool = True,
    applica_hook: bool = True,
    stato: StatoTurno | None = None,
    ripresa_guscio: tuple[str, str] | None = None,
    risposta_ripresa: str | None = None,
) -> OutboundMessage:
    """Esegue un turno completo usando i daimon registrati con i loro tool.

    `registra_turno` e `applica_hook` esistono per quando a chiamare è la
    **pipeline**, che quelle due cose le fa già: senza, il turno dell'utente
    finirebbe due volte in sessione e gli hook `transform_output` girerebbero
    doppi — la scusa gentile davanti due volte, l'importanza che impara due
    volte dallo stesso scambio.
    """
    scope = ctx.extra.get("session_key") or ctx.memory_scope
    if history is None:
        history = chat_session.format_context(scope, last=10)
    if config.GUSCI_NUOVI and "blocchi_gusci" not in ctx.extra:
        if registra_turno:
            try:
                argomenti = [
                    scope,
                    context.guscio_b_utente(ctx, include_person_instructions=False),
                ]
                if ctx.extra.get("filone"):
                    argomenti.append(ctx.extra["filone"])
                ctx.extra["blocchi_gusci"] = chat_session.blocchi_gusci(*argomenti)
            except Exception:
                ctx.extra["blocchi_gusci"] = (
                    context.guscio_b_utente(ctx, include_person_instructions=False),
                    history or "",
                )
        else:
            ctx.extra["blocchi_gusci"] = (
                context.guscio_b_utente(ctx, include_person_instructions=False),
                history or "",
            )
    if registra_turno and inbound.source == "user":
        chat_session.append_turn(
            scope,
            "user",
            inbound.text,
            message_id=inbound.meta.get("message_id"),
            attachments=inbound.attachments,
        )

    richiesta = inbound.text
    # immagini gia' trascritte da leggi_immagini: il testo e' nel turno, la vista non si richiama (sciame 17/10)
    immagini = [] if inbound.meta.get("immagini_trascritte") else [
        str(a["path"])
        for a in inbound.attachments
        if a.get("type") == "image" and a.get("path")
    ]
    if immagini:
        from kairos.extensions.daimones.core.hodegos import hodegos

        risposta_configurazione = hodegos.risposta_capacita_assente("vision", ctx.lang)
        if risposta_configurazione:
            return OutboundMessage(text=risposta_configurazione)
    altri_allegati = [
        a for a in inbound.attachments if a.get("type") != "image"
    ]
    if altri_allegati:
        # Col percorso: Dedalo lavora in una gabbia e legge l'allegato dallo
        # script. Col solo nome ricreava il CSV a mano (Labirinto 30/09).
        nomi = ", ".join(
            str(a.get("filename") or "allegato")
            + (f" ({a['path']})" if a.get("path") else "")
            for a in altri_allegati
        )
        richiesta += f"\n[ALLEGATI: {nomi}]"

    tempi_d: dict[str, Any] = {}

    def esecutore(
        system: str, istruzione: str, nome_guscio: str,
    ) -> str:
        if nome_guscio != "D" or ripresa_guscio is not None:
            return esegui_guscio(system, istruzione, nome_guscio)
        from kairos.extensions.observability import inferenze

        segno = inferenze.segnalibro()
        inizio = time.monotonic()
        testo = esegui_guscio(system, istruzione, nome_guscio)
        tempi_d.clear()  # Se D viene corretto, i tempi sono della risposta finale.
        tempi_d["modello_ms"] = round((time.monotonic() - inizio) * 1000, 3)
        ultima = inferenze.dopo(segno) or {}
        prefill = (ultima.get("timings") or {}).get("prompt_ms")
        if isinstance(prefill, (int, float)) and 0 <= prefill <= tempi_d["modello_ms"]:
            tempi_d["prefill_ms"] = prefill
            arrivo = inbound.meta.get("richiesta_iniziata_a")
            if isinstance(arrivo, (int, float)) and arrivo <= inizio:
                tempi_d["primo_token_ms"] = round((inizio - arrivo) * 1000 + prefill, 3)
                tempi_d["primo_token_fonte"] = "timings.prompt_ms: stima fine prefill"
        return testo

    def esegui_guscio(
        system: str,
        istruzione: str,
        nome_guscio: str,
    ) -> str:
        nonlocal ripresa_guscio
        ctx.extra.pop("catena_esaurita", None)
        if ripresa_guscio is not None:
            atteso, testo = ripresa_guscio
            if atteso and nome_guscio != atteso:
                raise RuntimeError(
                    f"ripresa guscio inattesa: {nome_guscio} invece di {atteso}"
                )
            ripresa_guscio = None
            return testo
        if nome_guscio.startswith("C:"):
            nome = nome_guscio.removeprefix("C:")
            task = _task(ctx, inbound, nome, istruzione, system, history)
            try:
                spec = registries.get_daimon_for_context(nome, ctx)
            except PermissionError as exc:
                logger.warning("Selected daimon not available for this scope")
                return f"SUMMARY: specialist unavailable for this turn: {exc}"
            # Una facoltà può dichiarare nel manifest una catena alternativa.
            # Il core non conosce il suo nome: applica la stessa soglia a tutte.
            ripreso = ctx.extra.get("_model_switch_resumed_daimon")
            if ripreso == nome:
                ctx.extra.pop("_model_switch_resumed_daimon", None)
            else:
                from kairos.core import model_switch

                domanda_switch = model_switch.note_request(scope, spec)
                if domanda_switch:
                    raise kairos_agent.PausaGuscio(
                        domanda_switch.text,
                        system=system,
                        istruzione=istruzione,
                        nome=nome_guscio,
                        model_role=spec.model_role,
                        meta=domanda_switch.meta,
                    )
            # Etichetta per la spia: il daimon gira il SUO tool-loop, che sono
            # piu' inferenze. Senza, risultavano anonime e non si capiva dove
            # finisse il lavoro del turno.
            from kairos.extensions.observability import inferenze
            with inferenze.etichetta(f"C:{nome}"):
                if config.GUSCI_NUOVI:
                    extra_tools = (
                        spec.build_tools(task, ctx)
                        if spec.build_tools is not None else []
                    )
                    scelti = gusci.STRUMENTI_DAIMON.get()
                    if gusci.TESTA_NUDA.get():
                        extra_tools = [t for t in extra_tools if t.__name__ in scelti]
                    elif scelti:
                        extra_tools = [t for t in extra_tools if t.__name__ in scelti]
                    # Testa nuda = Demiurgo R13 / Dedalo fresco: tetti 200–6000.
                    # Col pensiero del filone acceso il modello spende il tetto in
                    # reasoning_content e torna content vuoto (finish_reason=length):
                    # La riprova deve produrre testo visibile, oltre al reasoning.
                    testo = kairos_agent.run_guscio(
                        ctx,
                        inbound,
                        system,
                        istruzione,
                        model_role=spec.model_role,
                        nome=f"C:{nome}",
                        con_strumenti=True,
                        extra_tools=extra_tools,
                        pensiero=(
                            False if gusci.TESTA_NUDA.get() else spec.pensiero
                        ),
                    )
                    testo = _esegui_cerca_scritto(nome, testo, extra_tools)
                    if testo is not None:
                        return testo
                    if gusci.TESTA_NUDA.get():
                        # A bare phase is prepared by the motor: an empty reply goes back to
                        # it (reasoning retry, empty-prompt fallback). spec.handle would run
                        # another agent on the raw task and hand the motor its "Fatto.".
                        return ""
                    bridge = client_tools.active()
                    if bridge is not None and bridge.pending_handoff:
                        # The phase ended on a tool call that became a handoff: its text is empty, not
                        # missing. spec.handle would run the phase again and replace that handoff.
                        return ""
                result = spec.handle(task, ctx)
                if result.status == "problema":
                    _ricorda_daimon_fallito(nome, result)
                return _verdetto(result)
        # I gusci parlanti (orientamento, sintesi, D) passano da un agente CON
        # gli strumenti diretti: `llm.complete_role` non accetta tool, e senza
        # di essi il Guscio A rispondeva «Ok, segnato» senza salvare niente —
        # promemoria 0/12 contro 12/12 dell'agente (banco del 30/08).
        # I daimon NON sono fra i tool: restano una delega esplicita
        # («PASSO A <nome>»), che è ciò che distingue il ponte dall'agente.
        # Gli strumenti servono SOLO all'orientamento, che decide e fa. Sintesi
        # e D ricevono il verdetto e parlano: dichiarare tool qui aggiunge token
        # senza lavoro utile.
        if not immagini:
            testo = kairos_agent.run_guscio(
                ctx, inbound, system, istruzione,
                nome=nome_guscio,
                con_strumenti=(nome_guscio == "orientamento"),
            )
            if testo is not None:
                return testo
        # Nessun modello tool-capable (o ci sono immagini, che il percorso a
        # tool non gestisce): si ripiega sulla chiamata di solo testo.
        kwargs = {}
        if llm.complete_role_accetta_testa():
            kwargs.update(
                tools=context.strumenti_di_testa(ctx, fase=nome_guscio), tool_choice="none",
            )
        # 17/10 (arena, GAIA 21 con un .png): con le immagini si chiamava il ruolo «chat» (qwen, senza vista) e il
        # turno finiva in «nessuno dei modelli ha risposto». Il router aveva gia' deciso tier=vision: si usa quello.
        from kairos.extensions.daimones.core.hodegos import hodegos

        testo, modello = llm.complete_role(
            hodegos.VISION_ROLE if immagini else _RUOLO_MODELLO,
            istruzione,
            context.con_guscio_a(system),
            images=immagini or None,
            max_tokens=_MAX_TOKENS,
            **kwargs,
        )
        # ⚠️ `complete_role` torna ("", "") quando NESSUN modello ha risposto —
        # non e' una risposta vuota, e' una catena esaurita. Senza questo
        # ramo l'utente leggeva «Scusa, non ho capito a cosa ti riferisci»:
        # una bugia che manda a cercare il difetto nella propria domanda
        # (20/09, prima installazione dal browser).
        if not testo.strip() and not modello:
            ctx.extra["catena_esaurita"] = True
            return nessun_modello()
        return testo

    if config.GUSCI_NUOVI:
        # Disegno a gusci: A e' materiale puro e IDENTICO per
        # tutti (resta caldo nell'unico slot KV anche cambiando utente); chi
        # scrive e la sua memoria stanno in B, dove raffreddano solo se stessi.
        a = context.guscio_a()
        contesto, b1 = ctx.extra["blocchi_gusci"]
        contesto = context.with_person_instructions(contesto, ctx)
        storia_recente = b1
    else:
        a = with_system_tail(ctx.system_prompt, daimon_roster.roster(ctx.access))
        contesto = history
        storia_recente = None

    lavori_daimon = daimon_roster.descrizioni(ctx.access, scope=ctx.memory_scope, lang=ctx.lang)
    cappelli = ({
        "cappello_c": gusci.cappello_c(),
        "cappello_d": gusci.cappello_d(),
        "carattere_d": (
            "\n\n".join(context.voce_di_kairos(ctx)) if config.CARATTERE_IN_D else None
        ),
        "daimon_eredita_ab": True,
        # C puo' dire «questo non e' il discorso giusto»: qui gli si da' il
        # modo di rimontare B sul discorso vero. Col motore vecchio resta
        # None e il ribaltamento non esiste.
        "rimonta_b": lambda di_cosa: _cerca_discorso(scope, di_cosa),
    } if config.GUSCI_NUOVI else {})
    if config.GUSCI_NUOVI and config.ARIANNA:
        from kairos.core.router_engine_it import ISTRUZIONE_ARIANNA

        def rivedi_piano(system: str, _piano: str) -> str:
            """Arianna locale sul prefisso che contiene gia' la memoria dello scope."""
            from kairos.extensions.observability import inferenze

            with inferenze.etichetta("arianna"):
                testo, _modello = llm.complete_role(
                    "local",
                    ISTRUZIONE_ARIANNA,
                    context.con_guscio_a(system),
                    max_tokens=2_000,
                    solo_locale=True,
                )
            return testo

        cappelli["rivedi_piano"] = rivedi_piano
    turni_troncati = int(ctx.extra.get("turni_troncati") or 0)
    if config.GUSCI_NUOVI and turni_troncati > 0:
        def recupera_discorso(
            filone: str, richiesta: str, budget_token: int,
        ) -> str:
            """Richiama il ToolSpec esistente per il filone corrente."""
            risultato = registries.execute_tool(
                "recall_conversation",
                {
                    "filone": filone,
                    "richiesta": richiesta,
                    "budget_token": budget_token,
                },
                ctx,
            )
            return str(risultato.get("message") or "")

        cappelli.update({
            "turni_troncati": turni_troncati,
            "filone_corrente": str(ctx.extra.get("filone") or ""),
            "recupera_discorso": recupera_discorso,
        })
    if config.GUSCI_NUOVI and ctx.extra.get("filone_incerto"):
        filone_attivo = _components.component('filone_attivo')

        def assegna_filone(nome: str, nuovo: bool) -> None:
            """Rende disponibile al resto del turno il filone scelto da C."""
            ctx.extra["filone"] = nome
            ctx.extra["filone_incerto"] = False
            ctx.extra["filone_proposto"] = nuovo
            filone_attivo._salva_ultimo_filone(scope, nome)

        cappelli.update({
            "filoni_noti": tuple(ctx.extra.get("filoni_noti") or ()),
            "assegna_filone": assegna_filone,
            "filone_ripiego": filone_attivo.proponi_nome(
                ctx.memory_scope, inbound.text or ""
            ),
        })
    if config.GUSCI_NUOVI:
        lavori_daimon = {
            nome: gusci.cappello_daimon(nome, prompt)
            for nome, prompt in lavori_daimon.items()
        }
    try:
        coda_volatile = None
        ora_d = None
        if config.GUSCI_NUOVI:
            ora_d = chat_session.adesso_per_il_prompt(scope if ctx.lang else "")
            # 19/10 (autore): l'ora solo in D; A/B/C hanno la data (il minuto cambiava ricerca e risposta a
            # temperatura 0, arena 6). Chi ne ha bisogno la chiede con lo strumento current_time.
            clock_options = {} if ctx.lang else {"iso": True}
            parti_volatili = [chat_session.adesso_per_il_prompt(scope, includi_ora=False, **clock_options)]
            filone = str(ctx.extra.get("filone") or "").strip()
            if filone:
                parti_volatili.append(f"[Current thread: {filone}]")
            wiki_materiale = str(ctx.extra.get("wiki_materiale") or "").strip()
            if wiki_materiale:
                parti_volatili.append(f"[Personal wiki — published facts]\n{wiki_materiale}")
            coda_volatile = "\n".join(parti_volatili)
            llm.prepara_fotografia_testa(scope, a)
            llm.segnalibro_di_a(a, ctx)
        precedente = _richiesta_precedente(scope, inbound.text or "")
        grezza = esegui_turno(
            giudica_ciclo=_ciclope(),
            guscio_a=a,
            contesto=contesto,
            storia_recente=storia_recente,
            richiesta=richiesta,
            lang=ctx.lang,
            richiesta_precedente=precedente,
            input_context_tokens=_input_context(ctx, richiesta, precedente, lavori_daimon),
            tetto_token=_tetto_storia(),
            prompt_empatico=(_components.component("response_prompt", PROMPT_EMPATICO)
                             if ctx.lang else PROMPT_EMPATICO),
            sovracontesto=_sovracontesto(ctx),
            coda_volatile=coda_volatile,
            ora_d=ora_d,
            esecutore=esecutore,
            daimon_disponibili=lavori_daimon,
            lavoro_consegnato=lambda: bool(ctx.extra.get("document_path")),
            stato=stato,
            risposta_ripresa=risposta_ripresa,
            salta_orientamento=bool(ctx.extra.get("salta_orientamento")),
            compito_d_extra=str(ctx.extra.get("compito_d_extra") or ""),
            **cappelli,
        )
        if config.GUSCI_NUOVI:
            llm.registra_scope_fotografia(scope, a)
    except TurnoInterrotto as interrotto:
        if not isinstance(interrotto.causa, kairos_agent.PausaGuscio):
            raise
        dialogo_l1 = _components.component('dialogo_l1')

        pausa = interrotto.causa
        if dialogo_l1.pendente_per(scope) is None:
            dialogo_l1.salva_pendente(
                scope,
                None,
                None,
                None,
                pausa.domanda,
            )
        dialogo_l1.salva_stato_gusci(
            scope,
            {
                "stato": dataclasses.asdict(interrotto.stato),
                "inbound": dataclasses.asdict(inbound),
                "history": history,
                "guscio": {
                    "system": pausa.system,
                    "istruzione": pausa.istruzione,
                    "nome": pausa.nome,
                    "model_role": pausa.model_role,
                },
            },
        )
        return OutboundMessage(
            text=pausa.domanda,
            meta={**pausa.meta, "verbatim": True},
        )
    pulita = ripulisci(grezza)
    if not pulita.strip():
        logger.warning(
            "empty answer after artifact cleanup: %s",
            (grezza or "")[:200],
        )
        pulita = _msg_turno("router.confusa")

    outbound = OutboundMessage(text=pulita, meta=tempi_d)
    if ctx.extra.get("document_path"):
        outbound.meta["document_path"] = ctx.extra["document_path"]
        outbound.meta["document_name"] = ctx.extra.get("document_name", "")
    if not applica_hook:
        return outbound
    return registries.run_hooks("transform_output", outbound, ctx)


def build_resume_agent(
    ctx: UserContext,
    _inbound_risposta: InboundMessage,
    session_id: str,
    stato_gusci: dict[str, object],
) -> Any:
    """Ricostruisce l'Agent del guscio pausato con stesso system e strumenti."""
    dati_inbound = dict(stato_gusci["inbound"])
    inbound = InboundMessage(**dati_inbound)
    dati_guscio = dict(stato_gusci["guscio"])
    nome_guscio = str(dati_guscio.get("nome") or "")
    extra_tools: list[object] = []
    pensiero = None
    if nome_guscio.startswith("C:"):
        nome = nome_guscio.removeprefix("C:")
        try:
            spec = registries.get_daimon_for_context(nome, ctx)
        except PermissionError:
            logger.warning("Resume daimon not available for this scope")
        else:
            pensiero = spec.pensiero
            task = _task(
                ctx,
                inbound,
                nome,
                str(dati_guscio.get("istruzione") or ""),
                str(dati_guscio.get("system") or ""),
                str(stato_gusci.get("history") or ""),
            )
            if spec.build_tools is not None:
                extra_tools = list(spec.build_tools(task, ctx))
                scelti = gusci.STRUMENTI_DAIMON.get()
                if scelti:
                    extra_tools = [t for t in extra_tools if t.__name__ in scelti]
    return kairos_agent._build_agent(
        ctx,
        inbound,
        session_id=session_id,
        model_role=str(dati_guscio.get("model_role") or "cheap"),
        system_message=str(dati_guscio.get("system") or ""),
        senza_daimon=True,
        extra_tools=extra_tools,
        pensiero=pensiero,
    )


def riprendi(
    ctx: UserContext,
    stato_gusci: dict[str, object],
    risposta_guscio: str,
    *,
    risposta_utente: bool = False,
) -> OutboundMessage:
    """Riprende la staffetta con un esito Agno o una risposta dell'utente."""
    inbound = InboundMessage(**dict(stato_gusci["inbound"]))
    stato = StatoTurno(**dict(stato_gusci["stato"]))
    nome = str(dict(stato_gusci["guscio"]).get("nome") or "")
    if risposta_utente:
        from kairos.core import model_switch

        scope = str(ctx.extra.get("session_key") or ctx.memory_scope or ctx.user_id)
        esito = model_switch.answer(scope, risposta_guscio)
        if esito.daimon:
            ctx.extra["_model_switch_resumed_daimon"] = esito.daimon
    return esegui(
        ctx,
        inbound,
        history=str(stato_gusci.get("history") or ""),
        registra_turno=False,
        applica_hook=False,
        stato=stato,
        ripresa_guscio=None if risposta_utente else (nome, risposta_guscio),
        risposta_ripresa=(risposta_guscio if risposta_utente else None),
    )


def _richiesta_precedente(scope: str, attuale: str) -> str | None:
    """L'ultimo messaggio dell'utente prima di quello in corso, se c'e'."""
    utenti = [str(t.get("text") or "") for t in chat_session.load_turns(scope) if t.get("role") == "user"]
    if utenti and utenti[-1].strip() == attuale.strip():
        utenti.pop()
    return utenti[-1] if utenti else None
