"""The record distinguishes intended writes, reads and observed runs."""
from __future__ import annotations

from kairos.core import proof_runs
from kairos.core.verifica_completamento import execution_record, CommandOutput, _executed
from client_shell import run_sh
import pytest


def test_failed_edit_never_claims_a_modification(tmp_path):
    command = "sed -i 's/a/b/' missing.py"
    result = run_sh(command, cwd=tmp_path, capture_output=True, text=True)
    record = execution_record('bash', {'command': command}, CommandOutput(result.stderr, result.returncode))
    fact = proof_runs.step_facts([record])[0]
    assert 'modified' not in fact
    assert 'write command issued' in fact
    assert 'failed' in fact


def test_editor_refusal_never_claims_a_modification():
    record = execution_record('editor', {'command': 'str_replace', 'path': 'm.py'}, 'No replacement was performed')
    fact = proof_runs.step_facts([record])[0]
    assert 'modified' not in fact
    assert 'write command issued' in fact


@pytest.mark.parametrize('command', ['type a.py', 'TYPE a.py', 'Get-Content a.py', 'gc a.py',
                                     'sort a', 'jq . a', 'test -f a', 'export X=1'])
def test_read_commands_are_not_program_runs(command):
    fact = proof_runs.step_facts([execution_record('bash', {'command': command}, 'text')])[0]
    assert fact == 'read only'
    assert not _executed(command)


@pytest.mark.parametrize('tool,args', [('python', {'code': 'print(1)'}), ('run_tests', {})])
def test_non_shell_execution_is_not_reported_as_read_only(tool, args):
    assert proof_runs.step_facts([execution_record(tool, args, '1')]) == ['ran a program']


def test_unparseable_command_and_unknown_tool_are_unknown():
    assert proof_runs.step_facts([execution_record('bash', {'command': "cat '"}, 'error')]) == ['unknown action']
    assert proof_runs.step_facts([execution_record('custom', {'value': 'x'}, 'ok')]) == ['unknown action']


def test_git_add_is_workspace_maintenance():
    assert proof_runs.step_facts([execution_record('bash', {'command': 'git add -A'}, '')]) == ['workspace command']


@pytest.mark.parametrize('command', ['sort -o a.py a.py', 'sort --output=a.py a.py', 'find . -delete'])
def test_mutating_sort_and_find_are_never_reported_as_reads(command):
    fact = proof_runs.step_facts([execution_record('bash', {'command': command}, 'text')])[0]
    assert fact != 'read only'
    assert not proof_runs.runs_input(execution_record('bash', {'command': command}, 'text'))
    assert 'write command issued' in fact
