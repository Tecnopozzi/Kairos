"""Refresh previously observed client files in one bounded, read-only client step."""
from __future__ import annotations

import base64
import json
import ntpath
import posixpath
import re
import shlex
import zlib
from typing import Any

from kairos.core import client_tools
from kairos.core.verifica_completamento import _recorded_arguments, execution_record, recorded_command
from kairos.extensions.daimones.core.ciclope.completion_locations import (
    CLIENT_COMMAND_LIMIT, CLIENT_PYTHON, client_command_limit,
)


# A drive path is absolute for every client dialect: Git Bash accepts `cd C:/repo`.
_DRIVE = re.compile(r'^[A-Za-z]:[\\/]')


def _isabs(path: str, windows: bool) -> bool:
    return bool(_DRIVE.match(path)) or (ntpath.isabs(path) if windows else posixpath.isabs(path))


def _join(cwd: str, path: str, windows: bool) -> str:
    return path if _isabs(path, windows) else (ntpath.join if windows else posixpath.join)(cwd, path)


def _paths(record: dict[str, Any], windows: bool, history_cwd: str = '') -> list[str]:
    """Recognize literal readers, including a command-local `cd directory && reader`."""
    from kairos.core.daimon import percorsi_letti

    command = recorded_command(record)
    arguments = _recorded_arguments(record)
    cwd = str(arguments.get('cwd') or arguments.get('workdir') or history_cwd)
    # POSIX shlex consumes unquoted Windows backslashes as escapes. Normalize first.
    if windows:
        command = command.replace('\\', '/')
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=';&|<>')
        lexer.whitespace_split = True
        lexer.commenters = ''
        words = list(lexer)
    except ValueError:
        return []
    if words[:1] == ['cd']:
        offset = 2 if words[1:2] == ['--'] else 1
        if words[offset + 1:offset + 2] != ['&&'] or any(c in words[offset] for c in '$*?[~`'):
            return []
        cwd = posixpath.normpath(_join(cwd.replace('\\', '/'), words[offset], windows).replace('\\', '/'))
        command = shlex.join(words[offset + 2:])
        words = words[offset + 2:]
    # Recursive grep operands are roots of a search, not observed file paths.
    if words[:1] == ['grep'] and any(
            word in ('--recursive', '--dereference-recursive')
            or (word.startswith('-') and not word.startswith('--') and 'r' in word.lower())
            for word in words[1:]):
        return []
    # Native Windows reader aliases have no POSIX escape semantics after normalization.
    command = re.sub(r'^(?:type|Get-Content)\s+', 'cat ', command, flags=re.IGNORECASE) if windows else command
    paths = percorsi_letti(command, remoto=True)
    return [posixpath.normpath(_join(cwd, path, windows).replace('\\', '/')) for path in paths]


def _cwd_after(command: str, windows: bool, cwd: str) -> str:
    """Follow a literal leading cd; unknown directory changes discard the anchor."""
    try:
        lexer = shlex.shlex(command.replace('\\', '/') if windows else command,
                            posix=True, punctuation_chars=';&|<>')
        lexer.whitespace_split = True
        lexer.commenters = ''
        words = list(lexer)
    except ValueError:
        return ''
    offset = 2 if words[1:2] == ['--'] else 1
    if (words[:1] == ['cd'] and len(words) > offset
            and not any(c in words[offset] for c in '$*?[~`')
            and (len(words) == offset + 1 or words[offset + 1:offset + 2] == ['&&'])
            and not re.search(r'[;&|]\s*(?:cd|chdir|pushd|popd|Set-Location)\b', command, re.IGNORECASE)):
        return posixpath.normpath(_join(cwd, words[offset], windows).replace('\\', '/'))
    return ''


_BEGIN = '\n[engine-file-refresh]\n'
_END = '\n[/engine-file-refresh]\n'
# The race client caps merged output at 65536 bytes. Leave room for its trailer
# and diagnostics; ASCII JSON makes the encoded size independent of console encodings.
_OUTPUT_LIMIT = 60 * 1024
_DELIVERY_RESERVE = 8

_SCAN = '''import json, os, stat, subprocess, sys
paths = {paths!r}
remaining = {budget}
wire_remaining = {wire_limit}
for path in paths:
    try:
        native = path
        # Git Bash/MSYS paths embedded in base64 do not get MSYS argument conversion.
        if os.name == 'nt' and path.startswith('/'):
            native = subprocess.check_output(['cygpath', '-w', path], text=True).strip()
        # Do not open devices, directories or FIFOs: a resume probe must not block there.
        if not stat.S_ISREG(os.stat(native).st_mode):
            raise OSError('not a regular file')
        cap = min({limit}, max(0, remaining))
        with open(native, encoding='utf-8', newline='') as stream:
            text = stream.read(cap + 1)
        row = dict(path=path, status='ok', content=text) if len(text) <= cap else dict(path=path, status='too large')
    except FileNotFoundError:
        row = dict(path=path, status='missing')
    except (OSError, UnicodeError, ValueError, subprocess.SubprocessError):
        row = dict(path=path, status='read failed')
    payload = {begin!r} + json.dumps(row, ensure_ascii=True) + {end!r}
    if len(payload.encode('ascii')) > wire_remaining:
        row = dict(path=path, status='output budget exceeded')
        payload = {begin!r} + json.dumps(row, ensure_ascii=True) + {end!r}
    if len(payload.encode('ascii')) <= wire_remaining:
        sys.stdout.buffer.write(payload.encode('ascii'))
        wire_remaining -= len(payload.encode('ascii'))
        if row['status'] == 'ok':
            remaining -= len(text)
'''


def _command(paths: list[str], limit: int, budget: int, definition: dict[str, Any]) -> str:
    """A compact inline script: no installation step or persistent client files."""
    source = _SCAN.format(paths=paths, limit=limit, budget=budget,
                          wire_limit=_OUTPUT_LIMIT, begin=_BEGIN, end=_END)
    data = base64.b64encode(zlib.compress(source.encode('utf-8'))).decode('ascii')
    # No spaces or double quotes: the loader survives any client's quoting, including
    # subprocess.list2cmdline escaping `"` as `\\"`, which cmd.exe passes on verbatim.
    loader = "exec(__import__('zlib').decompress(__import__('base64').b64decode('" + data + "')))"
    description = json.dumps(definition).lower()
    if 'powershell' in description or 'pwsh' in description:
        # Windows PowerShell 5.1 has no `||`; EncodedCommand is UTF-16LE on both editions.
        script = ("$env:PYTHONUTF8='1'; & python -c pass 2>$null; "
                  "$k=if ($? -and $LASTEXITCODE -eq 0) {'python'} else {'python3'}; "
                  "& $k -c \"" + loader + "\"")
        return 'powershell.exe -NoProfile -NonInteractive -EncodedCommand ' + base64.b64encode(
            script.encode('utf-16le')).decode('ascii')
    if 'cmd.exe' in description:
        return 'python -c ' + loader + ' || python3 -c ' + loader
    return CLIENT_PYTHON + ' -c ' + shlex.quote(loader)


def refresh(bridge: client_tools.ClientBridge, per_file: int, budget: int) -> list[tuple[str, str]]:
    """Collect paths from actual successful reads, then return only freshly measured results.

    History supplies paths, never content validity. Arbitrary writes and external edits need
    no classification. A failed or truncated probe cannot fall back to historical contents.
    """
    candidates = [(tool['function'], key) for tool in bridge.tools
                  for key, spec in (tool['function'].get('parameters', {}).get('properties') or {}).items()
                  if spec.get('type') == 'string' and (key in {'command', 'cmd'}
                      or 'command' in spec.get('description', '').lower())]
    if bridge.terminal_contract:
        name, parameter, _ = bridge.terminal_contract
        candidates = [(definition, key) for definition, key in candidates
                      if definition['name'] == name and key == parameter]
    paths: dict[str, str] = {}
    changed_directory = False
    history_cwd = ''
    windows = bridge.windows_client or any(not client_tools.posix_shell_tool(t['function']) for t in bridge.tools)
    for record in bridge.completion_state.get('completion_history', []):
        if str(record.get('esito', '')).startswith('NOT EXECUTED:'):
            continue
        # A cd may have succeeded even when a later segment returned nonzero.
        directory_change = re.search(r'(?:^|[;&|])\s*(?:cd|chdir|pushd|popd|Set-Location)\b',
                                     recorded_command(record), re.IGNORECASE)
        if directory_change:
            changed_directory = True
        if record.get('exit_code') not in (None, 0):
            if directory_change:
                history_cwd = ''
            continue
        for path in _paths(record, windows, history_cwd):
            key = ntpath.normcase(path) if windows else path
            paths.pop(key, None)
            paths[key] = path
        if directory_change:
            history_cwd = _cwd_after(recorded_command(record), windows, history_cwd)
    # Some clients persist shell cwd, others start a new shell for each call. Without
    # an absolute anchor these histories cannot identify the same file at resume.
    # Retain absolute paths (including command-local absolute cd), omit ambiguous ones.
    if changed_directory:
        paths = {key: path for key, path in paths.items()
                 if _isabs(path, windows)}
    if not paths:
        return []
    recent = list(reversed(paths.values()))
    if len(candidates) != 1:
        return [(p, '[unavailable: no unambiguous client command tool]') for p in reversed(recent)]
    definition, parameter = candidates[0]
    ceiling = client_command_limit(bridge) or CLIENT_COMMAND_LIMIT
    selected: list[str] = []
    for path in recent:
        if len(_command([*selected, path], per_file, budget, definition)) > ceiling:
            continue
        if sum(len(p) + 32 for p in [*selected, path]) > budget:
            break
        selected.append(path)
    if not selected:
        return [(recent[0], '[unavailable: refresh exceeds client command limit]')]
    if bridge.remaining_steps is not None and bridge.remaining_steps < _DELIVERY_RESERVE:
        return [(p, '[unavailable: refresh skipped to preserve 8 client steps for delivery]')
                for p in reversed(selected)]
    command = _command(selected, per_file, budget, definition)
    # Observation bypasses worker guards and stays out of completion evidence. The channel's
    # advance() counts every outward command, including this probe, against the client limit.
    arguments = dict(bridge.last_arguments.get(definition['name'], {}))
    required = definition.get('parameters', {}).get('required', [])
    for key in ('cwd', 'workdir'):
        if key not in required:
            arguments.pop(key, None)
        elif arguments.get(key) and not _isabs(str(arguments[key]), windows):
            return [(p, '[unavailable: required client cwd is relative]') for p in reversed(selected)]
    raw = bridge.call(definition['name'], {**arguments, parameter: command}, observation=True)
    record = execution_record(definition['name'], {}, raw)
    try:
        if record.get('exit_code') not in (None, 0):
            raise ValueError('failed refresh')
        rows = {}
        # A complete frame survives client prompts, merged stderr outside it, and
        # truncation of later records. Missing or damaged frames supply no content.
        # Markers match as whole lines: a client may strip the newlines at the output edges.
        framed_output = record['esito'].replace('\r\n', '\n')
        for payload in re.findall(r'(?m)^' + re.escape(_BEGIN.strip()) + r'\n+(\{.*\})\n+'
                                  + re.escape(_END.strip()) + r'\s*$', framed_output):
            try:
                row = json.loads(payload)
            except ValueError:
                continue
            if not isinstance(row, dict) or row.get('path') not in selected:
                continue
            path = row['path']
            if path in rows:
                raise ValueError('invalid refresh')
            rows[path] = row
        results = []
        for path in selected:
            row = rows.get(path, {})
            status = row.get('status')
            if status == 'ok' and isinstance(row.get('content'), str) and len(row['content']) <= per_file:
                results.append((path, row['content'] or '[empty file]'))
            elif status in ('missing', 'read failed', 'too large', 'output budget exceeded'):
                results.append((path, '[unavailable: ' + status + ']'))
            else:
                results.append((path, '[unavailable: client refresh failed or returned incomplete output]'))
        return list(reversed(results))
    except (ValueError, TypeError):
        return [(p, '[unavailable: client refresh failed or returned incomplete output]') for p in reversed(selected)]
