"""
Telegram finto — si parla a Kairos come ci parla l'autore, e si vede il dietro
=================================================================
Entra dalla stessa porta del canale vero: `InboundMessage(channel="telegram")`
con il chat_id dell'autore da `config/users.yaml`, dritto in `pipeline.process`.
Quindi passano davvero: profilo, manopole della personalità, hook pre_route
(filone, pendenze, sovracontesto, budget), router, L1 con i daimon come tool,
hook transform_output (briciole).

Serve perché i test unitari dicono che i pezzi funzionano, non che Kairos
risponde bene. Le due cose si sono già smentite a vicenda su questo progetto:
un modello che passava BFCL ha poi fallito 4 scenari reali su 6.

⚠️ **Non scrive nella conversazione vera dell'autore.** La cartella dei JSONL è
dirottata in una copia usa-e-getta: senza, i turni finti finirebbero nella
storia che il notturno compila nella sua wiki. Il DB (bollette, documenti) e
la wiki si leggono VERI — è il punto: le risposte devono stare su dati reali —
ma da una COPIA fatta all'avvio (`isola_dati`): nell'originale non si scrive.

Uso:
    uv run python tools/telegram_finto.py                 # il giro standard
    uv run python tools/telegram_finto.py "domanda tua"   # una domanda sola
    uv run python tools/telegram_finto.py --tieni-storia  # non azzerare i JSONL
    uv run python tools/telegram_finto.py --chat-id 123 "ciao"  # un altro utente
"""
from __future__ import annotations

import atexit
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

# ⚠️ PRIMA di importare kairos: il banco non insegna al processo di produzione.
os.environ.setdefault("KAIROS_MEMORY_READ_ONLY", "1")
os.environ.setdefault("KAIROS_NOTIFICHE_OFF", "1")   # nessun messaggio a persone vere
# La traccia dei gusci serve a leggere cosa e' successo dentro il turno: resta
# nella cartella vera delle tracce, e' fatta per essere letta dopo.
os.environ.setdefault("KAIROS_TRACCIA_GUSCI", "1")

_DATI_VERI = Path(__file__).resolve().parents[1] / "data"


def isola_dati(cartella: Path, dati: Path = _DATI_VERI) -> dict[str, Path]:
    """Copia DB e wiki veri in `cartella` e punta Kairos sulle copie.

    ⛔ Il 26/09 il collaudo scriveva nel DB vero: un fatto salvato al caso 4
    («il mercoledi' lavoro da casa») e' ricomparso al caso 6, e i turni sospesi
    finivano in `chat_sessions` di produzione. Leggere i dati veri resta il
    punto (le bollette, i documenti): quindi una COPIA fatta all'avvio, mai
    l'originale.

    ⚠️ La copia passa dall'API di backup di SQLite, non da `shutil.copy`: il DB
    e' in WAL e il file da solo non ha le scritture non ancora consolidate.
    Va chiamata PRIMA che `kairos.config` sia importato: legge l'ambiente una
    volta sola.
    """
    cartella.mkdir(parents=True, exist_ok=True)
    db_copia = cartella / "kairos.db"
    sorgente = dati / "kairos.db"
    if sorgente.exists():
        # mode=ro: il DB vero non viene mai aperto in scrittura, nemmeno qui.
        src = sqlite3.connect(f"file:{sorgente}?mode=ro", uri=True)
        dst = sqlite3.connect(db_copia)
        src.backup(dst)
        src.close()
        dst.close()
    wiki_copia = cartella / "wiki"
    wiki_vera = Path(os.environ.get("KAIROS_WIKI_ROOT", dati / "wiki"))
    if wiki_vera.is_dir():
        shutil.copytree(wiki_vera, wiki_copia, dirs_exist_ok=True)
    wiki_copia.mkdir(exist_ok=True)
    # Gli obiettivi dell'utente (tool L1 di `hooks/obiettivi.py`) stanno in
    # file sotto `data/heartbeat`, fuori dal DB: `_prepara` li dirotta qui.
    if (dati / "heartbeat").is_dir():
        shutil.copytree(dati / "heartbeat", cartella / "heartbeat", dirs_exist_ok=True)
    os.environ["KAIROS_DB_PATH"] = str(db_copia)
    os.environ["KAIROS_WIKI_ROOT"] = str(wiki_copia)
    return {"db": db_copia, "wiki": wiki_copia}


# Chi ha gia' scelto un DB (banco_osvaldo, i test) o ha gia' caricato kairos
# decide lui: qui si isola solo il caso di chi parte da questo file.
_COPIA: Path | None = None
if "KAIROS_DB_PATH" not in os.environ and "kairos.config" not in sys.modules:
    _COPIA = Path(tempfile.mkdtemp(prefix="kairos_finto_"))
    isola_dati(_COPIA)
    atexit.register(shutil.rmtree, _COPIA, True)

CHAT_ID = "1"                       # l'autore, da config/users.yaml

# Le domande del giro standard: una che ha una verità nel DB, una chiacchiera,
# e la stessa domanda ripetuta per far salire il conto dei ritorni sul filone
# (è ciò che alimenta il sovracontesto).
GIRO = [
    "Quanto ho speso di gas quest'anno?",
    "E la luce?",
    "Chi è il mio fornitore del gas?",
    "ciao, tutto bene?",
]


def _prepara_console() -> None:
    """Evita crash su console Windows CP1252 quando il banco stampa Unicode."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(errors="replace")
        except (TypeError, ValueError):
            pass


def sessione_finta(cartella: Path, scope: str = "luca", pulisci: bool = True):
    """Contesto: per la durata del blocco lo scope parla in una sessione usa-e-getta.

    ⚠️ Non basta spostare `_CHAT_DIR`: il percorso del file di sessione sta nel
    **DB** (`chat_sessions.file_path`), quindi con la sessione vera ancora
    attiva i turni finti finivano nel file vero. Qui la si mette da parte e si
    rimette com'era all'uscita — anche se il banco esplode a metà.
    """
    from contextlib import contextmanager

    from kairos.core import chat_session, db

    @contextmanager
    def _ctx():
        if pulisci and cartella.exists():
            for f in cartella.rglob("*.jsonl"):
                f.unlink()
        cartella.mkdir(parents=True, exist_ok=True)
        chat_session._CHAT_DIR = cartella      # type: ignore[attr-defined]
        with db.connect() as conn:
            # Se un banco precedente è stato ammazzato (-9, timeout), la sua
            # sessione finta è rimasta attiva: Kairos ripartirebbe scrivendo
            # nella temp. Si spegne qui, prima di guardare qual è quella vera.
            # La temp la dice il sistema: su Windows non e' /tmp ma %TEMP%.
            conn.execute("UPDATE chat_sessions SET active = 0 "
                         "WHERE scope = ? AND (file_path LIKE '/tmp/%' OR file_path LIKE ?)",
                         (scope, tempfile.gettempdir().rstrip("\\/") + "%"))
            riga = conn.execute(
                "SELECT session_id FROM chat_sessions WHERE scope = ? AND active = 1 "
                "ORDER BY started_at DESC LIMIT 1", (scope,)).fetchone()
            vera = riga["session_id"] if riga else None
            conn.execute("UPDATE chat_sessions SET active = 0 WHERE scope = ?", (scope,))
        finta = chat_session._create_session(scope)["session_id"]
        try:
            yield cartella
        finally:
            with db.connect() as conn:
                conn.execute("UPDATE chat_sessions SET active = 0 WHERE session_id = ?",
                             (finta,))
                if vera:
                    conn.execute("UPDATE chat_sessions SET active = 1 WHERE session_id = ?",
                                 (vera,))
    return _ctx()


def _prepara() -> None:
    """Accende il motore (le estensioni si registrano a import-time)."""
    from kairos.core import db, discovery
    from kairos.core import router  # noqa: F401 — DDL regex_rules prima di init_db

    esito = discovery.discover_extensions()
    print(f"estensioni: {len(esito['loaded'])} caricate, {len(esito['failed'])} fallite")
    if esito["failed"]:
        print("  FALLITE:", esito["failed"])
    # Stesso Guscio A del processo padre della corsa (leggi_file del banco).
    from tools.banco_dei_banchi.ambiente import assicura_lettore_file_nei_figli
    assicura_lettore_file_nei_figli()
    if _COPIA is not None:
        from kairos.extensions.hooks import obiettivi
        obiettivi._DIR = _COPIA / "heartbeat"      # type: ignore[attr-defined]
    db.init_db()


def chiedi(testo: str, n: int = 1, chat_id: str = CHAT_ID,
           allegati: list[dict] | None = None,
           con_meta: bool = False,
           meta_extra: dict | None = None) -> str | tuple[str, dict[str, object]]:
    """Un messaggio come lo manderebbe Telegram, e la risposta che vedrebbe l'utente.

    ⚠️ `chat_id` è un parametro e non più una costante: il 12/08 il banco delle
    due giornate ha fatto parlare l'utente di prova con il chat_id dell'autore, e
    due battute di un'altra persona sono finite nella SUA storia vera. Chi manda
    il messaggio è la prima cosa che un banco deve poter dire.
    """
    # KV-ospite: ripesca/allucinazioni chiamano `chiedi` senza `_prepara`
    # (giro-2045: ospite A=11651 senza leggi_file). Stesso allineamento del padre.
    from tools.banco_dei_banchi.ambiente import assicura_lettore_file_nei_figli
    assicura_lettore_file_nei_figli()
    from kairos.core import context, pipeline
    from kairos.core.schemas import InboundMessage

    inbound = InboundMessage(
        user_id=chat_id,
        text=testo,
        channel="telegram",
        attachments=list(allegati or []),
        has_image=any(a.get("type") == "image" for a in (allegati or [])),
        # ⚠️ `allegato_da_chat` lo mette SEMPRE il canale vero
        # (channels/telegram.py:1015) e senza di lui il contabile ricarica il
        # file su Dropbox: un banco che manda file gia' archiviati li
        # ricaricherebbe sopra a se stessi. Chi manda allegati lo passa qui.
        meta={"chat_id": int(chat_id), "message_id": 900_000 + n,
              **(meta_extra or {})},
    )
    # Il contesto lo ricostruiamo per farci stampare il dietro: pipeline se ne
    # costruisce uno suo identico (stesso profilo, stessi hook).
    partito = time.monotonic()
    outbound = pipeline.process(inbound)
    durata = time.monotonic() - partito

    ctx = context.build_context(inbound)
    from kairos.core.registries import run_hooks
    run_hooks("pre_route", inbound, ctx)      # per leggere filone/sovracontesto
    from kairos.extensions.hooks import briciole, iniziativa

    scope = ctx.extra.get("session_key") or ctx.memory_scope
    # ⚠️ Il turno di Kairos lo scrive IL CANALE (channels/telegram.py:273), non
    # la pipeline. Entrando da `pipeline.process` il banco saltava quel passo:
    # nella storia finivano solo le battute dell'utente, cioe' la meta' corta.
    # Misurato il 31/08 sul discorso lungo: 55 record per 55 scambi, 598 token
    # di storia contro un budget di 6.000 — ogni misura di contesto fatta su
    # questo banco e altri copioni lunghi partivano da una
    # conversazione dimezzata, e il troncamento non poteva scattare mai.
    # Col motore a gusci il turno lo registra gia' la pipeline (dal 27/09,
    # eecf9cf3): riscriverlo qui raddoppiava ogni risposta nella storia, e al
    # 2° tentativo Aider il Dedalo leggeva due volte il codice citato da D.
    # Stesso controllo del canale vero.
    if not (outbound.meta or {}).get("_sessione_gusci_registrata"):
        from kairos.core import chat_session
        chat_session.append_turn(scope, "assistant", outbound.text or "")
    print(f"\n{'─' * 70}\n[luca] {testo}\n")
    print(f"[kairos] {outbound.text}\n")
    print(f"  ⏱  {durata:.1f}s"
          f" | filone={ctx.extra.get('filone')!r}"
          f" | pensiero={ctx.extra.get('pensiero')}"
          f" | iniziativa={iniziativa.carica(scope)}")
    fallback_turn = dict((outbound.meta or {}).get("fallback_turn") or {})
    if fallback_turn:
        print(f"  fallback={fallback_turn.get('path')} | modello={fallback_turn.get('model')}")
    if ctx.extra.get("sovracontesto"):
        print(f"  📎 sovracontesto: {ctx.extra['sovracontesto']}")
    if ctx.extra.get("pendenze"):
        print(f"  🧵 pendenze: {[p['cosa'] for p in ctx.extra['pendenze']]}")
    print(f"  🍞 briciole: {briciole.quadro(scope)}")
    risposta = outbound.text or ""
    if con_meta:
        return risposta, dict(outbound.meta or {})
    return risposta


def premi_archivia(scope: str, path: str, filename: str = "") -> str:
    """Preme il bottone «📥 Archivia ora» che il canale vero mostra sugli allegati.

    ⚠️ Senza questo un banco misura una cosa falsa. Il 12/08 avevo mandato una
    bolletta cinque volte e contato zero documenti in archivio, credendo a un
    guasto: invece il contabile ha l'ordine ESPLICITO di non archiviare da sé
    («il canale mostra all'utente i bottoni dedicati e attende la sua scelta»).
    Il documento entra in archivio quando l'utente preme, non quando lo manda.
    """
    from kairos.extensions.jobs import archivia_file as af

    return af.archivia_file(scope=scope, path=path, filename=filename or Path(path).name)


def main() -> None:
    _prepara_console()
    argv = sys.argv[1:]
    chat_id = CHAT_ID
    if "--chat-id" in argv:
        i = argv.index("--chat-id")
        chat_id = argv[i + 1]
        del argv[i:i + 2]
    argomenti = [a for a in argv if not a.startswith("--")]
    tieni = "--tieni-storia" in argv
    logging.basicConfig(
        level=logging.INFO,
        format="    · %(name)s: %(message)s",
        stream=sys.stdout,
    )
    for rumoroso in ("httpx", "httpcore", "urllib3", "agno", "openai"):
        logging.getLogger(rumoroso).setLevel(logging.WARNING)

    _prepara()
    from kairos import config
    from kairos.core import users

    scope = users.profile_for(chat_id)["memory_scope"]
    cartella = Path(tempfile.gettempdir()) / "kairos_telegram_finto" / "chat"
    with sessione_finta(cartella, scope=scope, pulisci=not tieni):
        print(f"storia finta in {cartella} | DB {config.DB_PATH}"
              f" | chat_id {chat_id} (scope {scope})\n")
        for n, domanda in enumerate(argomenti or GIRO, start=1):
            chiedi(domanda, n, chat_id=chat_id)


if __name__ == "__main__":
    main()
