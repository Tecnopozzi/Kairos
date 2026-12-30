"""Deterministic, syntactic observations about recorded proof runs; no verdicts."""
from __future__ import annotations

import ast
import hashlib
import json
import posixpath
import re
import shlex
import textwrap
from contextvars import ContextVar
from functools import wraps
from typing import Any, Callable, Sequence, TypeVar

from kairos.core.verifica_completamento import (
    _is_edit, _recorded_arguments, _shell_segments, _unwrap, recorded_command, runner_di,
)


def _not_executed(record: dict[str, Any]) -> bool:
    """The observer also records engine refusals; they are not client executions."""
    return str(record.get('esito', '')).startswith('NOT EXECUTED:')


def _python(argv: list[str]) -> bool:
    return bool(argv and re.fullmatch(r'python[\d.]*(?:\.exe)?', re.split(r'[/\\]', argv[0])[-1]))


def _heredoc(command: str) -> tuple[str, str] | None:
    """Only a literal here-document: expanded shell data is not a source snapshot.

    Returns the opening line without the `<<` operator and its delimiter (so `cat << EOF > f`
    and `cat > f << EOF` give the same header), and the body. `<<-` strips leading tabs.
    """
    match = re.search(r"(?m)^([^\n]*?)(?<!<)<<(-?)(?!<)\s*(['\"]?)(\w+)\3([^\n]*)\n", command)
    if not match:
        return None
    tabs = '\t*' if match[2] else ''
    end = re.search(r'(?m)^' + tabs + re.escape(match[4]) + r'\s*$', command[match.end():])
    if not end:
        return None
    if '<<' in command[match.end() + end.end():] or '<<' in match[5]:
        return None  # Multiple source bodies cannot be attributed by this limited parser.
    source = command[match.end():match.end() + end.start()]
    if match[2]:
        source = re.sub(r'(?m)^\t+', '', source)
    if not match[3] and any(c in source for c in ('$', '`', '\\')):
        return None
    return (match[1] + match[5]).strip(), source


def _heredoc_file(header: str, cwd: str) -> str | None:
    """File a here-document header writes whole with `cat > f` (not `>>`), joined to cwd."""
    for segment in _shell_segments(header) or []:
        argv = _unwrap(segment)
        if argv[:1] == ['cd'] and len(argv) == 2:
            cwd = posixpath.normpath(posixpath.join(cwd, argv[1]))
        target = [a for a in argv[1:] if a not in ('>', '-')]
        if argv[:1] == ['cat'] and len(target) == 1 and (
                '>' in argv or target[0].startswith('>')) and not target[0].startswith('>>'):
            return posixpath.normpath(posixpath.join(cwd, target[0].lstrip('>').replace('\\', '/')))
    return None


def _source_findings(source: str) -> tuple[str, list[dict[str, Any]]]:
    """Absence of status reads in recorded Python text, not a claim about executed paths.

    Escaped results (passed to helpers, returned, aliased) are left to the judge.
    Only subprocess.run/call with statically resolved imports are inspected.
    """
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return 'unparseable', []
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            aliases.update({a.asname or a.name: a.name for a in node.names if a.name == 'subprocess'})
        elif isinstance(node, ast.ImportFrom) and node.module == 'subprocess':
            aliases.update({a.asname or a.name: 'subprocess.' + a.name for a in node.names})
    # A rebound import cannot establish which callable was used.
    rebound = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    rebound |= {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}
    rebound |= {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    aliases = {k: v for k, v in aliases.items() if k not in rebound}

    def qualified(node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return aliases.get(node.id, '')
        if isinstance(node, ast.Attribute):
            return qualified(node.value) + '.' + node.attr
        return ''

    findings = []
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        name = qualified(call.func)
        if name not in ('subprocess.run', 'subprocess.call'):
            continue
        checked = any(k.arg == 'check' and isinstance(k.value, ast.Constant)
                      and k.value.value is True for k in call.keywords)
        parent = parents.get(call)
        result = ''
        if isinstance(parent, ast.Assign) and len(parent.targets) == 1 and isinstance(parent.targets[0], ast.Name):
            result = parent.targets[0].id
        elif isinstance(parent, ast.AnnAssign) and isinstance(parent.target, ast.Name):
            result = parent.target.id
        elif not isinstance(parent, ast.Expr):
            continue  # The result is consumed directly, including return/assert/helper calls.
        consumed = False
        if result:
            for use in ast.walk(tree):
                if not (isinstance(use, ast.Name) and use.id == result and isinstance(use.ctx, ast.Load)):
                    continue
                access = parents.get(use)
                if (name == 'subprocess.call' or not isinstance(access, ast.Attribute)
                        or access.attr in ('returncode', 'stderr', 'check_returncode')):
                    consumed = True
                elif access.attr == 'stdout':
                    # An assertion on captured output is a genuine result check. Merely
                    # printing stdout still leaves the child's failure status unread.
                    ancestor = parents.get(access)
                    while ancestor is not None and not isinstance(ancestor, ast.stmt):
                        ancestor = parents.get(ancestor)
                    if isinstance(ancestor, (ast.Assert, ast.If, ast.Return, ast.Assign, ast.AnnAssign)):
                        consumed = True
        if not checked and not consumed:
            findings.append({'kind': 'child_status_unread', 'line': call.lineno,
                             'call': name, 'result': result or None})
        ancestor = parents.get(call)
        while ancestor is not None:
            if isinstance(ancestor, ast.Try) and any(call in ast.walk(stmt) for stmt in ancestor.body):
                for handler in ancestor.handlers:
                    if all(isinstance(stmt, ast.Pass) for stmt in handler.body):
                        findings.append({'kind': 'subprocess_exception_suppressed',
                                         'line': handler.lineno, 'call': name})
            ancestor = parents.get(ancestor)
    return 'recorded', findings


def proof_run_facts(history: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Command, measured exit_code and source findings for each recognized run (see _proof_runs)."""
    return [{k: v for k, v in fact.items() if k != 'source'} for fact in _proof_runs(history)]


def _proof_runs(history: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return command, measured exit_code and source findings for each recognized run.

    Input is execution_record history (strumento, argomenti, esito, optional exit_code).
    Sources come only from literal Python -c/stdin or successful recorded cat/create
    writes before a Python file invocation. No host files are read. Unknown edits
    invalidate snapshots. An empty findings list does not certify scenario coverage;
    source_status explicitly records unavailable/unparseable sources. Line numbers
    refer to the recorded script, and step is the one-based history record number.
    Shell extraction follows POSIX quoting; PowerShell/cmd syntax is not supported.
    """
    sources: dict[str, str] = {}
    facts = []
    for step, record in enumerate(history, 1):
        if _not_executed(record):
            continue
        command = recorded_command(record)
        arguments = _recorded_arguments(record)
        if _is_edit(record):
            sources.clear()
        doc = _heredoc(command)
        if command == 'create' and record.get('exit_code') == 0:
            if isinstance(arguments.get('file_text'), str) and arguments.get('path'):
                sources[posixpath.normpath(arguments['path'])] = arguments['file_text']
        cwd = base_cwd = str(arguments.get('cwd') or arguments.get('workdir') or '')
        for segment in _shell_segments(command) or []:
            argv = _unwrap(segment)
            if argv[:1] == ['cd'] and len(argv) == 2:
                cwd = posixpath.normpath(posixpath.join(cwd, argv[1]))
                continue
            # A failed or unmeasured write is not evidence of the file's contents.
            if doc and argv[:1] == ['cat'] and record.get('exit_code') == 0:
                # The header carries its own `cd`: resolve it from the record's directory.
                if (written := _heredoc_file(doc[0], base_cwd)) is not None:
                    sources[written] = doc[1]
            source = None
            if _python(argv):
                if argv[1:2] == ['-c'] and len(argv) > 2:
                    source = argv[2]
                elif doc and any(arg.startswith('<<') for arg in argv):
                    source = doc[1]
                elif len(argv) > 1 and not argv[1].startswith('-'):
                    source = sources.get(posixpath.normpath(posixpath.join(cwd, argv[1])))
            elif not argv or (argv[0].rsplit('/', 1)[-1] not in ('pytest', 'bash', 'sh', 'node')
                              and not runner_di(shlex.join(argv))):
                continue
            status, findings = _source_findings(source) if source is not None else ('unavailable', [])
            facts.append({'step': step, 'command': command,
                          'exit_code': record.get('exit_code') if type(record.get('exit_code')) is int else None,
                          'source_status': status, 'findings': findings, 'source': source})
    return facts


def proof_run_review(history: Sequence[dict[str, Any]]) -> str:
    """Render observations as C material next to either judge's closing request."""
    facts = proof_run_facts(history)
    if not facts:
        return ''
    # Keep late runs and earlier findings visible without copying whole proof scripts
    # into the judge's finite context window a second time.
    selected = sorted({f['step'] for f in facts[-8:]}
                      | {f['step'] for f in facts if f['findings']})
    shown = [dict(f) for f in facts if f['step'] in selected[-12:]][-12:]
    for fact in shown:
        if len(fact['command']) > 2000:
            fact['command_omitted_characters'] = len(fact['command']) - 2000
            fact['command'] = fact['command'][:2000]
    payload = {'runs': shown, 'omitted_runs': len(facts) - len(shown)}
    return ('\nFACTS — recorded proof runs (static source observations; scenario coverage not measured):\n'
            + json.dumps(payload, ensure_ascii=False))


# --- Requirement proof: does a run on the final source revision measure what the request asks? ---
# instabili1612 (43 reds, 14 tasks): in 35 of 39 classified reds the worker's last verification was a
# substitute (crash gone, exit status, a toy script, its own expectation written after the fix, or
# neighbouring tests never rerun) and the closing judge accepted it. These are measured facts for
# that judge; none of them refuses a delivery by itself.

_SHOWN_PROOFS = 8
_SHOWN_ITEMS = 20
_LITERAL_CHARS = 80
_SCRIPT_SUFFIX = re.compile(r'\.(?:py|sh|js|mjs|ts|rb|go|rs|java)$')
_INTERPRETERS = ('node', 'bash', 'sh', 'ruby', 'deno', 'bun', 'tsx', 'ts-node')
_RAISED_NAME = re.compile(r'\b[A-Z]\w*(?:Error|Exception|Interrupt|Exit|Warning)\b')


def request_literals(request: str) -> list[str]:
    """Literal items of the request: inline code, string literals of fenced code, raised names."""
    fences = re.findall(r'(?ms)^\s*(```|~~~)[^\n]*\n(.*?)^\s*\1', request)
    prose = re.sub(r'(?ms)^\s*(```|~~~).*?^\s*\1[^\n]*$', '', request)
    found = [span.strip() for span in re.findall(r'`([^`\n]+)`', prose)]
    for _, body in fences:
        found += [a or b for a, b in re.findall(r'"([^"\n]{1,80})"|\'([^\'\n]{1,80})\'', body)]
    found += _RAISED_NAME.findall(request)
    seen: dict[str, None] = {}
    for item in found:
        if item.strip() and len(item) <= _LITERAL_CHARS:
            seen.setdefault(item.strip(), None)
    return list(seen)


def _written(record: dict[str, Any]) -> list[str]:
    from kairos.extensions.daimones.core.ciclope.ciclope_guard import _write_paths

    # A Windows client writes `tests\\x.py`: compared lexically with the same separator as runs.
    return [posixpath.normpath(p.replace('\\', '/'))
            for p in _write_paths(_recorded_arguments(record), recorded_command(record))]


def _run_targets(command: str) -> set[str]:
    """Paths a command runs or tests: runner paths and the script arguments of interpreters."""
    from kairos.core.verifica_completamento import _pytest_run

    if (run := _pytest_run(command)) is not None:
        return {posixpath.normpath(p.split('::', 1)[0].replace('\\', '/')) for p in run[1]}
    targets = set()
    for segment in _shell_segments(command) or []:
        argv = _unwrap(segment)
        if not argv or not (_python(argv) or argv[0].rsplit('/', 1)[-1] in _INTERPRETERS):
            continue
        if _python(argv) and argv[1:2] in (['-m'], ['-c']):
            continue
        targets |= {posixpath.normpath(a.replace('\\', '/')) for a in argv[1:2] if not a.startswith('-')}
    return targets


# The user's temporary directory on Windows, as C:/ or as Git Bash's /c/, or by its variable.
_WINDOWS_TEMP = re.compile(r'(?i)^(?:(?:[a-z]:|/[a-z])/(?:.*/)?AppData/Local/Temp|%TE?MP%|\$env:TE?MP)(?:/|$)')


def _proof_path(path: str, run_targets: set[str]) -> bool:
    """A test file, a scratch file, or a script the worker runs: not the delivered source."""
    from kairos.core.verifica_completamento import _TEST_PATH

    # A Windows client writes tests\test_x.py: the same path, so the same rule.
    path = path.replace('\\', '/')
    return bool(_TEST_PATH.search(path) or path == '/tmp' or path.startswith('/tmp/')
                or _WINDOWS_TEMP.search(path)
                or (_SCRIPT_SUFFIX.search(path) and any(
                    t == path or t.endswith('/' + path) or path.endswith('/' + t) for t in run_targets)))


def _all_targets(history: Sequence[dict[str, Any]]) -> set[str]:
    return set().union(*(_run_targets(recorded_command(r)) for r in history if not _not_executed(r))) if history else set()


def _source_edit(paths: list[str], targets: set[str]) -> bool:
    """An edit of the delivered source: unknown destination, or any path that is not a proof/test file."""
    return not paths or not all(_proof_path(p, targets) for p in paths)


def _identified_source_edit(paths: list[str] | None, targets: set[str]) -> bool:
    """An unknown write invalidates proof provenance but cannot establish a first source edit."""
    return any(p and not _proof_path(p, targets) for p in paths or [])


def _script_texts(command: str, arguments: dict[str, Any], texts: dict[str, str]) -> None:
    """Record the text of files written whole by this command (create, `cat > f << EOF`).

    The command text is what the client runs: no exit status is needed to know what a script
    written and run in the same command contains. A recorded script may itself rewrite source.
    """
    if command == 'create' and isinstance(arguments.get('file_text'), str) and arguments.get('path'):
        texts[posixpath.normpath(str(arguments['path']).replace('\\', '/'))] = arguments['file_text']
    doc = _heredoc(command)
    if not doc:
        return
    written = _heredoc_file(doc[0], str(arguments.get('cwd') or arguments.get('workdir') or ''))
    if written is not None:
        texts[written] = doc[1]


def _script_writes(command: str, arguments: dict[str, Any], texts: dict[str, str]) -> list[str]:
    """Files written by the Python scripts this command runs, when their text is recorded."""
    from kairos.core.verifica_completamento import _python_write_paths

    cwd = str(arguments.get('cwd') or arguments.get('workdir') or '')
    doc = _heredoc(command)
    paths: list[str] = []
    for segment in _shell_segments(command) or []:
        argv = _unwrap(segment)
        if argv[:1] == ['cd'] and len(argv) == 2:
            cwd = posixpath.normpath(posixpath.join(cwd, argv[1]))
            continue
        if not _python(argv):
            continue
        if argv[1:2] == ['-c'] and len(argv) > 2:
            text = argv[2]
        elif doc and any(arg.startswith('<<') for arg in argv[1:]):
            text = doc[1]
        elif len(argv) > 1 and not argv[1].startswith('-'):
            text = texts.get(posixpath.normpath(posixpath.join(cwd, argv[1].replace('\\', '/'))))
        else:
            text = None
        if text is not None:
            paths += [posixpath.normpath(p.replace('\\', '/')) if p else ''
                      for p in _python_write_paths(text)]
    return paths


def _running_line(command: str) -> str:
    from kairos.core.verifica_completamento import _running_line as running_line

    return running_line(command)


def edit_paths(history: Sequence[dict[str, Any]]) -> list[list[str] | None]:
    """Per record: the paths it writes (``[]`` = unknown destination), or None when it writes nothing.

    Besides the recognized write commands, a Python script whose text was written by the worker
    (earlier, or in the same command) and that opens a file for writing is an edit of that file.
    """
    from kairos.extensions.daimones.core.ciclope.ciclope_guard import writes_files

    texts: dict[str, str] = {}
    out: list[list[str] | None] = []
    editor_path = ''
    for record in history:
        if _not_executed(record):
            out.append(None)
            continue
        command, arguments = recorded_command(record), _recorded_arguments(record)
        if re.match(r'^\s*open\s+', command):
            try:
                words = shlex.split(command)
            except ValueError:
                words = []
            if len(words) >= 2:
                editor_path = posixpath.normpath(words[1].replace('\\', '/'))
        _script_texts(command, arguments, texts)
        # Split shell commands outside quotes only; a Python comparison is not a redirection.
        key = next((k for k in ('command', 'comando', 'cmd') if arguments.get(k)), 'command')
        lines = [command] + [shlex.join(argv) for argv in _shell_segments(command) or []]
        paths = None
        for index, line in enumerate(lines):
            if index and paths:
                break  # The whole command already shows its writes (a quoted multi-line `python -c`).
            single = {**record, 'argomenti': {**arguments, key: line}} if index else record
            # The client's own edit commands (`edit --file`, `replace --file`) and `git -C dir apply` too.
            if (_is_edit(single) or writes_files(str(record.get('strumento', '')), _recorded_arguments(single))
                    or re.search(r'\bgit\s+(?:-C\s+\S+\s+)?apply\b(?![^\n]*--check)', line)):
                written = _written(single)
                if not written and editor_path and re.match(r'^\s*(?:edit|replace)(?:\s|$)', line):
                    written = [editor_path]
                paths = (paths or []) + written
        scripted = _script_writes(command, arguments, texts)
        if any(scripted):
            paths = list(dict.fromkeys((paths or []) + [p for p in scripted if p]))
        # The editor reports its current file even when the command omits --file.
        current = re.search(r'\(Current directory: [^\n]*?, current file: ([^\n]+)\) bash-\$',
                            str(record.get('esito', '')))
        if current and current[1] != 'none':
            editor_path = posixpath.normpath(current[1].replace('\\', '/'))
            if not paths and re.match(r'^\s*(?:edit|replace)(?:\s|$)', command):
                paths = [editor_path]
        out.append(paths)
    return out


# Edits read during one outermost call, keyed by the history object (held here, so its id stays its
# own). Nothing survives the call: between two calls the client appends to the same list.
_EDITS: ContextVar[dict[int, tuple[Any, list[list[str] | None]]] | None] = ContextVar('proof_edits', default=None)
_Function = TypeVar('_Function', bound=Callable[..., Any])


def _one_edit_reading(function: _Function) -> _Function:
    """Every reader reached from this call shares one `edit_paths` result per history."""
    @wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if _EDITS.get() is not None:
            return function(*args, **kwargs)
        token = _EDITS.set({})
        try:
            return function(*args, **kwargs)
        finally:
            _EDITS.reset(token)
    return wrapper  # type: ignore[return-value]


def recorded_edits(history: Sequence[dict[str, Any]]) -> list[list[str] | None]:
    """`edit_paths`, read once per history inside a `_one_edit_reading` call. Do not modify the result."""
    known = _EDITS.get()
    if known is None:
        return edit_paths(history)
    if id(history) not in known or len(known[id(history)][1]) != len(history):
        known[id(history)] = (history, edit_paths(history))
    return known[id(history)][1]


def _uncleared_edits(history: Sequence[dict[str, Any]]) -> list[int]:
    """Steps that wrote source or an unknown destination, less those Git showed harmless."""
    targets = _all_targets(history)
    return [step for step, (record, paths) in enumerate(zip(history, recorded_edits(history)), 1)
            if paths is not None and _source_edit(paths, targets) and not record.get('tracked_source_unchanged')]


def _source_edit_steps(history: Sequence[dict[str, Any]]) -> list[int]:
    """The source edits, the one definition: the first ends the original code, proofs run after the last.

    Work made only of writes outside tracked source has no other edits than those.
    """
    targets = _all_targets(history)
    return _uncleared_edits(history) or [step for step, paths in enumerate(recorded_edits(history), 1)
                                         if paths is not None and _source_edit(paths, targets)]


_HEREDOC_BODY = re.compile(r"(?ms)(?<!<)<<-?(?!<)\s*(['\"]?)(\w+)\1([^\n]*)\n.*?^\s*\2[ \t]*$")


def _writes_proofs_only(record: dict[str, Any], paths: list[str], targets: set[str]) -> bool:
    """Every write of the command goes to a proof or test file, those after a here-document included.

    `edit_paths` stops at the first write it finds, so each segment is asked on its own; a command
    that cannot be split is not known to be harmless.
    """
    if _source_edit(paths, targets):
        return False
    arguments = _recorded_arguments(record)
    key = next((k for k in ('command', 'comando', 'cmd') if arguments.get(k)), 'command')
    segments = _shell_segments(_HEREDOC_BODY.sub(r'\3', recorded_command(record)))
    if segments is None:
        return False
    for argv in segments:
        # A quoted `>` would be an argument, not a redirection.
        line = ' '.join(a if a in ('>', '>>') else shlex.quote(a) for a in argv)
        written = edit_paths([{**record, 'esito': '', 'argomenti': {**arguments, key: line}}])[0]
        if written is not None and _source_edit(written, targets):
            return False
    return True


@_one_edit_reading
def on_original_code(history: Sequence[dict[str, Any]]) -> list[bool]:
    """Per record: the run sees the original source — before the first SOURCE edit, or with the patch stashed.

    Writing a reproduction or a test file does not change the code under test: workers usually write
    one before editing, and treating it as an edit hid every regression measured around it.
    The same holds while the patch is stashed: only a source edit or an unknown write ends the base.
    """
    edits, targets = recorded_edits(history), _all_targets(history)
    first = next(iter(_source_edit_steps(history)), 0)
    flags, base, stashed = [], True, False
    for step, (record, paths) in enumerate(zip(history, edits), 1):
        if re.search(r'\bgit\s+stash\b(?!\s+(?:pop|apply|list|show|drop|clear|branch))', recorded_command(record)):
            base = stashed = True
        elif paths is not None and not (base and stashed and _writes_proofs_only(record, paths, targets)):
            base = False
        flags.append(base or bool(first and step < first))
        # Il controllo nel comando composto vede la base; i comandi successivi
        # vedono di nuovo la patch ripristinata dal pop/apply finale.
        if re.search(r'\bgit\s+stash\s+(?:pop|apply)\b', recorded_command(record)):
            base = stashed = False
    return flags


def _comparisons(source: str) -> tuple[str, int, list[str]]:
    """Assertions in a proof source that compare values, and their literal expected sides."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return 'unparseable', 0, []

    def literal(node: ast.AST) -> bool:
        if isinstance(node, ast.Constant):
            return True
        if isinstance(node, ast.UnaryOp):
            return literal(node.operand)
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return all(literal(e) for e in node.elts)
        if isinstance(node, ast.Dict):
            return all(k is not None and literal(k) and literal(v) for k, v in zip(node.keys, node.values))
        return False

    count, literals = 0, []
    for node in ast.walk(tree):
        sides: list[ast.AST] = []
        if isinstance(node, ast.Assert):
            if isinstance(node.test, ast.Compare):
                sides = [node.test.left, *node.test.comparators]
            elif isinstance(node.test, ast.Call) and getattr(node.test.func, 'id', '') == 'isinstance':
                sides = list(node.test.args[1:])
            elif (isinstance(node.test, ast.Call) and isinstance(node.test.func, ast.Attribute)
                  and node.test.func.attr == 'equals' and node.test.args):
                sides = [node.test.func.value, *node.test.args]
            else:
                continue
        elif (isinstance(node, ast.If) and isinstance(node.test, ast.Compare)
              and any(isinstance(stmt, ast.Raise) and stmt.exc is not None for stmt in node.body)):
            sides = [node.test.left, *node.test.comparators]  # `if actual != expected: raise ...`
        elif isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, 'id', '')
            if name == 'raises' or name.startswith('assertRaises'):
                # The expected exception is an expectation even though it is a name.
                count += 1
                literals += [ast.unparse(a)[:_LITERAL_CHARS] for a in node.args[:1]]
                continue
            elif re.fullmatch(r'assert(?:_?(?:equal|Equal|almost_equal|AlmostEqual|frame_equal|series_equal'
                              r'|array_equal|allclose|In|NotIn|Is|IsNot|ListEqual|DictEqual|Count'
                              r'|CountEqual|Greater|Less|Regex)\w*|_\w+_equal)', name):
                sides = list(node.args[:2])
            else:
                continue
        else:
            continue
        count += 1
        literals += [ast.unparse(s)[:_LITERAL_CHARS] for s in sides if literal(s)]
    return 'recorded', count, list(dict.fromkeys(literals))


def _passed(record: dict[str, Any]) -> bool | None:
    from kairos.core.verifica_completamento import _case_counts, _clean_output, _pytest_run, _red

    # Pytest exit 5 records an empty selection, which proves neither a failure nor a pass.
    if record.get('exit_code') == 5 and _pytest_run(recorded_command(record)) is not None:
        return None
    # A successful pipeline reports only its last process; inspect the checked program's output.
    command = re.sub(r"'[^']*'|\"(?:\\.|[^\"\\])*\"|\\.", '', recorded_command(record))
    piped = bool(re.search(r'(?<!\|)\|(?!\|)', command))
    if type(record.get('exit_code')) is int and (record['exit_code'] != 0 or not piped):
        return record['exit_code'] == 0
    output = _clean_output(record)
    if re.search(r'(?i)\bno tests ran\b|\bcollected 0 items\b', output):
        return None
    counts = _case_counts(output)
    if counts:
        return counts[0] == 0
    statuses = re.findall(r'(?im)^\s*(?:pass(?:ed)?|success|ok)\s*[:=]\s*(true|false)\b', output)
    if statuses:
        return all(value.lower() == 'true' for value in statuses)
    return False if _red(output, None) else None


# --- Red before, green after: a check that compares a value, failing on the original code ---
# external-task (51 runs, greens and reds alike): no run failed on a value comparison before the first
# source edit; the closing judge could not tell a fix from a guess.

_CHECK_OWN_FAULTS = ('NameError', 'SyntaxError', 'IndentationError', 'TabError',
                     'ImportError', 'ModuleNotFoundError')
_EXCEPTION_LINE = re.compile(r'^(?:E\s+)?([A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Warning))(?::|$)')


def _check_texts(command: str, texts: dict[str, str]) -> list[str]:
    """Texts of the checks a command runs: inline, on stdin, or written whole by the worker."""
    found: list[str] = []
    doc = _heredoc(command)
    for segment in _shell_segments(command) or []:
        argv = _unwrap(segment)
        if not _python(argv):
            continue
        if argv[1:2] == ['-c'] and len(argv) > 2:
            found.append(argv[2])
        elif doc and any(a.startswith('<<') for a in argv[1:]):
            found.append(doc[1])
    for path in _run_targets(_running_line(command)):
        found += [text for written, text in texts.items()
                  if path == written or written.endswith('/' + path) or path.endswith('/' + written)]
    return found


def _red_reason(output: str, own: set[str]) -> str:
    """How the output shows the check failing on behaviour; '' for a pass or the check's own fault.

    Name, syntax and import errors in recorded check files or inline frames are check faults.
    """
    summary = re.findall(r'(?m)^.*\b\d+ (?:passed|failed)\b.*$', output)
    failed = re.search(r'\b([1-9]\d*) failed\b', summary[-1]) if summary else None
    if failed:
        causes = re.findall(r'(?m)^FAILED \S+ - ([A-Za-z_]\w*)', output)
        if causes and all(c in _CHECK_OWN_FAULTS for c in causes):
            return ''
        return f'{failed[1]} failed'
    if 'DID NOT RAISE' in output:
        return 'DID NOT RAISE'
    if 'Traceback (most recent call last)' not in output:
        return ''
    lines = output.splitlines()
    for index in range(len(lines) - 1, -1, -1):
        match = _EXCEPTION_LINE.match(lines[index].strip())
        if not match:
            continue
        name = match[1].rsplit('.', 1)[-1]
        frames = re.findall(r'File "([^"]+)", line \d+', '\n'.join(lines[:index]))
        last = posixpath.normpath(frames[-1].replace('\\', '/')) if frames else ''
        if name in _CHECK_OWN_FAULTS and (not last or last in ('<stdin>', '<string>') or any(
                last == w or last.endswith('/' + w) or w.endswith('/' + last) for w in own)):
            return ''
        return f'{name} raised' + (f' in {last}' if last else '')
    return ''


def _code_form(source: str) -> str:
    """The code a Python check runs: comments, layout, quoting and docstrings removed; else its text."""
    try:
        tree = ast.parse(textwrap.dedent(source))
    except (SyntaxError, ValueError):
        return source
    for node in ast.walk(tree):
        body = getattr(node, 'body', None)
        if (isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and body
                and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            node.body = body[1:] or [ast.Pass()]
    return ast.dump(tree, include_attributes=False)


def _check_versions(history: Sequence[dict[str, Any]]) -> list[tuple[list[str], str | None, set[str]]]:
    """Recorded check sources at each step; partial writes invalidate the old snapshot."""
    texts: dict[str, str] = {}
    versions = []
    for record, paths in zip(history, recorded_edits(history)):
        if paths is not None:
            if not paths:
                texts.clear()
            else:
                for written in paths:
                    for known in list(texts):
                        if known == written or known.endswith('/' + written) or written.endswith('/' + known):
                            del texts[known]
        command = recorded_command(record)
        if not _not_executed(record):
            _script_texts(command, _recorded_arguments(record), texts)
        checks = _check_texts(command, texts)
        signature = hashlib.sha256(json.dumps(sorted(map(_code_form, checks))).encode()).hexdigest() if checks else None
        versions.append((checks, signature, set(texts)))
    return versions


@_one_edit_reading
def original_checks(history: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Executed runs on the original code: comparisons in the checks they run, and why they are red."""
    from kairos.core.verifica_completamento import _clean_output, _executed

    first = next(iter(_source_edit_steps(history)), 0)
    original = on_original_code(history)
    versions = _check_versions(history)
    runs = []
    for step, record in enumerate(history, 1):
        command = recorded_command(record)
        if _not_executed(record) or not (original[step - 1] or not first) or not _executed(command):
            continue
        checks, signature, own = versions[step - 1]
        if not checks and not runner_di(command):
            continue
        runs.append({'step': step, 'command': _running_line(command),
                     'comparisons': sum(_comparisons(t)[1] for t in checks),
                     'red': _red_reason(_clean_output(record), own),
                     'passed': _passed(record), 'source_fingerprint': signature})
    return runs


# Output display only: they change what is printed, never which check runs or its result.
_DISPLAY_FLAGS = re.compile(r'-v+|-q+|-s|--verbose|--quiet|--no-header|--capture=no|--tb=\w+|--color=\w+|-r\w*')
_REDIRECTION = re.compile(r'\d*>&\d+|\d*>>?/dev/null|&>/dev/null')


def _check_command(command: str) -> str:
    """The check a command runs, as a key: its runner, target, arguments and stdin source.

    The same check written differently is the same proof (external-task: 1335 refusals): a leading
    `cd`, echo/status lines, `||`/`&&` around it, output filters, redirections and verbosity
    flags are dropped. What the check contains is compared by its source fingerprint.
    shortcut: the `cd` directory is ignored, so `python t.py` in two directories is one key; the
    fingerprint of the recorded source still tells two different scripts apart.
    """
    line = _running_line(command)
    invocations: list[str] = []
    for segment in _shell_segments(line) or []:
        argv = _unwrap(segment)
        if not argv or not (_python(argv) or argv[0].rsplit('/', 1)[-1] in ('pytest', *_INTERPRETERS)
                            or runner_di(shlex.join(argv))):
            continue
        if argv[0].rsplit('/', 1)[-1] in ('bash', 'sh') and len(argv) == 1:
            return line  # A shell reading its commands from stdin: nothing to normalize.
        if _python(argv):
            stdin = next((i for i, a in enumerate(argv) if a.startswith('<<')), None)
            if stdin is not None:
                doc = _heredoc(line)
                if not doc:
                    return line
                # The script fed on stdin is the check itself: two different ones are two proofs.
                argv = ([argv[0], '-c=' + hashlib.sha256(_code_form(doc[1]).encode()).hexdigest()[:16]]
                        + [a for a in argv[1:stdin] if a != '-']
                        + argv[stdin + (2 if argv[stdin] == '<<' else 1):])
            elif argv[1:2] == ['-c'] and len(argv) > 2:
                # An inline script is keyed like a here-document: by its code, not its text.
                argv = [argv[0], '-c=' + hashlib.sha256(_code_form(argv[2]).encode()).hexdigest()[:16], *argv[3:]]
            argv = ['python', *argv[1:]]
        argv = [a.removeprefix('./') for a in argv
                if not _REDIRECTION.fullmatch(a) and not _DISPLAY_FLAGS.fullmatch(a)]
        invocations.append(shlex.join(argv))
    return ' ; '.join(invocations) or line


def red_proofs(history: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Runs on the original code of a check that compares a value and fails on behaviour."""
    latest = {_check_command(run['command']): run for run in original_checks(history)}
    return [run for run in latest.values() if run['comparisons'] and run['red'] and run['passed'] is False]


# The code part of an inline check key (see `_check_command`): an inline `-c` script is retyped at each
# run, so a changed one is the same check rewritten. A file rewritten in place stays a different proof.
_INLINE_CODE = re.compile(r'-c=[0-9a-f]{16}')


@_one_edit_reading
def reproduction_pair(history: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The red checks on the original code and the latest result of each after the last source edit."""
    from kairos.core.verifica_completamento import _executed

    reds = red_proofs(history)
    edits = _source_edit_steps(history)
    last = edits[-1] if edits else 0
    lines = {_check_command(run['command']): run for run in reds}
    inline: dict[str, list[str]] = {}
    for line in lines:
        if _INLINE_CODE.search(line):
            inline.setdefault(_INLINE_CODE.sub('-c=', line), []).append(line)
    versions = _check_versions(history)
    original = on_original_code(history)
    after: dict[str, bool | None] = {}
    unavailable: dict[str, None] = {}
    changed: dict[str, str] = {}
    attempted: dict[str, None] = {}
    for step, record in enumerate(history, 1):
        command = recorded_command(record)
        line = _check_command(command)
        if _not_executed(record) or not last or step <= last or original[step - 1] or not _executed(command):
            continue
        checks, signature, _ = versions[step - 1]
        if line in lines:
            attempted[lines[line]['command']] = None
            # Source no longer recorded (e.g. edited in place): not a reason to refuse, a fact for the judge.
            if signature is None:
                unavailable[lines[line]['command']] = None
            else:
                unavailable.pop(lines[line]['command'], None)
            if signature is None or signature == lines[line]['source_fingerprint']:
                after[line] = _passed(record)
            # A different check version cannot erase an already measured run of the red version.
        elif sum(_comparisons(t)[1] for t in checks):
            # An inline red check retyped with a changed source that still compares values: the judge weighs it.
            for red in inline.get(_INLINE_CODE.sub('-c=', line), []):
                if _passed(record) is False:
                    changed.pop(red, None)
                elif _passed(record):
                    changed[red] = '\n'.join(checks)
    changed_after_red = [{'red': lines[red]['command'][:300],
                          'red_source': '\n'.join(versions[lines[red]['step'] - 1][0])[:300], 'rerun_source': rerun[:300]}
                         for red, rerun in changed.items() if red not in after]
    from kairos.core import guardia_uscita

    if unavailable:
        guardia_uscita.scatto('proof.check_source_unavailable', list(unavailable))
    if changed_after_red:
        guardia_uscita.scatto('proof.check_changed_after_red', changed_after_red)
    return {'red_on_original': reds, 'last_source_edit': last,
            'passing_after_last_edit': [lines[line]['command'] for line, ok in after.items() if ok],
            'failing_after_last_edit': [lines[line]['command'] for line, ok in after.items() if ok is False],
            'source_unavailable_after_last_edit': list(unavailable),
            'changed_after_red': changed_after_red,
            # Any run of a red check, whatever its result and even with its source rewritten.
            'attempted_after_last_edit': list(attempted),
            'not_rerun_after_last_edit': [line for line in dict.fromkeys(r['command'] for r in reds)
                                          if last and _check_command(line) not in after
                                          and _check_command(line) not in changed]}


def _repository_test(command: str) -> bool:
    """A test runner on the repository's tests, not a worker's script nor a test file in a temporary directory."""
    from kairos.core.verifica_completamento import _pytest_run

    if _pytest_run(command) is None and not runner_di(command):
        return False
    return not any(t.startswith('/tmp/') or _WINDOWS_TEMP.search(t) for t in _run_targets(command))


def required_reproduction(pair: dict[str, Any]) -> dict[str, Any]:
    """The pair reduced to the checks a delivery must turn green: repository tests.

    A worker's exploratory script may be wrong itself: its outcomes are facts for the judge, never a requirement.
    """
    reds = [run for run in pair['red_on_original'] if _repository_test(run['command'])]
    commands = {run['command'] for run in reds}
    return {**pair, 'red_on_original': reds,
            'changed_after_red': [],  # Holds inline scripts only.
            **{key: [c for c in pair[key] if c in commands] for key in (
                'passing_after_last_edit', 'failing_after_last_edit', 'source_unavailable_after_last_edit',
                'attempted_after_last_edit', 'not_rerun_after_last_edit')}}


def _files_written_whole(history: Sequence[dict[str, Any]]) -> set[str]:
    return {path for record in history if (command := recorded_command(record)) == 'create' or _heredoc(command)
            for path in _written(record)}


def _same_file(path: str, others: set[str]) -> bool:
    """One of the paths is this file, absolute or relative."""
    return any(path == other or path.endswith('/' + other) or other.endswith('/' + path) for other in others)


def _worker_script(history: Sequence[dict[str, Any]], command: str) -> bool:
    """Every program the command runs is inline Python, a script the worker wrote whole, or a check in a temporary directory."""
    from kairos.core.verifica_completamento import _pytest_run, _read_only

    line = _running_line(command)
    if _repository_test(line):
        return False
    if _pytest_run(line) is not None or runner_di(line):
        return True
    written = _files_written_whole(history)
    programs = [argv for segment in _shell_segments(line) or []
                if (argv := _unwrap(segment)) and argv[0] != 'cd' and not _read_only(argv)]
    for argv in programs:
        if not (_python(argv) or re.split(r'[/\\]', argv[0])[-1] in _INTERPRETERS):
            return False
        script = next((a for a in argv[1:] if not re.fullmatch(r'-[bBdEhiIOqsSuvx]+', a)), '')
        if _python(argv) and (script in ('-c', '-') or script.startswith('<<')):
            continue
        script = posixpath.normpath(script.replace('\\', '/'))
        if script.startswith('/tmp/') or _WINDOWS_TEMP.search(script):
            continue
        # A file among the repository's tests is part of the delivery, whoever wrote it.
        if re.search(r'(?:^|/)(?:tests?|specs?|__tests__)/', script) or not _same_file(script, written):
            return False
    return bool(programs)


def _repository_tests_green(history: list[dict[str, Any]], last_source_edit: int) -> bool:
    """Tests the worker did not write ran after the last source edit, and none is redder than on the original code."""
    from kairos.core.verifica_completamento import (
        _base_counts, _base_results, _case_counts, _clean_output, _only_pre_existing, _same_counts_as_base,
        engine_tests_green)

    written, original = _files_written_whole(history), on_original_code(history)
    latest: dict[str, dict[str, Any]] = {}
    for step, record in enumerate(history, 1):
        command = _running_line(recorded_command(record))
        if step <= last_source_edit or original[step - 1] or _not_executed(record) or not _repository_test(command):
            continue
        targets = _run_targets(command)
        if not targets or not all(_same_file(target, written) for target in targets):
            latest[_check_command(command)] = record
    pre_existing, base_counts = _base_results(history)[0], _base_counts(history)
    green = engine_tests_green()
    for record in latest.values():
        output, passed = _clean_output(record), _passed(record)
        counts = _case_counts(output)
        if passed is False and not (
                _only_pre_existing(output, counts[0] if counts else 1, pre_existing)
                or _same_counts_as_base(recorded_command(record), output, pre_existing, base_counts)):
            return False
        green = green or passed is not None
    return green


@_one_edit_reading
def exploratory_red(history: list[dict[str, Any]], command: str) -> bool:
    """A worker's own red script next to green repository tests: a fact for the judge, not an objection.

    Same rule as `required_reproduction`: the script may be wrong itself. It still objects when it is
    the reproduction, red on the original code and red after the fix, or when no repository test
    answers for the delivered code.
    """
    if not _worker_script(history, command):
        return False
    pair = reproduction_pair(history)
    required = required_reproduction(pair)
    return (_check_command(command) not in {_check_command(red) for red in pair['failing_after_last_edit']}
            and not required['failing_after_last_edit'] and not required['not_rerun_after_last_edit']
            and _repository_tests_green(history, pair['last_source_edit']))


# Programs that write, move or deliver files without running the code under work.
_NOT_A_RUN = ('edit', 'replace', 'tee', 'cp', 'mv', 'rm', 'rmdir', 'mkdir', 'touch', 'chmod', 'truncate',
              'install', 'patch', 'apply_patch', 'true', 'false', ':', 'sleep', 'submit', 'finish',
              # Editor tools record their action as the command.
              'create', 'str_replace', 'insert', 'undo_edit', 'view',
              # PowerShell cmdlets that write or move files.
              'set-content', 'add-content', 'out-file', 'copy-item', 'move-item', 'remove-item', 'new-item')


def runs_input(record: dict[str, Any]) -> bool:
    """Distinguish running an input from reads and workspace maintenance."""
    from kairos.core.verifica_completamento import _read_only, _file_mutating_utility

    if _not_executed(record):
        return False
    tool, arguments = str(record.get('strumento', '')).lower(), _recorded_arguments(record)
    if tool == 'run_tests' or (tool in ('python', 'python_repl') and isinstance(arguments.get('code'), str)):
        return True
    return any(not _read_only(argv) and not _file_mutating_utility(argv)
               and re.split(r'[/\\]', argv[0])[-1].lower().removesuffix('.exe') not in (
        *_NOT_A_RUN, 'git', 'sort', 'jq', 'test', '[', 'export', 'type', 'get-content', 'gc', 'dir', 'set')
        for raw in _shell_segments(recorded_command(record)) or [] if (argv := _unwrap(raw)))


def runs_repository_code(record: dict[str, Any], history: Sequence[dict[str, Any]]) -> bool:
    """Whether an invocation names delivered source, rather than a diagnostic print.

    Recorded source writes establish module paths without importing client code
    into the engine. A script invocation can also be measured as tracked by Git.
    This observes a run, not its success or the coverage of the repair.
    """
    arguments = _recorded_arguments(record)
    # Commands describe intended writes, not the current tree. In particular an
    # opaque script can change tracked source without naming it in the history.
    measured = _measured_source_paths(arguments)
    source_paths = (measured if measured is not None else
                    {p for entry, paths in zip(history, recorded_edits(history))
                     if _passed(entry) is not False for p in paths or [] if p})
    cwd = str(arguments.get('cwd') or arguments.get('workdir') or '')
    for segment in _shell_segments(recorded_command(record)) or []:
        argv = _unwrap(segment)
        if argv[:1] == ['cd'] and len(argv) == 2:
            cwd = posixpath.normpath(posixpath.join(cwd, argv[1]))
            continue
        if not argv:
            continue
        python = _python(argv)
        if not python and argv[0].rsplit('/', 1)[-1] not in _INTERPRETERS:
            if argv[0].startswith('./') and _tracked_by_git([argv[0]], cwd=cwd) is True:
                return True
            continue
        modules: list[str] = []
        if python and argv[1:2] == ['-m'] and len(argv) > 2:
            modules.append(argv[2])
        elif python and argv[1:2] == ['-c'] and len(argv) > 2:
            try:
                tree = ast.parse(argv[2])
            except (SyntaxError, ValueError):
                continue
            for node in tree.body:
                if isinstance(node, ast.Import):
                    modules.extend(a.name for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    modules.append(node.module)
        elif len(argv) > 1 and not argv[1].startswith(('-', '<')):
            if _tracked_by_git([argv[1]], cwd=cwd) is True:
                return True
        for module in modules:
            path = module.replace('.', '/')
            if any(p == target or p.endswith('/' + target)
                   for target in (path + '.py', path + '/__init__.py') for p in source_paths):
                return True
            if any(p.startswith(path + '/') or '/' + path + '/' in p for p in source_paths):
                return True
    return False


def step_facts(history: Sequence[dict[str, Any]]) -> list[str]:
    """Classify requested writes, reads and runs per record; unknown outcomes stay unknown."""
    from kairos.core.verifica_completamento import _read_only

    rows = []
    for record, paths in zip(history, edit_paths(history)):
        if _not_executed(record):
            rows.append('refused by the engine, not run')
            continue
        facts = []
        if paths is not None:
            code = record.get('exit_code')
            failed = (type(code) is int and code != 0) or 'no replacement was performed' in str(record.get('esito', '')).lower()
            status = 'failed' if failed else 'outcome unknown'
            facts.append('write command issued for ' + (', '.join(paths) or 'an unnamed file') + ' (' + status + ')')
        if runs_input(record):
            facts.append('ran a program')
        segments = _shell_segments(recorded_command(record))
        fallback = ('read only' if segments and all(_read_only(argv) for argv in segments)
                    else 'workspace command' if segments else 'unknown action')
        rows.append('; '.join(facts) or fallback)
    return rows


_RERUN_LINES = 12
_RERUN_CHARS = 800
_PROMPT_LINE = re.compile(r'\n[^\n]*[$#>][ \t]*$')


@_one_edit_reading
def reruns_after_edit(history: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Checks run on the original code and again, with the same recorded source, after the last source edit.

    A script without a runner summary still has an outcome: its output before and after the edit,
    and its exit status when the client reports one (a reproduction case: «Pass: False» then «Pass: True»
    was recorded UNKNOWN and the worker was asked to rewrite the same cases).
    """
    from kairos.core.verifica_completamento import _clean_output, _executed, normalise_volatile_output

    edits = _source_edit_steps(history)
    if not edits:
        return []
    original, versions = on_original_code(history), _check_versions(history)
    before: dict[tuple[str, str], dict[str, Any]] = {}
    after: dict[tuple[str, str], dict[str, Any]] = {}
    for step, record in enumerate(history, 1):
        command, signature = recorded_command(record), versions[step - 1][1]
        if _not_executed(record) or signature is None or not _executed(command):
            continue
        key = (_check_command(command), signature)
        if original[step - 1]:
            before[key] = record
        elif step > edits[-1]:
            after[key] = record

    def shown(record: dict[str, Any]) -> str:
        # The shell prompt the client prints after each command names its state, not the check's.
        return _PROMPT_LINE.sub('', _clean_output(record).rstrip())

    def tail(record: dict[str, Any]) -> str:
        # The last lines carry the check's verdict: a fix and a regression both change the output.
        return '\n'.join(shown(record).splitlines()[-_RERUN_LINES:])[-_RERUN_CHARS:]

    return [{'command': key[0], 'passed_after': _passed(record),
             'output_changed': normalise_volatile_output(shown(before[key])) != normalise_volatile_output(shown(record)),
             'output_before': tail(before[key]), 'output_after': tail(record)}
            for key, record in after.items() if key in before]


def _short(command: str) -> str:
    line = command.strip().replace('\n', ' ')
    return repr(line if len(line) <= 160 else line[:160] + ' ...')


def reproduction_gap_once(state: dict[str, Any], pair: dict[str, Any], gap: str) -> str:
    """Report a reproduction gap: while no red check ran again, else once per measured evidence.

    Until some red check runs after the last source edit there is no result for the judge to weigh:
    the gap is the same missing action, stated at every delivery and across callers. Once one ran
    (still red, rewritten, unreadable outcome) the gap is stated once and the judge decides.
    """
    if not gap:
        return ''
    if not pair['attempted_after_last_edit'] and not pair['changed_after_red']:
        return gap
    evidence = {**pair, 'red_on_original': [{k: v for k, v in run.items() if k != 'step'}
                                           for run in pair['red_on_original']]}
    del evidence['attempted_after_last_edit']
    key = json.dumps(evidence, sort_keys=True)
    seen = state.setdefault('reproduction_gaps_seen', set())
    if key in seen:
        return ''
    seen.add(key)
    return gap


_TRACKED_MARK = '[kairos] tracked:'
_UNKNOWN_MARK = '[kairos] tracked unknown:'
_PROBED_MARK = '[kairos] tracked probe done'
# 0 = inside a work tree, 1 = outside any repository, 2 = Git could not tell (missing, dubious ownership, ...).
_WORK_TREE = ('_k_w() { _k_o=$(LC_ALL=C git -C "$1" rev-parse --is-inside-work-tree 2>&1); '
              'case "$_k_o" in true) return 0;; *"not a git repository"*) return 1;; *) return 2;; esac; }; ')


def _tracked_by_git(paths: list[str], strict: bool = False, cwd: str = '') -> bool | None:
    """Whether Git knows any of the paths, each asked from its own repository; None = unmeasured.

    strict: a relative path counts as tracked whenever the client's directory is inside a work
    tree, since a `cd` in the command may point it at tracked source there.
    cwd: the directory the edit call itself names; the probe runs from there, else from the
    client's current one (that of its previous command).
    Fail-safe: an answer Git could not give (no git, dubious ownership, a path the probe cannot
    place) is None, never False.
    Windows ceiling: a PowerShell/cmd client gets no probe, so a new file written whole is never
    refused there, even when it overwrites tracked source. No earlier write is measured either:
    only an in-place edit of a named file opens the gate after it. After any other write the next
    edit, of a system path too, waits for one check, which counts even if that write had changed
    the source.
    """
    from kairos.core.client_tools import active, cached_diff_probe
    from kairos.core.router_engine import _client_probe

    # Git Bash reads C:/x as it is; on a POSIX client the drive is missing and the answer is unknown.
    paths = [p.replace('\\', '/') if re.match(r'[A-Za-z]:[\\/]', p) else p for p in paths]
    # A backslash elsewhere is ambiguous, `C:x` depends on that drive's directory, and ~user/ is not
    # expanded inside quotes.
    if any(re.match(r'[A-Za-z]:(?!/)|~[^/]', path) or '\\' in path for path in paths):
        return None
    probe = _WORK_TREE
    for path in paths:
        mark, unknown = shlex.quote(_TRACKED_MARK + path), shlex.quote(_UNKNOWN_MARK + path)
        start = '"$HOME"/' + shlex.quote(path[2:]) if path.startswith('~/') else shlex.quote(path)
        drive = path[:3] if path[1:3] == ':/' else ''
        if drive:
            probe += f'if [ ! -d {drive} ]; then echo {unknown}; else '
        probe += (f'_k_a={start}; case "$_k_a" in /*|[A-Za-z]:/*) ;; *) _k_a="$PWD/$_k_a";; esac; '
                  '_k_d=$(dirname -- "$_k_a"); while [ ! -d "$_k_d" ]; do _k_d=$(dirname -- "$_k_d"); done; '
                  f'if git -C "$_k_d" ls-files --error-unmatch -- "$_k_a" >/dev/null 2>&1; then echo {mark}; '
                  f'else _k_w "$_k_d"; [ $? -eq 2 ] && echo {unknown}; fi; ')
        if drive:
            probe += 'fi; '
        elif strict and not path.startswith(('/', '~/')):
            probe += f'_k_w .; case $? in 0) echo {mark};; 2) echo {unknown};; esac; '
    # A directory that cannot be entered prints no mark: unmeasured.
    probe = (f'cd -- {shlex.quote(cwd)} && ' if cwd else '') + '{ ' + probe + 'echo ' + shlex.quote(_PROBED_MARK) + '; }'
    output = (cached_diff_probe(probe) if active() is not None else _client_probe(probe)) or ''
    if _PROBED_MARK not in output:
        return None
    return True if _TRACKED_MARK in output else None if _UNKNOWN_MARK in output else False


def _measured_source_paths(arguments: dict[str, Any]) -> set[str] | None:
    """Tracked changed paths on the client; absent Git or an incomplete reply stays unknown."""
    from kairos.core.client_tools import cached_diff_probe

    cwd = str(arguments.get('cwd') or arguments.get('workdir') or '')
    directories = [cwd] if cwd else []
    for segment in _shell_segments(recorded_command({'argomenti': arguments})) or []:
        if segment[:1] == ['cd'] and len(segment) == 2:
            directories.append(segment[1])
        else:
            break
    begin, end = '[engine-source-diff]', '[/engine-source-diff]'
    probe = ''.join(f'cd -- {shlex.quote(d)} && ' for d in directories)
    probe += (f"{{ printf '%s\\n' {shlex.quote(begin)}; "
              'git diff HEAD --no-ext-diff --name-only --no-renames -z && '
              f"printf '\\n%s\\n' {shlex.quote(end)}; }}")
    output = (cached_diff_probe(probe) or '').replace('\r\n', '\n')
    if begin + '\n' not in output or '\n' + end not in output:
        return None
    paths = output.split(begin + '\n', 1)[1].split('\n' + end, 1)[0].split('\0')
    return {p for p in paths if p}


def _reads_only(record: dict[str, Any], paths: list[str] | None) -> bool:
    from kairos.core.verifica_completamento import _read_only

    segments = [argv for segment in _shell_segments(recorded_command(record)) or [] if (argv := _unwrap(segment))]
    return paths is None and bool(segments) and all(_read_only(argv) for argv in segments)


# After these a clean diff says nothing about what the same command wrote before.
_MOVES_THE_BASE = re.compile(r'\bgit\b[^\n;&|]*\b(?:commit|stash|checkout|restore|reset|switch|merge|rebase|am|'
                             r'pull|cherry-pick|revert)\b')


def _left_source_unchanged(record: dict[str, Any], paths: list[str], targets: set[str]) -> bool | None:
    """Whether the client's Git, asked right after this write, shows no tracked source file changed.

    False only when a change of tracked source is established; None = not measured.
    Ceiling: a computed path inside another repository is not seen; a named one is asked there.
    """
    arguments, command = _recorded_arguments(record), recorded_command(record)
    segments = _shell_segments(command)
    if segments is None or _MOVES_THE_BASE.search(command):
        return None
    directory, leading, below = str(arguments.get('cwd') or arguments.get('workdir') or ''), True, ''
    for argv in segments:
        if argv[:1] != ['cd']:
            leading = False
        elif leading and len(argv) == 2:
            directory = posixpath.join(directory, argv[1])
        else:
            # The diff covers the whole repository: a directory below the measured one is in it.
            below = posixpath.normpath(posixpath.join(below, argv[1])) if len(argv) == 2 else '..'
            if re.match(r'/|~|-|\.\.(?:/|$)|[A-Za-z]:', below) or re.search(r'[$`\\]', below):
                return None  # Written from a directory the measurement does not enter.
    changed = _measured_source_paths(arguments)
    if changed is None:
        return None
    if any(not _proof_path(p, targets) for p in changed):
        return False
    # The diff covers one repository: a path outside its directory is asked from its own.
    inside = posixpath.normpath(directory) + '/' if directory.startswith('/') else None
    elsewhere = [p for p in paths if p and not _proof_path(p, targets)
                 and re.match(r'/|~|\.\.|[A-Za-z]:', p) and not (inside and p.startswith(inside))]
    if not elsewhere:
        return True
    if below and any(p.startswith('..') for p in elsewhere):
        return None  # Relative to a directory the probe does not enter.
    tracked = _tracked_by_git(elsewhere, cwd=directory)
    if tracked and _passed(record) is False:
        return None  # A failed command may have written nothing.
    return None if tracked is None else not tracked


def _edited_in_place(history: Sequence[dict[str, Any]], targets: set[str]) -> bool:
    """Whether a command that did not fail edited in place a named source file the worker had not created.

    Such a command needs an existing file: without Git's answer it is still a change, unlike a file
    written whole.
    """
    created: set[str] = set()
    for record, paths in zip(history, recorded_edits(history)):
        if paths is None:
            continue
        arguments, edited = _recorded_arguments(record), set()
        tool = str(record.get('strumento', '')).rsplit('.', 1)[-1]
        key = next((k for k in ('command', 'comando', 'cmd') if arguments.get(k)), 'command')
        for argv in map(_unwrap, _shell_segments(recorded_command(record)) or [[tool]]):
            name = argv[0].rsplit('/', 1)[-1] if argv else ''
            if (name in ('sed', 'perl') and any(re.match(r'-[a-zA-Z]*i|--in-place', a) for a in argv[1:])
                    or {name, tool} & {'str_replace', 'insert', 'edit', 'replace', 'edit_file', 'replace_file'}):
                edited.update(_written({**record, 'argomenti': {**arguments, key: shlex.join(argv)}}))
        if _passed(record) is not False and any(not _proof_path(p, targets) for p in edited - created if p):
            return True
        created.update(p for p in paths if p not in edited)
    return False


def _measure_first_write(state: dict[str, Any], trial: list[dict[str, Any]]) -> None:
    """Record whether the earliest write that may have edited source left it unchanged.

    Asked before the next command that may touch the tree: a clean diff taken later could hide a
    change made and reverted. One write after another, until one stays a boundary. A missing answer
    is asked once more at the following step, if the command in between wrote nothing it shows.
    Ceiling: a script in between that reverts the change unseen passes for no change.
    """
    if state.get('original_code_ended') or not (steps := _uncleared_edits(trial)) or steps[0] == len(trial):
        return
    step, edits = steps[0], recorded_edits(trial)
    if _reads_only(trial[-1], edits[-1]):
        return
    record = trial[step - 1]
    asked = 'tracked_source_unchanged' in record
    if asked and any(paths is not None or _MOVES_THE_BASE.search(recorded_command(between))
                     for between, paths in zip(trial[step:-1], edits[step:-1])):
        unchanged = None
    else:
        unchanged = _left_source_unchanged(record, edits[step - 1] or [], _all_targets(trial))
    record['tracked_source_unchanged'] = unchanged
    if unchanged is False or (unchanged is None and asked):
        state['original_code_ended'] = True


@_one_edit_reading
def first_edit_refusal(state: dict[str, Any], tool: str, arguments: dict[str, Any]) -> str:
    """Wait for an observation of the original behaviour before the first source edit.

    Facts only: which runs on the original code exist and why none of them counts.
    Repeating a rejected edit never replaces the missing measurement.
    """
    if state.get('first_edit_passed') and state.get('original_code_ended'):
        return ''
    history = state.get('completion_history', [])
    trial = [*history, {'strumento': tool, 'argomenti': dict(arguments), 'esito': ''}]
    edits = edit_paths(trial)
    # Each record is read from those before it only: the history's own edits are this prefix.
    if (known := _EDITS.get()) is not None:
        known[id(history)] = (history, edits[:-1])
        known[id(trial)] = (trial, edits)
    # With the gate open too: delivery needs the write that ended the original code.
    _measure_first_write(state, trial)
    if state.get('first_edit_passed'):
        return ''
    from kairos.extensions.daimones.core.ciclope.ciclope_guard import writes_files

    # Keep the pre-execution write gate separate from retrospective script analysis.
    # An inline program can have side effects that only the next client diff establishes;
    # learning to observe them must not turn a previously executable program into
    # a refused editor command. Explicit editor commands retain their gate.
    command = recorded_command({'argomenti': arguments})
    from kairos.core.verifica_completamento import _read_only

    programs = [argv for segment in _shell_segments(command) or []
                if (argv := _unwrap(segment)) and not _read_only(argv)]
    inline = bool(programs) and all(_python(argv) and argv[1:2] == ['-c'] for argv in programs)
    if inline and not writes_files(tool, arguments):
        return ''
    paths = edits[-1]
    targets = _all_targets(trial)
    if not _identified_source_edit(paths, targets):
        return ''
    # Judged with this edit in place: every run before the first source edit saw the original code.
    # A write nobody could measure neither opens the gate nor voids the checks after it, or no check
    # could ever open it. Here only: at delivery that write still ends the original code.
    judged = [*({**record, 'tracked_source_unchanged': True}
                if record.get('tracked_source_unchanged') is not False else record for record in history), trial[-1]]
    if known is not None:
        known[id(judged)] = (judged, edits)
    runs = original_checks(judged)
    # A recorded crash inside the source is enough to start repairing it. Value assertions
    # still govern reproduction_pair and delivery: this permission certifies no final result.
    latest = {_check_command(run['command']): run for run in runs}
    source_crash = any(run['passed'] is False and ' raised in ' in run['red']
                       and not run['red'].split(' raised in ', 1)[1].startswith('<')
                       and not _proof_path(run['red'].split(' raised in ', 1)[1], targets)
                       for run in latest.values())
    # Permission to repair is weaker than proof of completion. Printed runtime values let
    # the worker inspect a bug without requiring it to encode its conclusion as an assertion.
    # Literal success banners and suppressed exceptions with no observation do not qualify.
    versions = _check_versions(history)
    observed = False
    for run in latest.values():
        if not str(history[run['step'] - 1].get('esito', '')).strip():
            continue
        for source in versions[run['step'] - 1][0]:
            try:
                tree = ast.parse(source)
            except (SyntaxError, ValueError):
                continue
            observed |= any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                            and n.func.id == 'print' and any(not isinstance(a, ast.Constant) for a in n.args)
                            for n in ast.walk(tree))
    if red_proofs(judged) or source_crash or observed:
        state['first_edit_passed'] = True
        return ''
    # Opaque scripts and patch tools may have changed source without exposing
    # their write paths. Ask the client before claiming no source has changed.
    changed = _measured_source_paths(arguments) if history else None
    # Only an established change opens the gate: after it no later check could satisfy it.
    # Ceiling: the diff does not tell who changed the file. Tracked source already modified before
    # the turn opens the gate without a check. So does, on a client that cannot measure, an earlier
    # in-place edit of an untracked file the worker did not create.
    previous_edit = (any(not _proof_path(p, targets) for p in changed or ())
                     or any(record.get('tracked_source_unchanged') is False for record in history)
                     or changed is None and _edited_in_place(history, targets))
    if previous_edit:
        state['first_edit_passed'] = True
        return ''
    whole: dict[str, str] = {}
    _script_texts(recorded_command(trial[-1]), _recorded_arguments(trial[-1]), whole)
    # `whole` keys are joined to the call's cwd, `paths` are as the command spells them.
    written_whole = bool(paths) and all(any(w == p or w.endswith('/' + p) for w in whole) for p in paths)
    if paths and all(paths):
        cwd = next((value for key, value in arguments.items() if isinstance(value, str) and value
                    and re.fullmatch(r'(?i)cwd|workdir|working_?dir(?:ectory)?', key)), '')
        tracked = _tracked_by_git(paths, strict=not written_whole, cwd=cwd)
        # A new file written whole, as a check usually is, or paths no repository knows (system
        # files, a workspace without git): not a change of existing source.
        if tracked is False or (written_whole and tracked is None):
            return ''
    refused = state.get('first_edit_refusals', 0)
    state['first_edit_refusals'] = refused + 1
    from kairos.core import guardia_uscita

    guardia_uscita.scatto('proof.first_edit_refused', ', '.join(paths)[:200])
    facts = []
    for run in runs[-5:]:
        if not run['comparisons']:
            why = 'its source has no assertion comparing a result with an expected value; printed text is not measured'
        elif run['passed'] is False:
            why = (f"{run['comparisons']} assertion(s); the run failed before reaching them, "
                   'on an error of the check itself')
        else:
            why = f"{run['comparisons']} assertion(s), and the run passed"
        facts.append(f"- {_short(run['command'])}: {why}")
    targets = _all_targets(trial)
    target = ', '.join(p for p in paths if p and not _proof_path(p, targets)) or '(unknown file)'
    # external-task, first cured runs: told only the condition, the worker rewrote the same edit in
    # another form; it needs the form the engine measures, as a fact.
    return (f"NOT EXECUTED: this command changes {target}, a source file, and "
            + ('no source file has changed yet.\n' if changed is not None or not history else
               'whether an earlier command changed one could not be measured.\n') +
            'Missing: one check comparing the requested result on the original code '
            '(e.g. `assert actual == expected` or `assert actual.equals(expected)`), '
            'with a recorded behaviour failure (traceback or failed test, including a crash before the assertion), '
            'a recorded traceback ending inside the source being repaired, or printed runtime values '
            'from a diagnostic on the original code.\n'
            f"Checks run on the original code so far: {len(runs)}"
            + (':\n' + '\n'.join(facts) if facts else '.')
            + f'\nRefusal {refused + 1}.')


def _in_request(value: str, request: str) -> bool:
    text = value.strip('\'"')
    return bool(text) and text in request


def _most_relevant(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The runs the judge needs when not all fit, in recorded order.

    The latest result of each command comes before the runs it supersedes, failures before passes,
    recent before old.
    """
    latest = {run['command']: run['step'] for run in runs}
    ranked = sorted(runs, reverse=True, key=lambda run: (
        latest[run['command']] == run['step'], run['passed'] is False, run['step']))
    return sorted(ranked[:_SHOWN_PROOFS], key=lambda run: run['step'])


@_one_edit_reading
def requirement_proof_facts(request: str, history: list[dict[str, Any]], diff: str = '') -> dict[str, Any]:
    """Measured facts on whether the proofs on the final source revision exercise the request.

    See requirement_proofs() for the record format and the finding kinds.
    """
    from kairos.core.verifica_completamento import (
        _TEST_PATH, _clean_output, _executed, _node_status, _running_line, delivery_lines, regressions)

    targets = _all_targets(history)
    literals = request_literals(request)

    # Sources of proof scripts and tests, as written by the worker (whole files or fragments).
    sources: dict[str, list[str]] = {}
    whole: set[str] = set()
    written_at: dict[str, int] = {}
    source_edits = _source_edit_steps(history)
    worker_files: set[str] = set()
    for step, (record, paths) in enumerate(zip(history, recorded_edits(history)), 1):
        command, arguments = recorded_command(record), _recorded_arguments(record)
        if paths is None:
            continue
        worker_files.update(p for p in _written(record) if command == 'create' or _heredoc(command))
        for path in paths:
            written_at.setdefault(path, step)
        path = posixpath.normpath(str(arguments.get('path') or '').replace('\\', '/'))
        if command == 'create' and isinstance(arguments.get('file_text'), str):
            sources[path] = [arguments['file_text']]
            whole.add(path)
        elif command in ('str_replace', 'insert') and isinstance(arguments.get('new_str'), str):
            sources.setdefault(path, []).append(textwrap.dedent(arguments['new_str']))
        elif (doc := _heredoc(command)) and len(paths) == 1:
            sources[paths[0]] = [doc[1]]
            whole.add(paths[0])
    last_edit = source_edits[-1] if source_edits else 0
    first_edit = source_edits[0] if source_edits else 0
    child = {f['step']: f for f in _proof_runs(history)}

    on_original = on_original_code(history)

    def original(index: int) -> bool:
        return on_original[index]

    proofs, existing = [], []
    for step, record in enumerate(history, 1):
        command = recorded_command(record)
        if (_not_executed(record) or step <= last_edit or (source_edits and original(step - 1))
                or not _executed(command)):
            continue
        runner = bool(runner_di(command)) or bool(re.search(r'\b(?:pytest|unittest)\b', command))
        if not runner and step not in child:
            continue
        run_paths = _run_targets(_running_line(command))
        own = {p for p in run_paths if any(p == w or p.endswith('/' + w) or w.endswith('/' + p)
                                            for w in worker_files)}
        texts = [t for p in run_paths for w, chunks in sources.items()
                 if p == w or p.endswith('/' + w) or w.endswith('/' + p) for t in chunks]
        if step in child and child[step]['source'] is not None and not texts:
            texts.append(child[step]['source'])
        status, count, expected = 'unavailable', 0, []
        for text in texts:
            parsed = _comparisons(text)
            status = parsed[0] if status != 'recorded' else status
            count += parsed[1]
            expected += parsed[2]
        if status == 'recorded' and not all(p in whole for p in run_paths if p in sources):
            status = 'partial'
        if texts and status == 'unavailable':
            status = 'unparseable'
        haystack = command + '\n' + '\n'.join(texts)
        line = _running_line(command)
        before = [_passed(history[i]) for i in range(step - 1)
                  if original(i) and _executed(recorded_command(history[i]))
                  and _running_line(recorded_command(history[i])) == line]
        passed = _passed(record)
        # The same test ids, red on the original code and passing now, discriminate as well.
        now = {n for n, s in _node_status(_clean_output(record)).items() if s == 'PASSED'}
        for i in range(step - 1):
            if original(i) and _executed(recorded_command(history[i])):
                base_status = _node_status(_clean_output(history[i]))
                if any(base_status.get(n) in ('FAILED', 'ERROR') for n in now):
                    before.append(False)
                elif now & set(base_status):
                    before.append(True)
        entry = {
            'step': step, 'command': command[:2000], 'exit_code': record.get('exit_code')
            if type(record.get('exit_code')) is int else None, 'passed': passed,
            'kind': 'test_runner' if runner else 'script', 'source_status': status,
            'comparisons': count, 'literal_expectations': list(dict.fromkeys(expected))[:_SHOWN_ITEMS],
            'expectations_in_request': [e for e in dict.fromkeys(expected) if _in_request(e, request)][:_SHOWN_ITEMS],
            'request_literals_exercised': [lit for lit in literals if lit in haystack],
            'red_before_fix': (False in before) if before else None,
            'findings': child.get(step, {}).get('findings', []),
            '_written': min((written_at.get(w, 0) for w in sources if any(
                p == w or p.endswith('/' + w) or w.endswith('/' + p) for p in run_paths)), default=0)
            or (step if step in child and child[step]['source'] is not None else 0),
        }
        proofs.append(entry)
        tested = {p for p in run_paths if _TEST_PATH.search(p)}
        # A runner over the whole suite, or over a test file the worker did not write.
        if runner and (not run_paths or tested - own):
            cut = {'command_omitted_characters': len(command) - 2000} if len(command) > 2000 else {}
            existing.append({'step': step, 'command': command[:2000], **cut, 'passed': passed})

    found: list[dict[str, Any]] = []

    def finding(kind: str, steps: list[int], items: list[str] | None = None) -> None:
        found.append({'kind': kind, 'steps': steps, 'items': (items or [])[:_SHOWN_ITEMS]})

    if diff:
        changed = {line.split(':', 1)[0] for line in delivery_lines(diff)}
        changed |= set(re.findall(r'(?m)^diff --git a/(\S+)', diff))
        if not any(not _proof_path(p, targets) for p in changed):
            finding('no_source_change', [], sorted(changed))
    if source_edits and not proofs:
        finding('no_proof_on_final_revision', [last_edit])
    if proofs and not any(p['red_before_fix'] for p in proofs):
        finding('proof_not_red_before_fix', [p['step'] for p in proofs])
    blind = [p['step'] for p in proofs if p['source_status'] in ('recorded', 'partial') and not p['comparisons']]
    if blind:
        finding('proof_without_value_comparison', blind)
    late = [p['step'] for p in proofs if p['literal_expectations'] and not p['expectations_in_request']
            and first_edit and p['_written'] >= first_edit]
    if late:
        finding('expected_values_not_in_request', late)
    # Written after the fix and never run on the original code: the expected value may be the patched output.
    unproven = [p['step'] for p in proofs if p['comparisons'] and p['red_before_fix'] is None
                and last_edit and p['_written'] > last_edit]
    if unproven:
        finding('expectation_independence_unproven', unproven)
    if proofs and literals:
        exercised = {lit for p in proofs for lit in p['request_literals_exercised']}
        missing = [lit for lit in literals if lit not in exercised]
        if missing:
            finding('request_literals_not_exercised', [p['step'] for p in proofs], missing)
    if source_edits and not existing:
        finding('no_existing_tests_on_final_revision', [last_edit])
    broken = regressions(history)
    if broken:
        finding('regression', [], broken)
    for proof in proofs:
        for child_finding in proof['findings']:
            finding(child_finding['kind'], [proof['step']])
        del proof['_written']
    pair = reproduction_pair(history)
    reproduction = {
        'red_on_original': [{'step': r['step'], 'command': r['command'][:300], 'comparisons': r['comparisons'],
                             'failure': r['red']} for r in pair['red_on_original']][-_SHOWN_PROOFS:],
        'passing_after_last_edit': pair['passing_after_last_edit'][:_SHOWN_PROOFS],
        'failing_after_last_edit': pair['failing_after_last_edit'][:_SHOWN_PROOFS],
        'not_rerun_after_last_edit': pair['not_rerun_after_last_edit'][:_SHOWN_PROOFS],
        'check_source_unavailable_after_last_edit': pair['source_unavailable_after_last_edit'][:_SHOWN_PROOFS],
        'check_changed_after_red': pair['changed_after_red'][:_SHOWN_PROOFS],
    }
    if source_edits and not pair['red_on_original']:
        finding('no_value_check_red_before_fix', [source_edits[0]])
    if pair['failing_after_last_edit']:
        finding('reproduction_still_failing', [last_edit], pair['failing_after_last_edit'])
    elif pair['red_on_original'] and not pair['passing_after_last_edit'] and not pair['changed_after_red']:
        finding('reproduction_not_rerun_after_fix', [last_edit], pair['not_rerun_after_last_edit'])
    return {'source_edits': len(source_edits), 'reproduction': reproduction, 'proofs': proofs[-_SHOWN_PROOFS:],
            'omitted_proofs': max(0, len(proofs) - _SHOWN_PROOFS), 'request_literals': literals,
            'existing_tests': _most_relevant(existing),
            'omitted_existing_tests': max(0, len(existing) - _SHOWN_PROOFS), 'regressions': broken, 'findings': found}


def requirement_proof_review(request: str, history: list[dict[str, Any]], diff: str = '') -> str:
    """Render the requirement proof facts as C material for the closing judge."""
    from kairos.core.verifica_completamento import engine_tests_green

    facts = requirement_proof_facts(request, history, diff)
    if engine_tests_green():
        # The recorded history lacks the engine's own run of the existing tests. `no_proof_on_final_revision`
        # stays: green existing tests may never reach the requested behaviour, and nothing else tells the judge.
        facts['findings'] = [f for f in facts['findings'] if f['kind'] != 'no_existing_tests_on_final_revision']
    if not facts['source_edits'] and not facts['proofs'] and not facts['findings']:
        return ''
    return '\nFACTS — proof of the request\n' + json.dumps(facts, ensure_ascii=False)
