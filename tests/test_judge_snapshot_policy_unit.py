"""Judge work-log snapshots follow the trace switch, are masked and expire with the traces."""

from __future__ import annotations

import os
import time

import pytest

from kairos import config
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge
from kairos.extensions.observability import traccia_gusci

TOKEN = 'ghp_' + 'A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8'
WORK = f'[dedalo] done\nexport password=critic-test-only\ngit push https://{TOKEN}@github.com/x/y'
HISTORY = [{'strumento': 'bash', 'argomenti': {'command': 'echo password=critic-test-only'},
            'risultato': f'token {TOKEN}'}]


@pytest.fixture
def traces(monkeypatch, tmp_path):
    monkeypatch.setattr(config, 'TRACCE_ROOT', tmp_path)
    for key in ('REGISTRO', 'TRACCIA_GUSCI', 'SCATOLA_NERA'):
        monkeypatch.setattr(config, key, False)
    yield tmp_path
    traccia_gusci.inizia_turno('', 0, abilitata=False)


def test_all_switches_off_leaves_no_snapshot(traces):
    traccia_gusci.inizia_turno('snapshot-off', 1)
    assert judge.save_log(WORK, HISTORY) is None
    assert not [p for p in traces.rglob('*') if p.is_file()]


def test_tracing_on_writes_masked_snapshot(traces, monkeypatch):
    monkeypatch.setattr(config, 'TRACCIA_GUSCI', True)
    traccia_gusci.inizia_turno('snapshot-on', 1)
    path = judge.save_log(WORK, HISTORY)
    assert path is not None and path.exists() and path.name.startswith('judge-work-')
    text = path.read_text(encoding='utf-8')
    assert '[dedalo] done' in text
    assert 'critic-test-only' not in text
    assert TOKEN not in text


def test_retention_deletes_old_snapshot(traces, monkeypatch):
    monkeypatch.setattr(config, 'TRACCIA_GUSCI_GIORNI', 1)
    monkeypatch.setattr(traccia_gusci, '_ultimo_cleanup', None)
    folder = traces / 'scope'
    folder.mkdir()
    old, fresh = folder / 'judge-work-old.json', folder / 'judge-work-new.json'
    old.write_text('{}'), fresh.write_text('{}')
    stale = time.time() - 3 * 86400
    os.utime(old, (stale, stale))
    traccia_gusci._pulisci_vecchie(traces)
    assert not old.exists() and fresh.exists()
