"""Read the runs of the two frontier tasks into the small CSV files of latex/dati/.

riproduci/ uses these readers on the archives of paper/black_boxes/. SNAPSHOT.json says when and from what every CSV was taken.
"""
from __future__ import annotations

import csv
import glob
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

LATEX = Path(__file__).resolve().parents[1]
REPO = LATEX.parent / "sources"
DATI = LATEX / "dati"

Rows = tuple[list[str], list[list], str]


def appendix_runs() -> Rows:
    """One row per real run of the two hosted tasks; dry runs (<= 1000 input tokens) are left out."""
    rows = []
    for f in sorted(glob.glob(str(REPO / "materiale/rilascio_appendici/*/runs/*/summary.json"))):
        s = json.loads(Path(f).read_text())
        if s.get("dry_run") or s["tokens_in"] <= 1000:
            continue
        run = Path(f).parent.name
        rows.append([f.split("/")[-4], run.rsplit("_", 1)[0], run, s["reward"], s["calls"], s["tokens_in"],
                     s["cache_read"], s["tokens_out"], s["cost"]])
    if not rows:
        raise FileNotFoundError("materiale/rilascio_appendici/*/runs/*/summary.json")
    return (["task", "arm", "run", "reward", "calls", "tokens_in", "cache_read", "tokens_out", "cost"], rows,
            "materiale/rilascio_appendici/*/runs/*/summary.json")


ASTRA_RUNS = "materiale/rilascio_appendici/gitweb_gpt_2212/runs/curato_f_*/proxy/calls.jsonl"


def _role(messages: list[dict]) -> str:
    """Who made a call, from the fixed text of its last message."""
    last = messages[-1]
    text = last["content"] if isinstance(last["content"], str) else json.dumps(last["content"], ensure_ascii=False)
    if last["role"] == "tool" or "NOW you are \u00abdedalo\u00bb" in text:
        return "dedalo"
    if text.rstrip().endswith("Reply ONLY with the JSON object."):
        return "ciclope"
    if "You are a code completion judge" in text:
        return "judge"
    if text.startswith(("NOW you are Kairos talking to the user", "The work on the request above is finished")):
        return "answer"
    if "NOW you are \u00abdemiurgo\u00bb" in text or text.startswith('{"instructions"'):
        return "planner"
    raise ValueError(f"call of an unknown role: {text[:80]!r} ... {text[-80:]!r}")


def astra_roles() -> Rows:
    """Tokens and dollars by role in the last five GPT-6.3 Astra runs of Kairos on configure-git-webserver (provider's own usage)."""
    files = sorted(glob.glob(str(REPO / ASTRA_RUNS)))[-5:]
    if not files:
        raise FileNotFoundError(ASTRA_RUNS)
    totals: dict[tuple[str, str], list[float]] = {}
    for f in files:
        for r in map(json.loads, Path(f).read_text().splitlines()):
            if not r["usage_json"]:
                continue
            body = json.loads(r["request_json"])["body"]
            usage = json.loads(r["usage_json"])
            role = _role((json.loads(body) if isinstance(body, str) else body)["messages"])
            t = totals.setdefault((Path(f).parts[-3], role), [0, 0, 0, 0, 0.0])
            for i, v in enumerate((1, usage["prompt_tokens"], (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0,
                                   usage["completion_tokens"], usage["cost"])):
                t[i] += v
    return ["run", "role", "calls", "tokens_in", "cache_read", "tokens_out", "cost"], [[*k, *v[:-1], f"{v[-1]:.7f}"] for k, v in sorted(totals.items())], ASTRA_RUNS


FIRST_CURE_RUNS = "materiale/rilascio_appendici/gitweb_gpt_2212/runs/curato_2*/proxy/calls.jsonl"
NEVER_RUN = re.compile(r"The request's command `.*?never (?:run|used)")


def astra_judgements() -> Rows:
    """First-cure runs on configure-git-webserver: judgements, how many had the never-run command in the sheet, how many said DONE."""
    files = sorted(glob.glob(str(REPO / FIRST_CURE_RUNS)))
    if not files:
        raise FileNotFoundError(FIRST_CURE_RUNS)
    rows = []
    for f in files:
        n = [0, 0, 0]
        for r in map(json.loads, Path(f).read_text().splitlines()):
            if not r["usage_json"]:
                continue
            body = json.loads(r["request_json"])["body"]
            messages = (json.loads(body) if isinstance(body, str) else body)["messages"]
            if "You are a code completion judge" not in json.dumps(messages[-1]["content"]):
                continue
            sheet = "\n".join(m["content"] if isinstance(m["content"], str) else "\n".join(p.get("text", "") for p in m["content"]) for m in messages)
            reply = json.loads(r["response_json"])["choices"][0]["message"]["content"]
            for i, v in enumerate((1, bool(NEVER_RUN.search(sheet)), reply.startswith("OUTCOME: DONE"))):
                n[i] += v
        rows.append([Path(f).parts[-3], *n])
    return ["run", "judgements", "with_fact", "done"], rows, FIRST_CURE_RUNS


SNAPSHOTS = {f.__name__: f for f in (appendix_runs, astra_roles, astra_judgements)}


def main(names: list[str]) -> int:
    DATI.mkdir(exist_ok=True)
    index_file = DATI / "SNAPSHOT.json"
    index = json.loads(index_file.read_text()) if index_file.exists() else {}
    missing = 0
    for name in names or SNAPSHOTS:
        try:
            header, rows, origin = SNAPSHOTS[name]()
        except (FileNotFoundError, sqlite3.OperationalError, subprocess.CalledProcessError) as exc:
            print(f"KEPT OLD {name}: source not readable ({exc})", file=sys.stderr)
            missing += 1
            continue
        with (DATI / f"{name}.csv").open("w", newline="") as fh:
            csv.writer(fh, lineterminator="\n").writerows([header, *rows])
        origin = origin.replace(str(Path.home()), "~")
        index[name] = {"taken_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "origin": origin,
                       "rows": len(rows)}
        print(f"{name}: {len(rows)} rows")
    index_file.write_text(json.dumps(index, indent=1, sort_keys=True) + "\n")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
