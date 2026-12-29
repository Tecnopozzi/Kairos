from __future__ import annotations

import logging
import sqlite3

from kairos import config
from kairos.core import daimon
from kairos.extensions.daimones.core.hodegos import hodegos


def test_missing_capability_table_means_untested_without_db_error(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "engine.sqlite")
    with caplog.at_level(logging.ERROR, logger="kairos.db"):
        assert daimon._tool_capable("localrouter:lmstudio:qwen3.6-35b-a3b")
        assert daimon._tool_capable("localrouter:unknown-model")
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


def _tested(path, model: str, capabilities: str) -> None:
    with sqlite3.connect(path) as database:
        database.execute("CREATE TABLE dmn_collaudo_models (model_id TEXT PRIMARY KEY, capabilities TEXT)")
        database.execute("INSERT INTO dmn_collaudo_models VALUES (?, ?)", (model, capabilities))


def test_a_recorded_test_wins_over_the_attempt(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "engine.sqlite")
    _tested(config.DB_PATH, "localrouter:qwen3.6-35b-a3b", "chat")
    assert not daimon._tool_capable("localrouter:qwen3.6-35b-a3b")
    assert daimon._tool_capable("localrouter:another")


def test_a_cloud_provider_is_tried_only_when_configured(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "engine.sqlite")
    monkeypatch.setattr(hodegos, "configurato", lambda model_id: model_id.startswith("openai:"))
    assert daimon._tool_capable("openai:any-model")
    for unconfigured in ("groq:any-model", "openrouter:any/model", "google:any-model"):
        assert not daimon._tool_capable(unconfigured)
