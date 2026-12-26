"""Client-executed tools: a daimon's call parks the turn until the external client returns the result.

The OpenAI-compatible channel runs the ordinary engine in its own thread. When a daimon calls one of
the client's tools, the call is handed to the channel (one call at a time) and the thread waits for
the client's result. Nothing here knows about HTTP: the channel owns transport and timeouts.
While a bridge is bound, the work runs in the free policy (no Dedalo cages), see `protected()`.
"""
from __future__ import annotations

import inspect
import hashlib
import json
import queue
import re
import shlex
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Callable

from jsonschema import Draft202012Validator, ValidationError, validators

from kairos import config
from kairos.core import annullo


def _additional_properties(validator: Any, value: Any, instance: Any, schema: dict[str, Any]) -> Any:
    # Properties a skipped patternProperties would cover are not "additional": accept them.
    if "patternProperties" not in schema:
        yield from Draft202012Validator.VALIDATORS["additionalProperties"](validator, value, instance, schema)


_ESCAPE_OR_CLASS = re.compile(r"\\.|\[(?:\\.|[^\]])*\]")
_KEY_MAX = 128


def _bounded_regex(pattern: str) -> bool:
    """Whether a client regex is cheap to run on a property name.

    Backtracking blows up only through a repeated group (nested quantifiers, repeated alternation)
    or a backreference. Without them it is polynomial in the name length, with the number of
    quantifiers as exponent: few quantifiers on a name of at most _KEY_MAX characters stay cheap.
    """
    if re.search(r"\\[1-9]|\(\?P=", pattern):
        return False
    flat = _ESCAPE_OR_CLASS.sub("a", pattern)
    if re.search(r"\)\s*[*+{]", flat) or len(re.findall(r"(?<!\()[*+?]|\{\d*,", flat)) > 3:
        return False
    try:
        re.compile(pattern)
    except re.error:
        return False
    return True


def _pattern_properties(validator: Any, patterns: dict[str, Any], instance: Any, schema: dict[str, Any]) -> Any:
    if not validator.is_type(instance, "object"):
        return
    extra = schema.get("additionalProperties", True)
    known = schema.get("properties") or {}
    bounded = all(_bounded_regex(p) for p in patterns)
    for key, value in instance.items():
        if bounded and len(key) <= _KEY_MAX:
            matched = [p for p in patterns if re.search(p, key)]
            for p in matched:
                yield from validator.descend(value, patterns[p], path=key, schema_path=p)
            if matched or key in known or extra is True:
                continue
            if isinstance(extra, dict):
                yield from validator.descend(value, extra, path=key)
                continue
        elif key in known or extra is True:
            continue
        # shortcut: the name cannot be matched safely (or additionalProperties is false): a key outside
        # `properties` must fit some schema that could take it. Upgrade with a time-limited matcher.
        candidates = [*patterns.values(), *([] if extra is False else [extra])]
        if not any(validator.evolve(schema=s).is_valid(value) for s in candidates):
            yield ValidationError(f"{value!r} for {key!r} is not valid under any patternProperties schema")


# Client regexes never run in the engine: Python's re has no time limit (ReDoS). The schema still
# reaches the model and the client untouched, and the client enforces its own patterns.
ClientValidator = validators.extend(Draft202012Validator, {
    "pattern": lambda *_: (), "patternProperties": _pattern_properties,
    "additionalProperties": _additional_properties})

_TYPES = {"string": str, "integer": int, "number": float, "boolean": bool, "array": list, "object": dict}
_WAIT_SECONDS = 0.2


def posix_shell_tool(definition: dict[str, Any] | None) -> bool:
    """Whether engine probes written in POSIX sh may run on this client command tool.

    shortcut: the tool definition is the only evidence. A Windows client whose definition names
    neither PowerShell nor cmd.exe still receives POSIX probes; upgrade if one appears.
    """
    return definition is not None and not re.search(r"powershell|cmd\.exe", json.dumps(definition), re.IGNORECASE)


# Windows runtime signals: uname, pytest and cmd errors.
# A path alone may belong to source read by a probe on Linux.
_WINDOWS_OUTPUT = re.compile(
    r"MINGW(?:32|64)_NT|MSYS_NT|CYGWIN_NT|\bplatform win32\b"
    r"|is not recognized as an internal or external command", re.MULTILINE)

# A frame alone can be diff context or file content; require the runtime traceback header.
_WINDOWS_TRACEBACK = re.compile(
    r"^Traceback \(most recent call last\):\r?\n[ \t]+File [\"'][A-Za-z]:\\{1,2}[\w .-]+\\",
    re.MULTILINE)


def windows_output(text: str, *, command: str = '') -> bool:
    """Whether client output shows Windows, keeping file readbacks out of traceback evidence."""
    runtime_signal = bool(_WINDOWS_OUTPUT.search(text))
    try:
        payload = json.loads(text)
    except (ValueError, TypeError):
        payload = None
    if isinstance(payload, str):
        text = payload
    elif isinstance(payload, dict):
        text = '\n'.join(payload[key] for key in ('stdout', 'stderr', 'output')
                         if isinstance(payload.get(key), str))
    # Separate streams identify genuine errors even when stdout contains a complete traceback.
    errors = payload['stderr'] if isinstance(payload, dict) and isinstance(payload.get('stderr'), str) else text
    if runtime_signal or _WINDOWS_OUTPUT.search(text):
        return True
    if not _WINDOWS_TRACEBACK.search(errors):
        return False
    if not (isinstance(payload, dict) and isinstance(payload.get('stderr'), str)):
        # A file readback can print a complete traceback. Without separate stderr, abstain.
        words = shlex.shlex(command, posix=True, punctuation_chars=True)
        words.whitespace_split = True
        try:
            if any(word.replace('\\', '/').rsplit('/', 1)[-1].lower() in {'cat', 'cat.exe'} for word in words):
                return False
        except ValueError:
            return False
    return True


class BridgeClosed(Exception):
    """The client is gone: the parked call can never receive its result."""


@dataclass
class ClientBridge:
    """One turn's client catalog and the two queues between engine thread and channel."""

    tools: list[dict[str, Any]]
    sampling: dict[str, Any] = field(default_factory=dict)
    reply_tokens: int | None = None  # the client's max_tokens, when it sent one
    pending_handoff: str = field(default="", init=False)
    completion_state: dict[str, Any] = field(default_factory=dict, init=False)
    terminal_contract: tuple[str, str, str] | None = field(default=None, init=False)
    completed_calls: int = field(default=0, init=False)
    resume_workspace: Callable[[str], str] | None = field(default=None, init=False, repr=False)
    remaining_steps: int | None = field(default=None, init=False)
    last_arguments: dict[str, dict[str, Any]] = field(default_factory=dict, init=False)
    internal_answers: int = field(default=0, init=False)
    windows_client: bool = field(default=False, init=False)  # set once its output shows Windows
    outbox: queue.Queue = field(default_factory=queue.Queue)
    inbox: queue.Queue = field(default_factory=queue.Queue)

    def yield_for_time(self) -> None:
        """Park without changing the model history when no workspace call is pending.

        Only an unambiguous command tool can provide a harmless heartbeat. Other
        catalogs defer the yield to the next real call rather than inventing arguments.
        """
        candidates = [
            (tool['function'], key)
            for tool in self.tools
            for key, spec in (tool['function'].get('parameters', {}).get('properties') or {}).items()
            if spec.get('type') == 'string' and (
                key in {'command', 'cmd'} or 'command' in spec.get('description', '').lower())
        ]
        if len(candidates) == 1:
            definition, parameter = candidates[0]
            arguments = {parameter: 'echo'}
            if ClientValidator(definition.get('parameters') or {}).is_valid(arguments):
                self.call(definition['name'], arguments, heartbeat=True)

    def call(self, name: str, arguments: dict[str, Any], *, heartbeat: bool = False, observation: bool = False,
             review_completion: bool = False, closing: bool = False) -> str:
        """Emit the call to the client and wait for its raw result, kept whole.

        An answer given by the engine itself never reaches the client: at
        ``CLIENT_INTERNAL_ANSWERS_MAX`` in a row the worker's run stops, so one client
        step cannot hold an unbounded number of model calls. ``closing`` marks the engine's own
        closing call, outside any daimon run: there an engine answer is a delivery hold, never a stop.
        """
        from kairos.core import llm

        probe = heartbeat or observation

        def internal(answer: str) -> str:
            # The engine's closing call runs outside any daimon run, where no stop is caught:
            # an engine answer there holds delivery and returns to the worker.
            return 'Delivery stopped once: ' + answer if closing else self._internal(probe, answer)
        definition = next((t['function'] for t in self.tools if t['function']['name'] == name), None)
        if definition is None:
            return internal(f"ERROR: invalid arguments for {name}: unknown client tool")
        schema = definition.get('parameters') or {'type': 'object', 'properties': {}}
        errors = list(ClientValidator(schema).iter_errors(arguments))
        if errors:
            return internal(f"ERROR: invalid arguments for {name}: {errors[0].message}")
        # A string schema alone accepts empty commands, which terminal clients cannot execute.
        for key, spec in (schema.get('properties') or {}).items():
            if (isinstance(spec, dict) and spec.get('type') == 'string'
                    and (key in {'command', 'cmd'} or 'command' in spec.get('description', '').lower())
                    and key in arguments and not str(arguments[key]).strip()):
                return internal(f"ERROR: invalid arguments for {name}: {key} must contain a command")
        # La consegna puo' partire dal worker, prima della chiusura del canale.
        # Il contratto viene dal client: nessun nome di comando e' speciale qui.
        if self.terminal_contract is not None and not heartbeat:
            tool, parameter, command = self.terminal_contract
            value = arguments.get(parameter)
            if name == tool and isinstance(value, str) and _chained_terminal(value, command):
                # The client recognises its terminal command only as the whole command
                # (for example, `cd ... && submit` is not a recognised command).
                return internal(
                    f"ERROR: `{command}` concludes the session and the client accepts it only as the "
                    f"whole command. Run the other commands in a separate call, then send `{command}` alone.")
            if name == tool and isinstance(value, str) and (
                    value == command or value.startswith(command + " ")):
                from kairos.core.verifica_completamento import richiamo_riproduzione

                gap = richiamo_riproduzione(self.completion_state)
                if gap:
                    from kairos.core.router_engine import _ricorda_verdetto

                    _ricorda_verdetto("NON FATTO", gap)
                    return internal("OUTCOME: NOT DONE\nDEDALO_TASK: " + gap)
                if handover := self.completion_state.pop('red_run_handover', ''):
                    if closing:
                        # The judge keeps the evidence in red_run_evidence.
                        return internal(handover)
                    # The repeated refusal ends here: the Demiurge judges the measured evidence.
                    from kairos.core.daimon import ferma_corsa

                    from kairos.core import guardia_uscita

                    guardia_uscita.stato_estensioni()['completion_review'] = {
                        'reason': 'red_run_refusals', 'verdict': None, 'evidence': [],
                        'referenced_results': [{'output': handover}],
                    }
                    ferma_corsa(handover)
                if review_completion and not probe:
                    from kairos.core import guardia_uscita
                    from kairos.core.daimon import ferma_corsa

                    # A worker's terminal call is a completion proposal, never a judge verdict.
                    guardia_uscita.stato_estensioni()['completion_review'] = {
                        'reason': 'client_delivery', 'verdict': None, 'evidence': [],
                    }
                    ferma_corsa('The worker requested delivery. Review the recorded work before delivering.')
        if not probe and config.CLIENT_RED_CHECK_FIRST:
            from kairos.core.proof_runs import first_edit_refusal

            if refusal := first_edit_refusal(self.completion_state, name, arguments):
                return internal(refusal)
        # The optional rerun yields control before consuming the delivery reserve.
        budget = self.completion_state.get('untested_input_budget')
        if not probe and budget and (
                self.completed_calls - budget['start'] >= budget['calls']
                or (self.remaining_steps is not None and self.remaining_steps <= budget['reserve'])):
            from kairos.core import guardia_uscita
            from kairos.core.daimon import ferma_corsa

            self.completion_state.pop('untested_input_budget', None)
            if closing:
                return internal('The additional input round reached its step budget. Review the recorded evidence.')
            guardia_uscita.stato_estensioni()['completion_review'] = {
                'reason': 'untested_input_budget', 'verdict': None, 'evidence': [],
            }
            ferma_corsa('The additional input round reached its step budget. Review the recorded evidence.')
        self.last_arguments[name] = dict(arguments)
        wire_arguments = dict(arguments)
        # Only the engine probe carries the diff fingerprint; worker reads stay literal.
        # The stat wrapper is POSIX sh: a PowerShell/cmd client keeps its probe as written.
        measuring = observation and self.completion_state.pop('diff_probe_measure', None)
        if measuring and posix_shell_tool(definition):
            wire_arguments[measuring] = _with_diff_stat(str(arguments[measuring]))
        else:
            measuring = None
        # The worker command stays literal, including on Git Bash: no growth
        # toward the Windows limit of 8191 characters. Status comes from the client;
        # without structured metadata it stays unknown, including on POSIX.
        event = ("call", name, json.dumps(wire_arguments, ensure_ascii=False))
        # Engine probes are read-only measurements: the channel must not dress them as worker commands.
        self.outbox.put(event + ("engine",) if heartbeat or observation else event)
        with llm.slot_ceduto():  # the client may take minutes: the local server is free meanwhile
            while True:
                annullo.controlla()
                try:
                    result = self.inbox.get(timeout=_WAIT_SECONDS)
                except queue.Empty:
                    continue
                if isinstance(result, BaseException):
                    raise result
                self.internal_answers = 0
                command = '\n'.join(str(arguments.get(key, '')) for key, spec in (schema.get('properties') or {}).items()
                                    if isinstance(spec, dict) and (key in {'command', 'cmd'}
                                        or 'command' in spec.get('description', '').lower()))
                self.windows_client = self.windows_client or windows_output(str(result), command=command)
                if measuring:
                    result, fingerprint = _read_diff_stat(str(result))
                    self.completion_state['diff_probe_fingerprint'] = fingerprint
                elif not (heartbeat or observation):
                    # A worker command may have changed the tree (or created a repository with
                    # `git init`/`git clone`): the next probe measures again.
                    self.completion_state.pop('diff_probe_fingerprint', None)
                    self.completion_state.pop('no_repository', None)
                    self.completion_state.pop('written_files', None)
                from kairos.core import guardia_uscita

                # Each client step grants a fresh slice of engine time. Waiting for
                # the client never spends the next slice or ends the live session.
                guardia_uscita.stato_estensioni()['tempo_turno_inizio'] = time.monotonic()
                if heartbeat or observation:
                    # Engine observations do not change the worker's evidence or progress.
                    return result
                from kairos.core.verifica_completamento import execution_record, registra_riproduzione

                self.completion_state.setdefault('completion_history', []).append(
                    execution_record(name, arguments.copy(), result))
                registra_riproduzione(self.completion_state, arguments, str(result))
                self.completed_calls += 1
                return result

    def _internal(self, probe: bool, answer: str) -> str:
        """Count an engine answer to the worker; the one reaching the limit stops its run.

        Engine probes run outside any daimon run: nothing there could catch the stop.
        """
        if probe:
            return answer
        self.internal_answers += 1
        if self.internal_answers >= config.CLIENT_INTERNAL_ANSWERS_MAX > 0:
            from kairos.core.daimon import ferma_corsa

            self.internal_answers = 0
            ferma_corsa(f"{config.CLIENT_INTERNAL_ANSWERS_MAX} engine answers in a row without a client step. "
                        + answer)
        return answer

    def names(self) -> tuple[str, ...]:
        return tuple(tool["function"]["name"] for tool in self.tools)

    def functions(self, *, executable: bool = True) -> list[Callable[..., str]]:
        """The client's catalog as callables; not executable = listed only (same head in every phase)."""
        return [_function(self, tool["function"], executable) for tool in self.tools]


_STAT_BEGIN = '\n[engine-diff-stat]\n'
_STAT_END = '\n[/engine-diff-stat]\n'


def _with_diff_stat(command: str) -> str:
    """Measure alongside an existing client command, preserving its output and exit status.

    The fingerprint hashes the whole tracked diff plus the untracked files' names and contents:
    a `--stat` line keeps its counts when an edit is replaced by another of the same size.
    """
    return ("{\n" + command + "\n}\n_k_probe_status=$?\n"
            "if _k_probe_stat=$(git rev-parse -q --verify HEAD >/dev/null 2>&1 && { "
            "git -c color.ui=false diff HEAD --binary --no-ext-diff; "
            "git ls-files --others --exclude-standard -- ':/'; "
            # `cat` goes on past an unreadable entry (a nested repository, a dangling link).
            "git ls-files -z --others --exclude-standard -- ':/' | xargs -0 cat; "
            "} 2>/dev/null | git hash-object --stdin); then\n"
            "printf '\\n[engine-diff-stat]\\n%s\\n[/engine-diff-stat]\\n' \"$_k_probe_stat\"\n"
            "fi\n(exit \"$_k_probe_status\")")


def _read_diff_stat(output: str) -> tuple[str, str | None]:
    """Missing evidence invalidates the cache; an empty stat is a measured clean tree.

    A client may append its own trailer to every output (a prompt line, the cwd): it stays in
    the output, the measurement goes.
    """
    original, marker, tail = output.rpartition(_STAT_BEGIN)
    stat, end, trailer = tail.partition(_STAT_END)
    if not marker or not end:
        return output, None
    return original + trailer, hashlib.sha256(stat.encode()).hexdigest()


_SECTION = re.compile(r'\n\[engine-section (\w+)\]\n(.*?)\n\[/engine-section \1 (\d+)\]\n', re.DOTALL)


def with_sections(probes: dict[str, str]) -> str:
    """One client command: each named probe in its own section, then the tree's stat.

    A section closes with the count of its printable ASCII characters: a client that clips long
    outputs, even inside a section, is told apart from one that returned it whole.
    """
    parts = []
    for name, probe in probes.items():
        parts.append('_k_section=$( {\n' + probe + '\n} 2>&1 )\n'
                     f"printf '\\n[engine-section {name}]\\n%s\\n[/engine-section {name} %s]\\n' "
                     '"$_k_section" '
                     '"$(printf %s "$_k_section" | LC_ALL=C tr -cd \' -~\' | wc -c | tr -d \' \')"')
    return _with_diff_stat('\n'.join(parts))


def read_sections(output: str) -> dict[str, str]:
    """The sections of a ``with_sections`` output that came back whole.

    Each section reads as if its probe had been sent alone, with the client's own trailer.
    """
    found = list(_SECTION.finditer(output))
    header = output[:found[0].start()] if found else ''
    trailer = output[found[-1].end():] if found else ''
    return {m[1]: header + (m[2] + '\n' if m[2] else '') + trailer for m in found
            if sum(' ' <= char <= '~' for char in m[2]) == int(m[3])}


def tree_state(bridge: ClientBridge) -> str | None:
    """What a measurement of the working tree stays valid for, or None when nothing is known.

    The measured fingerprint; without one (no commit yet, a clipped stat) the current worker step,
    since only a worker step changes the tree.
    """
    fingerprint = bridge.completion_state.get('diff_probe_fingerprint')
    step = getattr(bridge, 'completed_calls', None)
    return fingerprint if fingerprint is not None or step is None else f'step {step}'


def _command_key(bridge: ClientBridge) -> str | None:
    """The command parameter `_client_probe` will fill, or None when the stat cannot ride along."""
    if bridge.terminal_contract is not None:
        return bridge.terminal_contract[1]
    keys = [key for tool in bridge.tools
            for key, spec in (tool['function'].get('parameters', {}).get('properties') or {}).items()
            if spec.get('type') == 'string' and (key in {'command', 'cmd'}
                or 'command' in spec.get('description', '').lower())]
    return keys[0] if len(keys) == 1 else None


def cached_diff_probe(command: str) -> str | None:
    """Reuse a remote measurement only for the last measured Git diff stat."""
    bridge = active()
    if bridge is None:
        return None
    state = bridge.completion_state
    cache = state.setdefault('diff_probe_cache', {})
    current = tree_state(bridge)
    previous = cache.get(command)
    if current is not None and previous is not None and previous[0] == current:
        return previous[1]
    from kairos.core.router_engine import _client_probe

    state['diff_probe_measure'] = _command_key(bridge)
    try:
        output = _client_probe(command)
    finally:
        state.pop('diff_probe_measure', None)
    if output is not None and state.get('diff_probe_fingerprint') is not None:
        cache[command] = (state['diff_probe_fingerprint'], output)
    return output


BRIDGE: ContextVar[ClientBridge | None] = ContextVar("kairos_client_bridge", default=None)


def active() -> ClientBridge | None:
    return BRIDGE.get()


def protected() -> bool:
    """Today's caged Dedalo, unless the flag says free or the client executes the tools."""
    return config.DEDALO_SANDBOX and BRIDGE.get() is None


def local_shell() -> bool:
    """Free policy on Kairos's own machine: Dedalo's real shell, with no client in between."""
    return not config.DEDALO_SANDBOX and BRIDGE.get() is None


def execution_tool_names() -> tuple[str, ...]:
    """Names of the tools that act on the workspace in the free policy."""
    bridge = BRIDGE.get()
    return bridge.names() if bridge is not None else ("bash", "str_replace_editor")


_NOT_HERE = ("NOT EXECUTED: this phase does not act on the workspace. "
             "Hand the work over to the specialist who does.")


def workspace_delegate(controller: str) -> str:
    """The registry designates writers and the controller through which they run."""
    from kairos.core import registries

    return next(iter(sorted(
        spec.name for spec in registries.all_daimones()
        if controller and spec.tramite == controller and spec.strumenti_che_scrivono
    )), "")


def workspace_executor() -> str:
    """Resolve an unaddressed workspace handoff only when the registry is unambiguous."""
    from kairos.core import registries

    writers = [spec.name for spec in registries.all_daimones() if spec.strumenti_che_scrivono]
    return writers[0] if len(writers) == 1 else ""


def _function(bridge: ClientBridge, definition: dict[str, Any], executable: bool = True) -> Callable[..., str]:
    """A plain callable with the client's name and typed parameters, so Agno builds the schema."""
    schema = definition.get("parameters") or {"type": "object", "properties": {}}
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or ())
    validator = ClientValidator(schema)
    name = definition["name"]

    def client_tool(**kwargs: Any) -> str:
        arguments = {k: v for k, v in kwargs.items() if v is not None or k in required}
        errors = sorted(validator.iter_errors(arguments), key=lambda e: list(e.path))
        if errors:
            return bridge._internal(False, f"ERROR: invalid arguments for {name}: {errors[0].message}")
        if not executable:
            return _NOT_HERE
        return bridge.call(name, arguments, review_completion=True)

    parameters, annotations = [], {}
    for key, spec in properties.items():
        kind = _TYPES.get(spec.get("type") if isinstance(spec, dict) else None, Any)
        annotations[key] = kind
        parameters.append(inspect.Parameter(
            key, inspect.Parameter.KEYWORD_ONLY, annotation=kind,
            default=inspect.Parameter.empty if key in required else None))
    client_tool.__name__ = client_tool.__qualname__ = name
    client_tool.__signature__ = inspect.Signature(  # type: ignore[attr-defined]
        sorted(parameters, key=lambda p: p.default is not inspect.Parameter.empty), return_annotation=str)
    client_tool.__annotations__ = {**annotations, "return": str}
    described = [f"    {key}: {spec.get('description', '')}".rstrip()
                 for key, spec in properties.items() if isinstance(spec, dict)]
    client_tool.__doc__ = (definition.get("description") or name) + (
        "\n\nArgs:\n" + "\n".join(described) if described else "")
    return client_tool


def _chained_terminal(value: str, command: str) -> bool:
    """Whether the terminal command appears as one segment of a compound command."""
    import shlex

    try:
        lexer = shlex.shlex(value, posix=True, punctuation_chars=';&|')
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return False
    head = shlex.split(command)
    segments: list[list[str]] = [[]]
    for token in tokens:
        if token in (';', '&&', '||', '|', '&'):
            segments.append([])
        else:
            segments[-1].append(token)
    return len(segments) > 1 and any(s[:len(head)] == head for s in segments)
