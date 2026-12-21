"""Bounded repository-test evidence for Dedalo's existing verification gate.

Selection uses received file provenance, reverse imports and test-layout conventions.
Runner adapters live here, outside the router. No task or model names participate.
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import tarfile
import time
import uuid
from pathlib import Path
from typing import Any

MAX_FILES = 8
MAX_SCAN_FILES = 2000
MAX_SECONDS = 40.0
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024


def _git(project: Path, *args: str, timeout: float = 5) -> bytes:
    return subprocess.run(['git', '-c', 'safe.directory=*', *args], cwd=project,
                          capture_output=True, check=True, timeout=timeout).stdout


def _test_file(name: str) -> bool:
    from kairos.extensions.observability import dedalo_esecuzioni as executions
    return executions.e_file_di_test(name) and Path(name).name != 'conftest.py'


def select_tests(
    project: Path, changed: list[str], received: list[str], deadline: float,
    original_tests: dict[str, str] | None = None,
) -> tuple[list[str], bool]:
    """Follow reverse local imports, then rank name/layout matches; never read test assertions."""
    from kairos.extensions.daimones.core.dedalo import dedalo
    from kairos.extensions.observability import dedalo_esecuzioni as executions

    names = [n for n in received if n and not set(Path(n).parts) & executions._ESCLUSI]
    truncated = len(names) > MAX_SCAN_FILES
    names = sorted(names)[:MAX_SCAN_FILES]
    sources = [project / n for n in names if not (project / n).is_symlink()]
    affected = {project / n for n in changed}
    imports: dict[Path, set[Path]] = {}
    for path in sources:
        if time.monotonic() >= deadline:
            truncated = True
            break
        try:
            original = (original_tests or {}).get(path.relative_to(project).as_posix())
            if original is not None or path.stat().st_size <= 128_000:
                imports[path] = set(dedalo.moduli_importati(project, path, sources, content=original))
        except (OSError, UnicodeError, ValueError):
            continue
    for _ in range(8):
        more = {p for p, deps in imports.items() if deps & affected}
        if more <= affected:
            break
        affected |= more
    matches = []
    for name in names:
        if not _test_file(name):
            continue
        p = Path(name)
        stem = re.sub(r'(^test[_-]?|[_-]?(test|spec)$)', '', p.stem, flags=re.I).lstrip('_').lower()
        by_name = any(
            stem == Path(n).stem.lstrip('_').lower()
            or stem == '_'.join(Path(n).with_suffix('').parts[-2:]).lstrip('_').lower()
            for n in changed
        )
        if project / name in affected or by_name:
            matches.append((0 if project / name in affected else 1, name))
    selected = [n for _, n in sorted(matches)[:MAX_FILES]]
    return selected, truncated or len(matches) > MAX_FILES


def _unittest_only(path: Path) -> bool:
    """Riconosce TestCase senza importare il test o interpretarne le asserzioni."""
    if path.is_symlink() or path.stat().st_size > 128_000:
        return False
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except (SyntaxError, UnicodeError):
        return False
    modules = {a.asname or a.name for n in tree.body if isinstance(n, ast.Import)
               for a in n.names if a.name == 'unittest'}
    cases = {a.asname or a.name for n in tree.body if isinstance(n, ast.ImportFrom)
             and n.module == 'unittest' for a in n.names if a.name == 'TestCase'}
    found = False
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test'):
            return False
        if isinstance(node, ast.ClassDef):
            is_case = any(isinstance(b, ast.Name) and b.id in cases
                          or isinstance(b, ast.Attribute) and b.attr == 'TestCase'
                          and isinstance(b.value, ast.Name) and b.value.id in modules
                          for b in node.bases)
            if is_case:
                cases.add(node.name)
                found = True
            elif node.name.startswith('Test'):
                return False
    return found


def runner_command(project: Path, tests: list[str], events: list[dict[str, Any]]) -> list[str]:
    """Reuse a detected runner, with fresh file selectors instead of model filters."""
    from kairos.extensions.daimones.core.dedalo import dedalo

    commands = [e.get('comando', []) for e in events
                if e.get('test') and not e.get('project_test_phase')
                and (Path(e.get('gabbia', '')) / e.get('cwd', '')).resolve() == project.resolve()]
    for argv in reversed(commands):
        if not argv:
            continue
        prog = Path(argv[0]).stem
        if prog in {'pytest', 'py.test'} or argv[1:3] == ['-m', 'pytest']:
            return [dedalo._python_del_progetto(project), '-m', 'pytest', '-q', '--tb=short', *tests]
        if argv[1:3] == ['-m', 'unittest']:
            return [dedalo._python_del_progetto(project), '-m', 'unittest', *tests]
        if prog in {'npm', 'pnpm', 'yarn'} and 'test' in argv:
            return [argv[0], 'test', '--', *tests]
        if prog in {'jest', 'vitest', 'mocha'}:
            return [argv[0], *(['run'] if prog == 'vitest' else []), *tests]
        if prog == 'go' and argv[1:2] == ['test']:
            return ['go', 'test', *sorted({'./' + str(Path(n).parent) for n in tests})]
    # The project can declare its runner even when Dedalo only ran a private check.
    configs = ['pytest.ini', '.pytest.ini', 'pyproject.toml', 'setup.cfg', 'tox.ini']
    for name in configs:
        p = project / name
        if p.is_file() and not p.is_symlink() and p.stat().st_size < 128_000:
            text = p.read_text(encoding='utf-8', errors='replace')
            if name in {'pytest.ini', '.pytest.ini'} or re.search(r'\bpytest\b', text):
                return [dedalo._python_del_progetto(project), '-m', 'pytest', '-q', '--tb=short', *tests]
    if tests and all(Path(n).suffix == '.py' for n in tests):
        python = dedalo._python_del_progetto(project)
        conventional = any(Path(n).match('test_*.py') or Path(n).match('*_test.py') for n in tests)
        conftest = any((parent / 'conftest.py').is_file() for n in tests
                       for parent in (project / n).parents
                       if parent == project or project in parent.parents)
        if conventional or conftest:
            # La sonda usa anche il contenitore dell'esecutore, se configurato.
            try:
                probe = dedalo._esegui_figlio(
                    [python, '-c', 'import pytest'], project, timeout=3,
                    project_test_phase='runner')
                if probe.returncode == 0:
                    return [python, '-m', 'pytest', '-q', '--tb=short', *tests]
            except (OSError, subprocess.SubprocessError):
                return []
        if all(_unittest_only(project / n) for n in tests):
            return [python, '-m', 'unittest', *tests]
    return []


def _snapshot(project: Path, head: str, folder: Path, deadline: float) -> Path:
    """Materialize the engine checkpoint without checkout/reset or touching live files.

    Keep snapshots under .git for inspection. Refuse links and oversized archives;
    dependencies stay with the detected interpreter, never copied or installed.
    """
    archive_path = folder / 'base.tar'
    with archive_path.open('xb') as out:
        subprocess.run(['git', '-c', 'safe.directory=*', 'archive', '--format=tar', head], cwd=project,
                       stdout=out, stderr=subprocess.PIPE, check=True,
                       timeout=max(.01, deadline - time.monotonic()))
    if archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError('baseline archive exceeds byte cap')
    base = folder / 'base'
    base.mkdir()
    total = 0
    with tarfile.open(archive_path) as archive:
        for member in archive:
            if time.monotonic() >= deadline:
                raise TimeoutError('baseline extraction time cap')
            total += member.size
            dest = base / member.name
            if not dest.resolve().is_relative_to(base.resolve()):
                raise ValueError('unsafe baseline path')
            if total > MAX_ARCHIVE_BYTES:
                raise ValueError('baseline extraction byte cap')
            if member.isdir():
                dest.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                dest.parent.mkdir(parents=True, exist_ok=True)
                stream = archive.extractfile(member)
                if stream is not None:
                    dest.write_bytes(stream.read())
                    dest.chmod(member.mode & 0o777)
            else:
                raise ValueError('baseline contains unsupported links')
    return base


def _failure_names(output: str) -> list[str]:
    """Identities from runner result records; never match test bodies or expected values."""
    names = re.findall(r'(?m)^(?:FAILED|ERROR)\s+(\S+)', output)
    # unittest records are `FAIL: test_x (module.Case.test_x)`; runner prose such as
    # `ERROR: while parsing ...` is not a test identity.
    names += re.findall(r'(?m)^(?:FAIL|ERROR):\s+(\w[\w.]*(?:\s+\([\w.]+\))?(?:\s+\[.*\])?)\s*$', output)
    names += re.findall(r'(?m)^--- FAIL:\s+(\S+)', output)
    return sorted(set(names))


def _executed_nothing(run: dict[str, Any]) -> bool:
    """A finished non-zero run that reports no test outcome at all (usage, config or setup error)."""
    return bool(run['exit_code'] not in (0, None) and not run['error'] and not run['failing_tests']
                and not any(run.get(k) for k in ('passati', 'falliti', 'errori')))


def preexisting_failure(event: dict[str, Any], evidence: dict[str, Any] | None) -> bool:
    """Exempt only completed named failures reproduced on the same baseline selection."""
    if not evidence or evidence.get('status') != 'pre-existing failures':
        return False
    names = set(_failure_names(event.get('output', '')))
    return bool(event.get('exit_code') not in (0, None) and not event.get('errore')
                and not event.get('errori') and names and event.get('falliti') == len(names)
                and names <= set(evidence.get('baseline', {}).get('failing_tests', [])))


def _run(command: list[str], project: Path, cwd: Path, deadline: float, phase: str, folder: Path) -> dict[str, Any]:
    from kairos.extensions.daimones.core.dedalo import dedalo
    from kairos.extensions.observability import dedalo_esecuzioni as executions

    start = time.monotonic()
    result: dict[str, Any] = {'command': command, 'exit_code': None, 'error': None}
    try:
        if start >= deadline:
            raise TimeoutError('project tests wall time cap')
        env = {'PYTHONPYCACHEPREFIX': str(folder / ('pycache-' + phase)),
               'PYTHONPATH': str(cwd) + os.pathsep + str(cwd / 'src')}
        proc = dedalo._esegui_figlio(command, project, timeout=deadline - start,
                                    cartella=cwd, project_test_phase=phase, environment=env)
        result['exit_code'] = proc.returncode
        output = (proc.stdout or '') + '\n' + (proc.stderr or '')
    except (OSError, subprocess.SubprocessError, TimeoutError) as exc:
        result['error'] = type(exc).__name__
        output = '\n'.join(x.decode('utf-8', 'replace') if isinstance(x, bytes) else (x or '')
                           for x in (getattr(exc, 'stdout', ''), getattr(exc, 'stderr', '')))
    counts = executions.dati_test(command, output)
    if counts['passati'] is None and executions._NON_UN_FALLIMENTO.search(output):
        counts['passati'] = 0
    result.update(failing_tests=_failure_names(output), output_tail=output[-2500:],
                  duration_ms=round((time.monotonic() - start) * 1000, 3), **counts)
    result['successful'] = bool(not result['error'] and executions._verde({**result, 'output': output}))
    return result


def ensure_project_tests(
    turn: tuple[str, str, int | str] | None, project: Path, events: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Add authoritative, cached evidence to the same turn register used by Demiurgo."""
    from kairos.core import guardia_uscita
    from kairos.extensions.observability import dedalo_esecuzioni as executions
    from kairos.extensions.observability import traccia_gusci

    state = guardia_uscita.stato_estensioni()
    head = state.get('dedalo_testa_turno', {}).get(project.name)
    # Historical reads do not execute processes in someone else's turn.
    if not head or turn != traccia_gusci.identita_turno():
        return None
    fingerprint = executions.impronta_albero(project)
    cache = state.setdefault('dedalo_project_tests', {})
    key = (str(project.resolve()), head, fingerprint)
    if key in cache:
        return cache[key]
    started = time.monotonic()
    deadline = started + MAX_SECONDS
    result: dict[str, Any] = {'tipo': 'dedalo_project_tests', 'verifica': '', 'test': False, 'exit_code': None,
        'gabbia': str(project.parent), 'cwd': project.name, 'impronta': fingerprint,
        'origine': 'gabbia', 'errore': None, 'output': '',
        'passati': None, 'falliti': None, 'errori': None,
        'impronta_dopo': fingerprint, 'comando': [], 'status': 'unavailable', 'blocking': False,
        'files': [], 'file_cap': MAX_FILES, 'wall_time_cap_s': MAX_SECONDS,
        'scan_file_cap': MAX_SCAN_FILES, 'archive_byte_cap': MAX_ARCHIVE_BYTES}
    try:
        if fingerprint is None:
            raise ValueError('delivery fingerprint unavailable')
        changed = executions._sorgenti_cambiati(project, head)
        if changed is None:
            raise ValueError('changed source inventory unavailable')
        received = _git(project, 'ls-tree', '-r', '--name-only', '-z', head).decode('utf-8').split('\0')
        modified_tests = [n for n in _git(project, 'diff', '--name-only', '-z', head, '--').decode('utf-8').split('\0')
                          if n in received and _test_file(n)]
        originals = {}
        for name in modified_tests[:MAX_SCAN_FILES]:
            remaining = min(deadline, started + 5) - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('received test inventory time cap')
            originals[name] = _git(project, 'show', f'{head}:{name}', timeout=remaining).decode('utf-8', 'replace')
        tests, truncated = select_tests(project, changed, received, min(deadline, started + 5), originals)
        result.update(files=tests, selection_capped=truncated)
        if not tests:
            result['status'] = 'selection limit reached' if truncated else 'no related existing tests'
            result['blocking'] = truncated
        elif set(tests) & set(modified_tests):
            result.update(status='received test files changed', blocking=True)
        else:
            command = runner_command(project, tests, events)
            result['comando'] = command
            if not command:
                result['status'] = 'runner unavailable'
            else:
                folder = project / '.git' / 'kairos_project_tests' / uuid.uuid4().hex
                folder.mkdir(parents=True)
                # Current tests always run, even if the baseline cannot be materialized.
                current = _run(command, project, project, started + MAX_SECONDS / 2, 'current', folder)
                result['current'] = current
                result['current_event'] = next((e for e in reversed(state.get('dedalo_esecuzioni', []))
                    if e.get('project_test_phase') == 'current'
                    and (Path(e['gabbia']) / e['cwd']).resolve() == project.resolve()), {})
                unavailable = (current['error'] == 'FileNotFoundError' or
                               current['exit_code'] not in (0, None) and re.search(r'No module named (?:pytest|unittest)|command not found|not recognized',
                                         current['output_tail']))
                if unavailable:
                    result['status'] = 'runner unavailable'
                elif current['successful']:
                    result.update(status='passed', blocking=False)
                else:
                    result.update(status='failed', blocking=True)
                    try:
                        base = _snapshot(project, head, folder, deadline)
                        baseline = _run(command, project, base, deadline, 'baseline', folder)
                        result['baseline'] = baseline
                        failures = set(current['failing_tests'])
                        # Named failures only: a timeout or collection error can never be exempted.
                        if (current['exit_code'] not in (0, None) and not current['error']
                                and not current['errori'] and failures
                                and current['falliti'] == len(failures)
                                and baseline['exit_code'] not in (0, None) and not baseline['error']
                                and not baseline['errori']
                                and failures <= set(baseline['failing_tests'])):
                            result.update(status='pre-existing failures', blocking=False)
                    except (OSError, ValueError, subprocess.SubprocessError, TimeoutError) as exc:
                        result['baseline_error'] = str(exc)
                    # No test ran, so the run says nothing about the change. It still blocks
                    # when the baseline did run tests: then the change broke collection.
                    baseline = result.get('baseline')
                    if _executed_nothing(current) and (baseline is None or _executed_nothing(baseline)):
                        result.update(status='not executed', blocking=False)
                result['impronta_dopo'] = result['current_event'].get('impronta_dopo')
                if (result['impronta_dopo'] != fingerprint
                        or executions.impronta_albero(project) != fingerprint):
                    result.update(status='test changed delivery files', blocking=True)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        result.update(status='evidence unavailable', blocking=True, error=str(exc))
    result['duration_ms'] = round((time.monotonic() - started) * 1000, 3)
    cache[key] = result
    state.setdefault('dedalo_esecuzioni', []).append(result)
    if turn:
        executions.registra(turn, result)
    else:
        traccia_gusci.registra_esecuzione(result)
    guardia_uscita.scatto('dedalo.project_tests', result)
    return result


def signal(result: dict[str, Any]) -> str:
    """Facts only, appended to the existing C verification signal."""
    rows = [f"project tests: {result['status']}; files={json.dumps(result['files'])}; "
            f"duration_ms={result['duration_ms']}; file_cap={result['file_cap']}; "
            f"wall_time_cap_s={result['wall_time_cap_s']}; selection_capped={result.get('selection_capped', False)}"]
    for phase in ('current', 'baseline'):
        if phase in result:
            run = result[phase]
            if result['status'] == 'not executed':
                # Setup tracebacks are environment facts, not work for the next cycle.
                rows.append(f"{phase}: command={json.dumps(run['command'])}; exit_code={run['exit_code']}; "
                            'no test was executed')
                continue
            rows.append(f"{phase}: command={json.dumps(run['command'])}\nexit_code={run['exit_code']}; "
                        f"error={run['error']}; failing_tests={json.dumps(run['failing_tests'])}\n"
                        f"output:\n{run['output_tail']}")
    for key in ('error', 'baseline_error'):
        if key in result:
            rows.append(f'{key}: {result[key]}')
    return '\n'.join(rows)
