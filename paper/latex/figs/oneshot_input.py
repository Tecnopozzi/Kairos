"""Single paper, part B: input tokens per run on the two hosted one-shot tasks of its table, read from cache and not.

Labels in Italian (unico_it); oneshot_input_en.py draws the same figure with English labels.
"""
from __future__ import annotations

from style import INK, MUTED, OTHER, SHELLS, WIDTH, plt, save, snapshot

ROWS = snapshot("appendix_runs")
# task, arm, engine shown, which runs: the four rows of the table (same selection as build_numeri.py:
# race F = last five of curato_f, video = runs after the first)
ARMS = (("configure-git-webserver", "gitweb", "bare", "", slice(None)),
        ("configure-git-webserver", "gitweb", "curato_f", "Kairos", slice(-5, None)),
        ("video-processing", "video", "bare", "", slice(None)),
        ("video-processing", "video", "kairos", "Kairos 0.1.1", slice(-5, None)))
IT = {"bare": "nudo", "bar": "{total}k di input, {fresh}k non in cache (n={n})",
      "x": "token di input per esecuzione, migliaia (grigio: letti dalla cache)"}


def draw(t: dict[str, str], script: str) -> None:
    """Draw the figure with the labels `t` and save it next to `script`."""
    fig, ax = plt.subplots(figsize=(WIDTH, 2.3))
    for y, (_, task, arm, _, pick) in enumerate(reversed(ARMS)):
        runs = [r for r in ROWS if r["task"].startswith(task) and r["arm"] == arm][pick]
        cached = sum(int(r["cache_read"]) for r in runs) / len(runs)
        fresh = sum(int(r["tokens_in"]) - int(r["cache_read"]) for r in runs) / len(runs)
        colour = OTHER if arm == "bare" else SHELLS
        ax.barh(y, cached / 1000, color=MUTED, alpha=0.35, height=0.6)
        ax.barh(y, fresh / 1000, left=cached / 1000, color=colour, height=0.6, edgecolor="white", linewidth=1)
        ax.text((cached + fresh) / 1000 + 8, y, va="center", fontsize=7.5, color=INK,
                s=t["bar"].format(total=f"{(cached + fresh) / 1000:,.0f}", fresh=f"{fresh / 1000:,.0f}", n=len(runs)))
    ax.set_yticks(range(len(ARMS)), [f"{name}\n{engine or t['bare']}" for name, _, _, engine, _ in reversed(ARMS)])
    ax.set_xlabel(t["x"])
    ax.set_xlim(0, 850)
    ax.grid(axis="y", visible=False)
    save(fig, script)


if __name__ == "__main__":
    draw(IT, __file__)
