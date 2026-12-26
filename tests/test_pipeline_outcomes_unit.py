"""Pipeline status must retain failures printed by the program being checked."""
from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from kairos.core import proof_runs
from kairos.core.verifica_completamento import execution_record
from kairos.extensions.daimones.core.dedalo import dedalo, shell_vera
from client_shell import run_sh, SH


@pytest.mark.parametrize('transport', ['local', 'json'])
@pytest.mark.parametrize('program', ['pytest', 'traceback'])
def test_zero_pipeline_status_does_not_hide_failure(tmp_path, monkeypatch, transport, program):
    if SH is None:
        pytest.skip('no POSIX shell on this host')
    python = shlex.quote(Path(sys.executable).as_posix())
    if program == 'pytest':
        (tmp_path / 'test_bad.py').write_text('def test_bad():\n    assert 1 == 2\n')
        command = f'{python} -m pytest -o addopts="" -q test_bad.py | tail -5'
    else:
        command = f'{python} -c "raise ValueError(42)" 2>&1 | tail -5'
    if transport == 'local':
        monkeypatch.setattr(dedalo, '_destinazione_canonica', lambda: tmp_path)
        monkeypatch.setattr(dedalo, '_attesa_comando', lambda _: 20)
        monkeypatch.setattr(dedalo, '_registra_stato_lavoro', lambda _: None)
        monkeypatch.setattr(dedalo, '_esegui_figlio', lambda argv, cwd, wait, **kw:
                            subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=wait))
        result = shell_vera._esegui([SH, '-c', command], command, 'bash', command, ['sh', '-c', command])
    else:
        process = run_sh(command, cwd=tmp_path, capture_output=True, text=True)
        result = json.dumps({'output': process.stdout + process.stderr, 'exit_code': process.returncode})
    record = execution_record('bash', {'command': command}, result)
    assert record['exit_code'] == 0
    assert proof_runs._passed(record) is False


@pytest.mark.parametrize('command', ['python t.py | tail -5', 'python t.py'])
def test_nonzero_process_status_still_wins(command):
    assert proof_runs._passed(execution_record('bash', {'command': command},
                             json.dumps({'output': '1 passed', 'exit_code': 1}))) is False


def test_quoted_pipe_does_not_override_process_status():
    record = execution_record('bash', {'command': "python -c 'print(\"Success: false | rejected\")'"},
                              json.dumps({'output': 'Success: false | rejected', 'exit_code': 0}))
    assert proof_runs._passed(record) is True
