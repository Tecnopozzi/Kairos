"""A fixed chat: the requests of long_chat_cache with scripted answers, the same in every run and in every arm."""
from __future__ import annotations

import json
import random
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent / "long_chat_cache" / "prompts.json"
OPENINGS = ["The main figure is", "The limit that matters is", "The first option costs", "The total comes to",
            "The shortest route takes", "The safe margin is", "The second option saves", "The deadline leaves"]
REASONS = ["because the earlier choice still holds", "once the fixed part is taken out",
           "if nothing else in the plan changes", "after rounding to the nearest unit",
           "with the quantities named in the request", "as agreed earlier in this conversation"]


def _text(rng: random.Random, sentences: int) -> str:
    return " ".join(f"{rng.choice(OPENINGS)} {rng.randint(11, 989)} {rng.choice(['euros', 'minutes', 'grams', 'units'])}, "
                    f"{rng.choice(REASONS)}." for _ in range(sentences))


def conversation(turns: int, user: int = 1) -> list[dict[str, str]]:
    """The fixed conversation of one user: one request and one scripted answer per role for each turn.

    User 1 has the original chat. Every other user starts further along the prompt list and gets other answers.
    """
    requests = json.loads(PROMPTS.read_text(encoding="utf-8"))
    if not 1 <= turns <= len(requests):
        raise ValueError(f"--turns must be between 1 and {len(requests)}")
    if not 1 <= user <= len(requests):
        raise ValueError(f"user must be between 1 and {len(requests)}")
    requests = requests[user - 1:] + requests[:user - 1]
    script = []
    for number, request in enumerate(requests[:turns], 1):
        # A string seed: random.Random no longer accepts a tuple.
        rng = random.Random(number if user == 1 else f"{user}-{number}")
        script.append({"request": request, "router": "HANDOFF worker: work out what the request asks for",
                       "worker": _text(rng, 14) + "\nHANDOFF reviewer: check the figures against the request",
                       "reviewer": _text(rng, 4) + "\nSUMMARY: the result was checked and can go out",
                       "writer": _text(rng, 8)})
    return script


def interleaved(calls: list[dict]) -> list[dict]:
    """Users talking at once: turn t of user 1, of user 2, ..., then turn t+1; the role order inside a turn stays."""
    return sorted(calls, key=lambda call: (call["turn"], call.get("user", 1)))
