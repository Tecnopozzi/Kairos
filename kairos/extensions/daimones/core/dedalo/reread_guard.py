"""Riletture immutate: decide prima dell'esecuzione, senza interrogare il modello."""
from __future__ import annotations

import json
import posixpath
import re
import shlex
from typing import Any, Callable

from kairos.core import guardia_uscita

# Gli intervalli dalla fine (tail -n N) hanno un asse separato: non conosciamo EOF.
Range = tuple[str, str, int, float]


def _read(command: str, directory: str) -> tuple[bool, Range | None]:
    """Riconosce solo grammatica osservativa; nel dubbio lascia eseguire e invalida."""
    if any(c in command for c in ('\n', '`', '$', '>', '<', ';', '(', ')')):
        return False, None
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars='&|')
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return False, None
    while tokens[:1] == ['cd'] and len(tokens) >= 4 and tokens[2] == '&&':
        directory = posixpath.normpath(posixpath.join(directory, tokens[1]))
        tokens = tokens[3:]
    if not tokens or any(t in ('&', '&&', '||') for t in tokens):
        return False, None
    parts: list[list[str]] = [[]]
    for token in tokens:
        if token == '|':
            parts.append([])
        else:
            parts[-1].append(token)
    ranges: list[Range | None] = []
    for argv in parts:
        if not argv:
            return False, None
        exe, *args = argv
        interval = None
        if exe == 'sed':
            if len(args) != 3 or args[0] != '-n':
                return False, None
            match = re.fullmatch(r'(\d+)(?:,(\d+|\$))?p', args[1])
            if not match or args[2].startswith('-'):
                return False, None
            end = match[2] or match[1]
            interval = (args[2], 'start', int(match[1]), float('inf') if end == '$' else int(end))
        elif exe == 'cat':
            if any(a.startswith('-') and a not in ('--', '--number', '--number-nonblank',
                    '--show-all', '--show-ends', '--show-tabs', '--show-nonprinting', '--squeeze-blank')
                    and not re.fullmatch(r'-[AbEenstTv]+', a) for a in args):
                return False, None
            files = [a for a in args if not a.startswith('-')]
            if len(files) == 1:
                interval = (files[0], 'all', 1, float('inf'))
        elif exe in ('head', 'tail'):
            count, files = '10', args
            if args[:1] == ['-c']:
                # Byte e righe non si confrontano: resta il confronto letterale.
                if len(args) >= 2 and re.fullmatch(r'\+?\d+', args[1]):
                    ranges.append(None)
                    continue
                return False, None
            if args[:1] == ['-n'] and len(args) >= 2:
                count, files = args[1], args[2:]
            elif args and re.fullmatch(r'-\d+', args[0]):
                count, files = args[0][1:], args[1:]
            if not re.fullmatch(r'\+?[1-9]\d*', count) or any(a.startswith('-') for a in files):
                return False, None
            if len(files) == 1:
                if exe == 'head':
                    interval = (files[0], 'start', 1, int(count))
                elif count.startswith('+'):
                    interval = (files[0], 'start', int(count), float('inf'))
                else:
                    interval = (files[0], 'end', 1, int(count))
        elif exe in ('grep', 'rg', 'ls', 'pwd', 'wc', 'stat'):
            if any(a.split('=')[0] in ('--pre', '--hostname-bin') for a in args):
                return False, None
        elif exe == 'find':
            if any(a.startswith(('-exec', '-ok', '-delete', '-fprint', '-fprintf', '-fls')) for a in args):
                return False, None
        else:
            return False, None
        if interval:
            path, axis, start, end = interval
            interval = (posixpath.normpath(posixpath.join(directory, path)), axis, start, end)
        ranges.append(interval)
    # Una pipeline puo' filtrare le righe: vale solo l'uguaglianza del comando intero.
    return True, ranges[0] if len(ranges) == 1 else None


def execute(state: dict[str, Any], arguments: dict[str, Any], directory: str,
            run: Callable[[], Any], *, output_limit: int = 6000) -> tuple[Any, bool]:
    """Registro per job; i comandi ignoti possono scrivere e invalidano tutte le letture."""
    state['reread_steps'] = step = state.get('reread_steps', 0) + 1
    records = state.setdefault('reread_cache', [])
    command = str(arguments.get('command') or arguments.get('cmd') or arguments.get('comando') or '')
    directory = str(arguments.get('workdir') or arguments.get('cwd') or directory)
    signature = json.dumps([directory, command, {k: v for k, v in arguments.items()
        if k not in ('command', 'cmd', 'comando', 'cwd', 'workdir')}], sort_keys=True, default=str)
    readonly, interval = _read(command, directory)
    path = arguments.get('path')
    if path:
        # Editor strutturato: una modifica nota invalida quel file e le ricerche generiche.
        canonical = posixpath.normpath(posixpath.join(directory, str(path)))
        if command in ('create', 'str_replace', 'insert', 'undo_edit'):
            records[:] = [r for r in records if r['range'] and r['range'][0] != canonical]
        elif command == 'view':
            readonly = True
            start, end = arguments.get('view_range') or [1, -1]
            interval = (canonical, 'start', start, float('inf') if end == -1 else end)
    if readonly:
        for record in records:
            previous = record['range']
            contained = bool(interval and previous and interval[0] == previous[0] and (
                previous[1] == 'all' or previous[1] == interval[1]
                and previous[2] <= interval[2] and interval[3] <= previous[3]))
            if record['signature'] == signature or contained:
                state['reread_blocks'] = state.get('reread_blocks', 0) + 1
                guardia_uscita.scatto('dedalo.reread_block',
                                     f"count={state['reread_blocks']} step={step} original_step={record['step']}")
                return (f"Already read at step {record['step']}; output unchanged since no file was modified. "
                        'Use it or change approach.'), True
    elif not (path and command in ('create', 'str_replace', 'insert', 'undo_edit')):
        records.clear()
    result = run()
    # Al soffitto non sappiamo se manca una coda: conserva solo la firma.
    # Il default copre anche i client con il vecchio taglio silenzioso a 6000.
    # Un limite esplicito del client puo' essere ancora piu' stretto.
    client_limit = arguments.get('max_output_chars')
    if isinstance(client_limit, int) and client_limit > 0:
        output_limit = min(output_limit, client_limit)
    output = str(result)
    if len(output) >= output_limit or re.search(
        r'(?im)[\[(][^\]\)\n]*(?:truncat|tronc|\bincomplete\b|\blines? omitted\b)|'
        r'^\s*(?:warning:\s*)?(?:output|result)\s+(?:was\s+)?truncated\b', output,
    ):
        interval = None
    # Un errore non costituisce una lettura riuscita. Le eccezioni propagano senza registrarla.
    if readonly and not re.search(
        r'(?im)^\s*(?:error\b|traceback\b)|\(exit (?:code )?[1-9]|'
        r'"(?:exit_code|returncode)"\s*:\s*-?[1-9]\d*', str(result),
    ):
        records.append({'signature': signature, 'range': interval, 'step': step})
    return result, False
