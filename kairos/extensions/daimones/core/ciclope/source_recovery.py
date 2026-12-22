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

_SOURCE = re.compile(r'(?<![\w/.-])[\w./-]+\.(?:pyi?|[cm]?jsx?|tsx?|rs|go|java|kt|rb|php|cs|c|h|cpp|hpp|cc|swift|scala|sh|vue|svelte)\b')
_EDIT = re.compile(r'\b(?:edit|write|refactor|modify|change|implement|fix|update|patch|replace)\b', re.I)
_CONTINUE = re.compile(r'^\s*(?:please\s+)?(?:you\s+(?:(?:should|must|can)\s+)?)?'
                       r'(?:keep\b|continue\b|proceed\b|carry\s+on\b|retry\b|try\s+again\b)', re.I)


def continues_work(stop: str) -> bool:
    """Reject positive continuation instructions in the prohibition field."""
    return bool(_CONTINUE.search(stop))


def named_sources(text: str) -> list[str]:
    """Extract literal source filenames without consulting the engine host's files."""
    return sorted(set(_SOURCE.findall(text)))


# Executed on the client's filesystem, never on the engine host. No writes or imports
# of the target package: even a broken installation can supply its working-tree diff.
_DIFF_PROBE = r'''
import hashlib, json, pathlib, subprocess, sys
try:
    root = pathlib.Path(subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], stderr=subprocess.DEVNULL).decode().strip())
    names = subprocess.check_output(['git', '-C', str(root), 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], stderr=subprocess.DEVNULL).decode().split('\0')
    result = {}
    for target in json.loads(sys.argv[1]):
        path = pathlib.Path(target)
        if path.is_absolute():
            target_path = path.relative_to(root).as_posix()
        else:
            target_path = target.removeprefix('./')
        matches = sorted(set(n for n in names if n and (n == target_path or n.endswith('/' + target_path))))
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


def source_diff(paths: list[str]) -> dict[str, str | None] | None:
    """Measure through an unambiguous client command tool; unavailable is not proof."""
    bridge = client_tools.active()
    if bridge is None or not paths:
        return None
    # The command and its stat are measured together on the client filesystem.
    output = client_tools.cached_diff_probe(CLIENT_PYTHON + ' -c ' + shlex.quote(_DIFF_PROBE)
                         + ' ' + shlex.quote(json.dumps(paths)))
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
    if client_tools.active() is None or not _EDIT.search(attempt):
        return
    paths = named_sources(attempt)
    requested = named_sources(guardia_uscita.stato_estensioni().get('literal_request', ''))
    overlap = [p for p in requested if any(p == q or p.endswith('/' + q) or q.endswith('/' + p) for q in paths)]
    paths = overlap or paths or requested
    if paths:
        state['ciclope_source_paths'] = paths
        state['ciclope_source_diff'] = source_diff(paths)


def has_new_diff(state: dict[str, Any]) -> bool:
    """All named targets must have a nonempty diff different from the order baseline."""
    paths = state.get('ciclope_source_paths')
    if not paths:
        return True
    before = state.get('ciclope_source_diff')
    after = source_diff(paths)
    return bool(before is not None and after is not None and all(
        after.get(p) and before.get(p) is not None and after[p] != before[p] for p in paths))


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
    paths = named_sources(guardia_uscita.stato_estensioni().get('literal_request', ''))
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
    """Resolve client POSIX paths against its Git root, never the engine filesystem."""
    if not path.startswith('/'):
        return False
    from kairos.core.router_engine import _client_probe

    state = bridge.completion_state
    if 'source_recovery_root' not in state:
        state['source_recovery_root'] = (_client_probe('git rev-parse --show-toplevel') or '').strip()
    root = state['source_recovery_root']
    return bool(root.startswith('/') and posixpath.commonpath([root, posixpath.normpath(path)]) != root)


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
    requested = named_sources(guardia_uscita.stato_estensioni().get('literal_request', ''))
    paths = named_sources(command) + [str(arguments[k]) for k in ('path', 'file_path', 'file') if arguments.get(k)]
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
