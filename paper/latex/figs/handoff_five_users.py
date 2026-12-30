"""Unified paper: tokens recomputed with one user and with five users at once, 5 exchanges each, frameworks against Kairos.

One user = the first 5 exchanges of the 10-exchange run (same script, same server).
"""
from __future__ import annotations

from collections.abc import Callable

from matplotlib.patches import Patch
from style import HANDOFF_ARMS, INK, MUTED, WIDTH, handoff_tokens, italian, plt, save

DATA = "docs/dati/framework_handoff/measurement-native-{}.json"

tokens = {arm: [handoff_tokens(DATA.format(run), arm, 5) for run in ("10", "u5-t5")] for arm, _, _ in HANDOFF_ARMS}
IT = {"x": "token ricalcolati", "one": "un utente", "five": "cinque utenti insieme"}


def draw(t: dict[str, str], script: str, number: Callable[[str], str] = str) -> None:
    """Draw the figure with the labels `t`, numbers passed through `number`, and save it next to `script`."""
    fig, ax = plt.subplots(figsize=(WIDTH, 2.7))
    for y, (arm, _, colour) in enumerate(reversed(HANDOFF_ARMS)):
        for i, (dy, alpha) in enumerate(((0.19, 0.4), (-0.19, 1))):
            n = tokens[arm][i]
            ratio = "" if arm == "kairos" else f"  ({number(f'{n / tokens["kairos"][i]:.2f}')}\u00d7 Kairos)"
            ax.barh(y + dy, n, height=0.34, color=colour, alpha=alpha)
            ax.annotate(f"{number(f'{n:,}')}{ratio}", (n, y + dy), xytext=(4, 0), textcoords="offset points", va="center", fontsize=7.5, color=INK)
    ax.set_yticks(range(len(HANDOFF_ARMS)), [label for _, label, _ in reversed(HANDOFF_ARMS)], color=INK)
    ax.set_xlim(0, 300_000)
    ticks = range(0, 250_001, 50_000)
    ax.set_xticks(ticks, [number(f"{x:,}") for x in ticks])
    ax.set_xlabel(t["x"])
    ax.legend(handles=[Patch(color=MUTED, alpha=0.4, label=t["one"]), Patch(color=MUTED, label=t["five"])],
              frameon=False, fontsize=7.5, loc="upper right")
    ax.grid(axis="y", visible=False)
    save(fig, script)


if __name__ == "__main__":
    draw(IT, __file__, italian)
