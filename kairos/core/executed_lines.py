"""Whether the checks offered as proof execute the changed lines (cure C).

A reproduction that rebuilds the logic by itself turns green without ever calling the repaired code.
The engine runs the offered checks once more on the current files, with a temporary ``sitecustomize``
on PYTHONPATH that records which changed lines run, in the check and in the Python processes it starts.
Three results: executed (True), measured and never executed (False), not measured (None). Only False
is a fact; anything the tracer cannot vouch for is None.

Windows ceilings (the client shell command-length limit): the probe is POSIX sh, so a PowerShell/cmd client gets none;
in Git Bash the tracer is seen by a native Python only (PYTHONPATH with ';'), not by an MSYS one; a
probe above the client's command limit is not sent. All three are «not measured».
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import shlex
import zlib
from collections.abc import Collection
from typing import Any

# One probe = one client step, for at most two checks. Its own cap, not shared with the test runs of cure B.
CHANGED_LINE_PROBES_CAP = 3
_CHECKS = 2
# Per check: two of them must end before the harness cuts a client command at 180 s.
_SECONDS = 80
_FILES_SHOWN = 10
_COMMAND_CHARS = 300
# DELIVERY_DIFF_PROBE clips its output here: the lines beyond are unknown.
_DIFF_CEILING = 200_000
# client_tools._with_diff_stat is added around the probe (418 characters).
_STAT_ROOM = 500
_RESULT = re.compile(r'(?m)^\[kairos-lines\] (?:not measured.*|processes=(\d+) complete=(\d+) executed=(\d+)/\d+.*)$')
_BRANCH = re.compile(r'\s*(?:else|elif|except|finally|case)\b.*:')
_RUN = re.compile(r'(?m)^\[kairos-lines-run\] status=(\d+)[ \t\r]*$')

# Delivered files that no check executes: prose, change notes, caches, hidden files. Any other file that is
# not Python may hold the real fix, and the tracer cannot see it.
_NOT_EXECUTED_FILE = re.compile(
    r'(?i)(?:^|/)(?:__pycache__|\.[^/]+|[^/]+\.egg-info|docs?|documentation|changelog(?:\.d)?|changes|news|newsfragments|'
    r'release-?notes|whatsnew)/|(?:^|/)(?:\.[^/]*|(?:change|news|history|authors|contributors|readme|licen[cs]e)[-\w]*'
    r'(?:\.(?:md|rst|txt))?)$|^[^/]+\.(?:md|rst)$')

# The temporary sitecustomize. One log per process: S = started, H = a changed line ran (written at
# once, so os._exit loses none), E = ended with the tracer still in place. No E when something ran out of
# its sight: another tracer, a failed run, a fork that never reaches atexit, a child without the tracer,
# a connection to another process, a JIT compiler, or code run after the changed source was read as text.
# The log is opened for each row: the program may close a descriptor kept open and reuse its number.
# A file is recognized by its identity or by its content (a link, an installed copy), never by its name.
# LINE events are disabled after the first pass (3.12+).
_TRACER = r'''
def _kairos_lines():
    import atexit, json, os, sys
    from _thread import get_ident
    here = os.path.dirname(os.path.abspath(__file__))
    cwd = os.getcwd()
    with open(os.path.join(here, 'lines.json'), encoding='utf-8') as handle:
        targets = {path: set(lines) for path, lines in json.load(handle).items()}
    order = sorted(targets)
    stat, join, opened, put, close = os.stat, os.path.join, os.open, os.write, os.close
    log = join(here, '%d-%s.log' % (os.getpid(), os.urandom(4).hex()))
    seen, cache, busy, blind, read, ids, texts = set(), {}, set(), [], [], {}, {}
    for path in targets:
        with open(path, 'rb') as handle:
            texts[handle.read()] = path
        ids[stat(path).st_dev, stat(path).st_ino] = path
    sizes = {len(text) for text in texts if text}

    def write(row):
        try:
            handle = opened(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
            try:
                put(handle, row)
            finally:
                close(handle)
        except OSError:
            blind.append('log')
    write(b'S\n')

    def target(path):
        try:
            found = stat(path)
            same = ids.get((found.st_dev, found.st_ino))
            if same is None and found.st_size in sizes:
                with open(path, 'rb') as handle:
                    same = texts.get(handle.read())
            return same
        except (OSError, ValueError):
            return None

    def lookup(filename):
        if filename not in cache:
            me = get_ident()
            if me in busy:
                return None
            busy.add(me)
            try:
                cache[filename] = None if filename[:1] == '<' else target(join(cwd, filename))
            finally:
                busy.discard(me)
        return cache[filename]

    def hit(path, line):
        if line in targets[path] and (path, line) not in seen:
            seen.add((path, line))
            write(('H %d %d\n' % (order.index(path), line)).encode())

    set_trace, monitoring, tool, tracer = sys.settrace, getattr(sys, 'monitoring', None), None, None
    if monitoring:
        tool = next((i for i in (4, 3) if monitoring.get_tool(i) is None), None)
    if tool is not None:
        def on_line(code, line):
            path = lookup(code.co_filename)
            if path is not None:
                hit(path, line)
            return monitoring.DISABLE
        monitoring.use_tool_id(tool, 'kairos-lines')
        monitoring.register_callback(tool, monitoring.events.LINE, on_line)
        monitoring.set_events(tool, monitoring.events.LINE)

        def active():
            return (monitoring.get_tool(tool) == 'kairos-lines'
                    and monitoring.get_events(tool) & monitoring.events.LINE)
    else:
        import threading

        def local(frame, event, arg):
            if event == 'line':
                hit(lookup(frame.f_code.co_filename), frame.f_lineno)
            return local

        def tracer(frame, event, arg):
            return local if lookup(frame.f_code.co_filename) is not None else None
        threading.settrace(tracer)
        set_trace(tracer)

        def active():
            return (sys.gettrace() is tracer and getattr(threading, '_trace_hook', None) is tracer
                    and 'greenlet' not in sys.modules)

    def settrace(function):
        blind.append('settrace')
        set_trace(function)
    sys.settrace = settrace

    case = os.path.normcase
    marker = os.path.basename(os.path.dirname(here))

    def imports(frame):
        return frame.f_code.co_filename.startswith('<frozen importlib')

    def audit(event, args):
        if event == 'socket.connect':
            blind.append(event)
        elif event == 'open' and not isinstance(args[0], int):
            if read and args[2] & (os.O_WRONLY | os.O_RDWR) and os.fsdecode(args[0]).endswith('.py'):
                blind.append(event)
            try:
                found = stat(args[0])
                if (found.st_dev, found.st_ino) in ids:
                    frame = sys._getframe(1)
                    if not (imports(frame) and frame.f_back.f_code.co_name == 'get_code'):
                        read.append(event)
            except (OSError, ValueError):
                pass  # No such file, or the interpreter opens the script it was given.
        elif event == 'exec' and read:
            name = args[0].co_filename
            if not (imports(sys._getframe(1)) and (name[:7] == '<frozen' or os.path.exists(name))):
                blind.append(event)
        elif event in ('subprocess.Popen', 'os.posix_spawn', 'os.spawn', 'os.system'):
            try:
                if event == 'os.system':
                    words, env = args[0], None
                else:
                    words, env = args[-3 if event == 'subprocess.Popen' else -2], args[-1]
                if not isinstance(words, (str, bytes)):
                    words = ' '.join(os.fsdecode(word) for word in words)
                words = os.fsdecode(words)
                if any(os.path.basename(path) in words for path in targets):
                    read.append(event)
                env = os.environ if env is None else env
                path = env.get('PYTHONPATH') or (env is not os.environ and env.get(b'PYTHONPATH')) or ''
                isolated = 'python' in words.lower() and any(
                    word[:1] == '-' and word[1:].isalpha() and set(word) & set('IES') for word in words.split())
                if read or isolated or marker not in os.fsdecode(path):
                    blind.append(event)
            except Exception:
                blind.append(event)
    if hasattr(sys, 'addaudithook'):
        sys.addaudithook(audit)
    if hasattr(os, 'register_at_fork'):
        os.register_at_fork(after_in_child=lambda: write(b'S\n'))

    def tail(folder, stem):
        return case(join(os.path.basename(folder), stem))

    def compiled():
        # A JIT runs machine code made from the source, a compiled module may sit in an installed copy.
        if any(name in sys.modules for name in ('numba', 'taichi', 'codon', 'Cython.Build.Inline')):
            return True
        tails = {tail(*os.path.split(path[:-3])) for path in targets}
        for module in list(sys.modules.values()):
            name = getattr(module, '__dict__', {}).get('__file__')
            if isinstance(name, str) and name.endswith(('.so', '.pyd')):
                folder, base = os.path.split(name)
                if tail(folder, base.split('.')[0]) in tails:
                    return True
        return False

    def end():
        script = (getattr(sys, 'argv', None) or [''])[0]
        missing = script == '-m' or script not in ('', '-', '-c') and not os.path.exists(join(cwd, script))
        if active() and not (blind or missing or hasattr(sys, 'last_type') or compiled()):
            write(b'E\n')
    atexit.register(end)

    # The project's own sitecustomize still runs, as if this one were not there.
    sys.path[:] = [entry for entry in sys.path if case(os.path.abspath(entry)) != case(here)]
    from importlib.machinery import PathFinder
    from importlib.util import module_from_spec
    spec = PathFinder.find_spec('sitecustomize', sys.path)
    if spec is not None and spec.loader is not None:
        own, module = sys.modules.get('sitecustomize'), module_from_spec(spec)
        sys.modules['sitecustomize'] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            blind.append('sitecustomize')
            if own is not None:
                sys.modules['sitecustomize'] = own
            raise


_kairos_lines()
'''

# Run by the client's Python: first (folder) it writes the tracer, the lines it watches and the checks, then
# (folder, total) it counts. A changed line stands for its statement (or the header of its block): the interpreter
# reports a statement on some of its lines only. Comments, docstrings and lines without code cannot run.
_CLIENT = r'''
import ast, dis, glob, json, os, subprocess, sys
folder = sys.argv[1]

def first(node):
    return min([node.lineno] + [d.lineno for d in getattr(node, 'decorator_list', [])])

def code_lines(code):
    found = {line for _, line in dis.findlinestarts(code) if line}
    for const in code.co_consts:
        if hasattr(const, 'co_code'):
            found |= code_lines(const)
    return found

def statements(source):
    tree, spans = ast.parse(source), []
    for node in ast.walk(tree):
        if isinstance(node, (ast.stmt, ast.ExceptHandler)) or hasattr(node, 'pattern') and hasattr(node, 'body'):
            if isinstance(node, (ast.Global, ast.Nonlocal)) or (
                    isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
                start, end, runs = node.lineno, node.end_lineno, False
            else:
                start = first(node) if hasattr(node, 'lineno') else node.pattern.lineno
                body = getattr(node, 'body', None)
                end, runs = (max(start, first(body[0]) - 1) if body else node.end_lineno), True
            spans.append((end - start, start, end, runs))
    code, lines = code_lines(compile(source, '<source>', 'exec', dont_inherit=True)), {}
    for _, start, end, runs in sorted(spans, reverse=True):
        for line in range(start, end + 1):
            lines[line] = range(start, end + 1) if runs and code & set(range(start, end + 1)) else ()
    return lines

def deletion(source, lines, after):
    # Whoever reaches a removed line runs the statement before it, the next one, or a header of the blocks
    # that end there (the removed line may close a branch, or be the whole branch).
    text = source.splitlines()
    group = set(next((lines[n] for n in range(after + 1, len(text) + 1) if lines.get(n)), ()))
    while after and (not text[after - 1].strip() or text[after - 1].strip().startswith(b'#')):
        after -= 1
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    nodes = sorted((n for n in ast.walk(ast.parse(source)) if isinstance(n, (ast.stmt, ast.ExceptHandler))
                    and first(n) <= after <= n.end_lineno), key=lambda n: (n.end_lineno - first(n), -n.col_offset))
    for index, node in enumerate(nodes):
        # The header of a function runs at import: it counts only inside another function.
        if isinstance(node, functions + (ast.ClassDef,)) and (
                after < node.end_lineno or not any(isinstance(n, functions) for n in nodes[index + 1:])):
            break
        group |= set(lines.get(first(node)) or ())
    return group

if len(sys.argv) == 2:
    top = subprocess.check_output(['git', 'rev-parse', '--show-toplevel']).decode('utf-8').rstrip('\r\n')
    changed, watched = [], {}
    for name, (added, removed) in data['files'].items():
        path = os.path.normcase(os.path.realpath(os.path.join(top, name)))
        with open(path, 'rb') as handle:
            source = handle.read()
        lines, text = statements(source), source.splitlines()
        groups = [lines.get(n, ()) for start, count in added for n in range(start, start + count)
                  if text[n - 1].strip() and not text[n - 1].strip().startswith(b'#')]
        groups += [deletion(source, lines, abs(after)) for after in removed]
        for group in filter(None, groups):
            changed.append([path, list(group)])
            watched.setdefault(path, set()).update(group)
    with open(os.path.join(folder, 'changed.json'), 'w', encoding='utf-8') as handle:
        json.dump(changed, handle)
    with open(os.path.join(folder, 'run.sh'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(data['shell'])
    for index, line in enumerate(data['checks']):
        run = os.path.join(folder, str(index))
        os.mkdir(run)
        for name, content in (('sitecustomize.py', data['tracer']), ('line', line + '\n'),
                              ('lines.json', json.dumps({p: sorted(n) for p, n in watched.items()}))):
            with open(os.path.join(run, name), 'w', encoding='utf-8', newline='\n') as handle:
                handle.write(content)
else:
    with open(os.path.join(folder, 'changed.json'), encoding='utf-8') as handle:
        changed = json.load(handle)
    paths = sorted({path for path, _ in changed})
    for run in sorted(glob.glob(os.path.join(glob.escape(folder), '[0-9]'))):
        started, ended, hits = 0, 0, set()
        for log in glob.glob(os.path.join(glob.escape(run), '*.log')):
            with open(log, encoding='ascii') as handle:
                for row in handle.read().splitlines():
                    started, ended = started + (row == 'S'), ended + (row == 'E')
                    if row[:1] == 'H':
                        _, path, line = row.split()
                        hits.add((paths[int(path)], int(line)))
        with open(os.path.join(run, 'status')) as handle:
            status = handle.read().strip()
        with open(os.path.join(run, 'out'), encoding='utf-8', errors='replace') as handle:
            output = handle.read()[-2000:].replace('[kairos-lines', '[')
        print('[kairos-lines-run] status=' + status + '\n' + output)
        executed = sum(any((path, line) in hits for line in lines) for path, lines in changed)
        print('[kairos-lines] processes=%d complete=%d executed=%d/%s files=%d' % (
            started, ended, executed, sys.argv[2], len(paths)) if changed else
            '[kairos-lines] not measured: no changed line holds code')
'''
# Everything the client needs travels in one compressed argument; the program stays in the folder for the count.
_LOAD = ('import base64, json, os, sys, zlib\n'
         'data = json.loads(zlib.decompress(base64.b85decode(sys.argv.pop())).decode("utf-8"))\n'
         'open(os.path.join(sys.argv[1], "client.py"), "w", encoding="utf-8").write(data["client"])\n'
         'exec(data["client"])')


def changed_python_lines(diff: str, history: list[dict[str, Any]]) -> dict[str, tuple[list[list[int]], list[int]]]:
    """Per delivered ``.py`` source: added [start, count] ranges and the lines pure deletions follow.

    A replacement that also drops a branch (`else:`) follows a line too, negative: it is no line more to count.

    Test files, the worker's own scripts and the engine's probe are not delivered source. Empty when
    there is none, when the diff cannot be read whole, or when it also delivers a source that is not
    Python text (template, C, binary, removed or renamed file): the fix may be there.
    """
    from kairos.core.proof_runs import _all_targets, _proof_path
    from kairos.extensions.observability.dedalo_esecuzioni import e_sonda_del_motore

    if len(diff) >= _DIFF_CEILING:
        return {}
    targets = _all_targets(history)
    files: dict[str, tuple[list[list[int]], list[int]]] = {}

    def outside(name: str) -> bool:
        return bool(_NOT_EXECUTED_FILE.search(name) or _proof_path(name, targets) or e_sonda_del_motore(name))

    path, old_path, left, start, branches = '', '', [0, 0], 0, 0
    unread = False  # A file header whose content is not shown yet: binary, renamed, emptied.
    # Not splitlines(): a form feed inside a source line is not a new diff row.
    for row in diff.split('\n'):
        if any(left) and row[:1] in ('-', '+'):
            left[row[0] == '+'] -= 1
            branches += bool(_BRANCH.match(row, 1)) * (1 if row[0] == '-' else -1)
            if path and start and branches > 0 and not any(left):
                files[path][1].append(-start)
            if min(left) < 0:
                return {}
        elif row.startswith('\\'):
            continue
        elif any(left):
            return {}  # A clipped hunk.
        elif row.startswith('diff --git '):
            if unread:
                return {}
            unread = not outside(row.rstrip('\r').rsplit(' b/', 1)[-1])
        elif row.startswith('rename to ') and unread:
            return {}
        elif row.startswith('--- '):
            old_path = row[4:].rstrip('\t\r')
        elif row.startswith('+++ '):
            target = row[4:].rstrip('\t\r')
            if target.startswith('"'):
                return {}  # Git quoted the name: the file is not identified.
            unread, path = False, target[2:] if target.startswith('b/') and target.endswith('.py') else ''
            if not path and not outside((old_path if target == '/dev/null' else target)[2:]):
                return {}
            if path and (_proof_path(path, targets) or e_sonda_del_motore(path)):
                path = ''
        elif hunk := re.match(r'@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@', row):
            old, start, new = int(hunk[1] or 1), int(hunk[2]), int(hunk[3] or 1)
            left, branches = [old, new], 0
            if path:
                added, removed = files.setdefault(path, ([], []))
                if new:
                    added.append([start, new])
                    start -= 1
                else:
                    removed.append(start)
                    start = 0
    return {} if any(left) or unread else files


def _check_line(record: dict[str, Any], history: list[dict[str, Any]]) -> str:
    """The recorded check as a line to run again in its own directory, or '' when it must not be."""
    from kairos.core.proof_runs import _python, edit_paths
    from kairos.core.verifica_completamento import (
        _recorded_arguments, _running_line, _shell_segments, _unwrap, recorded_command)

    command, arguments = recorded_command(record), _recorded_arguments(record)
    line = _running_line(command)
    segments = [argv for raw in _shell_segments(line) or [] if (argv := _unwrap(raw))]
    programs = [re.split(r'[/\\]', argv[0])[-1].lower().removesuffix('.exe') for argv in segments]
    if (not any(_python(argv) or program in ('pytest', 'py.test', 'bash', 'sh')
                for argv, program in zip(segments, programs))
            or any(program in ('submit', 'finish', 'git') for program in programs)
            # An isolated interpreter never loads the tracer.
            or any(_python(argv) and _isolated(argv) for argv in segments)
            or edit_paths([*history, {**record, 'argomenti': {'command': line}}])[-1] is not None):
        return ''
    directories = [str(arguments.get('cwd') or arguments.get('workdir') or '')]
    if line != command:
        for argv in _shell_segments(command) or []:
            if argv[:1] != ['cd'] or len(argv) != 2:
                break
            directories.append(argv[1])
    if '\n' not in line:
        # An assignment on the line would replace the tracer's PYTHONPATH: it is put in front of the value.
        line = re.sub(r'(^|\s)PYTHONPATH=', r'\1PYTHONPATH="$_k_pp"', line)
    return ''.join(f'cd -- {shlex.quote(d)} && ' for d in directories if d) + line


def _isolated(argv: list[str]) -> bool:
    for argument in argv[1:]:
        if not argument.startswith('-') or argument in ('-c', '-m', '-'):
            return False
        if re.fullmatch(r'-[A-Za-z]*[IES][A-Za-z]*', argument):
            return True
    return False


def offered_checks(history: list[dict[str, Any]], cited: Collection[str] = ()) -> dict[str, tuple[str, str]]:
    """Check -> (command shown, line to run): the ones the delivery rests on, most recent first.

    The line is '' for a check that ran code and must not be run again: it proves something the engine cannot measure.

    ``cited``: the checks a DONE names as proof. They count without a red run before the fix and with an
    unknown outcome (a script that only prints PASS): which lines ran does not depend on it.
    """
    from kairos.core.proof_runs import (
        _check_command, _not_executed, _passed, reproduction_pair, requirement_proof_facts)
    from kairos.core.verifica_completamento import _executed, _ran_code, _request_text, _running_line, recorded_command

    pair = reproduction_pair(history)
    green = {_check_command(command) for command in pair['passing_after_last_edit']}
    red_first = {proof['step'] for proof in requirement_proof_facts(_request_text(), history)['proofs']
                 if proof['red_before_fix']}
    found: dict[str, tuple[str, str]] = {}
    last = pair['last_source_edit']
    # The last edit itself counts when cited: a proof that writes a file, or the fix and its run in one command.
    for step in range(len(history), max(last, 1) - 1, -1):
        record = history[step - 1]
        command = recorded_command(record)
        if _not_executed(record) or not _executed(command):
            continue
        key = _check_command(command)
        if (found.get(key, ('', ''))[1]
                or key not in cited and (step == last or key not in green and step not in red_first)
                or _passed(record) is False):
            continue
        line = _check_line(record, history[:step])
        if line or _ran_code(record):
            found[key] = (' '.join(_running_line(command).split())[:_COMMAND_CHARS], line)
    return found


# Sourced by the client's shell: each check with the tracer in front of PYTHONPATH.
_RUN_CHECKS = (
    "_k_sep=:\n_k_old=\"${PYTHONPATH-}\"\n"
    # A native Windows Python splits PYTHONPATH on ';' and knows no /c/... path.
    "case \"$(uname -s)\" in MINGW*|MSYS*|CYGWIN*) _k_sep=';'\n"
    "case \"$_k_old\" in ''|*';'*|*'\\'*|?:/*) ;; *) _k_old=\"$(cygpath -wp \"$_k_old\")\";; esac;; esac\n"
    # The status of `check | tail` is the check's.
    'if command -v bash >/dev/null 2>&1; then set -- bash -o pipefail; else set -- sh; fi\n'
    f'if command -v timeout >/dev/null 2>&1; then set -- timeout {_SECONDS} "$@"; fi\n'
    'for _k_run in "$_k_tmp"/[0-9]; do\n'
    '( _k_pp="$(_k_native "$_k_run")$_k_sep"\n'
    'PYTHONPATH="${_k_pp%"$_k_sep"}${_k_old:+$_k_sep$_k_old}"\n'
    'PYTHONDONTWRITEBYTECODE=1\nexport _k_pp PYTHONPATH PYTHONDONTWRITEBYTECODE\n'
    '"$@" "$_k_run/line" </dev/null >"$_k_run/out" 2>&1 )\n'
    'echo $? > "$_k_run/status"\ndone\n')


def _compact(program: str) -> str:
    """The program without comments and with one space per indent: a Windows client limits the command length."""
    rows = [row for row in program.split('\n') if row.strip() and not row.lstrip().startswith('#')]
    return '\n'.join(' ' * ((len(row) - len(row.lstrip())) // 4) + row.lstrip() for row in rows)


def _probe(files: dict[str, tuple[list[list[int]], list[int]]], total: int, lines: list[str]) -> str:
    from kairos.extensions.daimones.core.ciclope.completion_locations import CLIENT_PYTHON

    bundle = json.dumps({'files': files, 'checks': lines, 'client': _compact(_CLIENT), 'tracer': _compact(_TRACER),
                         'shell': _RUN_CHECKS})
    # No '/', ':' or quote in base85: MSYS rewrites arguments that look like paths.
    packed = shlex.quote(base64.b85encode(zlib.compress(bundle.encode('utf-8'), 9)).decode('ascii'))
    return (
        '(\n_k_tmp="$(mktemp -d "${TMPDIR:-/tmp}/kairos-lines.XXXXXX")" || exit 0\n'
        "trap 'rm -rf \"$_k_tmp\"' 0\n"
        'trap "exit 130" INT\ntrap "exit 143" TERM\ntrap "exit 129" HUP\n'
        'case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) _k_native() { cygpath -w "$1"; };; '
        "*) _k_native() { printf '%s' \"$1\"; };; esac\n"
        '_k_dir="$(_k_native "$_k_tmp")"\n'
        + CLIENT_PYTHON + ' -c ' + shlex.quote(_LOAD) + ' "$_k_dir" ' + packed + ' || exit 0\n'
        '. "$_k_tmp/run.sh"\n'
        + CLIENT_PYTHON + f' "$_k_dir/client.py" "$_k_dir" {total}\n) 2>/dev/null\n:')


def _read(output: str, commands: list[str]) -> list[bool | None]:
    """One result per check, in order; a check that did not pass again measures nothing."""
    from kairos.core.proof_runs import _passed

    results: list[bool | None] = []
    start = 0
    for command, match in zip(commands, _RESULT.finditer(output)):
        run, start = output[start:match.start()], match.end()
        status = _RUN.search(run)
        code = int(status[1]) if status else 0
        text = run[status.end():] if status else run
        started, ended, executed = (int(n or 0) for n in match.groups())
        same = not re.search(r'(?i)\bno tests ran\b|\bcollected 0 items\b', text) and _passed(
            {'argomenti': {'command': command}, 'esito': text, 'exit_code': code}) is not False
        results.append(True if executed else False if started and ended == started and same else None)
    return results + [None] * (len(commands) - len(results))


def _fed_by_the_shell(line: str, files: list[str]) -> bool:
    """`python repro.py < pkg/mod.py`: the interpreter gets the source without opening its file."""
    first = line.split('\n', 1)[0]
    return bool(re.search(r'[|<`]|\$\(', first)) and any(name.rsplit('/', 1)[-1] in first for name in files)


def _measure(history: list[dict[str, Any]]) -> tuple[str, str, set[str]]:
    """(fact, revision of the delivered source, blind checks); ('', '', set()) without the fact.

    Measured once per check and diff: the diff also holds the worker's scripts, which the refusal ignores.
    """
    from kairos.core import client_tools
    from kairos.core.router_engine import _client_probe
    from kairos.core.verifica_completamento import delivery_diff
    from kairos.extensions.daimones.core.ciclope.completion_locations import _ARGUMENT_LIMIT, client_command_limit

    nothing: tuple[str, str, set[str]] = ('', '', set())
    bridge = client_tools.active()
    if bridge is None:
        return nothing
    state = bridge.completion_state
    checks = offered_checks(history, state.get('cited_checks', set()))
    lines = [line for _, line in checks.values()]
    # A check that cannot be measured may be the one that runs the changed lines: no probe can state the fact.
    if not lines or '' in lines:
        return nothing
    diff = delivery_diff()[0]
    files = changed_python_lines(diff, history)
    if not files:
        return nothing
    total = sum(sum(count for _, count in added) + sum(after >= 0 for after in removed) for added, removed in files.values())
    revision = hashlib.sha256(diff.encode('utf-8', 'surrogatepass')).hexdigest()
    known = state.setdefault('righe_eseguite', {})

    def unmeasured() -> list[str]:
        return [line for line in lines if (line, revision) not in known]

    def all_blind() -> bool:
        return all(known.get((line, revision), False) is False for line in lines)

    # Two at a time until one check settles it, within the cap for the whole job.
    while (batch := unmeasured()[:_CHECKS]) and all_blind() and (
            state.get('changed_line_probes', 0) < CHANGED_LINE_PROBES_CAP):
        probe = _probe(files, total, batch)
        output = None
        if len(probe) + _STAT_ROOM <= (client_command_limit(bridge) or _ARGUMENT_LIMIT):
            state['diff_probe_measure'] = client_tools._command_key(bridge)
            try:
                output = _client_probe(probe)
            finally:
                state.pop('diff_probe_measure', None)
        if output is not None:
            state['changed_line_probes'] = state.get('changed_line_probes', 0) + 1
        for line, result in zip(batch, _read(output or '', batch)):
            known[line, revision] = None if result is False and _fed_by_the_shell(line, list(files)) else result
    blind = {key for key, (_, line) in checks.items() if known.get((line, revision)) is False}
    if not blind or not all_blind():
        return nothing
    # The cap is no proof: what was left out is stated, never taken for a run of the changed lines.
    left = len(unmeasured())
    incomplete = (f' {left} more offered check(s) were not measured, the budget is spent. '
                  'A run that calls the changed code itself proves the change.' if left else '')
    blocks = ('\n' + diff).split('\ndiff --git ')
    source = hashlib.sha256('\n'.join(
        block for block in blocks if block.split('\n', 1)[0].rstrip('\r').rsplit(' b/', 1)[-1] in files
    ).encode('utf-8', 'surrogatepass')).hexdigest()
    names = list(files)
    listed = ', '.join(names[:_FILES_SHOWN]) + (f' and {len(names) - _FILES_SHOWN} more' if len(names) > _FILES_SHOWN else '')
    # Sorted: running one of two checks again changes their order, not the evidence.
    shown = '; '.join(sorted(f"'{checks[key][0]}'" for key in blind))
    return (f'[engine fact] the check(s) offered as proof ran on the current files and executed 0 of the {total} '
            f'changed lines ({listed}): {shown}.{incomplete}', source, blind)


def unexecuted_change_fact(history: list[dict[str, Any]]) -> str:
    """The fact that no offered check executes a changed line; else ''."""
    return _measure(history)[0]


def unexecuted_change_refusal(history: list[dict[str, Any]], reply: str = '') -> str:
    """The same fact, only when it rests on a check that did not exist at the last refusal of this revision.

    The checks ``reply`` cites are remembered: the next judge reads the fact before it cites anything.
    """
    from kairos.core import client_tools
    from kairos.core.proof_runs import _check_command
    from kairos.core.verifica_completamento import cited_results, recorded_command

    bridge = client_tools.active()
    if bridge is None:
        return ''
    cited = bridge.completion_state.setdefault('cited_checks', set())
    cited.update(_check_command(recorded_command(record)) for record in cited_results(reply, history))
    fact, revision, blind = _measure(history)
    if not fact:
        return ''
    refused = bridge.completion_state.setdefault('blind_checks_refused', {}).setdefault(revision, set())
    new = blind - refused
    refused.update(offered_checks(history, cited))
    return fact if new else ''
