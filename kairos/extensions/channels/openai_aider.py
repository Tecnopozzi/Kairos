"""Opt-in: the whole engine for a tool-less Aider request (`KAIROS_OPENAI_SENZA_STRUMENTI=dedalo`).

Aider sends the files in the chat and wants them back whole. The files go into a fresh project of
Dedalo's sandbox, the ordinary engine works there with its own tools, and the changed files return in
Aider's `whole` format. The formats are Aider's own (`base_coder.get_files_content`,
`wholefile_prompts.system_reminder`, `wholefile_coder.get_edits`).
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from kairos import config
from kairos.core import annullo, llm, perimetro
from kairos.core.schemas import InboundMessage, UserContext
from kairos.extensions.channels import openai_engine
from kairos.extensions.daimones.core.hodegos import hodegos_catene
from kairos.extensions.hooks import briciole
from kairos.extensions.observability import inferenze, traccia_gusci

logger = logging.getLogger("kairos.openai_aider")

_FILES_PREFIX = "I have *added these files to the chat*"
_EXAMPLES_END = "I switched to a new code base."
_REMINDER = "To suggest changes to a file you MUST return the entire content of the updated file."
# The reminder shows the fence pair Aider chose for these files.
_FENCES = re.compile(r"^path/to/filename\.js\n(\S+)\n// entire file content \.\.\.\n[^\n]*\n(\S+)$", re.MULTILINE)

# shortcut: the fixed destination is a process-wide variable, so these turns run one at a time;
# make it a ContextVar in dedalo.py if one server must work for several Aider clients at once.
_ONE_AT_A_TIME = threading.Lock()


@dataclass
class AiderRequest:
    files: dict[str, str]  # the path as Aider wrote it -> content
    listing: str  # Aider's own message with the files
    request: str
    history: list[dict[str, Any]]
    fence: tuple[str, str]


def parse(messages: list[dict[str, Any]]) -> AiderRequest | None:
    """The files and the task of a `whole` format request, or None for any other request."""
    texts = [m["content"] or "" for m in messages]
    fences = [found[-1] for text in texts if (found := _FENCES.findall(text))]
    listed = [i for i, m in enumerate(messages[:-1])
              if m["role"] == "user" and texts[i].startswith(_FILES_PREFIX)]
    if not fences or not listed:
        return None
    opening, closing = fences[-1]
    start, end = re.escape(opening), re.escape(closing)
    # Aider picks a fence no line of the files starts with, and closes right after the last byte:
    # the closing one is followed by the next file or by the end of the message.
    files = dict(re.findall(rf"\n([^\n]+)\n{start}\n(.*?){end}\n(?=\n[^\n]+\n{start}\n.|\Z)",
                            texts[listed[-1]], re.DOTALL))
    if not files:
        return None
    request = texts[-1]
    if _REMINDER in request:
        request = request.rpartition(_REMINDER)[0].rstrip()
    # Out of the history: Aider's one-shot example, its format rules and the listing (now on disk).
    examples = max((i + 2 for i, text in enumerate(texts[:listed[-1]]) if text.startswith(_EXAMPLES_END)), default=0)
    history = [m for i, m in enumerate(messages[:-1])
               if i >= examples and i not in (listed[-1], listed[-1] + 1)
               and m["role"] not in {"system", "developer"}]
    return AiderRequest(files, texts[listed[-1]], request, history, (opening, closing))


def _on_disk(project: Path, name: str) -> Path:
    path = (project / name.replace("\\", "/")).resolve()  # an Aider on Windows sends backslashes
    if not path.is_relative_to(project) or path == project:
        raise RuntimeError("A file of the chat lies outside the project folder")
    return path


def write_files(project: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        path = _on_disk(project, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")


def changed_files(project: Path, aider: AiderRequest) -> dict[str, str]:
    """Chat files whose content changed, plus the new files the request names by path.

    Other new files are the worker's own probes and build files: Aider would write them over the
    client's (Cargo.toml and CMakeLists.txt are never in the chat). Aider cannot delete a file.
    """
    changed = {}
    for name, before in aider.files.items():
        path = _on_disk(project, name)
        if path.is_file() and (after := path.read_text(encoding="utf-8")) != before:
            changed[name] = after
    known = {_on_disk(project, name) for name in aider.files}
    for name in dict.fromkeys(re.findall(r"[\w./+-]*\w\.\w+", aider.request)):
        path = (project / name).resolve()
        if path not in known and path.is_relative_to(project) and path.is_file():
            changed[path.relative_to(project).as_posix()] = path.read_text(encoding="utf-8")
    return changed


def render(answer: str, changed: dict[str, str], fence: tuple[str, str]) -> str:
    """The answer, then one file listing per changed file. Aider reads every fence as a file."""
    parts = ["\n".join(line for line in answer.splitlines() if not line.startswith(fence)).strip()]
    for name, content in changed.items():
        if any(line.startswith(fence) for line in content.splitlines()):
            raise RuntimeError("A changed file contains the fence Aider chose: it would be cut there")
        if content and not content.endswith("\n"):
            content += "\n"
        parts.append(f"{name}\n{fence[0]}\n{content}{fence[1]}")
    return "\n\n".join(filter(None, parts)) + "\n"


def _task(project: Path, aider: AiderRequest) -> str:
    return (
        f"Dedalo project: {project.name}\n"
        f"Canonical absolute path: {project}\n"
        "Write only in that project; do not clone another repository for this task.\n"
        "The project holds only the files listed below: tests and build files stay with the user.\n\n"
        f"{aider.listing}\n{aider.request}\n"
    )


def run(turn: Any, aider: AiderRequest, render_history: Callable[[list], str],
        failure: type[Exception]) -> tuple[str, dict[str, Any]]:
    """One whole engine turn in a temporary project; the folder is removed however it ends."""
    from kairos.core import router_turno

    while not _ONE_AT_A_TIME.acquire(timeout=0.2):
        if turn.cancelled.is_set():
            raise annullo.TurnoAnnullato()
    project = None
    previous = os.environ.get("KAIROS_DEDALO_DESTINAZIONE")
    seed = llm.REQUEST_SEED.set(turn.body.get("seed"))
    selected = hodegos_catene.REQUEST_MODEL.set(turn.body["model"])
    llm.reset_no_model_signal()
    traccia_gusci.inizia_turno(turn.scope, 1)
    story: list[dict[str, Any]] = []
    try:
        openai_engine._ensure_extensions()
        config.DEDALO_ROOT.mkdir(parents=True, exist_ok=True)
        project = Path(tempfile.mkdtemp(prefix="aider-", dir=config.DEDALO_ROOT)).resolve()
        os.environ["KAIROS_DEDALO_DESTINAZIONE"] = str(project)
        write_files(project, aider.files)
        ctx = UserContext(user_id=turn.scope, access="admin", lang="", memory_scope=turn.scope,
                          display_name="Client", system_prompt="Give a clear, factual answer.",
                          channel="openai_api", extra={"memory_read_only": True, "session_key": turn.scope},
                          perimetro=perimetro.Perimetro(canale="openai_api"))
        with annullo.turno(turn.scope), perimetro.ambito(ctx.perimetro), \
                traccia_gusci.capture_story() as story, inferenze.capture_usage() as usage:
            if turn.cancelled.is_set():
                raise annullo.TurnoAnnullato()
            answer = router_turno.esegui(
                ctx, InboundMessage(user_id=turn.scope, text=_task(project, aider), channel="openai_api"),
                history=render_history(aider.history), registra_turno=False, applica_hook=False).text
            annullo.controlla()
            if llm.no_model_available():
                raise RuntimeError("Engine could not complete the turn")
            answer = openai_engine._without_recap(briciole.stacca(answer or "")[0])
            changed = changed_files(project, aider)
            if not answer.strip() and not changed:
                raise RuntimeError("Engine returned an empty answer")
            return render(answer, changed, aider.fence), dict(usage)
    except Exception as exc:
        if turn.cancelled.is_set() or isinstance(exc, annullo.TurnoAnnullato):
            raise annullo.TurnoAnnullato() from exc
        raise failure(exc, story) from exc
    finally:
        traccia_gusci.fine_turno()
        hodegos_catene.REQUEST_MODEL.reset(selected)
        llm.REQUEST_SEED.reset(seed)
        if previous is None:
            os.environ.pop("KAIROS_DEDALO_DESTINAZIONE", None)
        else:
            os.environ["KAIROS_DEDALO_DESTINAZIONE"] = previous
        if project is not None:
            shutil.rmtree(project, ignore_errors=True)
            if project.exists():
                logger.warning("Temporary project not removed: %s", project)
        _ONE_AT_A_TIME.release()
