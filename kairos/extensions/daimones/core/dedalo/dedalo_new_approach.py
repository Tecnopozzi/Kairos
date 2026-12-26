"""Dedalo's bounded recovery protocol for cycles without successful writes."""
from __future__ import annotations

import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from kairos import config
from kairos.core import guardia_uscita

EXTERNAL_RESEARCH = (
    "The hypotheses tested on the data you were given have not settled the question. If the given data "
    "cannot decide it, look for external data about the items involved (public databases, reference files, "
    "documentation), use it in your procedure, and say what you fetched. Your training has a cutoff and "
    "your memory can be wrong: checking facts in public, reliable reference sources is how careful work is "
    "done, not cheating. What stays forbidden is only looking for the solution or the tests of this specific "
    "task (copies of this exact exercise and its answers). Your commands have network access (for example "
    "Python urllib or curl) even if you have no dedicated search tool."
)
REQUEST = (
    "Repeated cycles ended without a successful write. Present a NEW approach, "
    "different from all approaches already presented, in exactly one text line "
    "(never a tool call):\n"
    "NEW_APPROACH: <what you will do differently; edit project-relative/path OR "
    "command `exact command` OR external search: small generic question; how you will check it>\n"
    "Name at least one action not yet performed in this turn. A file must be named "
    "as an edit target, not merely something to read. Do not execute the approach yet. "
    "If knowledge is missing, look up a SMALL, generic piece: an error message, "
    "API usage, or library behavior."
)
_MARKER = re.compile(r"^NEW_APPROACH:\s*(\S[^\n]*)$", re.M)
_EDIT = re.compile(
    r"\b(?:edit|change|modify|update|patch|create|write)\s+(?:`(?P<quoted>[^`\n]+)`|(?P<bare>[\w./-]+))", re.I,
)
_COMMAND = re.compile(r"\b(?:command|run|execute)\s+`([^`\n]+)`", re.I)
# Models also write commands in plain prose ("Run python -m compileall src to ..."): the command runs
# until a connective word or the end of the clause. The first word must look like a program, not prose.
_COMMAND_PLAIN = re.compile(
    r"\b(?:run|rerun|execute)\s+(?!`)(.+?)(?=\s+(?:to|and|then|again|once|with|so|for|before|after)\b|[;,]|\.\s|\.$|$)",
    re.I,
)
_NOT_A_PROGRAM = set("the a an it them this that all every each tests test suite again".split())
_SEARCH = re.compile(
    r"\bexternal (?:search|research):\s*([^;]+)"
    r"|\b(?:search|look up|look for)\s+(?:the\s+)?(?:internet|web|online)\s+(?:for\s+)?([^;.]+)",
    re.I,
)
_WORDS = re.compile(r"[a-z0-9_]+")
_FILLER = set("a an the i will to and or of in on for with then it this that new approach".split())
_SYNONYMS = {"change": "edit", "modify": "edit", "update": "edit", "patch": "edit",
             "verify": "check", "validate": "check", "execute": "run", "inspect": "check"}


def normalize_command(command: str) -> str:
    """Normalize shell spacing while preserving quoted argument contents."""
    try:
        return shlex.join(shlex.split(command))
    except ValueError:
        return command.strip()


def words(text: str) -> set[str]:
    return {_SYNONYMS.get(word, word) for word in _WORDS.findall(text.casefold()) if word not in _FILLER}


@dataclass
class NewApproach:
    silent_cycles: int = 0
    successful_write: bool = False
    accepted: int = 0
    presented: list[str] = field(default_factory=list)
    action_sets: list[set[str]] = field(default_factory=list)
    stop_reason: str = ""

    def actions(self) -> tuple[set[str], set[str], set[str]]:
        """Read actual tool calls, including commands whose process exited nonzero."""
        from kairos.core.daimon import percorsi_letti

        read_files, commands, changed = set(), set(), set()
        for action in guardia_uscita.recorded_work("dedalo")["actions"]:
            if action.get("errore", action.get("tool_call_error", False)):
                continue
            args = action.get("argomenti", action.get("tool_args", {})) or {}
            if not isinstance(args, dict):
                continue
            result = str(action.get("risultato", action.get("result", "")) or "")
            if result.startswith(("run stopped:", "[Ciclope]", "tool not available in this phase",
                                  "REFUSED:", "Not running:", "Command not on whitelist:")):
                continue
            name = action.get("nome", action.get("tool_name", ""))
            read_paths = []
            if name in {"run_command", "esegui_comando"} and (args.get("command") or args.get("comando")):
                command = str(args.get("command") or args["comando"])
                commands.add(normalize_command(command))
                # Reuse the engine's reader parser: patterns and option arguments are not files.
                read_paths = percorsi_letti(command)
                for value in read_paths:
                    path = Path(value)
                    read_files.add(path.relative_to(Path.cwd()).as_posix() if path.is_relative_to(Path.cwd()) else value)
            if name in {"leggi_file", "read_file"}:
                path = args.get("file", args.get("percorso", args.get("path", "")))
                if path:
                    read_files.add(str(path).removeprefix("./"))
            if (name in {"execute_task", "run_command", "esegui_task", "esegui_comando", "scrittura_file_in_testo"}
                    and not read_paths and (
                        "PROPOSED CHANGES" in result
                        or result.startswith(("file written:", "files written:"))
                    )):
                self.successful_write = True
                if args.get("file"):
                    changed.add(str(args["file"]).removeprefix("./"))
        return read_files, commands, changed

    def observe_cycle(self) -> bool:
        """Count recorded tool-cap, context-window, and repetition stops, once per cycle."""
        if not config.NUOVA_STRADA:
            return False
        from kairos.core.daimon import (
            MOTIVO_FINESTRA, MOTIVO_TETTO, MOTIVO_PROROGA_ESAURITA,
            MOTIVO_RIPETIZIONE, MOTIVO_RIPETUTA, MOTIVO_RISULTATO_IDENTICO,
        )
        self.actions()
        work = guardia_uscita.recorded_work("dedalo")
        self.successful_write |= work["changed"]
        if self.successful_write:
            return False
        stopped = work["repeated"] or (
            work["finish"] == "fermata" and any(reason in work["result"] for reason in (
                MOTIVO_FINESTRA, MOTIVO_TETTO, MOTIVO_PROROGA_ESAURITA,
                MOTIVO_RIPETIZIONE, MOTIVO_RIPETUTA, MOTIVO_RISULTATO_IDENTICO,
            ))
        )
        if stopped:
            self.silent_cycles += 1
        return self.silent_cycles >= 2

    def validate(self, response: str) -> str:
        """Reject already performed actions and near duplicate proposals in Python."""
        matches = list(_MARKER.finditer(response.strip()))
        if len(matches) != 1:
            return "missing or ambiguous NEW_APPROACH: line"
        proposal = matches[0].group(1).strip()
        _, commands, changed = self.actions()
        actions: set[str] = set()
        for match in _EDIT.finditer(proposal):
            path = match.group("quoted") or match.group("bare")
            path = path.rstrip(".,").removeprefix("./")
            parsed = PurePosixPath(path)
            if (not parsed.is_absolute() and ".." not in parsed.parts
                    and (match.group("quoted") or "/" in path or "." in path) and path not in changed):
                actions.add("edit:" + path)
        named = _COMMAND.findall(proposal) or [
            command.strip() for command in _COMMAND_PLAIN.findall(proposal)
            if command.split() and command.split()[0].casefold() not in _NOT_A_PROGRAM
        ]
        actions.update("command:" + normalize_command(command) for command in named
                       if normalize_command(command) not in commands)
        queries = [a or b for a, b in _SEARCH.findall(proposal)]
        actions.update("search:" + " ".join(sorted(words(query))) for query in queries
                       if words(query) and not any(words(query) <= words(command) for command in commands))
        reason = ""
        if not actions:
            reason = "no new action: named commands or edit targets were already used, or no explicit action was named"
        tokens = words(proposal)
        for previous, previous_actions in zip(self.presented, self.action_sets):
            old = words(previous)
            # Jaccard >= 0.65 rejects mostly identical content despite word order/filler.
            # Equal action identities also catch paraphrases with entirely different wording.
            similarity = len(tokens & old) / max(1, len(tokens | old))
            if similarity >= 0.65 or (actions and actions <= previous_actions):
                reason = "approach already presented: same actions or normalized word similarity >= 0.65"
                break
        self.presented.append(proposal)
        self.action_sets.append(actions)
        return reason

    def request(self, ask: Callable[[str], str]) -> str:
        """Allow one correction and at most three accepted approaches per turn."""
        if self.accepted >= 3:
            self.stop_reason = "three new approaches exhausted without a successful write"
            guardia_uscita.scatto("router.nuova_strada_uscita", self.stop_reason)
            return ""
        reason = ""
        for _ in range(2):
            read_files, commands, changed = self.actions()
            prompt = "\n\n".join((
                REQUEST, EXTERNAL_RESEARCH,
                "Recorded files accessed: " + repr(sorted(read_files)),
                "Recorded commands executed: " + repr(sorted(commands)),
                "Recorded files modified: " + repr(sorted(changed)),
                "Previously presented approaches: " + repr(self.presented),
                ("Rejected: " + reason + ". Please present a different one." if reason else ""),
            )).rstrip()
            guardia_uscita.scatto("router.nuova_strada_chiesta")
            response = ask(prompt)
            reason = self.validate(response)
            if not reason:
                self.accepted += 1
                guardia_uscita.scatto("router.nuova_strada_accettata")
                return "NEW_APPROACH: " + self.presented[-1]
            guardia_uscita.scatto("router.nuova_strada_rifiutata", reason)
        self.stop_reason = "two new approach proposals rejected"
        guardia_uscita.scatto("router.nuova_strada_uscita", self.stop_reason)
        return ""
