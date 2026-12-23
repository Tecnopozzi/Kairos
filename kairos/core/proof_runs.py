"""Deterministic, syntactic observations about recorded proof runs; no verdicts."""
from __future__ import annotations

import ast
import hashlib
import json
import posixpath
import re
import shlex
import textwrap
from typing import Any, Sequence

from kairos.core.verifica_completamento import (
    _is_edit, _recorded_arguments, _shell_segments, recorded_command, runner_di,
)


def _not_executed(record: dict[str, Any]) -> bool:
    """The observer also records engine refusals; they are not client executions."""
    return str(record.get('esito', '')).startswith('NOT EXECUTED:')


def _python(argv: list[str]) -> bool:
    return bool(argv and re.fullmatch(r'python[\d.]*', argv[0].rsplit('/', 1)[-1]))


def _unwrap(argv: list[str]) -> list[str]:
    if argv[:1] == ['timeout'] and len(argv) > 2:
        argv = argv[2:]
    if argv[:2] == ['uv', 'run']:
        argv = argv[2:]
    return argv


def _heredoc(command: str) -> tuple[str, str] | None:
    """Only a literal here-document: expanded shell data is not a source snapshot."""
    match = re.search(r"(?m)^([^\n]*?)<<\s*(['\"]?)(\w+)\2\s*\n", command)
    if not match:
        return None
    end = re.search(r'(?m)^' + re.escape(match[3]) + r'\s*$', command[match.end():])
    if not end:
        return None
    if '<<' in command[match.end() + end.end():]:
        return None  # Multiple source bodies cannot be attributed by this limited parser.
    source = command[match.end():match.end() + end.start()]
    if not match[2] and any(c in source for c in ('$', '`', '\\')):
        return None
    return match[1].strip(), source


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
        cwd = str(arguments.get('cwd') or arguments.get('workdir') or '')
        for segment in _shell_segments(command) or []:
            argv = _unwrap(segment)
            if argv[:1] == ['cd'] and len(argv) == 2:
                cwd = posixpath.normpath(posixpath.join(cwd, argv[1]))
                continue
            # A failed or unmeasured write is not evidence of the file's contents.
            if doc and argv[:1] == ['cat'] and record.get('exit_code') == 0:
                header = (_shell_segments(doc[0]) or [[]])[-1]
                target = header[1:]
                if len(target) == 1 and target[0].startswith('>') and not target[0].startswith('>>'):
                    target = ['>', target[0][1:]]
                if argv[:len(header)] == header and len(target) == 2 and target[0] == '>':
                    sources[posixpath.normpath(posixpath.join(cwd, target[1]))] = doc[1]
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


def _proof_path(path: str, run_targets: set[str]) -> bool:
    """A test file, a scratch file, or a script the worker runs: not the delivered source."""
    from kairos.core.verifica_completamento import _TEST_PATH

    return bool(_TEST_PATH.search(path) or path == '/tmp' or path.startswith('/tmp/')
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
    cwd = str(arguments.get('cwd') or arguments.get('workdir') or '')
    for segment in _shell_segments(doc[0]) or []:
        argv = _unwrap(segment)
        if argv[:1] == ['cd'] and len(argv) == 2:
            cwd = posixpath.normpath(posixpath.join(cwd, argv[1]))
        target = [a for a in argv[1:] if a not in ('>', '-')]
        if argv[:1] == ['cat'] and len(target) == 1 and (
                '>' in argv or target[0].startswith('>')) and not target[0].startswith('>>'):
            texts[posixpath.normpath(posixpath.join(cwd, target[0].lstrip('>')))] = doc[1]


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


def _source_edit_steps(history: Sequence[dict[str, Any]]) -> list[int]:
    targets = _all_targets(history)
    return [step for step, paths in enumerate(edit_paths(history), 1)
            if paths is not None and _source_edit(paths, targets)]


def on_original_code(history: Sequence[dict[str, Any]]) -> list[bool]:
    """Per record: the run sees the original source — before the first SOURCE edit, or with the patch stashed.

    Writing a reproduction or a test file does not change the code under test: workers usually write
    one before editing, and treating it as an edit hid every regression measured around it.
    """
    edits = edit_paths(history)
    first = next(iter(_source_edit_steps(history)), 0)
    flags, base = [], True
    for step, (record, paths) in enumerate(zip(history, edits), 1):
        if re.search(r'\bgit\s+stash\b(?!\s+(?:pop|apply|list|show|drop|clear|branch))', recorded_command(record)):
            base = True
        elif paths is not None:
            base = False
        flags.append(base or bool(first and step < first))
        # Il controllo nel comando composto vede la base; i comandi successivi
        # vedono di nuovo la patch ripristinata dal pop/apply finale.
        if re.search(r'\bgit\s+stash\s+(?:pop|apply)\b', recorded_command(record)):
            base = False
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
    from kairos.core.verifica_completamento import _case_counts, _clean_output, _red

    output = _clean_output(record)
    if re.search(r'(?i)\bno tests ran\b|\bcollected 0 items\b', output):
        return None
    counts = _case_counts(output)
    if counts:
        return counts[0] == 0
    if type(record.get('exit_code')) is int:
        return record['exit_code'] == 0
    return None if not output.strip() else not _red(output, None)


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
    for record, paths in zip(history, edit_paths(history)):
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
    for step, record in enumerate(history, 1):
        command = recorded_command(record)
        line = _check_command(command)
        if _not_executed(record) or not last or step <= last or original[step - 1] or not _executed(command):
            continue
        checks, signature, _ = versions[step - 1]
        if line in lines:
            # Source no longer recorded (e.g. edited in place): not a reason to refuse, a fact for the judge.
            if signature is None:
                unavailable[lines[line]['command']] = None
            else:
                unavailable.pop(lines[line]['command'], None)
            if (signature is None or signature == lines[line]['source_fingerprint']) and _passed(record) is not None:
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
            'not_rerun_after_last_edit': [line for line in dict.fromkeys(r['command'] for r in reds)
                                          if last and _check_command(line) not in after
                                          and _check_command(line) not in changed]}


def _short(command: str) -> str:
    line = command.strip().replace('\n', ' ')
    return repr(line if len(line) <= 160 else line[:160] + ' ...')


def reproduction_gap_once(state: dict[str, Any], pair: dict[str, Any], gap: str) -> str:
    """Report a reproduction gap once per measured revision and check outcome, across callers."""
    if not gap:
        return ''
    evidence = {**pair, 'red_on_original': [{k: v for k, v in run.items() if k != 'step'}
                                           for run in pair['red_on_original']]}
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
    refused there, even when it overwrites tracked source, and an edit of a system path always is.
    """
    from kairos.core.router_engine import _client_probe

    # A drive letter or a backslash is not a POSIX path; ~user/ is not expanded inside quotes.
    if any(re.match(r'[A-Za-z]:|~[^/]', path) or '\\' in path for path in paths):
        return None
    probe = _WORK_TREE
    for path in paths:
        mark, unknown = shlex.quote(_TRACKED_MARK + path), shlex.quote(_UNKNOWN_MARK + path)
        start = '"$HOME"/' + shlex.quote(path[2:]) if path.startswith('~/') else shlex.quote(path)
        probe += (f'_k_a={start}; case "$_k_a" in /*) ;; *) _k_a="$PWD/$_k_a";; esac; '
                  '_k_d=$(dirname -- "$_k_a"); while [ ! -d "$_k_d" ]; do _k_d=$(dirname -- "$_k_d"); done; '
                  f'if git -C "$_k_d" ls-files --error-unmatch -- "$_k_a" >/dev/null 2>&1; then echo {mark}; '
                  f'else _k_w "$_k_d"; [ $? -eq 2 ] && echo {unknown}; fi; ')
        if strict and not path.startswith(('/', '~/')):
            probe += f'_k_w .; case $? in 0) echo {mark};; 2) echo {unknown};; esac; '
    # A directory that cannot be entered prints no mark: unmeasured.
    probe = (f'cd -- {shlex.quote(cwd)} && ' if cwd else '') + '{ ' + probe + 'echo ' + shlex.quote(_PROBED_MARK) + '; }'
    output = _client_probe(probe) or ''
    if _PROBED_MARK not in output:
        return None
    return True if _TRACKED_MARK in output else None if _UNKNOWN_MARK in output else False


def first_edit_refusal(state: dict[str, Any], tool: str, arguments: dict[str, Any]) -> str:
    """Wait for an observation of the original behaviour before the first source edit.

    Facts only: which runs on the original code exist and why none of them counts.
    Repeating a rejected edit never replaces the missing measurement.
    """
    if state.get('first_edit_passed'):
        return ''
    history = state.get('completion_history', [])
    trial = [*history, {'strumento': tool, 'argomenti': dict(arguments), 'esito': ''}]
    paths = edit_paths(trial)[-1]
    targets = _all_targets(trial)
    if not _identified_source_edit(paths, targets):
        return ''
    runs = original_checks(history)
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
    if (any(_identified_source_edit(written, targets) for written in edit_paths(history))
            or red_proofs(history) or source_crash or observed):
        state['first_edit_passed'] = True
        return ''
    whole: dict[str, str] = {}
    _script_texts(recorded_command(trial[-1]), _recorded_arguments(trial[-1]), whole)
    written_whole = bool(paths) and all(p in whole for p in paths)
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
    return (f"NOT EXECUTED: this command changes {target}, a source file, and no source file has changed yet.\n"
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


def requirement_proof_facts(request: str, history: list[dict[str, Any]], diff: str = '') -> dict[str, Any]:
    """Measured facts on whether the proofs on the final source revision exercise the request.

    See docs/cure/PROVA_REQUISITO_INTERFACE.md for the record format and the finding kinds.
    """
    from kairos.core.verifica_completamento import (
        _TEST_PATH, _clean_output, _executed, _node_status, _running_line, delivery_lines, regressions)

    targets = _all_targets(history)
    literals = request_literals(request)

    # Sources of proof scripts and tests, as written by the worker (whole files or fragments).
    sources: dict[str, list[str]] = {}
    whole: set[str] = set()
    written_at: dict[str, int] = {}
    source_edits: list[int] = []
    worker_files: set[str] = set()
    for step, (record, paths) in enumerate(zip(history, edit_paths(history)), 1):
        command, arguments = recorded_command(record), _recorded_arguments(record)
        if paths is None:
            continue
        worker_files.update(p for p in _written(record) if command == 'create' or _heredoc(command))
        for path in paths:
            written_at.setdefault(path, step)
        if _source_edit(paths, targets):
            source_edits.append(step)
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
            existing.append({'step': step, 'command': command[:2000], 'passed': passed})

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
            'existing_tests': existing, 'regressions': broken, 'findings': found}


def requirement_proof_review(request: str, history: list[dict[str, Any]], diff: str = '') -> str:
    """Render the requirement proof facts as C material for the closing judge."""
    facts = requirement_proof_facts(request, history, diff)
    if not facts['source_edits'] and not facts['proofs'] and not facts['findings']:
        return ''
    return '\nFACTS — proof of the request\n' + json.dumps(facts, ensure_ascii=False)
