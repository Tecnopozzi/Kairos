"""Real bash and str_replace editor for fresh Dedalo (switch KAIROS_DEDALO_SHELL_VERA, on by default).

09/12: the bare agent that solves the tasks Kairos fails has a real shell and a str_replace editor;
Dedalo has esegui_comando («not a shell») and esegui_task with REFUSED guards. With the switch on and
ONLY inside an isolated sandbox, fresh Dedalo gets the bare agent's two tools instead.

Sandbox = a signal the engine already has, never a task name: the command backend declares where it
runs (``_run_gruppo.ambiente_esecuzione``, set by the container backends) or the run declares the
container (``KAIROS_ESEGUI_CONTENITORE``). Both tools run through ``_run_gruppo``, so they execute in that
sandbox, never on the host. ⚠️ Ceiling (Windows included): with no sandbox declared the switch does
nothing and the guarded tools stay, because a bare shell on the user's machine has no cage.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from kairos import config
from kairos.core import client_tools
from kairos.core.verifica_completamento import CommandOutput

# Runs inside the sandbox with its own Python: paths are the sandbox's, like the bare agent's.
_EDITOR = r'''
import json, sys
a = json.loads(sys.argv[1]); cmd = a["command"]; path = a["path"]
def out(t): sys.stdout.write(t); sys.exit(0)
def err(t): sys.stdout.write("ERROR: " + t); sys.exit(1)
def numbered(lines, start):
    return "\n".join(f"{i:6}\t{l}" for i, l in enumerate(lines, start))
if cmd == "create":
    import os
    if os.path.exists(path): err(f"{path} already exists: use str_replace to edit it")
    d = os.path.dirname(path)
    if d: os.makedirs(d, exist_ok=True)
    open(path, "w", encoding="utf-8", newline="\n").write(a.get("file_text", ""))
    out(f"File created: {path}")
import os
if os.path.isdir(path):  # Windows answers open() on a directory with a permission error
    out("\n".join(sorted(os.listdir(path))))
try:
    raw = open(path, encoding="utf-8", newline="").read()
except OSError as e:
    err(str(e))
text = raw.replace("\r\n", "\n").replace("\r", "\n")
# Text mode would write the platform's line ending: an edit keeps the file's own on any system.
ending = "\r\n" if "\r\n" in raw and raw.count("\n") == raw.count("\r\n") else "\n"
if ending == "\r\n":
    a = {k: v.replace("\r\n", "\n") if isinstance(v, str) else v for k, v in a.items()}
lines = text.split("\n")
if cmd == "view":
    r = a.get("view_range") or []
    s, e = (int(r[0]), int(r[1])) if len(r) == 2 else (1, len(lines))
    e = len(lines) if e == -1 else e
    out(numbered(lines[s - 1:e], s))
if cmd == "str_replace":
    old, new = a.get("old_str", ""), a.get("new_str", "")
    n = text.count(old) if old else 0
    if n != 1: err(f"old_str found {n} times in {path}: it must match exactly once")
    i = text.index(old); text = text.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline=ending).write(text)
    first = text[:i].count("\n") + 1; nl = text.split("\n")
    out(f"Edited {path}. Snippet:\n" + numbered(nl[max(0, first - 5):first + new.count("\n") + 4], max(1, first - 4)))
if cmd == "insert":
    k = int(a.get("insert_line", 0))
    if not 0 <= k <= len(lines): err(f"insert_line {k} outside 0..{len(lines)}")
    lines[k:k] = a.get("new_str", "").split("\n")
    open(path, "w", encoding="utf-8", newline=ending).write("\n".join(lines))
    out(f"Inserted after line {k} of {path}")
err(f"unknown command {cmd}: use view, create, str_replace or insert")
'''


def sandbox_isolata() -> bool:
    """True only when commands are declared to run in an isolated container."""
    from . import dedalo

    return (getattr(dedalo._run_gruppo, "ambiente_esecuzione", None) is not None
            or bool(os.environ.get("KAIROS_ESEGUI_CONTENITORE")))


def attiva() -> bool:
    """Switch on, sandbox declared, and one fixed project to work in."""
    from . import dedalo

    if client_tools.active() is not None:
        return False
    if client_tools.local_shell():
        return True
    if not getattr(config, "DEDALO_SHELL_VERA", False) or not sandbox_isolata():
        return False
    try:
        return dedalo._destinazione_canonica() is not None
    except ValueError:
        return False


#: Shell operators that end a simple command, and redirections (with their target) that are not arguments.
_SEPARATORI = {"&&", "||", ";", "|", "&", "|&", ";;", "(", ")"}
_REDIREZIONE = re.compile(r"^(?:\d*[<>]+&?|&>>?|<<<?-?)$")
_ASSEGNAZIONE = re.compile(r"^[A-Za-z_]\w*=")


def comandi_semplici(riga: str) -> list[list[str]]:
    """The simple commands of a shell line, in order: ``cd x && FOO=1 pytest -q 2>&1 | tail`` gives
    ``[["cd", "x"], ["pytest", "-q"], ["tail"]]``. Variable assignments and the wrappers ``env``, ``time``,
    ``nice`` and ``timeout N`` are dropped. Ceiling: heredocs, subshell bodies and quoting the lexer
    cannot balance are not read (the line then yields no command and is recorded as a plain shell call).
    """
    comandi: list[list[str]] = []
    for pezzo in riga.replace("\\\n", " ").splitlines():
        lessico = shlex.shlex(pezzo, posix=True, punctuation_chars=True)
        lessico.whitespace_split = True
        try:
            parole = list(lessico)
        except ValueError:
            return []
        corrente: list[str] = []
        salta = False
        for parola in parole + [";"]:
            if salta:
                salta = False
            elif parola in _SEPARATORI:
                while corrente and (_ASSEGNAZIONE.match(corrente[0]) or corrente[0] in {"env", "time", "nice"}
                                    or corrente[0] == "timeout" and len(corrente) > 1):
                    corrente = corrente[2:] if corrente[0] == "timeout" else corrente[1:]
                if corrente:
                    comandi.append(corrente)
                corrente = []
            elif _REDIREZIONE.match(parola):
                if corrente and corrente[-1].isdigit() and parola[0] in "<>":
                    corrente.pop()
                salta = True
            else:
                corrente.append(parola)
    return comandi


def argv_riconosciuto(riga: str) -> list[str]:
    """The program a shell line is about, for the engine's records: its test run, else its build or
    program run, else the line itself as ``bash -lc``. Signals of the shell grammar, never of a task."""
    from . import dedalo
    from kairos.extensions.observability import dedalo_esecuzioni

    comandi = comandi_semplici(riga)
    for scelta in (lambda c: dedalo_esecuzioni.dati_test(c, "")["test"] or dedalo._e_test_runner(shlex.join(c)),
                   dedalo._tipo_verifica):
        trovato = next((c for c in comandi if scelta(c)), None)
        if trovato:
            return trovato
    return ["bash", "-lc", riga]


def _esegui(argv: list[str], comando_per_attesa: str, strumento: str, testo: str,
            riconosciuto: list[str]) -> str:
    from . import dedalo

    progetto = dedalo._destinazione_canonica()
    if progetto is None and client_tools.local_shell():
        progetto = Path.cwd()
    if progetto is None or not progetto.is_dir():
        return "ERROR: no project directory"
    attesa = dedalo._attesa_comando(comando_per_attesa)
    # 10/12 (C19): the same path as esegui_comando, so every call lands in dedalo_esecuzioni (tests,
    # checkpoint, files changed) and in the readable action log; ``argv`` is what runs in the sandbox.
    try:
        esito = dedalo._esegui_figlio(argv, progetto, attesa, origine="modello",
                                      azione={"strumento": strumento, "testo": testo, "argv": riconosciuto})
    except subprocess.TimeoutExpired:
        return f"ERROR: the command timed out after {attesa} s"
    except OSError as errore:
        return f"ERROR: {errore}"
    # 10/12 (C18): the engine learns of a write from the project state (successful writers, new
    # approach, final facts); esegui_task records it after its writes, the real shell does it here.
    dedalo._registra_stato_lavoro(progetto)
    # The whole output: the daimon wrapper sizes it to the free context, like every tool result.
    uscita = (esito.stdout or "") + (esito.stderr or "")
    output = uscita if esito.returncode == 0 else f"{uscita}\n(exit code {esito.returncode})"
    return CommandOutput(output, esito.returncode)


def strumenti() -> list:
    """The two bare-agent tools; empty unless ``attiva()``."""
    if not attiva():
        return []

    def bash(command: str) -> str:
        """Run a bash command in the repository (a real shell inside the task sandbox).

        Args:
            command: any bash command line, e.g. `grep -rn "name" src/` or `python -m pytest tests/x.py -q`.
        """
        return _esegui(["bash", "-lc", command], command, "bash", command, argv_riconosciuto(command))

    def str_replace_editor(command: str, path: str, file_text: str = "", old_str: str = "",
                           new_str: str = "", insert_line: int = 0, view_range: list[int] | None = None) -> str:
        """View, create and edit files in the repository.

        Args:
            command: one of `view`, `create`, `str_replace`, `insert`.
            path: file path, absolute or relative to the repository root.
            file_text: content of the new file (`create`).
            old_str: exact text to replace, it must occur exactly once (`str_replace`).
            new_str: replacement text (`str_replace`) or text to insert (`insert`).
            insert_line: insert `new_str` after this line number (`insert`, 0 = top).
            view_range: `[start, end]` lines to show (`view`, 1-based, end -1 = to the end).
        """
        dati = {"command": command, "path": path, "file_text": file_text, "old_str": old_str,
                "new_str": new_str, "insert_line": insert_line, "view_range": view_range or []}
        bersaglio = f"{command} {path}" + (f" {view_range}" if view_range else "")
        return _esegui([sys.executable, "-c", _EDITOR, json.dumps(dati)], "view", "str_replace_editor",
                       bersaglio, ["str_replace_editor", command, path])

    def _directory(_argomenti: dict) -> Path:
        from . import dedalo

        return dedalo._destinazione_canonica() or Path.cwd()

    bash.directory_lavoro = _directory
    str_replace_editor.directory_lavoro = _directory
    str_replace_editor.is_write_call = lambda a: str(a.get("command")) in {"create", "str_replace", "insert"}
    return [bash, str_replace_editor]
