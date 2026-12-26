"""A DONE proves a requirement with a command that ran code, never with reads alone.

The gate accepted any recorded result with an output, and a `find` or a `cat` always has one:
the first reads of the work, made before any edit, were cited as proof of every behaviour.
"""
from __future__ import annotations

import json

import pytest

from kairos.core import client_tools, guardia_uscita, router_engine
from kairos.core import verifica_completamento as vc

REQUEST = ('The resolver loses the group flag.\n\n'
           '- Specs in an optional group are installed as implicit\n'
           '- `tool clean` removes the implicit specs\n')


def _run(command: str, output: str = 'some output') -> dict:
    return {'strumento': 'shell', 'argomenti': {'command': command}, 'esito': output}


READS = [_run('find . -name "*.py" | xargs grep -l group'), _run('cat src/a.py'),
         _run("sed -n '1,40p' src/a.py"), _run('git diff')]
EDIT = _run("sed -i 's/explicit/implicit/' src/a.py", '')
CHECK = _run('python -c "import a; print(a.install())"', 'implicit')
HISTORY = [*READS, EDIT, CHECK]
CODE_DIFF = 'diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n-x\n+y\n'


def _done(refs: dict[str, list[int]]) -> str:
    return 'OUTCOME: DONE\nREQUIREMENT_RESULTS: ' + json.dumps(refs)


@pytest.mark.parametrize('diff', ['', CODE_DIFF])
def test_reads_alone_prove_no_requirement(diff):
    gap = vc.citation_gap(REQUEST, _done({'1': [2, 3], '2': [1, 4]}), HISTORY, diff)
    assert 'requirement 1' in gap and 'requirement 2' in gap


def test_only_the_requirement_without_a_run_is_named():
    gap = vc.citation_gap(REQUEST, _done({'1': [1], '2': [2, 6]}), HISTORY, CODE_DIFF)
    assert 'requirement 1' in gap and 'requirement 2' not in gap


def test_a_run_is_accepted_and_invalid_references_stay_refused():
    assert vc.citation_gap(REQUEST, _done({'1': [6], '2': [6]}), HISTORY, CODE_DIFF) == ''
    assert 'Missing recorded result references' in vc.citation_gap(
        REQUEST, _done({'1': [99], '2': [5]}), HISTORY, CODE_DIFF)


@pytest.mark.parametrize('command, ran', [
    ('find . -name "*.py" | xargs grep -l x', False),
    ('find . -print0 | xargs -0 -n 1 grep -l x | head', False),
    ('ls | xargs -I {} cat {}', False),
    ('ls | xargs', False),
    ('ls tests | xargs pytest', True),
    ('ls | xargs -n 1 python', True),
    ('grep -rl x . | xargs sed -i s/x/y/', True),
    ('ls | xargs rm', True),
])
def test_xargs_is_what_it_runs(command, ran):
    assert vc._executed(command) is ran


@pytest.mark.parametrize('command', [
    'git -C /repo diff src/a.py', 'git --no-pager diff', 'git.exe -C repo diff', 'git reset --hard HEAD', 'git add -A',
    'cp src/a.py /tmp/a.py', 'rm src/b.py', 'grep x src || true', 'replace --file src/a.py',
    "Set-Content src/a.py 'x = 1'", 'Copy-Item a.py b.py'])
def test_repository_upkeep_and_edits_prove_no_requirement(command):
    history = [_run(command), EDIT, CHECK]
    gap = vc.citation_gap(REQUEST, _done({'1': [1], '2': [3]}), history, CODE_DIFF)
    assert 'none of them ran the code, for requirement 1' in gap and 'requirement 2' not in gap


@pytest.mark.parametrize('command', ['cd /repo && git diff && python check.py', 'cp a b && make test',
                                     'git stash && pytest; git stash pop', '.venv/Scripts/python.exe check.py'])
def test_a_run_next_to_upkeep_is_still_a_run(command):
    assert vc._ran_code(_run(command))


@pytest.mark.parametrize('path, document', [
    ('LICENSE', True), ('LICENSE-MIT', True), ('README', True), ('docs/CHANGELOG.txt', True), ('notes.txt', True),
    ('docs\\notes.txt', True), ('requirements.txt', False), ('requirements/base.txt', False),
    ('dev-requirements.txt', False), ('constraints.txt', False), ('src/CMakeLists.txt', False),
    ('src/history.py', False), ('src/license/check.go', False), ('Makefile', False), ('src/history-view.js', False), ('MYLICENSE', False)])
def test_prose_files_need_no_run_and_build_inputs_do(path, document):
    done, read = _done({'1': [1], '2': [1]}), _run('cat ' + path)
    diff = f'diff --git a/{path} b/{path}\n@@ -1 +1 @@\n-x\n+y\n'
    assert (vc.citation_gap(REQUEST, done, [read], diff) == '') is document
    quoted = f'diff --git "a/{path}" "b/{path}"\n@@ -1 +1 @@\n-x\n+y\n'
    assert (vc.citation_gap(REQUEST, done, [read], quoted) == '') is document
    # Without a delivery diff the recorded edit names the file.
    edited = [read, {'strumento': 'write_file', 'argomenti': {'path': path, 'content': 'y'}, 'esito': 'ok'}]
    assert (vc.citation_gap(REQUEST, done, edited) == '') is document


def test_an_unrecognized_change_without_a_diff_still_needs_a_run():
    assert vc.citation_gap(REQUEST, _done({'1': [2], '2': [2]}), [_run('rm src/b.py'), _run('ls src')])


@pytest.mark.parametrize('record, ran', [
    ({'strumento': 'client.write_file', 'argomenti': {'path': 'a.py', 'content': 'x'}, 'esito': 'ok'}, False),
    ({'strumento': 'editor', 'argomenti': {'command': 'str_replace', 'path': 'a.py'}, 'esito': 'ok'}, False),
    ({'strumento': 'read_file', 'argomenti': {'path': 'a.py'}, 'esito': 'x'}, False),
    ({'strumento': 'editor', 'argomenti': {'command': 'view', 'path': 'a.py'}, 'esito': 'x'}, False),
    ({'strumento': 'run_tests', 'argomenti': {}, 'esito': '2 passed'}, True),
    (_run('pytest', 'NOT EXECUTED: refused'), False),
    (_run(r'python tests\check.py', 'ok'), True),
    (_run('Get-Content a.py | Select-String x', 'x'), False),
])
def test_records_without_a_posix_command(record, ran):
    assert vc._ran_code(record) is ran


def test_work_with_nothing_to_run_keeps_reads_as_evidence():
    done = _done({'1': [1], '2': [1]})
    documents = CODE_DIFF.replace('src/a.py', 'docs/guide.md')
    assert vc.citation_gap(REQUEST, done, [_run('cat docs/guide.md')], documents) == ''
    edited = [_run('cat docs/guide.md'), _run("sed -i 's/a/b/' docs/guide.md", '')]
    assert vc.citation_gap(REQUEST, done, edited) == ''
    assert vc.citation_gap(REQUEST, done, READS) == ''
    # One source file among the documents is work that can run.
    assert vc.citation_gap(REQUEST, done, edited, documents + CODE_DIFF)


def test_review_marks_reads_only_where_a_run_is_needed():
    review = vc.requirement_review(REQUEST, HISTORY, CODE_DIFF)
    # Four reads and the edit: the label says what they share, an edit is not a read.
    assert review.count('"ran_code": false}') == 5 and 'read_only' not in review
    assert 'ran_code' not in vc.requirement_review(REQUEST, READS)


@pytest.mark.parametrize('room, steps, refused', [
    (True, None, True), (True, 5, True), (True, 0, False), (False, 5, False)])
def test_completion_gate_asks_for_a_run_while_a_round_is_left(monkeypatch, room, steps, refused):
    bridge = client_tools.ClientBridge([])
    bridge.remaining_steps = steps
    monkeypatch.setattr(client_tools, 'active', lambda: bridge)
    monkeypatch.setattr(router_engine, '_client_probe', lambda _command: 'completion-diff: changed')
    reply = _done({'1': [2], '2': [3]})
    guardia_uscita.inizia(REQUEST)
    turn = guardia_uscita.stato_estensioni()
    turn.update(completion_history=list(HISTORY), delivery_diff=CODE_DIFF)
    gap = router_engine._completion_gap(REQUEST, reply, room=room)
    assert bool(gap) is refused
    if refused:
        assert router_engine._solo_citazioni_mancanti(REQUEST, reply, gap)
