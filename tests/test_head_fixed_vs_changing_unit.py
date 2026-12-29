"""examples/head_fixed_vs_changing: same content in both arms, totals worked out by hand."""
import json

import httpx
import pytest

from example_modules import load

proof = load("head_fixed_vs_changing/run.py")


def _text(messages):
    return [message["content"] for message in messages]


def test_the_arms_differ_only_in_the_place_of_the_clock_line():
    script = proof.conversation(4)
    calls = proof.build_calls(script)
    assert [call["turn"] for call in calls] == [1, 2, 3, 4]
    for call in calls:
        line = proof.clock(call["turn"])
        fixed, changing = _text(call["messages"]["fixed"]), _text(call["messages"]["changing"])
        assert [m["role"] for m in call["messages"]["fixed"]] == [m["role"] for m in call["messages"]["changing"]]
        assert changing[0] == f"{line}\n\n{fixed[0]}" and fixed[-1] == f"{changing[-1]}\n\n{line}"
        assert fixed[1:-1] == changing[1:-1]
        assert sum(map(len, fixed)) == sum(map(len, changing))
        everything = "\n".join(fixed)
        assert everything.count(line) == 1
        for step in script[:call["turn"]]:
            assert json.dumps(step["request"])[1:-1] in everything or step["request"] in everything
        for step in script[:call["turn"] - 1]:
            assert json.dumps(step["writer"])[1:-1] in everything


def test_the_head_is_fixed_in_one_arm_and_changes_in_the_other():
    calls = proof.build_calls(proof.conversation(4))
    assert len({call["messages"]["fixed"][0]["content"] for call in calls}) == 1
    assert len({call["messages"]["changing"][0]["content"] for call in calls}) == 4


def test_the_line_can_change_less_often():
    assert [proof.clock(turn, 2) for turn in (1, 2)] == [proof.clock(1)] * 2
    assert proof.clock(3, 2) == proof.clock(3) != proof.clock(1)


def test_a_dropped_exchange_is_an_error(monkeypatch):
    from kairos.core import router_engine
    monkeypatch.setattr(router_engine, "_limita_storia", lambda *_, **__: "")
    with pytest.raises(RuntimeError, match="whole conversation"):
        proof.build_calls(proof.conversation(3))


def test_totals_ratios_and_a_cold_start_for_each_arm(tmp_path):
    queue = [(100, 0), (150, 10), (100, 0), (152, 90)]
    seen = []

    def reply(request):
        seen.append(json.loads(request.content))
        prompt, cached = queue.pop(0)
        return httpx.Response(200, json={
            "model": "m", "choices": [{"message": {"content": "x"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": prompt, "completion_tokens": 1, "cost": 0.5,
                      "prompt_tokens_details": {"cached_tokens": cached}}})

    output = tmp_path / "out.json"
    assert proof.main(["--model", "m", "--turns", "2", "--output", str(output)],
                      transport=httpx.MockTransport(reply)) == 0
    totals = json.loads(output.read_text(encoding="utf-8"))["totals"]
    assert (totals["arms"]["changing"]["recomputed_tokens"], totals["arms"]["fixed"]["recomputed_tokens"]) == (240, 162)
    assert totals["ratio_changing_over_fixed"]["recomputed_tokens"] == pytest.approx(240 / 162)
    assert totals["ratio_changing_over_fixed"]["cost"] == 1.0
    tags = [body["messages"][0]["content"].split("]")[0] for body in seen]
    assert tags[0] == tags[1] != tags[2] == tags[3]
    assert {body["temperature"] for body in seen} == {0} and len({body["max_tokens"] for body in seen}) == 1


def test_an_interrupted_run_gives_no_ratio(tmp_path):
    answers = iter([200, 200, 200, 500])

    def reply(request):
        return httpx.Response(next(answers), json={"choices": [{"message": {"content": "x"}}],
                                                   "usage": {"prompt_tokens": 1, "completion_tokens": 1}})

    output = tmp_path / "out.json"
    assert proof.main(["--model", "m", "--turns", "2", "--output", str(output)],
                      transport=httpx.MockTransport(reply)) == 1
    artefact = json.loads(output.read_text(encoding="utf-8"))
    assert len(artefact["calls"]) == 3 and artefact["totals"]["ratio_changing_over_fixed"] is None


def test_the_one_slot_dry_run_shows_the_effect(tmp_path):
    output = tmp_path / "dry.json"
    assert proof.main(["--model", "m", "--dry-run", "--output", str(output)]) == 0
    totals = json.loads(output.read_text(encoding="utf-8"))["totals"]
    assert totals["arms"]["fixed"]["prompt_tokens"] == totals["arms"]["changing"]["prompt_tokens"]
    assert totals["ratio_changing_over_fixed"]["recomputed_tokens"] > 3
