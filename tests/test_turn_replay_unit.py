"""examples/turn_replay: a real turn of the installed engine against a scripted model with known counters."""
import json

import httpx
import pytest

from example_modules import load

proof = load("turn_replay/run.py")


def _message(content):
    return {"role": "user", "content": content}


def _call(tools, *contents):
    return {"status": 200, "tools": tools, "messages": [_message(content) for content in contents], "answer": None}


def test_new_messages_are_those_no_earlier_call_had_sent_as_a_prefix():
    calls = [_call(["t"], "head", "task 1"), _call(["t"], "head", "result", "task 2"), _call([], "judge"),
             _call(["t"], "head", "result", "more", "task 3"), _call(["other"], "head", "result"),
             _call(["t"], "another head"), _call(["t"], "head", "result", "late")]
    records = proof.describe(calls)
    assert [(record["messages"], record["messages_already_sent"]) for record in records] == [
        (2, 0), (3, 1), (1, 0), (4, 2), (2, 0), (1, 0), (3, 2)]
    assert [message["starts_with"] for message in records[3]["new_messages"]] == ["more", "task 3"]


@pytest.mark.parametrize("answer, right", [
    ("bolts: 200, hinges: 105, latches: 40, screws: 450", True),
    ("| **Bolts** | 200 |\n| hinges | 105 |\n| latches | 40 |\n| screws | 450 |", True),
    ("bolts: 200, hinges: 105, latches: 40, screws: 45", False), ("", False)])
def test_the_answer_is_checked_by_code(answer, right):
    assert proof.client_turn.totals_reported(answer) is right


def test_the_expected_totals_match_the_files():
    sums = {}
    for content in proof.client_turn.FILES.values():
        for row in content.splitlines()[1:]:
            product, units = row.split(",")
            sums[product] = sums.get(product, 0) + int(units)
    assert sums == proof.client_turn.TOTALS


def test_real_turn_with_known_counters(tmp_path, monkeypatch, capsys):
    """Each call costs 100 prompt tokens, 60 of them cached: with n calls, 40n are processed."""
    monkeypatch.setenv("MODEL_KEY", "model-secret")
    seen = []

    def reply(request):
        if request.method == "GET":
            return httpx.Response(404)
        seen.append(request)
        answer = proof.client_turn.scripted_model(json.loads(request.content))
        message = answer if isinstance(answer, dict) else {"content": answer}
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", **message}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 1, "total_tokens": 101, "cost": 0.5,
                      "prompt_tokens_details": {"cached_tokens": 60}}})

    output = tmp_path / "out.json"
    code = proof.main(["--model", "vendor/model", "--base-url", "http://model.test/v1", "--api-key-env", "MODEL_KEY",
                       "--extra-body", '{"seed": 7}', "--output", str(output)], transport=httpx.MockTransport(reply))
    artefact = json.loads(output.read_text(encoding="utf-8"))
    turn, n = artefact["totals"]["turn"], len(seen)
    assert code == 0 and n > 5 and len(artefact["calls"]) == n
    assert (turn["prompt_tokens"], turn["cached_tokens"], turn["recomputed_tokens"], turn["cost"]) == (
        100 * n, 60 * n, 40 * n, 0.5 * n)
    assert artefact["totals"]["share_recomputed"] == pytest.approx(0.4)
    assert artefact["totals"]["files_read"] == 3 and artefact["totals"]["layout_rules_passed"]
    assert None not in [call["phase"] for call in artefact["calls"]]
    assert {"router", "planner", "worker"} <= {call["phase"] for call in artefact["calls"]}
    # The recorder uses the caller's key and extra fields; the engine never sees the key.
    assert {request.headers["authorization"] for request in seen} == {"Bearer model-secret"}
    assert all(json.loads(request.content)["seed"] == 7 for request in seen)
    assert "model-secret" not in json.dumps(artefact)
    assert "worker" in capsys.readouterr().out


def test_a_turn_without_tool_calls_is_not_reported_as_a_result(tmp_path):
    output = tmp_path / "out.json"
    assert proof.main(["--model", "m", "--output", str(output)],
                      transport=proof.common.fake_transport(lambda body: "ANSWER: nothing to do")) == 1
    assert "without calling any tool" in json.loads(output.read_text(encoding="utf-8"))["error"]
