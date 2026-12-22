from __future__ import annotations

import logging

from kairos import config
from kairos.core import daimon


def test_missing_capability_table_falls_back_without_db_error(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "engine.sqlite")
    with caplog.at_level(logging.ERROR, logger="kairos.db"):
        assert daimon._tool_capable("localrouter:lmstudio:qwen3.6-35b-a3b")
        assert not daimon._tool_capable("localrouter:unknown-model")
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
