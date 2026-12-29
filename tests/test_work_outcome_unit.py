"""What the client is told: read-only work can finish, work that never happened is never «done».

The turns run on the installed engine in its own process, against a scripted model server.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from example_modules import load
from kairos import config
from kairos.core import guardia_uscita, router_turno, verifica_completamento as vc
from kairos.core.schemas import Task, UserContext
from kairos.extensions.daimones.core.dedalo import dedalo
from kairos.extensions.daimones.core.demiurgo import demiurgo, demiurgo_giudice as judge

proof = load("turn_replay/run.py")
client_turn = proof.client_turn
_CLEAN = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
CHANGE = "Rename the product bolts to screws-m4 in north.csv."


def _server(script, *, refuses_tools=False):
    def reply(request):
        if request.method == "GET":
            return httpx.Response(404)
        body = json.loads(request.content)
        if refuses_tools and body.get("tools") and body.get("tool_choice") != "none":
            return httpx.Response(400, json={"error": {"message": "this model does not support tools"}})
        answer = script(body)
        if isinstance(answer, httpx.Response):
            return answer
        message = answer if isinstance(answer, dict) else {"content": answer}
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", **message}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
    return httpx.MockTransport(reply)


def _play(script=client_turn.scripted_model, *, request=client_turn.REQUEST, tested=None, refuses_tools=False, **env):
    with proof.Recorder("http://model.test/v1", "vendor-model", transport=_server(
            script, refuses_tools=refuses_tools)) as recorder:
        engine = proof.Engine(recorder.url, "vendor-model", **env)
        if tested is not None:
            with sqlite3.connect(Path(engine.folder.name) / "data" / "engine.db") as database:
                database.execute("CREATE TABLE dmn_collaudo_models (model_id TEXT PRIMARY KEY, capabilities TEXT)")
                database.execute("INSERT INTO dmn_collaudo_models VALUES (?, ?)", (engine.model, tested))
        with engine:
            return client_turn.play(engine.url, engine.key, engine.model, request)


def _files_read(turn):
    return sum(call["name"] == "read_file" for step in turn["rounds"] for call in step["tool_calls"])


def test_any_model_name_and_no_server_key_do_the_reading_and_finish():
    turn = _play(LOCALROUTER_API_KEY="")
    assert _files_read(turn) == 3
    assert client_turn.totals_reported(turn["answer"]) and "NOT DONE" not in turn["answer"]


def test_a_worker_that_cannot_start_is_reported():
    turn = _play(tested="chat")
    assert _files_read(turn) == 0
    assert turn["answer"].startswith("OUTCOME: NOT DONE") and "did not start" in turn["answer"]


def test_a_server_that_refuses_tools_is_an_error_and_never_an_answer():
    # The server's own text stays in the engine log: it can carry hosts and keys.
    with pytest.raises(RuntimeError, match="HTTP 500.*Upstream model error"):
        _play(refuses_tools=True)


def test_a_worker_that_only_talks_is_not_done():
    def talker(body):
        answer = client_turn.scripted_model(body)
        return "I read the files.\nSUMMARY: all read" if isinstance(answer, dict) else answer

    turn = _play(talker)
    assert _files_read(turn) == 0 and turn["answer"].startswith("OUTCOME: NOT DONE")


def test_a_failed_worker_is_not_said_to_have_never_started_when_it_broke_midway(monkeypatch):
    ctx = UserContext(user_id="u", channel="test", access="admin")
    task = Task(id="t", scope="u", persona="", intent="", text="change the file", attachments=[], meta={}, created_at="")

    def recorded(handler):
        guardia_uscita.inizia(task.text)
        router_turno._ricorda_daimon_fallito("worker", handler(task, ctx))
        return guardia_uscita.stato_estensioni()["verdetto_lavoro"]

    def broken(*_args, **_kwargs):
        raise ValueError("broke after two tool steps")

    for module in (dedalo, demiurgo):
        monkeypatch.setattr(module, "build_daimon_agent", lambda **_kwargs: None)
        outcome, reason = recorded(module.handle)
        assert outcome == "NON FATTO" and reason.startswith("The work did not start")
    monkeypatch.setattr(dedalo, "build_daimon_agent", lambda **_kwargs: object())
    monkeypatch.setattr(dedalo, "_tools", lambda *_args: [])
    monkeypatch.setattr(dedalo, "run_daimon_agent", broken)
    outcome, reason = recorded(dedalo.handle)
    assert outcome == "NON FATTO" and reason.startswith("The work stopped before finishing")


@pytest.mark.parametrize("command", [
    "Set-Content -Path a.txt -Value 'x'", "add-content a.txt x", "Get-Content a | Out-File b",
    "(Get-Content a) -replace 'x','y' | Set-Content a", "[IO.File]::WriteAllText('a', $t)",
    "[System.IO.File]::AppendAllText(\"a\", $t)", "copy a b", 'powershell -NoProfile -Command "Set-Content a x"',
    "pwsh -c 'Set-Content a x'", 'cmd /c "echo x > a"'])
def test_windows_writes_are_writes(command):
    assert not judge.nothing_written([_step("bash", command=command)], "")


@pytest.mark.parametrize("command", [
    "Get-Content a.txt", "Select-String 'Set-Content' a.ps1", "grep '[IO.File]::WriteAllText(' a.ps1",
    'powershell -Command "Get-ChildItem"', "[IO.File]::ReadAllText('a')"])
def test_windows_reads_are_not_writes(command):
    assert judge.nothing_written([_step("bash", command=command)], "")


@pytest.mark.parametrize("field", ["\nDELIVERY: CHANGE", ""])
def test_a_requested_change_that_nobody_wrote_is_not_done(field):
    def lazy(body):
        answer = client_turn.scripted_model(body)
        return answer.replace("\nDELIVERY: ANSWER", field) if isinstance(answer, str) else answer

    assert _play(lazy, request=CHANGE)["answer"].startswith("OUTCOME: NOT DONE")


@pytest.mark.skipif(not (shutil.which("git") and shutil.which("sh")), reason="the client runs POSIX sh and git")
@pytest.mark.parametrize("delivery, finished, closing", [
    ("ANSWER", True, ""), ("CHANGE", False, ""), ("ANSWER", True, "finish-session")])
def test_a_red_run_is_the_answer_only_when_the_request_is_to_report_it(
        tmp_path, monkeypatch, delivery, finished, closing):
    """A real shell client in a clean git repository: the check is red and nothing is changed."""
    (tmp_path / "test_sum.py").write_text("def test_sum():\n    assert 1 + 1 == 3\n", encoding="utf-8")
    for command in (["init", "-q"], ["add", "-A"], ["-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "x"]):
        subprocess.run(["git", *command], cwd=tmp_path, check=True, env=_CLEAN)
    monkeypatch.setattr(client_turn, "TOOLS", [{"type": "function", "function": {
        "name": "bash", "description": "Run a shell command.", "parameters": {
            "type": "object", "required": ["command"],
            "properties": {"command": {"type": "string", "description": "The shell command"}}}}}])

    def run_tool(name, arguments):
        command = json.loads(arguments)["command"]
        if closing and command == closing:
            # The client accepts its declared session-ending command itself.
            return "Session finished.\n[exit code: 0]"
        done = subprocess.run(["sh", "-c", command], cwd=tmp_path, env=_CLEAN,
                              capture_output=True, text=True, timeout=60)
        return f"{done.stdout}{done.stderr}\n[exit code: {done.returncode}]"

    monkeypatch.setattr(client_turn, "run_tool", run_tool)
    check = f"{shlex.quote(sys.executable)} -m pytest -q -p no:cacheprovider test_sum.py"

    judged, ran = [], []
    run = client_turn.run_tool
    monkeypatch.setattr(client_turn, "run_tool",
                        lambda name, arguments: ran.append(json.loads(arguments)["command"]) or run(name, arguments))

    def model(body):
        task = str(body["messages"][-1].get("content") or "")
        if any("submits completed work" in str(m.get("content")) for m in body["messages"][-2:]):
            return json.dumps({"command": closing} if closing else {"none": True})
        if "You are a code completion judge" in task:
            judged.append(task)
            return f"OUTCOME: DONE\nSIGNAL: the check ran\nHYPOTHESIS: none\nDEDALO_TASK: none\nDELIVERY: {delivery}"
        if task.startswith(("NOW decide", "NOW you are «demiurgo»")):
            return "HANDOFF dedalo: run the check"
        if "«dedalo»" in task and body.get("tool_choice") != "none":
            return {"content": "", "tool_calls": [{"id": "call_1", "type": "function", "function": {
                "name": "bash", "arguments": json.dumps({"command": check})}}]}
        return "test_sum fails: 1 + 1 is not 3.\nSUMMARY: ran the check, test_sum fails"

    request = "Run the tests and tell me which ones fail."
    if closing:
        request += f" When you are finished run the command `{closing}`."
    answer = _play(model, request=request)["answer"]
    assert answer.startswith("OUTCOME: NOT DONE") is not finished
    assert finished is ("test_sum fails" in answer)
    # What reaches the judge: the question, the results it must compare and whom the gap concerns.
    for shown in (judge._READING_TASK, judge._READING_FIELD, "Results recorded with no recognised file write",
                  "Reproduction evidence gap (applies when a change is requested)"):
        assert shown in judged[0]
    # An accepted answer is not held back afterwards to repair the run it reports: no work is redone.
    if delivery == "ANSWER":
        assert sum(check in command for command in ran) == 1
    if closing:
        assert ran.count(closing) == 1


def _step(tool, **arguments):
    return vc.execution_record(tool, arguments, "content")


def test_nothing_written_needs_recorded_steps_no_write_and_no_diff():
    read = [_step("read_file", path="a.csv"), _step("bash", command="grep -c x a.csv")]
    assert judge.nothing_written(read, "")
    assert not judge.nothing_written([], "")
    assert judge.nothing_written(read, "diff --git a/x.pyc b/x.pyc\nnew file mode 100644\nBinary files differ\n")
    assert not judge.nothing_written(read, "diff --git a/a b/a\n--- a/a\n+++ b/a\n@@ -1 +1 @@\n-x\n+y\n")
    assert not judge.nothing_written([*read, _step("write_file", path="a.csv")], "")
    assert not judge.nothing_written([*read, _step("bash", command="echo x > a.csv")], "")


def test_the_delivery_question_is_asked_only_when_nothing_was_written():
    shells = judge.request_shells("Read it.", "", "facts", "claims")
    ordinary, reading = judge.request_call(shells)[1], judge.request_call(shells, reading=True)[1]
    assert "DELIVERY" not in ordinary and "exactly four fields" in ordinary
    assert "DELIVERY: ANSWER" in reading and "exactly five fields" in reading and "four fields" not in reading
    # R6: evidence first and identical, the task last.
    evidence = ordinary[:ordinary.index("\n\nTASK:")]
    assert reading.startswith(evidence + "\n\nTASK:")


@pytest.mark.parametrize("text, expected", [
    ("OUTCOME: DONE\nDEDALO_TASK: none\nDELIVERY: ANSWER", True), ("OUTCOME: DONE\n**DELIVERY:** ANSWER", True),
    ("OUTCOME: DONE\nDELIVERY: CHANGE", False), ("DELIVERY: ANSWER\nDELIVERY: CHANGE", False),
    ("DELIVERY: CHANGE\nDELIVERY: ANSWER", True), ("DELIVERY: ANSWER if it asks only for information", False), ("OUTCOME: DONE", False)])
def test_only_an_explicit_field_declares_an_answer(text, expected):
    assert judge.answers_request(text) is expected


def test_an_accepted_answer_expires_at_the_next_client_step():
    state = {"completion_history": [_step("read_file", path="a.csv")], "answer_delivery": 1}
    assert vc.richiamo_riproduzione(state) == ""
    state["completion_history"].append(_step("bash", command="echo x > a.csv"))
    assert vc.richiamo_riproduzione(state)


@pytest.mark.parametrize("pool", [None, "home:\n  base: http://gpu.test\n", "home:\n  base: http://gpu.test\n  key:\n"])
def test_a_server_without_a_key_gets_a_legal_header(pool, tmp_path, monkeypatch):
    path = tmp_path / "localrouters.yaml"
    if pool:
        path.write_text(pool, encoding="utf-8")
    monkeypatch.setattr(config, "LOCALROUTERS_YAML", path)
    monkeypatch.setattr(config, "LOCALROUTER_API_BASE", "http://gpu.test")
    monkeypatch.setattr(config, "LOCALROUTER_API_KEY", "")
    (server,) = config.localrouter_servers().values()
    assert server["key"] not in ("", "None")
    header = f"Bearer {server['key']}"
    assert header == header.strip()
