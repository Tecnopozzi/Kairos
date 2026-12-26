"""Regressioni di sicurezza sui comandi client e sulla mascheratura."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
from types import SimpleNamespace

import pytest

from kairos.extensions.channels import openai_engine
from kairos.extensions.daimones.core.ciclope import completion_locations as locations

from client_shell import run_sh


def test_client_script_private_install_and_cached_run(tmp_path, monkeypatch):
    monkeypatch.setenv('TMPDIR', str(tmp_path))
    execution = SimpleNamespace(installed_scripts=set())
    for _ in range(2):
        install, path = openai_engine._client_script(execution, 'kairos-unit', 'print("safe")')
        assert 'kairos-$(id -u)' in install
        assert '[ -O ' in install
        assert install.endswith(' && ')
        done = run_sh(install + locations.CLIENT_PYTHON + ' ' + path, bash=True, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        assert done.stdout.strip() == 'safe'
    private, = tmp_path.glob('kairos-*')
    if os.name == 'nt':
        return  # NTFS has no POSIX mode: the directory is as private as the user's temporary one
    assert private.name == f'kairos-{os.getuid()}'
    assert stat.S_IMODE(private.stat().st_mode) == 0o700
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in private.iterdir())


def test_failed_install_never_runs_existing_script(tmp_path, monkeypatch):
    monkeypatch.setenv('TMPDIR', str(tmp_path))
    execution = SimpleNamespace(installed_scripts=set())
    install, path = openai_engine._client_script(execution, 'kairos-unit', 'print("foreign")')
    # Il decodificatore fallisce; il comando successivo non deve partire.
    command = install.replace(locations.CLIENT_PYTHON + ' -c ', 'false ') + 'echo FOREIGN_RAN'
    done = run_sh(command, bash=True, capture_output=True, text=True)
    assert 'FOREIGN_RAN' not in done.stdout


@pytest.mark.skipif(os.name == "nt", reason="reads the POSIX owner, mode or symlink of the client directory")
def test_location_scripts_and_request_are_private(tmp_path, monkeypatch):
    from kairos.core import client_tools, verifica_completamento

    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True)
    monkeypatch.setenv('TMPDIR', str(tmp_path))
    monkeypatch.setattr(verifica_completamento, 'delivery_diff', lambda: ('', False))
    tool = {'function': {'name': 'bash', 'parameters': {'properties': {'command': {'type': 'string'}}}}}
    commands = []

    def call(name, arguments, **kwargs):
        command = arguments['command']
        commands.append(command)
        done = subprocess.run(['bash', '-c', command], cwd=tmp_path, capture_output=True, text=True)
        return done.stdout + done.stderr

    bridge = SimpleNamespace(tools=[tool], completion_state={}, windows_client=False, call=call)
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    for _ in range(2):
        result = locations.review_locations({'storia_chiamate': []})
        assert result['location_measurement'].startswith('client repository')
    assert all('[ -O ' in command and ' && ' in command for command in commands)
    private = tmp_path / f'kairos-{os.getuid()}'
    assert list(private.glob('*.json'))
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in private.iterdir())
    tool['function']['name'] = 'powershell'
    count = len(commands)
    assert 'not POSIX' in locations.review_locations({})['location_measurement']
    assert len(commands) == count


@pytest.mark.skipif(os.name == "nt", reason="reads the POSIX owner, mode or symlink of the client directory")
def test_private_directory_symlink_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv('TMPDIR', str(tmp_path))
    target = tmp_path / 'other'
    target.mkdir()
    (tmp_path / f'kairos-{os.getuid()}').symlink_to(target, target_is_directory=True)
    install, path = openai_engine._client_script(SimpleNamespace(installed_scripts=set()), 'kairos-unit', 'print(1)')
    done = subprocess.run(['bash', '-c', install + 'echo RAN'], capture_output=True, text=True)
    assert done.returncode != 0
    assert 'RAN' not in done.stdout


def test_baseline_uses_disposable_worktree_and_preserves_index(tmp_path):
    from kairos.core.verifica_completamento import _BASELINE_PROBE, _BASELINE_RESTORED

    def git(*args):
        return subprocess.check_output(['git', *args], cwd=tmp_path)

    git('init', '-q')
    nested = tmp_path / 'src'
    nested.mkdir()
    tracked = nested / 'value.txt'
    tracked.write_text('base\n')
    git('add', '.')
    git('-c', 'user.name=Unit', '-c', 'user.email=unit@example.org', 'commit', '-qm', 'base')
    tracked.write_text('staged')
    git('add', '.')
    tracked.write_text('working\n')
    (nested / 'untracked.txt').write_text('keep')
    before = (git('diff'), git('diff', '--cached'), git('status', '--porcelain'), git('worktree', 'list'))
    probe = _BASELINE_PROBE.format(cd='cd src\n', line='cat value.txt; false')
    # La traccia shell rileva qualunque invocazione di stash, anche in rami di ripiego.
    done = run_sh('set -x\n' + probe + '\nprintf SESSION_ALIVE', bash=True, cwd=tmp_path,
                  capture_output=True, text=True)
    assert 'git stash' not in done.stderr
    assert 'git worktree add --detach' in done.stderr
    assert 'working\n' in done.stdout and '\nbase\n' in done.stdout
    assert _BASELINE_RESTORED in done.stdout
    assert done.stdout.endswith('SESSION_ALIVE')
    assert tracked.read_text() == 'working\n'
    assert (nested / 'untracked.txt').read_text() == 'keep'
    assert before == (git('diff'), git('diff', '--cached'), git('status', '--porcelain'), git('worktree', 'list'))


@pytest.mark.parametrize('secret', [
    '-----BEGIN PRIVATE KEY-----\nYWJjZGVm\n-----END PRIVATE KEY-----',
    '-----BEGIN RSA PRIVATE KEY-----\nYWJjZGVm\n-----END RSA PRIVATE KEY-----',
    '-----BEGIN EC PRIVATE KEY-----\nYWJjZGVm\n-----END EC PRIVATE KEY-----',
    '-----BEGIN OPENSSH PRIVATE KEY-----\nYWJjZGVm\n-----END OPENSSH PRIVATE KEY-----',
    '-----BEGIN ENCRYPTED PRIVATE KEY-----\nYWJjZGVm\n-----END ENCRYPTED PRIVATE KEY-----',
    *[prefix + 'aB2c' * 9 for prefix in ('ghp_', 'gho_', 'ghu_', 'ghs_', 'ghr_')],
    *[prefix + 'a' * length
      for prefix in ('ghp_', 'gho_', 'ghu_', 'ghs_', 'ghr_')
      for length in (20, 35)],
    'github_pat_11ABCDEFG0aB2_345678901234567890',
    'glpat-aB2_3456789012345678-x', 'hf_' + 'aB2c' * 9,
    *[prefix + '123456-7890-aB2c' for prefix in ('xoxa-', 'xoxb-', 'xoxp-', 'xoxr-')],
    'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJl',
    'APP_KEY=opaque-value', 'APP_TOKEN=opaque-value', 'APP_SECRET=opaque-value',
    'APP_PASSWORD=opaque-value', 'APP_PASS=opaque-value', 'KEY=opaque-value',
    'API_KEY=opaque-value', 'DB_PASSWORD=opaque-value',
    'export APP_PASS="opaque value with spaces"',
])
@pytest.mark.parametrize('layer', ['cliduco', 'registro'])
def test_common_secrets_are_masked(secret, layer):
    from kairos.extensions.daimones.core.cliduco import cliduco
    from kairos.extensions.observability import registro

    redact = cliduco.oscura if layer == 'cliduco' else registro.maschera
    masked = redact('before\n' + secret + '\nafter')
    assert secret not in masked
    assert 'opaque' not in masked
    assert 'YWJjZGVm' not in masked
    assert masked.startswith('before\n') and masked.endswith('\nafter')


@pytest.mark.parametrize('suffix', ['KEY', 'TOKEN', 'SECRET', 'PASSWORD', 'PASS'])
def test_assignment_pattern_masks_entire_env_value(suffix):
    from kairos.extensions.daimones.core.cliduco.cliduco import _RE_ASSEGNAZIONE as _ASSEGNAZIONE

    line = f'export CUSTOM_{suffix}="opaque value with spaces"'
    masked = _ASSEGNAZIONE.sub(lambda m: next(g for g in m.groups() if g is not None) + '[MASKED]', line)
    assert 'opaque' not in masked and 'value with spaces' not in masked


def test_normal_text_is_preserved():
    from kairos.extensions.daimones.core.cliduco import cliduco
    from kairos.extensions.observability import registro

    text = 'A normal line: 12 tests passed.\nAPP_MODE=development\nSee package.module.function'
    assert cliduco.oscura(text) == text
    assert registro.maschera(text) == text


@pytest.mark.parametrize('text', [
    'from huggingface_hub import hf_hub_download',
    'the hf_hub module', 'ghp_x', 'gho_short_name', 'github_pat_', 'glpat-short', 'xoxb-1',
    'hf_' + 'a' * 29, 'ghp_' + 'a' * 19,
])
def test_identifiers_with_token_prefixes_stay_visible(text):
    from kairos.extensions.daimones.core.cliduco import cliduco
    from kairos.extensions.observability import registro

    assert cliduco.oscura(text) == text
    assert registro.maschera(text) == text


@pytest.mark.parametrize('text', [
    'compass=north', 'bypass = yes', 'monkey=banana', 'cache_key=abc',
    'MONKEY=banana', 'BYPASS=yes', 'COMPASS=north', 'export compass=north',
])
def test_lowercase_or_non_secret_env_keys_stay_visible(text):
    from kairos.extensions.daimones.core.cliduco import cliduco
    from kairos.extensions.observability import registro

    assert cliduco.oscura(text) == text
    assert registro.maschera(text) == text


@pytest.mark.skipif(os.name == "nt", reason="reads the POSIX owner, mode or symlink of the client directory")
@pytest.mark.parametrize('installed', [False, True])
def test_refused_private_dir_still_runs_worker_restore(tmp_path, monkeypatch, installed):
    import json
    from kairos.core.client_tools import ClientBridge

    repo = tmp_path / 'repo'
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    (repo / 'f.py').write_text('base\n')
    subprocess.run(['git', 'add', '.'], cwd=repo, check=True)
    subprocess.run(['git', '-c', 'user.name=Unit', '-c', 'user.email=unit@example.org',
                    'commit', '-qm', 'base'], cwd=repo, check=True)
    (repo / 'f.py').write_text('edited\n')
    monkeypatch.setenv('TMPDIR', str(tmp_path))
    # Una directory privata non nostra (qui un symlink) viene rifiutata dalla guardia.
    (tmp_path / 'other').mkdir()
    (tmp_path / f'kairos-{os.getuid()}').symlink_to(tmp_path / 'other', target_is_directory=True)
    tool = {'type': 'function', 'function': {'name': 'bash', 'parameters': {
        'type': 'object', 'properties': {'command': {'type': 'string'}}}}}
    execution = openai_engine.EngineExecution(ClientBridge(tools=[tool], sampling={}))
    if installed:
        openai_engine._client_script(execution, 'kairos-restores', openai_engine._REPEATED_RESTORE)
    execution.pending_command = 'git checkout -- f.py && echo WORKER_DONE'
    execution.client_steps = 1
    wrapped = openai_engine._repeated_restore_notice(
        execution, 'bash', json.dumps({'command': execution.pending_command}))
    done = subprocess.run(['bash', '-c', json.loads(wrapped)['command']], cwd=repo,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert (repo / 'f.py').read_text() == 'base\n'
    assert 'WORKER_DONE' in done.stdout
    assert len(done.stderr.splitlines()) == 1 and 'refused' in done.stderr
    assert not list((tmp_path / 'other').iterdir())


def test_baseline_keeps_untracked_and_ignored_files_and_the_users_worktree_records(tmp_path):
    from kairos.core.verifica_completamento import _BASELINE_PROBE

    repo = tmp_path / 'repo'

    def git(*args):
        return subprocess.check_output(['git', *args], cwd=repo, text=True)

    repo.mkdir()
    git('init', '-q')
    (repo / '.gitignore').write_text('ignored.txt\n')
    (repo / 'value.txt').write_text('base\n')
    git('add', '.')
    git('-c', 'user.name=Unit', '-c', 'user.email=unit@example.org', 'commit', '-qm', 'base')
    (repo / 'value.txt').write_text('working\n')
    (repo / 'tests').mkdir()
    (repo / 'tests' / 'test_new.py').write_text('new test\n')
    (repo / 'ignored.txt').write_text('built\n')
    stale = tmp_path / 'stale'
    git('worktree', 'add', '-q', '--detach', str(stale), 'HEAD')
    shutil.rmtree(stale)
    line = 'cat value.txt tests/test_new.py; cat ignored.txt || echo NO_IGNORED'
    done = run_sh(_BASELINE_PROBE.format(cd='', line=line), bash=True, cwd=repo, capture_output=True, text=True)
    base = done.stdout.split('[kairos-baseline] the same run on the original code:')[1]
    assert 'base\n' in base and 'new test\n' in base
    assert 'built\n' in base and 'NO_IGNORED' not in base
    assert 'not measured' not in done.stdout
    assert stale.as_posix() in git('worktree', 'list')
    assert (repo / 'tests' / 'test_new.py').read_text() == 'new test\n'
    assert 'tests/' in git('status', '--porcelain')
