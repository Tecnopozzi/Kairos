"""Generate shared/numeri.tex: every number used by the paper, computed from its source.

    python paper/latex/scripts/build_numeri.py            # write
    python paper/latex/scripts/build_numeri.py --check    # fail if stale

Outputs (all generated, never edited by hand):
  shared/numeri.tex         one \\newcommand per number, with its source in a comment
  shared/numeri.json        the same with raw values, sources and their SHA-256 (for figures and auditors)

Rules: a value is computed from data or read by a regular expression from a report; it is never typed here.
kind="secondary" marks numbers read from a report or a transcript because the raw data are lost or not in git.
The frozen CSVs under dati/ come from scripts/snapshot_fonti.py; ../../README.md says which raw data are public.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from math import comb
from pathlib import Path
from typing import Callable

LATEX = Path(__file__).resolve().parents[1]
REPO = LATEX.parent / "sources"  # reports and measurements outside latex/, under their path in the project's repository


# ---------------------------------------------------------------- formats
def integer(v: float) -> str:
    return f"{round(v):,}"


def pct(d: int = 1) -> Callable[[float], str]:
    return lambda v: f"{100 * v:.{d}f}\\%"


def times(d: int = 1) -> Callable[[float], str]:
    return lambda v: f"{v:.{d}f}$\\times$"


def usd(d: int = 2) -> Callable[[float], str]:
    return lambda v: f"\\${v:.{d}f}"


def dec(d: int) -> Callable[[float], str]:
    return lambda v: f"{v:,.{d}f}"


# ---------------------------------------------------------------- sources
def locate(source: str) -> Path:
    """Where the public copy keeps a source named by its path in the project's repository."""
    if source.startswith("materiale/paper_rilascio/latex/"):
        return LATEX / source.removeprefix("materiale/paper_rilascio/latex/")
    if source.startswith("git:"):  # git:<commit>:<path>
        return REPO / "git" / source[4:].replace(":", "/", 1)
    return REPO / source


@lru_cache(maxsize=None)
def read(source: str) -> str:
    """Text of a source: a repository path, or `git:<commit>:<path>`."""
    return locate(source).read_text()


def table(name: str) -> list[dict[str, str]]:
    return list(csv.DictReader(read(snap(name)).splitlines()))


OVERRIDE: dict[str, str] = {}  # snapshot name -> CSV rebuilt from the raw data (scripts/riproduci/)


def snap(name: str) -> str:
    return OVERRIDE.get(name, f"materiale/paper_rilascio/latex/dati/{name}.csv")


def found(source: str, pattern: str, group: int = 1) -> float:
    """The one number a pattern captures in a report. Zero or different matches are an error, not a guess."""
    hits = {m.group(group) for m in re.finditer(pattern, read(source))}
    if len(hits) != 1:
        raise ValueError(f"{source}: /{pattern}/ gives {len(hits)} different values")
    raw = hits.pop().replace("\u00a0", "").strip()
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", raw):  # thousands, Italian or English
        return float(re.sub(r"[.,]", "", raw))
    return float(raw.replace(",", "."))


@dataclass
class Number:
    name: str
    value: Callable[[], object]
    fmt: Callable[[object], str]
    sources: tuple[str, ...]
    what: str
    kind: str = "primary"


NUMBERS: list[Number] = []


def add(name: str, value: Callable[[], object], fmt: Callable, sources: str | tuple[str, ...], what: str,
        kind: str = "primary") -> None:
    assert re.fullmatch(r"[A-Za-z]+", name), f"{name}: TeX macro names hold letters only"
    assert name not in {n.name for n in NUMBERS}, f"{name}: defined twice"
    NUMBERS.append(Number(name, value, fmt, (sources,) if isinstance(sources, str) else sources, what, kind))


def said(name: str, source: str, pattern: str, fmt: Callable, what: str, scale: float = 1, kind: str = "secondary") -> None:
    add(name, lambda: found(source, pattern) * scale, fmt, source, what, kind)


# ---------------------------------------------------------------- 2. first evidence, three users, one turn
P01, P02, P03 = (f"docs/prove/{n}.md" for n in ("01_prefisso_caldo", "02_chat_infinita", "03_multiutente"))
said("PrefillRate", P01, r"prefill ~([\d.]+) token/s", integer, "prefill, tokens per second, RTX 5060 Ti")
said("GenerationRate", P01, r"generazione ~(\d+) token/s", integer, "generation, tokens per second, RTX 5060 Ti")
add("GenerationOverPrefill", lambda: found(P01, r"prefill ~([\d.]+) token/s") / found(P01, r"generazione ~(\d+) token/s"),
    integer, P01, "prefilled tokens that cost as much time as one generated token", "secondary")


TURN = "docs/INFERENZA_ESEMPIO.md"


# ---------------------------------------------------------------- 5. hosted one-shot tasks
RUNS = snap("appendix_runs")


def runs(task: str, name: str, last: int = 0) -> list[dict[str, str]]:
    rows = [r for r in table("appendix_runs") if r["task"].startswith(task) and r["arm"] == name]
    return rows[-last:]


def cell(rows: list[dict[str, str]], field: str) -> float:
    v = {"uncached": lambda r: int(r["tokens_in"]) - int(r["cache_read"]), "all": lambda r: int(r["tokens_in"]) + int(r["tokens_out"])}
    return sum(v.get(field, lambda r: float(r[field]))(r) for r in rows)


def group(name: str, what: str, pick: Callable[[], list[dict[str, str]]]) -> None:
    n = lambda: len(pick())
    add(f"{name}Runs", n, integer, RUNS, f"{what}: runs")
    add(f"{name}Passed", lambda: cell(pick(), "reward"), integer, RUNS, f"{what}: passed")
    add(f"{name}Input", lambda: cell(pick(), "tokens_in") / n(), integer, RUNS, f"{what}: input tokens per run")
    add(f"{name}Share", lambda: cell(pick(), "cache_read") / cell(pick(), "tokens_in"), pct(), RUNS, f"{what}: share of input read from cache")
    add(f"{name}Output", lambda: cell(pick(), "tokens_out") / n(), integer, RUNS, f"{what}: output tokens per run")
    add(f"{name}Cost", lambda: cell(pick(), "cost") / n(), usd(3), RUNS, f"{what}: dollars per run")
    add(f"{name}Calls", lambda: cell(pick(), "calls") / n(), dec(1), RUNS, f"{what}: model calls per run")


def ratios(name: str, what: str, k: Callable, b: Callable) -> None:
    for label, field in (("Tokens", "all"), ("Uncached", "uncached"), ("Cost", "cost")):
        add(f"{name}{label}Ratio", lambda f=field: (cell(k(), f) / len(k())) / (cell(b(), f) / len(b())), times(2), RUNS,
            f"{what}: {field} per run, Kairos / bare")


def per_call(name: str, what: str, k: Callable, b: Callable) -> None:
    dollars = lambda rows: cell(rows, "cost") / cell(rows, "calls")
    add(f"{name}CallCostExtra", lambda: dollars(k()) / dollars(b()) - 1, pct(0), RUNS, f"{what}: extra dollars per model call, Kairos over bare")
    add(f"{name}CallsRatio", lambda: (cell(k(), "calls") / len(k())) / (cell(b(), "calls") / len(b())), times(1), RUNS,
        f"{what}: model calls per run, Kairos / bare")


GIT_BARE = lambda: runs("gitweb", "bare")
VIDEO_BARE = lambda: runs("video", "bare")
VIDEO_NEW = lambda: runs("video", "kairos", 5)  # engine 0.1.1: every run but the first
RACE_F = lambda: runs("gitweb", "curato_f", 5)  # the five declared runs; two more runs come before
group("GitBare", "configure-git-webserver, bare GPT-6.3 Astra", GIT_BARE)
for label, name in (("First", "kairos"), ("Second", "curato"), ("Third", "curato2"), ("All", "curato_f"), ("Single", "curato3")):
    group(f"Git{label}", f"configure-git-webserver, Kairos arm {name}, every run", lambda a=name: runs("gitweb", a))
group("RaceF", "configure-git-webserver, race F, five declared runs", RACE_F)
ratios("RaceF", "configure-git-webserver, race F", RACE_F, GIT_BARE)
per_call("RaceF", "configure-git-webserver, race F", RACE_F, GIT_BARE)
add("RaceFTokens", lambda: cell(RACE_F(), "all"), integer, RUNS, "race F: input plus output tokens, five runs")
add("GitBareTokens", lambda: cell(GIT_BARE(), "all"), integer, RUNS, "bare: input plus output tokens, five runs")
group("VideoBare", "video-processing, bare Opus 5.5", VIDEO_BARE)
group("VideoKairos", "video-processing, Kairos 0.1.1", VIDEO_NEW)
ratios("VideoKairos", "video-processing, Kairos 0.1.1", VIDEO_NEW, VIDEO_BARE)
per_call("VideoKairos", "video-processing, Kairos 0.1.1", VIDEO_NEW, VIDEO_BARE)


# ---------------------------------------------------------------- 6. races
A21, A23 = "materiale/PONTE_2026-11-21.md", "materiale/PONTE_2026-11-23.md"
AP = "materiale/paper_rilascio/latex/dati/aider_pod_1911/"
def aider_pairs(first_only: bool) -> tuple[int, int, int, int]:
    """Pod race of 19/11, both arms per exercise: (bare passes, Kairos passes, only Kairos, only bare)."""
    arm = {a: {(r["lingua"], r["esercizio"]): r["tests_outcomes"] or [] for r in map(json.loads, read(AP + a + ".jsonl").splitlines())}
           for a in ("nudo", "kairos")}
    assert arm["nudo"].keys() == arm["kairos"].keys() and len(arm["nudo"]) == 225
    ok = (lambda t: bool(t) and t[0]) if first_only else any
    n, k = arm["nudo"], arm["kairos"]
    return (sum(map(ok, n.values())), sum(map(ok, k.values())),
            sum(ok(k[e]) and not ok(n[e]) for e in n), sum(ok(n[e]) and not ok(k[e]) for e in n))
def mcnemar(b: int, c: int) -> float:
    return min(1.0, 2 * sum(comb(b + c, i) for i in range(min(b, c) + 1)) / 2 ** (b + c))
APS = (AP + "nudo.jsonl", AP + "kairos.jsonl")
add("AiderKairos", lambda: aider_pairs(False)[1], integer, APS, "Aider Polyglot pod 19/11, within two tries: Kairos")
add("AiderBare", lambda: aider_pairs(False)[0], integer, APS, "the same, bare model")
add("AiderTotal", lambda: 225, integer, APS, "exercises (asserted in aider_pairs)")
add("AiderKairosPct", lambda: aider_pairs(False)[1] / 225, pct(), APS, "the same in per cent")
add("AiderBarePct", lambda: aider_pairs(False)[0] / 225, pct(), APS, "the same in per cent")
AIDER_TAR = AP + "risultati_per_esercizio.tar.zst"
AIDER_BARE_SERVER = AP + "nudo_server_calls.jsonl"


@lru_cache(maxsize=None)
def aider_usage(run: str) -> list[dict]:
    """The `.aider.results.json` of one arm in the pod archive: 20261119-2105 is Kairos."""
    out = subprocess.run(["tar", "--zstd", "-xOf", str(locate(AIDER_TAR)), "--wildcards", f"{run}/*.aider.results.json"],
                         check=True, capture_output=True, text=True).stdout
    rows = [json.loads(chunk) for chunk in re.split(r"(?<=\})\s*(?=\{)", out.strip())]
    assert len(rows) == 225, len(rows)
    return rows


def aider_kairos_input() -> int:
    """Kairos prompt tokens sent to the model: read from cache plus recomputed (its own counter left the cache out)."""
    return sum(r["cache_kairos"]["cache_n"] + r["cache_kairos"]["prompt_n"] for r in aider_usage("20261119-2105"))


def aider_bare_input() -> int:
    """Bare prompt tokens by the model server's counter, one line per call: the same counter as Kairos's.
    Aider's own `prompt_tokens` leaves out the calls that are not in its chats."""
    calls = [json.loads(line) for line in read(AIDER_BARE_SERVER).splitlines()]
    assert len(calls) == 1023, len(calls)
    return sum(c["prompt"] for c in calls)


add("AiderPodKairosInput", lambda: aider_kairos_input() / 1e6, dec(1), AIDER_TAR, "Aider pod 19/11: Kairos input tokens, millions")
add("AiderPodBareInput", lambda: aider_bare_input() / 1e6, dec(1), AIDER_BARE_SERVER, "the same: bare input tokens, millions, counted by the model server")
add("AiderPodInputRatio", lambda: aider_kairos_input() / aider_bare_input(), dec(1), (AIDER_TAR, AIDER_BARE_SERVER),
    "the same: Kairos input / bare input, both counted by the model server")
add("AiderPodCachedShare", lambda: sum(r["cache_kairos"]["cache_n"] for r in aider_usage("20261119-2105")) / aider_kairos_input(), pct(0),
    AIDER_TAR, "the same: share of Kairos input read from cache")
add("AiderPodRecomputed", lambda: sum(r["cache_kairos"]["prompt_n"] for r in aider_usage("20261119-2105")) / 1e6, dec(1), AIDER_TAR,
    "the same: Kairos recomputed tokens, millions")
LB = "materiale/paper_rilascio/latex/dati/aider_polyglot_leaderboard_3012.yml"


def leaderboard() -> list[tuple[str, float]]:
    import yaml
    return [(e["model"], e["pass_rate_2"]) for e in yaml.safe_load(read(LB))]


def leaderboard_score(model: str) -> float:
    (score,) = [v for m, v in leaderboard() if m == model]
    return score


def rank(score: float) -> int:
    return 1 + sum(v > 100 * score for _, v in leaderboard())


add("LeaderboardModels", lambda: len(leaderboard()), integer, LB, "Aider Polyglot public leaderboard, fetched 30/12/2026: models")
add("LeaderboardBareRank", lambda: rank(aider_pairs(False)[0] / 225), integer, (LB,) + APS, "the same: rank of the bare score")
add("LeaderboardKairosRank", lambda: rank(aider_pairs(False)[1] / 225), integer, (LB,) + APS, "the same: rank of the Kairos score")
for _macro, _model in [("LeaderboardOne", "o1-2024-12-17 (high)"),
                       ("LeaderboardSonnetThinking", "claude-sonnet-4-20250514 (32k thinking)"),
                       ("LeaderboardSonnet", "claude-sonnet-4-20250514 (no thinking)"),
                       ("LeaderboardGptFourOne", "gpt-4.1")]:
    add(_macro, lambda m=_model: leaderboard_score(m) / 100, pct(), LB, f"the same: {_model}")
def aider_set_aside() -> tuple[int, int]:
    """The 31 Kairos exercises replayed after the pod's setup fault: (how many, how many passed on the replay)."""
    first = [json.loads(line) for line in read(AP + "kairos_set_aside.jsonl").splitlines()]
    second = {(r["lingua"], r["esercizio"]): r["tests_outcomes"] or [] for r in map(json.loads, read(AP + "kairos.jsonl").splitlines())}
    assert not any(any(r["tests_outcomes"]) for r in first)  # all of them had failed the first time
    return len(first), sum(any(second[(r["lingua"], r["esercizio"])]) for r in first)
add("AiderPodSetAside", lambda: aider_set_aside()[0], integer, (AP + "kairos_set_aside.jsonl",), "Aider pod 19/11: exercises replayed after the setup fault, engine unchanged")
add("AiderPodSetAsidePassed", lambda: aider_set_aside()[1], integer, (AP + "kairos_set_aside.jsonl", AP + "kairos.jsonl"), "the same: passed on the replay")
VPR = "materiale/rilascio_appendici/RICERCA_ALTRI_COMPITI_OPUS_2212.md"
said("VideoPublicPiPassed", VPR, r"sul braccio di riferimento, ma (\d+)/\d+ su tutti i Pi", integer, "video-processing, all public Pi attempts of Opus: passed")
said("VideoPublicPiRuns", VPR, r"sul braccio di riferimento, ma \d+/(\d+) su tutti i Pi", integer, "the same: attempts")
add("AiderReplayGained", lambda: found(A23, r"\*\*(\d+)/225 \(69,3%\)\*\*") - aider_pairs(False)[1], integer, (A23,) + APS, "exercises gained by the replay", "secondary")
add("AiderReplayPct", lambda: found(A23, r"\*\*(\d+)/225 \(69,3%\)\*\*") / 225, pct(), A23, "the replay in per cent", "secondary")
add("LeaderboardReplayRank", lambda: rank(found(A23, r"\*\*(\d+)/225 \(69,3%\)\*\*") / 225), integer, (LB, A23), "rank of the replay score on the leaderboard", "secondary")
add("LeaderboardOpusFour", lambda: leaderboard_score("claude-opus-4-20250514 (no think)") / 100, pct(), LB, "the same: claude-opus-4-20250514 (no think)")
add("AiderPodOnlyKairos", lambda: aider_pairs(False)[2], integer, APS, "Aider pod 19/11, within two tries: passed only by Kairos")
add("AiderPodOnlyBare", lambda: aider_pairs(False)[3], integer, APS, "the same: passed only by the bare model")
add("AiderPodMcNemar", lambda: mcnemar(*aider_pairs(False)[2:]), dec(4), APS, "the same: exact McNemar p")
add("AiderPodFirstBare", lambda: aider_pairs(True)[0], integer, APS, "Aider pod 19/11, first try: bare passes")
add("AiderPodFirstKairos", lambda: aider_pairs(True)[1], integer, APS, "first try: Kairos passes")
add("AiderPodFirstOnlyKairos", lambda: aider_pairs(True)[2], integer, APS, "first try: passed only by Kairos")
add("AiderPodFirstOnlyBare", lambda: aider_pairs(True)[3], integer, APS, "first try: passed only by the bare model")
add("AiderPodFirstMcNemar", lambda: mcnemar(*aider_pairs(True)[2:]), dec(4), APS, "first try: exact McNemar p")
HIST = snap("storia_motore_3012")  # frozen 30/12 from the private git history: the public repository has one commit
hist = lambda q: int({r["quantita"]: r["valore"] for r in table("storia_motore_3012")}[q])
said("AiderReplayRetried", A23, r"Rigioco 23/11 dei (\d+) rossi con segni di contesto", integer, "Aider replay of 23/11: failed exercises replayed")
add("AiderReplayCures", lambda: hist("replay_cures"), integer, HIST, "the same: fix commits between the race engine and the replay engine", "secondary")
add("EngineVersionsSince", lambda: hist("engine_versions"), integer, HIST, "engine versions released after the Aider race", "secondary")
add("EngineCommitsSince", lambda: hist("engine_commits"), integer, HIST, "commits to kairos/ and motore/ from the Aider race engine to 0.1.6", "secondary")
add("EngineFixesSince", lambda: hist("engine_fixes"), integer, HIST, "the same: fix commits", "secondary")
said("AiderReplay", A23, r"\*\*(\d+)/225 \(69,3%\)\*\*", integer, "19/11 race after replaying only its failures: never set against the bare score")


SWE, SWEB = snap("swe_attempts"), snap("swe_bare")
attempts = lambda: [r for r in table("swe_attempts") if r["outcome"] in ("VERDE", "ROSSO")]
swe_sum = lambda c: sum(int(r[c]) for r in attempts())


# The race paragraph of Part A (SweLive*). Definition:
# - every task Kairos played with a VERDE or ROSSO verdict; IMPIANTO, no verdict and smoke runs are excluded;
# - for each task only the attempts of the latest engine version that played it (runs/ = up to 0.1.2, then
#   0.1.3.dev1 < 0.1.3.dev2 < 0.1.3 < 0.1.4.dev1 < ...); reds at the 150-step cap count as reds;
# - Kairos = mean over tasks of the task's VERDE share; official bare = mean over the same tasks of its resolved share.
def version_key(v: str) -> tuple[int, ...]:
    """A dev version comes before its release: 0.1.3.dev2 < 0.1.3 < 0.1.4.dev1."""
    release, _, dev = v.partition(".dev")
    return (*map(int, release.split(".")), 0 if dev else 1, int(dev or 0))


def live_by_task() -> dict[str, float]:
    """Task -> share of VERDE among the attempts of the latest version that played it."""
    versions: dict[str, dict[str, list[bool]]] = {}
    for r in attempts():
        versions.setdefault(r["task"], {}).setdefault(r["version"], []).append(r["outcome"] == "VERDE")
    latest = {t: v[max(v, key=version_key)] for t, v in versions.items()}
    return {t: sum(v) / len(v) for t, v in latest.items()}


def live_bare() -> float:
    bare = {r["task"]: int(r["passed"]) / int(r["attempts"]) for r in table("swe_bare")}
    return sum(bare[t] for t in live_by_task()) / len(live_by_task())


add("SweLiveTasks", lambda: len(live_by_task()), integer, SWE, "SWE-rebench, running race, latest version per task: tasks")
add("SweLiveKairosPct", lambda: sum(live_by_task().values()) / len(live_by_task()), pct(), SWE, "Kairos, averaged by task, latest version per task")
add("SweLiveBarePct", live_bare, pct(), (SWEB, SWE), "official bare, averaged over the same tasks")
add("SweCacheShare", lambda: swe_sum("cache_read") / swe_sum("tokens_in"), pct(), SWE, "share of input read from cache, Kairos only")


# ---------------------------------------------------------------- 8. added for the single paper (unico/), 24/12
said("PrefixSameTail", P01, r"stesso prefisso, coda diversa, senza tools \| (\d+)%", pct(0), "apply-template probe: same prefix, other tail: reuse", 0.01)
said("PrefixWithTools", P01, r"prefisso comune, poi con tools \| (\d+)%", pct(0), "apply-template probe: common prefix, then tools: reuse", 0.01)
said("PrefixOtherSystem", P01, r"system diversi dal carattere 0\*\* \| \*\*(\d+)%", pct(0), "apply-template probe: system differs from character 0: reuse", 0.01)
said("PrefixOtherRole", P01, r"in `user` nell'altra\*\* \| \*\*(\d+)%", pct(0), "apply-template probe: same text moved from system to user: reuse", 0.01)
said("HeadChars", TURN, r"system  ([\d.]+) car", integer, "one real turn: characters of shell A")
said("HeadTools", TURN, r"TUTTI i (\d+) strumenti", integer, "one real turn: tools listed in shell A")
said("FinalTaskChars", TURN, r"COMPITO D】\(([\d.]+) car", integer, "one real turn: characters of D's task, persona included")

# ---------------------------------------------------------------- 9. answers to the Critico of 24/12 (REFERTO_CRITICO_2412_UNICO.md)
# A9: the head in tokens, from the bookmark of A in the turn of 1 October.
said("HeadTokens", TURN, r"segnalibro_a \| ([\d.]+) \|", integer, "one real turn: tokens of shell A in the cache at its bookmark")


# Framework handoff (28/12): four frameworks and Kairos replayed on one llama.cpp server, recomputed = prompt - cached.
HANDOFF = "docs/dati/framework_handoff/measurement-final-{}.json"
FRAMEWORKS = ("openai_agents", "langgraph", "agno", "autogen")


HANDOFF_NATIVE = "docs/dati/framework_handoff/measurement-native-{}.json"


def handoff(n: int, source: str = HANDOFF) -> dict:
    return json.loads(read(source.format(n)))


def recomputed(n: int, arm_name: str, source: str = HANDOFF) -> int:
    return handoff(n, source)["totals"]["arms"][arm_name]["recomputed_tokens"]


def handoff_ratios(n: int, source: str = HANDOFF) -> list[float]:
    return [recomputed(n, a, source) / recomputed(n, "kairos", source) for a in FRAMEWORKS]


def one_role_gap_per_exchange(n: int = 40) -> float:
    """Kairos minus bare agent, one role, recomputed tokens per exchange from the second on (the first fills the cache)."""
    total = {"plain_kairos": 0, "plain_bare": 0}
    for c in handoff(n)["calls"]:
        if c["arm"] in total and c["turn"] >= 2:
            usage = c["usage"]
            total[c["arm"]] += usage["prompt_tokens"] - ((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
    return (total["plain_kairos"] - total["plain_bare"]) / (n - 1)


def cliff(arm_name: str, n: int = 40) -> int:
    """First exchange after the second where a call of the arm finds nothing in the cache (the second is where roles first appear)."""
    zero = [c["turn"] for c in handoff(n)["calls"] if c["arm"] == arm_name and c["turn"] > 2
            and not (c["usage"].get("prompt_tokens_details") or {}).get("cached_tokens")]
    return min(zero) if zero else 0


for n, word in ((10, "Ten"), (40, "Forty")):
    src = HANDOFF.format(n)
    add(f"Handoff{word}Min", lambda n=n: min(handoff_ratios(n)), times(2), src, f"handoff, {n} exchanges: lowest framework/Kairos recomputed ratio")
    add(f"Handoff{word}Max", lambda n=n: max(handoff_ratios(n)), times(2), src, f"handoff, {n} exchanges: highest framework/Kairos recomputed ratio")
    add(f"Handoff{word}Bare", lambda n=n: recomputed(n, "plain_bare"), integer, src, f"handoff, {n} exchanges, one role: bare agent, recomputed tokens")
    add(f"Handoff{word}KairosOne", lambda n=n: recomputed(n, "plain_kairos"), integer, src, f"handoff, {n} exchanges, one role: Kairos, recomputed tokens")
add("HandoffNativeFortyMin", lambda: min(handoff_ratios(40, HANDOFF_NATIVE)), times(2), HANDOFF_NATIVE.format(40), "handoff, 40 exchanges, native history: lowest framework/Kairos recomputed ratio")
add("HandoffNativeFortyMax", lambda: max(handoff_ratios(40, HANDOFF_NATIVE)), times(2), HANDOFF_NATIVE.format(40), "handoff, 40 exchanges, native history: highest framework/Kairos recomputed ratio")
add("HandoffOneRoleGapPerExchange", one_role_gap_per_exchange, integer, HANDOFF.format(40), "handoff, 40 exchanges, one role: Kairos minus bare agent, recomputed tokens per exchange from the second")
add("HandoffKairosPerExchange", lambda: recomputed(40, "kairos") / 40, integer, HANDOFF.format(40), "handoff, 40 exchanges: Kairos recomputed tokens per exchange")
def cached_share(n: int, arm_name: str) -> float:
    arm = handoff(n)["totals"]["arms"][arm_name]
    return arm["cached_tokens"] / arm["prompt_tokens"]


add("HandoffKairosCachedShare", lambda: cached_share(40, "kairos"), pct(1), HANDOFF.format(40), "handoff, 40 exchanges: share of Kairos prompt tokens read from cache")
add("HandoffBareCachedShare", lambda: cached_share(40, "plain_bare"), pct(1), HANDOFF.format(40), "handoff, 40 exchanges: share of prompt tokens read from cache, one bare agent with no handoff")
add("HandoffCliffAutogen", lambda: cliff("autogen"), integer, HANDOFF.format(40), "handoff, 40 exchanges: first exchange where AutoGen loses its cache")
add("HandoffCliffSdk", lambda: cliff("openai_agents"), integer, HANDOFF.format(40), "handoff, 40 exchanges: first exchange where the OpenAI Agents SDK loses its cache")
add("HandoffCliffLanggraph", lambda: cliff("langgraph"), integer, HANDOFF.format(40), "handoff, 40 exchanges: first exchange where LangGraph loses its cache")
ONE_CACHE = "docs/dati/framework_handoff/one-cache-10.json"  # written by scripts/handoff_one_cache.py: computed, not measured


def one_cache_ratios(history: str) -> list[float]:
    tokens = json.loads(read(ONE_CACHE))["histories"][history]["recomputed_tokens"]
    return [tokens[a] / tokens["kairos"] for a in FRAMEWORKS]


for history, word in (("native", "Native"), ("final", "Equal")):
    for end, label in ((min, "Min"), (max, "Max")):
        add(f"HandoffOneCache{word}{label}", lambda h=history, e=end: e(one_cache_ratios(h)), times(2), ONE_CACHE,
            f"handoff, 10 exchanges, {history} history, server that keeps one prompt (computed): {end.__name__} framework/Kairos recomputed ratio")
for key, word in (("cache_matches", "Right"), ("calls", "Calls")):
    add(f"HandoffModel{word}", lambda k=key: json.loads(read(ONE_CACHE))["histories"]["native"]["model_check"][k], integer, ONE_CACHE,
        f"server model against the measured 10-exchange native run: {key}")
# Five users at once, native history (29/12, M290) and equal history (30/12). One user at 5 exchanges = the first five of the 10-exchange run.
USERS_FIVE = "docs/dati/framework_handoff/measurement-{}-u5-t5.json"
USERS_ONE = "docs/dati/framework_handoff/measurement-{}-10.json"
USERS_PREDICTED = "docs/dati/framework_handoff/prediction-{}-u5-t5.json"  # server model, written before the run


def users_tokens(arm_name: str, users: int, history: str) -> int:
    calls = json.loads(read((USERS_FIVE if users == 5 else USERS_ONE).format(history)))["calls"]
    return sum(c["usage"]["prompt_tokens"] - ((c["usage"].get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
               for c in calls if c["arm"] == arm_name and c["turn"] <= 5)


def users_ratios(users: int, history: str) -> list[float]:
    return [users_tokens(a, users, history) / users_tokens("kairos", users, history) for a in FRAMEWORKS]


def users_growth(arm_name: str, history: str) -> float:
    return users_tokens(arm_name, 5, history) / users_tokens(arm_name, 1, history)


def users_forecast_error(history: str) -> float:
    """Largest distance between the run and either predicted case, over Kairos and the four frameworks."""
    predicted = json.loads(read(USERS_PREDICTED.format(history)))["recomputed_tokens"]
    return max(abs(p / users_tokens(a, 5, history) - 1) for a in ("kairos", *FRAMEWORKS) for p in predicted[a].values())


for end, label in ((min, "Min"), (max, "Max")):
    add(f"HandoffNativeTen{label}", lambda e=end: e(handoff_ratios(10, HANDOFF_NATIVE)), times(2), HANDOFF_NATIVE.format(10),
        f"handoff, 10 exchanges, native history: {end.__name__} framework/Kairos recomputed ratio")
for history, prefix, words in (("native", "HandoffUsers", "native history"), ("final", "HandoffUsersFinal", "equal history")):
    one, five, predicted = (s.format(history) for s in (USERS_ONE, USERS_FIVE, USERS_PREDICTED))
    for end, label in ((min, "Min"), (max, "Max")):
        add(f"{prefix}One{label}", lambda e=end, h=history: e(users_ratios(1, h)), times(2), one,
            f"handoff, one user, first 5 exchanges, {words}: {end.__name__} framework/Kairos recomputed ratio")
        add(f"{prefix}Five{label}", lambda e=end, h=history: e(users_ratios(5, h)), times(2), five,
            f"handoff, five users, 5 exchanges, {words}: {end.__name__} framework/Kairos recomputed ratio")
        add(f"{prefix}Growth{label}", lambda e=end, h=history: e(users_growth(a, h) for a in FRAMEWORKS), times(2), (five, one),
            f"handoff, 5 exchanges, {words}, five users over one: {end.__name__} growth of the frameworks' recomputed tokens")
    add(f"{prefix}KairosGrowth", lambda h=history: users_growth("kairos", h), times(2), (five, one),
        f"handoff, 5 exchanges, {words}, five users over one: growth of Kairos's recomputed tokens")
    add(f"{prefix}ForecastError", lambda h=history: users_forecast_error(h), pct(1), (five, predicted),
        f"server model, {words}, prediction written before the five-user run: largest distance from the measured tokens, Kairos and four frameworks")


# Engine records (29/12): the 0.1.2 race read from its archived traces, and the Astra runs by role.
REPLIES, ROLES, JUDGED = snap("engine_replies"), snap("astra_roles"), snap("astra_judgements")
by_role = lambda role, col: sum(int(r[col]) for r in table("astra_roles") if r["role"] == role)
for role, word in (("dedalo", "Dedalo"), ("ciclope", "Ciclope"), ("judge", "Judge")):
    what = f"configure-git-webserver, GPT-6.3 Astra, last five Kairos runs, {role}"
    add(f"Astra{word}Prompt", lambda r=role: by_role(r, "tokens_in") / by_role(r, "calls"), integer, ROLES, f"{what}: mean prompt tokens per call")
add("AstraDedaloShare", lambda: by_role("dedalo", "cache_read") / by_role("dedalo", "tokens_in"), pct(0), ROLES,
    "configure-git-webserver, GPT-6.3 Astra, last five Kairos runs, dedalo: share of prompt read from cache")


def judged_with_fact() -> int:
    """The paper says the judge had the fact in every judgement: a run where it did not is an error, not a smaller number."""
    total, fact = (sum(int(r[c]) for r in table("astra_judgements")) for c in ("judgements", "with_fact"))
    assert fact == total, f"fact in {fact} judgements of {total}"
    return fact


add("GitSecondJudgements", judged_with_fact, integer, JUDGED,
    "configure-git-webserver, Kairos arm curato, five runs: judgements, all with the never-run command in the judge's sheet")
SHELLS_CHECK = "materiale/paper_rilascio/fonti/gusci_015dev1_3012.md"
said("ShellTests", SHELLS_CHECK, r"(\d+) passed", integer, "shell unit test on engine 0.1.5.dev1: tests passed")
add("ShellTraceCalls", lambda: sum(map(int, re.findall(r"(?m)^ok .*: (\d+) chiamate$", read(SHELLS_CHECK)))), integer, SHELLS_CHECK,
    "trace checker on engine 0.1.4: model calls read, no rule broken", "secondary")


PAPER = "".join(f.read_text() for f in sorted(LATEX.glob("unico*/*.tex")))
NUMBERS[:] = [n for n in NUMBERS if re.search(rf"\\{n.name}(?![A-Za-z])", PAPER)]  # a loop may define a number the paper does not use


# ---------------------------------------------------------------- output
def digest(source: str) -> str:
    if source.endswith(".zst"):  # binary archive: hash the bytes
        return hashlib.sha256(locate(source).read_bytes()).hexdigest()[:12]
    return hashlib.sha256(read(source).encode()).hexdigest()[:12]


def compute() -> tuple[list[dict], list[str]]:
    done, failed = [], []
    for n in NUMBERS:
        try:
            v = n.value()
            done.append({"name": n.name, "value": v, "tex": n.fmt(v), "kind": n.kind, "what": n.what, "sources": {s: digest(s) for s in n.sources}})
        except (OSError, ValueError, KeyError, StopIteration, AssertionError, ZeroDivisionError, subprocess.CalledProcessError) as exc:
            failed.append(f"\\{n.name}: {n.what}: {type(exc).__name__} {exc}")
    return done, failed


def tex(done: list[dict], failed: list[str]) -> str:
    lines = ["% Generated by scripts/build_numeri.py. Do not edit by hand.",
             "% \\secondary{} marks a number read from a report or transcript, not computed from raw data.", ""]
    for d in done:
        body = d["tex"] if d["kind"] == "primary" else f"\\secondary{{{d['tex']}}}"
        lines += [f"% {d['what']} [{'; '.join(d['sources'])}]", f"\\newcommand{{\\{d['name']}}}{{{body}}}"]
    for f in failed:
        name = f.split(":")[0]
        lines += [f"% SOURCE NOT READABLE {f}".replace("\n", " "), f"\\newcommand{{{name}}}{{\\missingnumber{{{name[1:]}}}}}"]
    return "\n".join(lines) + "\n"


def italian(tex_text: str) -> str:
    """The same macros with Italian separators (1.618; 25,91): only the bodies of \\newcommand, never versions like 0.1.6."""
    def number(m: re.Match) -> str:
        n = m.group(0)
        if n.count(".") > 1 and "," not in n:  # a version, not a number
            return n
        return n.translate(str.maketrans(".,", ",."))
    def body(m: re.Match) -> str:
        return m.group(1) + re.sub(r"\d[\d.,]*\d", number, m.group(2)) + "}"
    return re.sub(r"^(\\newcommand\{\\\w+\}\{)(.*)\}$", body, tex_text, flags=re.M)


def main(argv: list[str]) -> int:
    done, failed = compute()
    files = {
        LATEX / "shared/numeri.tex": tex(done, failed),
        LATEX / "shared/numeri_it.tex": italian(tex(done, failed)),
        LATEX / "shared/numeri.json": json.dumps(done, indent=1, ensure_ascii=False) + "\n",
    }
    if "--check" in argv:
        stale = [p.name for p, t in files.items() if not p.exists() or p.read_text() != t]
        print("stale: " + ", ".join(stale) if stale else "up to date")
        return 1 if stale else 0
    for p, t in files.items():
        p.write_text(t)
    print(f"{len(done)} numbers ({sum(d['kind'] == 'secondary' for d in done)} secondary), {len(failed)} not readable")
    for f in failed:
        print("  " + f, file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
