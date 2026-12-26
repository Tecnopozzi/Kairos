"""A Windows client names its test runner with the launcher suffix."""
from __future__ import annotations

import pytest

from kairos.core.verifica_completamento import _pytest_run, runner_di


@pytest.mark.parametrize('command,runner', [
    ('C:/venv/Scripts/python.exe -m pytest -q tests/', 'pytest'),
    ('cd C:/repo && .venv/Scripts/pytest.exe -q', 'pytest'),
    (r"'C:\venv\Scripts\python.exe' -m pytest -q", 'pytest'),
    ('./mvnw.cmd test', 'maven'),
    ('./gradlew.bat check', 'gradle'),
    ('npx.cmd jest', 'jest'),
    ('python.exe script.py', ''),
    ('cat pytest.exe', ''),
])
def test_launcher_suffix_does_not_hide_the_runner(command, runner):
    assert runner_di(command) == runner


@pytest.mark.parametrize('command', [
    'cd C:/repo && .venv/Scripts/pytest.exe -q tests/test_a.py',
    'cd C:/repo && C:/venv/Scripts/python.exe -m pytest -q tests/test_a.py',
])
def test_pytest_run_reads_windows_launchers(command):
    cwd, paths, _ = _pytest_run(command)
    assert (cwd, paths) == ('C:/repo', ('tests/test_a.py',))
