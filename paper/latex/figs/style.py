"""One style for every figure: Times-like text at print size, thin marks, colour-blind-safe hues in fixed order.

Colour follows the entity: the same arm has the same colour in all four papers. The pair below passes
validate_palette.js (dataviz skill) on white; orange is under 3:1 contrast, so every series is also labelled directly.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt  # noqa: E402

FIGS = Path(__file__).resolve().parent
LATEX = FIGS.parent
REPO = LATEX.parent / "sources"

SHELLS, OTHER, THIRD = "#257de0", "#f47230", "#00b894"  # Kairos / fixed head; comparison arm; third arm
INK, MUTED, GRID = "#1f1f1f", "#6b6b6b", "#e4e4e4"
WIDTH = 5.6  # inches, for \includegraphics at natural size in the single-column layout

plt.rcParams.update({
    "font.family": "STIXGeneral", "mathtext.fontset": "stix", "font.size": 9, "axes.labelsize": 9,
    "xtick.labelsize": 8, "ytick.labelsize": 8, "axes.edgecolor": MUTED, "axes.linewidth": 0.6,
    "axes.labelcolor": INK, "text.color": INK, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
    "grid.color": GRID, "grid.linewidth": 0.5, "lines.linewidth": 1.5, "pdf.fonttype": 42,
})


def source(path: str) -> dict:
    """Data of a figure: always a file of the repository, never values typed in the script."""
    return json.loads((REPO / path).read_text())


def snapshot(name: str) -> list[dict[str, str]]:
    with (LATEX / "dati" / f"{name}.csv").open() as fh:
        return list(csv.DictReader(fh))


# Framework handoff: one colour and one order for the arms in all its figures.
HANDOFF_ARMS = (("kairos", "Kairos", SHELLS), ("openai_agents", "OpenAI Agents SDK", OTHER), ("langgraph", "LangGraph", THIRD),
                ("agno", "Agno", MUTED), ("autogen", "AutoGen", INK))


def handoff_tokens(path: str, arm: str, turns: int) -> int:
    """Tokens the server recomputed for an arm in the first `turns` exchanges."""
    return sum(c["usage"]["prompt_tokens"] - ((c["usage"].get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
               for c in source(path)["calls"] if c["arm"] == arm and c["turn"] <= turns)


def italian(number: str) -> str:
    """An English-formatted number in Italian format: 1,234.5 becomes 1.234,5."""
    return number.translate(str.maketrans(",.", ".,"))


def save(fig: plt.Figure, script: str) -> None:
    """Write <script>.pdf next to the script (or in the folder given as first argument), byte-reproducible."""
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else FIGS
    fig.savefig(out / f"{Path(script).stem}.pdf", bbox_inches="tight", pad_inches=0.02, metadata={"CreationDate": None})
