"""Figure 1 (single paper): the same hand-over in the two layouts. A schema, not data: no number is drawn.

Labels in Italian (unico_it); layout_two_prompts_en.py draws the same figure with English labels.
"""
from __future__ import annotations

from matplotlib.patches import Rectangle

from style import INK, MUTED, OTHER, SHELLS, WIDTH, plt, save

# (label key, height, recomputed at the hand-over?)
BEFORE = (("role", 1.0, True), ("tools", 0.8, True), ("who", 0.6, True), ("work", 1.6, True), ("message", 0.5, True))
AFTER = (("head", 1.6, False), ("who", 0.6, False), ("tail", 1.6, False), ("result", 0.4, True), ("task", 0.6, True))
IT = {
    "role": "system prompt del ruolo che agisce\n(cambia a ogni passaggio di consegne)", "tools": "strumenti",
    "who": "chi sta parlando", "work": "conversazione e lavoro fatto finora", "message": "nuovo messaggio",
    "head": "testa fissa: regole, strumenti, daimon,\n\u00abil tuo compito \u00e8 in fondo\u00bb",
    "tail": "conversazione e lavoro fatto finora,\ncresce solo in coda", "result": "nuovo risultato",
    "task": "compito del ruolo che agisce ora", "before": "(a) system prompt in cima",
    "after": "(b) testa fissa, system prompt in fondo", "hot": "arancione: ricalcolato quando subentra il ruolo successivo",
    "cold": "blu: letto dalla cache",
}


def draw(t: dict[str, str], script: str) -> None:
    """Draw the figure with the labels `t` and save it next to `script`."""
    fig, ax = plt.subplots(figsize=(WIDTH, 3.3))
    for x, blocks, title in ((0.0, BEFORE, "before"), (3.2, AFTER, "after")):
        y = 0.0
        for key, h, hot in reversed(blocks):
            colour = OTHER if hot else SHELLS
            ax.add_patch(Rectangle((x, y), 2.6, h, facecolor=colour, alpha=0.22 if not hot else 0.35,
                                   edgecolor=colour, linewidth=0.8))
            ax.text(x + 1.3, y + h / 2, t[key], ha="center", va="center", fontsize=7.5, color=INK)
            y += h + 0.08
        ax.text(x + 1.3, y + 0.25, t[title], ha="center", va="bottom", fontsize=8.5, color=INK)
    ax.text(0.0, -0.45, t["hot"], fontsize=7.5, color=MUTED, ha="left")
    ax.text(5.8, -0.45, t["cold"], fontsize=7.5, color=MUTED, ha="right")
    ax.set_xlim(-0.1, 5.9)
    ax.set_ylim(-0.6, 5.6)
    ax.axis("off")
    save(fig, script)


if __name__ == "__main__":
    draw(IT, __file__)
