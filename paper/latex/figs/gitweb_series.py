"""Single paper, part A: outcome of every run of the four series told in the text on configure-git-webserver.

Labels in Italian (unico_it); gitweb_series_en.py draws the same figure with English labels.
"""
from __future__ import annotations

from style import INK, MUTED, SHELLS, WIDTH, plt, save, snapshot

ROWS = snapshot("appendix_runs")
# label key, arm, which runs: same selection as GitBare, GitFirst, GitSecond and RaceF in build_numeri.py
SERIES = (("bare", "bare", slice(None)), ("first", "kairos", slice(None)),
          ("fact", "curato", slice(None)), ("rule", "curato_f", slice(-5, None)))
IT = {"bare": "modello nudo", "first": "Kairos 0.1.1\n(verdi per fortuna)", "fact": "prima cura:\nil fatto aggiunto al giudice",
      "rule": "la regola nel codice:\ni comandi vanno provati", "count": "{passed} su {n}",
      "passed": "corsa superata", "failed": "corsa fallita"}


def draw(t: dict[str, str], script: str) -> None:
    """Draw the figure with the labels `t` and save it next to `script`."""
    fig, ax = plt.subplots(figsize=(WIDTH, 2.2))
    for y, (_, arm, pick) in enumerate(reversed(SERIES)):
        won = [r["reward"] == "1" for r in ROWS if r["task"].startswith("gitweb") and r["arm"] == arm][pick]
        colour = MUTED if arm == "bare" else SHELLS
        ax.scatter(range(len(won)), [y] * len(won), s=110, linewidths=1.3, edgecolors=colour,
                   facecolors=[colour if w else "white" for w in won])
        ax.text(len(won) - 0.3, y, t["count"].format(passed=sum(won), n=len(won)), va="center", fontsize=9, color=INK)
    for key, face in (("passed", INK), ("failed", "white")):
        ax.scatter([], [], s=45, linewidths=1, edgecolors=INK, facecolors=face, label=t[key])
    ax.set_yticks(range(len(SERIES)), [t[key] for key, _, _ in reversed(SERIES)])
    ax.tick_params(length=0, labelcolor=INK)
    ax.set_xticks([])
    ax.set_xlim(-0.5, 5.6)
    ax.set_ylim(-0.5, len(SERIES) - 0.5)
    ax.grid(visible=False)
    ax.spines[:].set_visible(False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.4, 0.0), ncols=2, frameon=False, fontsize=8)
    save(fig, script)


if __name__ == "__main__":
    draw(IT, __file__)
