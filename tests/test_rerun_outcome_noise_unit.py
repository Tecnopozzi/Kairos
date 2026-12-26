"""Volatile noise cannot prove a fix; an unknown outcome stays unknown."""
from __future__ import annotations

import pytest
from kairos.core import proof_runs
from kairos.core.verifica_completamento import lacuna_riproduzione, execution_record, CommandOutput
from test_rerun_reproduction_unit import _job, _SCRIPT


def _pair(before, after):
    return _job((_SCRIPT, before), ("sed -i 's/old/new/' pkg/mod.py", ''), ('python /tmp/repro.py', after))


@pytest.mark.parametrize('before,after', [
    ('Pass: False took 0.12s', 'Pass: False took 0.13s'),
    ('value at 0x7f01', 'value at 0x7f02'),
    ('2026-12-24T10:12:13.12Z result=7', '2026-12-24T10:12:14.99Z result=7'),
])
def test_volatile_output_does_not_change_the_outcome(before, after):
    job = _pair(before, after)
    assert proof_runs.reruns_after_edit(job['completion_history'])[0]['output_changed'] is False
    assert lacuna_riproduzione(job)


def test_plain_output_change_is_unknown_and_cannot_close_reproduction():
    job = _pair('value=1', 'value=2')
    pair = proof_runs.reruns_after_edit(job['completion_history'])[0]
    assert pair['output_changed'] is True
    assert pair['passed_after'] is None
    assert lacuna_riproduzione(job)


def test_boolean_failure_is_not_reported_as_success():
    job = _pair('Pass: True', 'Pass: False')
    assert proof_runs.reruns_after_edit(job['completion_history'])[0]['passed_after'] is False
    assert lacuna_riproduzione(job)


def test_measured_passing_change_still_closes_reproduction():
    job = _pair('Pass: False took 0.12s', 'Pass: True took 0.13s')
    assert proof_runs.reruns_after_edit(job['completion_history'])[0]['passed_after'] is True
    assert lacuna_riproduzione(job) == ''


@pytest.mark.parametrize('output,code,expected', [('Success: false\nexpected rejection', 0, True),
    ('Pass: True', 1, False), ('1 passed', 3, False), ('no tests ran', 1, False)])
def test_process_status_precedes_program_prose(output, code, expected):
    assert proof_runs._passed(execution_record('bash', {'command': 'python t.py'}, CommandOutput(output, code))) is expected


@pytest.mark.parametrize('structured', [False, True])
def test_pytest_empty_selection_is_unknown(tmp_path, structured):
    import json
    import shlex
    import subprocess
    import sys

    argv = [sys.executable, '-m', 'pytest', '-o', 'addopts=', '-q', str(tmp_path)]
    process = subprocess.run(argv, cwd=tmp_path, capture_output=True, text=True, timeout=20)
    assert process.returncode == 5
    output = process.stdout + process.stderr
    result = (json.dumps({'output': output, 'exit_code': process.returncode}) if structured
              else CommandOutput(output, process.returncode))
    record = execution_record('bash', {'command': shlex.join(argv)}, result)
    assert proof_runs._passed(record) is None


def test_arbitrary_program_exit_five_is_still_failure():
    record = execution_record('bash', {'command': 'python app.py'}, CommandOutput('no tests ran', 5))
    assert proof_runs._passed(record) is False
