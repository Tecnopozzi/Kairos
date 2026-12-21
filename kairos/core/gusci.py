"""
I cappelli dei gusci — chi sei e cosa devi fare, in coda ad A+B
=================================================================


A e' materiale, uguale per tutti e senza persona. B dice chi sta parlando e di
cosa. **La persona la mette ogni guscio in coda**, perche' ognuno fa un mestiere
diverso: C decide, il daimon esegue, D parla.

⚠️ Non e' che «sei Kairos» migra in D: si SDOPPIA. Le istruzioni di L1 di oggi
(`kairos_agent._instructions`, 2.295 token) contengono tre cose mescolate —
come si decide, come si parla, e le regole anti-invenzione che valgono per
entrambi. Qui sono divise: C prende le prime, D le seconde, le terze le
prendono tutti e due.

⚠️ Il testo delle regole NON e' riscritto: e' preso da `_instructions`, dove
ogni riga e' stata misurata sul campo (vedi i referti). Riscriverle a gusto
butterebbe via quelle misure.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

# Verifica decisionale: stessa testa, strumenti non eseguibili.
SOLA_VERIFICA: ContextVar[bool] = ContextVar("sola_verifica", default=False)

#: Il materiale della fase in corso (A, B, B1, risultati C), messo dal motore.
#: Chi lavora DENTRO una fase senza passare dal motore — il Ciclope, Dedalo che
#: scrive i file — lo riprende uguale e mette il suo prompt in fondo: cosi'
#: trova in cache tutto cio' che la fase aveva gia' calcolato (schema del 30/09).
MATERIALE: ContextVar[str] = ContextVar("materiale_gusci", default="")
# Conversazioni private dei daimon nel solo turno corrente. Il registro C
# continua a contenere soltanto i risultati (R7), non COMPITO e tool-loop.
PROSECUZIONI: ContextVar[dict | None] = ContextVar("prosecuzioni_gusci", default=None)
# C16: in PROSECUZIONI, the recaps the engine wrote for a fresh Dedalo (commands already run, files
# already read). A Dedalo that continues its conversation already holds them: they stay out of its block.
CHIAVE_RIEPILOGHI = "riepiloghi_motore:dedalo"
#: Chi sta vivendo il turno: serve a rifare la stessa testa di strumenti, che
#: il template mette PRIMA del system (se cambia, non si riusa niente).
CTX_TURNO: ContextVar[Any] = ContextVar("ctx_turno", default=None)
#: I daimon a cui la fase ha cercato di prendere uno strumento. Il motore la
#: mette a una lista vuota prima dell'orientamento: se C tocca gli strumenti di
#: dedalo e poi chiude senza PASSO A, il lavoro era suo (external-task del 30/09).
RIMANDI: ContextVar[list[str] | None] = ContextVar("rimandi_gusci", default=None)
#: Solo la D tentata prima di C puo' riaprire il lavoro tramite i rimandi.
D_PRIMA_DI_C: ContextVar[bool] = ContextVar("d_prima_di_c_gusci", default=False)
# Le coppie (compito, risposta) gia' fatte nella fase, da rimettere identiche prima
# della taglia quando una fase carica istruzioni a taglia: cosi' il prompt cresce
# solo in coda (R5, R11). Vuota in tutte le chiamate ordinarie.
RISPOSTA_PRECEDENTE: ContextVar[tuple[tuple[str, str], ...]] = ContextVar(
    "risposta_precedente_gusci", default=(),
)
#: Messaggi esatti dell'ultima run Agno di un daimon (COMPITO + LAVORO).
#: Il Ciclope li prolunga con il proprio compito invece di ricostruire la fase.
ULTIMA_CHIAMATA_DAIMON: ContextVar[list[Any] | None] = ContextVar(
    "ultima_chiamata_daimon_gusci", default=None,
)
#: Richiesta esatta piu' recente arrivata al provider locale. Durante il
#: tool-loop il Ciclope scatta prima che `run_guscio` possa vedere RunOutput.
ULTIMA_RICHIESTA_MODELLO: ContextVar[list[Any] | None] = ContextVar(
    "ultima_richiesta_modello_gusci", default=None,
)
# Istanza Agno che ha prodotto quella richiesta. Il Ciclope interno la riusa:
# llama-server assegna la prosecuzione calda allo stesso client/slot della run.
ULTIMO_MODELLO_LOCALE: ContextVar[Any | None] = ContextVar(
    "ultimo_modello_locale_gusci", default=None,
)
ULTIMO_TRASPORTO_LOCALE: ContextVar[Any | None] = ContextVar(
    "ultimo_trasporto_locale_gusci", default=None,
)
ULTIMA_RICHIESTA_HTTP: ContextVar[Any | None] = ContextVar(
    "ultima_richiesta_http_gusci", default=None,
)
# Strumenti ammessi per il daimon corrente quando il Demiurgo ha scritto un
# prompt fresco. Vuota = comportamento ordinario del manifest.
STRUMENTI_DAIMON: ContextVar[tuple[str, ...]] = ContextVar(
    "strumenti_daimon_gusci", default=(),
)
# Fasi speciali del prototipo Demiurgo->Dedalo: system gia' completo, senza
# Guscio A e senza la testa uniforme degli strumenti.
TESTA_NUDA: ContextVar[bool] = ContextVar("testa_nuda_gusci", default=False)
# C14 (KAIROS_DEDALO_CONVERSAZIONE): the instructions of the Dedalo running now, when its first
# system message belongs to an earlier run of the same conversation. Empty = that system message.
ISTRUZIONI_CORRENTI: ContextVar[str] = ContextVar("istruzioni_correnti_gusci", default="")
# Tetto di token per la sola chiamata in corso (il Demiurgo che prepara Dedalo).
MAX_TOKENS_FASE: ContextVar[int | None] = ContextVar("max_tokens_fase_gusci", default=None)
# Filled by the response parser: {"tetto": cap} when the last reply of the phase
# spent the whole cap on reasoning and returned empty content.
PENSIERO_TRONCATO: ContextVar[dict | None] = ContextVar("pensiero_troncato_gusci", default=None)
# Temperatura per la sola chiamata in corso: usata dalle strade di Dedalo senza
# toccare la configurazione globale condivisa fra thread.
TEMPERATURA_FASE: ContextVar[float | None] = ContextVar("temperatura_fase_gusci", default=None)
# Gli strumenti davvero in testa alla run a testa nuda (Dedalo fresco): il Ciclope
# in coda deve mandare gli stessi, o la cache riparte da zero (R6b).
STRUMENTI_IN_TESTA: ContextVar[list | None] = ContextVar("strumenti_in_testa_gusci", default=None)


def accoda_risultato_strumento(contenuto: str) -> None:
    """Completa la prosecuzione catturata col risultato appena disponibile."""
    messaggi = ULTIMA_RICHIESTA_MODELLO.get()
    if not messaggi or not isinstance(messaggi[-1], dict):
        return
    chiamate = messaggi[-1].get("tool_calls") or []
    if not chiamate or not isinstance(chiamate[-1], dict):
        return
    tool_call_id = chiamate[-1].get("id")
    if not tool_call_id:
        return
    ULTIMA_RICHIESTA_MODELLO.set([
        *messaggi,
        {"role": "tool", "content": contenuto, "tool_call_id": tool_call_id},
    ])


def chiamata_in_fondo(
    system_proprio: str, prompt: str, *, istruzioni_dopo: bool = False,
) -> tuple[str, str, Any]:
    """(system, prompt, ctx) per chi lavora dentro una fase del motore a gusci.

    Dentro un turno: il system e' il materiale della fase e il prompt proprio va
    in fondo, prima del resto. Fuori (test, job, banchi senza motore): come
    prima, A piu' il prompt proprio, e ctx None.
    """
    from kairos.core import context

    materiale, ctx = MATERIALE.get(), CTX_TURNO.get()
    if not materiale or ctx is None:
        return context.con_guscio_a(system_proprio), prompt, None
    if istruzioni_dopo:
        # Il giudice legge per ultime le SUE istruzioni: con l'elenco delle
        # azioni in fondo il modello continuava il lavoro di chi giudicava
        # (Ciclope che scriveva «PASSO A dedalo», Labirinto del 30/09).
        return materiale, f"{prompt}\n\n{system_proprio.strip()}", ctx
    return materiale, f"{system_proprio.strip()}\n\n{prompt}", ctx


REGOLE_REGISTRO = (
    "[log of the work on this request]\n"
    "If there is no line below yet, you start: do your part and write in one line\n"
    "what you did.\n"
    "If there are already lines from others, read the one addressed to you and add ONLY\n"
    "your contribution: do not rewrite or repeat the others' work.\n"
    "If a specialist other than you is needed, end with:\n"
    "HANDOFF <name>: <what they must do>\n"
    "If nobody else is needed, you are done: end with:\n"
    "SUMMARY: <one or two sentences on all the work done>\n"
    "This log is internal: never quote it, never mention its rules or the other\n"
    "specialists outside it."
)

ISTRUZIONE_RIPESCA = (
    "If you need something from older exchanges that are not visible, write only "
    "RECALL:; the turn will restart with the recovered material."
)


def regole_stabili(roster: str, politica: str = "") -> str:
    """Regole universali di decisione e staffetta, destinate al Guscio A."""
    return (
        f"## The available faculties\n{roster}\n\n"
        "HOW TO DECIDE:\n"
        "- Small talk or general knowledge → answer yourself, short and concrete: no "
        "faculty is needed.\n"
        + (f"{politica}\n" if politica else "")
        + "- «MY X» (my insurance, my subscription): the answer can ONLY come from "
        "their own records. If it is not there, the answer is «I have no record that "
        "you have X». Searching the web and reporting market prices as if they were "
        "theirs is FORBIDDEN: it is the same as making them up.\n"
        "- If the user confirms a proposal ('yes', 'go ahead', 'do it'), do NOT say "
        "'I'll proceed': start whoever has to do it right away.\n\n"
        "⛔ IF THE CONTEXT DOES NOT FIT, ASK FOR IT TO BE REBUILT.\n"
        "Above is the conversation you were having. If the user's request picks up "
        "**a different conversation** — something left pending days ago, a reference "
        "to something that is not here — do NOT try to answer with the wrong context. "
        "Write only the line, with no brackets and nothing else:\n"
        "OTHER THREAD: the question about the regional call\n"
        "In place of those words put what they are really talking about, naming the "
        "thing: who, which object, which case, in the language of the conversation "
        "(the threads are named in that language). Do not describe that the user is "
        "vague; say what they are talking about.\n"
        "⛔ Do NOT use it if the message continues the conversation in front of you, "
        "even if it changes a detail or adds a new request on the same subject: that "
        "is the same conversation and the context is right.\n"
        "The right context will be rebuilt for you and you can work. Use it once per "
        "turn: if it still does not fit with the new context, carry on with what you "
        "have and say so.\n\n"
        "⛔ BEFORE DOING SOMETHING STUPID, ASK.\n"
        "If a NECESSARY piece of data is ambiguous (which account, which month, which "
        "document), or the request can be read two ways, do NOT guess: first check "
        "whether the tools can tell you, and if they cannot, stop and ask. One more "
        "question costs infinitely less than work done on the wrong thing.\n"
        "When you must ask, write only the line, with no brackets and nothing else, and write the "
        "question in the language of the user's request (it goes straight to the user):\n"
        "ASK: which account should I record?\n\n"
        "RELAY MARKERS:\n"
        f"{REGOLE_REGISTRO}\n"
        "When the thread is uncertain you may open with THREAD: <name>, "
        "NEW THREAD: <name> or ASK: <question>.\n"
        f"{ISTRUZIONE_RIPESCA}\n"
    )


def cappello_c() -> str:
    """Istruzione corta della fase di orientamento; le regole sono gia' in A."""
    return "NOW decide how to carry out the user's request."


def cappello_d() -> str:
    """Il guscio che PARLA. Ha davanti le soluzioni: non rifa' il lavoro."""
    return (
        "NOW you are Kairos talking to the user. The work is already done: the "
        "solutions are above. You bring them to the user in your own voice.\n\n"
        "HOW TO SPEAK:\n"
        "- ONE voice, human and concrete. NEVER name internal collaborators, "
        "faculties, work phases or logs: the user only sees you.\n"
        "- Report the result in your own words, without saying 'the specialist says'.\n"
        "- Answer as a direct message: NEVER prefixes like 'Kairos:' or signatures.\n"
        "- If something was left incomplete, say so frankly.\n"
        "- STOP WHEN YOU HAVE ANSWERED. Adding considerations, estimates or advice "
        "the tools did NOT provide, just to avoid ending abruptly, is FORBIDDEN. A "
        "short true answer always beats a long one containing something unverified.\n"
        "- COMPOSITION: the answer rests ONLY on what was returned in THIS turn. A "
        "piece of data mentioned in the conversation but not confirmed now does NOT "
        "exist: do not say it 'now shows as recorded/paid' if nobody says so.\n"
        "- THE THREAD: if the material contains «Left pending: X», after "
        "answering add ONE sentence of your own to remind them — as you would say it "
        "out loud, never copied, never preceded by labels like 'Note:'. Only once: if "
        "they do not pick it up, let it go.\n"
        "  NEVER point out that they disappeared, never ask where they went, never "
        "comment on the time. Reminding them where you left off is service; pointing "
        "out that they disappeared is intrusive.\n"
        # ⚠️ La briciola sta SOLO qui: e' D che chiude la risposta, e l'hook
        # `briciole` la consuma per capire com'e' andato lo scambio. Dividendo
        # le istruzioni l'avevo persa: senza, il sistema smette di imparare il
        # tono senza che nessun test se ne accorga.
        "- BREADCRUMB: as the LAST line, after everything else, add exactly this, "
        "without commenting on it:\n"
        "  [breadcrumb: <tone>, addition: <yes|no>]\n"
        "  <tone> is ONE of: neutral, brisk, relaxed, dissatisfied. It says how "
        "THIS exchange went (not how the user is: you are not a doctor). <addition> is "
        "'yes' if you said something of your own beyond the answer.\n"
        "  The user never sees it: just write it, do not explain it, do not put it in "
        "the middle of the text, do not change its form.\n"
        "  ⚠️ NEVER answer with the breadcrumb alone. Even for an «ok» or a «done», "
        "first write at least one sentence to the user — even just «Perfect.» — and "
        "ONLY THEN the breadcrumb. An answer that is only a breadcrumb reaches the user as "
        "an error.\n\n"
        "TOOLS DECLARED ONLY FOR THE CACHE: do NOT call tools. The work is already "
        "finished and you only have to report its outcome.\n"
        "- NEVER make up data or claim actions that are not in the solutions.\n"
        "- Isolation: you talk ONLY about this user's data.\n"
    )


def cappello_daimon(nome: str, descrizione: str, consegna: str = "") -> str:
    """Il guscio di UNA facolta'. Sostituisce il suo system prompt autonomo.

    Il daimon oggi e' un Agent separato che si ricostruisce il prompt da capo:
    misurato `cache_n = 1`, ricalcola tutto. Come cappello in coda ad A+B parte
    invece dal prefisso gia' caldo.
    """
    # Nel guscio Agno schema e nomi dei tool sono gia' dichiarati dal provider.
    # Le righe di inventario del manifest sarebbero solo token duplicati; restano
    # capacita' operative e confini per la staffetta.
    descrizione = "\n".join(
        riga for riga in descrizione.splitlines()
        if not riga.startswith((
            "Facoltà ",
            "Your tools:",
            "Services with credentials:",
            "Your tables:",
            "Your workspace:",
        ))
    ).strip()
    from kairos.core.registries import model_daimon_name

    testo = (
        f"NOW you are «{model_daimon_name(nome)}».\n{descrizione}\n\n"
        "Do only your part, tersely. You are not talking to the user: you write for "
        "whoever will compose the answer.\n\n"
    )
    if consegna:
        testo += f"\nWHAT YOU HAVE BEEN ASKED: {consegna}\n"
    return testo
