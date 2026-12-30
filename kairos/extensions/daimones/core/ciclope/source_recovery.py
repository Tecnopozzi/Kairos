"""Mechanical source recovery for an unattended client's repeated blocked verdicts."""
from __future__ import annotations

import json
import re
import shlex
import posixpath
from typing import Any

from kairos.core import client_tools, guardia_uscita
from kairos.core.ciclo import CAMBIA_STRADA, Verdetto
from kairos.extensions.daimones.core.ciclope.completion_locations import CLIENT_PYTHON

_EXTENSIONS = r'pyi?|[cm]?jsx?|tsx?|rs|go|java|kt|rb|php|cs|c|h|cpp|hpp|cc|swift|scala|sh|vue|svelte'
_PROGRAMS = r'exe|bat|cmd|com'
# Prose words that follow a path rather than continue a folder name.
_JOINING = (r'(?!(?:and|or|but|to|into|in|on|onto|from|with|at|as|by|for|of|via|using|is|are|was|has|the|then|when|'
            r'where|while|because|so|if|this|that|which)\b)')


def _source_pattern(shell: bool) -> re.Pattern[str]:
    """Absolute Windows paths (drive or UNC) read whole, then any other literal source name.

    A quoted path runs to its closing quote. Unquoted, a folder may contain spaces: in a shell command
    only escaped ones, because a bare space separates two arguments there.
    """
    opening = r"""(?<![^\s"'`(\[=,])"""
    drive = r'(?<![\w/.-])[A-Za-z]:'
    roots = {r'\\': rf'(?:{drive}\\+|{opening}\\{{2,}}(?:[?.]\\+UNC\\+)?[\w.~@+-]+\\+)',
             '/': rf'(?:{drive}/+|{opening}//[\w.~@+-]+/+)'}
    either = '|'.join(roots.values())
    patterns = [rf'(?<={quote})(?:{either})(?:(?!\.(?:{_PROGRAMS})\s)[^{quote}":*?<>|\r\n])+\.(?:{_EXTENSIONS})\b'
                rf'(?=(?::\d+)*\\*{quote})' for quote in '"\'`']
    word = rf'(?![\w.~@+-]*\.(?:{_PROGRAMS}|{_EXTENSIONS})\\? )[\w.~@+][\w.~@+-]*'
    space = r'\\ ' if shell else ' ' + _JOINING
    for separator, root in roots.items():
        spaced = rf'{word}(?:{space}(?:{word}|\\?\([\w ]+\\?\)|-(?=\\? )))+{separator}+'
        patterns.append(rf'{root}(?:{spaced}|[\w.~@+-]+[\\/]+)*[\w.~@+-]+\.(?:{_EXTENSIONS})\b')
    patterns.append(rf'(?<![\w/.-])(?:[A-Za-z]:(?=/))?[\w./-]+\.(?:{_EXTENSIONS})\b')
    return re.compile('|'.join(patterns))


_SOURCE = _source_pattern(shell=False)
_SHELL_SOURCE = _source_pattern(shell=True)
_EDIT = re.compile(r'\b(?:edit|write|refactor|modify|change|implement|fix|update|patch|replace)\b', re.I)
_CONTINUE = re.compile(r'^\s*(?:please\s+)?(?:you\s+(?:(?:should|must|can)\s+)?)?'
                       r'(?:keep\b|continue\b|proceed\b|carry\s+on\b|retry\b|try\s+again\b)', re.I)


_URL = re.compile(r'\b[a-z][a-z0-9+.-]*://[^\s)>\]"\'`]+', re.I)


def continues_work(stop: str) -> bool:
    """Reject positive continuation instructions in the prohibition field."""
    return bool(_CONTINUE.search(stop))


def _forward_slashes(path: str) -> str:
    """One spelling for Windows paths: single forward slashes, a UNC path keeps its leading two."""
    unc = path.startswith('\\\\')
    path = re.sub(r'\\+', '/', path)
    # The long-path prefix (\\?\C:\x, \\?\UNC\server\x) adds nothing to the name.
    return re.sub(r'^//[?.]/(UNC/)?', lambda m: '//' if m[1] else '', '/' + path if unc else path)


def named_sources(text: str, *, shell: bool = False) -> list[str]:
    """Extract literal source filenames without consulting the engine host's files.

    Windows absolute paths come back with forward slashes, also when quoted with doubled backslashes.
    Limits, for unquoted Windows paths in prose: a file name with spaces is cut to its last word, and
    prose between a folder and a later relative path can be read as part of the folder name.
    """
    names = (_SHELL_SOURCE if shell else _SOURCE).findall(text)
    return sorted({_forward_slashes(re.sub(r'\\([ ()])', r'\1', name) if shell else name) for name in names})


# Folders of installed or generated files: uncommitted there, a file is not the project's work.
_INSTALLED = r'(?:^|/)(?:site-packages|dist-packages|node_modules|\.venv|__pycache__)/'
# Outside the repository, a file already there is someone else's, unless it is in a temporary folder.
_TEMPORARY = r'(?i)(?:^|/)te?mp/'
_OUTSIDE = '>'  # Marks a diff target outside the repository.

# Executed on the client's filesystem, never on the engine host. No writes or imports
# of the target package: even a broken installation can supply its working-tree diff.
# '*/name' measures every file with that name, new ones too, '*' every change of the project.
# '>path' measures a file outside the repository: Git Bash's /tmp is the user's temporary folder.
_DIFF_PROBE = r'''
import hashlib, json, os, pathlib, re, subprocess, sys, tempfile
try:
    root = pathlib.Path(subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], stderr=subprocess.DEVNULL).decode().strip())
    names = subprocess.check_output(['git', '-C', str(root), 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], stderr=subprocess.DEVNULL).decode().split('\0')
    result = {}
    for target in json.loads(sys.argv[1]):
        if target.startswith('>'):
            name = re.sub(r'^/([A-Za-z])/', r'\1:/', target[1:]) if os.name == 'nt' else target[1:]
            places = [root / name]
            if os.name == 'nt' and name.startswith('/tmp/'):
                places.append(pathlib.Path(tempfile.gettempdir()) / name[5:])
            try:
                found = b''.join(b'file\0' + place.read_bytes() for place in places if place.is_file())
                result[target] = hashlib.sha256(found).hexdigest() if found else ''
            except OSError:
                result[target] = None
            continue
        if target.startswith('*'):
            changes = ['git', '-C', str(root), 'diff', 'HEAD', '--no-renames']
            diff = subprocess.check_output(changes + ['--binary', '--diff-filter=a', '--', ':(glob)*' + target], stderr=subprocess.DEVNULL)
            added = subprocess.check_output(changes + ['--name-only', '--diff-filter=A', '-z'], stderr=subprocess.DEVNULL).decode().split('\0')
            added += subprocess.check_output(['git', '-C', str(root), 'ls-files', '--others', '--exclude-standard', '-z'], stderr=subprocess.DEVNULL).decode().split('\0')
            for name in sorted(set(added)):
                if name and ('/' + name).endswith(target[1:]) and not re.search(sys.argv[2], name) and (root / name).is_file():
                    diff += b'new file\0' + name.encode() + b'\0' + (root / name).read_bytes()
            result[target] = hashlib.sha256(diff).hexdigest() if diff else ''
            continue
        path = pathlib.Path(target)
        if path.is_absolute():
            target_path = path.relative_to(root).as_posix()
        else:
            target_path = target.removeprefix('./')
        matches = [target_path] if target_path in names else sorted(set(n for n in names if n.endswith('/' + target_path) and not re.search(sys.argv[2], n)))
        if len(matches) > 1:
            result[target] = None
            continue
        name = matches[0] if matches else target_path
        diff = subprocess.check_output(['git', '-C', str(root), 'diff', 'HEAD', '--binary', '--', name], stderr=subprocess.DEVNULL)
        tracked = subprocess.run(['git', '-C', str(root), 'ls-files', '--error-unmatch', '--', name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        if not tracked and (root / name).is_file():
            diff = b'new file\0' + (root / name).read_bytes()
        result[target] = hashlib.sha256(diff).hexdigest() if diff else ''
    print('source-recovery-diff: ' + json.dumps(result))
except (OSError, ValueError, subprocess.SubprocessError):
    print('source-recovery-diff: null')
'''


# Same client-side rules. HEAD, not the index: an example the worker saved and staged is not a source of
# the project. Each target gives [repository path, in HEAD], [name, null] when several files have that name,
# or null when outside the repository.
_LOOKUP_PROBE = r'''
import json, os, pathlib, posixpath, re, subprocess, sys
try:
    root = pathlib.Path(subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], stderr=subprocess.DEVNULL).decode().strip())
    names = set(subprocess.check_output(['git', '-C', str(root), 'ls-tree', '-r', '-z', '--name-only', '--full-tree', 'HEAD'], stderr=subprocess.DEVNULL).decode('utf-8', 'surrogateescape').split('\0')) - {''}
    result = {}
    for target in json.loads(sys.argv[1]):
        result[target] = None
        # Git Bash also writes C:/x as /c/x, which Windows Python does not read as a drive.
        name = re.sub(r'^/([A-Za-z])/', r'\1:/', target) if os.name == 'nt' else target
        if re.match(r'/|[A-Za-z]:/', name):
            path = pathlib.Path(name)
            # Resolving a UNC name would contact the server it mentions: compare its text only.
            network = os.name == 'nt' and name.startswith('//')
            for candidate in (path,) if network else (path, path.parent.resolve() / path.name):
                try:
                    name = posixpath.normpath(candidate.relative_to(root).as_posix())
                except ValueError:
                    continue
                if not name.startswith('../'):
                    result[target] = [name, name in names]
                break
            continue
        name = posixpath.normpath(name)
        if name.startswith('../'):
            continue
        matches = [n for n in names if n == name or n.endswith('/' + name)]
        if '/' in name and name in names:
            matches = [name]
        result[target] = [name, None] if len(matches) > 1 else [matches[0], True] if matches else [name, False]
    print('source-recovery-lookup: ' + json.dumps(result))
except (OSError, ValueError, subprocess.SubprocessError):
    print('source-recovery-lookup: null')
'''


def _lookup(names: list[str]) -> dict[str, list[Any] | None] | None:
    """Where the client's repository has each name; None when it cannot be measured.

    Limit: a client without a POSIX shell (PowerShell, cmd) gets no probe, so nothing is measured there.
    Git Bash started by a native Windows program cuts a command at 8191 characters: a request with very
    many names is unmeasured there.
    Consequence: request_sources() then falls back to the request's literal names. Only absolute paths
    outside the repository are dropped: relative examples still count (the client shell command-length limit).
    """
    from kairos.core.router_engine import _client_probe

    known = client_tools.active().completion_state.setdefault('source_lookup', {})
    missing = sorted(set(names) - known.keys())
    if missing:
        output = _client_probe(CLIENT_PYTHON + ' -c ' + shlex.quote(_LOOKUP_PROBE)
                               + ' ' + shlex.quote(json.dumps(missing)))
        match = re.search(r'(?m)^source-recovery-lookup: (?=\{)', str(output))
        try:
            data = json.JSONDecoder().raw_decode(str(output), match.end())[0] if match else {}
        except ValueError:
            data = {}
        if not all(name in data for name in missing):
            return None
        known.update(data)
    return {name: known[name] for name in names}


def _request_text() -> str:
    return guardia_uscita.stato_estensioni().get('literal_request', '')


def _request_names() -> list[str]:
    return named_sources(_URL.sub(' ', _request_text()))


def _literal_sources(names: list[str]) -> list[str]:
    """The names an unmeasured client leaves standing: all but absolute paths outside its repository.

    Limit: paths are compared as text, so a repository reached through a link or a short name reads as outside.
    """
    bridge = client_tools.active()
    if not any(re.match(r'/|[A-Za-z]:/', name) for name in names):
        return names
    root = bridge.completion_state.get('source_recovery_root')
    key = client_tools._command_key(bridge)
    if not root and key:
        # A plain git command runs in any shell: _client_probe would send PowerShell and cmd nothing.
        tool = bridge.terminal_contract[0] if bridge.terminal_contract else next(
            t['function']['name'] for t in bridge.tools
            if key in (t['function'].get('parameters', {}).get('properties') or {}))
        root = bridge.call(tool, {**bridge.last_arguments.get(tool, {}), key: 'git rev-parse --show-toplevel'},
                           observation=True)
    # The path alone, without the client's own lines. An error ("/bin/sh: git: not found") is no root:
    # an unknown root never makes a name foreign.
    line = re.search(r'(?m)^(?:[A-Za-z]:)?/[^:\r\n]*(?=\r?$)', str(root or ''))
    root = bridge.completion_state['source_recovery_root'] = line[0].strip() if line else ''
    # Under a POSIX root a drive path is foreign too, unless the root is a drive itself (/c/repo).
    posix = re.match(r'/(?![A-Za-z]/)', root)
    return [name for name in names if not _outside_repository(bridge, name)
            and not (posix and re.match(r'[A-Za-z]:/', name))]


def request_sources() -> list[str]:
    """Repository paths of the project sources the request names.

    A request also carries tracebacks, examples to save and links: only a name leading to one
    committed file is a source to edit. Unmeasured, the literal names stand, except foreign absolute paths.
    """
    state = client_tools.active().completion_state
    names = _request_names()
    cached = state.get('ciclope_request_sources')
    if cached is None or cached[0] != names:  # A failure is kept too: this runs before every worker command.
        found = _lookup(names) if names else {}
        cached = (names, _literal_sources(names) if found is None else
                  sorted({entry[0] for entry in found.values() if entry and entry[1]}))
        state['ciclope_request_sources'] = cached
    return cached[1]


def _order_targets(attempt: str) -> tuple[list[str], bool]:
    """Files whose diff proves the order, and whether one of them is enough.

    Only files the worker can actually change: an installed copy of a dependency is not one.
    """
    named = named_sources(_URL.sub(' ', attempt))
    request_names = _request_names()
    found = _lookup(named + request_names) if named else {}
    if found is None:  # Without a measurement the judge's own names stay unproved.
        return named, False
    found = {name: None if entry and entry[1] is False and re.search(_INSTALLED, entry[0]) else entry
             for name, entry in found.items()}
    requested = request_sources()
    # The request's files that do not exist yet: examples, or files to create.
    pending = {entry[0] for name in request_names if (entry := found.get(name)) and entry[1] is False}

    def shortens(name: str, path: str) -> bool:
        return ('/' + path).endswith('/' + posixpath.normpath(name))

    def pending_file(name: str) -> bool:
        """The judge may shorten the name of a missing file until it matches committed namesakes."""
        path, committed = found[name] or (name, False)
        if committed and (path in requested or ('/' in name and path == name)):
            return False
        return any(shortens(name if committed else path, target) for target in pending)

    unproved = {name for name in named if pending_file(name)}
    entries = [found[name] for name in named if found[name] and name not in unproved]
    sources = sorted({path for path, committed in entries if committed})
    if sources:
        return [path for path in sources if path in requested] or sources, False
    # A file the judge asks to create counts, unless the request mentions it, even inside a foreign path or link.
    absent = {path for path, committed in entries if committed is False}
    mentioned = named_sources(_request_text())
    created = sorted(path for path in absent if not any(('/' + name).endswith('/' + path) for name in mentioned))
    if created:
        return created, False
    ambiguous = {name for name in named if found[name] and found[name][1] is None}
    meant = [path for path in requested if any(shortens(name, path) for name in ambiguous - unproved)]
    if meant:
        return meant, False
    # A script to write outside the repository, never an installed copy. A UNC name would contact its server.
    outside = {_OUTSIDE + name for name in named if found[name] is None and re.match(r'/(?!/)|[A-Za-z]:/|\.\./', name)
               and not re.search(_INSTALLED, name)}
    if unproved or ambiguous:
        # The missing file of the request or a committed namesake: the name alone does not tell which one.
        # Without a namesake it may be an example beside the real work, so any change of the project counts.
        namesakes = {'*/' + posixpath.normpath(name) for name in unproved | ambiguous
                     if found[name] and found[name][1] is not False}
        files = {path for path in pending if any(shortens(name, path) for name in unproved)}
        return sorted(files | outside | (namesakes or {'*'})), True
    # Names that lead to no file of the repository: still, doing nothing does not execute the order.
    return sorted(outside) + (requested or (['*'] if named else [])), False


def source_diff(paths: list[str]) -> dict[str, str | None] | None:
    """Measure through an unambiguous client command tool; unavailable is not proof."""
    bridge = client_tools.active()
    if bridge is None or not paths:
        return None
    from kairos.core.router_engine import _client_probe

    # The command and its stat are measured together on the client filesystem. That stat says nothing
    # about files outside the repository: they are measured every time.
    probe = _client_probe if any(p.startswith(_OUTSIDE) for p in paths) else client_tools.cached_diff_probe
    output = probe(CLIENT_PYTHON + ' -c ' + shlex.quote(_DIFF_PROBE)
                         + ' ' + shlex.quote(json.dumps(paths)) + ' ' + shlex.quote(_INSTALLED))
    match = re.search(r'(?m)^source-recovery-diff: (.+)$', str(output))
    if not match:
        return None
    try:
        data = json.loads(match[1])
    except ValueError:
        return None
    return data if isinstance(data, dict) and all(k in data for k in paths) else None


def capture_order(state: dict[str, Any], attempt: str) -> None:
    """Only source-editing orders require a new diff, relative to their issue time."""
    state.pop('ciclope_source_paths', None)
    state.pop('ciclope_source_diff', None)
    state.pop('ciclope_source_any', None)
    if client_tools.active() is None or not _EDIT.search(attempt):
        return
    paths, one_is_enough = _order_targets(attempt)
    if paths:
        before = source_diff(paths)
        state['ciclope_source_any'] = one_is_enough
        state['ciclope_source_paths'] = [p for p in paths if not (
            p.startswith(_OUTSIDE) and before and before[p] and not re.search(_TEMPORARY, p))]
        state['ciclope_source_diff'] = before


def has_new_diff(state: dict[str, Any]) -> bool:
    """The targets (one of them, when alternatives) need a nonempty diff different from the order baseline.

    A file the order asks to write outside the repository is always enough.
    """
    paths = state.get('ciclope_source_paths')
    if not paths:
        return True
    before = state.get('ciclope_source_diff')
    after = source_diff(paths)
    if before is None or after is None:
        return False
    changed = {p for p in paths if after.get(p) and before.get(p) is not None and after[p] != before[p]}
    enough = any if state.get('ciclope_source_any') else all
    return any(p.startswith(_OUTSIDE) for p in changed) or enough(
        p in changed for p in paths if not p.startswith(_OUTSIDE))


def blocked_course(state: dict[str, Any], verdict: Verdetto) -> Verdetto:
    """The second consecutive blocked verdict fixes the course regardless of the judge's prose."""
    bridge = client_tools.active()
    if bridge is None:
        return verdict
    recovery = bridge.completion_state
    if verdict.uscita != 'blocked':
        recovery['ciclope_blocked_count'] = 0
        return verdict
    recovery['ciclope_blocked_count'] = recovery.get('ciclope_blocked_count', 0) + 1
    if recovery['ciclope_blocked_count'] < 2:
        return verdict
    paths = request_sources()
    recovery['ciclope_source_recovery'] = True
    # Red runs before the course change are the environment work it forbids rerunning.
    recovery.setdefault('red_evidence_floor', len(recovery.get('completion_history', [])))
    instruction = (f"Edit {', '.join(paths)} to implement the original request." if paths
                   else 'Edit the source files that implement the original request.')
    return Verdetto(CAMBIA_STRADA, 'Repeated blocked verdicts in an unattended client run.',
        riferimenti=(len(state['storia_chiamate']),),
        stop='Stop environment work: dependency installation, builds, downloads and dependency stub generation.',
        attempt=f'{instruction} Verify with what runs: static reading, '
                'isolated import of the touched module, or python -c on pure functions. '
                'Report verification limits honestly.')


_REFUSAL_LIMIT = 3

# POSIX sh. Delivery includes untracked, non-ignored files: a diff without them hides a new
# module or test from the judge, which then cannot see the delivered work.
_ROOT_SUBSHELL = '( _k_top="$(git rev-parse --show-toplevel 2>/dev/null)" && cd "$_k_top" && {})'
NEW_FILE_NAMES = _ROOT_SUBSHELL.format('git ls-files --others --exclude-standard')
NEW_FILES_DIFF = _ROOT_SUBSHELL.format(
    'git ls-files --others --exclude-standard | while IFS= read -r _k_f; do '
    'git diff --no-ext-diff --no-index -- /dev/null "$_k_f"; done')


def _recovery_refusal(bridge: Any, tool: str, arguments: dict[str, Any], message: str) -> str:
    """Keep refused actions as data and bound the recovery loop."""
    from kairos.core.router_engine import _client_probe
    from kairos.core.daimon import ferma_corsa

    refused = bridge.completion_state.setdefault('source_recovery_refusals', [])
    action = json.dumps({'tool': tool, 'arguments': arguments}, sort_keys=True)
    refused.append(action)
    if len(refused) >= _REFUSAL_LIMIT:
        diff = _client_probe('git diff HEAD --stat; ' + NEW_FILE_NAMES + ' | sed "s/^/ new file: /"; '
                             '{ git diff HEAD -- .; ' + NEW_FILES_DIFF + '; } | head -c 12000')
        evidence = ('Recovery stopped after repeated refused actions. Judge the existing diff and '
                    'verification limits against the original request.\nRefused actions (data):\n'
                    + '\n'.join(refused) + '\nCurrent diff:\n' + (diff or '(unavailable)'))
        guardia_uscita.stato_estensioni()['completion_review'] = {
            'reason': 'source_recovery_refusals', 'verdict': None, 'evidence': [],
            'referenced_results': [{'output': evidence}],
        }
        ferma_corsa(evidence)
    if refused.count(action) >= 2:
        message += '\nAlready refused actions (data):\n' + '\n'.join(dict.fromkeys(refused))
    return message


def _outside_repository(bridge: Any, path: str) -> bool:
    """Resolve client paths against its Git root, never the engine filesystem."""
    if not re.match(r'/|[A-Za-z]:[/\\]', path):
        return False
    from kairos.core.router_engine import _client_probe

    state = bridge.completion_state
    if 'source_recovery_root' not in state:
        state['source_recovery_root'] = (_client_probe('git rev-parse --show-toplevel') or '').strip()
    root = state['source_recovery_root']
    if re.match(r'[A-Za-z]:/|//', root):  # Windows client: Git Bash also writes C:/x as /c/x, and case is free
        root, path = root.lower(), re.sub(r'^/([a-z])/', r'\1:/', path.replace('\\', '/').lower())
        return not (posixpath.normpath(path) + '/').startswith(root.rstrip('/') + '/')
    return bool(root.startswith('/') and path.startswith('/') and posixpath.commonpath([root, posixpath.normpath(path)]) != root)


def blocked_environment(arguments: dict[str, Any], tool: str = '') -> str:
    """Refuse environment repair commands after recovery starts, before execution."""
    bridge = client_tools.active()
    if bridge is None or not bridge.completion_state.get('ciclope_source_recovery'):
        return ''
    from .ciclope_guard import writes_files

    command = str(arguments.get('command') or arguments.get('comando') or arguments.get('cmd') or '')
    refusal = ('NOT EXECUTED: repeated blocked verdicts stopped environment work. '
               'Edit the source files that implement the original request and use static reading, '
               'isolated imports or python -c on pure functions.')
    # With a real source to edit, the request's other files (to create, or ambiguous) are writable too.
    requested = request_sources() and request_sources() + _request_names()
    paths = named_sources(command, shell=True) + [
        _forward_slashes(str(arguments[k])) for k in ('path', 'file_path', 'file') if arguments.get(k)]
    if requested and writes_files(tool, {**arguments, 'command': command}) and any(
            not _outside_repository(bridge, p) and
            not any(p == q or p.endswith('/' + q) or q.endswith('/' + p) for q in requested) for p in paths):
        return _recovery_refusal(bridge, tool, arguments, refusal)
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=';&|\n')
        lexer.whitespace = ' \t\r'
        lexer.whitespace_split = True
        parts: list[list[str]] = [[]]
        for token in lexer:
            if set(token) <= set(';&|\n'):
                parts.append([])
            else:
                parts[-1].append(token)
    except ValueError:
        return ''
    for part in parts:
        words = [word.rsplit('/', 1)[-1] for word in part]
        if not words:
            continue
        environment = (words[0] in {'curl', 'wget', 'make', 'cmake', 'meson', 'ninja', 'protoc'}
            or words[0] in {'pip', 'pip3', 'uv', 'poetry', 'pdm', 'conda', 'npm', 'pnpm', 'yarn', 'apt', 'apt-get'}
               and any(w in {'install', 'sync', 'add', 'update', 'build'} for w in words[1:])
            or words[0].startswith('python') and ('pip' in words or 'build' in words or any(w.endswith('setup.py') for w in words)))
        if environment:
            return _recovery_refusal(bridge, tool, arguments, refusal)
    return ''
