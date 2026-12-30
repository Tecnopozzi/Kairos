#!/usr/bin/env python3
"""Build the public appendix page (README.md + results.json) for the Opus 5.5 video-processing runs.

Every number comes from a file:
  runs/<arm>_<ts>/summary.json     steps, calls, tokens, cache, cost, reward, start/end (written by scripts/summarize.py)
  runs/<arm>_<ts>/run_meta.json    model, harness, image, CPU/memory, engine_version + engine_sha (Kairos arm)
  runs/<arm>_<ts>/verifier/ctrf.json  official verifier tests passed / failed, assertion message of a failed test
  runs/<arm>_<ts>/proxy/calls.jsonl   black box: own test videos built by the model, test-file names sent to the model
  fonti/g-harness-evals/.../results/merged/telemetry.jsonl  public opus-plain reference (skipped if absent)
Dry runs (summary dry_run true) are excluded; run folders without summary.json are listed as pending.

Usage (stdlib only): python3 scripts/build_public_report.py [--runs DIR] [--out DIR]
Defaults: runs/ and public/ of this harness. It also writes ANALYSIS.md and runs/*.md in the output folder, from
scripts/narratives.py. The published appendix is this script's output on the measured runs: --runs <measured runs> --out ..
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from math import comb
from pathlib import Path

from narratives import ANALYSIS, CALLS_NOTE, STORIES

HERE = Path(__file__).resolve().parents[1]
PUBLIC_TELEMETRY = HERE / (
    "fonti/g-harness-evals/docs/benchmarks/2026-12-opus-stop-gate-52/results/merged/telemetry.jsonl"
)
TASK = "video-processing"
COMPARED_VERSION = "0.1.1"
COMPARED_SHA = "421027b87c198c65a74ecad07a89dcb356a33c18"  # engine_sha in run_meta.json of the measured runs

# Kairos 1 (runs/kairos_20261222T005503Z) predates engine_version/engine_sha in run_meta.json.
# Source: RELAZIONE.md («Motore: Kairos 0.1.0 pubblico (91f412d)») and REFERTO_ETICHETTA_MOTORE.md.
TEST_FILE_NAMES = ("test_video", "/tests/", "test_outputs")


def black_box(calls: Path) -> dict:
    """From the proxy log: model calls whose tool calls write a video (cv2.VideoWriter), and test-file names in requests."""
    own, mentions = [], 0
    for n, line in enumerate(calls.read_text(encoding="utf-8").splitlines(), 1):
        c = json.loads(line)
        if not c["path"].endswith("completions"):
            continue
        mentions += sum(c["request_json"].count(t) for t in TEST_FILE_NAMES)
        try:
            msg = json.loads(c["response_json"])["choices"][0]["message"]
        except (TypeError, ValueError, KeyError, IndexError):
            continue
        if any("VideoWriter" in (t["function"]["arguments"] or "") for t in msg.get("tool_calls") or []):
            own.append(n)
    return {"own_video_calls": own, "test_file_mentions_in_requests": mentions}


def assertion(tests: list[dict]) -> str:
    for t in tests:
        lines = t.get("trace", "").splitlines() if t["status"] != "passed" else []
        for i, line in enumerate(lines):
            if "AssertionError:" in line:
                msg = line.split("AssertionError:", 1)[1].strip()
                if msg.endswith(":") and i + 1 < len(lines):  # empty stderr: show the failed assert instead
                    msg += " " + lines[i + 1].lstrip("E ").strip()
                return msg
    return ""


LEGACY_ENGINE = {"engine_version": "0.1.0", "engine_sha": "91f412d", "engine_source": "lab notes; run_meta.json predates engine logging"}


def _read(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def _seconds(start: str, end: str) -> int:
    f = "%Y-%m-%dT%H:%M:%SZ"
    return int((datetime.strptime(end, f) - datetime.strptime(start, f)).total_seconds())


def collect(runs_dir: Path) -> tuple[list[dict], list[str], list[str]]:
    runs, pending, dry = [], [], []
    for d in sorted(runs_dir.glob("*_*/"), key=lambda p: p.name.split("_", 1)[1]):
        sp = d / "summary.json"
        if not sp.is_file():
            pending.append(d.name)
            continue
        s = _read(sp)
        if s.get("dry_run"):
            dry.append(d.name)
            continue
        meta = _read(d / "run_meta.json")
        ctrf = _read(d / "verifier/ctrf.json")["results"]
        r = {
            "run": d.name,
            "arm": s["arm"],
            "model": meta["model"],
            "harness": meta["harness"],
            "image": meta["image"],
            "cpus": meta["cpus"],
            "memory_mb": meta["memory_mb"],
            "start": s["start"],
            "end": s["end"],
            "wall_s": _seconds(s["start"], s["end"]),
            "agent_exit": meta.get("agent_exit"),
            "verify_exit": meta.get("verify_exit"),
            "reward": s["reward"],
            "tests_passed": ctrf["summary"]["passed"],
            "tests_total": ctrf["summary"]["tests"],
            "failed_tests": [t["name"].split("::")[-1] for t in ctrf["tests"] if t["status"] != "passed"],
            "verifier_message": assertion(ctrf["tests"]),
            **black_box(d / "proxy/calls.jsonl"),
            "steps": s["steps"],
            "calls": len(s["provider_per_call"]),
            "providers": sorted({c["provider"] for c in s["provider_per_call"]}),
            "tokens_in": s["tokens_in"],
            "tokens_out": s["tokens_out"],
            "cache_read": s["cache_read"],
            "cache_read_pct": round(100 * s["cache_read"] / s["tokens_in"], 1) if s["tokens_in"] else 0.0,
            "cost_usd": round(s["cost"], 4),
        }
        if r["arm"] == "kairos":
            if meta.get("engine_version") and meta.get("engine_sha"):
                r.update(engine_version=meta["engine_version"], engine_sha=meta["engine_sha"], engine_source="run_meta.json")
            else:
                r.update(LEGACY_ENGINE)
        runs.append(r)
    return runs, pending, dry


def public_reference() -> list[dict] | None:
    if not PUBLIC_TELEMETRY.is_file():
        return None
    out = []
    for i, line in enumerate(PUBLIC_TELEMETRY.read_text(encoding="utf-8").splitlines(), 1):
        t = json.loads(line)
        if t.get("cell") == "opus-plain" and t.get("task") == TASK:
            p = t["proxy"]
            out.append({
                "trial": t["trial_id"], "line": i, "grade": t["grade"], "wall_s": t["wall_s"],
                "tests_passed": t["checks_passed"], "tests_total": t["checks_total"],
                "calls": p["main_requests"], "tokens_in": p["main_input_tokens"],
                "tokens_out": p["main_output_tokens"], "cache_read": p["main_cache_read_tokens"],
                "cost_usd": round(p["main_usd"], 4),
            })
    return out


def fisher(a: int, b: int, c: int, d: int) -> dict:
    """2x2 table [[a, b], [c, d]] = rows (Kairos, bare), cols (pass, fail). Exact hypergeometric."""
    n1, n2, k = a + b, c + d, a + c
    total = comb(n1 + n2, k)

    def p(x: int) -> float:
        return comb(n1, x) * comb(n2, k - x) / total

    xs = range(max(0, k - n2), min(k, n1) + 1)
    p_obs = p(a)
    return {
        "table": {"kairos_pass": a, "kairos_fail": b, "bare_pass": c, "bare_fail": d},
        "p_two_sided": min(1.0, sum(p(x) for x in xs if p(x) <= p_obs * (1 + 1e-9))),
        "p_one_sided_kairos_better": sum(p(x) for x in xs if x >= a),
    }


def totals(rs: list[dict]) -> dict:
    n = len(rs)
    t = {"runs": n, "passed": sum(1 for r in rs if r["reward"] == 1)}
    for k in ("steps", "calls", "tokens_in", "tokens_out", "cache_read", "wall_s"):
        t[k] = sum(r[k] for r in rs)
    t["cost_usd"] = round(sum(r["cost_usd"] for r in rs), 4)
    t["mean_cost_usd"] = round(t["cost_usd"] / n, 4) if n else None
    t["cache_read_pct"] = round(100 * t["cache_read"] / t["tokens_in"], 1) if t["tokens_in"] else 0.0
    return t


def label(r: dict) -> str:
    return f"Kairos {r['engine_version']}" if r["arm"] == "kairos" else "bare"


def build(runs_dir: Path) -> dict:
    runs, pending, dry = collect(runs_dir)
    bare = [r for r in runs if r["arm"] == "bare"]
    k_cmp = [r for r in runs if r["arm"] == "kairos" and r["engine_version"] == COMPARED_VERSION]
    k_old = [r for r in runs if r["arm"] == "kairos" and r["engine_version"] != COMPARED_VERSION]
    ref = public_reference()
    kp, bp = sum(r["reward"] == 1 for r in k_cmp), sum(r["reward"] == 1 for r in bare)
    tests = {"kairos_vs_bare_ours": fisher(kp, len(k_cmp) - kp, bp, len(bare) - bp) if k_cmp and bare else None}
    if ref is not None and k_cmp:
        rp = sum(t["grade"] == "pass" for t in ref)
        tests["kairos_vs_bare_ours_plus_public"] = fisher(kp, len(k_cmp) - kp, bp + rp, len(bare) + len(ref) - bp - rp)
    return {
        "task": TASK,
        "compared_engine_version": COMPARED_VERSION,
        "runs": runs,
        "pending_runs": pending,
        "dry_runs_excluded": dry,
        "totals": {
            "bare": totals(bare),
            f"kairos_{COMPARED_VERSION}": totals(k_cmp),
            **{f"kairos_{v}_excluded": totals([r for r in k_old if r["engine_version"] == v])
               for v in sorted({r["engine_version"] for r in k_old})},
        },
        "public_reference_opus_plain": ref,
        "fisher_exact": tests,
    }


def story(run: str) -> str:
    return f"[story](runs/{run}.md)" if run in STORIES else "-"


def write_stories(res: dict, out: Path) -> None:
    (out / "ANALYSIS.md").write_text(ANALYSIS, encoding="utf-8")
    (out / "runs").mkdir(exist_ok=True)
    for r in res["runs"]:
        if r["run"] not in STORIES:
            continue
        verdict = "passed" if r["reward"] == 1 else f"failed: {r['verifier_message']}"
        text = (f"# `{r['run']}`: {label(r)}, reward {r['reward']}\n\n"
                f"Verifier: {r['tests_passed']}/{r['tests_total']} tests; hidden test video {verdict}. "
                f"{r['steps']} steps, {r['calls']} calls, {r['cost_usd']:.2f} $.\n\n"
                f"{CALLS_NOTE} Back to [results](../README.md), [analysis](../ANALYSIS.md).\n"
                f"{STORIES[r['run']]}")
        (out / "runs" / f"{r['run']}.md").write_text(text, encoding="utf-8")


def fmt_int(x: int) -> str:
    return f"{x:,}"


def md(res: dict, out: Path) -> str:
    runs = res["runs"]
    first = runs[0] if runs else {}
    engines = sorted({(r["engine_version"], r["engine_sha"], r["engine_source"]) for r in runs if r["arm"] == "kairos"})
    cv = res["compared_engine_version"]
    L: list[str] = []
    w = L.append
    w("# Appendix: Claude Opus 5.5 on Terminal-Bench 2.1 `video-processing`, bare vs Kairos")
    w("")
    w("> Generated by `harness/scripts/build_public_report.py` from the run folders. Do not edit by hand: every number below "
      "is read from a file in `runs/` (or from the public benchmark telemetry) and is also in `results.json`.")
    w("")
    w("## What was measured")
    w("")
    w("One task (`video-processing`), one model, one agent harness. The **bare** arm is the harness talking to the model "
      "directly. The **Kairos** arm puts the Kairos engine between the harness and the model; nothing else changes. "
      "The score is the official task verifier: reward 1 only if all its tests pass.")
    w("")
    w("## Setup")
    w("")
    if first:
        w(f"- Model: `{first['model'].removeprefix('openrouter:')}` through OpenRouter, provider pinned to Anthropic with "
          "no fallback (enforced by the logging proxy on every call). Providers actually serving the calls, per run, "
          "are in the table below.")
        w(f"- Harness: {first['harness']} (same binary and flags in both arms), `--thinking high`, max output 128000 tokens.")
        w(f"- Task image: `{first['image']}` (same digest in every run), {first['cpus']} CPUs, {first['memory_mb']} MB.")
    w("- Verifier: the task's own `tests/test.sh`, run in the same container after the agent exits.")
    w("- Engine versions used in the Kairos arm (source of version and SHA in brackets):")
    for v, sha, src in engines:
        w(f"  - Kairos {v} @ `{sha}` ({src})")
    w("")
    w("## Results per run")
    w("")
    w("| Run | Arm | Engine | Reward | Tests | Steps | Calls | Tokens in | Tokens out | Cache read | Cost $ | Wall s | Providers | Story |")
    w("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in runs:
        eng = f"{r['engine_version']} `{r['engine_sha'][:7]}`" if r["arm"] == "kairos" else "-"
        w(f"| `{r['run']}` | {r['arm']} | {eng} | {r['reward']} | {r['tests_passed']}/{r['tests_total']} | {r['steps']} "
          f"| {r['calls']} | {fmt_int(r['tokens_in'])} | {fmt_int(r['tokens_out'])} | {r['cache_read_pct']}% "
          f"| {r['cost_usd']:.2f} | {r['wall_s']} | {', '.join(r['providers'])} | {story(r['run'])} |")
    w("")
    w("Steps = assistant turns in the harness log (`agent/pi.txt`). Calls = chat-completion requests that reached "
      "the model through the proxy (for Kairos this includes its internal calls). Tokens in include cached tokens; "
      "cache read = cached / tokens in. Cost = OpenRouter's reported cost per call, summed. Wall s = agent start to end.")
    fails = [r for r in runs if r["failed_tests"]]
    if fails:
        w("")
        w("Failed verifier tests: " + "; ".join(f"`{r['run']}`: {', '.join(r['failed_tests'])}" for r in fails) + ".")
    w("")
    w("## Totals per arm")
    w("")
    w("| Arm | Runs | Passed | Steps | Calls | Tokens in | Tokens out | Cache read | Cost $ | Mean cost $ | Wall s |")
    w("|---|---|---|---|---|---|---|---|---|---|---|")
    for name, t in res["totals"].items():
        if not t["runs"]:
            continue
        w(f"| {name} | {t['runs']} | {t['passed']} | {t['steps']} | {t['calls']} | {fmt_int(t['tokens_in'])} "
          f"| {fmt_int(t['tokens_out'])} | {t['cache_read_pct']}% | {t['cost_usd']:.2f} | {t['mean_cost_usd']:.2f} | {t['wall_s']} |")
    w("")
    w("## What went wrong without Kairos, and what Kairos changed")
    w("")
    if ANALYSIS:
        w("The analysis, with quotes from the black boxes (each with run id and call number), is hand-written in "
          "[ANALYSIS.md](ANALYSIS.md); the step-by-step story of each run is linked from the Story column above. "
          "The table below is generated from the run folders.")
        w("")
    w("| Run | Arm | Reward | Verifier on the hidden test video | Calls where the model wrote a video of its own to test on | Test-file names sent to the model |")
    w("|---|---|---|---|---|---|")
    for r in runs:
        own = ", ".join(map(str, r["own_video_calls"])) or "none"
        w(f"| `{r['run']}` | {label(r)} | {r['reward']} | {r['verifier_message'] or 'passed'} | {own} "
          f"| {r['test_file_mentions_in_requests']} |")
    w("")
    w("Calls = line numbers in the run's `proxy/calls.jsonl`. A video of its own = a tool call that writes a video with "
      "`cv2.VideoWriter` (shifted, reversed, mirrored or perturbed copies of the example). Test-file names = occurrences "
      f"of {', '.join(f'`{t}`' for t in TEST_FILE_NAMES)} in every request that reached the model.")
    bare_runs = [r for r in runs if r["arm"] == "bare"]
    k_runs = [r for r in runs if r["arm"] == "kairos" and r["engine_version"] == cv]
    tb, tk = res["totals"]["bare"], res["totals"][f"kairos_{cv}"]
    if bare_runs and k_runs:
        w("")
        w(f"- Built a video of its own to test on: bare {sum(bool(r['own_video_calls']) for r in bare_runs)}/{len(bare_runs)}, "
          f"Kairos {cv} {sum(bool(r['own_video_calls']) for r in k_runs)}/{len(k_runs)}.")
        w(f"- Cost: Kairos {cv} {tk['mean_cost_usd']:.2f} $ per run against {tb['mean_cost_usd']:.2f} $ bare, "
          f"{tk['mean_cost_usd'] / tb['mean_cost_usd']:.1f}x.")
        w("- One task, few runs: the stories show what happened in these runs; they do not isolate which engine "
          "mechanism caused the difference.")
    ref = res["public_reference_opus_plain"]
    w("")
    w("## Public reference (opus-plain)")
    w("")
    if ref is None:
        w("Public telemetry file not present in this checkout; reference omitted.")
    else:
        w("Same model and harness, run by the benchmark authors against the Anthropic API directly "
          "(`results/merged/telemetry.jsonl` of the public `opus-stop-gate-52` benchmark, lines "
          + ", ".join(str(t["line"]) for t in ref) + "):")
        w("")
        w("| Trial | Grade | Tests | Calls | Tokens in | Tokens out | Cost $ | Wall s |")
        w("|---|---|---|---|---|---|---|---|")
        for t in ref:
            w(f"| `{t['trial'].split('/', 1)[-1]}` | {t['grade']} | {t['tests_passed']}/{t['tests_total']} | {t['calls']} "
              f"| {fmt_int(t['tokens_in'])} | {fmt_int(t['tokens_out'])} | {t['cost_usd']:.2f} | {round(t['wall_s'])} |")
    w("")
    w(f"## Fisher exact test: Kairos {cv} vs bare")
    w("")
    w("Computed in `harness/scripts/build_public_report.py` (exact hypergeometric, no approximation). One-sided = probability "
      "of Kairos passing at least as often as observed if the arms were equal.")
    w("")
    names = {"kairos_vs_bare_ours": "our bare runs only",
             "kairos_vs_bare_ours_plus_public": "our bare runs + public opus-plain trials"}
    for key, f in res["fisher_exact"].items():
        if f is None:
            continue
        tb = f["table"]
        w(f"- Kairos {cv} {tb['kairos_pass']}/{tb['kairos_pass'] + tb['kairos_fail']} vs bare "
          f"{tb['bare_pass']}/{tb['bare_pass'] + tb['bare_fail']} ({names[key]}): "
          f"p two-sided = {f['p_two_sided']:.4f}, p one-sided = {f['p_one_sided_kairos_better']:.4f}.")
    w("")
    w("## Limits")
    w("")
    w("- Small n and a single task: this says something about this task with this model, not about Kairos in general.")
    w("- The bare arm runs through OpenRouter chat-completions (same as the Kairos arm), while the public reference "
      "used the Anthropic API directly. Pricing per token is the same; request translation is OpenRouter's.")
    w("- Kairos makes internal calls (step checker, completion judge, terminal contract) below the parity settings "
      "of the main call (smaller max tokens, no reasoning effort). They are counted in calls, tokens and cost.")
    for r in [r for r in runs if r["arm"] == "kairos" and r["engine_version"] != cv]:
        w(f"- `{r['run']}` ran on Kairos {r['engine_version']} (`{r['engine_sha'][:7]}`). It is shown for completeness "
          f"but excluded from the {cv} comparison: two engine faults found in that run (below) were cured in {cv}, so "
          "it measures a different engine.")
    if res["pending_runs"]:
        w(f"- Runs in progress or without a summary at generation time (not counted): "
          + ", ".join(f"`{p}`" for p in res["pending_runs"]) + ".")
    w(f"- Dry runs against a canned upstream (no model calls) are excluded: {len(res['dry_runs_excluded'])} folders.")
    w("")
    w("## Engine faults found in the first Kairos run, cured before the next")
    w("")
    w("1. **Prompt-cache marker only on the system prompt.** Through OpenRouter, Kairos 0.1.0 put `cache_control` only on "
      "the system message, so every step re-read the whole conversation at full input price although the history was "
      "stable between calls. The bare harness marks the last message too. Cure: the OpenRouter provider also marks the "
      "last message for `anthropic/` models, same format as the harness, at most four markers "
      "(`kairos/extensions/providers/openrouter.py`, test `tests/test_openrouter_cache_unit.py`).")
    w("2. **End-of-task check depended on git.** The task image has no git; the engine's end-of-task `git diff` exited "
      "with 127 three times, the completion judge saw no evidence, and the engine handed the harness a final "
      "\"NOT DONE\" after extra revision rounds. Cure: without a repository the probe reports it, and the judge is given "
      "the current content of the written files and the command results since the last write "
      "(`kairos/core/verifica_completamento.py`, `kairos/core/router_engine.py`, test `tests/test_no_repository_unit.py`).")
    w("")
    w(f"## Known engine issues still present in {cv}")
    w("")
    w("These cost steps and money in the Kairos arm; none changes what the verifier sees.")
    w("")
    w("- Bug-fix protocol on a build-from-scratch task: the first judgement adds a \"reproduction evidence gap\" and asks "
      "for a RED-then-GREEN test that this task does not need.")
    w("- Command exit codes from the harness reach the judge as `UNKNOWN (exit_code=None)`: the harness reports them "
      "only in prose and the engine never infers a code from prose. Partly offset by the file contents above.")
    w("- If the judge stays sceptical: up to two revision rounds, then a \"NOT DONE\" hand-off to the harness.")
    w("- Step-checker and judge calls resend the whole history as a single new message: written to cache, never re-read.")
    w("- One useless `git rev-parse` probe at the start (one extra harness step).")
    w("- The planner sees a tool description that does not match the harness (no tools / web search) and loses one call.")
    w("")
    w("## How to reproduce")
    w("")
    setup = Path(os.path.relpath(HERE / "SETUP.md", out)).as_posix()
    w(f"The published Kairos results were measured on Kairos {cv} (`{COMPARED_SHA[:7]}`), checked out below; without "
      "`KAIROS_ENGINE_DIR` the runner uses the engine that ships this appendix, which measures a different version.")
    w("")
    w(f"First follow [harness/SETUP.md]({setup}) to fetch the pinned task and the Pi runtime. Then, from the `harness/` "
      "folder, with `OPENROUTER_API_KEY` in an env file (paid calls, one run at a time):")
    w("")
    w("```bash")
    w("PROTEIN_ENV_FILE=/path/to/.env ./run.sh bare")
    w(f"git clone https://github.com/Tecnopozzi/Kairos engine && git -C engine checkout {COMPARED_SHA}")
    w("(cd engine && uv sync)")
    w("VIDEO_DRY_RUN=1 KAIROS_ENGINE_DIR=$PWD/engine ./run.sh kairos   # free dry run against a canned upstream")
    w("PROTEIN_ENV_FILE=/path/to/.env KAIROS_ENGINE_DIR=$PWD/engine ./run.sh kairos")
    w("uv run python scripts/build_public_report.py   # writes public/ from your own runs")
    w("```")
    w("")
    w("Each run writes `harness/runs/<arm>_<UTC timestamp>/` with `summary.json`, `run_meta.json`, `verifier/ctrf.json`, "
      "the proxy log `proxy/calls.jsonl` and the harness log `agent/pi.txt`.")
    w("")
    return "\n".join(L)


def _self_check() -> None:
    f = fisher(3, 0, 0, 3)
    assert abs(f["p_one_sided_kairos_better"] - 0.05) < 1e-12 and abs(f["p_two_sided"] - 0.1) < 1e-12, f
    assert fisher(1, 1, 1, 1)["p_two_sided"] == 1.0


def main() -> None:
    _self_check()
    ap = argparse.ArgumentParser(description="Build the appendix page from the run folders.")
    ap.add_argument("--runs", type=Path, default=HERE / "runs", help="folder with the <arm>_<timestamp> run folders")
    ap.add_argument("--out", type=Path, default=HERE / "public", help="folder that receives README.md, results.json, ...")
    args = ap.parse_args()
    out = args.out.resolve()
    res = build(args.runs)
    out.mkdir(exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    (out / "README.md").write_text(md(res, out), encoding="utf-8")
    write_stories(res, out)
    print(f"runs={len(res['runs'])} pending={res['pending_runs']} -> {out}")


if __name__ == "__main__":
    main()
