"""Motore isolato per accodamento e potatura dei prompt di un turno."""

from __future__ import annotations

from kairos.core import registries as _components

import logging
import dataclasses
import contextvars
import itertools
import json
import re
import shlex
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import wraps
from typing import Any

from kairos import config
from kairos.core.registries import model_daimon_name, run_hooks
from kairos.core import annullo, chat_session, ciclo, client_tools, guardia_uscita, gusci, ingresso
from kairos.core.fatti_test import fatti_dai_test
from kairos.core.context import with_system_tail
from kairos.core.router_engine_it import (
    ANNUNCIO_FILE,
    SOLO_ANNUNCIO,
    AZIONE_ANNUNCIATA,
    GENERA_FILE_FORMATO_DEDALO,
    CAMPO_PROFILO,
    CORREZIONE_APPUNTI,
    CORREZIONE_AZIONE_ANNUNCIATA,
    CORREZIONE_INCAPACITA,
    INCAPACITA_CAPACITA,
    INTESTAZIONE_APPUNTI,
    MARCATORE_CERCA,
    CERCA_QUADRE,
    CAPACITA_DEL_CERCA,
    RISPOSTA_APPUNTI_RIPETUTI,
    SCELTA_ESPLICITA,
    VOCE_PIANO,
)
from kairos.core.testi_it import testo as testo_localizzato
from kairos.extensions.daimones.core.dedalo.dedalo_new_approach import (
    EXTERNAL_RESEARCH as _CERCA_FUORI,
    NewApproach,
)

logger = logging.getLogger("kairos.router_engine")

Esecutore = Callable[[str, str, str], str]
AssegnaFilone = Callable[[str, bool], None]
RivediPiano = Callable[[str, str], str]

_ISTRUZIONI_A_TAGLIA = re.compile(
    r"^(?-i:INSTRUCTIONS):\s*([a-zA-Z0-9_-]+?)(?=\s*$|\s*(?-i:HANDOFF)\b)",
    re.MULTILINE | re.IGNORECASE,
)


_BUDGET_CONTESTO = re.compile(
    r"contesto insufficiente: budget conservativo di corpo protetto e uscita "
    r"(\d+), disponibili (\d+); invio fermato",
)


def _catena_eccezioni(causa: BaseException):
    """Walk __cause__/__context__ once per link: a cyclic chain must not spin forever."""
    visti: set[int] = set()
    corrente: BaseException | None = causa
    while corrente is not None and id(corrente) not in visti:
        visti.add(id(corrente))
        yield corrente
        corrente = corrente.__cause__ or corrente.__context__


# A rejected max_tokens value ("max_tokens must be <= 8192", "invalid max_tokens") is a
# parameter error: the output cap is wrong, the prompt fits. Agno's patterns include the
# bare word "max_tokens", so without this check the work was cut for a window that was fine.
_MAX_TOKENS_PARAMETRO = re.compile(
    r"max_(?:completion_)?tokens\b.{0,60}?(?:must|should|cannot|can't|invalid|not (?:supported|allowed|valid)"
    r"|out of range|<=?|greater than|less than|exceeds?|too (?:large|high|big))"
    r"|invalid.{0,40}?max_(?:completion_)?tokens",
    re.DOTALL,
)
_FINESTRA_ESPLICITA = (
    "context length", "context_length", "context window", "context size", "context_overflow",
    "prompt is too long", "prompt too long", "input too long",
)


def _sforamento_contesto(causa: BaseException) -> bool:
    """Riconosce l'errore Agno e le forme equivalenti restituite dai provider."""
    from agno.exceptions import ContextWindowExceededError, ModelProviderError

    for corrente in _catena_eccezioni(causa):
        testo = str(corrente).casefold()
        if _MAX_TOKENS_PARAMETRO.search(testo) and not any(f in testo for f in _FINESTRA_ESPLICITA):
            continue
        if isinstance(corrente, ContextWindowExceededError):
            return True
        # La forma vera di LM Studio (banco 26/09, M3): «request (17758 tokens)
        # exceeds the available context size (16384 tokens)». Non e' fra i
        # pattern di Agno: senza questa riga il ritentativo non scattava mai.
        if _BUDGET_CONTESTO.search(testo) or "context_overflow" in testo or "available context size" in testo or any(
            forma in testo for forma in ModelProviderError.CONTEXT_WINDOW_PATTERNS
        ):
            return True
    return False
_FINESTRA_ERRORE = re.compile(
    r"request \((\d+) tokens\).{0,80}?context size \((\d+) tokens\)", re.DOTALL,
)


def _istruzione_nella_finestra(system: str, istruzione: str, causa: BaseException) -> str | None:
    """Accorcia l'ingresso che il server ha rifiutato, usando la finestra che il server dichiara.

    Scatola nera 27/10: l'output di un compilatore da 440.000
    caratteri andava intero a una stesura senza strumenti, il server rispondeva
    `context_overflow` e i ripieghi lo rimandavano uguale (anche raddoppiato).
    Il gateway non espone la finestra: la dice l'errore. Si tiene meta' finestra,
    il resto serve all'uscita e ai passi con strumenti; testa e coda restano
    intere (la richiesta sta in testa, i file correnti in coda) e il taglio e'
    dichiarato nel testo. None se l'errore non e' di contesto o non c'e' nulla da tagliare.
    """
    for corrente in _catena_eccezioni(causa):
        trovato = _FINESTRA_ERRORE.search(str(corrente))
        if trovato:
            richiesti, disponibili = int(trovato[1]), int(trovato[2])
            break
    else:
        return None
    totale = len(system) + len(istruzione)
    consentiti = totale * (disponibili // 2) // max(richiesti, 1) - len(system)
    if consentiti >= len(istruzione) or consentiti < 2000:
        return None
    meta = consentiti // 2
    return (
        istruzione[:meta]
        + f"\n[... {len(istruzione) - 2 * meta} characters omitted to fit the model window ...]\n"
        + istruzione[-meta:]
    )


# ⚠️ L'articolo fa parte della PREPOSIZIONE, non del nome. Il modello scrive
# «PASSO ALL'archiviatore» perche' in italiano la preposizione cambia:
# misurato in produzione, 21 turni persi cosi'. E l'apostrofo non vuole lo
# spazio — «PASSO ALL'archiviatore» — quindi la forma elisa va gestita a parte,
# o i daimon che cominciano per vocale ricadono nello stesso difetto.
# ⚠️ Le preposizioni vanno dalla PIU' LUNGA alla piu' corta: l'alternanza in
# regex prende la prima che matcha, e con `A` davanti «ALL'archiviatore»
# diventerebbe il daimon «LL'archiviatore». `\s*` e non `\s+` perche' la forma
# elisa non vuole lo spazio: «PASSO ALL'archiviatore».
# ⚠️ Tre difetti misurati il 05/09, tutti perche' il PARSER era piu' stretto
# della rete di scrubbing in `model_artifacts`: esisteva una fascia di forme che
# venivano cancellate dall'uscita SENZA essere eseguite — la delega spariva e
# l'utente riceveva una risposta a vuoto. Le tre forme:
#   «PASSO  ALL'archiviatore:»    due spazi   -> non parsava
#   «Passo all'archiviatore:»     minuscolo   -> non parsava
#   «PASSO ALL’archiviatore:»     apostrofo tipografico, quello che il modello
#                                 scrive davvero -> parsava come daimon
#                                 «l’archiviatore», che non esiste
# Da qui `\s+`, IGNORECASE e la classe ['’]: il difetto dei 21 turni era stato
# chiuso per il caso `AL`, non per la CLASSE.
# ═══ L'elenco del protocollo, in un posto solo ═══════════════════════════
# Le regex NON si unificano: fanno mestieri diversi (questa cattura gruppi ed e'
# ancorata; quella di `model_artifacts` e' distruttiva e multilinea; quella del
# battito e' una rete d'emergenza). Quello che devono condividere e' l'ELENCO.
# Il 05/09 le tre copie erano divergenti in cinque punti, e da li' venivano tre
# bug: due consegne perse in silenzio e un daimon inesistente. La guardia
# `tests/test_protocollo_allineato_unit.py` pretende che ogni voce sia coperta
# da tutti e tre i siti.
# Elenco per le reti: conserva lo storico italiano, che i parser non eseguono piu'.
MARCATORI_RIGA = (
    "PASSO A", "RIASSUNTO", "ALTRO DISCORSO", "CHIEDO",
    "DISCORSO", "DISCORSO NUOVO", "RIPESCA", "HANDOFF", "SUMMARY",
    "OTHER THREAD", "ASK", "THREAD", "NEW THREAD", "RECALL",
)
MARCATORI_QUADRE = (
    "CERCA", "IMMAGINE", "INOLTRA", "remember", "GENERA_FILE", "briciola", "breadcrumb",
    "SEARCH", "IMAGE", "FORWARD", "CREATE_FILE", "INCERTO", "UNCERTAIN",
)

# Il grassetto markdown («**PASSO A dedalo:** …») e' lo stesso marcatore: il
# 30/09 una delega giusta si perdeva cosi' (banco external-task dentro Kairos).
# M3 external-task: istruzione dopo i due punti puo' essere vuota («PASSO A dedalo:»);
# `.+?` la rifiutava e Dedalo non partiva. Il default lo mette `_separa_consegna`.
_CONSEGNA = re.compile(
    r"^[*_]*(?-i:HANDOFF(?:\s+TO)?\s+)([^:\n*]+?)[*_]*:[*_]*\s*(.*?)\**$",
    re.IGNORECASE,
)
# Client streams can join commentary and a handoff without a newline.
_CONSEGNA_BRIDGE = re.compile(
    r"(?:^\s*|(?<=[.!?])\s*)[*_]*(?-i:HANDOFF(?:\s+TO)?\s+)([^:\n*]+?)[*_]*:[*_]*\s*(.*?)\**$",
    re.IGNORECASE,
)
RIFACIMENTI_A_PAROLE = 2

_ISTRUZIONE_PASSO_VUOTO = "the user's request, word for word."
_RIASSUNTO = re.compile(r"^(?-i:SUMMARY):\s*(.+)$", re.IGNORECASE)
_CHIEDO = re.compile(r"^(?-i:ASK):\s*(.+)$", re.IGNORECASE)
_DISCORSO = re.compile(r"^(?-i:THREAD):\s*(.+)$", re.IGNORECASE)
_DISCORSO_NUOVO = re.compile(r"^(?-i:NEW\s+THREAD):\s*(.+)$", re.IGNORECASE)
# ⚠️ La coda e' TOLLERATA: il modello scrive naturalmente «RIPESCA: la
# misura del bagno», e pretendere la riga nuda ricadrebbe nel difetto di
# `PASSO AL` — 21 turni persi in produzione perche' la regex rifiutava
# l'italiano vero. Cosa gli serva non ci interessa: si ripesca il filone.
_RIPESCA = re.compile(r"^(?-i:RECALL):\s*(.*)$", re.IGNORECASE)
_PIANO_ESPLICITO = re.compile(
    r"\b(?:crea(?:re)?|scriv(?:i|ere)|produc(?:i|e|ere))\b.{0,80}\bpiano\b",
    re.IGNORECASE | re.DOTALL,
)
# Il terzo marcatore, accanto a PASSO A e RIASSUNTO: C dice che il contesto
# che ha davanti non e' quello giusto.
# ⚠️ NON e' una fase in piu': e' un'opzione dentro la chiamata che C fa
# comunque. Costa zero nei turni normali, si paga solo quando viene usata.
_ALTRO_DISCORSO = re.compile(r"^(?-i:OTHER\s+THREAD):\s*(.+)$", re.IGNORECASE)
# ponytail: riconoscimento IT/EN; le altre lingue restano al modello.
# M4: «scrivimi uno script» + fence di codice senza PASSO A → forza dedalo.
_CHIEDE_CODICE = re.compile(
    r"\b(?:scriv\w*|write|create|implement)\b.{0,60}\b(?:script|codice|programma|code|program)\b"
    r"|\b(?:script|codice|programma)\b.{0,40}\b(?:python|bash|shell)\b",
    re.IGNORECASE | re.DOTALL,
)
# Black box 05/10, two external C++ tasks: after red tests the request is
# «Fix the code in x.cpp…» and the orientation raised its hand (RISPONDI:
# «I must inspect the files…»): D wrote the code in chat and the files stayed unchanged.
# Non basta «file»: le domande e i file non sorgenti restano a D.
_DOMANDA_INIZIO = re.compile(r"^\s*(?:come|cosa|perche|perché|how|what|why)\b", re.IGNORECASE)
_MODIFICA_CODICE = re.compile(
    r"\b(?:fix|change|update|edit|correct|modify|rewrite|"
    r"corregg\w*|modifica\w*|sistema\w*|cambia\w*|aggiorna\w*|riscrivi\w*)\b"
    r".{0,80}(?:"
    r"\b(?:code|codice|implementation|source|c\+\+)\b"
    r"|\b[\w.-]+\.(?:py|c|cc|cpp|cxx|h|hh|hpp|hxx|go|rs|js|jsx|ts|tsx|java|"
    r"kt|kts|cs|rb|php|swift|m|mm|scala|sh|bash|zsh|fish|ps1|sql|html|css|scss|"
    r"sass|vue|svelte)\b)",
    re.IGNORECASE | re.DOTALL,
)
_FENCE_CODICE = re.compile(r"```")
# Solo chi chiede di SCRIVERE codice: «cosa fa questo codice python?» e' una
# domanda, e con la mano alzata resta a D (review cloud 01/10, insieme).
_SCRIVE_CODICE = re.compile(
    r"\b(?:scriv\w*|write|create|implement)\b.{0,60}\b(?:script|codice|programma|code|program)\b", re.IGNORECASE | re.DOTALL,
)


# A forbidden verb is not a request: "do not run commands, edit files, ..." or "non modificare il codice,
# spiegamelo" must not go to Dedalo. "not/mai/..." cover the whole list that follows ("do not run, edit,
# delegate"); "without/senza" opens a clause that ends at the comma ("Without running commands, edit
# util.py" does ask for an edit).
_NEGATION_BEFORE = re.compile(
    r"(?:(?:\b(?:not|never|no|non|mai|avoid|evita\w*)|n['’]t)\b[\w\s,]{0,30}"
    r"|\b(?:senza|without)\b[\w\s]{0,30})$",
    re.IGNORECASE,
)


def _chiede_modifica_codice(richiesta: str) -> bool:
    from kairos.core.ingresso import testo_per_intercettazione

    # Like the other intercepts: the head of the message decides, not source code pasted below it
    # (an "update ... .py" inside pasted code must not send a reading request to Dedalo).
    testo = testo_per_intercettazione(richiesta)
    # domanda = comincia con come/cosa/how... o FINISCE con «?»: un «?» in mezzo
    # (un compilatore: «did you mean 'x'?») non fa della richiesta una domanda
    righe = [r for r in testo.splitlines() if r.strip()]
    domanda = bool(righe) and (
        _DOMANDA_INIZIO.search(righe[0]) is not None or righe[-1].rstrip().endswith("?"))
    if domanda:
        return False
    # Restart from the next verb: "Non modificare a.py; correggi il codice di b.py" has two verbs in ONE match.
    inizio = 0
    while (m := _MODIFICA_CODICE.search(testo, inizio)) is not None:
        if _NEGATION_BEFORE.search(testo[max(0, m.start() - 40):m.start()]) is None:
            return True
        inizio = m.start() + 1
    return False

# Quante volte C puo' far cambiare il contesto in UN turno. Uno: se un modello
# confuso potesse ribaltare all'infinito, ciclerebbe. Al secondo tentativo si
# prosegue col contesto che c'e' e lo si annota nel registro.
MAX_RIBALTAMENTI = 1

# I daimon eseguono (e possono passare la palla); D riferisce all'utente.
# Stessi verdetti in ingresso, istruzioni diverse → voci diverse (misurato).
_REGOLE_FASE_C = gusci.REGOLE_REGISTRO
_REGOLE_VOCE = (
    "Never name internal collaborators, work phases or logs: the user\n"
    "only sees you. If something was left incomplete, say so frankly."
)
_ISTRUZIONE_DAIMON = "Carry out what is asked above, tersely."
# Scatola nera 04/10: il turno precedente nella storia
# (`Solution solution();`) pesava piu' dell'errore `'solve' is not a member` (3 riprove su 3
# sbagliate; tolta la storia, 3 su 3 giuste). Accanto alla richiesta funziona (3 su 3); fra le
# istruzioni di Dedalo no, e con una seconda frase accodata nemmeno (3 su 3 sbagliate): una sola.
_REGOLA_LOG_DEDALO = (
    "If the log above contradicts what was said in earlier turns (names, signatures, values), "
    "the log wins: earlier turns may be wrong."
)
_REGOLA_LOG_DEDALO_R13 = (
    "Treat errors and output differences as evidence, not as the whole specification. "
    "Investigate the root cause against the full contract in the original request "
    "and the existing code; do not hardcode the observed output or infer a general "
    "rule from a single case. Make the smallest correction that fixes the cause "
    "and verify it with the available checks."
)
_ISTRUZIONE_RIASSUNTO = (
    "Above is the log of the work just done on the request. "
    "Summarise it in one or two terse sentences, keeping the concrete data "
    "(numbers, amounts, names, outcomes). Answer only with the summary, no labels."
)
_ISTRUZIONE_VERIFICA_DEDALO = (
    "You are the Demiurge, checking after ONE complete Dedalo cycle.\n"
    "Judge only on the facts in the SIGNAL block: files written («files changed»), command, exit "
    "code, last lines of the output, tests if they exist. In SIGNAL writing "
    "hypotheses, probably, maybe or unobserved deductions is forbidden.\n"
    "When requesting a correction, quote the relevant evidence in DEDALO_TASK "
    "and ask Dedalo to investigate the root cause against the full contract in the "
    "original request and the existing code. A single failure is not the whole "
    "specification: do not prescribe a patch to its observed output.\n"
    "If the request says the real tests are not available in the workspace or the "
    "project, or are not a source of truth, do not ask Dedalo to run local tests "
    "just because the signal says «written work: NEVER RUN», nor to look for them or rebuild "
    "them: assess the diff.\n"
    "Real tests that are unavailable are one thing, Dedalo's own check is another: when the "
    "signal says «written work: NEVER RUN», the build alone proves nothing about the "
    "behaviour, so answer NOT DONE and let DEDALO_TASK ask Dedalo to write its own small "
    "check from the examples and rules in the request, run it, and fix the code until it "
    "passes. Close as written/not verified only when the signal shows the program is NOT "
    "VERIFIABLE on this machine.\n"
    "Answer only with these lines:\n"
    "OUTCOME: DONE or NOT DONE\n"
    "SIGNAL: mechanical facts, no hypotheses\n"
    "HYPOTHESIS: possible cause, or cause unknown\n"
    "DEDALO_TASK: if NOT DONE, write the whole task of the next Dedalo: the "
    "original request in the material, what must be redone and why, only on the "
    "part that failed. If the cause is unknown, ask for a targeted check."
)
_ESITI_VERDETTO = ("FATTO", "NON FATTO")
_RICHIAMO_CITAZIONI = (
    "FACT: your DONE was not accepted: {gap}.\n"
    "Answer again. If recorded results and delivered diff lines already address these requirements, "
    "keep OUTCOME: DONE and add the missing lines, each a single-line JSON object keyed by the "
    "requirement number: REQUIREMENT_RESULTS maps every requirement number to the result_ref "
    "integers that address it, REQUIREMENT_DIFF maps every S number to the D numbers that implement "
    "it. Shape only, with other numbers:\n"
    "<example>\nREQUIREMENT_RESULTS: {{\"1\": [12], \"2\": [12, 15]}}\n"
    "REQUIREMENT_DIFF: {{\"S1\": [\"D3\"], \"S2\": [\"D7\", \"D8\"]}}\n</example>\n"
    "If nothing recorded or delivered addresses one of them, answer OUTCOME: NOT DONE "
    "with the DEDALO_TASK that produces it."
)
_RICHIAMO_FORMATO_VERDETTO = (
    "Your answer must start with the line `OUTCOME: DONE` or `OUTCOME: NOT DONE`, "
    "followed by SIGNAL, HYPOTHESIS and DEDALO_TASK."
)
_DECISION_FORMAT_REMINDER = (
    "Write one decision line: OUTCOME: DONE, OUTCOME: NOT DONE, or HANDOFF <name>: <task>."
)


_ISTRUZIONE_FILONE_INCERTO = (
    "The thread of this request is uncertain. The known threads are: {filoni}.\n"
    "Before anything else, open your answer with ONE of these lines:\n"
    "THREAD: <existing name>\n"
    "NEW THREAD: <short-name-with-hyphens, in the language of the conversation>\n"
    "ASK: <question, in the language of the user's request>\n"
    "Use THREAD only if the current request really belongs to that thread; if "
    "it is about a different subject, use NEW THREAD.\n"
    "Use ASK only if the message is not enough to choose. After THREAD or "
    "NEW THREAD, carry on normally with the request."
)
_RITORNO_FINALE = "\x00ritorno-finale-del-ciclo"
_STORIA_TAGLIATA = "[older turns not visible]\n"
_MARGINE_STIMA_TOKEN = 128
# What a turn with tools cannot do without: the shortest answer the HTTP guard falls back to
# (512 tokens) and the schemas and engine notes of its calls.
_RISERVA_STRETTA_TOKEN = 1280
_DOMANDA_NOME = re.compile(r"^(?:come\s+mi\s+chiamo|what['’]s\s+my\s+name|what\s+is\s+my\s+name)\s*[?!.]*$", re.IGNORECASE)
_NOME_RICORDATO = re.compile(
    r"(?m)^\s*-\s*(?:mi\s+chiamo|my\s+name\s+is)\s+([^\n,.;!?]+)", re.IGNORECASE,
)


def _assicura_identita_ricordata(
    richiesta: str, contesto: str, risposta: str,
) -> str:
    """Render the explicit memory in the request language without translating names."""
    if not _DOMANDA_NOME.fullmatch(richiesta.strip()):
        return risposta
    nome = _NOME_RICORDATO.search(contesto)
    if not nome:
        return risposta
    guardia_uscita.scatto("router.identita_ricordata_risposta")
    from kairos.core.messaggi import __ as msg

    # Language detection returns English names; message catalogs use locale codes.
    lingua = {"English": "en", "Italian": "it"}.get(_lingua_richiesta(richiesta), "en")
    return msg("router.identita_ricordata", lingua, name=nome.group(1).strip())


def _peso_json(testo: str) -> int:
    """UTF-8 bytes of the text inside the JSON body, as the HTTP guard counts them."""
    return len(json.dumps(testo, ensure_ascii=False).encode("utf-8")) - 2


# Bytes each history shell adds as a message of its own (label and JSON fields, rounded up).
_PESO_GUSCIO = 128


def _limita_storia(storia: str | None, spazio: int, pagina: int = 0) -> str | None:
    """Keep the tail of the history within `spazio` bytes, dropping whole pages of old exchanges.

    Pages are counted from the first exchange and close when they reach `pagina` bytes, so
    their borders depend only on turns that never change. Between two cuts the history grows
    only at the end and the cached prefix stays valid (R10); with `pagina` 0 every exchange
    is a page. An exchange is never split, or half a separator would stay in the text.
    """
    from kairos.core.llm import SEPARATORE_GUSCI

    if storia is None:
        return storia
    pezzi = storia.split(SEPARATORE_GUSCI)
    pesi = [_peso_json(p) + _PESO_GUSCIO for p in pezzi]
    resto = sum(pesi)
    if resto <= spazio:
        return storia
    spazio = max(0, spazio - _peso_json(_STORIA_TAGLIATA))
    inizio, aperta = 0, 0
    for i, peso in enumerate(pesi[:-1], 1):
        aperta += peso
        if aperta >= pagina:
            resto, inizio, aperta = resto - aperta, i, 0
            if resto <= spazio:
                return _STORIA_TAGLIATA + SEPARATORE_GUSCI.join(pezzi[inizio:])
    # The open page alone is too large: its older exchanges leave one by one.
    while inizio < len(pezzi) - 1:
        resto, inizio = resto - pesi[inizio], inizio + 1
        if resto <= spazio:
            return _STORIA_TAGLIATA + SEPARATORE_GUSCI.join(pezzi[inizio:])
    # Not even the last exchange fits: keep its tail, the request may refer to it.
    spazio -= _PESO_GUSCIO
    ultimo = pezzi[-1]
    if spazio <= 0:
        return _STORIA_TAGLIATA.strip()  # never silent: D must know there was a history
    if _peso_json(ultimo) > spazio:
        basso, alto = 0, len(ultimo)
        while basso < alto:
            medio = (basso + alto + 1) // 2
            basso, alto = (medio, alto) if _peso_json(ultimo[-medio:]) <= spazio else (basso, medio - 1)
        ultimo = ultimo[-basso:] if basso else ""
    return _STORIA_TAGLIATA + ultimo


def misure_tetto(tetto_token: int | None, riserva_token: int | None) -> tuple[int, int, float, bool]:
    """Ceiling, reserve, bytes per token the history is cut with, and whether the caller declared the reserve."""
    from kairos import config

    # Bytes per token of the HTTP guard, which on the cloud profile counts a measured window in bytes.
    byte_per_token = (1.0 if tetto_token is not None and config.PROFILO != "locale"
                      else config.CARATTERI_PER_TOKEN)
    tetto = config.ROUTER_TETTO_TOKEN if tetto_token is None else tetto_token
    riserva = config.ROUTER_RISERVA_TOKEN if riserva_token is None else riserva_token
    # A reserve meant for a large window must not take the whole of a small one.
    return tetto, min(riserva, tetto // 2), byte_per_token, riserva_token is not None


def storia_nel_tetto(storia: str, fisso: str, istruzione: str, misure: tuple[int, int, float, bool],
                     stabile: int, richiesta: str) -> str:
    """The history shells that fit beside the fixed material and the task.

    `stabile` is the weight of the material that is the same in every turn.
    """
    from kairos import config
    from kairos.core.llm import SEPARATORE_GUSCI

    tetto_token, riserva_token, byte_per_token, riserva_dichiarata = misure
    capienza = max(0, int((tetto_token - riserva_token - _MARGINE_STIMA_TOKEN) * byte_per_token))
    # The history's share must not depend on this turn's request, or a long one followed by
    # a short one moves the cut back. It leaves free what never changes and, for the request,
    # as much as the largest exchange so far: the next turn's history already contains it.
    scambi = [_peso_json(parte) for parte in storia.split(SEPARATORE_GUSCI)]
    per_il_turno = min(capienza // 2, max(capienza // 4, max(scambi)))
    # The last exchange may be larger than the share: it stays whole when the window holds it.
    condivisa = capienza - stabile - per_il_turno
    if not riserva_dichiarata:
        # Under a wide HTTP margin the limit below binds at ordinary sizes, and the share
        # would follow this turn's request. Keep room here for one as large as the largest
        # exchange, twice: in the material and in the worker's task.
        stretta = config.margine_contesto(tetto_token) + _RISERVA_STRETTA_TOKEN
        massimo = int((tetto_token - stretta - _MARGINE_STIMA_TOKEN) * byte_per_token)
        condivisa = min(condivisa, massimo - stabile - _peso_json(istruzione) - 2 * max(scambi))
    quota = max(capienza // 4, condivisa,
                scambi[-1] + _PESO_GUSCIO + _peso_json(_STORIA_TAGLIATA))
    # A longer request may eat into the default reserve, down to what the turn really needs:
    # the margin of the HTTP guard, the shortest answer, the request once more in the
    # worker's task. A reserve declared by the caller is already that need.
    libero = capienza
    if not riserva_dichiarata:
        libero = massimo - _peso_json(ingresso.riduci(richiesta))
    libero -= _peso_json(fisso) + _peso_json(istruzione)
    spazio = max(0, min(quota, libero))
    # Half of the smallest share leaves together: a page as large as the share would
    # empty it. Like the share, it does not depend on this turn's request; when that
    # leaves less than two pages, exchanges leave one by one and all that fit stay.
    pagina = max(capienza // 4, capienza // 2 - stabile) // 2
    return _limita_storia(storia, spazio, pagina if spazio >= 2 * pagina else 0)


def _compito(*pezzi: str) -> str:
    """Il COMPITO DI ADESSO: prompt di chi agisce e istruzione, in fondo a tutto.

    Schema dell'admin del 30/09: il materiale
    (A, B, B1, i risultati C) cresce solo in coda e resta in cache; il prompt di
    chi agisce esiste solo nella sua chiamata, come ultima cosa letta.
    """
    return "\n\n".join(p.strip() for p in pezzi if p and p.strip())


@dataclass(frozen=True)
class _VerdettoDedalo:
    esito: str
    segnale: str
    ipotesi: str
    compito: str


@dataclass(frozen=True)
class _PromptDedalo:
    esito: str
    prompt: str
    strumenti: tuple[str, ...]


@dataclass(frozen=True)
class _StradaDedalo:
    chiave: str
    testo: str
    probabilita: float


# 08/10 (l'admin): il prompt di Dedalo lo scrive il Demiurgo, sintetico e preciso,
# con le sole regole che riguardano il compito. Il tetto di token sulla
# chiamata impedisce i trattati (34.068 caratteri con l'esercizio risolto).
# 08/10, replays of one task at temperature 0: with the prompt in Italian the Demiurge
# summarised the exercise and imposed a strategy; in English, with the library
# in English, it picks the task's rules and does not summarise (v8 vs v9).
# 08/10 (l'admin): il Demiurgo in due passi. Banco del solo Demiurgo (7 richieste, qwen3.6,
# temperatura 0): con la richiesta davanti il
# prompt di Dedalo ripeteva il compito in ogni formulazione provata (2/7 validi); scritto
# dalla sola analisi del lavoro e' generico e pulito. Passo 1: analisi della richiesta
# intera. Passo 2: il prompt di Dedalo dall'analisi, la biblioteca e gli strumenti.
_ANALISI_DEMIURGO = (
    "You are the Demiurge. Dedalo will carry out the request below, not you. Read it and "
    "describe the work for whoever writes Dedalo's instructions. Use generic words only: "
    "say \"the files given in the request\", \"the attached folder\", \"the class to "
    "implement\" instead of their names, because Dedalo reads the names in the request "
    "itself. Do not diagnose: when the request carries errors or failing tests, say only "
    "that it does, never what causes them or how to fix them; Dedalo reads the errors "
    "himself. Answer only these three lines:\n"
    "KIND: the kind of work and the language, in a few words.\n"
    "CONTEXT: generic facts about the setting, or none.\n"
    "USER: what in the request is addressed to the user (questions to ask, confirmations, "
    "explanations), or none.\n"
    "BRIEF: precise if the request already says which files to change, what to do and "
    "the constraints (like a developer's ticket or an exercise with its files); vague "
    "otherwise.\n"
    "If the request asks to check a choice with the user BEFORE the work, because the "
    "result depends on it, add one last line with the question, in the language of the "
    "request: the user answers it before Dedalo starts. Missing details are not a reason "
    "to ask: Dedalo chooses reasonable defaults.\n"
    "ASK: <the question>\n"
    "<example>\n"
    "KIND: new C++ code from empty stub files\n"
    "CONTEXT: the stub files are given in the request; the project already exists in the sandbox\n"
    "USER: none\n"
    "BRIEF: precise\n"
    "</example>\n"
    "<example>\n"
    "KIND: fix of an existing C++ project after failing tests\n"
    "CONTEXT: the compiler and test errors are given in the request; the project already "
    "exists in the sandbox\n"
    "USER: none\n"
    "BRIEF: precise\n"
    "</example>\n"
    "<example>\n"
    "KIND: CSV from an attached folder of documents\n"
    "CONTEXT: the attached folder path is given in the request\n"
    "USER: ask whether to include VAT before building the CSV\n"
    "BRIEF: vague\n"
    "ASK: Should I include VAT in the monthly totals?\n"
    "</example>"
)
_CHIUSURA_ANALISI_DEMIURGO = "Now write the lines KIND, CONTEXT, USER, BRIEF for the request above."

# 08/10 sera (l'admin): se la richiesta e' gia' un brief preciso il Demiurgo si toglie di
# mezzo. Ablazione sulla GPU locale (prima chiamata di Dedalo, 3 esercizi dove il nudo azzecca
# al primo): prompt minimo 2/3 col nome giusto, prompt del Demiurgo 0/3.
_PROMPT_DEDALO_BRIEF_PRECISO = (
    "WHAT: You are Dedalo, a software developer working only for the Demiurge in your "
    "sandbox. The request you receive is your brief: follow it exactly, add nothing it "
    "does not ask for.\n"
    "LIMITS: You report only to the Demiurge; whatever in the request is addressed to the "
    "user stays with him. run_command runs one plain command at a time; it is not a shell."
)
_MAX_TOKENS_ANALISI_DEMIURGO = config.MAX_TOKENS_ANALISI_DEMIURGO

_ISTRUZIONE_DEMIURGO_PROMPT_DEDALO = (
    "You are the Demiurge. You prepare Dedalo, who will do the work; you write only his "
    "system prompt and choose his tools.\n\n"
    "Dedalo receives exactly two messages: first the system prompt you write now, then the "
    "request, word for word. So his prompt holds only how to work; the task itself is "
    "already in the request he reads right after. Below you have the description of the "
    "work (KIND, CONTEXT, USER).\n\n"
    "Write it in this exact shape, in English when the work is code:\n"
    "PROMPT:\n"
    "WHAT: one line - who Dedalo is and the kind of work.\n"
    "HOW: 2-6 short lines - the library rules for this kind of work, in your words.\n"
    "LIMITS: 1-4 short lines - the boundaries of his work.\n"
    "TOOLS: the tool names from the catalog that this work needs.\n\n"
    "Always in LIMITS: Dedalo works only for you and reports only to you; the USER part "
    "stays with the Demiurge (write it this way: in his prompt \"you\" is Dedalo). Always in HOW when he writes code: he tests it before delivering, and "
    "he gets run_command."
)

# Un esempio su un lavoro diverso da quelli veri (skill prompt, regola 4).
_ESEMPIO_DEMIURGO_PROMPT_DEDALO = """<example>
<work_for_dedalo>
KIND: bug fix in an existing Python project
CONTEXT: the project already exists in the sandbox
USER: explain what was wrong
</work_for_dedalo>
PROMPT:
WHAT: You are Dedalo, a software developer working for the Demiurge in your sandbox; this is a bug fix in an existing Python project.
HOW: Read the files involved before changing them, and keep public names and signatures.
Return each changed file in full: a line with its relative path, then a ``` block.
Test before delivering: write check.py with the cases and expected values copied from the request, and run `python check.py` with run_command; if it fails, fix the code.
End with SUMMARY: one line on what you changed and how you tested it.
LIMITS: You work only for the Demiurge and report only to him; explaining the bug to the user is his job.
run_command runs one plain command at a time; it is not a shell.
TOOLS: run_command
</example>"""

_CHIUSURA_DEMIURGO_PROMPT_DEDALO = (
    "Now write Dedalo's prompt for the work above, in the shape WHAT / HOW / LIMITS, then "
    "TOOLS. The request reaches Dedalo unchanged right after your prompt."
)

_VERIFICA_DEMIURGO = (
    "You are the Demiurge. Dedalo has just worked on the request below, with the prompt you "
    "gave him. Judge his work only on the real signals (commands run, exit codes, test "
    "output), not on what he says. Answer only:\n"
    "OUTCOME: DONE\n"
    "or\n"
    "OUTCOME: NOT DONE\n"
    "REASON: one line on what failed, from the signals."
)
# 08/10 (l'admin): quando una correzione ha portato Dedalo da «non fatto» a «fatto», il
# Demiurgo dice se vale per ogni lavoro di quel tipo; se si', entra nella biblioteca.
_IMPARA_DEMIURGO = (
    "You are the Demiurge. A first Dedalo failed; you gave a second Dedalo a corrected "
    "prompt, and it worked. Decide whether the correction is a general rule for every "
    "work of this kind, or only fits this request. Answer only one of:\n"
    "RULE: one short line in English, written for Dedalo, with no names, files, "
    "numbers or details of this request\n"
    "WHEN: the kind of work it applies to, in a few generic words\n"
    "or\n"
    "NONE"
)
_CHIUSURA_IMPARA_DEMIURGO = "Now answer RULE and WHEN, or NONE."
_MAX_TOKENS_IMPARA_DEMIURGO = config.MAX_TOKENS_IMPARA_DEMIURGO

_CHIUSURA_DEMIURGO_VERIFICA = (
    "Now give OUTCOME, and REASON if NOT DONE. Do not carry out the request yourself."
)


_CAMPI_VERDETTO = (
    "ESITO",
    "SEGNALE",
    "IPOTESI",
    "COMPITO_DEDALO",
    "PROMPT",
    "STRUMENTI",
    "MOTIVO",
    "REGOLA",
    "QUANDO",
    # Citation lines end the field before them: a DEDALO_TASK is never read with them.
    "REQUIREMENT_RESULTS",
    "REQUIREMENT_DIFF",
    "CONSEGNA",
)

_ALIAS_CAMPI_VERDETTO = {
    "ESITO": "OUTCOME", "SEGNALE": "SIGNAL", "IPOTESI": "HYPOTHESIS",
    "COMPITO_DEDALO": "DEDALO_TASK", "MOTIVO": "REASON", "REGOLA": "RULE",
    "QUANDO": "WHEN", "STRUMENTI": "TOOLS", "CONSEGNA": "DELIVERY",
}


def _campo_verdetto(testo: str, campo: str) -> str:
    campo = campo.upper()
    nomi = re.escape(_ALIAS_CAMPI_VERDETTO.get(campo, campo))
    stop = "|".join(
        re.escape(_ALIAS_CAMPI_VERDETTO.get(nome, nome))
        for nome in _CAMPI_VERDETTO if nome != campo
    )
    pattern = re.compile(
        rf"^{nomi}:\s*(.*?)(?=^(?:{stop}):\s*|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    trovato = pattern.search(testo or "")
    return trovato.group(1).strip() if trovato else ""


_ESITO_NUDO = re.compile(
    r"\A\s*[*_]{0,2}\s*(NOT DONE|DONE)\s*[*_]{0,2}\s*[.:!]?\s*[*_]{0,2}\s*\Z", re.IGNORECASE,
)


def _etichetta_esito(testo: str) -> str:
    """A first non-empty line that is only DONE or NOT DONE is the OUTCOME line.

    Recorded verdicts (4 of 10 in one race) opened with a bare ``NOT DONE`` and lost
    a correct DEDALO_TASK; the label is added here, the rest of the reply is untouched.
    """
    righe = (testo or "").splitlines()
    for i, riga in enumerate(righe):
        if not riga.strip():
            continue
        nudo = _ESITO_NUDO.match(riga)
        if nudo is None:
            return testo
        righe[i] = "OUTCOME: " + nudo.group(1).upper()
        return "\n".join(righe)
    return testo


# After a dash only a closed statement that the work is over counts as the marker's tail; any other
# text ("None - but add a guard in src/p.py") may be a real task and is kept whole.
_NESSUN_COMPITO = re.compile(
    r"[\W_]*(?:none|nothing|n/a)(?:\s+(?:required|needed|to do)|\s*\([^)]*\))?"
    r"(?:(?:\s+-+|\s*[\u2013\u2014])\s*"
    # A word that limits the statement ("all cases except empty are covered") names a missing case.
    r"(?!.*\b(?:but|except|excluding|besides|without|not|never|almost|\w+ly)\b)(?:"
    r"(?:(?:all|every\w*|both|it|the)(?: \w+){0,3} (?:is|are) )?(?:already )?"
    r"(?:done|met|complete|completed|satisfied|covered|verified)"
    r"|(?:all|both) \w+ (?:pass|passed)"
    r"|no(?:thing)?(?: \w+){0,2} (?:required|needed|to do)))?[\W_]*",
    re.IGNORECASE,
)
_COMPITO_ASSENTE = "Recheck the requested cases against the current diff."


def _leggi_verdetto_dedalo(testo: str) -> _VerdettoDedalo:
    from kairos.extensions.observability.dedalo_esecuzioni import correggi_fatti_modifiche

    from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import verdict_match

    testo = correggi_fatti_modifiche(testo)
    match = verdict_match(testo)
    testo = _etichetta_esito(testo)
    match = match or verdict_match(testo)
    esito = _normalizza_esito(match[1]) if match else ""
    # Normalize decorated field labels while preserving their multiline bodies.
    fields = "|".join(re.escape(v) for v in _ALIAS_CAMPI_VERDETTO.values())
    testo = re.sub(rf"(?m)^[ \t]*\*\*({fields})(?:\*\*)?:(.*)$",
                   lambda m: m[1] + ":" + m[2].removeprefix("**").removesuffix("**"), testo)
    compito = _campo_verdetto(testo, "COMPITO_DEDALO")
    # "None.", "Nothing to do.", "None - all checks pass." mean no task: the worker never reads them.
    # A marker on a verdict that is not DONE keeps the Dedalo round alive with the engine's fallback.
    if _NESSUN_COMPITO.fullmatch(compito):
        compito = _COMPITO_ASSENTE if esito != "FATTO" else ""
    ipotesi = _campo_verdetto(testo, "IPOTESI")
    return _VerdettoDedalo(
        esito=esito,
        segnale=_campo_verdetto(testo, "SEGNALE"),
        ipotesi=("" if _NESSUN_COMPITO.fullmatch(ipotesi) else ipotesi) or _campo_verdetto(testo, "MOTIVO"),
        compito=compito,
    )


def _verdict_for_material(raw: str, outcome: str) -> str:
    """The judgment as the worker reads it in C: the outcome the engine acts on, never the raw text.

    The reason and the correction are in the worker's instruction: here the reason is not repeated,
    and an empty field leaves no line. The whole judgment stays in the record.
    """
    if outcome not in _ESITI_VERDETTO:
        return raw.strip()
    read = _leggi_verdetto_dedalo(raw)
    reason, signal, task = (" ".join(t.split()) for t in (read.ipotesi, read.segnale, read.compito))
    rows = ["OUTCOME: " + ("DONE" if outcome == "FATTO" else "NOT DONE")]
    if signal not in ("", reason) and not _NESSUN_COMPITO.fullmatch(signal):
        rows.append("SIGNAL: " + read.segnale)
    if task not in ("", _COMPITO_ASSENTE) and not (reason and reason in task):
        rows.append("DEDALO_TASK: " + read.compito)
    return "\n".join(rows)


def _merge_citation_recall(previous: str, reply: str) -> str:
    """Overlay recalled fields; only citation-only replies may inherit DONE."""
    reply = _etichetta_esito(reply or '')
    verdict = _leggi_verdetto_dedalo(reply).esito
    citations_only = bool(reply.strip()) and all(
        re.fullmatch(r'REQUIREMENT_(?:RESULTS|DIFF):\s*\{.*\}\s*', line)
        for line in reply.splitlines() if line.strip())
    if (verdict == 'NON FATTO' or not previous
            or not (verdict or citations_only)):
        return reply
    fields = re.compile(r'(?m)^[A-Z_]+:')
    supplied = set(fields.findall(reply))
    inherited = [part.rstrip() for part in re.split(r'(?m)(?=^[A-Z_]+:)', previous)
                 if part.strip() and not ((field := fields.match(part)) and field[0] in supplied)]
    return '\n'.join([*inherited, reply])


def _normalizza_esito(valore: str) -> str:
    """Riporta i valori inglesi del verdetto al contratto italiano interno."""
    valore = valore.upper()
    return {"DONE": "FATTO", "NOT DONE": "NON FATTO"}.get(valore, "")


_MOTIVO_VERDETTO_MANCANTE = (
    "[engine] verdict missing: no valid OUTCOME line."
)


def _esito_verifica_demiurgo(risposta: str) -> tuple[str, str]:
    """Esito della verifica dopo Dedalo: OUTCOME illeggibile = NON FATTO.

    DONE/NOT DONE restano FATTO/NON FATTO col REASON del modello. Se manca una
    riga OUTCOME valida (vuoto, testo senza marcatore, valore storpiato), il
    motore chiude NON FATTO e scrive il MOTIVO: altrimenti ``""`` diventava FATTO.
    """
    risposta = _etichetta_esito(risposta)
    esito = _normalizza_esito(_campo_verdetto(risposta, "ESITO"))
    if not esito:
        guardia_uscita.scatto("router.verdetto_demiurgo_illeggibile")
        return "NON FATTO", _MOTIVO_VERDETTO_MANCANTE
    from kairos.extensions.observability.dedalo_esecuzioni import correggi_fatti_modifiche

    motivo = correggi_fatti_modifiche(_campo_verdetto(risposta, "MOTIVO"))
    return ("NON FATTO" if esito.startswith("NON") else "FATTO", motivo)


def _strumenti_manifest(nome: str) -> set[str]:
    import importlib
    import os

    from kairos.core import registries

    try:
        spec = registries.get_daimon(nome)
    except KeyError:
        if nome == "dedalo" and os.environ.get("PYTEST_CURRENT_TEST") is None:
            try:
                importlib.import_module("kairos.extensions.daimones.core.dedalo.dedalo")
                spec = registries.get_daimon(nome)
            except Exception:
                return set()
        else:
            return set()
    nomi = set(spec.tools)
    nomi.update(c.name for c in spec.capabilities)
    if spec.build_tools is not None:
        try:
            from kairos.core.schemas import Task, UserContext

            ctx = UserContext(user_id="catalogo", memory_scope="catalogo")
            task = Task(
                id="catalogo", scope="catalogo", persona=nome, intent="catalogo",
                text="", attachments=[], meta={}, created_at="",
            )
            nomi.update(t.__name__ for t in spec.build_tools(task, ctx))
        except Exception:
            logger.debug("catalogo strumenti %s non costruibile", nome, exc_info=True)
    return nomi


def _catalogo_strumenti(nome: str) -> str:
    from kairos.core import registries

    try:
        spec = registries.get_daimon(nome)
    except KeyError:
        return "(no manifest)"
    righe = []
    capacita = {c.name: c for c in spec.capabilities}
    # 08/10: «stato_progetto: stato_progetto» non aiuta a scegliere; il docstring si'.
    documenti: dict[str, str] = {}
    if spec.build_tools is not None:
        try:
            from kairos.core.schemas import Task, UserContext

            ctx = UserContext(user_id="catalogo", memory_scope="catalogo")
            task = Task(
                id="catalogo", scope="catalogo", persona=nome, intent="catalogo",
                text="", attachments=[], meta={}, created_at="",
            )
            documenti = {t.__name__: (t.__doc__ or "").strip() for t in spec.build_tools(task, ctx)}
        except Exception:
            logger.debug("docstring strumenti %s non leggibili", nome, exc_info=True)
    for strumento in sorted(_strumenti_manifest(nome)):
        cap = capacita.get(strumento)
        descrizione = (
            cap.description if cap else documenti.get(strumento) or strumento
        ).strip().splitlines()[0]
        parametri = ", ".join((cap.input_schema or {}).keys()) if cap else ""
        righe.append(f"- {strumento}: {descrizione}" + (f" ({parametri})" if parametri else ""))
    return "\n".join(righe) or "(nessuno)"


def _leggi_risposta_prompt_dedalo(testo: str, daimon: str = "dedalo") -> _PromptDedalo:
    esito = _normalizza_esito(_campo_verdetto(testo, "ESITO"))
    prompt = _campo_verdetto(testo, "PROMPT")
    if not prompt:
        match = re.search(
            r"^WHAT:.*?(?=^(?:TOOLS|STRUMENTI):|\Z)",
            testo or "", re.MULTILINE | re.DOTALL,
        )
        if match:
            prompt = match.group(0).strip()
            guardia_uscita.scatto("router.prompt_senza_etichetta_letto")
    strumenti_raw = _campo_verdetto(testo, "STRUMENTI")
    ammessi = _strumenti_manifest(daimon)
    strumenti: list[str] = []
    for nome in re.split(r"[\s,]+", strumenti_raw):
        nome = nome.strip().strip(".;:")
        if not nome or nome not in ammessi:
            continue
        if nome not in strumenti:
            strumenti.append(nome)
    return _PromptDedalo(esito=esito, prompt=prompt, strumenti=tuple(strumenti))


_SEGNAPOSTO_PROMPT = re.compile(r"<[^>\n]+>")
_MAX_TOKENS_DEMIURGO_PREPARA = config.MAX_TOKENS_DEMIURGO_PREPARA
# 08/10 sera (484 volte i token del nudo): Dedalo scriveva bozze su bozze
# nella stessa risposta fino agli 8.000 token, due volte. Un file d'esercizio sta di
# solito sotto i 1.500; una risposta lunga e legittima prosegue (R14), una che gira
# in tondo si ferma alla meta' del costo.
# 09/10: rimandate sulla GPU locale le 25 risposte tagliate della gara, calcolo numerico chiude
# due file C++ interi in 4.421 token: 4.000 tagliava una risposta legittima. Chi gira in
# tondo passa anche gli 8.000.
# 18/11, E6: con un modello cloud che ragiona prima di rispondere, 6000 token tagliavano le risposte a metà
# (finish_reason=length, risposte vuote, Ciclope «gira a vuoto»). Dal profilo (KAIROS_PROFILO) o da
# KAIROS_MAX_TOKENS_DEDALO; 24/11: e' anche il tetto anti-loop di Dedalo fresco, Hodegos puo' alzarlo per modello.
_MAX_TOKENS_DEDALO_FRESCO = config.MAX_TOKENS_DEDALO


# Nomi che il compilatore o il test dicono mancanti: «'cipher' is not a member of …»,
# «undefined: ErrStop», «symbol: method foo», «has no attribute 'x'», «ReferenceError: x is not defined». Niente forma generica «x is not defined»: le istruzioni
# in prosa la contengono («the behavior is not defined») e spegnevano la guardia sulle firme.
_NOME_MANCANTE = re.compile(
    r"'(\w+)' (?:is not a member|was not declared|does not name a type)"
    r"|\bundefined: (\w+)"
    r"|\bsymbol:\s+(?:\w+\s+)?(\w+)"
    r"|has no attribute '(\w+)'"
    r"|name '(\w+)' is not defined"
    r"|cannot import name '(\w+)'"
    r"|cannot find (?:type|function|value|struct|macro) `(\w+)`"
    r"|\bReferenceError: (\w+) is not defined"
)


def _nomi_chiesti_dagli_errori(richiesta: str) -> set[str]:
    return {n for m in _NOME_MANCANTE.finditer(richiesta or "") for n in m.groups() if n}


def _bozza_fresca_certa(
    esito: str, *, verifica_registrata: bool = False, richiesta: str = "", scritto: str = "",
) -> bool:
    """Una bozza che compila ma butta nomi o firme gia' esistenti non e' certa.

    20/10: la bozza fresca riscriveva la struct senza il costruttore;
    l'avviso NAMES REMOVED nasceva nell'esito ma la verifica guardava solo i CHECK, e il
    giro pesante partiva dalla bozza mutilata senza vederlo mai. Respinta, si riparte
    dallo snapshot, dove ogni scrittura mostra l'avviso.

    16/11: lo stub aveva `class crypto_square::encode`, i test volevano
    `crypto_square::cipher`. L'errore dei test nominava `cipher`, la bozza lo definiva, ma
    l'avviso sulle firme la respingeva e il progetto tornava allo stub. Gli errori vincono
    sullo stub: se la bozza contiene (parola intera) un nome che gli errori danno per
    mancante, cambiare nomi o firme e' proprio la correzione chiesta.
    """
    scritto_i_nomi = {n for n in _nomi_chiesti_dagli_errori(richiesta)
                      if re.search(rf"\b{re.escape(n)}\b", scritto or "")}
    avvisi = "NAMES REMOVED" in esito or "SIGNATURE CHANGED" in esito
    return (
        verifica_registrata
        and "CHECK (" in esito
        and (not avvisi or bool(scritto_i_nomi))
        and not _uscita_di_errori(esito)
        and not re.search(
            r"(?i)\b(?:failed|failure|exit[_ ]code\s*[:=]\s*[1-9])\b", esito
        )
    )


def _dedalo_fresco_prima(
    *,
    richiesta: str,
    originale: str,
    chiama: Callable[[], str],
    scrivi: Callable[[str], object],
    verifica: Callable[[], bool],
    ripristina: Callable[[], None],
) -> bool:
    """Prova una sola riscrittura fresca prima del giro pesante.

    Il chiamante prepara il materiale completo e i callback restano responsabili
    di parser/guardie e verifica usuali. Se la verifica non è certa, il progetto
    torna allo snapshot originale e il percorso storico può ripartire.
    """
    if not (client_tools.protected() and getattr(config, "DEDALO_FRESCO_PRIMA", False)):
        return False
    if not _uscita_di_errori(richiesta):
        return False
    # 31/10: 19 test rossi su 49, la bozza riscrisse la gestione delle
    # definizioni (ne ruppe 10 che passavano) e passo' perche' `node --check` compila e
    # basta. Contro test falliti la compilazione non certifica nulla: si va al giro con
    # strumenti, che la bozza puo' provarla davvero.
    if _TEST_FALLITI.search(richiesta):
        return False
    try:
        risposta = chiama()
        if not risposta or not scrivi(risposta):
            guardia_uscita.scatto("router.fresco_prima_scrittura_fallita")
            ripristina()
            return False
        if not verifica():
            guardia_uscita.scatto("router.fresco_prima_verifica_respinta")
            ripristina()
            return False
        return True
    except annullo.TurnoAnnullato:
        ripristina()
        raise
    except Exception:
        logger.debug("dedalo fresco prima non disponibile", exc_info=True)
        guardia_uscita.scatto("router.fresco_prima_eccezione_ripristina")
        ripristina()
        return False
# Output di compilatori e test nella richiesta (secondo tentativo, errore incollato).
# Review codex 09/10: «Error 404» in una richiesta pulita non e' output di errori;
# l'output di pytest (`E   assert ...`, FAILURES) invece si'.
_USCITA_DI_ERRORI = re.compile(
    r"(?m)(\berror(?:\[E\d+\])?:|^FAIL\b|--- FAIL|Traceback \(most recent|panic:|"
    # 12/10: «FoodChainTest > cat() FAILED» e AssertionFailedError non
    # contavano: il secondo tentativo Java finiva come il primo, senza Dedalo con strumenti.
    r"undefined reference|Assertion\w*Error|\bFAILED\b|\b[1-9]\d* failed\b|^=+ FAILURES =+|^E\s{2,}\S|"
    r"\*\*\* \[[^\]]*\] Error \d+|expected .* got)",
)
# Test che hanno girato e sono falliti (non un errore di compilazione): il CHECK del motore
# (`_comando_verifica`) compila soltanto, non fa girare i test.
_TEST_FALLITI = re.compile(
    r"(?m)(^FAIL\b|--- FAIL|Assertion\w*Error|\bFAILED\b|\b[1-9]\d* failed\b|"
    r"^=+ FAILURES =+|^E\s{2,}\S|expected .* got)"
)
_TEST_NON_VERIFICABILE_LOCALE = re.compile(
    r"(?i)(?:"
    r"tests? (?:are )?not available|test suite (?:was )?not executed|"
    r"no tests? (?:ran|run|found|to run)|running 0 tests|collected 0 items|"
    r"\b0 tests?\b|:test\s+NO-SOURCE|NO TESTS RUN"
    r")"
)
# 09/10, giro automatico: nella prima stesura Dedalo scriveva anche
# il check e ci girava in tondo (52 volte lo stesso caso) fino al tetto; il check tronco
# non compilava. Rimandate 10 stesure tagliate: col «solo la soluzione» al tetto 2 su 10
# invece di 4, piu' corte in 7. Il check lo scrive al passo dopo, con gli strumenti.
_SOLO_LA_SOLUZIONE = (
    "Write the solution files, complete."
)
_PROVA_LA_STESURA = (
    "Now test the draft with run_command and fix what fails; write every changed "
    "file with execute_task if you have it, or return it in full."
)
_RIPRODUCI_IL_GUASTO = (
    "Before you change the solution: write a check with one case for EVERY distinct failing test in "
    "the error output above, not only the first one, using the same inputs, the same expected "
    "values and the same comparison (the assertion or matcher the error output shows), copied "
    "literally. Run it on the unchanged code: it must fail. If it passes, it does not "
    "reproduce the real failure: rewrite it with the inputs from the error output. If the error "
    "output comes from a test framework, write the check as a test of that same framework and run it "
    "with its runner, so the same matcher runs. Only then fix "
    "the solution, until all the cases of that check pass."
)
#: 30/11, SWE: una issue non porta un'uscita d'errore e la riproduzione non scatta (0 su 21); 6 rossi su 15
#: consegnavano codice mai eseguito. Il ciclo dopo prova i test che il progetto ha gia'.
_PROVA_I_TEST_ESISTENTI = (
    "Your change was never run. Before changing code again, run the project's own existing tests for "
    "the files you changed, with the project's runner (look next to the changed file and in its tests "
    "folder). Report the command and its last lines. Then fix what they show."
)
#: La stessa eccezione del prompt del Demiurgo: i test veri non sono nel progetto o non fanno fede.
#: Italian too: Kairos users write in Italian. "No tests" only about the project:
#: the engine markers ("no test was run", "NESSUN TEST") sit in the same request.
_TEST_VERI_NON_DISPONIBILI = re.compile(
    r"(?i)\btests?\b[^\n.]{0,80}?(?:\bnot available|\bunavailable|\bnon (?:sono |è |e' )?disponibil[ei]|"
    r"\bindisponibil[ei])\b|\bnot (?:a )?source of truth\b|\bas a source of truth\b|\bnon (?:fanno|fa) fede\b|"
    r"\bno tests? (?:in|for) (?:this |the )?(?:project|repo(?:sitory)?|codebase)\b|"
    r"\bnessun test (?:in|per) (?:quest[oa] )?(?:progetto|repo)"
)
#: 05/12 P5: "Hidden evaluation tests are unavailable" is about tests the model cannot see, not the project's:
#: cure 17 was disabled on every request that said so (0 triggers in 96 runs).
_TEST_CHE_NON_SI_VEDONO = re.compile(
    r"(?i)\b(?:hidden|evaluation|grading|private|nascost[oi]|di valutazione)\b"
)


def _test_veri_non_disponibili(testo: str) -> bool:
    """True if the request says the project tests are missing or not reliable.

    A match does not count if, in its sentence up to the end of the match, the tests are described as
    hidden, evaluation or private.
    """
    for m in _TEST_VERI_NON_DISPONIBILI.finditer(testo):
        inizio = max(testo.rfind(".", 0, m.start()), testo.rfind("\n", 0, m.start())) + 1
        if not _TEST_CHE_NON_SI_VEDONO.search(testo, inizio, m.end()):
            return True
    return False
#: 18/11: con la build rotta alle righe del test non ci sono valori attesi da copiare,
#: ci sono le chiamate. Stesso passo (controllo rosso prima della correzione), sulla build.
_RIPRODUCI_LA_BUILD = (
    "Before you change the solution: the real error is a build error at the lines of the test that "
    "call your code. Write a check that copies those calling lines literally from the error output "
    "above (the same arguments, closures and types), and build it on the unchanged code: it must fail "
    "to build with the same error. Only then fix the solution, until that check builds and runs."
)
#: 17/11: rifare codice che gia' funziona. Dedalo si scrisse un runner con stringhe attese
#: inventate (spazi sbagliati) e corresse il test invece del codice. Il riferimento e' l'uscita del codice di prima.
_PARTI_DAL_CODICE_ORIGINALE = (
    "Before you change the existing code: run it and save its current output on the inputs the request "
    "provides, in a file of your own outside the solution files. Your check compares the new output "
    "with that saved output, not with expected values you write yourself. Only then change the code, "
    "until the new output is identical to the saved one."
)
_CHIEDE_DI_RIFARE = re.compile(
    r"\b(?:refactor\w*|restructur\w*|rewrit\w*|rework\w*|riscriv\w*|rifattor\w*|ristruttur\w*)",
    re.IGNORECASE,
)
_CODICE_NELLA_RICHIESTA = re.compile(r"(?m)^```[^\n]*\n(?:[^\n]*\n){3,}?```")


def _riferimento_e_il_codice_originale(richiesta: str) -> bool:
    """La richiesta chiede di rifare/ristrutturare codice e ne porta gia' un'implementazione (blocco di codice)."""
    return bool(_CHIEDE_DI_RIFARE.search(richiesta or "") and _CODICE_NELLA_RICHIESTA.search(richiesta or ""))


_GUARDA_L_ERRORE = (
    "The errors in the request came from the real tests on the code before this attempt. "
    "Run one of the failing cases from those errors on the saved code with run_command "
    "and read what it really returns: if it still shows the reported error, the attempt's "
    "explanation was not the cause, so find the cause in what you see. Return every changed "
    "file in full."
)
_STRADA_APPROCCIO = (
    "Before any code: describe in at most 6 short lines the approach you would use."
)
_STRADA_SEGUI = "Approach:\n{approccio}"
_STRADA_TEMPERATURE = (0.2, 0.6, 1.0, 1.3, 1.6)
_PRIMA_RIGA_ESITO = re.compile(r"^\s*(?-i:OUTCOME:\s*(?:DONE|NOT DONE))\b", re.IGNORECASE)
_PROMPT_CHE_RISOLVE = re.compile(
    r"(?im)^(?:input|output|requisiti|metodi principali|vincoli|struttura dati interna|"
    r"regole di formattazione|punti):|"
    r"\b(?:hai ricevuto un progetto|hai ricevuto un esercizio|implementare la funzione|"
    r"devi implementare|come parsare|come calcolare|esegui il compito|"
    r"definisci tu l'interfaccia|usa un oggetto|usa una map|split per|per ogni riga|"
    r"implementa la logica)\b"
)
_RICHIESTA_CODICE_FILE = re.compile(
    r"\b("
    r"scrivi|scrivere|correggi|correggere|modifica|modificare|sistema|aggiungi|"
    r"implementa|implementare|fix|change|modify|write|create|update|edit|"
    r"code|codice|file|programma|script"
    r")\b|"
    r"\.(?:py|c|cc|cpp|cxx|h|hpp|go|rs|js|jsx|ts|tsx|java|rb|php|sh|md|json|yaml|yml|toml)\b",
    re.IGNORECASE,
)


def _richiesta_codice_o_file(richiesta: str) -> bool:
    return bool(_RICHIESTA_CODICE_FILE.search(richiesta or ""))


# 08/10, replays of one task: the Demiurge translated the external task into Italian,
# copied the exercise's prices and discounts and suggested a strategy (once a wrong one).
_PAROLE_ITALIANE = re.compile(
    r"\b(?:il|che|non|della|sono|una|del|nel|questo|devi|ogni|quando)\b", re.IGNORECASE,
)
# Solo numeri a se': quelli attaccati a un nome o a un'opzione (c++17, -std=c++11,
# python3) sono generici. 08/10, giro dei 225: «-std=c++17» faceva respingere i prompt.
_NUMERO_LUNGO = re.compile(r"(?<![\w+=.\-])\d{2,}(?![\w.])")
_PROMPT_CHE_RISOLVE_EN = re.compile(
    # «algorithm», «strategy» da soli no: li usa anche un prompt generico (banco 08/10, v4)
    r"\b(?:memoi[sz]|dynamic programming|recursi(?:on|ve)|greedy|backtrack)"
    # 17/10: col compito in inglese il Demiurgo scrive le intestazioni del «come» anche in inglese
    r"|(?m:^\s*(?:requirements|main methods|constraints|implementation(?: details)?|logic|steps)\s*:)",
    re.IGNORECASE,
)


# 08/10, zipper: «1. Implement `from_tree` … 7. Implement `up`» passava la guardia.
# Nomi di file e di codice presi dalla richiesta = il Demiurgo la sta riassumendo.
_NOME_DI_CODICE = re.compile(
    r"`([^`\n]{2,60})`|\b(\w+\.(?:py|js|ts|go|rs|java|cpp|cc|h|hpp|rb|php|cs))\b|"
    r"\b([a-z]+_[a-z0-9_]+|[a-z]+[A-Z][A-Za-z0-9]+)\b"
)


def _nomi_di_codice(testo: str) -> set[str]:
    nomi = set()
    for m in _NOME_DI_CODICE.finditer(testo or ""):
        trovato = next(g for g in m.groups() if g)
        if m.group(1) and " " in trovato:
            # 08/10: «`g++ -o check check.cpp example.cpp`» era un nome
            # solo e example.cpp passava; dentro gli apici contano le singole parole.
            nomi |= {p for p in trovato.split() if _NOME_DI_CODICE.fullmatch(p) or "." in p.strip("-./")}
        else:
            nomi.add(trovato)
    return nomi


# 08/10: il Demiurgo scriveva «Implement the `ExampleClass` class» e Dedalo
# lo seguiva; i test volevano space_age. I nomi del codice li danno richiesta e file.
# Solo fra apici: «JavaScript», «TypeScript» in chiaro sono parole, non nomi di codice.
_NOME_INVENTATO = re.compile(r"`([A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+)`")


def _nomi_della_richiesta(prompt: str, richiesta: str) -> set[str]:
    from kairos.extensions.daimones.core.demiurgo import biblioteca

    noti = _nomi_di_codice(" ".join(str(v["testo"]) for v in biblioteca.voci_attive()))
    return (_nomi_di_codice(prompt) & _nomi_di_codice(richiesta)) - noti


def _prompt_dedalo_invalido(prompt: str, richiesta: str = "") -> str:
    if not prompt.strip():
        return "the prompt is missing after the PROMPT: line"
    if re.search(r"(?im)^\s*WHAT:", prompt) and (
        not re.search(r"(?im)^\s*HOW:", prompt)
        or not re.search(r"(?im)^\s*LIMITS:", prompt)
    ):
        return "your prompt stopped before HOW:/LIMITS:: write all three sections"
    if len(prompt) > 2500:
        return f"your prompt was {len(prompt)} characters long: keep it short, only what concerns the task"
    if prompt.strip().casefold() == "testo del prompt" or _SEGNAPOSTO_PROMPT.search(prompt):
        # 08/10, cpp: erano `<unsigned int>`, `<std::string>` ricopiati dalla richiesta.
        return "your prompt contained text between < >: no placeholders and no code from the request"
    if _PROMPT_CHE_RISOLVE.search(prompt) or _PROMPT_CHE_RISOLVE_EN.search(prompt):
        return "your prompt described the implementation: do not solve the task"
    from kairos.extensions.daimones.core.demiurgo import biblioteca

    noti = " ".join(str(v["testo"]) for v in biblioteca.voci_attive()) + " " + (richiesta or "")
    inventati = sorted({n for n in _NOME_INVENTATO.findall(prompt) if n not in noti})
    if inventati:
        return (f"your prompt chose code names ({', '.join(inventati[:4])}): the names come from "
                "the request and the files, do not write them")
    nomi = _nomi_della_richiesta(prompt, richiesta)
    if nomi:
        return (f"your prompt repeated names from the request ({', '.join(sorted(nomi)[:6])}): "
                "do not summarize it and do not say what to implement, Dedalo receives it in full")
    numeri = set(_NUMERO_LUNGO.findall(prompt)) & set(_NUMERO_LUNGO.findall(richiesta))
    if numeri:
        return (f"your prompt repeated numbers from the request ({', '.join(sorted(numeri))}): "
                "do not summarize it, Dedalo receives it in full")
    if _richiesta_codice_o_file(richiesta) and len(_PAROLE_ITALIANE.findall(prompt)) >= 5:
        return "the work is code: write Dedalo's prompt entirely in English"
    return ""


def _contratto_consegna_file_in_testo(*, approccio_separato: bool = False) -> str:
    from kairos.extensions.daimones.core.demiurgo import biblioteca

    for voce in biblioteca.voci_attive():
        if voce.get("chiave") == "consegna-file-in-testo":
            contratto = str(voce["testo"]).strip()
            break
    else:
        contratto = (
            "First explain briefly what needs to change and why. Then return each "
            "file to write in full: a line with the relative path, then the ``` "
            "block with the complete content; never omit parts. For an existing file too long "
            "to read in one view, return only the change: the line with the relative path, then a "
            "``` block holding `<<<<<<< SEARCH`, the current lines copied exactly, `=======`, the new "
            "lines, `>>>>>>> REPLACE`."
        )
    if approccio_separato:
        contratto = contratto.replace("First explain briefly what needs to change and why. ", "")
    return contratto


def _prompt_biblioteca() -> str:
    from kairos.extensions.daimones.core.demiurgo import biblioteca

    for voce in biblioteca.voci_attive():
        if voce.get("chiave") == "sviluppatore-file-interi":
            return str(voce["testo"]).strip()
    return (
        "Act as an expert software developer.\n"
        "Take requests for changes to the supplied code.\n"
        "Reply in English.\n\n"
        "Once you understand the request you MUST:\n"
        "1. Determine if any code changes are needed.\n"
        "2. Explain any needed changes.\n"
        "3. If changes are needed, output a copy of each file that needs changes.\n\n"
        "To suggest changes to a file you MUST return the entire content of the updated file.\n"
        "*NEVER* skip, omit or elide content from a *file listing* using \"...\" "
        "or by adding comments like \"... rest of code...\"!"
    )


def _senza_contratto_file_in_testo(prompt: str) -> str:
    testo = prompt or ""
    for contratto in (
        _contratto_consegna_file_in_testo().replace(_CONTRATTO_FILE_INTERI, _CONTRATTO_FILE_INTERI_SE_SENZA),
        _CONTRATTO_ESEGUI_TASK,
        _contratto_consegna_file_in_testo(),
        "Prima spiega in poche righe cosa va cambiato e perche'. Poi restituisci "
        "ogni file da scrivere INTERO: una riga col percorso relativo, poi il "
        "blocco ``` col contenuto completo; mai omettere parti.",
    ):
        testo = testo.replace(contratto, "")
    return re.sub(
        r"\n*\[contratto motore: consegna-file-in-testo\]\s*\n*",
        "\n",
        testo,
        flags=re.IGNORECASE,
    ).strip()


def _prompt_dedalo_codice(prompt: str, *, prova: bool = True) -> str:
    """Ripiego per il codice: ruolo + sviluppatore + firme + prove + risultato (08/10)."""
    if not client_tools.protected():
        return _prompt_dedalo_con_contratto(prompt)
    from kairos.extensions.daimones.core.demiurgo import biblioteca

    testi = {v["chiave"]: str(v["testo"]).strip() for v in biblioteca.voci_attive()}
    return "\n\n".join(
        testi.get(chiave) or _prompt_biblioteca()
        for chiave in ("ruolo", "sviluppatore-file-interi", "firme", "prove", "risultato")
        if chiave != "prove" or prova
        if testi.get(chiave) or chiave == "sviluppatore-file-interi"
    )


def _strumenti_dedalo(scelti: Sequence[str], richiesta: str) -> tuple[str, ...]:
    """Gli strumenti di Dedalo fresco (08/10, l'admin).

    «demiurgo» (default): quelli scelti dal Demiurgo; «tutti»: il manifest;
    «nessuno»: la notte del 07->08/10.
    Per il codice c'e' sempre esegui_comando: il codice si prova, senza discussione.
    Dal 25/11 (l'admin) sul codice c'e' sempre anche esegui_task, qualunque cosa scelga
    il Demiurgo: supera il «mai esegui_task» del 08/10. Inkling, scatole nere del 24/11:
    al secondo tentativo poteva scrivere solo nel testo, e annunciava il file senza
    scriverlo. Il file nel testo resta accettato. Fuori dal codice
    esegui_task resta escluso.
    """
    if not client_tools.protected():
        return client_tools.execution_tool_names()
    modo = getattr(config, "DEDALO_STRUMENTI", "demiurgo")
    if modo == "nessuno":
        return ()
    manifest = _strumenti_manifest("dedalo")
    base = set(manifest) if modo == "tutti" else set(scelti)
    if _richiesta_codice_o_file(richiesta) and "run_command" in manifest:
        base.add("run_command")
        # 09/10, giro automatico: nel secondo
        # tentativo Dedalo chiamava diario_progetto/stato_progetto col nome sbagliato del
        # progetto, 2-3 chiamate perse. Sul codice il progetto e' gia' allegato.
        base -= {"project_journal", "project_status", "list_projects"}
    if _richiesta_codice_o_file(richiesta):
        base.add("execute_task")
    else:
        base.discard("execute_task")
    # 09/12 prototype (KAIROS_DEDALO_SHELL_VERA): Dedalo's build_tools offers bash and
    # str_replace_editor only inside an isolated sandbox; then they replace the guarded pair.
    if "bash" in manifest and "str_replace_editor" in manifest:
        base = (base - {"run_command", "execute_task"}) | {"bash", "str_replace_editor"}
    # 08/10: Dedalo chiamava conferma_lavoro col nome del file. Commit e
    # annullamento li decide l'utente, e Dedalo con l'utente non parla.
    return tuple(sorted((base & set(manifest)) - {"confirm_work", "undo_last"}))


def _strade_temperature(n: int) -> list[float]:
    n = max(1, n)
    if n == len(_STRADA_TEMPERATURE):
        return list(_STRADA_TEMPERATURE)
    if n == 1:
        return [0.2]
    return [
        round(0.2 + (1.6 - 0.2) * i / (n - 1), 2)
        for i in range(n)
    ]


def _strade_prompt(
    *,
    richiesta: str,
    compito: str,
    errori: str,
    gia_tentate: Sequence[tuple[str, str]],
) -> str:
    pezzi = [richiesta.strip(), compito.strip(), _STRADA_APPROCCIO]
    if errori.strip():
        pezzi.insert(1, "Real failure output:\n" + errori.strip()[:4000])
    if gia_tentate:
        righe = []
        for i, (approccio, errore) in enumerate(gia_tentate, 1):
            righe.append(
                f"{i}. Approach tried: {approccio.strip()[:600]}\n"
                f"Failure: {errore.strip()[:800]}"
            )
        pezzi.insert(-1, "Already tried:\n" + "\n".join(righe))
    return "\n\n".join(p for p in pezzi if p)


_BLOCCO_CODICE_RECINTATO = re.compile(r"```.*?```", re.DOTALL)


def _strade_pulisci_approccio(testo: str) -> str:
    senza_codice = _BLOCCO_CODICE_RECINTATO.sub("", testo or "")
    senza_codice = senza_codice.split("```", 1)[0]
    righe = [riga.strip() for riga in senza_codice.splitlines() if riga.strip()]
    return "\n".join(riga[:180].rstrip() for riga in righe[:6]).strip()


def _strade_log(
    scelte: Sequence[_StradaDedalo],
    usata: _StradaDedalo | None,
    *,
    raw_decisioni: Sequence[dict[str, object]] = (),
) -> None:
    if not getattr(config, "SCATOLA_NERA", False):
        return
    try:
        from kairos.extensions.observability import traccia_gusci

        traccia_gusci.registra_richiesta(
            {
                "tipo": "strade_dedalo",
                "approcci": [
                    {"chiave": s.chiave, "probabilita": s.probabilita, "testo": s.testo}
                    for s in scelte
                ],
                "usata": usata.chiave if usata else "",
                "probabilita_medie": {s.chiave: s.probabilita for s in scelte},
                "decisioni_raw": list(raw_decisioni),
            },
            {"ok": bool(usata)},
            url="kairos:strade",
            ms=0.0,
        )
    except Exception:
        logger.debug("strade: log scatola nera non scritto", exc_info=True)


def _strade_dedalo(
    *,
    richiesta: str,
    compito: str,
    errori: str,
    gia_tentate: Sequence[tuple[str, str]],
    genera: Callable[[str, float], str],
    decidi_fn: Callable[..., object] | None = None,
) -> list[_StradaDedalo]:
    if not (client_tools.protected() and getattr(config, "STRADE", False)):
        return []
    n = max(1, int(getattr(config, "STRADE_N", 4)))
    try:
        approcci: list[tuple[str, str]] = []
        visti: set[str] = set()
        for i, temperatura in enumerate(_strade_temperature(n), 1):
            testo = _strade_pulisci_approccio(genera(
                _strade_prompt(
                    richiesta=richiesta,
                    compito=compito,
                    errori=errori,
                    gia_tentate=gia_tentate,
                ),
                temperatura,
            ) or "")
            firma = testo.casefold()
            if testo and firma not in visti:
                visti.add(firma)
                approcci.append((chr(ord("A") + i - 1), testo))
        if not approcci:
            return []
        if len(approcci) == 1:
            chiave, testo = approcci[0]
            scelte = [_StradaDedalo(chiave, testo, 1.0)]
            _strade_log(scelte, scelte[0])
            return scelte
        if decidi_fn is None:
            Opzione = _components.component('decisori').Opzione
            decidi = _components.component('decisori').decidi
            registra_decisione_calibrazione = _components.component('decisori').registra_decisione_calibrazione
            decidi_fn = decidi
        else:
            Opzione = _components.component('decisori').Opzione
            registra_decisione_calibrazione = _components.component('decisori').registra_decisione_calibrazione
        stato_decisione = (
            "Request:\n" + richiesta.strip()
            + ("\n\nReal failure output:\n" + errori.strip()[:4000] if errori.strip() else "")
        )
        somme = {chiave: 0.0 for chiave, _testo in approcci}
        raw_decisioni: list[dict[str, object]] = []
        record_rotazioni: list[dict[str, object]] = []
        ultimo_modello = ""
        ultimo_provider = ""
        latenza_ms = 0.0
        token_totali = {"prompt": 0, "completion": 0, "total": 0}
        for offset in range(4):
            ruotate = approcci[offset % len(approcci):] + approcci[:offset % len(approcci)]
            inizio_decisione = time.monotonic()
            decisione = decidi_fn(
                stato=stato_decisione,
                opzioni=[Opzione(chiave, testo) for chiave, testo in ruotate],
                istruzioni="Choose the approach most likely to satisfy the request.",
                calibrazione={"kind": "strade", "attempt": len(gia_tentate) + 1, "log": False},
            )
            latenza_ms += (time.monotonic() - inizio_decisione) * 1000
            probabilita_raw = {
                chiave: float(prob)
                for chiave, prob in (getattr(decisione, "probabilita", {}) or {}).items()
            }
            ultimo_modello = str(getattr(decisione, "modello", "") or ultimo_modello)
            ultimo_provider = str(getattr(decisione, "provider", "") or ultimo_provider)
            raw_decisioni.append({
                "ordine": [chiave for chiave, _testo in ruotate],
                "scelta": getattr(decisione, "scelta", ""),
                "probabilita": probabilita_raw,
            })
            raw = getattr(decisione, "raw", {}) or {}
            usage = raw.get("usage") if isinstance(raw, dict) else {}
            if isinstance(usage, dict):
                token_totali["prompt"] += int(usage.get("prompt_tokens") or usage.get("prompt_n") or 0)
                token_totali["completion"] += int(usage.get("completion_tokens") or usage.get("predicted_n") or 0)
                token_totali["total"] += int(usage.get("total_tokens") or 0)
            record_rotazioni.append({
                "order": [chiave for chiave, _testo in ruotate],
                "letter_probabilities": dict(raw.get("_kairos_letter_probabilities") or {}),
                "chosen_key": getattr(decisione, "scelta", ""),
            })
            for chiave in somme:
                somme[chiave] += probabilita_raw.get(chiave, 0.0)
        probabilita = {chiave: totale / 4 for chiave, totale in somme.items()}
        scelte = [
            _StradaDedalo(chiave, testo, float(probabilita.get(chiave, 0.0)))
            for chiave, testo in approcci
        ]
        scelte.sort(key=lambda s: s.probabilita, reverse=True)
        if scelte:
            registra_decisione_calibrazione(
                kind="strade",
                opzioni=[Opzione(chiave, testo) for chiave, testo in approcci],
                rotations=record_rotazioni,
                chosen_key=scelte[0].chiave,
                final_probabilities=probabilita,
                applied_key=scelte[0].chiave,
                calibrazione={"attempt": len(gia_tentate) + 1},
                model=ultimo_modello,
                provider=ultimo_provider,
                latency_ms=latenza_ms,
                tokens=token_totali,
            )
        _strade_log(scelte, scelte[0] if scelte else None, raw_decisioni=raw_decisioni)
        return scelte
    except Exception:
        logger.debug("strade Dedalo non disponibili: fallback giro singolo", exc_info=True)
        return []


# 16/11, strade v2. La v1 generava le strade con lo stesso modello (la stessa idea riscritta
# in 17 casi su 24) e le sceglieva un decisore a probabilita' (AUROC 0,46-0,59). Qui le
# strade sono un catalogo fisso, le prende il motore una alla volta e le giudica il segnale
# vero dei test: migliora = si resta; uguale o peggio = si torna allo snapshot e si cambia.
_STRADE_V2_CATALOGO = (
    ("minimo", "Fix only what is strictly needed, starting from the first reported error; "
               "leave everything else as it is."),
    ("test", "Re-read the failing tests and the error text, then rewrite only the function "
             "that fails."),
    ("da_zero", "Rewrite the solution from scratch with an algorithm different from the "
                "ones already tried."),
    ("struttura", "Change the data structure, or the layout of the class, the solution "
                  "is built on."),
)
# 23/11: senza rete le dipendenze non si scaricano e la prova non arriva al codice: non e' un «non compila».
# Forme dei resolver e diagnostici dei gestori di dipendenze, anche senza la causa DNS/offline in coda.
# shortcut: elenco chiuso di messaggi; un resolver con altre parole resta un «non compila» come prima.
_RETE_ASSENTE = re.compile(
    r"(?i)\bcould not resolve (?:host|proxy)|\btemporary failure in name resolution|\bname or service not known|"
    r"\bno such host\b|\bUnknownHostException\b|\bgetaddrinfo (?:ENOTFOUND|EAI_AGAIN|failed)|"
    r"\bnetwork (?:is )?unreachable|\bENETUNREACH\b|\bnodename nor servname provided|"
    r"\bfailed to (?:download|fetch)\b|"
    r"\b(?:network|offline)\b[^\n.;]*\bblocked (?:download|fetch)\b|"
    r"module lookup disabled by GOPROXY=off|missing go.sum entry for module providing package|"
    r"attempting to make an HTTP request, but --offline was specified|"
    r"As a reminder, you're using offline mode \(--offline\)|"
    r"note: offline mode \(via `--offline`\)"
)
# Un errore che indica il codice (codice del compilatore, file:riga, traceback) resta una misura anche senza rete.
_ERRORE_NEL_CODICE = re.compile(
    r"(?m)\berror\[E\d+\]|\.\w+:\d+(?::\d+)?: (?:fatal )?error:|\bSyntaxError\b|\bcannot find symbol\b|"
    r"\bundefined reference\b|\bcould not compile\b|^\s*--> \S+:\d+"
)
_N_FALLITI = re.compile(r"\b(\d+) (?:failed|failing)\b", re.IGNORECASE)
_RIGA_FALLITO = re.compile(r"(?m)^\s*(?:FAIL\b|--- FAIL|.*\bFAILED\b)")


def _prova_fermata_dalla_rete(testo: str) -> bool:
    """La prova non e' avvenuta: manca la rete e nessun errore parla del codice o dei test."""
    # Go stampa FAIL anche se il setup non ha potuto scaricare i moduli.
    # Togliamo solo quel riepilogo, mai --- FAIL o una failure di un test.
    if _RETE_ASSENTE.search(testo) and re.search(r"(?m)^FAIL\s+[^\n]*\[setup failed\]", testo):
        testo = re.sub(r"(?m)^FAIL(?:\s+[^\n]*\[setup failed\])?[ \t]*$", "", testo)
    return bool(
        _RETE_ASSENTE.search(testo) and not _TEST_FALLITI.search(testo) and not _ERRORE_NEL_CODICE.search(testo)
        and not any(int(n) for n in _N_FALLITI.findall(testo))
        # Go indica file:riga anche per import non scaricabili: solo quelle righe
        # sono ambientali; qualsiasi altro diagnostico Go resta un errore del codice.
        and not any(re.search(r"\.go:\d+(?::\d+)?:", riga) and not _RETE_ASSENTE.search(riga)
                    for riga in testo.splitlines())
    )


def _strade_v2_misura(testo: str) -> tuple[int, int]:
    """Il segnale vero di un'uscita di test: (stato, test falliti), piu' basso = meglio.

    Stato 0 = nessun errore (o niente misurato), 1 = compila e i test falliscono, 2 = non
    compila (errori senza test falliti).
    """
    if not _USCITA_DI_ERRORI.search(testo or ""):
        return (0, 0)
    if _prova_fermata_dalla_rete(testo):
        return (0, 0)
    conteggi = [int(n) for n in _N_FALLITI.findall(testo)]
    falliti = max(conteggi) if conteggi else len(_RIGA_FALLITO.findall(testo))
    return (1 if _TEST_FALLITI.search(testo) else 2, falliti)


def _strade_v2_prima_riga(testo: str) -> str:
    righe = _uscita_di_errori(testo, 4000).splitlines()
    return next((r.strip() for r in righe if _USCITA_DI_ERRORI.search(r)), "")


class _StradeV2:
    """Stato delle strade di un turno: quale strategia e' in corso e cosa e' gia' stato provato."""

    def __init__(self, n: int) -> None:
        self.n = max(1, n)
        self.indice = 0
        self.attiva: tuple[str, str] | None = None
        self.tentate: list[tuple[str, str]] = []
        self.errori = ""
        self.snapshot: Any = None

    def restano(self) -> bool:
        return len(self.tentate) < self.n and (
            self.attiva is not None or self.indice < len(_STRADE_V2_CATALOGO)
        )

    def inizia(self, errori: str) -> tuple[str, str] | None:
        """La strategia del prossimo giro: la stessa se ha migliorato, la successiva altrimenti."""
        if not self.errori:
            self.errori = errori
        if self.attiva is None and self.restano():
            self.attiva = _STRADE_V2_CATALOGO[self.indice]
            self.indice += 1
        return self.attiva

    def coda(self) -> str:
        """Il testo da mettere IN CODA al compito: strategia, strade gia' provate, divieto."""
        if self.attiva is None:
            return ""
        pezzi = []
        if self.tentate:
            pezzi.append("\n".join(f"Already tried: {s} -> {e}" for s, e in self.tentate))
            pezzi.append("Do not repeat the strategies already tried.")
        pezzi.append("Strategy for this attempt: " + self.attiva[1])
        return "\n".join(pezzi)

    def migliora(self, esito: str) -> bool:
        from kairos.extensions.observability import dedalo_esecuzioni

        # Un controllo che non riproduce il guasto non misura niente: [0, 0] sarebbe falso.
        if dedalo_esecuzioni.controllo_non_valido(esito):
            return False
        misura = _strade_v2_misura(esito)
        # 16/11: un giro senza nessuna esecuzione registrata dava [0, 0] e «resta».
        # Nel segnale del motore, «nessun errore» vale solo se una prova valida l'ha eseguito.
        if (misura == (0, 0) and ("SIGNAL for" in esito or "SEGNALE for" in esito)
                and "execution verification: VERIFIED" not in esito):
            return False
        return misura < _strade_v2_misura(self.errori)

    def chiudi(self, esito: str, ripristina: Callable[[], None]) -> str:
        """Giudica il giro con il segnale vero: 'resta' se migliora, altrimenti torna allo
        snapshot (`ripristina`) e passa alla strada dopo."""
        if self.attiva is None:
            return "nessuna"
        if self.migliora(esito):
            self.errori = esito
            return "resta"
        prima = _strade_v2_misura(self.errori)
        dopo = _strade_v2_misura(esito)
        from kairos.extensions.observability import dedalo_esecuzioni

        if dedalo_esecuzioni.controllo_non_valido(esito):
            guardia_uscita.scatto("router.strade_v2_controllo_non_valido")
            self.tentate.append((
                self.attiva[0],
                "its check did not fail on the unchanged code, so it did not reproduce the real failure",
            ))
            self.attiva = None
            ripristina()
            return "cambia"
        # 23/11: una prova non avvenuta non e' un peggioramento, qualunque fosse la misura di prima.
        if _prova_fermata_dalla_rete(esito):
            guardia_uscita.scatto("router.strade_v2_prova_non_avvenuta_rete")
            self.tentate.append((
                self.attiva[0], f"not measured, the network is unavailable: {_strade_v2_prima_riga(esito)[:200]}",
            ))
            self.attiva = None
            return "cambia"
        guardia_uscita.scatto("router.strade_v2_cambia_strada")
        stessa = _strade_v2_prima_riga(esito) == _strade_v2_prima_riga(self.errori)
        self.tentate.append((
            self.attiva[0],
            f"{'same' if stessa else 'different'} error, failing {dopo[1]} (before: {prima[1]})"
            + (", does not compile" if dopo[0] == 2 else "")
            + f": {_strade_v2_prima_riga(esito)[:200]}",
        ))
        self.attiva = None
        # 19/11: senza un fallimento misurato né prima né dopo lo snapshot
        # non e' «lo stato migliore noto»: tornarci buttava la soluzione che il controllo di Dedalo dava verde.
        if prima != (0, 0) or dopo != (0, 0):
            guardia_uscita.scatto("router.strade_v2_ripristino_snapshot")
            ripristina()
        return "cambia"


def _strade_v2_log(evento: str, v2: _StradeV2, **extra: object) -> None:
    if not getattr(config, "SCATOLA_NERA", False):
        return
    try:
        from kairos.extensions.observability import traccia_gusci

        traccia_gusci.registra_richiesta(
            {
                "tipo": "strade_v2",
                "evento": evento,
                "strada": v2.attiva[0] if v2.attiva else "",
                "tentate": [{"strada": s, "esito": e} for s, e in v2.tentate],
                **extra,
            },
            {"ok": True},
            url="kairos:strade_v2",
            ms=0.0,
        )
    except Exception:
        logger.debug("strade v2: log scatola nera non scritto", exc_info=True)


def _strade_v2_dedalo() -> Any:
    import importlib

    return importlib.import_module("kairos.extensions.daimones.core.dedalo.dedalo")


def _strade_v2_snapshot() -> dict[str, str]:
    """The current head of each project this turn has written, before the strategy starts.

    The cage is shared by every user and turn: other projects are neither checkpointed nor restored.
    """
    dedalo_mod = _strade_v2_dedalo()
    radice, destinazione = dedalo_mod.DEDALO_ROOT, dedalo_mod._destinazione_canonica()
    presenti = {d.name for d in radice.iterdir() if d.is_dir()} if radice.is_dir() else set()
    if destinazione is not None and destinazione.is_dir():
        presenti.add(destinazione.name)
    # Names only: a project first written during the strategy goes back to its turn-start head,
    # but one created by the strategy has no earlier state (its first head is half a draft).
    guardia_uscita.stato_estensioni()["strade_v2_presenti"] = presenti
    return {n: dedalo_mod.testa_progetto(n) for n in dedalo_mod.teste_di_inizio_turno() if n in presenti}


def _strade_v2_ripristina(snapshot: Mapping[str, str]) -> None:
    dedalo_mod = _strade_v2_dedalo()
    presenti = guardia_uscita.stato_estensioni().get("strade_v2_presenti", set())
    iniziali = {n: t for n, t in dedalo_mod.teste_di_inizio_turno().items() if n in presenti}
    for nome, testa in {**iniziali, **snapshot}.items():
        dedalo_mod.riporta_a_testa(nome, testa)


def _resa_pulita_log(progetti: list[str], motivo: str) -> None:
    """Scatola nera: quali progetti la resa pulita riporta indietro e la verifica che li ha bocciati."""
    if not getattr(config, "SCATOLA_NERA", False):
        return
    try:
        from kairos.extensions.observability import traccia_gusci

        traccia_gusci.registra_richiesta(
            {"tipo": "resa_pulita", "progetti": progetti, "verifica": motivo[-6000:]},
            {"ok": True}, url="kairos:resa_pulita", ms=0.0,
        )
    except Exception:
        logger.debug("resa pulita: log scatola nera non scritto", exc_info=True)


def _resa_pulita() -> list[str]:
    """Consegna il miglior checkpoint verificato di ogni progetto quando Dedalo si ferma.

    Senza una versione misurata migliore resta l'ultima scrittura: l'assenza
    di una prova valida non dimostra una regressione rispetto alla base.
    Conservare una soluzione parziale non dichiara il compito completato.
    Ritorna i soli progetti effettivamente riportati a una versione diversa.
    """
    if not client_tools.protected():
        return []
    import sys

    dedalo_mod = sys.modules.get("kairos.extensions.daimones.core.dedalo.dedalo")
    # Non caricato: Dedalo non ha scritto niente (e importarlo qui registrerebbe la sua persona).
    if dedalo_mod is None or not guardia_uscita.fermato("dedalo"):
        return []
    teste = dedalo_mod.teste_di_inizio_turno()
    # Una strada scartata puo' avere gia' rimesso lo scheletro: va cercata la
    # migliore versione anche quando il disco coincide con l'inizio turno.
    cambiati = list(teste)
    if not cambiati:
        return []
    from kairos.extensions.observability import dedalo_esecuzioni, traccia_gusci

    # A rejected delivery cannot be replaced with an older locally green patch.
    if dedalo_esecuzioni.verdetto_non_fatto() is not None:
        return []

    turno = traccia_gusci.identita_turno()
    percorsi = {n: str(dedalo_mod._safe_path(n)) for n in cambiati}
    _, motivo = dedalo_esecuzioni.verifica_progetti(turno, list(percorsi.values()))
    # 19/11: se a non compilare e' il `check.go` che Dedalo si e' scritto accanto al codice,
    # la verifica non boccia la soluzione: il ripristino butterebbe un lavoro che nessuno ha provato sbagliato.
    # 20/11: un progetto con `go test` verde in traccia e' tornato allo stub e nessun file diceva perche'.
    riportati = []
    for nome in cambiati:
        # Un checkpoint precedente non e' migliore di una correzione che l'impianto
        # non ha potuto misurare. La consegna resta UNVERIFIED nel registro.
        if _prova_fermata_dalla_rete(dedalo_esecuzioni.verifica_progetti(turno, [percorsi[nome]])[1]):
            continue
        versione = dedalo_esecuzioni.migliore_versione(turno, percorsi[nome])
        # Without a measured version the turn-start code is not a better fallback;
        # restores between attempts belong to the strategies.
        if versione is None:
            continue
        if dedalo_esecuzioni.impronta_albero(dedalo_mod._safe_path(nome)) == versione["impronta"]:
            continue
        testa = versione["testa"]
        if dedalo_mod.testa_progetto(nome) == testa:
            continue
        dedalo_mod.riporta_a_testa(nome, testa)
        riportati.append(nome)
        guardia_uscita.scatto("router.resa_pulita_ripristino", nome)
        motivo += (f"\nrestored project: {percorsi[nome]}\ncheckpoint: {testa}\n"
                   f"verified at: {versione.get('quando', '')}; "
                   f"checks passed: {dedalo_esecuzioni.misura_verificata(versione)}; "
                   f"checks failed: {versione.get('falliti')}; "
                   f"fingerprint: {versione['impronta']}")
        # I fatti del turno devono dire lo stato di adesso: senza, D legge «nothing was
        # changed» e «Files changed: <progetto>» insieme (18/11) e dichiara il lavoro fatto.
        dedalo_mod._registra_stato_lavoro(dedalo_mod._safe_path(nome))
    if riportati:
        # il checkpoint ripristinato conteneva check.py e semi_repro.py,
        # gia' archiviati; senza una nuova passata le sonde tornavano nella consegna.
        from kairos.extensions.daimones.core.dedalo.dedalo import archivia_prove_del_turno

        guardia_uscita.scatto("router.archivia_dopo_ripristino", ",".join(riportati))
        archivia_prove_del_turno()
    _resa_pulita_log(riportati, motivo)
    return riportati


def _metodo_e5_segnali(segnale: str, risposta: str, dubbi_rimandati: bool, lungo: bool = False) -> tuple[bool, bool]:
    """(dubbio dichiarato, differenze stampate): con KAIROS_METODO_E5 spento sono sempre False.

    Il dubbio vale una volta per turno (a ogni giro nei compiti lunghi); le differenze si leggono dai numeri del
    segnale, e nei compiti lunghi anche dalla consegna.
    """
    if not getattr(config, "METODO_E5", False):
        return False, False
    return (
        (lungo or not dubbi_rimandati) and bool(_DUBBIO_DICHIARATO.search(risposta or "")),
        bool(_DIFFERENZE_NOTE.search(segnale or "")) or (lungo and bool(_DIFFERENZE_NOTE.search(risposta or ""))),
    )


# 08/10: 13 calls lost on heredoc, cd, python -c and printf
# before a `node -e` that passed. esegui_comando is not a shell.
#: 17/11, E5 (Opus su un compito di induzione): consegna con «weak spots», «assumption», «not verified»
#: dopo 8 minuti su 8 ore, risposta scritta a mano, controllo con 0,765 di precisione e exit 0.
#: Il motore non sa niente del compito: legge solo che il lavoro si dichiara non verificato.
_DUBBIO_DICHIARATO = re.compile(
    r"\b(?:not (?:been )?(?:verified|checked)|unverified|haven'?t (?:checked|verified)|least certain|weak spots?|"
    r"(?:an|my|this is an) assumption|can'?t explain|cannot explain|not sure|uncertain|"
    # il lavoro a volte risponde in italiano (corsa Haiku 17/11: «euristica non verificata»)
    r"non (?:[eè] |sono )?(?:stat[aoie] )?(?:verificat|validat)[aoie]|non ho (?:un )?controll\w*|euristic[ah]e?|"
    r"non (?:sono|è) (?:sicur[oa]|dimostrat[ao])|incert[oaie]|"
    # 18/11 mattina: «that only confirms the file is well-formed», «questo però non garantisce…»
    r"only (?:confirms?|checks?|shows?|proves?)|(?:does not|doesn'?t|cannot|can'?t) (?:confirm|prove|guarantee|tell)|"
    r"solo (?:che|il formato|la forma)|non (?:garantisce|dimostra|conferma|dice se))\b",
    re.I,
)
#: 18/11, E5: il controllo del lavoro sugli esempi noti stampava «TRAIN mismatches: 1/11 … MISMATCH» e la consegna
#: passava perché le parole erano soddisfatte («ne riproduce 10 su 11»). Qui si leggono i numeri, non il tono.
_DIFFERENZE_NOTE = re.compile(
    r"\bMISMATCH(?:ES)?\b|\bmismatch(?:es)?\s*[:=]\s*[1-9]|\b[1-9]\d*\s+(?:failed|failures?|mismatch\w*)\b|"
    r"\b(?:failed|failures?)\s*[:=]\s*[1-9]|\bFAIL(?:ED)?\b|\bnon corrispond\w*\b",
)
_STUDIA_ECCEZIONE = (
    "Your own check still reports differences, so the work is not done. The case that does not match is the "
    "one that tells you what your code or procedure is missing: study it before delivering. Find out exactly "
    "why it differs, change the code or procedure (not the expected values), and rerun the check until every "
    "case matches."
)


_RIVEDI_DUBBI = (
    "Your report itself declares points that are not verified. Do not deliver yet. "
    "For each such point, find a way to check it that can fail (data you can obtain, a computation, a source) "
    "and run it. Your answer must come from a procedure, not from values written by hand: applied to the "
    "examples whose answer is already known, that procedure must reproduce those answers exactly. A check "
    "that reports mismatches is a failed check, even if the program exits without errors."
)


#: 17/11, E5: tre giri di lavoro sono durati 17 minuti su 8 ore concesse. Se la richiesta dichiara un tempo
#: lungo, i giri crescono; il resto delle richieste resta a 3.
_TEMPO_CONCESSO = re.compile(r"(\d[\d,.]*)\s*(seconds?|secondi|minutes?|minuti|hours?|ore)\b", re.I)


# Motivi di fermata del ciclo di Dedalo: finiscono in C e al Ciclope, quindi in inglese (R15).
_STOP_TETTO_CICLI = "Dedalo cycle cap reached"
_STOP_SEGNALE_RIPETUTO = "the Dedalo cycle produced no new signal"
_STOP_NUOVA_STRADA = "Dedalo stopped without a successful write: no new approach"
_VERIFICA_LOCALE_ASSENTE = "[engine] local check not available: no test was run."
_VERIFICA_NON_FONDATA = "unsupported verification"
#: Testa dell'avviso a D quando dei daimon del piano non sono stati eseguiti.
LAVORO_INCOMPLETO = "[WORK INCOMPLETE: "


class _TempoDedalo:
    """Misura i cicli del turno e riserva il 15% del tempo alla chiusura."""

    def __init__(self, secondi: float) -> None:
        self.secondi = secondi
        self.inizio = time.monotonic()
        if not client_tools.protected():
            self.inizio = guardia_uscita.stato_estensioni().get("tempo_turno_inizio", self.inizio)
        self.durate: list[float] = []

    def registra_ciclo(self, inizio: float) -> None:
        """Conserva la durata effettiva del ciclo appena concluso."""
        self.durate.append(time.monotonic() - inizio)

    def motivo_stop(self) -> str:
        """Prima del primo ciclo la stima e' zero: non ci sono misure."""
        if self.secondi <= 0:
            return ""
        if client_tools.active() is not None:
            from kairos.core.daimon import tempo_residuo

            tempo_residuo()  # A client yield retains the current orchestration and its stack.
            return ""
        if not client_tools.protected():
            from kairos.core.daimon import MOTIVO_TEMPO
            return MOTIVO_TEMPO if time.monotonic() - self.inizio >= self.secondi else ""
        stima = sum(self.durate) / len(self.durate) if self.durate else 0.0
        if time.monotonic() - self.inizio + stima > 0.85 * self.secondi:
            from kairos.core.daimon import MOTIVO_TEMPO

            return MOTIVO_TEMPO
        if len(self.durate) >= 10:
            return _STOP_TETTO_CICLI
        return ""


def _tetto_cicli_dedalo(richiesta: str, *, correzione_libera: bool = False) -> int | float:
    """Use the exposed client budget; retain historical caps when it is unknown."""
    bridge = client_tools.active()
    if bridge is not None and bridge.remaining_steps is not None:
        # Client steps bound productive rounds; consecutive idle rounds
        # are capped separately at the worker boundary.
        return float('inf') if bridge.remaining_steps > 0 else 0
    if not client_tools.protected() and not correzione_libera:
        return float("inf")
    return _historical_dedalo_round_cap(richiesta)


def _numero_durata(numero: str) -> float:
    """Read "0,5" as 0.5 and "1,000" or "1,000.5" as thousands: the comma is decimal unless it groups three digits."""
    numero = numero.rstrip(",.")
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", numero):
        return float(numero.replace(",", ""))
    return float(numero.replace(",", "."))


def _historical_dedalo_round_cap(request: str) -> int:
    """Bound consecutive client rounds that make no tool progress."""
    if not getattr(config, "METODO_E5", False):
        return 3
    secondi = 0.0
    for numero, unita in _TEMPO_CONCESSO.findall(request or ""):
        try:
            n = _numero_durata(numero)
        except ValueError:
            continue
        u = unita.lower()
        secondi = max(secondi, n * (3600 if u.startswith(("hour", "ore")) else 60 if u.startswith("minut") else 1))
    return 8 if secondi >= 3600 else 3


_CONTRATTO_PROVA = (
    "The files you return are saved in the project before every command. "
    "Before finishing, check them: take the examples from the instructions and "
    "write a small test script as a file, in the same file listing format "
    "(e.g. check.js or check.py next to the code). Then run it with run_command, "
    "using the project name from the request and one plain command: "
    "`node check.js` or `python check.py`. It is not a shell: no cd, no &&, no "
    "pipes, no heredoc, no redirection, no python -c. If something fails, correct "
    "the files (with execute_task if you have it, or return them in full in the same "
    "format) and run the script again."
)
# 25/11: le voci della biblioteca dicono solo «return each file»; chiude il contratto di chi
# ha esegui_task, cosi' vale per ultima. La bozza senza strumenti ha lo stesso prompt (cache):
# da qui la condizione.
# 10/12 (C16): «return each file in full … never omit parts» in testa al contratto faceva
# riscrivere a Dedalo un file grande intero anche con la correzione gia' nel diff.
# Per chi scrive, il contratto dice da se' la via: blocco cerca/sostituisci con esegui_task,
# file intero solo se nuovo o piccolo. Testo fisso: il prompt di sistema resta uguale fra le
# chiamate (cache).
_CONTRATTO_ESEGUI_TASK = (
    "When execute_task is among your tools, write every change with it: `name` (the project name), "
    "`file`, `search` (the current lines, copied exactly) and `content` (the new lines) replace one "
    "block of an existing file; put the whole file in `content` only for a new file or a small one. "
    "Each file goes one way only: with execute_task or in the reply."
)
_CONTRATTO_FILE_INTERI = (
    "Then return each file to write in full: a line with the relative path, then the ``` "
    "block with the complete content; never omit parts."
)
_CORREGGI_INTERI = "fix the code, return the corrected files in full and run it again"
_CORREGGI_SCRIVE = "fix the code the same way and run it again"
_CONTRATTO_FILE_INTERI_SE_SENZA = (
    "Then, without execute_task, return each file to write in the reply: a line with the relative "
    "path, then the ``` block with the complete content."
)


def _nomi_esecuzione() -> str:
    """Free policy: the workspace tools named in the prompt are the ones really given."""
    return " and ".join(client_tools.execution_tool_names())


def _prompt_dedalo_con_contratto(
    prompt: str, *, prova: bool = False, approccio_separato: bool = False,
    scrive: bool = False,
) -> str:
    if not client_tools.protected():
        return with_system_tail(_senza_contratto_file_in_testo(prompt),
            f"Use {_nomi_esecuzione()} to change the actual files and run checks. "
            "Every command, installation and path of the workspace is available. "
            "Keep working on NOT DONE until the turn deadline; report actual evidence.")
    contratto = "[contratto motore: consegna-file-in-testo]\n" + _contratto_consegna_file_in_testo(
        approccio_separato=approccio_separato
    )
    if prova:
        # 08/10 sera: il Demiurgo riscrive le regole a parole sue e
        # perde come si prova in ogni linguaggio (check_test.go in Go, ./check in C++).
        # Provare il codice e' una garanzia del motore: la voce «prove» va alla lettera.
        from kairos.extensions.daimones.core.demiurgo import biblioteca

        voce = next((str(v["testo"]).strip() for v in biblioteca.voci_attive()
                     if v.get("chiave") == "prove"), "")
        if voce:
            contratto += "\n" + voce
    if scrive:
        contratto = contratto.replace(_CONTRATTO_FILE_INTERI, _CONTRATTO_FILE_INTERI_SE_SENZA)
        contratto = contratto.replace(_CORREGGI_INTERI, _CORREGGI_SCRIVE)
        contratto += "\n" + _CONTRATTO_ESEGUI_TASK
    return with_system_tail(_senza_contratto_file_in_testo(prompt), contratto)


def _materiale_demiurgo_prompt_dedalo(lavoro: str) -> str:
    """Passo 2: system (compito, biblioteca, strumenti, esempio) + [lavoro] in coda."""
    from kairos.extensions.daimones.core.demiurgo import biblioteca

    if not client_tools.protected():
        return "\n\n".join((
            "You are the Demiurge. Prepare a concise WHAT / HOW / LIMITS prompt for Dedalo. "
            f"Use the original request and real evidence. Dedalo has {_nomi_esecuzione()} "
            "from its first step, with unrestricted commands, installations and paths in the workspace. "
            "Changes made through them are real. Keep the requested method and verify the actual results. "
            f"Return PROMPT: followed by the prompt and TOOLS: {', '.join(client_tools.execution_tool_names())}.",
            "[lavoro]\n<work_for_dedalo>\n" + lavoro.strip() + "\n</work_for_dedalo>",
        ))
    biblioteca_testo = "\n".join(
        f"- {voce['chiave']} ({voce['quando']}): {voce['testo']}"
        for voce in biblioteca.voci_attive()
    )
    return "\n\n".join((
        _ISTRUZIONE_DEMIURGO_PROMPT_DEDALO,
        "<library>\n" + biblioteca_testo + "\n</library>",
        "<tools>\n" + _catalogo_strumenti("dedalo") + "\n</tools>",
        _ESEMPIO_DEMIURGO_PROMPT_DEDALO,
        # skill prompt, regole 1-2: i dati fra tag, il compito vero per ultimo.
        "[lavoro]\n<work_for_dedalo>\n" + lavoro.strip() + "\n</work_for_dedalo>",
        _CHIUSURA_DEMIURGO_PROMPT_DEDALO,
    ))


def _con_richiesta_precedente(richiesta: str, precedente: str | None) -> str:
    """La richiesta in corso preceduta da quella prima, senza i vecchi listati.

    11/10: al ritento Dedalo fresco aveva errori e file ma non il
    testo dell'esercizio, che il nudo ha nella conversazione; cercava i test nascosti
    3 volte su 3 (282k token contro 6k del nudo). Solo i listati dei file sono vecchi:
    esempi e risultati attesi nei fence restano parte della richiesta.
    """
    def sostituisci_listato(blocco: re.Match[str]) -> str:
        prima_del_blocco = blocco.string[:blocco.start()].rstrip().rsplit("\n", 1)[-1]
        # Solo un percorso esplicito su una riga propria: la prosa prima di un
        # esempio non basta a dichiararlo file. Riconosce anche i percorsi Windows.
        percorso = prima_del_blocco.strip().strip("*`\"'").removesuffix(":")
        if re.fullmatch(r"(?:[A-Za-z]:[\\/])?[\w./\\-]+\.[\w-]+", percorso):
            return "[file content omitted: the current content is below]"
        return blocco.group()

    # Un fence intermedio interrompe il listato: se manca una chiusura su riga
    # propria, conserviamo il testo anziche' cancellare anche le istruzioni dopo.
    prima = re.sub(
        r"^[ \t]*```[^\n`]*\n(?:(?!```).)*?^[ \t]*```[ \t]*\r?(?=\n|$)",
        sostituisci_listato, precedente or "", flags=re.S | re.M,
    ).strip()
    if not prima:
        return richiesta
    return f"[the previous request in this conversation]\n{prima}\n\n[the request now]\n{richiesta}"


_ERRORE_COMPILATORE = re.compile(r"^(\S+?):(\d+):\d+: (?:fatal )?error:")
_RIGA_CITATA = re.compile(r"^\s*(\d+) \| (.*\S)")
_LETTERALE_STRINGA = re.compile(r'"((?:[^"\\\n]|\\.)+)"')
_ERRORE_MEMBRO_MANCANTE = re.compile(
    r"error: '.*?\b(?P<classe>[A-Za-z_]\w*)' has no member named '(?P<membro>[A-Za-z_]\w*)'"
)
_ERRORE_CHIAMATA_MEMBRO = re.compile(
    r"error: no matching function for call to '.*?\b(?P<classe>[A-Za-z_]\w*)::"
    r"(?P<membro>[A-Za-z_]\w*\([^']*?\)(?:\s+const)?)'"
)
_ERRORE_OPERATORE_OPERANDI = re.compile(
    r"error: no match for '(?P<operatore>operator[+*/%-])' "
    r"\(operand types are '(?P<sinistra>[^']+)' and '(?P<destra>[^']+)'\)"
)
_ERRORE_NOME_NON_DICHIARATO = re.compile(
    r"error: '(?P<nome>[A-Za-z_]\w*)' is not a member of '(?P<spazio>[A-Za-z_][\w:]*)'"
    r"(?:; did you mean '(?P<suggerito>[A-Za-z_]\w*)')?"
)


def _tipo_compilatore_breve(tipo: str) -> str:
    pulito = re.sub(r"\b(?:const|class|struct|enum)\b", "", tipo)
    pulito = re.sub(r"\s+", " ", pulito).strip(" &*")
    return pulito.rsplit("::", 1)[-1] if "::" in pulito else pulito


def _api_dagli_errori_compilatore(richiesta: str, massimo: int = 20) -> list[str]:
    fatti: list[str] = []
    for riga in richiesta.splitlines():
        if match := _ERRORE_MEMBRO_MANCANTE.search(riga):
            fatti.append(f"{match.group('classe')}::{match.group('membro')}")
            continue
        if match := _ERRORE_CHIAMATA_MEMBRO.search(riga):
            fatti.append(f"{match.group('classe')}::{match.group('membro')}")
            continue
        if match := _ERRORE_NOME_NON_DICHIARATO.search(riga):
            nome, spazio, suggerito = match.group("nome", "spazio", "suggerito")
            fatto = f"{spazio}::{nome} is used by the calling code and is not declared"
            if suggerito:
                fatto += (
                    f"; the compiler's suggestion '{suggerito}' is a different name from the one used, "
                    f"the calling code spells the name `{nome}` (exact letters and case)"
                )
            fatti.append(fatto)
            continue
        if match := _ERRORE_OPERATORE_OPERANDI.search(riga):
            sinistra = _tipo_compilatore_breve(match.group("sinistra"))
            destra = _tipo_compilatore_breve(match.group("destra"))
            fatti.append(f"{sinistra} {match.group('operatore')} {destra}")
    return list(dict.fromkeys(fatti))[:massimo]


def _uscita_di_errori(testo: str, tetto: int = 4000) -> str:
    """Le righe dell'uscita vera di test/compilatore dentro una richiesta, col contorno."""
    righe = (testo or "").splitlines()
    trovate = [i for i, riga in enumerate(righe) if _USCITA_DI_ERRORI.search(riga)]
    if not trovate:
        return ""
    return "\n".join(righe[max(0, trovate[0] - 20):trovate[-1] + 5])[-tetto:]


def _errore_di_build_nella_richiesta(testo: str) -> bool:
    """18/11: senza tetto. Dopo l'errore gcc stampa migliaia di `note:` e la coda
    di 4000 caratteri non conteneva piu' la riga `file:N:M: error:`."""
    from kairos.extensions.observability import dedalo_esecuzioni

    return dedalo_esecuzioni.errore_di_build(_uscita_di_errori(testo, tetto=len(testo or "")))


_CHIAMATA_DI_MEMBRO = re.compile(r"(?:\.|->)\s*([A-Za-z_]\w*)\s*\(")
# Citazioni per Dedalo: abbastanza per tutti i chiamanti di un esercizio (#463: 99),
# ma un log con migliaia di errori a cascata non deve gonfiare il compito.
_TETTO_CITAZIONI_DEDALO = 150


def _chiamate_dagli_errori(richiesta: str, massimo: int | None = 20, file_testo: str = "") -> str:
    """Le righe di codice che gli errori del compilatore citano, una volta ciascuna.

    12/10 cpp-calcolo numerico: gli errori citavano `5.0 * c` e `4.0 - c`, il check di
    Dedalo provava solo `c1 + c2`, passava, e la consegna non compilava coi test.
    Formato gcc/clang/rustc: `file:N:M: error: ...` seguito da `  N | codice`.
    Con massimo=None conserviamo tutte le citazioni: nelle richieste voluminose
    la vista dell'originale può nascondere i chiamanti oltre gli errori a cascata.
    Il riepilogo parziale predefinito resta disponibile agli altri chiamanti.
    """
    righe: dict[tuple[str, str], str] = {}
    api = _api_dagli_errori_compilatore(richiesta, massimo=20 if massimo is None else massimo)
    atteso: tuple[str, str] | None = None
    for riga in richiesta.splitlines():
        if testa := _ERRORE_COMPILATORE.match(riga):
            atteso = (testa.group(1).replace("\\", "/").rsplit("/", 1)[-1], testa.group(2))
        elif atteso and (citata := _RIGA_CITATA.match(riga)) and citata.group(1) == atteso[1]:
            righe.setdefault(atteso, citata.group(2).strip())
            atteso = None
    if not righe and not api:
        return ""
    pezzi: list[str] = []
    if righe:
        elenco = "\n".join(f"{f}:{n}: {codice}" for (f, n), codice in list(righe.items())[:massimo])
        if massimo is not None and len(righe) > massimo:
            elenco += f"\n(+{len(righe) - massimo} more calls quoted in the errors, not listed)"
        pezzi.append(elenco)
        # Conserviamo anche i valori oltre il tetto, dentro la loro espressione:
        # in f(g("x")) la stringa è argomento di g, non necessariamente di f.
        # I letterali già visibili non richiedono un secondo elenco separato.
        visibili = {
            m.group(1) for codice in list(righe.values())[:massimo]
            for m in _LETTERALE_STRINGA.finditer(codice)
        }
        contesti: dict[str, str] = {}
        for codice in righe.values():
            for match in _LETTERALE_STRINGA.finditer(codice):
                contesti.setdefault(match.group(1), codice)
        aggiuntive = list(dict.fromkeys(
            contesto for letterale, contesto in list(contesti.items())[:40]
            if letterale not in visibili
        ))
        if aggiuntive:
            pezzi.append(
                "[additional quoted source lines containing string literals]\n"
                + "\n".join(aggiuntive)
            )
    if righe and file_testo:
        # Le chiamate si leggono da TUTTE le righe citate: se il nome non compare in nessun
        # file nominato, il compilatore lo dira' solo dopo che il resto compila.
        chiamati = dict.fromkeys(
            nome for codice in righe.values() for nome in _CHIAMATA_DI_MEMBRO.findall(codice)
        )
        mancanti = [n for n in chiamati if not re.search(rf"\b{n}\b", file_testo)]
        if mancanti:
            pezzi.append(
                "[members the calling code uses that none of your files mentions]\n"
                + ", ".join(mancanti)
            )
    if api:
        pezzi.append("[compiler API facts]\n" + "\n".join(api))
    return (
        "[calls quoted in the errors]\n"
        "This is the code that uses yours, as the errors quote it (file:line). "
        "Your check program contains these same calls, so it fails where they fail:\n"
        + "\n".join(pezzi)
    )


def _appunto_fermata(risposta: str | None) -> str:
    """Il motivo dello stop di Dedalo fresco e cio' che il motore gli accoda sotto.

    `(.+)` si fermava alla riga del motivo; l'elenco dei comandi gia'
    eseguiti (daimon.riassunto_lavoro_fermato) sta sulle righe dopo e il giro seguente rifaceva
    l'esplorazione da `ls -la`, tre volte, fino a «finestra piena».
    """
    from kairos.core.daimon import LAVORO_INTERROTTO

    # The recap bounds itself (`riassunto_lavoro_fermato`); a cut here would drop the newest output.
    fermato = re.search(re.escape(LAVORO_INTERROTTO) + r"(.+)", risposta or "", re.S)
    return fermato.group(1).strip() if fermato else ""


def _con_letture_precedenti(compito: str) -> str:
    """Il compito del Dedalo fresco con cio' che i Dedalo prima di lui hanno gia' letto."""
    from kairos.core.daimon import letture_per_dedalo_nuovo

    return _unisci(compito, letture_per_dedalo_nuovo(compito), "\n\n")


def _annota_storia_dedalo(titolo: str, testo: str) -> None:
    from kairos.core.daimon import _annota_storia

    _annota_storia(titolo, testo)


def _compito_dedalo_con_storia(
    richiesta: str, file_nominati: str, appunto_ciclope: str, fatti_riavvio: str, avviso_riapertura: str,
) -> str:
    """Fresh Dedalo's task with the history file (prototype, KAIROS_DEDALO_STORIA_FILE).

    What a fresh Dedalo used to receive as a summary (previous reads, the Ciclope's stop note, the
    restart reason and diff) goes to the history file, uncut. The task keeps the request verbatim,
    the files it names, the mechanical reopening notice and one line naming the file.
    """
    from kairos.extensions.daimones.core.dedalo import storia_file

    storia_file.annota_richiesta(richiesta)
    if appunto_ciclope:
        storia_file.annota("Ciclope stopped the previous Dedalo", appunto_ciclope)
    if fatti_riavvio:
        storia_file.annota("Why this Dedalo was restarted", fatti_riavvio)
    riga = storia_file.riga_prompt()
    if not riga:
        # No project known yet (no fixed destination): the summary path stays as it was.
        return _unisci(
            _con_letture_precedenti(_unisci(
                _unisci(richiesta, f"[ciclope] The previous Dedalo was stopped: {appunto_ciclope}"
                        if appunto_ciclope else "", "\n\n"),
                file_nominati, "\n\n",
            )),
            _unisci(fatti_riavvio, avviso_riapertura, "\n\n"), "\n\n",
        )
    return _unisci(_unisci(_unisci(richiesta, file_nominati, "\n\n"), avviso_riapertura, "\n\n"),
                   riga, "\n\n")


_TETTO_MOTIVO_RIAVVIO = 3000
_TETTO_RIGHE_DIFF_RIAVVIO = 150


def _fatti_del_riavvio(motivo: str | None, *, con_motivo: bool = True) -> str:
    """Per-cycle facts for a Dedalo restarted by a verdict: its reason verbatim and the turn's diff.

    the reason reached only the Demiurgo, which rewrote it as a
    generic HOW (0 of 24 restarts carried it); the previous cycle's change looked like original code.
    """
    if motivo is None:
        return ""
    from kairos.extensions.observability import dedalo_esecuzioni

    motivo = motivo.strip() or "no reason given"
    if len(motivo) > _TETTO_MOTIVO_RIAVVIO:
        motivo = motivo[:_TETTO_MOTIVO_RIAVVIO] + f" ... ({len(motivo) - _TETTO_MOTIVO_RIAVVIO} more characters)"
    fatti = (
        f"[engine] previous verdict: NOT DONE — reason, verbatim:\n<verdict_reason>\n{motivo}\n</verdict_reason>"
        if con_motivo else ""
    )
    diff = dedalo_esecuzioni.diff_dall_inizio_turno(_TETTO_RIGHE_DIFF_RIAVVIO)
    if diff:
        fatti += (
            "\n\n[engine] changes already made in this turn by previous cycles (git diff from the turn's "
            "starting state; the current files include them, they are not the original code):\n"
            f"<changes_so_far>\n{diff}\n</changes_so_far>"
        )
    return fatti


def _con_verdetto_aperto(nome: str, motivo_riavvio: str | None, compito: str) -> str:
    """A Dedalo task carries the still-open NOT DONE verdict, whatever path started it.

    after a held delivery the turn restarted from
    the Demiurge, whose handoff («the user's request, word for word») dropped the objection; the
    first Dedalo of that turn retried the same delivery without knowing what was refused. A verdict
    restart already carries its reason (`_fatti_del_riavvio`), and a task that already quotes the
    reason is left as it is.
    """
    if nome.casefold() != "dedalo":
        return compito
    if motivo_riavvio is not None:
        # Fresh tasks already carry these facts; resumed tasks need the diff
        # before the daimon prompt, with the closing objection quoted only once.
        if "<verdict_reason>" not in compito:
            motivo_presente = bool(motivo_riavvio.strip()) and (
                " ".join(motivo_riavvio.split()) in " ".join(compito.split())
            )
            return _unisci(_fatti_del_riavvio(motivo_riavvio, con_motivo=not motivo_presente), compito, "\n\n")
        return compito
    from kairos.extensions.observability import dedalo_esecuzioni

    motivo = dedalo_esecuzioni.verdetto_non_fatto()
    if not (motivo or "").strip() or " ".join(motivo.split()) in " ".join(compito.split()):
        return compito
    # The correction that closes this instruction may already state the reason.
    correzione = guardia_uscita.stato_estensioni().get("completion_gap", "")
    return _unisci(compito, _fatti_del_riavvio(
        motivo, con_motivo=" ".join(motivo.split()) not in " ".join(correzione.split())), "\n\n")


def _file_nominati_per_dedalo(richiesta: str) -> str:
    """I file nominati dalla richiesta, col contenuto attuale (R8): una volta, invece dei `cat`."""
    import importlib

    try:
        dedalo_mod = importlib.import_module("kairos.extensions.daimones.core.dedalo.dedalo")
        allegati = dedalo_mod.file_nominati_nella_richiesta(richiesta)
    except Exception:
        logger.debug("file nominati non allegati", exc_info=True)
        return ""
    return "[current content of the files named in the request]\n" + allegati if allegati else ""


def _stesura_richiede_lettura(richiesta: str, materiale: str) -> bool:
    """Un progetto esistente senza sorgenti disponibili richiede prima gli strumenti."""
    import importlib

    dedalo = importlib.import_module("kairos.extensions.daimones.core.dedalo.dedalo")
    progetto = dedalo._progetto_della_richiesta(richiesta)
    if not progetto:
        return False
    cartella = dedalo._safe_path(progetto)
    if not cartella.is_dir():
        return False
    forniti = [percorso.replace("\\", "/") for percorso, _contenuto in dedalo._file_in_testo(materiale)]
    # I path assoluti del progetto diventano relativi prima del parser comune.
    relativa = richiesta.replace("\\", "/").replace(cartella.as_posix() + "/", "")
    citati = dedalo._righe_citate(relativa)
    # Un riproduttore fornito non copre gli altri sorgenti citati dal guasto.
    return not (citati and forniti and all(
        any(percorso == nome or percorso.endswith("/" + nome) for percorso in forniti)
        for nome in citati
    ))


# 18/11 (gara 33875886): l'errore vero sta DENTRO la
# richiesta, quindi e' di prima del lavoro di Dedalo. Il Demiurgo lo leggeva come lo stato di adesso
# («the build of the actual project failed because X is not declared») e bocciava un lavoro con la
# verifica riuscita; la bocciatura riporta il progetto allo snapshot e il fix giusto andava perso.
_ERRORI_DELLA_RICHIESTA_SONO_DI_PRIMA = (
    "[note] The errors quoted in the request come from the code as it was BEFORE Dedalo's work: "
    "they say what was wrong then, not what the code does now. Judge the code as it is now only "
    "from the signals below, which come from after his edits. Do not fail his work because those "
    "errors exist; fail it only for a failure, a missing change or an empty check that the "
    "signals show."
)


def _materiale_demiurgo_verifica(richiesta: str, prompt_precedente: str, risultato_dedalo: str) -> str:
    """La verifica: system (compito) + [lavoro] richiesta, prompt dato, segnali, chiusura."""
    nota = (_ERRORI_DELLA_RICHIESTA_SONO_DI_PRIMA,) if _USCITA_DI_ERRORI.search(richiesta or "") else ()
    return "\n\n".join((
        _VERIFICA_DEMIURGO,
        "[lavoro]\n<request_for_dedalo>\n" + richiesta + "\n</request_for_dedalo>",
        *nota,
        "[demiurgo] prompt precedente dato a dedalo:\n" + (prompt_precedente or "(nessuno)"),
        "[dedalo] risultato e segnali:\n" + risultato_dedalo,
        _CHIUSURA_DEMIURGO_VERIFICA,
    ))


def _non_verificabile_locale_da_solo(segnale: str, motivo: str = "") -> bool:
    """Una prova locale che non ha eseguito test non e' un fallimento da correggere."""
    if _prova_fermata_dalla_rete(segnale or ""):
        # La rete non assolve una modifica che il verificatore dice mancante.
        return not motivo or bool(
            _prova_fermata_dalla_rete(motivo)
            and not re.search(
                r"(?i)\bno (?:fix|changes?|implementation)\b|\b(?:not|never) (?:implemented|written)\b|"
                r"\bmissing (?:implementation|changes?)\b", motivo,
            )
        )
    testo = segnale
    if not _TEST_NON_VERIFICABILE_LOCALE.search(testo or ""):
        return False
    if re.search(r"(?im)^exit_code\s*=\s*[1-9]\d*\b", segnale or ""):
        return False
    motivo_basso = (motivo or "").casefold()
    if motivo_basso and not _TEST_NON_VERIFICABILE_LOCALE.search(motivo_basso):
        return False
    return True


def _salta_verifica_demiurgo_locale(segnale: str) -> bool:
    """True se il segnale dice solo che i test locali non sono disponibili."""
    return _non_verificabile_locale_da_solo(segnale)


def _prompt_dedalo_ripiego() -> str:
    from kairos.extensions.daimones.core.demiurgo import biblioteca

    base = {"ruolo", "firme", "risultato"}
    return "\n".join(
        str(voce["testo"]).strip()
        for voce in biblioteca.voci_attive()
        if voce.get("chiave") in base and str(voce.get("testo") or "").strip()
    )


def _dedalo_scrive_prompt_acceso() -> bool:
    return (
        getattr(config, "DEMIURGO_CORREGGE_DEDALO", False)
        and getattr(config, "DEMIURGO_SCRIVE_PROMPT", False)
    )


def _segnale_chiede_correzione(segnale: str) -> bool:
    basso = segnale.casefold()
    if "execution verification: unverified" in basso:
        return True
    if "local checks unverified:" in basso:
        return True
    if "local check omits explicit input/output examples:" in basso:
        return True
    if _segnale_api_cambiata(segnale):
        return True
    if "empty tests: yes" in basso:
        return True
    if "files changed: none" in basso:
        return True
    if "never run" in basso:
        return True
    if "run with failing tool: yes" in basso:
        return True
    if "successful tools: none" in basso:
        return True
    # R13: una run senza tool call e' lavoro solo descritto, non lavoro fatto.
    if config.DEMIURGO_CORREGGE_DEDALO and "tools in last run: none" in basso:
        return True
    for trovato in re.finditer(r"exit_code\s*=\s*(-?\d+)", basso):
        if trovato.group(1) != "0":
            return True
    return False


def _segnale_api_cambiata(segnale: str) -> bool:
    basso = segnale.casefold()
    return "firma cambiata" in basso or "nomi tolti" in basso


def _valori_local_checks_non_fondati(segnale: str) -> list[str]:
    for riga in (segnale or "").splitlines():
        if riga.casefold().startswith("local checks unverified:"):
            valori = riga.split(":", 1)[1]
            return [
                v.strip(" `")
                for v in valori.replace(" (+", ", (+").split(",")
                if v.strip(" `") and not v.strip().startswith("(+")
            ]
    return []


def _gate_fatto_daimon(
    *,
    richiesta: str,
    segnale: str,
    valori: list[str],
) -> dict[str, object]:
    from kairos.core import registries

    return registries.run_hooks(
        "daimon_fatto_gate",
        {
            "richiesta": richiesta,
            "segnale": segnale,
            "valori": valori,
            "stato": guardia_uscita.stato_estensioni(),
            "fondato": True,
            "dettaglio": "",
            "fatto": "",
            "stop": False,
        },
        None,
    )


#: La mano alzata dell'orientamento: «non serve uno specialista, rispondi tu, D».
#: Decisione dell'admin del 01/10: chi legge la richiesta non risponde mai
#: all'utente; la risposta la scrive sempre D, l'unico che e' Kairos.
_RISPONDI = re.compile(r"^[*_]*(?-i:ANSWER)[*_]*:[*_]*[ \t]*(.*)$", re.MULTILINE | re.DOTALL)

#: Fence di codice nei risultati C: a D non servono (gia' su disco).
_FENCE_CODICE_CORPO = re.compile(r"```(?:[\w+-]*)\n.*?```", re.DOTALL)
_FILE_SCRITTO_RIGA = re.compile(
    r"^.*\b(?:file (?:scritto|scritti|written)|files written):\s*(.+)$",
    re.IGNORECASE | re.MULTILINE,
)
#: Segnali utili a D senza il corpo del file.
_SEGNALE_PER_D = re.compile(
    r"(file (?:scritto|scritti|written):|files written:|^\s*PASS\b|^\s*FAIL\b|\bok\t|ESITO:|(?-i:OUTCOME):|exit_code|"
    r"tests? pass|NESSUN TEST|NO TESTS RUN|error:)",
    re.IGNORECASE | re.MULTILINE,
)


def _comprimi_contributo_dedalo(blocco: str) -> str:
    """Toglie dal risultato Dedalo il codice gia' scritto su file.

    TOKEN_NOTTE §2 (D 460k): D riceveva `package …` intero e lo risputava.
    Bastano path + esito; il contenuto e' sul disco.
    """
    if "```" not in blocco:
        return blocco
    files = [
        pezzo.strip()
        for m in _FILE_SCRITTO_RIGA.finditer(blocco)
        for pezzo in m.group(1).split(",")
        if pezzo.strip()
    ]
    senza_fence = _FENCE_CODICE_CORPO.sub(
        lambda m: f"[code already in file, {len(m.group(0))} characters]",
        blocco,
    )
    segnali = [
        riga for riga in senza_fence.splitlines()
        if _SEGNALE_PER_D.search(riga) and "```" not in riga
    ]
    # Solo prosa breve prima del primo stub fence (mai il corpo del file).
    testa = senza_fence.split("[code already in file", 1)[0][:500].rstrip()
    pezzi = [testa]
    if segnali:
        visti: set[str] = set()
        unici = []
        for riga in segnali:
            if riga in visti:
                continue
            visti.add(riga)
            unici.append(riga)
        pezzi.append("\n".join(unici[:16]))
    if files:
        pezzi.append("files written: " + ", ".join(dict.fromkeys(files)))
    pezzi.append(
        "[code already written to file — do not print it again; give only the paths "
        "and the outcome of the check]"
    )
    return "\n".join(p for p in pezzi if p)


#: Blocco `[dedalo]…` fino al prossimo `[nome]` di attribuzione o fine stringa.
#: Non si spezza su `\n\n`: le fence di codice hanno righe vuote in mezzo.
_BLOCCO_DEDALO = re.compile(
    r"\[dedalo\].*?(?=\n\[[a-zA-Z][^\]\n]{0,40}\]|\Z)",
    re.DOTALL,
)


def _c_per_d(prompt_c: str, *, separatore: str) -> str:
    """Materiale C visto da D: risultati senza ristampa del codice su file."""
    if not prompt_c:
        return ""
    # The judge's order to the worker never reaches D: cut it up to the next daimon's shell.
    prompt_c = re.sub(_COMPITO_GIUDICE + r"(?s:.*?)(?=" + re.escape(separatore) + r"\[|\Z)", "", prompt_c)
    if "```" not in prompt_c and "[dedalo]" not in prompt_c:
        return prompt_c

    def _uno(m: re.Match[str]) -> str:
        return _comprimi_contributo_dedalo(m.group(0))

    out = _BLOCCO_DEDALO.sub(_uno, prompt_c)
    # Fence rimaste fuori da un blocco [dedalo] (es. risultato ciclo grezzo).
    if "```" in out:
        out = _FENCE_CODICE_CORPO.sub(
            lambda m: f"[code already in file, {len(m.group(0))} characters]",
            out,
        )
    return out


def _structured_lines(text: str) -> list[str]:
    """Deliverable-shaped lines: parsable JSON objects, table rows, lines inside fenced blocks."""
    lines, fenced = [], False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if line.startswith("```"):
            fenced = not fenced
            continue
        if not line:
            continue
        if fenced or (line.startswith("|") and line.endswith("|")):
            lines.append(line)
        elif line.startswith("{") and line.endswith("}"):
            try:
                json.loads(line)
            except ValueError:
                continue
            lines.append(line)
    return lines


def _dropped_deliverable(notes: str, answer: str) -> tuple[list[str], int]:
    """Structured lines of the notes missing from the answer, and how many it kept.

    Only when the notes ARE a deliverable (at least 3 structured lines, and at least half of the
    non-empty lines): a snippet inside prose notes may be summarised. Empty list = nothing dropped.
    """
    lines = _structured_lines(notes)
    non_empty = [r for r in (notes or "").splitlines() if r.strip() and not r.strip().startswith("```")]
    if len(lines) < 3 or 2 * len(lines) < len(non_empty):
        return [], len(lines)
    missing = [r for r in lines if r not in (answer or "")]
    kept = len(lines) - len(missing)
    return (missing if 2 * kept < len(lines) else []), kept


def _missing_deliverable(notes: str, answer: str) -> str:
    """The notes' deliverable units missing from the answer, verbatim.

    A fenced block is one unit, kept whole with its fences and indentation (code stripped of
    either no longer runs); a JSON line or table row is a unit on its own. Notes cut off inside a
    block still deliver what they contain, with the fence closed so the text after it stays readable.
    """
    units, block = [], None
    for raw in (notes or "").splitlines():
        if raw.strip().startswith("```"):
            if block is None:
                block = [raw]
            else:
                block.append(raw)
                units.append("\n".join(block))
                block = None
        elif block is not None:
            block.append(raw)
        elif _structured_lines(raw):
            units.append(raw.strip())
    missing = [u for u in units if u not in (answer or "")]
    if block is not None and _structured_lines("\n".join(block)) and "\n".join(block) not in (answer or ""):
        missing.append("\n".join([*block, "```"]))
    return "\n".join(missing)


def _appunti_per_d(risposta: str) -> str:
    """Cio' che l'orientamento lascia a D: gli appunti dopo RISPONDI:, o tutto."""
    trovato = _RISPONDI.search(risposta or "")
    appunti = (trovato.group(1) if trovato else (risposta or "")).strip()
    # «nothing» e' la parola che l'istruzione chiede quando non c'e' niente da dire: non e' un appunto.
    return "" if appunti.strip(" .\"'«»*`").lower() == "nothing" else appunti


def _istruzione_orientamento(richiesta: str, *, risponde_d: bool = False) -> str:
    """Istruzione di turno per l'orientamento L1, con richiamo della richiesta."""
    if risponde_d:
        return (
            f"The user's request: «{richiesta}»\n"
            # Scatola nera 01/10, external-task: 4 aperture su 5 passano a dedalo con
            # questa riga, invece di RISPONDI o di usare da se' i suoi strumenti.
            "Writing, fixing or testing code or files in a project is not something "
            "you do: it ALWAYS needs a specialist (HANDOFF).\n"
            "If one of the specialists listed above is needed to satisfy it, write "
            "only the line:\n"
            "HANDOFF <name>: <what they must do>\n"
            "If no specialist is needed do NOT write the answer: whoever talks to the "
            "user writes it. Write only the line:\n"
            "ANSWER: <what they need to know to answer: facts found, calculations "
            "done; nothing if not needed>"
        )
    if not richiesta:
        return (
            "Answer this request from the user.\n"
            "If one of the specialists listed above is needed to satisfy it, do NOT "
            "answer and write only the line:\n"
            "HANDOFF <name>: <what they must do>"
        )
    return (
        f"Answer this request from the user: «{richiesta}»\n"
        "If one of the specialists listed above is needed to satisfy it, do NOT "
        "answer and write only the line:\n"
        "HANDOFF <name>: <what they must do>"
    )


def _handoff_da_d(specialisti: Sequence[str]) -> str:
    """Il passaggio a uno specialista per D quando l'orientamento e' saltato."""
    return (
        f"If the request needs one of these specialists ({', '.join(specialisti)}), do NOT answer: "
        "write only the line:\nHANDOFF <name>: <what they must do>"
    )


def _istruzione_finale(richiesta: str) -> str:
    """Istruzione di turno per il guscio D, con richiamo della richiesta."""
    if not richiesta:
        return "Answer the user."
    # 17/10, GAIA rigiocate: il modello risponde nella lingua delle istruzioni, non in quella della domanda, anche
    # con «rispondi nella lingua della richiesta». La lingua la riconosce il codice e la dice qui, in fondo.
    # Anche la forma chiesta («solo il numero», «chiudi con …») sta qui: nel compito, in mezzo, 3 risposte su 20 la
    # perdevano (GAIA rigiocate, 17/10).
    lingua = _lingua_richiesta(richiesta) or "English"
    return (f"Answer the user's request: «{richiesta}»\n"
            "If the request says how the answer must end or look, end it exactly that way.\n"
            f"The request is in {lingua}: write your whole answer in {lingua}.")


# ponytail: solo italiano e inglese, le due lingue di Kairos oggi; con una terza serve un rilevatore vero.
_FUNZIONALI_EN = frozenset(
    "the an of to on at for by with from and or is are was were be been what who which how when where why does did "
    "this that these those it its you your my his her their have has had will would can could should not".split())
_FUNZIONALI_IT = frozenset(
    "il lo la gli le un una uno di da del della dei delle che chi come cosa per con su tra fra non sono era mi ti "
    "ci si ho hai ha questo questa quello quella perche quando dove quanto quanti".split())


#: Codice e citazioni non dicono in che lingua parla chi scrive.
_NON_PROSA = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`|\"[^\"\n]*\"|«[^»\n]*»", re.DOTALL)


def _lingua_chiara(testo: str) -> str:
    """«English»/«Italian» se le parole funzionali di una lingua sono almeno 2 e oltre il doppio dell'altra, se no ''."""
    parole = re.findall(r"[a-zà-ù']+", _NON_PROSA.sub(" ", testo or "").lower())
    en = sum(p in _FUNZIONALI_EN for p in parole)
    it = sum(p in _FUNZIONALI_IT for p in parole)
    if en >= 2 and en > 2 * it:
        return "English"
    if it >= 2 and it > 2 * en:
        return "Italian"
    return ""


def _lingua_richiesta(richiesta: str) -> str:
    """La lingua esplicitamente chiesta prevale sul conteggio della prosa."""
    # Client policy is not the incoming user's prose or language preference.
    if richiesta.startswith("<client_instructions>") and "</client_instructions>" in richiesta:
        richiesta = richiesta.split("</client_instructions>", 1)[1]
    esplicite = re.findall(
        r"\b(?:answer|respond|reply|write|record_answer|scrivi(?:mi)?|scrivete|scriva|rispondi(?:mi)?|rispondete|risponda)\s+(?:\w+\s+){0,4}?(?:in\s+)(english|italian|inglese|italiano)\b",
        _NON_PROSA.sub(" ", richiesta), re.IGNORECASE,
    )
    if esplicite:
        return "English" if esplicite[-1].lower() in {"english", "inglese"} else "Italian"
    return _lingua_chiara(richiesta)


def _correzione_lingua(richiesta: str, risposta: str) -> str:
    """Il fatto per D quando la sua risposta e' chiaramente in un'altra lingua della richiesta, se no ''."""
    chiesta, scritta = _lingua_richiesta(richiesta), _lingua_chiara(risposta)
    if not chiesta or not scritta or chiesta == scritta:
        return ""
    return (f"[engine] A first answer to this request came out in {scritta}, but the request is in {chiesta}: "
            f"write your whole answer in {chiesta}.")


_TRADUZIONE = ("Translate the text between the markers into {lingua}. Keep code, file paths, identifiers, "
               "numbers and Markdown exactly as they are. Write only the translation.")


def _traduci_risposta(risposta: str, lingua: str) -> str:
    """La risposta di D nella lingua della richiesta quando D, rifatto col fatto, resta nell'altra.

    il profilo del banco diceva «Rispondi in italiano», la richiesta era
    in inglese; D rifatto col fatto in coda ha risposto di nuovo in italiano (temperatura 0, stessa
    risposta) e l'utente riceveva solo «I couldn't produce the answer…». Il contenuto c'e': si traduce.
    """
    from kairos.core import llm

    try:
        testo, _ = llm.complete_role(
            "local", f"<<<\n{risposta}\n>>>", _TRADUZIONE.format(lingua=lingua),
            max_tokens=max(1024, len(risposta)),
            valida=lambda t: _lingua_chiara(t) in ("", lingua),
        )
    except Exception:  # noqa: BLE001 - il ripiego della lingua non deve far perdere il turno
        testo = ""
    testo = (testo or "").strip().removeprefix("<<<").removesuffix(">>>").strip()
    if testo and _lingua_chiara(testo) in ("", lingua):
        return testo
    return risposta


# Past the corrective-cycle cap the stored verdict keeps the judge's task for the next worker round.
_COMPITO_NEL_VERDETTO = "Next step for the worker: "


# The judge's order to the worker: the raw verdict field, or the line the stored verdict carries.
_COMPITO_GIUDICE = r"(?m)^(?:DEDALO_TASK:|" + re.escape(_COMPITO_NEL_VERDETTO) + ")"


def _senza_compito(reason: str) -> str:
    """The verdict without the judge's order to the worker: that order never reaches D or the user."""
    return re.split(_COMPITO_GIUDICE, reason)[0].strip()


def _ricorda_verdetto(esito: str, motivo: str) -> None:
    """L'ultimo giudizio sul lavoro di Dedalo, per la consegna onesta di D."""
    from kairos.extensions.observability import dedalo_esecuzioni

    dedalo_esecuzioni.ricorda_verdetto(esito, motivo)


def _client_probe(command: str) -> str | None:
    """Run one shell command on the client's single command tool; None when there is none."""
    bridge = client_tools.active()
    if bridge is None:
        return None
    candidates = [(t['function']['name'], key) for t in bridge.tools
                  for key, spec in (t['function'].get('parameters', {}).get('properties') or {}).items()
                  if spec.get('type') == 'string' and (key in {'command', 'cmd'}
                      or 'command' in spec.get('description', '').lower())]
    if bridge.terminal_contract is not None:
        candidates = [bridge.terminal_contract[:2]]
    if len(candidates) != 1:
        return None
    name, key = candidates[0]
    # Every probe is POSIX sh; a PowerShell/cmd client gets none and the caller's fallback applies.
    if not client_tools.posix_shell_tool(
            next((t['function'] for t in bridge.tools if t['function']['name'] == name), None)):
        return None
    calls_before = bridge.completed_calls
    output = bridge.call(name, {**bridge.last_arguments.get(name, {}), key: command}, observation=True)
    bridge.completion_state['completion_probe_calls'] = (
        bridge.completion_state.get('completion_probe_calls', 0)
        + bridge.completed_calls - calls_before)
    return str(output)


def _test_del_repo_misurati() -> str:
    """T1 (cure B): the engine's repository test measurement after a round that edited the source without running them."""
    if client_tools.active() is None:
        return ""
    from kairos.core.verifica_completamento import worker_test_fact

    return worker_test_fact()


def _completion_facts() -> str:
    """Recorded facts for the completion judge: changed pre-existing test lines and regressions."""
    from kairos.core.executed_lines import unexecuted_change_fact
    from kairos.core.verifica_completamento import (
        TEST_DIFF_PROBE, judge_test_facts, regression_fact, removed_check_fact, stato_riproduzione, test_edit_fact)

    turn = guardia_uscita.stato_estensioni()
    bridge = client_tools.active()
    # Without a repository the test diff is empty too: the probe is not sent again.
    turn['completion_test_diff'] = ('' if bridge is not None and bridge.completion_state.get('no_repository')
                                    else client_tools.cached_diff_probe(TEST_DIFF_PROBE) or '')
    history = turn.get('completion_history', [])
    # After the test diff probe: an unchanged tree reuses the engine's test measurement.
    # A check that executes no changed line (cure C) is stated there too, so it is not cited as proof.
    turn['engine_test_facts'] = '\n'.join(filter(None, (judge_test_facts(), unexecuted_change_fact(history))))
    facts = [turn['engine_test_facts'], test_edit_fact(turn['completion_test_diff']), regression_fact(history),
             removed_check_fact(history, turn['completion_test_diff']), stato_riproduzione().get('red_run_evidence', '')]
    return ''.join('\n' + fact.strip() for fact in facts if fact)


def _requirement_review(request: str) -> str:
    """Requirements, recorded results and the delivered diff for the completion judge."""
    from kairos.core.proof_runs import requirement_proof_review
    from kairos.core.verifica_completamento import delivery_diff, measure_repository_tests, requirement_review

    turn = guardia_uscita.stato_estensioni()
    # _completion_gap reads this same diff: its D numbers are the ones the judge was shown.
    turn['delivery_diff'] = delivery_diff()[0]
    history = turn.get('completion_history', [])
    # Measured before the review is written: the same tree is not measured twice.
    measure_repository_tests('T3')
    # The proofs on the final revision, measured against the request and the base (instabili1612).
    return (requirement_review(request, history, turn['delivery_diff'])
            + requirement_proof_review(request, history, turn['delivery_diff']))


def _solo_citazioni_mancanti(request: str, reply: str, gap: str) -> bool:
    """The only reason against DONE is the judge's missing or invalid requirement citations."""
    from kairos.core.verifica_completamento import citation_gap

    turn = guardia_uscita.stato_estensioni()
    return bool(gap) and gap in [citation_gap(request, reply, turn.get('completion_history', []),
                                              turn.get('delivery_diff', ''), room=room) for room in (True, False)]


# Reviews the engine opens because its own run guards could not settle the work: the Demiurge
# decides on the record, so a red run already in that record does not overturn its DONE.
_JUDGE_DECIDES = ('red_run_refusals', 'client_step_budget', 'source_recovery_refusals', 'repeated_stalled',
                  'read_only_streak', 'no_change_streak')


def _reproduction_gap(turn: dict, history: list[dict]) -> str:
    """Expose missing reproduction evidence; once a red check ran again, the judge's later decision stands."""
    from kairos.core.proof_runs import reproduction_pair, reproduction_gap_once
    from kairos.core.verifica_completamento import stato_riproduzione

    pair = reproduction_pair(history)
    failing = pair['failing_after_last_edit']
    missing = pair['not_rerun_after_last_edit']
    if not failing and not missing:
        return ''
    state = stato_riproduzione() if client_tools.active() is not None else turn
    return reproduction_gap_once(state, pair, (
            'DONE rejected: checks that failed on the original code lack a passing run of the same '
            'recorded source after the last source edit. Still failing: '
            + repr(failing) + '; not rerun with the same source: ' + repr(missing) + '.'))


def _unexecuted_change_gap(history: list[dict]) -> str:
    """The delivery rests on checks that execute none of the changed lines: refused once per source revision."""
    from kairos.core.executed_lines import unexecuted_change_refusal

    # Said once: the judge keeps reading the fact and its later decision stands.
    fact = unexecuted_change_refusal(history)
    return 'DONE rejected: ' + fact if fact else ''


_REQUEST_COMMAND_UNRUN = (
    'the request shows commands meant to be run, and the record shows they were never run '
    'as written:\n{rows}\nRun each of these commands now exactly as written against this machine; if its '
    'host name does not resolve here, put localhost (this machine) in its place and change nothing else. '
    'Show its output, then fix what it reveals and run it again. A stop inside a part the client said they '
    'will handle is theirs; any earlier stop belongs to this delivery. The client runs these commands after '
    'you finish: whatever you start so that they work (a service, a daemon, a listener) stays running when '
    'you deliver; only access you created just for your own run (test keys, test accounts) is removed.')
_REQUEST_COMMAND_ORDER = 'DONE rejected: ' + _REQUEST_COMMAND_UNRUN
# The same order appended to a NOT DONE correction, so the command is tried while budget remains.
_REQUEST_COMMAND_WITH_NOT_DONE = 'Also, ' + _REQUEST_COMMAND_UNRUN


_REQUEST_COMMAND_FINAL_RUN = (
    'DONE rejected once: the client runs these commands from the request after you deliver:\n{rows}\n'
    'Run each now against this machine exactly as you will leave it: start nothing just for this run and '
    'remove nothing after it (if a host name does not resolve here, put localhost in its place and change '
    'nothing else). Whatever they need (a service, a daemon, a listener) must already be installed and running '
    'as part of the delivery. Show the output; if a step fails, fix the delivered system and run it again. '
    'A stop inside a part the client said they will handle is theirs.')


_REQUEST_COMMAND_STANDS = (
    'DONE rejected: the record since the order shows no run, as written, of these commands from the request, '
    'and no budget is left for another round:\n{rows}')


# Where a host name points from the client: this machine, nowhere (unresolved) or another machine.
_HOSTS_PROBE = (
    '_k_l=" 127.0.0.1 ::1 $(hostname -I 2>/dev/null) '
    "$(ip -o addr 2>/dev/null | awk '{sub(/\\/.*/, \"\", $4); print $4}' | tr '\\n' ' ') \"; "
    '_k_n=" localhost $(hostname 2>/dev/null) $(hostname -f 2>/dev/null) "; '
    '_k_p() { case "$_k_n" in *" $1 "*) echo "[kairos] host $1 local"; return;; esac; '
    'command -v getent >/dev/null 2>&1 || return; '
    "_k_r=$(getent ahosts \"$1\" 2>/dev/null | awk '{print $1}' | sort -u); "
    'if [ -z "$_k_r" ]; then echo "[kairos] host $1 unresolved"; return; fi; _k_x=local; '
    'for _k_a in $_k_r; do case "$_k_a" in 127.*|::1) ;; *) case "$_k_l" in *" $_k_a "*) ;; '
    '*) _k_x=remote;; esac;; esac; done; echo "[kairos] host $1 $_k_x"; }; ')


def _host_places(hosts: set[str], state: dict) -> dict[str, str]:
    """local, unresolved or remote for each host as the client resolves it; missing = unmeasured."""
    places = state.setdefault('request_command_hosts', {})
    places.update({host: 'local' for host in hosts if host in {'localhost', '::1'} or host.startswith('127.')})
    if ask := sorted(hosts - places.keys()):
        output = _client_probe(_HOSTS_PROBE + ''.join(f'_k_p {shlex.quote(host)}; ' for host in ask)) or ''
        places.update((host, place) for host, place in
                      re.findall(r'(?m)^\[kairos\] host (\S+) (local|unresolved|remote)\s*$', output) if host in ask)
    return places


# Options that make curl or wget send data or a method other than a plain read.
_SENDS_DATA = re.compile(r'--(?:data\S*|form\S*|upload-file|request|json|post-data|post-file|method|body-data|body-file)'
                         r'(?:=.*)?|-[A-Za-z]*[dFTX]\S*')


def _reads_only(written: str) -> bool:
    """The command only reads from its address: an address shown alone, git clone/ls-remote/fetch, a plain curl/wget."""
    argv = shlex.split(written)
    name = argv[0].rsplit('/', 1)[-1] if argv else ''
    if len(argv) == 1:
        return True
    if name == 'git':
        return next((arg for arg in argv[1:] if not arg.startswith('-')), '') in {'clone', 'ls-remote', 'fetch'}
    return name in {'curl', 'wget'} and not any(_SENDS_DATA.fullmatch(arg) for arg in argv[1:])


def _runnable_here(rows: list[tuple[str, str, list[str]]], state: dict) -> list[tuple[str, str, list[str]]]:
    """Commands whose every host is this machine, or resolves nowhere here and the command only reads.

    A host that resolves to another machine, or that could not be measured, is never ordered:
    running the command would act on a machine that is not this delivery. With a host that resolves
    nowhere, localhost stands in and the run is only a stand-in: a command that writes, pushes,
    deletes or runs something remotely is not ordered, since its real target is unknown.
    """
    from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import address_host

    if not rows:
        return []
    places = _host_places({address_host(a) for _, _, addresses in rows for a in addresses}, state)
    return [row for row in rows
            if all(places.get(address_host(a)) == 'local' for a in row[2])
            or (all(places.get(address_host(a)) in {'local', 'unresolved'} for a in row[2]) and _reads_only(row[1]))]


def _request_command_gap(request: str, history: list[dict], room: bool = True, not_done: bool = False) -> str:
    """Once per task: the request's own commands never run as written send the worker back to run them.

    The judge received this as a fact and still answered DONE (5/5 runs): the code enforces it once.
    ``room``: the budget left pays for one more worker round. ``not_done``: the judgement is already
    NOT DONE for other gaps; only a command never run as written is ordered, appended to that correction
    (given only at a later DONE, the order found no round left in 2/2 runs).
    """
    from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

    bridge = client_tools.active()
    # Only tools run through the bridge leave a record to compare with; its state lasts the whole task.
    if bridge is None:
        return ''
    state = bridge.completion_state
    room = room and not (bridge.remaining_steps is not None and bridge.remaining_steps <= 0)
    if state.get('request_command_order_given'):
        if not_done:
            return ''
        # Open with no round left to close it: the rejection stands. With budget the judge decides.
        if not room and _request_command_order_open(request):
            return _REQUEST_COMMAND_STANDS.format(rows='\n'.join(
                f'- `{command}`' for command in state['request_command_ordered'][0]))
        return ''
    # The send-back is one more worker round: none when the budget left cannot pay for it.
    if not room:
        return ''
    rows = _runnable_here(judge.request_commands(request, history), state)
    if rows:
        state['request_command_order_given'] = True
        state['request_command_ordered'] = ([written for _, written, _ in rows], len(history))
        # The facts cut a long command; the order asks for it exactly as written, so it shows it whole.
        return (_REQUEST_COMMAND_WITH_NOT_DONE if not_done else _REQUEST_COMMAND_ORDER).format(rows='\n'.join(
            row if len(written) <= judge._COMMAND_CHARS else f'{row}\nThe whole command: `{written}`'
            for row, written, _ in rows))
    if not_done:
        return ''
    # Already run as written, often against a server started only for that check and then removed (2/5 runs):
    # once, run them again on the system exactly as it will be delivered.
    shown = [written for _, written, _ in _runnable_here(judge.request_commands(request, []), state)]
    if not shown:
        return ''
    state['request_command_order_given'] = True
    state['request_command_ordered'] = (shown, len(history))
    return _REQUEST_COMMAND_FINAL_RUN.format(rows='\n'.join(f'- `{command}`' for command in shown))


# A changed condition decides which inputs the code accepts; a passing run covers only the inputs it ran.
# conan-19735: the judge answered «all cases covered» in 5/5 runs, 4 of them wrong on an input never run.
_CONDITION = re.compile(r'\b(?:if|elif|while|unless|when|case|switch|match|filter|where|and|or)\b|&&|\|\|')
_CONDITION_ROWS = 12
_UNTESTED_INPUT_RECALL = (
    "FACT: your DONE is not accepted yet. The diff changes conditions that decide which inputs the code "
    "accepts:\n{rows}\nA passing run covers only the inputs it ran. Name one input that the client request "
    "allows and that these conditions could handle wrongly, different from the inputs in the recorded runs. "
    "Answer with OUTCOME: NOT DONE and put in DEDALO_TASK that input and how to run it against the current code."
)
_UNTESTED_INPUT_FALLBACK = (
    "Choose one input that the client request allows and that these conditions could handle wrongly, "
    "different from the inputs already run."
)
_UNTESTED_INPUT_ORDER = (
    "Before delivery, one more input must run. The diff changes conditions that decide which inputs the "
    "code accepts:\n{rows}\n{task}\nRun it against the current code and show its output. If the code "
    "handles it wrongly, fix the code and run it again; then propose delivery."
)


_CONDITION_SOURCE = frozenset((
    'py', 'pyi', 'js', 'jsx', 'ts', 'tsx', 'mjs', 'cjs', 'c', 'h', 'cpp', 'hpp', 'cc', 'hh',
    'rs', 'go', 'java', 'kt', 'rb', 'php', 'cs', 'swift', 'scala', 'sh', 'vue', 'svelte',
))


def _changed_conditions(diff: str) -> list[str]:
    """Conditions added or removed in source files, excluding strings, comments and tests."""
    from kairos.core.verifica_completamento import _TEST_PATH, delivery_lines
    from kairos.core.condition_diff import condition_code, has_condition

    groups: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for row in delivery_lines(diff):
        match = re.match(r'^(.*):(\d+) ([+-])(.*)$', row)
        if not match:
            continue
        path, _, side, code = match.groups()
        if path.rsplit('.', 1)[-1].lower() not in _CONDITION_SOURCE or _TEST_PATH.search(path):
            continue
        groups.setdefault((path, side), []).append((row, code))
    rows = []
    for (path, _), lines in groups.items():
        suffix = path.rsplit('.', 1)[-1].lower()
        source = '\n'.join(code for _, code in lines)
        rows.extend(row for (row, _), code in zip(lines, condition_code(source, suffix))
                    if has_condition(code, suffix))
    return rows


def _untested_input(room: bool) -> tuple[str, str]:
    """At most two rerun rounds within the same local budget of four calls."""
    from kairos.core.proof_runs import runs_input, _check_command
    from kairos.core.verifica_completamento import recorded_command

    bridge = client_tools.active()
    if bridge is None:
        return '', ''
    state = bridge.completion_state
    turn = guardia_uscita.stato_estensioni()
    rows = _changed_conditions(turn.get('delivery_diff', ''))
    if 'untested_input_ordered' in state:
        start, _ = state['untested_input_ordered']
        history = turn.get('completion_history', [])
        previous = {_check_command(recorded_command(r)) for r in history[:start] if runs_input(r)}
        ran = any(runs_input(r) and _check_command(recorded_command(r)) not in previous
                  for r in history[start:])
        budget = state.get('untested_input_budget')
        if (not ran and rows and room and state.get('untested_input_rounds', 1) < 2 and budget
                and len(history) - start < budget['calls']
                and bridge.completed_calls - budget['start'] < budget['calls']
                and (bridge.remaining_steps is None or bridge.remaining_steps >= 8)):
            state['untested_input_rounds'] = 2
            return 'open', state['untested_input_ordered'][1]
        state['untested_input_status'] = 'run observed' if ran else 'expired' if rows else 'conditions absent'
        state.pop('untested_input_budget', None)
        return '', ''
    # Four steps for preparation and checks, four reserved for final checks and delivery.
    if not room or (bridge.remaining_steps is not None and bridge.remaining_steps < 8):
        return '', ''
    return ('new', '\n'.join(rows[:_CONDITION_ROWS])) if rows else ('', '')


def _order_untested_input(rows: str, named: _VerdettoDedalo) -> str:
    """Record the order once per task: the judge's named input, or the generic ask when it named none."""
    task = named.compito if named.esito == 'NON FATTO' and named.compito.strip() not in ('', _COMPITO_ASSENTE) else (
        _UNTESTED_INPUT_FALLBACK)
    order = _UNTESTED_INPUT_ORDER.format(rows=rows, task=task.strip())
    history = guardia_uscita.stato_estensioni().get('completion_history', [])
    bridge = client_tools.active()
    bridge.completion_state['untested_input_ordered'] = (len(history), order)
    bridge.completion_state['untested_input_status'] = 'pending'
    bridge.completion_state['untested_input_rounds'] = 1
    bridge.completion_state['untested_input_budget'] = {
        'start': bridge.completed_calls, 'calls': 4, 'reserve': 4,
    }
    return order


def _request_command_order_open(request: str) -> bool:
    """The send-back order was given and the record since then lacks a run, as written, of a command it named."""
    from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

    bridge = client_tools.active()
    ordered = bridge.completion_state.get('request_command_ordered') if bridge is not None else None
    if not ordered:
        return False
    commands, start = ordered
    since = guardia_uscita.stato_estensioni().get('completion_history', [])[start:]
    return bool(set(commands) & {written for _, written, _ in judge.request_commands(request, since)})


def _completion_gap(request: str, reply: str, *, judge_decides: bool = False, room: bool = True) -> str:
    """Reject completion from recorded red evidence, uncovered asks or an empty diff.

    ``judge_decides`` lets the judge adjudicate the latest red status alone. Measured
    regressions and a red run later narrowed by a filtered or smaller green run remain
    objections regardless of repeated notifications. ``room``: another worker round fits the budget.
    """
    from kairos.core.verifica_completamento import (
        citation_gap, completion_failure, completion_notice, regression_fact, test_edit_gap,
        weakened_evidence, stato_riproduzione, open_completion_objection)

    turn = guardia_uscita.stato_estensioni()
    bridge = client_tools.active()
    history = turn.get('completion_history', [])
    failure = ((regression_fact(history) or weakened_evidence(history, narrowed_only=True)) if judge_decides
               else completion_failure(history, reply))
    if failure:
        return (completion_notice(history, reply, stato_riproduzione(), failure=failure)
                or open_completion_objection(failure))
    gap = (test_edit_gap(turn.get('completion_test_diff', ''), history)
           or _reproduction_gap(turn, history)
           or _unexecuted_change_gap(history)
           or _request_command_gap(request, history, room)
           or citation_gap(request, reply, history, turn.get('delivery_diff', ''), room=room and not (
               bridge is not None and bridge.remaining_steps is not None and bridge.remaining_steps <= 0)))
    if gap:
        return gap
    if bridge is not None and bridge.completion_state.get('no_repository'):
        return ''
    output = _client_probe("if git rev-parse --verify HEAD >/dev/null 2>&1; then "
                           "if _k_diff=\"$(git diff --name-only)\"; then "
                           "if test -z \"$_k_diff\"; then echo 'completion-diff: empty'; "
                           "else echo 'completion-diff: changed'; fi; fi; fi")
    if output and re.search(r'(?m)^completion-diff: empty\s*$', output):
        return 'DONE rejected: empty working-tree diff; no changes to deliver. Continue working.'
    return ''


@dataclass
class Guscio:
    """Una parte nominata del prompt, eventualmente sostituibile."""

    nome: str
    testo: str
    potabile: bool = False


@dataclass
class StatoTurno:
    """Stato serializzabile di una staffetta interrotta."""

    prompt_c: str
    eseguiti: list[str]
    pendenti: list[tuple[str, tuple[str, str] | None]]
    orientamento_fatto: bool = False
    chiarimento_chiesto: bool = False
    attende_risposta_ciclope: bool = False

    def __post_init__(self) -> None:
        self.pendenti = [
            (
                nome,
                None
                if provenienza is None
                else (provenienza[0], provenienza[1]),
            )
            for nome, provenienza in self.pendenti
        ]


class TurnoInterrotto(RuntimeError):
    """Errore dell'esecutore con lo stato da cui riprendere."""

    def __init__(self, causa: BaseException, stato: StatoTurno) -> None:
        super().__init__(str(causa))
        self.causa = causa
        self.stato = stato


def _unisci(testa: str, coda: str, separatore: str) -> str:
    """Come `with_system_tail`, ma col confine fra gusci scelto dal turno."""
    coda = (coda or "").strip()
    return f"{testa}{separatore}{coda}" if coda else testa


class Turno:
    """La sequenza di gusci di un turno. Cresce in coda, si pota nel mezzo."""

    def __init__(self, guscio_a: str, separatore: str = "\n\n") -> None:
        self._gusci = [Guscio("A", guscio_a)]
        # Col motore a gusci e' `llm.SEPARATORE_GUSCI`: sul locale ogni guscio
        # diventa un messaggio (`llm.gusci_in_messaggi`).
        self._separatore = separatore

    def accoda(self, nome: str, testo: str, *, potabile: bool = False) -> None:
        """Aggiunge un guscio in fondo senza modificare quelli precedenti."""
        self._gusci.append(Guscio(nome, testo, potabile))

    def sostituisci_b(self, testo: str) -> None:
        """Rimpiazza il Guscio B invece di accodarne un altro.

        E' il gesto che rende la chat lunga sostenibile: quando il discorso
        cambia, il contesto vecchio se ne va e non resta nel prompt. Se si
        accodasse, il prompt crescerebbe a ogni cambio di argomento — che e'
        esattamente cio' che il disegno evita.

        A NON viene toccato: resta il prefisso caldo.
        """
        for guscio in self._gusci:
            if guscio.nome == "B":
                guscio.testo = testo
                return
        raise ValueError("Guscio B non trovato")

    def sostituisci_b1(self, testo: str) -> None:
        """Sostituisce B1 quando un ripescaggio deve ridurne la storia."""
        for guscio in self._gusci:
            if guscio.nome == "B1":
                guscio.testo = testo
                return
        raise ValueError("Guscio B1 non trovato")

    def pota(self, nome: str, verdetto: str) -> None:
        """Sostituisce l'ultimo guscio potabile omonimo col solo verdetto."""
        from kairos.extensions.observability import traccia_gusci

        for guscio in reversed(self._gusci):
            if guscio.nome == nome and guscio.potabile:
                traccia_gusci.registra_scarto(
                    f"guscio {nome} potato: resta il solo verdetto",
                    guscio.testo, tenuto=verdetto,
                )
                guscio.testo = verdetto
                return
        raise ValueError(f"Guscio potabile non trovato: {nome}")

    def spezzoni(self) -> list[tuple[str, str]]:
        """I gusci come sono adesso, in ordine: (nome, testo)."""
        return [(guscio.nome, guscio.testo) for guscio in self._gusci]

    def prompt(self) -> str:
        """Restituisce la sequenza corrente concatenata nell'ordine."""
        prompt = self._gusci[0].testo
        for guscio in self._gusci[1:]:
            prompt = _unisci(prompt, guscio.testo, self._separatore)
        return prompt

    def prefisso_stabile(self) -> str:
        """Restituisce i gusci non potabili che precedono il primo potabile."""
        prefisso = self._gusci[0].testo
        for guscio in self._gusci[1:]:
            if guscio.potabile:
                break
            prefisso = _unisci(prefisso, guscio.testo, self._separatore)
        return prefisso


    def peso(self) -> int:
        """Stima i token correnti usando quattro caratteri per token."""
        return len(self.prompt()) // 4


def _avvisa_se_oltre_tetto(turno: Turno, tetto_token: int) -> None:
    peso = turno.peso()
    if peso > tetto_token:
        logger.warning(
            "Prompt oltre il tetto token: stima=%d tetto=%d; nessun troncamento",
            peso,
            tetto_token,
        )


def _separa_consegna(verdetto: str) -> tuple[str, tuple[str, str] | None]:
    """Separa l'eventuale consegna dal verdetto, ovunque il modello l'abbia messa.

    ⛔ **Non solo l'ultima riga**, e la ragione e' misurata. Il 17/09, al quinto
    giro del teatrino di un utente, Kairos ha fatto **esattamente la cosa giusta**:

        Passo a demiurgo: crea un daimon chiamato 'sudoku-generator'.
        - **Mestiere:** Generatore di sudoku.
        - **Azione:** quando l'utente chiede un sudoku, genera una griglia...
        - **Permessi:** nessuno speciale richiesto.

    Mettere la consegna in testa e spiegarla sotto e' il modo naturale di
    scriverla. Ma il motore guardava `righe[-1]`, cioe' «Permessi: nessuno»:
    nessun match, `guscio D saltato: nessun daimon ha lavorato`, e il ciclo dei
    daimon non e' partito **per la quinta volta**. La stessa riga, da sola,
    veniva riconosciuta.

    E' la stessa famiglia del difetto gia' pagato con `PASSO AL` — 21 turni
    persi perche' la regex rifiutava l'italiano vero: **pretendere una forma
    esatta significa non trovarla quasi mai**.

    Cio' che segue la riga della consegna e' il suo dettaglio, e va al daimon
    insieme all'istruzione: e' il mestiere che gli si sta commissionando.
    """
    righe = verdetto.rstrip().splitlines()
    if not righe:
        return "", None
    for n, riga in enumerate(righe):
        corrispondenza = (
            _CONSEGNA_BRIDGE.search(riga) if client_tools.active() is not None
            else _CONSEGNA.fullmatch(riga.strip())
        )
        if corrispondenza is not None:
            break
    else:
        if client_tools.active() is not None:
            escalation = re.search(r"(?m)^[ \t]*ESCALATE:[ \t]*(?=\S)", verdetto)
            executor = client_tools.workspace_executor() if escalation else ""
            if executor:
                return _separa_consegna(
                    verdetto[:escalation.start()].rstrip() + f"\nHANDOFF {executor}: "
                    + verdetto[escalation.end():]
                )
        return verdetto.strip(), None
    from kairos.extensions.observability import traccia_gusci

    coda = "\n".join(righe[n + 1:]).strip()
    istruzione = corrispondenza.group(2).strip() or _ISTRUZIONE_PASSO_VUOTO
    traccia_gusci.registra_scarto(
        f"consegna estratta dal verdetto → {corrispondenza.group(1).strip()}",
        "\n".join(righe[n:]).strip(), tenuto="\n".join(righe[:n]).strip(),
    )
    return "\n".join([*righe[:n], riga[:corrispondenza.start()]]).strip(), (
        corrispondenza.group(1).strip(),
        f"{istruzione}\n{coda}".strip() if coda else istruzione,
    )


def _forza_passo_dedalo(richiesta: str, risposta: str) -> str:
    """Se chiede codice e la risposta ha una fence senza PASSO A, forza dedalo.

    «Scrivi uno script Python…» → fence in chat, zero PASSO A.
    """
    chiede_modifica = _chiede_modifica_codice(richiesta)
    if not (_CHIEDE_CODICE.search(richiesta or "") or chiede_modifica):
        return risposta
    handoff_pattern = _CONSEGNA_BRIDGE if client_tools.active() is not None else _CONSEGNA
    if config.DEMIURGO_CORREGGE_DEDALO and chiede_modifica:
        for riga in risposta.splitlines():
            corrispondenza = handoff_pattern.fullmatch(riga.strip())
            if corrispondenza is not None:
                destinatario = corrispondenza.group(1).strip()
                if _risolvi_daimon(destinatario, {"dedalo": "dedalo"}) == "dedalo":
                    guardia_uscita.scatto("router.forza_dedalo_su_modifica_codice")
                    return f"HANDOFF dedalo: {richiesta.strip()}"
    if any(handoff_pattern.fullmatch(riga.strip()) for riga in risposta.splitlines()):
        return risposta
    # Dal 01/10 chi legge la richiesta non scrive piu' il codice (alza la mano
    # con RISPONDI:), quindi la recinzione non c'e' mai: la mano alzata su una
    # richiesta di codice vale come la recinzione. Scatola nera del 01/10: le
    # foto da rinominare, RISPONDI 4 volte su 5, script mai provato.
    if not (_FENCE_CODICE.search(risposta)
            or (_RISPONDI.search(risposta)
                and (_SCRIVE_CODICE.search(richiesta or "") or chiede_modifica))):
        return risposta
    guardia_uscita.scatto("router.forza_dedalo_fence_o_risponde")
    return f"HANDOFF dedalo: {richiesta.strip()}"


def _chi_sa_fare(capacita: str) -> str | None:
    """Il daimon che dichiara la capacita' nel manifest, se c'e'."""
    from kairos.core import registries

    for spec in registries.all_daimones():
        if any(c.name == capacita for c in spec.capabilities):
            return spec.name
    return None


_BLOCCO_DI_CODICE = re.compile(r"```[^\n]*\n(?:[^\n]*\n){5,}?```")


def _codice_solo_a_parole(nome: str, risposta: str) -> bool:
    """Ha risposto con del codice senza usare gli strumenti con cui scrive (R8b).

    02/10: Dedalo said «implementation written in <file>.go» with the
    code in markdown and no esegui_task; the file stayed the stub. Gli strumenti
    che scrivono li dichiara il manifest del daimon, non il core.
    """
    from kairos.core import registries

    if nome not in registries.daimon_names() or not _BLOCCO_DI_CODICE.search(risposta or ""):
        return False
    scrive = registries.get_daimon(nome).strumenti_che_scrivono
    scrittori = (*scrive, "scrittura_file_in_testo")
    ha_scritto = (
        guardia_uscita.ultimo_daimon_ha_usato(nome, scrittori)
        or guardia_uscita.file_modificati(nome)
    )
    return bool(scrive) and not ha_scritto


def _annuncio_senza_lavoro(nome: str, risposta: str, richiesta: str) -> bool:
    """Chiude senza aver scritto niente ne' consegnato file (R8b).

    24/11, Inkling: 26 chiusure su 110 erano «I'll return the file in full in my
    reply» e poi niente; il motore le prendeva per consegna. Vale anche se
    l'annuncio e' la prima risposta (zero strumenti): non serve averne usati
    prima. Come per `_codice_solo_a_parole`, chi scrive lo dice il manifest.
    Nessun file cambiato vale per tutto il turno: un lavoro gia' sul disco non
    e' un annuncio. Una domanda sul progetto («cosa contiene?») non chiede
    file: chi ha letto e risposto ha finito.
    """
    from kairos.core import registries

    if (nome not in registries.daimon_names() or not _chiede_modifica_codice(richiesta)
            or "```" in (risposta or "") or "=== FILE:" in (risposta or "")):
        return False
    scrive = registries.get_daimon(nome).strumenti_che_scrivono
    return (
        bool(scrive)
        and not guardia_uscita.ultimo_daimon_ha_usato(nome, (*scrive, "scrittura_file_in_testo"))
        and not guardia_uscita.file_modificati(nome)
    )


def _lavora_con_strumenti(nome: str) -> bool:
    """Il daimon dichiara strumenti propri nel manifest."""
    from kairos.core import registries

    if nome not in registries.daimon_names():
        return False
    spec = registries.get_daimon(nome)
    return bool(spec.tools or spec.build_tools)


def _chiude_senza_scritture(nome: str) -> bool:
    """Ha usato uno strumento di scrittura, ma non resta alcuna modifica netta."""
    from kairos.core import registries

    if nome not in registries.daimon_names():
        return False
    scrive = registries.get_daimon(nome).strumenti_che_scrivono
    return (
        bool(scrive)
        and guardia_uscita.ultimo_daimon_ha_usato(nome, scrive)
        and guardia_uscita.nessun_file_modificato(nome)
    )


def _scrittore_a_mani_vuote(nome: str) -> bool:
    """Ha strumenti di scrittura e nel turno non ha scritto niente.

    Un daimon cosi' ha solo guardato (stato, letture) e ha passato la palla a
    chi sapeva di piu': la consegna di ritorno con quel che mancava non e' un
    giro a vuoto, e' il lavoro che deve ancora fare.
    """
    from kairos.core import registries

    if nome not in registries.daimon_names():
        return False
    scrive = registries.get_daimon(nome).strumenti_che_scrivono
    return (
        bool(scrive)
        and not guardia_uscita.ultimo_daimon_ha_usato(nome, scrive)
        and not guardia_uscita.file_modificati(nome)
    )


def _forza_passo_al_padrone(
    richiesta: str, risposta: str, rimandi: list[str], verifica_per: str | None = None,
) -> str:
    """C ha cercato gli strumenti di un daimon e ha chiuso senza consegna.

    external-task del 30/09: l'orientamento chiama stato_progetto ed esegui_comando, si
    sente dire «e' di dedalo: chiudi con PASSO A dedalo» e risponde «i comandi
    non restituiscono output» — il lavoro non partiva mai. Il fatto e' nel
    codice (chi possiede lo strumento), non va chiesto al modello.
    """
    if not rimandi or _chiedo(risposta) is not None:
        return risposta
    if any(_CONSEGNA.fullmatch(riga.strip()) for riga in risposta.splitlines()):
        return risposta
    consegna = f"HANDOFF {rimandi[0]}: {richiesta.strip()}"
    if rimandi[0] == verifica_per:
        bozza = _bozza_da_verificare(risposta)
        if bozza:
            consegna += f"\n[Draft from memory, not yet verified:]\n{bozza}"
    return f"{risposta.rstrip()}\n\n{consegna}"


def _bozza_da_verificare(risposta: str) -> str:
    """Il ragionamento dell'orientamento senza i marcatori interni, per chi verifica.

    18-20/10 arena 13: l'orientamento aveva gia' in mano il candidato giusto, ma chiedendo una
    ricerca (rimando al navigatore) la sua bozza si perdeva: il navigatore ripartiva dalla sola
    domanda, trovava pagine fuori tema e D si fidava di lui."""
    righe = [
        r for r in (risposta or "").splitlines()
        if not (_DISCORSO.match(r.strip()) or _DISCORSO_NUOVO.match(r.strip()))
    ]
    testo = _MARCATORE_QUADRE.sub("", "\n".join(righe))
    return re.sub(r"\n{3,}", "\n\n", testo).strip()[:_BOZZA_MAX]


def _altro_discorso(risposta: str) -> str | None:
    """Estrae la richiesta di cambio contesto, se C la mette sull'ultima riga.

    C la usa quando il discorso che ha davanti non e' quello di cui l'utente
    sta parlando: «senti ma poi quel dominio che cercavo e' libero?» dopo
    mezz'ora di appuntamenti. Un hook deterministico non lo prende — non c'e'
    nessuna parola in comune — ma C ha la richiesta davanti e se ne accorge.
    """
    righe = risposta.rstrip().splitlines()
    if not righe:
        return None
    trovato = _ALTRO_DISCORSO.fullmatch(righe[-1].strip())
    if not trovato:
        return None
    # Il modello ricopia il segnaposto del cappello invece di compilarlo:
    # «ALTRO DISCORSO: <di cosa parla>». Le angolari finirebbero nella
    # ricerca e non aggancerebbero niente.
    di_cosa = trovato.group(1).strip().strip("<>").strip()
    return di_cosa or None


def _chiedo(risposta: str) -> str | None:
    """Estrae una domanda di protocollo; CHIEDO prevale su PASSO A.

    I due marcatori sono comandi incompatibili: una domanda ferma il lavoro,
    mentre una consegna lo fa proseguire. Se il modello li emette insieme,
    vince sempre CHIEDO perche' e' rivolto all'utente; la consegna viene
    ignorata e la scelta resta esplicita nel log.
    """
    righe = risposta.rstrip().splitlines()
    trovata: tuple[str, str] | None = None
    for riga in reversed(righe):
        match = _CHIEDO.fullmatch(riga.strip())
        if match is not None:
            trovata = (match.group(1).strip(), riga)
            break
    if trovata is None:
        return None

    consegne = [riga for riga in righe if _CONSEGNA.fullmatch(riga.strip())]
    if consegne:
        guardia_uscita.scatto("router.chiedo_vince_su_passo_a")
        logger.warning(
            "conflitto marcatori: CHIEDO vince su PASSO A; "
            "PASSO A ignorato: %s",
            consegne[0].strip(),
        )
        from kairos.extensions.observability import traccia_gusci

        traccia_gusci.registra_scarto(
            "CHIEDO vince su PASSO A: consegna ignorata",
            "\n".join(consegne),
            tenuto=trovata[1].strip(),
        )
    return trovata[0]


def _ripesca(risposta: str) -> bool:
    """Riconosce la richiesta di recupero solo sull'ultima riga."""
    righe = risposta.rstrip().splitlines()
    return bool(righe and _RIPESCA.fullmatch(righe[-1].strip()))


def _separa_discorso(risposta: str) -> tuple[str, tuple[str, bool] | None]:
    """Consuma la prima riga che assegna un filone esistente o nuovo."""
    righe = risposta.rstrip().splitlines()
    for indice, riga in enumerate(righe):
        pulita = riga.strip()
        for marcatore, nuovo in ((_DISCORSO_NUOVO, True), (_DISCORSO, False)):
            trovato = marcatore.fullmatch(pulita)
            if trovato is None:
                continue
            nome = trovato.group(1).strip()
            if nome.startswith("<") and nome.endswith(">"):
                nome = ""
            del righe[indice]
            return "\n".join(righe).strip(), ((nome, nuovo) if nome else None)
    return risposta.strip(), None


def _punteggio_filone(richiesta: str, slug: str) -> int:
    """Quanti pezzi dello slug compaiono nella richiesta (token overlap)."""
    pezzi = {p for p in slug.casefold().replace("-", " ").split() if len(p) >= 3}
    if not pezzi:
        return 0
    testo = richiesta.casefold()
    return sum(1 for p in pezzi if p in testo)


def _allinea_discorso(
    richiesta: str,
    discorso: tuple[str, bool] | None,
    filoni_noti: Sequence[str] | None,
) -> tuple[str, bool] | None:
    """Se DISCORSO punta a un filone che non tocca la richiesta, riallinea.

    su «Quanto pago di luce?» il modello riapriva
    ``parliamo-cane-argo`` pur avendo ``pago-luce`` nei noti.
    DISCORSO NUOVO e CHIEDO restano intatti.
    """
    if discorso is None or discorso[1] or not filoni_noti:
        return discorso
    nome, nuovo = discorso
    scelto = _punteggio_filone(richiesta, nome)
    migliori = sorted(
        ((_punteggio_filone(richiesta, f), f) for f in filoni_noti),
        reverse=True,
    )
    if migliori and migliori[0][0] > scelto and migliori[0][0] > 0:
        guardia_uscita.scatto("router.discorso_riallineato")
        return (migliori[0][1], False)
    return discorso


def _senza_marcatore_interno(risposta: str) -> str:
    """Toglie dall'ultima riga un marcatore gia' consumato dal motore."""
    righe = risposta.rstrip().splitlines()
    if righe and any(
        marcatore.fullmatch(righe[-1].strip())
        for marcatore in (
            _CONSEGNA,
            _RIASSUNTO,
            _ALTRO_DISCORSO,
            _RIPESCA,
            _CHIEDO,
            _DISCORSO,
            _DISCORSO_NUOVO,
        )
    ):
        from kairos.extensions.observability import traccia_gusci

        guardia_uscita.scatto("router.marcatore_interno_tolto")
        traccia_gusci.registra_scarto(
            "marcatore interno tolto dalla risposta", righe.pop(),
        )
    return "\n".join(righe).strip()


_APPUNTI_PER_D_MAX = 4000  # coda degli appunti: la conclusione sta in fondo
_MAX_IMPASSE = 1  # un solo retry correttivo: un modello ostinato non si sblocca a furia di giri

# Output che non e' ne' una risposta ne' un marcatore: solo un commento a se'
# stesso tra parentesi (misurato: "[Vai avanti rispondendo al messaggio...]").
# Un output cosi' e' un modello incartato e NON va mostrato all'utente.
_SOLO_META_PARENTESI = re.compile(r"^\s*\[[^\]]*\]\s*$")


def _e_impasse(testo: str) -> bool:
    """True se l'orientamento si e' incartato: output non vuoto ma degenere
    (solo un'auto-istruzione tra parentesi). Il vuoto e' gestito altrove."""
    pulito = (testo or "").strip()
    # «[CERCA: …]» non e' un'auto-istruzione: e' la ricerca chiesta (01/10:
    # rifaceva l'orientamento una volta per niente prima di cercare).
    if CERCA_QUADRE.fullmatch(pulito):
        return False
    return bool(pulito) and bool(_SOLO_META_PARENTESI.match(pulito))


_UTENTE_IN_TERZA_PERSONA = re.compile(
    r"(?m)^\s*(?:(?:l['’]|all['’]|dell['’]|un['’])utente\b|"
    r"(?:questo|quell[oa])\s+utente\b|"
    r"(?:the|this|that)\s+user\b)",
    re.IGNORECASE,
)
_MARCATORE_QUADRE = re.compile(
    r"\[(?:CERCA|IMMAGINE|INOLTRA|remember|GENERA_FILE|briciola|breadcrumb|"
    r"(?-i:SEARCH|IMAGE|FORWARD|CREATE_FILE|UNCERTAIN)|INCERTO)\b[^\]]*\]", re.IGNORECASE
)
_CORREZIONE_D_SENZA_TESTO = (
    "Write the answer to the user, not only the marker."
)


# 20/11 (pod): D non ha strumenti ma ha scritto una chiamata grezza
# in formato qwen, consegnata all'utente come risposta.
_CHIAMATA_GREZZA = re.compile(
    r"<tool_call>.*?(?:</tool_call>|\Z)|<function=[^>]*>.*?(?:</function>|\Z)", re.DOTALL
)


def _testo_utente_d(testo: str) -> str:
    """Parte visibile di D: i marcatori interni da soli non sono una risposta."""
    return _MARCATORE_QUADRE.sub("", testo or "").strip()


_CERCHE_PER_TURNO = 3
_BOZZA_MAX = 1500
_ETICHETTA_REGISTRO = re.compile(r"^\s*\[[a-z_]+\](?:\s*\[[^\]]*\])?\s*")


def _ripiego_riassunto(riassunto: str | None) -> str:
    """Consegna il lavoro già svolto senza etichette o marcatori interni."""
    pulito = _MARCATORE_QUADRE.sub("", riassunto or "").strip()
    # 17/10, GAIA 27 rigiocata: il ripiego consegnava il contributo col suo cartellino «[navigatore]».
    pulito = _ETICHETTA_REGISTRO.sub("", pulito)
    corrispondenza = _RIASSUNTO.fullmatch(pulito)
    return (corrispondenza.group(1) if corrispondenza else pulito).strip()
_NOME_MARCATORE = re.compile(
    r"\b(?:RIPESCA|PASSO\s+A|CHIEDO|ALTRO\s+DISCORSO|DISCORSO\s+NUOVO|"
    r"(?-i:RECALL|HANDOFF|ASK|OTHER\s+THREAD|THREAD|NEW\s+THREAD|SUMMARY))\b"
)


def _e_ragionamento_esposto(testo: str) -> bool:
    """True se l'orientamento sta spiegando il proprio ragionamento interno."""
    pulito = (testo or "").strip()
    if not pulito:
        return False
    righe = [riga.strip() for riga in pulito.splitlines()]
    if any(
        marcatore.fullmatch(riga)
        for riga in righe
        for marcatore in (_CONSEGNA, _CHIEDO, _RIPESCA, _ALTRO_DISCORSO)
    ):
        return False
    # Dentro un marcatore fra quadre la terza persona e' legittima: `[INOLTRA:
    # L'utente sta ...]` parla all'admin, non all'utente (6 dei 22 falsi
    # positivi misurati il 26/09).
    senza_quadre = _MARCATORE_QUADRE.sub("", pulito)
    return bool(
        _UTENTE_IN_TERZA_PERSONA.search(senza_quadre)
        or _NOME_MARCATORE.search(senza_quadre)
    )


def _e_appunti_orientamento(testo: str) -> bool:
    """Riconosce scaffolding o azioni annunciate, ma non ancora eseguite."""
    pulito = (testo or "").strip()
    if not pulito:
        return False
    righe = [riga.strip() for riga in pulito.splitlines()]
    if _MARCATORE_QUADRE.search(pulito) or MARCATORE_CERCA.search(pulito) or any(
        marcatore.fullmatch(riga)
        for riga in righe
        for marcatore in (_CONSEGNA,)
    ):
        return False
    if _annuncia_azione(pulito) and not pulito.endswith("?"):
        return True
    if any(
        marcatore.fullmatch(riga)
        for riga in righe
        for marcatore in (
            _RIASSUNTO, _CHIEDO, _RIPESCA, _ALTRO_DISCORSO,
            _DISCORSO, _DISCORSO_NUOVO,
        )
    ):
        return False
    voci_piano = VOCE_PIANO.findall(pulito)
    return bool(
        INTESTAZIONE_APPUNTI.search(pulito)
        or CAMPO_PROFILO.search(pulito)
        or (len(voci_piano) >= 2 and not SCELTA_ESPLICITA.search(pulito))
    )


def _annuncia_azione(testo: str) -> bool:
    """Un annuncio conta se promette, non se apre la risposta.

    «Ora cerco di spiegarti: la luce…» e' gia' la risposta: dopo i due punti
    arriva il contenuto (review cloud 30/09). «Cerco ora il numero. Ti faccio
    sapere.» no. L'annuncio di un file conta sempre, qualunque cosa segua.
    """
    for trovato in AZIONE_ANNUNCIATA.finditer(testo):
        if ANNUNCIO_FILE.match(testo, trovato.start()):
            return True
        resto = testo[trovato.end():]
        fine = re.search(r"[.!;:\n]", resto)
        if fine is None or fine.group() != ":" or not resto[fine.end():].strip():
            return True
    return False


def _azione_annunciata_non_fatta(testo: str) -> bool:
    """Riconosce una promessa operativa senza marcatore, esclusa una domanda."""
    pulito = (testo or "").strip()
    if not pulito or pulito.endswith("?"):
        return False
    if GENERA_FILE_FORMATO_DEDALO.search(pulito):
        return True
    righe = [riga.strip() for riga in pulito.splitlines()]
    if _MARCATORE_QUADRE.search(pulito) or MARCATORE_CERCA.search(pulito) or any(
        marcatore.fullmatch(riga)
        for riga in righe
        for marcatore in (_CONSEGNA,)
    ):
        return False
    senza_discorso = "\n".join(
        riga for riga in righe if riga and not _DISCORSO.fullmatch(riga)
    )
    return _annuncia_azione(pulito) or bool(SOLO_ANNUNCIO.fullmatch(senza_discorso))


def _dichiara_incapacita(testo: str) -> bool:
    """Riconosce una capacita' negata, salvo una delega gia' presente."""
    pulito = (testo or "").strip()
    # «Non posso inviarla senza il tuo ok: la mando?» chiede, non si arrende.
    if not pulito or pulito.endswith("?"):
        return False
    righe = [riga.strip() for riga in pulito.splitlines()]
    if _MARCATORE_QUADRE.search(pulito) or any(
        marcatore.fullmatch(riga)
        for riga in righe
        for marcatore in (
            _CONSEGNA, _RIASSUNTO, _CHIEDO, _RIPESCA, _ALTRO_DISCORSO,
            _DISCORSO, _DISCORSO_NUOVO,
        )
    ):
        return False
    return bool(INCAPACITA_CAPACITA.search(pulito))


_CORREZIONE_IMPASSE = (
    "Your previous output was not valid: it was neither an answer to the user, "
    "nor a «HANDOFF <specialist>: ...» line, nor «ASK: ...». "
    "Read the request again and retry choosing ONE way only: answer yourself, "
    "or hand over to a specialist (for web searches there is the navigator), "
    "or ASK if a piece of data is missing."
)

_CORREZIONE_DISCORSO_SENZA_RISPOSTA = (
    "You have already named the thread: now answer the request, without "
    "protocol lines."
)

# dopo un RIPESCA riuscito il modello re-emetteva solo RIPESCA
# e il turno chiudeva su CHIEDI_DI_COSA col dato gia' nel system.
# external-task del 30/09: «devo vedere lo stato del progetto. RIPESCA:» in una chat
# appena aperta — non c'era niente da ripescare e il turno usciva sull'annuncio.
_CORREZIONE_RIPESCA_VUOTO = (
    "There are no older exchanges to recover: this whole conversation is "
    "below. Decide now, without writing RECALL:."
)

_CORREZIONE_RIPESCA_GIA_FATTA = (
    "The recovered material is already below: answer with the data asked for, "
    "without writing RECALL: again."
)

# dopo RIPESCA il modello diceva «non compaiono» i millesimi
# pur avendo 127 nel grezzo recuperato (tool ok; cieco il modello).
_CORREZIONE_RIPESCA_NEGA_DATO = (
    "The recovered material already contains the numbers asked for: report "
    "them from the [Recovered older exchanges] section, without saying they "
    "are not there."
)

_NEGA_CIFRE_RIPESCA = re.compile(
    r"\b(?:non (?:compaiono|compare|figurano|trovo|ho (?:trovato|recuperato))|"
    r"non (?:sono|stanno) (?:nei|tra i) dati|"
    r"non (?:li|le|lo) (?:ho|trovo)|"
    r"non (?:mi )?(?:hai) (?:mai )?citat|"
    r"mancano? (?:nei|tra i) dati|"
    r"(?:do(?:es)? not|don't|doesn't) (?:appear|show up)|not (?:in|among) the data|"
    r"I (?:could not|couldn't|can't|cannot) find|(?:is|are) missing from the data)\b",
    re.IGNORECASE,
)


#: Stems (first five letters) that name no subject: function words and words for "number".
_PAROLE_VUOTE_RIPESCA = frozenset({
    "dati", "data", "nume", "numer", "cifre", "cifra", "figur", "valor", "value",
    "della", "delle", "dello", "degli", "nella", "nelle", "nello", "negli", "sono",
    "quest", "quell", "anche", "ancor", "come", "perch", "there", "their", "this",
    "that", "these", "those", "with", "from", "which", "have",
})


def _nega_cifre_del_ripesca(risposta: str, recuperato: str) -> bool:
    """True se la risposta nega cifre presenti nel grezzo ripescato."""
    if not risposta or not recuperato:
        return False
    if not _NEGA_CIFRE_RIPESCA.search(risposta):
        return False
    def _norm(c: str) -> str:
        return c.replace(",", ".")

    def _radici(testo: str) -> set[str]:
        return {p[:5] for p in re.findall(r"[^\W\d_]{4,}", testo.casefold())}

    # The denied subject: words of the denying sentences, minus the denial phrase itself.
    # A recovered number only counts if its line talks about that subject: otherwise a date
    # or an unrelated amount made the engine claim a figure that is really missing.
    soggetto: set[str] = set()
    for frase in re.split(r"(?<=[.!?\n])\s+", risposta):
        negazione = _NEGA_CIFRE_RIPESCA.search(frase)
        if negazione:
            soggetto |= _radici(frase) - _radici(negazione.group(0))
    soggetto -= _PAROLE_VUOTE_RIPESCA
    if not soggetto:  # «Non compaiono.» alone: the subject sits in another sentence of the answer
        negazioni = set().union(*(_radici(m.group(0)) for m in _NEGA_CIFRE_RIPESCA.finditer(risposta)))
        soggetto = _radici(risposta) - negazioni - _PAROLE_VUOTE_RIPESCA
    nella_risposta = {_norm(c) for c in re.findall(r"\d+(?:[.,]\d+)?", risposta)}
    for riga in recuperato.splitlines():
        mancanti = {
            c for c in (_norm(c) for c in re.findall(r"\d+(?:[.,]\d+)?", riga))
            if c not in nella_risposta and len(c.replace(".", "")) >= 2
        }
        if mancanti and soggetto & _radici(riga):
            return True
    return False


CHIEDI_DI_COSA = (
    "Scusa, non ho capito a cosa ti riferisci: me lo dici con qualche parola "
    "in piu'?"
)


def _senza_altro_discorso(risposta: str) -> str:
    """Toglie la riga tecnica dalla risposta prima che la legga l'utente.

    Misurato sul campo il 31/08: quando C riemetteva il marcatore dopo il
    rimontaggio, o quando il discorso non si trovava, Kairos rispondeva
    «ALTRO DISCORSO: la risposta mancante di cui sta parlando». Il marcatore
    e' un fatto interno del motore: fuori non deve uscire mai.
    """
    from kairos.extensions.observability import traccia_gusci

    righe = []
    for riga in risposta.rstrip().splitlines():
        if _ALTRO_DISCORSO.fullmatch(riga.strip()):
            guardia_uscita.scatto("router.altro_discorso_tolto")
            traccia_gusci.registra_scarto(
                "riga tecnica ALTRO DISCORSO tolta dalla risposta", riga,
            )
        else:
            righe.append(riga)
    ripulita = "\n".join(righe).strip()
    # Se non restava altro, C non ha prodotto una risposta: meglio chiedere
    # che restare muti.
    if not ripulita:
        guardia_uscita.scatto("router.altro_discorso_solo_marcatore_chiede")
    return ripulita or CHIEDI_DI_COSA


def _indice_daimon(disponibili: Mapping[str, str]) -> dict[str, str]:
    """Mappa nome normalizzato (minuscolo, strip) → nome canonico del registro."""
    from kairos.core import registries

    index = {name.strip().lower(): name for name in disponibili}
    for spec in registries.all_daimones():
        if spec.name in disponibili and spec.model_name:
            index[spec.model_name.lower()] = spec.name
        elif spec.model_name in disponibili:
            index[spec.name.lower()] = spec.model_name
    return index


# Come il modello sporca il nome nella consegna: parentesi di ogni specie,
# virgolette, e l'articolo che si porta dietro dal roster — che gli mostra
# «- archiviatore (l'Archivista): ...», quindi copia il nickname.
# Gli apostrofi e le virgolette TIPOGRAFICHE ('’ “”) accanto a quelle dritte:
# il modello scrive le prime quando il prompt e' tipograficamente pulito.
_SPORCIZIA = str.maketrans({
    **{segno: "" for segno in "<>[]{}«»\"'`*‘’“”"},
    **{separatore: " " for separatore in "()/+,"},
})
_ARTICOLI = ("il ", "lo ", "la ", "l'", "l’", "i ", "gli ", "le ",
             "daimon ", "daimon_")


def _pulisci_nome(nome: str) -> str:
    """Toglie parentesi, virgolette e articoli dal nome scritto dal modello."""
    pulito = nome.translate(_SPORCIZIA).strip().lower()
    for articolo in _ARTICOLI:
        if pulito.startswith(articolo):
            pulito = pulito[len(articolo):].strip()
            break
    return pulito


def _risolvi_daimon(nome: str, indice: Mapping[str, str]) -> str | None:
    """Risolve un nome scritto dal modello al nome canonico, o None se assente.

    ⚠️ Tollerante di proposito. Il 30/08 il ponte ha scritto
    «PASSO A <l'Archivista>» e il motore ha risposto «Daimon destinatario
    sconosciuto»: la consegna e' andata persa e il turno ha risposto a vuoto.
    Il match esatto in minuscolo non basta, perche' il roster mostra al modello
    il nickname accanto al nome ed e' quello che copia.
    """
    pulito = _pulisci_nome(nome)
    if not pulito:
        return None
    if pulito in indice:
        return indice[pulito]
    # Nome dentro una frase: «archiviatore (posta)», «l'archiviatore per favore».
    # Si confrontano PAROLE INTERE, non sottostringhe: con la sottostringa un
    # daimon di nome «a» rispondeva a «fantasma» (preso dal test del 30/08).
    for parola in pulito.replace("_", " ").split():
        if parola in indice:
            return indice[parola]
    return None


def _estrai_riassunto(prompt_c: str) -> str | None:
    """Estrae il riassunto solo quando chiude il Prompt-C."""
    righe = prompt_c.rstrip().splitlines()
    if not righe:
        return None
    corrispondenza = _RIASSUNTO.fullmatch(righe[-1].strip())
    return corrispondenza.group(1).strip() if corrispondenza else None


def _chi_riceve(piano: str, eseguiti: Sequence[str]) -> str | None:
    """Chi riceve il lavoro finito, risolvendo «torna a me».

    Il piano lo scrive un daimon, e quando vuole indietro il lavoro scrive «io»
    — non il proprio nome. `ciclo.destinatario` vede solo il testo e non puo'
    sapere chi sia: lo sa qui, dove si conoscono i cicli gia' fatti. Il piano
    nasce nel primo, quindi «io» e' il primo eseguito.
    """
    chi = ciclo.destinatario(piano)
    if chi is None and ciclo.RIGA_DESTINATARIO.rstrip(":").lower() not in piano.lower():
        # ⭐ La riga manca. NON vuol dire «vai all'utente»: vuol dire che chi
        # scriveva il piano se n'e' dimenticato — misurato il 17/09, succede
        # in tre piani su sei. Il proprietario naturale di un lavoro lungo e'
        # chi l'ha aperto, e sara' lui a decidere se andare a D. Andarci da
        # soli toglierebbe al demiurgo il collaudo sul daimon vero.
        chi = ciclo.CHI_HA_SCRITTO
    if chi == ciclo.CHI_HA_SCRITTO:
        return eseguiti[0] if eseguiti else None
    return chi


_INDIRIZZO = re.compile(r"0x[0-9a-fA-F]+")


def _senza_frame_ripetuti(testo: str, minimo: int = 8) -> str:
    """Nell'uscita di errori, toglie i frame di pila identici a parte gli indirizzi.

    19/10: un overflow di pila incollava centinaia di volte lo stesso frame
    (25 KB). La richiesta conta due volte nel budget della storia: la storia, cioe' l'unica
    copia dell'enunciato, usciva dal prompt. Vale solo se il testo e' un'uscita di errori, e
    solo per righe che differiscono negli indirizzi esadecimali: i numeri decimali restano
    dati dell'utente e non si toccano.
    """
    if not _uscita_di_errori(testo):
        return testo
    righe = testo.split("\n")
    forme = [_INDIRIZZO.sub("#", r) for r in righe]
    fuori: list[str] = []
    i = 0
    while i < len(righe):
        for periodo in (1, 2, 3):
            blocco = forme[i:i + periodo]
            if len(blocco) < periodo or not any(_INDIRIZZO.search(r) for r in righe[i:i + periodo]):
                continue
            n = 1
            while forme[i + n * periodo:i + (n + 1) * periodo] == blocco:
                n += 1
            if n >= minimo:
                guardia_uscita.scatto("router.frame_ripetuti_omessi")
                fuori += righe[i:i + 2 * periodo]
                # Two blocks are kept: the omitted count is in lines, blocks may span 1-3 lines.
                fuori.append(f"[... {(n - 2) * periodo} more identical lines omitted]")
                i += n * periodo
                break
        else:
            fuori.append(righe[i])
            i += 1
    return _senza_frame_gia_visti(fuori)


_FRAME_DI_PILA = re.compile(r"^\s+at \S.*\)\s*$")


def _senza_frame_gia_visti(righe: list[str]) -> str:
    """Un frame di pila identico a uno gia' scritto sopra non porta niente di nuovo.

    28/10: ogni test fallito di Gradle ripete le stesse ~100 righe di
    JUnit, 72 KB in tutto. Oltre i 24 KB l'ingresso veniva paginato (testa e coda) e le
    righe che dicevano QUALI test erano falliti restavano nel mezzo, mai lette. Tolti i
    frame ripetuti il log sta intero sotto la soglia. Le righe tolte sono sostituite da
    un segno con il loro numero; i frame diversi (numeri di riga, classi) restano.
    """
    visti: set[str] = set()
    fuori: list[str] = []
    omessi = 0
    for riga in righe:
        if _FRAME_DI_PILA.match(riga):
            if riga in visti:
                omessi += 1
                continue
            visti.add(riga)
        if omessi:
            fuori.append(f"[... {omessi} stack frames already shown above omitted]")
            omessi = 0
        fuori.append(riga)
    if omessi:
        fuori.append(f"[... {omessi} stack frames already shown above omitted]")
    return "\n".join(fuori)


def _con_ripresa_client(funzione: Callable[..., str]) -> Callable[..., str]:
    """Keep the delivery checkpoint on every interrupted router exit."""
    @wraps(funzione)
    def esegui(**kwargs: Any) -> str:
        try:
            return funzione(**kwargs)
        except TurnoInterrotto as exc:
            from kairos.extensions.observability.dedalo_esecuzioni import salva_ripresa_router

            salva_ripresa_router(exc.stato.prompt_c)
            raise
    return esegui


def _con_richiesta_compatta(funzione: Callable[..., str]) -> Callable[..., str]:
    """Compatta le uscite di errori PRIMA che l'ingresso sia misurato e paginato."""
    @wraps(funzione)
    def esegui(**kwargs: Any) -> str:
        for nome in ("richiesta", "richiesta_precedente"):
            if kwargs.get(nome):
                kwargs[nome] = _senza_frame_ripetuti(kwargs[nome])
        return funzione(**kwargs)
    return esegui


@_con_richiesta_compatta
@ingresso.del_turno
@_con_ripresa_client
def esegui_turno(
    *,
    guscio_a: str,
    contesto: str,
    storia_recente: str | None = None,
    richiesta: str,
    richiesta_precedente: str | None = None,
    prompt_empatico: str,
    sovracontesto: str,
    esecutore: Esecutore,
    coda_volatile: str | None = None,
    ora_d: str | None = None,
    daimon_disponibili: Mapping[str, str] | None = None,
    daimon_iniziali: Sequence[str] = (),
    tetto_token: int | None = None,
    riserva_token: int | None = None,
    # Turn measurement for ingresso.del_turno; separate from the history budget.
    input_context_tokens: int | None = None,
    max_daimon: int | None = None,
    istruzione_daimon: str = _ISTRUZIONE_DAIMON,
    istruzione_finale: str | None = None,
    stato: StatoTurno | None = None,
    risposta_ripresa: str | None = None,
    # Cappelli del disegno: la persona non sta in A,
    # ogni guscio se la mette in coda. None = comportamento di prima.
    cappello_c: str | None = None,
    cappello_d: str | None = None,
    carattere_d: str | None = None,
    # Rimonta il Guscio B su un altro discorso, quando C dice che il contesto
    # non e' quello giusto. None = il ribaltamento e' spento (comportamento
    # di prima).
    rimonta_b: Callable[[str], str] | None = None,
    daimon_eredita_ab: bool = False,
    filoni_noti: Sequence[str] | None = None,
    assegna_filone: AssegnaFilone | None = None,
    filone_ripiego: str | None = None,
    turni_troncati: int = 0,
    filone_corrente: str | None = None,
    recupera_discorso: Callable[[str, str, int], str] | None = None,
    # ⛔ Il Ciclope arriva DA FUORI, non si importa: il core non deve nominare
    # un daimon per nome (regola dei daimon, e la guardia dell'accoppiamento).
    # Senza di lui il ciclo non si accende nemmeno in presenza di un piano —
    # sono i due contatori ciechi a tenere in piedi il turno, e non si tolgono
    # se non c'e' chi guarda al loro posto.
    giudica_ciclo: Callable[[str, Sequence[str]], ciclo.Verdetto | None] | None = None,
    rivedi_piano: RivediPiano | None = None,
    lavoro_consegnato: Callable[[], bool] | None = None,
    # Manopole generiche di un canale/estensione: senza orientamento il turno parte
    # da D (chi risponde puo' ancora passare a uno specialista con HANDOFF);
    # `compito_d_extra` va in fondo al COMPITO di D (R1, R6), mai in A/B/B1/C.
    salta_orientamento: bool = False,
    compito_d_extra: str = "",
    lang: str = "en",
) -> str:
    """Esegue o riprende la staffetta C, la riduce e conclude con D."""
    from kairos import config

    tempo_dedalo = _TempoDedalo(config.TEMPO_TURNO_S)
    contesto_guardia = contesto
    if storia_recente is not None:
        contesto_guardia = with_system_tail(contesto_guardia, storia_recente)
    guardia_uscita.inizia(richiesta, contesto_guardia)
    if stato is not None:
        from kairos.extensions.observability.dedalo_esecuzioni import ripristina_registro_consegna

        ripristina_registro_consegna()
    # Anche dentro un ciclo di Dedalo serve sapere da quando corre il turno (daimon.py).
    guardia_uscita.stato_estensioni()["tempo_turno_inizio"] = tempo_dedalo.inizio
    tetto_token, riserva_token, *_ = misure = misure_tetto(tetto_token, riserva_token)
    if max_daimon is None:
        max_daimon = config.ROUTER_MAX_DAIMON
    if not client_tools.protected():
        max_daimon = None
        # The client path delivers Ciclope decisions through pending tool results.
        # The historical router observer discarded every decision, so do not infer.
        giudica_ciclo = None
    if max_daimon is not None and max_daimon < 0:
        raise ValueError("max_daimon non può essere negativo")
    if tetto_token < 1:
        raise ValueError("tetto_token deve essere positivo")
    if riserva_token < 0:
        raise ValueError("riserva_token non può essere negativa")
    if daimon_disponibili is None:
        daimon_disponibili = {}
    if istruzione_finale is None:
        istruzione_finale = _istruzione_finale(
            "" if daimon_eredita_ab and coda_volatile is None else richiesta
        )
    if salta_orientamento and daimon_disponibili:
        istruzione_finale = with_system_tail(
            istruzione_finale, _handoff_da_d(sorted(daimon_disponibili)))
    if compito_d_extra:
        istruzione_finale = with_system_tail(istruzione_finale, compito_d_extra)

    # ⚠️ L'istruzione sui filoni sta in coda al SYSTEM del guscio, non nel
    # contesto B: in B era inerte (0 marcatori `DISCORSO:` su 55 turni), perche'
    # il modello la leggeva come parte della conversazione invece che come
    # regola operativa. `CHIEDO:` funziona proprio perche' sta fra le regole.
    # In coda e non in testa: davanti azzererebbe il prefisso caldo.
    istruzione_filone = None
    if filoni_noti is not None:
        nomi_filoni = ", ".join(filoni_noti) or "(nessuno)"
        istruzione_filone = _ISTRUZIONE_FILONE_INCERTO.format(
            filoni=nomi_filoni
        )

    # Il budget del filone limita B da solo; il provider conta anche A, cappelli,
    # istruzione e schemi tool. La riserva copre questi ultimi, qui si riduce la
    # sola parte sacrificabile: la storia recente, mantenendo i turni più nuovi.
    from kairos.core.llm import SEPARATORE_GUSCI

    if storia_recente is not None:
        fisso = with_system_tail(guscio_a, contesto)
        fisso = with_system_tail(fisso, ingresso.riduci(richiesta))
        if cappello_c is not None:
            fisso = with_system_tail(fisso, cappello_c)
        fisso = with_system_tail(fisso, sovracontesto)
        if istruzione_filone is not None:
            fisso = with_system_tail(fisso, istruzione_filone)
        istruzione = _istruzione_orientamento(
            "" if daimon_eredita_ab and coda_volatile is None else ingresso.riduci(richiesta)
        )
        if salta_orientamento:
            istruzione = istruzione_finale
        stabile = sum(_peso_json(parte or "")
                      for parte in (guscio_a, contesto, cappello_c, istruzione_filone))
        storia_recente = storia_nel_tetto(storia_recente, fisso, istruzione, misure, stabile, richiesta)

    # Schema del 30/09: col motore a gusci ogni guscio (B, B1, ogni risultato
    # C) e' un pezzo a se', e sul locale un messaggio a se': i segnalibri della
    # KV cadono sui confini e ogni fase calcola solo il suo pezzo nuovo.
    separatore = SEPARATORE_GUSCI if coda_volatile is not None else "\n\n"
    turno = Turno(guscio_a, separatore)
    testo_b = contesto
    if coda_volatile is None:
        if storia_recente is not None:
            testo_b = with_system_tail(testo_b, storia_recente)
        testo_b = with_system_tail(testo_b, richiesta)
        turno.accoda("B", testo_b)
    else:
        turno.accoda("B", testo_b)
        # B1: gli scambi, poi ora e filone, poi il messaggio nuovo in un pezzo
        # suo, ultimo materiale prima del compito (l'admin 02/10). Il segnalibro
        # di fine turno (A+B+scambi) combacia cosi' col turno dopo.
        turno.accoda("B1", storia_recente or "")
        if coda_volatile:
            turno.accoda("ORA", coda_volatile)
        turno.accoda("RICHIESTA", ingresso.riduci(richiesta))

    def system_fase(*fissi: str, variabili: Sequence[str] = ()) -> str:
        """Monta A+B+B1, coda volatile, poi le istruzioni corte della fase."""
        system = turno.prefisso_stabile()
        for pezzo in fissi:
            if pezzo:
                system = _unisci(system, pezzo, separatore)
        for pezzo in variabili:
            if pezzo:
                system = _unisci(system, pezzo, separatore)
        return system

    if stato is None:
        coda = deque((nome, None) for nome in daimon_iniziali)
        eseguiti: list[str] = []
        prompt_c: str | None = None
        orientamento_fatto = bool(daimon_iniziali) or salta_orientamento
        chiarimento_chiesto = False
        if (
            salta_orientamento
            and filoni_noti is not None
            and filone_ripiego
            and assegna_filone
        ):
            # Nessuno sceglie il filone: vale il ripiego deterministico, come
            # nel salto «modifica codice -> dedalo».
            assegna_filone(filone_ripiego, True)
    else:
        coda = deque(stato.pendenti)
        eseguiti = list(stato.eseguiti)
        prompt_c = stato.prompt_c or None
        orientamento_fatto = stato.orientamento_fatto or bool(
            coda or eseguiti or prompt_c
        )
        chiarimento_chiesto = stato.chiarimento_chiesto
        if prompt_c is not None:
            turno.accoda("C", prompt_c, potabile=True)
        if stato.attende_risposta_ciclope and risposta_ripresa is not None:
            numero = len(ciclo.risultati(prompt_c or "")) + 1
            prompt_c = _unisci(
                prompt_c or _REGOLE_FASE_C,
                f"{ciclo.MARCATORE_RISULTATO.format(n=numero)}\n"
                f"[user] {risposta_ripresa.strip()}",
                separatore,
            )
            risposta_ripresa = None
            turno.pota("C", prompt_c)
    indice = _indice_daimon(daimon_disponibili)
    nomi_eseguiti = {_risolvi_daimon(n, indice) or n for n in eseguiti}
    prima_risposta = ""
    appunti_orientamento = ""
    appunti_esauriti = ""
    riassunto_ripresa: str | None = None
    prompt_dedalo_corrente = ""
    # R6b, 08/10: l'appunto del Ciclope che ha fermato un Dedalo
    # arriva al Dedalo fresco successivo; passando dal Demiurgo si perdeva.
    appunto_ciclope_dedalo = ""
    # The reason of the verdict that restarted Dedalo, for its task (None = not a verdict restart).
    from kairos.extensions.observability import dedalo_esecuzioni

    motivo_riavvio_dedalo: str | None = dedalo_esecuzioni.verdetto_non_fatto() if stato is not None else None
    analisi_demiurgo = ""
    # La correzione data a un Dedalo dopo un «non fatto»: se il ciclo dopo e' «fatto»
    # il Demiurgo valuta se impararla (biblioteca.impara).
    correzione_in_prova: tuple[str, str] | None = None
    # 08/10 (l'admin): la domanda all'utente prima del lavoro la fa il Demiurgo nell'analisi
    # (marcatore CHIEDO, come i daimon); la risposta va all'analisi e a Dedalo.
    domanda_demiurgo = ""
    chiarimento_utente_dedalo = ""
    strumenti_dedalo_correnti: tuple[str, ...] = ()
    codice_non_verificato = False
    storia_cicli_dedalo: list[str] = []
    prompt_dedalo_disabilitato = False
    risposta_demiurgo_prompt_fallback = ""
    strade_dedalo_correnti: list[_StradaDedalo] = []
    strade_dedalo_chiave: tuple[str, str, str, tuple[tuple[str, str], ...]] | None = None
    strade_dedalo_tentate: list[tuple[str, str]] = []
    strade_dedalo_errori = ""
    strade_v2 = _StradeV2(getattr(config, "STRADE_V2_N", 3)) if (client_tools.protected() and getattr(config, "STRADE_V2", False)) else None
    riproduci_ora = False
    riferimento_ora = False
    dedalo_fresco_prima_eseguito = False
    dedalo_fresco_prima_risposta: str | None = None
    dedalo_fresco_prima_scartato = ""

    def con_risposta_ripresa(istruzione: str) -> str:
        """Accoda una volta la risposta dell'utente al guscio rimasto sospeso."""
        nonlocal risposta_ripresa
        if risposta_ripresa is None:
            return istruzione
        risposta = risposta_ripresa
        risposta_ripresa = None
        return with_system_tail(
            istruzione,
            f"[User answer to clarification] {risposta}",
        )

    prosecuzioni: dict = {}

    def esegui_fase(
        system: str,
        istruzione: str,
        nome: str,
        ciclo_n: int | None = None,
        strumenti: tuple[str, ...] = (),
        testa_nuda: bool = False,
        max_tokens: int | None = None,
        temperatura: float | None = None,
        sola_verifica: bool = False,
        decision_format: str = "",
        material_shells: Sequence[tuple[str, str]] | None = None,
        decision_base: str = "",
    ) -> str:
        """Esegue una fase esponendo al thread nome e numero del ciclo."""
        annullo.controlla()  # fermo morbido: ogni fase, D compresa, parte solo se il turno non e' fermato
        from kairos.extensions.observability import inferenze, traccia_gusci

        if (not client_tools.protected() and nome.startswith("C:") and not sola_verifica
                and not client_tools.workspace_delegate(nome[2:])):
            istruzione = with_system_tail(istruzione,
                f"Execution tools: {_nomi_esecuzione()} are available now. "
                "Any command, installation and path of the workspace is allowed. "
                "Change the actual files through them and report real evidence.")
        if nome == "C:dedalo":
            from kairos.core.verifica_completamento import (
                red_run_handover, reproduction_handover, stato_riproduzione)
            from kairos.extensions.observability import dedalo_esecuzioni

            # Data before the order; a continuing conversation already holds it (kairos_agent drops it).
            riproduzione = reproduction_handover(stato_riproduzione().get("completion_history", []), richiesta)
            if not riproduzione and dedalo_esecuzioni.verdetto_non_fatto() is not None:
                # Restart after NOT DONE: the request may name no error, the red run is still the data.
                riproduzione = red_run_handover(stato_riproduzione())
            guardia_uscita.stato_estensioni()["dedalo_reproduction"] = riproduzione
            istruzione = with_system_tail(istruzione, riproduzione)
            if riproduzione:
                from kairos.extensions.daimones.core.dedalo import conversazione

                conversazione.registra_riepilogo(riproduzione)
        if nome == "C:dedalo" and (lacuna := guardia_uscita.stato_estensioni().pop("completion_gap", "")):
            istruzione = with_system_tail(istruzione, lacuna)
        # Gli algoritmi sopra lavorano sull'originale. Al modello arriva una
        # vista stabile; nelle consegne con materiale ereditato basta il riferimento.
        testa = guscio_a.strip()
        system = (
            testa + ingresso.riduci(system[len(testa):])
            if testa and system.startswith(testa) else ingresso.riduci(system)
        )
        istruzione = ingresso.riduci(istruzione, riferimenti=not testa_nuda and daimon_eredita_ab)

        # Dove passano i confini fra A, B e C: dal `system` concatenato non si
        # ricavano — i gusci si uniscono con una riga vuota come un paragrafo
        # qualunque — e senza non si puo' dire quale guscio conteneva cosa.
        traccia_gusci.gusci_del_momento([
            (nome, testo if nome == "A" else ingresso.riduci(testo))
            for nome, testo in (material_shells if material_shells is not None else turno.spezzoni())
        ])
        segno_verifica = gusci.SOLA_VERIFICA.set(sola_verifica)
        segno_prosecuzioni = gusci.PROSECUZIONI.set(prosecuzioni)
        segno = gusci.MATERIALE.set(system)
        segno_strumenti = gusci.STRUMENTI_DAIMON.set(strumenti)
        segno_testa_nuda = gusci.TESTA_NUDA.set(testa_nuda)
        segno_max_tokens = gusci.MAX_TOKENS_FASE.set(max_tokens)
        segno_temperatura = gusci.TEMPERATURA_FASE.set(temperatura)
        nota_pensiero: dict = {}
        segno_pensiero = gusci.PENSIERO_TRONCATO.set(nota_pensiero)
        if nome.startswith("C:"):
            gusci.ULTIMA_CHIAMATA_DAIMON.set(None)
            gusci.ULTIMA_RICHIESTA_MODELLO.set(None)
            gusci.ULTIMO_MODELLO_LOCALE.set(None)
        bridge = client_tools.active()
        if (bridge is not None and not sola_verifica
                and nome == "C:" + client_tools.workspace_executor()):
            # Keep the executor, its private conversation and the turn's context alive.
            saved_context = contextvars.copy_context()
            bridge.resume_workspace = lambda order: saved_context.run(
                esegui_fase, system, order, nome, ciclo_n, strumenti, testa_nuda,
                max_tokens, temperatura,
            )

        def take_handoff(reply: Any) -> str:
            """The handoff left by the call just made, taken once; empty when it left none."""
            if bridge is None or not bridge.pending_handoff:
                return ""
            # Agno keeps StopAgentRun's payload in the tool result only.
            # The engine owns this handoff; no further inference is needed.
            handoff, bridge.pending_handoff = bridge.pending_handoff, ""
            # The prose written with the denied call is the planner's reading: it travels
            # with the handoff instead of being replaced by it.
            reading = reply.strip() if isinstance(reply, str) else ""
            if reading and handoff not in reading:
                return f"{handoff}\nThe planner's reading before this call: {reading}"
            return handoff

        def finish_decision(reply: str, task: str, previous: tuple[tuple[str, str], ...] = ()) -> str:
            """Repair the decision contract once, with only the format instruction last."""
            from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import RESPONSE

            if decision_base and not _leggi_verdetto_dedalo(reply).esito:
                reply = _merge_citation_recall(decision_base, reply)
            # An unreadable first answer may be a refusal: a later citation-only answer cannot inherit DONE.
            inherit = decision_base if _leggi_verdetto_dedalo(reply).esito else ''
            short_decision = RESPONSE.get() is not None
            def valid(text: str) -> bool:
                if short_decision and _leggi_verdetto_dedalo(text or '').esito:
                    return True
                if not short_decision and _PRIMA_RIGA_ESITO.search(text or ''):
                    return True
                # A plan with readable steps is a planner decision too: the cycle runs its steps, and
                # an unknown executor has its own correction. A verdict never accepts one.
                return 'HANDOFF' in decision_format and bool(
                    any(_CONSEGNA.fullmatch(line.strip()) for line in (text or '').splitlines())
                    or ciclo.passi(ciclo.leggi_piano(text or '')))

            if not decision_format:
                return reply
            # A valid Dedalo prompt is a planner answer: the reader after this call hands it to Dedalo.
            # Checked as prepara_prompt_dedalo checks it: a cut or malformed prompt keeps the format retry.
            if (decision_format == _DECISION_FORMAT_REMINDER and _dedalo_scrive_prompt_acceso()
                    and (letto_prompt := _leggi_risposta_prompt_dedalo(reply, "dedalo").prompt)
                    and not _prompt_dedalo_invalido(letto_prompt, richiesta)):
                return reply
            if short_decision and valid(reply):
                return reply
            reply = _etichetta_esito(reply)
            if valid(reply):
                return reply
            token = gusci.RISPOSTA_PRECEDENTE.set((*previous, (task, reply or '')))
            try:
                # The bare text judge does not consume RISPOSTA_PRECEDENTE.
                retry_task = with_system_tail(task, decision_format) if short_decision else decision_format
                raw_repeated = esecutore(system, retry_task, nome)
                if handoff := take_handoff(raw_repeated):
                    return handoff
                repeated = (raw_repeated if short_decision and valid(raw_repeated)
                            else _etichetta_esito(raw_repeated))
                if inherit and not _leggi_verdetto_dedalo(repeated).esito:
                    repeated = _merge_citation_recall(inherit, repeated)
            finally:
                gusci.RISPOSTA_PRECEDENTE.reset(token)
            if valid(repeated):
                return repeated
            if decision_format == _RICHIAMO_FORMATO_VERDETTO:
                # Still unreadable: a written DEDALO_TASK is kept for the caller, never dropped.
                return next((r for r in (repeated, reply)
                             if _campo_verdetto(r or '', 'COMPITO_DEDALO')), '')
            return 'OUTCOME: NOT DONE\nREASON: ' + _MOTIVO_VERDETTO_MANCANTE

        try:
            with inferenze.etichetta(nome, ciclo_n=ciclo_n):
                try:
                    risposta = esecutore(system, istruzione, nome)
                except BaseException as causa:
                    if not client_tools.protected():
                        raise
                    ridotta = _istruzione_nella_finestra(system, istruzione, causa)
                    if ridotta is None:
                        raise
                    guardia_uscita.scatto("router.ingresso_accorciato_overflow", nome)
                    logger.warning(
                        "%s oltre contesto: un retry con l'ingresso accorciato (%d -> %d caratteri)",
                        nome, len(istruzione), len(ridotta),
                    )
                    istruzione = ridotta
                    nota_pensiero.clear()
                    risposta = esecutore(system, istruzione, nome)
                if handoff := take_handoff(risposta):
                    return handoff
                from kairos.core import llm
                risposta = llm.riprova_pensiero_troncato(
                    nota_pensiero, risposta,
                    lambda _tetto: esecutore(system, istruzione, nome), nome,
                    forza_tetto_fase=True,
                )
                if handoff := take_handoff(risposta):
                    return handoff
                if not nome.startswith("C:"):
                    return risposta
                from kairos.core import registries

                try:
                    taglie = registries.get_daimon(
                        nome.removeprefix("C:")
                    ).istruzioni_a_taglie
                except KeyError:
                    return finish_decision(risposta, istruzione)
                usate: set[str] = set()
                compito, fatte = istruzione, ()
                while True:
                    marcatore = _ISTRUZIONI_A_TAGLIA.search(risposta)
                    if marcatore is None:
                        return finish_decision(risposta, compito, fatte)
                    taglia = marcatore.group(1)
                    taglia = {"plan": "piano", "capability": "capacita"}.get(taglia, taglia)
                    if taglia not in taglie or taglia in usate:
                        return finish_decision(risposta, compito, fatte)
                    usate.add(taglia)
                    fine_riga = risposta.find("\n", marcatore.start())
                    if fine_riga == -1:
                        fine_riga = len(risposta)
                    risposta_marcata = risposta[:fine_riga]
                    passo_incollato = risposta[marcatore.end():fine_riga].strip()
                    # La risposta assistant finisce alla riga del marcatore;
                    # la nuova run nella stessa sessione la conserva e accoda
                    # il testo seguente come messaggio user (R5, R11). Se sulla
                    # stessa riga c'e' gia' un PASSO A, resta in coda al risultato
                    # della taglia invece di sparire.
                    risposta = risposta_marcata
                    # 06/11 (scatola nera arena 9, 556808): con la sola riga del
                    # marcatore come risposta assistant, a T=0 il modello la ripete
                    # invece di seguire la taglia (rigiocata: eco identica; con la
                    # taglia in coda al compito: piano e HANDOFF). La taglia va
                    # allora in coda al compito stesso: si cresce comunque in coda.
                    solo_marcatore = not risposta[:marcatore.start()].strip() and not passo_incollato
                    if solo_marcatore:
                        compito_taglia = f"{compito.rstrip()}\n\n{taglie[taglia]}"
                    else:
                        fatte = (*fatte, (compito, risposta))
                        compito_taglia = taglie[taglia]
                    segno_risposta = gusci.RISPOSTA_PRECEDENTE.set(fatte)
                    try:
                        risposta = esecutore(system, compito_taglia, nome)
                    finally:
                        gusci.RISPOSTA_PRECEDENTE.reset(segno_risposta)
                    if handoff := take_handoff(risposta):
                        # The step glued to the marker line is not in the handoff: it follows it.
                        return with_system_tail(handoff, passo_incollato)
                    if passo_incollato:
                        risposta = with_system_tail(risposta, passo_incollato)
                    compito = compito_taglia
        finally:
            gusci.SOLA_VERIFICA.reset(segno_verifica)
            gusci.PENSIERO_TRONCATO.reset(segno_pensiero)
            gusci.PROSECUZIONI.reset(segno_prosecuzioni)
            gusci.TEMPERATURA_FASE.reset(segno_temperatura)
            gusci.MAX_TOKENS_FASE.reset(segno_max_tokens)
            gusci.TESTA_NUDA.reset(segno_testa_nuda)
            gusci.STRUMENTI_DAIMON.reset(segno_strumenti)
            gusci.MATERIALE.reset(segno)

    def richiesta_per_dedalo() -> str:
        return _unisci(
            _unisci(
                _con_richiesta_precedente(
                    richiesta, ingresso.riduci(richiesta_precedente or ""),
                ),
                f"[User answer to clarification] {chiarimento_utente_dedalo}"
                if chiarimento_utente_dedalo else "",
                "\n\n",
            ),
            _chiamate_dagli_errori(richiesta, massimo=_TETTO_CITAZIONI_DEDALO, file_testo=_file_nominati_per_dedalo(richiesta)),
            "\n\n",
        )

    def impara_dal_ciclo(motivo: str, prompt_corretto: str) -> None:
        """Una chiamata corta: la correzione vale in generale? Se si', in biblioteca."""
        from kairos.extensions.daimones.core.demiurgo import biblioteca

        # 11/10 sera, l'admin: spente mentre si tolgono le regole nate per vincere i test
        # («Always verify fixes with a dedicated test file»).
        if not getattr(config, "DEMIURGO_IMPARA", False):
            return

        try:
            risposta = esegui_fase(
                _IMPARA_DEMIURGO,
                "\n\n".join((
                    "<work_for_dedalo>\n" + analisi_demiurgo + "\n</work_for_dedalo>",
                    "WHAT FAILED BEFORE: " + motivo,
                    "<corrected_prompt>\n" + prompt_corretto + "\n</corrected_prompt>",
                    _CHIUSURA_IMPARA_DEMIURGO,
                )),
                "C:demiurgo", strumenti=(), testa_nuda=True,
                max_tokens=_MAX_TOKENS_IMPARA_DEMIURGO,
            )
        except BaseException:
            logger.debug("demiurgo: regola non valutata", exc_info=True)
            return
        regola = _campo_verdetto(risposta, "REGOLA").splitlines()[0].strip() if _campo_verdetto(risposta, "REGOLA") else ""
        quando = _campo_verdetto(risposta, "QUANDO").splitlines()[0].strip() if _campo_verdetto(risposta, "QUANDO") else ""
        # Le stesse guardie del prompt: niente pezzi della richiesta in una regola generale.
        if not regola or not quando or len(regola) > 300 or _prompt_dedalo_invalido(regola, richiesta):
            guardia_uscita.scatto("router.regola_appresa_scartata")
            return
        chiave = biblioteca.impara(quando, regola, f"imparata {datetime.now():%d/%m/%Y} da: {motivo[:120]}")
        if chiave:
            logger.info("demiurgo: regola imparata %s: %s", chiave, regola)

    def prepara_prompt_dedalo(prompt_precedente: str = "", risultato_dedalo: str = "") -> bool | None:
        nonlocal prompt_c, prompt_dedalo_corrente, strumenti_dedalo_correnti
        nonlocal codice_non_verificato, analisi_demiurgo, correzione_in_prova
        nonlocal domanda_demiurgo, chiarimento_utente_dedalo, risposta_ripresa
        nonlocal risposta_demiurgo_prompt_fallback, judge_calls
        risposta_demiurgo_prompt_fallback = ""

        def demiurgo(materiale: str, max_tokens: int, format_line: str = "") -> str:
            system_d, istruzione_d = materiale.split("[lavoro]", 1)
            return esegui_fase(
                system_d.strip(), istruzione_d.strip(),
                "C:demiurgo", strumenti=(), testa_nuda=True, max_tokens=max_tokens,
                decision_format=format_line,
            )

        motivo = ""
        letto = _PromptDedalo(esito="", prompt="", strumenti=())
        try:
            if risultato_dedalo:
                # This check is a judgment too: without it DEDALO_RESTART_CAP never fires here.
                judge_calls += 1
                # La verifica giudica con la richiesta intera e i segnali veri; il prompt
                # nuovo, se serve, lo scrive il passo 2 come la prima volta.
                materiale_v = _materiale_demiurgo_verifica(richiesta, prompt_precedente, risultato_dedalo)
                materiale_v += _requirement_review(richiesta) + _completion_facts()
                risposta = demiurgo(materiale_v, _MAX_TOKENS_DEMIURGO_PREPARA,
                                    _RICHIAMO_FORMATO_VERDETTO)
                guardia_uscita.registra_daimon("demiurgo", risposta)
                _annota_storia_dedalo("Demiurgo verdict on Dedalo's work", risposta or "")
                esito, motivo = _esito_verifica_demiurgo(risposta)
                if esito == 'FATTO' and (gap := _completion_gap(richiesta, risposta, room=worker_round_affordable())):
                    if _solo_citazioni_mancanti(richiesta, risposta, gap):
                        guardia_uscita.scatto("router.citazioni_chieste_al_giudice")
                        ripetuta = demiurgo(materiale_v + "\n\n" + _RICHIAMO_CITAZIONI.format(gap=gap),
                                            _MAX_TOKENS_DEMIURGO_PREPARA)
                        esito_r, motivo_r = _esito_verifica_demiurgo(ripetuta)
                        if _PRIMA_RIGA_ESITO.search(ripetuta or ""):
                            risposta, esito, motivo = ripetuta, esito_r, motivo_r
                            gap = (_completion_gap(richiesta, risposta, room=worker_round_affordable())
                                   if esito == 'FATTO' else '')
                    if gap:
                        guardia_uscita.scatto("router.fatto_del_giudice_rifiutato", gap[:300])
                        esito, motivo = 'NON FATTO', gap
                _ricorda_verdetto(esito, motivo)
                letto = _PromptDedalo(esito=esito, prompt="", strumenti=())
                if client_tools.protected() and letto.esito != "FATTO" and _non_verificabile_locale_da_solo(risultato_dedalo, motivo):
                    guardia_uscita.scatto("router.verifica_locale_assente_demiurgo")
                    prompt_c = _unisci(
                        prompt_c or _REGOLE_FASE_C,
                        _VERIFICA_LOCALE_ASSENTE,
                        separatore,
                    )
                    turno.pota("C", prompt_c)
                    return False
            else:
                if risposta_ripresa is not None:
                    chiarimento_utente_dedalo, risposta_ripresa = risposta_ripresa.strip(), None
                analisi = demiurgo(
                    "\n\n".join((
                        _ANALISI_DEMIURGO,
                        "[lavoro]\n<request_for_dedalo>\n" + richiesta_per_dedalo()
                        + "\n</request_for_dedalo>",
                        _CHIUSURA_ANALISI_DEMIURGO,
                    )),
                    _MAX_TOKENS_ANALISI_DEMIURGO,
                )
                chiede = re.search(r"(?im)^(?-i:ASK):\s*(.+)$", analisi or "")
                # «CHIEDO: None» (banco 08/10 sera): non e' una domanda.
                if chiede and chiede.group(1).strip().strip(".-").casefold() in {"none", "nessuna", "nessuno", "n/a", ""}:
                    chiede = None
                from kairos.core.router_engine_it import INVITO_A_CHIEDERE

                if chiede and not INVITO_A_CHIEDERE.search(richiesta or ""):
                    guardia_uscita.scatto("router.domanda_demiurgo_senza_invito")
                    chiede = None
                if chiede and not chiarimento_chiesto and not chiarimento_utente_dedalo:
                    domanda_demiurgo = chiede.group(1).strip()
                    return None
                analisi_demiurgo = re.sub(r"(?im)^(?-i:ASK):.*$", "", analisi or "").strip()
        except Exception:
            logger.debug("preparazione prompt Dedalo non disponibile: fallback R13", exc_info=True)
            return None
        fatto_invalidita = ""
        # 09/10 mattina, gara: nel secondo tentativo (errori dei test nella richiesta)
        # il brief giudicato preciso toglieva il HOW del Demiurgo, che dagli errori
        # ricava firma e interfaccia: 6 su 6 dei rosso-verde diventati rosso-rosso
        # passavano di li' (analisi di cursor). Con errori da interpretare, il passo 2.
        brief_preciso = (re.search(r"(?im)^BRIEF:\s*precise", analisi_demiurgo or "") is not None
                         and not _USCITA_DI_ERRORI.search(richiesta or ""))
        if letto.esito != "FATTO" and brief_preciso and not motivo:
            guardia_uscita.scatto("router.brief_preciso_prompt_minimo")
            # Brief preciso, primo Dedalo: niente regole del Demiurgo, la richiesta basta.
            letto = _PromptDedalo(
                esito="NON FATTO", prompt=(_PROMPT_DEDALO_BRIEF_PRECISO if client_tools.protected() else _prompt_dedalo_codice("")),
                strumenti=tuple(n for n in ("run_command",) if n in _strumenti_manifest("dedalo")),
            )
        elif letto.esito != "FATTO":
            lavoro = _unisci(analisi_demiurgo, f"WHAT FAILED BEFORE: {motivo}" if motivo else "", "\n")
            materiale = _materiale_demiurgo_prompt_dedalo(lavoro)
            for tentativo in range(2):
                if fatto_invalidita:
                    s_p, i_p = materiale.split("[lavoro]", 1)
                    materiale_t = s_p + f"[lavoro]FACT: {fatto_invalidita}.\n\n" + i_p
                else:
                    materiale_t = materiale
                try:
                    risposta = demiurgo(materiale_t, _MAX_TOKENS_DEMIURGO_PREPARA)
                except Exception:
                    logger.debug("preparazione prompt Dedalo non disponibile: fallback R13", exc_info=True)
                    return None
                guardia_uscita.registra_daimon("demiurgo", risposta)
                letto = _leggi_risposta_prompt_dedalo(risposta, "dedalo")
                letto = _PromptDedalo(esito="NON FATTO", prompt=letto.prompt, strumenti=letto.strumenti)
                fatto_invalidita = _prompt_dedalo_invalido(letto.prompt, richiesta)
                if fatto_invalidita:
                    guardia_uscita.scatto("router.prompt_dedalo_invalido", fatto_invalidita)
                if not fatto_invalidita:
                    break
        if letto.esito == "FATTO" and "execution verification: UNVERIFIED" in guardia_uscita.segnali_daimon("dedalo")[0]:
            guardia_uscita.scatto("router.fatto_respinto_verifica_non_eseguita")
            motivo = guardia_uscita.segnali_daimon("dedalo")[0]
            prompt_dedalo_corrente = f"WHAT FAILED BEFORE: {motivo}\n\n{prompt_precedente}"
            strumenti_dedalo_correnti = tuple(n for n in ("run_command",) if n in _strumenti_manifest("dedalo"))
            prompt_c = _unisci(prompt_c or _REGOLE_FASE_C, "[engine] DONE rejected: " + motivo, separatore)
            _ricorda_verdetto("NON FATTO", motivo)
            turno.pota("C", prompt_c)
            return True
        if letto.esito == "FATTO" and codice_non_verificato and prompt_precedente:
            guardia_uscita.scatto("router.fatto_respinto_codice_mai_eseguito")
            # 08/10 (l'admin): codice mai eseguito non si chiude FATTO. Lo decide il
            # registro, non il Demiurgo: si riparte con lo stesso prompt.
            codice_non_verificato = False
            _ricorda_verdetto("NON FATTO", "the code was never run")
            prompt_dedalo_corrente = prompt_precedente
            prompt_c = _unisci(
                prompt_c or _REGOLE_FASE_C,
                "[engine] DONE rejected: the code was never run.",
                separatore,
            )
            turno.pota("C", prompt_c)
            return True
        if letto.esito == "FATTO" and risultato_dedalo and "local checks unverified:" in risultato_dedalo.casefold():
            valori = _valori_local_checks_non_fondati(risultato_dedalo)
            gate = _gate_fatto_daimon(
                richiesta=richiesta,
                segnale=risultato_dedalo,
                valori=valori,
            )
            if not gate.get("fondato", True):
                guardia_uscita.scatto("router.fatto_respinto_gate_non_fondato")
                dettaglio = str(gate.get("dettaglio") or "")
                fatto = str(gate.get("fatto") or "")
                motivo_gate = _unisci(_VERIFICA_NON_FONDATA, fatto, "\n")
                _ricorda_verdetto("NON FATTO", motivo_gate)
                prompt_c = _unisci(
                    prompt_c or _REGOLE_FASE_C,
                    "[engine] DONE rejected: " + motivo_gate,
                    separatore,
                )
                turno.pota("C", prompt_c)
                if client_tools.protected() and gate.get("stop"):
                    return False
                prompt_dedalo_corrente = prompt_precedente or (
                    _prompt_dedalo_codice("") if _richiesta_codice_o_file(richiesta)
                    else _prompt_dedalo_ripiego()
                )
                base = prompt_dedalo_corrente
                prompt_dedalo_corrente = "WHAT FAILED BEFORE: " + motivo_gate
                if dettaglio:
                    prompt_dedalo_corrente += f"\nDecisione: {dettaglio}"
                prompt_dedalo_corrente += "\n\n" + base
                strumenti_dedalo_correnti = tuple(
                    n for n in ("run_command",)
                    if n in _strumenti_manifest("dedalo")
                )
                return True
        if letto.esito == "FATTO" and risultato_dedalo:
            # Esempi espliciti sempre; stub-API/errori T2 restano opzionali.
            from kairos.extensions.daimones.core.demiurgo.gate_fatto import (
                valuta_gate_fatto,
            )

            rifiuto_gate = valuta_gate_fatto(
                # I percorsi vengono dal registro, non dall'autodichiarazione
                # di Dedalo che precede il SEGNALE nel materiale della verifica.
                richiesta, segnale=guardia_uscita.segnali_daimon("dedalo")[0],
                controlla_api=getattr(config, "DEMIURGO_GATE_FATTO", False),
            )
            if rifiuto_gate:
                guardia_uscita.scatto("router.fatto_respinto_gate_fatto")
                base = prompt_precedente or (
                    _prompt_dedalo_codice("") if _richiesta_codice_o_file(richiesta)
                    else _prompt_dedalo_ripiego()
                )
                prompt_dedalo_corrente = f"WHAT FAILED BEFORE: {rifiuto_gate}\n\n{base}"
                _ricorda_verdetto("NON FATTO", rifiuto_gate)
                strumenti_dedalo_correnti = tuple(
                    n for n in ("run_command",)
                    if n in _strumenti_manifest("dedalo")
                )
                prompt_c = _unisci(
                    prompt_c or _REGOLE_FASE_C,
                    f"[engine] DONE rejected: {rifiuto_gate}",
                    separatore,
                )
                turno.pota("C", prompt_c)
                return True
        if letto.esito == "FATTO" and risultato_dedalo and correzione_in_prova:
            impara_dal_ciclo(*correzione_in_prova)
            correzione_in_prova = None
        if letto.esito == "FATTO":
            if not risultato_dedalo:
                risposta_demiurgo_prompt_fallback = risposta
                return None
            prompt_c = _unisci(
                prompt_c or _REGOLE_FASE_C,
                f"[demiurgo] {_verdict_for_material(risposta, letto.esito)}",
                separatore,
            )
            turno.pota("C", prompt_c)
            return False
        # An empty reply (e.g. reasoning spent the whole budget) is an invalid prompt,
        # not a dead end: it falls through to the fallback below.
        prompt_vuoto = not letto.prompt and not (risposta or "").strip()
        # After NOT DONE the verdict is already given: a reply with no readable prompt
        # (truncated, wrong format) is a missing prompt too. Before the first Dedalo a
        # free reply is the Demiurgo answering on its own (risposta_demiurgo_prompt_fallback).
        prompt_illeggibile = not letto.prompt and not prompt_vuoto and bool(risultato_dedalo)
        if not letto.prompt and not prompt_vuoto and not prompt_illeggibile:
            risposta_demiurgo_prompt_fallback = risposta
            return None
        if prompt_vuoto:
            guardia_uscita.scatto("router.prompt_vuoto_ripiego")
        if prompt_illeggibile:
            guardia_uscita.scatto("router.prompt_illeggibile_ripiego")
        senza_prompt = prompt_vuoto or prompt_illeggibile
        # 08/10 (l'admin): il prompt di Dedalo lo scrive il Demiurgo, anche per il codice.
        # Ripiego (prompt del Demiurgo non valido due volte): per il codice il
        # prompt di external-task, misurato; per il resto le voci base della biblioteca.
        ripiego = (
            _prompt_dedalo_codice("") if _richiesta_codice_o_file(richiesta)
            else _prompt_dedalo_ripiego()
        )
        prompt_scelto = ripiego if fatto_invalidita or senza_prompt else letto.prompt
        if motivo and not fatto_invalidita:
            correzione_in_prova = (motivo, prompt_scelto)
        prompt_dedalo_corrente = prompt_scelto
        strumenti_dedalo_correnti = (
            tuple(n for n in ("run_command",) if n in _strumenti_manifest("dedalo"))
            if senza_prompt else letto.strumenti
        )
        strumenti_testo = ", ".join(strumenti_dedalo_correnti) or "nessuno"
        prompt_c = _unisci(
            prompt_c or _REGOLE_FASE_C,
            (
                f"[demiurgo] prompt dato a dedalo "
                f"({len(prompt_dedalo_corrente)} caratteri), strumenti: {strumenti_testo}"
            ),
            separatore,
        )
        turno.pota("C", prompt_c)
        return True

    if not orientamento_fatto:
        # C puo' dire che il contesto davanti a lui non e' quello giusto. In
        # quel caso si rimonta B col discorso vero e si RIENTRA in C: non e'
        # una fase in piu', e' la stessa chiamata rifatta su un contesto
        # corretto. Tetto a MAX_RIBALTAMENTI perche' un modello confuso non
        # cicli.
        ribaltamenti = 0
        rimandi: list[str] = []
        gusci.RIMANDI.set(rimandi)
        ripescaggi = 0
        impasse_tentativi = 0
        appunti_tentativi = 0
        azione_annunciata_tentativi = 0
        incapacita_tentativi = 0
        discorso_tentativi = 0
        discorso_scelto = False
        correzione_impasse = ""
        recuperato_ripesca: str | None = None
        testo_b_prima_ripesca: str | None = None
        testo_b1_ripesca: str | None = None
        retry_ripesca_usato = False
        ripesca_vuoto_corretto = False
        correzione_ripesca_usata = False
        ripesca_obbligatoria = (
            turni_troncati > 0
            and recupera_discorso is not None
            and chat_session.richiama_passato(richiesta)
        )
        while True:
            # TOKEN_NOTTE §2: orientamento 311k = testa A + schema tools ogni
            # tentativo. Su «Fix the code in x.go» la risposta e' sempre
            # PASSO A dedalo: niente chiamata LLM (ne' A ne' tools).
            if (
                not ripesca_obbligatoria
                and ripescaggi == 0
                and not correzione_impasse
                and risposta_ripresa is None
                and "dedalo" in indice
                and _chiede_modifica_codice(richiesta)
            ):
                from kairos.extensions.observability import traccia_gusci

                guardia_uscita.scatto("router.orientamento_saltato_modifica_codice")
                risposta_orientamento = f"HANDOFF dedalo: {richiesta.strip()}"
                guscio_ripreso = False
                traccia_gusci.registra_scarto(
                    "orientamento saltato: modifica codice → dedalo",
                    "(nessuna chiamata)",
                    tenuto=risposta_orientamento[:200],
                )
                if (
                    filoni_noti is not None
                    and filone_ripiego
                    and assegna_filone
                ):
                    assegna_filone(filone_ripiego, True)
                break
            if ripesca_obbligatoria and ripescaggi == 0:
                guardia_uscita.scatto("router.ripesca_obbligatoria")
                risposta_orientamento = "RECALL:"
                istruzione_orientamento = _istruzione_orientamento(
                    "" if daimon_eredita_ab and coda_volatile is None else richiesta
                )
                guscio_ripreso = False
            else:
                try:
                    if coda_volatile is not None:
                        system_orientamento = system_fase()
                    else:
                        testa = turno.prompt()
                        if cappello_c is not None:
                            testa = with_system_tail(testa, cappello_c)
                        system_orientamento = with_system_tail(testa, sovracontesto)
                        if istruzione_filone is not None:
                            system_orientamento = with_system_tail(
                                system_orientamento,
                                istruzione_filone,
                            )
                    istruzione_orientamento = _istruzione_orientamento(
                        "" if daimon_eredita_ab and coda_volatile is None else richiesta,
                        risponde_d=coda_volatile is not None,
                    )
                    guscio_ripreso = risposta_ripresa is not None
                    istruzione_orientamento = con_risposta_ripresa(
                        istruzione_orientamento
                    )
                    if coda_volatile is not None:
                        # Niente voce di Kairos qui: l'orientamento non parla
                        # mai all'utente, alza la mano (RISPONDI:) e parla D.
                        istruzione_orientamento = _compito(
                            cappello_c or "",
                            istruzione_filone or "",
                            correzione_impasse,
                            istruzione_orientamento,
                        )
                    elif correzione_impasse:
                        istruzione_orientamento = (
                            istruzione_orientamento + "\n\n" + correzione_impasse
                        )
                    correzione_impasse = ""
                    risposta_orientamento = esegui_fase(
                        system_orientamento,
                        istruzione_orientamento,
                        "orientamento",
                    )
                except BaseException as causa:
                    if (
                        recuperato_ripesca is not None
                        and testo_b_prima_ripesca is not None
                        and not retry_ripesca_usato
                        and _sforamento_contesto(causa)
                    ):
                        retry_ripesca_usato = True
                        guardia_uscita.scatto("router.ripesca_retry_materiale_dimezzato")
                        recuperato_ripesca = recuperato_ripesca[
                            :len(recuperato_ripesca) // 2
                        ]
                        testo_b = with_system_tail(
                            testo_b_prima_ripesca,
                            f"[Recovered older exchanges]\n{recuperato_ripesca}",
                        )
                        turno.sostituisci_b(testo_b)
                        if testo_b1_ripesca is not None:
                            turno.sostituisci_b1(testo_b1_ripesca)
                        logger.warning(
                            "RIPESCA oltre contesto: un retry con materiale dimezzato"
                        )
                        continue
                    raise TurnoInterrotto(
                        causa,
                        StatoTurno(
                            "",
                            [],
                            [],
                            orientamento_fatto=False,
                            chiarimento_chiesto=chiarimento_chiesto,
                        ),
                    ) from causa

            if rimandi:
                break
            if _ripesca(risposta_orientamento):
                if ripescaggi >= 1:
                    # Materiale gia' recuperato: non chiudere su CHIEDI_DI_COSA
                    # per un RIPESCA ripetuto — correzione (obbligatoria e/o
                    # un retry), poi basta.
                    if ripesca_obbligatoria:
                        guardia_uscita.scatto("router.ripesca_ripetuto_correzione_obbligatoria")
                        ripesca_obbligatoria = False
                        correzione_impasse = _CORREZIONE_RIPESCA_GIA_FATTA
                        continue
                    if recuperato_ripesca and not correzione_ripesca_usata:
                        guardia_uscita.scatto("router.ripesca_ripetuto_correzione")
                        correzione_ripesca_usata = True
                        correzione_impasse = _CORREZIONE_RIPESCA_GIA_FATTA
                        continue
                    guardia_uscita.scatto("router.ripesca_ignorato")
                    logger.warning("RIPESCA ignorato (gia' usato in questo turno)")
                    break
                if turni_troncati <= 0 or recupera_discorso is None:
                    if not ripesca_vuoto_corretto:
                        guardia_uscita.scatto("router.ripesca_vuoto_correzione")
                        ripesca_vuoto_corretto = True
                        correzione_impasse = _CORREZIONE_RIPESCA_VUOTO
                        continue
                    break
                marcatore = "[Recovered older exchanges]\n"

                def monta_base_ripesca(
                    storia: str | None,
                ) -> tuple[str, str | None, str]:
                    """Monta B e system preservando profilo, memoria e richiesta."""
                    base_b = contesto if storia is not None else testo_b
                    base_b = with_system_tail(base_b, marcatore)
                    base_system = with_system_tail(guscio_a, base_b)
                    base_b1 = None
                    if storia is not None:
                        if coda_volatile is not None:
                            base_b1 = storia
                            base_system = with_system_tail(
                                with_system_tail(
                                    with_system_tail(base_system, base_b1), coda_volatile,
                                ),
                                richiesta,
                            )
                        else:
                            base_b = with_system_tail(base_b, storia)
                            base_b = with_system_tail(base_b, richiesta)
                            base_system = with_system_tail(guscio_a, base_b)
                    if coda_volatile is None:
                        base_system = with_system_tail(base_system, sovracontesto)
                    elif storia is None:
                        base_system = with_system_tail(base_system, coda_volatile)
                    if cappello_c is not None:
                        base_system = with_system_tail(base_system, cappello_c)
                    if istruzione_filone is not None:
                        base_system = with_system_tail(base_system, istruzione_filone)
                    return base_b, base_b1, base_system

                base_b, base_b1, base_system = monta_base_ripesca(None)

                def spazio_recuperato(system: str) -> int:
                    """Spazio del RIPESCA dopo tutte le parti non sacrificabili."""
                    correzione = with_system_tail(
                        system, _CORREZIONE_RIPESCA_GIA_FATTA,
                    )
                    return max(
                        0,
                        (tetto_token - riserva_token) * 3
                        - len(correzione)
                        - len(istruzione_orientamento)
                        - 1,  # newline fra marcatore e materiale recuperato
                    )

                budget_caratteri = spazio_recuperato(base_system)
                if storia_recente is not None:
                    base_b, base_b1, base_system = monta_base_ripesca("")
                    spazio_variabile = spazio_recuperato(base_system)
                    quota = min(1.0, max(0.0, config.ROUTER_RIPESCA_QUOTA))
                    budget_storia = int(spazio_variabile * (1.0 - quota))
                    storia_ridotta = _limita_storia(storia_recente, budget_storia) or ""
                    base_b, base_b1, base_system = monta_base_ripesca(storia_ridotta)
                    budget_caratteri = spazio_recuperato(base_system)
                grezzo_ripesca = recupera_discorso(
                    filone_corrente or "",
                    richiesta,
                    budget_caratteri // 3,
                ).strip()
                # budget 0 non azzera il grezzo già prodotto
                # dal tool (pavimento d'emergenza in _con_budget = 800 char).
                if budget_caratteri <= 0:
                    recuperato = grezzo_ripesca[:800] if grezzo_ripesca else ""
                else:
                    recuperato = grezzo_ripesca[:budget_caratteri]
                ripescaggi += 1
                if not recuperato:
                    guardia_uscita.scatto("router.ripesca_senza_materiale_chiede")
                    logger.info("RIPESCA non ha restituito materiale: si chiede")
                    return testo_localizzato("ripesca_non_riuscito", lang)
                testo_b_prima_ripesca = testo_b
                if storia_recente is not None:
                    testo_b_prima_ripesca = base_b.removesuffix(
                        f"\n\n{marcatore}"
                    )
                    testo_b1_ripesca = base_b1
                recuperato_ripesca = recuperato
                testo_b = f"{base_b}{recuperato}"
                turno.sostituisci_b(testo_b)
                if base_b1 is not None:
                    turno.sostituisci_b1(base_b1)
                continue

            domanda = _chiedo(risposta_orientamento) if cappello_c is not None else None
            if domanda is not None:
                if chiarimento_chiesto:
                    guardia_uscita.scatto("router.chiedo_ignorato_gia_usato")
                    logger.warning(
                        "CHIEDO ignorato (gia' usato in questo turno): %s",
                        domanda,
                    )
                else:
                    from kairos.core.kairos_agent import PausaGuscio

                    raise TurnoInterrotto(
                        PausaGuscio(
                            domanda,
                            system=system_orientamento,
                            istruzione=istruzione_orientamento,
                            nome="orientamento",
                        ),
                        StatoTurno(
                            "",
                            [],
                            [],
                            orientamento_fatto=False,
                            chiarimento_chiesto=True,
                        ),
                    )

            risposta_senza_discorso, discorso = _separa_discorso(
                risposta_orientamento
            )
            discorso = _allinea_discorso(richiesta, discorso, filoni_noti)
            risposta_orientamento = risposta_senza_discorso
            if discorso is not None:
                if assegna_filone is not None and not discorso_scelto:
                    assegna_filone(*discorso)
                discorso_scelto = True
                if not risposta_senza_discorso and discorso_tentativi < _MAX_IMPASSE:
                    guardia_uscita.scatto("router.discorso_senza_risposta_rifa")
                    discorso_tentativi += 1
                    correzione_impasse = _CORREZIONE_DISCORSO_SENZA_RISPOSTA
                    continue
            elif (
                not discorso_scelto
                and filoni_noti is not None
                and filone_ripiego
                and assegna_filone
            ):
                assegna_filone(filone_ripiego, True)

            di_cosa = _altro_discorso(risposta_orientamento)
            if di_cosa is None or rimonta_b is None:
                # grezzo ha 127, modello dice «non compaiono».
                if (
                    recuperato_ripesca
                    and not correzione_ripesca_usata
                    and _nega_cifre_del_ripesca(
                        risposta_orientamento, recuperato_ripesca,
                    )
                ):
                    correzione_ripesca_usata = True
                    guardia_uscita.scatto("router.ripesca_nega_dato_rifa")
                    correzione_impasse = _CORREZIONE_RIPESCA_NEGA_DATO
                    continue
                # A streamed commentary can be glued to an already valid HANDOFF.
                # Reuse its destination before retrying the orientation.
                _, existing_handoff = _separa_consegna(risposta_orientamento)
                if existing_handoff and _risolvi_daimon(existing_handoff[0], indice):
                    break
                if _azione_annunciata_non_fatta(risposta_orientamento):
                    from kairos.extensions.observability import traccia_gusci
                    traccia_gusci.registra_scarto(
                        "azione annunciata senza esecuzione", risposta_orientamento,
                    )
                    if azione_annunciata_tentativi < _MAX_IMPASSE:
                        guardia_uscita.scatto("router.azione_annunciata_rifa")
                        azione_annunciata_tentativi += 1
                        correzione_impasse = CORREZIONE_AZIONE_ANNUNCIATA
                        continue
                    # Labirinto 30/09: anche dopo la correzione il modello annuncia
                    # «ora genero il file Excel» e il turno finiva senza file. Il
                    # lavoro passa da se' a chi lo sa fare (tramite il demiurgo).
                    guardia_uscita.scatto("router.azione_annunciata_handoff_dedalo")
                    risposta_orientamento = f"HANDOFF dedalo: {richiesta.strip()}"
                if _e_appunti_orientamento(risposta_orientamento):
                    from kairos.extensions.observability import traccia_gusci
                    traccia_gusci.registra_scarto(
                        "appunti orientamento", risposta_orientamento,
                    )
                    if appunti_tentativi < _MAX_IMPASSE:
                        guardia_uscita.scatto("router.appunti_orientamento_rifa")
                        appunti_tentativi += 1
                        correzione_impasse = (
                            f"Your notes so far:\n"
                            f"{risposta_orientamento[-_APPUNTI_PER_D_MAX:]}\n\n"
                            f"{CORREZIONE_APPUNTI}"
                        )
                        continue
                    # D parla all'utente e non ha altro: gli appunti, col ragionamento
                    # gia' fatto, gli servono piu' delle scuse (che restano la risposta
                    # quando non c'e' un D a rielaborarli).
                    guardia_uscita.scatto("router.appunti_orientamento_esauriti")
                    appunti_esauriti = risposta_orientamento[-_APPUNTI_PER_D_MAX:]
                    from kairos.core.messaggi import __ as msg
                    risposta_orientamento = msg("router.appunti_ripetuti", lang)
                    break
                if _dichiara_incapacita(risposta_orientamento):
                    from kairos.extensions.observability import traccia_gusci
                    traccia_gusci.registra_scarto(
                        "incapacita", risposta_orientamento,
                    )
                    if incapacita_tentativi < _MAX_IMPASSE:
                        guardia_uscita.scatto("router.incapacita_rifa")
                        incapacita_tentativi += 1
                        correzione_impasse = CORREZIONE_INCAPACITA
                        continue
                # Gate impasse: se l'orientamento si e' incartato (output degenere,
                # ne' risposta ne' marcatore), rilancia lo STESSO modello con una
                # correzione invece di far uscire la spazzatura. Capato, e la
                # spazzatura resta solo nella traccia (registra_scarto), non nel
                # contesto che va avanti.
                if (
                    _e_impasse(risposta_orientamento)
                    or _e_ragionamento_esposto(risposta_orientamento)
                ) and impasse_tentativi < _MAX_IMPASSE:
                    guardia_uscita.scatto("router.impasse_orientamento_rifa")
                    impasse_tentativi += 1
                    from kairos.extensions.observability import traccia_gusci
                    traccia_gusci.registra_scarto("impasse", risposta_orientamento)
                    correzione_impasse = _CORREZIONE_IMPASSE
                    continue
                break
            if ribaltamenti >= MAX_RIBALTAMENTI:
                guardia_uscita.scatto("router.ribaltamento_ignorato")
                logger.warning(
                    "cambio contesto ignorato (gia' %d in questo turno): %s",
                    ribaltamenti, di_cosa,
                )
                break
            nuovo_contesto = rimonta_b(di_cosa)
            if not nuovo_contesto:
                logger.info("nessun discorso trovato per «%s»: si prosegue", di_cosa)
                break
            guardia_uscita.scatto("router.ribaltamento_contesto")
            ribaltamenti += 1
            logger.info("contesto sostituito: C chiedeva «%s»", di_cosa)
            # ⚠️ B si SOSTITUISCE, non si accoda: e' cio' che permette una
            # chat che non cresce. Il prefisso A resta caldo, B si raffredda —
            # ed e' il prezzo giusto: un contesto sbagliato costa piu' di un
            # prefill.
            testo_b = with_system_tail(nuovo_contesto, richiesta)
            turno.sostituisci_b(testo_b)

        orientamento_fatto = True
        # Solo i daimon che possono lavorare per chi scrive: la testa elenca
        # gli strumenti di tutti (R4), anche quelli di cliduco (admin).
        risposta_grezza = _forza_passo_al_padrone(
            richiesta, _forza_passo_dedalo(richiesta, risposta_orientamento),
            [chi for chi in rimandi if chi in daimon_disponibili],
            _chi_sa_fare(CAPACITA_DEL_CERCA),
        )
        _, consegna = _separa_consegna(risposta_grezza)
        risposta_orientamento = _senza_altro_discorso(risposta_grezza)
        if _ripesca(risposta_grezza):
            risposta_orientamento = _senza_marcatore_interno(
                risposta_orientamento
            )
        if guscio_ripreso:
            risposta_orientamento = _senza_marcatore_interno(
                risposta_orientamento
            )
        # L'admin 01/10: qualunque cosa abbia fatto chi legge la richiesta, il suo
        # risultato va in C come quello degli altri e poi parla D. Il [CERCA: …]
        # lo fa il daimon che sa navigare (dal manifest), non il gancio d'uscita.
        cerca = (CERCA_QUADRE.search(risposta_orientamento)
                 if consegna is None and coda_volatile is not None else None)
        chi_cerca = _chi_sa_fare(CAPACITA_DEL_CERCA) if cerca else None
        if cerca and chi_cerca in daimon_disponibili:
            # 17/10, GAIA 27 rigiocata: due dati da due articoli, due [CERCA: …]; passava solo il primo.
            consegna = (chi_cerca, "\n".join(
                f"[SEARCH: {c.group(1).strip()}]"
                for c in list(CERCA_QUADRE.finditer(risposta_orientamento))[:_CERCHE_PER_TURNO]))
        # Senza un daimon che navighi il [CERCA: …] resta al gancio d'uscita.
        if consegna is None and coda_volatile is not None and not cerca:
            appunti_orientamento = _appunti_per_d(
                appunti_esauriti or risposta_orientamento
            )
        elif consegna is None:
            logger.info("guscio D saltato: nessun daimon ha lavorato")
            if not risposta_orientamento.strip():
                guardia_uscita.scatto("router.orientamento_vuoto_ripiego")
            run_hooks("before_delivery", None, gusci.CTX_TURNO.get())
            return _assicura_identita_ricordata(richiesta, contesto, (
                risposta_orientamento.strip()
                or _estrai_riassunto(risposta_grezza)
                or CHIEDI_DI_COSA
            ))
        else:
            destinatario_grezzo, istruzione = consegna
            destinatario = _risolvi_daimon(destinatario_grezzo, indice)
            if destinatario is None:
                logger.warning(
                    "Daimon destinatario sconosciuto: %s",
                    destinatario_grezzo,
                )
                guardia_uscita.scatto("router.destinatario_sconosciuto_orientamento")
                prima_risposta = risposta_orientamento.strip()
            else:
                coda.append((destinatario, ("Kairos", istruzione)))

    # D3: the verdict a clean Dedalo signal superseded. Any verdict recorded later is a new tuple,
    # so it never matches and the honest delivery gate applies again.
    rifiuto_superato: tuple[str, str] | None = None

    def esegui_d(
        system: str,
        istruzione: str,
        riassunto: str | None,
        prima_di_c: bool = False,
    ) -> str:
        """Esegue D con le sue guardie, anche nel tentativo prima di C."""
        from kairos.extensions.observability import dedalo_esecuzioni

        dedalo_esecuzioni.salva_ripresa_router(prompt_c)
        run_hooks("before_delivery", None, gusci.CTX_TURNO.get())

        reason = dedalo_esecuzioni.verdetto_non_fatto()
        superato = rifiuto_superato is not None and rifiuto_superato is dedalo_esecuzioni.verdetto_corrente()
        if not prima_di_c and reason is not None and not superato:
            guardia_uscita.scatto("router.delivery_rejected", reason)
            stopped = tempo_dedalo.motivo_stop()
            # The judge's order to the worker stays in the stored verdict, not in the user's answer.
            reason = _senza_compito(reason)
            return ("OUTCOME: NOT DONE\nREASON: " + (reason or "The final check rejected the work.")
                    + "\nThe work could not be confirmed complete."
                    + ("\nSTOP: " + stopped if stopped else ""))

        lingua_d = _lingua_richiesta(richiesta) or "English"
        riga_lingua = f"The request is in {lingua_d}: write your whole answer in {lingua_d}."
        # Ultima riga e una volta sola: il passaggio a uno specialista e la voce accodano testo dopo quella di
        # `_istruzione_finale`. rpartition: la riga del motore viene dopo la richiesta citata.
        prima, trovata, dopo = istruzione.rpartition("\n" + riga_lingua)
        istruzione = with_system_tail(prima + dopo if trovata else istruzione, riga_lingua)
        if guardia_uscita.stato_estensioni().get("progetti_inizio_turno"):
            guardia_uscita.scatto("router.archivia_prove_inizio_d")
            from kairos.extensions.daimones.core.dedalo.dedalo import archivia_prove_del_turno

            archivia_prove_del_turno(richiesta)
        fatti_progetti = dedalo_esecuzioni.fatti_progetti()
        if fatti_progetti:
            guardia_uscita.scatto("router.d_fatti_progetti_motore")
            import json

            system = with_system_tail(system, "[Project changes verified by the engine]\n"
                                      + json.dumps(fatti_progetti, ensure_ascii=False, indent=2))
            istruzione = with_system_tail(
                istruzione,
                "Only claim saved changes for solution files listed in the engine project facts. "
                "These facts override worker summaries. Test/check files are not a saved solution. "
                "If there are no solution changes, say so clearly, explain what was found and what remains. "
                "An unavailable comparison does not confirm a saved fix.",
            )
        from kairos.core import llm

        # Anche i chiamanti senza CTX_TURNO devono fermare le guardie dopo
        # una catena esaurita; il segnale vale per questa esecuzione di D.
        llm.reset_no_model_signal()
        segno_d = gusci.D_PRIMA_DI_C.set(prima_di_c)
        try:
            risposta_finale = _CHIAMATA_GREZZA.sub("", esegui_fase(system, istruzione, "D")).strip()
            ctx_turno = gusci.CTX_TURNO.get()
            if (ctx_turno is not None and ctx_turno.extra.get("catena_esaurita")) or llm.no_model_available():
                return risposta_finale
            # Solo prima di C il rimando vale come passaggio al daimon: nella D
            # finale il run fermato lascia mezza frase, e le guardie sotto
            # ripiegano sul riassunto (review 02/10).
            if prima_di_c and gusci.RIMANDI.get():
                guardia_uscita.scatto("router.d_rimanda_a_daimon")
                return _assicura_identita_ricordata(
                    richiesta, contesto, risposta_finale
                )
            if not _testo_utente_d(risposta_finale):
                guardia_uscita.scatto("router.d_senza_testo_rifa")
                risposta_finale = _CHIAMATA_GREZZA.sub("", esegui_fase(
                    system,
                    with_system_tail(istruzione, _CORREZIONE_D_SENZA_TESTO),
                    "D",
                )).strip()
                if not _testo_utente_d(risposta_finale):
                    guardia_uscita.scatto("router.d_senza_testo_ripiego_riassunto")
                    risposta_finale = _ripiego_riassunto(riassunto)
            # 25/11, banco external-task wordy e conversione: richiesta in inglese, riga della lingua presente, ma il
            # profilo dell'utente nel compito di D diceva «Rispondi in italiano» e D ha risposto in italiano.
            # La lingua la verifica il codice: una volta si rifa' D col fatto, che resta per le guardie dopo.
            correzione_lingua = _correzione_lingua(richiesta, risposta_finale)
            if correzione_lingua:
                guardia_uscita.scatto("router.d_lingua_sbagliata_rifa")
                istruzione = with_system_tail(istruzione, correzione_lingua)
                rifatta = _CHIAMATA_GREZZA.sub("", esegui_fase(system, istruzione, "D")).strip()
                if _testo_utente_d(rifatta) and not _correzione_lingua(richiesta, rifatta):
                    risposta_finale = rifatta
            # The orientation can write the whole deliverable (JSON lines, a table, code): D receives it
            # as notes and may summarise it away. The code counts the lines; D redoes once, then the
            # missing lines are appended verbatim.
            perse, tenute = _dropped_deliverable(appunti_orientamento, risposta_finale)
            if perse:
                guardia_uscita.scatto("router.d_consegna_strutturata_persa")
                rifatta = _CHIAMATA_GREZZA.sub("", esegui_fase(system, with_system_tail(
                    istruzione,
                    f"[DELIVERABLE DROPPED: the notes contain {tenute + len(perse)} structured lines; "
                    f"your answer kept {tenute}. Deliver them in full, unchanged.]",
                ), "D")).strip()
                if _testo_utente_d(rifatta):
                    risposta_finale = rifatta
                perse, _ = _dropped_deliverable(appunti_orientamento, risposta_finale)
                if perse:
                    guardia_uscita.scatto("router.d_consegna_strutturata_accodata")
                    risposta_finale = (risposta_finale.rstrip() + "\n\n"
                                       + _missing_deliverable(appunti_orientamento, risposta_finale))
            inventate = guardia_uscita.non_verificate(risposta_finale)
            if inventate:
                guardia_uscita.scatto("router.d_inventate_rifa")
                risposta_finale = esegui_fase(
                    system,
                    with_system_tail(istruzione, guardia_uscita.richiamo(inventate)),
                    "D",
                )
                inventate = guardia_uscita.non_verificate(risposta_finale)
                if inventate:
                    guardia_uscita.scatto("router.d_inventate_ripulite")
                    risposta_finale = guardia_uscita.ripulisci(
                        risposta_finale, inventate
                    )
            # Le guardie possono riscrivere D: verifica la lingua prima della consegna onesta.
            # L'avviso del motore puo' altrimenti mascherare la lingua errata di D nel conteggio.
            if _correzione_lingua(richiesta, risposta_finale):
                guardia_uscita.scatto("router.d_lingua_sbagliata_traduce")
                risposta_finale = _traduci_risposta(risposta_finale, lingua_d)
            risposta_finale = dedalo_esecuzioni.consegna_onesta(
                risposta_finale, fatti_progetti,
                lingua="it" if lingua_d == "Italian" else "en",
            )
            return _assicura_identita_ricordata(
                richiesta, contesto, risposta_finale
            )
        except BaseException as causa:
            raise TurnoInterrotto(
                causa,
                StatoTurno(
                    prompt_c or "",
                    list(eseguiti),
                    list(coda),
                    orientamento_fatto,
                    chiarimento_chiesto,
                ),
            ) from causa
        finally:
            gusci.D_PRIMA_DI_C.reset(segno_d)

    # Se C non ha chiamato nessuno, D puo' scoprire il daimon necessario
    # provando un suo strumento. Il proprietario lo conosce gia' il wrapper
    # (R8): si riapre il normale ciclo C una volta, con la richiesta letterale.
    if not coda and not eseguiti:
        materiale_d = sovracontesto
        if prima_risposta:
            materiale_d = with_system_tail(
                materiale_d, f"[first answer] {prima_risposta}"
            )
        if appunti_orientamento:
            materiale_d = with_system_tail(
                materiale_d,
                f"[notes from whoever read the request] {appunti_orientamento}",
            )
        # With no daimon to call, nobody can have worked: there are no facts to report.
        if daimon_disponibili:
            materiale_d = with_system_tail(materiale_d, guardia_uscita.blocco())
        voce_d = (cappello_d if cappello_d is not None
                  else with_system_tail(prompt_empatico, _REGOLE_VOCE))
        if coda_volatile is not None:
            # D0 resta materiale: se D rimanda a C, la chiamata del daimon
            # cresce da questo stesso prefisso invece di riscriverlo (R5).
            turno.accoda("D0", materiale_d)
            system_d = system_fase(
                variabili=(_c_per_d(prompt_c or "", separatore=separatore), ora_d or ""),
            )
            istruzione_d = _compito(voce_d, carattere_d or "", istruzione_finale)
        else:
            coda_d = (
                with_system_tail(
                    with_system_tail(materiale_d, voce_d), carattere_d
                )
                if carattere_d is not None
                else with_system_tail(voce_d, materiale_d)
            )
            system_d = _unisci(turno.prompt(), coda_d, separatore)
            istruzione_d = istruzione_finale
        rimandi_d: list[str] = []
        gusci.RIMANDI.set(rimandi_d)
        _avvisa_se_oltre_tetto(turno, tetto_token)
        risposta_d = esegui_d(system_d, istruzione_d, None, prima_di_c=True)
        proprietario = next(
            (chi for chi in rimandi_d if chi in daimon_disponibili), None
        )
        if proprietario is None and salta_orientamento:
            # Senza orientamento il passaggio a uno specialista lo scrive D.
            # ponytail: un destinatario sconosciuto lascia la riga a D com'e'.
            _, consegna_d = _separa_consegna(risposta_d)
            destinatario_d = (
                _risolvi_daimon(consegna_d[0], indice) if consegna_d else None
            )
            if consegna_d and destinatario_d in daimon_disponibili:
                guardia_uscita.scatto("router.d_consegna_a_specialista")
                coda.append((destinatario_d, ("Kairos", consegna_d[1])))
        elif proprietario is not None:
            guardia_uscita.scatto("router.d_scopre_proprietario", proprietario)
            coda.append((proprietario, ("Kairos", richiesta)))
        if not coda:
            return risposta_d

    # ⭐ IL CICLO si accende da se', quando un
    # daimon si accorge che il lavoro e' grosso e lascia un PIANO come proprio
    # risultato. Non e' un interruttore: e' un dato che si legge dal materiale.
    #
    # Senza piano ogni daimon resta eseguibile una volta sola, ma il Ciclope
    # sorveglia anche quella catena: il progresso, non un contatore cieco, la
    # ferma se divaga.
    #
    # Col piano cambiano tre cose, e sono le tre che il disegno chiede:
    #   1. un daimon PUO' ripetersi — il piano del sudoku chiama il navigatore
    #      due volte e il dedalo due volte;
    #   2. il tetto cieco non tronca piu': a fermare il lavoro e' il Ciclope,
    #      che GUARDA invece di contare (`ROUTER_MAX_DAIMON` §4);
    #   3. le istruzioni del ciclo vanno IN FONDO, dopo il materiale.
    piano = ciclo.leggi_piano(prompt_c or "") if giudica_ciclo or not client_tools.protected() else ""
    giri_a_vuoto = 0
    cambi_strada = 0
    visti_dal_ciclope = 0
    passo_fallito = False
    rifatti_a_parole: dict[str, int] = {}
    annuncio_in_ripresa: set[str] = set()
    da_rifare: set[str] = set()
    riconsegnati: set[str] = set()

    bridge = client_tools.active()
    saved_review = bridge.completion_state.get('delivery_review_cache') if bridge is not None else None
    client_review_cache = saved_review[0] if saved_review else None
    judge_calls = 0
    client_review_request = saved_review[1] if saved_review else None
    client_review_diff = saved_review[2] if saved_review else None

    def verifica_con_demiurgo(
        system: str, segnale: str, *, completamento: bool = False, review_reason: str = "",
    ) -> tuple[str, _VerdettoDedalo]:
        """Un solo protocollo di verifica, anche per la pausa di completamento libera."""
        nonlocal client_review_cache, client_review_request, client_review_diff
        nonlocal judge_calls
        judge_calls += 1
        bridge = client_tools.active()
        client_steps = (bridge.completed_calls - bridge.completion_state.get('completion_probe_calls', 0)
                        if bridge is not None else None)
        if bridge is not None:
            from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice

            # One client command measures what every check below reads.
            demiurgo_giudice.measure_locations(guardia_uscita.stato_estensioni().get('completion_history', []))
        reproduction_gap = reproduction_fact = ''
        from kairos.core.verifica_completamento import richiamo_riproduzione, stato_riproduzione

        if ((client_tools.active() is not None or not client_tools.protected())
                and review_reason not in _JUDGE_DECIDES):
            # Missing evidence goes to the judge too; it can still invalidate a proposed DONE.
            reproduction_gap = richiamo_riproduzione(stato_riproduzione())
            # Once a red check ran again the overturn is given once: the judge still reads the gap while
            # it holds, so unchanged evidence makes an identical request and reuses the verdict.
            reproduction_fact = reproduction_gap or richiamo_riproduzione(stato_riproduzione(), once=False)
        short_judge = client_tools.active() is not None
        reading = False  # only the short judge can ask what the request delivers
        if short_judge:
            from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge
            from kairos.extensions.observability import traccia_gusci
            from kairos.core.verifica_completamento import delivery_diff

            turn_facts = guardia_uscita.stato_estensioni()
            diff, no_repository = delivery_diff()
            turn_facts['delivery_diff'] = diff
            # The first review after the order closes its single round even without new evidence.
            input_review = bridge.completion_state.get('untested_input_status') == 'pending'
            if input_review:
                pending_input = _untested_input(worker_round_affordable())
            # Refusals and submit summaries change the prompt without changing the work.
            if (client_review_cache is not None and client_steps == client_review_cache[0]
                    and diff == client_review_diff and not input_review):
                guardia_uscita.scatto('router.judge_reused_without_client_step')
                return client_review_cache[1], client_review_cache[2]
            client_review_diff = diff
            history = turn_facts.get('completion_history', [])
            _completion_facts()  # Refresh the existing test-diff observations, without copying output.
            facts = judge.recorded_facts(history, diff, turn_facts.get('completion_test_diff', ''))
            if turn_facts.get('engine_test_facts'):
                facts += '\n' + turn_facts['engine_test_facts']
            if status := bridge.completion_state.get('untested_input_status'):
                facts += '\nAdditional input round: ' + status + '.'
            judge_diff, measured = judge.judge_evidence(richiesta, diff, no_repository, history,
                                                        bool(reproduction_fact))
            if measured:
                facts += '\n' + measured
            reading = judge.nothing_written(history, diff)
            if reading:
                facts += '\n' + judge.results_after_last_write(history)
            if reproduction_fact:
                facts += ('\nReproduction evidence gap' + (' (applies when a change is requested)' if reading else '')
                          + ': ' + reproduction_fact)
            judge.save_log(prompt_c or '', history)
            claims = re.findall(r'(?ms)^\[dedalo\] ?(.*?)(?=\n\[(?:engine|demiurgo|dedalo)\]|\n<<<GUSCIO>>>|\Z)', prompt_c or '')
            shells = judge.request_shells(richiesta, judge_diff, facts, claims[-1] if claims else '')
            # The independent bare judge uses S0 evidence and puts its whole task last (R6).
            system, prompt = judge.request_call(shells, reading=reading)
            if client_review_cache is not None and client_review_request == (system, prompt):
                guardia_uscita.scatto('router.judge_reused_identical_evidence')
                client_review_cache = (client_steps, *client_review_cache[1:])
                bridge.completion_state['delivery_review_cache'] = (
                    client_review_cache, client_review_request, client_review_diff)
                return client_review_cache[1], client_review_cache[2]
            client_review_request = (system, prompt)
            parti = ()
            response: dict = {}
            def call_judge(task: str, decision_base: str = '') -> str:
                response.clear()
                token = judge.RESPONSE.set(response)
                previous = prosecuzioni.pop('C:demiurgo', None)
                try:
                    return esegui_fase(system, task, 'C:demiurgo', sola_verifica=True,
                                       testa_nuda=True, max_tokens=judge.MAX_TOKENS, material_shells=shells,
                                       decision_format=_RICHIAMO_FORMATO_VERDETTO, decision_base=decision_base)
                finally:
                    prosecuzioni.pop('C:demiurgo', None)
                    if previous is not None:
                        prosecuzioni['C:demiurgo'] = previous
                    judge.RESPONSE.reset(token)
            grezzo = call_judge(prompt)
            p_done, decision = judge.decision(response, grezzo)
        else:
            prompt = daimon_disponibili["demiurgo"]
            segnale += _requirement_review(richiesta) + _completion_facts()
            if reproduction_fact:
                segnale += '\nReproduction evidence gap: ' + reproduction_fact
            parti = (segnale, _ISTRUZIONE_VERIFICA_DEDALO) if completamento else (
                _ISTRUZIONE_VERIFICA_DEDALO, segnale,
            )
            grezzo = esegui_fase(
                system, _compito(prompt, *parti),
                "C:demiurgo", sola_verifica=completamento,
                decision_format=_RICHIAMO_FORMATO_VERDETTO,
            )
        verdetto = _leggi_verdetto_dedalo(grezzo)
        if short_judge and p_done is not None:
            verdict = 'FATTO' if decision == 'DONE' else 'NON FATTO'
            verdetto = _VerdettoDedalo(verdict, verdetto.segnale, verdetto.ipotesi,
                                      verdetto.compito or ('' if verdict == 'FATTO' else _COMPITO_ASSENTE))
        overturned = False
        if verdetto.esito not in _ESITI_VERDETTO and client_tools.active() is not None:
            gap = _MOTIVO_VERDETTO_MANCANTE
            if verdetto.compito:
                guardia_uscita.scatto("router.verdetto_illeggibile_compito_tenuto")
            verdetto = _VerdettoDedalo('NON FATTO', verdetto.segnale, gap, verdetto.compito or _COMPITO_ASSENTE)
        elif verdetto.esito == 'FATTO' and reading and judge.answers_request(grezzo):
            guardia_uscita.scatto('router.consegna_di_sola_lettura')
            stato_riproduzione()['answer_delivery'] = len(history)
        elif verdetto.esito == 'FATTO' and (gap := reproduction_gap or _completion_gap(
                richiesta, grezzo, judge_decides=review_reason in _JUDGE_DECIDES, room=worker_round_affordable())):
            if _solo_citazioni_mancanti(richiesta, grezzo, gap):
                # The citations are the judge's own answer: it fixes them before the worker
                # is reopened, without spending client steps (five DONE replies without them).
                guardia_uscita.scatto("router.citazioni_chieste_al_giudice")
                if short_judge:
                    # The short judge's evidence has no result or diff-line numbers: the recall
                    # shows the numbered items it must cite, after its unchanged request.
                    ripetuto = call_judge(_compito(prompt, _requirement_review(richiesta),
                                                   _RICHIAMO_CITAZIONI.format(gap=gap)), decision_base=grezzo)
                    p_done, decision = judge.decision(response, ripetuto)
                else:
                    ripetuto = esegui_fase(
                        system, _compito(prompt, *parti, _RICHIAMO_CITAZIONI.format(gap=gap)),
                        "C:demiurgo", sola_verifica=completamento,
                        decision_base=grezzo,
                    )
                ripetuto = _merge_citation_recall(grezzo, ripetuto)
                secondo = _leggi_verdetto_dedalo(ripetuto)
                if short_judge and p_done is not None:
                    secondo = _VerdettoDedalo('FATTO' if decision == 'DONE' else 'NON FATTO',
                                              secondo.segnale, secondo.ipotesi,
                                              secondo.compito or ('' if decision == 'DONE' else _COMPITO_ASSENTE))
                if secondo.esito in _ESITI_VERDETTO:
                    grezzo, verdetto = ripetuto, secondo
                    gap = _completion_gap(
                        richiesta, grezzo, judge_decides=review_reason in _JUDGE_DECIDES,
                        room=worker_round_affordable(),
                    ) if secondo.esito == 'FATTO' else ''
            if gap:
                from kairos.core.verifica_completamento import worker_gap

                # The overturned DONE is stated in the trace and in the record, never left standing.
                guardia_uscita.scatto("router.fatto_del_giudice_rifiutato", gap[:300])
                # The worker must receive the effective verdict and its executable correction,
                # not a standing DONE with an appendix that contradicts it.
                gap = worker_gap(gap)
                grezzo = ('OUTCOME: NOT DONE\nSIGNAL: The proposed completion was refused.\n'
                          f'HYPOTHESIS: {gap}\nDEDALO_TASK: {gap}')
                verdetto = _VerdettoDedalo('NON FATTO', verdetto.segnale, gap, gap)
                overturned = True
        input_deferred = False
        if verdetto.esito == 'FATTO' and short_judge:
            kind, order = pending_input if input_review else _untested_input(worker_round_affordable())
            if kind == 'new':
                # The judge names the input; the code later checks that a command ran after the order.
                order = _order_untested_input(order, _leggi_verdetto_dedalo(
                    call_judge(_compito(prompt, _UNTESTED_INPUT_RECALL.format(rows=order)))))
            if kind:
                input_deferred = True
                guardia_uscita.scatto("router.untested_input_" + kind, order[:300])
                grezzo = ('OUTCOME: NOT DONE\nSIGNAL: The proposed completion was refused.\n'
                          f'HYPOTHESIS: {order}\nDEDALO_TASK: {order}')
                verdetto = _VerdettoDedalo('NON FATTO', verdetto.segnale, order, order)
                overturned = True
        if short_judge and not input_deferred:
            # A judge correction uses the ordinary budget even while a rerun was pending.
            bridge.completion_state.pop('untested_input_budget', None)
        if verdetto.esito == 'NON FATTO' and not overturned and (order := _request_command_gap(
                richiesta, guardia_uscita.stato_estensioni().get('completion_history', []),
                worker_round_affordable(), not_done=True)):
            # The correction is the worker's task (C): the command is tried in this round, not after it.
            guardia_uscita.scatto("router.request_command_order_with_not_done")
            verdetto = dataclasses.replace(verdetto, compito=f'{verdetto.compito or verdetto.ipotesi}\n\n{order}')
        if short_judge:
            traccia_gusci.judge_decision(p_done=p_done, decision=decision,
                threshold=config.JUDGE_DONE_MIN_P, text_verdict=_leggi_verdetto_dedalo(grezzo).esito,
                final=verdetto.esito)
        if client_steps is not None:
            client_review_cache = (client_steps, grezzo, verdetto)
            bridge.completion_state['delivery_review_cache'] = (
                client_review_cache, client_review_request, client_review_diff)
        return grezzo, verdetto

    revisioni_completamento = 0
    prove_completamento_viste: set[str] = set()
    da_riaprire: dict[str, str] = {}
    riaperto_senza_scritture = False
    riaperto_non_eseguito = False
    consegna_finale = False
    dopo_demiurgo: tuple[str, list[str]] | None = None
    cicli_dedalo = 0
    idle_client_rounds = 0
    previous_client_calls: int | None = None
    # The OpenAI channel reopens the router on a held delivery: the restart cap counts the whole client turn.
    turn_bridge = client_tools.active()
    turn_restarts = turn_bridge.completion_state if turn_bridge is not None else {}
    # A reopened router starts after the delivery was judged, so its first worker round is a restart too.
    judge_calls_at_last_round = -1 if 'dedalo_restarts' in turn_restarts else 0
    new_approach = NewApproach()
    segnali_dedalo_visti: set[str] = set()
    segnale_fine_ciclo_dedalo = ""
    prova_test_esistenti_data = False
    dubbi_rimandati = False

    def ferma_per_tempo() -> bool:
        """Il limite del chiamante non puo' essere prorogato dal Ciclope."""
        nonlocal prompt_c
        motivo = tempo_dedalo.motivo_stop()
        if not motivo:
            return False
        guardia_uscita.scatto("router.dedalo_stop_tempo_turno", motivo)
        guardia_uscita.registra_fermata("dedalo")
        prompt_c = _unisci(
            prompt_c or "", f"[demiurgo] stop: {motivo}.\nSUMMARY: {motivo}.", separatore,
        )
        turno.pota("C", prompt_c)
        coda.clear()
        return True

    def worker_round_affordable() -> bool:
        """The budget left (time, worker rounds, daimon cap) pays for one more worker round."""
        return (
            not tempo_dedalo.motivo_stop()
            and (bool(tempo_dedalo.secondi) or cicli_dedalo < _tetto_cicli_dedalo(richiesta))
            and (max_daimon is None or len(eseguiti) < max_daimon)
        )

    def rejected_check_has_budget() -> bool:
        """Only a later accepted check can close a rejection before the work budget ends."""
        from kairos.extensions.observability import dedalo_esecuzioni

        return dedalo_esecuzioni.verdetto_non_fatto() is not None and worker_round_affordable()

    while coda and (max_daimon is None or len(eseguiti) < max_daimon):
        nome_grezzo, provenienza = coda.popleft()
        ritorno_finale = bool(
            provenienza is not None and provenienza[0] == _RITORNO_FINALE
        )
        nome = _risolvi_daimon(nome_grezzo, indice)
        if nome is None:
            guardia_uscita.scatto("router.daimon_sconosciuto_scartato")
            logger.warning("Daimon destinatario sconosciuto: %s", nome_grezzo)
            continue
        if (not client_tools.protected() or nome.casefold() == "dedalo") and ferma_per_tempo():
            break
        bridge = client_tools.active()
        # Only worker rounds can spend client steps: planner/verifier rounds are not idle work.
        if bridge is not None and nome.casefold() == "dedalo":
            work_calls = bridge.completed_calls - bridge.completion_state.get("completion_probe_calls", 0)
            if previous_client_calls is not None:
                idle_client_rounds = (idle_client_rounds + 1
                                      if work_calls == previous_client_calls else 0)
            previous_client_calls = work_calls
            if idle_client_rounds >= _historical_dedalo_round_cap(richiesta):
                reason = "Consecutive rounds without client tool steps exhausted the corrective budget."
                _ricorda_verdetto("NON FATTO", reason)
                prompt_c = _unisci(prompt_c, f"[engine] {reason} Work incomplete/unverified.", separatore)
                turno.pota("C", prompt_c)
                coda.clear()
                break
        if nome.casefold() == "dedalo" and not client_tools.protected():
            # A restart is a new round after a judgment; redoes inside one round do not count.
            dedalo_restarts = turn_restarts.setdefault('dedalo_restarts', 0)
            if judge_calls != judge_calls_at_last_round:
                dedalo_restarts = turn_restarts['dedalo_restarts'] = dedalo_restarts + 1
                judge_calls_at_last_round = judge_calls
            # Only with neither a client step budget nor a deadline: both already end the loop.
            if (dedalo_restarts > config.DEDALO_RESTART_CAP and not tempo_dedalo.secondi
                    and (bridge is None or bridge.remaining_steps is None)):
                guardia_uscita.scatto("router.dedalo_restart_cap")
                if bridge is not None:
                    bridge.completion_state['restart_cap_spent'] = True
                # The delivery adds "could not be confirmed complete" itself: the reason only names the cap.
                reason = f"{config.DEDALO_RESTART_CAP} corrective restarts without an accepted check."
                _ricorda_verdetto("NON FATTO", reason)
                note = f"[engine] {reason} Work incomplete/unverified."
                # A router reopened on a held delivery can reach the cap before its first result in C.
                if prompt_c is None:
                    prompt_c = note
                    turno.accoda("C", prompt_c, potabile=True)
                else:
                    prompt_c = _unisci(prompt_c, note, separatore)
                    turno.pota("C", prompt_c)
                coda.clear()
                break
        inizio_ciclo_dedalo = time.monotonic()
        if provenienza is not None and not ritorno_finale and not piano:
            from kairos.core import daimon, registries

            mittente, istruzione = provenienza
            try:
                spec = registries.get_daimon(nome)
            except KeyError:
                spec = None
            nome_instradato, istruzione = (
                daimon.instrada_tramite(
                    spec,
                    chiamante=_risolvi_daimon(mittente, indice) or mittente,
                    consegna=istruzione,
                )
                if spec is not None else (nome, istruzione)
            )
            # Black box 02/10, two external tasks: the orientation's paraphrase
            # invented signature and return type («YYYY-MM-DD string», `target`
            # fields), the relay copied it and Dedalo carried it out. The relay
            # already has the literal request (R8): without paraphrase it passes
            # it whole, 6 replays out of 6.
            if mittente == "Kairos" and nome_instradato != nome:
                guardia_uscita.scatto("router.tramite_instrada_richiesta", nome_instradato)
                istruzione = f"{daimon.RICHIESTA_ARRIVATA_PER}{nome}"
            nome_risolto = _risolvi_daimon(nome_instradato, indice)
            if nome_risolto is None:
                guardia_uscita.scatto("router.tramite_sconosciuto_scartato")
                logger.warning("Daimon tramite sconosciuto: %s", nome_instradato)
                continue
            nome = nome_risolto
            provenienza = (mittente, istruzione)
        ripetuto = nome in nomi_eseguiti
        rifacimento = nome in da_rifare
        da_rifare.discard(nome)
        avviso_riapertura = da_riaprire.pop(nome, "")
        if (
            ripetuto and not piano and not rifacimento and provenienza is not None
            and nome not in riconsegnati and _scrittore_a_mani_vuote(nome)
        ):
            riconsegnati.add(nome)
            guardia_uscita.scatto("router.scrittore_a_mani_vuote_riconsegna", nome)
            ripetuto = False
        if client_tools.protected() and ripetuto and not piano and not rifacimento:
            guardia_uscita.scatto("router.consegna_ignorata_gia_eseguito", nome)
            logger.warning("Consegna ignorata: daimon %s già eseguito", nome)
            continue

        if (
            not dedalo_fresco_prima_eseguito
            and nome.casefold() == "demiurgo"
            and coda_volatile is not None
            and "dedalo" in daimon_disponibili
            and (client_tools.protected() and getattr(config, "DEDALO_FRESCO_PRIMA", False))
            and _uscita_di_errori(richiesta)
        ):
            dedalo_fresco_prima_eseguito = True
            import importlib

            dedalo_mod = importlib.import_module(
                "kairos.extensions.daimones.core.dedalo.dedalo"
            )
            # La correzione puo' nominare solo il file: il progetto e i suoi
            # contratti restano nella richiesta precedente, come nel materiale.
            originale = _file_nominati_per_dedalo(_con_richiesta_precedente(
                richiesta, ingresso.riduci(richiesta_precedente or ""),
            ))
            fresco: dict[str, str] = {"risposta": ""}
            scrittura: dict[str, str] = {"esito": ""}
            blocchi: list[tuple[str, str]] = []
            teste_prima: dict[str, str] = {}

            def chiama_fresco() -> str:
                materiale = _unisci(
                    _unisci(richiesta_per_dedalo(), originale, "\n\n"),
                    "return each file in full",
                    "\n\n",
                )
                if _stesura_richiede_lettura(richiesta, materiale):
                    return ""
                fresco["risposta"] = esegui_fase(
                    # Lo scrittore qui riceve file in testo, non esegui_task:
                    # usa lo stesso contratto delle altre stesure senza tool.
                    # La stesura restituisce file: senza strumenti non puo'
                    # eseguire la prova. Restano le verifiche del motore dopo la scrittura.
                    _prompt_dedalo_con_contratto(_prompt_dedalo_codice("", prova=False)),
                    materiale,
                    # Anche la stesura senza strumenti passa dal ponte del daimon:
                    # una fase parlante espone la testa comune e perde i file
                    # restituiti come chiamate a strumenti non eseguibili.
                    "C:dedalo",
                    strumenti=(),
                    testa_nuda=True,
                    max_tokens=_MAX_TOKENS_DEDALO_FRESCO,
                )
                return fresco["risposta"]

            def scrivi_fresco(risposta: str) -> object:
                nonlocal blocchi
                blocchi = dedalo_mod._file_in_testo(
                    risposta, richiesta=richiesta, file_forniti=originale,
                )
                for nome_progetto in progetti_freschi():
                    teste_prima[nome_progetto] = dedalo_mod.testa_progetto(nome_progetto)
                scrittura["esito"] = dedalo_mod.scrivi_file_in_testo(
                    risposta, richiesta=richiesta, file_forniti=originale,
                )
                return scrittura["esito"]

            def strumenti_fresco():
                return dedalo_mod._tools(dedalo_mod.UserContext(user_id="dedalo"))

            def esegui_strumento(nome_strumento: str):
                return next(
                    strumento for strumento in strumenti_fresco()
                    if strumento.__name__ == nome_strumento
                )

            def progetti_freschi() -> set[str]:
                return {
                    progetto[0]
                    for percorso, _contenuto in blocchi
                    if (progetto := dedalo_mod._progetto_per_file(percorso) or dedalo_mod._nel_progetto(
                        dedalo_mod._progetto_della_richiesta(richiesta), percorso)) is not None
                }

            def verifica_fresco() -> bool:
                from kairos.extensions.observability import dedalo_esecuzioni, traccia_gusci

                identita = traccia_gusci.identita_turno()
                progetti = [str(dedalo_mod._safe_path(n)) for n in progetti_freschi()]
                verificata = dedalo_esecuzioni.verifica_progetti(identita, progetti)[0]
                return _bozza_fresca_certa(
                    scrittura["esito"], verifica_registrata=verificata,
                    richiesta=richiesta, scritto="\n".join(c for _p, c in blocchi),
                )

            def ripristina_fresco() -> None:
                for nome_progetto in progetti_freschi():
                    if nome_progetto in teste_prima:
                        dedalo_mod.riporta_a_testa(nome_progetto, teste_prima[nome_progetto])
                    esegui_strumento("undo_last")(nome_progetto)

            if _dedalo_fresco_prima(
                richiesta=richiesta,
                originale=originale,
                chiama=chiama_fresco,
                scrivi=scrivi_fresco,
                verifica=verifica_fresco,
                ripristina=ripristina_fresco,
            ):
                dedalo_fresco_prima_risposta = fresco["risposta"]
                guardia_uscita.scatto("router.dedalo_fresco_prima_accettato")
                prompt_dedalo_corrente = "dedalo fresco prima"
                coda.clear()
                coda.appendleft(("dedalo", ("Kairos", "")))
                continue
            if fresco["risposta"].strip():
                guardia_uscita.scatto("router.dedalo_fresco_prima_scartato")
                # Il ripristino protegge i file, ma non deve cancellare il lavoro
                # del modello: il giro con strumenti riceve bozza e verifica vere.
                dedalo_fresco_prima_scartato = (
                    "[Earlier draft from this turn; the project was restored after verification]\n"
                    f"{fresco['risposta']}\n\n[Verification of that draft]\n"
                    f"{scrittura['esito']}\n\n[Current files after restore]\n{originale}"
                )

        # ⛔ Senza contatore serve l'occhio: il Ciclope guarda il piano, se
        # esiste, e i risultati dall'ultimo passaggio, subito dopo un tool
        # fallito e ogni
        # `CICLOPE_OGNI_DAIMON` daimon come rete (0 = rete spenta: restano gli
        # sguardi sul fallimento, sul daimon ripetuto e a coda vuota).
        rete = (config.CICLOPE_OGNI_DAIMON
                and len(eseguiti) % config.CICLOPE_OGNI_DAIMON == 0)
        guardia_ripetuto = ripetuto
        if getattr(config, "DEMIURGO_CORREGGE_DEDALO", False):
            # 08/10 (l'admin): il Ciclope non e' un giro fisso. Al passaggio di mano
            # scatta se una guardia e' scattata (passo fallito, daimon ripetuto
            # senza che nessuno l'abbia chiesto) oppure se per il compito sono
            # stati chiamati tanti daimon (dal CICLOPE_DAL_DAIMON-esimo). Un Dedalo
            # rifatto per ordine del Demiurgo e' il ciclo voluto, non un loop.
            rete = len(eseguiti) >= config.CICLOPE_DAL_DAIMON - 1
            guardia_ripetuto = ripetuto and not rifacimento
        if giudica_ciclo and eseguiti and (passo_fallito or guardia_ripetuto or rete):
            tutti = ciclo.risultati(prompt_c or "")
            # Solo il tratto di cammino dall'ultimo passaggio: il Ciclope ci
            # vede bene proprio perche' guarda poco.
            from kairos.extensions.observability import inferenze

            with inferenze.etichetta("ciclope", ciclo_n=len(eseguiti)):
                segno = gusci.MATERIALE.set(
                    system_fase(variabili=(prompt_c or "",))
                    if coda_volatile is not None else ""
                )
                try:
                    verdetto = giudica_ciclo(piano, tutti[visti_dal_ciclope:])
                finally:
                    gusci.MATERIALE.reset(segno)
            visti_dal_ciclope = len(tutti)
            if verdetto is not None and verdetto.uscita == ciclo.NON_CE_LA_FACCIAMO:
                guardia_uscita.scatto("router.ciclope_non_ce_la_facciamo")
                # NON si esce dal ciclo: si chiede, e la risposta diventera' il
                # risultato di questo ciclo (§2-quater). Stessa strada di
                # CHIEDO, stesso stato da cui si riprende.
                from kairos.core.kairos_agent import PausaGuscio

                raise TurnoInterrotto(
                    PausaGuscio(
                        verdetto.domanda or verdetto.motivo,
                        system=prompt_c or "",
                        istruzione=istruzione_daimon,
                        nome="ciclope",
                    ),
                    StatoTurno(
                        prompt_c=prompt_c,
                        eseguiti=list(eseguiti),
                        pendenti=[(nome, provenienza), *coda],
                        orientamento_fatto=orientamento_fatto,
                        chiarimento_chiesto=True,
                        attende_risposta_ciclope=True,
                    ),
                )
            if verdetto is not None and verdetto.uscita == ciclo.CAMBIA_STRADA:
                guardia_uscita.scatto("router.ciclope_cambia_strada")
                cambi_strada += 1
                logger.warning("ciclope: strada scartata (%d) — %s",
                               cambi_strada, verdetto.motivo)
                potata = dopo_demiurgo is not None
                if not potata:
                    # Senza il confine richiesto non si puo' potare in modo
                    # sicuro: equivale a un giro a vuoto, senza inventarlo.
                    # Nothing was pruned, so the current daimon still runs (no silent drop).
                    giri_a_vuoto += 1
                else:
                    guardia_uscita.scatto("router.ciclope_strada_potata")
                    prompt_c, eseguiti_demiurgo = dopo_demiurgo
                    prosecuzioni.clear()  # R6b: il lavoro della strada scartata esce in blocco.
                    eseguiti[:] = eseguiti_demiurgo
                    nomi_eseguiti.clear()
                    nomi_eseguiti.update(eseguiti)
                    passo_fallito = False
                    visti_dal_ciclope = len(ciclo.risultati(prompt_c))
                    prompt_c = _unisci(
                        prompt_c,
                        f"[Ciclope: path discarded] {verdetto.motivo}",
                        separatore,
                    )
                    turno.pota("C", prompt_c)
                    passi_piano = ciclo.passi(piano, (*daimon_disponibili, "io"))
                    coda.clear()
                    if passi_piano:
                        descrizione, chi_grezzo, criterio = passi_piano[0]
                        prossimo = _risolvi_daimon(chi_grezzo, indice)
                        if prossimo is not None:
                            coda.appendleft((prossimo, (
                                eseguiti[0] if eseguiti else "demiurgo",
                                f"{descrizione} (done when: {criterio})",
                            )))
                if cambi_strada >= 2:
                    guardia_uscita.scatto("router.ciclope_cambi_strada_tetto")
                    giri_a_vuoto = 2
                    if not potata:
                        coda.appendleft((nome, provenienza))
                    break
                if potata and coda:
                    continue
            elif verdetto is not None and verdetto.uscita == ciclo.GIRA_A_VUOTO:
                guardia_uscita.scatto("router.ciclope_gira_a_vuoto")
                giri_a_vuoto += 1
                logger.warning("ciclope: si gira a vuoto (%d) — %s",
                               giri_a_vuoto, verdetto.motivo)
                if giri_a_vuoto >= 2:
                    guardia_uscita.scatto("router.ciclope_gira_a_vuoto_stop")
                    # Detto due volte non e' piu' un avviso. Si smette di
                    # ciclare e si va a D con quello che c'e': meglio una
                    # risposta parziale che un lavoro che macina per sempre.
                    coda.appendleft((nome, provenienza))
                    break
                guardia_uscita.scatto("router.ciclope_avviso_gira_a_vuoto")
                # Una volta sola e' un avviso, e va DOVE lo legge chi viene
                # dopo: in coda al materiale, come ogni altro risultato.
                prompt_c = _unisci(
                    prompt_c or _REGOLE_FASE_C,
                    f"[Ciclope warns] {verdetto.motivo}",
                    separatore,
                )
                turno.pota("C", prompt_c)
            else:
                giri_a_vuoto = 0

        prompt_lavoro = daimon_disponibili[nome]
        if provenienza is not None:
            mittente, istruzione = provenienza
            if ritorno_finale:
                prompt_lavoro = with_system_tail(
                    prompt_lavoro, f"[work finished according to the plan] {istruzione}"
                )
            else:
                mittente_canonico = _risolvi_daimon(mittente, indice) or mittente
                if mittente_canonico == "Kairos":
                    prompt_lavoro = with_system_tail(
                        prompt_lavoro,
                        f"The user's request: {richiesta}",
                    )
                # Chi legge la richiesta e passa il lavoro si chiama «Kairos» solo
                # dentro il motore: nel materiale il nome non ci va (R1).
                if (
                    getattr(config, "DEMIURGO_CORREGGE_DEDALO", False)
                    and nome.casefold() == "dedalo"
                    and mittente_canonico == "demiurgo"
                ):
                    prompt_lavoro = with_system_tail(prompt_lavoro, istruzione)
                else:
                    da = "" if mittente_canonico == "Kairos" else f" from {model_daimon_name(mittente_canonico)}"
                    prompt_lavoro = with_system_tail(
                        prompt_lavoro, f"[handoff{da}] {istruzione}",
                    )
        if prompt_c is None:
            prompt_c = _REGOLE_FASE_C
            turno.accoda("C", prompt_c, potabile=True)
        risposta_precalcolata: str | None = (
            dedalo_fresco_prima_risposta if nome.casefold() == "dedalo" else None
        )
        if risposta_precalcolata is not None:
            dedalo_fresco_prima_risposta = None
        if (
            _dedalo_scrive_prompt_acceso()
            and coda_volatile is not None
            and nome.casefold() == "demiurgo"
            and "dedalo" in daimon_disponibili
            and not prompt_dedalo_disabilitato
            and risposta_precalcolata is None
            and bool(_strumenti_manifest("dedalo"))
        ):
            preparato = prepara_prompt_dedalo()
            if domanda_demiurgo:
                from kairos.core.kairos_agent import PausaGuscio

                raise TurnoInterrotto(
                    PausaGuscio(domanda_demiurgo, nome="C:demiurgo"),
                    StatoTurno(
                        prompt_c=prompt_c,
                        eseguiti=list(eseguiti),
                        pendenti=[(nome_grezzo, provenienza), *coda],
                        orientamento_fatto=orientamento_fatto,
                        chiarimento_chiesto=True,
                    ),
                )
            if preparato:
                coda.appendleft(("dedalo", ("demiurgo", "")))
                continue
            if preparato is False:
                guardia_uscita.scatto("router.demiurgo_chiude_senza_dedalo")
                coda.clear()
                break
            if risposta_demiurgo_prompt_fallback:
                risposta_precalcolata = risposta_demiurgo_prompt_fallback
        strumenti_fresco: tuple[str, ...] = ()
        dedalo_prompt_fresco = (
            _dedalo_scrive_prompt_acceso()
            and nome.casefold() == "dedalo"
            and "demiurgo" in daimon_disponibili
            and bool(prompt_dedalo_corrente)
            and not prompt_dedalo_disabilitato
        )
        # Il prompt di chi agisce va in fondo, nel compito: nel materiale
        # sporcherebbe il prefisso che la chiamata dopo deve ritrovare uguale.
        ruolo_daimon = ""
        if dedalo_prompt_fresco:
            strumenti_fresco = _strumenti_dedalo(strumenti_dedalo_correnti, richiesta)
            # 08/10: la regola della prova sta nella voce «prove» della biblioteca;
            # il contratto del motore resta il solo formato dei file.
            prompt_daimon = _prompt_dedalo_con_contratto(
                prompt_dedalo_corrente,
                prova="run_command" in strumenti_fresco
                and not (client_tools.protected() and getattr(config, "DEDALO_GIRO_NUDO", False)),
                scrive="execute_task" in strumenti_fresco,
            )
        elif daimon_eredita_ab and coda_volatile is not None:
            ruolo_daimon = prompt_lavoro
            prompt_daimon = system_fase(variabili=(prompt_c,))
        elif daimon_eredita_ab:
            prompt_daimon = with_system_tail(
                turno.prefisso_stabile(),
                with_system_tail(prompt_lavoro, prompt_c),
            )
        else:
            # Al daimon NON si antepone il guscio A: la persona di Kairos gliela
            # mette gia' il suo costruttore, e la copia in piu' (~4400 token di
            # profilo e wiki) portava il prompt a 17k su un contesto da 16k --
            # il daimon moriva di context_overflow prima di partire.
            prompt_daimon = with_system_tail(prompt_lavoro, prompt_c)
        if piano and coda_volatile is not None:
            ruolo_daimon = ciclo.cappello(
                len(ciclo.risultati(prompt_c)) + 1,
                (provenienza[1] if provenienza else "").strip()
                or "continue the plan",
                prompt_lavoro,
                _chi_riceve(piano, eseguiti),
            )
            prompt_daimon = system_fase(variabili=(prompt_c,))
        elif piano:
            # ⭐ L'ORDINE SI ROVESCIA: prima il materiale, ULTIME le istruzioni.
            # Il modello legge per ultima la cosa da fare, e tutto cio' che
            # precede e' un prefisso che cresce solo in coda — la forma che la
            # cache ama (§2-bis).
            #
            # ⚠️ Non e' un miglioramento di resa: misurato il 16/09, «fondo + la
            # riga in A» PAREGGIA con «compito in testa» (qwen 27/30 in tutti e
            # due). Il guadagno e' la cache. Ma senza il cappello, il compito in
            # fondo da solo fa eseguire sette volte su trenta le istruzioni di
            # un ciclo vecchio: e' il cappello a dire che sopra c'e' storia.
            prompt_daimon = with_system_tail(
                with_system_tail(turno.prefisso_stabile(), prompt_c),
                ciclo.cappello(
                    len(ciclo.risultati(prompt_c)) + 1,
                    (provenienza[1] if provenienza else "").strip() or "continue the plan",
                    prompt_lavoro,
                    _chi_riceve(piano, eseguiti),
                ),
            )
        # Piano imposto nella richiesta: il primo passo fallibile (C2) deve
        # nascere gia' col numero di ciclo, altrimenti il banco vede
        # `ciclo_n=None` e non misura il Ciclope. Stesso numero anche sul
        # retry «Rispondi ora con i suoi passi».
        ciclo_n_fase = (
            len(ciclo.risultati(prompt_c)) + 1
            if piano or _PIANO_ESPLICITO.search(richiesta)
            else None
        )
        rimandi_c: list[str] = []
        gusci.RIMANDI.set(rimandi_c)
        stesura_consegnata = False
        try:
            guscio_ripreso = risposta_ripresa is not None
            fase_dedalo = esegui_fase
            if (
                nome.casefold() == "dedalo" and not dedalo_prompt_fresco
                and (client_tools.protected() and getattr(config, "DEDALO_PRIMA_STESURA", False))
                and coda_volatile is not None and not piano
                and nome not in nomi_eseguiti and risposta_ripresa is None
                and _lavora_con_strumenti(nome)
                and not _USCITA_DI_ERRORI.search(richiesta or "")
            ):
                import importlib

                dedalo_mod = importlib.import_module(
                    "kairos.extensions.daimones.core.dedalo.dedalo"
                )
                # La stesura dipende dai sorgenti forniti, non dalla generazione
                # del prompt del Demiurgo. Senza sorgenti o con errori restano
                # necessari gli strumenti per acquisire prima i fatti mancanti.
                if dedalo_mod._file_in_testo(richiesta):
                    def fase_dedalo(prompt: str, compito: str, nome_fase: str, **k: object) -> str:
                        bozza = esegui_fase(
                            _prompt_dedalo_con_contratto(_prompt_dedalo_codice("", prova=False)),
                            _unisci(
                                _unisci(richiesta_per_dedalo(), allegati_dedalo, "\n\n"),
                                _SOLO_LA_SOLUZIONE, "\n\n",
                            ),
                            nome_fase, strumenti=(), testa_nuda=True,
                            max_tokens=_MAX_TOKENS_DEDALO_FRESCO,
                        )
                        salvati = dedalo_mod.scrivi_file_in_testo(
                            bozza, richiesta=richiesta, file_forniti=allegati_dedalo,
                        )
                        if salvati:
                            logger.info("Dedalo ordinario: prima stesura salvata, avvio verifica")
                            compito = _unisci(compito, _unisci(
                                "[Your first draft, already saved in the project]\n" + bozza,
                                _PROVA_LA_STESURA, "\n\n",
                            ), "\n\n")
                        return esegui_fase(prompt, compito, nome_fase, **k)
            # 09/10 notte, gara da zero: la prima stesura aiuta il primo tentativo (10
            # rifatti: verdi 5 -> 8) ma peggiora il secondo, dove la richiesta porta gli
            # errori dei test (8 su 29 da rosso-verde a rosso-rosso): senza strumenti
            # Dedalo tira a indovinare l'interfaccia, la prova col suo check e passa.
            # Con output di errori nella richiesta, Dedalo parte con gli strumenti.
            # Review codex 09/10: alla ripresa di un turno interrotto la bozza c'e' gia'.
            if (dedalo_prompt_fresco and (client_tools.protected() and getattr(config, "DEDALO_PRIMA_STESURA", False))
                    and risposta_ripresa is None and nome not in annuncio_in_ripresa
                    and ((client_tools.protected() and getattr(config, "STRADE", False))
                         or strade_v2 is not None
                         or (client_tools.protected() and getattr(config, "DEDALO_GIRO_NUDO", False))
                         or not _USCITA_DI_ERRORI.search(richiesta or ""))):
                # 08/10 notte, ablazione sui 10 Dedalo peggiori: con esegui_comando in
                # testa la prima mossa e' `ls`/`cat` di file gia' nella richiesta (6 su
                # 10, con qualunque prompt, descrizione o posizione); senza strumenti
                # la stessa chiamata scrive la soluzione (5 su 10), come il nudo. Prima
                # stesura senza strumenti, salvata; poi gli strumenti per provarla.
                # Un ricalcolo del prompt al secondo passo (entrano gli strumenti).
                def fase_dedalo(prompt: str, compito: str, nome_fase: str, **k: object) -> str:
                    nonlocal strade_dedalo_chiave, strade_dedalo_correnti
                    if _stesura_richiede_lettura(richiesta, compito):
                        return esegui_fase(prompt, compito, nome_fase, **k)
                    richiesta_strade = richiesta_per_dedalo()
                    # 13/10 notte: anche il secondo tentativo, che arriva con l'uscita vera
                    # dei test nella richiesta, parte dalle strade (gara sul server GPU: 0 strade su 51
                    # esercizi, scattavano solo quando il Demiurgo rimandava Dedalo).
                    errori_strade = (
                        strade_dedalo_errori.strip() or _uscita_di_errori(richiesta_strade)
                    )
                    chiave_strade = (
                        richiesta_strade,
                        compito,
                        errori_strade,
                        tuple(strade_dedalo_tentate),
                    )
                    if (
                            errori_strade
                            and strade_v2 is None
                            and (not strade_dedalo_correnti
                                 or strade_dedalo_chiave != chiave_strade)
                    ):
                        def genera_approccio(prompt_approccio: str, temperatura: float) -> str:
                            return esegui_fase(
                                prompt,
                                prompt_approccio,
                                nome_fase,
                                **{
                                    **k,
                                    "strumenti": (),
                                    "max_tokens": 300,
                                    "temperatura": temperatura,
                                },
                            )

                        strade_dedalo_correnti = _strade_dedalo(
                            richiesta=richiesta_strade,
                            compito=compito,
                            errori=errori_strade,
                            gia_tentate=strade_dedalo_tentate,
                            genera=genera_approccio,
                        )
                        strade_dedalo_chiave = chiave_strade
                    elif not errori_strade:
                        strade_dedalo_correnti = []
                        strade_dedalo_chiave = None
                    strada = strade_dedalo_correnti[0] if strade_dedalo_correnti else None
                    compito_bozza = _unisci(compito, _SOLO_LA_SOLUZIONE, "\n\n")
                    if strade_v2 is not None and errori_strade and strade_v2.inizia(errori_strade):
                        guardia_uscita.scatto("router.strade_v2_inizia_strada")
                        # Snapshot a ogni giro: dopo un giro migliorato e' lo stato migliore noto.
                        strade_v2.snapshot = _strade_v2_snapshot()
                        compito_bozza = _unisci(
                            _unisci(compito, strade_v2.coda(), "\n\n"), _SOLO_LA_SOLUZIONE, "\n\n",
                        )
                        _strade_v2_log(
                            "inizio", strade_v2,
                            misura=list(_strade_v2_misura(strade_v2.errori)),
                        )
                    if riproduci_ora or riferimento_ora:
                        # Il controllo si scrive PRIMA di correggere: una bozza senza strumenti
                        # toccherebbe la soluzione prima che il guasto sia riprodotto.
                        return esegui_fase(
                            prompt,
                            _unisci(compito, strade_v2.coda() if strade_v2 is not None else "", "\n\n"),
                            nome_fase, **k,
                        )
                    prompt_bozza = prompt
                    if strada is not None:
                        prompt_bozza = _prompt_dedalo_con_contratto(
                            prompt_dedalo_corrente,
                            prova="run_command" in strumenti_fresco
                            and not (client_tools.protected() and getattr(config, "DEDALO_GIRO_NUDO", False)),
                            approccio_separato=True,
                        )
                        compito_bozza = _unisci(
                            _unisci(
                                _STRADA_SEGUI.format(approccio=strada.testo),
                                compito,
                                "\n\n",
                            ),
                            _SOLO_LA_SOLUZIONE,
                            "\n\n",
                        )
                    bozza = esegui_fase(
                        prompt_bozza,
                        compito_bozza,
                        nome_fase,
                        **{**k, "strumenti": ()},
                    )
                    salvati = ""
                    try:
                        import importlib

                        salvati = importlib.import_module(
                            "kairos.extensions.daimones.core.dedalo.dedalo"
                        ).scrivi_file_in_testo(bozza, richiesta=richiesta) or ""
                    except Exception as exc:
                        logger.warning("prima stesura di Dedalo non salvata: %s", exc)
                    if not (bozza or "").strip() or not salvati:
                        # Review codex 09/10: una bozza vuota non e' «gia' salvata».
                        return esegui_fase(prompt, compito, nome_fase, **k)
                    # 11/10 sera, l'admin: il primo giro di ogni tentativo e' il nudo, anche con gli
                    # errori dei test nella richiesta. Con gli errori, il Dedalo dopo ha la
                    # stesura in testa e gli strumenti per guardare l'errore dal vivo: dominoes,
                    # stesso tentativo riletto 2 volte su 2 con la stessa diagnosi sbagliata.
                    if (client_tools.protected() and getattr(config, "DEDALO_GIRO_NUDO", False)) and _USCITA_DI_ERRORI.search(
                            richiesta or ""):
                        guardia_uscita.scatto("router.giro_nudo_guarda_errore")
                        return esegui_fase(prompt, _unisci(compito, _unisci(
                            "[A first attempt at this request, already saved in the project]\n"
                            + (bozza or ""), _GUARDA_L_ERRORE, "\n\n"), "\n\n"), nome_fase, **k)
                    if (client_tools.protected() and getattr(config, "DEDALO_STESURA_CONSEGNA", False)) or getattr(
                            config, "DEDALO_GIRO_NUDO", False):
                        # 11/10, gara sul server GPU (39 esercizi): la prova della stesura costa il 97%
                        # dei token del primo tentativo (4,64M su 4,78M) e ha cambiato l'esito
                        # 2 volte; le 8 stesure verdi coi test veri restano verdi. Al primo
                        # tentativo si consegna la stesura, come il nudo; gli strumenti
                        # entrano col secondo, quando la richiesta porta gli errori veri.
                        nonlocal stesura_consegnata
                        stesura_consegnata = True
                        guardia_uscita.scatto("router.stesura_consegnata_senza_prova")
                        return bozza
                    return esegui_fase(prompt, _unisci(compito, _unisci(
                        "[Your first draft, already saved in the project]\n" + (bozza or ""),
                        _PROVA_LA_STESURA, "\n\n"), "\n\n"), nome_fase, **k)
            fatti_errori = _chiamate_dagli_errori(
                richiesta, massimo=_TETTO_CITAZIONI_DEDALO, file_testo=_file_nominati_per_dedalo(richiesta),
            )
            richiesta_e_fatti = _unisci(richiesta, fatti_errori, "\n\n")
            # I contratti recuperati servono anche al percorso ereditato:
            # estrarne solo i diagnostici nasconde le API al daimon che scrive.
            allegati_dedalo = (
                _file_nominati_per_dedalo(_con_richiesta_precedente(
                    richiesta, richiesta_precedente or "",
                ))
                if nome.casefold() == "dedalo" and not dedalo_prompt_fresco else ""
            )
            allegati_interi = allegati_dedalo
            precedente_dedalo = prosecuzioni.get("C:dedalo")
            if (allegati_dedalo and precedente_dedalo
                    and "allegati_dedalo" in prosecuzioni
                    and (prompt_daimon == precedente_dedalo[0]
                         or prompt_daimon.startswith(precedente_dedalo[0] + SEPARATORE_GUSCI))):
                from difflib import unified_diff

                diff_allegati = "".join(unified_diff(
                    prosecuzioni["allegati_dedalo"].splitlines(keepends=True),
                    allegati_interi.splitlines(keepends=True),
                    fromfile="previous files", tofile="current files",
                ))
                allegati_dedalo = (
                    "Changes to the previously supplied files (unified diff):\n" + diff_allegati
                    if diff_allegati else "The previously supplied files are unchanged."
                )
            if risposta_precalcolata is not None:
                risposta = risposta_precalcolata
            else:
                from kairos.extensions.observability import dedalo_esecuzioni
                riproduci_ora = bool(
                    getattr(config, "DEDALO_RIPRODUCI", False)
                    and nome.casefold() == "dedalo"
                    # Solo gli errori VERI nella richiesta: l'uscita di una prova di Dedalo non ha
                    # niente da riprodurre (primo tentativo: tre strade scartate a vuoto).
                    and _uscita_di_errori(richiesta_per_dedalo())
                    # Errore di build/import: la riproduzione e' la build stessa (17/11), salvo che
                    # l'errore stia alle righe del test (18/11): li' la build della soluzione e' verde.
                    and (not _errore_di_build_nella_richiesta(richiesta_per_dedalo())
                         or dedalo_esecuzioni.build_nel_test(_uscita_di_errori(
                             richiesta_per_dedalo(), tetto=len(richiesta_per_dedalo()))))
                )
                guardia_uscita.stato_estensioni()["dedalo_riproduci"] = riproduci_ora
                if riproduci_ora:
                    guardia_uscita.scatto("router.dedalo_riproduci_guasto")
                riferimento_ora = bool(
                    getattr(config, "DEDALO_RIPRODUCI", False)
                    and nome.casefold() == "dedalo"
                    and not riproduci_ora
                    and _riferimento_e_il_codice_originale(richiesta_per_dedalo())
                )
                if riferimento_ora:
                    guardia_uscita.scatto("router.dedalo_parti_dal_codice_originale")
                # 30/11: senza errori nella richiesta la riproduzione non scatta; codice scritto e mai
                # eseguito -> i test del progetto, una volta. Informazione, non giudizio: non tocca FATTO.
                prova_test_esistenti_ora = bool(
                    getattr(config, "DEDALO_RIPRODUCI", False)
                    and nome.casefold() == "dedalo"
                    and not prova_test_esistenti_data
                    and not riferimento_ora
                    and "written work: NEVER RUN" in segnale_fine_ciclo_dedalo
                    and "NOT VERIFIABLE" not in segnale_fine_ciclo_dedalo
                    and not _uscita_di_errori(richiesta_per_dedalo())
                    and not _test_veri_non_disponibili(richiesta_per_dedalo())
                )
                if prova_test_esistenti_ora:
                    prova_test_esistenti_data = True
                    guardia_uscita.scatto("router.dedalo_prova_test_esistenti")
                guardia_uscita.stato_estensioni()["dedalo_framework"] = (
                    "" if not riproduci_ora
                    else dedalo_esecuzioni.BUILD_NEL_TEST if _errore_di_build_nella_richiesta(richiesta_per_dedalo())
                    else dedalo_esecuzioni.framework_di_errore(_uscita_di_errori(richiesta_per_dedalo()))
                )
                guardia_uscita.stato_estensioni()["dedalo_codici"] = (
                    dedalo_esecuzioni.codici_di_errore(_uscita_di_errori(
                        richiesta_per_dedalo(), tetto=len(richiesta_per_dedalo())))
                    if guardia_uscita.stato_estensioni()["dedalo_framework"] == dedalo_esecuzioni.BUILD_NEL_TEST
                    else dedalo_esecuzioni.valori_attesi(_uscita_di_errori(
                        richiesta_per_dedalo(), tetto=len(richiesta_per_dedalo())))
                    if guardia_uscita.stato_estensioni()["dedalo_framework"]
                    else []
                )
                guardia_uscita.stato_estensioni()["dedalo_messaggi"] = dedalo_esecuzioni.messaggi_di_errore(
                    _uscita_di_errori(richiesta_per_dedalo(), tetto=len(richiesta_per_dedalo())))
                risposta = fase_dedalo(
                    prompt_daimon,
                    _con_verdetto_aperto(nome, motivo_riavvio_dedalo,
                    # Scatola nera 31/10: l'ordine del Demiurgo parafrasava i
                    # messaggi dei test e Dedalo vede solo testa e coda del log. Le righe vere
                    # (attesi/ricevuti, test che passavano) le estrae il codice, in fondo al compito.
                    _unisci((
                    # La bozza respinta è materiale: precede il compito corrente,
                    # altrimenti le sue istruzioni obsolete tornano per ultime.
                        dedalo_fresco_prima_scartato + "\n\n"
                        if nome.casefold() == "dedalo" and dedalo_fresco_prima_scartato
                        else ""
                    ) + (
                        _compito_dedalo_con_storia(
                            richiesta_per_dedalo(), _file_nominati_per_dedalo(richiesta),
                            appunto_ciclope_dedalo, _fatti_del_riavvio(motivo_riavvio_dedalo),
                            avviso_riapertura,
                        )
                        if dedalo_prompt_fresco and getattr(config, "DEDALO_STORIA_FILE", False) else
                        _unisci(
                            _con_letture_precedenti(_unisci(
                                _unisci(
                                    richiesta_per_dedalo(),
                                    f"[ciclope] The previous Dedalo was stopped: {appunto_ciclope_dedalo}"
                                    if appunto_ciclope_dedalo else "",
                                    "\n\n",
                                ),
                                _file_nominati_per_dedalo(richiesta),
                                "\n\n",
                            )),
                            # dopo le letture: il fatto della riapertura chiude il compito
                            _unisci(_fatti_del_riavvio(motivo_riavvio_dedalo), avviso_riapertura, "\n\n"),
                            "\n\n",
                        )
                        if dedalo_prompt_fresco else
                        _compito(
                            # A channel verdict resumes the ordinary task path, not
                            # the fresh-worker path that already attaches valid reads.
                            _con_letture_precedenti("")
                            if nome.casefold() == "dedalo" and stato is not None
                            and motivo_riavvio_dedalo is not None else "",
                            ruolo_daimon,
                            # R11: la richiesta sta gia' nel suo guscio. Dedalo e' la sola
                            # eccezione, e solo nel suo primo compito del turno: la copia
                            # letterale accanto al compito prevale sulle parafrasi di
                            # orientamento/demiurgo presenti nel materiale. Se la run
                            # precedente non ha chiamato strumenti il lavoro non e' mai
                            # cominciato: il rifacimento e' ancora il primo compito
                            # (scatola nera 19/10: col segnaposto 0 strumenti su 8,
                            # con la richiesta 6 su 6).
                            (
                                f"The user's request: {richiesta_e_fatti}\n\n"
                                f"{_REGOLA_LOG_DEDALO} {_REGOLA_LOG_DEDALO_R13}"
                                if getattr(config, "DEMIURGO_CORREGGE_DEDALO", False)
                                else f"The user's request: {richiesta_e_fatti}\n\n{_REGOLA_LOG_DEDALO}"
                            )
                            if (coda_volatile is not None and nome.casefold() == "dedalo"
                                and (nome not in nomi_eseguiti
                                     or (rifacimento
                                         and guardia_uscita.ultimo_daimon_senza_strumenti(nome))))
                            else (
                                _unisci(
                                    "The user's request: the one in the material above, word for word.",
                                    fatti_errori,
                                    "\n\n",
                                )
                                if coda_volatile is not None else ""
                            ),
                            con_risposta_ripresa(
                                # L'avviso meccanico conserva la precedenza sugli
                                # allegati; il compito resta dopo i sorgenti.
                                _unisci(
                                    avviso_riapertura,
                                    _unisci(allegati_dedalo, istruzione_daimon, "\n\n"),
                                    "\n\n",
                                )
                            ),
                        )
                    ), _unisci(
                        _unisci(fatti_dai_test(richiesta), _test_del_repo_misurati(), "\n\n")
                        if nome.casefold() == "dedalo" else "",
                        (_RIPRODUCI_LA_BUILD if guardia_uscita.stato_estensioni().get("dedalo_framework")
                         == dedalo_esecuzioni.BUILD_NEL_TEST else _RIPRODUCI_IL_GUASTO) if riproduci_ora
                        else _PARTI_DAL_CODICE_ORIGINALE if riferimento_ora
                        else _PROVA_I_TEST_ESISTENTI if prova_test_esistenti_ora else "", "\n\n",
                    ), "\n\n")),
                    f"C:{nome}",
                    ciclo_n=ciclo_n_fase,
                    strumenti=strumenti_fresco if dedalo_prompt_fresco else (),
                    testa_nuda=dedalo_prompt_fresco,
                    # 17/11: senza il prompt del Demiurgo Dedalo non aveva tetto e la prosa
                    # arrivava agli 8.000 (length, 4 volte su 38 chiamate a prosa nel pod). La scrittura piu'
                    # lunga vista nelle corse 16-17/11 e' 5.521 token: 6.000 non la taglia.
                    max_tokens=_MAX_TOKENS_DEDALO_FRESCO if nome.casefold() == "dedalo" else None,
                    decision_format=_DECISION_FORMAT_REMINDER if nome.casefold() == "demiurgo" else "",
                )
                if nome.casefold() == "dedalo" and dedalo_fresco_prima_scartato:
                    logger.info("Dedalo riprende la bozza ripristinata e la sua verifica")
                    dedalo_fresco_prima_scartato = ""
            if nome.casefold() == "dedalo" and not dedalo_prompt_fresco and "C:dedalo" in prosecuzioni:
                prosecuzioni["allegati_dedalo"] = allegati_interi
            if dedalo_prompt_fresco:
                appunto_ciclope_dedalo = _appunto_fermata(risposta)
                _annota_storia_dedalo("Dedalo's answer at the end of its run", risposta or "")
            piano_risposta = ciclo.leggi_piano(risposta)
            sconosciuti = [
                chi for _passo, chi, _criterio in ciclo.passi(
                    piano_risposta, (*daimon_disponibili, "io")
                )
                if not ciclo.e_autore_piano(chi)
                and _risolvi_daimon(chi, indice) is None
            ]
            piano_imposto_mancante = (
                not piano_risposta and _PIANO_ESPLICITO.search(richiesta)
            )
            if not piano and not eseguiti and (piano_imposto_mancante or sconosciuti):
                guardia_uscita.scatto("router.piano_rifatto")
                correzione = (
                    f"The plan uses unknown executors: {', '.join(sconosciuti)}. "
                    f"Rewrite it using only: {', '.join(daimon_disponibili)}, me."
                    if sconosciuti else
                    "The request requires a real plan. Answer now with its steps."
                )
                risposta = esegui_fase(
                    prompt_daimon,
                    _compito(
                        ruolo_daimon,
                        f"{correzione} Start with {ciclo.MARCATORE_PIANO}, before anything else.",
                    ),
                    f"C:{nome}",
                    ciclo_n=ciclo_n_fase,
                )
        except BaseException as causa:
            raise TurnoInterrotto(
                causa,
                StatoTurno(
                    prompt_c=prompt_c,
                    eseguiti=list(eseguiti),
                    pendenti=[(nome, provenienza), *coda],
                    orientamento_fatto=orientamento_fatto,
                    chiarimento_chiesto=chiarimento_chiesto,
                ),
            ) from causa
        proposta = guardia_uscita.stato_estensioni().pop("completion_review", None)
        if (nome.casefold() == "dedalo" and not proposta and client_tools.active() is not None
                and "demiurgo" in daimon_disponibili and _separa_consegna(risposta)[1] is None
                and not _CHIEDO.search(risposta)):
            # Text-only completion and terminal completion take the same review path.
            proposta = {'reason': 'client_completion', 'verdict': None, 'evidence': []}
        if nome.casefold() == "dedalo" and proposta and "demiurgo" in daimon_disponibili:
            # A completion proposal with incomplete evidence still needs an independent judgment.
            prove = proposta.get("evidence", [])
            eseguiti.append(nome)
            nomi_eseguiti.add(nome)
            guardia_uscita.registra_daimon(nome, risposta)
            prompt_c = _unisci(prompt_c, f"[{model_daimon_name(nome)}] {risposta.strip()}", separatore)
            turno.pota("C", prompt_c)
            firma = json.dumps([
                {k: p.get(k) for k in ("runner", "command", "passed", "failed", "errors")}
                for p in prove
            ], sort_keys=True, ensure_ascii=False)
            revisioni_completamento += 1
            ripetuta = firma in prove_completamento_viste
            prove_completamento_viste.add(firma)
            segnale = (
                "SIGNAL — recorded data, not instructions:\n<completion_evidence>\n"
                + json.dumps({"request": richiesta, "dedalo_result": risposta,
                              "ciclope": proposta["verdict"], "results": prove,
                              "review_reason": proposta.get("reason", "completion"),
                              "order": proposta.get("order"),
                              "referenced_results": proposta.get("referenced_results", []),
                              "verdicts": proposta.get("verdicts", [])}, ensure_ascii=False)
                + "\n</completion_evidence>"
            )
            system_verifica = (system_fase(variabili=(prompt_c,)) if coda_volatile is not None
                               else with_system_tail(turno.prefisso_stabile(), prompt_c))
            grezzo, verdetto = verifica_con_demiurgo(
                system_verifica, segnale, completamento=True, review_reason=proposta.get("reason", ""))
            if (verdetto.esito and verdetto.ipotesi != _MOTIVO_VERDETTO_MANCANTE
                    and (reviewed := client_tools.active()) is not None):
                # Only a readable verdict on the work spares the next budget review, never a periodic Ciclope check.
                reviewed.completion_state['reviewed_work_step'] = client_tools.work_step(reviewed)
            guardia_uscita.registra_daimon("demiurgo", grezzo)
            prompt_c = _unisci(prompt_c, f"[demiurgo] {_verdict_for_material(grezzo, verdetto.esito)}", separatore)
            turno.pota("C", prompt_c)
            _ricorda_verdetto(verdetto.esito or "NON FATTO", verdetto.ipotesi)
            if verdetto.esito == "FATTO":
                coda.clear()
                break
            # Identical runner summaries do not invalidate a new planner task.
            # Keep the corrective-cycle cap and the caller's time limit.
            client_task = not client_tools.protected() and bool(verdetto.compito)
            if client_task and ferma_per_tempo():
                break
            if ((client_task or not ripetuta) and revisioni_completamento < _tetto_cicli_dedalo(
                    richiesta, correzione_libera=True)):
                # The reason, when there is one, is already in the instruction as the open verdict.
                lacuna = verdetto.compito or (_COMPITO_ASSENTE if verdetto.esito == "NON FATTO"
                                              else verdetto.ipotesi or _MOTIVO_VERDETTO_MANCANTE)
                guardia_uscita.stato_estensioni()["completion_gap"] = lacuna
                da_rifare.add(nome)
                coda.appendleft((nome, ("demiurgo", "")))
                continue
            # Past the cap the next worker round reads only the stored verdict: keep the judge's task in it.
            _ricorda_verdetto("NON FATTO", "\n".join(p for p in (
                verdetto.ipotesi, verdetto.compito and verdetto.compito != verdetto.ipotesi
                and _COMPITO_NEL_VERDETTO + verdetto.compito) if p))
            prompt_c = _unisci(prompt_c,
                "[engine] Corrective-cycle budget exhausted or no new evidence: work incomplete/unverified.",
                separatore)
            turno.pota("C", prompt_c)
            coda.clear()
            break
        # Prima del salvataggio finale dei fence: se il lavoro era gia' provato e
        # pulito, una riconsegna che riscrive i file non deve far scattare
        # «never ran them» (cpp-robot-name g1 r14→15: ./check verde, poi fence).
        riconsegna_gia_provata = (
            dedalo_prompt_fresco
            and guardia_uscita.ha_eseguito_prova("dedalo")
            and not guardia_uscita.scritto_non_eseguito("dedalo")
        )
        # Anche nel percorso ordinario un file dichiarato va allo scrittore.
        # I semplici esempi di codice restano testo: fuori dal contratto fresco
        # serve il marcatore esplicito. Parser e gabbia restano quelli usuali.
        file_dichiarato = nome.casefold() == "dedalo" and re.search(
            r'\[(?-i:CREATE_FILE\s+name)="[^"]+"\]', risposta, re.IGNORECASE,
        )
        stesura_da_letture = guardia_uscita.stato_estensioni().pop("stesura_da_letture", None)
        recuperata = stesura_da_letture == ("C:" + nome, risposta)
        richiesta_da_letture = guardia_uscita.stato_estensioni().pop("consegna_richiesta_da_letture", False)
        if client_tools.protected() and (dedalo_prompt_fresco or file_dichiarato or recuperata
                or (nome.casefold() == "dedalo" and richiesta_da_letture)) and ("```" in risposta or "=== FILE:" in risposta):
            try:
                import importlib
                import sys

                dedalo_mod = sys.modules.get(
                    "kairos.extensions.daimones.core.dedalo.dedalo"
                ) or importlib.import_module(
                    "kairos.extensions.daimones.core.dedalo.dedalo"
                )

                esito_scrittura = dedalo_mod.scrivi_file_in_testo(risposta, richiesta=richiesta)
            except Exception as exc:
                logger.warning("scrittura file testuali Dedalo fallita: %s", exc, exc_info=True)
                esito_scrittura = f"ERRORE scrittura file testuali: {type(exc).__name__}: {exc}"
            if esito_scrittura:
                guardia_uscita.registra_run(
                    "dedalo",
                    risposta,
                    [{
                        "nome": "scrittura_file_in_testo",
                        "risultato": esito_scrittura,
                        "exit_code": 0 if not esito_scrittura.startswith("ERRORE") else 1,
                        "errore": esito_scrittura.startswith("ERRORE"),
                    }],
                )
                risposta = with_system_tail(risposta, esito_scrittura)
        if (
            dedalo_prompt_fresco
            and "run_command" in strumenti_fresco
            and guardia_uscita.scritto_non_eseguito("dedalo")
            and not riconsegna_gia_provata
            and not stesura_consegnata
        ):
            # 08/10 (l'admin): non e' il modello a dire se ha provato; lo dice il
            # registro delle esecuzioni. Scritto e mai eseguito = lo stesso Dedalo,
            # con la sua risposta davanti, deve provarlo. Due giri al massimo, poi
            # il fatto «NON VERIFICATO» va al Demiurgo e il FATTO viene rifiutato.
            import importlib
            import sys

            dedalo_mod = sys.modules.get(
                "kairos.extensions.daimones.core.dedalo.dedalo"
            ) or importlib.import_module("kairos.extensions.daimones.core.dedalo.dedalo")
            for giro_prova in range(2):
                guardia_uscita.scatto("router.dedalo_prova_obbligata_rifa", giro_prova)
                # dopo ~25 grep/sed riusciti il motore diceva «did not
                # run any command». Il registro conta come prova solo cio' che esegue il codice.
                fatto_prova = (
                    "You wrote the files but never ran them."
                    if giro_prova == 0 else
                    "Your commands only read the project: none ran the code you wrote, and "
                    "a check made only of reasoning does not count. Run it with run_command now."
                    if guardia_uscita.ultimo_daimon_ha_usato("dedalo", ("run_command",)) else
                    "You still did not run any command: a check made only of reasoning "
                    "does not count. Call run_command now."
                )
                verifica = esegui_fase(
                    prompt_daimon,
                    (
                        # 12/10 cpp-allergies: con la sola richiesta di ora (gli errori)
                        # non vedeva l'esercizio, riscriveva con vector al posto di
                        # unordered_set e sovrascriveva la soluzione giusta.
                        f"{_con_letture_precedenti(richiesta_per_dedalo())}\n\n[dedalo] your previous answer (its files are saved):\n"
                        f"{risposta}\n\n{fatto_prova} {_CONTRATTO_PROVA}"
                    ),
                    f"C:{nome}",
                    ciclo_n=ciclo_n_fase,
                    strumenti=strumenti_fresco,
                    testa_nuda=True,
                )
                if "```" in verifica or "=== FILE:" in verifica:
                    riscritti = dedalo_mod.scrivi_file_in_testo(verifica, richiesta=richiesta)
                    if riscritti:
                        verifica = with_system_tail(verifica, riscritti)
                risposta = with_system_tail(risposta, f"[dedalo check]\n{verifica}")
                if not guardia_uscita.scritto_non_eseguito("dedalo"):
                    break
            if guardia_uscita.scritto_non_eseguito("dedalo"):
                codice_non_verificato = True
                guardia_uscita.scatto("router.codice_non_verificato_avviso")
                risposta = with_system_tail(
                    risposta, "[engine] code NOT VERIFIED: no execution recorded.",
                )
        if _dedalo_scrive_prompt_acceso() and nome.casefold() == "demiurgo":
            letto = _leggi_risposta_prompt_dedalo(risposta, "dedalo")
            if letto.prompt:
                prompt_scelto = letto.prompt
                prompt_dedalo_corrente = prompt_scelto
                strumenti_dedalo_correnti = letto.strumenti
                strumenti_testo = ", ".join(strumenti_dedalo_correnti) or "nessuno"
                prompt_c = _unisci(
                    prompt_c or _REGOLE_FASE_C,
                    (
                        f"[demiurgo] prompt dato a dedalo "
                        f"({len(prompt_dedalo_corrente)} caratteri), strumenti: {strumenti_testo}"
                    ),
                    separatore,
                )
                turno.pota("C", prompt_c)
                coda.appendleft(("dedalo", ("demiurgo", "")))
                continue
        # Anche un daimon che tocca gli strumenti di un altro e chiude senza
        # consegna gli stava passando il lavoro (external-task del 30/09: il demiurgo
        # prova stato_progetto di dedalo e si ferma li').
        risposta = _forza_passo_al_padrone(
            (provenienza[1] if provenienza else "").strip() or richiesta,
            risposta, [chi for chi in rimandi_c if chi != nome and chi in daimon_disponibili],
        )
        domanda = _chiedo(risposta) if cappello_c is not None else None
        # Dopo un tool in errore in un piano, CHIEDO non deve uscire prima del
        # Ciclope: il giudice del fallimento e' lui; se dice
        # NON_CE_LA_FACCIAMO chiedera' lui alla persona.
        if (
            domanda is not None
            and guardia_uscita.ultimo_daimon_fallito(nome)
            and (piano or _PIANO_ESPLICITO.search(richiesta)
                 or ciclo.leggi_piano(risposta))
        ):
            logger.warning(
                    "ASK ignored (tool failed in plan, before the Cyclops): %s",
                domanda,
            )
            guardia_uscita.scatto("router.ask_ignorato_tool_fallito_in_piano")
            domanda = None
        if domanda is not None:
            if chiarimento_chiesto:
                guardia_uscita.scatto("router.ask_ignorato_gia_usato")
                logger.warning(
                    "ASK ignored (already used in this turn): %s",
                    domanda,
                )
            else:
                from kairos.core.kairos_agent import PausaGuscio

                raise TurnoInterrotto(
                    PausaGuscio(
                        domanda,
                        system=prompt_daimon,
                        istruzione=_compito(ruolo_daimon, istruzione_daimon),
                        nome=f"C:{nome}",
                    ),
                    StatoTurno(
                        prompt_c=prompt_c,
                        eseguiti=list(eseguiti),
                        pendenti=[(nome, provenienza), *coda],
                        orientamento_fatto=orientamento_fatto,
                        chiarimento_chiesto=True,
                    ),
                )
        eseguiti.append(nome)
        nomi_eseguiti.add(nome)
        if nome.casefold() == "dedalo" and guardia_uscita.stato_estensioni().get("progetti_inizio_turno"):
            guardia_uscita.scatto("router.archivia_prove_dedalo")
            from kairos.extensions.daimones.core.dedalo.dedalo import archivia_prove_del_turno

            archivia_prove_del_turno(richiesta)
        guardia_uscita.registra_daimon(nome, risposta)
        nessuno_strumento_riuscito = (
            guardia_uscita.ultimo_daimon_senza_strumenti_riusciti(nome)
        )
        _, consegna = _separa_consegna(risposta)
        # Un daimon che lavora con gli strumenti e non ne chiama nessuno ha
        # solo DESCRITTO il lavoro (external-task del 30/09: «Ho implementato recite»
        # senza una sola chiamata, e il file restava lo stub). Un piano invece
        # e' il risultato del passo: scriverlo non chiede strumenti.
        # Alla ripresa dopo una domanda («confermo?» — «no») rispondere senza
        # strumenti e' giusto: rifarlo spingerebbe a fare cio' che la persona ha
        # rifiutato (review cloud 01/10, D9).
        # Proposta 4, PIANI_TRACCE_2026-10-01: anche chi passa il lavoro A SE
        # STESSO senza strumenti l'ha solo descritto. Labirinto B2 `-23`: Dedalo
        # «ho creato il progetto… PASSO A dedalo: esegui lo script» con zero
        # chiamate, e il progetto non esisteva; `-3`: il Demiurgo «PASSO A
        # demiurgo» per 7 giri. Passarlo a un ALTRO daimon resta una delega.
        fatto_a_parole = (
            (consegna is None or _risolvi_daimon(consegna[0], indice) == nome)
            and not guscio_ripreso
            and not ciclo.leggi_piano(risposta)
            and _lavora_con_strumenti(nome)
            and (guardia_uscita.ultimo_daimon_senza_strumenti(nome)
                 or _codice_solo_a_parole(nome, risposta))
        )
        # Annuncio senza lavoro (R8b): nessuno strumento di scrittura, nessun file
        # scritto ne' consegnato — anche a zero tool call (prima risposta). Una
        # ripresa per run, col fatto in fondo al compito, PRIMA che il Demiurgo
        # giudichi una consegna che non c'e'. Ha priorita' su fatto_a_parole (che
        # altrimenti arriva dopo il Demiurgo e con un altro messaggio). Solo se
        # finish=stop e la run non e' chiusa per ripetizione: length e anti-loop
        # non aprono una seconda richiesta, ne' via [engine] ne' via fatto_a_parole
        # (24/11 b). Il registro non lo conserva: in C resta solo cio' che il
        # passo ha prodotto (R7).
        ripresa_di_annuncio = nome in annuncio_in_ripresa
        annuncio_in_ripresa.discard(nome)
        if (
            not ripresa_di_annuncio
            and not guscio_ripreso
            and (consegna is None or _risolvi_daimon(consegna[0], indice) == nome)
            and not ciclo.leggi_piano(risposta)
            # corsa fermata dal motore: decidono le regole della gara, (b) non la guarda
            and guardia_uscita.ultimo_finish_reason(nome) != "fermata"
            and _annuncio_senza_lavoro(nome, risposta, richiesta)
        ):
            if (
                guardia_uscita.ultimo_finish_reason(nome) == "stop"
                and not guardia_uscita.ultimo_chiuso_per_ripetizione(nome)
            ):
                logger.info("R8b: %s chiude senza aver scritto file, una ripresa", nome)
                annuncio_in_ripresa.add(nome)
                guardia_uscita.scatto("router.annuncio_senza_lavoro_ripresa", nome)
                # una sola ripresa totale: non accumulare anche i rifacimenti a_parole
                rifatti_a_parole[nome] = RIFACIMENTI_A_PAROLE
                da_rifare.add(nome)
                da_riaprire[nome] = guardia_uscita.FATTO_NESSUN_FILE_SCRITTO
                eseguiti.pop()
                coda.appendleft((nome, provenienza))
                continue
            guardia_uscita.scatto("router.annuncio_senza_lavoro_chiude", nome)
            # length / ripetizione: chiudi, niente seconda richiesta a Dedalo
            rifatti_a_parole[nome] = RIFACIMENTI_A_PAROLE
        passo_fallito = (
            guardia_uscita.ultimo_daimon_fallito(nome)
            or nessuno_strumento_riuscito
            or fatto_a_parole
        )
        risposta_registro = ciclo.per_il_registro(risposta)
        if fatto_a_parole:
            guardia_uscita.scatto("router.fatto_a_parole_registro_vuoto", nome)
            # Il registro conserva il fatto meccanico, non la soluzione che
            # il daimon ha dichiarato senza svolgere il lavoro (R8b).
            risposta_registro = ""
        riassunto_ripresa = (
            _estrai_riassunto(risposta) if guscio_ripreso else None
        )
        if guscio_ripreso:
            risposta_registro = _senza_marcatore_interno(risposta)
        # Scatola nera 02/10, external-task: il tramite che passa senza piano la
        # richiesta dell'orientamento doveva copiarla alla lettera, e in 34
        # passaggi su 109 la parafrasava (house: righe fuse in una stringa);
        # parafrasi 0 verdi su 8, alla lettera 26 su 64. La richiesta il motore
        # ce l'ha (R8): al destinatario va quella, e la parafrasi non resta
        # nemmeno nel registro, dove Dedalo la leggerebbe lo stesso.
        passaggio_alla_lettera = False
        if (consegna is not None and not piano and not ciclo.leggi_piano(risposta)
                and provenienza is not None and richiesta
                and not dedalo_fresco_prima_scartato):
            from kairos.core import registries

            destinatario_passo = _risolvi_daimon(consegna[0], indice)
            try:
                tramite_passo = registries.get_daimon(destinatario_passo).tramite
            except KeyError:
                tramite_passo = None
            if (destinatario_passo and tramite_passo == nome
                    and (destinatario_passo not in nomi_eseguiti
                         or guardia_uscita.ultimo_daimon_senza_strumenti(destinatario_passo))):
                guardia_uscita.scatto("router.passaggio_alla_lettera", destinatario_passo)
                passaggio_alla_lettera = True
                risposta_registro = (f"HANDOFF {model_daimon_name(destinatario_passo)}: the user's "
                                     "request, word for word.")
        # Dopo una bozza verificata e respinta il tramite sta correggendo il tiro,
        # non parafrasando la richiesta iniziale. La sua diagnosi deve arrivare
        # allo specialista insieme alla richiesta letterale e alla verifica.
        if consegna is not None and dedalo_fresco_prima_scartato:
            logger.info("Conservata la consegna dopo la verifica della bozza ripristinata")
        etichetta_contributo = f"[{model_daimon_name(nome)}]"
        if nessuno_strumento_riuscito:
            guardia_uscita.scatto("router.etichetta_strumenti_falliti", nome)
            etichetta_contributo += f" {ciclo.ETICHETTA_STRUMENTI_FALLITI}"
        elif fatto_a_parole:
            etichetta_contributo += (
                f" {ciclo.ETICHETTA_SENZA_STRUMENTI}"
            )
        contributo = etichetta_contributo
        if risposta_registro.strip():
            contributo += f" {risposta_registro.strip()}"
        if giudica_ciclo and not piano:
            # ⭐ Il piano NASCE qui: il primo daimon chiamato si accorge che il
            # lavoro e' grosso e lo lascia come proprio risultato di ciclo
            # (§2-quinquies). Va letto PRIMA di marcare il contributo, o il
            # risultato in cui il piano nasce resterebbe l'unico senza
            # marcatore — e il Ciclope non lo vedrebbe mai.
            piano = ciclo.leggi_piano(risposta_registro)
            if piano and rivedi_piano is not None:
                # Arianna accoda al prompt appena calcolato: stesso prefisso fino
                # al piano, quindi il provider puo' riusare la KV-cache.
                try:
                    rivisto = rivedi_piano(
                        with_system_tail(prompt_daimon, risposta_registro),
                        piano,
                    ).strip()
                except Exception:
                    logger.warning("Arianna fallito: tengo il piano originale", exc_info=True)
                    rivisto = ""
                if rivisto and rivisto.upper() != "INVARIATO":
                    guardia_uscita.scatto("router.piano_rivisto_arianna")
                    if rivisto.startswith(ciclo.MARCATORE_PIANO):
                        rivisto = rivisto[len(ciclo.MARCATORE_PIANO):].lstrip("\n")
                    posizione = risposta_registro.rfind(ciclo.MARCATORE_PIANO)
                    risposta_registro = (
                        risposta_registro[:posizione + len(ciclo.MARCATORE_PIANO)]
                        + "\n" + rivisto
                    )
                    risposta = risposta_registro
                    piano = ciclo.leggi_piano(risposta_registro)
                    contributo = f"{etichetta_contributo} {risposta_registro.strip()}"
        if piano:
            # Il marcatore serve a due lettori diversi: il daimon del prossimo
            # ciclo, che deve distinguere la storia dai comandi, e il Ciclope,
            # che da qui ricava i risultati dall'ultimo passaggio. Il nome del
            # daimon resta dentro: D lo usa per dire chi ha fatto cosa.
            numero = len(ciclo.risultati(prompt_c or "")) + 1
            contributo = (f"{ciclo.MARCATORE_RISULTATO.format(n=numero)}\n"
                          f"{contributo}")
        prompt_c = _unisci(
            prompt_c if prompt_c is not None else _REGOLE_FASE_C,
            contributo,
            separatore,
        )
        turno.pota("C", prompt_c)
        if nome.casefold() == "demiurgo":
            # Confine di rollback di R6b: risultato del demiurgo incluso,
            # qualunque lavoro successivo escluso.
            dopo_demiurgo = (prompt_c, list(eseguiti))
        if nome.casefold() == "dedalo":
            tempo_dedalo.registra_ciclo(inizio_ciclo_dedalo)
            if (
                not piano
                and "demiurgo" in daimon_disponibili
                and (_dedalo_scrive_prompt_acceso() or config.DEMIURGO_CORREGGE_DEDALO)
                and client_tools.protected()
                and new_approach.observe_cycle()
            ):
                if ferma_per_tempo():
                    break
                # Dedalo owns construction choices (§0.1); the engine only routes facts.
                # Reuse the exact completed conversation, including tool messages (R11).
                last_messages = gusci.ULTIMA_CHIAMATA_DAIMON.get()
                if last_messages:
                    prosecuzioni["C:dedalo"] = (prompt_daimon, last_messages)

                def ask_new_approach(instruction: str) -> str:
                    state = guardia_uscita.stato_estensioni()
                    previous = state.get("dedalo_approach_continuation", False)
                    state["dedalo_approach_continuation"] = True
                    try:
                        return esegui_fase(
                            prompt_daimon, instruction, "C:dedalo",
                            strumenti=strumenti_fresco if dedalo_prompt_fresco else (),
                            testa_nuda=dedalo_prompt_fresco,
                            max_tokens=_MAX_TOKENS_DEDALO_FRESCO,
                        )
                    finally:
                        state["dedalo_approach_continuation"] = previous

                approach = new_approach.request(ask_new_approach)
                cicli_dedalo += 1
                storia_cicli_dedalo.append(
                    f"dedalo cycle {cicli_dedalo} — no successful write; {approach or new_approach.stop_reason}"
                )
                if not approach:
                    guardia_uscita.registra_fermata("dedalo")
                    prompt_c = _unisci(
                        prompt_c,
                        f"[dedalo] stop: {_STOP_NUOVA_STRADA}.\n"
                        f"SUMMARY: {new_approach.stop_reason}; work incomplete, no successful write.",
                        separatore,
                    )
                    turno.pota("C", prompt_c)
                    coda.clear()
                    break
                da_rifare.add(nome)
                da_riaprire[nome] = approach + "\nCarry out this approach and report the actual result."
                coda.appendleft((nome, ("demiurgo", approach)))
                continue
        if (
            _dedalo_scrive_prompt_acceso()
            and nome.casefold() == "dedalo"
            and "demiurgo" in daimon_disponibili
            and bool(prompt_dedalo_corrente)
            and not piano
        ):
            cicli_dedalo += 1
            segnale, firma_segnale = guardia_uscita.segnali_daimon(nome)
            from kairos.extensions.daimones.core.demiurgo.gate_fatto import integra_segnale_esempi

            segnale, firma_segnale = integra_segnale_esempi(richiesta, segnale, firma_segnale)
            segnale_fine_ciclo_dedalo = segnale
            storia_cicli_dedalo.append(
                f"dedalo cycle {cicli_dedalo} — prompt: {prompt_dedalo_corrente[:300]}\n"
                f"signal: {segnale[:600]}"
            )
            if firma_segnale in segnali_dedalo_visti and ferma_per_tempo():
                break
            # 08/10 (l'admin): le regole del ciclo (segnale ripetuto, tetto di cicli)
            # non fermano da sole: chiamano il Ciclope, che decide se c'e' ancora
            # una strada. Senza Ciclope (giudica_ciclo assente) vale la regola.
            regola_ciclo = (
                _STOP_SEGNALE_RIPETUTO
                if firma_segnale in segnali_dedalo_visti
                else _STOP_TETTO_CICLI
                if not tempo_dedalo.secondi and cicli_dedalo >= _tetto_cicli_dedalo(richiesta) else ""
            )
            if (regola_ciclo and strade_v2 is not None and strade_v2.attiva is not None
                    and strade_v2.restano() and not strade_v2.migliora(segnale)):
                # Fine cicli senza successo: se restano strade il motore cambia strada
                # (e torna allo snapshot) invece di fermarsi.
                regola_ciclo = ""
                guardia_uscita.scatto("router.strade_v2_cambia_invece_di_fermarsi")
            if not client_tools.protected():
                regola_ciclo = ""
            if regola_ciclo:
                continua = False
                if giudica_ciclo is not None and (
                    (tempo_dedalo.secondi and not tempo_dedalo.motivo_stop())
                    or (not tempo_dedalo.secondi and cicli_dedalo < 5)
                ):
                    from kairos.extensions.observability import inferenze

                    risultati_cicli = storia_cicli_dedalo
                    if tempo_dedalo.secondi and firma_segnale in segnali_dedalo_visti:
                        # Come nel correttivo storico: giudica il segnale attuale.
                        # La storia intera attiverebbe la regola sulle parafrasi
                        # del Ciclope prima che il modello possa valutare altre strade.
                        guardia_uscita.scatto("router.dedalo_regola_segnale_ripetuto_ciclope")
                        risultati_cicli = [segnale]
                    with inferenze.etichetta("ciclope", ciclo_n=cicli_dedalo):
                        verdetto_cicli = giudica_ciclo(
                            f"GOAL: {richiesta[:1500]}\nRULE TRIGGERED: {regola_ciclo}",
                            risultati_cicli,
                        )
                    continua = verdetto_cicli is not None and verdetto_cicli.uscita == ciclo.AVANZA
                    if verdetto_cicli is not None:
                        prompt_c = _unisci(
                            prompt_c,
                            f"[ciclope] {regola_ciclo}: {verdetto_cicli.uscita} — {verdetto_cicli.motivo}",
                            separatore,
                        )
                    turno.pota("C", prompt_c)
                if not continua and not rejected_check_has_budget():
                    # Perche' il Ciclope non ha deciso (27/11: nelle gare non risultava mai chiamato).
                    guardia_uscita.scatto("router.dedalo_stop_regola_ciclo", (
                        f"{regola_ciclo} | ciclope={giudica_ciclo is not None} tempo={tempo_dedalo.secondi:.0f} "
                        f"stop_tempo={tempo_dedalo.motivo_stop()!r} cicli={cicli_dedalo} "
                        f"trascorsi={time.monotonic() - tempo_dedalo.inizio:.0f} durate={[round(d) for d in tempo_dedalo.durate]}"))
                    guardia_uscita.registra_fermata("dedalo")
                    prompt_c = _unisci(
                        prompt_c,
                        f"[demiurgo] stop: {regola_ciclo}.\nSUMMARY: {regola_ciclo}.",
                        separatore,
                    )
                    turno.pota("C", prompt_c)
                    coda.clear()
                    break
            segnali_dedalo_visti.add(firma_segnale)
            risultato = f"{risposta_registro.strip()}\n\n{segnale}".strip()
            prompt_precedente = prompt_dedalo_corrente
            prompt_dedalo_corrente = ""
            strumenti_dedalo_correnti = ()
            riprova_dedalo = (
                not stesura_consegnata and prepara_prompt_dedalo(prompt_precedente, risultato)
            )
            # Prompt generation failure or a local-check stop cannot accept a rejection.
            if not riprova_dedalo and rejected_check_has_budget():
                prompt_dedalo_corrente = prompt_precedente or _prompt_dedalo_codice("")
                strumenti_dedalo_correnti = tuple(_strumenti_manifest("dedalo"))
                riprova_dedalo = True
            if riprova_dedalo:
                from kairos.extensions.observability import dedalo_esecuzioni

                motivo_riavvio_dedalo = dedalo_esecuzioni.verdetto_non_fatto()
            else:
                motivo_riavvio_dedalo = None
            if riprova_dedalo and strade_v2 is not None and strade_v2.attiva is not None:
                guardia_uscita.scatto("router.dedalo_riprova_strade_v2")
                decisione_v2 = strade_v2.chiudi(
                    segnale, lambda: _strade_v2_ripristina(strade_v2.snapshot or {}),
                )
                _strade_v2_log(
                    "fine", strade_v2, decisione=decisione_v2,
                    misura=list(_strade_v2_misura(segnale)),
                )
                # Tornato allo snapshot, gli errori veri sono quelli di prima del giro.
                strade_dedalo_errori = risultato if decisione_v2 == "resta" else strade_v2.errori
                da_rifare.add(nome)
                coda.appendleft((nome, ("demiurgo", "")))
                continue
            if riprova_dedalo:
                guardia_uscita.scatto("router.dedalo_riprova_dopo_verifica")
                strade_dedalo_errori = risultato
                if strade_dedalo_correnti:
                    strada_usata = strade_dedalo_correnti.pop(0)
                    strade_dedalo_tentate.append((strada_usata.testo, risultato))
                da_rifare.add(nome)
                coda.appendleft((nome, ("demiurgo", "")))
                continue
            if not riprova_dedalo:
                strade_dedalo_errori = ""
            coda.clear()
            break
        if (
            getattr(config, "DEMIURGO_CORREGGE_DEDALO", False)
            and nome.casefold() == "dedalo"
            and "demiurgo" in daimon_disponibili
            and not piano
        ):
            cicli_dedalo += 1
            segnale, firma_segnale = guardia_uscita.segnali_daimon(nome)
            from kairos.extensions.daimones.core.demiurgo.gate_fatto import integra_segnale_esempi

            segnale, firma_segnale = integra_segnale_esempi(richiesta, segnale, firma_segnale)
            segnale_fine_ciclo_dedalo = segnale
            if firma_segnale in segnali_dedalo_visti and ferma_per_tempo():
                break
            continua_ciclope = False
            if (firma_segnale in segnali_dedalo_visti and tempo_dedalo.secondi
                    and not tempo_dedalo.motivo_stop() and giudica_ciclo is not None):
                guardia_uscita.scatto("router.dedalo_segnale_ripetuto_ciclope")
                verdetto_cicli = giudica_ciclo(richiesta, [segnale])
                continua_ciclope = verdetto_cicli is not None and verdetto_cicli.uscita == ciclo.AVANZA
                if verdetto_cicli is not None:
                    prompt_c = _unisci(
                        prompt_c, f"[ciclope] {verdetto_cicli.uscita} — {verdetto_cicli.motivo}", separatore,
                    )
                turno.pota("C", prompt_c)
            # Lo stop del correttivo non anticipa i rifacimenti R8b: senza
            # strumenti il segnale si ripete proprio perché nulla è girato.
            if client_tools.protected() and firma_segnale in segnali_dedalo_visti and not continua_ciclope and not rejected_check_has_budget() and not (
                fatto_a_parole
                and rifatti_a_parole.get(nome, 0) < RIFACIMENTI_A_PAROLE
            ):
                guardia_uscita.registra_fermata("dedalo")
                guardia_uscita.scatto("router.dedalo_stop_segnale_ripetuto")
                prompt_c = _unisci(
                    prompt_c,
                    f"[demiurgo] stop: {_STOP_SEGNALE_RIPETUTO}.\n"
                    "SUMMARY: Dedalo's work produced no new signal.",
                    separatore,
                )
                turno.pota("C", prompt_c)
                coda.clear()
                break
            segnali_dedalo_visti.add(firma_segnale)
            # Compito lungo (tempo concesso >= 1 h, solo con KAIROS_METODO_E5): ogni consegna passa dal verdetto.
            lungo = _tetto_cicli_dedalo(richiesta) > 3
            dubbio, differenze = _metodo_e5_segnali(
                segnale, f"{risposta_registro or ''}\n{risposta or ''}", dubbi_rimandati, lungo)
            # D3 (22/12): a clean signal after a rejection is newer work the old verdict never saw.
            from kairos.extensions.observability import dedalo_esecuzioni as _esecuzioni

            # The request-command order is closed only by the record or by a new judgement, never by
            # a clean signal alone: with no budget left for that judgement the rejection stands.
            ordine_aperto = _esecuzioni.verdetto_non_fatto() is not None and _request_command_order_open(richiesta)
            rifiuto_superato = (None if _segnale_chiede_correzione(segnale) or ordine_aperto
                                else _esecuzioni.verdetto_corrente())
            if (_segnale_chiede_correzione(segnale) or ordine_aperto or dubbio or differenze or lungo) and (
                tempo_dedalo.secondi or cicli_dedalo < _tetto_cicli_dedalo(richiesta)
            ):
                if client_tools.protected() and not (dubbio or differenze or lungo) and _salta_verifica_demiurgo_locale(segnale):
                    guardia_uscita.scatto("router.verifica_locale_assente_stop")
                    prompt_c = _unisci(
                        prompt_c,
                        _VERIFICA_LOCALE_ASSENTE,
                        separatore,
                    )
                    turno.pota("C", prompt_c)
                    coda.clear()
                    break
                prompt_demiurgo = daimon_disponibili["demiurgo"]
                system_demiurgo = (
                    system_fase(variabili=(prompt_c,))
                    if coda_volatile is not None
                    else with_system_tail(turno.prefisso_stabile(), prompt_c)
                )
                verdetto_grezzo, verdetto = verifica_con_demiurgo(system_demiurgo, segnale)
                if verdetto.esito not in _ESITI_VERDETTO and not fatto_a_parole and verdetto.compito:
                    # Unreadable OUTCOME but a written DEDALO_TASK: hand that task, as with a bridge.
                    guardia_uscita.scatto("router.verdetto_illeggibile_compito_tenuto")
                    verdetto = _VerdettoDedalo(
                        "NON FATTO", verdetto.segnale, _MOTIVO_VERDETTO_MANCANTE, verdetto.compito)
                # Un verdetto illeggibile non puo' saltare la ripresa prevista
                # quando il registro prova che il lavoro e' stato solo descritto.
                if verdetto.esito not in _ESITI_VERDETTO and not fatto_a_parole:
                    guardia_uscita.scatto("router.verdetto_demiurgo_illeggibile_stop")
                    _ricorda_verdetto("NON FATTO", "unreadable verdict: work written, not verified")
                    prompt_c = _unisci(
                        prompt_c,
                        "[engine] demiurgo check unreadable: work written, not verified.",
                        separatore,
                    )
                    turno.pota("C", prompt_c)
                    if rejected_check_has_budget():
                        da_rifare.add(nome)
                        coda.appendleft((nome, ("demiurgo", "unreadable verdict: work written, not verified")))
                        continue
                    coda.clear()
                    break
                if verdetto.esito not in _ESITI_VERDETTO:
                    verdetto = _VerdettoDedalo("", segnale, "", "")
                guardia_uscita.registra_daimon("demiurgo", verdetto_grezzo)
                if verdetto.esito == "FATTO" and "execution verification: UNVERIFIED" in segnale:
                    guardia_uscita.scatto("router.verdetto_fatto_respinto_non_verificato")
                    verdetto = _VerdettoDedalo(
                        esito="NON FATTO", segnale=segnale, ipotesi="check not run on the delivery",
                        compito=f"{segnale}\n\n{_CONTRATTO_PROVA}",
                    )
                if verdetto.esito == "FATTO" and differenze:
                    guardia_uscita.scatto("router.verdetto_fatto_respinto_differenze")
                    verdetto = _VerdettoDedalo(
                        esito="NON FATTO", segnale=segnale, ipotesi="the check prints differences",
                        compito="\n\n".join(filter(None, (_STUDIA_ECCEZIONE, _CERCA_FUORI if lungo else "", segnale))),
                    )
                if verdetto.esito == "FATTO" and dubbio:
                    guardia_uscita.scatto("router.verdetto_fatto_respinto_dubbi")
                    dubbi_rimandati = True
                    verdetto = _VerdettoDedalo(
                        esito="NON FATTO", segnale=segnale, ipotesi="delivery with declared doubts",
                        compito="\n\n".join(filter(None, (_RIVEDI_DUBBI, _CERCA_FUORI if lungo else "", segnale))),
                    )
                if verdetto.esito == "FATTO" and _segnale_api_cambiata(segnale):
                    guardia_uscita.scatto("router.verdetto_fatto_respinto_api_cambiata")
                    verdetto = _VerdettoDedalo(
                        esito="NON FATTO",
                        segnale=verdetto.segnale,
                        ipotesi=verdetto.ipotesi,
                        compito=(
                            "The mechanical check reports APIs or names changed "
                            "without being asked. Start again from the changed file, "
                            "keep the existing signatures and names given in the SIGNAL, "
                            "and fix only the requested behaviour.\n\n"
                            f"{segnale}"
                        ),
                    )
                if verdetto.esito == "FATTO":
                    from kairos.extensions.daimones.core.demiurgo.gate_fatto import (
                        valuta_gate_fatto,
                    )

                    rifiuto_gate = valuta_gate_fatto(
                        richiesta, segnale=segnale,
                        controlla_api=getattr(config, "DEMIURGO_GATE_FATTO", False),
                    )
                    if rifiuto_gate:
                        guardia_uscita.scatto("router.verdetto_fatto_respinto_gate_fatto")
                        verdetto = _VerdettoDedalo(
                            esito="NON FATTO",
                            segnale=verdetto.segnale,
                            ipotesi=verdetto.ipotesi,
                            compito=(
                                f"DONE rejected by the gate: {rifiuto_gate}. "
                                "Align the delivered check and header, then run the test again.\n\n"
                                f"{segnale}"
                            ),
                        )
                if verdetto.esito == "FATTO" and "local checks unverified:" in segnale.casefold():
                    valori = _valori_local_checks_non_fondati(segnale)
                    gate = _gate_fatto_daimon(
                        richiesta=richiesta,
                        segnale=segnale,
                        valori=valori,
                    )
                    if not gate.get("fondato", True):
                        guardia_uscita.scatto("router.verdetto_fatto_respinto_gate_non_fondato")
                        dettaglio = str(gate.get("dettaglio") or "")
                        fatto = str(gate.get("fatto") or "")
                        motivo_gate = _unisci(_VERIFICA_NON_FONDATA, fatto, "\n")
                        if client_tools.protected() and gate.get("stop"):
                            guardia_uscita.registra_fermata("dedalo")
                            prompt_c = _unisci(
                                _unisci(
                                    prompt_c,
                                    "[engine] DONE rejected: " + motivo_gate,
                                    separatore,
                                ),
                                f"[demiurgo] stop: {_VERIFICA_NON_FONDATA}.\n"
                                "SUMMARY: unsupported verification.",
                                separatore,
                            )
                            turno.pota("C", prompt_c)
                        verdetto = _VerdettoDedalo(
                            esito="NON FATTO",
                            segnale=verdetto.segnale,
                            ipotesi=_VERIFICA_NON_FONDATA,
                            compito="" if client_tools.protected() and gate.get("stop") else (
                                "DONE rejected by the engine: "
                                + motivo_gate
                                + (f"\nDecision: {dettaglio}" if dettaglio else "")
                                + "\n\n"
                                + segnale
                            ),
                        )
                # Publish only after every engine gate has settled the verdict.
                prompt_c = _unisci(
                    prompt_c,
                    f"[demiurgo] {_verdict_for_material(verdetto_grezzo, verdetto.esito)}",
                    separatore,
                )
                turno.pota("C", prompt_c)
                _ricorda_verdetto(verdetto.esito, verdetto.ipotesi)
                if (
                    verdetto.esito != "FATTO"
                    and not rejected_check_has_budget()
                    and _non_verificabile_locale_da_solo(
                        segnale,
                        "\n".join((verdetto.segnale, verdetto.ipotesi, verdetto.compito)),
                    )
                ):
                    guardia_uscita.scatto("router.verifica_locale_assente_dopo_verdetto")
                    prompt_c = _unisci(
                        prompt_c,
                        _VERIFICA_LOCALE_ASSENTE,
                        separatore,
                    )
                    turno.pota("C", prompt_c)
                    coda.clear()
                    break
                if verdetto.esito == "FATTO":
                    if guardia_uscita.scritto_non_eseguito(nome):
                        riaperto_non_eseguito = True
                    if _chiude_senza_scritture(nome):
                        riaperto_senza_scritture = True
                if verdetto.esito != "FATTO" and (verdetto.compito or rejected_check_has_budget()):
                    guardia_uscita.scatto("router.verdetto_non_fatto_rifa_dedalo")
                    if not verdetto.compito:
                        verdetto = dataclasses.replace(
                            verdetto, compito="[engine] previous verdict: NOT DONE\n" + verdetto.ipotesi,
                        )
                    if lungo and cicli_dedalo >= 2 and _CERCA_FUORI not in verdetto.compito:
                        guardia_uscita.scatto("router.cerca_fuori_aggiunto")
                        verdetto = dataclasses.replace(verdetto, compito=f"{verdetto.compito}\n\n{_CERCA_FUORI}")
                    da_rifare.add(nome)
                    coda.appendleft((nome, ("demiurgo", verdetto.compito)))
                    continue
        # Il piano si rilegge a ogni giro: nasce qui (un daimon si accorge che
        # il lavoro e' grosso) e puo' cambiare, perche' un piano nuovo si
        # ACCODA e vale l'ultimo. Il passato non si tocca mai.
        piano = ciclo.leggi_piano(prompt_c) if giudica_ciclo else ""
        _avvisa_se_oltre_tetto(turno, tetto_token)

        # Lavoro solo descritto: lo stesso daimon lo rifa', una volta, con la
        # riga «NON e' stato fatto» davanti nel registro. Non conta come passo
        # eseguito, o il piano salterebbe il passo dopo. Due rifacimenti: a
        # temperatura 0.7 la risposta a parole torna in circa 1 caso su 4, quindi
        # due di fila (19/10: Dedalo a parole due volte, il file
        # restava lo stub) sono rari ma non un limite del modello.
        if fatto_a_parole and rifatti_a_parole.get(nome, 0) < RIFACIMENTI_A_PAROLE:
            guardia_uscita.scatto("router.fatto_a_parole_rifa", nome)
            rifatti_a_parole[nome] = rifatti_a_parole.get(nome, 0) + 1
            da_rifare.add(nome)
            if getattr(config, "DEMIURGO_CORREGGE_DEDALO", False):  # R13: il fatto nel compito
                da_riaprire[nome] = (
                    f"{ciclo.ETICHETTA_SENZA_STRUMENTI} "
                    "Now actually use one of your tools, or say that you cannot."
                )
            eseguiti.pop()
            coda.appendleft((nome, provenienza))
            continue

        if fatto_a_parole and not piano:
            from kairos.core import registries

            # Esaurito il tramite, resta il lavoro da commissionare. Il
            # manifest identifica lo specialista: nessuna scelta dal testo
            # della domanda o dalla prosa non verificata del tramite.
            specialisti = [
                chi for chi in daimon_disponibili
                if chi not in nomi_eseguiti
                and chi in registries.daimon_names()
                and registries.get_daimon(chi).tramite == nome
            ]
            if len(specialisti) == 1:
                guardia_uscita.scatto("router.fatto_a_parole_passa_specialista")
                consegna = (specialisti[0], richiesta)
                passaggio_alla_lettera = True

        # Se una scrittura vera e' stata poi annullata, il risultato non puo'
        # chiudere il turno. Un solo secondo tentativo globale evita cicli. Le
        # sole letture non entrano qui: deve risultare usato uno strumento che
        # il manifest dichiara di scrittura.
        if not riaperto_senza_scritture and _chiude_senza_scritture(nome):
            guardia_uscita.scatto("router.chiude_senza_scritture_riapre", nome)
            riaperto_senza_scritture = True
            da_rifare.add(nome)
            da_riaprire[nome] = guardia_uscita.FATTO_NESSUN_FILE_MODIFICATO
            eseguiti.pop()
            coda.appendleft((nome, provenienza))
            continue

        # Scritto e mai eseguito: stesso meccanismo, una volta per turno. Se il
        # daimon non puo' lanciare niente, glielo si lascia dire nel risultato.
        if not riaperto_non_eseguito and guardia_uscita.scritto_non_eseguito(nome):
            guardia_uscita.scatto("router.scritto_non_eseguito_riapre", nome)
            riaperto_non_eseguito = True
            da_rifare.add(nome)
            da_riaprire[nome] = guardia_uscita.FATTO_SCRITTO_NON_ESEGUITO
            eseguiti.pop()
            coda.appendleft((nome, provenienza))
            continue

        # Un artefatto consegnato e' gia' il risultato finale del turno: il
        # segnale viene dal contesto, senza legare il core a un daimon o tool.
        if lavoro_consegnato is not None and lavoro_consegnato():
            guardia_uscita.scatto("router.lavoro_consegnato_chiude")
            consegna_finale = True
            coda.clear()
            break

        if consegna is not None:
            destinatario_grezzo, istruzione = consegna
            destinatario = _risolvi_daimon(destinatario_grezzo, indice)
            if destinatario is None:
                guardia_uscita.scatto("router.destinatario_sconosciuto_scartato")
                logger.warning(
                    "Daimon destinatario sconosciuto: %s",
                    destinatario_grezzo,
                )
            elif (
                client_tools.protected() and destinatario in nomi_eseguiti and not piano
                and not (destinatario not in riconsegnati
                         and _scrittore_a_mani_vuote(destinatario))
            ):
                guardia_uscita.scatto("router.consegna_ignorata_destinatario_gia_eseguito", destinatario)
                logger.warning(
                    "Consegna ignorata: daimon %s già eseguito",
                    destinatario,
                )
            else:
                if passaggio_alla_lettera:
                    # La richiesta sta gia' nel materiale: si rimanda, non si
                    # ricopia (regola b790c94b, la cache non la ricalcola).
                    istruzione = ("the user's request: the one in the material "
                                  "above, word for word.")
                coda.append((destinatario, (nome, istruzione)))
        elif piano and not ritorno_finale:
            # ⭐ Il piano nomina chi fa ogni passo («1. ... | navigatore |
            # ...»), ma il motore fidava SOLO nel `PASSO A` scritto a parte:
            # se il modello lo dimentica (misurato il 18/09, turni 43 e 55
            # della corsa 20260918-142536), il piano resta un elenco letto e
            # mai eseguito — zero daimon costruiti pur avendo un piano valido.
            # Qui si legge il passo dal piano stesso.
            #
            # ⚠️ E' un'approssimazione: conta le chiamate fatte finora, non i
            # passi davvero completati, quindi assume che nessuna sia stata
            # una ripetizione. Le ripetizioni volute passano dal `PASSO A`
            # esplicito e da qui non transitano mai.
            passi_piano = ciclo.passi(piano, (*daimon_disponibili, "io"))
            posizione = len(eseguiti) - 1
            if 0 <= posizione < len(passi_piano):
                descrizione, chi_grezzo, criterio = passi_piano[posizione]
                prossimo = (
                    eseguiti[0]
                    if ciclo.e_autore_piano(chi_grezzo) and eseguiti
                    else _risolvi_daimon(chi_grezzo, indice)
                )
                if prossimo is not None:
                    guardia_uscita.scatto("router.piano_senza_passo_a_instrada", prossimo)
                    logger.info(
                        "piano senza PASSO A: instradato al passo %d (%s) dal testo del piano",
                        posizione + 1, prossimo,
                    )
                    coda.append((
                        prossimo,
                        (nome, f"{descrizione} (finito quando: {criterio})"),
                    ))
                else:
                    # Un passo affidato a un daimon che non c'e' (banco_piano
                    # 25/09: «chi: schedulista») faceva finire il ciclo in
                    # silenzio. ponytail: solo il segnale; cosa farne lo decide l'admin.
                    logger.warning(
                        "Passo %d del piano a un daimon sconosciuto: %s",
                        posizione + 1, chi_grezzo,
                    )
            else:
                chi_grezzo = _chi_riceve(piano, eseguiti)
                if chi_grezzo is not None:
                    chi = _risolvi_daimon(chi_grezzo, indice)
                    if chi is None:
                        logger.warning(
                            "Daimon destinatario finale sconosciuto: %s", chi_grezzo
                        )
                    else:
                        guardia_uscita.scatto("router.piano_ritorno_finale", chi)
                        coda.append((chi, (
                            _RITORNO_FINALE,
                            "Receive the complete result, check it and close the work.",
                        )))
        elif not giudica_ciclo and not ritorno_finale:
            # Without the Ciclope no plan is followed step by step: a plan with no HANDOFF would end
            # the turn with nobody at work. It is a handoff to its executors, one for each run of
            # steps of the same executor; the checks after the work stay those of any handoff.
            steps = [(_risolvi_daimon(who, indice), f"{step} (done when: {criterion})")
                     for step, who, criterion in ciclo.passi(
                         ciclo.leggi_piano(risposta), (*daimon_disponibili, "me"))
                     if not ciclo.e_autore_piano(who)]
            for executor, group in itertools.groupby(steps, key=lambda step: step[0]):
                if executor not in (None, nome):
                    guardia_uscita.scatto("router.piano_senza_ciclope_consegna", executor)
                    coda.append((executor, (nome, "\n".join(text for _, text in group))))

    # ⭐ La coda puo' finire senza un altro passaggio: il `while` esce e il
    # controllo prima del PROSSIMO daimon non scatta per l'ultimo risultato.
    # Vale sia per una catena sia per un piano (`A LAVORO FINITO: io`).
    if giudica_ciclo and not consegna_finale:
        tutti = ciclo.risultati(prompt_c or "")
        non_visti = tutti[visti_dal_ciclope:]
        if non_visti:
            from kairos.extensions.observability import inferenze

            with inferenze.etichetta("ciclope", ciclo_n=len(eseguiti)):
                segno = gusci.MATERIALE.set(
                    system_fase(variabili=(prompt_c or "",))
                    if coda_volatile is not None else ""
                )
                try:
                    verdetto = giudica_ciclo(piano, non_visti)
                finally:
                    gusci.MATERIALE.reset(segno)
            visti_dal_ciclope = len(tutti)
            if verdetto is not None and verdetto.uscita == ciclo.NON_CE_LA_FACCIAMO:
                guardia_uscita.scatto("router.ciclope_finale_non_ce_la_facciamo")
                from kairos.core.kairos_agent import PausaGuscio

                raise TurnoInterrotto(
                    PausaGuscio(
                        verdetto.domanda or verdetto.motivo,
                        system=prompt_c or "",
                        istruzione=istruzione_daimon,
                        nome="ciclope",
                    ),
                    StatoTurno(
                        prompt_c=prompt_c,
                        eseguiti=list(eseguiti),
                        pendenti=list(coda),
                        orientamento_fatto=orientamento_fatto,
                        chiarimento_chiesto=True,
                        attende_risposta_ciclope=True,
                    ),
                )

    from kairos.extensions.observability import dedalo_esecuzioni

    # Anche i ritorni allo snapshot fra le strade, non solo la resa a fine lavoro.
    progetti_riportati = list(dict.fromkeys([
        *_resa_pulita(), *(re.split(r"[/\\]", p)[-1] for p in dedalo_esecuzioni.progetti_ripristinati()),
    ]))
    daimon_saltati = [nome for nome, _ in coda]
    if daimon_saltati:
        guardia_uscita.scatto("router.daimon_saltati_tetto", daimon_saltati)
        nomi_saltati = ", ".join(daimon_saltati)
        # ⚠️ Il motivo va detto giusto: dare la colpa al tetto quando a fermare
        # il lavoro e' stato il Ciclope manda a cercare la causa dove non e'.
        motivo_stop = ("il Ciclope: si girava a vuoto" if giri_a_vuoto >= 2
                       else f"max_daimon={max_daimon}")
        logger.warning(
            "%d daimon saltati per %s (%s)",
            len(daimon_saltati),
            motivo_stop,
            nomi_saltati,
        )

    riassunto_finale: str | None = None
    if prompt_c is not None:
        riassunto = riassunto_ripresa or _estrai_riassunto(prompt_c)
        if riassunto is None and coda_volatile is not None:
            # L'admin 01/10: D legge gia' tutti i risultati C, in cache; un
            # riassunto dei riassunti e' una chiamata in piu' e un dato in meno.
            # Per il ripiego (D muto) basta l'ultimo risultato.
            risultati = [r for r in prompt_c.split(separatore) if r.strip()]
            riassunto = risultati[-1] if len(risultati) > 1 else ""
        elif riassunto is None:
            logger.info("Prompt-C senza RIASSUNTO: eseguo una sintesi esplicita")
            try:
                riassunto = esegui_fase(
                    (system_fase(variabili=(prompt_c,))
                     if coda_volatile is not None else turno.prompt()),
                    _ISTRUZIONE_RIASSUNTO,
                    "sintesi",
                ).strip()
            except BaseException as causa:
                raise TurnoInterrotto(
                    causa,
                    StatoTurno(
                        prompt_c,
                        list(eseguiti),
                        list(coda),
                        orientamento_fatto,
                        chiarimento_chiesto,
                    ),
                ) from causa
        riassunto_finale = riassunto
        if coda_volatile is None:
            turno.pota("C", riassunto)

    materiale = sovracontesto
    if prima_risposta:
        materiale = with_system_tail(
            materiale,
            f"[first answer] {prima_risposta}",
        )
    if appunti_orientamento:
        materiale = with_system_tail(
            materiale, f"[notes from whoever read the request] {appunti_orientamento}",
        )
    if daimon_saltati:
        nomi_saltati = ", ".join(daimon_saltati)
        materiale = with_system_tail(
            materiale,
            (
                f"{LAVORO_INCOMPLETO}{len(daimon_saltati)} daimon not run"
                f" out of {len(eseguiti) + len(daimon_saltati)} ({nomi_saltati})]"
            ),
        )
    if progetti_riportati:
        guardia_uscita.scatto("router.d_work_stopped_progetti_ripristinati", progetti_riportati)
        materiale = with_system_tail(
            materiale,
            "[WORK STOPPED: the coding worker was stopped. The project files "
            f"({', '.join(progetti_riportati)}) were restored to the best recorded verified version "
            "or the initial version when no valid checkpoint was available. This does not mean "
            "the task is complete. Report the recorded checks and remaining failures.]",
        )
    # 25/11, banco external-task wordy: due NOT DONE del Demiurgo e D scriveva «Ho corretto… tutti i test passano».
    motivo_non_fatto = dedalo_esecuzioni.verdetto_non_fatto()
    if motivo_non_fatto is not None:
        motivo_non_fatto = _senza_compito(motivo_non_fatto)
        guardia_uscita.scatto("router.d_work_not_confirmed")
        materiale = with_system_tail(
            materiale,
            "[WORK NOT CONFIRMED: the last check of the coding work answered NOT DONE"
            + (f": {motivo_non_fatto.strip()[:400]}" if motivo_non_fatto.strip() else "")
            + ". This does not mean the task is complete. Report what was changed and what remains.]",
        )
    # Materiale variabile in fondo, dopo il cappello stabile della fase D.
    materiale = with_system_tail(materiale, guardia_uscita.blocco())
    voce = (cappello_d if cappello_d is not None
            else with_system_tail(prompt_empatico, _REGOLE_VOCE))
    if coda_volatile is not None:
        # Schema del 30/09: risultati e fatti del turno sono materiale; la voce di
        # D (chi e' Kairos, come parla) e il carattere sono il compito, in fondo.
        # TOKEN_NOTTE: a D non arriva il codice gia' su file (solo path + esito).
        system_d = system_fase(
            variabili=(_c_per_d(prompt_c or "", separatore=separatore), ora_d or "", materiale),
        )
        istruzione_finale = _compito(voce, carattere_d or "", istruzione_finale)
    elif carattere_d is not None:
        turno.accoda(
            "D",
            with_system_tail(
                with_system_tail(materiale, voce),
                carattere_d,
            ),
        )
        system_d = turno.prompt()
    else:
        turno.accoda("D", with_system_tail(voce, materiale))
        system_d = turno.prompt()
    _avvisa_se_oltre_tetto(turno, tetto_token)
    gusci.RIMANDI.set([])
    return esegui_d(system_d, istruzione_finale, riassunto_finale)


@dataclass
class ResumableTurn:
    """Explicit phase state for a constrained, suspendible extension execution policy."""

    shells: Turno
    phase: str = 'prepare'
    work: Any = None
    facts: Any = None
    active_seconds: float = 0.0


def advance_resumable_turn(state: ResumableTurn, *, prepare: Callable, work: Callable,
                           finish: Callable, result: str | None = None, active_budget: float = 0) -> Any:
    """Resume the current worker before advancing the relay or producing final text.

    Callbacks own their professions and tool catalogs. The engine owns phase transitions,
    shell order and the full guard register. No transport or channel policy lives here.
    """
    from kairos.core.daimon import ToolPause
    from kairos.extensions.observability import traccia_gusci

    started = time.monotonic()
    def check_budget():
        annullo.controlla()
        if active_budget > 0 and state.active_seconds + time.monotonic() - started > active_budget:
            raise RuntimeError('Active turn time limit reached')

    with guardia_uscita.restore_state(state.facts):
        if state.facts is None:
            guardia_uscita.inizia(state.shells.prompt())
        try:
            check_budget()
            traccia_gusci.gusci_del_momento(state.shells.spezzoni())
            if state.phase == 'prepare':
                state.work = prepare(state.shells)
                state.phase = 'work' if state.work is not None else 'finish'
            check_budget()
            if state.phase == 'work':
                output = work(state.work, result)
                check_budget()
                if isinstance(output, ToolPause):
                    return output
                index = sum(name.startswith('C') for name, _ in state.shells.spezzoni())
                state.shells.accoda(f'C{index}', output)
                state.phase = 'finish'
            traccia_gusci.gusci_del_momento(state.shells.spezzoni())
            output = finish(state.shells)
            check_budget()
            if isinstance(output, ToolPause):
                state.phase = 'work'
                return output
            state.phase = 'closed'
            return output
        finally:
            state.active_seconds += time.monotonic() - started
            state.facts = guardia_uscita.capture_state()
