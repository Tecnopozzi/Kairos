"""Deterministic wake signals and the lifecycle of a concrete course order."""
from __future__ import annotations

import ast
import json
import ntpath
import posixpath
import re
import shlex
from pathlib import PurePosixPath
from typing import Any, Callable

from kairos.extensions.daimones.core.ciclope.completion_locations import CLIENT_PYTHON, TEST_PATH_PATTERN
from kairos.core.ciclo import AVANZA, GIRA_A_VUOTO, NON_CE_LA_FACCIAMO, CAMBIA_STRADA, SEMBRA_FATTO, Verdetto
from . import source_recovery

PERIOD = 10

_FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.S)
_DEF = re.compile(r"(?m)^\s*(?:async\s+def|def|class)\s+([A-Za-z_]\w*)")
_INTERFACE = re.compile(r"(?ms)^#+[ \t]*Interface[ \t]*$(.*?)(?=^#[ \t]|\Z)")
_INTERFACE_NAME = re.compile(r"(?m)^[ \t]*Name:[ \t]*`?([A-Za-z_][\w.]*)`?[ \t]*$")
_BACKTICK = re.compile(r"`([^`\n]+)`")
# Bare code outside backticks: JSON-like groups, quoted literals, call shapes with arguments,
# dotted/snake_case/CamelCase identifiers. Plain prose words never match.
_BARE = re.compile(
    r"\{[^{}\n]*\}|\[[^\[\]\n]*[\"':][^\[\]\n]*\]|\"[^\"\n]*[^\w\s\"][^\"\n]*\""
    r"|\b[A-Za-z_][\w.]*\([^()\n]+\)"
    r"|\b[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+(?:\(\))?|\b[A-Za-z]\w*_\w*(?:\(\))?|\b_\w+(?:\(\))?"
    r"|\b[A-Z]+[a-z0-9]+[A-Z]\w*|\b[A-Z]{2,}[a-z]{2,}\w*|\b[a-z]+[0-9]*[A-Z]\w*"
)
_STRUCTURE = set("{}[]()\"'=:<>|\\,")
_UNOBSERVED = "[code not observed]"
_FILE_SUFFIXES = frozenset(
    "py pyi pyx js jsx ts tsx mjs cjs json toml yaml yml ini cfg md rst txt csv html css "
    "rs go java kt c h cc cpp hpp cs rb php sh bash sql xml lock".split())


def _request() -> str:
    """The literal request of the turn, without the client's own instructions."""
    from kairos.core import guardia_uscita

    facts = guardia_uscita._correnti.get()
    text = facts.materiale_utente if facts is not None else ""
    return text.rsplit("</client_instructions>", 1)[-1]


def declared_identifiers(request: str) -> list[str]:
    """Names the request declares: Interface `Name:` entries and def/class in its code blocks."""
    names: list[str] = []
    for section in _INTERFACE.findall(request):
        names += [name.rsplit(".", 1)[-1] for name in _INTERFACE_NAME.findall(section)]
    prose = _FENCE.sub("", request)
    for block in _FENCE.findall(request):
        names += [name for name in _DEF.findall(block)
                  if not name.startswith(("test", "__")) and name != "main"
                  and (not _used_in_block(name, block) or _named_in_prose(name, prose))]
    return list(dict.fromkeys(names))


def _named_in_prose(name: str, prose: str) -> bool:
    """The prose writes the name itself, not a file named after it («put this in `run.py`», `./run.py`)."""
    suffixes = "|".join(sorted(_FILE_SUFFIXES))
    return bool(re.search(rf"(?<![\w./\\-]){re.escape(name)}(?!\.(?:{suffixes})\b)\b", prose))


def _used_in_block(name: str, block: str) -> bool:
    """A name the same example defines and then uses is a helper of that script, not an interface.

    the issue's reproduction script defined and called `get_version`; all
    five runs were told it was «Declared by the request but absent». Only top-level statements
    count as use: a recursive body or a self-annotation does not. Interface entries stay, and so
    does a name the request also writes outside its code blocks («add a `parse_strict` that …»):
    an example showing how a new function is called is the interface the issue asks for.
    """
    use = re.compile(rf"(?<![\w.]){re.escape(name)}\b")
    return any(use.search(line) for line in block.splitlines()
               if line[:1] not in ("", " ", "\t", "#", "@")
               and not re.match(r"(?:async\s+def|def|class)\s", line))


# Runs in the client's repository. A declared name is delivered when it occurs on an added line of
# the diff against HEAD outside test files, when an untracked, non-ignored source file defines it (test files do not
# deliver an interface, nor does a top-level scratch script where the sources live in subdirectories), or
# when a changed line lies in the body of a definition of that name in the current file: an edited body keeps its name on an
# unchanged line. Hunk headers and context lines never count. `--list` prints only the absent names,
# after a marker line so that a client without python3 is not read as «nothing absent».
# Ceiling: the diff is the one of the client's own git. WSL on a Windows checkout ignores the host's
# core.autocrlf and shows every line of a CRLF file as added, so an absent name can read as delivered
# (the client shell command-length limit).
DECLARED_CHECK = r"""
import os, re, subprocess, sys

def git(*args):
    return subprocess.run(['git', *args], capture_output=True).stdout.decode('utf-8', 'replace')

DEFINITION = re.compile(r'\b(?:def|class|function|func|fn|struct|interface|trait|enum|module)\b'
                        r'(?:\s*\([^)]*\))?\s+([A-Za-z_]\w*)')

TEST = re.compile(@TEST_PATH@)

def indent(line):
    return len(line) - len(line.lstrip()) if line.strip() else None

def enclosing(lines, index, depth):
    found = []
    for line in reversed(lines[:index]):
        level = indent(line)
        if level is None or level >= depth:
            continue
        depth = level
        found += DEFINITION.findall(line)
        if not level:
            break
    return found

top = git('rev-parse', '--show-toplevel').strip()
if not top:
    sys.exit(0)
os.chdir(top)
listing = sys.argv[1:2] == ['--list']
names = sys.argv[2:] if listing else sys.argv[1:]
added, hunks, path, header, hunk, skip = [], [], None, True, None, False
for row in git('diff', 'HEAD', '--no-ext-diff', '-U0').splitlines():
    if row.startswith('diff --git '):
        path, header, hunk, skip = None, True, None, False
    elif header and row.startswith('+++ '):
        target = row[4:].strip()
        path = target[2:] if target.startswith('b/') else None
        skip = path is not None and bool(TEST.search(path))
    elif skip:
        continue
    elif row.startswith('@@'):
        header = False
        match = re.match(r'@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@', row)
        hunk = [path, int(match[1]), 1 if match[2] is None else int(match[2]), None] if match else None
        if hunk:
            hunks.append(hunk)
    elif not header and row.startswith('+'):
        added.append(row[1:])
    elif not header and row.startswith('-') and hunk and hunk[3] is None:
        hunk[3] = row[1:]
words = set(re.findall(r'[A-Za-z_]\w*', '\n'.join(added)))
# Folders of documentation, examples and tooling hold scripts of the language, not its sources.
AUXILIARY = {'doc', 'docs', 'example', 'examples', 'sample', 'samples', 'script', 'scripts', 'tool', 'tools',
             'bin', 'benchmark', 'benchmarks', 'bench', 'ci', 'build', 'dist', 'site', 'website', 'demo', 'demos'}
nested = {os.path.splitext(name)[1] for name in git('ls-files', '-z').split('\0')
          if '/' in name and not TEST.search(name) and name.split('/', 1)[0].lower().lstrip('.') not in AUXILIARY}
for name in git('ls-files', '--others', '--exclude-standard', '-z').split('\0'):
    parts = name.split('/')
    if not name or TEST.search(name):
        continue
    try:
        text = open(name, encoding='utf-8', errors='replace').read()
    except OSError:
        continue
    found = set(DEFINITION.findall(text))
    found.update(re.findall(r'(?m)^[ \t]*([A-Za-z_]\w*)[ \t]*(?::[^=\n]*)?=(?!=)', text))
    # shortcut: a top-level file is scratch when tracked sources of its language sit in subdirectories
    # (a package layout); a flat or empty repository keeps its sources at the top. Auxiliary folders
    # are known by conventional names only: a flat module next to an unusually named folder of
    # scripts of the same language is still read as scratch.
    if len(parts) > 1 or os.path.splitext(name)[1] not in nested:
        words.update(found)
for path, start, count, removed in hunks:
    try:
        lines = open(path, encoding='utf-8', errors='replace').read().splitlines() if path else []
    except OSError:
        continue
    if count:
        for index in range(start - 1, min(start - 1 + count, len(lines))):
            if indent(lines[index]):
                words.update(enclosing(lines, index, indent(lines[index])))
    elif removed is not None and indent(removed):
        words.update(enclosing(lines, start, indent(removed)))
absent = [name for name in names if name not in words]
if listing:
    print('\n'.join(['KAIROS_ABSENT:', *absent]))
elif absent:
    print('Delivery stopped once: declared by the request but absent from the added lines of the '
          'diff: ' + ', '.join(absent) + '. Sending the same submit command again delivers the '
          'current state as it is.')
""".replace('@TEST_PATH@', repr(TEST_PATH_PATTERN))


def _words(text: str) -> set[str]:
    return set(re.findall(r"[A-Za-z_]\w*", text))


def _observed_text(state: dict[str, Any]) -> str:
    """Request plus every call and full output of the run: what the worker has actually seen."""
    return " ".join(" ".join((_request(), state.get("ciclope_arguments_text", ""),
                              state.get("ciclope_outputs_text", ""))).split())


def _rename_of(name: str, declared: list[str]) -> str | None:
    """A new identifier built around a declared one (other casing style, prefix/suffix added) is that declared name."""
    pieces = {p.lower() for p in re.split(r"_|(?<=[a-z0-9])(?=[A-Z])", name.strip("_"))}
    for target in declared:
        target_pieces = {p.lower() for p in re.split(r"_|(?<=[a-z0-9])(?=[A-Z])", target.strip("_"))}
        if target != name and len(target_pieces) > 1 and target_pieces <= pieces:
            return target
    return None


def _clean_span(span: str, observed: str, words: set[str], declared: list[str]) -> str | None:
    """None keeps the span; otherwise its replacement (declared name or the omission mark)."""
    normal = " ".join(span.split())
    if normal in observed:
        return None
    bare = normal.removesuffix("()")
    if bare == normal and bare.rsplit(".", 1)[-1] in _FILE_SUFFIXES and "." in bare:
        return None  # a file name: a location, not code
    if re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", bare):
        if all(part in words for part in bare.split(".")):
            return None
        renamed = _rename_of(bare.rsplit(".", 1)[-1], declared)
        return f"`{renamed}`" if renamed else _UNOBSERVED
    # Commands, paths and prose inside backticks carry no code literal.
    return _UNOBSERVED if _STRUCTURE & set(normal) else None


def unobserved_code_removed(text: str, state: dict[str, Any]) -> str:
    """Remove code the judge introduced that neither the request nor the worker's output contains.

    Kept: files, functions, commands and literals already observed. Declared identifiers stay
    verbatim; a judge's rename of one is replaced by the declared name.
    """
    if not text:
        return text
    observed = _observed_text(state)
    words = _words(observed)
    declared = declared_identifiers(_request())

    def backticked(match: re.Match[str]) -> str:
        replacement = _clean_span(match[1], observed, words, declared)
        return match[0] if replacement is None else replacement

    def bare(match: re.Match[str]) -> str:
        if match[0] == _UNOBSERVED or match[0].startswith("`"):
            return match[0]
        replacement = _clean_span(match[0], observed, words, declared)
        return match[0] if replacement is None else replacement.strip("`")

    pieces = re.split(r"(`[^`\n]+`)", _BACKTICK.sub(backticked, text))
    return "".join(piece if piece.startswith("`") else _BARE.sub(bare, piece) for piece in pieces)


def _clean_verdict(verdict: Verdetto, state: dict[str, Any]) -> Verdetto:
    from dataclasses import replace

    return replace(verdict, motivo=unobserved_code_removed(verdict.motivo, state),
                   stop=unobserved_code_removed(verdict.stop, state),
                   attempt=unobserved_code_removed(verdict.attempt, state))


# Un punto seguito da un carattere non-spazio (estensione, versione) non chiude la frase;
# il punto di fine frase, seguito da spazio o fine testo, si'.
_MISSING_PHRASE = r"[a-z](?:[^.;:—\n]|\.(?=\S))*"
_MISSING_ACTION = re.compile(
    rf"(?i)\b(?:has|have|did|does|do)\s+not\s+(?:yet\s+)?({_MISSING_PHRASE})"
    rf"|\bnot\s+yet\s+({_MISSING_PHRASE})|\bwithout\s+({_MISSING_PHRASE})")


def _same_reason(first: str, second: str) -> bool:
    """Two judgments say the same thing when their normalized text nearly coincides."""
    from difflib import SequenceMatcher

    a, b = (' '.join(text.casefold().split()) for text in (first, second))
    return a == b or SequenceMatcher(None, a, b).ratio() >= 0.8


def progress_needs_artefact(state: dict[str, Any], verdict: Verdetto) -> Verdetto:
    """Progress counts only with a new edit or run since the previous judgment of this run.

    48 reads in a row, zero edits, sixteen «progress» judgments.
    """
    from dataclasses import replace

    step = len(state['storia_chiamate'])
    previous, state['ciclope_verdict_step'] = state.get('ciclope_verdict_step'), step
    if verdict.uscita != AVANZA or previous is None:
        return verdict
    if max(state.get('ciclope_last_edit', 0), state.get('ciclope_last_run', 0)) > previous:
        return verdict
    # One fixed reason: three lowered judgments in a row are «the same reason» for the course change.
    return replace(verdict, uscita=GIRA_A_VUOTO,
                   motivo='No file edit and no command run since the previous judgment; reading alone is not progress.')


def repeated_stall_course(verdict: Verdetto, references: int) -> Verdetto:
    """The third consecutive stalled judgment with the same reason becomes a course change.

    The count lives in the turn: a restarted worker keeps it (twelve
    identical stalled judgments and no reaction in between).
    """
    from kairos.core import guardia_uscita

    turn = guardia_uscita.stato_estensioni()
    if verdict.uscita != GIRA_A_VUOTO:
        turn.pop('ciclope_stall_reasons', None)
        return verdict
    reasons = turn.setdefault('ciclope_stall_reasons', [])
    if reasons and not _same_reason(reasons[-1], verdict.motivo):
        reasons.clear()
    reasons.append(verdict.motivo)
    if len(reasons) < 3:
        return verdict
    reasons.clear()
    missing = next((group.strip() for match in _MISSING_ACTION.finditer(verdict.motivo)
                    for group in match.groups() if group and group.strip()), '')
    attempt = (f'As the next command, do what the repeated judgment names as not done yet: {missing}.'
               if missing else 'As the next command, reproduce the failure or edit the source the judgment points at.')
    return Verdetto(CAMBIA_STRADA, 'Three consecutive stalled judgments with the same reason.',
                    riferimenti=verdict.riferimenti or (references,),
                    stop=f'Stop the course judged stalled three times: {verdict.motivo}', attempt=attempt)


# Measured over repeated runs (22 runs, 32 stretches of stalled/blocked judgments): 16 of one, 12 of two,
# 2 of three, 2 of four. Three is where the same-reason course change already acts on the worker;
# a fourth judgment without progress goes to the planner.
STALL_HANDOFF = 4


def stall_run(verdict: Verdetto) -> int:
    """Consecutive judgments without progress in this turn, this one included.

    Stalled, blocked and the course changes derived from them extend the run; any other
    judgment ends it. The count lives in the turn, like the same-reason stall count.
    """
    from kairos.core import guardia_uscita

    turn = guardia_uscita.stato_estensioni()
    run = turn.get('ciclope_stall_run', 0) + 1 if verdict.uscita in (
        GIRA_A_VUOTO, NON_CE_LA_FACCIAMO, CAMBIA_STRADA) else 0
    turn['ciclope_stall_run'] = run
    return run


def declared_but_absent(state: dict[str, Any]) -> list[str]:
    """Declared identifiers the current delivery does not carry.

    The delivery is measured on the client by the same check the submit gate runs, so writes
    through scripts and earlier runs count. An output that shows a name (reading the original
    source) and a reproduction script that calls it do not deliver it. Without a client the
    recorded writes of this run are the only evidence.
    """
    declared = declared_identifiers(_request())
    if not declared:
        return []
    from kairos.core import client_tools

    listed = client_tools.cached_diff_probe(
        CLIENT_PYTHON + " -c " + shlex.quote(DECLARED_CHECK) + " --list " + " ".join(map(shlex.quote, declared)))
    if listed is not None and "KAIROS_ABSENT:" in listed:
        still = set(listed.rsplit("KAIROS_ABSENT:", 1)[1].split())
        return [name for name in declared if name in still]
    written = _words(state.get("ciclope_written_text", ""))
    return [name for name in declared if name not in written]


def writes_files(tool: str, arguments: dict[str, Any]) -> bool:
    """Recognize shell and client writes without executing or inspecting user files."""
    from kairos.core.verifica_completamento import _comandi, _modifies_files

    command = str(arguments.get('command') or arguments.get('comando') or '')
    write_tools = {'edit', 'replace', 'write', 'edit_file', 'replace_file', 'write_file',
                   'create_file', 'apply_patch', 'patch', 'str_replace', 'insert', 'undo_edit', 'create'}
    action = (command.lstrip().split(None, 1) or [tool.rsplit('.', 1)[-1]])[0]
    if action in write_tools or tool.rsplit('.', 1)[-1] in write_tools:
        return True
    if _modifies_files(command):
        return True
    for part in _comandi(command) + _comandi(command.split('\n', 1)[0]):
        if part[0] in write_tools or part[:2] == ['git', 'apply'] and '--check' not in part:
            return True
    return False


def _write_paths(arguments: dict[str, Any], command: str) -> list[str]:
    """Literal write targets; preserve Windows backslashes on a POSIX engine."""
    shell = command.split('\n', 1)[0] if '<<' in command.split('\n', 1)[0] else command
    lexer = shlex.shlex(shell, posix=True, punctuation_chars=';&|<>')
    lexer.escape = ''
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        tokens = []
    paths = [str(arguments[key]) for key in ('path', 'file_path', 'file') if arguments.get(key)]
    for index, token in enumerate(tokens[:-1]):
        if token in ('--file', '>', '>>'):
            paths.append(tokens[index + 1])
    parts: list[list[str]] = [[]]
    for token in tokens:
        if token in (';', '&', '&&', '|', '||'):
            parts.append([])
        else:
            parts[-1].append(token)
    for words in parts:
        if words and words[0] in ('cp', 'mv', 'install') and len(words) > 1:
            paths.append(words[-1])
        elif words and words[0] in ('sed', 'perl') and any(
                word.startswith('--in-place') or re.fullmatch(r'-[A-Za-z]*i.*', word)
                for word in words[1:]):
            paths.append(words[-1])
        elif words and words[0] in ('touch', 'tee'):
            paths.extend(word for word in words[1:] if not word.startswith('-'))
    # A cat heredoc is file content, not executed Python or an applied patch.
    python = re.search(r"\bpython[\d.]*\s+[^\n]*?<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n(.*?)\n\1(?:\n|$)", command, re.S)
    scripts = [python[2]] if python else []
    for words in parts:
        if words and re.fullmatch(r'python[\d.]*(?:\.exe)?', words[0]) and '-c' in words:
            index = words.index('-c') + 1
            scripts.extend(words[index:index + 1])
    from kairos.core.verifica_completamento import _modifies_files

    for script in scripts:
        try:
            tree = ast.parse(script)
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not _modifies_files('python -c ' + shlex.quote(ast.unparse(node))):
                continue
            target = node.func.value if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Call) else node
            if target.args and isinstance(target.args[0], ast.Constant) and isinstance(target.args[0].value, str):
                paths.append(target.args[0].value)
    patch = str(arguments.get('patch') or arguments.get('input')
                or (command if any('apply_patch' in part for part in parts) else ''))
    paths += re.findall(r'^\*\*\* (?:Update|Add|Delete) File: (.+)$', patch, re.M)
    return [path for path in paths if not path.startswith('/dev/')]  # a device is not a file write


def _repository_path(path: str, *, probe_root: bool = True) -> bool:
    """Compare client paths lexically, without resolving them on the engine host."""
    from kairos.core import client_tools

    if re.match(r'(?i)^(?:\$(?:\{TMPDIR(?::-[^}]+)?\}|TMPDIR|env:(?:TMPDIR|TEMP|TMP))|%(?:TMPDIR|TEMP|TMP)%)(?:[/\\]|$)', path):
        return False
    windows = bool(ntpath.splitdrive(path)[0] or '\\' in path)
    paths = ntpath if windows else posixpath
    path = paths.normpath(path)
    if not windows and (path == '/tmp' or path.startswith('/tmp/')):
        return False
    if not paths.isabs(path):
        return path != '..' and not path.startswith('..' + paths.sep)
    bridge = client_tools.active()
    if probe_root and bridge is not None and 'source_recovery_root' not in bridge.completion_state:
        from kairos.core.router_engine import _client_probe

        bridge.completion_state['source_recovery_root'] = (
            _client_probe('git rev-parse --show-toplevel') or '').strip()
    root = bridge.completion_state.get('source_recovery_root', '') if bridge is not None else ''
    # Unknown client roots must preserve edits; never use the engine's cwd or TMPDIR.
    if not root or not paths.isabs(root):
        return True
    root = paths.normcase(paths.normpath(root))
    try:
        return paths.commonpath([root, paths.normcase(path)]) == root
    except ValueError:  # Different Windows drives.
        return False


def wake_signal(state: dict[str, Any], arguments: dict[str, Any], output: str) -> str:
    """Observe tool arguments, never ask the model to count or identify repeats."""
    from kairos.core.verifica_completamento import _comandi, _executed, _modifies_files

    step = len(state['storia_chiamate'])
    command = str(arguments.get('command') or arguments.get('comando') or '')
    parts = _comandi(command)
    tool = state['storia_chiamate'][-1]['strumento']
    signature = json.dumps([tool, arguments], sort_keys=True, default=str)
    calls = state.setdefault('ciclope_signatures', {})
    calls[signature] = calls.get(signature, 0) + 1
    read = command in ('view', 'read', 'read_file') or tool.rsplit('.', 1)[-1] in ('view', 'read', 'read_file') or not _modifies_files(command) and bool(parts) and all(p[0] in ('cat', 'head', 'tail', 'sed', 'rg', 'grep', 'ls', 'find', 'pwd', 'wc', 'stat') for p in parts)
    writing = writes_files(tool, arguments)
    paths = _write_paths(arguments, command)
    repository_paths = [path for path in paths if _repository_path(path)]
    eligible = not paths or bool(repository_paths)
    edited = writing and eligible
    # Full outputs: the recorded history may keep only a shortened view of each result.
    state['ciclope_outputs_text'] = state.get('ciclope_outputs_text', '') + '\n' + output
    state['ciclope_arguments_text'] = (state.get('ciclope_arguments_text', '') + '\n'
                                       + ' '.join(map(str, arguments.values())))
    if edited:
        state['ciclope_written_text'] = (state.get('ciclope_written_text', '') + '\n'
                                         + ' '.join(map(str, arguments.values())))
    dirty = state.setdefault('ciclope_modified_paths', set())
    restored = False
    for part in parts:
        if part[:2] == ['git', 'restore'] or (part[:2] == ['git', 'checkout'] and not any(flag in part for flag in ('-b', '-B', '--branch'))):
            if '--staged' in part and '--worktree' not in part:
                continue
            targets = part[part.index('--') + 1:] if '--' in part else [p for p in part[2:] if not p.startswith('-')]
            targets = [str(PurePosixPath(target)) for target in targets]
            restored = any(target == '.' or any(
                path == target or path.startswith(target.rstrip('/') + '/') for path in dirty
            ) for target in targets)
    if edited:
        dirty.update(str(PurePosixPath(path)) for path in repository_paths)
    if not writing and _executed(command):
        state['ciclope_last_run'] = step
    # Output markers cannot turn an external scratch write into a repository edit.
    if edited or eligible and any(marker in output[:400] for marker in ('File verified and delivered', 'file written', 'files written', 'PROPOSED CHANGES')):
        state['ciclope_last_edit'] = step
    signals = []
    # Keep useful interventions after actual failure episodes, rather than a
    # permanently active no-edit alarm (e.g. repeated offline installation).
    failed = bool(re.search(r'(?im)^\s*(?:ERROR\b|Traceback \(most recent)|'
                            r'Failed to establish a new connection|\(exit (?:code )?[1-9]\d*\)|exit_code=[1-9]\d*', output))
    state['ciclope_failed_actions'] = state.get('ciclope_failed_actions', 0) + 1 if failed else 0
    if state['ciclope_failed_actions'] == 3:
        signals.append(f'three consecutive failed actions at step {step}')
    # Rewriting overlapping line ranges is observable churn even though every
    # write correctly resets the no-edit clock. Notify once per region episode.
    region = re.match(r"(?:edit|replace) --file (\S+) (\d+)(?::(\d+))?\s", command)
    if region and edited:
        path, start, end = region[1], int(region[2]), int(region[3] or region[2])
        previous = state.get('ciclope_edit_region')
        if previous and previous[0] == path and start <= previous[2] and end >= previous[1]:
            previous = (path, min(start, previous[1]), max(end, previous[2]), previous[3] + 1)
        else:
            previous = (path, start, end, 1)
        state['ciclope_edit_region'] = previous
        if previous[3] == 3:
            signals.append(f'same file region rewritten three times at step {step}')
    if restored:
        signals.append(f'file restoration after recorded modification at step {step}')
    if command and not read and calls[signature] == 3:
        signals.append(f'same command {calls[signature]} times at step {step}')
    if read and calls[signature] == 2:
        signals.append(f'same read repeated at step {step}')
    from kairos import config
    interval = max(1, config.CICLOPE_PASSI_SENZA_EDIT)
    boundary = max(state.get('ciclope_last_edit', 0), state.get('ciclope_no_edit_wake', 0))
    if step - boundary >= interval:
        signals.append(f'{interval} steps without recorded file modification at step {step}')
        state['ciclope_no_edit_wake'] = step
    return '; '.join(signals)


def accept_order(state: dict[str, Any], verdict: Verdetto) -> str:
    """Deliver a fact at the end of the pending result, and remember its boundary."""
    if verdict.uscita != CAMBIA_STRADA:
        return ''
    order = {'stop': verdict.stop, 'try': verdict.attempt,
             'references': list(verdict.riferimenti), 'reason': verdict.motivo}
    if not order['stop'] or not order['try'] or not order['references'] or source_recovery.continues_work(order['stop']):
        return ''
    signature = tuple(' '.join(str(order[key]).casefold().split()) for key in ('stop', 'try'))
    issued = state.setdefault('ciclope_issued_orders', set())
    if signature in issued:
        return ''
    issued.add(signature)
    source_recovery.capture_order(state, verdict.attempt)
    state['ciclope_order'] = order
    state['ciclope_order_step'] = len(state['storia_chiamate'])
    return '\n\n[Ciclope order — recorded decision]\n' + json.dumps(order, ensure_ascii=False) + '\n[/Ciclope order]'


def _noop_step(step: dict[str, Any]) -> bool:
    """Printing a greeting or waiting cannot establish order compliance."""
    arguments = step.get('arguments', '')
    if isinstance(arguments, str):
        try:
            parsed = ast.literal_eval(arguments)
        except (ValueError, SyntaxError):
            parsed = arguments
        if isinstance(parsed, tuple) and len(parsed) == 2 and isinstance(parsed[1], dict):
            arguments = parsed[1]
        elif isinstance(parsed, dict):
            arguments = parsed
    command = (str(arguments.get('command') or arguments.get('comando') or '')
               if isinstance(arguments, dict) else str(arguments))
    if writes_files(str(step.get('tool', '')), {'command': command}):
        return False
    if re.search(r'`|\$\(', command):
        return False
    try:
        shell = shlex.shlex(command, posix=True, punctuation_chars=';&|\n')
        shell.whitespace = ' \t\r'
        shell.whitespace_split = True
        parts: list[list[str]] = [[]]
        for token in shell:
            if set(token) <= set(';&|\n'):
                parts.append([])
            else:
                parts[-1].append(token)
        parts = [part for part in parts if part]
    except ValueError:
        return False
    return bool(parts) and all(part[0] in ('echo', 'printf', 'true', 'false', ':', 'pwd', 'sleep', 'cd')
                               for part in parts)


def model_step(record: dict[str, Any], **references: int) -> dict[str, Any]:
    """Expose recorded tool evidence in English while preserving internal history keys."""
    return {**references, 'tool': record['strumento'], 'arguments': record['argomenti'],
            'output': record['esito']}


def check_order(state: dict[str, Any]) -> Verdetto | None:
    """Only the order and subsequent tool steps belong in the compliance check."""
    from .ciclope import check_order as judge

    from kairos.core.proof_runs import step_facts

    boundary = max(state['ciclope_order_step'], state.get('ciclope_checked_step', 0))
    # Facts over the whole run: an edit without --file names the file opened earlier.
    facts = step_facts(state['storia_chiamate'])
    steps = [{**model_step(step, step=boundary + n), 'engine_record': facts[boundary + n - 1]}
             for n, step in enumerate(state['storia_chiamate'][boundary:], start=1)]
    if not steps:
        return None
    meaningful = [step for step in steps if not _noop_step(step)]
    verdict = (judge(state['ciclope_order'], meaningful) if meaningful else
               Verdetto('ignored', 'Only no-op commands followed the order.'))
    if verdict is None:
        return None
    if verdict.uscita == 'executed' and not source_recovery.has_new_diff(state):
        verdict = Verdetto('ignored', 'No new working-tree diff on the named source since the order; execution is unproved.')
    state['ciclope_checked_step'] = len(state['storia_chiamate'])
    state['ciclope_compliance_steps'] = list(steps)
    if verdict.uscita == 'executed':
        state.pop('ciclope_order', None)
        state['ciclope_ignored'] = 0
    else:
        state['ciclope_ignored'] = state.get('ciclope_ignored', 0) + 1
        # Keep the same order and its original boundary for the next check.
    return verdict


def observe(state: dict[str, Any], arguments: dict[str, Any], output: str,
            new_evidence: bool, ask: Callable[[str], Verdetto | None]) -> str:
    """Record judgements, deliver orders and request the existing controlled review stop."""
    from kairos.core import guardia_uscita

    turn = guardia_uscita.stato_estensioni()
    history = state['storia_chiamate']
    histories = turn.setdefault('completion_histories', [])
    if not any(previous is history for previous in histories):
        histories.append(history)
    turn['completion_history'] = [record for previous in histories for record in previous]
    suffix = ''
    signal = wake_signal(state, arguments, output)
    from kairos.core import client_tools

    bridge = client_tools.active()
    budget = bridge.completion_state.pop('budget_review_pending', '') if bridge is not None else ''
    if budget and bridge.completion_state.get('reviewed_work_step') == client_tools.work_step(bridge):
        # The worker only read since the Demiurge's last verdict: no second review of the same work.
        budget = ''
    if budget:
        signal = ('The client step budget reached a review threshold. Judge the current diff now; '
                  'the Demiurge will decide whether the work is complete.\n' + budget)
    if state.get("ciclope_order") or new_evidence or signal or len(history) % PERIOD == 0:
        record = None
        if state.get("ciclope_order") and not budget:
            verdict = check_order(state)
        else:
            verdict = ask(signal or "Assess progress separately from completion. If the whole request looks verified, "
                "propose looks_done with numbered result references; the Demiurge decides completion.")
        if verdict is not None:
            verdict = _clean_verdict(verdict, state)
            reported = verdict
            verdict = progress_needs_artefact(state, verdict)
            verdict = repeated_stall_course(verdict, len(history))
            verdict = source_recovery.blocked_course(state, verdict)
            stalls = stall_run(verdict)
            if verdict.uscita == SEMBRA_FATTO:
                from kairos.core.verifica_completamento import (
                    completion_failure, completion_notice, stato_riproduzione, open_completion_objection)

                failure = completion_failure(turn['completion_history'], verdict.motivo)
                if failure:
                    failure = (completion_notice(turn['completion_history'], verdict.motivo,
                                                 stato_riproduzione(), failure=failure)
                               or open_completion_objection(failure))
                absent = declared_but_absent(state)
                # The request names them; no write carried them: not complete yet, the worker decides.
                facts = ([failure] if failure else []) + (
                    ["Declared by the request but absent from every recorded file change: " + ", ".join(absent)]
                    if absent else [])
                if facts:
                    verdict = Verdetto(AVANZA, ". ".join(facts + [verdict.motivo]), riferimenti=verdict.riferimenti)
            # Consecutive looks_done with no edit in between: the closing review is due now.
            mark = state.get('ciclope_last_edit', 0)
            streak = state.get('looks_done_streak', (0, mark))
            streak = (streak[0] + 1 if streak[1] == mark else 1, mark) if verdict.uscita == 'looks_done' else (0, mark)
            state['looks_done_streak'] = streak
            record = {"outcome": verdict.uscita, "reason": verdict.motivo,
                      "references": list(verdict.riferimenti), "observed": [state.get("ciclope_order_step", 0) + 1 if state.get("ciclope_order") else 1, len(history)]}
            if reported.uscita == AVANZA and verdict.uscita != AVANZA:
                # La classificazione cambia, ma l'osservazione del giudice arriva comunque al lettore.
                record['reported_outcome'] = reported.uscita
                record['reported_reason'] = reported.motivo
            if verdict.uscita == 'ignored':
                # Segnale stabile anche per i verdetti deterministici, senza chiamata al modello.
                record['signal'] = 'ciclope_order_ignored'
            state.setdefault("verdetti_ciclope", []).append(record)
            delivered_order = accept_order(state, verdict)
            suffix += delivered_order or ("\n[Ciclope judgment] " + json.dumps(record, ensure_ascii=False))
            if verdict.uscita == AVANZA:
                state['ciclope_avvisi'] = 0
            elif verdict.uscita in (GIRA_A_VUOTO, NON_CE_LA_FACCIAMO):
                from kairos.core import client_tools
                if client_tools.protected():
                    from agno.exceptions import StopAgentRun
                    from kairos.core.daimon import _FERMATA, _gira_a_vuoto_ripetuto
                    state['ciclope_avvisi'] = state.get('ciclope_avvisi', 0) + 1
                    if (verdict.uscita == NON_CE_LA_FACCIAMO or state['ciclope_avvisi'] >= 2
                            or _gira_a_vuoto_ripetuto(verdict)):
                        raise StopAgentRun(_FERMATA + verdict.motivo)
                suffix += f"\n[Ciclope warns] {verdict.motivo}"
            if state.get("ciclope_ignored", 0) >= 2:
                turn["completion_review"] = {
                    "reason": "ciclope_order_ignored", "verdict": record,
                    "order": state["ciclope_order"], "evidence": [],
                    "referenced_results": state.get("ciclope_compliance_steps", []),
                    "verdicts": list(state.get("verdetti_ciclope", [])),
                }
                state["completion_stop"] = True
            elif (stalls >= STALL_HANDOFF and not client_tools.protected()
                    and not turn.get("ciclope_stall_handoff") and not turn.get("completion_review")):
                # Once per turn: the planner replans, the worker does not read on.
                turn["ciclope_stall_handoff"] = True
                turn["completion_review"] = {
                    "reason": "repeated_stalled", "verdict": record, "evidence": [],
                    "referenced_results": [model_step(history[n - 1], result_ref=n)
                                           for n in sorted(set(record["references"])) if 1 <= n <= len(history)],
                    "verdicts": list(state.get("verdetti_ciclope", [])),
                }
                state["completion_stop"] = True
            elif streak[0] >= 3 and not turn.get("completion_review"):
                turn["completion_review"] = {
                    "reason": "repeated_looks_done", "verdict": record, "evidence": [],
                    "referenced_results": [model_step(history[n - 1], result_ref=n)
                                           for n in sorted(set(record["references"])) if 1 <= n <= len(history)],
                    "verdicts": list(state.get("verdetti_ciclope", [])),
                }
                state["completion_stop"] = True
        evidence = state.get("completion_evidence", [])
        # Runner evidence initiates review; Ciclope's opinion cannot veto the check.
        if new_evidence and evidence and state.get("ciclope_ignored", 0) < 2:
            refs = [n for n in record["references"] if 1 <= n <= len(history)] if record else []
            refs = sorted(set(refs + [p["result_ref"] for p in evidence]))
            turn["completion_review"] = {
                "verdict": record, "evidence": list(evidence),
                "referenced_results": [model_step(history[n - 1], result_ref=n) for n in refs],
                "verdicts": list(state.get("verdetti_ciclope", [])),
            }
            state["completion_stop"] = True
        if budget:
            turn['completion_review'] = {
                'reason': 'client_step_budget', 'verdict': record, 'evidence': [],
                'referenced_results': [model_step(history[-1], result_ref=len(history)),
                                       {'output': budget}],
                'verdicts': list(state.get('verdetti_ciclope', [])),
            }
            state['completion_stop'] = True
        _measure_locations(state, turn.get("completion_review"))
    # The engine counted a long streak of client steps (read-only, or changing no file): the
    # planner gets it as a fact. Both facts reached on the same step travel in one review.
    for key, reason in (('read_streak_review', 'read_only_streak'),
                        ('no_change_streak_review', 'no_change_streak')):
        reading = bridge.completion_state.pop(key, '') if bridge is not None else ''
        if not reading:
            continue
        proposal = turn.get('completion_review')
        if proposal:
            proposal.setdefault('referenced_results', []).append({'output': reading})
        else:
            turn['completion_review'] = proposal = {
                'reason': reason, 'verdict': None, 'evidence': [],
                'referenced_results': [model_step(history[-1], result_ref=len(history)),
                                       {'output': reading}],
                'verdicts': list(state.get('verdetti_ciclope', [])),
            }
        state['completion_stop'] = True
        _measure_locations(state, proposal)
    return suffix + _final_steps_order(state)


def _measure_locations(state: dict[str, Any], proposal: dict[str, Any] | None) -> None:
    """Attach the repository location measurement to a review, once."""
    if proposal and "location_measurement" not in proposal:
        from .completion_locations import review_locations

        measured = review_locations(state)
        proposal["location_measurement"] = measured["location_measurement"]
        if measured["location_facts"]:
            proposal.setdefault("referenced_results", []).append(measured)


def _edit_follows_test(command: str) -> bool:
    """True only when a file write follows a test runner in the same command.

    If the order cannot be read from the command text, the same step counts as tested.
    """
    from kairos.core.verifica_completamento import (
        _modifies_files, _pytest_run, _shell_segments, runner_di)

    parts = _shell_segments(command)
    if not parts:
        return False
    last_test = last_edit = -1
    for index, argv in enumerate(parts):
        text = shlex.join(argv)
        if runner_di(text) or _pytest_run(text):
            last_test = index
        if _modifies_files(text):
            last_edit = index
    return last_test >= 0 and last_edit > last_test


def _final_steps_order(state: dict[str, Any]) -> str:
    """Near the client's step cap, edits not covered by a later test run come before delivery."""
    from kairos import config
    from kairos.core import client_tools
    from kairos.core.verifica_completamento import _pytest_run, recorded_command, runner_di

    bridge = client_tools.active()
    if (bridge is None or bridge.remaining_steps is None or bridge.remaining_steps > config.CICLOPE_PASSI_FINALI
            or state.get('final_steps_ordered') or not state.get('ciclope_last_edit')):
        return ''
    history = state['storia_chiamate']
    last_edit = state['ciclope_last_edit']
    last_test = max((n for n, record in enumerate(history, 1)
                     if runner_di(recorded_command(record)) or _pytest_run(recorded_command(record))), default=0)
    # Stesso passo: modifica e test nello stesso comando contano come verificati, salvo
    # che il testo mostri la modifica DOPO il test (pytest ... && sed -i ...).
    if last_test > last_edit or (
            last_test == last_edit and last_edit <= len(history)
            and not _edit_follows_test(recorded_command(history[last_edit - 1]))):
        return ''
    state['final_steps_ordered'] = True
    return (f"\n[engine fact] {bridge.remaining_steps} client steps remain; files were edited at step "
            f"{last_edit}, after the last test run (step {last_test or 'none'}). "
            "Next: run the tests of the changed module, then submit. No further edits.")
