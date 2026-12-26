"""Chain references: a cycle is refused at save time and fails clearly if already saved; DB errors are loud."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from kairos import config
from kairos.core import db
from kairos.extensions.daimones.core.hodegos import hodegos_catene as catene


@pytest.fixture(autouse=True)
def fresh_db(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(config, 'DB_PATH', tmp_path / 'k.db')
    monkeypatch.delenv('KAIROS_MODEL_ONLY', raising=False)
    monkeypatch.setattr(catene, '_DB_RETRY_SECONDS', 0)
    db.init_db()


def _insert(role: str, models: list[str]) -> None:
    with db.connect() as conn:
        for i, mid in enumerate(models):
            conn.execute('INSERT INTO routing_chains (role, position, model_id) VALUES (?, ?, ?)', (role, i, mid))


@pytest.mark.parametrize('role, chain', [
    ('pensiero', ['role:cheap']),        # cheap is an alias of pensiero itself
    ('pensiero', ['m1', 'role:chat']),  # chat's default points to cheap
])
def test_self_reference_is_refused_and_nothing_is_written(role: str, chain: list[str]) -> None:
    with pytest.raises(ValueError, match='cycle'):
        catene.save_chain(role, chain)
    assert catene._db_chain(role) is None


def test_indirect_cycle_is_refused() -> None:
    catene.save_chain('wiki', ['role:cheap'])
    with pytest.raises(ValueError, match='cycle'):
        catene.save_chain('pensiero', ['role:wiki'])


def test_reference_to_another_queue_is_saved() -> None:
    catene.save_chain('pensiero', ['m1', 'm2'])
    assert catene.save_chain('wiki', ['role:cheap']) == ['m1', 'm2']


def test_bad_row_already_saved_fails_clearly_and_can_be_fixed() -> None:
    _insert('pensiero', ['role:cheap'])
    with pytest.raises(catene.ChainCycleError, match='role:cheap'):
        catene.raw_chain('pensiero')
    assert catene.save_chain('pensiero', ['m1']) == ['m1']


def test_db_error_is_retried_then_raised(monkeypatch: Any, caplog: Any) -> None:
    calls = []

    def locked(*_a: Any, **_k: Any) -> Any:
        calls.append(1)
        raise sqlite3.OperationalError('database is locked')

    monkeypatch.setattr(db, 'connect', locked)
    with pytest.raises(RuntimeError, match='database is locked'):
        catene.raw_chain('wiki')
    assert len(calls) == catene._DB_ATTEMPTS
    assert 'DB read failed' in caplog.text


def test_db_error_that_clears_is_retried(monkeypatch: Any) -> None:
    catene.save_chain('wiki', ['m9'])
    real, failures = db.connect, [1]

    def flaky(*a: Any, **k: Any) -> Any:
        if failures:
            failures.pop()
            raise sqlite3.OperationalError('database is locked')
        return real(*a, **k)

    monkeypatch.setattr(db, 'connect', flaky)
    assert catene.raw_chain('wiki') == ['m9']
