"""A rerun with an unknown outcome does not become a missing rerun."""
from __future__ import annotations

import os

from kairos.core import proof_runs
from kairos.core.verifica_completamento import execution_record, lacuna_riproduzione
from test_delivery_new_files_unit import _repo
from client_shell import run_sh, PYTHON


def test_plain_client_rerun_remains_unknown_and_reaches_judge(tmp_path):
    repo = _repo(tmp_path / 'repo')
    command = "cat > check.py <<'EOF'\nfrom main import value\nassert value == 2\nprint('reached end')\nEOF"
    commands = ["echo 'value = 1' > main.py", command, f'{PYTHON} check.py',
                "echo 'value = 2' > main.py", f'{PYTHON} check.py']
    # The initial setup is the problem baseline rather than a turn edit.
    run_sh(commands.pop(0), cwd=repo, capture_output=True, text=True, check=True)
    history = []
    for cmd in commands:
        result = run_sh(cmd, cwd=repo, capture_output=True, text=True,
                        env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
        history.append(execution_record('bash', {'command': cmd}, result.stdout + result.stderr))
    pair = proof_runs.reproduction_pair(history)
    assert pair['red_on_original']
    assert pair['attempted_after_last_edit']
    assert pair['passing_after_last_edit'] == []
    assert pair['failing_after_last_edit'] == []
    assert pair['not_rerun_after_last_edit'] == []
    assert lacuna_riproduzione({'completion_history': history}) == ''
