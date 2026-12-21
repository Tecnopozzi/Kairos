"""Read-only repository measurements for a completion review, never repair advice.

The same stdlib-only scanner runs on the client host: the engine's checkout is
not the repository being repaired. No code or removed-line contents are emitted.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

# Each review's output stays in the client's transcript for good: one line of facts, bounded.
OUTPUT_LIMIT = 6000
# Only the latest judge reasons travel with each review; all of them grew with every review.
REASONS_LIMIT = 3000


def _git(*arguments: str) -> str:
    result = subprocess.run(['git', *arguments], capture_output=True)
    return result.stdout.decode('utf-8', 'replace') if result.returncode == 0 else ''


def _functions(source: str) -> list[tuple[tuple[str, ...], str, int, int]]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return []
    found = []

    def visit(node: ast.AST, scope: tuple[str, ...]) -> None:
        for child in getattr(node, 'body', []):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start = min([child.lineno, *(d.lineno for d in child.decorator_list)])
                found.append((scope, child.name, start, child.end_lineno or child.lineno))
            elif isinstance(child, ast.ClassDef):
                visit(child, (*scope, child.name))
    visit(tree, ())
    return found


def _stem(name: str) -> str:
    return re.sub(r'_(?:async|sync)$', '', name)


def _changes(patch: str) -> tuple[set[int], set[int], list[tuple[int, str]]]:
    old_changed, new_changed, removed = set(), set(), []
    old = new = 0
    in_hunk = False
    for line in patch.splitlines():
        if match := re.match(r'^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@', line):
            old, new = int(match[1]), int(match[2])
            in_hunk = True
        elif in_hunk and line.startswith('-'):
            old_changed.add(old)
            if line[1:].strip() and not line[1:].lstrip().startswith('#'):
                removed.append((old, line[1:].strip()))
            old += 1
        elif in_hunk and line.startswith('+'):
            new_changed.add(new)
            new += 1
        elif in_hunk and line.startswith(' '):
            old += 1
            new += 1
    return old_changed, new_changed, removed


def _named(text: str, name: str) -> bool:
    return bool(re.search(r'(?<![\w./])' + re.escape(name) + r'(?![\w/])', text))


def scan(request: str, reasons: str, commands: list[str]) -> list[dict[str, Any]]:
    """Measure HEAD versus the current tree. Execution means a recorded command names it."""
    root = _git('rev-parse', '--show-toplevel').strip()
    if not root:
        return []
    os.chdir(root)
    paths = sorted(set(filter(None, _git('ls-files', '-z', '--cached', '--others',
                                         '--exclude-standard').split('\0'))))
    changed = set(filter(None, _git('diff', 'HEAD', '--name-only', '-z').split('\0')))
    changed.update(filter(None, _git('ls-files', '--others', '--exclude-standard', '-z').split('\0')))
    sources = {}
    # ponytail: bounded text scan; larger files are omitted, never reported as absent.
    remaining = 24 * 1024 * 1024
    for path in paths:
        p = Path(path)
        try:
            size = p.stat().st_size
            if p.is_symlink() or size > min(remaining, 1024 * 1024):
                continue
            raw = p.read_bytes()
            remaining -= size
            if b'\0' not in raw:
                sources[path] = raw.decode('utf-8')
        except (OSError, UnicodeError):
            continue
    facts = []
    removed = []
    changed_lines = {}
    touched_functions = {}
    functions = {path: _functions(source) for path, source in sources.items() if path.endswith('.py')}
    for path in sorted(changed):
        old, new, lines = _changes(_git('diff', 'HEAD', '--unified=0', '--', path))
        changed_lines[path] = new
        removed.extend((path, number, line) for number, line in lines)
        touched = {(scope, name) for scope, name, start, end in functions.get(path, [])
                   if new.intersection(range(start, end + 1))}
        if path not in set(_git('ls-files', '-z', '--', path).split('\0')):
            touched.update((scope, name) for scope, name, _, _ in functions.get(path, []))
        for scope, name, start, end in _functions(_git('show', 'HEAD:' + path)):
            if old.intersection(range(start, end + 1)):
                touched.add((scope, name))
        touched_functions[path] = touched
        for scope, name, _, _ in functions.get(path, []):
            if (scope, name) not in touched:
                continue
            for other_scope, sibling, line, _ in functions.get(path, []):
                if (scope == other_scope and sibling != name and _stem(sibling) == _stem(name)
                        and (scope, sibling) not in touched):
                    facts.append({'kind': 'untouched_sibling', 'path': path, 'line': line,
                                  'name': sibling, 'scope': '.'.join(scope), 'edited': name, 'in_diff': False})
    by_line = {}
    for path, source in sources.items():
        for number, line in enumerate(source.splitlines(), 1):
            if number not in changed_lines.get(path, set()):
                by_line.setdefault(line.strip(), []).append((path, number))
    for origin, number, line in removed:
        for path, present in by_line.get(line, []):
            facts.append({'kind': 'removed_line_elsewhere', 'removed_from': origin,
                          'removed_line': number, 'path': path, 'line': present})
    for path in sorted(sources):
        origins = [label for label, text in [('request', request), ('judge_reason', reasons)]
                   if _named(text, path) or _named(text, Path(path).name)]
        if origins and path not in changed and not any(_named(c, path) for c in commands):
            facts.append({'kind': 'named_unmeasured', 'path': path, 'named_by': origins, 'in_diff': False,
                          'execution': 'no recorded execution command named this location'})
        for scope, name, line, _ in functions.get(path, []):
            origins = [label for label, text in [('request', request), ('judge_reason', reasons)]
                       if _named(text, name)]
            if (origins and (scope, name) not in touched_functions.get(path, set())
                    and not any(_named(c, name) or _named(c, path) for c in commands)):
                facts.append({'kind': 'named_unmeasured', 'path': path, 'line': line, 'name': name,
                              'scope': '.'.join(scope), 'named_by': origins, 'in_diff': False,
                              'execution': 'no recorded execution command named this location'})
    unique = {json.dumps(f, sort_keys=True): f for f in facts}
    return list(unique.values())[:128]


def review_locations(state: dict[str, Any]) -> dict[str, Any]:
    """Use the real client shell. The returned facts enter only the review's tail."""
    from kairos.core import client_tools, guardia_uscita
    from kairos.core.verifica_completamento import _comandi
    from .ciclope_guard import writes_files

    bridge = client_tools.active()
    candidates = [(t['function']['name'], key) for t in bridge.tools
                  for key, spec in t['function'].get('parameters', {}).get('properties', {}).items()
                  if spec.get('type') == 'string' and (key in {'command', 'cmd'}
                      or 'command' in spec.get('description', '').lower())] if bridge else []
    if len(candidates) != 1:
        return {'location_facts': [], 'location_measurement': 'unavailable: no unambiguous client shell'}
    if not client_tools.posix_shell_tool(
            next(t['function'] for t in bridge.tools if t['function']['name'] == candidates[0][0])):
        return {'location_facts': [], 'location_measurement': 'unavailable: client shell is not POSIX sh'}
    executed = []
    for step in state.get('storia_chiamate', []):
        try:
            args = ast.literal_eval(step['argomenti'])
            args = args[1] if isinstance(args, tuple) else args
            command = str(args.get('command') or args.get('comando') or args.get('cmd') or '')
        except (ValueError, SyntaxError, AttributeError, KeyError):
            continue
        parts = _comandi(command)
        if (parts and not writes_files(step['strumento'], {'command': command})
                and any(part[0] in {'python', 'python3', 'pytest', 'uv', 'unittest', 'node',
                                    'npm', 'cargo', 'go', 'java', 'ruby', 'bash', 'sh'}
                        or part[0].startswith('./') for part in parts)):
            inline = [part[2] for part in parts if re.fullmatch(r'python[\d.]*', part[0])
                      and part[1:2] == ['-c'] and len(part) > 2]
            if inline:
                # A Python source reader is not execution of the file it prints.
                names = []
                for script in inline:
                    try:
                        tree = ast.parse(script)
                    except (SyntaxError, ValueError):
                        continue
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Call):
                            names.append(getattr(node.func, 'id', getattr(node.func, 'attr', '')))
                        elif isinstance(node, (ast.Import, ast.ImportFrom)):
                            modules = ([node.module] if isinstance(node, ast.ImportFrom)
                                       else [alias.name for alias in node.names])
                            for module in filter(None, modules):
                                names.extend((module.replace('.', '/') + '.py',
                                              module.replace('.', '/') + '/__init__.py'))
                command = ' '.join(names)
            executed.append(command)
    current = guardia_uscita._correnti.get()
    request = current.materiale_utente.rsplit('</client_instructions>', 1)[-1] if current else ''
    reasons = '\n'.join(dict.fromkeys(str(v.get('reason') or '')
                                      for v in state.get('verdetti_ciclope', [])))[-REASONS_LIMIT:]
    # Every review stays in the client's transcript for good: the scanner and the request are
    # written once per task to content-addressed client files, later reviews send only the payload.
    source = Path(__file__).read_text(encoding="utf-8")
    stored = json.dumps(request)
    digest = hashlib.sha256((source + '\0' + stored).encode('utf-8')).hexdigest()[:16]
    base = '"${TMPDIR:-/tmp}"/kairos-locations-' + digest
    run = ('python3 ' + base + '.py ' + shlex.quote(json.dumps({'reasons': reasons, 'commands': executed}))
           + ' ' + base + '.json')
    install = ("printf '%s' " + shlex.quote(source) + ' > ' + base + '.py && '
               "printf '%s' " + shlex.quote(stored) + ' > ' + base + '.json && ')
    name, parameter = candidates[0]
    for command in ([run, install + run] if bridge.completion_state.get('location_probe') == digest
                    else [install + run]):
        if len(command.encode('utf-8')) > 120_000:
            return {'location_facts': [], 'location_measurement': 'unavailable: inline probe exceeds command limit'}
        # Measurement is not a worker action and must not revoke its reproduction evidence.
        result = bridge.call(name, {parameter: command}, heartbeat=True)
        try:
            measured = json.loads(result.split('completion-location-facts: ', 1)[1].splitlines()[0])
        except (ValueError, IndexError):
            continue
        bridge.completion_state['location_probe'] = digest
        omitted = re.search(r'(?m)^completion-location-omitted: (\d+)$', result)
        return {'location_facts': measured, 'location_measurement': 'client repository; bounded text scan'
                + (f'; {omitted[1]} further facts omitted' if omitted else '')}
    return {'location_facts': [], 'location_measurement': 'unavailable: client probe did not return facts'}


if __name__ == '__main__':
    data = json.loads(sys.argv[1])
    data['request'] = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
    facts = scan(**data)
    kept = []
    for fact in facts:
        if len(json.dumps(kept + [fact], ensure_ascii=False)) > OUTPUT_LIMIT:
            break
        kept.append(fact)
    print('completion-location-facts: ' + json.dumps(kept, ensure_ascii=False))
    if len(kept) < len(facts):
        print('completion-location-omitted: ' + str(len(facts) - len(kept)))
