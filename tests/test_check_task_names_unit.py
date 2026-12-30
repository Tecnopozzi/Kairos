from __future__ import annotations

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    'check_task_names', Path(__file__).resolve().parent.parent / 'tools' / 'check_task_names.py')
ctn = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ctn)

# Built at run time so this file does not trip the check it tests.
SEP = '_' * 2
ID = 'acme' + SEP + 'widget-42'


def test_finds_instance_ids_exercises_and_short_ids(tmp_path):
    bench = tmp_path / 'polyglot' / 'python' / 'exercises' / 'practice' / 'no-such-exercise'
    bench.mkdir(parents=True)
    ids = tmp_path / 'ids.txt'
    ids.write_text(ID + '\n', encoding='utf-8')
    repo = tmp_path / 'repo'
    repo.mkdir()
    (repo / 'clean.py').write_text('exercise = 1  # a bare word is not a task identity\n', encoding='utf-8')
    (repo / 'a.md').write_text('see Python/No-Such-Exercise\n', encoding='utf-8')
    (repo / 'b.txt').write_text('fixed widget-42 here\n', encoding='utf-8')
    (repo / 'c.txt').write_text('other' + SEP + 'thing-7\n', encoding='utf-8')
    (repo / 'near.txt').write_text('big-widget-42 widget-420 widget-42x python/no-such-exercises\n',
                                   encoding='utf-8')
    (repo / 'widget-42').mkdir()
    (repo / 'widget-42' / 'notes.txt').write_text('nothing here\n', encoding='utf-8')
    names = ctn.polyglot_names(tmp_path / 'polyglot') | ctn.id_names(ids)
    assert names == {'python/no-such-exercise', ID, 'widget-42'}
    assert ctn.check(repo, names) == [
        'a.md:1: Python/No-Such-Exercise',
        'b.txt:1: widget-42',
        'c.txt:1: other' + SEP + 'thing-7',
        'widget-42/notes.txt:path: widget-42',
    ]


def test_clean_tree_and_skipped_dirs(tmp_path):
    (tmp_path / '.venv' / 'lib').mkdir(parents=True)
    (tmp_path / '.venv' / 'lib' / 'x.py').write_text(ID + '\n', encoding='utf-8')
    for skipped in ('.git', '__pycache__'):
        (tmp_path / skipped).mkdir()
        (tmp_path / skipped / 'x.txt').write_text(ID + '\n', encoding='utf-8')
    (tmp_path / 'blob.bin').write_bytes(b'\x00' + ID.encode())
    (tmp_path / 'ok.py').write_text('print(1)\n', encoding='utf-8')
    assert ctn.check(tmp_path, {'python/no-such-exercise'}) == []


def test_defaults_reject_known_task_names_and_private_home_paths(tmp_path):

    import subprocess
    import sys

    markers = sorted(ctn.DEFAULT_NAMES) + ["/" + "home/user/project"]
    for number, marker in enumerate(markers):
        (tmp_path / f"case{number}.txt").write_text(marker.upper(), encoding="utf-8")
    result = subprocess.run([sys.executable, str(Path(ctn.__file__)), str(tmp_path)],
                            capture_output=True, text=True)
    assert result.returncode == 1
    assert f"found: {len(markers)}" in result.stdout
    assert len(ctn.check(tmp_path)) == len(markers)
