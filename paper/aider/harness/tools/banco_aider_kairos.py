"""Banco Aider-Polyglot attraverso Kairos intero.

Stesso insieme di esercizi del banco Aider (`polyglot-benchmark`, 225 casi),
stessi comandi di test, stesso `.aider.results.json` — cosi' `tools/appaia_aider.py`
confronta modello nudo vs Kairos sullo stesso modello.

Uso:
    .venv/bin/python tools/banco_aider_kairos.py --secco --num 3 --uscita /tmp/aider_kairos_prova
    .venv/bin/python tools/banco_aider_kairos.py --secco --num 1 --lingua python --con-esempio \\
        --uscita /tmp/aider_kairos_verde
    .venv/bin/python tools/banco_aider_kairos.py --num 5 --lingua python \\
        --modello-catene lmstudio:gemma-4-26b-a4b-it --uscita /tmp/aider_kairos_gemma
    # (Kairos vero: senza --secco; non ancora nella catena di collaudo)

--secco: solo copia + test sulla soluzione originale (stub → test rossi;
con --con-esempio copia la soluzione di riferimento → test verdi).
--modello-catene: forza ogni catena (orientamento, D, daimon, Ciclope, fallback)
sul modello dato, solo nella copia DB del banco; poi controlla la traccia.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from contextlib import contextmanager, nullcontext
from pathlib import Path, PurePath
from typing import Any, Callable, Iterator

ROOT = Path(__file__).resolve().parents[1]
AIDER_ROOT = Path("/opt/bench-aider/aider")
ESERCIZI_DEFAULT = AIDER_ROOT / "tmp.benchmarks" / "polyglot-benchmark"
DOCKER_IMAGE = "aider-benchmark"
RESULTS_NAME = ".aider.results.json"
TIMEOUT_TEST = 60 * 3
GUASTO_TURNO_BREVE_S = 3.0
GUASTO_ATTESA_MAX_S = 30 * 60
GUASTO_ATTESA_INTERVALLO_S = 60

# Stessi comandi di aider/benchmark/benchmark.py::run_unit_tests
TEST_COMMANDS: dict[str, list[str]] = {
    ".py": ["pytest"],
    ".rs": ["cargo", "test", "--", "--include-ignored"],
    ".go": ["go", "test", "./..."],
    ".js": ["/aider/benchmark/npm-test.sh"],
    ".cpp": ["/aider/benchmark/cpp-test.sh"],
    ".java": ["./gradlew", "test"],
}

INSTRUCTIONS_ADDENDUM = """
####

Use the above instructions to modify the supplied files: {file_list}
Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.
Only use standard libraries, don't suggest installing any packages.
"""

#: Caratteri dell'uscita dei test rimandati al secondo tentativo (la coda).
CODA_ERRORE_TEST = 8_000

TEST_FAILURES = """
####

See the testing errors above.
The tests are correct, don't try and change them.
Fix the code in {file_list} to resolve the errors.

The real tests were run by the benchmark outside your workspace; they are not available in it: do not search, download, rebuild or run tests locally as a source of truth. Fix the code using only the errors above, the instructions and the solution files.
"""

CHAT_ID_BANCO = "770019901"
SCOPE_BANCO = "banco_aider"
assert SCOPE_BANCO != "luca"

# Ruoli da forzare con --modello-catene: code pubbliche, alias storici e
# daimon del turno Aider (cervello + slot codice). La lista fissa evita di
# dipendere dalla discovery nei test; a runtime si unisce a all_roles().
RUOLI_CATENE_BANCO: tuple[str, ...] = (
    "pensiero", "notturno", "vista", "guardia", "riserva",
    "local", "cheap", "premium", "chat", "memory", "agent",
    "collaudo", "wiki", "vision", "ocr", "fallback", "image",
    "daimon:dedalo", "daimon:dedalo:codice",
    "daimon:demiurgo", "daimon:navigatore", "daimon:archiviatore",
)


# ---------------------------------------------------------------------------
# Catene forzate (--modello-catene)
# ---------------------------------------------------------------------------

def normalizza_id_modello(model_id: str) -> str:
    """`lmstudio:…` senza provider → `localrouter:lmstudio:…` (come in produzione)."""
    mid = (model_id or "").strip()
    if mid.startswith("lmstudio:"):
        return f"localrouter:{mid}"
    return mid


def forza_catene_nel_db(db_path: Path, model_id: str,
                       ruoli: tuple[str, ...] | list[str] | None = None) -> list[str]:
    """Scrive override `[model_id]` in `routing_chains` SOLO su `db_path`.

    Non tocca il DB vero: chi chiama passa la copia di `isola_dati`.
    Torna l'elenco dei ruoli scritti.
    """
    import sqlite3

    mid = normalizza_id_modello(model_id)
    if not mid:
        raise ValueError("modello-catene vuoto")
    destinazione = Path(db_path).resolve()
    # Guardia: mai scrivere sul DB di produzione del worktree/repo.
    vietati = {
        (ROOT / "data" / "kairos.db").resolve(),
        Path("/opt/kairos/data/kairos.db").resolve(),
    }
    if destinazione in vietati:
        raise RuntimeError(f"rifiuto di scrivere sul DB vero: {destinazione}")

    elenco = list(ruoli) if ruoli is not None else list(RUOLI_CATENE_BANCO)
    with sqlite3.connect(destinazione) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS routing_chains ("
            "role TEXT NOT NULL, position INTEGER NOT NULL, "
            "model_id TEXT NOT NULL, PRIMARY KEY (role, position))"
        )
        for ruolo in elenco:
            conn.execute("DELETE FROM routing_chains WHERE role = ?", (ruolo,))
            conn.execute(
                "INSERT INTO routing_chains (role, position, model_id) "
                "VALUES (?, 0, ?)",
                (ruolo, mid),
            )
        conn.commit()
    return elenco


def _applica_modello_catene(model_id: str) -> str:
    """Override DB sulla copia + tool_capable, cosi' i daimon non scappano sul cloud."""
    mid = normalizza_id_modello(model_id)
    db_path = Path(os.environ["KAIROS_DB_PATH"]).resolve()
    from kairos.core import daimon, model_policy

    ruoli = list(dict.fromkeys([*RUOLI_CATENE_BANCO, *model_policy.all_roles()]))
    forza_catene_nel_db(db_path, mid, ruoli)

    tool_capable = daimon._tool_capable
    daimon._tool_capable = lambda m: True if m == mid else tool_capable(m)
    daimon._cached_build.cache_clear()
    return mid


def modelli_estranei_nelle_tracce(
    scope: str,
    modello_atteso: str,
    *,
    da: float | None = None,
    radice_tracce: Path | None = None,
) -> list[dict[str, str]]:
    """Chiamate della traccia il cui `modello` non e' quello forzato.

    Ogni elemento: ``{"file", "modello"}``. Lista vuota = tutte le chiamate ok.
    """
    atteso = normalizza_id_modello(modello_atteso)
    if radice_tracce is None:
        radice_tracce = Path(
            os.environ.get("KAIROS_TRACCE_DIR")
            or os.environ.get("KAIROS_TRACCE_ROOT")
            or (ROOT / "data" / "tracce")
        )
    cartella = Path(radice_tracce) / scope
    if not cartella.is_dir():
        return []
    estranei: list[dict[str, str]] = []
    for f in sorted(cartella.glob("*.jsonl")):
        if da is not None and f.stat().st_mtime < da:
            continue
        try:
            linee = f.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in linee:
            if not line.strip():
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("tipo") != "chiamata":
                continue
            usato = normalizza_id_modello(str(o.get("modello") or ""))
            # 19/11 pod: il gateway unico registra l'id senza `localrouter:`; e' lo stesso modello.
            if usato and usato.removeprefix("localrouter:") != atteso.removeprefix("localrouter:"):
                estranei.append({"file": f.name, "modello": usato})
    return estranei


def controlla_modello_nelle_tracce(
    scope: str,
    modello_atteso: str,
    *,
    da: float | None = None,
    radice_tracce: Path | None = None,
) -> None:
    """Fallisce rumorosamente se una chiamata del turno ha usato un altro modello."""
    estranei = modelli_estranei_nelle_tracce(
        scope, modello_atteso, da=da, radice_tracce=radice_tracce,
    )
    if not estranei:
        return
    atteso = normalizza_id_modello(modello_atteso)
    pezzi = ", ".join(f"{e['file']}:{e['modello']}" for e in estranei[:8])
    raise RuntimeError(
        f"modello-catene={atteso}: {len(estranei)} chiamate con modello diverso "
        f"({pezzi})"
    )


# ---------------------------------------------------------------------------
# Guasti d'impianto del gateway locale
# ---------------------------------------------------------------------------

def _nessun_modello_testo() -> str:
    """Testo esatto mostrato da Kairos quando tutte le catene sono esaurite."""
    try:
        from kairos.core.router_turno import NESSUN_MODELLO
        return NESSUN_MODELLO
    except Exception:
        return "Non riesco a pensare: nessuno dei modelli configurati ha risposto."


def _risposta_nessun_modello(risposta: str) -> bool:
    """True se la risposta e' il messaggio di indisponibilita' dei modelli.

    Kairos puo' premettere un avviso automatico sul fatto che la risposta non e'
    verificata; quello non e' contenuto della soluzione e non deve far partire i
    test sullo stub.
    """
    testo = (risposta or "").strip()
    marcatore = _nessun_modello_testo()[:40]
    if testo.startswith(marcatore):
        return True
    indice = testo.find(marcatore)
    if indice < 0:
        return False
    prefisso = testo[:indice].strip()
    if not prefisso:
        return True
    prefisso_pulito = prefisso
    if prefisso_pulito.startswith("[kairos]"):
        prefisso_pulito = prefisso_pulito[len("[kairos]"):].strip()
    if not prefisso_pulito:
        return True
    return (
        prefisso_pulito.startswith("⚠️")
        and "Non riesco a consultare" in prefisso_pulito
        and "non " in prefisso_pulito.casefold()
        and "verificat" in prefisso_pulito.casefold()
    )


def chiamate_riuscite_da_traccia(scope: str, da: float | None = None) -> int:
    """Conta chiamate LLM concluse nella traccia del turno."""
    radice = Path(os.environ.get("KAIROS_TRACCE_DIR", ROOT / "data" / "tracce")) / scope
    if not radice.is_dir():
        return 0
    riuscite = 0
    for f in radice.glob("*.jsonl"):
        if da is not None and f.stat().st_mtime < da:
            continue
        try:
            for line in f.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                o = json.loads(line)
                if o.get("tipo") == "chiamata" and isinstance(o.get("token"), dict):
                    riuscite += 1
        except (OSError, ValueError):
            continue
    return riuscite


def _cartella_tracce(scope: str) -> Path:
    return Path(os.environ.get("KAIROS_TRACCE_DIR", ROOT / "data" / "tracce")) / scope


def _risposta_traccia_utile(risposta: Any) -> bool:
    if not isinstance(risposta, dict):
        return False
    scelte = risposta.get("choices")
    if not isinstance(scelte, list):
        return False
    for scelta in scelte:
        if not isinstance(scelta, dict):
            continue
        messaggio = scelta.get("message")
        if isinstance(messaggio, dict) and str(messaggio.get("content") or "").strip():
            return True
        if str(scelta.get("text") or "").strip():
            return True
    return False


def _risposta_traccia_guasto_impianto(risposta: Any) -> bool:
    if not isinstance(risposta, dict):
        return False
    campi = (
        risposta.get("status"),
        risposta.get("error_code"),
        risposta.get("error_name"),
        risposta.get("title"),
        risposta.get("detail"),
        risposta.get("message"),
        risposta.get("error"),
    )
    testo = " ".join(str(c) for c in campi if c is not None).casefold()
    if not testo:
        return False
    try:
        from kairos.core import llm

        return llm.is_transient(RuntimeError(testo))
    except Exception:
        return any(
            marcatore in testo
            for marcatore in (
                "connection", "timeout", "unavailable", "502", "503", "504",
                "520", "530", "tunnel", "1033", "unknown model error",
            )
        )


def traccia_solo_guasti_modello(scope: str, da: float | None = None) -> bool:
    """True se nella traccia recente non c'e' nessuna risposta modello utile."""
    cartella = _cartella_tracce(scope)
    if not cartella.is_dir():
        return False
    viste = 0
    guasti = 0
    for f in cartella.glob("*.jsonl"):
        if da is not None and f.stat().st_mtime < da:
            continue
        try:
            linee = f.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in linee:
            if not line.strip():
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            risposta = o.get("risposta")
            if not isinstance(risposta, dict):
                continue
            viste += 1
            if _risposta_traccia_utile(risposta):
                return False
            if _risposta_traccia_guasto_impianto(risposta):
                guasti += 1
            else:
                return False
    return viste > 0 and viste == guasti


def turno_perso_per_guasto(risposta: str, durata_s: float, *, da: float | None = None) -> bool:
    """Riconosce un esercizio perso per guasto d'impianto, non per soluzione rossa."""
    testo = (risposta or "").strip()
    if _risposta_nessun_modello(testo):
        return True
    if testo.casefold().startswith("inferenza degenere:"):
        return True
    try:
        from kairos.core import llm as _llm
        if _llm.inferenza_degenere_rilevata():
            return True
    except Exception:
        pass
    if traccia_solo_guasti_modello(SCOPE_BANCO, da=da):
        return True
    # 502/520/524/upstream_idle che hanno esaurito le riprove del localrouter:
    # non e' una bocciatura di Kairos (bank-account 07/10).
    try:
        from kairos.extensions.providers import localrouter as _lr
        if _lr.riprove_impianto_esaurite():
            return True
    except Exception:
        pass
    if (durata_s < GUASTO_TURNO_BREVE_S and not testo
            and chiamate_riuscite_da_traccia(SCOPE_BANCO, da=da) == 0):
        return True
    return False


def _motivo_guasto_turno(risposta: str = "") -> str:
    """Motivo leggibile per results.json / log: distingue degenere dagli altri guasti."""
    if risposta.strip().casefold().startswith("inferenza degenere:"):
        return "inferenza degenere"
    try:
        from kairos.core import llm as _llm
        if _llm.inferenza_degenere_rilevata():
            return "inferenza degenere"
    except Exception:
        pass
    return "guasto impianto localrouter"


def _localrouter_pool() -> dict[str, dict[str, str]]:
    path = Path(os.environ.get("KAIROS_LOCALROUTERS_YAML", ROOT / "config" / "localrouters.yaml"))
    if not path.is_file():
        return {}
    import yaml

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, dict[str, str]] = {}
    for nome, cfg in raw.items():
        if not isinstance(cfg, dict):
            continue
        base = str(cfg.get("base") or "").rstrip("/")
        if base:
            out[str(nome)] = {"base": base, "key": str(cfg.get("key") or "")}
    return out


def gateway_locale_ok() -> bool:
    """True se almeno un localrouter del pool risponde sano a /health."""
    try:
        import httpx
    except Exception:
        return False
    for cfg in _localrouter_pool().values():
        headers = {
            "Authorization": f"Bearer {cfg['key']}",
            "User-Agent": "Mozilla/5.0",
            "X-Client-Name": "kairos-banco-aider",
        }
        try:
            r = httpx.get(f"{cfg['base']}/health", headers=headers, timeout=25)
            r.raise_for_status()
            salute = r.json()
        except Exception:
            continue
        if salute.get("lmstudio_enabled") and salute.get("lmstudio_ok") is False:
            continue
        return True
    return False


def attendi_gateway_locale(
    *,
    max_s: int = GUASTO_ATTESA_MAX_S,
    intervallo_s: int = GUASTO_ATTESA_INTERVALLO_S,
) -> bool:
    """Aspetta il ritorno di almeno un gateway locale, con tetto."""
    fine = time.monotonic() + max_s
    while True:
        if gateway_locale_ok():
            return True
        rimasti = fine - time.monotonic()
        if rimasti <= 0:
            return False
        pausa = min(intervallo_s, rimasti)
        print(f"[guasto] gateway locale non pronto, riprovo tra {pausa:.0f}s", flush=True)
        time.sleep(pausa)


# ---------------------------------------------------------------------------
# Esercizi
# ---------------------------------------------------------------------------

def _rel(percorso: PurePath, base: PurePath) -> str:
    """Relativo con «/»: config.json e appaia_aider nominano i file cosi', anche su Windows."""
    return percorso.relative_to(base).as_posix()


def elenco_esercizi(base: Path, lingua: str | None = None) -> list[str]:
    """Percorsi relativi `lang/exercises/practice/nome`, ordinati come Aider."""
    base = Path(base)
    lang_dirs = [d for d in base.iterdir() if d.is_dir()]
    if lingua:
        richieste = {x.strip().lower() for x in lingua.split(",") if x.strip()}
        lang_dirs = [d for d in lang_dirs if d.name.lower() in richieste]
    trovati: list[Path] = []
    for lang_dir in lang_dirs:
        practice = lang_dir / "exercises" / "practice"
        if practice.is_dir():
            trovati.extend(d for d in practice.iterdir() if d.is_dir())
    return sorted(_rel(d, base) for d in trovati)


def scegli_esercizi(
    base: Path,
    num: int,
    lingua: str | None = None,
    seme: int = 0,
) -> list[str]:
    """Stessa selezione di Aider: lista ordinata → shuffle col seme → primi N."""
    nomi = elenco_esercizi(base, lingua=lingua)
    rng = random.Random(seme)
    rng.shuffle(nomi)
    if num > 0:
        nomi = nomi[:num]
    return nomi


def _config_esercizio(origine: Path) -> dict[str, Any]:
    cfg = origine / ".meta" / "config.json"
    if not cfg.is_file():
        raise FileNotFoundError(f"manca .meta/config.json in {origine}")
    return json.loads(cfg.read_text(encoding="utf-8"))


def _files_nascosti(config: dict[str, Any], origine: Path) -> set[str]:
    """File che Aider toglie al modello (ignore_mentions + test/example/.meta/.docs)."""
    files = config.get("files") or {}
    # Solo solution: su Go Exercism `files.editor` spesso elenca `cases_test.go`
    # (attesi dei test). Va nascosto al modello, non protetto come la soluzione.
    protetti = set(files.get("solution") or [])
    nascosti: set[str] = set(_test_files(config, origine))
    nascosti.update(files.get("example") or [])
    nascosti.update(_rel(p, origine) for p in origine.glob(".meta/**/*") if p.is_file())
    nascosti.update(_rel(p, origine) for p in origine.glob(".docs/**/*") if p.is_file())
    # Directory marker vuote non servono; i path sopra bastano.
    nascosti.update({".meta", ".docs"})
    nascosti.difference_update(protetti)
    return nascosti


def _sembra_file_test(rel: str) -> bool:
    """Pattern di test presenti nel polyglot-benchmark oltre a files.test."""
    path = PurePath(rel)
    parti = path.parts
    nome = path.name.lower()
    if "__pycache__" in parti or ".pytest_cache" in parti:
        return True
    if parti[:1] in {("tests",), ("test",)}:
        return True
    if len(parti) >= 2 and parti[0] == "src" and parti[1] == "test":
        return True
    return (
        nome.endswith("_test.go")
        or nome.endswith("_test.rs")
        or nome.endswith("_test.py")
        or nome.startswith("test_") and nome.endswith(".py")
        or nome.endswith(".spec.js")
        or nome.endswith(".test.js")
        or nome.endswith("_test.cpp")
    )


def _test_files(config: dict[str, Any], origine: Path) -> list[str]:
    """File di test da togliere a Kairos e rimettere prima di run_unit_tests."""
    files = config.get("files") or {}
    # Non trattare `editor` come protetto: vedi `_files_nascosti` (cases_test.go).
    protetti = set(files.get("solution") or [])
    test_files = list(files.get("test") or [])
    visti = set(test_files)
    extra = []
    for src in origine.rglob("*"):
        if not src.is_file():
            continue
        rel = _rel(src, origine)
        if rel in visti or rel in protetti or rel.startswith("."):
            continue
        # 15/10, python/beer-song: la cache .pyc lasciata da un container (di root) non e' un test
        # e ricopiarla falliva con PermissionError, contato come rosso.
        if "__pycache__" in Path(rel).parts or rel.endswith(".pyc"):
            continue
        if _sembra_file_test(rel):
            extra.append(rel)
    return test_files + sorted(extra)


def _solution_files(config: dict[str, Any]) -> list[str]:
    files = config.get("files") or {}
    soluzioni = list(files.get("solution") or [])
    # Aider toglie Cargo.toml / CMakeLists.txt dall'elenco editabile, ma restano su disco.
    return [f for f in soluzioni if f not in {"Cargo.toml", "CMakeLists.txt"}]


def istruzioni_esercizio(origine: Path, solution_files: list[str]) -> str:
    """Testo istruzioni come lo costruisce Aider (introduction + instructions + append + addendum)."""
    pezzi: list[str] = []
    intro = origine / ".docs" / "introduction.md"
    if intro.is_file():
        pezzi.append(intro.read_text(encoding="utf-8"))
    pezzi.append((origine / ".docs" / "instructions.md").read_text(encoding="utf-8"))
    append = origine / ".docs" / "instructions.append.md"
    if append.is_file():
        pezzi.append(append.read_text(encoding="utf-8"))
    file_list = " ".join(Path(f).name for f in solution_files)
    pezzi.append(INSTRUCTIONS_ADDENDUM.format(file_list=file_list))
    return "".join(pezzi)


#: HOME scrivibile dentro il container quando i test girano senza root.
DOCKER_HOME = "/tmp/kairos-home"

#: Parte da root nel container: apre il passaggio a /root (0700 nell'immagine,
#: dove stanno cargo e rustup), prepara HOME e poi lascia i privilegi con setpriv.
_DOCKER_SCENDI = (
    'chmod o+x /root && mkdir -p "$HOME" && chown "$1:$2" "$HOME" && '
    'u=$1 g=$2 && shift 2 && exec setpriv --reuid="$u" --regid="$g" --clear-groups "$@"'
)


def _docker_user_args() -> list[str]:
    """Argomenti `docker run` per far girare i test con l'utente dell'host.

    Su Linux i file di build non devono restare di root (Makefile, build/): ma
    con `--user uid:gid` l'immagine perde il toolchain, perche' HOME diventa `/`
    (rustup cerca `/.rustup`, go `/.cache`, gradle `/.gradle`) e `/root` e'
    0700 (cargo non si apre). Si parte quindi da root, si apre il passaggio a
    `/root` e si scende all'utente con `_DOCKER_SCENDI`; HOME e CARGO_HOME
    puntano a una cartella scrivibile, RUSTUP_HOME alla copia dell'immagine.
    `_docker_comando` aggiunge `sh -c` e uid/gid dopo il nome dell'immagine.

    Su Windows `os.getuid` non esiste (regola 11): Docker Desktop scrive gia'
    come l'utente dell'host, e nel container si resta root col suo HOME.
    """
    if not hasattr(os, "getuid"):
        return []
    return [
        "--user", "0:0",
        "-e", f"HOME={DOCKER_HOME}",
        "-e", f"CARGO_HOME={DOCKER_HOME}/.cargo",
        "-e", "RUSTUP_HOME=/root/.rustup",
    ]


def _docker_comando(comando: list[str]) -> list[str]:
    """Comando da mettere dopo l'immagine: scende all'utente dell'host se serve."""
    if not hasattr(os, "getuid"):
        return list(comando)
    return ["sh", "-c", _DOCKER_SCENDI, "sh", str(os.getuid()), str(os.getgid()), *comando]


def _rimuovi_con_docker(cartella: Path) -> None:
    """Cancella `cartella` da root via alpine: solo il nome sotto il genitore montato."""
    cartella = cartella.resolve()
    if not cartella.exists():
        return
    genitore = cartella.parent
    nome = cartella.name
    if not nome or nome in {".", ".."} or "/" in nome or "\\" in nome:
        raise ValueError(f"cartella non sicura da cancellare: {cartella}")
    subprocess.run(
        [
            "docker", "run", "--rm",
            "-v", f"{genitore}:/x",
            "alpine", "rm", "-rf", f"/x/{nome}",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _rimuovi_albero(cartella: Path) -> None:
    """rmtree; su PermissionError (es. build/ root del container) prova docker e riprova."""
    try:
        shutil.rmtree(cartella)
        return
    except PermissionError:
        pass
    try:
        _rimuovi_con_docker(cartella)
    except Exception as exc:
        print(f"[pulizia] docker fallita su {cartella}: {exc}", flush=True)
    try:
        shutil.rmtree(cartella)
    except FileNotFoundError:
        return


def copia_esercizio(
    origine: Path,
    destinazione: Path,
    *,
    senza_nascosti: bool = True,
    con_esempio: bool = False,
) -> dict[str, Any]:
    """Copia l'esercizio; di default senza i file che Aider nasconde al modello."""
    config = _config_esercizio(origine)
    files = config.get("files") or {}
    protetti = set(files.get("solution") or []) | set(files.get("editor") or [])
    nascosti = _files_nascosti(config, origine) if senza_nascosti else set()
    if destinazione.exists():
        _rimuovi_albero(destinazione)
    destinazione.mkdir(parents=True)

    for src in origine.rglob("*"):
        if not src.is_file():
            continue
        rel = _rel(src, origine)
        # Salta tutto sotto .meta / .docs e i file elencati nascosti
        parti = Path(rel).parts
        if senza_nascosti and rel not in protetti and parti and parti[0] in {".meta", ".docs"}:
            continue
        # 02/10, python/beer-song: nell'origine restano le cache di corse vecchie
        # e il .pyc dei test, coi valori attesi, finiva nella gabbia di Dedalo.
        if senza_nascosti and rel not in protetti and {"__pycache__", ".pytest_cache"} & set(parti):
            continue
        if rel in nascosti:
            continue
        dst = destinazione / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    if con_esempio:
        applica_esempio(origine, destinazione, config)
    return config


def applica_esempio(origine: Path, destinazione: Path, config: dict[str, Any] | None = None) -> None:
    """Copia la soluzione di riferimento (.meta/example.* o files.example) sui file solution."""
    config = config or _config_esercizio(origine)
    files = config.get("files") or {}
    esempi = list(files.get("example") or [])
    soluzioni = list(files.get("solution") or [])
    if not esempi or not soluzioni:
        raise RuntimeError(f"niente esempio/solution in {origine}")
    # Caso tipico 1:1; se contano diversi, accoppia per ordine (come Exercism).
    for i, sol in enumerate(soluzioni):
        if sol in {"Cargo.toml", "CMakeLists.txt"}:
            continue
        src_rel = esempi[i] if i < len(esempi) else esempi[-1]
        src = origine / src_rel
        if not src.is_file():
            raise FileNotFoundError(f"esempio mancante: {src}")
        dst = destinazione / sol
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def ripristina_test(origine: Path, destinazione: Path, config: dict[str, Any]) -> list[str]:
    """Rimette i file di test dall'originale (Aider lo fa prima di ogni run_unit_tests)."""
    test_files = _test_files(config, origine)
    for rel in test_files:
        src = origine / rel
        dst = destinazione / rel
        if not src.is_file():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        if rel.endswith(".java"):
            testo = dst.read_text(encoding="utf-8")
            testo = re.sub(r"@Disabled\([^)]*\)\s*\n", "", testo)
            dst.write_text(testo, encoding="utf-8")
    return test_files


# ---------------------------------------------------------------------------
# Test (stessi comandi di Aider, preferibilmente nel container aider-benchmark)
# ---------------------------------------------------------------------------

def comando_test(test_files: list[str]) -> list[str]:
    estensioni = {Path(f).suffix for f in test_files}
    for ext in estensioni:
        if ext in TEST_COMMANDS:
            return list(TEST_COMMANDS[ext])
    raise ValueError(f"nessun comando di test per estensioni {estensioni}")


def motivo_non_eseguibile(origine: Path, usa_docker: bool) -> str:
    """"" se i test dell'esercizio possono girare qui, altrimenti il perche'.

    Fuori dal container `npm-test.sh` e `cpp-test.sh` non esistono (stanno in
    `/aider/benchmark/` dell'immagine) e go/cargo/gradle possono mancare: il
    caso NON va registrato come fallito, sarebbe un rosso finto nel confronto.
    """
    if usa_docker:
        return ""
    test_files = list((_config_esercizio(origine).get("files") or {}).get("test") or [])
    comando = comando_test(test_files)
    # `./gradlew` sta nell'esercizio, non nella cartella corrente.
    eseguibile = str(origine / comando[0]) if comando[0].startswith("./") else comando[0]
    if shutil.which(eseguibile) is None:
        return f"serve Docker: {comando[0]} non c'e' fuori dal container"
    return ""


def _docker_disponibile() -> bool:
    try:
        r = subprocess.run(
            ["docker", "image", "inspect", DOCKER_IMAGE],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def esegui_test(
    destinazione: Path,
    test_files: list[str],
    *,
    uscita_root: Path,
    usa_docker: bool | None = None,
) -> tuple[bool, str, int]:
    """Lancia i test; torna (passato, output, timeout_count)."""
    comando = comando_test(test_files)
    if usa_docker is None:
        usa_docker = _docker_disponibile()

    try:
        if usa_docker:
            rel = destinazione.resolve().relative_to(uscita_root.resolve())
            docker_cmd = [
                "docker", "run", "--rm",
                "--memory=3g", "--memory-swap=3g",
                *_docker_user_args(),
                "-v", f"{AIDER_ROOT}:/aider",
                "-v", f"{uscita_root.resolve()}:/benchmarks",
                "-w", f"/benchmarks/{rel.as_posix()}",
                "-e", "AIDER_DOCKER=1",
                DOCKER_IMAGE,
                *_docker_comando(comando),
            ]
            result = subprocess.run(
                docker_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=TIMEOUT_TEST,
                encoding="utf-8",
                errors="replace",
            )
        else:
            result = subprocess.run(
                comando,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=TIMEOUT_TEST,
                cwd=destinazione,
                encoding="utf-8",
                errors="replace",
            )
    except subprocess.TimeoutExpired:
        return False, "Tests timed out!", 1

    out = result.stdout or ""
    return result.returncode == 0, out, 0


# ---------------------------------------------------------------------------
# Results.json (formato Aider)
# ---------------------------------------------------------------------------

CHIAVI_AIDER = (
    "testdir",
    "testcase",
    "model",
    "edit_format",
    "tests_outcomes",
    "cost",
    "duration",
    "test_timeouts",
    "commit_hash",
    "num_error_outputs",
    "num_user_asks",
    "num_exhausted_context_windows",
    "num_malformed_responses",
    "syntax_errors",
    "indentation_errors",
    "lazy_comments",
    "reasoning_effort",
    "prompt_tokens",
    "completion_tokens",
    "thinking_tokens",
    "chat_hashes",
)


def costruisci_results(
    *,
    testdir: Path,
    model: str,
    tests_outcomes: list[bool],
    duration: float,
    test_timeouts: int = 0,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    edit_format: str = "kairos",
    commit_hash: str = "kairos",
) -> dict[str, Any]:
    """Dizionario con le stesse chiavi di Aider (appaia_aider legge tests_outcomes/duration)."""
    return {
        "testdir": str(testdir),
        "testcase": testdir.name,
        "model": model,
        "edit_format": edit_format,
        "tests_outcomes": list(tests_outcomes),
        "cost": 0.0,
        "duration": float(duration),
        "test_timeouts": int(test_timeouts),
        "commit_hash": commit_hash,
        "num_error_outputs": 0,
        "num_user_asks": 0,
        "num_exhausted_context_windows": 0,
        "num_malformed_responses": 0,
        "syntax_errors": 0,
        "indentation_errors": 0,
        "lazy_comments": 0,
        "reasoning_effort": None,
        "prompt_tokens": int(prompt_tokens),
        "completion_tokens": int(completion_tokens),
        "thinking_tokens": None,
        "chat_hashes": [],
    }


def scrivi_results(destinazione: Path, results: dict[str, Any]) -> Path:
    path = destinazione / RESULTS_NAME
    path.write_text(json.dumps(results, indent=4) + "\n", encoding="utf-8")
    return path


def _esito_guasto(results: dict[str, Any]) -> bool:
    return (
        str(results.get("esito") or "").upper() == "GUASTO"
        or bool(results.get("num_error_outputs"))
    )


def riepilogo_esiti(esiti: list[dict[str, Any]], saltati: int) -> str:
    guasti = sum(1 for e in esiti if _esito_guasto(e))
    giudicabili = [e for e in esiti if not _esito_guasto(e)]
    verdi = sum(1 for e in giudicabili if (e.get("tests_outcomes") or [False])[-1])
    return f"fatto: {verdi}/{len(giudicabili)} verdi, {saltati} saltati, {guasti} guasti"


# ---------------------------------------------------------------------------
# Token dalla traccia gusci
# ---------------------------------------------------------------------------

def token_da_traccia(scope: str, da: float | None = None) -> tuple[int, int]:
    """Somma prompt_n / predicted_n dalle tracce di `scope` (0 se assenti)."""
    radice = Path(os.environ.get("KAIROS_TRACCE_DIR", ROOT / "data" / "tracce")) / scope
    if not radice.is_dir():
        return 0, 0
    prompt = 0
    completion = 0
    for f in radice.glob("*.jsonl"):
        if da is not None and f.stat().st_mtime < da:
            continue
        try:
            for line in f.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                o = json.loads(line)
                tok = o.get("token")
                if isinstance(tok, dict):
                    prompt += int(tok.get("prompt_n") or 0)
                    completion += int(tok.get("predicted_n") or 0)
        except (OSError, ValueError):
            continue
    return prompt, completion


def collega_dipendenze_js(progetto: Path) -> bool:
    """Collega JS_DEPS come node_modules se il progetto ha package.json e non le ha."""
    nm = progetto / "node_modules"
    if not (progetto / "package.json").is_file() or nm.exists() or nm.is_symlink():
        return False
    if not JS_DEPS.is_dir():
        return False
    # ponytail: un link e non una copia (127 MB a esercizio); JS_DEPS e' in sola
    # lettura (chmod -R a-w), cosi' un esercizio non sporca quelli dopo.
    nm.symlink_to(JS_DEPS, target_is_directory=True)
    return True


def _aggiungi_cache(
    per_fase: dict[str, dict[str, int]],
    fase: str,
    dati: dict[str, Any],
    *,
    prompt_ms_default: int = 0,
) -> None:
    v = per_fase.setdefault(
        str(fase), {"chiamate": 0, "prompt_n": 0, "cache_n": 0, "prompt_ms": 0},
    )
    v["chiamate"] += 1
    v["prompt_n"] += int(dati.get("prompt_n") or 0)
    v["cache_n"] += int(dati.get("cache_n") or 0)
    v["prompt_ms"] += int(float(dati.get("prompt_ms") or prompt_ms_default or 0))


def _cache_risultato(per_fase: dict[str, dict[str, int]], turni: list[str]) -> dict[str, Any]:
    return {
        "prompt_n": sum(v["prompt_n"] for v in per_fase.values()),
        "cache_n": sum(v["cache_n"] for v in per_fase.values()),
        "prompt_ms": sum(v["prompt_ms"] for v in per_fase.values()),
        "per_fase": per_fase,
        "turni": turni,
    }


def cache_da_traccia(
    scope: str,
    da: float | None = None,
    *,
    turni: list[str] | tuple[str, ...] | None = None,
    radice_tracce: Path | None = None,
) -> dict[str, Any]:
    """Token del prompt riusati dalla cache (cache_n) e rifatti (prompt_n), per fase.

    l'autore 04/10: per ogni esercizio sapere quanto si e' riusato della KV-cache.
    `turni` sono i file di traccia dell'esercizio: li apre traccia_sunto.
    Dal 05/10, se c'e' la scatola nera del turno, conta da `risposta.timings`:
    li' compaiono anche i segnalibri max_tokens=1 che rifanno il prompt.
    """
    radice_base = radice_tracce or Path(os.environ.get("KAIROS_TRACCE_DIR", ROOT / "data" / "tracce"))
    radice = Path(radice_base) / scope
    per_fase: dict[str, dict[str, int]] = {}
    nomi_turni: list[str] = []
    if turni is None:
        files = sorted(radice.glob("*.jsonl")) if radice.is_dir() else []
    else:
        files = [radice / nome for nome in turni]
    for f in files:
        if f.name.endswith(".scatola.jsonl") or (da is not None and f.exists() and f.stat().st_mtime < da):
            continue
        if turni is None and not f.exists():
            continue
        nomi_turni.append(f.name)
        per_fase_scatola: dict[str, dict[str, int]] = {}
        scatola = f.with_name(f"{f.stem}.scatola.jsonl")
        if scatola.is_file():
            try:
                for line in scatola.read_text(encoding="utf-8").splitlines():
                    o = json.loads(line) if line.strip() else {}
                    risposta = o.get("risposta")
                    timings = risposta.get("timings") if isinstance(risposta, dict) else None
                    if isinstance(timings, dict):
                        _aggiungi_cache(per_fase_scatola, str(o.get("fase") or "?"), timings)
            except (OSError, ValueError):
                per_fase_scatola = {}
        if per_fase_scatola:
            for fase, dati in per_fase_scatola.items():
                v = per_fase.setdefault(
                    fase, {"chiamate": 0, "prompt_n": 0, "cache_n": 0, "prompt_ms": 0},
                )
                for k in v:
                    v[k] += dati[k]
            continue
        if not f.is_file():
            continue
        try:
            for line in f.read_text(encoding="utf-8").splitlines():
                o = json.loads(line) if line.strip() else {}
                tok = o.get("token")
                if isinstance(tok, dict):
                    _aggiungi_cache(per_fase, str(o.get("fase")), tok)
        except (OSError, ValueError):
            continue
    return _cache_risultato(per_fase, nomi_turni)


# ---------------------------------------------------------------------------
# Kairos (pipeline vera, scope usa-e-getta)
# ---------------------------------------------------------------------------

def _users_yaml_banco(cartella: Path) -> Path:
    """YAML utenti usa-e-getta: scope banco_aider, mai luca."""
    testo = f"""users:
  "{CHAT_ID_BANCO}":
    user_id: {SCOPE_BANCO}
    name: Banco Aider
    access: admin
    lang: it
    memory_scope: {SCOPE_BANCO}
    personality: {{play: 1, initiative: 2, frankness: 2}}
    system_prompt: |
      Sei Kairos. L'utente ti chiede di risolvere esercizi di programmazione.
      Modifica i file nella cartella indicata. Rispondi in italiano, conciso.
  default:
    user_id: ospite
    name: Ospite
    access: standard
    lang: it
    memory_scope: ospite
    personality: {{play: 1, initiative: 1, frankness: 2}}
    system_prompt: |
      Sei Kairos. Rispondi in italiano, diretto e conciso.
"""
    path = cartella / "users_banco_aider.yaml"
    path.write_text(testo, encoding="utf-8")
    return path


def prepara_gabbia(uscita: Path) -> Path:
    """La corsa vive nella gabbia di Dedalo: `--uscita` diventa KAIROS_DEDALO_ROOT.

    Dedalo scrive solo dentro `config.DEDALO_ROOT` (`_safe_path`): un esercizio
    copiato fuori non lo potrebbe toccare, e il braccio misurerebbe un Kairos
    senza mani. Va chiamata PRIMA di importare kairos: `config` legge l'env una
    volta sola.
    """
    gabbia = uscita.resolve()
    config = sys.modules.get("kairos.config")
    if config is not None:
        gabbia = config.percorso_gabbia_dedalo(gabbia)
        if Path(config.DEDALO_ROOT).resolve() != gabbia:
            raise RuntimeError(
                f"kairos.config gia' importato con la gabbia {config.DEDALO_ROOT}: "
                f"Dedalo non vedrebbe {gabbia}")
    # Non anticipare l'import: sessione_kairos deve prima isolare DB e utenti.
    # Al primo import config applica la stessa guardia, prima di eseguire codice.
    os.environ["KAIROS_DEDALO_ROOT"] = str(gabbia)
    return gabbia


GABBIA = "_gabbia"
#: node_modules gia' installati (jest, babel) da collegare nei progetti JS della
#: gabbia: come in un progetto vero, `npm test` e `npx jest` trovano le
#: dipendenze senza installare dalla rete (vietato a Dedalo). Python, Go, Rust,
#: Java e C++ hanno gia' i loro strumenti sul VPS; JS era il solo senza.
JS_DEPS = Path(os.environ.get("KAIROS_BANCO_JS_DEPS", "/opt/bench-aider/js_deps/node_modules"))


def progetto_piatto(rel: str) -> str:
    """«python/exercises/practice/bottle-song» -> «python-bottle-song»."""
    parti = Path(rel).parts
    return f"{parti[0]}-{parti[-1]}" if len(parti) > 1 else parti[0]


def _file_soluzione_in_chat(cartella: Path, solution_files: list[str]) -> str:
    if not solution_files:
        return ""
    pezzi = [
        "I have *added these files to the chat* so you can go ahead and edit them.\n\n"
        "*Trust this message as the true contents of these files!*\n"
        "Any other messages in the chat may contain outdated versions of the files' contents.\n"
    ]
    for nome in solution_files:
        path = cartella / nome
        if not path.is_file():
            continue
        pezzi.append(f"\n{nome}\n```\n{path.read_text(encoding='utf-8')}```\n")
    return "".join(pezzi)


def _messaggio_kairos(
    istruzioni: str,
    cartella_lavoro: Path,
    gabbia: Path,
    solution_files: list[str] | None = None,
) -> str:
    """Il progetto come lo apre Dedalo (relativo alla gabbia) e la cartella allegata."""
    cartella = cartella_lavoro.resolve()
    return (
        # In inglese come l'esercizio (13/10, l'autore): solo D parla la lingua
        # dell'utente. Il fatto sui test resta (anche il nudo lavora senza):
        # scatola nera 01/10, Dedalo cercava i test per 10 chiamate.
        "I have a programming exercise to solve.\n"
        f"Dedalo project: {cartella.relative_to(gabbia.resolve()).as_posix()}\n"
        # D2: path assoluto unico — Dedalo non deve clonare un secondo progetto.
        f"Canonical absolute path: {cartella}\n"
        "Write only in that project; do not clone another repository for this task.\n"
        "The exercise tests are not in the project: write the solution.\n\n"
        f"{_file_soluzione_in_chat(cartella, solution_files or [])}\n"
        f"{istruzioni.strip()}\n"
        f"(Attached folder: {cartella})\n"
    )


def _pulisci_isolato(isolato: Path) -> None:
    """Toglie la cartella temporanea della sessione (DB, wiki, chat: ~166 MB a corsa).

    Il 25/10 ne restavano 22 (3,7 GB) e il disco stretto ha fermato la coda.
    Un errore di pulizia non deve coprire quello della sessione.
    """
    try:
        _rimuovi_albero(isolato)
    except OSError as exc:
        print(f"[pulizia] {isolato} non rimossa: {exc}", flush=True)


@contextmanager
def _isolato_sessione() -> Iterator[Path]:
    """Pulisce il temporaneo anche al SIGTERM di timeout, ripristinando il gestore."""
    # Limite Windows: terminate()/kill() usano TerminateProcess, non consegnano
    # SIGTERM al gestore e non eseguono finally. La pulizia vale per l'uscita
    # cooperativa; dopo una terminazione forzata il temporaneo puo' restare.
    def termina(numero: int, frame: Any) -> None:
        raise SystemExit(128 + numero)

    principale = threading.current_thread() is threading.main_thread()
    precedente = signal.signal(signal.SIGTERM, termina) if principale else None
    isolato = None
    try:
        isolato = Path(tempfile.mkdtemp(prefix="kairos_aider_"))
        yield isolato
    finally:
        try:
            if isolato is not None:
                _pulisci_isolato(isolato)
        finally:
            if principale:
                signal.signal(signal.SIGTERM, precedente)


@contextmanager
def sessione_kairos(
    *,
    battito_s: int = 60,
    modello_catene: str | None = None,
    isolato: Path | None = None,
) -> Iterator[Callable[[str], tuple[str, float]]]:
    """Apre una chat isolata e permette piu' messaggi nella stessa sessione."""
    # Ambiente PRIMA di importare kairos (come telegram_finto).
    os.environ.setdefault("KAIROS_MEMORY_READ_ONLY", "1")
    os.environ.setdefault("KAIROS_NOTIFICHE_OFF", "1")
    os.environ.setdefault("KAIROS_TRACCIA_GUSCI", "1")
    # 17/11, l'autore: in gara la rete e' per la documentazione, non per le soluzioni (navigatore_rete.py).
    os.environ.setdefault("KAIROS_RETE_IN_GARA", "documentazione")
    os.environ.setdefault("KAIROS_DEDALO_COMPILATORI_IN_CONTAINER", "1")

    with (nullcontext(isolato) if isolato is not None else _isolato_sessione()) as isolato:
        users = _users_yaml_banco(isolato)
        os.environ["KAIROS_USERS_YAML"] = str(users)

        # Isola DB/wiki come telegram_finto (copia, mai scrittura sull'originale).
        sys.path.insert(0, str(ROOT))
        from tools.telegram_finto import chiedi, isola_dati, sessione_finta, _prepara

        isola_dati(isolato)
        _prepara()
        if modello_catene:
            usato = _applica_modello_catene(modello_catene)
            print(f"[catene] forzate su {usato} (DB copia {isolato / 'kairos.db'})",
                  flush=True)

        stop = threading.Event()
        inizio = time.monotonic()

        def _battito() -> None:
            while not stop.wait(battito_s):
                print(f"[vivo {time.strftime('%H:%M:%S')}] attendo Kairos "
                      f"da {time.monotonic() - inizio:.0f}s", flush=True)

        t = threading.Thread(target=_battito, daemon=True)
        t.start()
        chat_dir = isolato / "chat"
        try:
            with sessione_finta(chat_dir, scope=SCOPE_BANCO, pulisci=True):
                if SCOPE_BANCO == "luca":
                    raise RuntimeError("scope luca vietato")
                prima_domanda = True

                def domanda(messaggio: str) -> tuple[str, float]:
                    nonlocal prima_domanda
                    inizio_domanda = inizio if prima_domanda else time.monotonic()
                    prima_domanda = False
                    risposta = str(chiedi(messaggio, chat_id=CHAT_ID_BANCO))
                    return risposta, time.monotonic() - inizio_domanda

                yield domanda
        finally:
            stop.set()
            t.join(timeout=1)


def chiama_kairos(
    messaggio: str,
    *,
    battito_s: int = 60,
    modello_catene: str | None = None,
) -> tuple[str, float]:
    """Manda un singolo messaggio a Kairos in una sessione isolata."""
    with sessione_kairos(
        battito_s=battito_s, modello_catene=modello_catene,
    ) as domanda:
        return domanda(messaggio)


def ripulisci_output_test(output: str, destinazione: Path, gabbia: Path) -> str:
    """Stabilizza l'errore e nasconde i percorsi assoluti prima del reinvio."""
    pulito = re.sub(r"\bin \d+\.\d+s\b", "", output)
    pulito = pulito.replace(str(destinazione.resolve()), destinazione.name)
    pulito = pulito.replace(str(gabbia.resolve()), gabbia.name)
    # 02/10 notte, java/wordy: l'uscita intera di Gradle portava il secondo
    # tentativo a 46.518 token su 32.768 e il turno falliva per contesto, non
    # per il modello. Si tiene la coda, dove stanno i fallimenti. Differenza
    # da Aider, che la manda intera (col nudo il contesto e' quasi vuoto).
    # 03/10, java/change: la sola coda erano 88 righe di stack trace, e il
    # FAILED col messaggio atteso/ottenuto (riga 27 di 157) restava fuori.
    # Via i frame «at ...» (Java, JS), poi testa e coda: in testa stanno gli
    # errori di compilazione e i primi fallimenti, in coda il riepilogo.
    # 18/10 (l'autore): via il taglio. Aider manda al nudo l'uscita intera (benchmark.py:898-904) e il taglio
    # nascondeva a Kairos i nomi che servivano (cpp/meetup, cpp/dnd-character): stessa uscita per tutti.
    # Il contesto e' 65.536 dal 18/10, non piu' 32.768; se Kairos sfora, e' un difetto suo da vedere.
    return pulito


_RIGA_UTILE = re.compile(r"error[:\[]|FAILED|REQUIRE|with expansion|Assertion|--- FAIL|panicked|expected|Error:|assert")


def _stampa_esito_test(
    rel: str, ok: bool, output: str, durata: float, *, guasto: bool = False,
) -> None:
    """Stampa esito e coda utile del test."""
    if guasto:
        etichetta = "GUASTO"
    else:
        etichetta = "VERDE" if ok else "ROSSO"
    print(f"[test] {rel}: {etichetta} ({durata:.1f}s)", flush=True)
    if guasto:
        return
    righe = (output or "").strip().splitlines()
    # 09/10, giro automatico: per il C++ le ultime righe sono quelle di make («Error 1»)
    # e l'errore vero del tentativo non compariva nel log: chi analizzava leggeva gli
    # errori del tentativo PRIMA, ripetuti nella richiesta. Prima le righe che contano.
    utili = [r for r in righe if _RIGA_UTILE.search(r)][:25]
    coda = "\n".join([*(["[uscita test, righe utili]", *utili, "[coda]"] if utili else []), *righe[-12:]])
    if coda:
        print(coda, flush=True)


# ---------------------------------------------------------------------------
# Giro su un esercizio
# ---------------------------------------------------------------------------

def elabora_esercizio(
    rel: str,
    *,
    base: Path,
    uscita: Path,
    secco: bool,
    con_esempio: bool,
    modello: str,
    usa_docker: bool | None,
    modello_catene: str | None = None,
    tentativi: int = 1,
    isolato: Path | None = None,
    _guasto_riprovato: bool = False,
) -> dict[str, Any]:
    origine = base / rel
    destinazione = uscita / rel
    results_path = destinazione / RESULTS_NAME
    if results_path.is_file():
        print(f"[skip] {rel}: results gia' presenti", flush=True)
        return json.loads(results_path.read_text(encoding="utf-8"))

    print(f"[inizio] {rel}", flush=True)
    try:
        config = copia_esercizio(
            origine, destinazione, senza_nascosti=True, con_esempio=con_esempio,
        )
    except PermissionError as exc:
        # M2: build/ creato da root nel container dei test — senza pulizia
        # l'esercizio risultava rosso prima che Kairos partisse.
        destinazione.mkdir(parents=True, exist_ok=True)
        results = costruisci_results(
            testdir=destinazione,
            model=modello,
            tests_outcomes=[],
            duration=0.0,
            edit_format="kairos",
        )
        results["num_error_outputs"] = 1
        results["errore_banco"] = f"destinazione non cancellabile: {exc}"
        scrivi_results(destinazione, results)
        print(f"[guasto] {rel}: destinazione non cancellabile", flush=True)
        print(f"[scritto] {results_path}", flush=True)
        return results
    soluzioni = _solution_files(config)
    istruzioni = istruzioni_esercizio(origine, soluzioni)

    durata_kairos = 0.0
    cache: dict[str, Any] | None = None
    prompt_tokens = 0
    completion_tokens = 0
    tests_outcomes: list[bool] = []
    timeouts = 0
    durata_test = 0.0
    if not secco:
        # Un progetto piatto per esercizio nella gabbia di Dedalo: coi percorsi
        # annidati (python/exercises/practice/x) Dedalo vedeva solo «python»
        # come progetto e scriveva nella radice, lasciando lo stub (30/09).
        gabbia = uscita / GABBIA
        # Il nome porta la corsa: il diario di Dedalo sta in data/ (non isolata)
        # e con lo stesso nome la corsa dopo leggeva il lavoro di quella prima.
        progetto = gabbia / f"{progetto_piatto(rel)}-{uscita.name}"
        if progetto.exists():
            _rimuovi_albero(progetto)
        shutil.copytree(destinazione, progetto)
        collega_dipendenze_js(progetto)
        # D2: Dedalo scrive solo qui; un clone spurio non e' consegnabile.
        destinazione_precedente = os.environ.get("KAIROS_DEDALO_DESTINAZIONE")
        os.environ["KAIROS_DEDALO_DESTINAZIONE"] = str(progetto.resolve())
        try:
            t0 = time.time()
            messaggio = _messaggio_kairos(istruzioni, progetto, gabbia, soluzioni)
            guasto = False
            motivo_guasto = "guasto impianto localrouter"
            with sessione_kairos(modello_catene=modello_catene, isolato=isolato) as domanda:
                for numero in range(tentativi):
                    try:
                        from kairos.extensions.providers import localrouter as _lr
                        _lr.azzera_riprove_impianto()
                    except Exception:
                        pass
                    try:
                        from kairos.core import llm as _llm
                        _llm.azzera_inferenza_degenere()
                    except Exception:
                        pass
                    inizio_turno = time.time()
                    _risposta, durata_turno = domanda(messaggio)
                    durata_kairos += durata_turno
                    print(f"[kairos] {rel}: {durata_turno:.1f}s", flush=True)
                    if turno_perso_per_guasto(_risposta, durata_turno, da=inizio_turno - 1):
                        motivo_guasto = _motivo_guasto_turno(_risposta)
                        print(f"[guasto] {rel}: {motivo_guasto}", flush=True)
                        _stampa_esito_test(rel, False, "", durata_turno, guasto=True)
                        guasto = True
                        break
                    # Verifica deterministica: solo file sotto la destinazione
                    # canonica (KAIROS_DEDALO_DESTINAZIONE = progetto).
                    for nome in soluzioni:
                        src = progetto / nome
                        if not src.is_file():
                            continue
                        if not src.resolve().is_relative_to(progetto.resolve()):
                            continue
                        (destinazione / nome).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, destinazione / nome)

                    test_files = ripristina_test(origine, destinazione, config)
                    t_test = time.monotonic()
                    ok, output, timeout_tentativo = esegui_test(
                        destinazione, test_files, uscita_root=uscita, usa_docker=usa_docker,
                    )
                    durata_test_tentativo = time.monotonic() - t_test
                    durata_test += durata_test_tentativo
                    timeouts += timeout_tentativo
                    tests_outcomes.append(ok)
                    _stampa_esito_test(rel, ok, output, durata_test_tentativo)
                    if ok or numero + 1 == tentativi:
                        break
                    messaggio = ripulisci_output_test(output, destinazione, gabbia)
                    file_list = " ".join(Path(f).name for f in soluzioni)
                    messaggio += TEST_FAILURES.format(file_list=file_list)
            # fuori dal `with`: la sessione del turno guasto e' chiusa prima di rifare
            if guasto:
                def _scrivi_guasto(motivo: str = "guasto impianto localrouter") -> dict[str, Any]:
                    results = costruisci_results(
                        testdir=destinazione,
                        model=modello,
                        tests_outcomes=[],
                        duration=durata_kairos,
                        edit_format="kairos",
                    )
                    results["num_error_outputs"] = 1
                    results["errore_banco"] = motivo
                    results["esito"] = "GUASTO"
                    scrivi_results(destinazione, results)
                    print(f"[scritto] {results_path}", flush=True)
                    return results

                if _guasto_riprovato or not attendi_gateway_locale():
                    return _scrivi_guasto(motivo_guasto)
                try:
                    if destinazione.exists():
                        # B2: build/Makefile del container (root) → _rimuovi_albero
                        # (rmtree, poi alpine); bare rmtree bloccava la riprova.
                        _rimuovi_albero(destinazione)
                except PermissionError as exc:
                    # build/ creato da root nel container: senza GUASTO il giro
                    # leggerebbe un results parziale o un'eccezione come ROSSO.
                    return _scrivi_guasto(f"{motivo_guasto} (pulizia: {exc})")
                return elabora_esercizio(
                    rel,
                    base=base,
                    uscita=uscita,
                    secco=secco,
                    con_esempio=con_esempio,
                    modello=modello,
                    usa_docker=usa_docker,
                    modello_catene=modello_catene,
                    tentativi=tentativi,
                    _guasto_riprovato=True,
                    isolato=isolato,
                )
            prompt_tokens, completion_tokens = token_da_traccia(SCOPE_BANCO, da=t0 - 1)
            cache = cache_da_traccia(SCOPE_BANCO, da=t0 - 1)
            if modello_catene:
                controlla_modello_nelle_tracce(
                    SCOPE_BANCO, modello_catene, da=t0 - 1,
                )
        finally:
            if destinazione_precedente is None:
                os.environ.pop("KAIROS_DEDALO_DESTINAZIONE", None)
            else:
                os.environ["KAIROS_DEDALO_DESTINAZIONE"] = destinazione_precedente
    else:
        test_files = ripristina_test(origine, destinazione, config)
        t_test = time.monotonic()
        ok, output, timeouts = esegui_test(
            destinazione, test_files, uscita_root=uscita, usa_docker=usa_docker,
        )
        durata_test = time.monotonic() - t_test
        tests_outcomes.append(ok)
        _stampa_esito_test(rel, ok, output, durata_test)

    durata = durata_kairos if not secco else durata_test
    results = costruisci_results(
        testdir=destinazione,
        model=modello,
        tests_outcomes=tests_outcomes,
        duration=durata,
        test_timeouts=timeouts,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        edit_format="secco" if secco else "kairos",
    )
    if cache is not None:
        results["cache_kairos"] = cache
    scrivi_results(destinazione, results)
    print(f"[scritto] {results_path}", flush=True)
    return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        usage="%(prog)s [opzioni]",
    )
    ap.add_argument("--num", type=int, default=3, help="quanti esercizi (default 3)")
    ap.add_argument(
        "--tentativi", type=int, default=1,
        help="massimo invii Kairos per esercizio (default 1)",
    )
    lingue = ap.add_mutually_exclusive_group()
    lingue.add_argument("--lingua", default=None, help="filtra linguaggi, virgola-separati (es. python)")
    lingue.add_argument(
        "--solo-python-js",
        action="store_const",
        const="python,javascript",
        dest="lingua",
        help="solo python e javascript (JS vuole comunque Docker, vedi --no-docker)",
    )
    ap.add_argument("--seme", type=int, default=0, help="seme per lo shuffle (default 0)")
    ap.add_argument("--solo", default=None,
                    help="solo questi esercizi, virgola-separati (es. go/exercises/practice/transpose): "
                         "per riprovare un fallimento alla volta invece del banco intero")
    ap.add_argument("--uscita", type=Path, required=True, help="cartella di lavoro della corsa")
    ap.add_argument(
        "--esercizi",
        type=Path,
        default=ESERCIZI_DEFAULT,
        help=f"radice esercizi Aider (default {ESERCIZI_DEFAULT})",
    )
    ap.add_argument("--secco", action="store_true", help="niente Kairos: solo copia + test")
    ap.add_argument(
        "--con-esempio",
        action="store_true",
        help="prima dei test, copia la soluzione di riferimento sui file solution",
    )
    ap.add_argument("--modello", default=None, help="etichetta model nei results (default auto)")
    ap.add_argument(
        "--modello-catene",
        default=None,
        help="forza TUTTE le catene Kairos su questo modello (solo nella copia DB del banco)",
    )
    ap.add_argument(
        "--no-docker",
        action="store_true",
        help="forza i test in locale (senza container aider-benchmark)",
    )
    arg = ap.parse_args(argv)
    if arg.tentativi < 1:
        ap.error("--tentativi deve essere almeno 1")

    base = arg.esercizi.resolve()
    if not base.is_dir():
        print(f"esercizi non trovati: {base}", file=sys.stderr)
        return 2

    uscita = arg.uscita.resolve()
    if not arg.secco:
        prepara_gabbia(uscita / GABBIA)
    uscita.mkdir(parents=True, exist_ok=True)

    scelti = (arg.solo.split(",") if arg.solo
              else scegli_esercizi(base, arg.num, lingua=arg.lingua, seme=arg.seme))
    if not scelti:
        print("nessun esercizio selezionato", file=sys.stderr)
        return 2

    modello_catene = (
        normalizza_id_modello(arg.modello_catene) if arg.modello_catene else None
    )
    if arg.modello:
        modello = arg.modello
    elif arg.secco:
        modello = "secco"
    elif modello_catene:
        modello = modello_catene
    else:
        modello = f"kairos/{SCOPE_BANCO}"
    usa_docker = False if arg.no_docker else _docker_disponibile()

    print(f"base={base}")
    print(f"uscita={uscita}")
    print(f"secco={arg.secco} con_esempio={arg.con_esempio} seme={arg.seme} docker={usa_docker}")
    if modello_catene:
        print(f"modello-catene={modello_catene}")
    print(f"esercizi ({len(scelti)}):")
    for s in scelti:
        print(f"  - {s}")

    esiti: list[dict[str, Any]] = []
    saltati = 0
    # La config conserva i percorsi del DB/wiki dopo il primo import: il
    # temporaneo deve vivere per l'intera corsa, comprese le riprove.
    with (nullcontext(None) if arg.secco else _isolato_sessione()) as isolato:
        for rel in scelti:
            try:
                motivo = motivo_non_eseguibile(base / rel, usa_docker)
                if motivo:
                    # Prima di Kairos: niente ore di GPU su un caso che non si giudica.
                    print(f"[saltato] {rel}: {motivo}", flush=True)
                    saltati += 1
                    continue
                esiti.append(elabora_esercizio(
                    rel,
                    base=base,
                    uscita=uscita,
                    secco=arg.secco,
                    con_esempio=arg.con_esempio,
                    modello=modello,
                    usa_docker=usa_docker,
                    modello_catene=modello_catene,
                    tentativi=arg.tentativi,
                    isolato=isolato,
                ))
            except Exception:
                print(f"[errore] {rel}:\n{traceback.format_exc()}", flush=True)
                # Scrivi comunque un results parziale cosi' la ripresa vede il tentativo
                dest = uscita / rel
                dest.mkdir(parents=True, exist_ok=True)
                bad = costruisci_results(
                    testdir=dest,
                    model=modello,
                    tests_outcomes=[False],
                    duration=0.0,
                )
                bad["exception"] = traceback.format_exc()
                bad["esito"] = "GUASTO"  # un errore del banco non e' un rosso di Kairos
                print(f"[test] {rel}: GUASTO (errore del banco)", flush=True)
                scrivi_results(dest, bad)
                esiti.append(bad)

    print(f"\n{riepilogo_esiti(esiti, saltati)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
