"""The baseline must not mistake imports from the edited checkout for original code."""
from __future__ import annotations

import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

import pytest

from client_shell import run_sh
from kairos.core import verifica_completamento as completion


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(['git', *args], cwd=repo, text=True)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / 'repo'
    path.mkdir()
    scratch = tmp_path / 'scratch'
    scratch.mkdir()
    monkeypatch.setenv('TMPDIR', str(scratch))
    monkeypatch.setenv('PYTEST_DISABLE_PLUGIN_AUTOLOAD', '1')
    _git(path, 'init', '-q')
    return path


def _commit(repo: Path) -> None:
    _git(repo, 'add', '.')
    _git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.org', 'commit', '-qm', 'base')


def _probe(repo: Path, command: str) -> tuple[str, dict]:
    result = run_sh(completion._BASELINE_PROBE.format(cd='', line=command), bash=True,
                    cwd=repo, text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return result.stdout, completion._engine_test_entry(command, result.stdout)


@pytest.fixture
def external_site(repo: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Use real external .pth files with the existing interpreter, without another venv."""
    site = repo.parent / 'external-site'
    site.mkdir()
    startup = repo.parent / 'startup'
    startup.mkdir()
    (startup / 'sitecustomize.py').write_text(
        f'import site, sys\nsys.path.insert(0, {str(site)!r})\nsite.addsitedir({str(site)!r})\n')
    monkeypatch.setenv('PYTHONPATH', str(startup))
    return site


def _install_external(site: Path, *packages: str) -> None:
    subprocess.run(['uv', 'pip', 'install', '--python', sys.executable, '--target', str(site),
                    '--no-build-isolation', *packages], check=True, capture_output=True, text=True)


@pytest.mark.parametrize('finder', [False, True], ids=['pth', 'finder'])
def test_external_editable_cannot_clear_a_new_failure(repo: Path, finder: bool, external_site: Path) -> None:
    package = repo / 'src' / 'baseline_sample'
    package.mkdir(parents=True)
    source = package / '__init__.py'
    source.write_text('VALUE = 1\n')
    (repo / 'test_sample.py').write_text(
        'from baseline_sample import VALUE\ndef test_value():\n    assert VALUE == 1\n')
    config = ('[build-system]\nrequires = ["setuptools>=64"]\n'
              'build-backend = "setuptools.build_meta"\n'
              '[project]\nname = "baseline-sample"\nversion = "0.0.0"\n')
    if finder:
        config += '[tool.setuptools]\npackages = ["baseline_sample"]\npackage-dir = {baseline_sample = "src/baseline_sample"}\n'
    (repo / 'pyproject.toml').write_text(config)
    _commit(repo)
    _install_external(external_site, 'setuptools>=64')
    _install_external(external_site, '--no-deps', '-e', str(repo))
    python = Path(sys.executable)
    editable = next(external_site.glob('__editable__*.pth')).read_text()
    assert ('finder' in editable) == finder, editable
    # Keep build metadata out of the copy: only the environment outside the repository supplies imports.
    (repo / '.gitignore').write_text('*.egg-info/\n__pycache__/\n.pytest_cache/\n')
    _commit(repo)
    command = shlex.quote(python.as_posix()) + ' -m pytest -q -p no:cacheprovider test_sample.py'
    clean = run_sh(command, cwd=repo, capture_output=True, text=True)
    assert clean.returncode == 0, clean.stdout + clean.stderr
    source.write_text('VALUE = 200\n')
    output, entry = _probe(repo, command)
    assert entry['now'] == [1, 1], output
    assert not entry['complete'] or entry['base'] == [0, 1], output
    assert not entry['base_units'], output
    if not entry['complete']:
        assert 'not measured:' in output, output


def test_collection_path_mismatch_is_not_an_original_failure(repo: Path) -> None:
    (repo / 'conftest.py').write_text('')
    (repo / 'test_sample.py').write_text('def test_value():\n    assert False\n')
    (repo / 'pytest.ini').write_text('[pytest]\n')
    bootstrap = repo.parent / 'bootstrap.py'
    bootstrap.write_text(
        'import sys\n'
        f'sys.path.insert(0, {str(repo)!r})\nimport conftest\nimport pytest\n'
        'from pathlib import Path\nfrom _pytest.pathlib import import_path\n'
        'import_path(Path("conftest.py").resolve(), mode="prepend", root=Path.cwd(), consider_namespace_packages=False)\n'
        'raise SystemExit(pytest.main(["-q", "--confcutdir=.", "test_sample.py"]))\n')
    _commit(repo)
    command = shlex.quote(Path(sys.executable).as_posix()) + ' ' + shlex.quote(bootstrap.as_posix())
    output, entry = _probe(repo, command)
    assert 'ImportPathMismatchError' in output, output
    assert not entry['complete'], output
    assert not entry['base_units'], output
    assert 'not measured:' in output, output


@pytest.mark.parametrize('isolated', [False, True], ids=['normal', 'isolated'])
def test_only_attested_python_can_measure_the_original(repo: Path, isolated: bool) -> None:
    source = repo / 'value.py'
    source.write_text('VALUE = 1\n')
    (repo / 'test_sample.py').write_text(
        'def test_value():\n    import value\n    assert value.VALUE == 1\n')
    _commit(repo)
    source.write_text('VALUE = 200\n')
    options = ' -I' if isolated else ''
    command = shlex.quote(Path(sys.executable).as_posix()) + options + ' -m pytest -q test_sample.py'
    output, entry = _probe(repo, command)
    if isolated:
        assert not entry['complete'], output
        assert 'not measured:' in output, output
    else:
        assert entry['complete'] and entry['base'] == [0, 1], output
        assert entry['new_red'] == ['test_sample.py::test_value'], output


@pytest.mark.parametrize('prefix', [
    'PYTHONPATH=src ', 'env PYTHONPATH=src ', 'export PYTHONPATH=src; ',
    'PYTHONPATH="src" ', "PYTHONPATH='src' ", 'PYTHONPATH=src:$PYTHONPATH ',
    'OTHER=value PYTHONPATH=src ', 'PYTHONPATH=. ',
])
@pytest.mark.parametrize('runner', ['module', 'pytest'])
def test_pythonpath_assignment_preserves_guard_and_new_failure(repo: Path, prefix: str, runner: str) -> None:
    source = repo / ('src' if 'src' in prefix else '.') / 'value.py'
    source.parent.mkdir(exist_ok=True)
    source.write_text('VALUE = 1\n')
    (repo / 'test_sample.py').write_text(
        'def test_value():\n    import value\n    assert value.VALUE == 1\n')
    _commit(repo)
    source.write_text('VALUE = 200\n')
    executable = (shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest' if runner == 'module'
                  else shlex.quote((Path(sys.executable).parent / ('pytest.exe' if os.name == 'nt' else 'pytest')).as_posix()))
    command = prefix + executable + ' -q test_sample.py'
    output, entry = _probe(repo, command)
    assert entry['now'] == [1, 1], output
    if os.name == 'nt' and ':' in prefix:
        assert not entry['complete'] and 'not measured:' in output, output
        return
    assert entry['complete'] and entry['base'] == [0, 1], output
    assert entry['new_red'] == ['test_sample.py::test_value'], output


@pytest.mark.parametrize('assignment', ['PYTHONPATH=', 'PYTHONPATH=$PYTHONPATH:src'])
@pytest.mark.parametrize('renamed', [False, True])
def test_root_package_pythonpath_matches_original(
    repo: Path, monkeypatch: pytest.MonkeyPatch, assignment: str, renamed: bool,
) -> None:
    monkeypatch.delenv('PYTHONPATH', raising=False)
    package = repo / 'baseline_sample'
    package.mkdir()
    source = package / '__init__.py'
    source.write_text('VALUE = 1\n')
    (repo / 'tests').mkdir()
    (repo / 'tests/test_sample.py').write_text(
        'from baseline_sample import VALUE\n'
        'def test_value(): assert VALUE == 1\n'
        'def test_old(): assert False\n')
    _commit(repo)
    executable = Path(sys.executable).parent / ('pytest.exe' if os.name == 'nt' else 'pytest')
    command = assignment + ' ' + shlex.quote(executable.as_posix()) + ' -q -rfE tests'
    clean = run_sh(command, cwd=repo, capture_output=True, text=True)
    truth = completion._failed_units(clean.stdout)
    assert truth, clean.stdout + clean.stderr
    if ':src' in assignment:
        assert truth == {'tests/test_sample.py::test_old'}, clean.stdout + clean.stderr
    else:
        assert 'ModuleNotFoundError' in clean.stdout, clean.stdout + clean.stderr
    source.write_text('VALUE = 200\n')
    if renamed:
        package.rename(repo / 'renamed_sample')
    output, entry = _probe(repo, command)
    if os.name == 'nt' and ':' in assignment:
        assert not entry['complete'] and 'not measured:' in output, output
        return
    assert entry['complete'], output
    assert completion._failed_units(output.partition(completion._BASELINE_MARK)[2]) == truth, output
    if ':src' in assignment:
        assert entry['new_red'], output


def test_home_pythonpath_is_unmeasured(repo: Path) -> None:
    (repo / 'test_sample.py').write_text('def test_value(): assert True\n')
    _commit(repo)
    command = 'PYTHONPATH=~/src ' + shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest -q'
    output, entry = _probe(repo, command)
    assert not entry['complete'] and not entry['base_units'], output
    assert 'not measured:' in output, output


@pytest.mark.parametrize('launcher', ['PYTHONPATH=$(pwd) pytest', 'tox'])
def test_each_test_run_requires_import_attestation(
    repo: Path, monkeypatch: pytest.MonkeyPatch, launcher: str,
) -> None:
    source = repo / 'src/baseline_sample/__init__.py'
    source.parent.mkdir(parents=True)
    source.write_text('VALUE = 1\n')
    (repo / 'tests').mkdir()
    (repo / 'tests/test_sample.py').write_text(
        'from baseline_sample import VALUE\ndef test_value(): assert VALUE == 1\n')
    _commit(repo)
    python = Path(sys._base_executable)
    monkeypatch.setenv('PYTHONUSERBASE', str(repo.parent / 'user-base'))
    monkeypatch.delenv('PYTHONNOUSERSITE', raising=False)
    monkeypatch.delenv('PYTHONPATH', raising=False)
    site = Path(subprocess.check_output(
        [str(python), '-c', 'import site; print(site.getusersitepackages())'], text=True).strip())
    site.mkdir(parents=True)
    (site / 'editable.pth').write_text(
        str(Path(pytest.__file__).parent.parent) + '\n' + str(repo / 'src') + '\n')
    tools = repo.parent / 'tools'
    tools.mkdir()
    for name in ['pytest', 'tox']:
        wrapper = tools / name
        wrapper.write_text('#!/bin/sh\n' + ('unset PYTHONPATH\n' if name == 'tox' else '')
                           + 'exec ' + shlex.quote(python.as_posix())
                           + ' -m pytest -q -rfE --tb=no tests\n')
        wrapper.chmod(0o755)
    monkeypatch.setenv('PATH', str(tools) + os.pathsep + os.environ['PATH'])
    command = shlex.quote(python.as_posix()) + ' -c 1 && ' + launcher
    clean = run_sh(command, cwd=repo, capture_output=True, text=True)
    assert clean.returncode == 0, clean.stdout + clean.stderr
    source.write_text('VALUE = 200\n')
    output, entry = _probe(repo, command)
    assert 'tests/test_sample.py::test_value' in completion._failed_units(
        output.partition(completion._BASELINE_MARK)[0]), output
    assert not entry['complete'] and not entry['base_units'], output
    assert 'not measured: Python imports could not be verified' in output, output


def test_pythonpath_assignment_keeps_external_editable_unmeasured(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = repo / 'src' / 'value.py'
    source.parent.mkdir()
    source.write_text('VALUE = 1\n')
    (repo / 'test_sample.py').write_text(
        'def test_value():\n    import value\n    assert value.VALUE == 1\n')
    _commit(repo)
    # The existing base interpreter processes a real external user-site .pth, without a new venv.
    # Executable editable .pth files can prepend the original src ahead of PYTHONPATH.
    python = Path(sys._base_executable)
    monkeypatch.setenv('PYTHONUSERBASE', str(repo.parent / 'user-base'))
    monkeypatch.delenv('PYTHONNOUSERSITE', raising=False)
    site = Path(subprocess.check_output(
        [str(python), '-c', 'import site; print(site.getusersitepackages())'], text=True).strip())
    site.mkdir(parents=True)
    (site / 'editable.pth').write_text(
        str(Path(pytest.__file__).parent.parent) + '\n'
        + f'import sys; sys.path.insert(0, {str(source.parent)!r})\n')
    source.write_text('VALUE = 200\n')
    command = 'PYTHONPATH=src ' + shlex.quote(python.as_posix()) + ' -m pytest -q test_sample.py'
    output, entry = _probe(repo, command)
    assert entry['now'] == [1, 1], output
    assert not entry['complete'] and not entry['base_units'], output
    # Missing attestation is insufficient: this must be the active guard detecting original imports.
    assert 'not measured: Python import provenance could not be verified' in output, output


def test_pythonpath_text_is_not_an_assignment(repo: Path) -> None:
    (repo / 'test_sample.py').write_text(
        'def test_value():\n    import os, subprocess\n'
        '    assert os.environ["LITERAL"] == "PYTHONPATH=src"\n'
        '    assert subprocess.check_output(["echo", "PYTHONPATH=src"], text=True).strip() == "PYTHONPATH=src"\n')
    _commit(repo)
    command = ('echo PYTHONPATH=src; LITERAL="PYTHONPATH=src" PYTHONPATH=. '
               + shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest -q test_sample.py -o '
               + shlex.quote('junit_suite_name=PYTHONPATH=src << $(literal)'))
    output, entry = _probe(repo, command)
    assert entry['complete'] and entry['base'] == [0, 1], output
    assert output.count('\nPYTHONPATH=src\n') == 1, output


def test_counted_collection_errors_can_be_pre_existing(repo: Path) -> None:
    (repo / 'test_sample.py').write_text('this is invalid Python syntax !\n')
    _commit(repo)
    command = shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest -q test_sample.py'
    output, entry = _probe(repo, command)
    assert 'ERROR collecting' in output, output
    assert entry['complete'] and entry['base_units'] == ['test_sample.py (SyntaxError: invalid syntax)'], output
    assert not entry['new_red'], output
    assert 'not measured:' not in output, output
    assert completion._baseline_measured(output.partition(completion._BASELINE_MARK)[2])


def test_existing_startup_hook_is_preserved(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    startup = repo.parent / 'startup'
    startup.mkdir()
    (startup / 'sitecustomize.py').write_text('import builtins\nbuiltins.startup_value = 42\n')
    monkeypatch.setenv('PYTHONPATH', str(startup))
    (repo / 'test_sample.py').write_text(
        'def test_value():\n    import builtins\n    assert builtins.startup_value == 42\n')
    _commit(repo)
    command = shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest -q test_sample.py'
    output, entry = _probe(repo, command)
    assert entry['complete'] and entry['base'] == [0, 1], output


@pytest.mark.parametrize('arguments', ['"-I", ', '"-S", ', '"-E", ', '"-X", "dev", "-I", ', ''])
def test_python_children_bypassing_the_guard_are_refused(repo: Path, arguments: str) -> None:
    environment = ', env={}' if not arguments else ''
    (repo / 'test_sample.py').write_text(
        'def test_value():\n    import subprocess, sys\n'
        f'    subprocess.run([sys.executable, {arguments}"-c", "pass"], check=True{environment})\n')
    _commit(repo)
    command = shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest -q test_sample.py'
    output, entry = _probe(repo, command)
    assert not entry['complete'] and not entry['base_units'], output
    assert 'not measured:' in output, output


def test_shell_child_bypassing_the_guard_is_refused(repo: Path) -> None:
    (repo / 'test_sample.py').write_text(
        'def test_value():\n    import os, shlex, sys\n'
        '    assert os.system(shlex.quote(sys.executable) + " -S -c pass") == 0\n')
    _commit(repo)
    output, entry = _probe(repo, shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest -q test_sample.py')
    assert not entry['complete'] and not entry['base_units'], output
    assert 'not measured:' in output, output


@pytest.mark.parametrize('separator', [';', '&', '|', '('])
def test_shell_separator_cannot_hide_isolated_python(repo: Path, separator: str) -> None:
    child = 'python -I -c pass'
    shell = '(' + child + ')' if separator == '(' else 'true' + separator + child
    (repo / 'test_sample.py').write_text(
        'def test_value():\n    import subprocess\n'
        f'    subprocess.run(["sh", "-c", {shell!r}], check=True)\n')
    _commit(repo)
    output, entry = _probe(repo, shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest -q test_sample.py')
    assert not entry['complete'] and not entry['base_units'], output
    assert 'not measured:' in output, output


def test_colored_wrapper_without_pythonpath_requires_attestation(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    (repo / 'test_sample.py').write_text('def test_value():\n    assert True\n')
    _commit(repo)
    tools = repo.parent / 'tools'
    tools.mkdir()
    wrapper = tools / 'test-wrapper'
    wrapper.write_text('#!/bin/sh\nunset PYTHONPATH NO_COLOR\nexport FORCE_COLOR=1\nexec '
                       + shlex.quote(Path(sys.executable).as_posix())
                       + ' -m pytest -q -p no:cacheprovider test_sample.py\n')
    wrapper.chmod(0o755)
    monkeypatch.setenv('PATH', str(tools) + os.pathsep + os.environ['PATH'])
    output, entry = _probe(repo, 'test-wrapper')
    assert '\x1b[' in output, output
    assert not entry['complete'] and not entry['base_units'], output
    assert '[kairos-baseline] not measured: Python imports could not be verified' in output, output


def test_flat_editable_path_can_measure_the_original(repo: Path, external_site: Path) -> None:
    source = repo / 'baseline_sample.py'
    source.write_text('VALUE = 1\n')
    (repo / 'test_sample.py').write_text(
        'from baseline_sample import VALUE\ndef test_value():\n    assert VALUE == 1\n')
    _commit(repo)
    (external_site / 'flat.pth').write_text(str(repo) + '\n')
    python = Path(sys.executable)
    source.write_text('VALUE = 200\n')
    output, entry = _probe(repo, shlex.quote(python.as_posix()) + ' -m pytest -q test_sample.py')
    assert entry['complete'] and entry['base'] == [0, 1], output
    assert entry['new_red'] == ['test_sample.py::test_value'], output


@pytest.mark.parametrize('child', [
    'subprocess.run(["git", "--version"], check=True)',
    'subprocess.run([sys.executable, "-c", "pass"], check=True)',
    'subprocess.run([sys.executable, "-Werror", "-c", "pass"], check=True)',
    'subprocess.run([sys.executable, "-s", "-c", "pass"], check=True)',
    'subprocess.run([sys.executable, "-m", "pytest", "--version", "-rfE"], check=True)',
    'subprocess.run(["gcc", "-I/usr/include/python3.12", "-E", "-x", "c", "-"], input="", text=True, check=True)',
], ids=['git', 'python', 'python-Werror', 'python-s', 'pytest-options', 'gcc-include'])
def test_guarded_children_preserve_measurement(repo: Path, child: str) -> None:
    if '"gcc"' in child and not shutil.which('gcc'):
        pytest.skip('gcc is unavailable')
    (repo / 'test_sample.py').write_text(
        'def test_value():\n    import subprocess, sys\n    ' + child + '\n')
    _commit(repo)
    output, entry = _probe(repo, shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest -q test_sample.py')
    assert entry['complete'] and entry['base'] == [0, 1], output


def test_xdist_workers_preserve_measurement(repo: Path, external_site: Path) -> None:
    (repo / 'test_sample.py').write_text('def test_value():\n    assert True\n')
    _commit(repo)
    python = Path(sys.executable)
    _install_external(external_site, 'pytest-xdist')
    output, entry = _probe(repo, shlex.quote(python.as_posix()) + ' -m pytest -p xdist.plugin -n 2 -q test_sample.py')
    assert entry['complete'] and entry['base'] == [0, 1], output


@pytest.mark.parametrize('runner', ['cargo test', 'cargo test -p python-ast', 'npm test'])
def test_non_python_runner_needs_no_python_attestation(repo: Path, runner: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # A controlled runner report exercises the real shell probe and result parser without toolchains.
    tools = repo.parent / 'tools'
    tools.mkdir()
    summaries = {
        'cargo': 'test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out',
        'npm': 'Tests:       1 passed, 1 total',
    }
    executable = runner.split()[0]
    script = tools / executable
    script.write_text('#!/bin/sh\nprintf "%s\\n" ' + shlex.quote(summaries[executable]) + '\n')
    script.chmod(0o755)
    monkeypatch.setenv('PATH', str(tools) + os.pathsep + os.environ['PATH'])
    (repo / 'source.txt').write_text('base\n')
    _commit(repo)
    output, entry = _probe(repo, runner)
    assert entry['complete'] and entry['base'] == [0, 1], output


@pytest.mark.parametrize('launcher', ['tox', 'nox', 'test-wrapper'])
def test_launcher_clearing_pythonpath_cannot_clear_a_new_failure(
    repo: Path, monkeypatch: pytest.MonkeyPatch, launcher: str, external_site: Path,
) -> None:
    package = repo / 'src' / 'baseline_sample'
    package.mkdir(parents=True)
    source = package / '__init__.py'
    source.write_text('VALUE = 1\n')
    (repo / 'test_sample.py').write_text(
        'from baseline_sample import VALUE\ndef test_value():\n    assert VALUE == 1\n')
    _commit(repo)
    (external_site / 'sample.pth').write_text(str(repo / 'src') + '\n')
    python = Path(sys.executable)
    tools = repo.parent / 'tools'
    tools.mkdir()
    script = tools / launcher
    # The launcher loads its own site after clearing PYTHONPATH, as an external venv would.
    startup = 'import site; site.addsitedir(' + repr(str(external_site)) + '); import pytest; raise SystemExit(pytest.main())'
    script.write_text('#!/bin/sh\nunset PYTHONPATH\nexec ' + shlex.quote(python.as_posix())
                      + ' -c ' + shlex.quote(startup)
                      + ' -q -p no:cacheprovider test_sample.py\n')
    script.chmod(0o755)
    monkeypatch.setenv('PATH', str(tools) + os.pathsep + os.environ['PATH'])
    clean = run_sh(launcher, cwd=repo, capture_output=True, text=True)
    assert clean.returncode == 0, clean.stdout + clean.stderr
    source.write_text('VALUE = 200\n')
    output, entry = _probe(repo, launcher)
    assert '1 failed in ' in output.partition(completion._BASELINE_MARK)[0], output
    assert not completion._baseline_measured(output.partition(completion._BASELINE_MARK)[2]), output
    assert not entry['complete'] and not entry['base_units'], output
    assert '[kairos-baseline] not measured: Python imports could not be verified' in output, output


def test_tmpdir_inside_repository_terminates(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = repo / 'value.py'
    source.write_text('VALUE = 1\n')
    monkeypatch.setenv('ORIGINAL_SOURCE', str(source))
    (repo / 'test_sample.py').write_text(
        'def test_value():\n    import os\n'
        '    with open(os.environ["ORIGINAL_SOURCE"]) as stream:\n        assert stream.read()\n')
    _commit(repo)
    scratch = repo / 'scratch'
    scratch.mkdir()
    monkeypatch.setenv('TMPDIR', str(scratch))
    output, entry = _probe(repo, shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest -q test_sample.py')
    assert not entry['complete'], output
    assert '[kairos-baseline] not measured: Python import provenance could not be verified' in output, output
    assert '1 passed' in output.partition(completion._BASELINE_MARK)[2], output


@pytest.mark.parametrize('metadata', ['.git/HEAD', 'sample.egg-info/PKG-INFO', 'sample.dist-info/METADATA'])
def test_original_metadata_is_not_source(repo: Path, monkeypatch: pytest.MonkeyPatch, metadata: str) -> None:
    path = repo / metadata
    if not path.exists():
        path.parent.mkdir(parents=True)
        path.write_text('metadata\n')
    monkeypatch.setenv('ORIGINAL_METADATA', str(path))
    (repo / 'test_sample.py').write_text(
        'def test_value():\n    import os\n'
        '    with open(os.environ["ORIGINAL_METADATA"]) as stream:\n        assert stream.read()\n')
    _commit(repo)
    output, entry = _probe(repo, shlex.quote(Path(sys.executable).as_posix()) + ' -m pytest -q test_sample.py')
    assert entry['complete'] and entry['base'] == [0, 1], output


def test_unmeasured_output_is_withheld_from_judge(monkeypatch: pytest.MonkeyPatch) -> None:
    from kairos.core import router_engine

    reason = '[kairos-baseline] not measured: Python import provenance could not be verified'
    output = '1 failed in 0.1s\n' + completion._BASELINE_MARK + '\n2 failed in 0.2s\n' + reason
    monkeypatch.setattr(router_engine, '_client_probe', lambda command: output)
    record = {'strumento': 'bash', 'argomenti': {'command': 'python -m pytest'}, 'esito': '1 failed in 0.1s'}
    state: dict = {}
    for _ in range(3):
        completion._baseline_probe(state, [record], record)
    original = state['red_run_evidence'].partition('Original code:\n')[2].split('\nDecide', 1)[0]
    assert original == reason
