"""Without a repository measurement, recovery limits writes to the request's literal names."""
from __future__ import annotations

import pytest

from kairos.extensions.daimones.core.ciclope import source_recovery as recovery
from test_source_recovery_request_paths_unit import _order, client  # noqa: F401

_CMD_LIMIT = 8191


@pytest.fixture(params=['powershell', 'git-bash-long'])
def unmeasured(request, client, monkeypatch):  # noqa: F811
    """A PowerShell client gets no POSIX probe; Git Bash from a native program cuts long commands."""
    root, bridge, _ = client
    if request.param == 'powershell':
        bridge.tools[0]['function']['description'] = 'Run a command in PowerShell'
        padding = ''
    else:
        call = bridge.call
        monkeypatch.setattr(bridge, 'call', lambda name, arguments, **k: (
            'bash: unexpected EOF while looking for matching quote' if len(arguments['command']) > _CMD_LIMIT
            else call(name, arguments, **k)))
        padding = '\nAlso seen: ' + ' '.join(f'vendor/lib_{i}/frame_{i}.py' for i in range(400))
    return root, bridge, padding


def test_unmeasured_order_names_the_literal_request_file(unmeasured):
    _, _, padding = unmeasured
    _, attempt = _order('The defect is in src/pkg/core.py .' + padding)
    assert 'src/pkg/core.py' in recovery.named_sources(attempt)


def test_unmeasured_write_outside_the_request_is_refused(unmeasured):
    _, _, padding = unmeasured
    _order('The defect is in src/pkg/core.py .' + padding)
    assert recovery.blocked_environment({'path': 'src/pkg/core.py', 'content': 'value = 2\n'}, 'write_file') == ''
    assert recovery.blocked_environment({'command': "sed -i 's/1/2/' src/pkg/core.py"}, 'terminal') == ''
    assert 'NOT EXECUTED' in recovery.blocked_environment(
        {'path': 'src/pkg/util.py', 'content': 'value = 2\n'}, 'write_file')
    assert 'NOT EXECUTED' in recovery.blocked_environment({'command': "sed -i 's/1/2/' src/pkg/util.py"}, 'terminal')


def test_unmeasured_request_without_files_does_not_limit_writes(client):  # noqa: F811
    _, bridge, _ = client
    bridge.tools[0]['function']['description'] = 'Run a command in PowerShell'
    _, attempt = _order('The selector loop hangs on close.')
    assert attempt.startswith('Edit the source files that implement the original request.')
    assert recovery.blocked_environment({'path': 'src/pkg/util.py', 'content': 'value = 2\n'}, 'write_file') == ''
    assert 'NOT EXECUTED' in recovery.blocked_environment({'command': 'pip install missing'}, 'terminal')


_FRAMES = '''Traceback (most recent call last):
  File "/usr/lib/python3.12/selectors.py", line 468, in select
  File "C:\\Python312\\Lib\\asyncio\\base_events.py", line 640, in run
  File "C:/Python312/Lib/site-packages/dep/run.py", line 3, in go
'''
_GENERIC = 'Edit the source files that implement the original request.'


def _client_root(bridge, monkeypatch, answer):
    """The client answers the root question as another machine would."""
    call = bridge.call
    monkeypatch.setattr(bridge, 'call', lambda name, arguments, **k: (
        answer if arguments['command'] == 'git rev-parse --show-toplevel' else call(name, arguments, **k)))


def _writes(path):
    return recovery.blocked_environment({'path': path, 'content': 'value = 2\n'}, 'write_file')


@pytest.mark.parametrize('guard_asked_first', [False, True])
def test_foreign_absolute_paths_are_not_sources(client, guard_asked_first):  # noqa: F811
    root, bridge, _ = client
    bridge.tools[0]['function']['description'] = 'Run a command in PowerShell'
    if guard_asked_first:  # The write guard caches an empty root: its probe is not sent to PowerShell.
        bridge.completion_state['source_recovery_root'] = ''
    _, attempt = _order(_FRAMES + f'  File "{root.as_posix()}-old/src/pkg/core.py", line 1, in f\n')
    assert attempt.startswith(_GENERIC)
    assert _writes('src/pkg/core.py') == _writes((root / 'src/pkg/core.py').as_posix()) == ''
    assert 'NOT EXECUTED' in recovery.blocked_environment({'command': 'pip install missing'}, 'terminal')


@pytest.mark.parametrize('absolute', [False, True])
def test_repository_name_among_foreign_paths_stays_the_only_source(unmeasured, absolute):
    root, _, padding = unmeasured
    name = (root / 'src/pkg/core.py').as_posix() if absolute else 'src/pkg/core.py'
    _, attempt = _order(f'{_FRAMES}\nThe defect is in {name} .{padding}')
    named = recovery.named_sources(attempt)
    assert name in named
    assert not [n for n in named if 'ython3' in n]
    assert _writes(name) == ''
    assert 'NOT EXECUTED' in _writes('src/pkg/util.py')
    assert 'NOT EXECUTED' in _writes((root / 'src/pkg/util.py').as_posix())


@pytest.mark.parametrize('answer', ['C:/Work/repo\r\n', 'C:/Work/repo\n(Current directory: C:/Work) bash-$'])
@pytest.mark.parametrize('name, inside', [
    (r'C:\Work\repo\src\pkg\core.py', True), (r'c:\work\REPO\src\pkg\core.py', True),
    ('C:/Work/repo/src/pkg/core.py', True), ('/c/Work/repo/src/pkg/core.py', True),
    (r'C:\Work\repo-old\src\pkg\core.py', False), ('/c/Work/repo-old/src/pkg/core.py', False),
    (r'C:\Python312\Lib\selectors.py', False), ('/usr/lib/python3.12/selectors.py', False),
    (r'\\server\share\src\pkg\core.py', False)])
def test_windows_root_separates_inside_from_outside(unmeasured, monkeypatch, answer, name, inside):
    _, bridge, padding = unmeasured
    _client_root(bridge, monkeypatch, answer)
    _, attempt = _order(f'Error at "{name}"{padding}')
    assert (recovery.named_sources(name)[0] in recovery.named_sources(attempt)) == inside


@pytest.mark.parametrize('answer', ['', 'fatal: not a git repository', '/bin/sh: 1: git: not found', '/c/Work/repo'])
def test_unknown_or_drive_root_keeps_drive_paths(unmeasured, monkeypatch, answer):
    _, bridge, padding = unmeasured
    _client_root(bridge, monkeypatch, answer)
    _, attempt = _order(f'Error at "C:/Work/repo/src/pkg/core.py"{padding}')
    assert 'C:/Work/repo/src/pkg/core.py' in recovery.named_sources(attempt)


def test_root_is_asked_once_and_only_for_absolute_names(client):  # noqa: F811
    _, bridge, probes = client
    bridge.tools[0]['function']['description'] = 'Run a command in PowerShell'
    _order('Fix src/pkg/core.py')
    assert probes == []
    _order(_FRAMES)
    _writes('src/pkg/core.py')
    assert probes == ['git rev-parse --show-toplevel']
