"""Here-documents written to a file: every form records the file's text, and the first-edit gate sees it."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest

from kairos.core import guardia_uscita, proof_runs, router_engine

_BODY = 'from pkg.mod import f\nassert f() == 2\n'
_FORMS = [
    "cat > t_check.py << 'EOF'\n{body}EOF",
    "cat << 'EOF' > t_check.py\n{body}EOF",
    'cat <<"EOF" >t_check.py\n{body}EOF',
    'cat <<EOF > t_check.py\n{body}EOF',
    "cat <<-'EOF' > t_check.py\n{tabbed}\tEOF",
]


def _command(form: str) -> str:
    return form.format(body=_BODY, tabbed=''.join('\t' + line + '\n' for line in _BODY.splitlines()))


@pytest.mark.parametrize('form', _FORMS)
def test_every_heredoc_form_records_the_file_text(form: str) -> None:
    texts: dict[str, str] = {}
    proof_runs._script_texts(_command(form), {}, texts)
    assert texts == {'t_check.py': _BODY}


def test_append_and_here_string_are_not_whole_writes() -> None:
    texts: dict[str, str] = {}
    proof_runs._script_texts(f"cat << 'EOF' >> t.py\n{_BODY}EOF", {}, texts)
    proof_runs._script_texts('cat <<< "x" > t.py', {}, texts)
    assert texts == {}


def test_header_cd_is_resolved_once() -> None:
    texts: dict[str, str] = {}
    proof_runs._script_texts(f"cd sub && cat << 'EOF' > t.py\n{_BODY}EOF", {'cwd': '/w'}, texts)
    assert texts == {'/w/sub/t.py': _BODY}


@pytest.mark.parametrize('stdin', [
    "<< 'EOF'\nprint(1)\nEOF", '<<EOF\nprint(1)\nEOF',
    '<<< "print(1)"', '<<<"print(1)"', '< input.py', '<input.py',
])
@pytest.mark.parametrize('interpreter', ['python3', 'sh'])
def test_stdin_redirection_is_not_a_script_file(
        monkeypatch: pytest.MonkeyPatch, stdin: str, interpreter: str) -> None:
    probed: list[list[str]] = []
    monkeypatch.setattr(proof_runs, '_measured_source_paths', lambda arguments: set())

    def tracked(paths: list[str], **kwargs: Any) -> bool:
        probed.append(paths)
        return True

    monkeypatch.setattr(proof_runs, '_tracked_by_git', tracked)
    record = {'strumento': 'bash', 'argomenti': {'command': f'{interpreter} {stdin}'}}
    assert proof_runs.runs_repository_code(record, []) is False
    assert probed == []
    record['argomenti']['command'] = f'{interpreter} input.py'
    assert proof_runs.runs_repository_code(record, []) is True
    assert probed == [['input.py']]


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True)


posix = pytest.mark.skipif(shutil.which('sh') is None or shutil.which('git') is None, reason='needs sh and git')


@pytest.fixture()
def repo(monkeypatch: Any) -> Any:
    # Outside /tmp: the gate treats /tmp as the worker's scratch area, never as source.
    base = Path(tempfile.mkdtemp(dir='/var/tmp' if Path('/var/tmp').is_dir() else None))
    root = base / 'repo'
    (root / 'pkg').mkdir(parents=True)
    (root / 'pkg' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'pkg' / 'mod.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    _git(root, 'init', '-q')
    _git(root, 'add', '.')
    _git(root, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'init')
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: subprocess.run(
        ['sh', '-c', command], cwd=root, capture_output=True, text=True).stdout)
    monkeypatch.setattr(guardia_uscita, 'scatto', lambda *a, **k: None)
    yield root
    shutil.rmtree(base, ignore_errors=True)


@posix
@pytest.mark.parametrize('form', _FORMS)
def test_red_check_written_by_heredoc_opens_the_gate(form: str, repo: Path) -> None:
    traceback = ('Traceback (most recent call last):\n  File "t_check.py", line 2, in <module>\n'
                 '    assert f() == 2\nAssertionError\n')
    state: dict[str, Any] = {'completion_history': [
        {'strumento': 'bash', 'argomenti': {'command': _command(form), 'cwd': str(repo)}, 'esito': '', 'exit_code': 0},
        {'strumento': 'bash', 'argomenti': {'command': 'python t_check.py', 'cwd': str(repo)},
         'esito': traceback, 'exit_code': 1},
    ]}
    assert [run['step'] for run in proof_runs.red_proofs(state['completion_history'])] == [2]
    edit = {'command': "sed -i 's/return 1/return 2/' pkg/mod.py", 'cwd': str(repo)}
    assert proof_runs.first_edit_refusal(state, 'bash', edit) == ''


@posix
@pytest.mark.parametrize('form', _FORMS)
def test_new_file_written_whole_by_heredoc_is_not_refused(form: str, repo: Path) -> None:
    command = _command(form).replace('t_check.py', 'pkg/new.py')
    state: dict[str, Any] = {'completion_history': []}
    assert proof_runs.first_edit_refusal(state, 'bash', {'command': command, 'cwd': str(repo)}) == ''
