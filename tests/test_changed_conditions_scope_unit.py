"""Changed conditions come from real source diffs, including paths containing spaces."""
from __future__ import annotations

import subprocess
import pytest
from kairos.core.router_engine import _changed_conditions
from test_delivery_new_files_unit import _git


def _diff(tmp_path, name, before, after):
    _git(tmp_path, 'init', '-q')
    _git(tmp_path, 'config', 'user.email', 't@t')
    _git(tmp_path, 'config', 'user.name', 't')
    path = tmp_path / name
    path.write_text(before, encoding='utf-8')
    _git(tmp_path, 'add', '.')
    _git(tmp_path, 'commit', '-qm', 'base')
    path.write_text(after, encoding='utf-8')
    return subprocess.check_output(['git', '-c', 'core.quotePath=false', 'diff', '-U0'], cwd=tmp_path, text=True)


@pytest.mark.parametrize('name', ['README.md', 'CHANGELOG', 'poetry.lock'])
def test_prose_and_lockfiles_do_not_trigger(tmp_path, name):
    assert _changed_conditions(_diff(tmp_path, name, 'old\n', 'Use this flag when you need it\n')) == []


@pytest.mark.parametrize('line', ['return a and b', 'x = a in b', 'match x:', 'return data.filter(check)'])
def test_source_condition_forms_in_paths_with_spaces(tmp_path, line):
    name = 'source file.py' if '.filter' not in line else 'source file.js'
    rows = _changed_conditions(_diff(tmp_path, name, 'x = 0\n', line + '\n'))
    assert rows and rows[0].startswith(name + ':1 +')


def test_removed_condition_is_still_a_condition_change(tmp_path):
    rows = _changed_conditions(_diff(tmp_path, 'm.py', 'return a and b\n', 'return a\n'))
    assert rows == ['m.py:1 -return a and b']


@pytest.mark.parametrize('text', ['"""Use this if needed."""\nx = 2\n',
                                 '"""Docstring.\nif the list is empty\n"""\nx = 2\n',
                                 'message = "if empty: return"\n', '# if empty: return\n'])
def test_strings_docstrings_and_comments_are_not_conditions(tmp_path, text):
    assert _changed_conditions(_diff(tmp_path, 'm.py', 'x = 1\n', text)) == []


@pytest.mark.parametrize('name,line', [
    ('m.py', '    end of doc."""\n    if x > 3:'),
    ('m.py', 'y = a // b if c else d'),
    ('m.js', 'this.#p; if (a) {}'),
    ('m.py', 'return a == b'),
    ('m.js', 'return a ? b : c'),
    ('m.hh', 'if (a) {}'),
])
def test_review_hidden_conditions_are_observed(tmp_path, name, line):
    assert _changed_conditions(_diff(tmp_path, name, 'value = 0\n', line + '\n'))


@pytest.mark.parametrize('line', ['m = re.match(a, b)', 'from x import filter', 'if the list is empty'])
def test_review_non_conditions_do_not_trigger(tmp_path, line):
    assert _changed_conditions(_diff(tmp_path, 'm.py', 'x = 0\n', line + '\n')) == []


@pytest.mark.parametrize('name,line', [
    ('m.py', 'def f(x) -> int:'), ('m.py', 'y = x << 2'), ('m.py', 'y = x >> 2'),
    ('m.ts', 'const f = (x) => x + 1'), ('m.ts', 'let xs: Array<string>'),
    ('m.cpp', '#include <stdio.h>'), ('m.cpp', 'p->x = 2;'), ('m.php', '$a->b = 2;'),
    ('m.rs', 'fn f() -> u8 { 1 }'), ('m.go', 'x := <-ch'),
    ('m.cpp', 'std::vector<std::vector<int>> xs;'),
    ('m.sh', 'echo x > out.txt'), ('m.sh', 'cat < in.txt'), ('m.sh', 'echo x >> out.txt'),
])
def test_noncomparison_angle_syntax_does_not_trigger(tmp_path, name, line):
    assert _changed_conditions(_diff(tmp_path, name, 'value = 0\n', line + '\n')) == []


@pytest.mark.parametrize('name,line', [
    ('m.py', 'return x < 3'), ('m.py', 'return x>3'), ('m.py', 'return a<b>c'), ('m.py', 'return x<-1'),
    ('m.cpp', 'return x < 3;'), ('m.ts', 'const ok = x >= 3'),
    ('m.rs', 'let ok = p.x <= 3;'), ('m.go', 'ok := x > 3'),
    ('m.sh', '[[ a > b ]]'),
])
def test_real_angle_comparisons_still_trigger(tmp_path, name, line):
    assert _changed_conditions(_diff(tmp_path, name, 'value = 0\n', line + '\n'))
