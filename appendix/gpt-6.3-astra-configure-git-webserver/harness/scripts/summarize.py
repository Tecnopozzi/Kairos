#!/usr/bin/env python3
"""Build runs/<arm>_<ts>/summary.json from proxy DB + verifier reward + Pi event log."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path


def main() -> None:
    run_dir = Path(sys.argv[1])
    meta_path = run_dir / "run_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}

    db = run_dir / "proxy" / "calls.sqlite"
    tokens_in = tokens_out = cache_read = cache_write = 0
    cost = 0.0
    calls = 0
    served_by: list[dict[str, object]] = []
    if db.exists():
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM calls").fetchall()
        calls = len(rows)
        for row in rows:
            if row["path"].rstrip("/").endswith("chat/completions"):
                served_by.append({"call": row["id"], "provider": row["provider"]})
            usage = {}
            if row["usage_json"]:
                try:
                    usage = json.loads(row["usage_json"]) or {}
                except json.JSONDecodeError:
                    usage = {}
            tokens_in += int(
                row["native_tokens_prompt"]
                if row["native_tokens_prompt"] is not None
                else usage.get("prompt_tokens") or 0
            )
            tokens_out += int(
                row["native_tokens_completion"]
                if row["native_tokens_completion"] is not None
                else usage.get("completion_tokens") or 0
            )
            cached = row["native_tokens_cached"]
            if cached is None:
                details = usage.get("prompt_tokens_details") or {}
                cached = details.get("cached_tokens") or 0
            cache_read += int(cached or 0)
            cache_write += int(row["native_tokens_cache_write"] or 0)
            if row["total_cost"] is not None:
                cost += float(row["total_cost"])
        conn.close()

    reward = None
    reward_file = run_dir / "verifier" / "reward.txt"
    if reward_file.exists():
        reward = reward_file.read_text(encoding="utf-8").strip()
        try:
            reward = int(reward)
        except ValueError:
            pass

    # Pi --mode json: one assistant message_end per model turn (message_update lines are filtered out).
    steps = None
    pi_out = run_dir / "agent" / "pi.txt"
    if pi_out.exists():
        steps = 0
        for line in pi_out.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(ev, dict) and ev.get("type") == "message_end" and (ev.get("message") or {}).get("role") == "assistant":
                steps += 1

    summary = {
        "arm": meta.get("arm"),
        "model": meta.get("model"),
        "start": meta.get("start"),
        "end": meta.get("end"),
        "steps": steps,
        "calls": calls,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cache_read": cache_read,
        "cache_write": cache_write,
        "cost": cost,
        "reward": reward,
        "provider_per_call": served_by,
        "docker_stats_peak": meta.get("docker_stats_peak"),
        "dry_run": meta.get("dry_run"),
        "harness": meta.get("harness"),
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
