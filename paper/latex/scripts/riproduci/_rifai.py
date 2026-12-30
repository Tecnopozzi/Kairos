"""Shared by the riproduci/ scripts: rebuild snapshots from their raw data, then recompute the paper's numbers on them.

Each family script names its snapshots; this reads the raw files with the same reader as snapshot_fonti.py, writes the
rows to a temporary CSV, points build_numeri at it and prints every number that depends on it next to the frozen value
in shared/numeri.json. Nothing under latex/ is written. Exit code 1 when a number differs or a raw source is missing.
"""
from __future__ import annotations

import csv
import json
import sys
import tempfile
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_numeri as bn  # noqa: E402
import snapshot_fonti as sf  # noqa: E402

Keep = Callable[[str, dict[str, str]], bool]


def rebuild(names: list[str], keep: Keep = lambda name, row: True, note: str = "") -> int:
    frozen = {n["name"]: n["tex"] for n in json.loads((bn.LATEX / "shared/numeri.json").read_text())}
    tmp = Path(tempfile.mkdtemp(prefix="riproduci_"))
    for name in names:
        header, rows, origin = sf.SNAPSHOTS[name]()
        rows = [[str(v) for v in r] for r in rows]
        rows = [r for r in rows if keep(name, dict(zip(header, r)))]
        with (tmp / f"{name}.csv").open("w", newline="") as fh:
            csv.writer(fh, lineterminator="\n").writerows([header, *rows])
        same = (tmp / f"{name}.csv").read_text() == (sf.DATI / f"{name}.csv").read_text()
        bn.OVERRIDE[name] = str(tmp / f"{name}.csv")
        print(f"{name}: {len(rows)} rows from {origin}; frozen CSV {'identical' if same else 'DIFFERENT'}")
    bn.read.cache_clear()
    targets = {bn.snap(n) for n in names}
    differ = 0
    for n in bn.NUMBERS:
        if targets & set(n.sources):
            now = n.fmt(n.value())
            differ += now != frozen[n.name]
            print(f"  \\{n.name:<32} {now:<20} {'' if now == frozen[n.name] else 'frozen: ' + frozen[n.name]}")
    print(f"{differ} numbers differ from shared/numeri.json" + (f" ({note})" if differ and note else ""))
    return 1 if differ else 0
