"""examples/role_handoff: totals worked out by hand, and the same content in both arms."""
import json

import httpx
import pytest

from example_modules import load

proof = load("role_handoff/run.py")


def _run(tmp_path, monkeypatch, replies, *options):
    """Serve (prompt, cached, timings) in order; return exit code, artefact and the requests received."""
    monkeypatch.setenv("MODEL_KEY", "model-secret")
    queue, seen = list(replies), []

    def reply(request):
        seen.append(json.loads(request.content))
        if not queue:
            return httpx.Response(500, text="boom")
        prompt, cached, timings = queue.pop(0)
        usage = {"prompt_tokens": prompt, "completion_tokens": 3}
        if cached is not None:
            usage["prompt_tokens_details"] = {"cached_tokens": cached}
        return httpx.Response(200, json={"model": "m", "usage": usage, "timings": timings,
                                         "choices": [{"message": {"content": "x"}, "finish_reason": "stop"}]})

    output = tmp_path / "out.json"
    code = proof.main(["--model", "m", "--base-url", "http://user:hidden@model.test:81/v1", "--api-key-env", "MODEL_KEY",
                       "--turns", "1", "--output", str(output), *options], transport=httpx.MockTransport(reply))
    return code, json.loads(output.read_text(encoding="utf-8")), seen


def test_totals_and_ratios_from_server_timings(tmp_path, monkeypatch, capsys):
    top = [(100, 0, {"cache_n": 0, "prompt_n": 100, "prompt_ms": 50.0})] * 4
    kairos = [(110, 0, {"cache_n": 0, "prompt_n": 110, "prompt_ms": 40.0})] + [
        (120, 7, {"cache_n": 90, "prompt_n": 30, "prompt_ms": 20.0})] * 3
    code, artefact, _ = _run(tmp_path, monkeypatch, top + kairos)
    arms = artefact["totals"]["arms"]
    assert code == 0
    assert (arms["top"]["prompt_tokens"], arms["top"]["recomputed_tokens"], arms["top"]["prompt_ms"]) == (400, 400, 200)
    # The server's own cache_n (90) wins over the usage field (7).
    assert (arms["kairos"]["prompt_tokens"], arms["kairos"]["cached_tokens"],
            arms["kairos"]["recomputed_tokens"], arms["kairos"]["prompt_ms"]) == (470, 270, 200, 100)
    ratios = artefact["totals"]["ratio_top_over_kairos"]
    assert (ratios["recomputed_tokens"], ratios["prompt_ms"], ratios["cost"]) == (2.0, 2.0, None)
    assert "WARNING" not in capsys.readouterr().out


def test_hosted_api_without_timings(tmp_path, monkeypatch, capsys):
    replies = [(100, 40, None)] * 4 + [(100, 80, None)] * 3 + [(100, None, None)]
    _, artefact, _ = _run(tmp_path, monkeypatch, replies)
    arms = artefact["totals"]["arms"]
    assert (arms["top"]["recomputed_tokens"], arms["kairos"]["recomputed_tokens"]) == (240, 160)
    assert artefact["totals"]["ratio_top_over_kairos"]["recomputed_tokens"] == 1.5
    assert arms["top"]["prompt_ms"] is None
    assert "WARNING kairos: the server did not report cached tokens in 1 calls" in capsys.readouterr().out


def test_an_interrupted_run_keeps_the_data_and_gives_no_ratio(tmp_path, monkeypatch):
    code, artefact, _ = _run(tmp_path, monkeypatch, [(1, 0, None)] * 6)
    assert code == 1 and "HTTP 500" in artefact["error"]
    assert len(artefact["calls"]) == 6 and artefact["totals"]["ratio_top_over_kairos"] is None


def test_artefact_identifies_the_run_and_holds_no_key(tmp_path, monkeypatch):
    _, artefact, _ = _run(tmp_path, monkeypatch, [(1, 0, None)] * 8, "--extra-body", '{"note": "model-secret"}')
    from importlib.metadata import version
    assert artefact["proof"] == "role_handoff" and artefact["kairos_version"] == version("kairos-engine")
    assert artefact["server_host"] == "model.test:81" and artefact["model"] == "m" and artefact["date_utc"]
    assert {"git_sha", "git_tree", "git_dirty", "command", "dry_run"} <= set(artefact)
    assert artefact["calls"][0]["usage"] == {
        "prompt_tokens": 1, "completion_tokens": 3, "prompt_tokens_details": {"cached_tokens": 0}}
    text = json.dumps(artefact)
    assert "model-secret" not in text and "hidden" not in text


def test_both_arms_send_the_same_content_in_a_different_order(tmp_path, monkeypatch):
    from kairos.core import context, llm

    calls = proof.build_calls(proof.conversation(3))
    assert [call["role"] for call in calls] == list(proof.ROLES) * 3
    label = llm.ETICHETTA_MATERIALE + "\n"
    for call in calls:
        top = [message["content"] for message in call["messages"]["top"]]
        head, *material, task = [message["content"] for message in call["messages"]["kairos"]]
        assert head == context.DOVE_SONO_LE_ISTRUZIONI
        assert all(text.startswith(label) for text in material)
        assert [text.removeprefix(label) for text in material] == top[1:-1]
        assert "".join(task.split()) == "".join((top[0] + top[-1]).split())
        assert proof.ROLES[call["role"]] in top[0] and proof.ROLES[call["role"]] in task
        # The prompt of a role that has finished is gone.
        assert not any(prompt in text for text in material for prompt in proof.ROLES.values())
    # Within a turn the material only grows at the end.
    for before, after in zip(calls[4:8], calls[5:8]):
        kept = before["messages"]["kairos"][:-1]
        assert after["messages"]["kairos"][:len(kept)] == kept


@pytest.mark.parametrize("turns", ["0", "41"])
def test_turns_outside_the_conversation_are_refused(turns):
    with pytest.raises(SystemExit):
        proof.main(["--model", "m", "--dry-run", "--turns", turns])


def test_dry_run_plays_thirty_turns_in_both_arms(tmp_path, capsys):
    output = tmp_path / "dry.json"
    assert proof.main(["--model", "m", "--dry-run", "--output", str(output)]) == 0
    artefact = json.loads(output.read_text(encoding="utf-8"))
    assert artefact["dry_run"] is True and len(artefact["calls"]) == 240
    assert "invented" in capsys.readouterr().out
    # No past exchange is dropped along the conversation.
    last = artefact["calls"][-1]
    assert last["turn"] == 30 and last["usage"]["prompt_tokens"] > artefact["calls"][123]["usage"]["prompt_tokens"] * 5
