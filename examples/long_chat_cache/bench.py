"""Play one fixed long chat twice, against a bare model and against the same model behind Kairos.

Every number in the output is a sum of the `usage` objects returned by the model provider.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common  # noqa: E402

PROMPTS = Path(__file__).with_name("prompts.json")
ROWS = [
    ("model calls", "model_calls"),
    ("model input tokens", "input_tokens"),
    ("cached input tokens", "cached_tokens"),
    ("share cached", "share_cached"),
    ("output tokens", "output_tokens"),
    ("cost (USD)", "cost"),
]
AFTER_ANSWER = "next_turn_bookmark"  # the engine's name for its call between two turns
COUNTED_BY = {
    "bare": "provider: raw usage of each model call",
    "kairos": "provider: usage and cost of every model call Kairos made, summed by Kairos per turn "
              "and listed one by one in usage.calls",
}


def play(client: httpx.Client, arm: str, base_url: str, model: str, key: str, prompts: list[str],
         max_tokens: int, calls: list[dict], extra: dict | None = None, pause: float = 0) -> None:
    """Append one record per turn to `calls`; the history holds this arm's own answers."""
    messages: list[dict] = []
    for turn, prompt in enumerate(prompts, 1):
        if turn > 1:
            time.sleep(pause)
        messages.append({"role": "user", "content": prompt})
        body = common.request_body(base_url, model, messages, max_tokens, to_kairos=arm == "kairos", extra=extra)
        record, answer = common.post_chat(client, base_url, key, body, f"{arm} turn {turn}")
        calls.append({"arm": arm, "turn": turn, **record, "answer": answer})
        print(f"{arm} {turn}/{len(prompts)} {record['wall_s']:.1f}s", file=sys.stderr)
        if not answer.strip():
            raise RuntimeError(f"{arm} turn {turn}: empty answer (is the model thinking? "
                               "use one that does not, or raise --max-tokens)")
        messages.append({"role": "assistant", "content": answer})


def model_calls(turn: dict) -> list[dict]:
    """The provider's own record of each model call of a turn: a bare turn is one call."""
    return (turn.get("usage") or {}).get("calls") or [turn]


def totals(calls: list[dict]) -> dict:
    """The shared sums, under the names of this table.

    A turn's usage leaves out the call Kairos made after the previous answer and lists it in
    `usage.calls`: it is added here, so nothing the server processed is missing.
    """
    total = common.totals(calls)
    each = [call for turn in calls for call in model_calls(turn)]
    after = common.totals([{"wall_s": 0, **call} for call in each if call.get("phase") == AFTER_ANSWER])
    for key in ("prompt_tokens", "cached_tokens", "completion_tokens"):
        total[key] += after[key]
    if after["calls"]:
        total["cost"] = (total["cost"] + after["cost"] if None not in (total["cost"], after["cost"]) else None)
    return {
        "turns": total["calls"],
        "model_calls": len(each),
        "input_tokens": total["prompt_tokens"],
        "cached_tokens": total["cached_tokens"],
        "share_cached": common.ratio(total["cached_tokens"], total["prompt_tokens"]),
        "output_tokens": total["completion_tokens"],
        "cost": total["cost"],
        "after_answer_calls": after["calls"],
        "after_answer_recomputed_tokens": after["recomputed_tokens"],
        "wall_s": total["wall_s"],
        "calls_without_usage": sum("prompt_tokens" not in (call.get("usage") or {}) for call in each),
        "calls_without_cached_tokens": sum(common.cached_tokens(call) is None for call in each),
        "calls_without_cost": sum((call.get("usage") or {}).get("cost") is None for call in each),
    }


def summarize(calls: list[dict]) -> dict:
    arms = {arm: totals([call for call in calls if call["arm"] == arm])
            for arm in ("bare", "kairos") if any(call["arm"] == arm for call in calls)}
    ratio = None
    if len(arms) == 2 and arms["bare"]["turns"] == arms["kairos"]["turns"]:
        ratio = {key: arms["kairos"][key] / arms["bare"][key]
                 if arms["bare"][key] and arms["kairos"][key] is not None else None
                 for _, key in ROWS}
    return {"arms": arms, "ratio_kairos_over_bare": ratio}


def table(summary: dict) -> str:
    def show(key: str, value: float | None) -> str:
        if value is None:
            return "n/a"
        return {"share_cached": f"{value:.1%}", "cost": f"{value:.6f}"}.get(key, f"{value:,}")

    arms, ratio = summary["arms"], summary["ratio_kairos_over_bare"] or {}
    lines = [f"{'':22}" + "".join(f"{arm:>14}" for arm in arms) + f"{'kairos/bare':>14}"]
    for label, key in ROWS:
        value = ratio.get(key)
        lines.append(f"{label:22}" + "".join(f"{show(key, total[key]):>14}" for total in arms.values())
                     + f"{'n/a' if value is None else f'{value:.3f}':>14}")
    for arm, total in arms.items():
        lines.append(f"{arm}: {total['turns']} turns. Counted by {COUNTED_BY[arm]}.")
        if total["after_answer_calls"]:
            lines.append(f"{arm}: {total['after_answer_calls']} calls ran after an answer, while nobody waited; they "
                         f"processed {total['after_answer_recomputed_tokens']:,} of the uncached input tokens above.")
        for field in ("usage", "cached_tokens"):
            if missing := total[f"calls_without_{field}"]:
                lines.append(f"WARNING {arm}: {field} missing in {missing} model calls, counted as 0.")
        if 0 < total["calls_without_cost"] < total["model_calls"]:
            lines.append(f"WARNING {arm}: no cost for {total['calls_without_cost']} of "
                         f"{total['model_calls']} model calls, so no total cost.")
    return "\n".join(lines)


def fake_transport() -> httpx.MockTransport:
    """Invented numbers for --dry-run: one token per word, everything already sent is cached."""
    def reply(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        words = [len(message["content"].split()) for message in body["messages"]]
        return httpx.Response(200, json={
            "model": body["model"],
            "choices": [{"message": {"role": "assistant", "content": "fake answer"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": sum(words), "completion_tokens": 2,
                      "prompt_tokens_details": {"cached_tokens": sum(words[:-2])}}})
    return httpx.MockTransport(reply)


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    parser = common.parser(__doc__, "long_chat_cache.json")
    parser.add_argument("--arm", choices=("bare", "kairos", "both"), default="both")
    parser.add_argument("--kairos-url", default="http://127.0.0.1:9201/v1")
    parser.add_argument("--kairos-model", help="default: localrouter:<model>")
    parser.add_argument("--kairos-key-env", default="KAIROS_OPENAI_API_KEY")
    parser.add_argument("--turns", type=int, default=40)
    parser.add_argument("--max-tokens", type=int, default=300)
    parser.add_argument("--pause", type=float, default=0, metavar="SECONDS",
                        help="time between an answer and the next request, as a user who reads it takes")
    args = parser.parse_args(argv)

    prompts = json.loads(PROMPTS.read_text(encoding="utf-8"))
    if not 1 <= args.turns <= len(prompts):
        parser.error(f"--turns must be between 1 and {len(prompts)}")
    arms = {"bare": (args.base_url, args.model, args.api_key_env),
            "kairos": (args.kairos_url, args.kairos_model or f"localrouter:{args.model}", args.kairos_key_env)}
    if args.arm != "both":
        arms = {args.arm: arms[args.arm]}
    keys = {arm: common.read_key(parser, args, name) for arm, (_, _, name) in arms.items()}

    calls: list[dict] = []
    error = None
    with httpx.Client(transport=fake_transport() if args.dry_run else transport, timeout=600) as client:
        try:
            for arm, (url, model, _) in arms.items():
                play(client, arm, url, model, keys[arm], prompts[:args.turns], args.max_tokens, calls,
                     args.extra_body if arm == "bare" else {"usage": {"calls": True}}, args.pause)
        except (httpx.HTTPError, RuntimeError) as exc:
            error = f"{type(exc).__name__}: {exc}"

    summary = summarize(calls)
    common.write_artefact(
        args.output, proof="long_chat_cache", args=args, argv=argv, calls=calls, computed=summary, error=error,
        arms={arm: {"server_host": common.server_host(url), "model": model, "counted_by": COUNTED_BY[arm]}
              for arm, (url, model, _) in arms.items()},
        turns=args.turns, max_tokens=args.max_tokens, prompts_sha256=hashlib.sha256(PROMPTS.read_bytes()).hexdigest())
    return common.finish(args, [table(summary)], error)


if __name__ == "__main__":
    sys.exit(main())
