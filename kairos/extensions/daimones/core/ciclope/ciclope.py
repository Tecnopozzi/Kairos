"""Ciclope — l'occhio che guarda i cicli e dice se si sta producendo.

CODICE:
  __init__.py  dichiara il package scoperto da ``pkgutil.walk_packages``
  ciclope_guard.py  wake_signal(), observe(), accept_order(), check_order(): signals and order lifecycle
  prompts_it.py     tool judgement prompt
  tetto.py          deterministic truncation signals
  ciclope.py   entrata: ``giudica(piano, risultati_nuovi)`` -> Verdetto

=================================================================
Un occhio solo, e ci vede bene proprio perche' guarda poco: il piano e i
risultati dall'ultimo passaggio. Non i prompt, non i ragionamenti, non la
conversazione. Confronta i risultati coi criteri di fatto scritti nel piano e
risponde una cosa sola fra tre.

⛔ NON e' un daimon del router: nessuno gli parla, non ha `match_patterns` e non
chiama `register_daimon`. E' infrastruttura, come il guardiano — lo chiama il
motore quando succede qualcosa (un passo fallisce, due cicli di fila senza un
risultato nuovo) e ogni N cicli come rete.

⭐ E' cio' che sostituisce il tetto tolto: `ROUTER_MAX_DAIMON` fermava i lavori
contando, il Ciclope li ferma GUARDANDO. Un contatore non sa distinguere un
lavoro lungo da un lavoro morto.

⚠️ Il suo giudizio vale quanto i criteri del piano: se ogni passo ha scritto
*quando e' finito* in modo verificabile, qui si confrontano fatti; se i criteri
sono vaghi, giudica a sentimento. E' la ragione per cui il criterio si scrive
PRIMA di cominciare il passo.

⚠️ Un giudice mal tarato fa danni in tutte e due le direzioni: ferma lavori
buoni o lascia correre lavori morti. Nel dubbio questo codice sbaglia dalla
parte del lavoro: un'uscita invalida non produce un verdetto.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import replace
from difflib import SequenceMatcher
from functools import wraps

from kairos import config
from kairos.core import llm, client_tools
from kairos.core.argomenti_prompt import limita_argomenti
from kairos.core.ciclo import (
    AVANZA,
    CAMBIA_STRADA,
    ETICHETTA_SENZA_STRUMENTI,
    ETICHETTA_STRUMENTI_FALLITI,
    GIRA_A_VUOTO,
    NON_CE_LA_FACCIAMO,
    USCITE,
    Verdetto,
)
from kairos.extensions.tools.json_llm import json_object
from .prompts_it import CHIAMATE_STRUMENTI

logger = logging.getLogger("kairos.ciclope")

# Le uscite e il Verdetto li possiede `core.ciclo`: il motore deve saperli
# leggere senza importare questo file. Qui si reimportano per chi usa il
# Ciclope direttamente.
__all__ = ["AVANZA", "CAMBIA_STRADA", "GIRA_A_VUOTO", "NON_CE_LA_FACCIAMO", "USCITE",
           "Verdetto", "giudica", "giudica_chiamate"]


_SYSTEM = """\
You are the Ciclope: you watch a long piece of work while it is being done and
say whether it is producing. You look at little on purpose — only the plan and
the new results — and you do not redo the work or judge style.

Compare the new results with the "done" criteria written in the plan, and answer
with ONE JSON object only, no other text:

{"outcome": "...", "reason": "...", "question": "..."}

`outcome` is exactly one of these four words:
- "progress"              the new results satisfy criteria of the plan, or move a
                        step forward in a verifiable way;
- "stalled"        the new results repeat what was already there, or touch
                        no criterion of the plan. In `reason` write WHERE it is
                        going round in circles;
- "change_course"       the work after the demiurgo follows a wrong direction or
                        an anomalous loop. Include stop, try (concrete actions)
                        and references (numbered observed steps);
- "blocked"  the plan asks for something that cannot be reached from
                        here. In `question` write what to ask the person to go on:
                        explain why you stopped and ask how to continue, plainly.

A step completed with its criterion is always progress, even if the plan has other
steps. Do not call it stalled just because the work is not finished.
A portal blocked by credentials only the person can give is
"blocked", never "stalled".
Two summaries saying the same thing in different words (paraphrase, no new
criterion) are "stalled", never "progress" nor "blocked".

`reason` is one English sentence (Dedalo reads it). `question` stays empty unless outcome is
"blocked"; then write `question` in English; D translates the question for the user."""

_SYSTEM_IN_CODA = """\
You are the Ciclope. Judge only the work above; do not continue it and do not
call tools. Answer with one JSON only:
{"outcome":"progress|stalled|change_course|blocked","reason":"...","question":""}
progress = verifiable progress; stalled = repetition or no progress;
change_course = include stop/try actions and numbered step references;
blocked = an obstacle only the person can remove (put the question).
When unsure choose progress. Reason: one English sentence. Question empty except last outcome (English question for D to translate)."""

#: 17/11, E5: il Ciclope fermava come «soluzione online» la consultazione di banche dati pubbliche che il motore
#: stesso aveva indicato come lecita. Stessa regola del lavoro, letta anche da chi giudica.
_FONTI_LECITE = (
    "Consulting public, reliable reference sources (scientific databases, documentation, reference files) "
    "is legitimate work, not cheating, even when it is about the very items of the task; the work was told so. "
    "Only fetching the solution or the tests of this specific task (copies of this exact exercise and its "
    "answers) is forbidden. Do not choose change_course for consulting such sources."
)

_CAMBIO_DI_RUOLO = (
    "[STOP. You are no longer the daimon who did the work above: you are the Ciclope, "
    "the judge of that work. Do not call tools, do not continue the work. Answer only "
    "with the JSON below.]\n\n"
)
_FORMA_ESATTA = (
    "\n\nYour whole answer is exactly one line of JSON with these base keys (add stop, try, references for change_course):\n"
    '{"outcome": "progress" or "stalled" or "change_course" or "blocked", '
    '"reason": "one sentence", "question": ""}'
)

# La proposta resta distinta dal progresso e va al Demiurgo, mai al lavoratore.
_COMPLETAMENTO = (
    '\nCompletion proposal: use "looks_done" only when the WHOLE request looks resolved '
    'and verified by the recorded executions. Progress alone remains "progress". '
    'The engine checks runner evidence; the Demiurge decides DONE or NOT DONE. '
    'Include "references": [numbered tool results supporting your proposal]. '
    'Base shape (add order fields for change_course): {"outcome":"progress|stalled|change_course|blocked|looks_done",'
    '"reason":"one concrete English sentence","question":"","references":[]}.'
)

# Il modello ha sbagliato la forma, o non ha risposto. NON si ferma un lavoro
# per un errore del giudice: fermare un lavoro buono costa piu' che lasciar
# correre un ciclo in piu', e la rete c'e' comunque (il prossimo passaggio, i
# criteri del piano, la domanda a chi guarda).
#: Esiti che dicono che il lavoro e' cambiato davvero (dedalo: diff, consegna).
#: «file scritto» = Dedalo fresco via esegui_comando (cat >), non esegui_task
#: Senza questi esiti il Ciclope diceva «ancora in lettura» su tre scritture.
_LAVORO_CAMBIATO = ("PROPOSED CHANGES", "MODIFICHE PROPOSTE", "File verified and delivered", "File verificato e consegnato", "file written", "file scritto", "files written")
#: Lo strumento con cui una corsa scrive (dedalo) e quante chiamate di sola
#: lettura si lasciano passare senza modello (proposta 1, PIANI_TRACCE_2026-10-01).
_SCRIVE = ("execute_task", "esegui_task")  # The latter can occur in persisted work.
_TETTO_LETTURA = 10

# Soglia empirica sul caso del banco C3 (parafrasi sudoku/giornali ≈ 0,63).
_SOGLIA_PARAFRASI = 0.55
_FINITO_QUANDO = re.compile(
    r"(?-i:done\s+when):\s*(.+?)(?=\n\s*\d+\.|\n\s*(?-i:GOAL:)|\Z)",
    re.IGNORECASE | re.DOTALL,
)
_STOP_CRITERI = frozenset({
    "quando", "finito", "serve", "servono", "soprattutto", "anche", "cosa",
    "come", "che", "per", "una", "uno", "dei", "delle", "con", "senza",
    "sono", "tutte", "tutti", "resto", "ogni", "dalla", "delle", "degli",
    # 17/10: i «finito quando» ora arrivano anche in inglese
    "when", "done", "must", "know", "that", "with", "have", "they", "this", "from",
    "were", "been", "will", "into", "what", "which", "there", "their", "also", "each",
    "every", "should", "would", "could", "about", "then", "than", "them", "need", "needs",
})
_CRITERIO_SODDISFATTO = re.compile(
    r"\b(?:criterio\b.{0,80}\b(?:è|e')\s+soddisfatto|criterion\b.{0,80}\bis\s+(?:met|satisfied|fulfilled))\b",
    re.IGNORECASE,
)


def _leggibile(raw: str) -> bool:
    try:
        return json_object(raw, "ciclope").get("outcome") in USCITE
    except ValueError:
        return False


def _ha_chiamato_strumenti(raw: str) -> bool:
    return getattr(raw, "_kairos_finish_reason", "") == "tool_calls"


def _ripetono_la_stessa_cosa(risultati: Sequence[str]) -> bool:
    """True se almeno due risultati non vuoti sono parafrasi l'uno dell'altro."""
    puliti = [
        re.sub(r"\s+", " ", r.strip().casefold())
        for r in risultati if r and r.strip()
    ]
    if len(puliti) < 2:
        return False
    for i, a in enumerate(puliti):
        for b in puliti[i + 1:]:
            if SequenceMatcher(None, a, b).ratio() >= _SOGLIA_PARAFRASI:
                return True
    return False


def _criterio_del_passo_coperto(piano: str, risultati: Sequence[str]) -> bool:
    """True se i risultati nuovi coprono i token di un «finito quando».

    sul caso «passo fatto col suo criterio» il cheap oscillava
    fra tre uscite; i fatti del risultato bastano, senza modello.

    il contributo di ciclo che riscrive il piano contiene tutti
    i «finito quando» e farebbe AVANZA a vuoto. Si tolgono le copie del piano
    prima di contare i token: resta solo l'evidenza nuova.
    """
    piano_nudo = (piano or "").strip()
    pezzi_risultato: list[str] = []
    for r in risultati:
        if not r or not r.strip():
            continue
        t = r.replace(piano_nudo, " ") if piano_nudo else r
        pezzi_risultato.append(t)
    testo = " ".join(pezzi_risultato).casefold()
    if not testo.strip():
        return False
    for trovato in _FINITO_QUANDO.finditer(piano or ""):
        pezzi = [
            p for p in re.findall(r"[a-zàèéìòù0-9]{4,}", trovato.group(1).casefold())
            if p not in _STOP_CRITERI
        ]
        if not pezzi:
            continue
        hit = sum(1 for p in pezzi if p in testo)
        if hit >= max(2, (len(pezzi) + 2) // 3):
            return True
    return False


# Dentro un turno il Ciclope vede tutto il materiale del lavoro: senza questa
# riga rispondeva come chi lavora («PASSO A dedalo: …») invece di giudicare.
_SOLO_GIUDIZIO = (
    "\n\nYou do not do the work, hand off tasks or write files. "
    "Reply ONLY with the JSON object."
)


def _chiedi(system_proprio: str, corpo: str) -> tuple[str, str]:
    """Il giudizio, vincolato allo schema del suo verdetto per questa sola chiamata.

    11/12, lotto SWE: LM Studio ignora tool_choice=none e qwen chiamava gli strumenti
    della fase (fino a 46 giudizi persi a partita); response_format lo rispetta.
    Prompt e strumenti restano quelli della fase: il prefisso in cache non cambia.
    """
    from kairos.extensions.daimones.core.hodegos import hodegos

    segno = hodegos.RESPONSE_SCHEMA.set(_schema_giudizio(system_proprio))
    try:
        return _chiedi_libero(system_proprio, corpo)
    finally:
        hodegos.RESPONSE_SCHEMA.reset(segno)


def _chiedi_libero(system_proprio: str, corpo: str) -> tuple[str, str]:
    """Il Ciclope sta in fondo: stesso materiale della fase, il suo prompt in coda.

    Dentro un turno riusa tutto cio' che la fase aveva gia' in cache (schema del
    30/09); fuori dal motore torna ad A piu' il suo prompt.
    """
    from kairos.core import context, gusci
    from kairos.core.schemas import UserContext

    messaggi_prima = (
        gusci.ULTIMA_CHIAMATA_DAIMON.get()
        or gusci.ULTIMA_RICHIESTA_MODELLO.get()
    )
    if messaggi_prima and isinstance(messaggi_prima[0], dict):
        from agno.models.message import Message

        messaggi_prima = [Message(**m) for m in messaggi_prima]
    if messaggi_prima and system_proprio.startswith(_SYSTEM):
        system_proprio = _SYSTEM_IN_CODA
    system, prompt, ctx = gusci.chiamata_in_fondo(
        system_proprio + _SOLO_GIUDIZIO, corpo, istruzioni_dopo=True,
    )
    if ctx is None and "Order compliance" in system_proprio:
        # The isolated order check shares only the tool head with Dedalo: with A on top, a Dedalo
        # context under ~15,700 tokens lost its server cache slot (14 of 319 checks, 24/12).
        system = system_proprio + _SOLO_GIUDIZIO
    if messaggi_prima:
        # Il system e' gia' il primo messaggio della run conservata. Ripeterlo
        # cambierebbe il prefisso che deve rimanere identico.
        system = ""
        # 09/10, gara: in coda al lavoro di Dedalo, sotto il SUO prompt di sistema, il
        # Ciclope si credeva Dedalo (32 risposte su 48 senza verdetto: strumenti o
        # «il lavoro e' corretto»). Rimandate 20 di quelle chiamate: cambio di ruolo in
        # testa + forma esatta in coda = 20 verdetti su 20 (cosi' com'era 2 su 16).
        prompt = _CAMBIO_DI_RUOLO + prompt + (
            _FORMA_ESATTA if client_tools.protected() else _COMPLETAMENTO)
    if ctx is None:
        ctx = UserContext("ciclope", access="bambino", memory_scope="ciclope")
    modello_caldo = gusci.ULTIMO_MODELLO_LOCALE.get()
    if messaggi_prima and modello_caldo is not None:
        testo = llm._run_agno(
            modello_caldo, prompt, system, None,
            # strumenti in testa come la fase (stesso prefisso in cache, R11),
            # ma vietati: il Ciclope giudica, non agisce. 08/10, codifica del testo:
            # dietro Dedalo a testa nuda mandava i 56 della testa invece del suo
            # strumento e ricalcolava 17.365 token da zero.
            # 08/10 sera: con gli strumenti VERI di Dedalo il Ciclope
            # li usava (114 chiamate, 56 `./test_dnd` uguali). Stesso nome e firma,
            # quindi stessa cache, ma sagome che rifiutano e fermano alla terza.
            tools=context.strumenti_di_testa(
                ctx, disponibili=[], prototipi=list(gusci.STRUMENTI_IN_TESTA.get() or []),
            ) if gusci.TESTA_NUDA.get() and gusci.STRUMENTI_IN_TESTA.get()
            else context.strumenti_di_testa(ctx),
            tool_choice="none",
            messaggi_prima=messaggi_prima,
            prompt_nel_tool=bool(
                messaggi_prima and (
                    getattr(messaggi_prima[-1], "role", None) == "tool"
                    or getattr(messaggi_prima[-1], "tool_calls", None)
                )
            ),
        )
        return testo, str(getattr(modello_caldo, "id", ""))
    return llm.complete_role(
        "cheap", prompt, system=system,
        senza_pensiero=True,
        tools=context.strumenti_di_testa(ctx), tool_choice="none",
        **({"messaggi_prima": messaggi_prima} if messaggi_prima else {}),
    )


# Un motivo senza tetto esauriva max_tokens (finish_length) e il
# verdetto andava perso. Il tetto vale nel campionamento, non nel testo del prompt.
_MAX_TESTO_VERDETTO = 600


def _schema_giudizio(system_proprio: str) -> dict:
    """Schema JSON del verdetto atteso, lo stesso che il controllo sotto verifica."""
    if "Order compliance" in system_proprio:
        return {"type": "object", "required": ["compliance", "reason"], "additionalProperties": False, "properties": {
            "compliance": {"type": "string", "enum": ["executed", "ignored"]},
            "reason": {"type": "string", "maxLength": _MAX_TESTO_VERDETTO}}}
    testo = {"type": "string", "maxLength": _MAX_TESTO_VERDETTO}
    ordine = {"type": "string", "minLength": 1, "maxLength": _MAX_TESTO_VERDETTO}
    # one judgement ran to 16,384 tokens (5 min of GPU). Texts were
    # already capped: only the list and extra keys could grow, so both are closed.
    riferimenti = {"type": "array", "maxItems": 20, "items": {"type": "integer", "minimum": 1}}
    # A course change without concrete orders was discarded after sampling.
    # The branch makes stop/try part of the grammar for that exit only.
    return {"anyOf": [
        {"type": "object", "required": ["outcome"], "additionalProperties": False, "properties": {
            "outcome": {"type": "string", "enum": [u for u in USCITE if u != CAMBIA_STRADA]},
            "reason": testo, "stop": testo, "try": testo, "references": riferimenti}},
        # ciclope_guard.accept_order also drops an order without riferimenti.
        {"type": "object", "required": ["outcome", "stop", "try", "references"], "additionalProperties": False,
         "properties": {
            "outcome": {"type": "string", "enum": [CAMBIA_STRADA]},
            "reason": testo, "stop": ordine, "try": ordine, "references": {**riferimenti, "minItems": 1}}},
    ]}


def _chiedi_senza_tool_call(system_proprio: str, corpo: str, nome: str) -> tuple[str, str] | None:
    """Riprova una sola uscita invalida del giudice che chiama strumenti."""
    # Qui passano tutti i giudizi (piano e tetto di chiamate): la regola sulle fonti vale per tutti.
    if getattr(config, "METODO_E5", False):
        corpo = f"{corpo}\n\n{_FONTI_LECITE}"
    for attempt in range(2):
        raw, modello = "", ""
        data = None
        usable, error = False, ""
        try:
            from kairos.extensions.providers.localrouter import vista_lavoro_riducibile

            with vista_lavoro_riducibile(_CAMBIO_DI_RUOLO):
                raw, modello = _chiedi(system_proprio, corpo)
            if _ha_chiamato_strumenti(raw):
                raise ValueError("tool call returned despite tool_choice=none")
            if not raw.strip():
                raise ValueError("empty content")
            data = json_object(raw, nome)
            if "Order compliance" in system_proprio:
                if data.get("compliance") not in ("executed", "ignored") or not data.get("reason"):
                    raise ValueError("compliance must be executed or ignored with a concrete reason")
                usable = True
                return raw, modello
            if data.get("outcome") not in USCITE:
                raise ValueError("invalid or missing outcome")
            if data["outcome"] == CAMBIA_STRADA:
                if not all(isinstance(data.get(key), str) and data[key].strip() for key in ("stop", "try")):
                    raise ValueError("change_course requires concrete stop and try orders")
                from .source_recovery import continues_work
                if continues_work(data['stop']):
                    raise ValueError("stop must prohibit an action, not instruct continuation")
                refs = data.get("references")
                if not isinstance(refs, list) or not refs or any(type(n) is not int or n < 1 for n in refs):
                    raise ValueError("change_course requires numbered step references")
            usable = True
            return raw, modello
        except ValueError as exc:
            logger.warning("%s: invalid judge output: %s", nome, exc)
            error = (str(exc).replace("output LLM non parseable", "unparseable model output")
                     .replace("atteso un oggetto JSON", "expected a JSON object")
                     .replace("ciclope strumenti", "Ciclope tools"))
            corpo += f"\nParse error: {error}. Return one corrected JSON object; do not call tools."
        except Exception as exc:
            error = f"inference failed: {type(exc).__name__}: {exc}"
            logger.warning("%s: judge inference failed", nome, exc_info=True)
            return None
        finally:
            from kairos.extensions.observability import traccia_gusci

            traccia_gusci.registra_giudizio(
                nome=nome, modello=modello, raw=raw, verdetto=data,
                utilizzabile=usable, motivo=error, tentativo=attempt + 1,
            )
    return None


def _con_segnali(giudice):
    """Allega fatti già misurati senza cambiare uscita, motivo o prompt."""
    @wraps(giudice)
    def giudizio(*args, **kwargs):
        from kairos.extensions.observability import registro, traccia_gusci

        verdetto = giudice(*args, **kwargs)
        if verdetto is None:
            return None
        identita = traccia_gusci.identita_turno()
        segnali = traccia_gusci.segnali_tetto(scope=identita[1]) if identita else []
        # Un evento per verdetto: solo uscita e dove, niente testo libero.
        if identita is not None:
            dove = "chiamate" if giudice.__name__ == "giudica_chiamate" else "piano"
            registro.registra({
                "tipo": "ciclope_verdetto",
                "uscita": verdetto.uscita,
                "dove": dove,
            })
        return replace(verdetto, segnali=tuple(segnali))
    return giudizio


@_con_segnali
def giudica(piano: str, risultati_nuovi: Sequence[str]) -> Verdetto | None:
    """Il verdetto sul tratto di cammino fatto dall'ultimo passaggio.

    `piano` e' l'ultimo piano accodato al materiale (`core.ciclo.leggi_piano`);
    `risultati_nuovi` sono i risultati dei cicli dall'ultimo passaggio del
    Ciclope in poi — non tutti quelli del lavoro.
    """
    if not piano.strip():
        # Senza piano non c'e' niente da sorvegliare: e' il caso normale delle
        # richieste che finiscono in uno o due cicli (PIANO_CICLO_DAIMON
        # §2-quinquies), non un lavoro lungo andato storto. Viene prima dei
        # risultati vuoti: senza piano il motore non scrive i marcatori dei
        # risultati, e il giro Demiurgo-Dedalo si fermava al secondo NOT DONE
        # (19/11) mentre avanzava.
        return Verdetto(AVANZA, "no plan to monitor")
    if not any(r.strip() for r in risultati_nuovi):
        # Nessun risultato nuovo NON e' un'opinione: e' la definizione stessa
        # di girare a vuoto. Non serve il modello, e non si paga.
        return Verdetto(GIRA_A_VUOTO, "no new results since the last check")
    if _ripetono_la_stessa_cosa(risultati_nuovi):
        # Come i risultati vuoti: la ripetizione e' un fatto del testo, non
        # un giudizio di gusto: il cheap oscillava
        # fra tre uscite sulla stessa parafrasi.
        return Verdetto(GIRA_A_VUOTO, "new results repeat the same thing")
    # Proposta 4, PIANI_TRACCE_2026-10-01: le parole del criterio in un
    # risultato fatto senza strumenti sono un fatto del testo, non del lavoro.
    # Labirinto B2 `-3`: «Ho verificato… i totali sono corretti», 7 giri senza
    # una chiamata, e la regola dava avanza senza mai sentire il modello.
    fatti = [r for r in risultati_nuovi
             if ETICHETTA_SENZA_STRUMENTI not in r and ETICHETTA_STRUMENTI_FALLITI not in r]
    if _criterio_del_passo_coperto(piano, fatti):
        return Verdetto(AVANZA, "new results satisfy a plan criterion")

    from kairos.core import gusci

    if gusci.ULTIMA_CHIAMATA_DAIMON.get() or gusci.ULTIMA_RICHIESTA_MODELLO.get():
        # R6b: il lavoro e' gia' sopra, nella run del daimon conservata. Qui
        # restano soltanto piano, domanda e forma; ricopiarlo romperebbe la KV.
        corpo = (
                    f'THE PLAN\n'
                    f'{piano.strip()}\n'
                    f'\n'
                    f'Judge the work above.'
                )
    else:
        corpo = "\n\n".join(
            [f"THE PLAN\n{piano.strip()}", "NEW RESULTS"]
            + [f"--- result {n} ---\n{r.strip()}"
               for n, r in enumerate(risultati_nuovi, start=1)]
        )
    try:
        risposta = _chiedi_senza_tool_call(_SYSTEM, corpo, "ciclope")
    except Exception:
        # Fuori dal daimon il giudice e' un consigliere: se manca non deve
        # rifare L1, ne' concedere altri cicli oltre la regola che l'ha chiamato.
        # Il giudica_chiamate interno conserva il ripiego di _chiedi_al_ciclope.
        logger.warning("Ciclope unavailable: the rule applies", exc_info=True)
        return Verdetto(GIRA_A_VUOTO, "Ciclope unavailable: the rule applies")
    if risposta is None:
        return None
    raw, modello = risposta
    if not _leggibile(raw):
        logger.warning("ciclope: risposta illeggibile da %s", modello or "nessun modello")
        return None
    dati = json_object(raw, "ciclope")
    uscita = dati["outcome"]
    motivo = str(dati.get("reason") or "").strip()
    if uscita in {GIRA_A_VUOTO, NON_CE_LA_FACCIAMO} and _CRITERIO_SODDISFATTO.search(motivo):
        uscita = AVANZA
    return Verdetto(
        uscita=uscita,
        motivo=motivo,
        domanda=str(dati.get("question") or "").strip() if uscita == NON_CE_LA_FACCIAMO else "",
    )


_RE_CHECK_FILE = re.compile(
    r"(?i)(?:^|[\s\"'=/])((?:check[^/\s\"']*|check_test)\.\w+)",
)


def _scritture_check(chiamate: Sequence[dict[str, str]]) -> int:
    """Quante chiamate recenti hanno riscritto un check_* casalingo."""
    n = 0
    for c in chiamate:
        if not any(segno in (c.get("esito") or "")[:400] for segno in _LAVORO_CAMBIATO):
            continue
        blob = f"{c.get('argomenti') or ''}\n{c.get('esito') or ''}"
        if _RE_CHECK_FILE.search(blob):
            n += 1
    return n


@_con_segnali
def giudica_chiamate(chiamate: Sequence[dict[str, str]]) -> Verdetto | None:
    """Giudica il progresso dentro una singola corsa di strumenti."""
    # Un fatto che si vede dal codice non si chiede al modello: chiamate tutte
    # diverse e almeno una che ha cambiato il lavoro sono progresso. Il 30/09 su
    # external-task il Ciclope fermava con «gira_a_vuoto» e «37 errori» inventati una
    # corsa che aveva letto i file e scritto il codice al primo colpo.
    # Il cambio va cercato fra le chiamate dall'ultimo controllo: la storia e'
    # tutta la corsa, e un esegui_task riuscito all'inizio assolveva per sempre.
    from kairos.core.daimon import CICLOPE_OGNI_CHIAMATE

    # 10/10 TOKEN_NOTTE A: N rewrites of check_* files (seen on two tasks) = gira_a_vuoto.
    if client_tools.protected() and _scritture_check(chiamate[-max(CICLOPE_OGNI_CHIAMATE, 6):]) >= 3:
        return Verdetto(
            GIRA_A_VUOTO,
            'repeated rewrites of the homemade check: do not change the expected values',
        )
    firme = {(c["strumento"], c["argomenti"]) for c in chiamate}
    if client_tools.protected() and len(firme) == len(chiamate) and any(
        any(segno in c["esito"][:400] for segno in _LAVORO_CAMBIATO)
        for c in chiamate[-CICLOPE_OGNI_CHIAMATE:]
    ):
        return Verdetto(AVANZA, 'each call is new and the work has changed')
    # Prima di scrivere si legge: non c'e' ancora niente da giudicare. external-task del
    # 01/10: 8 corse fermate dal Ciclope prima del primo esegui_task («stanno
    # solo leggendo», «non hanno ancora eseguito alcun task di scrittura»), 7
    # turni con lo stub mai toccato.
    # Il fatto lo sa il codice (R8). Il tetto evita di leggere all'infinito; la
    # chiamata ripetuta resta del modello e del tetto in daimon._con_tetto.
    if (client_tools.protected() and len(chiamate) <= _TETTO_LETTURA and len(firme) == len(chiamate)
            and not any(c["strumento"] in _SCRIVE for c in chiamate)
            and not any(
                any(segno in c["esito"][:400] for segno in _LAVORO_CAMBIATO)
                for c in chiamate
            )):
        return Verdetto(AVANZA, "still reading: no written work to judge")
    from kairos.core import gusci

    from kairos.core.proof_runs import step_facts

    # «Modified» and «ran» are measured from the recorded commands (R8), never inferred by the judge.
    fatti = [f" [engine record: {fatto}]" if c["strumento"] != "[engine rule]" else ""
             for c, fatto in zip(chiamate, step_facts(chiamate))]
    if gusci.ULTIMA_CHIAMATA_DAIMON.get() or gusci.ULTIMA_RICHIESTA_MODELLO.get():
        # R6b: le chiamate sono gia' sopra, nel lavoro del daimon che il Ciclope
        # prosegue. Ricopiarle costava ~9.000 caratteri a ogni controllo (02/10).
        corpo = (
            f"Judge the {len(chiamate)} recorded calls above. Step index:\n"
            + "\n".join(f"{n}. {c['strumento']}({limita_argomenti(c['argomenti'])}){fatto}"
                        for n, (c, fatto) in enumerate(zip(chiamate, fatti), start=1))
        )
        # Engine facts are synthetic: they are absent from the retained tool results.
        for call in chiamate:
            if call["strumento"] == "[engine rule]":
                corpo += f"\nEngine wake reason: {call['esito']}"
    else:
        corpo = "\n\n".join(
            f"{n}. {c['strumento']}({limita_argomenti(c['argomenti'])}){fatto}\nOUTCOME: {c['esito']}"
            for n, (c, fatto) in enumerate(zip(chiamate, fatti), start=1)
        )
    corpo += ("\nEach engine record distinguishes issued write commands, their known status, "
              "and program runs. Report unknown outcomes as unknown.")
    from kairos.core.proof_runs import proof_run_review

    corpo += proof_run_review(chiamate)
    prompt = CHIAMATE_STRUMENTI + ("" if client_tools.protected() else _COMPLETAMENTO)
    prompt += (
        '\nFor change_course include "stop": what to stop, "try": a concrete different action, '
        'and "references": [the numbered steps proving the need]. These fields are mandatory.'
    )
    risposta = _chiedi_senza_tool_call(prompt, corpo, "ciclope strumenti")
    if risposta is None:
        return None
    raw, modello = risposta
    if not _leggibile(raw):
        logger.warning("ciclope strumenti: risposta illeggibile da %s",
                       modello or "nessun modello")
        return None
    dati = json_object(raw, "ciclope strumenti")
    uscita = dati["outcome"]
    return Verdetto(
        uscita=uscita,
        stop=str(dati.get("stop") or "").strip(),
        attempt=str(dati.get("try") or "").strip(),
        riferimenti=tuple(n for n in dati.get("references", [])
                          if type(n) is int and 1 <= n <= len(chiamate)),
        motivo=str(dati.get("reason") or "").strip(),
        domanda=(str(dati.get("question") or "").strip()
                 if uscita == NON_CE_LA_FACCIAMO else ""),
    )


def check_order(order: dict, steps: Sequence[dict]) -> Verdetto | None:
    """Judge compliance in an isolated view without the earlier worker conversation."""
    import json
    from kairos.core import gusci

    prompt = ('Order compliance: judge only this order and the steps after it. '
              'Return {"compliance":"executed|ignored","reason":"concrete English reason citing steps"}. '
              'Executed means the worker stopped the forbidden action and tried the ordered alternative. '
              "Each step's engine_record distinguishes issued writes, known status and "
              'program runs. Report unknown outcomes as unknown.')
    body = json.dumps({"order": order, "steps": list(steps)}, ensure_ascii=False)
    variables = (gusci.ULTIMA_CHIAMATA_DAIMON, gusci.ULTIMA_RICHIESTA_MODELLO, gusci.MATERIALE)
    tokens = [variable.set(None) for variable in variables]
    try:
        from kairos.extensions.observability import inferenze
        with inferenze.etichetta("ciclope", ciclo_n=len(steps)):
            reply = _chiedi_senza_tool_call(prompt, body, "ciclope compliance")
    finally:
        for variable, token in zip(variables, tokens):
            variable.reset(token)
    if reply is None:
        return None
    data = json_object(reply[0], "ciclope compliance")
    return Verdetto(data["compliance"], str(data.get("reason") or ""))
