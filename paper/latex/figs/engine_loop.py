"""Part A: the engine loop, model decisions and code decisions in two colours. A schema, not data: no number is drawn.

Labels in Italian (unico_it); engine_loop_en.py draws the same figure with English labels.
"""
from __future__ import annotations

from matplotlib.patches import FancyArrowPatch, Patch, Rectangle

from style import INK, MUTED, OTHER, SHELLS, WIDTH, plt, save

MODEL, CODE, CLIENT = SHELLS, OTHER, MUTED
H = 0.58  # box height, inches

IT = {
    "request": "richiesta\ndel client", "planner": "Demiurgo\n(pianificatore)", "handoff": "passaggio\ndi consegne",
    "worker": "Dedalo\n(esecutore)", "tools": "strumenti del client", "signals": "segnali\ndel codice",
    "wakes": "sveglia", "checker": "Ciclope\n(controllore\ndei passi)", "order": "ordine",
    "proposed": "completamento proposto", "judge": "giudice di\ncompletamento", "checks": "controlli\ndel codice",
    "done": "done", "not_done": "NOT DONE", "refused": "done respinto", "again": "nuovo compito, le modifiche restano",
    "voice": "D\n(voce finale)", "answer": "risposta", "model": "decide un modello", "code": "decide il codice",
}


def draw(t: dict[str, str], script: str) -> None:
    """Draw the loop with the labels `t` and save it next to `script`."""
    fig = plt.figure(figsize=(WIDTH, 3.6))
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, WIDTH)
    ax.set_ylim(0, 3.6)
    ax.axis("off")

    def box(x: float, y: float, w: float, label: str, colour: str) -> None:
        """Box centred in (x, y); code boxes are dashed too, so the two kinds differ without colour."""
        ax.add_patch(Rectangle((x - w / 2, y - H / 2), w, H, facecolor=colour, alpha=0.1 if colour == CLIENT else 0.25, linewidth=0))
        ax.add_patch(Rectangle((x - w / 2, y - H / 2), w, H, fill=False, edgecolor=colour, linewidth=0.9,
                               linestyle="--" if colour == CODE else "-"))
        ax.text(x, y, label, ha="center", va="center", fontsize=8, linespacing=1.05)

    def path(*points: tuple[float, float], dashed: bool = False, head: bool = True) -> None:
        style = {"color": INK, "linewidth": 0.8, "linestyle": (0, (3, 2)) if dashed else "-"}
        line = points[:-1] if head else points
        ax.plot(*zip(*line), **style)
        if head:
            ax.add_patch(FancyArrowPatch(*points[-2:], arrowstyle="-|>", mutation_scale=8, shrinkA=0, shrinkB=0, **style))

    def note(x: float, y: float, label: str, ha: str = "center") -> None:
        ax.text(x, y, label, ha=ha, va="center", fontsize=7.5, style="italic")

    top, low, h = 2.75, 0.75, H / 2
    box(0.42, top, 0.72, t["request"], CLIENT)
    box(1.45, top, 0.92, t["planner"], MODEL)
    box(2.6, top, 0.88, t["handoff"], CODE)
    box(3.82, top, 1.0, t["worker"], MODEL)
    box(5.12, top, 0.8, t["signals"], CODE)
    box(5.12, 1.72, 0.8, t["checker"], MODEL)
    box(1.45, low, 0.92, t["judge"], MODEL)
    box(2.75, low, 0.88, t["checks"], CODE)
    box(3.95, low, 0.86, t["voice"], MODEL)
    box(5.12, low, 0.8, t["answer"], CLIENT)

    path((0.78, top), (0.99, top))
    path((1.91, top), (2.16, top))
    path((3.04, top), (3.32, top))
    path((3.6, top + h), (3.6, top + h + 0.2), (4.04, top + h + 0.2), (4.04, top + h))  # the tool-call loop
    note(3.82, top + h + 0.31, t["tools"])
    path((4.32, top), (4.72, top), dashed=True)
    path((5.12, top - h), (5.12, 1.72 + h), dashed=True)
    note(5.08, 2.235, t["wakes"], ha="right")
    path((4.72, 1.72), (4.12, 1.72), (4.12, top - h))
    note(4.42, 1.82, t["order"])

    path((3.52, top - h), (3.52, 2.1), (1.2, 2.1), (1.2, low + h))
    note(2.36, 2.2, t["proposed"])
    path((1.91, low), (2.31, low))
    note(2.09, low + 0.1, t["done"])
    path((3.19, low), (3.52, low))
    path((4.38, low), (4.72, low))
    path((1.7, low + h), (1.7, 1.5), (3.82, 1.5), (3.82, top - h))
    path((2.75, low + h), (2.75, 1.5), head=False)
    note(1.75, 1.26, t["not_done"], ha="left")
    note(2.8, 1.26, t["refused"], ha="left")
    note(2.72, 1.6, t["again"])

    ax.legend(handles=[Patch(facecolor=(c, 0.25), edgecolor=c, linewidth=0.9, linestyle=s, label=t[k])
                       for c, s, k in ((MODEL, "-", "model"), (CODE, "--", "code"))],
              loc="lower center", bbox_to_anchor=(0.5, 0.0), ncols=2, frameon=False, fontsize=8)
    save(fig, script)


if __name__ == "__main__":
    draw(IT, __file__)
