"""Program runs reach the judge with output and status, within a size limit."""
from __future__ import annotations

from kairos.core.verifica_completamento import execution_record, CommandOutput
from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import recorded_facts
from test_rerun_reproduction_unit import _job


def test_program_run_changes_judge_evidence_even_with_identical_worker_reply():
    before = [execution_record('bash', {'command': 'cat m.py'}, 'text')]
    for command in ('./build/app in.txt', 'go run .'):
        history = before + [execution_record('bash', {'command': command}, CommandOutput('measured-output-73', 3))]
        facts = recorded_facts(history, '', '')
        assert facts != recorded_facts(before, '', '')
        assert command in facts and 'measured-output-73' in facts
        assert 'exit_code' in facts and '3' in facts


def test_latest_program_runs_are_bounded():
    history = [execution_record('bash', {'command': f'./build/app case{i}'}, 'X' * 2000 + str(i)) for i in range(100)]
    facts = recorded_facts(history, '', '')
    assert './build/app case99' in facts
    assert './build/app case0"' not in facts
    assert len(facts) < 12000
    assert 'omitted' in facts


def test_rerun_pairs_are_bounded_in_judge_prompt():
    steps = []
    for i in range(20):
        steps.append((f"cat > /tmp/r{i}.py <<'EOF'\nprint('value-{i}')\nEOF\npython /tmp/r{i}.py", 'X' * 1000))
    steps.append(("sed -i 's/a/b/' pkg/mod.py", ''))
    steps.extend((f'python /tmp/r{i}.py', 'Y' * 1000) for i in range(20))
    facts = recorded_facts(_job(*steps)['completion_history'], '', '')
    assert len(facts) < 20000
    assert 'rerun pairs omitted' in facts
