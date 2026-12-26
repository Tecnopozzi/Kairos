"""Atomic session rewrite retries while Windows keeps the target locked by a reader."""

from __future__ import annotations

from pathlib import Path

import pytest

from kairos.core import chat_session


def _flaky_replace(monkeypatch, failures: int) -> dict[str, int]:
    real = Path.replace
    calls = {"n": 0}

    def replace(self, target):
        calls["n"] += 1
        if calls["n"] <= failures:
            raise PermissionError(13, "[WinError 5] Access is denied")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr(chat_session.time, "sleep", lambda s: None)
    return calls


def test_replace_succeeds_after_transient_permission_errors(tmp_path, monkeypatch):
    tmp, path = tmp_path / "s.tmp", tmp_path / "s.jsonl"
    tmp.write_text("new", encoding="utf-8")
    path.write_text("old", encoding="utf-8")
    calls = _flaky_replace(monkeypatch, 3)
    chat_session._replace_with_retry(tmp, path)
    assert calls["n"] == 4
    assert path.read_text(encoding="utf-8") == "new"


def test_replace_raises_when_target_stays_locked(tmp_path, monkeypatch):
    tmp, path = tmp_path / "s.tmp", tmp_path / "s.jsonl"
    tmp.write_text("new", encoding="utf-8")
    path.write_text("old", encoding="utf-8")
    calls = _flaky_replace(monkeypatch, 10**6)
    with pytest.raises(PermissionError):
        chat_session._replace_with_retry(tmp, path)
    assert calls["n"] == 10
    assert path.read_text(encoding="utf-8") == "old"
