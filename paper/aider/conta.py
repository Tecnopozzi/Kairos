"""Recount the Aider Polyglot race of 19 November 2026 from the files of this folder.

    python conta.py            # everything: opens the 271 archives of kairos/, a few seconds
    python conta.py --quick    # outcomes only, from results.json

Needs Python 3.11+ and the `zstd` command. Nothing is written. Exit code 1 if a count differs from the paper's
(../latex/shared/numeri.json).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tarfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAPER = {n["name"]: n["tex"] for n in json.loads((HERE / "../latex/shared/numeri.json").read_text())}


def archive(path: Path, quick: bool) -> tuple[dict, str, Counter]:
    """Result file, verdict lines of the log and token sums of one Kairos archive."""
    p = subprocess.Popen(["zstd", "-dcq", "--long=27", path], stdout=subprocess.PIPE)
    result, log, total = {}, "", Counter()
    with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
        for m in tar:
            if m.name == "results.json":
                result = json.load(tar.extractfile(m))
                if quick:
                    break
            elif m.name == "log.txt":
                log = tar.extractfile(m).read().decode()
            elif m.name.endswith(".calls.jsonl"):
                for line in tar.extractfile(m):
                    row = json.loads(line)
                    timings = row.get("risposta", {}).get("timings") if isinstance(row.get("risposta"), dict) else None
                    if timings:  # the server's own counters; rows without them are engine events, test runs or refused calls
                        total["calls"] += 1
                        total["cached"] += timings["cache_n"]
                        total["recomputed"] += timings["prompt_n"]
                        total["output"] += timings["predicted_n"]
    p.stdout.close()
    p.wait()
    return result, log, total


def passed(result: dict, tries: int = 2) -> bool:
    return any(result["tests_outcomes"][:tries])


def mcnemar(b: int, c: int) -> float:
    return min(1.0, 2 * sum(comb(b + c, k) for k in range(min(b, c) + 1)) / 2 ** (b + c))


def main() -> int:
    quick, wrong = "--quick" in sys.argv, 0

    def check(what: str, value: str, macro: str) -> None:
        nonlocal wrong
        wrong += value != PAPER[macro]
        print(f"  {what:<58} {value:>8}   paper {PAPER[macro]:>8}   {'same' if value == PAPER[macro] else 'DIFFERENT'}")

    files = {k: sorted((HERE / "kairos" / k).rglob("*.tar.zst")) for k in ("exercises", "set_aside", "interrupted")}
    key = lambda f: f"{f.parent.name}/{f.name.removesuffix('.tar.zst')}"
    todo = [f for k, group in files.items() if k != "interrupted" or not quick for f in group]
    with ProcessPoolExecutor(3) as pool:
        read = dict(zip(todo, pool.map(archive, todo, [quick] * len(todo), chunksize=2)))
    bare = {f"{f.parts[-3]}/{f.parts[-2]}": json.loads(f.read_text()) for f in sorted((HERE / "bare").glob("*/*/results.json"))}
    kairos = {key(f): read[f][0] for f in files["exercises"]}
    first = {key(f): read[f][0] for f in files["set_aside"]}
    assert bare.keys() == kairos.keys() and len(bare) == 225 and first.keys() <= kairos.keys()

    print("Exercises passed, out of 225")
    for tries, names in ((2, ("AiderBare", "AiderKairos", "AiderPodOnlyKairos", "AiderPodOnlyBare", "AiderPodMcNemar")),
                         (1, ("AiderPodFirstBare", "AiderPodFirstKairos", "AiderPodFirstOnlyKairos", "AiderPodFirstOnlyBare", "AiderPodFirstMcNemar"))):
        b, k = ({e for e, r in arm.items() if passed(r, tries)} for arm in (bare, kairos))
        when = "within two tries" if tries == 2 else "at the first try"
        for what, value, macro in zip(("bare model", "Kairos", "only Kairos", "only the bare model", "exact McNemar p"),
                                      (len(b), len(k), len(k - b), len(b - k), f"{mcnemar(len(k - b), len(b - k)):.4f}"), names):
            check(f"{what}, {when}", str(value), macro)

    print(f"\n{len(first)} exercises of the Kairos arm were played twice (README.md); in the count above stands the second outcome")
    before = {**kairos, **first}
    for tries in (2, 1):
        b, k = ({e for e, r in arm.items() if passed(r, tries)} for arm in (bare, before))
        print(f"  with their first outcome instead, {'within two tries' if tries == 2 else 'at the first try'}: Kairos {len(k)}, bare {len(b)}; "
              f"only Kairos {len(k - b)}, only bare {len(b - k)}, p = {mcnemar(len(k - b), len(b - k)):.4f}")
    print(f"  of the {len(first)}: {sum(map(passed, first.values()))} had passed the first time, {sum(passed(kairos[e]) for e in first)} passed the second")
    if quick:
        return 1 if wrong else 0

    verdicts = {key(f): re.findall(r"(?m)^\[test\] \S+: (VERDE|ROSSO)", read[f][1]) for f in files["exercises"]}
    agree = sum(bool(v) and (v[-1] == "VERDE") == passed(kairos[e]) for e, v in verdicts.items())
    print(f"\nLast test verdict in log.txt agrees with results.json in {agree} exercises out of 225")

    print("\nTokens")
    total = {k: sum((read[f][2] for f in group), Counter()) for k, group in files.items()}
    t = total["exercises"]
    sent = t["cached"] + t["recomputed"]
    aider = sum(r["prompt_tokens"] for r in bare.values())
    check("Kairos, input, millions", f"{sent / 1e6:.1f}", "AiderPodKairosInput")
    check("  of which recomputed, millions", f"{t['recomputed'] / 1e6:.1f}", "AiderPodRecomputed")
    check("  of which read from the cache", f"{100 * t['cached'] / sent:.0f}\\%", "AiderPodCachedShare")
    print(f"  Kairos: {t['calls']:,} calls, {sent:,} input, {t['output']:,} output")
    server = [json.loads(line) for line in (HERE / "bare/server_calls.jsonl").read_text().splitlines()]
    s = {k: sum(c[k] or 0 for c in server) for k in ("prompt", "cache", "generati")}
    check("bare model, input, millions", f"{s['prompt'] / 1e6:.1f}", "AiderPodBareInput")
    check("Kairos / bare model", f"{sent / s['prompt']:.1f}", "AiderPodInputRatio")
    print(f"  bare model, by Aider's counter: {aider:,} input, {sum(r['completion_tokens'] for r in bare.values()):,} output; "
          f"Kairos / bare model {sent / aider:.1f}")
    print(f"  bare model, by the server's counter: {len(server):,} calls, {s['prompt']:,} input ({s['cache']:,} from the cache), {s['generati']:,} output")
    for k in ("set_aside", "interrupted"):
        x = total[k]
        print(f"  not counted, kairos/{k}: {x['calls']:,} calls, {x['cached'] + x['recomputed']:,} input, {x['output']:,} output")
    print(f"\n{wrong} counts differ from the paper")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
