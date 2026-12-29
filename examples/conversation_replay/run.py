"""Send a recorded conversation again, to the bare model and through the running engine.

Every turn carries the recorded answers as history, never the new ones, so both arms get the same
conversation in every run. One recorder stands in front of the model server for both arms: it applies
the same settings to every call and keeps the server's own counters.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common  # noqa: E402
from engine_process import Engine, Recorder  # noqa: E402

CONVERSATION = Path(__file__).with_name("conversation.json")
ARMS = ("bare", "kairos")


def requests(messages: list[dict[str, str]], exchanges: int, tag: str) -> list[list[dict[str, str]]]:
    """The message list of each turn: everything recorded before it, then the user's message."""
    if [message["role"] for message in messages] != ["user", "assistant"] * (len(messages) // 2):
        raise ValueError("the conversation must alternate user and assistant messages")
    if not 1 <= exchanges <= len(messages) // 2:
        raise ValueError(f"--exchanges must be between 1 and {len(messages) // 2}")
    # A server may still hold an earlier run: a tag in the first message makes the conversation new.
    first = {**messages[0], "content": f"[run {tag}]\n{messages[0]['content']}"}
    tagged = [first, *messages[1:]]
    return [tagged[:2 * turn + 1] for turn in range(exchanges)]


def play(recorder: Recorder, arm: str, url: str, key: str, model: str, turns: list[list[dict]],
         max_tokens: int, records: list[dict]) -> None:
    """Send the turns in order; `records` gets one entry per call that reached the model server."""
    with httpx.Client(timeout=1800) as client:
        for turn, messages in enumerate(turns, 1):
            before = len(recorder.calls)
            try:
                body = common.request_body(url, model, messages, max_tokens, to_kairos=True)
                _, answer = common.post_chat(client, url, key, body, f"{arm} turn {turn}")
            finally:
                for call in recorder.calls[before:]:
                    records.append({
                        "arm": arm, "turn": turn,
                        "messages": len(call["messages"]),
                        "characters": sum(len(str(message.get("content") or "")) for message in call["messages"]),
                        "answer": (call["answer"] or {}).get("content"),
                        **{name: value for name, value in call.items() if name not in ("messages", "tools", "answer")}})
            if len(recorder.calls) == before:
                raise RuntimeError(f"{arm} turn {turn}: answered without calling the model")
        print(f"{arm}: {len(turns)} turns done", file=sys.stderr)


def compute(records: list[dict], turns: int) -> dict:
    arms = {}
    for arm in ARMS:
        calls = [record for record in records if record["arm"] == arm]
        if calls:
            total = common.totals(calls)
            arms[arm] = {"turns": len({call["turn"] for call in calls}), **total,
                         "share_cached": common.ratio(total["cached_tokens"], total["prompt_tokens"]),
                         "cached_on_first_call": common.cached_tokens(calls[0])}
    ratios = None
    if len(arms) == 2 and all(arm["turns"] == turns for arm in arms.values()):
        ratios = {key: common.ratio(arms["kairos"][key], arms["bare"][key])
                  for key in ("calls", "prompt_tokens", "cached_tokens", "recomputed_tokens", "share_cached",
                              "completion_tokens", "prompt_ms", "wall_s", "cost")}
    return {"arms": arms, "ratio_kairos_over_bare": ratios}


def report(computed: dict) -> list[str]:
    ratios = computed["ratio_kairos_over_bare"] or {}
    lines = [f"{'':26}" + "".join(f"{arm:>14}" for arm in computed["arms"]) + f"{'kairos/bare':>14}"]
    for label, key, spec in (("model calls", "calls", ","), ("prompt tokens", "prompt_tokens", ","),
                             ("from cache", "cached_tokens", ","), ("share from cache", "share_cached", ".1%"),
                             ("recomputed", "recomputed_tokens", ","), ("output tokens", "completion_tokens", ","),
                             ("prompt time (ms, server)", "prompt_ms", ",.0f"), ("wall time (s)", "wall_s", ",.1f"),
                             ("cost (USD)", "cost", ".6f")):
        lines.append(f"{label:26}" + "".join(f"{common.show(total[key], spec):>14}" for total in computed["arms"].values())
                     + f"{common.show(ratios.get(key), '.2f'):>14}")
    for arm, total in computed["arms"].items():
        lines += common.warnings(arm, total)
        if total["cached_on_first_call"]:
            lines.append(f"NOTE {arm}: {total['cached_on_first_call']:,} tokens were already cached at the first call.")
    return lines


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    recorded = json.loads(CONVERSATION.read_text(encoding="utf-8"))
    parser = common.parser(__doc__, "conversation_replay.json")
    parser.add_argument("--exchanges", type=int, default=len(recorded["messages"]) // 2,
                        help="how many user messages to send, from the start")
    parser.add_argument("--max-tokens", type=int, default=64, help="output of each call; the answer is not used")
    parser.add_argument("--context-tokens", type=int, default=32768, help="context size of the model server")
    args = parser.parse_args(argv)
    key = common.read_key(parser, args, args.api_key_env)
    tag = secrets.token_hex(4)
    try:
        turns = requests(recorded["messages"], args.exchanges, tag)
    except ValueError as exc:
        parser.error(str(exc))
    if args.dry_run:
        transport = common.fake_transport()
    # Forced on every call of both arms, whatever the engine asked for.
    settings = {"temperature": 0, "top_p": 1, "top_k": 1, "min_p": 0, "max_tokens": args.max_tokens,
                "chat_template_kwargs": {"enable_thinking": False}, **args.extra_body}
    if httpx.URL(args.base_url).host == "openrouter.ai":
        settings["usage"] = {"include": True}
    records: list[dict] = []
    error = None
    with Recorder(args.base_url, args.model, key, extra=settings, transport=transport) as recorder:
        try:
            play(recorder, "bare", recorder.url, "", args.model, turns, args.max_tokens, records)
            with Engine(recorder.url, args.model, KAIROS_ROUTER_TETTO_TOKEN=str(args.context_tokens)) as engine:
                play(recorder, "kairos", engine.url, engine.key, engine.model, turns, args.max_tokens, records)
        except (httpx.HTTPError, RuntimeError) as exc:
            error = f"{type(exc).__name__}: {exc}"
    computed = compute(records, len(turns))
    common.write_artefact(args.output, proof="conversation_replay", args=args, argv=argv, calls=records,
                          computed=computed, error=error, exchanges=len(turns), settings=settings, run_tag=tag,
                          context_tokens=args.context_tokens, conversation_source=recorded["source"],
                          conversation_sha256=hashlib.sha256(CONVERSATION.read_bytes()).hexdigest())
    return common.finish(args, report(computed), error)


if __name__ == "__main__":
    sys.exit(main())
