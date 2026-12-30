"""Part A (unico): engine_loop.py with English labels."""
from __future__ import annotations

from engine_loop import draw

EN = {
    "request": "client\nrequest", "planner": "Demiurgo\n(planner)", "handoff": "hand-over", "worker": "Dedalo\n(worker)",
    "tools": "client tools", "signals": "code\nsignals", "wakes": "wake", "checker": "Ciclope\n(step checker)", "order": "order",
    "proposed": "proposed completion", "judge": "completion\njudge", "checks": "code\nchecks", "done": "done",
    "not_done": "NOT DONE", "refused": "done refused", "again": "new task, the changes stay", "voice": "D\n(final voice)",
    "answer": "answer", "model": "a model decides", "code": "code decides",
}

draw(EN, __file__)
