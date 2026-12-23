"""«Declared by the request but absent»: what the request declares and what the delivery carries."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from kairos.core import client_tools, guardia_uscita
from kairos.extensions.daimones.core.ciclope import ciclope_guard as cg

from client_shell import SH, client_env

_SCRIPT_REQUEST = '''Here is a minimal reproducer (save it as `demo.py`):

```python
import lib

def demo(flag):
    print(lib.run(flag))

demo(True)
```

Running `./demo.py` prints the wrong value, and so does `python demo.py --flag`.
'''


def test_script_helper_named_only_as_a_file_is_not_declared():
    assert cg.declared_identifiers(_SCRIPT_REQUEST) == []


def test_script_helper_the_prose_names_stays_declared():
    assert cg.declared_identifiers(_SCRIPT_REQUEST + '\nPlease add a public `demo()` to the library.\n') == ['demo']


needs_git = pytest.mark.skipif(shutil.which('git') is None, reason='the check reads git')


def _repo(path: Path) -> Path:
    (path / 'pkg').mkdir()
    (path / 'pkg' / 'client.py').write_text('def connect(host, port):\n    return (host, port)\n')
    for command in (['git', 'init', '-q'], ['git', 'add', '-A'],
                    ['git', '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'base']):
        subprocess.run(command, cwd=path, check=True)
    return path


def _absent(repo: Path, *names: str) -> list[str]:
    out = subprocess.run([sys.executable, '-c', cg.DECLARED_CHECK, '--list', *names], cwd=repo,
                         capture_output=True, text=True).stdout
    return out.split('KAIROS_ABSENT:', 1)[1].split()


@needs_git
def test_untracked_reproduction_scripts_do_not_deliver_a_name(tmp_path):
    repo = _repo(tmp_path)
    (repo / 'repro.py').write_text('def connect(*a, **k):\n    pass\n')
    (repo / 'scripts').mkdir()
    (repo / 'scripts' / 'try_timeout.py').write_text('from pkg.client import connect\nconnect("h", 1, timeout=2)\n')
    (repo / 'tests').mkdir()
    (repo / 'tests' / 'test_timeout.py').write_text('def connect(*a, **k):\n    pass\n')
    assert _absent(repo, 'connect') == ['connect']


@needs_git
def test_new_source_file_or_edited_definition_delivers_a_name(tmp_path):
    repo = _repo(tmp_path)
    (repo / 'pkg' / 'hop.py').write_text('def open_hop(target, timeout=None):\n    return target\n')
    assert _absent(repo, 'open_hop', 'connect') == ['connect']
    (repo / 'pkg' / 'client.py').write_text('def connect(host, port, timeout=None):\n    return (host, port)\n')
    assert _absent(repo, 'open_hop', 'connect') == []


@needs_git
@pytest.mark.skipif(SH is None, reason='the probe command line is POSIX sh')
def test_reading_the_original_source_does_not_count_as_delivered(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    (repo / 'repro.py').write_text('from pkg.client import connect\nconnect("h", 1, timeout=2)\n')
    request = '## Interface\n\nType: Function\nName: connect\nInput: host, port, timeout=None\n'
    monkeypatch.setattr(client_tools, 'cached_diff_probe', lambda command: subprocess.run(
        [SH, '-c', command], cwd=repo, capture_output=True, text=True, env=client_env()).stdout)
    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(materiale_utente=request))
    try:
        state = {'ciclope_outputs_text': 'def connect(host, port):\n    return (host, port)\n',
                 'ciclope_written_text': "cat > repro.py << 'EOF'\nconnect('h', 1, timeout=2)\nEOF"}
        assert cg.declared_but_absent(state) == ['connect']
        (repo / 'pkg' / 'client.py').write_text('def connect(host, port, timeout=None):\n    return (host, port)\n')
        assert cg.declared_but_absent(state) == []
    finally:
        guardia_uscita._correnti.reset(token)


def test_without_a_client_the_recorded_writes_decide(monkeypatch):
    monkeypatch.setattr(client_tools, 'cached_diff_probe', lambda command: None)
    token = guardia_uscita._correnti.set(guardia_uscita._Fatti(
        materiale_utente='## Interface\n\nName: connect\n'))
    try:
        assert cg.declared_but_absent({'ciclope_outputs_text': 'def connect(host):'}) == ['connect']
        assert cg.declared_but_absent({'ciclope_written_text': 'def connect(host, timeout):'}) == []
    finally:
        guardia_uscita._correnti.reset(token)


@needs_git
def test_new_top_level_file_of_a_flat_repository_delivers_it(tmp_path):
    (tmp_path / 'README.md').write_text('calc\n')
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'docs' / 'index.md').write_text('docs\n')
    for command in (['git', 'init', '-q'], ['git', 'add', '-A'],
                    ['git', '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'base']):
        subprocess.run(command, cwd=tmp_path, check=True)
    (tmp_path / 'calculator.py').write_text('def add(a, b):\n    return a + b\n')
    assert _absent(tmp_path, 'add') == []


@needs_git
def test_top_level_file_in_a_repository_without_commits_delivers_it(tmp_path):
    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True)
    (tmp_path / 'calculator.py').write_text('def add(a, b):\n    return a + b\n')
    assert _absent(tmp_path, 'add') == []
