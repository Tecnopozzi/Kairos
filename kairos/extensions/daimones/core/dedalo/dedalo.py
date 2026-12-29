"""
Daimon Dedalo — "Dedalo, l'artigiano": coding conversazionale in gabbia

CODICE:
  dedalo_client.py  client-workspace profile: ClientWork, input_view
  dedalo.py  entrata: SPEC, handle(), i tool esposti al modello
  dedalo_new_approach.py  bounded recovery after cycles without successful writes
  dedalo_project_tests.py  bounded related repository tests and baseline evidence

=================================================================
MVP (passo ② del piano M-DEDALO): Kairos lavora su repo/cartelle DENTRO una
gabbia sul VPS (`config.DEDALO_ROOT`). Il codice lo scrive il SUO modello
(CLI già installata, abbonamento gpt-5.4-mini dell'admin — niente Claude).

Cinture di sicurezza:
- GABBIA: ogni path passa da `_safe_path` (mai fuori da DEDALO_ROOT);
- CHECKPOINT git prima di ogni intervento → `annulla_ultimo` = reset;
- COMANDI: solo whitelist (pytest, python, git status/log/diff, ls…);
  il resto va chiesto all'utente;
- il DIFF di ogni intervento torna in chat: l'utente vede, decide, committa.
Lavorare sulla repo di Kairos stessa = SOLO su worktree separato (rifiuto
esplicito sul path del servizio vivo).
"""

from __future__ import annotations

from kairos.core import registries as _components
from kairos.core import placeholders as _placeholders

from kairos.core.model_tools import model_tool

import ast
import hashlib
import json
import logging
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

from agno.exceptions import StopAgentRun

from kairos import config
from kairos.core import client_tools
from kairos.core.argomenti_prompt import limita_argomenti
rifiuto_segnaposto = _components.component('pii_locale', _placeholders).rifiuto_segnaposto
from kairos.extensions.observability import dedalo_esecuzioni, traccia_gusci
from kairos.extensions.daimones.core.dedalo import righe_nuove
from kairos.extensions.hooks import dedalo_terra as _dedalo_terra_hook

from kairos.core.daimon import (
    MOTIVO_RISCRITTURA_IDENTICA,
    build_daimon_agent,
    daimon_skill_path,
    daimon_workspace,
    ferma_corsa,
    run_daimon_agent,
    task_prompt,
)
from kairos.core.registries import register_daimon, register_head_instruction
from kairos.core.schemas import Capability, DaimonSpec, Result, Task, UserContext

logger = logging.getLogger("kairos.daimon.dedalo")

_dedalo_terra_hook.registra_hooks()

DEDALO_ROOT: Path = config.DEDALO_ROOT

_MATCH = (
    r"\b(dedalo|codice|repo(sitory)?|clona|programma|script|bug|refactor)\b",
    r"\b(worker|kairos-hands|autorizza)\b",
)

# prefissi di comando che il dedalo può eseguire DA SOLO nella gabbia
_CMD_WHITELIST = (
    "pytest", "python ", "python3 ", "ls", "cat ", "head ", "tail ", "sed -n ", "wc ",
    "git status", "git log", "git diff", "git branch", "npm test", "node ",
    # i test delle altre lingue: senza, Dedalo scriveva Go e Java alla cieca
    "go test", "go build", "go run ", "go vet", "cargo test", "cargo build", "cargo check",
    "gradle test", "./gradlew test", "mvn test", "./mvnw test",
    # 02/10: compileJava rifiutato, Dedalo chiudeva senza compilare.
    "gradle compileJava", "./gradlew compileJava", "gradle build", "./gradlew build",
    "mvn compile", "./mvnw compile", "./mvnw package",
    # javac ok, `java check` fuori whitelist ×8 → thrash
    # su gradlew test / check.py. Simmetrico a `node` / `go run` / `./check`.
    "javac ", "java ", "rustc ",
    # 03/10: errore nel .cpp di Dedalo che solo compilando
    # si vede; cmake no (senza i test nascosti il CMakeLists non configura).
    "g++ ",
    "pip install -r", "grep ", "find ",
)

# Match the original command, before shell wrappers and filters are removed.
_TOOL_DOCUMENTATION = re.compile(
    r"[ \t]*[A-Za-z0-9_./][A-Za-z0-9_./+-]*"
    r"(?:[ \t]+(?:--help|-h|--version|-V|help))+[ \t]*"
)

_TIMEOUT_CMD = 120
# 23/11: un progetto compilato grande (cargo test su un workspace) non compila in 120 s; il comando
# veniva ucciso sei volte di fila e il lavoro consegnato senza aver mai visto un test.
_TIMEOUT_COMPILA_E_TESTA = 900
_TIMEOUT_CODEX = 900
_FORMATI_CONSEGNABILI = {".pdf", ".xlsx", ".csv", ".png", ".txt", ".docx", ".pptx", ".md", ".json", ".py"}

_KAIROS_LIVE = Path(config.PROJECT_DIR).resolve()
_RICETTE_DIR = config.PROJECT_DIR / "docs" / "daimones" / "dedalo" / "ricette"


def _formati_ricette() -> list[str]:
    """Nomi formato = stem dei `.md` in docs/daimones/dedalo/ricette/."""
    if not _RICETTE_DIR.is_dir():
        return []
    return sorted(p.name.removesuffix(".en.md") for p in _RICETTE_DIR.glob("*.en.md") if p.is_file())


# ⛔ Il marcatore nomina dedalo, non il demiurgo: dal demiurgo ci passa il
# `tramite` del manifest (qui sotto), e tolto il demiurgo la testa non deve
# continuare a nominarlo (guardia `test_daimon_escludibile_unit`).
_ISTRUZIONE_FORMATI = (
    f"These formats can be delivered through a Dedalo recipe: {', '.join(_formati_ricette())}.\n"
    "For these formats write only «HANDOFF dedalo: <request>»: "
    "never announce that you are generating them without the marker. CREATE_FILE is "
    "for a text-only pdf or csv; grids, tables, charts or layout are done by Dedalo."
)
register_head_instruction("dedalo_formati", _ISTRUZIONE_FORMATI)


def _leggi_ricetta(formato: str) -> str:
    """Testo della ricetta; formato sconosciuto o path → elenco disponibili."""
    disponibili = _formati_ricette()
    chiave = (formato or "").strip().casefold()
    if chiave.endswith(".md"):
        chiave = chiave[:-3]
    # Solo nome file della cartella ricette: niente path arbitrari.
    if not chiave or chiave != Path(chiave).name or chiave not in disponibili:
        elenco = ", ".join(disponibili) or "(none)"
        return f"Unknown format. Available: {elenco}"
    return (_RICETTE_DIR / f"{chiave}.en.md").read_text(encoding="utf-8")


def _e_kairos_vivo(p: Path) -> bool:
    """Il progetto e' il Kairos che sta girando (es. un collegamento alla sua cartella), non un progetto della gabbia.

    17/10, arena: per default la gabbia sta in data/, DENTRO la cartella di Kairos, e il vecchio controllo
    («Kairos vivo fra gli antenati») rifiutava OGNI progetto di un'installazione nuova: Dedalo non poteva mai
    eseguire codice. Un progetto dentro la gabbia e' della gabbia, anche se la gabbia sta dentro Kairos."""
    p = p.resolve()
    if p == _KAIROS_LIVE:
        return True
    return _KAIROS_LIVE in p.parents and DEDALO_ROOT.resolve() not in p.parents


def _safe_path(progetto: str) -> Path:
    """GABBIA: il progetto vive dentro DEDALO_ROOT, punto. Path traversal → errore."""
    p = (DEDALO_ROOT / (progetto or "").strip().strip("/")).resolve()
    root = DEDALO_ROOT.resolve()
    if p == root or root not in p.parents:
        raise ValueError(f"path fuori dalla gabbia: '{progetto}'")
    return p


def _destinazione_canonica() -> Path | None:
    """Path assoluto unico imposto dal banco/motore (`KAIROS_DEDALO_DESTINAZIONE`).

    Assente = uso libero (chat normale). Presente = ogni scrittura/consegna
    deve riguardare quel progetto, non un clone spurio accanto.
    """
    grezzo = (os.environ.get("KAIROS_DEDALO_DESTINAZIONE") or "").strip()
    if not grezzo:
        return None
    destinazione = Path(grezzo).expanduser().resolve()
    if client_tools.protected() and DEDALO_ROOT.resolve() not in destinazione.parents:
        raise ValueError("destinazione fuori dalla gabbia o coincidente con la radice")
    return destinazione


def _file_nella_destinazione(percorso: Path) -> bool:
    """True se `percorso` e' la destinazione o sta sotto di essa; senza vincolo → True."""
    destinazione = _destinazione_canonica()
    if destinazione is None:
        return True
    p = percorso.resolve()
    return p == destinazione or destinazione in p.parents


def _applica_destinazione(nome: str, p: Path) -> tuple[str, Path, str]:
    """Se c'e' destinazione fissa e `p` e' un altro progetto, rimappa li'.

    Torna (nome, path, avviso). Senza vincolo lascia nome/path intatti.
    """
    destinazione = _destinazione_canonica()
    if destinazione is None:
        return nome, p, ""
    if p.resolve() == destinazione:
        return nome, p, ""
    return (
        destinazione.name,
        destinazione,
        f"[destination fixed: using '{destinazione.name}' instead of '{nome}']\n",
    )


def _consegna_file(ctx: UserContext, percorso: str) -> str:
    """Registra un file verificato dopo l'esecuzione nella sua cartella."""
    root = DEDALO_ROOT.resolve()
    candidato = Path(percorso).expanduser()
    eseguite = tuple(Path(x) for x in ctx.extra.get("dedalo_cartelle_eseguite", ()))
    p = candidato.resolve() if candidato.is_absolute() else (root / candidato).resolve()
    if not candidato.is_absolute() and not p.is_file():
        # Labirinto 29/09: «sudoku.pdf» relativo alla gabbia, ma lo script
        # l'aveva scritto nella cartella del progetto appena eseguito.
        for cartella in reversed(eseguite):
            if (cartella / candidato).is_file():
                p = (cartella / candidato).resolve()
                break
    if p == root or root not in p.parents:
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("dedalo.consegna_fuori_gabbia")
        return "REFUSED: the file is outside the sandbox."
    if not p.is_file():
        return f"File does not exist: {p}"
    if not _file_nella_destinazione(p):
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("dedalo.consegna_fuori_destinazione")
        destinazione = _destinazione_canonica()
        return (
            f"REFUSED: file is outside the fixed destination {destinazione}."
        )
    if not any(cartella == p.parent or cartella in p.parents for cartella in eseguite):
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("dedalo.consegna_senza_script")
        return "REFUSED: no script was run to produce this file."
    if p.suffix.casefold() not in _FORMATI_CONSEGNABILI:
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("dedalo.consegna_formato_non_ammesso", p.suffix)
        return f"Format not deliverable: {p.suffix or '(none)'}"
    ctx.extra["document_path"] = str(p)
    return f"File verified and delivered: {p}"


def _tipo_verifica(cmd: list[str]) -> str:
    """Classifica l'argv eseguito, anche dentro Docker e su Windows."""
    if cmd and Path(cmd[0]).stem == "docker" and "-w" in cmd:
        cmd = cmd[cmd.index("-w") + 3:]
    if not cmd:
        return ""
    programma = Path(cmd[0].replace("\\", "/")).stem
    normale = [programma, *cmd[1:]]
    if programma.startswith("python"):
        normale[0] = "python"
    if _e_ispezione_python(shlex.join(normale)):
        return ""
    if any(a in {"--version", "-version", "--help", "-help"} for a in cmd[1:]):
        return ""
    if any(a in {"--dry-run", "--collect-only", "--co"} for a in cmd[1:]):
        return ""
    if programma == "cargo" and "--no-run" in cmd[1:]:
        return "compilazione"
    if normale[0] == "python" and normale[1:3] == ["-m", "compileall"]:
        return "compilazione"
    testo = " ".join(normale)
    if _e_solo_compilazione(testo) or programma in {"g++", "clang++", "gcc", "clang"}:
        return "compilazione"
    if (_e_test_runner(testo) or programma in {"gradlew", "mvnw"} and "test" in cmd[1:]
            or normale[0] in {"python", "node", "java"}
            or programma == "go" and cmd[1:2] == ["run"]
            or programma == "cargo" and cmd[1:2] == ["run"]
            or cmd[0].startswith(("./", ".\\")) and programma not in {"gradlew", "mvnw"}):
        return "esecuzione"
    return ""


class _WindowsJob:
    """The Windows counterpart of a process group: every descendant of the child, stopped at once.

    Ceiling: a grandchild started before the child joins the job (microseconds after its creation)
    stays outside, and so does everything when the system refuses the job: then only the child stops.
    """

    def __init__(self, proc: subprocess.Popen[str]) -> None:
        import ctypes

        self._api = ctypes.WinDLL("kernel32", use_last_error=True)
        for name in ("CreateJobObjectW", "AssignProcessToJobObject", "TerminateJobObject", "CloseHandle"):
            # Handles are pointers: the default int return type would truncate them.
            getattr(self._api, name).restype = ctypes.c_void_p if name == "CreateJobObjectW" else ctypes.c_int
        self._api.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        self._api.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self._api.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self._api.CloseHandle.argtypes = [ctypes.c_void_p]
        self._handle = self._api.CreateJobObjectW(None, None)
        if not self._handle or not self._api.AssignProcessToJobObject(self._handle, int(proc._handle)):
            logger.warning("no Windows job for the child: its descendants may outlive it")

    def terminate(self) -> None:
        if self._handle:
            self._api.TerminateJobObject(self._handle, 1)
            self._api.CloseHandle(self._handle)
            self._handle = None


def _uccidi_gruppo(proc: subprocess.Popen[str], job: _WindowsJob | None = None) -> None:
    """SIGKILL a tutto il process group del figlio (nipoti jest inclusi); su Windows il job object."""
    if job is not None:
        job.terminate()
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
            return
        except (ProcessLookupError, PermissionError, OSError, AttributeError):
            pass
    if proc.poll() is None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass


def _drain(proc: subprocess.Popen[str]) -> tuple[str, str]:
    """What the stopped child had printed; a descendant that escaped the stop cannot hold the call."""
    try:
        return proc.communicate(timeout=5)
    except subprocess.TimeoutExpired as late:
        return tuple(x.decode("utf-8", "replace") if isinstance(x, bytes) else x or ""
                     for x in (late.output, late.stderr))


def _python_del_progetto(p: Path) -> str:
    """L'interprete del `.venv` del progetto, dove stanno le sue dipendenze; senza `.venv` quello del servizio.

    Basta la cartella: un `.venv` puo' essere un volume montato solo dove il comando gira (contenitore), e
    se l'interprete manca davvero l'errore lo dice al modello invece di un ModuleNotFoundError fuorviante.
    """
    venv = p / ".venv"
    if not venv.is_dir():
        return sys.executable
    return str(venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))


def _run_gruppo(cmd: list[str], cwd: Path, env: dict[str, str], timeout: int) -> subprocess.CompletedProcess[str]:
    """Sessione nuova + killpg: a fine o timeout muore TUTTO il gruppo (jest orfani, OOM 04/11)."""
    contenitore = os.environ.get("KAIROS_ESEGUI_CONTENITORE")
    # Docker inspection and fallback images belong to the host daemon.
    if contenitore and cmd[:1] != ["docker"]:
        # shortcut: solo per una prova isolata. Il comando gira nel contenitore del compito,
        # montato allo stesso percorso; l'interprete dell'host diventa quello del contenitore. Il kill a timeout
        # ferma il client docker, non il processo dentro: va bene per una corsa sola, non per la produzione.
        variabili = [x for k, v in env.items() if k.upper() in _AMBIENTE_COMPILATORI
                     for x in ("-e", f"{k}={v}")] if cmd[:1] in (["go"], ["cargo"]) else []
        # Baseline imports and fresh bytecode must resolve inside the task container too.
        variabili += [x for k in ("PYTHONPATH", "PYTHONPYCACHEPREFIX") if k in env
                      for x in ("-e", f"{k}={env[k]}")]
        cmd = ["docker", "exec", *variabili, "-w", str(cwd), contenitore,
               *(["python3"] if cmd and cmd[0] == sys.executable else cmd[:1]), *cmd[1:]]
    return _run_process(cmd, cwd, env, timeout)


def _run_process(cmd: list[str], cwd: Path, env: dict[str, str], timeout: int) -> subprocess.CompletedProcess[str]:
    """Run ``cmd`` on this machine; when it ends or times out, no descendant is left running."""
    proc = subprocess.Popen(
        cmd, cwd=str(cwd), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace",
        start_new_session=os.name != "nt",
    )
    job = _WindowsJob(proc) if os.name == "nt" else None
    try:
        if client_tools.protected():
            stdout, stderr = proc.communicate(timeout=timeout)
        else:
            from kairos.core import annullo
            from kairos.core.daimon import tempo_residuo

            started = time.monotonic()
            while True:
                if annullo.annullato():
                    _uccidi_gruppo(proc, job)
                    _drain(proc)
                    annullo.controlla()
                remaining = tempo_residuo()
                left = timeout - (time.monotonic() - started) if timeout is not None else None
                deadlines = [x for x in (remaining, left) if x is not None]
                wait = min(deadlines) if deadlines else None
                if wait is not None and wait <= 0:
                    raise subprocess.TimeoutExpired(cmd, timeout)
                try:
                    stdout, stderr = proc.communicate(timeout=min(0.1, wait) if wait is not None else 0.1)
                    break
                except subprocess.TimeoutExpired:
                    continue
    except subprocess.TimeoutExpired as exc:
        _uccidi_gruppo(proc, job)
        stdout, stderr = _drain(proc)
        raise subprocess.TimeoutExpired(
            cmd, timeout, output=stdout, stderr=stderr,
        ) from exc
    finally:
        # Anche a uscita «pulita» jest puo' lasciare worker nello stesso gruppo.
        if job is not None:
            job.terminate()
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError, AttributeError):
                pass
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)


#: Flag jest: senza --forceExit i worker restano appesi; --runInBand evita il pool.
_JEST_FLAGS = ("--forceExit", "--runInBand")


def _rinforza_jest(argv: list[str], cwd: Path | None = None) -> list[str]:
    """Rinforza Jest solo quando il runner e' esplicito o nello script del progetto."""
    if not argv:
        return argv
    out = list(argv)
    if (indice := _indice_script_test_js(out)) is not None:
        # Un filtro seleziona un altro package: lo script della root non lo prova.
        if cwd is None or indice not in (1, 2) or out[1] not in {"test", "run"}:
            return out
        try:
            script = json.loads((cwd / "package.json").read_text(encoding="utf-8"))["scripts"][out[indice]]
            if not isinstance(script, str):
                return out
            parole = shlex.split(script)
        except (OSError, ValueError, KeyError, TypeError):
            return out
        jest = bool(parole) and (
            parole[0] == "jest" or parole[:2] == ["npx", "jest"]
            or (parole[0] == "node" and len(parole) > 1
                and parole[1].replace("\\", "/").endswith("/jest/bin/jest.js")))
        if not jest:
            return out
        if "--forceExit" in out:
            return out
        if out[0] != "yarn" and "--" not in out:
            out.append("--")
        out.extend(_JEST_FLAGS)
        return out
    if out[0] == "jest" or (out[0] == "npx" and len(out) > 1 and out[1] == "jest"):
        if "--forceExit" in out:
            return out
        inserisci = 2 if out[0] == "npx" else 1
        out[inserisci:inserisci] = list(_JEST_FLAGS)
        return out
    if out[0] == "node" and "-e" in out:
        i = out.index("-e")
        if i + 1 < len(out) and "jest.run" in out[i + 1] and "--forceExit" not in out[i + 1]:
            out[i + 1] = out[i + 1].replace(
                "jest.run([", "jest.run(['--forceExit','--runInBand',", 1,
            )
        return out
    return out


def _riproduci_a_ritroso(
    cmd: list[str], cwd: Path, cartella: Path, env: dict[str, str], timeout: int,
    evento: dict[str, Any], stato: dict[str, Any],
) -> dict[str, Any] | None:
    """Il comando appena verde, rifatto sul codice di inizio turno con le prove di adesso.

    25/11: l'errore vero era la build del test; Dedalo scriveva correzione e controllo
    nello stesso messaggio, quindi nessun controllo girava sul codice invariato e due correzioni giuste
    venivano annullate. L'ordine delle scritture non prova niente: conta che la stessa prova non si
    costruisca sul codice di prima, con l'errore della richiesta, e si costruisca su quello di adesso.
    """
    if (evento["origine"] != "modello" or not evento["riproduci"] or not evento["soluzione_scritta"]
            or evento["framework"] != dedalo_esecuzioni.BUILD_NEL_TEST or evento["exit_code"] != 0
            or not evento["verifica"]):
        return None
    inizio = teste_di_inizio_turno().get(cwd.name)
    programma = cmd[cmd.index("-w") + 3:][:1] if Path(cmd[0]).stem == "docker" and "-w" in cmd else cmd[:1]
    # Il binario gia' costruito non e' una build.
    if not inizio or not programma or (programma[0].startswith(("./", ".\\"))
                                       and Path(programma[0]).stem not in {"gradlew", "mvnw"}):
        return None
    precedenti = dedalo_esecuzioni.prima_della_soluzione(
        stato.get("dedalo_esecuzioni", []), evento["giro"], cwd)
    if not dedalo_esecuzioni.rosso_riproduttivo(precedenti, evento["framework"], evento["codici"]):
        return None
    creati = dedalo_esecuzioni._creati_da_dedalo(cwd)
    prove = [f for f in _elenco_file(cwd) if dedalo_esecuzioni.e_scarto_di_prova(cwd, f, creati)]
    tentativo = (tuple(cmd), tuple((f, hashlib.sha256((cwd / f).read_bytes()).hexdigest()) for f in prove))
    fatti = stato.setdefault("dedalo_a_ritroso", set())
    # Le prove ricevute sono gia' nello snapshot: non serve averne create altre.
    # Con il binario in build/ (escluso da Git) la lista puo' essere vuota.
    if tentativo in fatti:
        return None
    fatti.add(tentativo)
    with tempfile.TemporaryDirectory(prefix="kairos-ritroso-") as tmp:
        copia = Path(tmp).resolve() / cwd.name
        # Un clone locale e' byte per byte il progetto di allora, senza toccare indice e disco vivi.
        for passo in (["clone", "-q", "--no-checkout", str(cwd.resolve()), str(copia)],
                      ["-C", str(copia), "checkout", "-q", "--detach", inizio]):
            if subprocess.run(["git", "-c", "safe.directory=*", *passo], capture_output=True,
                              timeout=60).returncode != 0:
                return None
        for f in prove:
            (copia / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cwd / f, copia / f)
        vecchio = str(cwd.resolve())
        cmd_copia = [a.replace(vecchio, str(copia)) for a in cmd]
        cartella_copia = copia / cartella.resolve().relative_to(cwd.resolve())
        # La directory di lavoro puo' essere generata (es. build/), quindi assente dal clone.
        # Va ricreata vuota: sorgenti e prove restano quelli selezionati sopra.
        cartella_copia.mkdir(parents=True, exist_ok=True)
        try:
            prima = _run_gruppo(cmd_copia, cartella_copia, env, timeout)
        except (OSError, subprocess.SubprocessError):
            return None
    output = (prima.stdout or "") + "\n" + (prima.stderr or "")
    if prima.returncode == 0 or not dedalo_esecuzioni.stesso_errore_di_build(
            output, evento["codici"], stato.get("dedalo_messaggi", [])):
        return None
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("dedalo.riproduzione_a_ritroso")
    logger.info("Backward reproduction: the check does not build on the code at turn start")
    return {**evento, "origine": "gabbia", "soluzione_scritta": False, "exit_code": prima.returncode,
            "output": output, "stdout": prima.stdout or "", "stderr": prima.stderr or "",
            # Non e' una prova dello stato di adesso: senza impronta non puo' valere come checkpoint.
            "impronta": None, "impronta_dopo": None, "a_ritroso": True,
            **dedalo_esecuzioni.dati_test(cmd, output)}


def _elenco_file(cwd: Path) -> list[str]:
    """File del progetto, tracciati e nuovi, esclusi i generati."""
    esito = subprocess.run(["git", "-c", "safe.directory=*", "ls-files", "-z", "--cached", "--others",
                            "--exclude-standard"], cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", timeout=30)
    return sorted({f for f in esito.stdout.split("\0") if f and (cwd / f).is_file()})


_AMBIENTE_COMPILATORI = frozenset({
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "GOPROXY", "GOSUMDB", "GOFLAGS",
    "CARGO_NET_OFFLINE", "RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS", "RUSTDOCFLAGS",
    "CARGO_ENCODED_RUSTDOCFLAGS",
})


def _ambiente_contenitore(contenitore: str) -> tuple[dict[str, str], bool]:
    """Read the destination's Docker declarations without exporting them to the host."""
    try:
        esito = _run_gruppo(["docker", "inspect", contenitore], Path.cwd(), os.environ.copy(), 10)
        dati = json.loads(esito.stdout)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return {}, False
    if not isinstance(dati, list) or not dati or not isinstance(dati[0], dict):
        return {}, False
    config_container = dati[0].get("Config")
    voci = config_container.get("Env") if isinstance(config_container, dict) else None
    env = dict(voce.split("=", 1) for voce in (voci if isinstance(voci, list) else [])
               if isinstance(voce, str) and "=" in voce)
    host_config = dati[0].get("HostConfig")
    rete = host_config.get("NetworkMode") if isinstance(host_config, dict) else None
    # A partial payload keeps the proxies, but does not assume a network is available.
    return env, bool(esito.returncode == 0 and isinstance(rete, str) and rete and rete != "none")


def _ambiente_esecuzione() -> tuple[Mapping[str, str], bool]:
    """The backend exposes ``ambiente_esecuzione = (env, rete_dichiarata)``.

    The declaration belongs to the callable that runs the command. Locally
    host proxies apply; a container uses only its own data.
    """
    dichiarato = getattr(_run_gruppo, "ambiente_esecuzione", None)
    if dichiarato is not None:
        return dichiarato
    contenitore = os.environ.get("KAIROS_ESEGUI_CONTENITORE")
    if contenitore:
        return _ambiente_contenitore(contenitore)
    return os.environ, False


def _ambiente_proxy(env: Mapping[str, str]) -> dict[str, str]:
    """Forward proxy and bypass vars, including Windows case-insensitive names."""
    proxy = {k.upper(): v for k, v in env.items() if k.upper() in {
        "HTTPS_PROXY", "HTTP_PROXY",
    } and v}
    if proxy:
        proxy.update({k.upper(): v for k, v in env.items() if k.upper() == "NO_PROXY"})
    return proxy


def _ambiente_go(cwd: Path, env: Mapping[str, str], rete: bool = False) -> dict[str, str]:
    """Use vendor/modules; force offline only without a declared proxy or network."""
    modulo = next((p for p in (cwd, *cwd.parents) if (p / "go.mod").is_file()), cwd)
    modo = "vendor" if (modulo / "vendor").is_dir() else "mod"
    # Go legge GOFLAGS con quoted.Split, non con un parser shell (anche su Windows).
    # L'ultimo -mod prevale: conserviamo il testo originale, comprese quote e barre.
    flag = (env.get("GOFLAGS", "") + f" -mod={modo}").strip()
    proxy = _ambiente_proxy(env)
    # Forward explicit settings to Docker too; absent settings keep Go's defaults.
    network = {k.upper(): v for k, v in env.items() if k.upper() in {
        "GOPROXY", "GOSUMDB",
    }} if proxy or rete else {"GOPROXY": "off", "GOSUMDB": "off"}
    return {**proxy, **network, "GOFLAGS": flag}


def _ambiente_cargo(env: Mapping[str, str], rete: bool = False) -> dict[str, str]:
    """Force offline only without proxy or network; keep the flags in Docker too.

    Cargo already reads vendors from .cargo/config[.toml]. It does not change sources or lockfiles.
    """
    proxy = _ambiente_proxy(env)
    network = {k.upper(): v for k, v in env.items() if k.upper() == "CARGO_NET_OFFLINE"} if proxy or rete else {
        "CARGO_NET_OFFLINE": "true",
    }
    return {**{k: v for k, v in env.items() if k in {
        "RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS", "RUSTDOCFLAGS", "CARGO_ENCODED_RUSTDOCFLAGS",
    }}, **proxy, **network}


def _esegui_figlio(
    cmd: list[str],
    cwd: Path,
    timeout: int = _TIMEOUT_CMD,
    *,
    origine: str = "gabbia",
    cartella: Path | None = None,
    project_test_phase: str = "",
    environment: dict[str, str] | None = None,
    azione: dict[str, Any] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Avvia un processo senza esporgli il database del turno vivo.

    Un pytest nella gabbia importa kairos, eredita `KAIROS_DB_PATH` e apre lo
    STESSO file del turno: quando il figlio chiude, SQLite cancella `-wal` e
    `-shm` sotto al padre (disk I/O error, 20/09).

    04/11: sessione nuova + killpg. Senza, `node -e 'jest.run(...)'` lasciava
    i worker orfani su systemd (770 processi, OOM sul VPS). A fine o timeout
    si uccide TUTTO il gruppo, non solo il figlio diretto.

    ``origine``: ``modello`` se il comando arriva dal tool del modello,
    ``gabbia`` se Dedalo lo lancia per sé (impronte, checkpoint, ispezioni,
    harness di verifica). Nessuna euristica sul testo del comando.

    ``cartella``: dove gira il processo (`cd sotto && cmd`), se diversa da ``cwd``. Prove,
    impronte, scritture e checkpoint restano del progetto ``cwd``: un pytest lanciato da una
    sottocartella e' una prova del progetto (24/11, rilettura del giro 17).

    ``azione``: a real-shell call (C19) — ``strumento`` (bash, str_replace_editor), ``testo`` (the command
    line or edit as the model wrote it) and ``argv``, the program the line runs (the test runner of
    ``cd x && pytest | tail``). ``argv`` is what the engine classifies (tests, build, checkpoint), ``cmd`` is
    what runs; the record also carries the files the call changed, with their diff stat.
    """
    if origine not in {"modello", "gabbia"}:
        raise ValueError(f"origine sconosciuta: {origine!r}")
    if origine == "gabbia" and cmd[:1] == ["git"]:
        # 22/11: progetto di un altro utente (volume montato, disco NTFS) = «dubious ownership», checkpoint
        # falliti e ripristino caduto col turno. E' il progetto che l'utente ci ha affidato; vale solo qui.
        cmd = ["git", "-c", "safe.directory=*", *cmd[1:]]
    if (origine == "modello" and cwd.resolve() != DEDALO_ROOT.resolve()
            and cwd.resolve().is_relative_to(DEDALO_ROOT.resolve())):
        dedalo_esecuzioni.ricorda_progetto(cwd)
    vista = list(azione["argv"]) if azione else cmd
    env = os.environ.copy()
    if client_tools.protected() and (vista[:1] == ["cargo"] or (vista[:1] == ["go"] and vista[1:2] in (["build"], ["test"], ["run"], ["vet"]))):
        ambiente, rete = _ambiente_esecuzione()
        # Compiler settings belong to the destination, not the host.
        env = {k: v for k, v in env.items() if k.upper() not in _AMBIENTE_COMPILATORI}
        env.update({k: v for k, v in ambiente.items() if k.upper() in _AMBIENTE_COMPILATORI})
        env.update(_ambiente_cargo(ambiente, rete) if vista[0] == "cargo"
                   else _ambiente_go(cartella or cwd, ambiente, rete))
    # Windows: senza PYTHONUTF8 il figlio scrive in cp1252 e un «→» lo fa cadere.
    env["PYTHONUTF8"] = "1"
    if os.name == "nt" and not any('"' in str(pezzo) for pezzo in cmd):
        # Git for Windows programs glob a native parent's argv and eat backslashes (grep of an escaped group).
        # Limit: with a double quote in argv noglob splits the arguments, so there the globbing stays.
        env["MSYS"] = f"{env.get('MSYS', '')} noglob".strip()
    env.update(environment or {})
    with tempfile.TemporaryDirectory(prefix="kairos-dedalo-") as tmp:
        env["KAIROS_DB_PATH"] = str(Path(tmp) / "lavoro.db")
        turno = traccia_gusci.identita_turno()
        nella_gabbia = cwd.resolve().is_relative_to(DEDALO_ROOT.resolve())
        impronta = dedalo_esecuzioni.impronta_albero(cwd) if nella_gabbia else None
        script = dedalo_esecuzioni.impronta_script(vista, cartella or cwd) if nella_gabbia else {}
        prova_prima = (dedalo_esecuzioni.inizia_prova(cwd)
                       if nella_gabbia and _tipo_verifica(vista) == "esecuzione"
                       and project_test_phase != "baseline" else None)
        file_prima = (dedalo_esecuzioni._file_del_progetto(cwd)
                      if nella_gabbia and _tipo_verifica(vista) else None)
        compiled_before = (dedalo_esecuzioni.compiled_sources(cwd)
                           if nella_gabbia and (dedalo_esecuzioni.command_toolchain(vista) or _tipo_verifica(vista))
                           and (cartella or cwd).resolve().is_relative_to(cwd.resolve()) else None)
        # A Python verification on a patched project records which added lines it executes.
        testa = (teste_di_inizio_turno().get(cwd.name)
                 if nella_gabbia and not azione and _tipo_verifica(vista) == "esecuzione"
                 and project_test_phase != "baseline" else None)
        eseguito, righe_dati, nuove_righe = (righe_nuove.wrap(cmd, cwd, testa) if testa and (cwd / ".git").is_dir()
                                             else (cmd, None, {}))
        albero_prima = dedalo_esecuzioni.albero_di_lavoro(cwd) if azione and nella_gabbia else None
        inizio = time.monotonic()
        esito = None
        errore = None
        output = ""
        stdout, stderr = "", ""
        try:
            esito = _run_gruppo(eseguito, cartella or cwd, env, timeout)
            return esito
        except (OSError, subprocess.TimeoutExpired) as exc:
            errore = type(exc).__name__
            if isinstance(exc, subprocess.TimeoutExpired):
                # TimeoutExpired conserva byte anche con text=True, su entrambe
                # le piattaforme: il diagnostico parziale deve tornare al ciclo.
                output = "\n".join(
                    pezzo.decode("utf-8", errors="replace") if isinstance(pezzo, bytes) else (pezzo or "")
                    for pezzo in (exc.stdout, exc.stderr)
                )
                stdout, stderr = [p.decode("utf-8", "replace") if isinstance(p, bytes) else (p or "")
                                  for p in (exc.stdout, exc.stderr)]
            raise
        finally:
            durata = (time.monotonic() - inizio) * 1000
            if esito is not None:
                stdout, stderr = esito.stdout or "", esito.stderr or ""
                output = stdout + "\n" + stderr
            if not nella_gabbia:
                traccia_gusci.registra_esecuzione({
                    "tipo": "comando", "comando": list(cmd), "cwd": str(cwd),
                    "exit_code": esito.returncode if esito is not None else None,
                    "stdout": stdout, "stderr": stderr, "errore": errore, "ms": round(durata, 3),
                })
            if nella_gabbia:
                try:
                    from kairos.core import guardia_uscita

                    stato = guardia_uscita.stato_estensioni()
                    chiave = str(cwd.resolve())
                    evento = {
                        "tipo": "dedalo_esecuzione", "comando": list(vista),
                        "riproduci": bool(stato.get("dedalo_riproduci")),
                        "framework": stato.get("dedalo_framework", ""),
                        "codici": list(stato.get("dedalo_codici", ())),
                        "soluzione_scritta": chiave in stato.get("dedalo_scritture", ()),
                        "giro": stato.get("dedalo_giro", {}).get(chiave, 0),
                        "cwd": cwd.resolve().relative_to(DEDALO_ROOT.resolve()).as_posix(),
                        "execution_cwd": str((cartella or cwd).resolve()),
                        "gabbia": str(DEDALO_ROOT.resolve()),
                        "exit_code": esito.returncode if esito else None,
                        "durata_ms": round(durata, 3), "errore": errore,
                        "origine": origine,
                        "project_test_phase": project_test_phase,
                        "verifica": _tipo_verifica(vista), "output": output,
                        "stdout": stdout, "stderr": stderr,
                        "impronta": impronta, "script": script,
                        "impronta_dopo": (dedalo_esecuzioni.concludi_prova(cwd, prova_prima)
                            if _tipo_verifica(vista) == "esecuzione" and project_test_phase != "baseline"
                            else dedalo_esecuzioni.impronta_albero(cwd)),
                        "compiled_before": compiled_before,
                        "compiled_after": (dedalo_esecuzioni.compiled_sources(cwd)
                                           if compiled_before is not None else None),
                        **dedalo_esecuzioni.dati_test(vista, output),
                    }
                    if azione:
                        evento.update(strumento=azione["strumento"], azione=azione["testo"],
                                      file_cambiati=dedalo_esecuzioni.file_cambiati(
                                          cwd, albero_prima, dedalo_esecuzioni.albero_di_lavoro(cwd)))
                    if righe_dati is not None:
                        evento["nuove_righe"] = nuove_righe
                        evento["righe_eseguite"] = righe_nuove.read(righe_dati, cwd)
                    evento["build_error_files"] = dedalo_esecuzioni.build_error_files(evento)
                    if esito is not None and esito.returncode != 0 and dedalo_esecuzioni.errore_di_build(output):
                        evento["file_prima"] = file_prima
                        evento["file_dopo"] = dedalo_esecuzioni._file_del_progetto(cwd)
                    # Il checkpoint segue una prova su byte stabili: salva anche
                    # una soluzione parziale prima che una scrittura successiva la perda.
                    # I comandi Git interni non sono verifiche, quindi non ricorrono qui.
                    if (cwd.resolve().parent == DEDALO_ROOT.resolve()
                            and (cwd / ".git").is_dir()
                            and not project_test_phase
                            and dedalo_esecuzioni.misura_verificata(evento) is not None):
                        try:
                            evento["testa"] = _testa_verificata(cwd)
                        except (OSError, subprocess.SubprocessError):
                            logger.exception("Verified checkpoint unavailable; keeping the execution")
                    try:
                        a_ritroso = (None if project_test_phase else
                            _riproduci_a_ritroso(cmd, cwd, cartella or cwd, env, timeout, evento, stato))
                    except Exception:
                        # Una prova aggiuntiva indisponibile non cancella il comando gia' eseguito.
                        logger.exception("Backward reproduction unavailable; keeping the execution")
                        a_ritroso = None
                    for e in (a_ritroso, evento) if a_ritroso else (evento,):
                        stato.setdefault("dedalo_esecuzioni", []).append(e)
                        if turno:
                            dedalo_esecuzioni.registra(turno, e)
                except Exception:
                    logger.exception("Execution not recorded; the command keeps its outcome")


# Un argomento: pezzi tra virgolette doppie, o tra singole se aprono l'argomento,
# o caratteri qualunque. Niente shlex: mangia le barre di Windows e un apostrofo
# («l'albero», «Foto dell'estate») lo prende per una virgoletta aperta.
_ARGOMENTO = re.compile(r"""(?:"[^"]*"|(?<!\S)'[^']*'(?!\S)|[^\s"])+""")


def _argomenti(comando: str) -> list[str]:
    """Divide un comando come una shell semplice, uguale su Linux e Windows."""
    argomenti = []
    for pezzo in _ARGOMENTO.findall(comando):
        if len(pezzo) > 1 and pezzo[0] == pezzo[-1] == "'":
            argomenti.append(pezzo[1:-1])
        else:
            argomenti.append(re.sub(r'"([^"]*)"', r"\1", pezzo))
    return argomenti


#: Un filtro di fine pipe emulato dal motore: (nome, argomento). ``head``/``tail`` portano il numero
#: di righe, ``grep`` (opzioni, espressione Python gia' compilabile), ``wc`` il solo ``-l``.
_Filtro = tuple[str, Any]
_OPZIONI_GREP = frozenset("ivcnEFw")
_FORME_FILTRO = "`| head -N`, `| tail -N`, `| grep [-ivcnEFw] PATTERN`, `| wc -l`, `| sort`"
#: Un solo programma, quindi niente da leggere dal flusso: `go env VAR...` stampa le variabili chieste.
_GO_ENV = re.compile(r"go env(?: [A-Z][A-Z0-9_]*)+")
#: Letterale di `|| echo X`: niente espansioni (`$`, apici inversi, barre), la shell non c'e'.
_LETTERALE_ECHO = re.compile(r"""(?:"[^"$`\\\n]*"|'[^'\n]*'|[\w.,:/@%+=-]+)""")


#: Classi POSIX dentro le parentesi quadre, come insiemi ASCII (soffitto: su testo non ASCII un `grep`
#: in locale UTF-8 riconosce anche le lettere accentate, qui no).
_CLASSI_POSIX = {
    "digit": "0-9", "alpha": "a-zA-Z", "alnum": "a-zA-Z0-9", "upper": "A-Z", "lower": "a-z",
    "space": r" \t\n\r\f\v", "blank": r" \t", "xdigit": "0-9A-Fa-f", "punct": r"!-/:-@\[-`{-~",
}
_INTERVALLO = re.compile(r"(\d{0,3})(,(\d{0,3}))?")


def _parentesi_posix(m: str, i: int) -> tuple[str, int] | None:
    """``[...]`` di grep (``m[i] == '['``) come insieme Python e indice dopo la chiusura; None se non e' sicuro."""
    j = i + 1
    dentro: list[str] = []
    if m[j:j + 1] == "^":
        dentro.append("^")
        j += 1
    primo = True
    prima_era_classe = False
    while j < len(m):
        c = m[j]
        if c == "]" and not primo:
            return "[" + "".join(dentro) + "]", j + 1
        if c == "[" and m[j + 1:j + 2] in (":", "=", "."):
            fine = m.find(":]", j + 2)
            nome = m[j + 2:fine] if m[j + 1] == ":" and fine > 0 else ""
            if nome not in _CLASSI_POSIX:
                return None
            dentro.append(_CLASSI_POSIX[nome])
            prima_era_classe, primo, j = True, False, fine + 2
            continue
        if c == "-" and not primo and m[j + 1:j + 2] not in ("]", "") and not prima_era_classe:
            if m[j + 1] == "[":
                return None
            dentro.append("-")
        else:
            if prima_era_classe and c == "-":
                return None
            dentro.append(re.escape(c))
        prima_era_classe, primo, j = False, False, j + 1
    return None


def _regex_posix(modello: str, esteso: bool) -> str | None:
    """Un'espressione di ``grep`` (BRE, o ERE con ``-E``) come espressione Python con lo stesso significato.

    None se non lo si puo' garantire: backreference, ``\\d`` e altre lettere con la barra, classi o
    collazioni fuori elenco, quantificatori in fila (``a+?`` in GNU e' ``(a+)?``, in Python e' pigro),
    ``(?...)``, gruppi non chiusi e i gruppi quantificati che contengono un altro quantificatore o un'alternanza: ``(a+)+$`` su
    26 `a` e una `b` impiega secondi e raddoppia a ogni carattere (catastrofico), quindi si rifiuta.
    Meglio un rifiuto che «nessuna corrispondenza» diversa da quella del vero ``grep``.
    """
    uscita: list[str] = []
    pila: list[bool] = []          # per ogni gruppo aperto: contiene un quantificatore
    ultimo, denso = "inizio", False  # inizio | atomo | quant | ancora | circonflesso
    i, n = 0, len(modello)

    def atomo(testo: str) -> None:
        nonlocal ultimo, denso
        uscita.append(testo)
        ultimo, denso = "atomo", False

    def quantificatore(q: str) -> bool:
        nonlocal ultimo, denso
        if ultimo != "atomo" or (denso and q != "?"):
            return False
        if pila:
            pila[-1] = True
        uscita.append(q)
        ultimo, denso = "quant", False
        return True

    def apri() -> None:
        nonlocal ultimo
        pila.append(False)
        uscita.append("(")
        ultimo = "inizio"

    def chiudi() -> bool:
        nonlocal ultimo, denso
        if not pila:
            return False
        contiene = pila.pop()
        if contiene and pila:
            pila[-1] = True
        uscita.append(")")
        ultimo, denso = "atomo", contiene
        return True

    def alterna() -> None:
        nonlocal ultimo
        # Un'alternanza dentro un gruppo quantificato e' catastrofica quanto un quantificatore:
        # `(a|aa)+$` sulle stesse 26 `a` esplode allo stesso modo. Il gruppo diventa «denso».
        if pila:
            pila[-1] = True
        uscita.append("|")
        ultimo = "inizio"

    def intervallo(testo: str, chiusura: str) -> int | None:
        """Una ``{n,m}`` che inizia in ``i``: indice dopo la chiusura, o None se non e' un intervallo."""
        trovato = _INTERVALLO.match(testo)
        if not trovato or not testo[trovato.end():].startswith(chiusura) or not (trovato[1] or trovato[3]):
            return None
        uscita_q = "{" + trovato.group(0) + "}"
        return trovato.end() + len(chiusura) if quantificatore(uscita_q) else -1

    while i < n:
        c = modello[i]
        if c == "\\":
            if i + 1 >= n:
                return None
            d = modello[i + 1]
            i += 2
            if d in "<>":
                uscita.append(r"(?<!\w)(?=\w)" if d == "<" else r"(?<=\w)(?!\w)")
                ultimo = "ancora"
            elif d in "bB":
                uscita.append("\\" + d)
                ultimo = "ancora"
            elif d in "wWsS":
                atomo("\\" + d)
            elif not esteso and d == "(":
                apri()
            elif not esteso and d == ")":
                if not chiudi():
                    return None
            elif not esteso and d == "|":
                alterna()
            elif not esteso and d in "+?":
                if not quantificatore(d):
                    return None
            elif not esteso and d == "{":
                fine = intervallo(modello[i:], "\\}")
                if fine is None or fine < 0:
                    return None
                i += fine
            elif d.isalnum() or d in "'`":
                return None   # barra+cifra (backreference), barra+lettera sconosciuta, \' e \`
            else:
                atomo(re.escape(d))
            continue
        if c == "[":
            parentesi = _parentesi_posix(modello, i)
            if parentesi is None:
                return None
            atomo(parentesi[0])
            i = parentesi[1]
            continue
        if c == ".":
            atomo(".")
        elif c == "*":
            if not esteso and ultimo in ("inizio", "circonflesso"):
                atomo(r"\*")
            elif not quantificatore("*"):
                return None
        elif c == "^":
            if esteso or ultimo == "inizio":
                uscita.append("^")
                ultimo = "circonflesso"
            else:
                atomo(r"\^")
        elif c == "$":
            if esteso or i + 1 == n or modello[i + 1:i + 3] in ("\\)", "\\|"):
                uscita.append("$")
                ultimo = "ancora"
            else:
                atomo(r"\$")
        elif esteso and c == "(":
            if modello[i + 1:i + 2] == "?":
                return None
            apri()
        elif esteso and c == ")":
            if not chiudi():
                return None
        elif esteso and c == "|":
            alterna()
        elif esteso and c in "+?":
            if not quantificatore(c):
                return None
        elif esteso and c == "{":
            fine = intervallo(modello[i + 1:], "}")
            if fine == -1:
                return None
            if fine is None:
                atomo(r"\{")
            else:
                i += fine
        else:
            atomo(re.escape(c))
        i += 1
    return None if pila else "".join(uscita)


def _filtro_di_coda(testo: str) -> _Filtro | None:
    """Il filtro di sola lettura che ``testo`` (cio' che segue un ``|``) chiede, o None se non e' ammesso.

    Il motore non lancia mai il filtro: lo applica in Python all'uscita, quindi non c'e' niente da
    scrivere ne' da eseguire e vale uguale su Windows. Solo da stdin: un file fra gli argomenti, o
    un'opzione fuori elenco, e' un'altra forma e si rifiuta.
    """
    if filtro := re.fullmatch(r"(head|tail)(?: (?:-n ?|-)(\d+))?", testo.strip()):
        return filtro[1], int(filtro[2] or 10)
    argomenti = _argomenti(testo)
    if argomenti == ["wc", "-l"]:
        return "wc", "-l"
    if argomenti == ["sort"]:
        return "sort", None
    if not argomenti or argomenti[0] != "grep":
        return None
    opzioni: set[str] = set()
    resto = argomenti[1:]
    while resto and re.fullmatch(r"-[A-Za-z]+", resto[0]):
        if not set(resto[0][1:]) <= _OPZIONI_GREP:
            return None
        opzioni |= set(resto[0][1:])
        resto = resto[1:]
    if len(resto) != 1 or not resto[0] or len(resto[0]) > 300 or "E" in opzioni and "F" in opzioni:
        return None
    modello = resto[0]
    if "F" in opzioni:
        modello = re.escape(modello)
    elif (modello := _regex_posix(modello, "E" in opzioni)) is None:
        return None
    if "w" in opzioni:
        modello = rf"(?<!\w)(?:{modello})(?!\w)"
    try:
        compilato = re.compile(modello, re.IGNORECASE if "i" in opzioni else 0)
    except re.error:
        return None
    return "grep", ("".join(sorted(opzioni & set("vcn"))), compilato)


def _cd_in_sottocartella(comando: str, radice: Path) -> tuple[Path, str]:
    """`cd SOTTO && resto` con SOTTO cartella esistente dentro il progetto: (SOTTO risolta, resto).

    Non cambia niente al resto dei controlli: il programma gira con SOTTO come cartella corrente
    e i suoi percorsi relativi si risolvono da li' (`_esce` li confronta sempre con la radice).
    Qualunque altra forma (cartella inesistente, fuori dal progetto, la radice stessa, un `cd`
    senza `&&`) torna `(radice, comando)`: la radice e' gia' gestita da `_senza_contorno_shell`.
    """
    if "\n" in comando:
        return radice, comando
    pezzi = list(_ARGOMENTO.finditer(comando))
    if len(pezzi) > 3 and pezzi[0].group() == "cd" and pezzi[2].group() == "&&":
        dest = (radice / _argomenti(pezzi[1].group())[0]).resolve()
        if dest != radice and dest.is_dir() and dest.is_relative_to(radice):
            return dest, comando[pezzi[3].start():]
    return radice, comando


def _senza_contorno_shell(comando: str, radice: Path) -> tuple[str, tuple[_Filtro, ...]]:
    """Il solo programma da eseguire, e i filtri di fine pipe da applicare alla sua uscita.

    201 rifiuti su 2.231 comandi per un ``| head -N`` o ``| tail -N`` in coda
    (35 corse su 38). Non serve una shell: il ritaglio e' del motore, uguale anche su Windows, e
    il codice di uscita resta quello del programma. Altri ~50 rifiuti per
    ``| grep PATTERN`` (da find/ls/cat) e ``| wc -l``, stessa soluzione (``_filtro_di_coda``).
    Ogni altra forma resta com'era, e si rifiuta.
    """
    if "\n" in comando:
        return comando, ()
    flusso = ""
    for pezzo in reversed(list(_ARGOMENTO.finditer(comando))):
        if pezzo.group() in {"2>&1", "2>/dev/null"}:
            flusso = "unisci" if pezzo.group() == "2>&1" else "nascondi"
            comando = comando[:pezzo.start()].rstrip() + comando[pezzo.end():]
    pezzi = list(_ARGOMENTO.finditer(comando))
    if (len(pezzi) > 3 and pezzi[0].group() == "cd" and pezzi[2].group() == "&&"
            and (radice / _argomenti(pezzi[1].group())[0]).resolve() == radice):
        comando = comando[pezzi[3].start():]
        pezzi = list(_ARGOMENTO.finditer(comando))
    ripiego: _Filtro | None = None
    intero = comando
    if pezzi[-2:-1] and pezzi[-2].group() == "||" and pezzi[-1].group() in {"true", ":"}:
        ripiego, comando = ("ripiego", ""), comando[:pezzi[-2].start()].rstrip()
    elif (len(pezzi) > 3 and pezzi[-3].group() == "||" and pezzi[-2].group() == "echo"
            and _LETTERALE_ECHO.fullmatch(pezzi[-1].group())):
        ripiego = ("ripiego", _argomenti(pezzi[-1].group())[0])
        comando = comando[:pezzi[-3].start()].rstrip()
    filtri: list[_Filtro] = []
    while True:
        pezzi = list(_ARGOMENTO.finditer(comando))
        barra = next((i for i in range(len(pezzi) - 1, 0, -1) if pezzi[i].group() == "|"), 0)
        filtro = _filtro_di_coda(comando[pezzi[barra + 1].start():]) if barra and barra + 1 < len(pezzi) else None
        if not barra or not filtro:
            if ripiego and filtri:
                # lo stato di una pipe e' quello dell'ultimo filtro: il ripiego non si emula, si rifiuta
                return intero, ()
            # `2>&1` conta solo se c'e' una pipe: senza, i due flussi si mostrano comunque entrambi
            dei_flussi = (("flusso", flusso),) if flusso == "nascondi" or (flusso and filtri) else ()
            return comando, dei_flussi + tuple(filtri) + ((ripiego,) if ripiego else ())
        filtri.insert(0, filtro)
        comando = comando[:pezzi[barra].start()].rstrip()


#: Oltre queste misure il filtro `grep` non si emula: l'uscita intera (2 MB) o una riga (4096 caratteri)
#: dentro un'espressione regolare Python puo' occupare il thread del motore per un tempo senza limite
#: (anche senza gruppi annidati: `.*.*.*x` su una riga lunga). Si dice di restringere il comando.
_TETTO_FILTRO = 2_000_000
_RIGA_MASSIMA = 4096


def _righe(testo: str) -> list[str]:
    """Le righe di un flusso come le vede un filtro: separate da `\n`, l'ultimo a capo non apre una riga."""
    righe = testo.split("\n")
    if righe[-1] == "":
        righe.pop()
    return righe


def _ritaglia(testo: str, filtri: tuple[_Filtro, ...]) -> str:
    """Applica in ordine i filtri di fine pipe a ``testo`` (lo stdout del programma)."""
    for nome, arg in filtri:
        if nome in ("ripiego", "flusso"):
            continue
        if nome == "wc":   # come `wc -l`: conta i caratteri a capo, non le righe
            testo = f"{testo.count(chr(10))}\n"
            continue
        righe = _righe(testo)
        if nome == "sort":
            righe = sorted(righe)
        elif nome in ("head", "tail"):
            righe = righe[:arg] if nome == "head" else righe[max(0, len(righe) - arg):]
        else:
            opzioni, modello = arg
            if len(testo) > _TETTO_FILTRO or any(len(r) > _RIGA_MASSIMA for r in righe):
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.filtro_grep_rifiutato")
                return ("grep filter not applied: the output is too large for it "
                        f"(over {_TETTO_FILTRO // 1_000_000} MB or a line over {_RIGA_MASSIMA} characters). "
                        "Narrow the command itself: `grep -rn PATTERN DIR`, a smaller directory, `head -N`.")
            visti = [(k, r) for k, r in enumerate(righe, 1) if bool(modello.search(r)) != ("v" in opzioni)]
            righe = ([str(len(visti))] if "c" in opzioni
                     else [f"{k}:{r}" if "n" in opzioni else r for k, r in visti])
        testo = "".join(r + "\n" for r in righe)
    return testo


#: Uscite di test che non hanno eseguito niente (cargo, pytest, gradle, jest, go).
#: 10/10 java-bowling g1: bare `NO-SOURCE` matchava anche
#: `processResources NO-SOURCE` mentre `:test` aveva gia' eseguito i casi
#: → avviso «NESSUN TEST» sopra «11 tests completed, 2 failed».
_TEST_VUOTI = re.compile(
    r"running 0 tests|no tests (?:ran|to run)|collected 0 items|"
    r":test\s+NO-SOURCE|No tests found|\[no test files\]",
    re.IGNORECASE)
#: Uscita con almeno un test passato o fallito: un «running 0 tests» accanto
#: (cargo lo stampa per i doc-test) non e' assenza di test.
_TEST_ESEGUITI = re.compile(
    r"\b[1-9]\d* (?:passed|failed)|running [1-9]\d* tests?|Ran [1-9]\d* tests?|"
    r"Tests run: [1-9]|[1-9]\d* tests? completed|"
    r"^--- (?:PASS|FAIL)|^ok\s+\S+\s+[\d.]+s(?:\s+\(cached\))?\s*$",
    re.IGNORECASE | re.MULTILINE)

_CERCA_TEST = re.compile(r"\b(test|tests|spec|specs|benchmark|benchmarks)\b|[_-]test|\.spec\b|\*Test|\*test", re.IGNORECASE)
_TEST_ASSENTI = re.compile(r"No such file or directory|cannot access|file or directory not found|no test files", re.IGNORECASE)
_FILE_FENCE = re.compile(
    r"(?m)^\s*(?:===\s*FILE:\s*(?P<marcatore>[^\n=]+?)\s*===|`?(?P<percorso>[^\n`]+?)`?)\s*$"
    r"\s*```[^\n`]*\n(?P<contenuto>.*?)```",
    re.DOTALL,
)
_APERTURA_FENCE = re.compile(r"^\s*```[^\n`]*\s*$")
_CHIUSURA_FENCE = re.compile(r"^\s*```\s*$")
_PERCORSO_FILE_TESTO = re.compile(
    r"^(?:===\s*FILE:\s*(?P<marcatore>[^=]+?)\s*===|(?P<percorso>.+?))$"
)
#: `foo_test.go (check_test.go)`: alias in parentesi = nome da scrivere.
#: 09/10 go-palindrome-products g1 scatola 20261009-191535-3 riga 8: senza
#: questo, due candidati → path vuoto → fence check scartato → Dedalo ricrea
#: via shell e macina `go test`.
_PERCORSO_CON_ALIAS = re.compile(
    r"^\s*(?P<main>[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*)\s*"
    r"\((?P<alias>[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*)\)\s*$"
)
_ESTENSIONE_FILE_TESTO = re.compile(
    r"\.(?:py|c|cc|cpp|cxx|h|hh|hpp|hxx|go|rs|js|jsx|ts|tsx|java|"
    r"kt|kts|cs|rb|php|swift|m|mm|scala|sh|bash|zsh|fish|ps1|sql|"
    r"html|css|scss|sass|vue|svelte|md|json|yaml|yml|toml|txt)$",
    re.IGNORECASE,
)
_FILE_MARKDOWN = re.compile(r"[*`\"'“”‘’]*([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*)[*`\"'“”‘’]*")
_LINGUAGGI_SHELL = frozenset({
    "bash", "sh", "shell", "zsh", "fish", "console", "terminal", "powershell", "pwsh", "ps1", "cmd", "bat",
})
_SUFFISSI_SHELL = frozenset({".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd"})


def _comando_mostrato(apertura: str, percorso: str) -> bool:
    """Un blocco shell senza nome il cui file dedotto non e' uno script e' un comando mostrato, non un file."""
    lingua = apertura.strip().lstrip("`").split(maxsplit=1)
    return (bool(lingua) and lingua[0].casefold() in _LINGUAGGI_SHELL
            and Path(percorso).suffix.casefold() not in _SUFFISSI_SHELL)


_SPORCIZIA_PERCORSO_TESTO = str.maketrans({segno: "" for segno in "*`\"'“”‘’"})


def _suggerisci_testcheck_go(cwd: Path, comando: str) -> str:
    """09/10 go-palindrome-products g2 -3 riga 12→14: `func Check` + avviso
    generico → Dedalo macinava ls/cat invece di rinominare in TestCheck."""
    if not _prova_propria(comando):
        return ""
    check = cwd / "check_test.go"
    if not check.is_file():
        return ""
    try:
        corpo = check.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    if re.search(r"func\s+Test\w*\s*\(", corpo):
        return ""
    if not re.search(r"func\s+Check\s*\(", corpo):
        return ""
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("dedalo.testcheck_go_suggerito")
    return (
        "In Go the test function must be named TestCheck "
        "(Test prefix); `func Check` is not run by `go test`.\n"
    )


def _avvisa_test_vuoti(testo: str, *, extra: str = "") -> str:
    """03/10: 139 scatole su 896 con un'esecuzione di test vuota, e in 55 Ciclope
    poi approvava («i test passano»). Zero test eseguiti non provano niente.

    Come `_prova_test_assenti`: se l'uscita mostra gia' test eseguiti, non
    avvisare (altrimenti Gradle con risorse NO-SOURCE + fail reali mentisce).
    """
    if _TEST_VUOTI.search(testo) and not _TEST_ESEGUITI.search(testo):
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("dedalo.test_vuoti_avvisati")
        return ("⚠️ NO TESTS RUN: this output does not prove the code "
                "works.\n" + (extra or "") + testo)
    return testo


#: Comandi che leggono soltanto: non provano che il codice scritto funzioni.
#: Cache di dipendenze, di sola lettura: li' stanno i sorgenti delle librerie (24/11, giro 16: 25
#: rifiuti su `ls /go/pkg/mod`, `cat /root/go/pkg/mod/...`). Coppie (cartelle, prefissi di casa ammessi).
_CACHE_DIPENDENZE = (("go", "pkg", "mod"), (".cargo", "registry"), (".m2", "repository"))


#: Opzioni che seguono i symlink, per programma: lettere corte (e quelle che prendono un argomento,
#: dopo le quali il resto del gruppo non e' piu' un'opzione), nomi lunghi, parole di `find`.
_SEGUE_LINK = {
    "grep": ("R", "efmABCdD", ("dereference-recursive",)),
    "ls": ("LH", "wTI", ("dereference", "dereference-command-line", "dereference-command-line-symlink-to-dir")),
}
_FIND_SEGUE_LINK = frozenset({"-L", "-H", "-follow"})


def _opzione_che_segue_link(argomenti: list[str]) -> str:
    """La prima opzione di ``grep``/``ls``/``find`` che segue i symlink, o una stringa vuota.

    Serve nelle cache dipendenze, leggibili fuori progetto solo perche' `_esce` risolve i link
    del percorso dato: un link *dentro* la cache (`grep -R`, `find -L`) porterebbe a leggere altrove.
    ``grep -r`` non li segue, `find` e `ls` senza -L/-H nemmeno.
    """
    programma = argomenti[0]
    if programma == "find":
        return next((a for a in argomenti[1:] if a in _FIND_SEGUE_LINK), "")
    if programma not in _SEGUE_LINK:
        return ""
    corte, con_argomento, lunghe = _SEGUE_LINK[programma]
    for a in argomenti[1:]:
        if a == "--":
            break
        if a.startswith("--"):
            nome = a[2:].split("=", 1)[0]
            if nome and any(lunga.startswith(nome) for lunga in lunghe):
                return a
        elif a.startswith("-") and len(a) > 1:
            for lettera in a[1:]:
                if lettera in corte:
                    return a
                if lettera in con_argomento:
                    break
    return ""


def _in_cache_dipendenze(dove: Path) -> bool:
    """``dove`` (gia' risolto, quindi senza symlink che escono) sta in una cache di dipendenze.

    Prima della cache solo la radice, una casa (``/root``, ``/home/x``, quella dell'utente corrente)
    o un ``GOPATH``/``GOMODCACHE``/``CARGO_HOME`` esplicito: una cartella qualunque che si chiama
    ``go/pkg/mod`` altrove non vale.
    """
    parti = dove.parts[1:] if dove.root else ()
    case = {(), ("root",), tuple(Path(os.path.expanduser("~")).parts[1:])}
    for variabile, coda in (("GOMODCACHE", ""), ("GOPATH", "pkg/mod"), ("CARGO_HOME", "registry")):
        for valore in filter(None, os.environ.get(variabile, "").split(os.pathsep)):
            if base := Path(valore).expanduser().resolve():
                if dove.is_relative_to(base / coda if coda else base):
                    return True
    for cartelle in _CACHE_DIPENDENZE:
        n = len(cartelle)
        for i in range(len(parti) - n + 1):
            if parti[i:i + n] == cartelle:
                prima = parti[:i]
                if prima in case or (len(prima) == 2 and prima[0] == "home"):
                    return True
    return _in_python_installato(parti)


#: Dedalo was refused the installed dependency sources under
#: /opt/conda/envs/testbed/lib/python3.13/site-packages, which the bare agent reads freely.
_LIB_PYTHON = re.compile(r"python\d+(\.\d+)?t?")


def _in_python_installato(parti: tuple[str, ...]) -> bool:
    """An installed Python tree, under any prefix (/usr, /usr/local, /opt/conda/envs/x, a venv).

    ``lib[64]/pythonX.Y/...`` (stdlib, ``site-packages``, ``dist-packages``) and Windows
    ``Lib/site-packages``: the sources of the interpreter and of the libraries installed for it.
    """
    for i in range(1, len(parti)):
        if parti[i - 1] in ("lib", "lib64") and _LIB_PYTHON.fullmatch(parti[i]):
            return True
        if parti[i - 1].lower() == "lib" and parti[i].lower() == "site-packages":
            return True
    return False


_SOLO_LETTURA = {"cat", "ls", "head", "tail", "wc", "grep", "find"}
_GIT_LETTURA = {"status", "log", "diff", "branch"}
#: find ammesso solo in lettura: queste azioni scrivono/eseguono.
_FIND_AZIONI = frozenset({"-exec", "-execdir", "-delete", "-ok", "-okdir",
                          "-fprint", "-fprint0", "-fprintf", "-fls"})


def _indice_script_test_js(argv: list[str]) -> int | None:
    """Posizione dello script test, dopo eventuali filtri del package manager."""
    if not argv or argv[0] not in {"npm", "pnpm", "yarn"}:
        return None
    i = 1
    while i < len(argv):
        if argv[i] in {"--filter", "-F"} and i + 1 < len(argv):
            i += 2
        elif argv[i].startswith("--filter="):
            i += 1
        else:
            break
    if argv[i:i + 1] == ["run"]:
        i += 1
    if i < len(argv) and (argv[i] == "test" or argv[i].startswith("test:")):
        return i
    return None


def _runner_test_js(argv: list[str]) -> str:
    """Nome del runner npx gia' ammesso o del corrispondente percorso diretto."""
    if not argv:
        return ""
    if len(argv) >= 2 and argv[0] == "npx":
        return argv[1] if argv[1] in {"vitest", "jest", "mocha"} else ""
    parti = Path(argv[0]).parts
    if len(parti) >= 3 and parti[-3:-1] == ("node_modules", ".bin"):
        nome = parti[-1].removesuffix(".cmd")
        if nome in {"vitest", "jest", "mocha"}:
            return nome
    return ""


def _bin_test_js(argv: list[str], cwd: Path, root: Path) -> Path | None:
    """Risoluzione in sola lettura nello stesso backend/cwd del comando, mai sull'host."""
    nome = _runner_test_js(argv)
    if not nome:
        return None
    # Nessun interprete o accesso al filesystem host: anche le directory possono
    # essere symlink. Su Windows serve un backend POSIX; se manca, rifiuto chiuso.
    if not cwd.is_relative_to(root):
        return None
    if argv[0] == "npx":
        candidati = [d / "node_modules" / ".bin" / nome
                     for d in (cwd, *cwd.parents) if d.is_relative_to(root)]
    else:
        candidati = [cwd / argv[0]]
    try:
        for binario in candidati:
            if not binario.is_relative_to(root) or ".." in binario.relative_to(root).parts:
                continue
            esito = _esegui_figlio(["test", "-f", str(binario)], root,
                                  timeout=10, cartella=cwd)
            if esito.returncode != 0:
                continue
            if _target_test_js_in_progetto(binario, cwd, root):
                return binario
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return None


def _target_test_js_in_progetto(binario: Path, cwd: Path, root: Path) -> bool:
    """Segue ogni componente nel backend, con limite ai link e senza uscire dalla root."""
    corrente = root
    restanti = list(binario.relative_to(root).parts)
    link = 0
    while restanti:
        parte = restanti.pop(0)
        if parte == "..":
            if corrente == root:
                return False
            corrente = corrente.parent
            continue
        corrente = corrente / parte
        esito = _esegui_figlio(["readlink", str(corrente)], root,
                              timeout=10, cartella=cwd)
        if esito.returncode == 1:  # Componente ordinario, non un symlink.
            continue
        if esito.returncode != 0 or not esito.stdout.strip():
            return False
        link += 1
        if link >= 40:
            return False
        target = Path(esito.stdout.rstrip("\n"))
        if target.is_absolute():
            if not target.is_relative_to(root):
                return False
            corrente = root
            restanti[:0] = target.relative_to(root).parts
        else:
            corrente = corrente.parent
            restanti[:0] = target.parts
        # I .. si valutano DOPO i link precedenti, come fa il filesystem.
    return True


def _e_install_rete(comando: str) -> bool:
    """npm install/i/ci, yarn, pnpm, npx: rete vietata, messaggio mirato."""
    parole = _argomenti(comando)
    if not parole:
        return False
    if _indice_script_test_js(parole) is not None:
        return False
    if parole[0] in {"yarn", "pnpm", "npx"}:
        return True
    return parole[0] == "npm" and bool(parole[1:2]) and parole[1] in {"install", "i", "ci"}


def _e_lettura(comando: str) -> bool:
    if _e_ispezione_python(comando):
        return True
    parole = comando.split()
    if not parole:
        return True
    if parole[0] == "sed":
        return "-n" in parole[1:2]
    if parole[0] == "git":
        return parole[1:2] == [] or parole[1] in _GIT_LETTURA
    return parole[0] in _SOLO_LETTURA or parole[:2] == ["go", "env"]


def _e_ricerca_test(comando: str) -> bool:
    return _e_lettura(comando) and bool(_CERCA_TEST.search(comando))


def _stem_programma(parola: str) -> str:
    """Nome del programma senza path ne' estensione (.cmd/.bat su Windows)."""
    return Path(parola.replace("\\", "/")).stem


def _e_wrapper_java(parola: str) -> bool:
    """True per ./gradlew, ./mvnw e le forme Windows gradlew.bat / mvnw.cmd."""
    return _stem_programma(parola) in {"gradlew", "mvnw"}


def _e_test_runner(comando: str) -> bool:
    """Comandi che eseguono la suite: un'uscita vuota non chiede di inventare i test."""
    parole = _argomenti(comando)
    if not parole:
        return False
    if parole[0] == "pytest":
        return True
    if (_indice_script_test_js(parole) is not None
            or (parole[0] == "npx" and parole[1:2] in (["vitest"], ["jest"], ["mocha"]))):
        return True
    if parole[0] in {"go", "cargo", "gradle", "mvn"} and parole[1:2] == ["test"]:
        return True
    if _e_wrapper_java(parole[0]) and "test" in parole[1:]:
        return True
    return False


def _attesa_comando(comando: str) -> int:
    """Secondi concessi al comando: compilazioni e suite di test hanno il tempo di un build vero."""
    if not client_tools.protected():
        from kairos.core.daimon import tempo_residuo

        return tempo_residuo()
    if _e_test_runner(comando) or _e_solo_compilazione(comando):
        return _TIMEOUT_COMPILA_E_TESTA
    return _TIMEOUT_CMD


def _e_solo_compilazione(comando: str) -> bool:
    """Compila o controlla la sintassi senza eseguire: non e' una prova del comportamento.

    08/10 (l'admin): Dedalo che costruisce codice lo PROVA. Compilare e' il minimo che
    fa il motore da se'; non basta a dire «eseguito».
    """
    parole = _argomenti(comando)
    if not parole:
        return False
    if parole[0] in {"python", "python3"} and parole[1:3] == ["-m", "py_compile"]:
        return True
    if parole[0] == "node" and "--check" in parole[1:]:
        return True
    if parole[0] == "go" and parole[1:2] in (["build"], ["vet"]):
        return True
    if parole[0] == "cargo" and parole[1:2] in (["check"], ["build"]):
        return True
    if parole[0] in {"javac", "rustc"}:
        return True
    if parole[0] == "g++" and "-fsyntax-only" in parole:
        return True
    stem = _stem_programma(parole[0])
    if parole[0] == "gradle" or stem == "gradlew":
        return "compileJava" in parole[1:]
    return stem in {"mvn", "mvnw"} and parole[1:2] == ["compile"]


def _e_ispezione_python(comando: str) -> bool:
    """Riconosce import + stampa/ispezione dell'API senza invocare la soluzione.

    L'AST ammette solo import e un'ispezione, eventualmente stampata, oppure
    la stampa di nomi/attributi: niente chiamate alla soluzione o builtin ridefiniti.
    La gabbia e i controlli sui percorsi restano quelli di esegui_comando.
    """
    parole = _argomenti(comando)
    if len(parole) != 3 or parole[0] not in {"python", "python3"} or parole[1] != "-c":
        return False
    try:
        corpo = ast.parse(parole[2]).body
    except (SyntaxError, ValueError):
        return False
    importati: dict[str, str] = {}
    for istruzione in corpo[:-1]:
        if isinstance(istruzione, ast.Import):
            importati.update((a.asname or a.name.split(".")[0],
                              a.name if a.asname else a.name.split(".")[0])
                             for a in istruzione.names)
        elif isinstance(istruzione, ast.ImportFrom) and not istruzione.level:
            importati.update((a.asname or a.name, f"{istruzione.module}.{a.name}")
                             for a in istruzione.names)
        else:
            return False
    builtin = {"print", "dir", "vars", "help"}
    if not importati or (builtin | {"*"}).intersection(importati):
        return False
    if not isinstance(corpo[-1], ast.Expr):
        return False
    espressione = corpo[-1].value
    if (not isinstance(espressione, ast.Call)
            or len(espressione.args) != 1 or espressione.keywords):
        return False
    # print puo' mostrare direttamente il nome/attributo importato oppure
    # il risultato di UNA ispezione; gli ispettori valgono anche senza print.
    if isinstance(espressione.func, ast.Name) and espressione.func.id == "print":
        espressione = espressione.args[0]
    if isinstance(espressione, ast.Call):
        if len(espressione.args) != 1 or espressione.keywords:
            return False
        funzione = espressione.func
        if not (isinstance(funzione, ast.Name) and funzione.id in builtin - {"print"}):
            parti: list[str] = []
            while isinstance(funzione, ast.Attribute):
                parti.insert(0, funzione.attr)
                funzione = funzione.value
            if not isinstance(funzione, ast.Name):
                return False
            qualificato = ".".join([importati.get(funzione.id, ""), *parti])
            if qualificato not in {"inspect.signature", "inspect.getsource",
                                   "inspect.getmembers", "inspect.getdoc"}:
                return False
        espressione = espressione.args[0]
    while isinstance(espressione, ast.Attribute):
        espressione = espressione.value
    return isinstance(espressione, ast.Name) and espressione.id in importati


def _e_verifica_adhoc(comando: str) -> bool:
    """python -c / node -e: smoke del codice che il modello crede di aver scritto."""
    parole = _argomenti(comando)
    if len(parole) >= 2 and parole[0] in {"python", "python3"} and parole[1] == "-c":
        return not _e_ispezione_python(comando)
    if len(parole) >= 2 and parole[0] == "node" and parole[1] == "-e":
        return True
    return False


def _albero_pulito(p: Path) -> bool:
    """True se working tree e indice sono senza modifiche rispetto a HEAD.

    Usa il figlio grezzo: `_git`/`_run` sostituiscono stdout vuoto con
    `(exit 0, nessun output)`, che sembrerebbe «sporco».
    """
    out = _esegui_figlio(["git", "status", "--porcelain"], p)
    return not (out.stdout or "").strip() and out.returncode == 0


def _nessuna_scrittura_nel_turno(p: Path) -> bool:
    """True se il progetto e' identico alla testa di inizio turno, non solo a HEAD.

    i checkpoint committano le scritture, quindi un albero pulito
    rispetto a HEAD non prova che il turno non abbia scritto niente.
    """
    if not _albero_pulito(p):
        return False
    testa = teste_di_inizio_turno().get(p.name)
    if not testa:
        return True
    return _esegui_figlio(["git", "diff", "--quiet", testa, "HEAD", "--"], p).returncode == 0


def _nota_verifica_senza_scrittura(comando: str, p: Path) -> str:
    """Note for a python -c / node -e run when the turn has written nothing.

    Originally the refusal prevented a smoke test from exercising a stub while the code
    existed only in chat. But the refusal also hid the
    traceback of a reproduction on the original code, and the fix was written from
    memory. Running code changes nothing: the command runs, and the note states the
    fact the refusal carried — the output comes from the code on disk.
    """
    if not config.DEMIURGO_CORREGGE_DEDALO:
        return ""
    from kairos.core import guardia_uscita

    # Reproduction explicitly requires execution before the solution is written.
    if guardia_uscita.stato_estensioni().get("dedalo_riproduci"):
        return ""
    if not _e_verifica_adhoc(comando):
        return ""
    if not _nessuna_scrittura_nel_turno(p):
        return ""
    guardia_uscita.scatto("dedalo.verifica_senza_scrittura_annotata")
    return (
        "[nothing written to the project in this turn: the output below comes from the "
        "code currently on disk, not from code shown in chat]\n"
    )


_e_file_di_test = dedalo_esecuzioni.e_file_di_test


#: Runner: solo `-run Check` (non `-run "Foo|Check"`, che bypassava lo STOP
#: dopo runner vuoto — go-markdown T1 09/10, riga 28).
_RUN_CHECK = re.compile(r"(?:^|[\s\"'])-run(?:=|\s+)[\"']?check(?:[\"']|/|\s|$)", re.I)
#: 19/11: la guardia del 17/11 vuole il controllo scritto nel framework vero e
#: fatto girare col suo runner (`npm test -- check.test.js`, `pytest check_test.py`); senza questo il
#: runner sul file di prova cadeva nello STOP «tests are not available» e la guardia non si soddisfaceva.
_FILE_CHECK = re.compile(r"(?i)(?:^|[\s/\"'=])(?:test_)?check(?:[._](?:test|spec))?\.\w+(?=$|[\s\"'])")


def _prova_propria(testo: str) -> bool:
    """La prova che Dedalo scrive da se' (check_test.go, `go test -run Check`).

    08/10: in Go un `go run check.go` non compila nel pacchetto,
    serve un *_test.go; la guardia contro la ricostruzione dei test nascosti lo
    rifiutava, Dedalo non poteva mai provare e il Demiurgo rifaceva il lavoro due
    volte. Le prove col nome «check» sono sue: passano.

    09/10 go-markdown: «check» ovunque nel comando bastava; Dedalo faceva
    `-run \"TestRender|Check\"` dopo lo STOP, i TestRender casalinghi passavano
    e il Demiurgo diceva FATTO su un PASS che non era la prova propria.
    """
    t = (testo or "").strip()
    if not t:
        return False
    if _e_test_runner(t):
        return bool(_RUN_CHECK.search(t) or _FILE_CHECK.search(t))
    return "check" in t.casefold()


def _percorso_da_riga_file_in_testo(riga: str) -> str:
    candidato = (riga or "").strip()
    alias = _PERCORSO_CON_ALIAS.match(candidato)
    if alias:
        for chiave in ("alias", "main"):
            candidato_alias = alias.group(chiave)
            if _ESTENSIONE_FILE_TESTO.search(Path(candidato_alias).name):
                return candidato_alias
        return ""
    match = _PERCORSO_FILE_TESTO.match(candidato)
    percorso = ((match.group("marcatore") or match.group("percorso")) if match else "").strip()
    percorso_pulito = percorso.strip("*`\"'“”‘’").strip()
    # 18/10 cpp-strutture: «**dnd_character.h:**» (due punti dentro il grassetto) non
    # era un percorso: la bozza fresca perdeva il .h, la verifica falliva e la bozza giusta
    # veniva buttata. Con un nome solo, i due punti sono l'etichetta, non parte del nome.
    if percorso_pulito.endswith(":") and len(percorso_pulito.split()) == 1:
        percorso = percorso_pulito = percorso_pulito[:-1]
    if (
        not percorso_pulito
        or percorso_pulito.endswith(":")
        or "/" in percorso_pulito and not Path(percorso_pulito).suffix
        or not _ESTENSIONE_FILE_TESTO.search(Path(percorso_pulito).name)
    ):
        return ""
    return percorso


def _nome_da_prosa_plausibile(match: re.Match[str]) -> bool:
    """Un nome senza cartella preso dalla prosa e' un file solo se marcato o esistente.

    «an existing Vue.js project» nella
    richiesta era l'unico «nome di file» e un fence senza etichetta nasceva come file `Vue.js`
    nella radice. Un nome con cartella, in `code`/«virgolette»/**grassetto**, da solo su una riga (etichetta), o gia' presente
    in un progetto della gabbia resta un file; un nome nudo dentro una frase no.
    """
    percorso = match.group(1)
    if "/" in percorso:
        return True
    testo = match.group(0)
    if testo[:1] in "*`\"'“”‘’" or testo[-1:] in "*`\"'“”‘’":
        return True
    inizio = match.string.rfind("\n", 0, match.start()) + 1
    fine = match.string.find("\n", match.end())
    riga = match.string[inizio:fine if fine >= 0 else None].strip().strip(":-#*` ")
    if riga == percorso or len(riga.split()) == 1:
        return True
    try:
        return any((p / percorso).exists() for p in DEDALO_ROOT.iterdir() if p.is_dir())
    except OSError:
        return False


def _percorso_citato_da_riga_file_in_testo(riga: str) -> str:
    candidati = []
    for match in _FILE_MARKDOWN.finditer(riga or ""):
        percorso = match.group(1)
        if _nome_da_prosa_plausibile(match) and _ESTENSIONE_FILE_TESTO.search(Path(percorso).name):
            candidati.append(percorso)
    return candidati[0] if len(candidati) == 1 else ""


def _citati_assoluti_da_richiesta(richiesta: str) -> list[Path]:
    """Path assoluti nominati nella richiesta (gabbia: find fuori progetto).

    i `//` del sorgente finivano come Path('/') e
    aprivano find /usr. Inoltre `src/main/language/X` non deve diventare `/main/language/X`
    (findall greedy sul `/` di mezzo); solo token che iniziano con `/`.
    """
    citati: list[Path] = []
    # I percorsi tra virgolette possono contenere spazi; il drive appartiene
    # al token, non va perso estraendo solo lo slash dopo «C:».
    for m in re.finditer(
        r"""(?<![\w/\\:])(?:"((?:[A-Za-z]:[\\/]|/)[^"]+)"|'((?:[A-Za-z]:[\\/]|/)[^']+)'|((?:[A-Za-z]:[\\/]|/)[^\s'"`)]+))""",
        richiesta or "",
    ):
        x = next(g for g in m.groups() if g is not None)
        if x.startswith("//"):
            continue
        citato = Path(x).resolve()
        if citato != Path(citato.anchor):
            citati.append(citato)
    return citati


def _file_unico_dalla_richiesta(richiesta: str) -> str:
    candidati = []
    for match in _FILE_MARKDOWN.finditer(richiesta or ""):
        percorso = match.group(1)
        if _nome_da_prosa_plausibile(match) and _ESTENSIONE_FILE_TESTO.search(Path(percorso).name):
            candidati.append(percorso)
    unici = list(dict.fromkeys(candidati))
    # 20/10: l'errore del compilatore cita il file di test (`./x_test.go:127:17`) accanto
    # al sorgente da correggere: due nomi, nessun fallback, e la bozza senza percorso
    # veniva buttata. Il file di test non e' il bersaglio della scrittura.
    non_test = [u for u in unici if not _e_file_di_test(u)]
    unici = non_test or unici
    return unici[0] if len(unici) == 1 else ""


def _ha_blocchi_con_percorso_esplicito(righe: list[str]) -> bool:
    for i, riga in enumerate(righe):
        if not _APERTURA_FENCE.match(riga.strip("\n")):
            continue
        j = i - 1
        while j >= 0 and not righe[j].strip():
            j -= 1
        if j >= 0 and _percorso_da_riga_file_in_testo(righe[j]):
            return True
    return False


_CONSEGNA_NATIVA = re.compile(
    r'\[(?-i:CREATE_FILE\s+name)="([^"]+)"\](.*?)\[/(?-i:CREATE_FILE)\]',
    re.IGNORECASE | re.DOTALL,
)
# un file oltre la vista di un risultato
# non si poteva consegnare intero; il blocco di modifica dentro il fence va su `esegui_task(cerca=...)`.
_BLOCCO_MODIFICA = re.compile(
    r"^<{7} SEARCH[ \t]*\n(.*?)^={7}[ \t]*\n(.*?)^>{7} REPLACE[ \t]*$", re.DOTALL | re.MULTILINE,
)


def _contenuto_file_in_testo_valido(percorso: str, contenuto: str, richiesta: str) -> bool:
    """Le guardie sui contenuti valgono per ogni formato di consegna."""
    if (
        Path(percorso).suffix.lower() == ".go"
        and not _BLOCCO_MODIFICA.search(contenuto)
        and contenuto.strip()
        and not re.search(r"(?m)^package\s+\w+", contenuto)
    ):
        return False
    citazione = " ".join(contenuto.split())
    return not (len(citazione) >= 40 and citazione in " ".join((richiesta or "").split()))


def _riduce_un_sorgente(
    percorso: str, contenuto: str, *, progetto: Path | None = None, minimo: int = 0,
    contesto: str | None = None,
) -> tuple[int, int, str] | None:
    """(righe piene del sorgente, del contenuto, percorso relativo) se il contenuto lo porta sotto un terzo."""
    from kairos.extensions.tools.scrivi_codice import risolvi_percorso_file

    if progetto is None:
        destinazione = _progetto_per_file(percorso)
        if destinazione is None:
            return None
        progetto, percorso = DEDALO_ROOT / destinazione[0], destinazione[1]
    relativo = risolvi_percorso_file(progetto, percorso, contesto=contesto)
    if relativo is None:
        return None
    esistente = progetto / relativo
    if not esistente.is_file():
        return None
    righe = sum(1 for r in esistente.read_text(encoding="utf-8", errors="replace").splitlines() if r.strip())
    nuove = sum(1 for r in contenuto.splitlines() if r.strip())
    return (righe, nuove, relativo) if righe >= minimo and nuove * 3 < righe else None


# Top-level definitions only (column 0): nested methods and locals move freely inside a rewrite.
_DEFINIZIONE_TOP_LEVEL = re.compile(
    r"^(?:export[ \t]+(?:default[ \t]+)?)?(?:pub(?:\([^)]*\))?[ \t]+)?(?:async[ \t]+)?"
    r"(?:def|class|struct|enum|trait|interface|type|func(?:[ \t]*\([^)]*\))?|fn|function)[ \t]+(\w+)",
    re.MULTILINE,
)


def _definizioni_tolte_da_riscrittura(esistente: Path, contenuto: str) -> list[str]:
    """Top-level definitions of the file on disk that a whole-file write would drop.

    the final reply re-delivered a 675-line file truncated to 364 lines
    (11 top-level functions gone); it was saved and broke every import of the module.
    """
    if not esistente.is_file():
        return []
    prima = set(_DEFINIZIONE_TOP_LEVEL.findall(esistente.read_text(encoding="utf-8", errors="replace")))
    return sorted(prima - set(_DEFINIZIONE_TOP_LEVEL.findall(contenuto)))


def _file_in_testo(
    risposta: str, *, richiesta: str = "", file_forniti: str = "",
    blocchi_da_prosa: list[bool] | None = None,
) -> list[tuple[str, str]]:
    file: list[tuple[str, str]] = []
    # La testa comune insegna anche il marcatore nativo. Il suo corpo e' un
    # file intero, inclusi eventuali fence interni, non altri file da estrarre.
    fine = 0
    for consegna in _CONSEGNA_NATIVA.finditer(risposta or ""):
        prima = risposta[fine:consegna.start()]
        fence_aperto = False
        for riga in prima.splitlines():
            if fence_aperto:
                if _CHIUSURA_FENCE.match(riga):
                    fence_aperto = False
            elif _APERTURA_FENCE.match(riga):
                fence_aperto = True
        if fence_aperto:
            continue
        file.extend(_file_in_testo(prima, richiesta=richiesta, file_forniti=file_forniti,
                                   blocchi_da_prosa=blocchi_da_prosa))
        percorso, contenuto = consegna.group(1).strip(), consegna.group(2)
        if _contenuto_file_in_testo_valido(percorso, contenuto, richiesta):
            file.append((percorso, contenuto))
            if blocchi_da_prosa is not None:
                blocchi_da_prosa.append(False)
        else:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.blocco_nativo_scartato", percorso)
        fine = consegna.end()
    if fine:
        file.extend(_file_in_testo(risposta[fine:], richiesta=richiesta, file_forniti=file_forniti,
                                   blocchi_da_prosa=blocchi_da_prosa))
        return file
    righe = (risposta or "").splitlines(keepends=True)
    # I diagnostici possono citare file estranei al progetto. Per una bozza
    # senza etichetta conta il file realmente fornito al modello; la richiesta
    # intera resta disponibile alle guardie che scartano le citazioni.
    fallback_unico = _file_unico_dalla_richiesta(file_forniti or richiesta)
    ha_espliciti = _ha_blocchi_con_percorso_esplicito(righe)
    i = 0
    while i < len(righe):
        if not _APERTURA_FENCE.match(righe[i].strip("\n")):
            i += 1
            continue
        j = i - 1
        while j >= 0 and not righe[j].strip():
            j -= 1
        percorso = ""
        esplicito = False
        if j >= 0:
            percorso = _percorso_da_riga_file_in_testo(righe[j])
            esplicito = bool(percorso)
            if not percorso and not ha_espliciti:
                citati = []
                non_vuote = 0
                for indice in range(j, -1, -1):
                    if _CHIUSURA_FENCE.match(righe[indice].strip("\n")):
                        break
                    if not righe[indice].strip():
                        continue
                    non_vuote += 1
                    citato = _percorso_citato_da_riga_file_in_testo(righe[indice])
                    if citato:
                        citati.append(citato)
                    if non_vuote >= 8:
                        break
                unici = list(dict.fromkeys(citati))
                percorso = unici[0] if len(unici) == 1 else ""
        k = i + 1
        while k < len(righe) and not _CHIUSURA_FENCE.match(righe[k].strip("\n")):
            k += 1
        # Anche il nome puo' essere racchiuso in un fence proprio: e' un'etichetta
        # solo se contiene una singola riga-percorso e segue subito il blocco del
        # contenuto (salvo righe vuote). Le normali guardie restano comuni.
        if not percorso and k == i + 2 and (etichetta := _percorso_da_riga_file_in_testo(righe[i + 1])):
            successivo = k + 1
            while successivo < len(righe) and not righe[successivo].strip():
                successivo += 1
            if successivo < len(righe) and _APERTURA_FENCE.match(righe[successivo].strip("\n")):
                percorso = etichetta
                esplicito = True
                i = successivo
                k = i + 1
                while k < len(righe) and not _CHIUSURA_FENCE.match(righe[k].strip("\n")):
                    k += 1
                logger.debug("dedalo: fence name bound to the next block: %s", percorso)
        # 09/10 go-ledger g2 (scatola 20261009-174620-1 riga 59; T2 macina su
        # «path: check.go»): etichetta LLM «path: file.go» / «file: …» non e'
        # un nome di file — senza strip nasceva un file letterale con «:».
        # 09/10 go-octal g2 (scatola 20261009-185929-1 riga 8→12): formato external-task
        # «### File: octal.go» finiva come nome letterale → Go «invalid input
        # file name» e Dedalo macinava rm/git fino al Ciclope.
        # 13/10 go-paasio g1 (scatola 20261013-195410-1 chiamata 2): anche
        # «### Complete File: `example.go`» e «### time-conversion.cpp». Il nome e' la
        # sola parola dopo i due punti o dopo il titolo; «esegui_comando: cat X»
        # (comando narrato) non e' un nome e non deve sovrascrivere X.
        # ponytail: un nome di file con spazi si perde; servira' se Dedalo ne usa.
        if re.search(r"\s", (percorso or "").strip()):
            coda = percorso.rsplit(":", 1)[-1] if ":" in percorso else percorso.lstrip("#")
            parole = [p.strip("*`\"'“”‘’") for p in coda.split()]
            percorso = (
                parole[0]
                if len(parole) == 1 and _ESTENSIONE_FILE_TESTO.search(Path(parole[0]).name)
                else ""
            )
        # 08/10: l'esempio del formato di external-task e' «path/to/filename.js»; in 8
        # esercizi della notte Dedalo ha scritto proprio li' e il file vero restava
        # lo stub. Il prefisso dell'esempio non e' mai un percorso del progetto.
        if percorso.startswith("path/to/"):
            percorso = fallback_unico or percorso[len("path/to/"):]
        usato_fallback = False
        if not percorso and not ha_espliciti:
            percorso = fallback_unico
            usato_fallback = bool(percorso)
        if percorso and k < len(righe):
            contenuto = "".join(righe[i + 1:k])
            # 09/10 go-codifica del testo (scatola 20261009-154057-1 riga 10): un fence
            # ascii «1 2 / 3 4» senza path veniva salvato sul file unico della
            # richiesta via fallback_unico e corrompeva il sorgente.
            if usato_fallback and sum(1 for c in contenuto if c.isalpha()) < 3:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.fence_senza_percorso_scartato")
                i = k + 1 if k < len(righe) else i + 1
                continue
            # 09/10 go-hexadecimal (scatola 20261009-164009-3 riga 82): risposta
            # troncata con ```go\nfunc HandleErrors…```; il path arrivava dalla
            # citazione nel testo e spezzava hexadecimal.go (solo la funzione,
            # senza package) → al banco «expected 'package', found 'func'».
            # 09/10 go-paasio g1 (20261009-185128-1 r22+): fence .go vuoto per
            # svuotare un check.go duplicato — senza package ma intenzionale;
            # scartarlo faceva macinare mv/sed/git rm fino al Ciclope.
            # 12/10 java-palindrome-products (scatola 20261012-062239-3 riga 15): Dedalo cita
            # l'errore del compilatore in un blocco e il percorso nominato poco sopra lo
            # trasformava nel sorgente: soluzione sovrascritta dal testo dell'errore. Un
            # blocco che ricopia testo della richiesta e' una citazione, non un file.
            # ponytail: confronto a spazi compressi, sotto 40 caratteri non si decide.
            if not _contenuto_file_in_testo_valido(percorso, contenuto, richiesta):
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.blocco_citazione_scartato", percorso)
                i = k + 1 if k < len(righe) else i + 1
                continue
            # 19/11: un caso del check citato mentre ragiona («```\nX O X
            # ...```») finiva sul file unico e sostituiva 80 righe di soluzione. Un blocco senza nome che
            # riduce un sorgente a meno di un terzo e' una citazione (vuoto = svuotare apposta, resta).
            if (not esplicito and contenuto.strip() and not _BLOCCO_MODIFICA.search(contenuto)
                    and _riduce_un_sorgente(percorso, contenuto)):
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.blocco_riduce_sorgente_scartato", percorso)
                i = k + 1 if k < len(righe) else i + 1
                continue
            # 22/11: «```bash\ngrep ...```» senza nome finiva sul file citato in prosa (o sull'unico
            # nome della richiesta): il comando diventava il sorgente e faceva partire «never ran them».
            if not esplicito and _comando_mostrato(righe[i], percorso):
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.blocco_comando_mostrato_scartato", percorso)
                i = k + 1 if k < len(righe) else i + 1
                continue
            if usato_fallback and file_forniti:
                logger.info("dedalo: block without path bound to the given file %s", percorso)
            if blocchi_da_prosa is not None:
                blocchi_da_prosa.append(not esplicito)
            file.append((percorso, contenuto))
        i = k + 1 if k < len(righe) else i + 1
    return file


def _testo_del_turno(run_context) -> str | None:
    """Everything the turn has shown so far (request, tool output, replies); None without a run."""
    messaggi = getattr(run_context, "messages", None)
    if not messaggi:
        return None
    return "\n".join(str(getattr(m, "content", "") or "") for m in messaggi)


def _salva_file_in_testo_del_giro(run_context, progetto: str = "") -> str:
    """Salva i file che Dedalo ha scritto in testo nel messaggio che chiama un comando.

    08/10: con gli strumenti Dedalo scrive il file e nello stesso messaggio chiede
    di eseguirlo; senza questo passo il comando girava sullo stub.
    """
    if not getattr(config, "DEMIURGO_SCRIVE_PROMPT", False) or run_context is None:
        return ""
    messaggi = list(getattr(run_context, "messages", None) or [])
    richiesta = next(
        (str(getattr(m, "content", "") or "") for m in messaggi if getattr(m, "role", None) == "user"),
        "",
    )
    for messaggio in reversed(messaggi):
        if getattr(messaggio, "role", None) != "assistant":
            continue
        testo = str(getattr(messaggio, "content", "") or "")
        if "```" not in testo and "=== FILE:" not in testo:
            return ""
        # 23/11 (pod): il blocco non si applicava e l'esito si buttava; il comando
        # girava sul file vecchio e Dedalo ripeteva la stessa compilazione credendolo corretto.
        mancati = [
            f"- {esito.strip() if esito.startswith(file) else f'{file}: {esito.strip()}'}"
            for file, esito in _esiti_file_in_testo(testo, richiesta=richiesta, progetto_del_comando=progetto)
            if "PROPOSED CHANGES" not in esito
        ]
        if not mancati:
            return ""
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("dedalo.file_in_testo_non_applicato", mancati)
        return ("[NOT APPLIED: file blocks written in your message with this command were not saved:\n"
                + "\n".join(mancati)
                + "\nThe command output below is from the files as they are on disk.]\n\n")
    return ""


def _progetto_per_file(relativo: str) -> tuple[str, str] | None:
    pulito = (relativo or "").translate(_SPORCIZIA_PERCORSO_TESTO).strip().strip("/")
    if not pulito or any(segno in pulito for segno in "?[]{}"):
        return None
    rel = Path(pulito)
    parti = rel.parts
    if not parti:
        return None
    root = DEDALO_ROOT
    if len(parti) > 1 and (root / parti[0]).is_dir():
        return parti[0], Path(*parti[1:]).as_posix()
    if not root.is_dir():  # installazione nuova: la gabbia non esiste ancora
        return None
    progetti = [p for p in root.iterdir() if p.is_dir() and p.name != "__pycache__"]
    con_file = [p for p in progetti if (p / rel).exists()]
    if len(con_file) == 1:
        return con_file[0].name, rel.as_posix()
    if len(progetti) == 1:
        return progetti[0].name, rel.as_posix()
    return None


def _nel_progetto(progetto: str, relativo: str) -> tuple[str, str] | None:
    """(progetto, file) se `progetto` e' un progetto della gabbia e `relativo` un percorso pulito."""
    # 20/11 (pod): gabbia con piu' progetti, `check.py` nuovo senza destinazione mentre
    # il comando dello stesso messaggio nomina il progetto: il file non veniva mai scritto.
    pulito = (relativo or "").translate(_SPORCIZIA_PERCORSO_TESTO).strip().strip("/")
    cartella = (DEDALO_ROOT / progetto).resolve() if progetto else None
    if (cartella is not None and cartella.is_dir() and cartella.parent == DEDALO_ROOT.resolve()
            and pulito and ".." not in Path(pulito).parts and not any(segno in pulito for segno in "?[]{}")):
        return progetto, Path(pulito).as_posix()
    return None


def _progetto_della_richiesta(richiesta: str) -> str:
    """Il progetto della gabbia nominato col percorso assoluto nella richiesta, se e' uno solo."""
    radici = {DEDALO_ROOT.as_posix().rstrip("/"), DEDALO_ROOT.resolve().as_posix().rstrip("/")}
    nomi = {
        nome
        for radice in radici
        for nome in re.findall(re.escape(radice) + r"/([\w.+-]+)", (richiesta or "").replace("\\", "/"))
    }
    return nomi.pop() if len(nomi) == 1 else ""


def scrivi_file_in_testo(
    risposta: str, ctx: UserContext | None = None, *, richiesta: str = "", file_forniti: str = "",
    progetto_del_comando: str = "",
) -> str:
    """Scrive le consegne testuali (fence o marcatori nativi) riusando esegui_task."""
    if not client_tools.protected():
        return ""
    esiti = _esiti_file_in_testo(risposta, ctx, richiesta=richiesta, file_forniti=file_forniti,
                                 progetto_del_comando=progetto_del_comando)
    # 20/11 (pod): nessun blocco associabile (gabbia con piu' progetti) e i chiamanti
    # leggevano il messaggio d'errore come «gia' salvato»; al modello: «first draft, already saved».
    if all(e.startswith(_NON_ASSOCIABILE) for _, e in esiti):
        if esiti:
            logger.warning("dedalo: no file in the written text: %s", "; ".join(e for _, e in esiti))
        return ""
    return "\n\n".join(e for _, e in esiti)


_NON_ASSOCIABILE = "path not tied to a project"


def _esiti_file_in_testo(
    risposta: str, ctx: UserContext | None = None, *, richiesta: str = "", file_forniti: str = "",
    progetto_del_comando: str = "",
) -> list[tuple[str, str]]:
    """(file, esito di esegui_task) per ogni consegna testuale, nell'ordine in cui si applica."""
    # 08/10: the answer of a round with tools is the sum of its messages;
    # saving the old check.js again before the new one changed the diff and
    # code already checked showed up as «never run».
    blocchi_da_prosa: list[bool] = []
    trovati = _file_in_testo(risposta, richiesta=richiesta, file_forniti=file_forniti,
                            blocchi_da_prosa=blocchi_da_prosa)
    # Un file intero vale nell'ultima versione; i blocchi di modifica si applicano tutti, in ordine.
    ultimo = {p: i for i, (p, c) in enumerate(trovati) if not _BLOCCO_MODIFICA.search(c)}
    blocchi = [(p, c, blocchi_da_prosa[i]) for i, (p, c) in enumerate(trovati) if ultimo.get(p, i) == i]
    if not blocchi:
        return []
    strumenti = {t.__name__: t for t in _tools(ctx or UserContext(user_id="dedalo"), richiesta)}
    esegui_task = strumenti["execute_task"]
    esiti: list[tuple[str, str]] = []
    # 20/11 pod (40 progetti): primo giro senza comandi, `src/lib.rs` in ogni progetto della
    # gabbia: senza il progetto nominato dalla richiesta il giro andava perso («percorso non associabile»).
    progetto_noto = progetto_del_comando or _progetto_della_richiesta(richiesta)
    for percorso, contenuto, da_prosa in blocchi:
        destinazione = _progetto_per_file(percorso) or _nel_progetto(progetto_noto, percorso)
        if destinazione is None:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.file_in_testo_non_associabile", percorso)
            esiti.append((percorso, f"{_NON_ASSOCIABILE}: {percorso}"))
            continue
        progetto, file = destinazione
        if da_prosa:
            from kairos.extensions.tools.scrivi_codice import risolvi_percorso_file

            risolto = risolvi_percorso_file(DEDALO_ROOT / progetto, file, da_prosa=True)
            if risolto is None:
                esiti.append((file, f"path rejected: '{file}' inferred from prose does not identify "
                                   "a unique project file. Provide its exact project-relative path."))
                continue
            file = risolto
        modifiche = _BLOCCO_MODIFICA.findall(contenuto)
        for cerca, nuovo in modifiche or [("", contenuto)]:
            if modifiche and not cerca.strip():
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.blocco_modifica_search_vuoto", file)
                esiti.append((file, f"{file}: not changed, the SEARCH part of the edit block is empty: "
                                    "copy there the current lines to replace."))
                continue
            try:
                esiti.append((file, esegui_task(
                    progetto,
                    istruzioni=f"scrittura file in testo: {file}",
                    file=file,
                    contenuto=nuovo,
                    cerca=cerca,
                )))
            except StopAgentRun as fermo:
                # Fuori dal giro degli strumenti nessuno lo raccoglie: e' solo l'esito di questo file.
                esiti.append((file, str(fermo)))
    return esiti


def _runner_gia_assente(ctx: UserContext, p: Path) -> bool:
    """True se un runner ha gia' dimostrato che in gabbia non ci sono test.

    ponytail: solo sotto l'interruttore R13. In produzione un utente puo' chiedere
    «scrivi i test e falli girare»: dopo il primo runner vuoto queste guardie gli
    rifiuterebbero i file di test e il rilancio. Prima di accendere R13 per gli
    utenti serve sapere dalla richiesta se i test vanno scritti.
    """
    if not config.DEMIURGO_CORREGGE_DEDALO:
        return False
    return any(_e_test_runner(x) for x in _prove_test_assenti(ctx, p))


def _prova_test_assenti(comando: str, esito: str) -> bool:
    if _TEST_VUOTI.search(esito):
        return not _TEST_ESEGUITI.search(esito)
    return _e_ricerca_test(comando) and bool(_TEST_ASSENTI.search(esito))


def _ricerca_test_trovata(comando: str, esito: str) -> bool:
    return (
        _e_ricerca_test(comando)
        and bool(esito.strip())
        and "no output" not in esito
        and not _prova_test_assenti(comando, esito)
    )


def _prove_test_assenti(ctx: UserContext, p: Path) -> list[str]:
    prove = ctx.extra.setdefault("dedalo_test_assenti", {})
    return prove.setdefault(str(p.resolve()), [])


def _registra_test_assenti(ctx: UserContext, p: Path, comando: str, esito: str) -> None:
    if not _prova_test_assenti(comando, esito):
        return
    # 09/10 go-octal g1 riga 20→22: `go test -run Check` vuoto (nome Test*
    # sbagliato) non deve finire in dedalo_test_assenti. Altrimenti
    # `_runner_gia_assente` diventa True e blocca i runner successivi
    # (es. `-run TestParseOctal`) con STOP «gia' verificato» senza eseguirli.
    # Stesso confine del go-ledger T2: la prova propria vuota avvisa, non
    # dichiara i test assenti.
    if _prova_propria(comando):
        return
    prova = limita_argomenti(" ".join(comando.split()))
    prove = _prove_test_assenti(ctx, p)
    if prova not in prove:
        prove.append(prova)


def _nota_test_scritti_da_te(p: Path, comando: str) -> str:
    """Un verde che include test scritti da Dedalo stesso dice solo cio' che Dedalo aveva assunto.

    19/10 go-markdown: i test veri non erano nella gabbia, Dedalo ne scrisse di
    suoi (`*italic*` dove il codice originale usava `_`) e al giro dopo, con
    l'uscita dei test veri rossa nella richiesta, il suo `go test` verde gli
    bastava per dire «tutti passano». Il registro di scrivi_file sa quali file
    ha creato lui: il fatto lo diciamo accanto all'esito.
    """
    if not _e_test_runner(comando) or _prova_propria(comando):
        return ""
    registro = p / ".git" / "kairos_dedalo_creati"
    if not registro.is_file():
        return ""
    suoi = sorted(
        r for r in dict.fromkeys(registro.read_text(encoding="utf-8").split())
        if _e_file_di_test(r) and not _prova_propria(r) and (p / r).is_file()
    )
    if not suoi:
        return ""
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("dedalo.nota_test_scritti_da_te")
    return (f"\nNOTE: this run includes {', '.join(suoi)}, written by you in this project; "
            "it is not the project's own test. A pass here shows the code matches what you "
            "assumed when writing it, not what the project or the request expects. "
            "Expected values quoted in the request are the reference.")


#: 17/11, regola 6: l'errore vero fallisce in un file della soluzione che contiene prove: le ha scritte lui.
NOTA_PROVE_NEL_SORGENTE = (
    "The failing test in the error output is one you wrote inside the solution file, not an official "
    "test. Remove your own tests and debug output from the solution files, and re-check the code "
    "against the cases the error output and the instructions give."
)
_LUOGO_DEL_FALLIMENTO = re.compile(
    r"(?<![\w./\\-])((?:[\w.-]+[/\\])*[\w.-]+\.(?:rs|py|go|java|kt|js|jsx|mjs|ts|tsx|c|cc|cpp|h|hpp|rb|php|cs)):\d+"
)
_PROVE_NEL_FILE = re.compile(
    r"#\[cfg\(test\)\]|#\[test\]|^\s*def test_|^\s*class Test|^\s*func Test\w|@Test\b|"
    r"^\s*(?:it|test|describe)\(",
    re.M,
)


def _nota_prove_nel_sorgente(richiesta: str, p: Path) -> str:
    """Se l'errore vero fallisce in un file della soluzione che contiene prove, quelle prove sono sue.

    17/11: Dedalo scrisse un `mod tests` in `src/lib.rs` con un'attesa sbagliata;
    cargo si fermo' sul suo test e i veri non girarono, ma al secondo tentativo il modello non
    riconosceva come proprio il test che falliva. Segnale: il luogo `file:riga` dell'errore e' un
    file del progetto, non di test per nome, che dichiara test al suo interno. Si rivaluta sul
    disco a ogni scrittura: tolte le prove, tace da solo.
    """
    radice = p.resolve()
    for percorso in dict.fromkeys(_LUOGO_DEL_FALLIMENTO.findall(richiesta or "")):
        f = (radice / percorso.replace("\\", "/")).resolve()
        if not (f.is_relative_to(radice) and f.is_file()
                and not _e_file_di_test(f.relative_to(radice).as_posix())):
            continue
        try:
            testo = f.read_text(encoding="utf-8", errors="replace")
        except PermissionError:
            logger.warning("Checks in the source not readable: %s", f)
            continue
        if _PROVE_NEL_FILE.search(testo):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.nota_prove_nel_sorgente")
            return "\n\n" + NOTA_PROVE_NEL_SORGENTE
    return ""


def _stop_test_assenti(motivo: str, esito: str = "") -> str:
    """Messaggio unico: niente ricerca/ricostruzione di test fuori dalla gabbia."""
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("dedalo.stop_test_assenti", motivo)
    corpo = (
        "STOP: tests are not available in the sandbox "
        f"({motivo}). Do not keep searching for or rebuilding them, and do NOT re-run "
        "the same test command. The code is still unchecked: the examples quoted in the "
        "request are the reference, so check the code against them with a check of your "
        "own (Go: check_test.go with func TestCheck, then `go test -run Check`) before "
        "you close. If you cannot, close with «written, not verified»."
    )
    if not esito:
        return corpo
    return corpo + "\n" + _avvisa_test_vuoti(esito)


# 01/12 P1: risoluzione plugin/dipendenze fallita offline ≠ errore del codice.
# Stesso spirito di `_RETE_ASSENTE` in router_engine e del rifiuto «Installing from
# the network is not allowed» in whitelist: qui il comando e' gia' girato.
# 05/12 P7: a Go module downloaded offline fails citing the file that imports it
# (`a.go:3:2: mod@v1.2.3: Get "https://…": dial tcp …`): it is the environment, not a compiler location.
# Only inside a download: a project test that cannot reach a service is still the project's failure.
# 05/12 replay: with GOPROXY=off Go writes `common/url.go:35:2: module lookup disabled
# by GOPROXY=off`, without `mod@v…` in front: that form is the environment too.
_DOWNLOAD_FALLITO = re.compile(
    r'@v\d[^\s:]*: Get "https?://[^"]*": |module lookup disabled by GOPROXY=off'
)
_ERR_AMBIENTE_BUILD = re.compile(
    r"PluginResolutionException|DependencyResolutionException|"
    r"Could not transfer artifact|Cannot access central .* offline|"
    r"Cannot find module|ERR_MODULE_NOT_FOUND|missing go\.sum entry|"
    r"failed to download|" + _DOWNLOAD_FALLITO.pattern
)
# Luogo da compilatore (Java `File.java:[12,5]`, o `file.ext:riga[:col]`).
# Non matcha host:porta (repo.maven…:443) ne' coordinate Maven senza estensione sorgente.
_LUOGO_COMPILATORE = re.compile(
    r"(?i)\S+\.\w+:\[\d+(?:,\d+)?\]|"
    r"\b\S+\.(?:java|kt|kts|go|rs|c|cc|cpp|cxx|h|hpp|py|js|jsx|ts|tsx):\d+(?::\d+)?"
)
_AVVISO_AMBIENTE = (
    "ENVIRONMENT, NOT YOUR CODE: the build tool could not get its own plugins or "
    "dependencies here (offline). This output says nothing about your edit. Do not "
    "change build files (pom.xml, build.gradle, package.json, go.mod, Cargo.toml) "
    "to get past it. Check the edit with what does run here: compile only the files "
    "you changed if a compiler is available, otherwise re-read the changed lines "
    "and say «not compiled» in the result."
)


def _con_avviso_ambiente(esito: str) -> str:
    """Prefissa l'uscita se e' un fallimento d'impianto, non del codice modificato."""
    if not esito or not _ERR_AMBIENTE_BUILD.search(esito):
        return esito
    if any(_LUOGO_COMPILATORE.search(riga) and not _DOWNLOAD_FALLITO.search(riga)
           for riga in esito.splitlines()):
        return esito
    if esito.startswith("ENVIRONMENT, NOT YOUR CODE:"):
        return esito
    return _AVVISO_AMBIENTE + "\n" + esito


def _esito_o_stop(ctx: UserContext, p: Path, comando: str, esito: str) -> str:
    """Dalla terza ricerca di test che torna vuota, al posto dell'esito lo STOP.

    Un runner (go test, pytest, …) che non esegue niente ferma subito: altrimenti
    il modello inventa file di prova e li annulla in loop (06/10).
    Il comando gira comunque: se i test ci sono (progetto vero), l'esito passa.
    """
    esito = _con_avviso_ambiente(esito)
    gia_viste = len(_prove_test_assenti(ctx, p))
    vuoto = _prova_test_assenti(comando, esito)
    _registra_test_assenti(ctx, p, comando, esito)
    if _ricerca_test_trovata(comando, esito):
        _prove_test_assenti(ctx, p).clear()
    # 09/10 go-ledger T2: STOP su `go test -run Check` vuoto (nome Test* sbagliato)
    # contraddiceva il contratto della prova propria. Come in 1274, la prova
    # «check» passa: resta solo l'avviso NESSUN TEST ESEGUITO (+ hint TestCheck).
    if (
        vuoto
        and _e_test_runner(comando)
        and not _prova_propria(comando)
        and config.DEMIURGO_CORREGGE_DEDALO
    ):
        return _stop_test_assenti("no tests run", esito)
    extra = _suggerisci_testcheck_go(p, comando) if vuoto else ""
    if gia_viste < 2 or not (_e_ricerca_test(comando) and vuoto):
        return _avvisa_test_vuoti(esito, extra=extra) + _nota_test_scritti_da_te(p, comando)
    # 10/10 java-connect g1 -3 riga 111→119: elencare i comandi in
    # `prove: cat …; ./gradlew …` faceva ritentare Dedalo quelle path.
    # Contiamo le ricerche; i comandi restano solo in ctx (motore).
    n = len(_prove_test_assenti(ctx, p))
    return _stop_test_assenti(f"{n} empty searches")


def _testo_esecuzione(
    out: subprocess.CompletedProcess[str], filtri: tuple[_Filtro, ...] = (),
) -> str:
    """Dà precedenza a stderr se il processo fallisce, conservando i due flussi.

    Il tetto dei tool tiene testa e coda: i banner su stdout altrimenti
    spingono il diagnostico nel mezzo che viene omesso. Non deduciamo la
    gravità dalle parole del programma: decide il suo codice di uscita.
    """
    flusso = next((arg for nome, arg in filtri if nome == "flusso"), "")
    pipe = any(nome not in ("ripiego", "flusso") for nome, _ in filtri)
    stderr = "" if flusso == "nascondi" else out.stderr
    if not pipe:
        flussi = (stderr, out.stdout) if out.returncode else (out.stdout, stderr)
        testo = "\n".join(pezzo.rstrip("\n") for pezzo in flussi if pezzo)
    else:
        # Come la shell: la pipe riceve solo lo stdout (cargo scrive l'avanzamento su stderr e i
        # risultati su stdout). Con `2>&1` entra anche lo stderr, prima dello stdout; altrimenti lo
        # stderr resta fuori dal filtro e si mostra dopo, separato.
        if flusso == "unisci":
            dentro = stderr + ("\n" if stderr and not stderr.endswith("\n") else "") + out.stdout
            stderr = ""
        else:
            dentro = out.stdout
        testo = "\n".join(pezzo for pezzo in (_ritaglia(dentro, filtri).rstrip("\n"), stderr) if pezzo)
    ripiego = next((arg for nome, arg in filtri if nome == "ripiego"), None)
    if ripiego is None:
        return testo.strip() or f"(exit {out.returncode}, no output)"
    # `cmd || echo X` / `cmd || true`: il codice di uscita e' quello del ripiego, cioe' 0.
    if out.returncode and ripiego:
        testo = f"{testo.strip()}\n{ripiego}"
    return testo.strip() or "(exit 0, no output)"


def _run(
    cmd: list[str],
    cwd: Path,
    timeout: int = _TIMEOUT_CMD,
    *,
    origine: str = "gabbia",
    filtri: tuple[_Filtro, ...] = (),
    cartella: Path | None = None,
) -> str:
    return _testo_esecuzione(_esegui_figlio(cmd, cwd, timeout, origine=origine, cartella=cartella), filtri)


_HEADER_MANCANTE = re.compile(r"fatal error: ([\w./+-]+\.(?:h|hh|hpp|hxx)): No such file or directory")
_CARTELLE_INCLUDE = ("/usr/include", "/usr/local/include")


def _header_con_lo_stesso_nome(uscita: str, immagine: str = "") -> str:
    """Per un header non trovato, i file con lo stesso nome nei percorsi di sistema.

    13/10 notte, cpp-time-conversion: `#include <boost/posix_time/posix_time.hpp>` non
    esiste, il vero e' `boost/date_time/posix_time/posix_time.hpp`. Dedalo, il
    Ciclope e il Demiurgo leggevano «No such file» come «Boost non installato» e
    abbandonavano Boost (che i test usano). Il fatto lo trova il codice.
    """
    mancanti = list(dict.fromkeys(_HEADER_MANCANTE.findall(uscita or "")))[:3]
    righe = []
    for header in mancanti:
        nome = Path(header).name
        if immagine:
            trovati = _esegui_figlio(
                ["docker", "run", "--rm", immagine, "find", *_CARTELLE_INCLUDE, "-name", nome],
                Path.cwd(), 60,
            ).stdout.splitlines()
        else:
            trovati = [f for d in _CARTELLE_INCLUDE if Path(d).is_dir() for f in Path(d).rglob(nome)]
        # Docker restituisce percorsi POSIX anche se l'host e' Windows.
        tipo = PurePosixPath if immagine else Path
        relativi = sorted({
            tipo(t).relative_to(tipo(d)).as_posix()
            for t in trovati for d in _CARTELLE_INCLUDE
            if tipo(t).is_relative_to(tipo(d))
        })[:5]
        righe.append(f"{header} -> " + (", ".join(relativi) if relativi else "none"))
    if not righe:
        return ""
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("dedalo.header_non_trovato")
    return ("\n[engine] header not found; files with the same name in the system include paths: "
            + "; ".join(righe))


def _progetto_simile(nome: str, anche_se_solo: bool = False) -> Path | None:
    """Il progetto della gabbia a cui il nome sbagliato si riferisce, se e' uno solo.

    08/10: 40 comandi su «allergies» invece del progetto vero. Un solo
    progetto che contiene quel nome = e' quello (R8). 08/10, due passi: nel nome finiva il
    comando («compile_check», «ls»); con un solo progetto nella gabbia (`anche_se_solo`,
    solo per i comandi di lettura: chi scrive puo' volerne uno nuovo) non c'e' niente da
    indovinare. 18/10: esegui_task with the bare exercise name created an empty
    project next to the real «cpp-<exercise>-uscita» one and the work ended up outside it.
    """
    progetti = [d for d in DEDALO_ROOT.iterdir() if d.is_dir()] if DEDALO_ROOT.is_dir() else []
    chiave = nome.strip("/").casefold()
    simili = [d for d in progetti if chiave and chiave in d.name.casefold()]
    if not simili and anche_se_solo and len(progetti) == 1:
        simili = progetti
    return simili[0] if len(simili) == 1 else None


def _git(args: list[str], cwd: Path, *, origine: str = "gabbia") -> str:
    return _run(["git", *args], cwd, origine=origine)


def testa_progetto(nome: str) -> str:
    """Checkpoint adesso e il suo commit: il punto a cui riportare il progetto.

    18/10: scrivere piu' file in testo fa un checkpoint per file,
    e quello del secondo commitava il primo: l'annullo lasciava meta' stesura.
    """
    nome, p, _ = _applica_destinazione(nome, _safe_path(nome))
    _checkpoint(p)
    return _git(["rev-parse", "HEAD"], p).strip()


def _testa_verificata(path: Path) -> str:
    """Snapshot dei file provati senza consumare il diff o spostare HEAD.

    Un indice separato include i nuovi file e rispetta le esclusioni della
    gabbia. Resta nei metadati Git: non tocca l'indice usato dal lavoratore.
    """
    _escludi_generati(path)
    env = os.environ.copy()
    env["GIT_INDEX_FILE"] = str(path / ".git" / "kairos_verifica_index")
    def git(args: list[str]) -> str:
        out = subprocess.run(["git", *_identita_git(path), *args], cwd=path,
                             env=env, text=True, encoding="utf-8", errors="replace",
                             capture_output=True, timeout=30, check=True)
        return out.stdout.strip()

    git(["read-tree", "HEAD"])
    git(["add", "-A"])
    albero = git(["write-tree"])
    return git(["commit-tree", albero, "-p", "HEAD", "-m", "versione verificata (kairos-dedalo)"])


def _testa_minima_per_ripristino(path: Path, richiesta: str) -> str:
    """A green suite sets a floor for later attempt restores."""
    iniziale = teste_di_inizio_turno().get(path.name)
    if richiesta == iniziale:
        return richiesta  # Restoring the original remains declared by delivery.
    eventi = dedalo_esecuzioni._eventi_del_turno(traccia_gusci.identita_turno())
    ultima = next((e for e in reversed(eventi)
                   if (Path(e["gabbia"]) / e["cwd"]).resolve() == path.resolve()
                   and e.get("testa") and e.get("test") and not e.get("a_ritroso")
                   and e.get("verifica") == "esecuzione" and e.get("passati", 0)
                   and dedalo_esecuzioni._verde(e)
                   and dedalo_esecuzioni.misura_verificata(e) is not None), None)
    if not ultima or richiesta == ultima["testa"]:
        return richiesta
    # Two verifications without an intermediate checkpoint produce sibling commits:
    # for those, execution order wins, not Git ancestry.
    if any(e.get("testa") == richiesta for e in eventi[:eventi.index(ultima)]):
        return ultima["testa"]
    # Verified snapshots do not move HEAD: a later checkpoint is
    # a descendant of their parent, while the parent itself precedes them.
    genitore = _esegui_figlio(["git", "rev-parse", ultima["testa"] + "^"], path)
    if genitore.returncode == 0:
        base = genitore.stdout.strip()
        successiva = _esegui_figlio(["git", "merge-base", "--is-ancestor", base, richiesta], path)
        if richiesta != base and successiva.returncode == 0:
            return richiesta
    return ultima["testa"]


def riporta_a_testa(nome: str, testa: str) -> None:
    _, p, _ = _applica_destinazione(nome, _safe_path(nome))
    if _esegui_figlio(["git", "cat-file", "-e", f"{testa}^{{commit}}"], p).returncode != 0:
        raise ValueError(f'Checkpoint unavailable for project {nome}: {testa}')
    testa = _testa_minima_per_ripristino(p, testa)
    from kairos.core import guardia_uscita
    rejected = guardia_uscita.stato_estensioni().get("rejected_delivery_heads", set())
    if (str(p.resolve()), testa) in rejected:
        raise ValueError(f"Checkpoint rejected by final check for project {nome}: {testa}")
    guardia_uscita.scatto("dedalo.riporta_a_testa", testa)
    # Prima di sostituire o togliere file, conserva i byte fuori dalla consegna.
    # -z gestisce anche spazi e newline nei nomi; il cestino e' escluso da Git.
    cambiati = _esegui_figlio(["git", "diff", "--name-only", "-z", testa], p).stdout.split("\0")
    nuovi = _esegui_figlio(["git", "ls-files", "--others", "--exclude-standard", "-z"], p).stdout.split("\0")
    cestino = p / ".cestino_dedalo" / str(time.time_ns())
    for relativo in dict.fromkeys(cambiati + nuovi):
        if not relativo:
            continue
        file = p / relativo
        if file.is_file() or file.is_symlink() or file.is_dir():
            destinazione = cestino / relativo
            destinazione.parent.mkdir(parents=True, exist_ok=True)
            file.rename(destinazione)
    creati = dedalo_esecuzioni._creati_da_dedalo(p)
    tocca_soluzione = any(r and not dedalo_esecuzioni.e_scarto_di_prova(cestino, r, creati)
                          and not dedalo_esecuzioni.e_scarto_di_prova(p, r, creati)
                          for r in cambiati + nuovi)
    _git(["reset", "--hard", "-q", testa], p)
    if tocca_soluzione:
        dedalo_esecuzioni.ricorda_ripristino(p)
    # 18/11: lo snapshot di un giro migliorato contiene gia' la soluzione di questo
    # turno; tornarci non e' «codice invariato» e il rosso riprodotto prima resta la prova.
    inizio = teste_di_inizio_turno().get(p.name)
    alberi = {_git(["rev-parse", f"{t}^{{tree}}"], p).strip() for t in (inizio, testa)} if inizio else set()
    if len(alberi) == 2 and any(
        not dedalo_esecuzioni.e_scarto_di_prova(p, f, creati)
        for f in _git(["diff", "--name-only", inizio, testa], p).splitlines()
    ):
        return
    # Codice di nuovo invariato: un nuovo giro, il controllo va riprodotto da capo.
    from kairos.core import guardia_uscita

    stato, chiave = guardia_uscita.stato_estensioni(), str(p.resolve())
    stato.get("dedalo_scritture", set()).discard(chiave)
    # Il rifiuto «scrivi prima un controllo» vale UNA volta per progetto e turno: non si azzera qui
    # (27 rifiuti, uno a ogni ritorno allo snapshot).
    stato.get("dedalo_scritture_controllo", {}).pop(chiave, None)
    giri = stato.setdefault("dedalo_giro", {})
    giri[chiave] = giri.get(chiave, 0) + 1


_EMPTY_DIFF = hashlib.sha256(b"").hexdigest()


def _riscrittura_identica(ctx: UserContext, file: str) -> str:
    """Stesso contenuto riscritto: la prima volta si dice cosa fare, la seconda si chiude.

    16/11: «unchanged» una decina di volte di fila; Dedalo continuava a riscrivere
    lo stesso file, e al terzo giro il Ciclope diceva gira_a_vuoto a ~18.000 token per volta.
    """
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("dedalo.riscrittura_identica", file)
    contate = ctx.extra.setdefault("dedalo_riscritture_identiche", {})
    contate[file] = contate.get(file, 0) + 1
    if contate[file] >= 2:
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("dedalo.riscrittura_identica_ferma_corsa", file)
        ferma_corsa(f"{MOTIVO_RISCRITTURA_IDENTICA}: {file}")
    return (f"unchanged: {file} (same content already in the project). Do not write it again: "
            "run the check with run_command, or close with the SUMMARY.")


def _scarti_staged(p: Path) -> list[str]:
    """Pathspec che tolgono dal diff staged cio' che Dedalo ha prodotto solo per provare.

    16/11: il diff «cambiato» era solo il suo test_crypto.cpp, il binario e
    `.cestino_dedalo`; Dedalo leggeva STOP, faceva annulla_ultimo e rifaceva tutto (4 volte).
    """
    nomi = _git(["diff", "--cached", "--name-only", "--no-renames"], p, origine="gabbia").splitlines()
    creati = dedalo_esecuzioni._creati_da_dedalo(p)
    scarti = [n for n in nomi if n.strip() and dedalo_esecuzioni.e_scarto_di_prova(p, n.strip(), creati)]
    return [f":(exclude,literal){n}" for n in (".cestino_dedalo", *scarti)]


def _staged_hash(p: Path, escludi: Sequence[str] = ()) -> str:
    """Hash del diff staged COMPLETO (non troncato come _run): lega il diff mostrato
    all'utente a quello che conferma_lavoro committerà davvero."""
    out = _esegui_figlio(["git", "diff", "--cached", *(["--", ".", *escludi] if escludi else [])], p)
    return hashlib.sha256((out.stdout or "").encode()).hexdigest()


def _comando_verifica(p: Path) -> str | None:
    """Comando di compile/check dai file staged. None = niente da verificare qui.

    06/10: dopo esegui_task Dedalo chiudeva senza `go build`
    (variabile inutilizzata → build fail al banco, secondo turno da 26 chiamate).
    Il codice verifica il fatto; il modello non deve indovinare se il compilatore
    c'e'. Solo check veloci (build/check), mai i test runner (gabbia senza test).
    """
    if not config.DEMIURGO_CORREGGE_DEDALO:  # ponytail: sotto R13 finche' non si promuove
        return None
    staged = [
        n.strip()
        for n in _git(["diff", "--cached", "--name-only"], p).splitlines()
        if n.strip()
    ]
    if any(n.endswith(".go") for n in staged) and (p / "go.mod").exists():
        return "go build ./..."
    if any(n.endswith(".rs") for n in staged) and (p / "Cargo.toml").exists():
        return "cargo check"
    # 08/10: la prova minima la fa sempre il motore, in ogni linguaggio (prima solo
    # Go e Rust). ponytail: un file per linguaggio, il primo; tutti se servira'.
    py = [n for n in staged if n.endswith(".py") and not _e_file_di_test(n)]
    if py:
        return "python -m py_compile " + " ".join(py)
    js = [n for n in staged if n.endswith((".js", ".mjs")) and not _e_file_di_test(n)]
    if js:
        return f"node --check {js[0]}"
    cpp = [n for n in staged if n.endswith((".cpp", ".cc")) and not _e_file_di_test(n)]
    if cpp:
        return "g++ -fsyntax-only -std=c++17 " + " ".join(cpp)
    java = [n for n in staged if n.endswith(".java") and not _e_file_di_test(n)]
    if java:
        # Il manifest risolve dipendenze, sorgenti generati e confini dei moduli.
        # Un javac globale produrrebbe errori estranei alla modifica.
        if (p / "pom.xml").is_file():
            return f"{_wrapper_build(p, 'mvn') or 'mvn'} compile"
        if any((p / nome).is_file() for nome in ("build.gradle", "build.gradle.kts")):
            return f"{_wrapper_build(p, 'gradle') or 'gradle'} compileJava"
        # Tutti i sorgenti di produzione, anche nei package non modificati.
        # I test esterni restano separati; la destinazione resta nella gabbia.
        sorgenti = sorted(
            f.relative_to(p).as_posix() for f in p.rglob("*.java")
            if not _e_file_di_test(f.relative_to(p).as_posix())
            and not any(parte in {".git", ".cestino_dedalo", "build", "target", "node_modules"}
                        for parte in f.relative_to(p).parts)
        )
        return 'javac -d .kairos_classes ' + " ".join('"' + n + '"' for n in sorgenti)
    return None


def _wrapper_build(cartella: Path, famiglia: str) -> str | None:
    """Comando wrapper relativo se il progetto lo dichiara (mvnw/gradlew).

    Su Windows i wrapper ufficiali sono ``mvnw.cmd`` / ``gradlew.bat`` (regola 11);
    in gabbia Linux (gare SWE) restano ``./mvnw`` / ``./gradlew``.
    """
    # I progetti distribuiscono entrambe le forme (mvnw e mvnw.cmd): si sceglie quella del sistema.
    if os.name == "nt":
        candidati = (("mvnw.cmd", "mvnw.cmd"), ("mvnw.bat", "mvnw.bat")) if famiglia == "mvn" else (
            ("gradlew.bat", "gradlew.bat"), ("gradlew.cmd", "gradlew.cmd"))
    else:
        candidati = (("mvnw", "./mvnw"),) if famiglia == "mvn" else (("gradlew", "./gradlew"),)
    for nome_file, comando in candidati:
        if (cartella / nome_file).is_file():
            return comando
    return None


def _con_wrapper_progetto(comando: str, cartella: Path, radice: Path | None = None) -> str:
    """Se c'e' mvnw/gradlew, ``mvn``/``gradle`` diventano il wrapper (stessi argomenti)."""
    parole = _argomenti(comando)
    if not parole:
        return comando
    famiglia = {"mvn": "mvn", "gradle": "gradle"}.get(parole[0])
    if not famiglia:
        return comando
    wrapper = _wrapper_build(cartella, famiglia)
    if wrapper is None and radice is not None and radice.resolve() != cartella.resolve():
        wrapper = _wrapper_build(radice, famiglia)
    if wrapper is None:
        return comando
    nuovo = " ".join([wrapper, *parole[1:]])
    logger.info("Dedalo: project wrapper, «%s» → «%s»", comando, nuovo)
    return nuovo


def _verifica_dopo_scrittura(nome: str, p: Path, esegui_comando) -> str:
    """Appende l'esito del compile/check al messaggio di esegui_task."""
    cmd = _comando_verifica(p)
    if not cmd:
        return ""
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("dedalo.verifica_dopo_scrittura", cmd)
    esito = esegui_comando(nome, cmd)
    return f"\n\nCHECK (`{limita_argomenti(cmd)}`):\n{esito[:2500]}"


def _verifica_contratto(nome: str, p: Path, materiale: str, esegui_comando) -> str:
    """Prova riferimenti pubblici osservati, separatamente dalla sintassi del produttore."""
    import sys
    import tomllib
    from .contratto_pubblico import sonde

    if not materiale:
        return ""
    sorgenti = {}
    for n in _git(["ls-files", "--cached"], p).splitlines():
        f = (p / n).resolve()
        if (f.is_relative_to(p.resolve()) and f.is_file()
                and f.suffix in {".py", ".rs", ".h", ".hpp", ".hh"}):
            try:
                sorgenti[n] = f.read_text(encoding="utf-8", errors="replace")
            except PermissionError:
                logger.warning("Source not readable for the contract: %s", f)
    crate = ""
    manifest = p / "Cargo.toml"
    if manifest.is_file():
        try:
            dati = tomllib.loads(manifest.read_text(encoding="utf-8"))
            crate = dati.get("lib", {}).get("name") or dati.get("package", {}).get("name", "").replace("-", "_")
        except (OSError, ValueError):
            pass
    prove = sonde(sorgenti, materiale, crate)
    if not prove:
        return ""
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("dedalo.contratto_pubblico")
    git_dir = p / ".git"
    if not git_dir.is_dir() or not git_dir.resolve().is_relative_to(p.resolve()):
        return "\n\nCONTRACT: NOT VERIFIABLE (no private probe directory inside the project)."
    cartella = Path(tempfile.mkdtemp(prefix="kairos-contratto-", dir=git_dir))
    relativo = cartella.relative_to(p).as_posix()
    esiti = []
    for lingua, codice in prove:
        if lingua == "python":
            comando = "python -c " + shlex.quote(codice)
            # Importare un simbolo non prova il comportamento: il tool pubblico
            # registrerebbe invece qualunque python -c come prova eseguita.
            try:
                esito = _run([sys.executable, "-c", codice], p)
            except (OSError, subprocess.TimeoutExpired) as exc:
                esito = f"NOT VERIFIABLE: import did not complete ({type(exc).__name__})."
            esiti.append(f"`{limita_argomenti(comando)}`:\n{esito}")
            continue
        else:
            estensione = "cpp" if lingua == "cpp" else "rs"
            (cartella / f"consumer.{estensione}").write_text(codice, encoding="utf-8")
            if lingua == "cpp":
                comando = f"g++ -std=c++17 -I. -fsyntax-only {relativo}/consumer.cpp"
            else:
                if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", crate):
                    esiti.append("NOT VERIFIABLE: unsupported Rust library name.")
                    continue
                esiti.append(esegui_comando(nome, "cargo build --lib"))
                comando = (f"rustc --edition=2021 --crate-name kairos_contract --emit=metadata "
                           f"-L dependency=target/debug/deps --extern {crate}=target/debug/lib{crate}.rlib "
                           f"{relativo}/consumer.rs -o {relativo}/consumer.rmeta")
        esito = esegui_comando(nome, comando)
        if lingua == "rust":
            errori = set(re.findall(r"error\[(E\d+)\]", esito))
            if errori and errori <= {"E0107", "E0282", "E0283", "E0284"}:
                # Senza argomenti osservati, il riferimento al metodo generico
                # può mancare dei tipi: è un limite della sonda, non dell'API.
                esito = "NOT VERIFIABLE: the observed reference lacks generic type arguments."
        elif lingua == "cpp" and "error:" in esito:
            # Gli header interni non sono necessariamente autonomi né includibili
            # insieme: prima di bocciare l'API proviamo la sola testa della sonda.
            base = codice.split("int main() {", 1)[0] + "int main() {}\n"
            (cartella / "includes.cpp").write_text(base, encoding="utf-8")
            inclusioni = esegui_comando(
                nome, f"g++ -std=c++17 -I. -fsyntax-only {relativo}/includes.cpp",
            )
            if "error:" in inclusioni:
                esito = "NOT VERIFIABLE: the collected headers require a consumer context not observed."
        esiti.append(f"`{limita_argomenti(comando)}`:\n{esito}")
    return ("\n\nCONTRACT (observed public references only; not a behavioral test):\n"
            + "\n".join(esiti)[:4000])


def _contenuto_finale_se_il_diff_non_entra(p: Path, budget: int) -> str:
    """Vista alternativa: file finali interi, mai frammenti di diff."""
    nomi = [
        n.strip()
        for n in _git(["diff", "--cached", "--name-only", "--diff-filter=ACMRT"], p).splitlines()
        if n.strip()
    ]
    if not nomi:
        return ""
    blocchi = [
        'COMPLETE FINAL CONTENTS OF THE MODIFIED FILES (the full diff exceeds the window):'
    ]
    usato = len(blocchi[0])
    for nome in nomi:
        candidato = (p / nome).resolve()
        if not candidato.is_relative_to(p.resolve()) or not candidato.is_file():
            return ""
        try:
            testo = candidato.read_text(encoding="utf-8", errors="replace")
        except PermissionError:
            logger.warning("Final content not readable: %s", candidato)
            return ""
        blocco = f"\n\n--- {nome} ---\n{testo}"
        if usato + len(blocco) > budget:
            return ""
        blocchi.append(blocco)
        usato += len(blocco)
    return "".join(blocchi)


# 18/11 (gara 33875886): Dedalo lasciò il codice com'era e aggiunse solo il suo `check.cpp`;
# per il motore «i file sono cambiati», e il Demiurgo disse FATTO su un lavoro rimasto identico.
_e_prova_di_dedalo = dedalo_esecuzioni.e_prova_di_dedalo


def archivia_prove_del_turno(richiesta: str = "") -> None:
    """Toglie dalla consegna le sonde nuove, conservandole nel cestino della gabbia.

    La base e' il disco al primo accesso, non HEAD: i checkpoint intermedi possono
    aver gia' committato la sonda. I test del progetto e i file preesistenti restano.
    """
    if not client_tools.protected():
        return

    from kairos.core import guardia_uscita

    stato = guardia_uscita.stato_estensioni()
    # Like guardiano_fonti, reads the turn's isolated registry: the text passed
    # by the caller may be a report, not a user request.
    fatti = guardia_uscita._correnti.get()
    if fatti is not None:
        richiesta = fatti.materiale_utente
    # Chi archivia dopo un ripristino non ha la richiesta: vale quella del primo passaggio del turno.
    if richiesta:
        stato["dedalo_richiesta_archivio"] = richiesta
    richiesta = richiesta or stato.get("dedalo_richiesta_archivio", "")
    for nome, prima in stato.get("progetti_inizio_turno", {}).items():
        p = Path(nome)
        if not p.is_dir():
            continue
        cestino = None
        for cartella in sorted(dedalo_esecuzioni.cartelle_servizio_del_turno(p)):
            if cestino is None:
                radice = p / ".cestino_dedalo"
                if radice.is_symlink():
                    raise OSError(f'Unsafe sandbox trash directory: {radice}')
                radice.mkdir(exist_ok=True)
                cestino = Path(tempfile.mkdtemp(prefix="prove-", dir=radice))
            try:
                (p / cartella).rename(cestino / cartella)
            except OSError as errore:
                # Anche una directory di classi non spostabile deve lasciare
                # proseguire l'archiviazione delle sonde sorgenti.
                guardia_uscita.scatto("dedalo.cartella_servizio_non_archiviabile", f"{cartella}: {errore}")
                continue
            guardia_uscita.scatto("dedalo.cartella_servizio_archiviata", cartella)
        if prima is None and (cestino is None or not (p / ".git").exists()):
            continue
        dopo = dedalo_esecuzioni._file_del_progetto(p)
        if dopo is None:
            raise OSError(f"Impossibile verificare le prove del progetto: {p}")
        nuovi = dopo.keys() - prima.keys() if prima is not None else ()
        duplicati = dedalo_esecuzioni.duplicate_new_tests(p, richiesta)
        # Remove confirmed probes before considering compiler-rejected regression tests.
        for relativo in sorted(nuovi, key=lambda rel: (
                not dedalo_esecuzioni.e_sonda_per_provenienza_del_turno(p, rel), rel not in duplicati, rel)):
            file = p / relativo
            # Dentro una cartella gia' popolata il prefisso puo' essere codice
            # di produzione: serve anche l'esecuzione reale del file esatto.
            cartella_esistente = file.parent != p and any(
                n.startswith(file.parent.relative_to(p).as_posix() + "/") for n in prima
            )
            eseguito = any(
                e.get("verifica") == "esecuzione" and e.get("exit_code") is not None
                and not {"-c", "-m", "-e"}.intersection(e.get("comando", []))
                and any(Path(arg).name == file.name
                        and (Path(e["gabbia"]) / e["cwd"] / arg).resolve() == file.resolve()
                        for arg in [next((a for a in e.get("comando", [])[1:]
                                         if Path(a).suffix and not a.startswith("-")), "")])
                for e in stato.get("dedalo_esecuzioni", [])
            )
            if file.suffix in {".java", ".kt"}:
                eseguito = dedalo_esecuzioni._passato_a_un_comando(p, relativo, stato)
            # Un nome da test non basta a far parte della suite: fuori dalle
            # directory di test una sonda nuova eseguita direttamente resta
            # temporanea. Senza esecuzione diretta si conserva il file ambiguo.
            test_della_suite = (_e_file_di_test(relativo) and not eseguito
                                and not dedalo_esecuzioni.e_sonda_del_motore(relativo))
            provenance_probe = dedalo_esecuzioni.e_sonda_per_provenienza_del_turno(p, relativo)
            invalid_test = relativo in duplicati or dedalo_esecuzioni.new_test_with_build_error(p, relativo)
            if ((not provenance_probe and not invalid_test and (
                    not dedalo_esecuzioni.e_prova_temporanea_del_turno(p, relativo)
                    or test_della_suite
                    or (cartella_esistente and not eseguito
                        and not dedalo_esecuzioni.e_sonda_del_motore(relativo)
                        and not provenance_probe)))
                    or (not invalid_test and re.search(r"(?<![\w.-])" + re.escape(file.name) + r"(?![\w.-])", richiesta))
                    or not file.resolve().is_relative_to(p.resolve())
                    or file.is_symlink()):
                continue
            if cestino is None:
                radice = p / ".cestino_dedalo"
                if radice.is_symlink():
                    raise OSError(f'Unsafe sandbox trash directory: {radice}')
                radice.mkdir(exist_ok=True)
                cestino = Path(tempfile.mkdtemp(prefix="prove-", dir=radice))
            destinazione = cestino / relativo
            destinazione.parent.mkdir(parents=True, exist_ok=True)
            try:
                file.rename(destinazione)
            except OSError as errore:
                # la sonda era di root (creata nel contenitore) e
                # il PermissionError faceva cadere l'intero turno; la consegna vale piu' della pulizia.
                guardia_uscita.scatto("dedalo.prova_non_archiviabile", f"{relativo}: {errore}")
                continue
            guardia_uscita.scatto("dedalo.prova_archiviata", relativo)
            stato.setdefault("dedalo_prove_archiviate", {}).setdefault(nome, set()).add(relativo)
        if cestino is not None:
            # Aggiorna anche l'indice: una sonda appena staged non va committata.
            _escludi_generati(p)
            _git(["add", "-A"], p)
            _registra_stato_lavoro(p)


def _registra_stato_lavoro(p: Path) -> None:
    """Confronta il progetto col primo checkpoint visto nel turno corrente."""
    from kairos.core import guardia_uscita

    risorsa = str(p.resolve())
    testa = _esegui_figlio(["git", "rev-parse", "HEAD"], p).stdout.strip()
    riferimento = guardia_uscita.riferimento_lavoro("dedalo", risorsa, testa)
    diff = _esegui_figlio(["git", "diff", "--quiet", riferimento, "--"], p)
    solo_prove = False
    if diff.returncode == 1:
        nomi = _esegui_figlio(["git", "diff", "--name-only", riferimento, "--"], p).stdout.split()
        solo_prove = bool(nomi) and all(_e_prova_di_dedalo(n) for n in nomi)
    guardia_uscita.registra_stato_lavoro(
        "dedalo", risorsa, diff.returncode != 0, solo_prove,
    )


_DEFINIZIONE = re.compile(
    r"^[-+][ \t]*(?:export[ \t]+(?:default[ \t]+)?)?(?:pub(?:\([^)]*\))?[ \t]+)?(?:async[ \t]+)?"
    r"(?:def|class|struct|func(?:[ \t]*\([^)]*\))?|fn|function)[ \t]+(\w+)",
    re.MULTILINE,
)

_DEFINIZIONE_C_LIKE = re.compile(
    r"^[-+][ \t]*(?!if\b|else\b|for\b|while\b|switch\b|case\b|catch\b|return\b|throw\b|raise\b|"
    r"await\b|yield\b|delete\b|new\b|elif\b|with\b|assert\b|del\b|print\b|except\b|"
    r"go\b|defer\b|typeof\b|from\b|import\b|lambda\b|not\b|do\b|goto\b|sizeof\b)"
    r"(?:(?:public|protected|private|internal)[ \t]+)?"
    r"(?:(?:static|final|abstract|virtual|override|sealed|synchronized|native|"
    r"strictfp|inline|constexpr|consteval|explicit|extern|async|unsafe|new|partial)[ \t]+)*"
    r"(?:[\w~][\w:<>,.?\[\]*&]*[ \t]+)+(?:\w+::)*(\w+)[ \t]*\(",
    re.MULTILINE,
)

_CAMPO_CON_VISIBILITA = re.compile(
    r"^[-+][ \t]*(?P<visibilita>public|protected|private|internal|pub(?:\([^)]*\))?)[ \t]+"
    r"(?:(?:static|final|readonly|const|volatile|transient|val|var)[ \t]+)*"
    r"(?:(?P<nome_prima_del_tipo>\w+)[ \t]*:(?!:)[^;=,\n]+[;=,]"
    r"|(?:[\w~][\w:<>,.?\[\]*&]*[ \t]+)+(?P<c_like>\w+)[ \t]*[;=,])",
    re.MULTILINE,
)

# dichiarazioni in colonna 0 (Go `type`/`var`, anche JS/TS): le variabili locali sono indentate
_DICHIARAZIONE_TOP = re.compile(r"^[-+](?:var|type)[ \t]+(\w+)", re.MULTILINE)

_FINE_FIRMA = re.compile(r"\s*\{|\s*=>|\s=\s")

# Costruttori e distruttori non hanno tipo di ritorno, quindi _DEFINIZIONE_C_LIKE non li
# vede: `Nome::Nome(` (C++), `public Nome(` (Java/C#) e, in classe C++, `Nome();` solo se
# il diff dichiara `class|struct Nome` (altrimenti e' una chiamata).
_COSTRUTTORE_QUALIFICATO = re.compile(r"^([-+])[ \t]*(?:\w+::)*(\w+)::~?\2[ \t]*\(.*", re.MULTILINE)
_COSTRUTTORE_CON_VISIBILITA = re.compile(
    r"^([-+])[ \t]*(?:public|protected|private|internal)[ \t]+(?:(?:static|extern|unsafe)[ \t]+)*"
    r"([A-Z]\w*)[ \t]*\(.*",
    re.MULTILINE,
)
_COSTRUTTORE_IN_CLASSE = re.compile(
    r"^([-+])[ \t]*(?:(?:explicit|constexpr|inline|virtual)[ \t]+)*~?([A-Z]\w*)[ \t]*\([^)]*\)[^;{=]*[;{].*",
    re.MULTILINE,
)
_CLASSE_NEL_DIFF = re.compile(r"^[-+ ][ \t]*(?:class|struct)[ \t]+(\w+)", re.MULTILINE)


def _costruttori_nel_diff(diff: str) -> list[tuple[str, str, str]]:
    """(segno, nome, firma) dei costruttori e distruttori che il diff aggiunge o toglie."""
    classi = set(_CLASSE_NEL_DIFF.findall(diff))
    trovati = []
    for pattern in (_COSTRUTTORE_QUALIFICATO, _COSTRUTTORE_CON_VISIBILITA, _COSTRUTTORE_IN_CLASSE):
        for m in pattern.finditer(diff):
            nome = m.group(2)
            if pattern is _COSTRUTTORE_IN_CLASSE and nome not in classi:
                continue
            firma = _firma_da_riga(m.group(0)[1:]).rstrip(";").strip()
            trovati.append((m.group(1), f"{nome} (constructor)", firma))
    return trovati


def _firma_da_riga(riga: str) -> str:
    firma = _FINE_FIRMA.split(riga, maxsplit=1)[0].strip()
    testa = firma.lstrip()
    if re.match(r"(?:export\s+(?:default\s+)?)?(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:def|class)\b", testa):
        # il `:` che chiude la firma viene dopo la `)` (e dopo `-> tipo`): quelli
        # delle annotazioni `x: int` stanno dentro le parentesi
        chiusa = re.match(r"(.*?\)(?:\s*->\s*[^:]+?)?)\s*:", firma)
        if chiusa:
            return chiusa.group(1).strip() + ":"
        prima, separatore, _ = firma.partition(":")
        if separatore:
            return (prima + separatore).strip()
    return firma


def _senza_firme_comuni(prima: list[str], dopo: list[str]) -> tuple[list[str], list[str]]:
    dopo_restanti = list(dopo)
    prima_restanti = []
    for firma in prima:
        try:
            dopo_restanti.pop(dopo_restanti.index(firma))
        except ValueError:
            prima_restanti.append(firma)
    return prima_restanti, dopo_restanti


def _riferimento_di_inizio_turno(p: Path) -> list[str]:
    """La testa che il progetto aveva a inizio turno, se git la conosce ancora; altrimenti nulla (= HEAD).

    20/11: dopo il primo checkpoint il riferimento era la versione gia' cambiata,
    e le scritture successive non avvisavano piu' di una firma che restava cambiata rispetto a prima.
    """
    inizio = teste_di_inizio_turno().get(p.name)
    if inizio and _esegui_figlio(["git", "cat-file", "-e", f"{inizio}^{{commit}}"], p).returncode == 0:
        return [inizio]
    return []


def _nomi_tolti(p: Path) -> tuple[list[str], list[tuple[str, str]]]:
    """Definizioni tolte e definizioni rimesse con firma diversa.

    external-task del 01/10: lo stub diceva `def measure(...)`, il modello ha scritto
    una `class Bucket` e i test non trovavano piu' niente da importare — e la
    richiesta diceva di non cambiare i nomi. Il fatto si vede dal diff.
    I campi pubblici fanno parte del contratto come funzioni e classi.
    ponytail: regex conservative per dichiarazioni, senza parser per linguaggio.
    """
    diff = _esegui_figlio(["git", "diff", "--cached", *_riferimento_di_inizio_turno(p)], p).stdout or ""
    tolti: dict[str, list[str]] = {}
    messi: dict[str, list[str]] = {}
    for pattern in (_DEFINIZIONE, _DEFINIZIONE_C_LIKE, _CAMPO_CON_VISIBILITA, _DICHIARAZIONE_TOP):
        for m in pattern.finditer(diff):
            if pattern is _CAMPO_CON_VISIBILITA:
                nome = m.group("c_like") or m.group("nome_prima_del_tipo")
                if (m.group(0).startswith("-")
                        and not m.group("visibilita").startswith("pub")):
                    continue
            else:
                nome = m.group(1)
            fine_riga = diff.find("\n", m.start())
            riga = diff[m.start() + 1:fine_riga if fine_riga >= 0 else None]
            # il corpo su una riga e il valore iniziale non sono la firma
            firma = _firma_da_riga(riga)
            destinazione = tolti if m.group(0).startswith("-") else messi
            firme = destinazione.setdefault(nome, [])
            if firma not in firme:
                firme.append(firma)
    for segno, nome, firma in _costruttori_nel_diff(diff):
        # `public C() {` e `C::C()` li vede anche _DEFINIZIONE_C_LIKE, col nome della classe
        tolti.pop(nome.removesuffix(" (constructor)"), None)
        messi.pop(nome.removesuffix(" (constructor)"), None)
        firme = (tolti if segno == "-" else messi).setdefault(nome, [])
        if firma not in firme:
            firme.append(firma)

    firme_cambiate = []
    nomi_tolti = set(tolti.keys() - messi.keys())
    for nome in sorted(tolti.keys() & messi.keys()):
        prima, dopo = _senza_firme_comuni(tolti[nome], messi[nome])
        firme_cambiate.extend(zip(prima, dopo))
        if len(prima) > len(dopo):
            nomi_tolti.add(nome)
    return sorted(nomi_tolti), firme_cambiate


def _nota_protocolli(p: Path) -> str:
    """Special methods changed in classes that already had other protocols (see protocolli_classe)."""
    from .protocolli_classe import protocols_note

    rif = _riferimento_di_inizio_turno(p) or ["HEAD"]
    nomi = _esegui_figlio(["git", "diff", "--cached", "--name-only", *rif], p).stdout or ""
    note = []
    for nome in nomi.splitlines():
        f = (p / nome).resolve()
        if not (nome.endswith(".py") and f.is_relative_to(p.resolve()) and f.is_file()):
            continue
        prima = _esegui_figlio(["git", "show", f"{rif[0]}:{nome}"], p)
        try:
            dopo = f.read_text(encoding="utf-8", errors="replace")
        except PermissionError:
            continue
        nota = protocols_note(prima.stdout if prima.returncode == 0 else "", dopo)
        if nota:
            note.append(nota)
    if not note:
        return ""
    from kairos.core import guardia_uscita
    guardia_uscita.scatto("dedalo.nota_protocolli_classe")
    return note[0]


def _nota_chiamanti(p: Path) -> str:
    """Call sites in the project out of line with a signature changed this turn (see signature_callers)."""
    from .signature_callers import callers_note

    rif = _riferimento_di_inizio_turno(p) or ["HEAD"]
    radice = p.resolve()

    def _leggi(nome: str) -> str | None:
        f = (p / nome).resolve()
        if not (nome.endswith(".py") and f.is_relative_to(radice) and f.is_file()):
            return None
        try:
            return f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    cambiati = {}
    for nome in (_esegui_figlio(["git", "diff", "--cached", "--name-only", *rif], p).stdout or "").splitlines():
        dopo = _leggi(nome)
        if dopo is None:
            continue
        prima = _esegui_figlio(["git", "show", f"{rif[0]}:{nome}"], p)
        if prima.returncode == 0:
            cambiati[nome] = (prima.stdout, dopo)
    if not cambiati:
        return ""
    progetto = {}
    for nome in (_esegui_figlio(["git", "ls-files", "--", "*.py"], p).stdout or "").splitlines():
        testo = _leggi(nome)
        if testo is not None:
            progetto[nome] = testo
    nota = callers_note(cambiati, progetto)
    if nota:
        from kairos.core import guardia_uscita
        guardia_uscita.scatto("dedalo.nota_chiamanti_firma")
    return nota


def _diff_ok_path(nome: str) -> Path:
    """File con l'hash del diff proposto all'utente: la conferma vale SOLO per quello."""
    d = daimon_workspace("dedalo") / "diff_ok"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{nome}.sha"


def _identita_git(cwd: Path) -> list[str]:
    """Identita' di ripiego per i commit di Dedalo, solo se git non ne ha nessuna.

    19/11, pod: su una macchina senza `user.email` il `git commit` dei checkpoint falliva in
    silenzio e 35 gabbie su 35 restavano senza HEAD. Senza HEAD il diff non ha righe `-`: niente
    avviso «firma cambiata / nomi tolti», niente `rm` dei check di Dedalo, niente «file cambiati».
    Se l'utente ha un'identita' (config o ambiente) la tiene.
    """
    try:
        ha = subprocess.run(["git", "var", "GIT_COMMITTER_IDENT"], cwd=cwd, capture_output=True,
                            timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ha = False
    return [] if ha else ["-c", "user.name=kairos-dedalo", "-c", "user.email=dedalo@kairos.invalid"]


def _checkpoint(path: Path) -> None:
    """Prima di ogni intervento: tutto committato su un checkpoint (macchina del tempo)."""
    if not (path / ".git").exists():
        _git(["init", "-q"], path)
        _escludi_generati(path)
        _git(["add", "-A"], path)
        _git([*_identita_git(path), "commit", "-q", "-m", "stato iniziale (kairos-dedalo)"], path)
        (path / ".git" / "kairos_ricevuti").write_text(_git(["ls-files"], path), encoding="utf-8")
    else:
        _escludi_generati(path)
        _git(["add", "-A"], path)
        _git([*_identita_git(path), "commit", "-q", "-m", "checkpoint kairos-dedalo"], path)   # no-op se pulito
    _ricorda_testa_di_inizio_turno(path)
    dedalo_esecuzioni.ricorda_progetto(path)


def _ricorda_testa_di_inizio_turno(path: Path) -> None:
    """Il primo checkpoint del turno precede ogni scrittura: e' lo stato a cui rendere il progetto."""
    from kairos.core import guardia_uscita

    teste = guardia_uscita.stato_estensioni().setdefault("dedalo_testa_turno", {})
    if path.name not in teste:
        testa = _esegui_figlio(["git", "rev-parse", "--verify", "HEAD"], path)
        if testa.returncode == 0:
            teste[path.name] = testa.stdout.strip()


def teste_di_inizio_turno() -> dict[str, str]:
    """I progetti che Dedalo ha scritto in questo turno, con la testa che avevano prima."""
    from kairos.core import guardia_uscita

    return dict(guardia_uscita.stato_estensioni().get("dedalo_testa_turno", {}))


def restore_turn_file(nome: str, file: str) -> str:
    """Restore one regular file from the engine's turn-start checkpoint.

    The model selects a relative file, never a revision or a Git operation.
    Preserve the replaced bytes outside the deliverable before writing.
    """
    nome, p, _ = _applica_destinazione(nome, _safe_path(nome))
    if _e_kairos_vivo(p):
        raise ValueError("The live service cannot be modified by this tool")
    relative = Path(file.replace("\\", "/"))
    if (not file.strip() or relative.is_absolute() or re.match(r"^[A-Za-z]:", file)
            or any(part == ".." or part.casefold() == ".git" for part in relative.parts)):
        raise ValueError("A relative project file is required")
    target = p / relative
    if (not target.resolve().is_relative_to(p.resolve())
            or any((p / parent).is_symlink() for parent in (relative, *relative.parents))
            or target.exists() and not target.is_file()):
        raise ValueError("Only regular files inside the project can be restored")
    head = teste_di_inizio_turno().get(p.name)
    if not head:
        raise ValueError("No turn-start checkpoint is available")
    entry = _esegui_figlio(["git", "--literal-pathspecs", "ls-tree", head, "--", relative.as_posix()], p)
    fields = entry.stdout.split()
    if entry.returncode or len(fields) < 3 or fields[0] not in {"100644", "100755"}:
        raise ValueError("The checkpoint does not contain this regular file")
    # Binary subprocess output preserves CRLF and non-UTF-8 files exactly. --filters gives the bytes a
    # checkout would write: with core.autocrlf (Git for Windows default) the raw blob has lost its CRLF.
    blob = subprocess.run(
        ["git", "-c", "safe.directory=*", "cat-file", "--filters", f"{head}:./{relative.as_posix()}"],
        cwd=p, capture_output=True, timeout=30, check=True,
    ).stdout
    if target.exists():
        backup = p / ".cestino_dedalo" / str(time.time_ns()) / relative
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, backup)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(blob)
    target.chmod(0o755 if fields[0] == "100755" else 0o644)
    _riapri_riletture(target)
    dedalo_esecuzioni.ricorda_ripristino(p)
    _registra_stato_lavoro(p)
    return f"File restored from turn-start checkpoint: {relative.as_posix()}. Previous bytes preserved."


_GENERATI = (
    "__pycache__/", "*.pyc", ".pytest_cache/", "node_modules/",
    "target/", ".gradle/", "build/", "bin/", "obj/", ".cestino_dedalo/",
    ".kairos_dedalo_history.md",
)


def _escludi_generati(path: Path) -> None:
    """I file generati da build e test fuori dal diff, senza toccare il progetto.

    01/10: un ``py_compile`` di verifica metteva ``__pycache__`` nel diff, la
    conferma rispondeva «il lavoro e' CAMBIATO» e Dedalo annullava lo script.
    """
    escludi = path / ".git" / "info" / "exclude"
    escludi.parent.mkdir(parents=True, exist_ok=True)
    righe = escludi.read_text(encoding="utf-8").splitlines() if escludi.exists() else []
    mancanti = [g for g in _GENERATI if g not in righe]
    if mancanti:
        escludi.write_text("\n".join(righe + mancanti) + "\n", encoding="utf-8")


# ── diario di lavoro per progetto (log grezzo + sunto distillato) ─
# Stesso pattern delle sessioni chat: ogni intervento è UNA riga di log;
# alla conferma del lavoro il "## Dove siamo" in testa diventa le ultime righe del log.
# Così "torniamo su X" non riparte mai da zero.

def _diario_path(nome: str) -> Path:
    d = daimon_workspace("dedalo") / "diario"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{nome}.md"


def _log_lavoro(nome: str, evento: str) -> None:
    """Una riga di log per ogni intervento (best-effort, mai solleva)."""
    try:
        from datetime import datetime
        p = _diario_path(nome)
        if not p.exists():
            p.write_text(f"# Diario — {nome}\n\n## Dove siamo\n(nuovo progetto)\n\n"
                         "## Regole per questo progetto\n(nessuna ancora)\n\n## Log\n",
                         encoding="utf-8")
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"- {datetime.now():%Y-%m-%d %H:%M} · {' '.join(evento.split())[:220]}\n")
    except Exception:
        logger.warning("journal: log not written for %s", nome)


def _aggiorna_sunto(nome: str) -> None:
    """Il 'Dove siamo' sono le ultime righe del log, scritte dal codice.

    02/10: prima lo riscriveva una chiamata al modello con un prompt suo, e sul
    server a una sola cache quella chiamata svuotava tutto: chi veniva dopo
    (Ciclope, Dedalo, D) ricalcolava da zero (13.423 token in un turno, scatola nera).
    """
    try:
        import re as _re
        p = _diario_path(nome)
        testo = p.read_text(encoding="utf-8")
        log = testo.split("## Log\n", 1)[1] if "## Log\n" in testo else ""
        righe = [r for r in log.splitlines() if r.startswith("- ")][-8:]
        if not righe:
            return
        nuovo = _re.sub(r"## Dove siamo\n.*?\n\n## Regole",
                        lambda _m: "## Dove siamo\n" + "\n".join(righe) + "\n\n## Regole",
                        testo, count=1, flags=_re.DOTALL)
        p.write_text(nuovo, encoding="utf-8")
    except Exception:
        logger.warning("journal: summary not updated for %s", nome)


# ── tool dell'agente (tutti in gabbia) ────────────────────────────

# Scrivere codice e' un mestiere condiviso: sta in un modulo condiviso,
# non qui. Lo usa anche il demiurgo, e due copie divergono senza che nessuno
# se ne accorga — e' l'accoppiamento che il 02/09 abbiamo misurato costare due
# estensioni rotte e nessun test rosso.
from kairos.extensions.tools.scrivi_codice import rifiuto_scrittura, scrivi_file  # noqa: E402

_BLOCCO_DI_MODIFICA_IN_TESTO = (
    "; to change part of an existing file, put in the block `<<<<<<< SEARCH`, the current lines copied "
    "exactly, `=======`, the new lines, `>>>>>>> REPLACE`"
)
# Condizionale: il Dedalo di una richiesta non di codice ha solo il testo.
_SCRIVI_CON_ESEGUI_TASK = (
    "Write or change a file with execute_task if you have it (`file` and `content`, the whole file, or "
    "`file`, `search` and `content` to replace one block); if you do not, "
)
_RIFIUTO_SCRITTURA_SHELL = (
    "Not running: run_command never writes files (no >, >>, tee, sed -i, cp, mv). "
    + _SCRIVI_CON_ESEGUI_TASK + "return the file in full in "
    "the reply: one line with the relative path, then the ``` block with the content"
    + _BLOCCO_DI_MODIFICA_IN_TESTO + ". It is saved before the next command. Then run one command at a time."
)
_senza_virgolette = re.compile(r"'[^']*'|\"[^\"]*\"")
# redirezione su file (non `2>&1`, non `>&`), tee, sed -i, cp, mv, dd, install, truncate, touch
_SCRIVE_FILE = re.compile(
    r"(?<![0-9&>])>{1,2}(?![&>])\s*[^\s&|;]"
    r"|(?:^|[|;&]\s*)(?:tee|cp|mv|dd|install|truncate|touch)\b"
    r"|\bsed\s+(?:-\w+\s+)*-\w*i\b|\bsed\s+--in-place",
)

# `cat > percorso << 'FINE'` + righe + `FINE`; il gruppo 4 e' cio' che segue la riga
# della marca. La prima riga con la sola marca chiude, come nella shell.
_HEREDOC = re.compile(
    r"cat\s*>(?!>)\s*(\S+)\s*<<-?\s*['\"]?(\w+)['\"]?[ \t]*\n"
    r"(.*?)^\2[ \t]*\r?(?:\n(.*))?\Z", re.S | re.M)
from kairos.extensions.tools.scrivi_codice import (  # noqa: E402
    _COME_SI_RISPONDE,
    _FILE_SCRITTO,
    contesto_progetto as _contesto_progetto,
    provenienza_file,
    scrivi_col_modello,
)


def _scrivi_col_modello(p, istruzioni: str, *, messaggi_prima=None):
    """Il dedalo scrive col SUO cervello del codice."""
    return scrivi_col_modello(
        p, istruzioni, ruolo="daimon:dedalo:codice",
        messaggi_prima=messaggi_prima,
    )


def _flag_cmake(progetto: Path) -> list[str]:
    """Flag di compilazione GNU/Clang dai `COMPILE_FLAGS "..."` del CMakeLists
    del progetto (lettura semplice, niente cmake; i flag MSVC `/x` restano fuori)."""
    try:
        testo = (progetto / "CMakeLists.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [
        f for blocco in re.findall(r'COMPILE_FLAGS\s+"([^"]*)"', testo)
        for f in shlex.split(blocco) if f.startswith("-")
    ]


MAX_SCRITTURE_SOLO_CONTROLLO = 3


def _segna_scrittura(p: Path, scritto: str) -> None:
    """Registra che la soluzione e' stata toccata: da qui le esecuzioni non sono piu' sul codice di prima."""
    from kairos.core import guardia_uscita

    stato, chiave = guardia_uscita.stato_estensioni(), str(p.resolve())
    conti = stato.setdefault("dedalo_scritture_controllo", {})
    if dedalo_esecuzioni.e_scarto_di_prova(p, scritto, dedalo_esecuzioni._creati_da_dedalo(p)):
        # 17/11: ~25 chiamate a rifare il proprio check.py con la soluzione ferma.
        # Creazione + due modifiche di fila al solo controllo: si chiude il giro.
        conti[chiave] = conti.get(chiave, 0) + 1
        # 18/11, E5: nei compiti di ricerca il «controllo» è il lavoro stesso (uno script che interroga fonti
        # e si confronta con gli esempi): tre scritture fermavano la corsa a metà. Lì il tetto si allarga.
        tetto = getattr(config, "SCRITTURE_SOLO_CONTROLLO", MAX_SCRITTURE_SOLO_CONTROLLO)
        if conti[chiave] >= tetto:
            conti[chiave] = 0
            guardia_uscita.scatto("dedalo.tetto_scritture_solo_controllo")
            ferma_corsa("you changed only your check twice: either deliver, or fix the code against the request")
        return
    conti[chiave] = 0
    stato.setdefault("dedalo_scritture", set()).add(chiave)
    # La consegna riapre il ciclo da zero, conservando l'annuncio:
    # anche la verifica del Dedalo fresco conta come prima lettura.
    stato.get("riletture_annunciate_turno", {}).get("riletture_annunciate", {}).clear()


def _riapri_riletture(file: Path) -> None:
    """Riparte da zero il conto delle riletture di quel solo file; l'annuncio resta del turno."""
    from kairos.core import guardia_uscita

    letture = guardia_uscita.stato_estensioni().get("riletture_annunciate_turno", {}).get("riletture_annunciate", {})
    for percorso in [p for p in letture if Path(p).resolve() == file.resolve()]:
        del letture[percorso]


def _rifiuto_fuori_dal_verdetto(p: Path, file: str, contesto: str | None) -> str:
    """After a NOT DONE verdict, an existing source file outside the work it judged is not written."""
    from kairos.extensions.tools.scrivi_codice import risolvi_percorso_file

    relativo = risolvi_percorso_file(p, file, contesto=contesto)
    bersaglio = dedalo_esecuzioni.fuori_dal_verdetto(p, relativo) if relativo else []
    if not bersaglio:
        return ""
    from kairos.core import guardia_uscita

    guardia_uscita.scatto("dedalo.scrittura_fuori_dal_verdetto", relativo)
    return (f"REFUSED: the last verdict was NOT DONE on the work in {', '.join(bersaglio)}; "
            f"{relativo} is an existing source file outside that work. Nothing was written. "
            "Keep changing those files until the case the verdict names passes; another existing "
            "source file becomes writable once a verdict names it.")


def _rifiuto_senza_controllo(p: Path, file: str) -> str:
    """Con l'uscita d'errore vera nella richiesta, la prima scrittura della soluzione aspetta un
    controllo rosso sul codice di prima. Si rifiuta una volta sola per progetto e giro."""
    from kairos.core import guardia_uscita

    stato, chiave = guardia_uscita.stato_estensioni(), str(p.resolve())
    relativo = file.strip().removeprefix("./")
    # Un controllo e' un file di prova nuovo, o gia' creato da Dedalo (la
    # riscrittura di un check.py del tentativo prima veniva rifiutata come «soluzione»).
    e_controllo = bool(_NOME_PROVA.search(Path(relativo).name)) and (
        not (p / relativo).exists()
        or dedalo_esecuzioni.e_scarto_di_prova(p, relativo, dedalo_esecuzioni._creati_da_dedalo(p))
    )
    if not stato.get("dedalo_riproduci") or chiave in stato.get("dedalo_scritture", ()) or e_controllo:
        return ""
    prima = dedalo_esecuzioni.prima_della_soluzione(
        stato.get("dedalo_esecuzioni", []), stato.get("dedalo_giro", {}).get(chiave, 0), p,
    )
    rifiuti = stato.setdefault("dedalo_rifiuti_riproduci", set())
    motivo = dedalo_esecuzioni.rosso_riproduttivo(
        prima, stato.get("dedalo_framework", ""), stato.get("dedalo_codici", ()),
    )
    if not motivo or chiave in rifiuti:
        return ""
    rifiuti.add(chiave)
    # 20/11 (pod): il rifiuto chiede un controllo nuovo; scriverlo non e' «solo il controllo».
    stato.setdefault("dedalo_scritture_controllo", {})[chiave] = 0
    guardia_uscita.scatto("dedalo.rifiuto_senza_controllo", file)
    return "REFUSED: " + motivo + ". Then write the solution."


_NOME_PROVA = dedalo_esecuzioni._NOME_DI_PROVA


def _tools(ctx: UserContext, richiesta: str = "", instruction: str = ""):
    if client_tools.local_shell():
        from . import shell_vera
        return shell_vera.strumenti()

    try:
        destinazione = _destinazione_canonica()
    except ValueError:
        # Il tool mantiene il proprio rifiuto della destinazione fuori gabbia.
        destinazione = None
    nominato = _progetto_della_richiesta(richiesta)
    try:
        progetto = destinazione or (_safe_path(nominato) if nominato else None)
    except ValueError:
        # `<radice>/..` nella richiesta: non e' un progetto, il turno prosegue senza.
        progetto = None
    if progetto is not None and progetto.is_dir():
        dedalo_esecuzioni.ricorda_progetto(progetto)
    # Un progetto -> l'hash dell'ultimo diff prodotto da esegui_task in QUESTO
    # turno. Vive quanto il turno (un `_tools()` per invocazione): serve a
    # riconoscere che il modello sta girando a vuoto senza chiedere a lui
    # stesso di accorgersene (REFERTO_DAIMON_NON_NASCE.md §B: 22 chiamate
    # identiche di fila, poi una da 17,7 minuti tornata vuota).
    _ultimo_diff: dict[str, str] = {}

    @model_tool('clone_project', 'Create a project in the sandbox, or clone it from git_url.', {'nome': 'name'})
    def clona_progetto(nome: str, git_url: str = "") -> str:
        """Crea (o clona da git_url) un progetto nella gabbia del dedalo."""
        DEDALO_ROOT.mkdir(parents=True, exist_ok=True)
        dest = _safe_path(nome)
        destinazione = _destinazione_canonica()
        if destinazione is not None and dest.resolve() != destinazione:
            # D2: clone spurio accanto al progetto del banco → correzione
            # consegnata al posto sbagliato. Un solo percorso assoluto.
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.clona_fuori_destinazione")
            return (
                f"REFUSED: fixed destination is {destinazione}; "
                f"do not clone a second project. Work on '{destinazione.name}' "
                "with execute_task / run_command."
            )
        if dest.exists():
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.clona_gia_esistente", nome)
            return f"'{nome}' already exists. Use project_status or execute_task."
        if git_url:
            out = _run(
                ["git", "clone", "--depth", "50", git_url, str(dest)],
                DEDALO_ROOT, timeout=300, origine="modello",
            )
            _log_lavoro(nome, f"clonato da {git_url}")
            return f"Cloned '{nome}'.\n{out[-500:]}"
        dest.mkdir(parents=True)
        _checkpoint(dest)
        _log_lavoro(nome, "progetto creato vuoto")
        return f"Empty project '{nome}' created in the sandbox."

    @model_tool('list_projects', 'List projects in the sandbox.', {})
    def lista_progetti() -> str:
        """I progetti presenti nella gabbia del dedalo."""
        DEDALO_ROOT.mkdir(parents=True, exist_ok=True)
        nomi = sorted(p.name for p in DEDALO_ROOT.iterdir() if p.is_dir())
        return "\n".join(f"- {n}" for n in nomi) or "Empty sandbox: no projects."

    @model_tool('project_status', 'Read git status and recent project commits.', {'nome': 'name'})
    def stato_progetto(nome: str) -> str:
        """git status + ultimi commit del progetto."""
        p = _safe_path(nome)
        if not p.exists():
            return f"'{nome}' does not exist. Projects: {lista_progetti()}"
        if not (p / ".git").exists():
            # «fatal: not a git repository» faceva credere al modello che
            # esegui_task non si potesse usare (external-task del 30/09): lo storico lo
            # crea esegui_task da se' al primo checkpoint.
            file = sorted(f.relative_to(p).as_posix() for f in p.rglob("*") if f.is_file())
            return ("project has no history yet: execute_task creates it. Files:\n"
                    + "\n".join(file[:50]))
        return _git(["status", "--short", "--branch"], p, origine="modello") + "\n---\n" + _git(
            ["log", "--oneline", "-5"], p, origine="modello")

    @model_tool('execute_task', 'Write project code with a git checkpoint and a diff. ALWAYS show the diff to the user. For a partial edit supply file, exact unique search text and replacement content. For a complete file supply file and content without search. Instructions delegate writing to another model and are refused when delegation is disabled; write the content yourself.', {'nome': 'name', 'istruzioni': 'instructions', 'contenuto': 'content', 'cerca': 'search'})
    def esegui_task(nome: str, istruzioni: str = "", file: str = "", contenuto: str = "",
                    cerca: str = "", run_context=None) -> str:
        """Scrive il codice sul progetto: checkpoint git → scrittura → DIFF delle
        modifiche. Il diff va SEMPRE riportato all'utente.
        Per cambiare una parte di un file esistente passa `file`, `cerca` (un blocco
        di righe copiato ESATTO dal file, unico) e `contenuto` (le righe che lo
        sostituiscono): costa molto meno che riscrivere il file intero.
        Se hai gia' il contenuto COMPLETO di un file, passalo in `file` (percorso
        relativo al progetto) e `contenuto` (il file intero), senza `cerca`: viene
        scritto cosi' com'e', subito. `istruzioni` fa scrivere il file a un altro modello:
        con KAIROS_DEDALO_SENZA_DELEGA=1 (default) e' rifiutato, il file lo scrivi tu."""
        p = _safe_path(nome)
        avviso_nome = ""
        nome, p, avviso_dest = _applica_destinazione(nome, p)
        if avviso_dest:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.destinazione_fissa_task", avviso_dest)
        avviso_nome += avviso_dest
        if not avviso_dest and not p.exists() and (simile := _progetto_simile(nome)) is not None:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.progetto_simile_task", f"{nome}->{simile.name}")
            avviso_nome += f"[project '{nome}' does not exist: using '{simile.name}']\n"
            nome, p = simile.name, simile
            nome, p, avviso_dest = _applica_destinazione(nome, p)
            avviso_nome += avviso_dest
        before = (dedalo_esecuzioni._file_del_progetto(p)
                  if p.is_dir() and dedalo_esecuzioni._PROBE_CREATION.search(instruction + "\n" + istruzioni) else None)
        result = _esegui_task_su(nome, p, istruzioni, file, contenuto, run_context, cerca)
        dedalo_esecuzioni.remember_probe_writes(p, before, instruction + "\n" + istruzioni)
        return _osserva(avviso_nome + result)

    def _esegui_task_su(nome: str, p: Path, istruzioni: str, file: str, contenuto: str,
                        run_context, cerca: str = "") -> str:
        if fatto := rifiuto_segnaposto(file, contenuto, cerca, istruzioni):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.segnaposto_scrittura")
            return fatto
        if not p.exists():
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.progetto_inesistente_task", nome)
            # 01/10: senza la strada il modello allucinava un [IMMAGINE:] (0/2 a
            # temperatura 0); con la strada chiama clona_progetto 3/3.
            return (f"'{nome}' does not exist in the sandbox: create it first with "
                    f"clone_project(name='{nome}'), then retry execute_task.")
        if _e_kairos_vivo(p):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.kairos_vivo_rifiutato")
            return "REFUSED: that is the LIVE Kairos. Work on myself only in a separate worktree."
        _checkpoint(p)
        _registra_stato_lavoro(p)
        if cerca and not file:
            # O2 16/11: 4 chiamate con `cerca` e senza `file`. Il file e' quello
            # che contiene il blocco, se e' uno solo.
            # Solo i file tracciati (il checkpoint li ha appena aggiunti): niente target/ o node_modules/.
            candidati = [f for f in _git(["ls-files"], p).splitlines()
                         if (p / f).is_file() and cerca in (p / f).read_text(encoding="utf-8", errors="replace")]
            if len(candidati) != 1:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.cerca_file_ambiguo", len(candidati))
                return (f"`search` found in {len(candidati)} files: pass `file` too "
                        "(path relative to the project).")
            file = candidati[0]
        if file and cerca:
            # O2 16/11: Dedalo riscriveva il file intero a ogni passo
            # (~9.400 caratteri per chiamata); ora si sostituisce solo il blocco.
            bersaglio = (p / file.strip()).resolve()
            if p.resolve() not in bersaglio.parents or not bersaglio.is_file():
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.cerca_file_inesistente", file)
                return f"{file} does not exist: pass the whole file in `content`, without `search`."
            attuale = bersaglio.read_text(encoding="utf-8", errors="replace")
            volte = attuale.count(cerca)
            if volte != 1:
                # 23/11: il rifiuto rimanda al file, ma il conto delle riletture del turno lo vietava anche
                # a un Dedalo fresco che non l'aveva mai letto: inventava le righe da cercare.
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.cerca_non_unico", volte)
                _riapri_riletture(bersaglio)
                return (f"`search` (the SEARCH lines) found {volte} times in {file}, it must be found exactly once: "
                        "copy a longer block verbatim from the file (cat it first if unsure).")
            contenuto = attuale.replace(cerca, contenuto, 1)
        if file and (contenuto or not istruzioni):
            # 01/10: Dedalo dettava il file intero e lo scrittore lo riscriveva
            # (~700 token generati, e la ripresa ricalcolava ~2.000 token, R11).
            if _e_file_di_test(file) and not _prova_propria(file) and _runner_gia_assente(ctx, p):
                return _stop_test_assenti(f"refused to write {file}")
            esistente = (p / file.strip()).resolve()
            if (p.resolve() in esistente.parents and esistente.is_file()
                    and esistente.read_text(encoding="utf-8", errors="replace") == contenuto):
                return _riscrittura_identica(ctx, file)
            ctx.extra.pop("dedalo_riscritture_identiche", None)
            # 30/11: «(unchanged — see disk)» scritto con nome riduceva un sorgente ricevuto di 1219 righe a 1.
            visto = _testo_del_turno(run_context)
            if (not cerca and contenuto.strip()
                    and (ridotto := _riduce_un_sorgente(file, contenuto, progetto=p, minimo=30, contesto=visto))
                    and ridotto[2] not in dedalo_esecuzioni._creati_da_dedalo(p)):
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.file_intero_riduce_sorgente", file)
                return (f"REFUSED: this would replace {file} ({ridotto[0]} lines) with {ridotto[1]} lines. "
                        "Nothing was written. To change part of it, use execute_task with file, search and "
                        "content; to keep it as it is, do not return it.")
            # A whole-file write that drops existing top-level definitions is a truncated copy, not a fix.
            # Removing one on purpose stays possible with `cerca` (the block shown, nothing else lost).
            if (not cerca and p.resolve() in esistente.parents
                    and (tolte := _definizioni_tolte_da_riscrittura(esistente, contenuto))
                    and file.strip() not in dedalo_esecuzioni._creati_da_dedalo(p)):
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.riscrittura_toglie_definizioni", tolte)
                return (f"REFUSED: this whole-file write of {file} would delete {len(tolte)} existing "
                        f"definitions ({', '.join(tolte[:8])}{', ...' if len(tolte) > 8 else ''}). "
                        "Nothing was written. Change only the lines that need it: execute_task with file, "
                        "search (the current lines, copied) and content.")
            if rifiuto := _rifiuto_fuori_dal_verdetto(p, file, visto) or _rifiuto_senza_controllo(p, file):
                return rifiuto
            scritto = scrivi_file(p, file, contenuto, contesto=visto)
            if scritto is None:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.rifiuto_scrittura_task", file)
                return rifiuto_scrittura(p, file)
            _segna_scrittura(p, scritto)
            return _dopo_la_scrittura(nome, p, f"files written: {scritto}", istruzioni or f"wrote {scritto}")
        if not istruzioni:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.task_senza_contenuto")
            return "nothing to write: pass `file` and `content`, or `instructions`."
        if config.DEDALO_SENZA_DELEGA:
            # 16/11: lo scrittore e' lo stesso modello di Dedalo. Delegare a lui il file
            # intero lo genera una volta nel sotto-giro (~1.800 token) e Dedalo lo riscrive per
            # intero subito dopo. Il file lo scrive Dedalo, una volta sola.
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.istruzioni_senza_delega_rifiutate")
            return ("REFUSED: `instructions` makes another model write the whole file, and you would "
                    "then write it again. Write it yourself: `file` and `content` (the whole file), "
                    "or `file`, `search` and `content` to replace one block.")
        messaggi_prima = list(getattr(run_context, "messages", None) or [])
        if (
            messaggi_prima
            and getattr(messaggi_prima[-1], "role", None) == "assistant"
            and getattr(messaggi_prima[-1], "tool_calls", None)
        ):
            # Agno ha gia' accodato la risposta assistant che contiene questa
            # tool call. Lo scrittore deve riprendere il prompt che l'ha
            # provocata, non la chiamata stessa (R11).
            messaggi_prima.pop()
        istruzioni_scrittura = istruzioni
        if richiesta.strip():
            from kairos.core.ingresso import riduci

            # La parafrasi del regista puo' contraddire il contratto originale.
            # Lo scrittore riceve anche la richiesta letterale in coda al compito;
            # gli ingressi voluminosi mantengono la vista e il lettore del turno.
            istruzioni_scrittura += (
                "\n\n# User request (verbatim)\n\n" + riduci(richiesta)
            )
            logger.info("Dedalo writer: original request kept in the task")
        scritti, errore = _scrivi_col_modello(
            p, istruzioni_scrittura,
            **({"messaggi_prima": messaggi_prima} if messaggi_prima else {}),
        )
        messaggi_corsa = getattr(run_context, "messages", None)
        if messaggi_corsa and len(messaggi_prima) > len(messaggi_corsa):
            # La richiesta dello scrittore non deve sparire alla ripresa del
            # tool-loop: il suo prompt e la risposta precedono la tool call
            # che Agno completera' col risultato della scrittura.
            messaggi_corsa[:-1] = messaggi_prima
        if errore:
            return errore
        return _dopo_la_scrittura(nome, p, "files written: " + ", ".join(scritti), istruzioni)

    def _dopo_la_scrittura(nome: str, p, out: str, istruzioni: str) -> str:
        _git(["add", "-A"], p)   # anche i file NUOVI entrano nel diff
        # 06/10: dopo un runner vuoto Dedalo inventava *_test.go / main_test.go
        # e poi annullava/riscriveva in loop. I file di test nuovi si rifiutano.
        if _runner_gia_assente(ctx, p):
            nuovi = [
                n for n in _git(
                    ["diff", "--cached", "--name-only", "--diff-filter=A"], p
                ).splitlines()
                if n.strip() and _e_file_di_test(n.strip()) and not _prova_propria(n)
            ]
            if nuovi:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.file_di_test_rifiutati", nuovi)
                for rel in nuovi:
                    candidato = p / rel
                    if candidato.is_file():
                        candidato.unlink()
                    _git(["rm", "-f", "--cached", "--ignore-unmatch", rel], p)
                _git(["add", "-A"], p)
                _registra_stato_lavoro(p)
                _log_lavoro(nome, f"task FERMATO: file di test rifiutati: {nuovi}")
                return _stop_test_assenti(
                    f"test files rejected: {', '.join(nuovi)}")
        _registra_stato_lavoro(p)
        hash_attuale = _staged_hash(p)
        if hash_attuale == _ultimo_diff.get(nome):
            # ⛔ Stesso diff (o ancora nessuno) del giro precedente: non e' un
            # altro tentativo, e' lo stesso risultato riscritto. Il modello non
            # se ne accorge da solo (misurato: 22 di fila) - glielo si dice qui.
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.task_risultato_identico")
            _log_lavoro(nome, f"task FERMATO: risultato identico al giro prima: {istruzioni}")
            return ("STOP: this task produced the SAME result as the previous "
                    "turn (same diff, or still no changes). Work is not advancing: "
                    "Do NOT call execute_task again with the same instructions. "
                    "Report the block instead of retrying.")
        _ultimo_diff[nome] = hash_attuale
        if hash_attuale == _EMPTY_DIFF:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.task_senza_modifiche")
            _log_lavoro(nome, f"task senza modifiche: {istruzioni}")
            return f"Wrote, but nothing changed:\n{out[-800:]}"
        from kairos.core import guardia_uscita
        guardia_uscita.registra_prova_mancante("dedalo", str(p.resolve()), True)
        diff = _git(["diff", "--cached", "--stat"], p)
        dettaglio = _git(["diff", "--cached"], p)[:3500]
        _log_lavoro(nome, f"task: {istruzioni} → {' '.join(diff.split()[-4:])}")
        _diff_ok_path(nome).write_text(_staged_hash(p, _scarti_staged(p)), encoding="utf-8")
        tolti, firme_cambiate = _nomi_tolti(p)
        accusati = dedalo_esecuzioni.nomi_con_firma_sbagliata(richiesta)
        firme_cambiate = [
            (prima, dopo) for prima, dopo in firme_cambiate
            if not any(re.search(rf"\b{re.escape(n)}\b", prima) for n in accusati)
        ]
        avvisi = [
            f"⚠️ SIGNATURE CHANGED: {prima} -> {dopo}"
            for prima, dopo in firme_cambiate
        ]
        if firme_cambiate:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.firma_cambiata_avviso", firme_cambiate)
            avvisi.append(
                "The old forms existed before and other code (tests first) calls them: "
                "if nobody asked you to change them, put them back with the same signature."
            )
        if tolti:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.nomi_rimossi_avviso", tolti)
            avvisi.append(
                f"⚠️ NAMES REMOVED: {', '.join(tolti)}. They existed before and other code "
                "(tests first) calls them: if nobody asked you to remove them, "
                "put them back with the same signature."
            )
        avviso = "\n".join(avvisi) + ("\n\n" if avvisi else "")
        # Harness interno: non è una scelta del modello (né nel suo schema tool).
        def _comando_gabbia(n, c, run_context=None):
            return _esegui_comando(n, c, run_context, origine="gabbia")
        verifica = _verifica_dopo_scrittura(nome, p, _comando_gabbia)
        # La richiesta originale del turno, non le parafrasi prodotte dai daimon.
        verifica += _verifica_contratto(
            nome, p, richiesta, _comando_gabbia,
        )
        nota_nomi = dedalo_esecuzioni.nota_nomi_mancanti(richiesta, _note_osservazione)
        nota_nomi += dedalo_esecuzioni.nota_carattere_tagliato(richiesta, _note_osservazione)
        nota_nomi += _nota_prove_nel_sorgente(richiesta, p)
        nota_nomi += _nota_protocolli(p)
        nota_nomi += _nota_chiamanti(p)
        risultato = (
            f"{avviso}PROPOSED CHANGES (already in the project, reversible):\n{diff}\n\n"
            f"DIFF:\n{dettaglio}\n\n(use confirm_work to commit, "
            f"undo_last to discard everything)"
            + verifica
            + nota_nomi
        )
        if config.DEMIURGO_CORREGGE_DEDALO and len(risultato) > config.DAIMON_TETTO_RISULTATO:
            contenuto = _contenuto_finale_se_il_diff_non_entra(
                p, config.DAIMON_TETTO_RISULTATO - len(avviso) - len(verifica),
            )
            if contenuto:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.contenuto_finale_al_posto_del_diff")
                return (
                    f"{avviso}{contenuto}\n\n(use confirm_work to commit, "
                    f"undo_last to discard everything)"
                    + verifica
                    + nota_nomi
                )
        return risultato

    _note_osservazione: dict = {}   # per chiamata di Dedalo: il contatore dei rifiuti non vive nello stato del turno

    @model_tool('run_command', 'Run ONE command in the project sandbox, without a shell. Allowed: python, node, pytest, npm test, g++, go, cargo, javac, java, ls, cat, head, tail, grep, git status/log/diff and a project executable. Name is the project name from the request; command is one command line.', {'nome': 'name', 'comando': 'command'})
    def esegui_comando(nome: str, comando: str, run_context=None) -> str:
        """Lancia UN comando nella cartella del progetto, dentro la gabbia (non e' una shell).

        Comandi ammessi: python, node, pytest, npm test, g++, go, cargo, javac, java,
        ls, cat, head, tail, grep, git status/log/diff, e un eseguibile del progetto (./check).

        Args:
            nome: il nome del progetto scritto nella richiesta, non il nome del comando.
            comando: un solo comando, per esempio `python check.py` o `node check.js`.
        """
        p = directory_comando({"nome": nome}) if dedalo_esecuzioni._PROBE_CREATION.search(instruction) else None
        before = dedalo_esecuzioni._file_del_progetto(p) if p is not None and p.is_dir() else None
        result = _esegui_comando(nome, comando, run_context, origine="modello")
        if p is not None:
            dedalo_esecuzioni.remember_probe_writes(p, before, instruction)
        return _osserva(result)

    def directory_comando(argomenti: dict[str, Any]) -> Path:
        """Espone alla guardia la directory effettiva, senza eseguire il comando."""
        nome = str(argomenti.get('name') or argomenti.get('nome') or '')
        _, p, avviso = _applica_destinazione(nome, _safe_path(nome))
        if not avviso and not p.is_dir():
            p = _progetto_simile(nome, anche_se_solo=True) or p
        return p

    esegui_comando.directory_lavoro = directory_comando
    esegui_task.is_write_call = lambda arguments: bool(arguments.get("file") or arguments.get("search"))
    esegui_comando.is_write_call = lambda arguments: bool(
        _HEREDOC.fullmatch(str(arguments.get("command") or "").strip())
    )

    def _osserva(testo: str) -> str:
        return testo + dedalo_esecuzioni.nota_osservazione(testo, _note_osservazione)

    def _esegui_comando(
        nome: str, comando: str, run_context=None, *, origine: str = "modello",
    ) -> str:
        """Come ``esegui_comando``, e se il controllo passa sul codice invariato lo dice a Dedalo."""
        from kairos.core import guardia_uscita

        if fatto := rifiuto_segnaposto(comando):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.segnaposto_comando")
            return fatto
        eventi = guardia_uscita.stato_estensioni().setdefault("dedalo_esecuzioni", [])
        prima = len(eventi)
        non_applicati = _salva_file_in_testo_del_giro(run_context, nome)
        testo = _esegui_comando_grezzo(nome, comando, run_context, origine=origine)
        return (non_applicati + testo + dedalo_esecuzioni.nota_controllo(eventi[prima:])
                + righe_nuove.note_after_run(eventi, eventi[prima:])
                + dedalo_esecuzioni.nota_conflitto_di_prova(testo, comando.strip()))

    def _esegui_comando_grezzo(
        nome: str, comando: str, run_context=None, *, origine: str = "modello",
    ) -> str:
        """Come ``esegui_comando``, con ``origine`` per il cartellino (non esposto al modello)."""
        p = _safe_path(nome)
        avviso_nome = ""
        nome, p, avviso_dest = _applica_destinazione(nome, p)
        if avviso_dest:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.destinazione_fissa_comando", avviso_dest)
        avviso_nome += avviso_dest
        if not avviso_dest and not p.is_dir():
            if (simile := _progetto_simile(nome, anche_se_solo=True)) is not None:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.progetto_simile_comando", f"{nome}->{simile.name}")
                p, avviso_nome = simile, (
                    avviso_nome
                    + f"[project '{nome}' does not exist: using '{simile.name}']\n"
                )
                nome, p, avviso_dest = _applica_destinazione(nome, p)
                avviso_nome += avviso_dest
        if not p.is_dir():
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.progetto_inesistente_comando", nome)
            # 02/10: col nome sbagliato si rispondeva «cargo non c'e'»
            # (docker lanciato in una cartella inesistente) e Dedalo ci credeva.
            return (f"'{nome}' does not exist in the sandbox: check the project "
                    "name with list_projects.")
        radice = p.resolve()
        base, resto = _cd_in_sottocartella(comando.strip(), radice)
        c, filtri = _senza_contorno_shell(resto, radice)
        # Wrapper del progetto: stessa versione Maven/Gradle con cui il progetto si costruisce.
        c = _con_wrapper_progetto(c, base, radice)
        argomenti = _argomenti(c)
        sottodir = base.relative_to(radice).as_posix()
        # 08/10, stesso esercizio: g++ compilava ma `./check` era fuori whitelist, e il
        # codice C++ non si poteva mai provare. Un eseguibile dentro il progetto si lancia.
        eseguibile = (base / argomenti[0]).resolve() if argomenti and argomenti[0].startswith("./") else None
        locale = (
            eseguibile is not None and eseguibile.is_relative_to(radice)
            and eseguibile.is_file() and os.access(eseguibile, os.X_OK)
        )
        if argomenti and argomenti[0] == "rm" and len(argomenti) > 1 \
                and not any(a.startswith("-") for a in argomenti[1:]):
            # 08/10: un check.go di Dedalo nel pacchetto sbagliato
            # rompeva la compilazione e Dedalo non poteva toglierlo (15 chiamate, poi
            # il Ciclope). Kairos non cancella mai: un file creato da Dedalo (non nel
            # checkpoint del progetto) si sposta in .cestino_dedalo/, che i compilatori
            # ignorano; i file che c'erano gia' non si toccano.
            spostati, rifiutati = [], []
            if _esegui_figlio(["git", "rev-parse", "--verify", "HEAD"], p).returncode != 0:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.rm_senza_punto_di_partenza")
                return (avviso_nome + "Not running: the project has no starting point, "
                        "I cannot tell which files are yours. Rewrite the file instead of removing it.")
            # nel checkpoint (HEAD) = c'era gia'; i file nuovi di Dedalo non ci sono.
            # 08/10 notte: ogni intervento committa un checkpoint, quindi il
            # check.go del Dedalo precedente era in HEAD e non si poteva togliere. Sono di
            # Dedalo i file che ha CREATO lui (registro di scrivi_file); review codex 09/10:
            # dedurli dai commit «checkpoint» prendeva anche i file dell'utente.
            del_progetto = set(_git(["ls-tree", "-r", "--name-only", "HEAD"], p).splitlines())
            registro = p / ".git" / "kairos_dedalo_creati"
            if registro.is_file():
                del_progetto -= set(registro.read_text(encoding="utf-8").split())
            for arg in argomenti[1:]:
                f = (p / arg).resolve()
                if (not f.is_file() or not f.is_relative_to(p.resolve())
                        or f.relative_to(p.resolve()).as_posix() in del_progetto):
                    from kairos.core import guardia_uscita
                    guardia_uscita.scatto("dedalo.rm_rifiutato", arg)
                    rifiutati.append(arg)
                    continue
                cestino = p / ".cestino_dedalo"
                cestino.mkdir(exist_ok=True)
                f.rename(cestino / f"{f.name}.{time.time_ns()}")  # Windows refuses an existing target
                spostati.append(arg)
            if spostati:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.rm_in_cestino", spostati)
                _git(["add", "-A"], p)
                from kairos.core import guardia_uscita

                # Lo stato netto cambia anche togliendo: un progetto tornato com'era non e' «scritto
                # e mai eseguito». Senza un riferimento del turno non c'e' stato da riallineare.
                if guardia_uscita.stato_lavoro("dedalo", str(radice)) is not None:
                    _registra_stato_lavoro(p)
            return (avviso_nome + (f"moved to .cestino_dedalo/ (not deleted): {', '.join(spostati)}. " if spostati else "")
                    + (f"Not removed (project files or missing): {', '.join(rifiutati)}." if rifiutati else "")).strip()
        bin_test_js = _bin_test_js(argomenti, base, radice)
        if _runner_test_js(argomenti):
            # Un controllo host positivo non puo' aggirare un probe backend negativo.
            locale = bin_test_js is not None
        if (not locale and _indice_script_test_js(argomenti) is None and bin_test_js is None
                and not _TOOL_DOCUMENTATION.fullmatch(comando)
                and not _GO_ENV.fullmatch(c) and not any(
                c == w.strip() or c.startswith(w) for w in _CMD_WHITELIST)):
            # 03/10, gara: «Chiedi all'utente» chiudeva il turno con una domanda
            # (17 su 165) e il lavoro restava a meta'. Il prompt dice di proseguire.
            # 04/10, K5: su install JS il messaggio generico spingeva a npm test
            # senza node_modules; meglio indirizzare allo smoke con node.
            if _e_install_rete(c) or _runner_test_js(argomenti):
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.install_rete_rifiutato", c)
                return (f"Command not on whitelist: '{c}'. Not running. "
                        "Installing from the network is not allowed. Verify with "
                        "`node -e '...'` or `node file.js`, or with "
                        "an existing package.json script backed by installed local dependencies (node_modules). "
                        "Continue without it: in the result write what you "
                        "could not test.")
            # 24/11, giro 16: `sed -i`, `mkdir`, `chmod`... non sono "fuori elenco" per caso: sono
            # scritture, e il messaggio giusto e' quello che indica lo strumento che scrive.
            scrittura = bool(argomenti) and (
                argomenti[0] in {"mkdir", "chmod", "touch", "cp", "mv", "tee"}
                or bool(_SCRIVE_FILE.search(_senza_virgolette.sub('""', c))))
            coda_scrittura = (" " + _RIFIUTO_SCRITTURA_SHELL) if scrittura else ""
            # R13: `cd /tmp/... && <smoke>` in gabbia spesso nasconde un lavoro
            # descritto in chat ma mai scritto sul disco.
            if (
                config.DEMIURGO_CORREGGE_DEDALO
                and (c == "cd" or c.startswith("cd "))
            ):
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.cd_rifiutato", c)
                return (
                    f"Command not on whitelist: '{c}'. Not running. You are already "
                    "in the project directory: `cd SUBFOLDER && command` only for an "
                    "existing subfolder of the project. If the code is "
                    "only in chat, it is not on disk: call execute_task "
                    "(file+content or instructions), then verify with python/"
                    "pytest without cd."
                )
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.comando_fuori_whitelist", c)
            return (f"Command not on whitelist: '{c}'. Not running. Allowed "
                    f"commands: {', '.join(w.strip() for w in _CMD_WHITELIST)}. "
                    "Continue without it: verify with one of these or by rereading "
                    "the code, and in the result write what you could not test." + coda_scrittura)
        # 08/10: `ls /`, `find /`, `cat /benchmarks/...` giravano
        # davvero fuori dalla gabbia (40 chiamate a giro a cercare i test nascosti).
        # Fuori dal progetto vale solo cio' che la richiesta nomina (la cartella
        # dell'utente su cui gira il suo script); senza richiesta non si limita.
        richiesta = next(
            (str(getattr(m, "content", "") or "") for m in getattr(run_context, "messages", None) or []
             if getattr(m, "role", None) == "user"),
            "",
        )
        # 10/10 g2/g3: vedi `_citati_assoluti_da_richiesta` (// e relativi src/main).
        citati = _citati_assoluti_da_richiesta(richiesta)
        # 08/10: `cat > file.h << 'EOF'` girava come `cat` con
        # argomenti strani; i file corretti non venivano mai scritti, per 40 chiamate.
        # 08/10 notte, ablazione sui 10 Dedalo peggiori: 139 `cat > file << 'EOF'`
        # rifiutati nel giro, e il vizio resta con qualunque prompt. Il contenuto e'
        # tutto li': si accetta come scrittura del file, dentro il progetto.
        heredoc = _HEREDOC.fullmatch(c)
        if heredoc:
            file, contenuto = heredoc.group(1).strip("'\""), heredoc.group(3)
            # 24/11, Inkling: 26 file interi persi per una riga dopo la marca
            # (`g++ ...`, `node check.js`): il file si scrive, il resto non si esegue.
            resto = (heredoc.group(4) or "").strip()
            # «NO TESTS RUN»: il resto e' testo ricopiato, un suo `echo All tests passed`
            # non deve valere come prova passata (`daimon._prova_passata`).
            coda = (f"\nNot run, NO TESTS RUN (one command per call): the lines after {heredoc.group(2)}. "
                    f"Send them with a separate run_command call:\n{resto}" if resto else "")
        if heredoc and config.DEDALO_NO_SCRITTURA_SHELL:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.heredoc_instradato", file)
            # 17/11: la scrittura via shell aggirava registro, controllo rosso-prima e diff.
            # Il Dedalo fresco ha esegui_task solo sul codice (dal 25/11; prima solo esegui_comando: 126 heredoc rifiutati, mai
            # scritto un file): la stessa scrittura passa da esegui_task, con gli stessi controlli.
            esito = _esegui_task_su(nome, p, "", file, contenuto, run_context)
            # La coda solo a file sul disco: dopo un rifiuto non c'e' niente da provare.
            sul_disco = p / file
            return avviso_nome + esito + (
                coda if sul_disco.is_file() and sul_disco.read_text(encoding="utf-8", errors="replace") == contenuto
                else "")
        if heredoc:
            if _e_file_di_test(file) and not _prova_propria(file) and _runner_gia_assente(ctx, p):
                return _stop_test_assenti(f"refused to write {file}")
            # 7 riscritture identiche, ognuna «file scritto», stesso
            # fallimento; come esegui_task, il fatto che non cambia nulla.
            esistente = (p / file).resolve()
            if (p.resolve() in esistente.parents and esistente.is_file()
                    and esistente.read_text(encoding="utf-8", errors="replace") == contenuto):
                return avviso_nome + _riscrittura_identica(ctx, file) + coda
            ctx.extra.pop("dedalo_riscritture_identiche", None)
            if rifiuto := (_rifiuto_fuori_dal_verdetto(p, file, _testo_del_turno(run_context))
                           or _rifiuto_senza_controllo(p, file)):
                return avviso_nome + rifiuto
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.heredoc_scritto_in_shell", file)
            scritto = scrivi_file(p, file, contenuto, contesto=_testo_del_turno(run_context))
            if scritto is None:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.rifiuto_scrittura_heredoc", file)
                return rifiuto_scrittura(p, file)
            _segna_scrittura(p, scritto)
            # 09/10 go-hexadecimal (scatola 20261009-164009-3 riga 45): Dedalo fresco
            # scrive solo con esegui_comando/`cat >`; senza registra il SEGNALE del
            # Demiurgo restava «file modificati: NESSUNO» anche a file cambiato.
            if (p / ".git").exists():
                _registra_stato_lavoro(p)
            return avviso_nome + f"file written: {scritto}{coda}"
        if config.DEDALO_NO_SCRITTURA_SHELL and _SCRIVE_FILE.search(_senza_virgolette.sub('""', c)):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.scrittura_shell_rifiutata", c)
            return avviso_nome + _RIFIUTO_SCRITTURA_SHELL
        # Un operatore tra virgolette e' un argomento letterale (`grep "<<<<<<" f`, 6 rifiuti a torto
        # nel giro 16): conta solo quello fuori dalle virgolette.
        nudi = [a for a in _ARGOMENTO.findall(c)[1:] if a[0] not in "'\""]
        if any(a in {">", ">>", "<<", "|", "||", "&&", ";", "2>"} or a.startswith(("<<", ">")) for a in nudi):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.operatori_shell_rifiutati", c)
            return ("Not running: run_command is not a shell (no >, <<, |, &&, ;). "
                    f"The only pipe allowed is a final filter: {_FORME_FILTRO} (from stdin, no file). "
                    "A last `|| true` or `|| echo TEXT` (alone, without a pipe) is allowed too. "
                    "No xargs or -exec: `grep -rn PATTERN DIR` and `grep -rl PATTERN --include='*.ext' .` search "
                    "many files; `sed -n 'A,Bp' FILE` and `grep -n PATTERN FILE` read a file directly. "
                    "Anything else: run the program alone. "
                    + _SCRIVI_CON_ESEGUI_TASK + "return the file in full in the reply: one "
                    "line with the relative path, then the ``` block with the content"
                    + _BLOCCO_DI_MODIFICA_IN_TESTO + ". It is saved before the next command. "
                    "Then run one command at a time.")
        # Review codex 08/10: anche `..`, i symlink e i percorsi dentro le opzioni
        # (`--basetemp=/tmp/x`, `-MF/tmp/d`) uscivano dalla gabbia.
        def _percorsi(arg: str) -> list[str]:
            pezzi = [arg, arg.split("=", 1)[1]] if "=" in arg else [arg]
            if "=" not in arg and arg.startswith("-"):
                percorso = re.search(r"[A-Za-z]:[\\/]|[\\/]", arg)
                if percorso:
                    pezzi.append(arg[percorso.start():])
            return [x for x in pezzi if x and not x.startswith("-")]

        # Le cache delle dipendenze si leggono (mai si scrivono): solo con un programma che non puo' scrivere.
        # A numeric print range reads dependency sources too; arbitrary sed scripts can write or execute.
        read_only_sed = (
            len(argomenti) >= 4 and argomenti[:2] == ["sed", "-n"]
            and re.fullmatch(r"[1-9]\d*(?:,(?:[1-9]\d*|\$))?p", argomenti[2]) is not None
            and all(not a.startswith("-") for a in argomenti[3:])
        )
        solo_lettura = bool(argomenti) and (argomenti[0] in _SOLO_LETTURA or read_only_sed)

        def _esce(x: str) -> bool:
            dove = (base / x).resolve()
            if dove.is_relative_to(radice):
                return False
            if solo_lettura and _in_cache_dipendenze(dove):
                return False
            if _destinazione_canonica() is not None:
                return True
            assoluto = bool(Path(x).root)
            if assoluto and not richiesta:
                return False   # senza richiesta non si sa cosa e' citato: come prima
            return not (assoluto and dove.exists()
                        and any(dove.is_relative_to(r) for r in citati))

        fuori = [x for a in argomenti[1:] for x in _percorsi(a) if _esce(x)]
        if not fuori and solo_lettura and (seguito := _opzione_che_segue_link(argomenti)) and any(
                not (base / x).resolve().is_relative_to(radice)
                for a in argomenti[1:] for x in _percorsi(a)):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.symlink_cache_rifiutato", seguito)
            # fuori dal progetto si arriva solo in una cache dipendenze (`_esce` ha gia' deciso)
            return (f"Not running: '{seguito}' follows symlinks, and a link inside a dependency cache "
                    "can lead outside it. Search the cache without following links: `grep -r PATTERN DIR` "
                    "(not -R / --dereference-recursive), `find DIR ...` and `ls DIR` without -L, -H, -follow.")
        if fuori:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.fuori_progetto_rifiutato", fuori[0])
            return (f"Not running. Outside the project: '{fuori[0]}'. You only work inside '{nome}': you are already "
                    "in its folder, use relative paths. Do not search for paths that do not exist on "
                    "this machine (e.g. hidden tests): use the output already in "
                    "the request and test the code with your own script. Dependency sources "
                    "(Go module cache, ~/.cargo/registry, ~/.m2/repository, Python lib/pythonX.Y "
                    "with its site-packages) are readable with "
                    "ls, cat, head, tail, wc, grep, find, by absolute path.")
        avviso_nome += _nota_verifica_senza_scrittura(c, p)
        # 04/10, K5: find in sola lettura — -exec/-delete aprono scrittura/esecuzioni.
        if (c == "find" or c.startswith("find ")) and _FIND_AZIONI.intersection(_argomenti(c)):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.find_azione_rifiutata", c)
            return (f"Command not on whitelist: '{c}'. Not running. find is "
                    "read-only: no -exec, -delete, -ok, -fprint, -fls. "
                    "Continue without it: verify with ls or grep.")
        # 06/10: dopo il primo runner vuoto Dedalo richiamava go test a oltranza
        # (one task: STOP x12). Non rieseguire: la prova e' gia' registrata.
        if _e_test_runner(c) and not _prova_propria(c) and _runner_gia_assente(ctx, p):
            # come _esito_o_stop: niente comandi letterali (java-connect g1)
            n = len(_prove_test_assenti(ctx, p))
            return _stop_test_assenti(f"already checked, {n} empty searches")
        # review codex2 04/10: `go run` compila ed esegue cio' che gli si passa,
        # quindi solo dentro il progetto (niente percorsi assoluti ne' `..`).
        # Niente opzioni (-exec=, -toolexec=, -overlay=, -modfile= portano fuori)
        # e ogni argomento, link compresi, deve risolversi dentro il progetto.
        if c.startswith("go run ") and any(
                a.startswith("-") or not (base / a).resolve().is_relative_to(p.resolve())
                for a in _argomenti(c)[2:]):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.go_run_limitato", c)
            return (f"Command not on whitelist: '{c}'. Not running. go run only on "
                    "files and packages inside the project, with no options.")
        if not _e_lettura(c) and not _e_solo_compilazione(c):
            from kairos.core import guardia_uscita
            guardia_uscita.registra_prova_mancante("dedalo", str(p.resolve()), False)
        argv = _argomenti(c)
        # `java` e' runtime whitelist (10/10): se manca non deve
        # cadere nel ramo FileNotFoundError da ls/cat («scrivi script .py») —
        # java-bottle-song g1 20261010-033714-3 riga 82: Dedalo macinava
        # python -c / which javac dopo quel messaggio.
        # ./mvnw come ./gradlew: il wrapper ha bisogno di java sull'host (o in immagine).
        # Forme Windows mvnw.cmd / gradlew.bat: stem → stesso percorso (regola 11).
        primo = argv[0] if argv else ""
        stem_comp = _stem_programma(primo) if primo else ""
        if primo in {"go", "cargo", "gradle", "mvn", "javac", "java", "rustc", "g++"} or (
                _e_wrapper_java(primo)):
            compilatore = primo
        else:
            compilatore = ""
        programma_host = "java" if stem_comp in {"gradlew", "mvnw"} else compilatore
        in_container = compilatore == "g++" and config.DEDALO_COMPILATORI_IN_CONTAINER
        if compilatore and os.environ.get("KAIROS_ESEGUI_CONTENITORE"):
            # Probe the same destination that will execute the build, never the host PATH.
            try:
                presente = _run_gruppo(
                    ["sh", "-c", 'command -v "$1" >/dev/null 2>&1', "sh", programma_host],
                    base, os.environ.copy(), 10,
                ).returncode == 0
            except (OSError, subprocess.SubprocessError):
                presente = False
            fallback = not presente
        else:
            fallback = bool(compilatore) and (in_container or shutil.which(programma_host) is None)
        if fallback:
            immagine = config.DEDALO_IMMAGINE_COMPILATORI
            non_verificabile = (
                f"NOT VERIFIABLE: '{programma_host}' is not on this machine. "
                "The code was NOT compiled or tested: in the result write "
                "«not verified», not «it works»."
            )
            if not immagine or shutil.which("docker") is None:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.compilatore_assente_senza_immagine", programma_host)
                return non_verificabile
            try:
                ispezione = _esegui_figlio(
                    ["docker", "image", "inspect", immagine], p,
                )
                if ispezione.returncode != 0:
                    from kairos.core import guardia_uscita
                    guardia_uscita.scatto("dedalo.compilatore_immagine_assente", programma_host)
                    return non_verificabile
                # L'argv e' gia' validato: ripassarlo in shlex perde le barre Windows.
                # Il progetto e' montato solo in /w: il suo path assoluto dell'host diventa /w
                # (18/11: «No such file» e un lavoro verificato annullato).
                # shortcut: solo il path del progetto, con «/»; un path Windows resta col resto in «\».
                radice = str(p.resolve())
                argv = [a.replace(radice, "/w") for a in argv]
                if in_container:
                    argv[1:1] = _flag_cmake(p)
                rust = []
                if compilatore in {"cargo", "rustc"}:
                    rust = [
                        "-e", "RUSTUP_HOME=/tmp/rustup",
                        "-e", "CARGO_HOME=/tmp/cargo",
                        "-e", "PATH=/tmp/cargo/bin:/usr/local/go/bin:/usr/local/sbin:"
                        "/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                        "--mount",
                        f"type=image,source={immagine},target=/tmp/rustup,"
                        "image-subpath=root/.rustup",
                        "--mount",
                        f"type=image,source={immagine},target=/tmp/cargo,"
                        "image-subpath=root/.cargo",
                    ]
                if compilatore == "cargo":
                    ambiente, rete = _ambiente_esecuzione()
                    for chiave, valore in _ambiente_cargo(ambiente, rete).items():
                        rust.extend(("-e", f"{chiave}={valore}"))
                go = []
                if compilatore == "go" and argv[1:2] in (["build"], ["test"], ["run"], ["vet"]):
                    ambiente, rete = _ambiente_esecuzione()
                    for chiave, valore in _ambiente_go(base, ambiente, rete).items():
                        go.extend(("-e", f"{chiave}={valore}"))
                    # HOME=/tmp e --user nascondono la cache sotto /root nell'immagine.
                    # Si monta solo se esiste, nel percorso accessibile al nostro utente.
                    cache = _esegui_figlio([
                        "docker", "run", "--rm", immagine, "sh", "-c",
                        'cache=$(go env GOMODCACHE) && test -d "$cache" && printf "%s" "$cache"',
                    ], p)
                    percorso_cache = cache.stdout.strip()
                    if cache.returncode == 0 and percorso_cache.startswith("/") and "," not in percorso_cache:
                        go.extend((
                            "-e", "GOMODCACHE=/tmp/go-mod",
                            "--mount", f"type=image,source={immagine},target=/tmp/go-mod,"
                            f"image-subpath={percorso_cache.lstrip('/')}",
                        ))
                argv = [
                    "docker", "run", "--rm", "--memory=2g", "--memory-swap=2g",
                    # Windows non ha getuid (regola 11): Docker Desktop scrive gia'
                    # come l'utente, --user serve solo su Linux.
                    *(["--user", f"{os.getuid()}:{os.getgid()}"] if hasattr(os, "getuid") else []),
                    "-e", "HOME=/tmp", *rust, *go,
                    "-v", f"{p.resolve()}:/w", "-w", f"/w/{sottodir}" if sottodir != "." else "/w",
                    immagine, *argv,
                ]
            except (FileNotFoundError, subprocess.TimeoutExpired):
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.compilatore_docker_fallito", programma_host)
                return non_verificabile
        # 'pytest'/'python' → il Python del progetto se ha un suo .venv (le sue dipendenze), altrimenti
        # quello del servizio (ha pytest), non quello di sistema che nella gabbia potrebbe non averlo
        import sys
        interprete = _python_del_progetto(p)
        if argv[0] == "pytest":
            argv = [interprete, "-m", "pytest", *argv[1:]]
        elif argv[0] in ("python", "python3"):
            argv = [interprete, *argv[1:]]
        if argv[0] == "git":
            # 08/10 notte: git status suggeriva
            # «git restore --staged», fuori whitelist, e Dedalo ci girava intorno.
            argv = ["git", "-c", "advice.statusHints=false", *argv[1:]]
        argv = _rinforza_jest(argv, p)
        if bin_test_js is not None:
            # Non passare da npx: se il binario sparisce non deve scaricarlo dalla rete.
            argv = [str(bin_test_js), *argv[2 if argv[0] == "npx" else 1:]]
        attesa = _attesa_comando(c)
        if fatto := dedalo_esecuzioni.operazione_pendente(ctx.memory_scope, p, argv):
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.operazione_pendente")
            return fatto
        try:
            if argv[0] not in (interprete, "node"):
                uscita = _run(argv, p, timeout=attesa, origine=origine, filtri=filtri, cartella=base)
                if compilatore == "g++":
                    uscita += _header_con_lo_stesso_nome(
                        uscita, config.DEDALO_IMMAGINE_COMPILATORI if argv[0] == "docker" else "")
                dedalo_esecuzioni.osserva_operazione(ctx.memory_scope, p, uscita)
                return avviso_nome + _esito_o_stop(ctx, p, c, uscita)
            esito = _esegui_figlio(argv, p, timeout=attesa, origine=origine, cartella=base)
            if (esito.returncode == 0 and argv[0] in (interprete, "node")
                    and not _e_ispezione_python(c)):
                cartelle = ctx.extra.setdefault("dedalo_cartelle_eseguite", [])
                percorso = str(p.resolve())
                if percorso not in cartelle:
                    cartelle.append(percorso)
            esito_testo = _testo_esecuzione(esito, filtri)
            dedalo_esecuzioni.osserva_operazione(ctx.memory_scope, p, esito_testo)
            return avviso_nome + _esito_o_stop(ctx, p, c, esito_testo)
        except subprocess.TimeoutExpired as exc:
            parziale = "\n".join(v.decode("utf-8", "replace") if isinstance(v, bytes) else (v or "")
                                  for v in (exc.stdout, exc.stderr))
            fatto = dedalo_esecuzioni.conserva_operazione(ctx.memory_scope, p, argv, parziale)
            return f"command timed out ({exc.timeout}s).\n{parziale}\n{fatto}"
        except FileNotFoundError:
            if compilatore:
                from kairos.core import guardia_uscita
                guardia_uscita.scatto("dedalo.compilatore_non_trovato", programma_host)
                return (f"NOT VERIFIABLE: '{programma_host}' is not on this "
                        "machine. The code was NOT compiled or tested: in the "
                        "result write «not verified», not «it works».")
            # ls, cat, grep… su Windows non esistono.
            return (f"'{argv[0]}' does not exist on this system: to read or "
                    "search files write a small .py script and run it.")

    @model_tool('deliver_file', 'Deliver an existing file inside the sandbox.', {'percorso': 'path'})
    def consegna_file(percorso: str) -> str:
        """Consegna un file già prodotto, solo se esiste dentro la gabbia."""
        return _consegna_file(ctx, percorso)

    @model_tool('format_recipe', 'Read instructions for a known output format, such as pdf or docx.', {'formato': 'format'})
    def ricetta(formato: str) -> str:
        """Istruzioni per produrre un formato (pdf, docx, …). Solo nomi noti."""
        return _leggi_ricetta(formato)

    @model_tool('undo_last', 'Return to the checkpoint while preserving replaced files in the sandbox trash.', {'nome': 'name'})
    def annulla_ultimo(nome: str) -> str:
        """Torna al checkpoint conservando le modifiche nel cestino della gabbia."""
        nome, p, _ = _applica_destinazione(nome, _safe_path(nome))
        if _esegui_figlio(["git", "rev-parse", "--verify", "HEAD"], p).returncode != 0:
            # Una gabbia appena creata non ha ancora commit. Serve una base
            # vuota valida prima di archiviare i nuovi file, senza git clean.
            _git([*_identita_git(p), "commit", "--allow-empty", "-q", "-m", "base vuota per annullamento"], p)
            _ricorda_testa_di_inizio_turno(p)
        testa = _git(["rev-parse", "HEAD"], p, origine="modello").strip()
        riporta_a_testa(nome, testa)
        _registra_stato_lavoro(p)
        from kairos.core import guardia_uscita
        # L'annullo chiesto non e' un lavoro bocciato dal motore.
        guardia_uscita.stato_estensioni().get("progetti_ripristinati", {}).pop(str(p.resolve()), None)
        guardia_uscita.registra_prova_mancante("dedalo", str(p.resolve()), False)
        _log_lavoro(nome, "modifiche ANNULLATE (reset al checkpoint)")
        return "Changes discarded: project restored to checkpoint."

    @model_tool('restore_file', 'Restore one project file to the start of this turn, preserving replaced bytes.', {'nome': 'name'})
    def restore_file(nome: str, file: str) -> str:
        """Restore one project file to the start of this turn, preserving its replaced bytes."""
        return restore_turn_file(nome, file)

    @model_tool('confirm_work', 'Commit work ONLY after the user approves the exact current diff. Refuse when files changed after the proposal.', {'nome': 'name', 'messaggio': 'message'})
    def conferma_lavoro(nome: str, messaggio: str) -> str:
        """Committa il lavoro corrente (SOLO dopo l'ok dell'utente sul diff).
        L'ok vale per UN diff preciso: se il tree è cambiato dopo la proposta
        (altro esegui_task, file toccati), niente commit alla cieca."""
        nome, p, _ = _applica_destinazione(nome, _safe_path(nome))
        archivia_prove_del_turno(richiesta)
        _git(["add", "-A"], p, origine="modello")
        escludi = _scarti_staged(p)
        attuale = _staged_hash(p, escludi)
        if attuale == _EMPTY_DIFF:
            return "Nothing to commit."
        ok = _diff_ok_path(nome)
        atteso = ok.read_text(encoding="utf-8").strip() if ok.exists() else ""
        if attuale != atteso:
            from kairos.core import guardia_uscita
            guardia_uscita.scatto("dedalo.conferma_diff_cambiato")
            ok.write_text(attuale, encoding="utf-8")   # riconferma dopo il ri-esame → passa
            # Diff mostrato al modello: ancora parte del tool (non fingerprint).
            visti = ["--", ".", *escludi]
            stat = _git(["diff", "--cached", "--stat", *visti], p, origine="modello")
            dettaglio = _git(["diff", "--cached", *visti], p, origine="modello")[:3500]
            _log_lavoro(nome, "conferma RIFIUTATA: diff diverso da quello approvato")
            return (f"STOP: the work CHANGED compared to the diff the user approved.\n"
                    f"CURRENT diff:\n{stat}\n\nDIFF:\n{dettaglio}\n\n"
                    "Show THIS diff to the user again: new ok → confirm_work, "
                    "no → undo_last.")
        out = _git(
            [*_identita_git(p), "commit", "-q", "-m", messaggio or "lavoro kairos-dedalo"], p,
            origine="modello",
        ) or "Committato."
        _registra_stato_lavoro(p)
        ok.unlink(missing_ok=True)
        _log_lavoro(nome, f"COMMIT confermato dall'utente: {messaggio}")
        _aggiorna_sunto(nome)   # fine blocco di lavoro → distilla 'dove siamo'
        return out

    @model_tool('project_journal', 'Read the project journal, user rules and work log BEFORE working on an existing project.', {'nome': 'name'})
    def diario_progetto(nome: str) -> str:
        """Il diario del progetto: dove siamo, le regole dell'utente, il log.
        LEGGILO PRIMA di lavorare su un progetto esistente."""
        p = _diario_path(nome)
        return p.read_text(encoding="utf-8")[-4000:] if p.exists() else "No diary yet."

    @model_tool('record_preference', 'Record the user’s working rules and preferences for all future project tasks.', {'nome': 'name', 'regola': 'rule'})
    def annota_preferenza(nome: str, regola: str) -> str:
        """Quando l'utente esprime COME vuole che si lavori su questo progetto
        (stile, vincoli, cose da non fare), annotala qui: è la sua skill di
        progetto, vale per tutti i task futuri."""
        _log_lavoro(nome, f"[preferenza] {regola}")   # crea il diario se manca
        p = _diario_path(nome)
        testo = p.read_text(encoding="utf-8")
        # diari scritti prima del 01/10: l'intestazione col nome dell'admin
        testo = testo.replace("## Regole dell'admin per questo progetto",
                              "## Regole per questo progetto")
        testo = testo.replace("## Regole per questo progetto\n(nessuna ancora)",
                              "## Regole per questo progetto")
        testo = testo.replace("\n\n## Log",
                              f"\n- {regola.strip()}\n\n## Log", 1)
        p.write_text(testo, encoding="utf-8")
        return f"Rule recorded for '{nome}': {regola.strip()}"

    # ── worker remoti (kairos-hands): altre macchine, stessa filosofia ──
    @model_tool('remote_workers', 'List registered remote workers and their status.', {})
    def worker_remoti() -> str:
        """I worker kairos-hands registrati (altre macchine dell'utente) e il loro stato."""
        khand = _components.component('khand')
        rows = khand.list_workers()
        if not rows:
            return "No remote worker registered."
        return "\n".join(
            f"- {r['name']} [{r['status']}] root={r['root'] or '?'} visto={r['last_seen'] or 'mai'}"
            + (f" (codice pairing: {r['pair_code']})" if r["status"] == "pending" else "")
            for r in rows)

    @model_tool('authorize_worker', 'Approve remote worker pairing ONLY when the user explicitly supplies the code shown by the worker.', {'codice': 'code'})
    def autorizza_worker(codice: str) -> str:
        """Approva il pairing di un worker remoto (SOLO su richiesta esplicita di
        chi detta il codice mostrato dal worker)."""
        khand = _components.component('khand')
        out = khand.approve_worker(codice)
        return out.get("error") or f"Worker '{out['name']}' autorizzato: ora riceve i task."

    @model_tool('remote_task', 'Queue a code task on a remote worker in its sandbox. Read the resulting diff with remote_result.', {'istruzioni': 'instructions'})
    def task_remoto(worker: str, istruzioni: str) -> str:
        """Accoda un task di CODICE sul worker remoto (lui esegue nella SUA gabbia
        e propone il diff). Il risultato si legge con risultato_remoto."""
        khand = _components.component('khand')
        out = khand.enqueue(worker, "task", istruzioni)
        return out.get("error") or f"Task {out['task_id']} accodato su '{worker}': il worker lo prende al prossimo giro."

    @model_tool('remote_command', 'Queue an allowed command on a remote worker, such as pytest, ls or git status.', {'comando': 'command'})
    def comando_remoto(worker: str, comando: str) -> str:
        """Accoda un comando whitelist sul worker remoto (pytest, ls, git status…)."""
        khand = _components.component('khand')
        out = khand.enqueue(worker, "run", comando)
        return out.get("error") or f"Comando accodato ({out['task_id']}) su '{worker}'."

    @model_tool('gated_command', 'Prepare a command outside the allowlist on a remote worker. It executes ONLY after the user approves in the worker shell.', {'comando': 'command'})
    def comando_gated(worker: str, comando: str) -> str:
        """Comando FUORI whitelist sul worker remoto (dump DB, tar, composer,
        installazioni…): NON viene eseguito subito — compare nella shell del
        worker e parte SOLO se l'utente digita /si lì. L'esito arriva nella finestra."""
        khand = _components.component('khand')
        out = khand.enqueue(worker, "run_gated", comando)
        return out.get("error") or (f"Comando proposto sulla shell di '{worker}' "
                                    f"(task {out['task_id']}): attende il /si dell'utente.")

    @model_tool('approve_remote', 'Commit a remote worker’s proposed work ONLY after the user approves its diff.', {'messaggio': 'message'})
    def approva_remoto(worker: str, messaggio: str) -> str:
        """Committa il lavoro proposto sul worker (SOLO dopo l'ok dell'utente sul diff)."""
        khand = _components.component('khand')
        out = khand.enqueue(worker, "approve", messaggio)
        return out.get("error") or f"Approvazione accodata ({out['task_id']}) su '{worker}'."

    @model_tool('undo_remote', 'Discard proposed remote changes by returning to the worker checkpoint.', {})
    def annulla_remoto(worker: str) -> str:
        """Butta le modifiche proposte sul worker (reset al checkpoint)."""
        khand = _components.component('khand')
        out = khand.enqueue(worker, "undo", "")
        return out.get("error") or f"Annullo accodato su '{worker}'."

    @model_tool('remote_result', 'Read recent results, diffs and test outputs from a remote worker.', {})
    def risultato_remoto(worker: str) -> str:
        """Gli ultimi esiti (diff, output test) arrivati dal worker remoto."""
        khand = _components.component('khand')
        rows = khand.latest_results(worker, 3)
        if not rows:
            return f"No result from '{worker}' (task still queued or worker offline)."
        return "\n\n".join(f"[{r['kind']} #{r['id']} {r['status']}]\n{r['result'][:1500]}"
                           for r in rows)

    from . import shell_vera

    return [clona_progetto, lista_progetti, stato_progetto, esegui_task,
            esegui_comando, consegna_file, ricetta, annulla_ultimo, restore_file, conferma_lavoro,
            diario_progetto, annota_preferenza,
            worker_remoti, autorizza_worker, task_remoto, comando_remoto,
            comando_gated, approva_remoto, annulla_remoto, risultato_remoto,
            *shell_vera.strumenti()]


# R13 (06/10): sotto l'interruttore del ciclo che corregge il tiro, niente rito
# di diario/stato prima della prima scrittura se la commissione e' autocontenuta.
_REGOLA_PROGETTO_ESISTENTE = (
    '- EXISTING PROJECT: if the commission is self-contained (instructions, files and relevant content are already in the message), write immediately with execute_task: project_journal/project_status are not required before the first write. If project rules or context are missing, read project_journal/project_status first.'
    if config.DEMIURGO_CORREGGE_DEDALO else
    '- EXISTING PROJECT: read project_journal FIRST — it says where we left off and the RULES the user gave for this project: follow them in every task.'
)


_INSTRUCTIONS_LIBERO = (
    "You are DEDALO, the craftsman. Speak {lingua_utente}. "
    "Execute the commission using {strumenti_esecuzione} from the first step. "
    "Any command, installation and path of the workspace is available. "
    "Change the actual files through them and verify them with real executions. "
    "Report evidence and remaining failures; the demiurge checks DONE/NOT DONE."
)


def _build_instructions() -> str:
    """Istruzioni Dedalo: una riga con i formati ricavati dalla cartella ricette."""
    if not client_tools.protected():
        return _INSTRUCTIONS_LIBERO.replace(
            "{strumenti_esecuzione}", " and ".join(client_tools.execution_tool_names()))
    formati = ", ".join(_formati_ricette()) or "(none)"
    return (
        (
            f'You are DEDALO, the craftsman. Speak {{lingua_utente}}. Work on code projects INSIDE your sandbox on the server.\n'
            f'The request you receive is already a commission from the demiurge: EXECUTE IT with the available tools. Do not claim inability, send it back to the demiurge or ask questions when you can choose a reasonable default.\n'
            f'- New project or repository to clone → clone_project. What is there → list_projects/project_status.\n'
            f'{_REGOLA_PROGETTO_ESISTENTE}\n'
            f"- The user states a working preference ('no comments here', 'always use X') → record_preference IMMEDIATELY: it is their project skill.\n"
            f"- Code changes → ALWAYS CALL execute_task: it is your only way to write/modify files, and it works on ANY project in your sandbox. NEVER say 'I cannot create files' or 'I need a worktree' for a sandbox project: that is FALSE, execute_task can write there. Write the file yourself: pass `file` and `content` (the whole file) or, for a block, `file`, `search` and `content`; do not delegate to another model with `instructions`. Then give the user a summary of the diff and ask whether to commit (confirm_work) or discard (undo_last). NEVER commit without their approval.\n"
            f'- If execute_task reports CHECK with compile errors, fix at once with another execute_task: do not finish or say it cannot be verified.\n'
            f'- In existing code preserve existing public names and signatures unless explicitly asked to change them: read the actual declarations and do not invent replacements.\n'
            f'- Tests/inspections → run_command (allowlist). Command not allowed: tell the user.\n'
            f'- If a check answers NOT VERIFIABLE, the result must say «written, not verified» and not «it works».\n'
            f'- Requested file: actually run the script with run_command, check the error and retry if needed; call deliver_file only after it exists.\n'
            f'- If the commission is a one-off file and names no project, create a descriptive project in the sandbox autonomously: do not ask which project, format or whether to build a permanent capability. The demiurge has already decided. Use the available libraries and complete delivery.\n'
            f"- The ONLY worktree exception is KAIROS'S OWN code (the live service): only that requires a separate worktree, and execute_task rejects it automatically. For EVERY OTHER project work directly, without fuss.\n"
            f'- One surgical task at a time. Large task → propose splitting it.\n'
            f'- Available formats (recipes): {formati}. Before writing code for a format, call format_recipe(<format>).\n'
            f'- As soon as the file exists in the sandbox, call deliver_file(path): the user cannot see a file left in the sandbox. If asked for a script, deliver the .py script: it takes its target folder or file from sys.argv, never hard-coded, because the user runs it on their own files.\n'
            f'- Libraries are already available (those in the recipes): do not ask to install them; prefer the standard library in scripts for the user.\n'
            f'- If the message gives a path (for example «Attached folder: …»), use it: do not ask where the files are.\n'
            f'- To verify a result, write and run a small .py script: never `python -c` with nested quotes.\n'
            f'- Your own checks (tests, scripts, debug prints) go in separate files, never inside the solution files: before you finish, remove them from the files you deliver.\n'
            f'- If the language cannot be tested here (command missing or not allowed), do NOT ask the requester to test it: reread the code, leave the file written and finish by saying it was not tested.'
        )
    )


_INSTRUCTIONS = _build_instructions()


def handle(task: Task, ctx: UserContext) -> Result:
    # ⛔ Tolto il cancello `access != "admin"` il 17/09, per la stessa ragione
    # del demiurgo (vedi il commento nel suo `handle`): non esistono daimon per
    # admin e daimon per utente. E il demiurgo chiama il dedalo — lasciandolo
    # chiuso, il ciclo si sarebbe spezzato al secondo anello invece che al
    # primo.
    if not (task.text or "").strip():
        return Result(task_id=task.id, status="serve_input",
                      user_message="Dimmi il progetto e cosa fare (clona, modifica, testa).",
                      data={"daimon": "dedalo"})
    agent = build_daimon_agent(ctx=ctx, instructions=_INSTRUCTIONS.replace("{lingua_utente}", config.nome_lingua_inglese(ctx.lang)),
                               tools=_tools(ctx, task.meta.get("richiesta_utente") or task.text, task.text), name="dedalo",
                               skill_path=str(daimon_skill_path("dedalo")))
    if agent is None:
        return Result(task_id=task.id, status="problema",
                      user_message='I cannot reach the model right now. Try again shortly.',
                      data={"daimon": "dedalo", "not_started": True})
    try:
        text = run_daimon_agent(agent, task_prompt(task), name="dedalo", ctx=ctx)
    except Exception as exc:
        logger.warning("dedalo: agent failed: %s", type(exc).__name__)
        return Result(task_id=task.id, status="problema",
                      user_message="Problema nell'officina del codice. Riprova.",
                      data={"error": str(exc)})
    return Result(task_id=task.id, status="info", user_message=text or "Fatto.",
                  data={"daimon": "dedalo"})


register_daimon(DaimonSpec(
    name="dedalo",
    title="Dedalo",
    nickname="Dedalo, the craftsman",
    skill_path=str(daimon_skill_path("dedalo")),
    description=(
        "Operational tool: writes and runs code on a project "
        "inside a sandbox for commissioned jobs and delivers the files produced. It does "
        "not build new capabilities of the system. Clones repos, writes the code with its "
        "model, runs tests and shows the diff for confirmation. Manages the kairos-hands "
        "REMOTE WORKERS: 'authorize worker NNNN' = pairing, tasks/commands/results "
        "on the other machines."
    ),
    match_patterns=_MATCH,
    tramite="demiurgo",
    tramite_diretto_patterns=(r"\bautorizza\s+worker\s+\d+\b",),
    tools=(),
    services=(),
    # khand is reached through the component registry (optional product component), not imported.
    dependencies=(
        # Scrivere codice col modello: mestiere condiviso col demiurgo.
        "kairos.extensions.tools.scrivi_codice",
    ),
    model_role="agent",   # il regista del codice merita il cervello grosso
    chains=("codice",),   # daimon:dedalo:codice — il braccio che scrive codice (ex ruolo globale 'coding')
    model_switch_chain="codice",  # dopo la soglia propone il cervello specializzato
    chain_defaults={
        # Il braccio che scrive codice (ex ruolo globale 'coding'): dedalo LOCALI
        # prima (gratis e privati sul server locale), poi le reti cloud.
        #
        # In testa c'e' `qwen3.6-35b-a3b` per una misura, non per un'idea:
        # external-task external-task, 225 problemi ufficiali, stesso giorno e confronti
        # appaiati —
        #   qwen3.6-35b-a3b  43/225 = 19,1%  in 1,46 h, 0 errori API
        #   qwen3-coder-30b  19/225 =  8,4%  in 0,97 h
        #   ornith-1.0-9b     1/57  =  1,8%  (corsa interrotta, 36 errori)
        # p = 0,00027 contro dedalo-30b. Su Python 11 problemi contro 4.
        #
        # ⚠️ Il 12/09 l'id e' passato da `qwen3.6-35b-a3b-iq3` a
        # `qwen3.6-35b-a3b`: **stesso file di pesi**
        # (`Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf`, 13.211.155.424 byte), rinominato
        # nel `config.yaml` di llama-swap per allinearlo a LM Studio. Quindi il
        # 19,1% resta appeso a questo modello. ⛔ Il nome vecchio non risponde
        # piu': una catena che lo nomina si esaurisce in SILENZIO e ripiega su
        # `fallback`, cioe' gemma — che qui vale 8,0%.
        # `ornith-1.0-9b` e' stato cancellato dal disco lo stesso giorno: tolto
        # dalla catena, restava un candidato morto (e valeva 1,8%).
        #
        # ⚠️ Ma NON e' il cavallo di Kairos: sul lavoro vero perde di brutto
        # (banco del 09/09: 31/75 contro i 52/75 di gemma, p = 0,00095, e
        # 2/12 sulle domande ai dati dell'utente). Vale QUI e solo qui, dove
        # serve scrivere codice.
        #
        # ⚠️ Conseguenza: chiamare il dedalo cambia il modello caldo sul server GPU, e
        # lo switch costa **~90 s misurati** (86 s verso gemma, 93 s verso
        # qwen). L'utente va avvisato, e il turno deve riprendere da dove si era
        # fermato:
        #
        # Stava in `core/model_policy._SLOT_DEFAULTS` (oggi Hodegos), cioe' il core conosceva il dedalo
        # per nome (DAIMON_E_WORKSPACE §1.2).
        # 29/09: via `qwen3-coder-30b` come ripiego. Vale 8,4% contro 19,1%, sul
        # il server GPU ha contesto 8.192 (tronca anche lui) e caricarlo scarica qwen3.6:
        # nel banco ha fatto aspettare 2 minuti e mezzo un turno dell'admin.
        # 01/10: via cursor e codex, solo qwen3.6 (regola del 29/09). Lo
        # scrittore ripiegava su codex:gpt-5.4-mini, che non rispetta il formato
        # dei file (cursor su una scatola nera).
        "codice": ("localrouter:lmstudio:qwen3.6-35b-a3b",),
    },
    workspace=True,
    # Codice in risposta senza esegui_task = lavoro solo descritto (R8b, 02/10).
    strumenti_che_scrivono=("execute_task",),
    # ⚠️ Era un placeholder ("Ritorna solo Result, mai testo diretto") che vale
    # SOLO per il vecchio ramo agente (`handle()`): `daimon_roster.prompt_lavoro`
    # lo riusa ANCHE per il Guscio C, dove non dice mai al modello di chiamare
    # `esegui_task` sul serio. Misurato il 18/09: il dedalo scrive «Esegui_task
    # sudoku-stampa: ...» come TESTO invece di invocare il tool, e D ripete la
    # fandonia all'utente. `_INSTRUCTIONS` (gia' usate da `handle()`) hanno la
    # riga che manca: "CHIAMA SEMPRE esegui_task ... NON dire mai 'non posso
    # creare file'". Demiurgo fa gia' cosi' (system_prompt=_INSTRUCTIONS).
    system_prompt=_INSTRUCTIONS,
    system_prompt_libero=_INSTRUCTIONS_LIBERO,
    politica=(
        # Il guscio non aveva UNA riga sul dedalo: al banco del 04/09 «scrivimi
        # uno script python» falliva 0 su 6 giri, con la risposta scritta di
        # testa invece che dal daimon che ha la gabbia e gli strumenti.
        "Writing, fixing or reworking code, scripts or repositories → {daimon}, "
        "which has the sandbox to run and test it: NEVER write code yourself "
        "as the answer.",
    ),
    handle=handle,
    build_tools=lambda task, ctx: _tools(
        ctx, (getattr(task, "meta", None) or {}).get("richiesta_utente") or getattr(task, "text", ""),
        getattr(task, "text", ""),
    ),
    capabilities=(
        Capability('clone_project', 'Create a project in the sandbox, or clone it from git_url.', {'name': 'str', 'git_url': 'str'}, "Tool result"),
        Capability('execute_task', 'Write project code with a git checkpoint and a diff. ALWAYS show the diff to the user. For a partial edit supply file, exact unique search text and replacement content. For a complete file supply file and content without search. Instructions delegate writing to another model and are refused when delegation is disabled; write the content yourself.', {'name': 'str', 'instructions': 'str'}, "Tool result"),
        Capability('run_command', 'Run ONE command in the project sandbox, without a shell. Allowed: python, node, pytest, npm test, g++, go, cargo, javac, java, ls, cat, head, tail, grep, git status/log/diff and a project executable. Name is the project name from the request; command is one command line.', {'name': 'str', 'command': 'str'}, "Tool result"),
        Capability('deliver_file', 'Deliver an existing file inside the sandbox.', {'path': 'str'}, "Tool result"),
        Capability('format_recipe', 'Read instructions for a known output format, such as pdf or docx.', {'format': 'str'}, "Tool result"),
        Capability('undo_last', 'Return to the checkpoint while preserving replaced files in the sandbox trash.', {'name': 'str'}, "Tool result"),
        Capability('restore_file', 'Restore one project file to the start of this turn, preserving replaced bytes.', {'name': 'str', 'file': 'str'}, "Tool result"),
        Capability('confirm_work', 'Commit work ONLY after the user approves the exact current diff. Refuse when files changed after the proposal.', {'name': 'str', 'message': 'str'}, "Tool result"),
    ),
))


_FILE_NOMINATO = re.compile(
    r"(?<![\w/.-])([\w-]+(?:/[\w.-]+)*\.(?:py|js|mjs|ts|go|rs|java|kt|cpp|cc|cxx|c|h|hpp|rb|php|cs|swift))\b"
)


_RIGA_CITATA = re.compile(r"""["']?(?::|,?\s+line\s+)(\d+)""")


def _righe_citate(richiesta: str) -> dict[str, list[int | None]]:
    """Per ogni file nominato, i numeri di riga con cui e' citato (None = senza riga)."""
    citate: dict[str, list[int | None]] = {}
    for m in _FILE_NOMINATO.finditer(richiesta):
        r = _RIGA_CITATA.match(richiesta, m.end())
        citate.setdefault(m.group(1), []).append(int(r.group(1)) if r else None)
    return citate


_IMPORT_TRA_VIRGOLETTE = re.compile(
    r"""^\s*(?:\#\s*include\s*|.*\b(?:import|from|require)\b.*?|[\w.]+\s+|)["']([\w./@+-]+)["']""", re.M
)
_IMPORT_PUNTATO = re.compile(
    r"^\s*(?:pub\s+)?(?:import|from|use|using)\s+(?:static\s+)?((?:crate::)?\.*\w[\w.]*(?:::\w+)*)", re.M
)
_SORGENTE_DI_PROVA = re.compile(r"(?:^|[_.-])(?:test|spec)s?(?:[_.-]|$)")


def moduli_importati(
    progetto: Path, file: Path, sorgenti: list[Path], *, content: str | None = None,
) -> list[Path]:
    """I sorgenti del progetto che `file` importa, nell'ordine degli import (un solo livello)."""
    testo = file.read_text(encoding="utf-8") if content is None else content
    cartella = file.parent.relative_to(progetto)
    # shortcut: solo il go.mod alla radice; per i workspace Go a piu' moduli servono quelli annidati.
    go_mod = progetto / "go.mod"
    modulo = re.search(
        r"^module\s+(\S+)", go_mod.read_text(encoding="utf-8") if go_mod.is_file() else "", re.M,
    )
    per_percorso: dict[str, Path] = {}
    per_cartella: dict[str, list[Path]] = {}
    for f in sorgenti:
        rel = f.relative_to(progetto)
        per_cartella.setdefault(rel.parent.as_posix(), []).append(f)
        per_percorso[rel.as_posix()] = f
        senza = rel.with_suffix("")
        per_percorso.setdefault(senza.as_posix(), f)
        if senza.name in {"index", "__init__", "mod"}:
            per_percorso.setdefault(senza.parent.as_posix(), f)

    def unico(percorso: str) -> list[Path]:
        """Il file a quel percorso, o l'unico che ci finisce (radici come src/ o src/main/java)."""
        if percorso in per_percorso:
            return [per_percorso[percorso]]
        trovati = {f for p, f in per_percorso.items() if "/" in percorso and p.endswith("/" + percorso)}
        return list(trovati) if len(trovati) == 1 else []

    trovati: list[Path] = []
    for nome in _IMPORT_TRA_VIRGOLETTE.findall(testo):
        if modulo and nome.startswith(modulo.group(1) + "/"):
            trovati += [
                f for f in per_cartella.get(nome[len(modulo.group(1)) + 1:], [])
                if f.suffix == ".go" and not _SORGENTE_DI_PROVA.search(f.stem)
            ]
            continue
        if file.suffix == ".go":
            continue
        # I percorsi dei file sono relativi alla cartella di chi importa.
        relativo = Path(os.path.normpath(cartella / nome)).as_posix()
        trovati += unico(relativo) or ([] if nome.startswith(".") else unico(nome))
    for nome in _IMPORT_PUNTATO.findall(testo):
        punti = len(nome) - len(nome.lstrip("."))
        pezzi = re.split(r"::|\.", nome.removeprefix("crate::").lstrip("."))
        base = cartella
        for _ in range(punti - 1):
            base = base.parent
        # L'ultimo pezzo puo' essere un simbolo dentro il modulo (Rust, Java static).
        for quanti in range(len(pezzi), max(len(pezzi) - 2, 0), -1):
            relativo = "/".join(pezzi[:quanti])
            presi = (
                [] if not relativo
                else unico((base / relativo).as_posix()) if punti
                else unico(relativo) or ([
                    per_percorso[vicino] for vicino in [(cartella / relativo).as_posix()]
                    if vicino in per_percorso
                ])
            )
            if presi:
                trovati += presi
                break
    return [f for f in dict.fromkeys(trovati) if f != file]


def file_nominati_nella_richiesta(richiesta: str, tetto: int = 15_000, tetto_importati: int = 24_000) -> str:
    """Il contenuto attuale dei file che la richiesta nomina, se stanno nella gabbia.

    08/10, giro dei 225: al secondo tentativo la richiesta dice solo «Fix the code in
    clock.cpp clock.h» e gli errori; Dedalo leggeva i file con `cat` (il 46% delle sue
    letture, ognuna riletta a ogni chiamata dopo). Il motore sa cosa c'e' nei file (R8):
    li allega una volta. Solo file trovati in UN posto della gabbia, e non gia' incollati
    nella richiesta; tetto sui caratteri. Di un progetto grande si allegano anche i moduli
    locali che i file nominati importano.
    """
    if not DEDALO_ROOT.is_dir():
        return ""
    blocchi: list[str] = []
    usati = 0
    citate = _righe_citate(richiesta or "")
    allegati: set[Path] = set()
    nominati: list[Path] = []
    # 09/12, SWE race: a named file attached under its bare name, or reachable only through the
    # issue's imports, left Dedalo guessing absolute paths for 10-40 calls. Paths are project-relative
    # and the named files too large to attach are listed, so the first reads go to the right file.
    troppo_grandi: list[str] = []

    def etichetta(f: Path, nome: str) -> str:
        parti = f.relative_to(DEDALO_ROOT).parts
        return Path(*parti[1:]).as_posix() if len(parti) > 1 else nome

    for nome in sorted(citate):
        # ponytail: rglob su tutta la gabbia, lento con molti progetti grossi; limitare
        # al progetto della richiesta quando il motore lo sapra' dire.
        trovati = [
            f for f in DEDALO_ROOT.rglob(Path(nome).name)
            if f.is_file() and not {".git", ".cestino_dedalo", "node_modules", "build", "target"} & set(f.parts)
            and f.as_posix().endswith(nome)
        ]
        if len(trovati) != 1:
            continue
        try:
            contenuto = trovati[0].read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        nominati.append(trovati[0])
        if not contenuto.strip() or contenuto.strip() in (richiesta or ""):
            continue
        righe = citate[nome]
        if None not in righe and min(righe) > len(contenuto.splitlines()):
            # citato solo con una riga che il file locale non ha: non e' quello che ha girato
            logger.debug("file %s not attached: cited at line %d, the local copy has %d",
                      nome, min(righe), len(contenuto.splitlines()))
            continue
        progetto = DEDALO_ROOT / trovati[0].relative_to(DEDALO_ROOT).parts[0]
        blocco = provenienza_file(progetto, trovati[0]) + f"{etichetta(trovati[0], nome)}\n```\n{contenuto}\n```"
        if usati + len(blocco) > tetto:
            troppo_grandi.append(etichetta(trovati[0], nome))
            continue
        blocchi.append(blocco)
        allegati.add(trovati[0].resolve())
        usati += len(blocco)
    # 08/10 sera: Dedalo leggeva con cat, uno per chiamata, i file del
    # progetto che la richiesta non incolla (interface.go, impl1..4.go). Se la
    # richiesta nomina un progetto della gabbia ed e' piccolo, si allega il resto.
    progetti = [d for d in DEDALO_ROOT.iterdir() if d.is_dir() and d.name in (richiesta or "")]
    if len(progetti) == 1:
        sorgenti = sorted(
            f for f in progetti[0].rglob("*")
            if f.is_file() and _FILE_NOMINATO.fullmatch(f.name)
            and not {".git", ".cestino_dedalo", "node_modules", "build", "target"} & set(f.parts)
        )
        if len(sorgenti) <= 15:
            for f in sorgenti:
                rel = f.relative_to(progetti[0]).as_posix()
                try:
                    contenuto = f.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                if not contenuto.strip() or contenuto.strip() in (richiesta or "") \
                        or f.resolve() in allegati:
                    continue
                blocco = provenienza_file(progetti[0], f) + f"{rel}\n```\n{contenuto}\n```"
                if usati + len(blocco) > tetto:
                    break
                blocchi.append(blocco)
                usati += len(blocco)
        else:
            # The modules the issue's own example imports are named files too
            # (`from pkg.sub import X` -> src/pkg/sub/__init__.py), read from the project root.
            dalla_richiesta = [
                f for f in moduli_importati(
                    progetti[0], progetti[0] / ".request", sorgenti, content=richiesta or "")
                if f not in nominati
            ]
            # 23/11: allegato il solo file nominato su 848, il modello non vedeva il modulo a cui
            # quello delega e metteva la modifica nello strato sbagliato.
            importati = dict.fromkeys([*dalla_richiesta, *(
                f for nominato in [*nominati, *dalla_richiesta] if nominato.is_relative_to(progetti[0])
                for f in moduli_importati(progetti[0], nominato, sorgenti)
            )])
            usati = 0
            for f in importati:
                try:
                    contenuto = f.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                if not contenuto.strip() or contenuto.strip() in (richiesta or "") \
                        or f.resolve() in allegati:
                    continue
                rel = f.relative_to(progetti[0]).as_posix()
                blocco = provenienza_file(progetti[0], f) + f"{rel}\n```\n{contenuto}\n```"
                if usati + len(blocco) > tetto_importati:
                    if len(blocco) > tetto_importati:
                        troppo_grandi.append(rel)
                    continue
                blocchi.append(blocco)
                allegati.add(f.resolve())
                usati += len(blocco)
    if troppo_grandi:
        blocchi.append(
            "[files named or imported by the request, too large to attach: paths relative to the project]\n"
            + "\n".join(dict.fromkeys(troppo_grandi[:10]))
        )
    return "\n\n".join(blocchi)
