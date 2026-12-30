"""Unified paper: tokens recomputed at every exchange of the 40-exchange handoff, four frameworks against Kairos."""
from __future__ import annotations

from style import INK, MUTED, OTHER, SHELLS, THIRD, WIDTH, plt, save, source

DATA = "docs/dati/framework_handoff/measurement-final-40.json"
ARMS = (("kairos", "Kairos", SHELLS, "-"), ("openai_agents", "OpenAI Agents SDK", OTHER, "-"), ("langgraph", "LangGraph", THIRD, "-"),
        ("agno", "Agno", MUTED, "--"), ("autogen", "AutoGen", INK, ":"))

calls = source(DATA)["calls"]
IT = {"x": "scambio", "y": "token ricalcolati (scala log)"}


def draw(t: dict[str, str], script: str) -> None:
    """Draw the figure with the labels `t` and save it next to `script`."""
    fig, ax = plt.subplots(figsize=(WIDTH, 2.8))
    for arm, label, colour, style in ARMS:
        per: dict[int, int] = {}
        for c in calls:
            if c["arm"] == arm:
                u = c["usage"]
                per[c["turn"]] = per.get(c["turn"], 0) + u["prompt_tokens"] - ((u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
        x = sorted(per)
        ax.plot(x, [per[t] for t in x], color=colour, linestyle=style, linewidth=2.2 if arm == "kairos" else 1.3, label=label)
    ax.set_yscale("log")
    ax.set_xticks([1, 5, 10, 15, 20, 25, 30, 35, 40])
    ax.set_xlabel(t["x"])
    ax.set_ylabel(t["y"])
    ax.legend(frameon=False, ncol=3, fontsize=7.5, loc="upper left")
    ax.grid(axis="x", visible=False)
    save(fig, script)


if __name__ == "__main__":
    draw(IT, __file__)
