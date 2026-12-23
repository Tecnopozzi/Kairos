"""Prove meccaniche di completamento: il Ciclope propone, il Demiurgo decide."""
from __future__ import annotations

import ast
import io
import json
import re
import shlex
import textwrap
import tokenize
from typing import Any

from kairos.core import guardia_uscita


class CommandOutput(str):
    """Tool text retaining the process status until its history record is built."""

    exit_code: int

    def __new__(cls, output: str, exit_code: int) -> CommandOutput:
        result = super().__new__(cls, output)
        result.exit_code = exit_code
        return result


def execution_record(tool: str, arguments: Any, result: Any) -> dict[str, Any]:
    """Retain local status or a client's structured status, never infer it from prose."""
    output = str(result)
    exit_code = getattr(result, 'exit_code', None)
    if exit_code is None:
        try:
            payload = json.loads(output)
        except (ValueError, TypeError):
            payload = None
        if (isinstance(payload, dict) and type(payload.get('exit_code')) is int
                and isinstance(payload.get('stdout'), str) and isinstance(payload.get('stderr'), str)):
            exit_code = payload['exit_code']
            output = payload['stdout'] + '\n' + payload['stderr']
    record = {'strumento': tool, 'argomenti': arguments, 'esito': output}
    if type(exit_code) is int:
        record['exit_code'] = exit_code
    return record


def _recorded_arguments(record: dict[str, Any]) -> dict[str, Any]:
    """Decode the worker's recorded arguments without evaluating shell text."""
    arguments = record.get('argomenti', {})
    if isinstance(arguments, str):
        try:
            arguments = ast.literal_eval(arguments)
        except (ValueError, SyntaxError):
            return {'command': arguments}
    if isinstance(arguments, tuple) and len(arguments) == 2:
        arguments = arguments[1]
    return arguments if isinstance(arguments, dict) else {}


def recorded_command(record: dict[str, Any]) -> str:
    """Decode the worker's recorded command without evaluating shell text."""
    arguments = _recorded_arguments(record)
    return str(arguments.get('command') or arguments.get('comando') or arguments.get('cmd') or '')


def _clean_output(record: dict[str, Any]) -> str:
    """The tool's own output, without the engine's appended judgments and orders."""
    output = re.split(r'\n\n?\[(?:Ciclope|engine fact)', str(record.get('esito', '')), maxsplit=1)[0]
    return re.sub(r'\x1b\[[0-9;]*m', '', output)


def _is_edit(record: dict[str, Any]) -> bool:
    command = recorded_command(record)
    return bool(re.search(r'\bgit\s+(?:stash\s+(?:pop|apply)|apply)\b', command) or _modifies_files(command)
                or (_recorded_arguments(record).get('path')
                    and command in ('create', 'str_replace', 'insert', 'undo_edit')))


def _base_flags(history: list[dict[str, Any]]) -> list[tuple[bool, bool]]:
    """Per record: (on the unmodified base, after the first edit); `git stash` parks the patch."""
    flags, base, edited = [], True, False
    for record in history:
        if re.search(r'\bgit\s+stash\b(?!\s+(?:pop|apply|list|show|drop|clear|branch))', recorded_command(record)):
            base = True
        elif _is_edit(record):
            base, edited = False, True
        flags.append((base, edited))
    return flags


def last_run_failure(history: list[dict[str, Any]]) -> str:
    """Read the latest execution, ignoring reads and the judge's appended prose."""
    return _last_red_run(history)[0]


# Summary lines of test runners (pytest, unittest, JUnit/Maven, Gradle, Jest, Mocha, cargo) and of
# scripts printing both counts («2/4 passed, 2 failed»): a sentence naming only failures is prose.
_RUNNER_SUMMARY = re.compile(
    r'^.*\b\d+ (?:failed|passed|errors?)\b.* in [\d.]+m?s\b.*$'
    r'|^.*\b\d+(?:/\d+)? passed\b.*\b\d+ failed\b.*$|^.*\b\d+ failed\b.*\b\d+(?:/\d+)? passed\b.*$'
    r'|^FAILED \((?:failures|errors)=\d+.*$'
    r'|^.*\bTests run: \d+, Failures: \d+.*$'
    r'|^\d+ tests completed, \d+ failed.*$'
    r'|^Tests:\s+.*\b\d+ failed\b.*$'
    r'|^\s*\d+ failing\s*$'
    r'|^test result: \w+\. .*$', re.M)


def _last_red_run(history: list[dict[str, Any]]) -> tuple[str, dict[str, Any] | None]:
    """The failure of the latest measured run and its record; ('', None) when it is green."""
    from kairos.core.proof_runs import on_original_code

    flags = _base_flags(history)
    original = on_original_code(history)
    has_patch = not all(original)
    pre_existing = _base_results(history)[0]
    for index in range(len(history) - 1, -1, -1):
        record = history[index]
        # A run with the patch stashed after editing measures the base, not the delivery;
        # so does a run before the first edit, once an edit exists.
        # La scrittura di un diagnostico non cambia la revisione del sorgente:
        # anche il controllo finale usa la provenienza delle prove di riproduzione.
        if original[index] and has_patch:
            continue
        command = recorded_command(record)
        output = str(record.get('esito', '')).split('\n[Ciclope judgment]', 1)[0]
        output = re.sub(r'\x1b\[[0-9;]*m', '', output)
        # Script invocations include inline and heredoc reproductions. File reads
        # containing test source or old logs are not executions.
        executes = bool(re.search(
            r'(?:^|[;&|\n])\s*(?:uv\s+run\s+|timeout\s+\S+\s+)?'
            r'(?:(?:\S*/)?(?:python[\d.]*|pytest|cargo|go|npx|node|mvnw?|gradlew?|bash|sh|make)\b|\./\S+)', command))
        if not executes and not runner_di(command):
            continue
        # Only a test runner's summary counts: a printed checklist («3 failures are environment
        # issues») is the worker's prose, not a run result.
        summary = '\n'.join(_RUNNER_SUMMARY.findall(output))
        failures = [int(number) for match in re.findall(r'\b(\d+)\s+(?:failed|failures?|failing)\b|\bfailures?\s*[:=]\s*(\d+)', summary, re.I)
                    for number in match if number]
        errors = [int(number) for match in re.findall(r'\b(\d+)\s+errors?\b|\berrors?\s*[:=]\s*(\d+)', summary, re.I)
                  for number in match if number]
        failed = max(failures, default=0) + max(errors, default=0)
        # Legacy clients send text only: use the last standalone status line,
        # never an exit code quoted inside an exception or diagnostic sentence.
        statuses = re.findall(
            r'^[ \t]*\(?exit(?:[ _]code)?[ \t]*[:=]?[ \t]*(-?\d+)'
            r'(?:[ \t]*,[ \t]*no output)?[ \t]*\)?[ \t\r]*$', output, re.I | re.M)
        exit_code = record.get('exit_code')
        if exit_code is None:
            exit_code = int(statuses[-1]) if statuses else 0
        if failed or exit_code or re.search(r'(?m)^Traceback \(most recent|^FAILED\b|^--- FAIL:', output):
            # The engine measured this very run on the original code itself (see _baseline_probe).
            if [_red_key(record), sum(_is_edit(r) for r in history)] in stato_riproduzione().get('baseline_cleared_runs', ()):
                return '', None
            # Only failures already red on the original code: the run is as green as the base allows.
            if flags[index][1] and _only_pre_existing(output, failed or 1, pre_existing):
                return '', None
            return f'last run: {failed or 1} failed' + (f' (exit {exit_code})' if exit_code else ''), record
        # A runner, summary or explicit exit status establishes a newer run.
        # An unmeasured diagnostic print alone cannot erase a failing repro.
        if (runner_di(command) or failures or errors or statuses or record.get('exit_code') == 0
                or re.search(r'\b\d+ (?:passed|passing)\b|\nOK\b', output)):
            return '', None
    return '', None


def _red_run_fact(history: list[dict[str, Any]], record: dict[str, Any]) -> str:
    """Which run holds the refusal, and how a failure of the original code is shown to be one.

    «last run: 1 failed» stood for ~40 submits while the worker's own last scripts
    printed PASS; it never learnt that a pytest run several steps earlier was meant.
    """
    fact = f' The red run is {_running_line(recorded_command(record))[:_REVIEW_COMMAND_CHARS]!r}.'
    _, measured, _ = _base_results(history)
    nodes = sorted(_failed_nodes(_clean_output(record)) - measured)
    if nodes:
        fact += (' Its failing tests were never run on the original code: ' + ', '.join(nodes[:20])
                 + '. If they fail there too, run exactly these tests once on the original code '
                 'in ONE command, so the edits always come back (git stash && <the test command>; git stash pop): failures red there too do not block delivery.')
    return fact


_PYTEST_FILTERS = ('-k', '-m', '--ignore', '--ignore-glob', '--deselect')
_PYTEST_VALUES = ('-c', '-p', '-o', '-W', '-r', '-n', '--rootdir', '--tb', '--maxfail', '--timeout',
                  '--confcutdir', '--basetemp', '--durations', '--cov', '--log-level', '--color')


def _pytest_run(command: str) -> tuple[str, tuple[str, ...], tuple[str, ...]] | None:
    """(cwd, paths, filters) of a single-line pytest invocation, wherever it sits in the chain."""
    if '\n' in command:
        return None
    cwd = ''
    for segment in re.split(r'&&|\|\||;|\|', command):
        try:
            argv = shlex.split(segment)
        except ValueError:
            return None
        if argv[:1] == ['cd'] and len(argv) == 2:
            cwd = argv[1].rstrip('/')
        if argv[:1] == ['timeout'] and len(argv) > 2:
            argv = argv[2:]
        if argv[:2] == ['uv', 'run']:
            argv = argv[2:]
        if argv and re.fullmatch(r'python[\d.]*', argv[0].rsplit('/', 1)[-1]) and argv[1:2] == ['-m']:
            argv = argv[2:]
        if not argv or argv[0].rsplit('/', 1)[-1] != 'pytest':
            continue
        paths: list[str] = []
        filters: list[str] = []
        options = iter(argv[1:])
        for arg in options:
            name = arg.split('=', 1)[0]
            if name in _PYTEST_FILTERS or arg in ('--lf', '--last-failed', '--sw', '--stepwise'):
                filters.append(arg if '=' in arg or arg.startswith('--l') or arg.startswith('--s')
                               else f'{arg} {next(options, "")}')
            elif arg in _PYTEST_VALUES:
                next(options, None)
            elif not arg.startswith('-') and not re.fullmatch(r'\d?>&?\d?|/dev/null', arg):
                path = arg[len(cwd) + 1:] if cwd and arg.startswith(cwd + '/') else arg
                paths.append(path.removeprefix('./'))
                if '::' in path:
                    filters.append(path)
        return cwd, tuple(sorted(paths)), tuple(sorted(filters))
    return None


def _case_counts(output: str) -> tuple[int, int] | None:
    """(failed, total) from the last summary line counting passed/failed cases."""
    lines = re.findall(r'(?m)^.*\b\d+ (?:passed|failed)\b.*$|^.*\b\d+ errors? in [\d.]+s.*$', output)
    if not lines:
        return None
    # «2/4 passed, 2 failed» counts four cases, not six.
    if (ratio := re.search(r'\b(\d+)/(\d+) passed\b', lines[-1])) and int(ratio[1]) <= int(ratio[2]):
        return int(ratio[2]) - int(ratio[1]), int(ratio[2])
    counts = re.findall(r'\b(\d+) (passed|failed|errors?)\b', lines[-1])
    failed = sum(int(n) for n, kind in counts if kind != 'passed')
    return failed, sum(int(n) for n, _ in counts)


def _red(output: str, counts: tuple[int, int] | None) -> bool:
    if counts:
        return counts[0] > 0
    return bool(re.search(r'(?m)^Traceback \(most recent|^(?:FAILED|ERROR)\b|\b\d+ errors? in [\d.]+s|'
                          r'\(exit (?:code )?[1-9]\d*\)|exit_code=[1-9]\d*', output))


_READ_ONLY = ('cd', 'cat', 'head', 'tail', 'sed', 'grep', 'rg', 'ls', 'find', 'wc', 'nl', 'awk',
              'less', 'more', 'echo', 'printf', 'pwd', 'stat', 'diff', 'file', 'tree', 'which')


def _shell_segments(command: str) -> list[list[str]] | None:
    """Simple commands of a shell line, split on control operators outside quotes.

    Here-document bodies are data, redirection targets are not commands; None when the
    quoting cannot be parsed.
    """
    lines: list[str] = []
    end = None
    for line in command.split('\n'):
        if end is not None:
            if line.strip() == end:
                end = None
            continue
        if (opening := re.search(r"<<-?\s*(['\"]?)([A-Za-z_][\w.-]*)\1", line)):
            end = opening[2]
        lines.append(line)
    text = '\n'.join(lines)
    pieces: list[str] = []
    current: list[str] = []
    quote = ''
    substitution = False
    i = 0
    while i < len(text):
        char = text[i]
        if quote:
            if char == '\\' and quote == '"' and i + 1 < len(text):
                current.append(text[i:i + 2])
                i += 2
                continue
            if char == quote:
                quote = ''
            elif quote == '"' and (char == '`' or text[i:i + 2] == '$('):
                # A substitution inside double quotes runs a command this scan does not split out.
                substitution = True
            current.append(char)
        elif char == '\\':
            current.append(text[i:i + 2])
            i += 2
            continue
        elif char in '\'"':
            quote = char
            current.append(char)
        elif char == '#' and (not current or current[-1] in ' \t'):
            while i < len(text) and text[i] != '\n':
                i += 1
            continue
        elif char in ';\n()`' or char in '|&' and not (
                current and current[-1] in '<>' or char == '&' and text[i + 1:i + 2] == '>'):
            pieces.append(''.join(current))
            current = []
        else:
            current.append(char)
        i += 1
    if quote:
        return None
    pieces.append(''.join(current))
    try:
        segments = [argv for argv in (shlex.split(piece) for piece in pieces) if argv]
    except ValueError:
        return None
    return segments + [['$(']] if substitution else segments


def _read_only(argv: list[str]) -> bool:
    if argv[0] == 'find':
        actions = [i for i, arg in enumerate(argv) if arg in ('-exec', '-execdir', '-ok', '-okdir')]
        for start in actions:
            end = next((i for i in range(start + 1, len(argv)) if argv[i] in (';', '+')), len(argv))
            if start + 1 >= end or not _read_only(argv[start + 1:end]):
                return False
        return True
    return argv[0] in _READ_ONLY or (
        argv[0] == 'git' and argv[1:2] in (['diff'], ['status'], ['show'], ['log'], ['grep']))


def _executed(command: str) -> bool:
    """Commands that run code; reads, searches and prints of source do not.

    A command whose quoting cannot be parsed counts as not executed: an unreadable read must not
    pass for a run (for example, quoted `\\|` in grep).
    """
    segments = _shell_segments(command)
    # Harness delivery commands return verdict prose, not a check's measured output.
    return bool(segments) and not all(_read_only(s) or s[0] in ('submit', 'finish') for s in segments)


def _failing_files(output: str) -> list[str]:
    return sorted({a or b for a, b in re.findall(
        r'(?m)^(?:(?:FAILED|ERROR)\s+(?:collecting\s+)?|_+ ERROR collecting )([^\s:]+\.py)|'
        r'^([^\s:]+\.py)::\S+\s+(?:FAILED|ERROR)\b', output)})


def _covers(paths: tuple[str, ...], target: str) -> bool:
    return not paths or any(p in ('.', '') or target == p or target.startswith(p.rstrip('/') + '/')
                            for p in paths)


def _failed_nodes(output: str) -> set[str]:
    return {node for node, state in _node_status(output).items() if state != 'PASSED'}


_COLLECTION_ERROR = re.compile(r'(?m)^_* ?ERROR collecting ([^\s:]+?)(?: _+)?[ \t\r]*$'
                               r'|^ERROR ([^\s:]+\.py)(?:[ \t]+-[ \t].*)?[ \t\r]*$')


def _collection_errors(output: str) -> set[str]:
    """Test files pytest could not collect (import error, missing module): red with no node id."""
    return {a or b for a, b in _COLLECTION_ERROR.findall(output)}


def _collection_units(output: str) -> set[str]:
    """Each uncollectable test file with its error, «path (Error: message)», or the path alone.

    The error is the last `E   …` line of the file's «ERROR collecting» section, else the
    message of its short summary line `ERROR path - …`.
    """
    units = set()
    for path in _collection_errors(output):
        quoted = re.escape(path)
        section = re.search(r'(?ms)^_* ?ERROR collecting ' + quoted + r'\b.*?(?=^_{3,}|^={3,}|\Z)', output)
        errors = re.findall(r'(?m)^E\s+(\S.*?)\s*$', section[0]) if section else []
        short = re.search(r'(?m)^ERROR ' + quoted + r'[ \t]+-[ \t]+(\S.*?)\s*$', output)
        error = (errors[-1] if errors else short[1] if short else '').removesuffix('...').rstrip()
        units.add(f'{path} ({error})' if error else path)
    return units


def _new_units(units: set[str], known: set[str]) -> set[str]:
    """Units not already red in `known`.

    Two collection errors of the same file are the same red when one text starts the other: a short
    summary line truncates the message («...»), and a side that prints no message matches by path.
    """
    def parts(unit: str) -> tuple[str, str | None]:
        if '::' in unit:
            return unit, None
        path, _, error = unit.partition(' (')
        return path, error[:-1]

    def same(unit: str, other: str) -> bool:
        (path, error), (other_path, other_error) = parts(unit), parts(other)
        if error is None or other_error is None:
            return unit == other
        return path == other_path and (error.startswith(other_error) or other_error.startswith(error))

    return {unit for unit in units if not any(same(unit, other) for other in known)}


def _failed_units(output: str) -> set[str]:
    """Failing nodes plus whole test files that failed to collect, keyed by their path and error.

    A file that cannot be collected on the original code gives no node to compare: the same file
    failing to collect with the same error is the same pre-existing red; another error is new.
    """
    return _failed_nodes(output) | _collection_units(output)


def _base_results(history: list[dict[str, Any]]) -> tuple[set[str], set[str], list[tuple[str, ...]]]:
    """Test nodes on the original code, before the first edit or with the patch stashed.

    Returns (pre-existing failures, nodes with a recorded status, paths of unfiltered runs that list
    every failure). A test the patch writes, or one the request names, is the work itself: never pre-existing.
    """
    from kairos.core.proof_runs import on_original_code

    current = guardia_uscita._correnti.get()
    request = current.materiale_utente if current else ''
    written = _patch_writes(history)
    failed: set[str] = set()
    measured: set[str] = set()
    covered: list[tuple[str, ...]] = []
    for record, base in zip(history, on_original_code(history)):
        command = recorded_command(record)
        if base and _executed(command):
            output = _clean_output(record)
            status = _node_status(output)
            measured |= set(status) | _collection_errors(output)
            failed |= _failed_units(output)
            # An unfiltered run listing all its failures shows every other test it covered passing.
            run, counts = _pytest_run(command), _case_counts(output)
            if run and not run[2] and counts and len(_failed_nodes(output)) >= counts[0]:
                covered.append(run[1])
    # Units the engine itself measured red on the original code (see _baseline_probe).
    engine_base = set(stato_riproduzione().get('baseline_red_units', ()))
    failed |= engine_base
    measured |= engine_base
    pre_existing = {node for node in failed if not _work_node(node, written, request)}
    return pre_existing, measured, covered


def _patch_writes(history: list[dict[str, Any]]) -> str:
    """Commands and paths of the records that write files.

    `git stash && <tests>; git stash pop` only brings the patch back: the tests it names are the
    ones it ran on the original code, not files the patch writes.
    """
    return '\n'.join(recorded_command(r) + '\n' + str(_recorded_arguments(r).get('path') or '')
                     for r in history if _is_edit(r) and not _restores_stash_only(r))


def _restores_stash_only(record: dict[str, Any]) -> bool:
    command = recorded_command(record)
    return bool(re.search(r'\bgit\s+stash\s+(?:pop|apply)\b', command)
                and not re.search(r'\bgit\s+apply\b', command) and not _modifies_files(command)
                and not (_recorded_arguments(record).get('path')
                         and command in ('create', 'str_replace', 'insert', 'undo_edit')))


def _work_node(node: str, written: str, request: str) -> bool:
    """A test the patch writes, or one the request names, is the work itself."""
    if '::' not in node:
        node = node.split(' (', 1)[0]  # an uncollectable file with its error
    return node.split('::', 1)[0] in written or bool(re.search(
        r'(?<![\w./])' + re.escape(node.split('::')[-1].split('[', 1)[0]) + r'(?![\w/])', request))


def _only_pre_existing(output: str, failed: int, pre_existing: set[str]) -> bool:
    """Every failure of the run is listed by node (or uncollectable file) and was already red on the original code."""
    nodes = _failed_units(output)
    return bool(nodes) and failed <= len(nodes) and not _new_units(nodes, pre_existing)


def _running_line(command: str) -> str:
    """The line that runs a script written by a here-document earlier in the same command.

    `cat > t.py << 'EOF' ... EOF` then `python t.py`: the run is `python t.py`, and a later
    `python t.py` is the same scope. A script fed on standard input has no other
    name and stays whole.
    """
    if '<<' not in command:
        return command
    lines: list[str] = []
    end = None
    for line in command.split('\n'):
        if end is not None:
            if line.strip() == end:
                end = None
            continue
        if (opening := re.search(r"<<-?\s*(['\"]?)([A-Za-z_][\w.-]*)\1", line)):
            end = opening[2]
        lines.append(line)
    last = lines[-1].strip() if lines and end is None else ''
    return last if last and '<<' not in last else command


def weakened_evidence(history: list[dict[str, Any]], *, narrowed_only: bool = False) -> str:
    """The widest red run of each test file after the edits stands until a run as wide is green.

    A later green run with a node, -k, --ignore or deselect filter, or with fewer collected cases,
    does not clear it; the same run red on the stashed base shows the failure is pre-existing.
    A run whose failures were all red on the original code counts as green; failures never run on
    the original code are asked for one baseline run, not for a fix.
    ``narrowed_only`` reports only red runs followed by such a narrower green run: a red run left
    as the latest status of its scope is not weakened scope.
    """
    from kairos.core.proof_runs import on_original_code

    pre_existing, measured, covered = _base_results(history)
    widest: dict[str, dict[str, Any]] = {}
    edited = False
    for record, base in zip(history, on_original_code(history)):
        edited = edited or not base
        command = recorded_command(record)
        if not edited or not _executed(command):
            continue
        command = _running_line(command)
        output = _clean_output(record)
        counts = _case_counts(output)
        total = counts[1] if counts else 0
        red = _red(output, counts)
        if red and not base and _only_pre_existing(output, counts[0] if counts else 1, pre_existing):
            red = False
        run = _pytest_run(command)
        if run is None:
            # Outside pytest only a run that counts its cases can be compared by width.
            if counts is None:
                continue
            script = next((p for p in _comandi(command) if p[0] != 'cd'), [])
            key = (' '.join(script[:3] if script[1:2] == ['-m'] else script[:2]) if len(script) > 1
                   and script[1] != '-c' else 'inline reproduction')
            if base:
                continue
            if red:
                if total >= widest.get(key, {}).get('total', -1):
                    widest[key] = {'total': total, 'failed': counts[0] if counts else 1,
                                   'command': command, 'run': None}
            elif key in widest and total >= widest[key]['total']:
                del widest[key]
            elif key in widest:
                widest[key]['narrowed'] = True
            continue
        _, paths, filters = run
        if red and not base:
            nodes = _failed_nodes(output)
            for target in _failing_files(output) or [p.split('::', 1)[0] for p in paths] or ['.']:
                if total >= widest.get(target, {}).get('total', -1):
                    widest[target] = {'total': total, 'failed': counts[0] if counts else 1,
                                      'command': command, 'run': run,
                                      'nodes': sorted(n for n in nodes if n.split('::', 1)[0] == target)}
            continue
        for target, entry in list(widest.items()):
            if entry['run'] is None:
                continue
            same = (paths, filters) == entry['run'][1:]
            covers = (not filters and _covers(paths, target)) or same
            if not covers or (paths == entry['run'][1] and total < entry['total']):
                if not red and not base and _covers(tuple(p.split('::', 1)[0] for p in paths), target):
                    entry['narrowed'] = True
                continue
            if red == base and (red or counts and counts[1]):
                del widest[target]
    facts = []
    for target, entry in widest.items():
        if narrowed_only and not entry.get('narrowed'):
            continue
        nodes = entry.get('nodes', [])
        unmeasured = [n for n in nodes if n not in measured
                      and not any(_covers(paths, n.split('::', 1)[0]) for paths in covered)]
        head = (f"{target}: the widest run after the edits had {entry['failed']} failed"
                + (f" of {entry['total']}" if entry['total'] else '') + f" ({entry['command'][:160]!r})")
        if (unmeasured and len(nodes) >= entry['failed']
                and all(n in pre_existing or n in unmeasured for n in nodes)):
            facts.append(head + '; these failing tests were never run on the original code: '
                         + ', '.join(unmeasured[:20]) + '. Run exactly these tests once on the original code '
                         'in ONE command, so the edits always come back (git stash && <the test command>; git stash pop): failures red there too are '
                         'pre-existing and do not block delivery; do not change code unrelated to the request')
        else:
            facts.append(head + '; no later run of the same scope is green')
    return 'weakened evidence: ' + '; '.join(facts) if facts else ''


from kairos.extensions.daimones.core.ciclope.completion_locations import TEST_PATH as _TEST_PATH  # noqa: E402

TEST_DIFF_PROBE = ("git diff HEAD --diff-filter=M --name-only 2>/dev/null | grep -E "
                   + shlex.quote(_TEST_PATH.pattern) + " | head -n 20 | "
                   "xargs -r git diff HEAD -U0 -- 2>/dev/null | head -c 6000")


def changed_test_lines(diff: str) -> dict[str, list[str]]:
    """Added, removed or replaced lines of test files that exist at base."""
    changed: dict[str, list[str]] = {}
    for block in re.split(r'(?m)^diff --git ', diff)[1:]:
        name = re.search(r'(?m)^\+\+\+ b/(\S+)', block)
        lines = re.findall(r'(?m)^[-+](?!--|\+\+).*$', block)
        if name and lines and '--- /dev/null' not in block and _TEST_PATH.search(name[1]):
            changed[name[1]] = lines
    return changed


def test_edit_fact(diff: str) -> str:
    """Report changed lines of pre-existing test files to the judge as recorded data."""
    changed = changed_test_lines(diff)
    if not changed:
        return ''
    return ('\nFACT: the patch changes existing lines of test files that exist at base:\n'
            + '\n'.join(f'{name}:\n' + '\n'.join(lines[:40]) for name, lines in changed.items()))


def test_edit_gap(diff: str, history: list[dict[str, Any]]) -> str:
    """Changed existing tests need full verification without suppressing their original checks."""
    lost = regressions(history)
    if lost:
        return 'DONE rejected: pre-existing checks failed or lost executable coverage: ' + ', '.join(lost)
    changed = changed_test_lines(diff)
    suppressions = [name for name, lines in changed.items() if _adds_test_suppression(lines)]
    if suppressions and not _requested_test_exclusion():
        return ('DONE rejected: the patch changes executability of pre-existing tests; '
                'a run with added skip/xfail rules or early-return guards cannot establish no regression. '
                'Verify the unchanged checks: ' + ', '.join(suppressions))
    flags = _base_flags(history)
    last_edit = max((i for i, record in enumerate(history) if _is_edit(record)), default=-1)
    missing = []
    for name in changed:
        ran = any(
            (run := _pytest_run(recorded_command(record))) and not run[2] and not base
            and any(name == p or name.endswith('/' + p) or _covers((p,), name) for p in run[1] or ('.',))
            for record, (base, _) in list(zip(history, flags))[last_edit + 1:])
        if not ran and name.endswith('.py'):  # shortcut: only pytest runs are recognised for the check
            missing.append(name)
    if not missing:
        return ''
    return ('DONE rejected: existing lines of test files changed by the patch, and no unfiltered run of '
            'the whole file after the last edit: ' + ', '.join(missing) + test_edit_fact(diff))


def _adds_test_suppression(lines: list[str]) -> bool:
    """Recognize added exclusion calls/decorators, ignoring comments and string contents."""
    source = textwrap.dedent('\n'.join(line[1:] for line in lines if line.startswith('+')))
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        tree = None
    if tree is not None:
        # Entirely added definitions are new cases/helpers, not a lost pre-existing check.
        if not any(line.startswith('-') for line in lines):
            tree.body = [node for node in tree.body if not isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        if any(isinstance(node, ast.If) and any(isinstance(child, ast.Return) for child in ast.walk(node))
               for node in ast.walk(tree)):
            return True
        source = ast.unparse(tree)
    tokens = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type not in (tokenize.STRING, tokenize.COMMENT, tokenize.NL,
                                  tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT):
                tokens.append(token.string)
    except (tokenize.TokenError, IndentationError):
        pass  # A zero-context diff can end in the middle of a Python expression.
    return any(name in {'skip', 'skipif', 'skipIf', 'skipUnless', 'xfail', 'expectedFailure'}
               and i > 0 and tokens[i - 1] in ('.', '@')
               for i, name in enumerate(tokens))


def _node_status(output: str) -> dict[str, str]:
    states = r'PASSED|FAILED|ERROR|XFAIL|XPASS|SKIPPED|SKIP|DESELECTED'
    status = {node: state for node, state in re.findall(r'(?m)^(\S+::\S+)\s+(' + states + r')\b', output)}
    status.update({node: state for state, node in re.findall(r'(?m)^(' + states + r')\s+(\S+::\S+)', output)})
    status = {node: 'SKIP' if state == 'SKIPPED' else state for node, state in status.items()}
    return status


def regressions(history: list[dict[str, Any]]) -> list[str]:
    """Base passes that fail with the patch, and active base checks that lose executable coverage.

    The base ends at the first edit of the delivered source, not at a reproduction or test write.
    """
    from kairos.core.proof_runs import on_original_code

    passed_on_base: set[str] = set()
    active_on_base: set[str] = set()
    with_patch: dict[str, str] = {}
    for record, base in zip(history, on_original_code(history)):
        if not _executed(recorded_command(record)):
            continue
        output = _clean_output(record)
        statuses = _node_status(output)
        for node, state in statuses.items():
            if base and state in ('PASSED', 'FAILED', 'ERROR'):
                active_on_base.add(node)
            if base and state == 'PASSED':
                passed_on_base.add(node)
            elif not base:
                with_patch[node] = state
        if not base and (run := _pytest_run(recorded_command(record))):
            deselected = re.findall(r'\b(\d+) deselected\b', output)
            summary = re.findall(r'(?m)^.*\b\d+ (?:passed|failed|skipped|xfailed|xpassed|deselected)\b.*$', output)
            selected = sum(int(n) for n in re.findall(
                r'\b(\d+) (?:passed|failed|skipped|xfailed|xpassed|errors?)\b', summary[-1])) if summary else 0
            omitted = {n for n in active_on_base if n not in statuses
                       and _covers(run[1], n.split('::', 1)[0])}
            # Only a complete verbose inventory identifies omitted cases; a truncated tail cannot.
            if deselected and summary and len(statuses) >= selected and len(omitted) <= int(deselected[-1]):
                with_patch.update({node: 'DESELECTED' for node in omitted})
    excluded = {n for n in active_on_base if with_patch.get(n) in ('XFAIL', 'XPASS', 'SKIP', 'DESELECTED')}
    removed = set(removed_checks(history))
    failing = {n for n in passed_on_base if with_patch.get(n) in ('FAILED', 'ERROR')} - removed
    return sorted(failing | (_vanished(history, passed_on_base) - removed)
                  | (excluded if not _requested_test_exclusion() else set()))


def _vanished(history: list[dict[str, Any]], passed_on_base: set[str]) -> set[str]:
    """Base passes the newest complete run of their file, with the patch, no longer collects."""
    from kairos.core.proof_runs import on_original_code

    listings = [found for record, base in zip(history, on_original_code(history))
                if not base and (found := _run_listing(record)) is not None]
    by_path: dict[str, set[str]] = {}
    for node in passed_on_base:
        by_path.setdefault(node.split('::', 1)[0], set()).add(node)
    vanished: set[str] = set()
    for path, nodes in by_path.items():
        listed = next((found for listing in reversed(listings)
                       if (found := _listing_of(listing, path)) is not None), None)
        if listed is not None:
            vanished |= nodes - listed
    return vanished


def _complete_run_without(record: dict[str, Any], path: str, node: str) -> bool:
    """An unfiltered pytest run of `path` listing every collected case, none of them `node`."""
    listed = _listing_of(_run_listing(record), path)
    return listed is not None and node not in listed


_STOPPED_EARLY = re.compile(
    r'(?m)^!+ *(?:stopping after|Interrupted|KeyboardInterrupt|_pytest\.outcomes\.Exit|Exit\b)')
_RUN_SUMMARY = re.compile(
    r'(?m)^.*\b\d+ (?:passed|failed|skipped|xfailed|xpassed|errors?|deselected)\b.*\bin [\d.]+s\b.*$')


def _run_listing(record: dict[str, Any]) -> tuple[tuple[str, ...], set[str]] | None:
    """(paths, cases) of one unfiltered, uninterrupted pytest run listing every case it collected; else None."""
    run = _pytest_run(recorded_command(record))
    if not run or run[2]:
        return None
    output = _clean_output(record)
    # A run stopped early (-x, --maxfail, Ctrl-C, pytest.exit) never reached the remaining cases.
    if _STOPPED_EARLY.search(output):
        return None
    summary = _RUN_SUMMARY.findall(output)
    # Two summaries are two invocations: which case belongs to which run is unknown.
    if len(summary) != 1 or re.search(r'\b\d+ deselected\b', summary[0]):
        return None
    # Parametrized ids may contain spaces («[rho4-Cannot infer dimensions]»): one verbose line per case.
    listed = set(re.findall(r'(?m)^(\S+::.*?)\s+(?:PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b', output))
    selected = sum(int(n) for n in re.findall(
        r'\b(\d+) (?:passed|failed|skipped|xfailed|xpassed|errors?)\b', summary[0]))
    return (run[1], listed) if 0 < selected <= len(listed) else None


def _listing_of(listing: tuple[tuple[str, ...], set[str]] | None, path: str) -> set[str] | None:
    """The cases of `path` in a complete listing, when the listing names that file with the same id.

    Ids relative to another directory (`cd sub && pytest`, a different rootdir) never name it: unknown,
    so a whole file that vanished is a missed fact rather than a false one.
    """
    if listing is None or not _covers(listing[0], path):
        return None
    cases = {case for case in listing[1] if case.split('::', 1)[0] == path}
    return cases or None


def removed_checks(history: list[dict[str, Any]]) -> list[str]:
    """Base passes the patch removed: their last run failed with the patch, or passed.

    After that last status the patch wrote the check's test file, and the file written whole no
    longer defines it or a later complete run of that file no longer collects it. Its last status is not a measurement of the delivery: the removal
    goes to the judge with the removed lines (see `removed_check_fact`), it is never excused here.
    """
    return sorted(_removal_proofs(history))


def _removal_proofs(history: list[dict[str, Any]]) -> dict[str, str]:
    """Each removed check with its proof: 'text' (the file written whole) or 'run' (a complete run)."""
    from kairos.core.proof_runs import edit_paths, on_original_code

    base_flags = on_original_code(history)
    writes = edit_paths(history)
    passed_on_base: set[str] = set()
    last_seen: dict[str, int] = {}
    for index, (record, base) in enumerate(zip(history, base_flags)):
        if not _executed(recorded_command(record)):
            continue
        for node, state in _node_status(_clean_output(record)).items():
            if base:
                passed_on_base.update([node] if state == 'PASSED' else [])
            last_seen[node] = index
    removed: dict[str, str] = {}
    for node, index in last_seen.items():
        path = node.split('::', 1)[0]
        if node not in passed_on_base:
            continue
        rewrites = [i for i in range(index + 1, len(history)) if any(
            p.replace('\\', '/') == path or p.replace('\\', '/').endswith('/' + path) for p in writes[i] or ())]
        if not rewrites:
            continue
        if _defined_after(history, rewrites, path, node) is False:
            removed[node] = 'text'
        elif any(not base_flags[i] and _complete_run_without(history[i], path, node)
                 for i in range(rewrites[0] + 1, len(history))):
            removed[node] = 'run'
    return removed


def _defined_after(history: list[dict[str, Any]], rewrites: list[int], path: str, node: str) -> bool | None:
    """Whether the test function of `node` is still defined after these writes of its file.

    Known only from a file written whole with its text in the command (`cat > f << EOF`, create);
    a later write that names the function may define it again: unknown (None).
    """
    from kairos.core.proof_runs import _script_texts

    function = node.split('::')[-1].split('[', 1)[0]
    defined: bool | None = True
    for index in rewrites:
        record = history[index]
        texts: dict[str, str] = {}
        _script_texts(recorded_command(record), _recorded_arguments(record), texts)
        whole = [text for name, text in texts.items() if name == path or name.endswith('/' + path)]
        if whole:
            defined = bool(re.search(r'(?m)^[ \t]*(?:async[ \t]+)?def[ \t]+' + re.escape(function) + r'\b', whole[-1]))
        elif re.search(r'(?<!\w)' + re.escape(function) + r'(?!\w)', recorded_command(record)):
            defined = None
    return defined


def removed_check_fact(history: list[dict[str, Any]], diff: str) -> str:
    """The checks the patch removed, with the lines it removes from their test files."""
    proofs = _removal_proofs(history)
    if not proofs:
        return ''
    nodes = sorted(proofs)
    files = {node.split('::', 1)[0] for node in nodes}
    lines = [line for name, changed in changed_test_lines(diff).items()
             if any(name == f or name.endswith('/' + f) for f in files) for line in changed if line.startswith('-')]
    reasons = {'text': 'the patch then wrote its test file whole, and that text no longer defines it',
               'run': 'after its last recorded run the patch rewrote its test file, and the latest complete '
                      'run of that file no longer collects it'}
    told = '; '.join(', '.join(n for n in nodes if proofs[n] == proof) + ': ' + reason
                     for proof, reason in reasons.items() if proof in proofs.values())
    return ('FACT: removed by the patch: ' + ', '.join(nodes) + '. Each passed on the unmodified base. '
            + told + '. Decide from the request whether it asks to remove or change these checks.'
            + ('\nLines the patch removes from those test files:\n' + '\n'.join(lines[:40]) if lines else ''))


def regression_fact(history: list[dict[str, Any]]) -> str:
    nodes = regressions(history)
    return ('FACT: passed on the unmodified base and fails with the patch, or an active base check '
            'lost executable coverage (a regression, not a pre-existing failure): '
            + ', '.join(nodes)) if nodes else ''


def completion_failure(history: list[dict[str, Any]], reason: str) -> str:
    """Recorded results that contradict a completion: red runs, weakened evidence, regressions."""
    return '; '.join(filter(None, (last_run_failure(history) or weakened_evidence(history),
                                   regression_fact(history))))


OPEN_COMPLETION_OBJECTION = 'DONE rejected: the recorded completion objection remains open; no new evidence.'
_OPEN_OBJECTION_CHARS = 600


def open_completion_objection(failure: str) -> str:
    """The still-open objection in compact form: same evidence, same text.

    after the first notice the worker received only
    OPEN_COMPLETION_OBJECTION and retried DONE 13 times without knowing what to change.
    """
    text = ' '.join(failure.split())
    if len(text) > _OPEN_OBJECTION_CHARS:
        text = text[:_OPEN_OBJECTION_CHARS].rstrip() + ' …'
    return f'{OPEN_COMPLETION_OBJECTION} Open objection: {text}'


def completion_notice(history: list[dict[str, Any]], reason: str, state: dict[str, Any], *,
                      failure: str | None = None) -> str:
    """Present an objection once per source revision, scope and measured result.

    completion_failure stays authoritative on every call; silence here is never approval.
    """
    from kairos.core.proof_runs import _source_edit_steps

    failure = completion_failure(history, reason) if failure is None else failure
    if not failure:
        return ''
    # A weakened-evidence objection already names its scope/result. Unrelated runs cannot reopen it.
    scope = '' if failure.startswith('weakened evidence:') else next(
        (_red_key(r) for r in reversed(history) if _executed(recorded_command(r))), '')
    key = (len(_source_edit_steps(history)), failure, scope)
    seen = state.setdefault('completion_objections_seen', set())
    if key in seen:
        return ''
    seen.add(key)
    return failure


def regression_gap(history: list[dict[str, Any]], reason: str) -> str:
    """A completion that calls a recorded regression pre-existing or unrelated contradicts the history."""
    if not re.search(r'pre-?existing|unrelated|not related|already fail|independent of', reason, re.I):
        return ''
    return regression_fact(history)


# A list item asks something of the work unless it only states a fact about its writer
# («I can contribute a fix», «I have run the tests»), offers a permission or a suggestion
# («you can run tests», «it might be a good idea to…», «consider…») or asks the reader a
# question. Issue templates, checklists and agent-harness advice are made of such items:
# taken as requirements they demand recorded evidence nobody can produce. For example,
# «I can contribute a fix for this bug independently» is a fact about the writer, not a deliverable.
_LEAD_CLAUSE = re.compile(r'(?i)^(?:(?:if|when|however|also|additionally|otherwise)\b[^,]*,|as a first step,)\s*')
_FIRST_PERSON = re.compile(r"(?i)^(?:(?:yes|no)\b[,!.]?\s*)?(?:i|we)(?:['’](?:m|ve|ll|d))?\s")
_WISH = re.compile(r"(?i)\b(?:want|wants|need|needs|like|prefer|expect|require|wish|should|must|have to|ask)\b")
_PERMISSION = re.compile(
    r"(?i)^(?:you\s+(?:can|could|may|might)(?!n|['’]t|\s+not\b|\s+never\b)\b|it\s+(?:might|may|could)\s+be\b"
    r"|consider\b|feel free\b|optionally\b)")
_POLITE_ASK = re.compile(r'(?i)^(?:please\b|(?:can|could|would|will)\s+you\b)')
# the client's workflow advice («come up with a rough
# plan … put it into your reasoning», «Think about edge cases …») became requirements needing
# recorded results; nothing the work leaves behind can show them, so DONE was unreachable.
# An item asks something of the delivery only when it names what the work can show: a concrete
# token (code, path, flag, quote, number), an act on an artefact (add, run, rename, …), an artefact
# or a behaviour of the software (file, test, output, error, the fix itself, …), or a statement
# about something other than the worker («the parser must …»). An instruction that describes only
# how to work — method, attitude, reading, care — names none of these and is advice. Items of one
# or two words (a feature name, a platform) are left as they are.
_CONCRETE = re.compile(r"[`'\"()\[\]{}<>=/\\]|--?\w|\d|\b\w+[._]\w+\b|\b[a-z]+[A-Z]\w*")
_ARTEFACT_ACT = re.compile(
    r"(?i)\b(?:add|fix|implement|creat|writ|edit|modif|chang|updat|remov|delet|renam|replac|mov|refactor"
    r"|rewrit|run|rerun|execut|test|reproduc|document|support|return|rais|throw|print|log|emit|expos"
    r"|accept|reject|validat|pars|convert|serializ|install|build|compil|format|lint|commit|deploy"
    r"|migrat|upgrad|downgrad|bump|pin|deprecat|export|import|generat|output|store|sav|load|send"
    r"|display|show|render|warn|fail|pass)\w*")
_ARTEFACT = re.compile(
    r"(?i)\b(?:files?|director(?:y|ies)|folders?|paths?|tests?|functions?|methods?|class(?:es)?|modules?"
    r"|packages?|scripts?|commands?|options?|flags?|arguments?|parameters?|attributes?|propert(?:y|ies)"
    r"|fields?|columns?|rows?|tables?|values?|types?|errors?|exceptions?|warnings?|messages?|outputs?"
    r"|results?|logs?|docs?|documentation|readme|changelog|apis?|endpoints?|interfaces?|features?"
    r"|bugs?|crash(?:es)?|regressions?|behaviou?rs?|inputs?|config(?:uration)?s?|settings?|defaults?"
    r"|versions?|dependenc(?:y|ies)|requests?|responses?|pages?|buttons?|ui|cli|sessions?|cache"
    r"|databases?|schemas?|fix(?:es)?|patch(?:es)?|solutions?|changes?|implementations?)\b")
_STATEMENT = re.compile(
    r"(?i)\b(?:is|are|was|were|has|have|had|does|do|did|will|would|should|must|shall|can|cannot|could"
    r"|may|might|needs?)\b")
_ADDRESSED = re.compile(r"(?i)^(?:you|we|i)\b")


def _names_deliverable(item: str) -> bool:
    """True when the item names something the delivered work can show (see the comment above)."""
    if len(item.split()) < 3:
        return True
    if _STATEMENT.search(item) and not _ADDRESSED.match(item):
        return True
    return bool(_CONCRETE.search(item) or _ARTEFACT_ACT.search(item) or _ARTEFACT.search(item))


def _work_prohibition(item: str) -> bool:
    """A prohibition on changing work artefacts is obeyed by leaving them alone.

    Behavioural negatives (e.g. a parser must not accept invalid input) remain requirements.
    """
    return bool(re.search(r"(?i)\b(?:do not|don['’]t|must not|should not|shall not|may not|cannot|can['’]t|never|"
                          r"under no circumstances|not allowed|forbidden)\b", item)
                and re.search(r'(?i)\b(?:modif\w*|edit\w*|chang\w*|add\w*|creat\w*|writ\w*|'
                              r'delet\w*|remov\w*|renam\w*|touch\w*|introduc\w*)\b', item)
                and re.search(r'(?i)\b(?:tests?|files?|repository|repositories|dependencies|'
                              r'packages?|directories|folders?)\b', item))


def _asks_something(item: str) -> bool:
    if _work_prohibition(item):
        return False
    if item.rstrip().endswith('?') and not _POLITE_ASK.match(item):
        return False
    core = _LEAD_CLAUSE.sub('', item, count=1)
    if re.match(r'(?i)^(?:just\s+)?ignore\s+it\b', core):
        return False
    if _FIRST_PERSON.match(core) and not _WISH.search(core):
        return False
    if not _names_deliverable(core):
        return False
    return not _PERMISSION.match(core)


def _requested_test_exclusion() -> bool:
    """An explicit test-exclusion request permits that work; prohibitions take precedence."""
    current = guardia_uscita._correnti.get()
    request = current.materiale_utente if current else ''
    text = re.sub(r'(?ms)^\s*(```|~~~).*?^\s*\1[^\n]*$', '', request)
    clauses = [part.strip(' \t-*+') for part in re.split(r'[.!?;\n]+', text) if part.strip()]
    tests = r'(?i)\btests?\b'
    exclusion = r'(?i)\b(?:skip|xfail|disable|exclude|guard|expectedFailure|expected failure|early.return)\b'
    negative = r"(?i)\b(?:do not|don['’]t|must not|should not|shall not|never|under no circumstances)\b"
    if any(re.search(tests, clause) and (_work_prohibition(clause)
           or re.search(negative, clause) and re.search(exclusion, clause)) for clause in clauses):
        return False
    return any(re.search(tests, clause) and re.search(exclusion, clause) and _asks_something(clause)
               and (re.match(r'(?i)^(?:skip|xfail|disable|exclude|guard|mark|add|put)\b', clause)
                    or _POLITE_ASK.match(clause) or _WISH.search(clause)) for clause in clauses)


# «OS: Ubuntu», «Python version: 3.12»: a short label and a value with no verb describe the
# reporter's environment; nothing the delivery changes can show them, so they are not requirements.
_LABEL_VALUE = re.compile(r'^([A-Za-z][\w .()/-]{0,40}?):(?:\s+(\S.*))?$')


def _metadata_entry(item: str) -> bool:
    """An imperative label with code in the value («Rename: `a` to `b`») or a comparison makes it a requirement."""
    match = _LABEL_VALUE.match(item)
    value = re.sub(r'\([^()]*\)', '', match[2] or '') if match else ''
    # A one-word label is the verb of the item; longer labels name a property («Runtime version»).
    verb = match and len(match[1].split()) == 1 and _ARTEFACT_ACT.match(match[1])
    # Code in the value asks for a change only under a verb label: a version in backticks is metadata.
    requirement = (verb and '`' in value) or re.search(r'(?i)\b(?:instead of|rather than)\b', value)
    return bool(match and len(match[1].split()) <= 4 and not requirement and not _STATEMENT.search(value)
                and not _ARTEFACT_ACT.search(value))


# A report template asks its author for material («Include output of `tool --info`») and the
# author pastes it in the fenced block right below: that item is answered, not open work. An
# instruction followed by a code example («Update `build()` to …» + snippet) stays a requirement.
_ANSWERED_ASK = re.compile(
    r'(?im)^[ \t]*(?:[-*+]|\d+[.)])[ \t]+(?:\[[ xX]\][ \t]*)?(?:please[ \t]+)?'
    r'(?:include|paste|attach|provide|share|post|copy)\b[^\n]*'
    r'\b(?:outputs?|logs?|tracebacks?|traces?|information|info|details|versions?)\b[^\n]*\n'
    r'(?:[ \t]*\n)*(?=[ \t]*(?:```|~~~))')


def _without_client_instructions(request: str) -> str:
    """The request without the client's own instructions: they say how to work, not what to deliver."""
    return re.sub(r'(?s)<client_instructions>.*?</client_instructions>', '', request)


def enumerated_requirements(request: str) -> list[str]:
    """Keep the user's literal Markdown list items that ask something.

    The client's own instructions (``<client_instructions>``) describe how to work, not the
    task. Fenced source examples are not items, and a request for material answered by the
    fenced block right below it is not open work (``_ANSWERED_ASK``).
    """
    request = _ANSWERED_ASK.sub('', _without_client_instructions(request))
    text = re.sub(r'(?ms)^\s*(```|~~~).*?^\s*\1[^\n]*$', '', request)
    items = [m.strip() for m in re.findall(
        r'(?m)^\s*(?:[-*+]\s+|\d+[.)]\s+)(?:\[[ xX]\]\s*)?(.+)', text)]
    return [item for item in items if _asks_something(item) and not _metadata_entry(item)]


def requirement_gap(request: str, reply: str, history: list[dict[str, Any]]) -> str:
    """Each list item needs explicit, valid references to recorded tool results."""
    from kairos.extensions.tools.json_llm import json_object

    items = enumerated_requirements(request)
    if not items:
        return ''
    field = re.search(r'(?m)^REQUIREMENT_RESULTS:\s*(\{[^\n]*\})\s*$', reply)
    try:
        references = json_object(field[1], 'requirement_results') if field else {}
    except ValueError:
        references = {}
    missing = []
    for index, item in enumerate(items, 1):
        refs = references.get(str(index), [])
        if type(refs) is int:
            # «"1": 45» names one recorded result as plainly as «"1": [45]».
            refs = [refs]
        if not (isinstance(refs, list) and refs and all(
                type(ref) is int and 1 <= ref <= len(history)
                and str(history[ref - 1].get('esito', '')).strip() for ref in refs)):
            missing.append(f'requirement {index}: {item}')
    return 'Missing recorded result references for ' + '; '.join(missing) if missing else ''


# The history grows with every Dedalo cycle: the review shows only the latest results, each cut
# to its tail (where exit status and test summary live), so the Demiurge prompt stays bounded.
_REVIEW_RESULTS = 15
_REVIEW_OUTPUT_CHARS = 600
_REVIEW_COMMAND_CHARS = 300


def requirement_review(request: str, history: list[dict[str, Any]], diff: str = '') -> str:
    """Expose the numbered contract and result IDs used by the completion gate."""
    import json

    items = enumerated_requirements(request)
    review = ''
    if items:
        first = max(1, len(history) - _REVIEW_RESULTS + 1)
        omitted = f' (results 1-{first - 1} omitted, still citable)' if first > 1 else ''
        review = ('\nEnumerated requirements: ' + json.dumps(dict(enumerate(items, 1)), ensure_ascii=False)
                  + f'\nRecorded results{omitted}: ' + json.dumps([
                      {'result_ref': n, 'command': recorded_command(r)[:_REVIEW_COMMAND_CHARS],
                       'output': _clean_output(r)[-_REVIEW_OUTPUT_CHARS:]}
                      for n, r in enumerate(history[first - 1:], first)], ensure_ascii=False)
                  + '\nFor DONE, add REQUIREMENT_RESULTS: a single-line JSON object mapping every '
                    'requirement number to result_ref integers whose outputs address that item, '
                    'for example {"1": [3], "2": [5, 7]}.')
    return review + statement_review(request, diff)


# un caso di validazione (external-task, two reds): the issue asked in prose that non-http(s) schemes be
# «rejected up front»; the closing review saw only the request's list items (harness advice and
# metadata) and the worker's own green tests, never the delivered diff, and accepted a guard placed
# in one platform branch. A prose sentence stating an obligation is a requirement on the delivery;
# the judge must point at the changed lines that implement it. Sentences addressed to the reader
# («you should…») are work instructions and first-person ones are the reporter's narrative: they
# are left out, so the gate never asks for a diff line that cannot exist.
_OBLIGATION = re.compile(r"(?i)\b(?:should|must|shall|has to|have to|(?:is|are) (?:required|expected) to)\b")
_NOT_A_STATEMENT = re.compile(r"(?i)\b(?:you|your|yours|yourself|i|i['’]m|i['’]ve|me|my)\b")
_NOT_PROSE = re.compile(r'\s*(?:#|[-*+]\s|\d+[.)]\s|>|\|)')
_DIFF_LINES_SHOWN = 300
_DIFF_LINE_CHARS = 160

# POSIX sh on the client: tracked changes and new non-ignored files, zero context lines.
# Without git, or outside a repository, the probe states it in one marker line instead of
# exiting 127 with no output: the judge read that silence as «no evidence» (video task, 22/12).
NO_REPOSITORY = '[kairos] no-repository:'
DELIVERY_DIFF_PROBE = (
    'if ! command -v git >/dev/null 2>&1; then echo "' + NO_REPOSITORY + ' git is not installed"; '
    'elif ! _k_top="$(git rev-parse --show-toplevel 2>/dev/null)"; then '
    'echo "' + NO_REPOSITORY + ' the working directory is not a git repository, nor inside one"; '
    'else ( cd "$_k_top" && '
    '{ git diff HEAD --no-ext-diff -U0 -- .; git ls-files --others --exclude-standard | '
    'while IFS= read -r _k_f; do git diff --no-ext-diff --no-index -U0 -- /dev/null "$_k_f"; done; } '
    '| head -c 200000 ); fi')


def no_repository_fact(output: str) -> str:
    """The deterministic fact behind a delivery probe that found no repository, else ''."""
    line = next((row for row in output.splitlines() if row.startswith(NO_REPOSITORY)), '')
    if not line:
        return ''
    reason = line[len(NO_REPOSITORY):].strip()
    return (f'No source diff exists: {reason}. This is a property of the environment, not missing work: '
            'judge the delivery on the current content of the files the tools wrote and on the '
            'recorded results of the commands run after them.')


def delivery_diff() -> tuple[str, str]:
    """The delivered diff, or '' and the fact that the client has no repository.

    A client without git (or outside a repository) keeps that property until the worker's next
    step: until then the probe is not sent again.
    """
    from kairos.core import client_tools

    bridge = client_tools.active()
    state = bridge.completion_state if bridge is not None else {}
    if state.get('no_repository'):
        return '', state['no_repository']
    output = client_tools.cached_diff_probe(DELIVERY_DIFF_PROBE) or ''
    fact = no_repository_fact(output)
    if not fact:
        return output, ''
    state['no_repository'] = fact
    guardia_uscita.scatto('router.delivery_without_repository', fact)
    return '', fact


def stated_requirements(request: str) -> list[str]:
    """Prose sentences of the request that state an obligation on the delivered behaviour."""
    text = re.sub(r'(?ms)^\s*(```|~~~).*?^\s*\1[^\n]*$', '', _without_client_instructions(request))
    found = []
    for paragraph in re.split(r'\n\s*\n', text):
        prose = ' '.join(line.strip() for line in paragraph.splitlines()
                         if line.strip() and not _NOT_PROSE.match(line))
        for sentence in re.split(r'(?<=[.!?])\s+(?=[A-Z`"(*])', prose):
            sentence = sentence.strip()
            if (_OBLIGATION.search(sentence) and not sentence.endswith('?') and not _work_prohibition(sentence)
                    and not _NOT_A_STATEMENT.search(sentence)):
                found.append(sentence)
    return found


def delivery_lines(diff: str) -> list[str]:
    """Changed lines of a `git diff -U0`, as «path:line +text» (new side) or «path:line -text» (old side)."""
    lines: list[str] = []
    path, old, new = '', 0, 0
    for row in diff.splitlines():
        if row.startswith('diff --git '):
            path, old, new = '', 0, 0
        elif row.startswith('+++ '):
            target = row[4:].strip()
            path = target[2:] if target.startswith('b/') else ('' if target == '/dev/null' else target)
        elif row.startswith('--- '):
            source = row[4:].strip()
            if source != '/dev/null' and not path:
                path = source[2:] if source.startswith('a/') else source
        elif hunk := re.match(r'@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@', row):
            old, new = int(hunk[1]), int(hunk[2])
        elif path and new and row.startswith('+'):
            lines.append(f'{path}:{new} +{row[1:]}')
            new += 1
        elif path and old and row.startswith('-'):
            lines.append(f'{path}:{old} -{row[1:]}')
            old += 1
    return lines


def statement_review(request: str, diff: str) -> str:
    """Stated requirements and the delivered changed lines, side by side, with citable IDs."""
    import json

    statements = stated_requirements(request)
    changed = delivery_lines(diff)
    if not statements or not changed:
        return ''
    shown = changed[:_DIFF_LINES_SHOWN]
    omitted = (f' (D{len(shown) + 1}-D{len(changed)} omitted, still citable)'
               if len(changed) > len(shown) else '')
    return ('\nStated requirements (prose sentences of the request): '
            + json.dumps({f'S{n}': s for n, s in enumerate(statements, 1)}, ensure_ascii=False)
            + f'\nDelivered diff, changed lines{omitted}: '
            + json.dumps({f'D{n}': line[:_DIFF_LINE_CHARS] for n, line in enumerate(shown, 1)},
                         ensure_ascii=False)
            + '\nFor DONE, add REQUIREMENT_DIFF: a single-line JSON object mapping every S number to '
              'the D numbers of the changed lines that implement that statement, for example '
              '{"S1": ["D4", "D5"], "S2": ["D9"]}. A statement with no implementing line means the '
              'delivery is incomplete: answer NOT DONE and name it in DEDALO_TASK.')


def statement_gap(request: str, reply: str, diff: str) -> str:
    """Each stated requirement needs at least one valid delivered-diff line ID."""
    from kairos.extensions.tools.json_llm import json_object

    statements = stated_requirements(request)
    total = len(delivery_lines(diff))
    if not statements or not total:
        return ''
    field = re.search(r'(?m)^REQUIREMENT_DIFF:\s*(\{[^\n]*\})\s*$', reply)
    try:
        references = json_object(field[1], 'requirement_diff') if field else {}
    except ValueError:
        references = {}
    missing = []
    for index, statement in enumerate(statements, 1):
        refs = references.get(f'S{index}', references.get(str(index), []))
        if not isinstance(refs, list):
            refs = [refs]
        numbers = [int(m[1]) for ref in refs
                   if isinstance(ref, (str, int)) and not isinstance(ref, bool)
                   and (m := re.fullmatch(r'\s*D?(\d+)\s*', str(ref)))]
        if not (refs and len(numbers) == len(refs) and all(1 <= n <= total for n in numbers)):
            missing.append(f'S{index}: {statement}')
    return ('Missing delivered diff lines for stated requirements ' + '; '.join(missing)
            if missing else '')


def citation_gap(request: str, reply: str, history: list[dict[str, Any]], diff: str = '') -> str:
    """Missing or invalid citations of a DONE: recorded results and delivered diff lines."""
    return '. '.join(gap for gap in (requirement_gap(request, reply, history),
                                     statement_gap(request, reply, diff)) if gap)


def _comandi(comando: str) -> list[list[str]]:
    """Accetta solo shell semplice: directory, runner ed eventuale filtro di visualizzazione."""
    if re.search(r'[\n;`]|\$\(|\|\||(?<![>&])&(?!&)', comando):
        return []
    try:
        parti = [shlex.split(p) for p in re.split(r'\s*(?:&&|\|(?!&))\s*', comando)]
    except ValueError:
        return []
    return [p for p in parti if p]


def runner_di(comando: str) -> str:
    """Riconosce l'eseguibile, mai il nome del tool o una stringa dentro uno script."""
    parti = _comandi(comando)
    if not parti:
        return ''
    # Dopo il runner sono ammessi solo filtri di stdin: una lettura di file puo' falsare l'output.
    for prefisso in comando.split('&&')[:-1]:
        directory = _comandi(prefisso)
        if len(directory) != 1 or directory[0][:1] != ['cd'] or len(directory[0]) != 2:
            return ''
    while parti and parti[0][0] == 'cd' and len(parti[0]) == 2:
        parti.pop(0)
    if not parti:
        return ''
    argv = parti.pop(0)
    for filtro in parti:
        if filtro == ['cat']:
            continue
        if filtro[0] not in ('tail', 'head'):
            return ''
        opzioni = iter(filtro[1:])
        for opzione in opzioni:
            if opzione in ('-n', '-c'):
                if not next(opzioni, '').isdigit():
                    return ''
            elif not re.fullmatch(r'-(?:[nc])?\d+', opzione):
                return ''
    if any(p not in ('2>&1',) and ('>' in p or '<' in p) for p in argv):
        return ''
    if argv[:1] == ['timeout'] and len(argv) > 2:
        argv = argv[2:]
    if argv[:2] == ['uv', 'run']:
        argv = argv[2:]
    if not argv:
        return ''
    exe = argv[0].rsplit('/', 1)[-1]
    if re.fullmatch(r'python[\d.]*', exe) and len(argv) > 2 and argv[1] == '-m':
        exe = argv[2]
    if exe in ('pytest', 'unittest', 'jest', 'mocha'):
        return exe
    if exe == 'npx' and len(argv) > 1 and argv[1] in ('jest', 'mocha'):
        return argv[1]
    if exe in ('cargo', 'go') and argv[1:2] == ['test']:
        return exe
    if exe in ('mvn', 'mvnw', 'gradle', 'gradlew') and any(
            a in ('test', 'verify', 'check') or a.endswith(':test') for a in argv[1:]):
        return 'maven' if exe.startswith('mvn') else 'gradle'
    return ''


def riepilogo_runner(comando: str, uscita: str) -> dict[str, Any] | None:
    """Conta solo riepiloghi numerici del runner eseguito; dati ignoti restano ignoti."""
    runner = runner_di(comando)
    if not runner:
        return None
    testo = re.sub(r'\x1b\[[0-9;]*m', '', uscita)
    if re.search(
        r'(?im)\(exit (?:code )?[1-9]\d*\)|exit_code=[1-9]\d*|timed? out|timeout expired|'
        r'Traceback \(most recent|^FAIL\b|^--- FAIL:|^ERROR:|^error:|BUILD FAILURE|BUILD FAILED|'
        r'^Test Suites:.*[1-9]\d* failed|no tests ran|collected 0 items', testo,
    ):
        return None
    passed = 0
    if runner == 'pytest':
        righe = re.findall(r'(?m)^\s*=*\s*((?:\d+ \w+(?:, )?)+) in [\d.]+s(?: .*?)?\s*=*\s*$', testo)
        if not righe:
            return None
        counts = dict((k, int(v)) for v, k in re.findall(r'(\d+) (\w+)', righe[-1]))
        if counts.get('failed', 0) or counts.get('error', 0) or counts.get('errors', 0):
            return None
        passed = counts.get('passed', 0)
    elif runner == 'unittest':
        match = re.search(r'(?m)^Ran (\d+) tests? in [\d.]+s\s*\n\s*OK(?: \(skipped=(\d+)\))?\s*$', testo)
        if match:
            passed = int(match[1]) - int(match[2] or 0)
    elif runner == 'cargo':
        righe = re.findall(r'(?m)^test result: (\w+)\. (\d+) passed; (\d+) failed;', testo)
        if any(esito != 'ok' or int(failed) for esito, _, failed in righe):
            return None
        passed = sum(int(n) for _, n, _ in righe)
    elif runner == 'go':
        # Go non stampa il numero nel riepilogo di pacchetto: servono i riepiloghi -v dei test.
        if re.search(r'(?m)^PASS\s*$', testo) and re.search(r'(?m)^ok\s+\S+', testo):
            passed = len(re.findall(r'(?m)^--- PASS: \S+ \([\d.]+s\)\s*$', testo))
    elif runner == 'jest':
        righe = re.findall(r'(?m)^Tests:\s+(.+)$', testo)
        if righe and not re.search(r'[1-9]\d* failed', righe[-1]):
            match = re.search(r'(\d+) passed', righe[-1])
            passed = int(match[1]) if match else 0
    elif runner == 'mocha':
        if not re.search(r'(?m)^\s*[1-9]\d* failing\s*$', testo):
            passed = sum(int(n) for n in re.findall(r'(?m)^\s*(\d+) passing \([\d.]+m?s\)\s*$', testo))
    elif runner == 'maven':
        righe = re.findall(r'Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)', testo)
        if any(int(f) or int(e) for _, f, e, _ in righe):
            return None
        # Il totale finale segue i riepiloghi per classe: evita di contarli due volte.
        if righe:
            passed = int(righe[-1][0]) - int(righe[-1][3])
    elif runner == 'gradle':
        righe = re.findall(r'(?m)^\s*(\d+) tests? completed, (\d+) failed(?:, (\d+) skipped)?\s*$', testo)
        if any(int(f) for _, f, _ in righe):
            return None
        passed = sum(int(n) - int(s or 0) for n, _, s in righe)
    return {'runner': runner, 'passed': passed, 'failed': 0, 'errors': 0,
            'command': comando, 'output': uscita} if passed > 0 else None


def _python_write_paths(source: str) -> list[str]:
    """Literal Python write targets; an empty target denotes an unresolved path."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return []
    bindings: dict[str, ast.AST] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    bindings[target.id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
            bindings[node.target.id] = node.value

    def path_value(node: ast.AST, seen: frozenset[str] = frozenset()) -> str:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name) and node.id in bindings and node.id not in seen:
            return path_value(bindings[node.id], seen | {node.id})
        if isinstance(node, ast.Call) and node.args:
            name = getattr(node.func, 'id', '') or getattr(node.func, 'attr', '')
            if name in ('Path', 'PurePath', 'PosixPath', 'WindowsPath'):
                return path_value(node.args[0], seen)
        return ''

    paths: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        method = isinstance(node.func, ast.Attribute)
        name = node.func.attr if method else getattr(node.func, 'id', '')
        if method and name in ('write_text', 'write_bytes'):
            paths.append(path_value(node.func.value))
        elif name == 'open':
            # Path.open takes mode first; builtins.open/io.open take the path first.
            receiver = node.func.value if method else None
            bound_path = receiver is not None and (isinstance(receiver, ast.Call)
                          or isinstance(receiver, ast.Name) and receiver.id in bindings)
            offset = 0 if bound_path else 1
            modes = node.args[offset:offset + 1] + [kw.value for kw in node.keywords if kw.arg == 'mode']
            if any(isinstance(mode, ast.Constant) and isinstance(mode.value, str)
                   and any(flag in mode.value for flag in 'wax+') for mode in modes):
                target = receiver if bound_path else (node.args[0] if node.args else None)
                if target is None:
                    target = next((kw.value for kw in node.keywords if kw.arg == 'file'), None)
                paths.append(path_value(target) if target is not None else '')
    return list(dict.fromkeys(paths))


def _modifies_files(command: str) -> bool:
    """Recognize file-writing commands; unknown scripts cannot establish an edit."""
    # La stessa analisi AST vale per il codice passato su stdin a Python.
    heredoc = re.search(r"\bpython[\d.]*\s+[^\n]*?<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n(.*?)\n\1(?:\n|$)", command, re.S)
    if heredoc and _modifies_files('python -c ' + shlex.quote(heredoc[2])):
        return True
    try:
        # Here-document bodies are program data, never shell redirections.
        shell_text = command
        for doc in re.finditer(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n\2(?:\n|$)", command, re.S):
            shell_text = shell_text.replace(doc[3], '')
        quoted = shlex.shlex(shell_text, posix=False, punctuation_chars=True)
        quoted.whitespace_split = True
        tokens = list(quoted)
    except ValueError:
        # The redirection view may reject valid POSIX quoting; the POSIX/AST evidence still counts.
        tokens = []
    parts = _shell_segments(command)
    if parts is None:
        return False
    # Discarding output (`2>/dev/null`) writes no file of the work.
    if any(token in ('>', '>>') and i + 1 < len(tokens) and tokens[i + 1] not in ('&', '/dev/null')
           for i, token in enumerate(tokens)):
        return True
    for part in filter(None, parts):
        if part[:2] == ['uv', 'run']:
            part = part[2:]
        if not part:
            continue
        exe = part[0].rsplit('/', 1)[-1]
        if any(option in ('--help', '--version') for option in part[1:]):
            continue
        if exe == 'tee' and not any(not arg.startswith('-') for arg in part[1:]):
            continue
        if exe in ('tee', 'cp', 'mv', 'dd', 'install', 'truncate', 'touch', 'patch', 'apply_patch'):
            return True
        if exe in ('sed', 'perl') and any(
                option.startswith('--in-place') or re.fullmatch(r'-[A-Za-z]*i.*', option)
                for option in part[1:]):
            return True
        if re.fullmatch(r'python[\d.]*', exe) and part[1:2] == ['-c'] and len(part) > 2:
            if _python_write_paths(part[2]):
                return True
    return False


def registra_esecuzione(stato: dict[str, Any], argomenti: dict[str, Any], uscita: str) -> bool:
    """Ogni azione ignota invalida la prova; una lettura riconosciuta la conserva."""
    comando = str(argomenti.get('command') or argomenti.get('comando') or '')
    if _modifies_files(comando) or (argomenti.get('path') and comando in ('create', 'str_replace', 'insert', 'undo_edit')):
        stato['completion_has_edit'] = True
    prova = riepilogo_runner(comando, uscita)
    fallimenti = stato.setdefault('completion_failures', set())
    if runner_di(comando) and re.search(r'\b[1-9]\d* (?:failed|errors?|failing)\b|Failures: [1-9]|Errors: [1-9]|^FAILED|^--- FAIL:', uscita, re.MULTILINE):
        fallimenti.add(comando)
    if prova:
        fallimenti.discard(comando)
        prova['result_ref'] = stato.get('chiamate_strumenti', 0)
        after_last_edit = bool(stato.get('completion_has_edit'))
        stato['completion_evidence'] = [prova] if after_last_edit and not fallimenti else []
        return after_last_edit and not fallimenti
    parti = _comandi(comando)
    sola_lettura = bool(parti) and all(
        (p[0] in ('cd', 'cat', 'head', 'tail', 'ls', 'pwd', 'rg', 'grep', 'diff', 'stat', 'wc', 'find')
         or (p[0] == 'git' and p[1:2] in (['diff'], ['status'], ['show'], ['log'])))
        and not any('>' in a or '<' in a or a.startswith(('-exec', '-ok', '-delete', '-fprint', '-fls', '--pre', '--output')) for a in p)
        for p in parti
    )
    if not sola_lettura:
        stato['completion_evidence'] = []
        if not runner_di(comando):
            fallimenti.clear()
    return False


def registra_riproduzione(job: dict[str, Any], arguments: dict[str, Any], output: str) -> None:
    """Keep the failing baseline across workers, and revoke verification on later actions."""
    command = str(arguments.get('command') or arguments.get('comando') or '')
    record = job.setdefault('completion_reproduction', {'failed': {}})
    passed = registra_esecuzione(record, arguments, output)
    if command in record.get('completion_failures', ()) and not record.get('completion_has_edit'):
        record['failed'][command] = output
    if passed and command in record['failed']:
        record['verified'] = record['completion_evidence'][0]
    elif not record.get('completion_evidence'):
        record.pop('verified', None)


def lacuna_riproduzione(job: dict[str, Any]) -> str:
    """A model verdict cannot replace a failing baseline and the same passing check."""
    record = job.get('completion_reproduction', {})
    from kairos.core.proof_runs import reproduction_pair

    pair = reproduction_pair(job.get('completion_history', []))
    if pair['red_on_original'] and pair['last_source_edit']:
        # The check that failed on the original code is the reproduction (external-task: scripts, not runners).
        if (pair['passing_after_last_edit'] or pair['changed_after_red']) and not pair['failing_after_last_edit']:
            return ''
        if pair['failing_after_last_edit']:
            return ('These checks failed on the original code and still fail after the last source edit: '
                    + repr(pair['failing_after_last_edit']) + '. Obtain a passing run of the same check before completing.')
        return ('Run the exact same failing reproduction after the last file edit and obtain a passing result '
                'before completing. Checks that failed on the original code: '
                + repr(pair['not_rerun_after_last_edit']))
    if record.get('completion_has_edit') and record.get('verified'):
        return ''
    if not record.get('failed') and record.get('completion_has_edit'):
        # after the edits, «against the unmodified baseline ... before the
        # first file edit» was obeyed by a restarted Dedalo with `git stash`; the fix never came back.
        return (
            'Commands that write files already ran in this task: the files may differ from the '
            'unmodified baseline. Keep the current files as they are. Write a minimal reproduction '
            'of the reported issue for a test runner, run it on the current files and obtain a '
            'passing runner summary after the last edit. '
            'A passing unrelated test cannot establish completion.'
        )
    if not record.get('failed'):
        return (
            'Write and run a minimal reproduction first, against the unmodified baseline, '
            'using a test runner. Show it failing on the reported issue before the first file edit; '
            'then fix the code and run the exact same check after the last edit. '
            'A passing unrelated test cannot establish completion.'
        )
    return (
        'Run the exact same failing reproduction after the last file edit and obtain a passing '
        'runner summary before completing. If the check is inadequate, write and run a reproduction '
        'first against the unmodified baseline. Baseline commands: '
        + repr(list(record['failed']))
    )


def stato_riproduzione() -> dict[str, Any]:
    """Il bridge conserva la prova anche fra riprese del router e chiusura."""
    from kairos.core import client_tools

    bridge = client_tools.active()
    return bridge.completion_state if bridge is not None else guardia_uscita.stato_estensioni()


def _red_key(record: dict[str, Any]) -> str:
    """The same red run: same running line, same failing nodes, same summary (timings aside)."""
    output = _clean_output(record)
    lines = [line.strip(' =') for line in output.splitlines() if line.strip(' =')]
    summary = [line for line in lines if re.search(r'\b\d+ (?:passed|failed|errors?)\b', line)]
    tail = re.sub(r'\bin [\d.]+\s*s(?:econds)?\b.*', '', (summary or lines or [''])[-1])
    return '\n'.join([_running_line(recorded_command(record)), *sorted(_failed_nodes(output)), tail])


_BASELINE_MARK = '[kairos-baseline] the same run on the original code:'
_BASELINE_RESTORED = '[kairos-baseline] edits restored'
_BASELINE_PROBE = (
    '{cd}( {line}\n) 2>&1\n'
    'echo ' + shlex.quote(_BASELINE_MARK) + '\n'
    '_k_before="$(git rev-parse -q --verify refs/stash 2>/dev/null)"\n'
    'if git stash push -q -m kairos-baseline-probe && '
    '[ "$(git rev-parse -q --verify refs/stash 2>/dev/null)" != "$_k_before" ]; then\n'
    # Il ripristino resta nello stesso comando anche quando il runner termina con errore.
    'trap ' + shlex.quote('git restore --worktree -- . && git stash pop --index -q && echo '
                          + shlex.quote(_BASELINE_RESTORED)) + ' 0\n'
    '( {line}\n) 2>&1\n'
    'else echo "[kairos-baseline] no tracked changes to set aside"; fi\n:'
)



def _baseline_probe(job: dict[str, Any], history: list[dict[str, Any]], record: dict[str, Any]) -> bool:
    """From the third refusal of the same red run with no edit in between, the engine measures the base.

    un caso di libreria, un caso di calcolo, un caso di validazione (14/12): hundreds of refusals on a run the worker could
    not turn green, because it was red on the original code too. One client command runs it on the
    current code and, with the changes set aside, on the original code, and always restores them.
    True = no refusal: the failures were already there, or the evidence goes to the Demiurge.
    """
    key = _red_key(record)
    edits = sum(_is_edit(r) for r in history)
    seen = job.get('red_refusals')
    count = seen[2] + 1 if seen and seen[:2] == [key, edits] else 1
    job['red_refusals'] = [key, edits, count]
    if count < 3:
        return False
    from kairos.core.router_engine import _client_probe

    line = _running_line(recorded_command(record))
    run = _pytest_run(line)
    if run:
        # Every failing node must be listed: a trailing `| tail` would hide them.
        line = re.split(r'(?<!\|)\|(?!\|)', line, maxsplit=1)[0].rstrip() + ' -rfE --tb=no'
    # A run that writes files cannot be repeated on the original code: the evidence alone goes on.
    output = '' if _modifies_files(line) else _client_probe(_BASELINE_PROBE.format(
        cd=f'cd {shlex.quote(run[0])} 2>/dev/null\n' if run and run[0] else '', line=line))
    current, _, base = (output or '').partition(_BASELINE_MARK)
    current_nodes, base_nodes = _failed_units(current), _failed_units(base)
    counts, base_counts = _case_counts(current), _case_counts(base)
    request = (guardia_uscita._correnti.get().materiale_utente if guardia_uscita._correnti.get() else '')
    written = _patch_writes(history)
    measured = _BASELINE_RESTORED in base
    # Solo nodi elencati per intero dimostrano che non ci sono regressioni nuove.
    already_red = (measured and counts is not None and base_counts is not None
                   and len(current_nodes) == counts[0] and len(base_nodes) == base_counts[0]
                   and not _new_units(current_nodes, base_nodes))
    job.setdefault('baseline_cleared_runs', []).append([key, edits])
    if measured:
        # The original code does not change: what is red there stays pre-existing for every later check.
        job['baseline_red_units'] = sorted(set(job.get('baseline_red_units', ())) | base_nodes)
    if already_red and not any(_work_node(n, written, request) for n in current_nodes):
        return True
    new = sorted(_new_units(current_nodes, base_nodes))
    evidence = (f'The worker sent the submit command {count} times on the same red run with no file edit in '
                f'between. The engine attempted to measure it on the current code and, with the changes set aside, on the '
                f'original code: {line[:_REVIEW_COMMAND_CHARS]!r}.'
                + (f' Red only with the changes: {", ".join(new[:20])}.' if new else '')
                + f'\nCurrent code:\n{current.strip()[-_REVIEW_OUTPUT_CHARS:]}'
                + f'\nOriginal code:\n{base.strip()[-_REVIEW_OUTPUT_CHARS:] or "(not measured)"}'
                + '\nDecide on this evidence whether the change is complete; the engine does not refuse this run again.')
    job['red_run_evidence'] = job['red_run_handover'] = evidence
    return True


_IN_GIT_MARK = '[kairos] git work tree'
_SOURCE_DIFF_PROBE = ('git rev-parse --is-inside-work-tree >/dev/null 2>&1 && echo '
                      + shlex.quote(_IN_GIT_MARK) + '; ' + DELIVERY_DIFF_PROBE)


def _no_source_changed(record: dict[str, Any], history: list[dict[str, Any]]) -> bool:
    """The delivered diff is measured and touches no repository file except the red run's own script."""
    from kairos.core import client_tools
    from kairos.extensions.daimones.core.ciclope.ciclope_guard import _repository_path, _write_paths, writes_files

    for entry in history:
        arguments = _recorded_arguments(entry)
        if writes_files(str(entry.get('strumento', '')), arguments):
            paths = _write_paths(arguments, recorded_command(entry))
            # Recorded repository writes already establish the ordinary refusal.
            if not paths or any(_repository_path(path, probe_root=False) for path in paths):
                return False

    bridge = client_tools.active()
    if bridge is not None and bridge.completion_state.get('no_repository'):
        return False
    diff = client_tools.cached_diff_probe(_SOURCE_DIFF_PROBE)
    # Outside a Git work tree the diff is empty without proving anything.
    if diff is None or _IN_GIT_MARK not in diff:
        return False
    words = set(re.split(r'[\s;&|()<>"\']+', _running_line(recorded_command(record))))
    paths = {line.split(':', 1)[0] for line in delivery_lines(diff)}
    paths |= set(re.findall(r'(?m)^diff --git a/(\S+)', diff))
    return all(any(w == p or w.endswith('/' + p) for w in words) for p in paths)


def richiamo_riproduzione(job: dict[str, Any], once: bool = True) -> str:
    """Report a measured reproduction gap once per distinct set of evidence.

    ``once=False`` states a measured gap (red on the original code, not green after the last edit)
    while it holds, without spending the once; the warning without any baseline stays once.
    """
    from kairos.core.proof_runs import reproduction_pair, reproduction_gap_once

    pair = reproduction_pair(job.get('completion_history', []))
    if pair['red_on_original'] and pair['last_source_edit']:
        gap = lacuna_riproduzione(job)
        return reproduction_gap_once(job, pair, gap) if once else gap
    if not once:
        return ''
    history = job.get('completion_history', [])[job.get('red_evidence_floor', 0):]
    failure, record = _last_red_run(history)
    if failure and _baseline_probe(job, history, record):
        return ''
    if failure and _no_source_changed(record, history):
        # «Repair the failure» sent the worker back to rewriting its script.
        return (f'NOT DONE: {failure}. The red run is {_red_run_command(record)}. No file of the '
                'repository has changed yet, so this run is red because the fix is not applied yet. '
                'Keep this run as it is, change the source code of the repository so that it turns green, '
                'then rerun it before delivery.' + _red_output_tail(record))
    if failure:
        return (f'NOT DONE: {failure}. Repair the failure and rerun verification before delivery.'
                + _red_run_fact(history, record))
    gap = lacuna_riproduzione(job)
    if not gap or job.get('completion_reproduction_warned'):
        return ''
    job['completion_reproduction_warned'] = True
    return gap


_REPRO_LINES = 30
_REPRO_OUTPUT_CHARS = 4000
_REPRO_COMMAND_CHARS = 2000
_REFUSAL_TAIL_LINES = 10
_REFUSAL_TAIL_CHARS = 1500


def _output_tail(record: dict[str, Any], lines: int, chars: int) -> str:
    return '\n'.join(_clean_output(record).rstrip().splitlines()[-lines:])[-chars:]


def _red_output_tail(record: dict[str, Any]) -> str:
    """The red run's last output lines: a worker restarted on this refusal no longer has the run."""
    tail = _output_tail(record, _REFUSAL_TAIL_LINES, _REFUSAL_TAIL_CHARS)
    return f'\nIts last output lines:\n{tail}' if tail.strip() else ''


def _red_run_command(record: dict[str, Any]) -> str:
    return repr(_running_line(recorded_command(record))[:_REVIEW_COMMAND_CHARS])


def red_run_handover(job: dict[str, Any]) -> str:
    """The latest red run of the turn, command and last output lines, for a Dedalo restarted on NOT DONE.

    after the Demiurge's NOT DONE the restarted Dedalo received only the
    DEDALO_TASK, without the /tmp reproduction it had already run; the same block as the refusal.
    """
    history = job.get('completion_history', [])[job.get('red_evidence_floor', 0):]
    failure, record = _last_red_run(history)
    if not failure:
        return ''
    return (f'[engine] the last red run in this task before this restart: {_red_run_command(record)}.'
            + _red_output_tail(record))


_ERROR_NAME = re.compile(r'\b[A-Za-z_][\w.]*(?:Error|Exception)\b')
_QUOTED_MESSAGE = re.compile(r'"([^"\n]{20,300})"|`([^`\n]{20,300})`')


# `Name: message` anywhere in the line, or the (qualified) name alone on its line; an import or a
# `raise Name(...)` in printed source is neither.
_RAISED_LINE = re.compile(r'\b([A-Za-z_]\w*(?:Error|Exception)):\s*(.*)$|^\s*(?:E\s+)?[\w.]*?\b([A-Za-z_]\w*(?:Error|Exception))\s*$')


def _request_error_signatures(request: str) -> tuple[set[str], set[str]]:
    """Error names (``...Error``/``...Exception``, last component) and quoted messages the request reports."""
    names = {n.rsplit('.', 1)[-1] for n in _ERROR_NAME.findall(request)} - {'Error', 'Exception'}
    messages = {next(g for g in m if g).strip() for m in _QUOTED_MESSAGE.findall(request)}
    return names, {m for m in messages if ' ' in m}


def _shows_error(output: str, names: set[str], messages: set[str]) -> bool:
    """A raised-error line (``Name: message``) with the request's error name or message.

    A script that prints «This should raise '…'» and then raises an unrelated
    KeyError has not reproduced the requested error.
    """
    for line in output.splitlines():
        raised = _RAISED_LINE.search(line)
        if raised and ((raised[1] or raised[3]) in names or any(m in (raised[2] or '') for m in messages)):
            return True
    return False


def reproduction_handover(history: list[dict[str, Any]], request: str) -> str:
    """The last executed run whose output shows the request's error: its command and output tail.

    a restarted Dedalo rewrote /tmp/reproduce.py from scratch, because the
    reproduction lived outside the delivered edits and so outside the handoff. Data only: the worker
    decides what to do with it.
    Windows limit: commands are read with POSIX shell rules (`_executed`); a PowerShell read such as
    `Get-Content` counts as a run, so a printed source that names the error can be taken for it.
    """
    names, messages = _request_error_signatures(request)
    if not names and not messages:
        return ''
    for record in reversed(history):
        command = recorded_command(record)
        if not command or not _executed(command) or not _shows_error(_clean_output(record), names, messages):
            continue
        line = _running_line(command)
        if len(line) > _REPRO_COMMAND_CHARS:
            line = line[:_REPRO_COMMAND_CHARS] + f' ... ({len(line) - _REPRO_COMMAND_CHARS} more characters)'
        tail = _output_tail(record, _REPRO_LINES, _REPRO_OUTPUT_CHARS)
        return ('[engine] the last run in this task whose output shows the error reported in the request: '
                f'command and last lines of its output.\n<reproduction>\n$ {line}\n{tail}\n</reproduction>')
    return ''


def prepara_strumenti(strumenti: list[Any]) -> list[Any]:
    """Arresta Agno dopo il risultato riuscito, senza sollevare dentro il tool."""
    from agno.tools.function import Function

    preparati = []
    for strumento in strumenti:
        stato = getattr(strumento, '_kairos_speso', None)
        if stato is None:
            preparati.append(strumento)
            continue
        # Agno derives the schema when the agent parses its tools, exactly as for a plain
        # callable. A pre-built schema (from_callable) counts as user-set there and gains
        # "additionalProperties": false: the tool head on the wire then differed from every
        # call that passes plain callables (the Ciclope behind Dedalo), and since the chat
        # template renders tools first, the local server could not reuse any of the prefix.
        funzione = Function(name=strumento.__name__, entrypoint=strumento)

        def dopo(fc: Any, stato: dict = stato) -> None:
            fc.function.stop_after_tool_call = bool(stato.pop('completion_stop', False))
            if fc.function.stop_after_tool_call:
                guardia_uscita.stato_estensioni()['fermata_completamento'] = True

        funzione.post_hook = dopo
        preparati.append(funzione)
    return preparati
