"""Hosted one-shot tasks (configure-git-webserver with GPT-6.3 Astra, video-processing with Opus 5.5).

Raw data: the archives of paper/black_boxes/, unpacked by black_boxes/unpack.sh: <run>/proxy/{calls,provider_totals}.jsonl (every provider call, with the
provider's own usage and cost) and verifier/reward.txt. This script first recomputes each run's summary.json from those
two files, then rebuilds the appendix_runs snapshot and every number of the paper that comes from it.

    python paper/latex/scripts/riproduci/appendici.py
"""
from __future__ import annotations

import glob
import json
from pathlib import Path

from _rifai import rebuild, sf

FIELDS = ("calls", "tokens_in", "cache_read", "tokens_out", "cost", "reward")


def from_proxy(run: Path) -> dict[str, float]:
    """Totals of one run from its proxy log and verifier, counted as the kit's scripts/summarize.py counts them."""
    t = dict.fromkeys(FIELDS, 0)
    rows = lambda name: map(json.loads, (run / "proxy" / name).read_text().splitlines())
    totals = {r["id"]: r for r in rows("provider_totals.jsonl")}  # native counters, known only after the answer
    for row in ({**r, **totals[r["id"]]} for r in rows("calls.jsonl")):
        usage = json.loads(row["usage_json"] or "{}") or {}
        native = lambda col, alt: row[col] if row[col] is not None else alt
        t["calls"] += 1
        t["tokens_in"] += int(native("native_tokens_prompt", usage.get("prompt_tokens") or 0))
        t["tokens_out"] += int(native("native_tokens_completion", usage.get("completion_tokens") or 0))
        t["cache_read"] += int(native("native_tokens_cached", (usage.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0)
        t["cost"] += float(row["total_cost"] or 0)
    reward = run / "verifier/reward.txt"
    t["reward"] = int(reward.read_text().strip()) if reward.exists() else 0
    return t


def main() -> int:
    bad = 0
    for f in sorted(glob.glob(str(sf.REPO / "materiale/rilascio_appendici/*/runs/*/summary.json"))):
        s, run = json.loads(Path(f).read_text()), Path(f).parent
        if s.get("dry_run") or s["tokens_in"] <= 1000:
            continue
        raw = from_proxy(run)
        wrong = [k for k in FIELDS if abs(float(raw[k]) - float(s[k] or 0)) > 1e-9]
        bad += bool(wrong)
        if wrong:
            print(f"{run.name}: summary.json differs from calls.jsonl on {wrong}")
    print(f"summary.json against calls.jsonl: {bad} runs differ")
    return rebuild(["appendix_runs"]) | (1 if bad else 0)


if __name__ == "__main__":
    raise SystemExit(main())
