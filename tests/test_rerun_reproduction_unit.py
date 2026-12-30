"""A reproduction script without a runner summary, rerun after the edit, is recognised (a reproduction case)."""
from __future__ import annotations

from kairos.core import proof_runs
from kairos.core.verifica_completamento import (
    _recorded_arguments, execution_record, lacuna_riproduzione, registra_riproduzione)

_SCRIPT = ("cat > /tmp/repro.py << 'EOF'\nfrom pkg.mod import pick\n"
           "print('Pass:', pick(['noise', 'v 1.2']) == 'v 1.2')\nEOF\npython /tmp/repro.py")
_PROMPT = '\n(Current directory: /repo, current file: {}) bash-$'


def _job(*steps: tuple[str, str]) -> dict:
    job: dict = {'completion_history': []}
    for command, output in steps:
        record = execution_record('bash', {'command': command}, output)
        job['completion_history'].append(record)
        registra_riproduzione(job, _recorded_arguments(record), output)
    return job


def test_script_rerun_after_the_edit_with_a_new_outcome_needs_no_new_reproduction() -> None:
    job = _job((_SCRIPT, 'Pass: False' + _PROMPT.format('none')),
               ("sed -i 's/lines[0]/line/' pkg/mod.py", _PROMPT.format('none')),
               ('python /tmp/repro.py', 'Pass: True' + _PROMPT.format('/repo/pkg/mod.py')))
    assert proof_runs.reruns_after_edit(job['completion_history']) == [
        {'command': 'python /tmp/repro.py', 'passed_after': True, 'output_changed': True,
         'output_before': 'Pass: False', 'output_after': 'Pass: True'}]
    assert lacuna_riproduzione(job) == ''


def test_the_judge_reads_both_outputs_so_a_regression_is_not_a_fix() -> None:
    from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import recorded_facts

    job = _job((_SCRIPT, 'Pass: True' + _PROMPT.format('none')),
               ("sed -i 's/lines[0]/line/' pkg/mod.py", _PROMPT.format('none')),
               ('python /tmp/repro.py', 'Pass: False' + _PROMPT.format('/repo/pkg/mod.py')))
    facts = recorded_facts(job['completion_history'], '', '')
    assert 'on the original code: "Pass: True"; after the edit: "Pass: False"' in facts


def test_unchanged_rerun_asks_for_a_different_case() -> None:
    # Only the shell prompt differs: the check's own output is the same.
    job = _job((_SCRIPT, 'Pass: False' + _PROMPT.format('none')),
               ("sed -i 's/lines[0]/line/' pkg/mod.py", _PROMPT.format('none')),
               ('python /tmp/repro.py', 'Pass: False' + _PROMPT.format('/repo/pkg/mod.py')))
    gap = lacuna_riproduzione(job)
    assert 'different case' in gap and 'python /tmp/repro.py' in gap
    assert 'minimal reproduction' not in gap


def test_without_a_rerun_the_reproduction_is_still_asked() -> None:
    job = _job((_SCRIPT, 'Pass: False'), ("sed -i 's/lines[0]/line/' pkg/mod.py", ''))
    assert proof_runs.reruns_after_edit(job['completion_history']) == []
    assert 'minimal reproduction' in lacuna_riproduzione(job)
