"""Single paper, part B: oneshot_input.py with English labels."""
from __future__ import annotations

from oneshot_input import draw

EN = {"bare": "bare", "bar": "{total}k in, {fresh}k not cached (n={n})",
      "x": "input tokens per run, thousands (grey: read from cache)"}

draw(EN, __file__)
