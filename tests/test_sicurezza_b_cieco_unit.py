"""Blind tests for the engine security cures B1, B2, B3, B8.

Written from the case description only:
- B1: provider-side failures reach the client as a fixed "Upstream model error";
  engine-written failures still reach it verbatim; the story keeps only tipo/fase/finish_reason.
- B2: deeply nested JSON is a 400, never a 500.
- B3: client regexes in tool schemas are accepted and never executed by the engine;
  the other schema constraints are still enforced.
- B8: the project .env decides the data folders; an exported variable still wins.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import httpx
import pytest

from test_sicurezza_cieco_unit import AUTH, MODEL, _client, _post, _small_body

MOTORE = Path(__file__).resolve().parents[1]
PUBLIC_UPSTREAM = "Upstream model error"
SECRET_HOST = "10.77.0.9:8088"
SECRET_PATH = "/srv/users/operator/secret-backend/config.yaml"
SECRET_KEY = "sk-" + "Z" * 32
SECRET_MODEL = "secret-backend-model-q4"
SECRET_EVENT = "router.secret_internal_event"
SECRETS = (SECRET_HOST, SECRET_PATH, SECRET_KEY, SECRET_MODEL, SECRET_EVENT, "raw-provider-error")
STORY_KEYS = {"tipo", "fase", "finish_reason"}


# --- helpers -----------------------------------------------------------------------------------

def _provider_error_class() -> type[Exception]:
    from kairos.core import llm

    return getattr(llm, "ProviderError", None) or getattr(
        sys.modules.get("kairos.llm"), "ProviderError", RuntimeError)


def _secret_text() -> str:
    return f"backend {SECRET_HOST} refused key {SECRET_KEY} reading {SECRET_PATH}"


def _leave_story() -> None:
    """Record, inside the current request, a provider exchange and an internal engine event."""
    from kairos.extensions.observability import traccia_gusci

    traccia_gusci.registra_richiesta(
        {"model": SECRET_MODEL, "messages": []},
        {"error": {"message": "raw-provider-error " + _secret_text()}},
        url=f"http://{SECRET_HOST}/v1/chat/completions", ms=1.0)
    traccia_gusci.registra_guardia(SECRET_EVENT, _secret_text())


def _provider_failures() -> list[tuple[str, Any]]:
    import openai

    request = httpx.Request("POST", f"http://{SECRET_HOST}/v1/chat/completions")
    response = httpx.Response(401, request=request)
    return [
        ("provider_error", lambda: _provider_error_class()(_secret_text())),
        ("httpx_connect", lambda: httpx.ConnectError(_secret_text(), request=request)),
        ("sdk_status", lambda: openai.AuthenticationError(_secret_text(), response=response, body=None)),
    ]


def _raising(make: Any):
    def complete_one(*_a: Any, **_k: Any) -> str:
        _leave_story()
        raise make()
    return complete_one


def _stream_error(client: Any, body: dict[str, Any]) -> tuple[dict[str, Any], str]:
    headers = {**AUTH, "Content-Type": "application/json"}
    with client.stream("POST", "/v1/chat/completions", headers=headers, json={**body, "stream": True}) as reply:
        text = "".join(reply.iter_text())
    for line in text.splitlines():
        if line.startswith("data: ") and line != "data: [DONE]":
            event = json.loads(line[len("data: "):])
            if "error" in event:
                return event, text
    raise AssertionError("no error event in the stream: " + text[:500])


def _assert_story_clean(payload: dict[str, Any]) -> None:
    story = payload.get("kairos", {}).get("story")
    assert story is not None, "kairos.story must stay in the error"
    for entry in story:
        assert set(entry) <= STORY_KEYS, entry


# --- B1: provider errors are not forwarded ------------------------------------------------------

@pytest.mark.parametrize("label,make", _provider_failures(), ids=[n for n, _ in _provider_failures()])
def test_b1_provider_failure_is_generic_without_stream(monkeypatch, caplog, label, make):
    from kairos.core import llm

    client, _ = _client(monkeypatch)
    monkeypatch.setattr(llm, "complete_one", _raising(make))
    with caplog.at_level(logging.DEBUG):
        reply = _post(client, _small_body())
    assert reply.status_code == 500
    payload = reply.json()
    assert payload["error"]["code"] == "engine_failure"
    assert payload["error"]["message"] == PUBLIC_UPSTREAM
    for secret in SECRETS:
        assert secret not in reply.text, secret
    _assert_story_clean(payload)
    assert SECRET_PATH in caplog.text, "the full backend detail must reach the server log"


@pytest.mark.parametrize("label,make", _provider_failures(), ids=[n for n, _ in _provider_failures()])
def test_b1_provider_failure_is_generic_in_stream(monkeypatch, label, make):
    from kairos.core import llm

    client, _ = _client(monkeypatch)
    monkeypatch.setattr(llm, "complete_one", _raising(make))
    event, text = _stream_error(client, _small_body())
    assert event["error"]["code"] == "engine_failure"
    assert event["error"]["message"] == PUBLIC_UPSTREAM
    for secret in SECRETS:
        assert secret not in text, secret
    _assert_story_clean(event)


def test_b1_engine_written_error_still_reaches_client_verbatim(monkeypatch):
    """The engine refuses an empty model answer itself: its own words are not upstream detail."""
    from kairos.core import llm

    client, _ = _client(monkeypatch)
    monkeypatch.setattr(llm, "complete_one", lambda *a, **k: "   ")
    reply = _post(client, _small_body())
    assert reply.status_code == 500
    payload = reply.json()
    assert payload["error"]["code"] == "engine_failure"
    assert payload["error"]["message"] == "Engine returned an empty answer"
    _assert_story_clean(payload)
    event, _ = _stream_error(client, _small_body())
    assert event["error"]["message"] == "Engine returned an empty answer"


def test_b1_engine_written_error_story_keeps_only_three_keys(monkeypatch):
    from kairos.core import llm

    client, _ = _client(monkeypatch)

    def empty(*_a: Any, **_k: Any) -> str:
        _leave_story()
        return ""

    monkeypatch.setattr(llm, "complete_one", empty)
    reply = _post(client, _small_body())
    assert reply.status_code == 500
    for secret in (SECRET_MODEL, SECRET_EVENT, SECRET_HOST, SECRET_KEY, "raw-provider-error"):
        assert secret not in reply.text, secret
    _assert_story_clean(reply.json())


# --- B2: deeply nested JSON ---------------------------------------------------------------------

def test_b2_hundred_thousand_brackets_is_400(monkeypatch):
    client, _ = _client(monkeypatch)
    reply = _post(client, b"[" * 100_000)
    assert reply.status_code == 400
    assert "error" in reply.json()


def _deep_tool_body(levels: int) -> bytes:
    schema = '{"type": "string"}'
    for _ in range(levels):
        schema = '{"type": "object", "properties": {"a": ' + schema + '}}'
    tool = ('{"type": "function", "function": {"name": "deep", "parameters": ' + schema + '}}')
    body = ('{"model": ' + json.dumps(MODEL) + ', "messages": [{"role": "user", "content": "Hi"}], '
            '"tools": [' + tool + ']}')
    json.loads(body)  # valid JSON by construction
    return body.encode()


@pytest.mark.parametrize("levels", [300, 450])
def test_b2_deeply_nested_tool_schema_is_400(monkeypatch, levels):
    client, _ = _client(monkeypatch)
    reply = _post(client, _deep_tool_body(levels))
    assert reply.status_code == 400
    assert reply.json()["error"]["message"] == "Request nested too deeply"


def test_b2_ordinary_nesting_is_still_served(monkeypatch):
    client, _ = _client(monkeypatch)
    reply = _post(client, _deep_tool_body(5).replace(b'"tools"', b'"tool_choice": "none", "tools"'))
    assert reply.status_code == 200, reply.text


# --- B3: client regexes ---------------------------------------------------------------------------

CATASTROPHIC = "^(a+)+$"
EVIL = "a" * 40 + "!"


def _pattern_tool() -> dict[str, Any]:
    return {"type": "function", "function": {"name": "lookup", "description": "Look a word up.", "parameters": {
        "type": "object",
        "properties": {"q": {"type": "string", "pattern": CATASTROPHIC, "maxLength": 60},
                       "n": {"type": "integer"}},
        "required": ["q"]}}}


def _pattern_properties_tool() -> dict[str, Any]:
    return {"type": "function", "function": {"name": "tags", "parameters": {
        "type": "object",
        "properties": {"q": {"type": "string"}},
        "patternProperties": {"^x_(a+)+$": {"type": "string"}},
        "additionalProperties": False}}}


def test_b3_validate_tools_accepts_pattern_and_pattern_properties():
    from kairos.extensions.channels.openai_tools import validate_tools

    assert validate_tools([_pattern_tool()]) is None
    assert validate_tools([_pattern_properties_tool()]) is None


def test_b3_endpoint_accepts_pattern_tools_and_keeps_schema_intact(monkeypatch):
    client, api = _client(monkeypatch)
    tools = [_pattern_tool(), _pattern_properties_tool()]
    sent = copy.deepcopy(tools)
    seen: list[Any] = []

    def run_turn(turn: Any, conversation: Any) -> tuple[str, dict]:
        seen.append(copy.deepcopy(turn.body.get("tools")))
        return "ok", {}

    monkeypatch.setattr(api, "_run_turn", run_turn)
    reply = _post(client, {**_small_body(), "tools": tools})
    assert reply.status_code == 200, reply.text
    assert seen == [sent]


_BRIDGE_SCRIPT = textwrap.dedent("""
    import json, sys
    from kairos.core.client_tools import ClientBridge
    tools = json.loads(sys.argv[1]); name = sys.argv[2]; arguments = json.loads(sys.argv[3]); path = sys.argv[4]
    bridge = ClientBridge(tools=tools)
    bridge.inbox.put("CLIENT-RAN")
    if path == "call":
        result = bridge.call(name, arguments)
    else:
        from kairos.core.client_tools import _function
        definition = next(t["function"] for t in tools if t["function"]["name"] == name)
        result = _function(bridge, definition, executable=False)(**arguments)
    sent = []
    while not bridge.outbox.empty():
        sent.append(bridge.outbox.get())
    print(json.dumps({"result": result, "sent": [list(e) for e in sent]}))
""")


def _bridge(tools: list[dict], name: str, arguments: dict, path: str = "call", timeout: float = 30) -> dict:
    env = {**os.environ, "KAIROS_CLIENT_RED_CHECK_FIRST": "0"}
    try:
        done = subprocess.run(
            [sys.executable, "-c", _BRIDGE_SCRIPT, json.dumps(tools), name, json.dumps(arguments), path],
            cwd=MOTORE, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        pytest.fail(f"argument check of {name} did not finish within {timeout} s (client regex executed)")
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_b3_catastrophic_pattern_is_not_run_and_argument_reaches_client():
    out = _bridge([_pattern_tool()], "lookup", {"q": EVIL})
    assert out["result"] == "CLIENT-RAN"
    assert [e[:2] for e in out["sent"]] == [["call", "lookup"]]
    assert json.loads(out["sent"][0][2]) == {"q": EVIL}


def test_b3_catastrophic_pattern_is_not_run_on_the_agno_tool_path():
    out = _bridge([_pattern_tool()], "lookup", {"q": EVIL}, path="function")
    assert not out["result"].startswith("ERROR"), out


def test_b3_max_length_still_enforced_with_pattern_present():
    out = _bridge([_pattern_tool()], "lookup", {"q": "a" * 61})
    assert out["result"].startswith("ERROR: invalid arguments for lookup: "), out
    assert out["sent"] == []


def test_b3_wrong_type_still_enforced_with_pattern_present():
    out = _bridge([_pattern_tool()], "lookup", {"q": "word", "n": "three"})
    assert out["result"].startswith("ERROR: invalid arguments for lookup: "), out
    assert out["sent"] == []


def test_b3_wrong_type_still_enforced_on_the_agno_tool_path():
    out = _bridge([_pattern_tool()], "lookup", {"q": "a" * 61}, path="function")
    assert out["result"].startswith("ERROR: invalid arguments for lookup: "), out


def test_b3_pattern_properties_level_accepts_extra_properties():
    out = _bridge([_pattern_properties_tool()], "tags", {"q": "x", "other_name": "v", "x_" + "a" * 40 + "!": "v"})
    assert out["result"] == "CLIENT-RAN", out


def test_b3_pattern_properties_level_does_not_judge_names_even_with_safe_regex():
    tool = _pattern_properties_tool()
    tool["function"]["parameters"]["patternProperties"] = {"^x_": {"type": "string"}}
    out = _bridge([tool], "tags", {"q": "x", "other_name": "v"})
    assert out["result"] == "CLIENT-RAN", out


def test_b3_pattern_properties_tool_still_checks_declared_properties():
    out = _bridge([_pattern_properties_tool()], "tags", {"q": 5})
    assert out["result"].startswith("ERROR: invalid arguments for tags: "), out


# --- B8: project .env decides the data folders --------------------------------------------------

_CONFIG_SCRIPT = "from kairos import config; print(config.DATA_DIR); print(config.DB_PATH)"


def _config_paths(project: Path, **exported: str) -> tuple[Path, Path]:
    env = {k: v for k, v in os.environ.items() if k not in {"KAIROS_DATA_DIR", "KAIROS_DB_PATH"}}
    env.update({"KAIROS_PROJECT_DIR": str(project), **exported})
    done = subprocess.run([sys.executable, "-c", _CONFIG_SCRIPT], cwd=MOTORE, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    data, db = done.stdout.strip().splitlines()[-2:]
    return Path(data), Path(db)


def test_b8_project_env_sets_data_dir_and_db_path(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    data = tmp_path / "elsewhere" / "data"
    db = tmp_path / "elsewhere" / "db" / "engine.db"
    (project / ".env").write_text(f"KAIROS_DATA_DIR={data}\nKAIROS_DB_PATH={db}\n", encoding="utf-8")
    got_data, got_db = _config_paths(project)
    assert got_data == data
    assert got_db == db


def test_b8_exported_variable_still_wins_over_project_env(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    exported_data = tmp_path / "exported" / "data"
    exported_db = tmp_path / "exported" / "x.db"
    (project / ".env").write_text(
        f"KAIROS_DATA_DIR={tmp_path / 'fromenv' / 'data'}\nKAIROS_DB_PATH={tmp_path / 'fromenv' / 'y.db'}\n",
        encoding="utf-8")
    got_data, got_db = _config_paths(project, KAIROS_DATA_DIR=str(exported_data), KAIROS_DB_PATH=str(exported_db))
    assert got_data == exported_data
    assert got_db == exported_db
