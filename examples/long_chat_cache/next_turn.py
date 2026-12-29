"""What the one-token call after each answer saves, on a fake model server: no model, no network, no cost.

The fixed chat of long_chat_cache is played against the installed engine twice, without and with
KAIROS_NEXT_TURN_BOOKMARK, and the bare arm is the same chat with the history as plain messages. The fake server
only gives scripted answers, the same in every arm. The prompts it received are then counted offline:

  slots    a prompt goes to the slot it shares most with and replaces what is there; when it shares less than
           a tenth of itself with every slot, it takes the least recently used one
  prefix   the server reuses the longest common prefix (ordinary models)
  restart  the server restarts only from the start of the last message of a prompt the slot has read, or from
           its very end (hybrid models such as qwen3.6 on llama.cpp; the worst case, a real server may keep
           more restart points)
  chats    2 = two users with the same amount of text write in turns

Tokens are words and punctuation signs, not a real tokenizer: read the ratios, not the counts.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common  # noqa: E402
import scripted_chat  # noqa: E402
from engine_process import Engine, Recorder  # noqa: E402

MODEL = "fake-model"
TOKEN = re.compile(r"<\|\w+\|>|\w+|[^\w\s]|\n")


def answer(turn: int) -> str:
    return scripted_chat._text(random.Random(turn), 14)


def tokens(call: dict) -> tuple[list[str], int]:
    """The prompt as a chat template writes it, and where its last message starts."""
    parts = [TOKEN.findall(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n") for m in call["messages"]]
    prompt = [token for part in parts for token in part]
    return prompt + TOKEN.findall("<|im_start|>assistant\n"), len(prompt) - len(parts[-1])


def fake_model() -> httpx.MockTransport:
    turn = 0

    def reply(request: httpx.Request) -> httpx.Response:
        nonlocal turn
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": MODEL}]})
        body = json.loads(request.content)
        after_answer = body["max_tokens"] == 1
        turn += not after_answer
        text = "The" if after_answer else answer(turn)
        size = len(tokens(body)[0])
        return httpx.Response(200, json={
            "id": "fake", "object": "chat.completion", "created": 0, "model": MODEL,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": size, "completion_tokens": len(TOKEN.findall(text))},
            "timings": {"cache_n": 0, "prompt_n": size}})  # the marks of a llama.cpp server
    return httpx.MockTransport(reply)


def play(setting: str, prompts: list[str]) -> list[dict]:
    """The model calls of one chat through the engine; the user writes once the server is idle again."""
    with Recorder("http://fake.test/v1", MODEL, transport=fake_model()) as recorder, \
            Engine(recorder.url, MODEL, KAIROS_NEXT_TURN_BOOKMARK=setting) as engine, \
            httpx.Client(timeout=120) as client:
        messages: list[dict] = []
        for turn, prompt in enumerate(prompts, 1):
            messages.append({"role": "user", "content": prompt})
            _, text = common.post_chat(client, engine.url, engine.key, common.request_body(
                engine.url, engine.model, messages, 600, to_kairos=True), f"turn {turn}")
            if text != answer(turn):
                raise RuntimeError(f"turn {turn}: the engine changed the scripted answer")
            messages.append({"role": "assistant", "content": text})
            deadline = time.monotonic() + 10
            while setting != "0" and len(recorder.calls) < 2 * turn:
                if time.monotonic() > deadline:
                    raise RuntimeError(f"turn {turn}: no call after the answer")
                time.sleep(0.005)
            time.sleep(0.05)  # the reply still has to travel back, or the next request drops the call
        return [{"messages": call["messages"], "answer": call["answer"]["content"],
                 "after_answer": call["usage"]["completion_tokens"] == 1} for call in recorder.calls]


def bare(prompts: list[str]) -> list[dict]:
    calls, messages = [], []
    for turn, prompt in enumerate(prompts, 1):
        messages = [*messages, {"role": "user", "content": prompt}]
        calls.append({"messages": messages, "answer": answer(turn), "after_answer": False})
        messages = [*messages, {"role": "assistant", "content": answer(turn)}]
    return calls


def two_chats(calls: list[dict]) -> list[dict]:
    """The same chat for a second user, every turn right after the first user's (and after its extra call)."""
    turns: list[list[dict]] = []
    for call in calls:
        if not call["after_answer"]:
            turns.append([])
        turns[-1].append(call)
    return [call | {"user": user} for turn in turns for user in (1, 2) for call in turn]


def count(calls: list[dict], slots: int, restart: bool) -> dict[str, int]:
    held: list[tuple[list[str], set[int]]] = []  # per slot: tokens and restart points, least recently used first
    total = dict.fromkeys(("prompt", "waiting", "after_answer"), 0)
    for call in calls:
        prompt, last = tokens(call)
        head = len(tokens({"messages": call["messages"][:1]})[0]) - 4 if call["messages"][0]["role"] == "system" else 0
        if call.get("user") == 2:  # other words after the common head
            prompt = prompt[:head] + [f"2{token}" for token in prompt[head:]]
        shared = [next((i for i, (a, b) in enumerate(zip(prompt, state)) if a != b), min(len(prompt), len(state)))
                  for state, _ in held]
        slot = max(range(len(held)), key=shared.__getitem__, default=None)
        if slot is not None and shared[slot] < len(prompt) / 10:
            slot = 0 if len(held) == slots else None
        reused, points = 0, set()
        if slot is not None:
            reused, points = min(shared[slot], len(prompt) - 1), held.pop(slot)[1]
            if restart:
                reused = max((point for point in points if point <= reused), default=0)
        state = prompt + TOKEN.findall(call["answer"])
        held.append((state, {point for point in points if point <= reused} | {last, len(state)}))
        total["prompt"] += len(prompt)
        total["after_answer" if call["after_answer"] else "waiting"] += len(prompt) - reused
    return total | {"recomputed": total["waiting"] + total["after_answer"]}


def same_prefix(calls: list[dict]) -> str:
    """How many calls after an answer hold exactly what the next turn sends first."""
    pairs = [(a["messages"][:-1], b["messages"]) for a, b in zip(calls, calls[1:]) if a["after_answer"]]
    return f"{sum(b[:len(a)] == a for a, b in pairs)}/{len(pairs)}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--turns", type=int, default=40)
    parser.add_argument("--output", type=Path, default=Path("next_turn.json"))
    args = parser.parse_args()
    prompts = [step["request"] for step in scripted_chat.conversation(args.turns)]
    with ThreadPoolExecutor(2) as pool:
        off, on = pool.map(lambda setting: play(setting, prompts), ("0", "auto"))
    arms = {"bare": bare(prompts), "kairos, no call": off, "kairos, call after": on}
    turns = [[call["messages"] for call in calls if not call["after_answer"]] for calls in (off, on)]
    rows = []
    print(f"{'server':26}{'arm':20}{'prompt':>10}{'/bare':>7}{'waiting':>10}{'/bare':>7}{'after':>9}{'total':>9}{'/bare':>7}")
    for chats, slots, restart in ((1, 1, False), (1, 4, False), (1, 1, True), (1, 4, True), (2, 1, False), (2, 4, False)):
        server = f"{chats} chat, {slots} slot, {'restart' if restart else 'prefix'}"
        counted = {arm: count(calls if chats == 1 else two_chats(calls), slots, restart) for arm, calls in arms.items()}
        base = counted["bare"]
        for arm, row in counted.items():
            rows.append({"chats": chats, "slots": slots, "restart_points_only": restart, "arm": arm, **row})
            print(f"{server:26}{arm:20}{row['prompt']:>10,}{row['prompt'] / base['prompt']:>7.2f}"
                  f"{row['waiting']:>10,}{row['waiting'] / base['waiting']:>7.2f}{row['after_answer']:>9,}"
                  f"{row['recomputed']:>9,}{row['recomputed'] / base['recomputed']:>7.2f}")
    checks = {"turn_prompts_unchanged_by_the_call": turns[0] == turns[1], "same_prefix_as_next_turn": same_prefix(on)}
    print(json.dumps(checks))
    args.output.write_text(json.dumps({"proof": "long_chat_cache/next_turn", **common.engine_version(),
                                       "turns": args.turns, "rows": rows, **checks}, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
