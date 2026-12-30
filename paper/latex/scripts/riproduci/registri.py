"""Tokens and dollars by role, and judgements that had the never-run command in the sheet, in the GPT-6.3 Astra runs.

Raw data: the archives of paper/black_boxes/, unpacked by black_boxes/unpack.sh.

    python paper/latex/scripts/riproduci/registri.py
"""
from __future__ import annotations

from _rifai import rebuild

if __name__ == "__main__":
    raise SystemExit(rebuild(["astra_roles", "astra_judgements"]))
