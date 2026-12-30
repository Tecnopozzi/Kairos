"""Single paper: layout_two_prompts.py with English labels."""
from __future__ import annotations

from layout_two_prompts import draw

EN = {
    "role": "system prompt of the role that acts\n(changes at every hand-over)", "tools": "tools", "who": "who is speaking",
    "work": "conversation and work so far", "message": "new message",
    "head": "fixed head: rules, tools, daimons,\n\u201cyour task is at the bottom\u201d",
    "tail": "conversation and work so far,\ngrowing only at the tail", "result": "new result",
    "task": "task of the role that acts now", "before": "(a) system prompt first",
    "after": "(b) fixed head, system prompt last", "hot": "orange: recomputed when the next role takes over",
    "cold": "blue: read from the cache",
}

draw(EN, __file__)
