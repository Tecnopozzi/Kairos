"""Windows traceback detection reads decoded client output, respecting separate streams."""
from __future__ import annotations

import json

import pytest

from kairos.core.client_tools import windows_output
from test_judgment_client_steps_unit import start, pytestmark

_TRACEBACK = ('Traceback (most recent call last):\n'
              '  File "C:\\Users\\dev\\repo\\client.py", line 3\n'
              'RuntimeError: failed\n')


@pytest.mark.parametrize('shape', ['string', 'output', 'streams'])
def test_json_escaped_windows_traceback_identifies_the_client_os(start, shape):
    payload = {'string': _TRACEBACK, 'output': {'output': _TRACEBACK},
               'streams': {'exit_code': 1, 'stdout': '', 'stderr': _TRACEBACK}}[shape]
    output = json.dumps(payload)
    client = start(clip=lambda _: output)
    assert client.bridge.call('bash', {'command': 'python client.py'}) == output
    assert client.bridge.windows_client
    assert windows_output(output)


def test_a_json_stdout_traceback_is_file_content_rather_than_client_error_output():
    assert not windows_output(json.dumps({'exit_code': 0, 'stdout': _TRACEBACK, 'stderr': ''}))


def test_json_stdout_still_carries_runtime_platform_markers():
    assert windows_output(json.dumps({'exit_code': 0, 'stdout': 'MINGW64_NT-10.0', 'stderr': ''}))


@pytest.mark.parametrize('output', ['{not JSON', 'null', '17', '{}', '{"output": 42}'])
def test_non_output_json_and_invalid_json_do_not_identify_windows(output):
    assert not windows_output(output)
