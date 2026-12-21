"""
Scrivere codice col modello di Kairos — mestiere condiviso, non di un daimon

CODICE:
  scrivi_codice.py  entrata: `scrivi_col_modello()`, `contesto_progetto()`

=================================================================
Lo usano il `dedalo` (che scrive su progetti) e il `demiurgo` (che scrive daimon
nuovi). Sta qui e non dentro uno dei due perche' due copie divergono senza che
nessuno se ne accorga: e' l'accoppiamento misurato il 02/09, quando togliere un
daimon ha rotto due estensioni e i test di contratto non se ne sono accorti.
"""

from __future__ import annotations

from kairos.core import registries as _components
from kairos.core import placeholders as _placeholders

import hashlib
import logging
import re
from pathlib import Path

rifiuto_segnaposto = _components.component('pii_locale', _placeholders).rifiuto_segnaposto

logger = logging.getLogger("kairos.scrivi_codice")


# ═════════════════════════════════════════════════════════════════
# Scrivere codice col PROPRIO modello, non con una CLI di qualcun altro
# ═════════════════════════════════════════════════════════════════
#
# ⛔ Fino al 17/09 `esegui_task` appaltava tutto a `codex exec`, e senza quella
# CLI rispondeva «codex CLI non trovata sul server».
#
# Il caso che lo ha bocciato e' quello vero, detto dall'admin: **un utente non ha
# codex ne' nient'altro installato**. Il nipote gli ha scaricato la repo, l'ha
# installata e gli ha detto «nonno, provalo». Su quella macchina c'e' Kairos e
# basta — quindi un dedalo che dipende da una CLI esterna non e' un dedalo
# imperfetto: e' un dedalo che non esiste.
#
# Adesso il codice lo scrive il modello del dedalo (catena `daimon:dedalo:codice`,
# oggi `qwen3.6-35b-a3b`), e la sua misura c'e': external-task external-task, 225 problemi
# ufficiali, 19,1% contro l'8,0% di gemma (`REFERTO_external-task_external-task.md`).

#: File interi fra marcatori. ⚠️ NON JSON: il codice dentro una stringa JSON va
#: sfuggito, e un modello che sbaglia una virgoletta perde tutto il file. I
#: marcatori testuali reggono qualunque contenuto, ed e' la stessa scelta gia'
#: misurata nel Guscio C: 11 marcatori su 30 contro 0 tool su 30.
_FILE_SCRITTO = re.compile(
    r"^===\s*FILE:\s*(?P<percorso>[^\n=]+?)\s*===\s*\n(?P<corpo>.*?)^===\s*(?-i:END FILE)\s*===",
    re.MULTILINE | re.DOTALL,
)
# Alcuni modelli restituiscono il formato comune «nome del file + fence» anche
# quando il compito chiede file interi. L'intestazione deve essere una riga
# autonoma: così una parola con estensione dentro il codice non diventa un
# percorso. La gabbia e la normalizzazione del percorso restano in
# `scrivi_file`, come per il formato canonico.
_FILE_IN_FENCE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*)?(?P<percorso>[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\.[A-Za-z0-9]+)(?:\*\*)?\s*$\n"
    r"\s*```[^\n]*\n(?P<corpo>.*?)^\s*```\s*$",
    re.MULTILINE | re.DOTALL,
)

_SPORCIZIA_PERCORSO = str.maketrans({segno: "" for segno in "*`\"'“”‘’"})

_COME_SI_RISPONDE = (
                        'Write each file in FULL between two markers, exactly like this:\n'
                        '\n'
                        '=== FILE: path/relative/to/project.py ===\n'
                        '<complete file contents, from the first line to the last>\n'
                        '=== END FILE ===\n'
                        '\n'
                        'Rules:\n'
                        '- the content is the ENTIRE file, not a fragment or a diff: what you\n'
                        '  write replaces the file;\n'
                        '- one marker per file, with no other text between markers;\n'
                        '- paths are relative to the project folder, never absolute and never containing `..`;\n'
                        '- outside the markers you may write one or two lines of explanation, no more;\n'
                        '- if you do not need to touch a file, do not write it.'
                    )


_SOLO_FILE = (
    "\n\nYou write the files. Do not hand the work to anyone, write HANDOFF "
    "or explain. Do not use tool_calls. Do not call execute_task: reply ONLY "
    "with the blocks === FILE: … === / === END FILE ===."
)


def _senza_recinto(corpo: str) -> str:
    """Toglie il recinto ```lingua … ``` che il modello mette dentro il file.

    external-task del 30/09: «alphametics.go:1:1: expected 'package', found ``».
    Solo se il recinto avvolge TUTTO: un markdown che apre e chiude con due
    blocchi diversi ha altri recinti dentro, e va lasciato com'e'.
    """
    righe = corpo.strip("\n").splitlines()
    if (
        len(righe) >= 2 and righe[0].strip().startswith("```") and righe[-1].strip() == "```"
        and not any(r.strip().startswith("```") for r in righe[1:-1])
    ):
        return "\n".join(righe[1:-1]) + "\n"
    return corpo


_FUORI = {".git", ".cestino_dedalo", "__pycache__", "node_modules", ".venv", "venv", "build", "target",
          "dist", ".gradle", ".idea", ".pytest_cache", ".mypy_cache"}


def provenienza_file(p: Path, file: Path) -> str:
    """Distingue dai file ricevuti quelli creati dal coder, senza scartarli."""
    try:
        relativo = file.resolve().relative_to(p.resolve()).as_posix()
        registro = p / ".git" / "kairos_dedalo_creati"
        if registro.is_file() and relativo in registro.read_text(encoding="utf-8").splitlines():
            return "[File created by Dedalo; absent before its first write]\n"
    except (OSError, ValueError, UnicodeError):
        logger.debug("Provenienza del file non disponibile", exc_info=True)
    return ""


def contesto_progetto(p: Path, tetto: int = 24_000) -> str:
    """L'albero del progetto e il contenuto dei file, entro un tetto.

    ⚠️ Un tetto e non tutto: un progetto vero non ci sta in un contesto, e
    riempirlo di file irrilevanti fa scrivere peggio. Prima i file piu' piccoli:
    a parita' di spazio ne entrano di piu', e i giganti sono quasi sempre dati.
    """
    # Ogni sorgente di testo, qualunque linguaggio (03/10, codex: con la lista
    # .py/.md/... lo scrittore vedeva vuoto ogni progetto Java, JS, C++, Rust).
    # Fuori le cartelle di dipendenze e di build: in un progetto vero sono
    # migliaia di file che non sono del progetto.
    # ponytail: elenco fisso di nomi comuni; un .gitignore letto sarebbe piu' preciso.
    file = sorted(
        (f for f in p.rglob("*")
         if f.is_file()
         and not _FUORI.intersection(f.relative_to(p).parts)
         and f.stat().st_size <= tetto),
        key=lambda f: f.stat().st_size,
    )
    if not file:
        return "(il progetto e' vuoto)"
    pezzi, usati, esclusi = [], 0, []
    for f in file:
        try:
            testo = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        rel = f.relative_to(p).as_posix()
        blocco = provenienza_file(p, f) + f"--- {rel} ---\n{testo}\n"
        if usati + len(blocco) > tetto:
            esclusi.append(rel)
            continue
        pezzi.append(blocco)
        usati += len(blocco)
    if esclusi:
        pezzi.append(f'(not shown because it does not fit: {len(esclusi)} files, including {', '.join(esclusi[:20])})')
    return "\n".join(pezzi)


def scrivi_col_modello(p: Path, istruzioni: str, *,
                       ruolo: str = "daimon:dedalo:codice",
                       contesto: str | None = None,
                       messaggi_prima: list[object] | None = None,
                       ) -> tuple[list[str], str]:
    """Fa scrivere i file al modello. Ritorna `(scritti, errore)`.

    `ruolo` e' la catena da usare: chi scrive codice passa la sua, cosi' il
    modello si sceglie dal manifest di chi chiama e non da qui.
    `contesto`, se fornito, e' gia' pronto e sostituisce la scansione di `p`.
    """
    from kairos.core import context, gusci, llm

    materiale = contesto if contesto is not None else contesto_progetto(p)

    prosecuzioni = gusci.PROSECUZIONI.get()
    fotografie = prosecuzioni.setdefault("file_scrittore", {}) if prosecuzioni is not None else {}
    chiave = str(p.resolve())
    precedente, segno_precedente = fotografie.get(chiave, (None, None))
    materiale_intero = materiale
    segno_snapshot = f"[Project snapshot {hashlib.sha256(materiale.encode()).hexdigest()}]"
    # Il diff ha senso solo se lo snapshot precedente e' ancora nei messaggi
    # della prosecuzione. Una nuova strada o una chiamata autonoma riparte intera.
    if precedente is not None and messaggi_prima and any(
        segno_precedente in str(getattr(m, "content", "") or "") for m in messaggi_prima
    ):
        from difflib import unified_diff

        materiale = "Changes since the previous project snapshot (unified diff):\n" + "".join(unified_diff(
            precedente.splitlines(keepends=True), materiale.splitlines(keepends=True),
            fromfile="previous project", tofile="current project",
        ))
    prompt = (
        (
            f'# The project\n'
            f'\n'
            f'{materiale}\n'
            f'{segno_snapshot}\n'
            f'\n'
            f'# What you must do\n'
            f'\n'
            f'{istruzioni}'
        )
    )
    # Schema del 30/09: dentro un turno lo scrittore riprende il materiale della
    # fase e la stessa testa di strumenti, e mette le sue regole in fondo. Fuori
    # dal motore resta A piu' le regole (banco 28/09: senza A raffreddava lo slot).
    # Le regole per ultime, e chi e': dentro un turno lo scrittore vede tutto il
    # lavoro, e senza questa riga rispondeva come Kairos («non posso scrivere
    # file, passo a Dedalo») invece che coi blocchi (external-task del 30/09).
    system, prompt, ctx = gusci.chiamata_in_fondo(
        _COME_SI_RISPONDE + _SOLO_FILE, prompt, istruzioni_dopo=True,
    )
    testa = {}
    if ctx is not None and llm.complete_role_accetta_testa():
        testa = {"tools": context.strumenti_di_testa(ctx), "tool_choice": "none"}
        if messaggi_prima is not None:
            # R11: come Dedalo, o il server rifa' la testa e la cache cade ad A
            # (01/10: 9.720 riusati invece di ~11.000). Misurato: senza
            # tool_choice lo scrittore in continuazione scrive i file 3 su 3.
            del testa["tool_choice"]
    diagnostica: dict[str, str] = {}
    continuazione = (
        {"messaggi_prima": messaggi_prima} if messaggi_prima is not None else {}
    )
    try:
        raw, modello = llm.complete_role(
            ruolo, prompt, system=system,
            senza_pensiero=True, max_tokens=8000,
            valida=lambda t: bool(
                _FILE_SCRITTO.search(t or "") or _FILE_IN_FENCE.search(t or "")
            ),
            diagnostica=diagnostica,
            **continuazione,
            **testa,
        )
        conversazione = getattr(raw, "_kairos_messages", None)
        if messaggi_prima is not None and conversazione:
            messaggi_prima[:] = conversazione
            fotografie[chiave] = (materiale_intero, segno_snapshot)
    except Exception as exc:
        return [], f'the model did not respond: {type(exc).__name__}'
    if not (raw or "").strip():
        if diagnostica.get("ultimo_testo"):
            return [], (
                "nessuna risposta conteneva === FILE: === "
                f"(ultimo modello provato: {diagnostica['ultimo_modello']})"
            )
        # ⛔ Risposta vuota NON e' «non c'era niente da fare»: e' un guasto.
        # Col pensiero acceso e' il sintomo classico (finish_reason=length).
        ultimo = modello or diagnostica.get("ultimo_modello") or "nessuno"
        return [], f"il modello ({ultimo}) ha risposto vuoto"

    blocchi = list(_FILE_SCRITTO.finditer(raw))
    if not blocchi:
        blocchi = list(_FILE_IN_FENCE.finditer(raw))
    for m in blocchi:
        if fatto := rifiuto_segnaposto(m.group("percorso"), m.group("corpo")):
            return [], fatto
    scritti = [rel for m in blocchi
               if (rel := scrivi_file(p, m.group("percorso"), _senza_recinto(m.group("corpo"))))]
    if not scritti:
        if any(_nel_core(p / m.group("percorso").strip()) for m in blocchi):
            return [], RIFIUTO_CORE
        return [], ((
                        f'the model replied but did not write any files in the required format:\n'
                        f'{raw[-600:]}'
                    ))
    return scritti, ""


_CORE = Path(__file__).resolve().parents[2] / "core"
RIFIUTO_CORE = "percorso protetto: core di Kairos"


def _nel_core(dest: Path) -> bool:
    return dest.resolve().is_relative_to(_CORE)


def rifiuto_scrittura(p: Path, percorso: str) -> str:
    """Il fatto da dare al modello quando `scrivi_file` ha detto None."""
    if _nel_core(p / percorso.strip()):
        return RIFIUTO_CORE
    return f"path rejected: '{percorso}' must stay inside the project."


def risolvi_percorso_file(
    p: Path, percorso: str, *, da_prosa: bool = False, contesto: str | None = None,
) -> str | None:
    """Risolve senza scrivere; un nome dedotto dalla prosa deve gia' esistere.

    Un nome senza cartella puo' risolvere un omonimo unico nel progetto; con `contesto`
    (il testo del turno) solo se il percorso dell'omonimo vi compare.
    Le consegne con percorso esplicito possono invece creare file nuovi.
    """
    rel = percorso.strip().translate(_SPORCIZIA_PERCORSO).strip()
    # Il modello ripete spesso il percorso assoluto della consegna: se sta
    # dentro il progetto vale come relativo (external-task del 30/09: rifiutato, il
    # file restava lo stub).
    # is_absolute e non startswith("/"): su Windows e' «C:\\…» (review 01/10, D11).
    if Path(rel).is_absolute() and Path(rel).resolve().is_relative_to(p.resolve()):
        rel = Path(rel).resolve().relative_to(p.resolve()).as_posix()
    # Il modello ripete a volte il nome del progetto davanti al file
    # («go-bottle-song/bottle_song.go»): il file finiva in una sottocartella
    # e quello vero restava lo stub (scatola nera, external-task 01/10).
    if rel.startswith(f"{p.name}/") and not (p / p.name).is_dir():
        rel = rel[len(p.name) + 1:]
    # 08/10, giro dei 225 (progetto client): «perfect-numbers/check.cpp», col nome
    # dell'ESERCIZIO davanti (solo una parte del nome del progetto): il file finiva in
    # una sottocartella nuova e Dedalo ricompilava 5 volte quello vecchio nella radice.
    primo, _, resto = rel.partition("/")
    parole_progetto = "-" + "-".join(re.split(r"[-_]", p.name.casefold())) + "-"
    parole_primo = "-" + "-".join(re.split(r"[-_]", primo.casefold())) + "-"
    if resto and not (p / primo).exists() and parole_primo in parole_progetto:
        rel = resto
    # ⛔ Guardia del core (KAIROS_AGORA_DISEGNO §1): punto unico delle scritture
    # del coder. Risolto = anche `..` e symlink; vale pure se il progetto sta nel core.
    if _nel_core(p / rel):
        logger.warning("dedalo: scrittura nel core rifiutata: %r", rel)
        return None
    # ⛔ La gabbia vale anche per cio' che dice il modello: un percorso
    # assoluto o con `..` uscirebbe dal progetto.
    if (
        not rel
        or Path(rel).is_absolute()
        or rel.startswith("/")
        or "\\" in rel
        or ".." in Path(rel).parts
        or any(c in rel for c in "*?[]{}")
    ):
        logger.warning("dedalo: percorso rifiutato dal modello: %r", rel)
        return None
    # Solo il nome, e nel progetto c'e' UN file con quel nome altrove: e' quello
    # (scatola nera 02/10, progetto client: «Transpose.java» nella radice, lo stub
    # in src/main/java restava intatto). Un fatto che il codice sa (R8).
    if "/" not in rel and not (p / rel).exists():
        # ponytail: rglob su tutto il progetto, lento con node_modules enormi; potare le cartelle se pesa.
        esclusi = _FUORI if da_prosa else {".git", ".cestino_dedalo"}
        omonimi = [f for f in p.rglob(rel) if f.is_file()
                   and not esclusi.intersection(f.relative_to(p).parts)]
        omonimo = omonimi[0].relative_to(p).as_posix() if len(omonimi) == 1 else ""
        # a scratch «check.py» replaced package/core/computation/check.py, a module the
        # turn had never shown. A bare name means a file the model has seen; otherwise it is a new file.
        if omonimo and contesto is not None and omonimo not in contesto.replace("\\", "/"):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.omonimo_mai_visto", omonimo)
        elif omonimo:
            rel = omonimo
        elif da_prosa:
            # Un nome dedotto da una frase non autorizza un file nuovo in radice.
            # Nessun vocabolario: serve un omonimo unico o un percorso con cartella.
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.percorso_dedotto_non_valido", rel)
            return None
    dest = (p / rel).resolve()
    # La cartella stessa non e' un file: «.» (o il percorso assoluto del
    # progetto) faceva IsADirectoryError e perdeva gli altri file.
    if p.resolve() not in dest.parents:
        logger.warning("dedalo: percorso fuori dalla gabbia: %r", rel)
        return None
    return rel


def scrivi_file(p: Path, percorso: str, contenuto: str, *, contesto: str | None = None) -> str | None:
    """Scrive un file dentro il progetto `p`; ritorna il percorso relativo, o None se rifiutato."""
    if rifiuto_segnaposto(percorso, contenuto):
        return None
    rel = risolvi_percorso_file(p, percorso, contesto=contesto)
    if rel is None:
        return None
    dest = (p / rel).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    nuovo = not dest.exists()
    dest.write_text(contenuto, encoding="utf-8")
    if nuovo and (p / ".git").is_dir():
        # 09/10, review codex: rm toglie solo i file che Dedalo ha CREATO, registrati
        # qui (dentro .git: non entra nel progetto ne' nei diff).
        with open(p / ".git" / "kairos_dedalo_creati", "a", encoding="utf-8") as f:
            f.write(rel + "\n")
    return rel
