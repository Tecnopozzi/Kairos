"""One conversation sent twice: a line that changes at every turn, at the top or at the bottom?

Arm `fixed`: the engine's prompt, with the current time as the very last line.
Arm `changing`: the same prompt with that line moved to the very first place.
Both arms carry the same characters, so a server that forgets everything charges them the same.
"""
from __future__ import annotations

import secrets
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common  # noqa: E402
from scripted_chat import conversation  # noqa: E402

ARMS = ("changing", "fixed")
START = datetime(2026, 1, 12, 9, 0, 7)  # an invented clock: every run sends the same lines
TASK = "Answer the last request of the user in plain words, using the conversation above."


def clock(turn: int, change_every: int = 1) -> str:
    """The line that changes: each request comes 97 seconds after the previous one."""
    step = (turn - 1) // change_every * change_every
    return f"Current time: {START + timedelta(seconds=97 * step):%Y-%m-%d %H:%M:%S}."


def build_calls(script: list[dict[str, str]], change_every: int = 1) -> list[dict]:
    """Let the engine compose one call per turn, then place the clock line for each arm."""
    common.isolate_engine()
    from kairos.core import context, llm
    from kairos.core.router_engine import esegui_turno
    from kairos.extensions.channels.openai_api import _history

    as_messages = SimpleNamespace(kairos_gusci_in_messaggi=True)  # how the engine marks a local server
    calls: list[dict] = []
    past: list[dict] = []
    for turn, step in enumerate(script, 1):
        line = clock(turn, change_every)

        def execute(system: str, instruction: str, phase: str) -> str:
            head, material = llm.gusci_in_messaggi(as_messages, system)
            shells = [{"role": "user", "content": message.content} for message in material or []]
            calls.append({"turn": turn, "messages": {
                "fixed": [{"role": "system", "content": head}, *shells,
                          {"role": "user", "content": f"{instruction}\n\n{line}"}],
                "changing": [{"role": "system", "content": f"{line}\n\n{head}"}, *shells,
                             {"role": "user", "content": instruction}]}})
            return step["writer"]

        esegui_turno(
            guscio_a=context.DOVE_SONO_LE_ISTRUZIONI, contesto="", coda_volatile="", storia_recente=_history(past),
            richiesta=step["request"], prompt_empatico="", sovracontesto="", cappello_c="", cappello_d="",
            carattere_d="", esecutore=execute, daimon_disponibili={}, salta_orientamento=True, istruzione_finale=TASK)
        past += [{"role": "user", "content": step["request"]}, {"role": "assistant", "content": step["writer"]}]
    # One call per turn, and one more message per past exchange: nothing was dropped along the way.
    if [call["turn"] for call in calls] != list(range(1, len(script) + 1)) or len(
            {len(call["messages"]["fixed"]) - call["turn"] for call in calls}) != 1:
        raise RuntimeError("this engine version did not put the whole conversation in one call per turn")
    return calls


def compute(records: list[dict]) -> dict:
    arms = {arm: common.totals([record for record in records if record["arm"] == arm])
            for arm in ARMS if any(record["arm"] == arm for record in records)}
    ratios = None
    if len(arms) == 2 and arms["changing"]["calls"] == arms["fixed"]["calls"]:
        ratios = {key: common.ratio(arms["changing"][key], arms["fixed"][key])
                  for key in ("prompt_tokens", "recomputed_tokens", "prompt_ms", "wall_s", "cost")}
    return {"arms": arms, "ratio_changing_over_fixed": ratios}


def report(computed: dict) -> list[str]:
    ratios = computed["ratio_changing_over_fixed"] or {}
    lines = [f"{'':26}" + "".join(f"{arm:>14}" for arm in computed["arms"]) + f"{'changing/fixed':>16}"]
    for label, key, spec in (("prompt tokens", "prompt_tokens", ","), ("from cache", "cached_tokens", ","),
                             ("recomputed", "recomputed_tokens", ","), ("prompt time (ms, server)", "prompt_ms", ",.0f"),
                             ("wall time (s)", "wall_s", ",.1f"), ("cost (USD)", "cost", ".6f")):
        lines.append(f"{label:26}" + "".join(f"{common.show(total[key], spec):>14}" for total in computed["arms"].values())
                     + f"{common.show(ratios.get(key), '.2f'):>16}")
    for arm, total in computed["arms"].items():
        lines += common.warnings(arm, total)
    return lines


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    parser = common.parser(__doc__, "head_fixed_vs_changing.json")
    parser.add_argument("--turns", type=int, default=30)
    parser.add_argument("--change-every", type=int, default=1, metavar="N",
                        help="the line changes every N turns (a date instead of a clock changes rarely)")
    parser.add_argument("--max-tokens", type=int, default=16, help="output of each call; the answer is not used")
    args = parser.parse_args(argv)
    if args.change_every < 1:
        parser.error("--change-every must be positive")
    key = common.read_key(parser, args, args.api_key_env)
    try:
        script = conversation(args.turns)
    except ValueError as exc:
        parser.error(str(exc))
    calls = build_calls(script, args.change_every)
    # A provider may still hold the prompts of an earlier run: a tag in front makes both arms start cold.
    tag = secrets.token_hex(4)
    records: list[dict] = []
    error = None
    with httpx.Client(transport=common.fake_transport() if args.dry_run else transport, timeout=1800) as client:
        try:
            for arm in ARMS:
                for call in calls:
                    head, *rest = call["messages"][arm]
                    messages = [{**head, "content": f"[run {tag}-{arm[0]}]\n{head['content']}"}, *rest]
                    record, answer = common.post_chat(
                        client, args.base_url, key,
                        common.request_body(args.base_url, args.model, messages, args.max_tokens,
                                            temperature=0, extra=args.extra_body), f"{arm} turn {call['turn']}")
                    records.append({"arm": arm, "turn": call["turn"],
                                    "characters": sum(len(message["content"]) for message in messages),
                                    **record, "answer": answer})
                print(f"{arm}: {args.turns} turns done", file=sys.stderr)
        except (httpx.HTTPError, RuntimeError) as exc:
            error = f"{type(exc).__name__}: {exc}"
    computed = compute(records)
    common.write_artefact(args.output, proof="head_fixed_vs_changing", args=args, argv=argv, calls=records,
                          computed=computed, error=error, turns=args.turns, change_every=args.change_every,
                          max_tokens=args.max_tokens, run_tag=tag)
    return common.finish(args, report(computed), error)


if __name__ == "__main__":
    sys.exit(main())
