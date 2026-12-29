"""After an answer the endpoint sends the next turn's prefix with one output token, and never holds a user back.

Everything goes through the real endpoint, against a model server on a local port.
"""
from __future__ import annotations

import io
import json
import select
import threading
import time

import httpx
import pytest
from test_context_window_unit import CUT, MODEL, server  # noqa: F401

from kairos import config
from kairos.extensions.channels import openai_api, openai_bookmark


class Bookmarks:
    """What the model server sees of the one-token calls; `hold` keeps them open until the caller leaves."""

    def __init__(self, server) -> None:
        self.server, self.hold, self.fail, self.timings = server, False, False, False
        self.seen: list[list[dict]] = []
        self.turns: list[list[dict]] = []
        self.dropped = threading.Event()
        self.answering = threading.Event()
        self.answering.set()
        outer, base = self, server.http.RequestHandlerClass

        class Handler(base):
            def send(self, status, body):
                if outer.timings and "choices" in body:
                    body = {**body, "timings": {"cache_n": 4, "prompt_n": 6}}
                super().send(status, body)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                body = json.loads(raw)
                if body["max_tokens"] != 1:
                    outer.turns.append(body["messages"])
                    outer.answering.wait(60)
                else:
                    outer.seen.append(body["messages"])
                    if outer.hold:
                        # A closed connection becomes readable and empty.
                        if select.select([self.connection], [], [], 10)[0]:
                            outer.dropped.set()
                        self.close_connection = True
                        return
                    if outer.fail:
                        self.send(500, {"error": "no"})
                        return
                self.rfile = io.BytesIO(raw)
                super().do_POST()
                self.rfile = self.connection.makefile("rb")

        server.http.RequestHandlerClass = Handler

    def wait(self, number: int) -> None:
        deadline = time.monotonic() + 10
        while len(self.seen) < number:
            assert time.monotonic() < deadline, f"{len(self.seen)} calls after an answer, {number} expected"
            time.sleep(0.005)


@pytest.fixture
def marks(server, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "NEXT_TURN_BOOKMARK", "on")
    return Bookmarks(server)


def _chat(marks, turns: int, size: int = 1, system: str = "") -> None:
    messages = [{"role": "system", "content": system}] if system else []
    for turn in range(1, turns + 1):
        messages.append({"role": "user", "content": f"question {turn} " + "word " * size})
        answer = marks.server.ask(messages)["choices"][0]["message"]
        messages.append({"role": "assistant", "content": answer["content"]})
        marks.wait(turn)


def _is_next_prefix(marks) -> None:
    for call, following in zip(marks.seen, marks.turns[1:]):
        assert call[-1] == {"role": "user", "content": "."}
        prefix = call[:-1]
        assert following[:len(prefix)] == prefix
        # Nothing of the history is left out: right after the prefix comes the new request.
        assert "question" in following[len(prefix)]["content"] and "An answer." not in following[len(prefix)]["content"]


def test_the_call_is_the_next_turns_prefix(marks):
    _chat(marks, 4, system="Answer like a pirate.")
    assert [len(call) for call in marks.seen] == [3, 4, 5, 6]  # head, one shell per exchange, the dot
    _is_next_prefix(marks)
    assert "pirate" not in json.dumps(marks.seen)  # the client's instructions stay in the task, at the bottom


@pytest.mark.parametrize("size", [120, 140, 150, 170])  # one size alone can miss the turn where the cut falls
def test_a_cut_history_is_cut_the_same_way(marks, monkeypatch, size):
    monkeypatch.setattr(config, "CONTESTO_CONFIGURATO", 4000)
    _chat(marks, 14, size=size)
    assert any(CUT in json.dumps(call) for call in marks.seen)
    _is_next_prefix(marks)


def test_a_user_who_writes_first_does_not_wait(marks):
    marks.hold = True
    first = [{"role": "user", "content": "question 1"}]
    answer = marks.server.ask(first)["choices"][0]["message"]["content"]
    marks.wait(1)
    start = time.monotonic()
    marks.server.ask([*first, {"role": "assistant", "content": answer}, {"role": "user", "content": "question 2"}])
    assert time.monotonic() - start < 5  # the server would hold the call for 10 seconds
    assert marks.dropped.wait(2)


def test_a_call_cancelled_before_it_connects_is_never_sent(marks, monkeypatch):
    building, release, built = threading.Event(), threading.Event(), []
    body = openai_bookmark.NextTurnBookmark._body

    def slow(call):
        built.append(call)
        if len(built) == 1:  # the first call is still being written when the user writes again
            building.set()
            release.wait(10)
        return body(call)

    monkeypatch.setattr(openai_bookmark.NextTurnBookmark, "_body", slow)
    first = [{"role": "user", "content": "question 1"}]
    answer = marks.server.ask(first)["choices"][0]["message"]["content"]
    assert building.wait(10)
    marks.server.ask([*first, {"role": "assistant", "content": answer}, {"role": "user", "content": "question 2"}])
    marks.wait(1)  # the call after the second answer
    release.set()
    time.sleep(0.5)
    assert len(marks.seen) == 1 and "question 2" in json.dumps(marks.seen[0])


def test_no_call_while_another_turn_waits(marks, monkeypatch):
    arrived, validate = threading.Semaphore(0), openai_api._validate
    monkeypatch.setattr(openai_api, "_validate", lambda body: (arrived.release(), validate(body))[1])
    marks.answering.clear()
    replies = [threading.Thread(target=marks.server.ask, args=([{"role": "user", "content": f"question {n}"}],))
               for n in (1, 2)]
    for reply in replies:
        reply.start()
    assert arrived.acquire(timeout=30) and arrived.acquire(timeout=30)
    time.sleep(1)  # both requests are in: one turn goes to the model, the other waits in the queue
    assert len(marks.turns) <= 1
    marks.answering.set()
    for reply in replies:
        reply.join()
    marks.wait(1)
    time.sleep(0.2)
    assert len(marks.turns) == 2
    assert [json.dumps(call).count("An answer.") for call in marks.seen] == [1]
    last = next(name for name in ("question 1", "question 2") if name in json.dumps(marks.turns[1]))
    assert last in json.dumps(marks.seen[0])


def test_a_failed_call_changes_nothing(marks):
    marks.fail = True
    _chat(marks, 3)
    assert len(marks.turns) == 3


def test_auto_calls_only_a_server_with_llama_timings(marks, monkeypatch):
    monkeypatch.setattr(config, "NEXT_TURN_BOOKMARK", "auto")
    marks.server.ask([{"role": "user", "content": "question 1"}])
    time.sleep(0.3)
    assert marks.seen == []
    marks.timings = True
    marks.server.ask([{"role": "user", "content": "question 1"}])
    marks.wait(1)


def test_off_never_calls(marks, monkeypatch):
    monkeypatch.setattr(config, "NEXT_TURN_BOOKMARK", "off")
    marks.timings = True
    marks.server.ask([{"role": "user", "content": "question 1"}])
    time.sleep(0.3)
    assert marks.seen == []


def test_the_next_turn_lists_the_call_outside_its_totals(marks):
    first = [{"role": "user", "content": "question 1"}]
    answer = marks.server.ask(first)["choices"][0]["message"]["content"]
    marks.wait(1)
    time.sleep(0.3)
    following = [*first, {"role": "assistant", "content": answer}, {"role": "user", "content": "question 2"}]
    usage = marks.server.ask(following, usage={"calls": True})["usage"]
    assert [call["phase"] for call in usage["calls"]] == [openai_bookmark.PHASE, "D"]
    assert usage["prompt_tokens"] == 10  # the fake server counts 10 for every call
    marks.wait(2)
    time.sleep(0.3)
    changed = [{"role": "user", "content": "another question"}, *following[1:]]
    usage = marks.server.ask(changed, usage={"calls": True})["usage"]
    assert [call["phase"] for call in usage["calls"]] == ["D"]


def test_known_keys_leave_the_call_too(marks, monkeypatch):
    from kairos.extensions.daimones.core.cliduco import cliduco

    seen = []
    original = cliduco.gancio_httpx
    monkeypatch.setattr(cliduco, "gancio_httpx", lambda request: (seen.append(request), original(request))[1])
    marks.server.ask([{"role": "user", "content": "question 1"}])
    marks.wait(1)
    assert sum(b'"max_tokens":1,' in request.content or b'"max_tokens":1}' in request.content
               for request in seen if isinstance(request, httpx.Request)) == 1


def test_alternating_chats_each_list_their_own_call_once(marks):
    def ask(messages):
        number = len(marks.seen)
        reply = marks.server.ask(messages, usage={"calls": True})
        marks.wait(number + 1)
        time.sleep(0.3)
        messages.append({"role": "assistant", "content": reply["choices"][0]["message"]["content"]})
        return [call["phase"] for call in reply["usage"]["calls"]]

    one = [{"role": "user", "content": "question of the first chat"}]
    two = [{"role": "user", "content": "question of the second chat"}]
    assert ask(one) == ["D"]
    assert ask(two) == ["D"]
    one.append({"role": "user", "content": "more"})
    assert ask(one) == [openai_bookmark.PHASE, "D"]
    two.append({"role": "user", "content": "more"})
    regenerated = list(two)
    assert ask(two) == [openai_bookmark.PHASE, "D"]
    assert ask(regenerated) == ["D"]  # the same turn asked again: its call was already listed
