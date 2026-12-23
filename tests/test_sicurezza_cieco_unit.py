"""Blind tests for the engine security cures M1/M2.

Expected behaviour, independent of the current implementation:
- oversized HTTP bodies are refused with 413 before JSON parse;
- the conversation cache is bounded in bytes and evicts oldest first;
- the production log is on by default and off with KAIROS_REGISTRO=0 (decision 23/12);
- known secrets are not stored in clear in the SQLite log;
- a request that logged nothing leaves no empty SQLite file.
"""
from __future__ import annotations

import importlib
import json
import sqlite3
from collections import OrderedDict
from pathlib import Path
from typing import Any

import pytest

KEY = "unit-key"
MODEL = "localrouter:unit-model"
AUTH = {"Authorization": f"Bearer {KEY}"}
AWS_SECRET = "AKIA" + "A" * 16
ANT_SECRET = "sk-ant-" + "b" * 24
BODY_CAP = 1000
CACHE_CAP = 12_000
PAYLOAD = 4_000


def _reload_config() -> Any:
    import kairos.config as config

    return importlib.reload(config)


def _reload_openai() -> Any:
    from kairos.core import registries
    from kairos.extensions.channels import openai_api

    # Reload re-runs register_channel; drop the previous factory first.
    registries._CHANNELS.pop("openai_api", None)
    return importlib.reload(openai_api)


def _reload_registro() -> Any:
    from kairos.extensions.observability import registro

    registro.chiudi()
    return importlib.reload(registro)


def _client(monkeypatch: pytest.MonkeyPatch, **env: str) -> tuple[Any, Any]:
    """Build a TestClient with env applied before the engine modules re-read it."""
    from fastapi.testclient import TestClient
    from kairos.core import llm

    monkeypatch.setenv("KAIROS_USO", "modello")
    monkeypatch.setenv("KAIROS_OPENAI_API_KEY", KEY)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    config = _reload_config()
    openai_api = _reload_openai()
    monkeypatch.setattr(config, "OPENAI_API_KEY_INBOUND", KEY)
    monkeypatch.setattr(config, "USO", "modello")
    monkeypatch.setattr(openai_api, "served_models", lambda: [MODEL])
    monkeypatch.setattr(llm, "complete_one", lambda *a, **k: "ok")
    return TestClient(openai_api.create_app()), openai_api


def _post(client: Any, body: dict[str, Any] | bytes, conversation: str | None = None) -> Any:
    headers = {**AUTH, "Content-Type": "application/json"}
    if conversation is not None:
        headers["x-kairos-conversazione"] = conversation
    if isinstance(body, (bytes, bytearray)):
        return client.post("/v1/chat/completions", headers=headers, content=body)
    return client.post("/v1/chat/completions", headers=headers, json=body)


def _small_body(text: str = "Hi") -> dict[str, Any]:
    return {"model": MODEL, "messages": [{"role": "user", "content": text}]}


def _conversation_cache(app: Any) -> OrderedDict:
    for route in app.routes:
        endpoint = getattr(route, "endpoint", None)
        if endpoint is None or not endpoint.__closure__:
            continue
        for cell in endpoint.__closure__:
            try:
                value = cell.cell_contents
            except ValueError:
                continue
            if not isinstance(value, OrderedDict) or not value:
                continue
            sample = next(iter(value.values()))
            if type(sample).__name__ == "Conversation":
                return value
    raise AssertionError("conversation cache not found on the completions route")


def _stored_bytes(cache: OrderedDict) -> int:
    total = 0
    for conversation in cache.values():
        total += len(json.dumps(conversation.messages, ensure_ascii=False).encode("utf-8"))
        total += len(conversation.history.encode("utf-8"))
    return total


def _conversation_ids(cache: OrderedDict) -> list[str]:
    ids: list[str] = []
    for key in cache:
        ids.append(key[1] if isinstance(key, tuple) and len(key) == 2 else str(key))
    return ids


def _sqlite_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix in {".sqlite", ".db"})


def _disk_bytes(root: Path) -> bytes:
    chunks: list[bytes] = []
    if not root.exists():
        return b""
    for path in root.rglob("*"):
        if path.is_file():
            chunks.append(path.read_bytes())
    return b"".join(chunks)


def _registro_rows(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "registro" not in names:
            return 0
        return int(conn.execute("SELECT count(*) FROM registro").fetchone()[0])
    finally:
        conn.close()


def _prepare_registro(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str | None) -> Any:
    monkeypatch.setenv("KAIROS_REGISTRO_ROOT", str(tmp_path))
    if flag is None:
        monkeypatch.delenv("KAIROS_REGISTRO", raising=False)
    else:
        monkeypatch.setenv("KAIROS_REGISTRO", flag)
    config = _reload_config()
    monkeypatch.setattr(config, "REGISTRO_ROOT", tmp_path)
    return _reload_registro()


def _log_turn(registro: Any, prompt: str, scope: str = "cieco-scope") -> None:
    from kairos.extensions.observability import traccia_gusci

    traccia_gusci.inizia_turno(scope, 1)
    try:
        registro.registra({
            "tipo": "modello",
            "richiesta": {"messages": [{"role": "user", "content": prompt}]},
        })
        registro.svuota()
    finally:
        traccia_gusci.fine_turno()


@pytest.fixture(autouse=True)
def _chiudi_registro() -> Any:
    yield
    try:
        from kairos.extensions.observability import registro
        registro.svuota()
        registro.chiudi()
    except Exception:
        pass


def test_oversized_body_is_413_before_parse(monkeypatch: pytest.MonkeyPatch) -> None:
    """A body larger than KAIROS_OPENAI_MAX_BODY_BYTES is refused with 413 before JSON parse."""
    from starlette.requests import Request

    parsed = {"n": 0}
    original = Request.json

    async def spy(self: Request) -> Any:
        parsed["n"] += 1
        return await original(self)

    monkeypatch.setattr(Request, "json", spy)
    client, _ = _client(monkeypatch, KAIROS_OPENAI_MAX_BODY_BYTES=str(BODY_CAP))
    raw = b"not-json-" + b"x" * 5000
    assert len(raw) >= 5000
    response = _post(client, raw)
    assert response.status_code == 413
    assert parsed["n"] == 0


def test_oversized_valid_json_is_413(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 5000-byte JSON body with a valid key is refused when the cap is 1000."""
    client, _ = _client(monkeypatch, KAIROS_OPENAI_MAX_BODY_BYTES=str(BODY_CAP))
    raw = json.dumps(_small_body("x" * 5000)).encode("utf-8")
    assert len(raw) >= 5000
    response = _post(client, raw)
    assert response.status_code == 413


def test_small_request_still_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    """A request under the byte cap still completes as today."""
    client, _ = _client(monkeypatch, KAIROS_OPENAI_MAX_BODY_BYTES=str(BODY_CAP))
    raw = json.dumps(_small_body()).encode("utf-8")
    assert len(raw) < BODY_CAP
    response = _post(client, raw)
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "ok"


def test_conversation_cache_stays_under_byte_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    """Many large conversations keep total stored bytes under KAIROS_OPENAI_CACHE_MAX_BYTES."""
    client, _ = _client(
        monkeypatch,
        KAIROS_OPENAI_CACHE_MAX_BYTES=str(CACHE_CAP),
        KAIROS_OPENAI_CONVERSATION_CACHE_SIZE="256",
    )
    for i in range(10):
        response = _post(client, _small_body(("Z" * PAYLOAD) + str(i)), conversation=f"c{i:02d}")
        assert response.status_code == 200
    cache = _conversation_cache(client.app)
    assert _stored_bytes(cache) <= CACHE_CAP


def test_conversation_cache_evicts_oldest_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """When the byte cap is exceeded, the oldest stored conversation is dropped first."""
    client, _ = _client(
        monkeypatch,
        KAIROS_OPENAI_CACHE_MAX_BYTES=str(CACHE_CAP),
        KAIROS_OPENAI_CONVERSATION_CACHE_SIZE="256",
    )
    for i in range(10):
        response = _post(client, _small_body(("Z" * PAYLOAD) + str(i)), conversation=f"c{i:02d}")
        assert response.status_code == 200
    ids = _conversation_ids(_conversation_cache(client.app))
    assert "c00" not in ids
    assert "c09" in ids


def test_registro_off_writes_no_sqlite(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """With KAIROS_REGISTRO=0, a turn writes no SQLite file."""
    registro = _prepare_registro(monkeypatch, tmp_path, "0")
    registro.avvia()
    _log_turn(registro, "hello without the production log")
    assert _sqlite_files(tmp_path) == []


@pytest.mark.parametrize("flag", [None, "1"])
def test_registro_on_writes_sqlite(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str | None,
) -> None:
    """With KAIROS_REGISTRO unset (the default) or =1 a turn writes the production SQLite log."""
    registro = _prepare_registro(monkeypatch, tmp_path, flag)
    registro.avvia()
    _log_turn(registro, "hello with the production log")
    files = _sqlite_files(tmp_path)
    assert files
    assert any(_registro_rows(path) > 0 for path in files)


def test_registro_does_not_store_aws_key_in_clear(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """An AWS-shaped key in the prompt is not stored in clear in the SQLite file."""
    registro = _prepare_registro(monkeypatch, tmp_path, "1")
    registro.avvia()
    _log_turn(registro, f"use this key {AWS_SECRET} please")
    files = _sqlite_files(tmp_path)
    assert files
    blob = _disk_bytes(tmp_path)
    assert AWS_SECRET.encode("utf-8") not in blob
    assert AWS_SECRET.encode("utf-16le") not in blob


def test_registro_does_not_store_anthropic_key_in_clear(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """An sk-ant- secret in the prompt is not stored in clear in the SQLite file."""
    registro = _prepare_registro(monkeypatch, tmp_path, "1")
    registro.avvia()
    _log_turn(registro, f"token {ANT_SECRET} in the prompt")
    files = _sqlite_files(tmp_path)
    assert files
    blob = _disk_bytes(tmp_path)
    assert ANT_SECRET.encode("utf-8") not in blob
    assert ANT_SECRET.encode("utf-16le") not in blob


def test_no_empty_sqlite_when_nothing_logged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """A request that logged nothing leaves no empty SQLite file behind."""
    registro = _prepare_registro(monkeypatch, tmp_path, "1")
    registro.avvia()
    registro.registra({"tipo": "modello", "richiesta": "no turn identity"})
    registro.svuota()
    registro.pulisci()
    client, _ = _client(monkeypatch, KAIROS_REGISTRO="1", KAIROS_REGISTRO_ROOT=str(tmp_path))
    response = client.get("/v1/models", headers=AUTH)
    assert response.status_code == 200
    for path in _sqlite_files(tmp_path):
        assert path.stat().st_size > 0
        assert _registro_rows(path) > 0
