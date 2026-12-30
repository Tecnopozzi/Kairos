"""Unified paper: tokens recomputed by one user's handoff at 10 and at 40 exchanges, native history, frameworks against Kairos."""
from __future__ import annotations

from collections.abc import Callable

from style import HANDOFF_ARMS, INK, WIDTH, handoff_tokens, italian, plt, save

DATA = "docs/dati/framework_handoff/measurement-native-{}.json"

tokens = {arm: [handoff_tokens(DATA.format(n), arm, n) for n in (10, 40)] for arm, _, _ in HANDOFF_ARMS}
IT = {"x": "token ricalcolati, scala log (cerchio vuoto: 10 scambi; pieno: 40 scambi)"}


def draw(t: dict[str, str], script: str, number: Callable[[str], str] = str) -> None:
    """Draw the figure with the labels `t`, numbers passed through `number`, and save it next to `script`."""
    fig, ax = plt.subplots(figsize=(WIDTH, 2.3))
    for y, (arm, _, colour) in enumerate(reversed(HANDOFF_ARMS)):
        short, long = tokens[arm]
        ax.plot([short, long], [y, y], color=colour, linewidth=2, zorder=2)
        ax.plot(short, y, "o", markersize=7, markerfacecolor="white", markeredgecolor=colour, markeredgewidth=1.5, zorder=3)
        ax.plot(long, y, "o", markersize=7, color=colour, zorder=3)
        ratio = "" if arm == "kairos" else f"  ({number(f'{long / tokens["kairos"][1]:.2f}')}\u00d7 Kairos)"
        ax.annotate(f"{number(f'{long:,}')}{ratio}", (long, y), xytext=(8, 0), textcoords="offset points", va="center", fontsize=7.5, color=INK)
        ax.annotate(number(f"{short:,}"), (short, y), xytext=(-8, 0), textcoords="offset points", va="center", ha="right", fontsize=7.5, color=INK)
    ax.set_yticks(range(len(HANDOFF_ARMS)), [label for _, label, _ in reversed(HANDOFF_ARMS)], color=INK)
    ax.set_xscale("log")
    ax.set_xlim(5_500, 13_000_000)
    ticks = (10_000, 100_000, 1_000_000)
    ax.set_xticks(ticks, [number(f"{x:,}") for x in ticks])
    ax.minorticks_off()
    ax.set_ylim(-0.6, len(HANDOFF_ARMS) - 0.4)
    ax.set_xlabel(t["x"])
    ax.grid(axis="y", visible=False)
    save(fig, script)


if __name__ == "__main__":
    draw(IT, __file__, italian)
