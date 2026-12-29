"""examples/long_chat_cache: totals and ratios against numbers worked out by hand."""
import importlib.util
import json
from pathlib import Path

import httpx
import pytest

BENCH = Path(__file__).resolve().parents[1] / "examples" / "long_chat_cache" / "bench.py"
spec = importlib.util.spec_from_file_location("long_chat_cache_bench", BENCH)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def _usage(prompt, completion, cached=None, cost=None):
    usage = {"prompt_tokens": prompt, "completion_tokens": completion}
    if cached is not None:
        usage["prompt_tokens_details"] = {"cached_tokens": cached}
    if cost is not None:
        usage["cost"] = cost
    return usage


def _run(tmp_path, monkeypatch, bare, kairos):
    """Serve the given usages in order; return exit code, artefact and the requests received."""
    monkeypatch.setenv("MODEL_KEY", "model-secret")
    monkeypatch.setenv("KAIROS_OPENAI_API_KEY", "kairos-secret")
    queues, seen = {"model.test": list(bare), "kairos.test": list(kairos)}, []

    def reply(request):
        seen.append((request.url.host, request.headers["authorization"], json.loads(request.content)))
        queue = queues[request.url.host]
        if not queue:
            return httpx.Response(500, json={"error": {"message": "boom"}})
        return httpx.Response(200, json={
            "model": "m", "usage": queue.pop(0),
            "choices": [{"message": {"content": f"{request.url.host} answer"}, "finish_reason": "stop"}]})

    output = tmp_path / "out.json"
    code = bench.main(["--model", "m", "--base-url", "http://model.test/v1", "--api-key-env", "MODEL_KEY",
                       "--kairos-url", "http://kairos.test/v1", "--turns", "2", "--output", str(output)],
                      transport=httpx.MockTransport(reply))
    return code, json.loads(output.read_text(encoding="utf-8")), seen


def test_totals_and_ratio(tmp_path, monkeypatch, capsys):
    bare = [_usage(100, 10, 0, 0.25), _usage(300, 30, 100, 0.75)]
    kairos = [_usage(150, 10, 50, 0.125), _usage(350, 10, 325, 0.125)]
    code, artefact, seen = _run(tmp_path, monkeypatch, bare, kairos)
    arms = artefact["totals"]["arms"]
    assert code == 0
    assert (arms["bare"]["input_tokens"], arms["bare"]["cached_tokens"], arms["bare"]["output_tokens"]) == (400, 100, 40)
    assert (arms["kairos"]["input_tokens"], arms["kairos"]["cached_tokens"], arms["kairos"]["output_tokens"]) == (500, 375, 20)
    assert (arms["bare"]["cost"], arms["kairos"]["cost"]) == (1.0, 0.25)
    assert artefact["totals"]["ratio_kairos_over_bare"] == {
        "model_calls": 1.0, "input_tokens": 1.25, "cached_tokens": 3.75, "share_cached": 3.0, "output_tokens": 0.5, "cost": 0.25}
    assert [call["usage"] for call in artefact["calls"]] == bare + kairos
    out = capsys.readouterr().out
    assert "25.0%" in out and "75.0%" in out and "WARNING" not in out
    # Each arm carries its own answers, its own key and its own model id.
    assert [m["content"] for m in seen[1][2]["messages"]][1] == "model.test answer"
    assert [m["content"] for m in seen[3][2]["messages"]][1] == "kairos.test answer"
    assert (seen[0][1], seen[2][1]) == ("Bearer model-secret", "Bearer kairos-secret")
    assert seen[2][2]["model"] == "localrouter:m"
    assert "secret" not in out + json.dumps(artefact)


def test_missing_cached_tokens_counts_zero_and_is_flagged(tmp_path, monkeypatch, capsys):
    _, artefact, _ = _run(tmp_path, monkeypatch,
                          [_usage(100, 10), _usage(300, 30, 100)], [_usage(100, 10, 0), _usage(300, 30, 200)])
    bare = artefact["totals"]["arms"]["bare"]
    assert (bare["cached_tokens"], bare["calls_without_cached_tokens"]) == (100, 1)
    assert artefact["totals"]["arms"]["kairos"]["calls_without_cached_tokens"] == 0
    assert "WARNING bare: cached_tokens missing in 1 model calls, counted as 0." in capsys.readouterr().out


def test_a_partial_cost_is_never_totalled(tmp_path, monkeypatch, capsys):
    _, artefact, _ = _run(tmp_path, monkeypatch,
                          [_usage(1, 1, 0, 0.5), _usage(1, 1, 0)], [_usage(1, 1, 0, 0.5)] * 2)
    assert artefact["totals"]["arms"]["bare"]["cost"] is None
    assert artefact["totals"]["ratio_kairos_over_bare"]["cost"] is None
    assert "WARNING bare: no cost for 1 of 2 model calls, so no total cost." in capsys.readouterr().out


def test_kairos_calls_are_counted_one_by_one(tmp_path, monkeypatch, capsys):
    """Two model calls in a turn: the ratio uses the provider's cost, a silent call is reported."""
    turn = {**_usage(300, 20, 100, 0.75), "calls": [
        {"usage": _usage(100, 10, None, 0.25), "timings": None},
        {"usage": _usage(200, 10, 100, 0.5), "timings": None}]}
    _, artefact, seen = _run(tmp_path, monkeypatch, [_usage(100, 10, 0, 0.5)] * 2,
                             [turn, _usage(100, 10, 50, 0.25)])
    kairos = artefact["totals"]["arms"]["kairos"]
    assert (kairos["turns"], kairos["model_calls"], kairos["calls_without_cached_tokens"]) == (2, 3, 1)
    assert kairos["cost"] == 1.0 and artefact["totals"]["ratio_kairos_over_bare"]["cost"] == 1.0
    assert "WARNING kairos: cached_tokens missing in 1 model calls" in capsys.readouterr().out
    assert seen[2][2]["usage"] == {"calls": True} and "usage" not in seen[0][2]


def test_a_call_after_an_answer_is_added_to_the_totals(tmp_path, monkeypatch, capsys):
    after = {"phase": bench.AFTER_ANSWER, "usage": _usage(140, 1, 100, 0.5), "timings": None}
    turn = {"phase": "D", "usage": _usage(200, 10, 140, 0.25), "timings": None}
    kairos = [_usage(100, 10, 0, 0.25), {**_usage(200, 10, 140, 0.25), "calls": [after, turn]}]
    _, artefact, _ = _run(tmp_path, monkeypatch, [_usage(1, 1, 0)] * 2, kairos)
    arm = artefact["totals"]["arms"]["kairos"]
    assert (arm["model_calls"], arm["input_tokens"], arm["cached_tokens"], arm["output_tokens"]) == (3, 440, 240, 21)
    assert (arm["cost"], arm["after_answer_calls"], arm["after_answer_recomputed_tokens"]) == (1.0, 1, 40)
    assert "1 calls ran after an answer" in capsys.readouterr().out


def test_failure_keeps_the_raw_data_and_gives_no_ratio(tmp_path, monkeypatch):
    code, artefact, _ = _run(tmp_path, monkeypatch, [_usage(1, 1, 0)] * 2, [_usage(1, 1, 0)])
    assert code == 1 and "HTTP 500" in artefact["error"]
    assert len(artefact["calls"]) == 3 and artefact["totals"]["ratio_kairos_over_bare"] is None


@pytest.mark.parametrize("arm, url, fields", [
    ("bare", "https://openrouter.ai/api/v1", {"max_tokens", "chat_template_kwargs", "usage"}),
    ("bare", "https://api.openai.com/v1", {"max_completion_tokens"}),
    ("bare", "http://127.0.0.1:8080/v1", {"max_tokens", "chat_template_kwargs"}),
    ("kairos", "http://127.0.0.1:9201/v1", {"max_tokens", "chat_template_kwargs"}),
])
def test_fields_sent_to_each_server(arm, url, fields):
    assert set(bench.common.request_body(url, "m", [], 300, to_kairos=arm == "kairos")) == {"model", "messages"} | fields


def test_dry_run_plays_the_forty_prompts(tmp_path, capsys):
    output = tmp_path / "dry.json"
    assert bench.main(["--model", "m", "--dry-run", "--output", str(output)]) == 0
    artefact = json.loads(output.read_text(encoding="utf-8"))
    assert artefact["dry_run"] is True and len(artefact["calls"]) == 80
    assert "invented" in capsys.readouterr().out
