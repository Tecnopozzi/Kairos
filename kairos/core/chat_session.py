"""
Sessioni di chat — log JSONL per utente + puntatore, isolate per scope (C2)
=================================================================
Ogni utente ha UNA sessione attiva; tutti i turni finiscono in un file JSONL
(`data/chat/<scope>/<IDSessione>.jsonl`, 1 turno per riga). Il file di sessione
INTERO è il contesto passato all'LLM: la chat non entra in memoria per intero,
solo nel log. `/clear` chiude la sessione (distilla le cose importanti in memoria
durevole), restituisce gli id-messaggio da cancellare su Telegram, e apre una
sessione nuova.

SYNC per costruzione (il canale async lo invoca via il pipeline sync).
"""

from __future__ import annotations

from kairos.core import registries as _components

import json
import logging
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from kairos import config
from kairos.core import db

logger = logging.getLogger("kairos.chat_session")

_CHAT_DIR = config.DATA_DIR / "chat"

# Anafore e richiami espliciti a materiale già discusso. È una classe chiusa:
# riconoscerla costa una regex, non un giro di inferenza.
# ponytail: il soffitto delle euristiche e' IT+EN; le altre lingue seguono il modello.
_RIFERIMENTI_PASSATI = re.compile(
    r"\b(?:ne|ciò|invece|quell[oaie]|quei|quest[oaie]|precedent[ei]|suddett[oaie])\b"
    r"|\b(?:previous|aforementioned)\b"
    # «that» da solo e' soprattutto congiunzione («I think that…»): conta solo il dimostrativo.
    r"|\bthose\b|\bthat\s+(?:one|thing)\b"
    r"|\b(?:i\s+(?:told|gave|wrote)\s+you|you\s+(?:told|gave|wrote)\s+me|did\s+you\s+(?:tell|give|write)\s+me)\b"
    r"|\bl['’]altr[oaie]\b"
    r"|\b(?:come|quanto)\s+(?:dicevamo|detto|parlavamo)\b"
    r"|\bdi\s+cui\s+(?:dicevamo|parlavamo)\b"
    # «Che ti ho detto / che mi hai detto» nomina uno scambio già avvenuto.
    r"|\b(?:che\s+)?(?:ti\s+ho|mi\s+hai)\s+detto\b"
    # «Ti avevo detto / mi avevi detto» richiama esplicitamente un dato anteriore.
    r"|\b(?:che\s+)?(?:ti\s+avevo|mi\s+avevi)\s+detto\b"
    # «Ti ho dato / mi hai dato» rimanda a qualcosa già consegnato nel dialogo.
    r"|\b(?:che\s+)?(?:ti\s+(?:ho|avevo)|mi\s+(?:hai|avevi))\s+dato\b"
    # «Ti ho scritto / mi hai scritto» rimanda a testo già presente nel dialogo.
    r"|\b(?:che\s+)?(?:ti\s+(?:ho|avevo)|mi\s+(?:hai|avevi))\s+scritto\b"
    # «Quant'era / quanto era / quanti erano» chiede un valore noto al passato.
    r"|(?:\bquant['’]era\b|\bquant[oa]\s+era\b|\bquant[ie]\s+erano\b)(?=[^?\n]*\?)"
    # «Qual era / quale era / quali erano» chiede un'identità nota al passato.
    r"|(?:\bqual\s+era\b|\bquale\s+era\b|\bquali\s+erano\b)(?=[^?\n]*\?)"
    # «Come si chiamava» chiede un nome già noto, non una descrizione nuova.
    r"|\bcome\s+si\s+chiamav(?:a|ano)\b(?=[^?\n]*\?)"
    # «Dov'era / dove erano» chiede una posizione già nota al passato.
    r"|\bdov(?:e\s+|['’])(?:era|erano)\b(?=[^?\n]*\?)",
    re.IGNORECASE,
)

# La congiunzione in TESTA è il modo più comune di continuare un discorso in
# italiano parlato: «E di luce?», «E poi?», «Ma quanto viene?». Misurato sul
# banco reale il 10/08: «E di luce?» dava filone=None — rispondeva giusto ma
# perdeva il filo, e con lui il contesto del turno dopo.
# Solo in testa, di proposito: dentro la frase «e» è una congiunzione qualsiasi
# («gas e luce») e aggancerebbe tutto a tutto.
_CONGIUNZIONE_INIZIALE = re.compile(
    r"^\s*(?:e|ed|ma|però|pero|anche|allora|and|but|also|then)\b",
    re.IGNORECASE,
)


def sembra_seguito(testo: str) -> bool:
    """True se il turno dipende esplicitamente da quello precedente."""
    return bool(
        _RIFERIMENTI_PASSATI.search(testo or "")
        or _CONGIUNZIONE_INIZIALE.match(testo or "")
    )


def richiama_passato(testo: str) -> bool:
    """True per un riferimento esplicito a materiale gia' discusso."""
    return bool(_RIFERIMENTI_PASSATI.search(testo or ""))


# Finestra di contesto (token) e soglie. La finestra dipende dal modello
# orchestratore (cloud = grande): default conservativo, override da config.
# ponytail: stima token = caratteri/4; se serve precisione, contatore reale.
_WINDOW_TOKENS = int(getattr(config, "CHAT_CONTEXT_WINDOW_TOKENS", 128_000))
NUDGE_RATIO = 0.50      # oltre → suggerisci /clear
AUTOCLEAR_RATIO = 0.85  # oltre → /clear automatico

_DDL = """
CREATE TABLE IF NOT EXISTS chat_sessions (
    scope      TEXT NOT NULL,
    session_id TEXT NOT NULL,
    file_path  TEXT NOT NULL,
    started_at TEXT DEFAULT (datetime('now')),
    active     INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (scope, session_id)
);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_active ON chat_sessions(scope, active);
CREATE TABLE IF NOT EXISTS chat_prompt_bookmarks (
    session_key   TEXT NOT NULL,
    session_id    TEXT NOT NULL,
    absorbed_turns INTEGER NOT NULL,
    frozen_context TEXT NOT NULL,
    PRIMARY KEY (session_key, session_id)
);
"""
db.register_ddl(_DDL)


def _safe(scope: str) -> str:
    """Nome cartella sicuro dallo scope (evita path traversal)."""
    return re.sub(r"[^a-zA-Z0-9_-]", "_", str(scope or "sconosciuto"))


def session_key(scope: str, thread_id: int | str | None = None) -> str:
    """Chiave di sessione: lo scope da solo (chat privata, come sempre) oppure
    scope+topic per i gruppi forum (un contesto isolato per topic). La MEMORIA
    e i permessi restano legati allo scope puro (C2): il topic separa solo il
    filo della conversazione, non i dati dell'utente."""
    if thread_id in (None, "", 0, "0"):
        return scope
    return f"{scope}#t{thread_id}"


def _new_session_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]


def _create_session(scope: str) -> dict[str, Any]:
    sid = _new_session_id()
    folder = _CHAT_DIR / _safe(scope)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{sid}.jsonl"
    path.touch()
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO chat_sessions (scope, session_id, file_path, active) VALUES (?, ?, ?, 1)",
            (scope, sid, str(path)))
    logger.info("new session %s for scope=%s", sid, scope)
    return {"scope": scope, "session_id": sid, "file_path": str(path), "active": 1}


def _current_row(scope: str) -> dict[str, Any] | None:
    """Sessione attiva dello scope, o None. NON crea (usato da /clear)."""
    with db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM chat_sessions WHERE scope = ? AND active = 1 "
            "ORDER BY started_at DESC LIMIT 1", (scope,)).fetchone()
    return dict(row) if row else None


def active_session(scope: str) -> dict[str, Any]:
    """Sessione attiva dello scope, creandola se non esiste."""
    return _current_row(scope) or _create_session(scope)


def append_turn(scope: str, role: str, text: str, *, message_id: int | None = None,
                attachments: list[dict[str, Any]] | None = None,
                filone: str | None = None) -> None:
    """Appende un turno al file di sessione attivo (best-effort, non solleva).

    `filone` = di che discorso è questo turno (da `ctx.extra["filone"]`, scritto
    dall'hook `filone_attivo`). Serve a ripescare più avanti il grezzo di un
    discorso a cui si torna: senza etichetta, un turno uscito dalla finestra
    degli ultimi 10 è perso e basta. I turni vecchi senza il campo restano
    leggibili — vale None, cioè "discorso non riconosciuto".

    Il turno di Kairos lo scrive il canale, che non ha `ctx`: se non passa il
    filone lo eredita dall'ultimo turno etichettato, che è la domanda a cui sta
    rispondendo.
    """
    try:
        sess = active_session(scope)
        if filone is None and role == "assistant":
            filone = next((t.get("filone") for t in reversed(load_turns(scope))
                           if t.get("filone")), None)
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "role": role,
            "text": text or "",
            "message_id": message_id,
            "attachments": attachments or [],
            "filone": filone,
        }
        with open(sess["file_path"], "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        logger.exception("append_turn failed (scope=%s)", scope)


def _replace_with_retry(tmp: Path, path: Path, attempts: int = 10) -> None:
    """Replace `path` with `tmp`, retrying while another process holds `path` open.

    On Windows `os.replace` onto a target a reader has open raises `PermissionError [WinError 5]`:
    retry `attempts` times 0.1 s apart, then re-raise.
    """
    for attempt in range(attempts):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.1)


def rietichetta_turno(scope: str, ts_utente: str, filone: str,
                      origine: str = "utente") -> list[dict[str, Any]]:
    """Mette `filone` sul turno utente con quel `ts` e sulle risposte che lo seguono.

    Cerca in tutte le sessioni dello scope, non solo in quella attiva: il notturno
    corregge anche le sessioni chiuse. `origine` («utente» o «notturno») resta sul
    turno come `filone_da`: la scelta dell'utente il notturno non la tocca.
    Restituisce i turni toccati; [] se il turno non c'e'.
    """
    # ponytail: riscrive il file intero; un append_turn concorrente nello stesso
    # istante si perderebbe. La correzione arriva a chat ferma (utente dopo il
    # turno, notturno di notte): se servisse durante, un lock per scope.
    cartella = _CHAT_DIR / _safe(scope)
    for path in sorted(cartella.glob("*.jsonl")) if cartella.is_dir() else ():
        try:
            turni = [json.loads(r) for r in path.read_text(encoding="utf-8").splitlines() if r.strip()]
        except (OSError, UnicodeError, ValueError):
            continue
        toccati: list[dict[str, Any]] = []
        dentro = False
        for turno in turni:
            if turno.get("role") == "user":
                # ts al secondo: solo il PRIMO turno utente con quel ts, e le sue risposte.
                dentro = not toccati and turno.get("ts") == ts_utente
            if dentro:
                turno["filone"] = filone
                turno["filone_da"] = origine
                toccati.append(turno)
        if toccati:
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in turni),
                           encoding="utf-8")
            _replace_with_retry(tmp, path)
            return toccati
    return []


def sostituisci_ultimo_turno_utente(scope: str, testo: str, grezzo: str) -> bool:
    """Mette `testo` al posto del ULTIMO turno utente della sessione attiva e tiene `grezzo` nel turno.

    Solo se quel turno e' proprio `grezzo` (il turno che l'hook ha in mano): altrimenti non tocca
    niente. Riscrive il file intero, come `rietichetta_turno`: va fatta con lo scope fermo, cioe'
    dentro il turno (il lock per scope di `annullo` impedisce `append_turn` concorrenti).
    """
    row = _current_row(scope)
    if not row:
        return False
    path = Path(row["file_path"])
    try:
        turni = [json.loads(r) for r in path.read_text(encoding="utf-8").splitlines() if r.strip()]
    except (OSError, UnicodeError, ValueError):
        return False
    ultimo = next((t for t in reversed(turni) if t.get("role") == "user"), None)
    if ultimo is None or ultimo.get("text") != grezzo:
        return False
    ultimo["text"] = testo
    ultimo["grezzo"] = grezzo
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in turni), encoding="utf-8")
    _replace_with_retry(tmp, path)
    return True


def load_turns(scope: str) -> list[dict[str, Any]]:
    """Tutti i turni della sessione attiva, in ordine. NON crea sessioni (lettura):
    così format_context/fill_ratio/clear non generano sessioni vuote."""
    row = _current_row(scope)
    if not row:
        return []
    out: list[dict[str, Any]] = []
    try:
        with open(row["file_path"], encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
    except FileNotFoundError:
        pass
    return out


def tutti_i_turni(scope: str) -> list[dict[str, Any]]:
    """Tutti i turni dello scope, ATTRAVERSO TUTTE LE SESSIONI, ordinati nel tempo.

    Diverso da `load_turns`, che legge solo la sessione attiva. Serve a chi deve
    guardare la storia lunga: il «solito» di un utente sta in mesi di
    conversazioni, non nella sessione di adesso.

    ⚠️ Una riga illeggibile si SALTA, non fa perdere il resto: senza questa
    accortezza un solo carattere corrotto in un file di giugno cancellerebbe
    tutta la storia disponibile — e chi legge non se ne accorgerebbe, perché
    riceverebbe semplicemente una lista più corta.

    Esisteva in tre copie quasi identiche (`segnali_utente`, `wiki_consolida_nomi`,
    `cerca_conversazioni`) e solo due delle tre saltavano le righe rotte.
    """
    cartella = _CHAT_DIR / _safe(scope)
    if not cartella.is_dir():
        return []
    fuori: list[dict[str, Any]] = []
    for path in sorted(cartella.glob("*.jsonl")):
        try:
            righe = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            logger.warning("unreadable session %s: %s", path, exc)
            continue
        for riga in righe:
            if not riga.strip():
                continue
            try:
                fuori.append(json.loads(riga))
            except ValueError:
                continue                      # riga rotta: si salta, non si perde il file
    fuori.sort(key=lambda t: str(t.get("ts") or ""))
    return fuori


def _token_stimati(turno: dict[str, Any]) -> int:
    """Stima caratteri/4, la stessa convenzione di `fill_ratio`. Serve un ordine
    di grandezza per riempire un budget, non un conteggio esatto: un tokenizer
    vero costerebbe una dipendenza e un giro di CPU per turno."""
    return max(1, len(str(turno.get("text") or "")) // 4)


def _scambi(turni: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Raggruppa i turni in scambi: ogni turno dell'utente ne apre uno nuovo.

    Uno scambio e' l'unita' della storia a gusci:
    la richiesta e le risposte che la seguono, un messaggio sul modello locale.
    """
    scambi: list[list[dict[str, Any]]] = []
    for t in turni:
        if not scambi or t.get("role") == "user":
            scambi.append([])
        scambi[-1].append(t)
    return scambi


def _taglia_a_budget(turni: list[dict[str, Any]]) -> tuple[list[dict[str, Any]],
                                                           list[dict[str, Any]]]:
    """Divide i turni in (fuori, dentro) secondo il budget in token.

    Un posto solo per questa regola: la usano il contesto e la storia a gusci
    (che mandano `dentro`) e `recupera_discorso` (che rilegge `fuori`). Se le
    logiche divergessero, il tool restituirebbe turni già presenti o ne
    salterebbe di mancanti — un buco invisibile e velenoso.

    ⭐ Taglio a BLOCCHI, non a scorrimento (l'admin 01/10). I turni si chiudono in
    pagine fisse contate dall'inizio: una pagina si chiude quando arriva a
    meta' del budget (o a meta' di FILONE_MAX_TURNI turni). Dentro restano
    l'ultima pagina chiusa e quella aperta. Cosi' la finestra perde i suoi
    turni piu' vecchi tutti insieme, una volta ogni mezza pagina di storia, e
    fra un taglio e l'altro cresce solo in coda: la KV dei gusci gia' mandati
    si riusa. Col vecchio taglio a scorrimento, superato il budget, usciva un
    turno a ogni turno e tutta la storia si ricalcolava ogni volta.
    Le pagine dipendono solo dai turni (che si accodano e basta), quindi i
    confini gia' passati non si spostano mai e non serve memorizzarli.
    ponytail: si pagina a turni, non a scambi: uno scambio con dieci risposte
    di fila non deve trascinarsi dentro tutto intero oltre il budget.
    """
    if not turni:
        return [], []
    budget = config.FILONE_BUDGET_TOKEN
    if sum(_token_stimati(t) for t in turni) <= budget + config.FILONE_STRAPPO_TOKEN:
        return [], list(turni)                      # strappo: entra tutto
    meta_token = max(1, budget // 2)
    meta_turni = max(1, config.FILONE_MAX_TURNI // 2)
    pagine: list[list[dict[str, Any]]] = [[]]
    for turno in turni:
        pagine[-1].append(turno)
        if (sum(_token_stimati(t) for t in pagine[-1]) >= meta_token
                or len(pagine[-1]) >= meta_turni):
            pagine.append([])                       # pagina piena: se ne apre una
    # L'ultima chiusa e quella aperta: dentro sta sempre almeno uno scambio
    # (il primo entra sempre: un blocco vuoto è peggio del troppo pieno).
    dentro = [t for pagina in pagine[-2:] for t in pagina]
    return turni[:len(turni) - len(dentro)], dentro


def contesto_filone(scope: str, filone: str | None,
                    testo_corrente: str | None = None) -> tuple[str, int]:
    """Il contesto di UN discorso, riempito a TOKEN, con l'avviso di cosa manca.

    Ritorna (blocco, troncati). Regole (soglie in `config`, quindi in `.env`):

    - si prendono i turni dal più recente all'indietro finché stanno nel
      **budget in token**, non in numero di turni: dieci "va bene" e dieci
      risposte piene di elenchi non occupano lo stesso spazio;
    - se il filone intero sfora di meno di STRAPPO_TOKEN entra tutto: tagliare
      per pochissimo non vale il recupero che costerebbe dopo;
    - se il turno corrente richiama qualcosa che non è più visibile, il buco si
      **dichiara in testa al blocco** e si indica `recupera_discorso`;
    - le chiamate vecchie che non passano `testo_corrente` conservano l'avviso
      generico di troncamento.

    ⚠️ L'avviso apre il BLOCCO STORIA, che viaggia nell'input insieme alla
    richiesta: mai nel system prompt, o il numero — che cambia a ogni turno —
    invaliderebbe il prefisso e azzererebbe la KV-cache a ogni richiesta.
    """
    turni = [t for t in load_turns(scope) if t.get("filone") == filone] if filone else []
    if not turni:
        return "", 0

    fuori, tenuti = _taglia_a_budget(turni)
    troncati = len(turni) - len(tenuti)
    blocco = _format_turns(tenuti, compatto=True)
    # I due avvisi COESISTONO. Tenerli alternativi era una regressione: con il
    # testo corrente passato (come fa sempre pipeline) e nessuna anafora,
    # l'avviso di troncamento spariva e Kairos non sapeva piu' di avere un buco.
    if fuori and testo_corrente and _RIFERIMENTI_PASSATI.search(testo_corrente):
        blocco = (f"[The message contains a reference that may depend on the "
                  f"{troncati} older turns that are not visible. Before answering use "
                  f"recupera_discorso instead of guessing.]\n{blocco}")
    elif troncati:
        blocco = (f"[Of this conversation you are shown only the last {len(tenuti)} exchanges: "
                  f"{troncati} older ones are missing. If you need something you cannot "
                  f"find here, ask for it with recupera_discorso instead of guessing.]\n{blocco}")
    return blocco, troncati


_GIORNI = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")
_MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
         "agosto", "settembre", "ottobre", "novembre", "dicembre")


def _quanto_fa(delta: timedelta) -> str:
    """Il gap detto come lo direbbe una persona, non in secondi.

    Le soglie non sono arbitrarie: sotto i 5 minuti la conversazione è viva e
    non va nominata (dirlo sarebbe rumore); sopra il giorno cambia il tono con
    cui si rientra. In mezzo basta l'ordine di grandezza.
    """
    s = max(0, int(delta.total_seconds()))
    if s < 300:
        return ""                                   # conversazione viva: non si dice
    if s < 3600:
        return f"circa {s // 60} minuti fa"
    if s < 86400:
        ore = s // 3600
        return "circa un'ora fa" if ore == 1 else f"circa {ore} ore fa"
    giorni = s // 86400
    return "ieri" if giorni == 1 else f"{giorni} giorni fa"


def ultimo_turno_utente(scope: str) -> datetime | None:
    """Quando l'utente ha scritto l'ultima volta (None se non ha mai scritto)."""
    for t in reversed(load_turns(scope)):
        if t.get("role") != "user":
            continue
        try:
            return datetime.fromisoformat(str(t.get("ts", "")).replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def adesso_per_il_prompt(scope: str = "", *, includi_ora: bool = True, lang: str = "it") -> str:
    """Che giorno e che ora è, per la coda volatile dopo B1.

    ⚠️ Non è una cortesia: senza, il modello **indovina l'anno del proprio
    addestramento**. Misurato sul server locale l'08/08 — gemma metteva `periodo="2025"`
    (o "2024") negli argomenti dei tool invece di "2026", a tutti i budget di
    ragionamento. Sceglieva lo strumento giusto, quindi ogni verifica del tipo
    «ha chiamato il tool corretto» lo dichiarava a posto: l'errore era
    nell'argomento, e sui soldi significa leggere l'anno sbagliato.

    ⚠️ Non va in **A**, **B** o **B1**. La cache si invalida dal punto in cui il
    testo cambia: l'orario deve quindi stare nella coda volatile, dopo tutto il
    prefisso riusabile.
    """
    ora = datetime.now(config.TZ)
    if lang != "it":
        clock = f"Current time: {ora:%H:%M}. " if includi_ora else ""
        return f"[{clock}Today is {ora:%Y-%m-%d}. This year means {ora.year}; this month means {ora:%Y-%m}.]"
    testa = f"Adesso sono le {ora:%H:%M} di " if includi_ora else "Oggi è "
    righe = [f"{testa}{_GIORNI[ora.weekday()]} "
             f"{ora.day} {_MESI[ora.month - 1]} {ora.year}. "
             f"«Quest'anno» significa {ora.year}, «questo mese» "
             f"{_MESI[ora.month - 1]} {ora.year}."]
    # Il gap: se l'utente torna dopo ore o giorni, il tono del rientro cambia.
    # Sotto i 5 minuti non si dice: la conversazione è viva e nominarlo è rumore.
    #
    # Best-effort come il resto del modulo: il gap è un di più, la DATA è il
    # minimo indispensabile. Se leggere la sessione fallisce (DB non inizializzato,
    # file corrotto) si perde il gap, non il turno — un orologio rotto non deve
    # impedire a Kairos di rispondere.
    if includi_ora and scope:
        try:
            ultimo = ultimo_turno_utente(scope)
        except Exception:
            logger.warning("gap not computable (scope=%s)", scope)
            ultimo = None
        if ultimo is not None:
            quando = _quanto_fa(datetime.now(timezone.utc) - ultimo)
            if quando:
                righe.append(f"L'ultima volta che ti ha scritto è stato {quando}.")
    return "[" + " ".join(righe) + "]"


def turni_del_filone(scope: str, filone: str) -> list[dict[str, Any]]:
    """I turni di OGGI di `filone` che il budget ha lasciato FUORI dal contesto.

    Include anche i turni nella finestra mostrati solo in parte per dimensione.
    È il grezzo da ripescare quando l'utente si riferisce a qualcosa che Kairos
    non ha davanti: roba detta oggi, quindi non ancora digerita dal notturno e
    assente dalla wiki. Le due fonti si sommano — la wiki copre i giorni
    passati, questo copre l'oggi.

    Usa lo stesso taglio del contesto (`_taglia_a_budget`); aggiunge soltanto
    i turni la cui vista storica omette il centro.
    """
    if not filone:
        return []
    fuori, dentro = _taglia_a_budget([t for t in load_turns(scope) if t.get("filone") == filone])
    # Anche un turno ancora nella finestra può essere visibile solo in parte.
    return fuori + [t for t in dentro if _testo_storico(t.get("text", "")) != t.get("text", "")]


def _testo_storico(testo: str) -> str:
    """Vista stabile dei turni voluminosi; il log e il recupero restano integrali.

    La paginazione a blocchi può tenere una pagina chiusa da un solo turno
    enorme. Il suo grezzo non deve rientrare nel prompt al turno successivo
    o nel segnalibro di fine turno, fuori dalla protezione di `ingresso`.
    """
    from kairos.core.ingresso import PAGINA_CARATTERI, voluminoso

    if not voluminoso(testo):
        return testo
    meta = PAGINA_CARATTERI // 2
    return (testo[:meta]
            + f"\n[…{len(testo) - PAGINA_CARATTERI} characters omitted for context…]\n"
            + testo[-meta:])


def _format_turns(turns: list[dict[str, Any]], *, compatto: bool = False) -> str:
    # «Assistente», non «Kairos»: la storia sta in B/B1, materiale che leggono
    # tutte le fasi, e il nome di Kairos sta solo in D.
    label = {"user": "User", "assistant": "Assistant"}
    lines = []
    for t in turns:
        who = label.get(t.get("role", ""), t.get("role", ""))
        txt = t.get("text", "")
        if compatto:
            txt = _testo_storico(txt)
        atts = t.get("attachments") or []
        if atts:
            names = ", ".join(str(a.get("filename") or a.get("path") or "file") for a in atts)
            txt = f"{txt} [attachments: {names}]".strip()
        lines.append(f"{who}: {txt}")
    return "\n".join(lines)


def format_context(scope: str, last: int | None = None) -> str:
    """La sessione attiva come blocco testo per il prompt ('' se vuota).
    `last` = solo gli ultimi N turni: la sessione INTERA nel prompt sopprime
    il tool-calling — visto in produzione 2026-07-12: 42 turni con 13 copie
    della stessa risposta → L1 pappagalla la storia invece di delegare;
    con 10 turni delega. La sessione resta integra (qui si taglia solo
    ciò che entra nel prompt)."""
    turns = load_turns(scope)
    if last:
        turns = turns[-last:]
    return _format_turns(turns, compatto=True) if turns else ""


def blocchi_gusci(scope: str, base_b: str = "",
                  filone_corrente: str | None = None) -> tuple[str, str]:
    """Ritorna (B, storia): B congelato e gli scambi della storia a gusci.

    La storia sono gli scambi della finestra (`_taglia_a_budget`) del filone
    corrente, o di tutta la sessione se il filone non ha ancora turni, uniti da
    `llm.SEPARATORE_GUSCI`: sul modello locale ogni scambio e' un messaggio
    (B1, B2, …). Fra due tagli la finestra cresce solo in coda, quindi i gusci
    gia' mandati restano byte per byte uguali e la loro KV si riusa.

    B si congela con la finestra: il segnalibro ricorda il primo turno della
    finestra e il B di quel momento. Si rifa' (con memoria e profilo freschi)
    solo quando la finestra cambia inizio — un taglio a blocchi o un altro
    filone — cioe' proprio quando la storia sotto si ricalcola comunque.
    Il segnalibro appartiene alla sessione, non al solo utente: un ``/clear``
    apre quindi un prefisso nuovo senza ereditare testo dalla sessione chiusa.
    """
    from kairos.core.llm import SEPARATORE_GUSCI

    sessione = active_session(scope)
    turni = load_turns(scope)
    del_filone = [t for t in turni if filone_corrente and t.get("filone") == filone_corrente]
    _, dentro = _taglia_a_budget(del_filone or turni)
    primo = id(dentro[0]) if dentro else None
    inizio = next((i for i, t in enumerate(turni) if id(t) == primo), len(turni))
    with db.connect() as conn:
        riga = conn.execute(
            "SELECT absorbed_turns, frozen_context FROM chat_prompt_bookmarks "
            "WHERE session_key = ? AND session_id = ?",
            (scope, sessione["session_id"]),
        ).fetchone()
        if riga is not None and int(riga["absorbed_turns"]) == inizio:
            congelato = str(riga["frozen_context"])
        else:
            congelato = base_b
            conn.execute(
                "INSERT OR REPLACE INTO chat_prompt_bookmarks "
                "(session_key, session_id, absorbed_turns, frozen_context) "
                "VALUES (?, ?, ?, ?)",
                (scope, sessione["session_id"], inizio, congelato),
            )
    storia = SEPARATORE_GUSCI.join(_format_turns(scambio, compatto=True) for scambio in _scambi(dentro))
    return congelato, storia


def tracked_message_ids(scope: str) -> list[int]:
    """message_id della sessione attiva (per il wipe Telegram al /clear)."""
    return [int(t["message_id"]) for t in load_turns(scope) if t.get("message_id")]


def fill_ratio(scope: str) -> float:
    """Quanto è piena la finestra di contesto (0..1). Stima grezza caratteri/4."""
    chars = sum(len(t.get("text", "")) for t in load_turns(scope))
    return min(1.0, (chars / 4) / _WINDOW_TOKENS)


def _summarize_to_memory(scope: str, turns: list[dict[str, Any]] | None = None, lang: str = "it",
                         *, rimanda: bool = True) -> None:
    fn = _components.component('_summarize_to_memory', None)
    return fn(scope, turns, lang, rimanda=rimanda) if fn is not None else None


def rotate_if_stale(scope: str, lang: str = "it") -> bool:
    """Auto-/clear dopo inattività (config.SESSION_IDLE_HOURS, 0 = off): il
    'buongiorno' del mattino apre una giornata nuova, non la coda del filo di
    ieri notte. Rotazione IMMEDIATA (economica); il riassunto in memoria gira
    in background (di mattina il server locale può essere spento: mai bloccare il primo
    messaggio). Niente wipe Telegram: i messaggi vecchi restano in chat."""
    try:
        if not config.SESSION_IDLE_HOURS:
            return False
        turns = load_turns(scope)
        if not turns:
            return False
        try:
            last = datetime.fromisoformat(str(turns[-1].get("ts")))
        except (TypeError, ValueError):
            return False
        idle_h = (datetime.now(timezone.utc) - last).total_seconds() / 3600
        if idle_h < config.SESSION_IDLE_HOURS:
            return False
        logger.info("session of %s idle for %.1fh: automatic rotation", scope, idle_h)
        with db.connect() as conn:
            conn.execute("UPDATE chat_sessions SET active = 0 WHERE scope = ? AND active = 1",
                         (scope,))
        _create_session(scope)
        config.SHARED_POOL.submit(_summarize_to_memory, scope, turns, lang)
        return True
    except Exception:   # best-effort: mai rompere il pipeline per la rotazione
        logger.exception("rotate_if_stale failed (scope=%s)", scope)
        return False


def clear_session(scope: str, *, summarize: bool = True, lang: str = "it") -> dict[str, Any]:
    """Chiude la sessione attiva e ne apre una nuova. Ritorna gli id-messaggio da
    cancellare su Telegram e il nuovo session_id. Il wipe Telegram lo fa il canale.

    Se esiste una domanda L1 pendente nello scope, la cancella qui così /clear
    riparte davvero pulito."""
    try:
        dialogo_l1 = _components.component('dialogo_l1')
        dialogo_l1.cancella_pendente(scope)
    except Exception:
        logger.exception("L1 pending cleanup failed (scope=%s)", scope)
    ids = tracked_message_ids(scope)
    if summarize:
        _summarize_to_memory(scope, lang=lang)
    with db.connect() as conn:
        conn.execute("UPDATE chat_sessions SET active = 0 WHERE scope = ? AND active = 1", (scope,))
    new = _create_session(scope)
    return {"deleted_ids": ids, "new_session_id": new["session_id"]}
