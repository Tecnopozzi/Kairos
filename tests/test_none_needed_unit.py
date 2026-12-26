"""More spellings of "no task" in DEDALO_TASK never reach the worker; tasks opening alike do."""
from __future__ import annotations

from pathlib import Path

import pytest

from kairos.core import router_engine
from test_citation_recall_unit import pytestmark, workspace  # noqa: F401
from test_dedalo_task_none_unit import FALLBACK, recall, run_turn, verdict
from test_none_coda_unit import DONE_WITHOUT_CITATIONS, NO_TASK, not_done

MARKERS = [
    'None needed.', 'None - all requirements are met', 'None — done', 'Nothing.', 'Nothing to do.',
]
MORE_MARKERS = [
    '**None needed.**', 'None – all checks pass.', 'None — already done.', 'None needed - everything is complete.',
    'None - no further changes needed.', 'None - nothing to do.', 'Nothing required.', 'None—done',
]
REAL_TASKS = [
    'None of the tests cover X; add one in test_x.py',
    'Nothing calls parse() on empty input; add a guard in src/p.py',
    'None-handling in load() is wrong; fix src/l.py',
    'None - but add a guard in src/p.py',
    'None - all requirements are met except the empty input; add a guard in src/p.py',
    'None - all requirements are met\nAdd a guard in src/p.py',
    'None - all requirements are not met',
    'None - make sure all requirements are met',
    'None - all tests must pass',
    'Nothing to do with parse(): fix load() in src/l.py',
    'None needed in load(); add a guard in src/p.py',
    'None needed - add a guard in src/p.py',
    'None-done',
]
# The words before the closing name what is still missing: the worker needs them.
MISSING_CASES = [
    'None - all cases except empty are covered',
    'None - all but one are covered',
    'None - all requirements except R3 are met',
    'None - all cases besides empty are covered',
    'None - all cases without input are covered',
    'None - nothing but tests needed',
    'None — the parser never is complete',
    'None - it almost is done',
    'None - the parser partially is complete',
]


def second_worker(workspace: Path, path: str, task: str, p_done: float | None) -> str:
    """The instruction of the second Dedalo when the judge writes ``task``."""
    if path == 'first':
        replies = [(not_done(task) if p_done is None else verdict(task), p_done)]
    else:
        replies = [(DONE_WITHOUT_CITATIONS, None),
                   (not_done(task) if p_done is None else recall(task), p_done)]
    workers = run_turn(workspace, [*replies, (verdict('none'), 0.99)])
    assert len(workers) >= 2, workers
    return workers[1]


@pytest.mark.parametrize('marker', MARKERS)
@pytest.mark.parametrize('path', ['first', 'recall'])
@pytest.mark.parametrize('p_done, fallback', [(None, NO_TASK), (0.6, FALLBACK)])
def test_marker_gives_the_fallback(
        workspace: Path, marker: str, path: str, p_done: float | None, fallback: str) -> None:
    message = second_worker(workspace, path, marker, p_done)
    assert fallback in message, message
    assert marker.rstrip('.') not in message, message


@pytest.mark.parametrize('task', [*REAL_TASKS[:4], MISSING_CASES[0]])
@pytest.mark.parametrize('path', ['first', 'recall'])
@pytest.mark.parametrize('p_done', [None, 0.6])
def test_real_task_reaches_the_worker(workspace: Path, task: str, path: str, p_done: float | None) -> None:
    message = second_worker(workspace, path, task, p_done)
    assert task in message, message
    assert NO_TASK not in message and FALLBACK not in message, message


@pytest.mark.parametrize('marker', [*MARKERS, *MORE_MARKERS])
def test_marker_is_read_as_no_task(marker: str) -> None:
    assert router_engine._leggi_verdetto_dedalo(not_done(marker)).compito == router_engine._COMPITO_ASSENTE
    assert router_engine._leggi_verdetto_dedalo(verdict(marker)).compito == ''


@pytest.mark.parametrize('task', [*REAL_TASKS, *MISSING_CASES])
def test_real_task_is_read_whole(task: str) -> None:
    assert router_engine._leggi_verdetto_dedalo(not_done(task)).compito == task


@pytest.mark.parametrize('hypothesis, expected', [
    ('Nothing calls parse() on empty input', 'Nothing calls parse() on empty input'),
    ('None of the tests cover X', 'None of the tests cover X'),
    ('Nothing.', 'the empty case fails'),
])
def test_only_a_whole_marker_leaves_the_hypothesis_to_the_reason(hypothesis: str, expected: str) -> None:
    text = f'OUTCOME: NOT DONE\nHYPOTHESIS: {hypothesis}\nREASON: the empty case fails\nDEDALO_TASK: fix src/p.py'
    assert router_engine._leggi_verdetto_dedalo(text).ipotesi == expected
