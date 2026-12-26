"""The bridge retains client status without rewriting commands."""
from __future__ import annotations

import json
from kairos.core import client_tools
from kairos.core.verifica_completamento import execution_record
from test_delivery_new_files_unit import _SHELL
from client_shell import run_sh, PYTHON
import pytest


@pytest.mark.parametrize('code', [0, 3])
@pytest.mark.parametrize('structured', [False, True])
def test_client_status_is_known_only_when_reported(tmp_path, code, structured):
    bridge = client_tools.ClientBridge(_SHELL)
    class Shell:
        def put(self, event):
            command = json.loads(event[2])['command']
            result = run_sh(command, cwd=tmp_path, capture_output=True, text=True)
            assert command == f'{PYTHON} -c "print(73); raise SystemExit({code})"'
            output = result.stdout + result.stderr
            bridge.inbox.put(json.dumps({'output': output, 'exit_code': result.returncode}) if structured else output.strip())
    bridge.outbox = Shell()
    result = bridge.call('bash', {'command': f'{PYTHON} -c "print(73); raise SystemExit({code})"'})
    record = execution_record('bash', {}, result)
    assert record.get('exit_code') == (code if structured else None)
    assert record['esito'].strip() == '73'


def test_terminal_command_remains_an_exact_client_contract():
    bridge = client_tools.ClientBridge(_SHELL)
    bridge.terminal_contract = ('bash', 'command', 'submit')
    bridge.completion_state['completion_reproduction_warned'] = True
    seen = []
    class Shell:
        def put(self, event):
            seen.append(json.loads(event[2])['command'])
            bridge.inbox.put('delivered')
    bridge.outbox = Shell()
    bridge.call('bash', {'command': 'submit'})
    assert seen == ['submit']


def test_native_windows_client_keeps_its_command():
    tools = [{'type': 'function', 'function': {'name': 'powershell', 'parameters': {
        'type': 'object', 'properties': {'command': {'type': 'string'}}}}}]
    bridge = client_tools.ClientBridge(tools)
    seen = []
    class Shell:
        def put(self, event):
            seen.append(json.loads(event[2])['command'])
            bridge.inbox.put('text')
    bridge.outbox = Shell()
    result = bridge.call('powershell', {'command': 'Get-Content a.py'})
    assert seen == ['Get-Content a.py']
    assert 'exit_code' not in execution_record('powershell', {}, result)
