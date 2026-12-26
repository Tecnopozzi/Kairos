"""Recovery orders name, and are proved by, only sources the client's repository really has."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from client_shell import run_sh
from kairos.core import ciclo, client_tools, guardia_uscita
from kairos.extensions.daimones.core.ciclope import ciclope, ciclope_guard as guard
from kairos.extensions.daimones.core.ciclope import source_recovery as recovery

FOREIGN = '''The selector loop hangs on close.

Save this as `demo.py`:

    import pkg; pkg.run()

Traceback (most recent call last):
  File "/usr/lib/python3.12/selectors.py", line 468, in select
  File "C:/Python312/Lib/asyncio/base_events.py", line 640, in run
OSError: bad descriptor

Related: https://github.com/org/repo/blob/main/src/pkg/util.py and https://example.org/view?file=src/pkg/util.py
'''
STATUS = '\n(Current directory: /testbed, current file: none) bash-$'
BLOCKED = ciclo.Verdetto('blocked', 'Dependencies unavailable')


def _git(root, *arguments):
    subprocess.run(['git', '-C', str(root), '-c', 'user.name=Test', '-c', 'user.email=test@example.com',
                    *arguments], check=True)


@pytest.fixture(params=['', STATUS], ids=['plain', 'status-line'])
def client(request, tmp_path, monkeypatch):
    root = tmp_path / 'repo'
    for name in ('src/pkg/core.py', 'src/pkg/util.py', 'src/pkg/__init__.py', 'tests/__init__.py'):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text('value = 1\n')
    subprocess.run(['git', 'init', '-q', str(root)], check=True)
    _git(root, 'add', '.')
    _git(root, 'commit', '-qm', 'base')
    bridge = client_tools.ClientBridge([{'type': 'function', 'function': {'name': 'terminal', 'parameters': {
        'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}}])
    probes = []

    def call(name, arguments, **kwargs):
        probes.append(arguments['command'])
        return run_sh(arguments['command'], cwd=root, text=True, stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT).stdout + request.param

    monkeypatch.setattr(bridge, 'call', call)
    monkeypatch.setattr(ciclope, 'check_order', lambda *a: ciclo.Verdetto('executed', 'The source was edited'))
    token = client_tools.BRIDGE.set(bridge)
    try:
        yield root, bridge, probes
    finally:
        client_tools.BRIDGE.reset(token)


def _order(request_text):
    """Two blocked verdicts, and the order the worker receives."""
    guardia_uscita.inizia(request_text)
    state = {'storia_chiamate': [{'strumento': 'terminal', 'argomenti': 'x', 'esito': 'ImportError'}]}
    recovery.blocked_course(state, BLOCKED)
    order = recovery.blocked_course(state, BLOCKED)
    assert guard.accept_order(state, order)
    return state, order.attempt


def _judge_order(attempt):
    state = {'storia_chiamate': []}
    assert guard.accept_order(state, ciclo.Verdetto('change_course', 'loop', riferimenti=(1,),
                                                    stop='Stop environment work.', attempt=attempt))
    return state


def _outcome(state):
    state['storia_chiamate'].append({'strumento': 'terminal', 'argomenti': repr({'command': 'cat src/pkg/core.py'}),
                                     'esito': 'ok'})
    return guard.check_order(state).uscita


def test_foreign_names_give_the_generic_order(client):
    root, _, _ = client
    # The worker already saved and staged the example: it still is not a source of the project.
    (root / 'demo.py').write_text('import pkg\n')
    _git(root, 'add', 'demo.py')
    state, attempt = _order(FOREIGN)
    assert attempt.startswith('Edit the source files that implement the original request.')
    assert not recovery.named_sources(attempt)
    (root / 'src/pkg/core.py').write_text('value = 2\n')
    assert _outcome(state) == 'executed'


def test_foreign_names_do_not_restrict_source_writes(client):
    root, _, _ = client
    _order(FOREIGN)
    for path in ('src/pkg/core.py', (root / 'src/pkg/core.py').as_posix()):
        assert recovery.blocked_environment({'command': f"sed -i 's/1/2/' {path}"}, 'terminal') == ''
        assert recovery.blocked_environment({'path': path, 'content': 'value = 2\n'}, 'write_file') == ''
    assert 'NOT EXECUTED' in recovery.blocked_environment({'command': 'pip install missing'}, 'terminal')


@pytest.mark.parametrize('absolute', [False, True])
def test_only_the_repository_source_is_named_and_must_change(client, absolute):
    root, _, _ = client
    name = (root / 'src/pkg/core.py').as_posix() if absolute else 'src/pkg/core.py'
    state, attempt = _order(FOREIGN + f'\nThe defect is in {name} .')
    assert recovery.named_sources(attempt) == ['src/pkg/core.py']
    assert _outcome(state) == 'ignored'
    (root / 'src/pkg/util.py').write_text('value = 2\n')
    assert _outcome(state) == 'ignored'
    (root / 'src/pkg/core.py').write_text('value = 2\n')
    assert _outcome(state) == 'executed'


def test_ambiguous_name_is_not_ordered(client):
    _, attempt = _order('Fix the import in __init__.py')
    assert not recovery.named_sources(attempt)


@pytest.mark.parametrize('attempt', ['Implement the fix in the package and verify it.',
                                     'Edit the package source, then run demo.py to verify.',
                                     'Fix the call reached from /usr/lib/python3.12/selectors.py in the package.'])
def test_judge_order_does_not_inherit_impossible_targets(client, attempt):
    root, _, _ = client
    guardia_uscita.inizia(FOREIGN)
    state = _judge_order(attempt)
    (root / 'src/pkg/core.py').write_text('value = 2\n')
    assert _outcome(state) == 'executed'


def test_judge_order_to_create_a_file_still_needs_it(client):
    root, _, _ = client
    guardia_uscita.inizia(FOREIGN)
    state = _judge_order('Write src/pkg/fresh.py with the new class.')
    assert _outcome(state) == 'ignored'
    (root / 'src/pkg/fresh.py').write_text('class Fresh: pass\n')
    assert _outcome(state) == 'executed'


def test_repository_is_looked_up_once_even_when_unavailable(client, monkeypatch):
    _, bridge, probes = client
    _order(FOREIGN)
    count = len(probes)
    for _ in range(3):
        recovery.blocked_environment({'command': "sed -i 's/1/2/' src/pkg/core.py"}, 'terminal')
    assert len(probes) == count
    bridge.completion_state.clear()
    monkeypatch.setattr(bridge, 'call', lambda *a, **k: probes.append('failed') or 'python: not found')
    _, attempt = _order(FOREIGN)
    assert 'demo.py' in recovery.named_sources(attempt)  # Unmeasured: the request's literal names.
    count = len(probes)
    for _ in range(3):
        recovery.blocked_environment({'command': "sed -i 's/1/2/' demo.py"}, 'terminal')
    assert len(probes) == count


def test_nothing_changes_without_a_client(client):
    token = client_tools.BRIDGE.set(None)
    try:
        guardia_uscita.inizia(FOREIGN)
        state = {'storia_chiamate': []}
        assert recovery.blocked_course(state, BLOCKED) is BLOCKED
        assert recovery.blocked_course(state, BLOCKED) is BLOCKED
        recovery.capture_order(state, 'Edit src/pkg/core.py')
        assert 'ciclope_source_paths' not in state
        assert recovery.blocked_environment({'command': 'pip install x'}) == ''
    finally:
        client_tools.BRIDGE.reset(token)


@pytest.mark.parametrize('request_text, path', [
    ('Move the parser out of src/pkg/core.py into a new file src/pkg/parser.py', 'src/pkg/parser.py'),
    ('Fix src/pkg/core.py and cover it in tests/test_new.py', 'tests/test_new.py'),
    ('Fix src/pkg/core.py . Save the example as `demo.py`', 'demo.py'),
    ('Export the name of src/pkg/core.py in __init__.py', 'src/pkg/__init__.py'),
])
@pytest.mark.parametrize('absolute', [False, True])
def test_every_file_the_request_names_stays_writable(client, request_text, path, absolute):
    root, bridge, _ = client
    _, attempt = _order(request_text)
    assert recovery.named_sources(attempt) == ['src/pkg/core.py']
    target = (root / path).as_posix() if absolute else path
    for _ in range(3):  # Three refusals would stop the run.
        assert recovery.blocked_environment({'path': target, 'content': 'value = 2\n'}, 'write_file') == ''
        assert recovery.blocked_environment({'command': f"printf 'x = 1' > {target}"}, 'terminal') == ''
    assert 'source_recovery_refusals' not in bridge.completion_state
    assert 'NOT EXECUTED' in recovery.blocked_environment({'path': 'src/pkg/stub.py', 'content': ''}, 'write_file')


@pytest.mark.parametrize('attempt', ['Fix the code that calls into selectors.py.',
                                     'Fix the code that calls into transport.py.'])
def test_judge_shortening_a_foreign_name_does_not_order_its_creation(client, attempt):
    root, _, _ = client
    guardia_uscita.inizia(FOREIGN + 'See https://github.com/org/other/blob/main/lib/transport.py')
    state = _judge_order(attempt)
    (root / 'src/pkg/core.py').write_text('value = 2\n')
    assert _outcome(state) == 'executed'


@pytest.mark.parametrize('foreign', [r'C:\Python312\Lib\asyncio\util.py', r'C:\\Python312\\Lib\\asyncio\\util.py'])
def test_windows_traceback_path_is_not_a_project_namesake(client, foreign):
    _, attempt = _order(f'Traceback:\n  File "{foreign}", line 640, in run')
    assert not recovery.named_sources(attempt)


@pytest.mark.parametrize('path', [r'C:\repo\src\pkg\core.py', r'C:\\repo\\src\\pkg\\core.py'])
def test_windows_path_of_the_requested_source_stays_writable(client, path):
    _, bridge, _ = client
    _order('Fix src/pkg/core.py')
    bridge.completion_state['source_recovery_root'] = 'C:/repo'
    command = f'''python -c "open('{path}', 'w').write('value = 2')"'''
    assert recovery.blocked_environment({'command': command}, 'terminal') == ''
    other = command.replace('core.py', 'stub.py')
    assert 'NOT EXECUTED' in recovery.blocked_environment({'command': other}, 'terminal')


def test_failed_lookup_is_not_repeated_for_a_judge_order(client, monkeypatch):
    _, bridge, _ = client
    guardia_uscita.inizia(FOREIGN)
    probes = []
    monkeypatch.setattr(bridge, 'call', lambda name, arguments, **k: probes.append(arguments['command'])
                        or 'python: not found')
    _judge_order('Edit src/pkg/core.py')
    assert sum('source-recovery-lookup' in probe for probe in probes) == 1


def test_judge_order_to_create_the_requested_file_is_not_called_ignored(client):
    root, _, _ = client
    guardia_uscita.inizia('Move the parser out of src/pkg/core.py into a new file src/pkg/parser.py')
    state = _judge_order('Write src/pkg/parser.py with the parser.')
    (root / 'src/pkg/parser.py').write_text('class Parser: pass\n')
    assert _outcome(state) == 'executed'


MOVE = 'Move the parser out of src/pkg/core.py into a new file src/pkg/parser.py'


@pytest.mark.parametrize('namesakes', [(), ('lib/parser.py',), ('lib/parser.py', 'lib/pkg/parser.py')],
                         ids=['no-namesake', 'one-namesake', 'ambiguous'])
@pytest.mark.parametrize('name', ['parser.py', './parser.py', 'pkg/parser.py', 'src/pkg/parser.py'])
def test_judge_shortening_the_requested_new_file_is_not_called_ignored(client, name, namesakes):
    root, _, _ = client
    for path in namesakes:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text('old = 1\n')
    if namesakes:
        _git(root, 'add', '.')
        _git(root, 'commit', '-qm', 'namesakes')
    guardia_uscita.inizia(MOVE)
    state = _judge_order(f'Write {name} with the parser.')
    (root / 'src/pkg/parser.py').write_text('class Parser: pass\n')
    assert _outcome(state) == 'executed'


@pytest.mark.parametrize('request_text, attempt, source', [
    (MOVE, 'Edit core.py to drop the parser.', 'src/pkg/core.py'),
    (MOVE, 'Edit core.py and write parser.py.', 'src/pkg/core.py'),
    # A missing namesake of the request does not excuse a source the request names, or the judge names in full.
    ('Fix src/pkg/util.py, reached from site/pkg/util.py', 'Edit util.py.', 'src/pkg/util.py'),
    ('Fix the call reached from old/src/pkg/util.py', 'Edit src/pkg/util.py.', 'src/pkg/util.py'),
])
def test_order_on_an_existing_source_still_needs_its_diff(client, request_text, attempt, source):
    root, _, _ = client
    guardia_uscita.inizia(request_text)
    state = _judge_order(attempt)
    assert _outcome(state) == 'ignored'
    (root / source).write_text('value = 2\n')
    assert _outcome(state) == 'executed'


@pytest.mark.parametrize('repo, path', [
    ('C:/repo', r'C:\repo\src\pkg\{}'), ('C:/repo', r'c:\Repo\src\pkg\{}'), ('C:/repo', r'src\pkg\{}'),
    ('C:/repo', r'\\?\C:\repo\src\pkg\{}'), ('C:/my repo', r'C:\my repo\src\pkg\{}'),
    ('//server/share/repo', r'\\server\share\repo\src\pkg\{}'),
    ('//server/share/repo', '//server/share/repo/src/pkg/{}'),
])
@pytest.mark.parametrize('key', ['path', 'file_path', 'file'])
def test_windows_path_argument_is_judged_like_any_other(client, repo, path, key):
    _, bridge, _ = client
    _order('Fix src/pkg/core.py')
    bridge.completion_state['source_recovery_root'] = repo
    assert recovery.blocked_environment({key: path.format('core.py'), 'content': ''}, 'write_file') == ''
    assert 'NOT EXECUTED' in recovery.blocked_environment({key: path.format('stub.py'), 'content': ''}, 'write_file')


@pytest.mark.parametrize('path', [r'C:\Program Files\tool\x.py', r'\\server\share\x.py', r'\\server\share\my dir\x.py',
                                  'C:/Program Files/tool/x.py', '//server/share/my dir/x.py', r'C:\repository\x.py'])
def test_windows_path_outside_the_repository_is_not_refused(client, path):
    _, bridge, _ = client
    _order('Fix src/pkg/core.py')
    for repo in ('C:/repo', '//server/share/repo'):
        bridge.completion_state['source_recovery_root'] = repo
        command = f'''python -c "open(r'{path}', 'w').write('x')"'''
        assert recovery.blocked_environment({'command': command}, 'terminal') == ''
        assert recovery.blocked_environment({'file_path': path, 'content': 'x'}, 'write_file') == ''


WINDOWS_PATHS = [
    (r'C:\Program Files\x\y.py', 'C:/Program Files/x/y.py'),
    (r'C:\Program Files (x86)\x\y.py', 'C:/Program Files (x86)/x/y.py'),
    (r'C:\\Program Files\\x\\y.py', 'C:/Program Files/x/y.py'),
    (r'C:\Users\Ann Lee\OneDrive - Org\y.py', 'C:/Users/Ann Lee/OneDrive - Org/y.py'),
    (r'C:\Users\RUNNER~1\x\y.py', 'C:/Users/RUNNER~1/x/y.py'),
    (r'\\?\C:\Program Files\x\y.py', 'C:/Program Files/x/y.py'),
    ('C:/Program Files/x/y.py', 'C:/Program Files/x/y.py'),
    (r'\\server\share\y.py', '//server/share/y.py'),
    (r'\\\\server\\share\\y.py', '//server/share/y.py'),
    (r'\\server\share\my dir\y.py', '//server/share/my dir/y.py'),
    (r'\\?\UNC\server\share\y.py', '//server/share/y.py'),
    ('//server/share/y.py', '//server/share/y.py'),
    ('//server/share/my dir/y.py', '//server/share/my dir/y.py'),
]


@pytest.mark.parametrize('path, expected', WINDOWS_PATHS)
@pytest.mark.parametrize('text', ['File "{}", line 6', "open(r'{}')", 'See `{}`.', 'at {}:12: error',
                                  '{} and src/pkg/core.py', 'Move {} to src/pkg/core.py'])
def test_windows_path_is_read_whole(path, expected, text):
    found = recovery.named_sources(text.format(path))
    assert found == sorted([expected] + ['src/pkg/core.py'] * ('core.py' in text))


@pytest.mark.parametrize('text, expected', [
    (r'"C:\Documents and Settings\x\my file.py"', ['C:/Documents and Settings/x/my file.py']),
    (r'Copy C:\tmp\out to src/pkg/core.py', ['src/pkg/core.py']),
    (r'Copy C:\tmp\out src/pkg/core.py', ['src/pkg/core.py']),
    ('Copy C:/tmp/out to src/pkg/core.py', ['src/pkg/core.py']),
    ('Run `C:/Python312/python.exe src/pkg/core.py`', ['src/pkg/core.py']),
    ('Run C:/Python312/python.exe src/pkg/core.py', ['src/pkg/core.py']),
    ('Run C:/Python312/python -m src/pkg/core.py', ['src/pkg/core.py']),
    ('// see src/pkg/core.js', ['src/pkg/core.js']),
    (r'C:\a\x.py C:\b\y.py', ['C:/a/x.py', 'C:/b/y.py']),
])
def test_prose_after_a_windows_path_is_not_part_of_it(text, expected):
    assert recovery.named_sources(text) == expected


@pytest.mark.parametrize('command, expected', [
    ('cp C:/tmp/stub src/pkg/stub.py', ['src/pkg/stub.py']),
    ('cp //server/share/stub src/pkg/stub.py', ['src/pkg/stub.py']),
    ('cat > "C:/Program Files/x/y.py"', ['C:/Program Files/x/y.py']),
    (r'cat > C:/Program\ Files\ \(x86\)/x/y.py', ['C:/Program Files (x86)/x/y.py']),
])
def test_shell_command_separates_arguments_at_unquoted_spaces(command, expected):
    assert recovery.named_sources(command, shell=True) == expected


@pytest.mark.parametrize('foreign', [r'C:\Program Files\Python312\Lib\util.py', r'\\server\share\lib\util.py',
                                     r'\\\\server\\share\\lib\\util.py', 'C:/Program Files/Python312/Lib/util.py'])
@pytest.mark.parametrize('text', ['File "{}", line 6', 'at {}:6'])
def test_windows_path_with_spaces_or_unc_is_not_a_project_namesake(client, foreign, text):
    _, attempt = _order(text.format(foreign))
    assert not recovery.named_sources(attempt)


def test_unquoted_shell_space_does_not_hide_a_refused_write(client):
    _, bridge, _ = client
    _order('Fix src/pkg/core.py')
    bridge.completion_state['source_recovery_root'] = 'C:/repo'
    assert 'NOT EXECUTED' in recovery.blocked_environment({'command': 'cp C:/tmp/stub src/pkg/stub.py'}, 'terminal')


def test_windows_lookup_does_not_contact_the_server_of_a_unc_name(client):
    root, _, _ = client
    # The probe runs as on a Windows client; resolving a path is what would reach the network.
    probe = recovery._LOOKUP_PROBE.replace("os.name == 'nt'", 'True')
    resolve = ('import pathlib\nplain = type(pathlib.Path())\n'
               'plain.resolve = lambda path: print("resolved", path.as_posix()) or path\n')
    names = ['//server/share/lib/util.py', '/elsewhere/util.py']
    output = subprocess.run([sys.executable, '-c', resolve + probe, json.dumps(names)], cwd=root,
                            check=True, text=True, capture_output=True).stdout
    assert output.splitlines() == ['resolved /elsewhere',
                                   'source-recovery-lookup: ' + json.dumps(dict.fromkeys(names))]
