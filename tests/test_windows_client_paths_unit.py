"""Source paths of a Windows client: drive letters, Git Bash mounts, free case."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from kairos.extensions.daimones.core.ciclope import source_recovery


@pytest.mark.parametrize('root,path,outside', [
    ('C:/Users/x/repo', 'C:/Users/x/scratch.py', True),
    ('C:/Users/x/repo', 'c:\\users\\X\\repo\\a.py', False),
    ('C:/Users/x/repo', '/c/Users/x/repo/a.py', False),
    ('C:/Users/x/repo', '/c/Users/x/b.py', True),
    ('C:/Users/x/repo', '/tmp/a.py', True),
    ('C:/Users/x/repo', 'D:/a.py', True),
    ('C:/Users/x/repo', 'pkg/a.py', False),
    ('/repo', '/repo/a.py', False),
    ('/repo', '/tmp/a.py', True),
    ('/repo', 'C:/a.py', False),
    ('', '/a.py', False),
])
def test_outside_repository(root, path, outside):
    bridge = SimpleNamespace(completion_state={'source_recovery_root': root})
    assert source_recovery._outside_repository(bridge, path) is outside


def test_named_sources_keep_the_drive_letter():
    assert source_recovery.named_sources('cat > C:/repo/pkg/a.py') == [
        'C:/repo/pkg/a.py']
