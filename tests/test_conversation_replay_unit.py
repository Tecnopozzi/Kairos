"""examples/conversation_replay: the recorded conversation reaches both arms unchanged, totals by hand."""
import json

import httpx
import pytest

from example_modules import load

proof = load("conversation_replay/run.py")
RECORDED = json.loads(proof.CONVERSATION.read_text(encoding="utf-8"))["messages"]


def _run(tmp_path, *options, answer="va bene"):
    """A server with known counters: 100 prompt tokens per call, 60 cached except in the first."""
    seen = []

    def reply(request):
        if request.method == "GET":
            return httpx.Response(404)
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 1, "total_tokens": 101,
                      "prompt_tokens_details": {"cached_tokens": 60 if len(seen) > 1 else 0}}})

    output = tmp_path / "out.json"
    code = proof.main(["--model", "m", "--base-url", "http://model.test/v1", "--output", str(output), *options],
                      transport=httpx.MockTransport(reply))
    return code, json.loads(output.read_text(encoding="utf-8")), seen


def test_the_conversation_is_whole_and_anonymous():
    assert [message["role"] for message in RECORDED] == ["user", "assistant"] * 37
    text = proof.CONVERSATION.read_text(encoding="utf-8").casefold()
    assert "renato" in text and not any(name in text for name in ("osvaldo", "matteo", "pistoia", "luca"))


def test_each_turn_carries_everything_recorded_before_it():
    turns = proof.requests(RECORDED, 3, "t")
    assert [len(messages) for messages in turns] == [1, 3, 5]
    assert turns[2][1:] == RECORDED[1:5]
    assert turns[2][0]["content"] == "[run t]\n" + RECORDED[0]["content"] == turns[0][0]["content"]
    with pytest.raises(ValueError):
        proof.requests(RECORDED, 38, "t")
    with pytest.raises(ValueError):
        proof.requests(RECORDED[1:], 3, "t")


def test_both_arms_get_the_same_conversation_and_the_same_settings(tmp_path):
    code, artefact, seen = _run(tmp_path, "--exchanges", "3", "--max-tokens", "9")
    assert code == 0
    bare, kairos = seen[:3], seen[3:]
    assert bare[2]["messages"][1:] == RECORDED[1:5]
    settings = [{name: value for name, value in body.items() if name != "messages"} for body in seen]
    assert all(body == settings[0] for body in settings)
    assert (settings[0]["max_tokens"], settings[0]["temperature"]) == (9, 0)
    assert settings[0]["chat_template_kwargs"] == {"enable_thinking": False}
    sent = "\n".join(str(message["content"]) for message in kairos[-1]["messages"])
    for message in RECORDED[:5]:
        assert message["content"] in sent or json.dumps(message["content"], ensure_ascii=False)[1:-1] in sent
    # The new answers never enter the history.
    assert "va bene" not in sent
    arms = artefact["totals"]["arms"]
    assert (arms["bare"]["prompt_tokens"], arms["bare"]["recomputed_tokens"]) == (300, 180)
    calls = len(kairos)
    assert (arms["kairos"]["calls"], arms["kairos"]["recomputed_tokens"]) == (calls, 40 * calls)
    assert arms["kairos"]["share_cached"] == pytest.approx(0.6)
    assert arms["kairos"]["cached_on_first_call"] == 60
    assert artefact["totals"]["ratio_kairos_over_bare"]["recomputed_tokens"] == pytest.approx(40 * calls / 180)


def test_a_run_that_stops_keeps_its_calls_and_gives_no_ratio(tmp_path):
    code, artefact, _ = _run(tmp_path, "--exchanges", "2", answer="")
    assert code == 1 and artefact["error"]
    assert artefact["calls"] and artefact["totals"]["ratio_kairos_over_bare"] is None
