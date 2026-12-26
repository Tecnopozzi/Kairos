"""A no-task DEDALO_TASK never reaches the worker as a bare line, with or without confidence."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from kairos.core import router_engine
from test_citation_recall_unit import CITATIONS, pytestmark, workspace  # noqa: F401
from test_dedalo_task_none_unit import FALLBACK, REAL_TASK, recall, run_turn, verdict

NO_TASK = 'Recheck the requested cases against the current diff'
MARKERS = ['None.', 'none', 'None', 'None required.', 'None (all checks pass).']
DONE_WITHOUT_CITATIONS = 'OUTCOME: DONE\nSIGNAL: Both cases checked.\nHYPOTHESIS: none\nDEDALO_TASK: none'


def not_done(task: str, label: str = 'DEDALO_TASK:') -> str:
    return f'OUTCOME: NOT DONE\nSIGNAL: Negative input fails.\nHYPOTHESIS: increment ignores negatives\n{label} {task}'


def assert_no_marker_line(message: str) -> None:
    bare = [line for line in message.splitlines()
            if re.fullmatch(r'[\W_]*(?:none|n/a)(?:\s+required|\s*\([^)]*\))?[\W_]*', line.strip(), re.I)]
    assert not bare, message


@pytest.mark.parametrize('marker', MARKERS)
@pytest.mark.parametrize('path', ['first', 'recall'])
def test_not_done_none_marker_without_confidence_gives_the_fallback(
        workspace: Path, marker: str, path: str) -> None:
    replies = [(not_done(marker), None)] if path == 'first' else [
        (DONE_WITHOUT_CITATIONS, None), (not_done(marker), None)]
    workers = run_turn(workspace, [*replies, (verdict('none'), 0.99)])
    assert len(workers) >= 2, workers
    assert_no_marker_line(workers[1])
    assert NO_TASK in workers[1], workers[1]


@pytest.mark.parametrize('marker', ['None required.', 'None (all checks pass).'])
def test_low_confidence_none_marker_gives_the_fallback(
        workspace: Path, marker: str) -> None:
    workers = run_turn(workspace, [(verdict(marker), 0.6), (verdict('none'), 0.99)])
    assert len(workers) >= 2, workers
    assert_no_marker_line(workers[1])
    assert FALLBACK in workers[1], workers[1]


def test_bold_label_is_read_as_the_marker(workspace: Path) -> None:
    workers = run_turn(workspace, [(not_done('None.', '**DEDALO_TASK**:'), None), (verdict('none'), 0.99)])
    assert len(workers) >= 2, workers
    assert_no_marker_line(workers[1])
    assert '**DEDALO_TASK**' not in workers[1], workers[1]
    assert NO_TASK in workers[1], workers[1]


@pytest.mark.parametrize('path', ['first', 'recall'])
def test_real_task_starting_with_none_reaches_the_worker_without_confidence(workspace: Path, path: str) -> None:
    replies = [(not_done(REAL_TASK), None)] if path == 'first' else [
        (DONE_WITHOUT_CITATIONS, None), (not_done(REAL_TASK), None)]
    workers = run_turn(workspace, [*replies, (verdict('none'), 0.99)])
    assert len(workers) >= 2, workers
    assert REAL_TASK in workers[1], workers[1]
    assert NO_TASK not in workers[1]


def test_none_hypothesis_is_not_the_verdict_reason() -> None:
    read = router_engine._leggi_verdetto_dedalo(
        'OUTCOME: NOT DONE\nSIGNAL: x\nHYPOTHESIS: none\nDEDALO_TASK: add a test\nREASON: tests missing')
    assert read.ipotesi == 'tests missing'
    assert read.compito == 'add a test'
    assert router_engine._leggi_verdetto_dedalo('OUTCOME: NOT DONE\nHYPOTHESIS: None.').ipotesi == ''
