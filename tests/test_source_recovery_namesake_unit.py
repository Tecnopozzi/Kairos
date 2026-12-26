"""An order naming a file is proved only by a change of a repository file that name leads to."""
from __future__ import annotations

import os

import pytest

from kairos.core import client_tools, guardia_uscita
from kairos.extensions.daimones.core.ciclope import source_recovery as recovery
from test_source_recovery_request_paths_unit import (  # noqa: F401
    FOREIGN, MOVE, _git, _judge_order, _outcome, client)

INSTALLED = ('site-packages/dep/util.py', '.venv/lib/python3.12/site-packages/dep/util.py', '.venv/lib/dep/util.py')
CITATIONS = ('The crash comes from {} in the dependency.', 'Traceback:\n  File "{}", line 6, in run\nValueError')


def _write(root, path, text='value = 2\n'):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(text)


def _commit(root, *paths):
    for path in paths:
        _write(root, path, 'value = 1\n')
    _git(root, 'add', '.')
    _git(root, 'commit', '-qm', 'more')


@pytest.mark.parametrize('citation', CITATIONS, ids=['prose', 'traceback'])
@pytest.mark.parametrize('installed', INSTALLED)
@pytest.mark.parametrize('absolute', [False, True], ids=['relative', 'absolute'])
def test_dependency_citation_does_not_excuse_the_namesake(client, citation, installed, absolute):
    root, _, _ = client
    _write(root, installed, 'value = 1\n')
    guardia_uscita.inizia(citation.format(root / installed if absolute else installed))
    state = _judge_order('Edit `util.py`.')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/pkg/core.py')
    assert _outcome(state) == 'ignored'
    _write(root, installed)
    assert _outcome(state) == 'ignored'
    _write(root, 'src/pkg/util.py')
    assert _outcome(state) == 'executed'


def test_dependency_without_an_installed_folder_name(client):
    root, _, _ = client
    guardia_uscita.inizia('The crash comes from dep/util.py in the dependency.')
    state = _judge_order('Edit `util.py`.')
    _write(root, 'src/pkg/core.py')
    _write(root, '.venv/lib/dep/util.py')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/pkg/util.py')
    assert _outcome(state) == 'executed'


@pytest.mark.parametrize('request_text', ['Fix the crash.', 'The crash comes from site-packages/dep/util.py.',
                                          'The crash comes from dep/util.py.'])
def test_any_of_several_namesakes_executes_the_order(client, request_text):
    root, _, _ = client
    _commit(root, 'lib/util.py')
    guardia_uscita.inizia(request_text)
    state = _judge_order('Edit `util.py`.')
    _write(root, 'src/pkg/core.py')
    assert _outcome(state) == 'ignored'
    _write(root, 'lib/util.py')
    assert _outcome(state) == 'executed'


def test_ambiguous_name_means_the_file_the_request_names(client):
    root, _, _ = client
    _commit(root, 'lib/util.py')
    guardia_uscita.inizia('Fix src/pkg/util.py')
    state = _judge_order('Edit `util.py`.')
    _write(root, 'lib/util.py')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/pkg/util.py')
    assert _outcome(state) == 'executed'


@pytest.mark.parametrize('request_text, attempt', [
    ('The crash comes from site-packages/dep/helper.py.', 'Edit `helper.py`.'),
    ('The crash comes from dep/helper.py.', 'Edit `helper.py`.'),
    (FOREIGN, 'Fix /usr/lib/python3.12/selectors.py.'),
    (FOREIGN, 'Fix the code that calls into selectors.py.'),
])
def test_name_without_a_repository_file_is_not_executed_by_doing_nothing(client, request_text, attempt):
    root, _, _ = client
    guardia_uscita.inizia(request_text)
    state = _judge_order(attempt)
    assert _outcome(state) == 'ignored'
    _write(root, '.venv/lib/python3.12/site-packages/dep/helper.py')
    _write(root, 'src/pkg/__pycache__/core.pyc')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/pkg/fresh.py')
    assert _outcome(state) == 'executed'


@pytest.mark.parametrize('namesakes', [(), ('lib/parser.py',), ('lib/parser.py', 'lib/pkg/parser.py')])
@pytest.mark.parametrize('name', ['parser.py', 'src/pkg/parser.py'])
def test_requested_new_file_must_be_created(client, name, namesakes):
    root, _, _ = client
    if namesakes:
        _commit(root, *namesakes)
    # An ignored file is still the one the request asks for.
    (root / '.git/info/exclude').write_text('src/pkg/parser.py\n')
    guardia_uscita.inizia(MOVE)
    state = _judge_order(f'Write {name} with the parser.')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/pkg/parser.py')
    assert _outcome(state) == 'executed'


def test_every_committed_file_the_order_names_must_change(client):
    root, _, _ = client
    guardia_uscita.inizia('Fix the crash.')
    state = _judge_order('Edit core.py and util.py.')
    _write(root, 'src/pkg/core.py')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/pkg/util.py')
    assert _outcome(state) == 'executed'


@pytest.mark.parametrize('staged', [False, True], ids=['untracked', 'staged'])
@pytest.mark.parametrize('request_text', ['Add the package src/new.', 'Create src/new/__init__.py for the new package.'])
def test_new_file_with_several_namesakes_executes_the_order(client, request_text, staged):
    root, _, _ = client
    guardia_uscita.inizia(request_text)
    state = _judge_order('Write `__init__.py` for the new package src/new.')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/new/core.py')
    _write(root, 'src/new/my__init__.py')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/new/__init__.py', '')
    if staged:
        _git(root, 'add', '.')
    assert _outcome(state) == 'executed'


def test_new_namesake_at_the_root_executes_the_order(client):
    root, _, _ = client
    guardia_uscita.inizia('Make the repository importable.')
    state = _judge_order('Write `__init__.py`.')
    _write(root, '__init__.py', '')
    assert _outcome(state) == 'executed'


def test_staging_a_namesake_is_not_a_new_change(client):
    root, _, _ = client
    guardia_uscita.inizia('Add the package src/new.')
    _write(root, 'src/new/__init__.py')
    state = _judge_order('Edit `__init__.py`.')
    _git(root, 'add', '.')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/new/__init__.py', 'value = 3\n')
    assert _outcome(state) == 'executed'


@pytest.mark.parametrize('staged', [False, True], ids=['untracked', 'staged'])
def test_installed_namesake_is_not_the_new_file(client, staged):
    root, _, _ = client
    guardia_uscita.inizia('Add the package src/new.')
    state = _judge_order('Write `__init__.py` for the new package src/new.')
    _write(root, '.venv/lib/dep/__init__.py')
    if staged:
        _git(root, 'add', '.')
    assert _outcome(state) == 'ignored'


@pytest.mark.parametrize('request_text', ['Fix the crash.', 'Fix src/pkg/core.py', MOVE])
@pytest.mark.parametrize('attempt', ['Write {} and run it.', 'Write {}, a script that calls `__init__.py`, and run it.'])
def test_script_outside_the_repository_executes_the_order(client, request_text, attempt):
    root, _, _ = client
    guardia_uscita.inizia(request_text)
    script = root.parent / 'scratch/repro.py'
    state = _judge_order(attempt.format(script.as_posix()))
    assert _outcome(state) == 'ignored'
    _write(root.parent, 'scratch/other.py')
    assert _outcome(state) == 'ignored'
    _write(root.parent, 'scratch/repro.py', '')
    assert _outcome(state) == 'executed'


def test_script_named_relative_to_the_parent_folder(client):
    root, _, _ = client
    guardia_uscita.inizia('Fix the crash.')
    state = _judge_order('Write ../repro.py and run it.')
    assert _outcome(state) == 'ignored'
    _write(root.parent, 'repro.py')
    assert _outcome(state) == 'executed'


def test_temporary_script_already_there_must_change(client):
    root, _, _ = client
    guardia_uscita.inizia('Fix the crash.')
    _write(root.parent, 'scratch/repro.py', 'value = 1\n')
    state = _judge_order(f'Fix {(root.parent / "scratch/repro.py").as_posix()} and run it.')
    assert _outcome(state) == 'ignored'
    _write(root.parent, 'scratch/repro.py')
    assert _outcome(state) == 'executed'


def test_existing_file_outside_a_temporary_folder_is_not_the_work(client, monkeypatch):
    root, _, _ = client
    monkeypatch.setattr(recovery, '_TEMPORARY', 'no temporary folder')
    guardia_uscita.inizia('Fix the crash.')
    _write(root.parent, 'lib/selectors.py', 'value = 1\n')
    state = _judge_order(f'Fix {(root.parent / "lib/selectors.py").as_posix()}.')
    _write(root.parent, 'lib/selectors.py')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/pkg/core.py')
    assert _outcome(state) == 'executed'


@pytest.mark.parametrize('before', [None, 'value = 1\n'], ids=['new', 'existing'])
def test_installed_copy_outside_the_repository_is_not_the_work(client, before):
    root, _, _ = client
    copy = 'env/lib/python3.12/site-packages/dep/util.py'
    if before:
        _write(root.parent, copy, before)
    guardia_uscita.inizia('Fix the crash.')
    state = _judge_order(f'Edit {(root.parent / copy).as_posix()}.')
    _write(root.parent, copy)
    assert _outcome(state) == 'ignored'


def test_script_does_not_replace_the_source_the_order_names(client):
    root, _, _ = client
    guardia_uscita.inizia('Fix the crash.')
    state = _judge_order(f'Edit core.py, then write {(root.parent / "repro.py").as_posix()} and run it.')
    _write(root.parent, 'repro.py')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/pkg/core.py')
    assert _outcome(state) == 'executed'


def test_script_does_not_loosen_the_request_sources(client):
    root, _, _ = client
    guardia_uscita.inizia('Fix src/pkg/core.py and src/pkg/util.py')
    state = _judge_order(f'Write {(root.parent / "repro.py").as_posix()} and run it.')
    _write(root, 'src/pkg/core.py')
    assert _outcome(state) == 'ignored'
    _write(root, 'src/pkg/util.py')
    assert _outcome(state) == 'executed'


def test_outside_script_is_measured_again_on_an_unchanged_tree(client, monkeypatch):
    """The diff cache is valid while the repository is unchanged; a script outside does not change it."""
    root, bridge, _ = client
    monkeypatch.setattr(client_tools, 'tree_state', lambda bridge: 'same tree')
    bridge.completion_state['diff_probe_fingerprint'] = 'same tree'
    guardia_uscita.inizia('Fix the crash.')
    state = _judge_order(f'Write {(root.parent / "repro.py").as_posix()} and run it.')
    _write(root.parent, 'repro.py')
    assert _outcome(state) == 'executed'


@pytest.mark.skipif(not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='needs enforced POSIX permissions')
def test_unreadable_outside_file_does_not_hide_the_project_change(client):
    root, _, _ = client
    guardia_uscita.inizia('Fix the crash.')
    locked = root.parent / 'locked'
    locked.mkdir()
    state = _judge_order(f'Write {(locked / "repro.py").as_posix()} and run it.')
    locked.chmod(0)
    try:
        _write(root, 'src/pkg/core.py')
        assert _outcome(state) == 'executed'
    finally:
        locked.chmod(0o700)


def test_network_path_is_never_measured(client):
    """Reading a UNC name would contact the server it mentions."""
    _, _, probes = client
    guardia_uscita.inizia('Fix the crash.')
    state = _judge_order('Write //server/share/repro.py and run it.')
    assert state['ciclope_source_paths'] == ['*']
    assert '>//server' not in ''.join(probes)
