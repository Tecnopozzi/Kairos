"""Esecuzioni di Dedalo e fatti verificabili sulla consegna corrente."""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from kairos.core import db
from kairos.core.argomenti_prompt import limita_argomenti
from kairos.extensions.observability import traccia_gusci

logger = logging.getLogger("kairos.dedalo_esecuzioni")

# L'identità include la corsa: i banchi possono riutilizzare gli id dei turni.
Turno = tuple[str, str, int | str]

# Only delivery facts survive a router restart; per-run counters and budgets reset.
CHIAVI_DELLA_CONSEGNA: tuple[str, ...] = (
    "progetti_inizio_turno",  # Original file inventory, never the already patched tree.
    "cartelle_inizio_turno",  # Original directories distinguish user data from engine artefacts.
    "progetti_ripristinati",  # D must still report projects restored by the engine before the resume.
    "dedalo_testa_turno",  # Original Git heads anchor every before/after comparison.
    "letture_dedalo_turno",  # Still-valid reads remain available to the next worker.
    "completion_histories",  # Full execution history preserves the original-code boundary.
    "rejected_delivery_versions",  # Refused source versions stay refused across continuations.
    "rejected_delivery_heads",  # Refused Git checkpoints cannot become fallback deliveries.
    "dedalo_scarti_test",  # Test artefacts remain excluded from delivery fingerprints.
    "dedalo_probe_instructions",  # Previously recorded proof provenance stays available.
    "dedalo_storia_file",  # storia_file._CHIAVE_TURNO keeps one file journal per delivery.
)


def ripresa_router() -> dict[str, Any]:
    """Return only a snapshot owned by this bridge and this traced turn."""
    from kairos.core import client_tools

    bridge = client_tools.active()
    if bridge is None:
        return {}
    saved = bridge.completion_state.get("ripresa_router", {})
    identity = traccia_gusci.identita_turno()
    if identity is None or saved.get("bridge") is not bridge or saved.get("turno") != identity:
        return {}
    return saved


def salva_ripresa_router(prompt_c: str | None) -> None:
    """Keep delivery objects by reference, outside the serializable StatoTurno."""
    from kairos.core import client_tools, guardia_uscita

    bridge = client_tools.active()
    if bridge is not None:
        registry = guardia_uscita.stato_estensioni()
        bridge.completion_state["ripresa_router"] = {
            "bridge": bridge, "turno": traccia_gusci.identita_turno(),
            "prompt_c": prompt_c or "",
            "registro": {key: registry[key] for key in CHIAVI_DELLA_CONSEGNA if key in registry},
        }


def ripristina_registro_consegna() -> None:
    """Restore after guardia_uscita.inizia, which deliberately starts a fresh registry."""
    from kairos.core import guardia_uscita

    registry = guardia_uscita.stato_estensioni()
    registry.update(ripresa_router().get("registro", {}))
    if "completion_histories" in registry:
        registry["completion_history"] = [record for history in registry["completion_histories"]
                                          for record in history]


db.register_ddl("""
CREATE TABLE IF NOT EXISTS dedalo_esecuzioni (
    id INTEGER PRIMARY KEY,
    corsa TEXT NOT NULL, scope TEXT NOT NULL, turno TEXT NOT NULL,
    evento TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS dedalo_esecuzioni_turno
ON dedalo_esecuzioni(corsa, scope, turno, id);
""")

_DDL_OPERAZIONI = """
CREATE TABLE IF NOT EXISTS dedalo_operazioni_remote (
    scope TEXT NOT NULL, progetto TEXT NOT NULL, comando TEXT NOT NULL,
    identificativi TEXT NOT NULL, stato TEXT NOT NULL DEFAULT 'pending',
    PRIMARY KEY(scope, progetto, comando)
);
"""
db.register_ddl(_DDL_OPERAZIONI)

_ESCLUSI = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
            ".ruff_cache", "node_modules", "target", ".gradle", ".cestino_dedalo",
            ".kairos_dedalo_history.md"}


_PAROLA_DI_PROVA = re.compile(r"(?:^|[-_.])(?:test|check|repro|probe|debug|tmp)(?=[-_.]|$)", re.IGNORECASE)
_NOME_DI_PROVA = re.compile(r"test|check|verif", re.IGNORECASE)
_MAGIA_ESEGUIBILI = (b"\x7fELF", b"MZ", b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xca\xfe\xba\xbe")


def _creati_da_dedalo(cartella: Path) -> set[str]:
    registro = cartella / ".git" / "kairos_dedalo_creati"
    try:
        return set(registro.read_text(encoding="utf-8").split()) if registro.is_file() else set()
    except OSError:
        return set()


def _non_ricevuto(cartella: Path, relativo: str) -> bool:
    """20/11 (pod): un file creato da un comando (`python -c "open(...)"`) non passa
    dal registro; i file ricevuti sono annotati alla nascita della gabbia, tutto il resto e' di Dedalo."""
    try:
        return relativo not in (cartella / ".git" / "kairos_ricevuti").read_text(encoding="utf-8").split()
    except OSError:
        return False


def e_scarto_di_prova(cartella: Path, relativo: str, creati: set[str]) -> bool:
    """File che Dedalo ha prodotto per provare, non consegna: un test/check creato da lui o un binario compilato.

    16/11: Dedalo toglieva il proprio test (o ricompilava il
    binario) dopo la prova verde, l'impronta cambiava, la prova risultava «stale», il Demiurgo
    diceva FATTO e il motore rimandava comunque Dedalo a rifare la verifica. La consegna e'
    il codice: cio' che serve solo a provarlo non entra nel confronto.
    """
    if e_prova_temporanea_del_turno(cartella, relativo):
        return True
    if _NOME_DI_PROVA.search(Path(relativo).name) and (relativo in creati or _non_ricevuto(cartella, relativo)):
        return True
    try:
        with (cartella / relativo).open("rb") as file:
            return file.read(4).startswith(_MAGIA_ESEGUIBILI)
    except OSError:
        return False


def _impronta_file(path: Path) -> str:
    """Contenuto leggibile, oppure metadati distinti dai digest dei contenuti."""
    try:
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()
    except PermissionError:
        # Un risultato di build puo' appartenere a un altro utente: non annulla il progetto.
        stato = path.lstat()
        return f"illeggibile:{stato.st_mode}:{stato.st_size}:{stato.st_mtime_ns}:{stato.st_ctime_ns}"


def _sorgente_di_prova(nome: str) -> bool:
    """Codice e ingressi di build: mai scarti nuovi di una verifica."""
    path = Path(nome)
    return (path.suffix.lower() in {
        ".py", ".pyi", ".pyx", ".pxd", ".js", ".jsx", ".mjs", ".cjs",
        ".ts", ".tsx", ".mts", ".cts", ".go", ".rs", ".java", ".kt",
        ".kts", ".scala", ".cs", ".fs", ".vb", ".c", ".cc", ".cpp",
        ".cxx", ".h", ".hpp", ".rb", ".php", ".sh", ".ps1", ".bat",
        ".swift", ".m", ".mm", ".r", ".jl", ".lua", ".ex", ".exs",
        ".erl", ".hs", ".vue", ".svelte", ".html", ".css", ".scss",
    } or path.name in {"Makefile", "CMakeLists.txt", "Dockerfile", ".gitignore",
        "pyproject.toml", "setup.cfg", "pytest.ini", "tox.ini", "package.json",
        "Cargo.toml", "go.mod", "pom.xml", "requirements.txt"}
        or bool({"src", "lib", "include"}.intersection(path.parts[:-1])))


def _scarti_del_turno(cartella: Path) -> set[str]:
    """Solo percorsi nati durante test reali, isolati per progetto e turno."""
    from kairos.core import guardia_uscita

    return guardia_uscita.stato_estensioni().setdefault(
        "dedalo_scarti_test", {}).setdefault(str(cartella.resolve()), set())


def _file_albero(cartella: Path, *, prove: bool = False) -> dict[str, bytes] | None:
    """Inventario dei contenuti della consegna, inclusi i file non tracciati.

    Metadati, dipendenze e cache non sono consegna. I link a file interni
    includono destinazione e contenuto; quelli rotti solo il testo del link.
    File senza lettura includono metadati; link esterni, a directory o ciclici
    e directory illeggibili non danno una prova.
    Test/check creati da Dedalo e binari compilati non sono consegna (`e_scarto_di_prova`).
    """
    contenuti: dict[str, bytes] = {}
    try:
        if not cartella.is_dir():
            return None
        radice = cartella.resolve()
        tracciati, ignorati = set(), set()
        if (cartella / ".git").is_file() or (cartella / ".git" / "HEAD").is_file():
            for destinazione, args in (
                (tracciati, ["--cached"]),
                (ignorati, ["--others", "--ignored", "--exclude-standard"]),
            ):
                out = subprocess.run(["git", "-c", "safe.directory=*", "ls-files", "-z", *args],
                                     cwd=cartella, capture_output=True, check=True, timeout=20)
                destinazione.update(out.stdout.decode("utf-8", "surrogateescape").split("\0"))
        antenati = {parent.as_posix() for nome in tracciati for parent in Path(nome).parents}
        scarti = ignorati | _scarti_del_turno(cartella)
        def errore(exc: OSError) -> None:
            raise exc
        creati = _creati_da_dedalo(cartella)
        servizio = cartelle_servizio_del_turno(cartella)
        for base, cartelle, files in os.walk(cartella, onerror=errore):
            cartelle[:] = sorted(d for d in cartelle if d != ".git" and (
                (Path(base) / d).relative_to(cartella).as_posix() in antenati
                or (d not in _ESCLUSI and not (Path(base) == cartella and d in servizio))))
            if any((Path(base) / d).is_symlink() for d in cartelle):
                return None
            for nome in sorted(files):
                path = Path(base) / nome
                relativo_nome = path.relative_to(cartella).as_posix()
                if relativo_nome not in tracciati:
                    if (any(p in _ESCLUSI for p in Path(relativo_nome).parts)
                            or nome.endswith((".pyc", ".pyo"))):
                        continue
                    if (not _sorgente_di_prova(relativo_nome)
                            and relativo_nome in scarti):
                        continue
                link = path.is_symlink()
                rotto = False
                try:
                    destinazione = path.resolve(strict=True) if link else path
                except FileNotFoundError:
                    if not link:
                        raise
                    # Risoluzione non stretta solo per il confine: anche un link rotto esterno resta rifiutato.
                    destinazione = path.resolve()
                    rotto = True
                if link and not destinazione.is_relative_to(radice):
                    return None
                if not rotto and not destinazione.is_file():
                    return None
                # Staging or checkpointing a new probe does not make it delivery.
                # Its later archival must not invalidate the measured source bytes.
                if (not prove and not link
                        and (e_prova_temporanea_del_turno(cartella, relativo_nome)
                             or (relativo_nome not in tracciati
                                 and e_scarto_di_prova(cartella, relativo_nome, creati)))):
                    continue
                contenuto = hashlib.sha256()
                if link:
                    # Il tipo e la destinazione distinguono anche alias con byte uguali.
                    riferimento = os.readlink(path).encode("utf-8")
                    contenuto.update(b"link\0" + len(riferimento).to_bytes(8, "big") + riferimento)
                else:
                    contenuto.update(b"file\0")
                if not rotto:
                    contenuto.update(_impronta_file(destinazione).encode("ascii"))
                contenuti[relativo_nome] = contenuto.digest()
        return contenuti
    except (OSError, RuntimeError, subprocess.SubprocessError):
        # Path.resolve solleva RuntimeError sui cicli con Python precedente a 3.13.
        logger.warning("Delivery fingerprint unavailable", exc_info=True)
        return None


def impronta_albero(cartella: Path) -> str | None:
    """Impronta della consegna; Git, cache e scarti dei test esclusi."""
    files = _file_albero(cartella)
    if files is None:
        return None
    impronta = hashlib.sha256()
    for nome, contenuto in files.items():
        relativo = nome.encode("utf-8")
        impronta.update(len(relativo).to_bytes(8, "big"))
        impronta.update(relativo)
        impronta.update(contenuto)
    return impronta.hexdigest()


def inizia_prova(cartella: Path) -> dict[str, bytes] | None:
    """Inventario prima del processo, comprese le sonde escluse dalla consegna."""
    return _file_albero(cartella, prove=True)


def concludi_prova(cartella: Path, prima: dict[str, bytes] | None) -> str | None:
    """Esclude solo nuovi file dati regolari; sorgenti e file preesistenti restano vincolanti."""
    dopo = _file_albero(cartella, prove=True)
    if prima is None or dopo is None:
        return None
    nuovi = {n for n in dopo.keys() - prima.keys()
             if not _sorgente_di_prova(n) and not (cartella / n).is_symlink()}
    # Un nuovo file aggiunto all'indice dal processo e' consegna, anche senza suffisso sorgente.
    if nuovi and ((cartella / ".git").is_file() or (cartella / ".git" / "HEAD").is_file()):
        try:
            out = subprocess.run(["git", "-c", "safe.directory=*", "ls-files", "-z", "--cached"],
                                 cwd=cartella, capture_output=True, check=True, timeout=20)
            nuovi.difference_update(out.stdout.decode("utf-8", "surrogateescape").split("\0"))
        except (OSError, subprocess.SubprocessError):
            return None
    _scarti_del_turno(cartella).update(nuovi)
    if prima != {n: v for n, v in dopo.items() if n not in nuovi}:
        return None
    return impronta_albero(cartella)


_COMPILED_SUFFIXES = {
    ".go": "go", ".rs": "rust", ".java": "jvm", ".kt": "jvm",
    ".cs": "dotnet", ".ts": "typescript", ".tsx": "typescript",
    ".mts": "typescript", ".cts": "typescript",
    ".c": "native", ".cc": "native", ".cpp": "native", ".h": "native",
    ".hpp": "native",
}


def modified_languages(cartella: Path) -> set[str] | None:
    """Languages in the turn diff, including new and deleted files."""
    from kairos.extensions.daimones.core.dedalo import dedalo

    testa = dedalo.teste_di_inizio_turno().get(cartella.name)
    if not testa:
        return None  # Projects without a checkpoint: keep the cautious check.
    nomi = []
    for args in (["diff", "--name-only", "--no-renames", "-z", testa, "--"],
                 ["ls-files", "--others", "--exclude-standard", "-z"]):
        out = subprocess.run(["git", "-c", "safe.directory=*", *args], cwd=cartella,
                             capture_output=True, check=True, timeout=20)
        nomi.extend(out.stdout.decode("utf-8", "surrogateescape").split("\0"))
    return {_COMPILED_SUFFIXES[Path(nome).suffix] for nome in nomi
            if Path(nome).suffix in _COMPILED_SUFFIXES}


def compiled_sources(cartella: Path) -> dict[str, str] | None:
    """Snapshot build inputs, including new tests and same-content writes.

    Unlike the delivery fingerprint, no source is excluded by provenance or name.
    Dependency/cache directories follow the existing project exclusions.
    """
    digest = hashlib.sha256()
    languages = set()
    inventario = _file_albero(cartella, prove=True)
    if inventario is None:
        return None
    try:
        def error(exc: OSError) -> None:
            raise exc
        for base, directories, files in os.walk(cartella, onerror=error):
            directories[:] = sorted(d for d in directories if d not in _ESCLUSI)
            if any((Path(base) / d).is_symlink() for d in directories):
                return None
            for name in sorted(files):
                path = Path(base) / name
                if path.relative_to(cartella).as_posix() not in inventario:
                    continue
                language = _COMPILED_SUFFIXES.get(path.suffix)
                language = language or {"go.mod": "go", "Cargo.toml": "rust", "pom.xml": "jvm",
                                        "build.gradle": "jvm", "build.gradle.kts": "jvm",
                                        "tsconfig.json": "typescript"}.get(name)
                if path.suffix == ".csproj":
                    language = "dotnet"
                if language:
                    languages.add(language)
                if not (language or path.suffix in {".toml", ".xml", ".json", ".gradle", ".kts", ".csproj", ".props", ".targets", ".lock"}
                        or name in {"go.mod", "go.sum", "Makefile", "CMakeLists.txt"}):
                    continue
                if path.is_symlink() and not path.resolve().is_relative_to(cartella.resolve()):
                    return None
                digest.update(json.dumps([path.relative_to(cartella).as_posix(), path.stat().st_mtime_ns,
                                          _impronta_file(path)], ensure_ascii=True).encode())
        richiesti = modified_languages(cartella)
        return dict.fromkeys(sorted(languages if richiesti is None else richiesti), digest.hexdigest())
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return None


def command_toolchain(argv: list[str]) -> str:
    """Recognize actual compiler/build invocations, never probes or output claims."""
    if argv and Path(argv[0]).stem == "docker" and "-w" in argv:
        argv = argv[argv.index("-w") + 3:]
    if not argv or set(argv[1:]) & {"--help", "-help", "--version", "-version", "--dry-run", "--dry", "--collect-only", "--no-build", "--list-tests"}:
        return ""
    program = Path(argv[0].replace("\\", "/")).stem
    args = argv[1:]
    if program == "go" and args[:1] in (["build"], ["test"], ["vet"]):
        return "go"
    if program == "cargo" and args[:1] in (["build"], ["test"], ["check"]):
        return "rust"
    if program == "rustc" and args:
        return "rust"
    if program in {"mvn", "mvnw", "gradle", "gradlew"} and set(args) & {"compile", "test", "package", "verify", "build", "compileJava", "compileKotlin", "check"}:
        return "jvm"
    if program in {"javac", "kotlinc"} and args:
        return "jvm"
    if program == "dotnet" and args[:1] in (["build"], ["test"]):
        return "dotnet"
    if program == "tsc" or program == "npx" and args[:1] == ["tsc"]:
        return "typescript" if not set(args) & {"--showConfig", "--listFilesOnly"} else ""
    if program in {"gcc", "g++", "clang", "clang++"} and args and not set(args) & {"-E", "-M", "-MM"}:
        return "native"
    return ""


def _file_del_progetto(cartella: Path) -> dict[str, str] | None:
    """Impronte dei file Git e non tracciati; nessuna modifica a indice o HEAD."""
    try:
        elenco = subprocess.run(
            ["git", "-c", "safe.directory=*", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=cartella, capture_output=True, check=True, timeout=20,
        ).stdout.decode("utf-8", errors="surrogateescape")
        files = {}
        for nome in sorted(set(elenco.split("\0")) - {""}):
            relativo = Path(nome)
            if any(parte in _ESCLUSI for parte in relativo.parts) or nome.endswith((".pyc", ".pyo")):
                continue
            path = cartella / relativo
            if path.is_symlink():
                contenuto = os.fsencode(os.readlink(path))
                files[nome] = "link:" + hashlib.sha256(contenuto).hexdigest()
            elif path.is_file():
                files[nome] = str(path.stat().st_mode & 0o111) + ":" + _impronta_file(path)
        return files
    except (OSError, subprocess.SubprocessError):
        return None


def ricorda_progetto(cartella: Path) -> None:
    """Conserva il disco al primo accesso del turno, prima di comandi o checkpoint."""
    from kairos.core import guardia_uscita

    stato = guardia_uscita.stato_estensioni()
    basi = stato.setdefault("progetti_inizio_turno", {})
    chiave = str(cartella.resolve())
    if chiave not in basi:
        # Il disco, non Git: anche directory vuote o ignorate sono dell'utente.
        stato.setdefault("cartelle_inizio_turno", {})[chiave] = {
            p.name for p in cartella.iterdir() if p.is_dir()
        }
        basi[chiave] = _file_del_progetto(cartella)


def cartelle_servizio_del_turno(cartella: Path) -> set[str]:
    """Solo directory .kairos* di radice nate dopo il primo accesso del turno."""
    from kairos.core import guardia_uscita

    prima = guardia_uscita.stato_estensioni().get("cartelle_inizio_turno", {}).get(str(cartella.resolve()))
    if prima is None:
        return set()
    return {p.name for p in cartella.iterdir()
            if p.name.startswith(".kairos") and p.name not in prima and p.is_dir()}


def ricorda_ripristino(cartella: Path) -> None:
    """Il motore ha riportato indietro la soluzione: vale finche' il progetto resta quello ripristinato."""
    from kairos.core import guardia_uscita

    guardia_uscita.stato_estensioni().setdefault("progetti_ripristinati", {})[
        str(cartella.resolve())] = impronta_albero(cartella)


def progetti_ripristinati() -> list[str]:
    """I progetti che il turno lascia come li ha ripristinati il motore, senza una prova verde su quei byte."""
    from kairos.core import guardia_uscita

    turno = traccia_gusci.identita_turno()
    ancora = []
    for nome, impronta in guardia_uscita.stato_estensioni().get("progetti_ripristinati", {}).items():
        if impronta is None or impronta_albero(Path(nome)) != impronta:
            continue
        versione = migliore_versione(turno, nome)
        if not (versione and versione["verifica"] == "esecuzione" and versione["impronta"] == impronta
                and _verde(versione)):
            ancora.append(nome)
    return ancora


# Claims about files are observations, never evidence supplied by a model.
_NESSUN_SORGENTE = re.compile(
    r"\b(?:no\s+(?:source\s+)?files?\s+(?:(?:were|was|have\s+been|has\s+been)\s+)?"
    r"(?:changed|modified)|only\s+test\s+files?(?:\s+were\s+(?:changed|modified))?|"
    r"nessun\s+file\s+sorgente\s+(?:è|e')\s+stato\s+modificato)"
    r"[^\n.!?;]*", re.IGNORECASE,
)


def _sorgenti_cambiati(cartella: Path, testa: str) -> list[str] | None:
    """Source files that differ from the turn's starting head, committed by checkpoints or not."""
    try:
        def git(*args: str) -> list[str]:
            out = subprocess.run(["git", "-c", "safe.directory=*", *args], cwd=cartella,
                                 capture_output=True, check=True, timeout=20)
            return out.stdout.decode("utf-8", errors="surrogateescape").split("\0")

        cambiati = git("diff", "--name-only", "--no-renames", "-z", testa, "--")
        cambiati += git("ls-files", "--others", "--exclude-standard", "-z")
    except (OSError, subprocess.SubprocessError):
        return None
    return _solo_sorgenti(cartella, cambiati)


def _sorgenti_fra(cartella: Path, da: str, a: str) -> list[str] | None:
    """Source files that differ between two commits (e.g. the turn start and a verified checkpoint)."""
    try:
        out = subprocess.run(["git", "-c", "safe.directory=*", "diff", "--name-only", "--no-renames", "-z", da, a],
                             cwd=cartella, capture_output=True, check=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return _solo_sorgenti(cartella, out.stdout.decode("utf-8", errors="surrogateescape").split("\0"))


def _solo_sorgenti(cartella: Path, cambiati: list[str]) -> list[str]:
    creati = _creati_da_dedalo(cartella)
    return sorted(f for f in set(cambiati) if f and _e_sorgente(cartella, f, creati))


def _e_sorgente(cartella: Path, relativo: str, creati: set[str]) -> bool:
    """A delivered source file: not tooling, not a test, not one of Dedalo's own probes."""
    return (not any(part in _ESCLUSI for part in Path(relativo).parts)
            and not e_file_di_test(relativo)
            and not {"test", "tests", "__tests__", "spec", "specs"}.intersection(Path(relativo).parts[:-1])
            and not e_scarto_di_prova(cartella, relativo, creati))


def _bersaglio_del_verdetto(motivo: str) -> dict[str, list[str]]:
    """Per project: the source files already changed when a NOT DONE verdict came, plus the
    tracked files the verdict names. A project with no change yet has no target.

    after NOT DONE verdicts on the only file changed so far, Dedalo
    spread the fix to three other parsers (breaking their passing tests) and never closed the
    case the verdicts named in the first file.
    """
    from kairos.core import guardia_uscita

    stato = guardia_uscita.stato_estensioni()
    bersagli: dict[str, list[str]] = {}
    for nome, testa in stato.get("dedalo_testa_turno", {}).items():
        percorsi = [Path(p) for p in stato.get("progetti_inizio_turno", {}) if Path(p).name == nome]
        if len(percorsi) != 1:
            continue
        cambiati = _sorgenti_cambiati(percorsi[0], testa)
        if not cambiati:
            continue
        try:
            tracciati = subprocess.run(
                ["git", "-c", "safe.directory=*", "ls-files", "-z"], cwd=percorsi[0],
                capture_output=True, check=True, timeout=20,
            ).stdout.decode("utf-8", errors="surrogateescape").split("\0")
        except (OSError, subprocess.SubprocessError):
            tracciati = []
        per_nome: dict[str, list[str]] = {}
        for f in tracciati:
            if f:
                per_nome.setdefault(Path(f).name, []).append(f)
        nominati = {
            f for f in tracciati if f and (
                f in motivo
                or (len(per_nome[Path(f).name]) == 1
                    and re.search(r"(?<![\w.-])" + re.escape(Path(f).name) + r"(?!\w)", motivo))
            )
        }
        bersagli[str(percorsi[0].resolve())] = sorted(set(cambiati) | nominati)
    return bersagli


def fuori_dal_verdetto(cartella: Path, relativo: str) -> list[str]:
    """The files the last NOT DONE verdict is about, when `relativo` is an existing source file
    outside them; otherwise []. New files, tests and Dedalo's own probes are never outside."""
    from kairos.core import guardia_uscita

    bersaglio = guardia_uscita.stato_estensioni().get("bersaglio_verdetto", {}).get(str(cartella.resolve()))
    if not bersaglio or relativo in bersaglio or not (cartella / relativo).is_file():
        return []
    return [] if not _e_sorgente(cartella, relativo, _creati_da_dedalo(cartella)) else bersaglio


def diff_dall_inizio_turno(max_righe: int = 150, max_colonne: int = 300) -> str:
    """Unified diff of the source files changed in this turn, against each project's turn-start head.

    Checkpoints commit every write, so this is the only view of the work already done: the current
    files alone look like original code. Capped at ``max_righe`` with the count of omitted lines.
    """
    from kairos.core import guardia_uscita

    stato = guardia_uscita.stato_estensioni()
    righe: list[str] = []
    for nome, testa in stato.get("dedalo_testa_turno", {}).items():
        percorsi = [Path(p) for p in stato.get("progetti_inizio_turno", {}) if Path(p).name == nome]
        if len(percorsi) != 1:
            continue
        cambiati = _sorgenti_cambiati(percorsi[0], testa)
        if not cambiati:
            continue
        try:
            def git(*args: str) -> bytes:
                return subprocess.run(["git", "-c", "safe.directory=*", *args], cwd=percorsi[0],
                                      capture_output=True, check=True, timeout=20).stdout

            testo = git("diff", "--no-renames", "--no-color", testa, "--", *cambiati).decode(
                "utf-8", errors="replace")
            # A new file not yet committed by a checkpoint has no diff against the head.
            fuori = set(git("ls-files", "--others", "--exclude-standard", "-z").decode(
                "utf-8", errors="surrogateescape").split("\0"))
        except (OSError, subprocess.SubprocessError):
            continue
        righe.append(f"project {nome}:")
        righe.extend(r if len(r) <= max_colonne else r[:max_colonne] + " ..."
                     for r in testo.splitlines())
        nuovi = [f for f in cambiati if f in fuori]
        if nuovi:
            righe.append("new files not in git yet: " + ", ".join(nuovi))
    if len(righe) > max_righe:
        return "\n".join(righe[:max_righe] + [f"... {len(righe) - max_righe} more lines"])
    return "\n".join(righe)


def correggi_fatti_modifiche(testo: str) -> str:
    """Replace negative file claims with the real diff against the turn's starting head."""
    if not _NESSUN_SORGENTE.search(testo or ""):
        return testo
    from kairos.core import guardia_uscita

    stato = guardia_uscita.stato_estensioni()
    teste = stato.get("dedalo_testa_turno", {})
    if not teste:
        return testo
    sorgenti, sconosciuti = [], []
    for nome, testa in teste.items():
        percorsi = [Path(p) for p in stato.get("progetti_inizio_turno", {}) if Path(p).name == nome]
        if len(percorsi) != 1:
            sconosciuti.append(nome)
            continue
        cambiati = _sorgenti_cambiati(percorsi[0], testa)
        if cambiati is None:
            sconosciuti.append(nome)
        else:
            sorgenti.extend(str(percorsi[0] / f) for f in cambiati)
    fatto = "Source files changed (git diff from turn start): " + (
        ", ".join(sorted(sorgenti)) or ("UNKNOWN" if sconosciuti else "NONE"))
    if sconosciuti:
        fatto += "; diff unavailable for: " + ", ".join(sconosciuti)
    guardia_uscita.scatto("esecuzioni.modifiche_da_diff", fatto)
    return _NESSUN_SORGENTE.sub(lambda _: fatto, testo)


def ricorda_verdetto(esito: str, motivo: str = "") -> None:
    """L'ultimo giudizio sul lavoro di Dedalo (Demiurgo o gate del motore): vale finche' uno dopo non lo cambia."""
    from kairos.core import guardia_uscita

    state = guardia_uscita.stato_estensioni()
    state["verdetto_lavoro"] = (esito, correggi_fatti_modifiche(motivo))
    from kairos.core import client_tools

    if (bridge := client_tools.active()) is not None:
        # A channel continuation is still the same delivery, even with a fresh router turn.
        bridge.completion_state['verdetto_lavoro'] = state['verdetto_lavoro']
    state["bersaglio_verdetto"] = _bersaglio_del_verdetto(motivo) if esito == "NON FATTO" else {}
    if esito == "NON FATTO":
        rejected = state.setdefault("rejected_delivery_versions", set())
        heads = state.setdefault("rejected_delivery_heads", set())
        for project in state.get("progetti_inizio_turno", {}):
            fingerprint = impronta_albero(Path(project))
            if fingerprint:
                rejected.add((str(Path(project).resolve()), fingerprint))
                for event in _eventi_del_turno(traccia_gusci.identita_turno()):
                    if (event.get("impronta") == fingerprint and event.get("testa")
                            and (Path(event["gabbia"]) / event["cwd"]).resolve() == Path(project).resolve()):
                        heads.add((str(Path(project).resolve()), event["testa"]))


def verdetto_corrente() -> tuple[str, str]:
    """The last recorded verdict; every `ricorda_verdetto` stores a new tuple, so identity tells them apart."""
    from kairos.core import guardia_uscita

    from kairos.core import client_tools

    bridge = client_tools.active()
    state = bridge.completion_state if bridge is not None else guardia_uscita.stato_estensioni()
    return state.get('verdetto_lavoro', guardia_uscita.stato_estensioni().get('verdetto_lavoro', ('', '')))


def verdetto_non_fatto() -> str | None:
    """Il motivo dell'ultimo giudizio se e' NON FATTO (anche vuoto), None se non c'e' o e' FATTO."""
    esito, motivo = verdetto_corrente()
    return motivo if esito == "NON FATTO" else None


def e_sonda_del_motore(relativo: str) -> bool:
    """Il file di prova che il motore stesso insegna a Dedalo (check.py nell'esempio del Demiurgo).

    per Java il Demiurgo traduce l'esempio in
    «write Check.java in the same package structure», cioe' dentro src/test/java; li' la regola
    delle cartelle di test lo lasciava nella consegna, rompendo la compilazione.
    """
    # in Go la stessa sonda diventa check_test.go, perche' `go test` legge solo
    # i file *_test.go; non compilava e faceva cadere tutti i 248 test del pacchetto.
    # una classe Check.java nuova in src/main/java era codice del progetto, non la sonda.
    # La sonda insegnata sta alla radice o fra i test, mai fra i sorgenti di produzione.
    file = Path(relativo)
    fra_i_test = bool({"test", "tests", "__tests__", "spec", "specs"} & set(file.parts[:-1]))
    nome = file.stem.casefold()
    # check_test.go e' un file di test per nome (Go li tiene accanto ai sorgenti): vale ovunque.
    return nome == "check_test" or (nome == "check" and (len(file.parts) == 1 or fra_i_test))


#: File che sembrano suite di prova (non verifiche ad hoc in chat).
_FILE_DI_TEST = re.compile(
    r"(?:^|/)(?:"
    r"test_[^/]+\.py|"
    r"[^/]+_test\.(?:go|py|rs)|"
    r"[^/]+Test\.(?:java|kt)|"
    r"[^/]+\.(?:spec|test)\.(?:js|ts|jsx|tsx)|"
    r"[^/]+_spec\.rb"
    r")$",
    re.IGNORECASE,
)


def e_file_di_test(relativo: str) -> bool:
    """Convenzioni dei test della suite, condivise con l’archiviazione."""
    return bool(_FILE_DI_TEST.search((relativo or "").replace("\\", "/")))


def _test_declarations(path: Path) -> set[tuple[str, str]]:
    """Declared test identities, independent of the file name."""
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return set()
        names = {("", node.name) for node in tree.body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test")}
        for cls in tree.body:
            if isinstance(cls, ast.ClassDef):
                names.update((cls.name, node.name) for node in cls.body
                             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"))
        return names
    # Comments and strings must not introduce false Go declarations.
    if path.suffix == ".go":
        text = re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|`[^`]*`', "", text, flags=re.DOTALL)
        package = re.search(r"(?m)^\s*package\s+(\w+)", text)
        return {(package.group(1) if package else "", name) for name in
                re.findall(r"(?m)^\s*func\s+((?:Test|Benchmark|Example|Fuzz)\w*)\s*\(", text)}
    if path.suffix in {".js", ".ts", ".jsx", ".tsx"}:
        # Suite labels are part of the identity; test and it are aliases.
        tokens = re.compile(
            r"//[^\n]*|/\*.*?\*/|"
            r"\b(?P<call>describe|suite|test|it)(?:\.(?:only|skip))?\s*\(\s*"
            r"(?P<quote>['\"])(?P<label>(?:\\.|[^'\"\\\n])*)(?P=quote)|"
            r"['\"`](?:\\.|[^'\"`\\])*['\"`]|(?P<brace>[{}])", re.DOTALL,
        )
        scopes: list[str] = []
        pending = ""
        names = set()
        for token in tokens.finditer(text):
            if token["call"] in {"describe", "suite"}:
                pending = token["label"]
            elif token["call"]:
                names.add(("/".join(scope for scope in scopes if scope), token["label"]))
            elif token["brace"] == "{":
                scopes.append(pending)
                pending = ""
            elif token["brace"] == "}" and scopes:
                scopes.pop()
        return names
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.DOTALL)
    if path.suffix in {".java", ".kt"}:
        scope = "/".join(re.findall(r"\b(?:package|class|object)\s+([\w.]+)", text))
        return {(scope, name) for name in re.findall(
            r"@(?:[\w.]+\.)?Test\b(?:\([^)]*\))?\s*"
            r"(?:(?:public|protected|private|internal|suspend|static|final)\s+)*"
            r"(?:void|fun)\s+(\w+)\s*\(", text)}
    if path.suffix == ".rs":
        scope = "/".join(re.findall(r"\bmod\s+(\w+)\s*\{", text))
        return {(scope, name) for name in re.findall(r"#\[test\]\s*(?:pub\s+)?(?:async\s+)?fn\s+(\w+)\s*\(", text)}
    if path.suffix == ".rb":
        text = re.sub(r"(?m)#.*$", "", text)
        scope = "/".join(re.findall(r"\b(?:class|module)\s+([\w:]+)", text))
        return {(scope, name) for name in re.findall(r"\bdef\s+(test_\w+)\b", text)}
    return set()


def duplicate_new_tests(project: Path, request: str = "") -> set[str]:
    """Drop new duplicates: prefer existing tests, then requested ones, then newer ones."""
    from kairos.core import guardia_uscita

    before = guardia_uscita.stato_estensioni().get("progetti_inizio_turno", {}).get(str(project.resolve()))
    if before is None:
        return set()
    candidates = []
    for relative in _file_del_progetto(project) or {}:
        path = project / relative
        if not e_file_di_test(relative) or path.is_symlink() or e_sonda_per_provenienza_del_turno(project, relative):
            continue
        requested = bool(re.search(r"(?<![\w.-])" + re.escape(path.name) + r"(?![\w-]|\.\w)", request))
        candidates.append((relative in before, requested, path.stat().st_mtime_ns, relative))
    seen: set[tuple[str, str, str, str]] = set()
    duplicates = set()
    for existing, _, _, relative in sorted(candidates, reverse=True):
        path = project / relative
        identities = {(path.parent.as_posix(), path.suffix, scope, name)
                      for scope, name in _test_declarations(path)}
        if not existing and seen.intersection(identities):
            duplicates.add(relative)
        else:
            seen.update(identities)
    return duplicates


def e_prova_temporanea_del_turno(cartella: Path, relativo: str) -> bool:
    """Sonda nuova fuori dalla suite: la provenienza prevale sui checkpoint Git."""
    from kairos.core import guardia_uscita

    stato = guardia_uscita.stato_estensioni()
    prima = stato.get("progetti_inizio_turno", {}).get(str(cartella.resolve()))
    file = Path(relativo)
    if prima is None or relativo in prima:
        return False
    if e_sonda_per_provenienza_del_turno(cartella, relativo):
        return True
    if e_sonda_del_motore(relativo):
        return not _citato_dalla_consegna(cartella, relativo)
    if {"test", "tests", "__tests__", "spec", "specs"} & set(file.parts[:-1]):
        return False
    if (len(file.parts) > 1 and _PAROLA_DI_PROVA.search(file.name)
            and _passato_a_un_comando(cartella, relativo, stato)):
        return e_sonda_per_provenienza_del_turno(cartella, relativo)
    # Il nome da sonda non vale fra i sorgenti di produzione (src/main/...): li' un check/ nuovo e' un package
    # vero: togliere una classe Check.java del progetto rompe la build.
    if "main" not in file.parts[:-1] and re.match(r"(?i)^(?:test_)?(?:check|verify|probe|scratch)(?:[_.-]|$)", file.name):
        return not _citato_dalla_consegna(cartella, relativo)
    # semi_repro.py alla radice, passato da Dedalo a un comando e mai citato
    # dal codice consegnato. Conta da dove viene il file, non come si chiama.
    return e_sonda_per_provenienza_del_turno(cartella, relativo)


def e_sonda_per_provenienza_del_turno(cartella: Path, relativo: str) -> bool:
    """Tell verification purpose apart from merely using a new source file."""
    from kairos.core import guardia_uscita

    stato = guardia_uscita.stato_estensioni()
    prima = stato.get("progetti_inizio_turno", {}).get(str(cartella.resolve()))
    if prima is None or relativo in prima:
        return False
    if relativo in stato.get("dedalo_probe_instructions", {}).get(str(cartella.resolve()), {}):
        return True
    if _throwaway_script(cartella, relativo, prima):
        return True
    file = Path(relativo)
    if (file.suffix == ".java"
            and {"test", "tests", "__tests__", "spec", "specs"} & set(file.parts[:-1])
            and _test_java_avviato_col_main(cartella, relativo, stato)):
        return not _citato_dalla_consegna(cartella, relativo)
    if len(file.parts) > 1 and not e_sonda_del_motore(relativo):
        # Among sources, running a module or a test does not prove temporary purpose
        # by itself. Explicit instructions remain decisive here too.
        if (e_file_di_test(relativo)
                or {"main", "test", "tests", "__tests__", "spec", "specs"} & set(file.parts[:-1])):
            return False
        if not (_PAROLA_DI_PROVA.search(file.name)
                or re.match(r"(?i)^(?:verify|scratch)(?:[_.-]|$)", file.name)):
            return False
    return (_passato_a_un_comando(cartella, relativo, stato)
            and not _citato_dalla_consegna(cartella, relativo))


_TEST_DIRS = {"test", "tests", "__tests__", "spec", "specs"}


def _prints_at_import(testo: str) -> bool:
    """The module writes to stdout when it runs: a program, not importable code."""
    try:
        albero = ast.parse(testo)
    except (SyntaxError, ValueError):
        return False
    for nodo in albero.body:
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for figlio in ast.walk(nodo):
            if (isinstance(figlio, ast.Call) and isinstance(figlio.func, ast.Name)
                    and figlio.func.id in {"print", "pprint"}):
                return True
    return False


def _throwaway_script(cartella: Path, relativo: str, prima: dict[str, str]) -> bool:
    """A new Python file that can only have been written to run or explore, never to be delivered.

    Scratch scripts in the root, in importable packages and in test directories reached the patch
    because the probe rules wanted a probe-like name, a root location or a direct run.
    The signal here is what the file is: it prints when executed (or is empty), nothing delivered
    imports it, the test runner does not collect it, and it sits where a project keeps neither
    scripts nor data: the root, an importable package, or directly inside a test directory.
    """
    file = Path(relativo)
    if (file.suffix != ".py" or file.name in {"__init__.py", "__main__.py", "conftest.py", "setup.py"}
            or e_file_di_test(relativo)):
        return False
    if len(file.parts) > 1 and not (
            file.parent.name in _TEST_DIRS or (file.parent.as_posix() + "/__init__.py") in prima):
        return False
    try:
        testo = (cartella / relativo).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    # An empty module in a test package is not a test and cannot be imported for anything.
    vuoto = not testo.strip() and bool(_TEST_DIRS & set(file.parts[:-1]))
    if not (vuoto or _prints_at_import(testo)) or _citato_dalla_consegna(cartella, relativo):
        return False
    # Only the coder's own files: written by it, born from its commands, or run by it.
    from kairos.core import guardia_uscita

    return (relativo in _creati_da_dedalo(cartella) or _non_ricevuto(cartella, relativo)
            or _passato_a_un_comando(cartella, relativo, guardia_uscita.stato_estensioni()))


_PROBE_CREATION = re.compile(
    r"\b(?:write|create|add)\b.*(?:\b(?:check|verification|probe|scratch|temporary|reproduction)\s+"
    r"(?:script|file|class|test)\b|\b(?:script|file|class)\b.*\bto\s+(?:check|verify|probe)\b|"
    r"\btest\s+class\b.*\b(?:run|execute)\b.*\b(?:java|kotlin)\b)",
    re.IGNORECASE,
)


def remember_probe_writes(project: Path, before: dict[str, str] | None, instructions: str) -> None:
    """Record explicit probe creation, without treating regression-test requests as probes."""
    from kairos.core import guardia_uscita

    if before is None:
        return
    for relative in (_file_del_progetto(project) or {}).keys() - before.keys():
        # Match purpose in the instruction, never words inside the file name.
        text = instructions.replace(relative, "<file>").replace(Path(relative).name, "<file>")
        clauses = re.split(r"[;\n]|\.\s+|\band\b", text, flags=re.IGNORECASE)
        standalone_class = (re.search(r"\b(?:write|create|add)\s+(?:a\s+)?test\s+class\s*(?:in\s+)?[(`]*<file>", text, re.IGNORECASE)
                            and re.search(r"\b(?:run|execute)\b.*\b(?:java|kotlin)\b", text, re.IGNORECASE | re.DOTALL))
        if standalone_class or any("<file>" in clause and _PROBE_CREATION.search(clause)
               and not re.search(r"\b(?:regression|unit|integration)\s+tests?\b", clause, re.IGNORECASE)
               for clause in clauses):
            guardia_uscita.stato_estensioni().setdefault("dedalo_probe_instructions", {}).setdefault(
                str(project.resolve()), {},
            )[relative] = instructions


def build_error_files(event: dict[str, Any]) -> dict[str, str]:
    """Capture compiler-rejected bytes and subsequent successful rechecks."""
    if event.get("exit_code") == 0:
        from kairos.core import guardia_uscita

        previous = guardia_uscita.stato_estensioni().get("dedalo_esecuzioni", [])
        paths = {path for old in previous if old.get("gabbia") == event.get("gabbia")
                 for path in old.get("build_error_files", {})}
        return {path: _impronta_file(Path(path)) for path in paths if Path(path).is_file()}
    if event.get("exit_code") in {None, 0} or not errore_di_build(event.get("output", "")):
        return {}
    base, _ = _command_location(event)
    files = {}
    paths = re.findall(r"(?:^|\s|[\"'])([^\s\"']+\.[\w]+):(?:\d+(?::\d+)?|\[\d+,\d+\])", event.get("output", ""))
    paths += re.findall(r'File "([^"]+)", line \d+', event.get("output", ""))
    command = event.get("comando", [])
    container = command and Path(command[0]).stem.lower() == "docker"
    root = Path(event["gabbia"]) / event.get("cwd", "")
    for name in paths:
        path = (root / name[3:] if container and name.startswith("/w/") else base / name).resolve()
        if path.is_file() and path.is_relative_to(root.resolve()):
            files[str(path)] = _impronta_file(path)
    return files


def new_test_with_build_error(project: Path, relative: str) -> bool:
    """A new test rejected by a compiler cannot be delivered unchanged."""
    from kairos.core import guardia_uscita

    state = guardia_uscita.stato_estensioni()
    before = state.get("progetti_inizio_turno", {}).get(str(project.resolve()))
    if before is None or relative in before:
        return False
    if not (e_file_di_test(relative) or {"test", "tests", "__tests__", "spec", "specs"} & set(Path(relative).parts[:-1])):
        return False
    path = (project / relative).resolve()
    successful = set()
    current = _impronta_file(path)
    for event in reversed(state.get("dedalo_esecuzioni", [])):
        command = (event.get("gabbia"), event.get("cwd"), event.get("execution_cwd"), tuple(event.get("comando", [])))
        digest = event.get("build_error_files", {}).get(str(path))
        if digest != current:
            continue
        if event.get("exit_code") == 0:
            successful.add(command)
        elif command not in successful:
            # A duplicate-only diagnostic ceases to apply once the other declaration is archived.
            locations = [line for line in event.get("output", "").splitlines()
                         if re.search(r"\.\w+:\d+(?::\d+)?", line)]
            if locations and all(re.search(
                r"\bredeclared\b|\bduplicate\b|\bother declaration\b|\bprevious (?:declaration|definition)\b",
                line, re.IGNORECASE,
            ) for line in locations) and any(not Path(other).exists() for other in event["build_error_files"]):
                continue
            return True
    return False


def _command_location(event: dict[str, Any]) -> tuple[Path, list[str]]:
    """Resolve host and container argv against their actual working directory."""
    root = Path(event["gabbia"]) / event.get("cwd", "")
    base = Path(event.get("execution_cwd") or root)
    command = event.get("comando", [])
    if command and Path(command[0]).stem.lower() == "docker" and "-w" in command:
        index = command.index("-w")
        workdir = command[index + 1]
        if workdir == "/w" or workdir.startswith("/w/"):
            base = root / workdir[3:]
        command = [str(root / arg[3:]) if arg.startswith("/w/") else arg for arg in command[index + 3:]]
    return base, command


def _passato_a_un_comando(cartella: Path, relativo: str, stato: dict) -> bool:
    """Uso del file nel turno, anche come classe JVM senza estensione."""
    bersaglio = (cartella / relativo).resolve()
    for e in stato.get("dedalo_esecuzioni", []):
        if e.get("verifica") not in {"esecuzione", "compilazione"} or not e.get("gabbia"):
            continue
        # Suite execution is evidence for a regression test, not standalone probe use.
        if dati_test(e.get("comando", []), "")["test"]:
            continue
        if e.get("verifica") == "compilazione" and bersaglio.suffix not in {".java", ".kt"}:
            continue
        # Automatic project compilation is not probe use.
        if e.get("verifica") == "compilazione" and e.get("origine") == "gabbia":
            continue
        base, comando = _command_location(e)
        for arg in comando[1:]:
            if Path(arg).name == bersaglio.name and (base / arg).resolve() == bersaglio:
                return True
        if bersaglio.suffix not in {".java", ".kt"}:
            continue
        programma = Path(comando[0]).stem.lower() if comando else ""
        if programma not in {"java", "javac", "kotlin"}:
            continue
        salta = False
        for arg in comando[1:]:
            if salta:
                salta = False
                continue
            if arg in {"-cp", "-classpath", "--class-path", "-p", "--module-path", "-d", "--source"}:
                salta = True
                continue
            if arg.startswith("-"):
                continue
            classe = arg.replace(".", "/")
            nomi = [classe]
            if bersaglio.suffix == ".kt" and classe.endswith("Kt"):
                nomi.append(classe[:-2])
            if any((base / (nome + bersaglio.suffix)).resolve() == bersaglio for nome in nomi):
                return True
            # Dopo la classe del launcher vengono i dati del programma, non altri tipi da eseguire.
            if programma != "javac":
                break
    return False


def _test_java_avviato_col_main(cartella: Path, relativo: str, stato: dict) -> bool:
    """A test class launched through its own main is a standalone verification."""
    testo = (cartella / relativo).read_text(encoding="utf-8", errors="replace")
    testo = re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"', "", testo, flags=re.DOTALL)
    if not re.search(r"\bstatic\s+void\s+main\s*\(", testo):
        return False
    package = re.search(r"\bpackage\s+([\w.]+)\s*;", testo)
    classe = (package.group(1) + "." if package else "") + Path(relativo).stem
    for evento in stato.get("dedalo_esecuzioni", []):
        if (evento.get("verifica") != "esecuzione" or evento.get("exit_code") is None
                or not evento.get("gabbia")
                or (Path(evento["gabbia"]) / evento.get("cwd", "")).resolve() != cartella.resolve()):
            continue
        base, comando = _command_location(evento)
        if not comando or Path(comando[0]).stem.lower() != "java":
            continue
        salta = False
        for arg in comando[1:]:
            if salta:
                salta = False
                continue
            if arg in {"-cp", "-classpath", "--class-path", "-p", "--module-path", "--source"}:
                salta = True
                continue
            if arg in {"-jar", "-m", "--module"}:
                break
            if arg.startswith("-"):
                continue
            if arg == classe or (base / arg).resolve() == (cartella / relativo).resolve():
                return True
            break
    return False


def _citato_dalla_consegna(cartella: Path, relativo: str) -> bool:
    """Un altro file della consegna nomina il file (import, include, manifest)."""
    dopo = _file_del_progetto(cartella) or {}
    nome = Path(relativo)
    # Il nome senza estensione vale solo come modulo importato o tipo: il
    # valore 'check' in un sorgente non e' un riferimento a check.js.
    riferimenti = [r"(?:\b(?:from|import|require|include)\s*\(?\s*['\"])(?:[\w./@-]+/)?"
                   + re.escape(nome.name) + r"['\"]"]
    riferimenti.append(
        r"\b(?:from\s+|import\s+|require\s*\(\s*|import\s*\(\s*)"
        r"['\"]?(?:[\w./@-]+[./])?" + re.escape(nome.stem) + r"(?=['\"\s;),]|$)"
    )
    if nome.suffix in {".java", ".kt", ".cs", ".scala"}:
        riferimenti.append(r"\b(?:new\s+|extends\s+|implements\s+|import\s+(?:[\w]+\.)*)"
                           + re.escape(nome.stem) + r"\b")
        riferimenti.append(r"\b" + re.escape(nome.stem) + r"\s+(?:[A-Za-z_]\w*)\s*[;=,)\{]")
    cerca = re.compile("|".join(riferimenti))
    for altro in dopo:
        if altro == relativo:
            continue
        # i report che lo strumento scrive in una cartella nascosta nominavano la sonda analizzata.
        # Cita solo cio' che si consegna: niente cartelle nascoste ne' altre sonde del turno.
        if any(parte.startswith(".") for parte in Path(altro).parts[:-1]) or e_sonda_del_motore(altro) or re.match(
                r"(?i)^(?:test_)?(?:check|verify|probe|scratch)(?:[_.-]|$)", Path(altro).name):
            continue
        try:
            testo = (cartella / altro).read_bytes()[:500_000].decode("utf-8", errors="ignore")
        except OSError:
            continue
        if nome.suffix in {".java", ".kt", ".cs", ".scala"}:
            testo = re.sub(r"/\*.*?\*/|//[^\n]*", "", testo, flags=re.DOTALL)
        for riferimento in cerca.finditer(testo):
            # Un import relativo nomina il modulo rispetto al file che importa:
            # src/cli.ts -> ./check.js non usa la sonda check.js della radice.
            token = re.search(r"([\w./@-]+)['\"]?$", testo[:riferimento.end()])
            percorso = token.group(1) if token else ""
            if "/" not in percorso:
                return True
            destinazione = Path(percorso)
            if not destinazione.suffix:
                destinazione = destinazione.with_suffix(nome.suffix)
            basi = [Path(altro).parent]
            if not percorso.startswith("."):
                basi.append(Path("."))
            if any((cartella / base / destinazione).resolve() == (cartella / relativo).resolve()
                   for base in basi):
                return True
    return False


def fatti_progetti() -> list[dict[str, Any]]:
    """Differenze correnti rispetto al primo accesso, anche dopo commit o ripristini."""
    from kairos.core import guardia_uscita

    fatti = []
    for nome, prima in guardia_uscita.stato_estensioni().get("progetti_inizio_turno", {}).items():
        cartella = Path(nome)
        dopo = _file_del_progetto(cartella)
        fatto = {"progetto": nome, "stato": "non_verificabile", "soluzione": [], "prove": []}
        if prima is not None and dopo is not None:
            fatto["stato"] = "verificato"
            creati = _creati_da_dedalo(cartella)
            for file in sorted(prima.keys() | dopo.keys()):
                if prima.get(file) == dopo.get(file):
                    continue
                # La provenienza resta utile anche quando il controllo e' stato tolto.
                prova = (bool(_NOME_DI_PROVA.search(Path(file).name)) and file not in prima
                         or e_scarto_di_prova(cartella, file, creati))
                fatto["prove" if prova else "soluzione"].append(file)
        fatti.append(fatto)
    return fatti


def risposta_senza_soluzione(fatti: list[dict[str, Any]], *, lingua: str) -> str:
    """Resoconto certo quando non c'e' una soluzione salvata; nessuna bozza diventa consegna."""
    from kairos.core.messaggi import __ as msg
    righe = []
    for fatto in fatti:
        if fatto["stato"] != "verificato":
            stato = msg("dedalo.progetto_non_verificabile", lingua)
        else:
            stato = msg("dedalo.nessuna_modifica", lingua)
        righe.append(fatto["progetto"] + ": " + stato)
        if fatto["prove"]:
            righe.append(msg("dedalo.solo_prove", lingua, elenco=", ".join(fatto["prove"])))
    verificato, _ = verifica_progetti(traccia_gusci.identita_turno(), [f["progetto"] for f in fatti])
    esito = msg("dedalo.si", lingua) if verificato else msg("dedalo.no", lingua)
    righe.append(msg("dedalo.comportamento_verificato", lingua, esito=esito))
    progetti = {Path(f["progetto"]).resolve() for f in fatti}
    osservazioni = [e for e in _eventi_del_turno(traccia_gusci.identita_turno())
                    if (Path(e["gabbia"]) / e["cwd"]).resolve() in progetti]
    if osservazioni:
        righe.append(msg("dedalo.osservazioni", lingua))
        for evento in osservazioni[-2:]:
            righe.append(limita_argomenti(json.dumps(evento["comando"], ensure_ascii=False))
                         + f" (exit_code={evento.get('exit_code')})\n"
                         + evento.get("output", "")[-1500:])
    righe.append(msg("dedalo.resta_da_fare", lingua))
    return "\n".join(righe)


# Guardia d'uscita complementare ai fatti: una frase di salvataggio non e' una prova.
_SALVATAGGIO = re.compile(
    r"\b(?:salvat[oaie]|scritt[oaie]|modificat[oaie]|corrett[oaie]|aggiornat[oaie]|"
    r"implementat[oaie]|applicat[oaie]|risolt[oaie]|saved|written|wrote|modified|"
    r"changed|updated|fixed|patched|implemented|applied)\b", re.IGNORECASE,
)
_FILE_RISPOSTA = re.compile(r"[\w./\\-]+\.[a-zA-Z][a-zA-Z0-9]{0,12}\b")
_ESTENSIONI_FILE = frozenset(
    "py pyi pyx ipynb js jsx mjs cjs ts tsx vue svelte astro html htm css scss sass less json jsonc yaml yml toml ini cfg "
    "conf env lock txt md rst tex csv tsv xml sql db sqlite sh bash zsh ps1 bat cmd go rs java kt kts scala c h cc cpp hpp "
    "cs fs rb php pl lua r swift m mm dart ex exs erl hs clj groovy gradle mk cmake make dockerfile tf proto graphql "
    "pdf docx xlsx pptx odt png jpg jpeg gif svg ico webp log gz zip tar".split()
)
_NON_FILE = frozenset({"e.g", "i.e", "etc", "vs", "cf", "ca", "approx", "resp", "ecc", "es", "n.b", "p.s", "a.k.a"})
_VERSIONE = re.compile(r"v?\d+(?:\.\d+)*(?:[a-z]\d*)?", re.IGNORECASE)
_AVVERBI = r"(?:(?:also|now|just|already|successfully|then|appena|gia'|già|poi|quindi)\s+)?"
_PARTICIPI = "(?:" + _SALVATAGGIO.pattern[len(r"\b(?:"):-len(r")\b")] + ")"
# Dichiarazione in prima persona («I fixed», «ho corretto», «I've updated») o di consegna («the fix has been applied»).
_DICHIARAZIONE = re.compile(
    r"\b(?:I|we)(?:'ve|\s+have|\s+had)?\s+" + _AVVERBI + _PARTICIPI + r"\b"
    r"|\b(?:ho|abbiamo)\s+" + _AVVERBI + _PARTICIPI + r"\b"
    r"|\b(?:fix|patch|changes?|solution|correzione|soluzione|modifiche|modifica)\s+"
    r"(?:(?:has|have|is|are|was|were|e'|è|sono)\s+)?(?:(?:been|stata|stato|state|stati)\s+)?" + _PARTICIPI + r"\b",
    re.IGNORECASE,
)


# Dichiarazione di riuscita: falsa se il motore ha riportato indietro il lavoro e nessuno ha provato cio' che resta.
_RIUSCITA = re.compile(
    r"\b(?:risolt[oaie]|solved|resolved|fixed|completat[oaie]|completed|verificat[oaie]|verified|"
    r"(?:ho|abbiamo) corrett[oaie]|ora funziona(?:no)?|funziona(?:no)? (?:ora|correttamente)|"
    r"now works?|works? (?:now|correctly)|tests? (?:now )?(?:all )?pass(?:es|ed)?|"
    r"test (?:ora )?(?:passano|passati|superati))\b", re.IGNORECASE,
)
_NEGATO = re.compile(r"(?:\b(?:non|not|never|cannot|mai|senza|without|be|da|essere)\b|n't)[^.;,:]{0,20}$", re.IGNORECASE)


def _dichiara_riuscita(frase: str) -> bool:
    return any(not _NEGATO.search(frase[:m.start()]) for m in _RIUSCITA.finditer(frase))


def _file_citati(frase: str) -> set[str]:
    """File davvero citati: hanno un separatore di percorso o un'estensione nota; mai «e.g.», «etc.», versioni."""
    trovati = set()
    for candidato in _FILE_RISPOSTA.findall(frase):
        nome = candidato.strip(".,;:")
        parti = [x.strip(".") for x in re.split(r"[/\\]", nome) if x.strip(".")]
        if not parti or all(x.lower() in _NON_FILE or _VERSIONE.fullmatch(x) for x in parti):
            continue
        if "/" in nome or "\\" in nome or nome.rsplit(".", 1)[-1].lower() in _ESTENSIONI_FILE:
            trovati.add(nome.removeprefix("./"))
    return trovati


def _lavoro_sul_codice(fatti: list[dict[str, Any]]) -> bool:
    """Dedalo ha eseguito qualcosa o tentato una scrittura nel turno, o i file del progetto sono cambiati."""
    from kairos.core import guardia_uscita

    if any(f["soluzione"] or f["prove"] for f in fatti):
        return True
    if guardia_uscita.stato_estensioni().get("dedalo_scritture"):
        return True
    return bool(_eventi_del_turno(traccia_gusci.identita_turno()))


def restore_broken_build() -> list[str]:
    """Do not deliver bytes proven broken by compiler or interpreter.

    Unknown versions or ones changed after the check are not proven broken.
    Recovery uses engine checkpoints and keeps the failed draft.
    """
    # Preserve the rejected draft for further work; a reset cannot turn it into success.
    if verdetto_non_fatto() is not None:
        return []

    from kairos.extensions.daimones.core.dedalo import dedalo
    from kairos.core import guardia_uscita

    events = _eventi_del_turno(traccia_gusci.identita_turno())
    restored = []
    non_ripristinati = guardia_uscita.stato_estensioni()["dedalo_build_non_ripristinate"] = []
    for name, initial in dedalo.teste_di_inizio_turno().items():
        project = dedalo._safe_path(name)
        builds = [e for e in events
                  if (Path(e["gabbia"]) / e["cwd"]).resolve() == project.resolve()
                  and (e.get("verifica") == "compilazione" or errore_di_build(e.get("output", "")))]
        if not builds:
            continue
        corrente = impronta_albero(project)
        # Checks also cover single files: a green build on another
        # source does not clear an error on bytes that stayed identical.
        correnti = _file_del_progetto(project) or {}
        iniziali = (guardia_uscita.stato_estensioni().get("progetti_inizio_turno", {})
                    .get(str(project.resolve())) or {})
        for evento in builds:
            if (evento.get("exit_code") in (0, None) or evento.get("errore")
                    or not errore_di_build(evento.get("output", ""))
                    or not evento.get("impronta")
                    or evento["impronta"] != evento.get("impronta_dopo")
                    or evento["impronta"] == corrente):
                continue
            prima, dopo = evento.get("file_prima") or {}, evento.get("file_dopo") or {}
            posizioni = _posizioni_build_rotta(evento.get("output", ""))
            for file, digest in prima.items():
                if (digest == dopo.get(file) == correnti.get(file) and digest != iniziali.get(file)
                        and any(pos == file or pos.endswith("/" + file) for pos in posizioni)):
                    non_ripristinati.append(str(project / file))
        last = builds[-1]
        if (last.get("exit_code") in (0, None) or last.get("errore")
                or not errore_di_build(last.get("output", ""))
                or not last.get("impronta")
                or last.get("impronta") != last.get("impronta_dopo")):
            continue
        if last["impronta"] != corrente:
            continue
        # A compiler can reject the original project too: restore only actual edits.
        changed = dedalo._esegui_figlio(["git", "diff", "--quiet", initial, "--"], project)
        if changed.returncode != 1:
            continue
        best = migliore_versione(traccia_gusci.identita_turno(), str(project))
        failed = {e.get("impronta") for e in builds
                  if e.get("exit_code") not in (0, None) and errore_di_build(e.get("output", ""))}
        if best and (best.get("verifica") != "compilazione" or best.get("impronta") in failed):
            best = None
        try:
            target = best["testa"] if best else initial
            dedalo.riporta_a_testa(name, target)
            if dedalo._esegui_figlio(["git", "diff", "--quiet", target, "--"], project).returncode != 0:
                raise ValueError("Checkpoint recovery did not restore the expected bytes")
            dedalo._registra_stato_lavoro(project)
            restored.append(str(project))
            non_ripristinati[:] = [p for p in non_ripristinati if not Path(p).is_relative_to(project)]
        except (OSError, ValueError, subprocess.SubprocessError):
            logger.exception("Broken build not restored: %s", project)
            non_ripristinati.append(str(project))
    if restored:
        dedalo.archivia_prove_del_turno()
    return restored


def consegna_onesta(risposta: str, fatti: list[dict[str, Any]], *, lingua: str) -> str:
    """Conserva diagnosi e lavoro restante, togliendo le dichiarazioni smentite dal disco."""
    from kairos.core.messaggi import __ as msg
    from kairos.core import guardia_uscita
    restored = restore_broken_build()
    non_ripristinati = guardia_uscita.stato_estensioni().get("dedalo_build_non_ripristinate", [])
    if restored:
        fatti = fatti_progetti()
    risposta = correggi_fatti_modifiche(risposta)
    non_fatto = verdetto_non_fatto() is not None
    if not fatti and not non_fatto and not non_ripristinati:
        return risposta
    ammessi = {str(Path(f["progetto"]) / nome) for f in fatti for nome in f["soluzione"]}
    relativi = {nome for f in fatti for nome in f["soluzione"]}
    ripristinati = list(dict.fromkeys([*restored, *progetti_ripristinati()]))
    originali = {f["progetto"] for f in fatti
                 if f["stato"] == "verificato" and not f["soluzione"] and not f["prove"]}
    elenco_ripristinati = ", ".join(Path(p).name + (" (turn-start original)" if p in originali else "")
                                   for p in ripristinati)
    frasi = []
    dichiarato = False
    for frase in re.split(r"(?<=[.!?;])\s+|\n+", risposta):
        if (ripristinati or non_fatto or non_ripristinati) and _dichiara_riuscita(frase):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("esecuzioni.consegna_toglie_riuscita", frase)
            continue
        if _SALVATAGGIO.search(frase):
            citati = _file_citati(frase)
            prima_persona = bool(_DICHIARAZIONE.search(frase))
            dichiarato = dichiarato or bool(citati) or prima_persona
            if citati and (not ammessi or not citati.issubset(ammessi | relativi)):
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("esecuzioni.consegna_toglie_file_non_salvato", frase)
                continue
            if not citati and prima_persona and not ammessi:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("esecuzioni.consegna_toglie_promessa_senza_soluzione", frase)
                continue
        frasi.append(frase)
    diagnosi = " ".join(frasi).strip()
    if non_ripristinati:
        guardia_uscita.scatto("esecuzioni.build_non_ripristinata")
        avviso = msg("dedalo.build_non_ripristinata", lingua, elenco=", ".join(non_ripristinati))
        if ripristinati:
            avviso += "\n\n" + msg("dedalo.ripristinato", lingua,
                                    elenco=elenco_ripristinati)
        return "\n\n".join(filter(None, (avviso, diagnosi)))
    if non_fatto and not ripristinati:
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("esecuzioni.consegna_non_accettata")
        avviso = msg("dedalo.non_accettato", lingua)
        if relativi:
            avviso += " " + msg("dedalo.modificati", lingua, elenco=", ".join(sorted(relativi)))
        elif fatti:
            avviso += "\n\n" + risposta_senza_soluzione(fatti, lingua=lingua)
        return "\n\n".join(filter(None, (avviso, diagnosi)))
    if ripristinati:
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("esecuzioni.consegna_ripristinata")
        avviso = msg(
            "dedalo.ripristinato", lingua,
            elenco=elenco_ripristinati,
        )
        return "\n\n".join(filter(None, (avviso, diagnosi)))
    if not ammessi:
        if not dichiarato and not _lavoro_sul_codice(fatti):
            return risposta
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("esecuzioni.consegna_senza_soluzione")
        return "\n\n".join(filter(None, (risposta_senza_soluzione(fatti, lingua=lingua), diagnosi)))
    return diagnosi or msg("dedalo.file_soluzione", lingua, elenco=", ".join(sorted(ammessi)))


#: Names of failing tests in the standard reports (pytest, go, cargo, unittest); never an exercise's content.
_NOMI_FALLITI = (
    re.compile(r"(?m)^(?:FAILED|ERROR) (\S+::\S+)"),
    re.compile(r"(?m)^\s*--- FAIL: (\S+)"),
    re.compile(r"(?m)^test (\S+) \.\.\. FAILED"),
    re.compile(r"(?m)^(?:FAIL|ERROR): (\w+) \(([\w.]+)\)"),
)
_TETTO_NOMI_FALLITI = 20


def nomi_falliti(testo: str) -> list[str]:
    """The failing tests a runner's report names, in order, without repeats (capped)."""
    nomi = []
    for forma in _NOMI_FALLITI:
        for m in forma.finditer(testo):
            nomi.append(f"{m.group(2)}.{m.group(1)}" if forma.groups == 2 else m.group(1))
    return list(dict.fromkeys(nomi))[:_TETTO_NOMI_FALLITI]


def dati_test(argv: list[str], output: str) -> dict[str, Any]:
    """Riconosce runner e riepiloghi standard, mai il contenuto di un esercizio."""
    parole = list(argv)
    # Il comando Docker di Dedalo monta il progetto in /w e poi passa image + argv.
    if parole and Path(parole[0]).stem == "docker" and "-w" in parole:
        parole = parole[parole.index("-w") + 3:]
    programma = Path(parole[0]).stem if parole else ""
    argomenti = parole[1:]
    runner = (
        programma in {"pytest", "py.test"}
        or ("-m" in argomenti and argomenti[argomenti.index("-m") + 1:][:1] in (["pytest"], ["unittest"]))
        or (programma in {"npm", "go", "cargo", "gradle", "gradlew", "mvn"} and "test" in argomenti)
    )
    risultato: dict[str, Any] = {"test": runner, "passati": None, "falliti": None, "errori": None}
    if not runner:
        return risultato
    testo = re.sub(r"\x1b\[[0-9;]*m", "", output)
    # pytest, cargo, Jest (il riepilogo Tests evita il conteggio delle suite).
    righe = [r for r in testo.splitlines() if not r.lstrip().startswith("Test Suites:")]
    cargo = [r for r in righe if r.startswith("test result:")]
    if cargo:
        righe = [" ".join(cargo)]
    for riga in righe:
        numeri = re.findall(r"\b(\d+)\s+(passed|failed|errors?)\b", riga)
        if numeri:
            risultato.update(passati=0, falliti=0, errori=0)
            for numero, tipo in numeri:
                risultato[{"passed": "passati", "failed": "falliti", "error": "errori", "errors": "errori"}[tipo]] += int(numero)
    # unittest: Ran N tests ... OK / FAILED (failures=N, errors=N).
    unita = re.search(r"Ran (\d+) tests?\b", testo)
    if unita:
        falliti = re.search(r"failures=(\d+)", testo)
        errori = re.search(r"errors=(\d+)", testo)
        n_falliti, n_errori = int(falliti[1]) if falliti else 0, int(errori[1]) if errori else 0
        saltati = re.search(r"skipped=(\d+)", testo)
        n_saltati = int(saltati[1]) if saltati else 0
        risultato.update(passati=max(0, int(unita[1]) - n_falliti - n_errori - n_saltati),
                         falliti=n_falliti, errori=n_errori)
    tap_passati = re.search(r"(?m)^# pass (\d+)\s*$", testo)
    tap_falliti = re.search(r"(?m)^# fail (\d+)\s*$", testo)
    if tap_passati and tap_falliti:
        risultato.update(passati=int(tap_passati[1]), falliti=int(tap_falliti[1]), errori=0)
    maven = re.findall(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)", testo)
    if maven:
        n, falliti, errori, saltati = map(int, maven[-1])
        risultato.update(passati=max(0, n - falliti - errori - saltati), falliti=falliti, errori=errori)
    gradle = re.search(r"(\d+) tests completed(?:, (\d+) failed)?(?:, (\d+) skipped)?", testo)
    if gradle:
        n, falliti, saltati = int(gradle[1]), int(gradle[2] or 0), int(gradle[3] or 0)
        risultato.update(passati=max(0, n - falliti - saltati), falliti=falliti, errori=0)
    risultato["nomi_falliti"] = nomi_falliti(testo)
    if risultato["passati"] is None and (
        re.search(r"\b\d+ skipped\b|\bno tests ran\b|\bno tests to run\b", testo)
        or ("[no test files]" in testo or "[no tests to run]" in testo)
        and not re.search(r"(?m)^ok\s+", testo)
    ):
        risultato.update(passati=0, falliti=0, errori=0)
    return risultato


#: 16/11: Dedalo scriveva un check che passava sul codice rotto, dichiarava «gia'
#: corretto» e il giudice lo prendeva per buono mentre i test veri fallivano.
NON_RIPRODUCE = (
    "your check passes on the unchanged code, so it does not reproduce the real failure: "
    "use the failing inputs and expected values from the error output in the request, and the same "
    "comparison the failing test makes (the same assertion or matcher shown there), not a looser one"
)
NON_ESEGUITO = (
    "no check failed on the unchanged code: before changing the solution, write a check with "
    "the failing inputs and expected values copied from the error output in the request, run "
    "it, and see it fail"
)


#: Uscite che non sono un test fallito ma un runner che non ha provato niente (jest «0 matches»,
#: go «[build failed]»...): non riproducono nessun guasto. 16/11, calcolo numerico.
_NON_UN_FALLIMENTO = re.compile(
    r"\b0 matches\b|No tests found|\[build failed\]|\[setup failed\]|no test files|"
    r"Cannot find module|ModuleNotFoundError|command not found",
    re.IGNORECASE,
)


#: 18/11: un controllo scritto a mano stampava «Match: false» ed usciva 0; il motore lo
#: dava per verde («your check passes on the unchanged code», 19 volte) e il lavoro giusto veniva annullato.
#: Un controllo che stampa da solo una differenza e' un controllo rosso, qualunque sia l'exit code.
_DIFFERENZA_STAMPATA = re.compile(
    # «OK: no MarkupError» e' un successo; «no» conta solo se non apre una frase.
    r"\b(?:match(?:es|ed)?|equals?|same|correct|pass(?:ed)?|ok)\s*[:=]\s*(?:false\b|no\b(?![ \t]+\w))|"
    r"(?m:^\s*(?:expected|atteso|attesi)\s*(?:!=|≠)\s*(?:actual|got|ottenut[oi])\s*$)|"
    r"\b(?:FP|FN|false[ _-]*(?:positives?|negatives?)|falsi[ _-]*(?:positivi|negativi)|"
    r"differences?|differenze|mismatches|errors?|errori)\s*[:=]\s*[1-9]\d*\b|"
    r"\bMISMATCH(?:ES)?\b(?!\s*[:=]\s*(?:0|false|no)\b)|\b[1-9]\d*\s+mismatch\w*|"
    # 18/11: «FAIL: What is? -> 'unknown operation' (expected 'syntax error')» con exit 0.
    r"(?m-i:^\s*FAIL(?:ED|URE)?\s*:(?!\s*0\b))|"
    # 20/11, pod: «Test 2 failed: Expected 3, got 2», «Test 1 (verse 1): FAIL», «✗ Measure 1…» con exit 0.
    # Fuori dalle virgolette: una riga di sorgente stampata (`throw new Error("Test 1 failed:`) non conta.
    r"(?m:^[^\"'`\n]*?(?<!\b0 )(?<!\bno )\bfail(?:ed|s)?\b[ \t]*(?::(?![ \t]*0\b)|$))|(?m:^[ \t]*[✗✘❌])",
    re.IGNORECASE,
)


# Coppie stampate, non sorgente: l'uguaglianza dei valori si decide in codice.
_CONFRONTO_STAMPATO = re.compile(
    r"(?im)^\s*(?:expected|atteso|attesi)\s*[:=]?\s*(.+?)"
    r"(?:,?\s+|\s*,\s*)(?:got|actual|obtained|ottenuto|ottenuti)\s*[:=]?\s*(.+?)\s*$"
)


def differenza_stampata(testo: str) -> bool:
    """Riusa la cura 13 e confronta coppie esplicite expected/actual."""
    return bool(_DIFFERENZA_STAMPATA.search(testo) or any(
        atteso.strip() != ottenuto.strip() for atteso, ottenuto in _CONFRONTO_STAMPATO.findall(testo)
    ))


def _rosso(evento: dict[str, Any]) -> bool:
    if evento.get("falliti") or evento.get("errori"):
        return True
    if differenza_stampata(evento.get("output") or ""):
        return True
    return evento.get("exit_code") not in (0, None) and not _NON_UN_FALLIMENTO.search(evento.get("output") or "")


def _a_vuoto(evento: dict[str, Any]) -> bool:
    """Corsa che non ha eseguito nessun test (ne' passato ne' fallito): non prova niente."""
    return evento.get("passati") == 0 and not (evento.get("falliti") or evento.get("errori"))


def _verde(evento: dict[str, Any]) -> bool:
    return evento.get("exit_code") == 0 and not _rosso(evento) and evento.get("passati") != 0


#: 17/11: l'overflow nasceva dentro `toEqual` di jest e 27 controlli
#: scritti a mano non lo facevano scattare. Il framework che ha dato l'errore vero, riconosciuto
#: dalla forma dell'uscita (mai dal nome di un esercizio). Java escluso: il runner (gradle/mvn)
#: non gira nella gabbia, un controllo con `main` e' l'unico possibile.
_FRAMEWORK_ERRORE = (
    ("jest", re.compile(r"expect\(received\)|Test Suites:|\bjest\b|●.*›")),
    ("pytest", re.compile(r"={3,} FAILURES ={3,}|short test summary info|^E {3}", re.M)),
    ("go", re.compile(r"--- FAIL:|\[build failed\]|_test\.go:\d+")),
    ("cargo", re.compile(r"test result: FAILED|panicked at|---- \S+ stdout ----")),
)
NON_STESSO_STRUMENTO = (
    "your check fails on the unchanged code, but not with the test framework that produced the real "
    "error ({fw}): a hand-made script can fail for another reason, or not reach the line that "
    "overflows or differs. Write the check as a test of that framework (same matcher or assertion "
    "as the error output), run it with that runner, and see it fail with the real error"
)


#: 17/11: quando l'errore vero e' di compilazione/import il test non e' nemmeno partito: la
#: riproduzione e' la build stessa e un controllo scritto a mano non aggiunge niente
#: (tre progetti: 16-27 rifiuti «scrivi prima un controllo»).
_ERRORE_DI_BUILD = re.compile(
    r"\[build failed\]|\[setup failed\]|\bcannot import name\b|\bImportError\b|ModuleNotFoundError|"
    r"\b(?:SyntaxError|IndentationError|TabError)\b|does not provide an export named|Cannot find module|"
    r"\berror\[E\d+\]|\bcould not compile\b|\bcannot find symbol\b|"
    r"\.java:\d+: error:|\.java:\[\d+,\d+\].*(?:does not exist|cannot find symbol)|"
    r"\.\w+:\d+:(?:\d+:)? (?:fatal )?error:|\bundefined reference\b|\bcompileJava FAILED\b|"
    # 20/11, pod rust: il test atteso e' un errore di compilazione che non arriva; la prova e' la build.
    r"\bto fail to compile\b.*\bsucceeded\b",
)


def errore_di_build(testo: str) -> bool:
    """True se l'uscita d'errore e' di compilazione/import e non di un test che gira e fallisce."""
    return bool(_ERRORE_DI_BUILD.search(testo or ""))


#: l'errore di build sta alle righe del TEST che chiamano
#: la soluzione (firma dello stub troppo stretta). Compilare la sola soluzione e' verde anche sul codice
#: invariato: la riproduzione e' un controllo con quelle chiamate, che non compila finche' la firma non va.
BUILD_NEL_TEST = "build"
_POSIZIONE_DI_ERRORE = re.compile(r"(?m)(?:^|-->\s*)(\S+?\.\w+):\d+(?::\d+)?:?")
_FILE_INTERPRETE = re.compile(r'^\s*(?:E\s+)?File "([^"\n]+)", line \d+')
_ERRORE_DI_SINTASSI = re.compile(r"^\s*(?:E\s+)?(?:SyntaxError|IndentationError|TabError):")


def _posizioni_build_rotta(testo: str) -> list[str]:
    """The interpreter blames the last File before the error, not importers in the stack."""
    posizioni: list[str] = []
    ultimo_file: str | None = None
    for riga in testo.splitlines():
        posizione = _FILE_INTERPRETE.match(riga)
        if posizione:
            ultimo_file = posizione[1]
        elif _ERRORE_DI_SINTASSI.match(riga) and ultimo_file:
            posizioni.append(ultimo_file)
            ultimo_file = None
    return [p.replace("\\", "/") for p in (posizioni or _POSIZIONE_DI_ERRORE.findall(testo))]


#: Solo i compilatori: un import mancante (python, js) resta esente come il 17/11.
_ERRORE_DI_COMPILATORE = re.compile(
    r"\berror\[E\d+\]|\bcould not compile\b|\bcannot find symbol\b|\.\w+:\d+:\d+: (?:fatal )?error:|"
    r"\bundefined reference\b|\bcompile\w*Java FAILED\b|\.java:\d+: error:|\[build failed\]",
)
NON_ESEGUITO_BUILD = (
    "no check failed to build on the unchanged code: the real error is a build error at the lines of "
    "the test that call your code. Before changing the solution, write a check that copies those "
    "calling lines from the error output in the request, build or run it, and see it fail with the "
    "same error"
)
NON_RIPRODUCE_BUILD = (
    "your check builds on the unchanged code, so it does not reproduce the real failure: copy into it "
    "the calling lines shown at the error positions in the request, so that it fails to build with "
    "the same error"
)


def build_nel_test(testo: str) -> bool:
    """True se l'errore e' del compilatore e una posizione citata e' in un file (o cartella) di prova."""
    return bool(_ERRORE_DI_COMPILATORE.search(testo or "")) and any(
        _NOME_DI_PROVA.search(parte)
        for f in _POSIZIONE_DI_ERRORE.findall(testo or "")
        for parte in Path(f.replace("\\", "/")).parts[-2:]
    )


#: 19/11: la verifica che boccia e' lo scaffolding di Dedalo, non la soluzione («found packages
#: beer (beer_song.go) and main (check.go)»: il suo `check.go` nella stessa cartella del codice). Il nome
#: `check`/`check_test` e' quello che le istruzioni di Dedalo danno alla sua prova.
_PROVA_DI_DEDALO = re.compile(r"(?i)^check(?:_test)?$")
_CONFLITTO_DI_PACCHETTI = re.compile(
    r"\bfound packages\s+\S+\s+\(([^)\s]+)\)\s+and\s+\S+\s+\(([^)\s]+)\)|\bconflicting package declarations\b"
)
COLPA_DELLA_PROVA = (
    "the failure is in YOUR check file ({file}), not in the solution: it does not build next to the code. "
    "Do not touch the solution for this. Move the check where it cannot clash with the code (a directory "
    "or package of its own), then verify again"
)


COLPA_DELLA_PROVA_GO = (
    " In Go: put the check in `check_test.go`, in the same package as the solution (func TestCheck), and run "
    "`go test -run Check`; a `package main` file next to the code cannot work"
)


def nota_conflitto_di_prova(testo: str, comando: str) -> str:
    """Subito dopo un comando che fallisce per un conflitto di pacchetti causato dalla prova di Dedalo.

    19/11: il `check.go` di Dedalo (`package main`) accanto alla soluzione faceva rispondere
    `found packages main (check.go) and <pkg> (<pkg>.go)`; Dedalo, a dibattersi col suo check,
    riscriveva la soluzione giusta con un tipo sbagliato. Si dice subito che la colpa e' della prova.
    Solo il conflitto fra pacchetti: un `undefined` in un file di prova puo' essere un difetto vero della soluzione.
    """
    if not _CONFLITTO_DI_PACCHETTI.search(testo or ""):
        return ""
    prove = colpa_della_prova(testo)
    if not prove:
        return ""
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("esecuzioni.nota_conflitto_di_prova", prove)
    nota = "\n\n" + COLPA_DELLA_PROVA.format(file=", ".join(prove))
    if (comando or "").split()[:1] == ["go"]:
        nota += COLPA_DELLA_PROVA_GO
    return nota


def e_prova_di_dedalo(percorso: str) -> bool:
    """La prova (o il suo eseguibile) che Dedalo si scrive da sé: non è lavoro sulla soluzione."""
    return bool(_PROVA_DI_DEDALO.match(Path(percorso.replace("\\", "/")).stem))


def colpa_della_prova(testo: str) -> list[str]:
    """I file di prova di Dedalo a cui l'errore e' attribuibile; vuoto se tocca anche la soluzione.

    Vale quando tutte le posizioni d'errore citate stanno in file di prova, o quando l'errore e' un
    conflitto fra pacchetti (la soluzione non puo' spostarsi: e' la prova a doversi togliere).
    """
    testo = testo or ""
    luoghi = [Path(f.replace("\\", "/")).name for f in _POSIZIONE_DI_ERRORE.findall(testo)]
    conflitto = _CONFLITTO_DI_PACCHETTI.search(testo)
    citati = luoghi + [g for g in (conflitto.groups() if conflitto else ()) if g]
    prove = sorted({f for f in citati if e_prova_di_dedalo(f)})
    if not prove:
        return []
    if conflitto or all(e_prova_di_dedalo(f) for f in luoghi):
        return prove
    return []


def prova_in_colpa(turno: Turno | None, progetto: str) -> list[str]:
    """I file di prova di Dedalo che fanno fallire la verifica del progetto, se e' l'unica causa."""
    eventi = _eventi_del_turno(turno)
    pertinenti = [e for e in eventi if e.get("verifica") and
                  (Path(e["gabbia"]) / e["cwd"]).resolve() == Path(progetto).resolve()]
    falliti = [e for e in pertinenti if e["exit_code"] != 0]
    if not falliti or falliti[-1] is not pertinenti[-1]:
        return []
    return colpa_della_prova(falliti[-1].get("output") or "")


#: Il codice d'errore del compilatore (rustc `error[E0373]`, tsc `error TS2345`, csc `error CS0103`).
_CODICE_DI_ERRORE = re.compile(r"\berror\s?\[?([A-Z]{1,2}\d{3,5})\b")


def codici_di_errore(testo: str) -> list[str]:
    """I codici d'errore del compilatore citati nell'uscita, in ordine e senza doppioni."""
    return list(dict.fromkeys(_CODICE_DI_ERRORE.findall(testo or "")))


#: Il messaggio di un compilatore senza codici (g++, javac, go), senza file e riga; note e avvisi esclusi.
_MESSAGGIO_DI_ERRORE = re.compile(
    r"(?m)^\s*\S+?\.\w+:\d+(?::\d+)?:(?!\s*(?:\d+:|note:|warning:))\s*(?:(?:fatal )?error:\s*)?(\S.*?)\s*$"
    r"|(\bundefined reference to\s+\S.*?)\s*$"
)


def messaggi_di_errore(testo: str) -> list[str]:
    """I messaggi del compilatore citati nell'uscita, in ordine, senza posizione e senza doppioni."""
    pari = re.sub(r"[\u2018\u2019`]", "'", testo or "")
    return list(dict.fromkeys(a or b for a, b in _MESSAGGIO_DI_ERRORE.findall(pari)))


def stesso_errore_di_build(testo: str, codici: list[str], messaggi: list[str]) -> bool:
    """La build rossa porta lo stesso errore della richiesta: lo stesso codice o, senza codici, lo stesso messaggio."""
    if codici:
        return any(c in codici_di_errore(testo) for c in codici)
    return bool(set(messaggi) & set(messaggi_di_errore(testo)))


#: Un valore fra virgolette su una riga «Expected» dell'uscita vera (jest `Expected message: "..."`).
_VALORE_ATTESO = re.compile(r"^.*\bExpected\b.*$", re.M)
_TRA_VIRGOLETTE = re.compile(r'"([^"\n]{4,})"')


#: 20/11 (pod): pytest/unittest scrivono «AssertionError: 'ricevuto' != 'atteso'» (o
#: `assert x == 'atteso'`): l'atteso e' a destra del confronto, senza riga «Expected».
_ATTESO_A_DESTRA = re.compile(r"^(?:E\s+)?(?:AssertionError: |assert ).*?[!=]=\s*(['\"])([^'\"\n]{4,})\1\s*$", re.M)


def valori_attesi(testo: str) -> list[str]:
    """I valori attesi citati fra virgolette nell'uscita d'errore vera (riga «Expected» o confronto)."""
    return list(dict.fromkeys([v for riga in _VALORE_ATTESO.findall(testo or "")
                               for v in _TRA_VIRGOLETTE.findall(riga)]
                              + [m.group(2) for m in _ATTESO_A_DESTRA.finditer(testo or "")]))


def framework_di_errore(testo: str) -> str:
    """Il framework di test da cui viene l'uscita d'errore, o «» se non e' uno dei noti."""
    return next((nome for nome, forma in _FRAMEWORK_ERRORE if forma.search(testo or "")), "")


def framework_di_comando(argv: list[str]) -> str:
    """Il framework che un comando fa girare, o «» (uno script a mano non e' un framework)."""
    parole = list(argv)
    # Come dati_test: il comando Docker di Dedalo monta il progetto in /w e poi passa image + argv.
    if parole and Path(parole[0]).stem == "docker" and "-w" in parole:
        parole = parole[parole.index("-w") + 3:]
    parole = [Path(a).name if "/" in a else a for a in parole]
    if "jest" in parole or parole[:2] == ["npm", "test"] or parole[:3] == ["npm", "run", "test"]:
        return "jest"
    if "pytest" in parole or "py.test" in parole:
        return "pytest"
    if parole[:2] == ["go", "test"]:
        return "go"
    if parole[:2] == ["cargo", "test"]:
        return "cargo"
    return ""


def rosso_riproduttivo(prima: list[dict[str, Any]], framework: str = "", codici: list[str] = ()) -> str:
    """«» se fra le esecuzioni sul codice di prima ce n'e' una rossa che vale; altrimenti perche' no.

    Con un framework noto vale solo un rosso dato dallo stesso framework; se quel runner e' stato
    provato e non ha provato niente (non installato, nessun test trovato) vale qualunque rosso.
    """
    # 20/11 (pod): Dedalo lancia pytest col Python di Kairos (`sys.executable -m pytest`);
    # senza pytest installato il controllo pytest e' impossibile e il giro verificato a mano si annullava.
    if framework == "pytest" and importlib.util.find_spec("pytest") is None:
        framework = ""
    if framework == BUILD_NEL_TEST:
        # Un controllo che non compila sul codice invariato e' la riproduzione (ceiling: senza codici
        # d'errore nell'uscita vera, anche un suo errore di battitura). 18/11: il vero era
        # E0373, il controllo rifaceva il tipo da se' e cadeva su un suo E0310: coi codici, solo lo stesso.
        if any(e.get("exit_code") not in (0, None) and "command not found" not in (e.get("output") or "")
               and (not codici or any(c in (e.get("output") or "") for c in codici))
               for e in prima):
            return ""
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("esecuzioni.controllo_rifiutato_build")
        return NON_RIPRODUCE_BUILD if prima else NON_ESEGUITO_BUILD
    rossi = [e for e in prima if _rosso(e)]
    if not rossi:
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("esecuzioni.controllo_rifiutato_non_rosso")
        return NON_RIPRODUCE if prima else NON_ESEGUITO
    if not framework or any(framework_di_comando(e.get("comando") or []) == framework for e in rossi):
        return ""
    # 19/11: il controllo a mano stampava l'atteso vero del banco
    # («Wrong turn order: X went twice») e veniva rifiutato perche' non era jest. Mostrare il valore
    # atteso dell'errore vero e' la riproduzione, qualunque sia lo strumento.
    if codici and any(c in (e.get("output") or "") for e in rossi for c in codici):
        return ""
    if any(framework_di_comando(e.get("comando") or []) == framework for e in prima):
        return ""
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("esecuzioni.controllo_rifiutato_altro_strumento", framework)
    return NON_STESSO_STRUMENTO.format(fw=framework)


def prima_della_soluzione(eventi: list[dict[str, Any]], giro: int = 0, cartella: Path | None = None) -> list[dict[str, Any]]:
    """Le esecuzioni fatte sul codice di prima: nessuna scrittura di soluzione le precede (nel giro)."""
    return [e for e in eventi if (e.get("verifica") == "esecuzione"
                                  or e.get("verifica") == "compilazione" and e.get("framework") == BUILD_NEL_TEST)
            and not e.get("soluzione_scritta")
            and e.get("giro", 0) == giro
            and (cartella is None or (Path(e["gabbia"]) / e["cwd"]).resolve() == cartella.resolve())]


def controllo_non_riproduce(eventi: list[dict[str, Any]], prova: dict[str, Any]) -> str:
    """Perche' la prova non vale come giudice, o «» se il controllo e' rosso sul codice di prima.

    Solo se la richiesta portava l'uscita d'errore vera (`riproduci`). Ceiling: un rosso per errore
    di sintassi del controllo conta come rosso; il contenuto del controllo non e' confrontato.
    """
    if not prova.get("riproduci"):
        return ""
    prima = prima_della_soluzione(eventi, prova.get("giro", 0), Path(prova["gabbia"]) / prova["cwd"])
    framework = prova.get("framework", "")
    # 20/11 (pod): «jest: not found» nella gabbia, visto solo dopo la
    # soluzione; il rifiuto chiedeva un runner che non c'e' e il giro verificato a mano si annullava.
    if framework and any(framework_di_comando(e.get("comando") or []) == framework
                         and _RUNNER_ASSENTE.search(e.get("output") or "") for e in eventi):
        framework = ""
    return rosso_riproduttivo(prima, framework, prova.get("codici", ()))


_RUNNER_ASSENTE = re.compile(
    r"No module named|\bnot found\b|Cannot find module|is not recognized as an internal or external command"
)


def controllo_non_valido(testo: str) -> bool:
    return any(t in testo for t in (NON_RIPRODUCE, NON_ESEGUITO, NON_RIPRODUCE_BUILD, NON_ESEGUITO_BUILD)) or "not with the test framework that produced the real error" in testo


#: 17/11, regola 3: dopo tre rifiuti insistere sulla stessa strada non serve (calcolo numerico: 27).
OSSERVA = (
    "Three of your commands or writes were refused or rejected: stop insisting on this path. Observe "
    "before you correct: run the failing case from the error output on the saved code, print the "
    "real values it produces next to the expected ones, reduce it to the smallest case that still "
    "fails, and fix from what you see."
)
#: Regola 4: se l'errore dice che un'API non e' quella pensata, la strada e' guardare, mai indovinare.
CONOSCENZA = (
    "This error is about what a library or the runtime really provides: do not guess it. Print what "
    "the object or call really gives (its type, keys, attributes, return value), or read the "
    "documentation or source installed in the sandbox (node_modules, site-packages, vendor, the "
    "standard library), then write the code from what you saw."
)
#: Regola 5: certi errori nominano UN solo nome mancante per volta, ma chi li ha sollevati ne usa piu' d'uno.
NOMI_UNO_PER_VOLTA = (
    "The reported error names only ONE missing name, but the code that raised it uses several: once "
    "this one is defined the next missing one is reported, and attempts are limited. Do not stop at "
    "the reported name. From the instructions and the provided files, list every public name of the "
    "same kind that the callers can reach for (constants, classes, functions, exceptions) and define "
    "them all in this same edit."
)
_NOME_MANCANTE = re.compile(
    r"cannot import name|does not provide an export named|NameError: name '[^']+' is not defined|"
    r"ReferenceError: \S+ is not defined",
)
_RIFIUTO = re.compile(r"(?m)^(?:Not running|REFUSED|Command not on whitelist)")
_API_SBAGLIATA = re.compile(
    r"is not a function|is not a constructor|has no attribute|has no method|"
    r"no method named|undefined method|no field or method|is not iterable|Cannot read propert",
    re.IGNORECASE,
)


def e_rifiuto(testo: str) -> bool:
    return bool(_RIFIUTO.search(testo)) or controllo_non_valido(testo)


def nota_osservazione(testo: str, stato: dict[str, Any]) -> str:
    """Le dritte generali scattate dal segnale: ogni terzo rifiuto, e un errore sull'API."""
    note = []
    if e_rifiuto(testo):
        stato["dedalo_rifiuti_n"] = stato.get("dedalo_rifiuti_n", 0) + 1
        if stato["dedalo_rifiuti_n"] % 3 == 0:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("esecuzioni.dritta_osserva")
            note.append(OSSERVA)
    if _API_SBAGLIATA.search(testo) and not stato.get("dedalo_conoscenza_detta"):
        stato["dedalo_conoscenza_detta"] = True
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("esecuzioni.dritta_conoscenza")
        note.append(CONOSCENZA)
    return "".join("\n\n" + n for n in note)


#: 19/11: l'errore vero dice che una firma e' sbagliata
#: (`MeteredFile.__init__() missing 1 required positional argument`); l'avviso
#: «SIGNATURE CHANGED ... put them back» su quella definizione chiedeva di rimettere l'errore.
_ARITA_SBAGLIATA = re.compile(
    r"\b([\w.]+)\(\) (?:missing \d+ required|takes \d+|got an unexpected keyword)"
    r"|(?:not enough|too many) arguments in call to ([\w.]+)"
)


def nomi_con_firma_sbagliata(richiesta: str) -> set[str]:
    """Nomi (classe e metodo separati) che l'errore vero accusa di arita' sbagliata."""
    return {
        parte
        for m in _ARITA_SBAGLIATA.finditer(richiesta or "")
        for gruppo in m.groups() if gruppo
        for parte in gruppo.split(".") if parte
    }


def nota_nomi_mancanti(richiesta: str, stato: dict[str, Any]) -> str:
    """La dritta della regola 5, una volta per chiamata di Dedalo, se l'errore vero nomina un nome mancante."""
    if stato.get("dedalo_nomi_detto") or not _NOME_MANCANTE.search(richiesta or ""):
        return ""
    stato["dedalo_nomi_detto"] = True
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("esecuzioni.dritta_nomi_uno_per_volta")
    return "\n\n" + NOMI_UNO_PER_VOLTA


#: Regola 7 (18/11): l'uscita d'errore riporta un valore col carattere di sostituzione
#: (`invalid rank: 4�`): una stringa e' stata tagliata a meta' di un carattere multibyte.
CARATTERE_TAGLIATO = (
    "The error output contains the replacement character \ufffd: a text value was cut or decoded in "
    "the middle of a multi-byte character (slicing or indexing a string by bytes, or reading it with the "
    "wrong encoding). Check every place your code splits, slices, indexes or measures text, and work "
    "on characters (code points), not on bytes."
)


def nota_carattere_tagliato(richiesta: str, stato: dict[str, Any]) -> str:
    """La dritta della regola 7, una volta per chiamata di Dedalo, se l'errore vero porta il carattere di sostituzione."""
    if stato.get("dedalo_carattere_detto") or "\ufffd" not in (richiesta or ""):
        return ""
    stato["dedalo_carattere_detto"] = True
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("esecuzioni.dritta_carattere_tagliato")
    return "\n\n" + CARATTERE_TAGLIATO


def nota_controllo(nuovi: list[dict[str, Any]]) -> str:
    """Cio' che si dice a Dedalo subito, se il suo controllo e' passato sul codice invariato."""
    if any(e.get("riproduci") and e.get("origine") == "modello" and e.get("verifica") == "esecuzione"
           and not e.get("soluzione_scritta") and _verde(e) for e in nuovi):
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("esecuzioni.dritta_controllo_su_codice_invariato")
        return "\n\n" + NON_RIPRODUCE
    return ""


def registra(turno: Turno, evento: dict[str, Any]) -> None:
    """Salva nello SQLite del turno, nella sua scatola nera se abilitata e nel registro leggibile."""
    evento = {"quando": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), **evento}
    traccia_gusci.registra_esecuzione(evento)
    with db.connect() as conn:
        conn.execute("INSERT INTO dedalo_esecuzioni(corsa,scope,turno,evento) VALUES (?,?,?,?)",
                     (*map(str, turno), json.dumps(evento, ensure_ascii=False)))
    if evento.get("origine") == "modello":
        try:
            path = registro_azioni(turno)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(riga_azione(evento) + "\n")
        except OSError:
            logger.warning("Readable action log not written", exc_info=True)


def registro_azioni(turno: Turno) -> Path:
    """The readable per-run action log of a turn: one line per command or edit of the model.

    Read it with ``cat <TRACCE_ROOT>/<scope>/<run>-<turn>.azioni.log``; Gnothi reads the same lines with
    ``azioni_dedalo`` (rebuilt from ``dedalo_esecuzioni``, so they exist even without the file).
    """
    corsa, scope, numero = turno
    return traccia_gusci.cartella_scope(scope) / f"{corsa}-{numero}.azioni.log"


def riga_azione(evento: dict[str, Any]) -> str:
    """One line: time, tool, command or edit target, exit, short result (tests, files changed, last output)."""
    quando = str(evento.get("quando") or "")[11:19] or "--:--:--"
    strumento = evento.get("strumento") or "run_command"
    testo = evento.get("azione") or " ".join(map(str, evento.get("comando") or []))
    testo = " ".join(str(testo).split())
    if len(testo) > 160:
        testo = testo[:60] + " ... " + testo[-95:]  # the end says what ran: the start is often a long cd
    uscita = "timeout" if evento.get("errore") == "TimeoutExpired" else f"exit={evento.get('exit_code')}"
    pezzi = [quando, strumento, testo, uscita, f"{(evento.get('durata_ms') or 0) / 1000:.1f}s"]
    if evento.get("test"):
        conto = (f"{evento.get('passati')} passed {evento.get('falliti')} failed {evento.get('errori')} errors"
                 if evento.get("passati") is not None else "no test count")
        nomi = evento.get("nomi_falliti") or []
        pezzi.append("tests: " + conto + (" [" + ", ".join(nomi[:3]) + ("..." if len(nomi) > 3 else "") + "]"
                                          if nomi else ""))
    if evento.get("testa"):
        pezzi.append("checkpoint " + str(evento["testa"])[:12])
    cambiati = evento.get("file_cambiati") or []
    if cambiati:
        pezzi.append("files: " + ", ".join(
            f"{c['file']} +{c['aggiunte'] if c['aggiunte'] is not None else '?'}"
            f" -{c['tolte'] if c['tolte'] is not None else '?'}" for c in cambiati[:5])
            + (f" (+{len(cambiati) - 5} more)" if len(cambiati) > 5 else ""))
    ultima = next((r.strip() for r in reversed(str(evento.get("output") or "").splitlines()) if r.strip()), "")
    if ultima:
        pezzi.append("> " + (ultima[:117] + "..." if len(ultima) > 120 else ultima))
    return " | ".join(pezzi)


def albero_di_lavoro(cartella: Path) -> str | None:
    """Git tree of the working copy as it is now (tracked + untracked, ignored excluded), or None.

    A private copy of the index: the real index, HEAD and the checkpoints stay untouched.
    """
    git = ["git", "-c", "safe.directory=*"]
    try:
        indice = subprocess.run(git + ["rev-parse", "--git-path", "index"], cwd=cartella, capture_output=True,
                                text=True, check=True, timeout=20).stdout.strip()
        with tempfile.TemporaryDirectory(prefix="kairos-albero-") as tmp:
            copia = Path(tmp) / "index"
            sorgente = cartella / indice
            if sorgente.is_file():
                # copy2 keeps the index mtime: git compares it (in seconds) with the files to know which
                # ones it must re-read; a fresher copy hides a same-size edit made in the same second.
                shutil.copy2(sorgente, copia)
            env = {**os.environ, "GIT_INDEX_FILE": str(copia)}
            # Caches, dependencies and build output are not the project (same exclusions as the delivery).
            fuori = [f":(exclude,glob)**/{nome}{coda}" for nome in sorted(_ESCLUSI) for coda in ("", "/**")]
            fuori.append(":(exclude,glob)**/*.py[co]")
            subprocess.run(git + ["add", "-A", "--", ".", *fuori], cwd=cartella, env=env, capture_output=True,
                           check=True, timeout=60)
            return subprocess.run(git + ["write-tree"], cwd=cartella, env=env, capture_output=True, text=True,
                                  check=True, timeout=20).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def file_cambiati(cartella: Path, prima: str | None, dopo: str | None) -> list[dict[str, Any]] | None:
    """Files that differ between two working-copy trees, with lines added/removed (None = binary)."""
    if not prima or not dopo:
        return None
    if prima == dopo:
        return []
    try:
        out = subprocess.run(["git", "-c", "safe.directory=*", "-c", "core.quotepath=off", "diff", "--numstat",
                              "--no-renames", prima, dopo], cwd=cartella, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", check=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    cambiati = []
    for riga in out.splitlines():
        aggiunte, tolte, nome = riga.split("\t", 2)
        cambiati.append({"file": nome, "aggiunte": int(aggiunte) if aggiunte.isdigit() else None,
                         "tolte": int(tolte) if tolte.isdigit() else None})
    return cambiati


def elenca_turno(scope: str, turno: int | str) -> list[dict[str, Any]]:
    """Esecuzioni Dedalo del solo scope+turno, in ordine. Nessun altro scope."""
    if not scope:
        return []
    with db.connect() as conn:
        righe = conn.execute(
            "SELECT evento FROM dedalo_esecuzioni WHERE scope=? AND turno=? ORDER BY id",
            (str(scope), str(turno)),
        ).fetchall()
    fuori = []
    for (grezzo,) in righe:
        try:
            fuori.append(json.loads(grezzo))
        except ValueError:
            continue
    return fuori


def ultimo_test_sulla_consegna(turno: Turno) -> tuple[bool, bool, bool]:
    """Legge l'ultimo test per (corsa, scope, id_turno), senza decidere FATTO.

    Restituisce (eseguito, verde, impronta_coincide). L'impronta coincide solo
    se l'albero prima e dopo il comando è ancora quello presente su disco.
    Il chiamante deve passare l'identità del proprio scope, non il solo id.
    """
    with db.connect() as conn:
        righe = conn.execute(
            "SELECT evento FROM dedalo_esecuzioni WHERE corsa=? AND scope=? AND turno=? ORDER BY id DESC",
            tuple(map(str, turno)),
        )
        eventi = [e for r in righe if (e := json.loads(r[0]))["test"] and not e.get("project_test_phase")]
        evento = next((e for e in eventi if not _a_vuoto(e)), eventi[0] if eventi else None)
    if evento is None:
        return False, False, False
    eseguito = evento["exit_code"] is not None
    verde = eseguito and _verde(evento)
    if evento["passati"] == 0:
        verde = False
    cartella = Path(evento["gabbia"]) / evento["cwd"]
    coincide = bool(evento["impronta"]) and evento["impronta"] == evento["impronta_dopo"] == impronta_albero(cartella)
    return eseguito, verde, coincide


def _eventi_del_turno(turno: Turno | None) -> list[dict[str, Any]]:
    if turno is None:
        from kairos.core import guardia_uscita

        return [e for e in guardia_uscita.stato_estensioni().get("dedalo_esecuzioni", [])
                if not e.get("project_test_phase")]
    with db.connect() as conn:
        return [e for r in conn.execute(
            "SELECT evento FROM dedalo_esecuzioni WHERE corsa=? AND scope=? AND turno=? ORDER BY id",
            tuple(map(str, turno)),
        ) if not (e := json.loads(r[0])).get("project_test_phase")]


def impronta_script(comando: list[str], cartella: Path) -> dict[str, str]:
    """Digest of the project files a command names: the same check is the same command on the same bytes."""
    radice = cartella.resolve()
    impronte: dict[str, str] = {}
    for argomento in comando[1:]:
        relativo = argomento.split("::", 1)[0]
        if not relativo or relativo.startswith("-"):
            continue
        try:
            percorso = (radice / relativo).resolve()
            if radice in percorso.parents and percorso.is_file():
                impronte[percorso.relative_to(radice).as_posix()] = hashlib.sha256(percorso.read_bytes()).hexdigest()
        except (OSError, ValueError):
            continue
    return impronte


def _regressione_provata(dopo: list[dict[str, Any]], candidato: dict[str, Any]) -> bool:
    """The check that passed on ``candidato`` ran again, unchanged, on other bytes and failed."""
    return any(e.get("comando") == candidato.get("comando") and e.get("script") == candidato.get("script")
               and e.get("cwd") == candidato.get("cwd") and e.get("gabbia") == candidato.get("gabbia")
               and e.get("impronta") != candidato.get("impronta")
               and e.get("exit_code") is not None and not e.get("errore") and _rosso(e)
               for e in dopo if not e.get("project_test_phase"))


def misura_verificata(evento: dict[str, Any]) -> int | None:
    """Controlli riusciti su byte stabili; una compilazione vale zero, non FATTO.

    Un riepilogo con test passati prova che il programma e' partito anche se
    altri test falliscono. Errori di raccolta/build e processi interrotti non valgono.
    """
    if (not evento.get("impronta") or evento["impronta"] != evento.get("impronta_dopo")
            or evento.get("errore") or evento.get("exit_code") is None):
        return None
    if evento.get("verifica") == "compilazione":
        return 0 if evento["exit_code"] == 0 else None
    if evento.get("verifica") != "esecuzione" or evento.get("errori") or _a_vuoto(evento):
        return None
    if evento.get("passati") is not None:
        return evento["passati"] if evento["passati"] > 0 else None
    return 1 if evento.get("origine") == "modello" and _verde(evento) else None


def _unresolved_checks(
    events: list[dict[str, Any]], project: str, fingerprint: str | None,
) -> list[dict[str, Any]]:
    """Failures on current source bytes need a completed rerun of the same check."""
    latest: dict[tuple[str, ...], dict[str, Any]] = {}
    for event in events:
        if event.get("project_test_phase"):
            continue
        if (fingerprint and event.get("verifica") == "esecuzione"
                and (Path(event["gabbia"]) / event["cwd"]).resolve() == Path(project).resolve()
                and event.get("impronta") == event.get("impronta_dopo") == fingerprint
                and event.get("exit_code") is not None and not event.get("errore")
                and not _a_vuoto(event)):
            latest[tuple(event.get("comando", []))] = event
    return [event for event in latest.values() if _rosso(event)]


def _verify_version(
    eventi: list[dict[str, Any]], progetto: str, prova: dict[str, Any] | None,
    corrente: str | None, sources: dict[str, str] | None,
) -> tuple[bool, list[str]]:
    """Same VERIFIED criterion for the current disk and for historical snapshots."""
    repository = [e for e in eventi if e.get("tipo") == "dedalo_project_tests"
                  and (Path(e["gabbia"]) / e["cwd"]).resolve() == Path(progetto).resolve()
                  and e.get("impronta") == corrente]
    repository = repository[-1] if repository else None
    eventi = [e for e in eventi if not e.get("project_test_phase")]
    compilazioni = [e for e in eventi if e.get("verifica") == "compilazione"
                    and (Path(e["gabbia"]) / e["cwd"]).resolve() == Path(progetto).resolve()]
    engine_proof = repository.get("current_event") if repository else None
    active_proof = prova or engine_proof
    non_riproduce = controllo_non_riproduce(eventi, active_proof) if active_proof else ""
    valido = bool(prova and not non_riproduce and prova["exit_code"] == 0 and corrente
                  and corrente == prova["impronta"] == prova["impronta_dopo"]
                  and prova.get("passati") != 0
                  and not (prova.get("falliti") or prova.get("errori"))
                  and not differenza_stampata(prova.get("output") or ""))
    from kairos.extensions.daimones.core.dedalo import dedalo_project_tests

    from kairos.core import guardia_uscita
    required = any(r.get("files") and k[0] == str(Path(progetto).resolve())
                   for k, r in guardia_uscita.stato_estensioni().get("dedalo_project_tests", {}).items())
    if required and repository is None:
        valido = False
    if repository:
        valido = (valido or bool(corrente and not non_riproduce
                                and not (engine_proof and controllo_non_riproduce(eventi, engine_proof))
                                and repository.get("impronta_dopo") == corrente
                                and repository["status"] in {"passed", "pre-existing failures"}))
        valido = valido and not repository["blocking"]
    if any(not dedalo_project_tests.preexisting_failure(e, repository)
           for e in _unresolved_checks(eventi, progetto, corrente)):
        valido = False
    if compilazioni and compilazioni[-1]["exit_code"] != 0:
        valido = False
    missing = []
    toolchain_events = eventi + ([repository["current_event"]] if repository and repository.get("current_event") else [])
    for language, fingerprint in (sources or {}).items():
        runs = [e for e in toolchain_events
                if (Path(e["gabbia"]) / e["cwd"]).resolve() == Path(progetto).resolve()
                and command_toolchain(e.get("comando", [])) == language]
        latest = runs[-1] if runs else {}
        if ((latest.get("exit_code") != 0 and not dedalo_project_tests.preexisting_failure(latest, repository))
                or latest.get("errore")
                or (latest.get("compiled_before") or {}).get(language) != fingerprint
                or (latest.get("compiled_after") or {}).get(language) != fingerprint
                or (latest.get("falliti") and not dedalo_project_tests.preexisting_failure(latest, repository))
                or latest.get("errori")
                or differenza_stampata(latest.get("output") or "")):
            missing.append(language)
    return bool(valido and sources is not None and not missing), missing


def migliore_versione(turno: Turno | None, progetto: str) -> dict[str, Any] | None:
    """Only a VERIFIED version may override the newest bytes."""
    from kairos.extensions.daimones.core.dedalo import dedalo_project_tests
    from kairos.core import guardia_uscita

    dedalo_project_tests.ensure_project_tests(turno, Path(progetto), _eventi_del_turno(turno))
    eventi = _eventi_del_turno(turno)
    rejected = guardia_uscita.stato_estensioni().get("rejected_delivery_versions", set())
    # Compiling one file does not validate a tree that a build has
    # already shown broken: delivery must not reintroduce it after recovery.
    rotte = {e["impronta"] for e in eventi
             if (Path(e["gabbia"]) / e["cwd"]).resolve() == Path(progetto).resolve()
             and e.get("exit_code") not in (0, None) and not e.get("errore")
             and e.get("impronta") and e["impronta"] == e.get("impronta_dopo")
             and errore_di_build(e.get("output", ""))}
    corrente = impronta_albero(Path(progetto))
    # A checkpoint with no source change is the starting code: over saved source edits it is not a better
    # delivery unless the very check that passed on it failed on the edits. A probe rewritten in between
    # (e.g. a print-only script later given an assertion) measured something else.
    testa_turno = guardia_uscita.stato_estensioni().get("dedalo_testa_turno", {}).get(Path(progetto).name)
    sorgenti_correnti = _sorgenti_cambiati(Path(progetto), testa_turno) if testa_turno else None
    migliore, massimo = None, (False, -1)
    for indice, evento in enumerate(eventi):
        if ((Path(evento["gabbia"]) / evento["cwd"]).resolve() != Path(progetto).resolve()
                or not evento.get("testa") or evento.get("impronta") in rotte
                or (str(Path(progetto).resolve()), evento.get("impronta")) in rejected):
            continue
        if (sorgenti_correnti and _sorgenti_fra(Path(progetto), testa_turno, evento["testa"]) == []
                and not _regressione_provata(eventi[indice + 1:], evento)):
            guardia_uscita.scatto("esecuzioni.partenza_senza_regressione_provata", evento["testa"])
            continue
        misura = misura_verificata(evento)
        # Repository-test evidence can follow the model probe on identical bytes.
        verificata, _ = _verify_version(
            eventi[:indice + 1] + [e for e in eventi[indice + 1:] if e.get("tipo") == "dedalo_project_tests"],
            progetto, evento, evento.get("impronta"),
            evento.get("compiled_after"),
        ) if evento.get("verifica") == "esecuzione" else (False, [])
        # A partial measure stays readable on the current bytes, but must not
        # override a later fix that was never verified.
        if not verificata and evento.get("impronta") != corrente:
            continue
        priorita = (verificata, misura)
        if (misura is not None and priorita >= massimo
                and (evento["verifica"] == "compilazione" or not controllo_non_riproduce(eventi, evento))):
            migliore, massimo = evento, priorita
    return migliore


def verifica_progetti(turno: Turno | None, progetti: list[str]) -> tuple[bool, str]:
    """Espone processi, esiti e output dei progetti modificati del turno.

    La compilazione non prova il comportamento. Una lettura successiva non
    nasconde l'ultima prova; una modifica ai byte la rende obsoleta.
    """
    from kairos.core import guardia_uscita

    # Engine delivery passes here before composing the final reply.
    # Recovers even without consegna_onesta or black-box registration;
    # Repository tests may execute in the active turn; historical reads stay read-only.
    if guardia_uscita.fermato("dedalo") and turno == traccia_gusci.identita_turno():
        restore_broken_build()

    from kairos.extensions.daimones.core.dedalo import dedalo_project_tests

    project_tests = {p: dedalo_project_tests.ensure_project_tests(turno, Path(p), _eventi_del_turno(turno))
                     for p in progetti}
    archiviati = guardia_uscita.stato_estensioni().get("dedalo_prove_archiviate", {})
    eventi = _eventi_del_turno(turno)
    verificati = bool(progetti)
    righe = []
    for progetto in progetti:
        pertinenti = [e for e in eventi if e.get("verifica") in {"esecuzione", "compilazione"}
                      and not e.get("project_test_phase") and
                      (Path(e["gabbia"]) / e["cwd"]).resolve() == Path(progetto).resolve()]
        compilazioni = [e for e in pertinenti if e["verifica"] == "compilazione"]
        prove = [e for e in pertinenti if e["verifica"] == "esecuzione"]
        # 18/11: `go test -run Check` senza test («no tests to run», exit 0) non e' una prova
        # e non cancella quella buona di prima: conta l'ultima corsa che ha eseguito qualcosa.
        prova = next((e for e in reversed(prove) if not _a_vuoto(e)), prove[-1] if prove else None)
        # A run killed before finishing (timeout, launch failure) has no outcome: it neither
        # confirms nor refutes the bytes, so it does not replace the last completed run.
        interrotta = prova if prova and (prova.get("exit_code") is None or prova.get("errore")) else None
        if interrotta:
            prova = next((e for e in reversed(prove) if not _a_vuoto(e)
                          and e.get("exit_code") is not None and not e.get("errore")), interrotta)
        corrente = impronta_albero(Path(progetto)) if prova or project_tests.get(progetto) else None
        repository = project_tests.get(progetto) or {}
        active_proof = prova or repository.get("current_event")
        non_riproduce = controllo_non_riproduce(eventi, active_proof) if active_proof else ""
        from kairos.extensions.daimones.core.dedalo import righe_nuove

        measured = eventi + ([repository["current_event"]] if repository.get("current_event") else [])
        mai_eseguite = righe_nuove.never_executed(measured, Path(progetto), corrente)
        if mai_eseguite:
            guardia_uscita.scatto("esecuzioni.verifica_righe_nuove_non_eseguite", len(mai_eseguite))
        sources = compiled_sources(Path(progetto))
        valido, missing = _verify_version(eventi, progetto, prova, corrente, sources)
        if sources is None or missing:
            valido = False
            righe.append("toolchain: UNVERIFIED (" + ", ".join(missing or ["source snapshot unavailable"])
                         + "); run the project's own build/test toolchain successfully after the last source edit, "
                         "including test sources. A cross-language probe cannot verify compilation.")
        verificati = verificati and valido and not mai_eseguite
        righe.append(f"project: {progetto}")
        if project_tests.get(progetto):
            righe.append(dedalo_project_tests.signal(project_tests[progetto]))
        # 07/12: checkpoints commit every write, so a diff against HEAD is empty by design;
        # the work saved is judged against the head the project had when the turn started.
        testa = guardia_uscita.stato_estensioni().get("dedalo_testa_turno", {}).get(Path(progetto).name)
        cambiati = _sorgenti_cambiati(Path(progetto), testa) if testa else None
        if cambiati is not None:
            righe.append("source files changed since the turn start (engine checkpoints commit every write, "
                         "so a diff against HEAD can be empty): " + (", ".join(cambiati) or "NONE"))
        prove_archiviate = archiviati.get(str(Path(progetto).resolve()), set())
        if prove_archiviate:
            guardia_uscita.scatto("esecuzioni.avviso_prove_archiviate", progetto)
            righe.append(
                f"Check files removed by the engine from {progetto} before review and delivery "
                "(preserved in .cestino_dedalo/): " + ", ".join(sorted(prove_archiviate))
            )
        # Il registro delle scritture distingue i file ricevuti da quelli creati
        # dal lavoratore, anche nei turni successivi. Un errore in una sua prova
        # non diventa cosi' un contratto attribuito all'utente (R8).
        radice = Path(progetto).resolve()
        registro = radice / ".git" / "kairos_dedalo_creati"
        try:
            creati = sorted({
                nome for nome in registro.read_text(encoding="utf-8").splitlines()
                if nome and (radice / nome).resolve().is_relative_to(radice)
                and (radice / nome).is_file()
            }) if registro.is_file() else []
        except OSError:
            logger.warning("File provenance unavailable", exc_info=True)
            creati = []
        if creati:
            righe.append("files created by Dedalo (absent before its first write):\n"
                         + "\n".join(creati))
        for evento in ([compilazioni[-1]] if compilazioni else []) + ([prova] if prova else []):
            # La verifica resta nel registro e conta nell'esito, ma il segnale
            # della consegna non ripresenta una sonda archiviata come file attivo.
            if any((Path(evento["gabbia"]) / evento["cwd"] / arg).resolve() == radice / nome
                   for arg in evento["comando"][1:] for nome in prove_archiviate):
                guardia_uscita.scatto("esecuzioni.sonda_archiviata_non_ripresentata")
                continue
            righe.append(f"{evento['verifica']}: {limita_argomenti(json.dumps(evento['comando'], ensure_ascii=False))}\n"
                         f"exit_code={evento['exit_code']}\noutput:\n{evento.get('output', '')[-2500:]}")
        if interrotta and interrotta is not prova:
            guardia_uscita.scatto("esecuzioni.verifica_corsa_interrotta_ignorata", progetto)
            righe.append(f"later run interrupted ({interrotta.get('errore') or 'no exit code'}), not an outcome: "
                         + limita_argomenti(json.dumps(interrotta["comando"], ensure_ascii=False)))
        # Keep unresolved failures visible even when the last execution was
        # a successful diagnostic probe or the engine archived its check file.
        for event in _unresolved_checks(eventi, progetto, corrente):
            label = ("pre-existing verification failure: " if dedalo_project_tests.preexisting_failure(event, repository)
                     else "unresolved verification failure: ")
            righe.append(label
                         + limita_argomenti(json.dumps(event["comando"], ensure_ascii=False))
                         + f" exit_code={event['exit_code']}\n" + event.get("output", "")[-2500:])
        if mai_eseguite:
            righe.append(righe_nuove.note(mai_eseguite))
        if not prova and not repository.get("current"):
            guardia_uscita.scatto("esecuzioni.verifica_nessuna_esecuzione", progetto)
            righe.append("behaviour: no execution recorded")
        elif not valido:
            guardia_uscita.scatto("esecuzioni.verifica_non_valida", progetto)
            righe.append("behaviour: failed, empty or stale verification")
            if non_riproduce:
                guardia_uscita.scatto("esecuzioni.verifica_controllo_non_valido", non_riproduce)
                righe.append("check not valid: " + non_riproduce)
            colpevoli = prova_in_colpa(turno, progetto)
            if colpevoli:
                guardia_uscita.scatto("esecuzioni.verifica_colpa_della_prova", colpevoli)
                righe.append("check not valid: " + COLPA_DELLA_PROVA.format(file=", ".join(colpevoli)))
    stato = "VERIFIED" if verificati else "UNVERIFIED"
    return verificati, f"execution verification: {stato}\n" + "\n".join(righe)


def _segnali_verifica(payload: dict[str, Any], _ctx: Any) -> dict[str, Any]:
    """Aggiunge i fatti della verifica senza accoppiare il core all'estensione."""
    for operazione in payload.get("stato", {}).get("operazioni_remote", {}).values():
        if operazione["chi"] == payload.get("chi") and operazione["stato"] == "pending":
            fatto = _fatto_operazione(operazione["ids"])
            if operazione.get("duplicata"):
                fatto += " Duplicate identical submission observed while the first operation was pending."
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("esecuzioni.segnale_operazione_remota_pendente")
            payload.setdefault("righe", []).append(fatto)
            payload.setdefault("firma", []).append(fatto)
    if payload.get("chi") != "dedalo":
        return payload
    progetti = list(dict.fromkeys(
        [r for r in payload.get("risorse_modificate", []) if Path(r).is_dir()]
        + list(payload.get("stato", {}).get("dedalo_prove_archiviate", {}))
    ))
    if progetti:
        _, verifica = verifica_progetti(traccia_gusci.identita_turno(), progetti)
        from kairos.extensions.daimones.core.demiurgo.gate_fatto import esempi_letterali

        esempi = esempi_letterali(payload.get("materiale_utente", ""))
        if esempi:
            # Una corsa generica o una compilazione non provano il confronto.
            # Il resoconto deve contenere i valori noti e un confronto esplicito;
            # non si attribuisce significato a stampe generiche come «OK».
            confrontati = any(
                e.get("verifica") == "esecuzione"
                and (Path(e["gabbia"]) / e["cwd"]).resolve() in {Path(p).resolve() for p in progetti}
                and e.get("impronta") == e.get("impronta_dopo") == impronta_albero(Path(e["gabbia"]) / e["cwd"])
                and _CONFRONTO_STAMPATO.search(e.get("output", ""))
                and all(v in e.get("output", "") for v in esempi)
                for e in _eventi_del_turno(traccia_gusci.identita_turno())
            )
            if not confrontati:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("esecuzioni.segnale_esempi_non_confrontati")
                verifica += "\nexamples comparison: NOT RECORDED; explicit input/output examples are available."
        payload.setdefault("righe", []).append(verifica)
        payload.setdefault("firma", []).append(verifica)
        # 16/11: due cicli che riscrivono lo stesso file e
        # compilano uguale davano la stessa firma, e il motore si fermava per «nessun segnale
        # nuovo» senza rileggere la seconda modifica. Il codice cambiato e' un segnale nuovo.
        payload["firma"].append("codice:" + "|".join(str(impronta_albero(Path(r))) for r in progetti))
    return payload


def registra_hooks() -> None:
    """Registra una sola volta l'arricchimento dei segnali del turno."""
    from kairos.core import registries

    if not any(h.fn is _operazioni_della_run for h in registries._HOOKS.get("daimon_run_facts", ())):
        registries.register_hook("daimon_run_facts", _operazioni_della_run)
    if not any(h.fn is _segnali_verifica for h in registries._HOOKS.get("daimon_signal_facts", ())):
        registries.register_hook("daimon_signal_facts", _segnali_verifica)


_ID_REMOTO = re.compile(
    r"\b(?:job[ _-]*id|request[ _-]*id|RID)[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9][A-Za-z0-9_.:-]*)",
    re.IGNORECASE,
)


def _fatto_operazione(identificativi: list[str]) -> str:
    """Il timeout locale non dimostra che il servizio remoto abbia fallito."""
    return ("Remote operation pending (remote status unknown): " + ", ".join(identificativi)
            + ". Local command timed out after receiving these IDs; query the same remote operation "
            "instead of submitting it again. Identical submission suspended.")


def operazione_pendente(scope: str, progetto: Path, comando: list[str]) -> str:
    """Riconosce il medesimo invio anche in un turno successivo dello stesso scope."""
    with db.connect() as conn:
        conn.execute(_DDL_OPERAZIONI)
        riga = conn.execute(
            "SELECT identificativi FROM dedalo_operazioni_remote WHERE scope=? AND progetto=? AND comando=? AND stato='pending'",
            (scope, str(progetto.resolve()), json.dumps(comando)),
        ).fetchone()
    if riga:
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("esecuzioni.invio_identico_sospeso")
    return _fatto_operazione(json.loads(riga[0])) if riga else ""


def conserva_operazione(scope: str, progetto: Path, comando: list[str], output: str) -> str:
    """Conserva solo ID espliciti acquisiti prima del timeout, mai inventati."""
    identificativi = list(dict.fromkeys(_ID_REMOTO.findall(output)))
    if not identificativi:
        return ""
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("esecuzioni.operazione_remota_conservata", identificativi)
    with db.connect() as conn:
        conn.execute(_DDL_OPERAZIONI)
        conn.execute(
            "INSERT OR REPLACE INTO dedalo_operazioni_remote(scope,progetto,comando,identificativi) VALUES (?,?,?,?)",
            (scope, str(progetto.resolve()), json.dumps(comando), json.dumps(identificativi)),
        )
    return _fatto_operazione(identificativi)


_STATO_REMOTO = re.compile(
    r"(?im)^\s*status\s*[:=]\s*(completed|succeeded|failed|cancelled|canceled)\b"
)


def osserva_operazione(scope: str, progetto: Path, output: str) -> None:
    """Chiude una pendenza solo se l'interrogazione riporta ID e stato terminale."""
    ids = set(_ID_REMOTO.findall(output))
    stato = _STATO_REMOTO.search(output)
    if not ids or not stato:
        return
    with db.connect() as conn:
        conn.execute(_DDL_OPERAZIONI)
        righe = conn.execute(
            "SELECT comando, identificativi FROM dedalo_operazioni_remote WHERE scope=? AND progetto=? AND stato='pending'",
            (scope, str(progetto.resolve())),
        ).fetchall()
        for comando, identificativi in righe:
            if set(json.loads(identificativi)).issubset(ids):
                conn.execute(
                    "UPDATE dedalo_operazioni_remote SET stato=? WHERE scope=? AND progetto=? AND comando=?",
                    (stato[1].lower(), scope, str(progetto.resolve()), comando),
                )


def _operazioni_della_run(payload: dict[str, Any], _ctx: Any) -> dict[str, Any]:
    """Conserva la pendenza anche per strumenti remoti diversi dai comandi Dedalo."""
    operazioni = payload.setdefault("stato", {}).setdefault("operazioni_remote", {})
    for strumento in payload.get("strumenti", []):
        output = str(strumento.get("risultato") or "")
        chiave = json.dumps([payload.get("chi"), strumento.get("nome"), strumento.get("argomenti")],
                            sort_keys=True, ensure_ascii=False, default=str)
        precedente = operazioni.get(chiave)
        if precedente and precedente["stato"] == "pending":
            precedente["duplicata"] = True
        ids = list(dict.fromkeys(_ID_REMOTO.findall(output)))
        if ids and re.search(r"timeout|timed out|tempo scaduto", output, re.I):
            if not precedente or precedente["stato"] != "pending":
                operazioni[chiave] = {"chi": payload.get("chi"), "ids": ids, "stato": "pending"}
        elif ids and (stato := _STATO_REMOTO.search(output)):
            for operazione in operazioni.values():
                if operazione["chi"] == payload.get("chi") and set(operazione["ids"]).issubset(ids):
                    operazione["stato"] = stato[1].lower()
    return payload


registra_hooks()
