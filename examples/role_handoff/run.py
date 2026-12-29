"""Four roles hand one conversation over to each other: role prompt at the top, or last?

Arm `top`: the acting role's own system prompt comes first, then the material.
Arm `kairos`: a fixed head comes first, then the material, and the acting role's prompt last.
The engine builds the turn once; both arms send the same pieces in a different order.
The answers of the roles are scripted, so both arms always carry the same conversation.
"""
from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common  # noqa: E402
from scripted_chat import conversation  # noqa: E402

ARMS = ("top", "kairos")
ROLES = {
    "router": (
        "You are the router of a small team. Read the conversation and the new request and decide who works "
        "on it. You never do the work and never answer the user. Send the request to the worker whenever it "
        "needs facts, a calculation, a comparison, a plan or a text. Keep the user's own words for names, "
        "numbers, dates and limits, because the worker sees your line first. If the request changes something "
        "agreed earlier in the conversation, say what changes. One line is enough."),
    "worker": (
        "You are the worker of a small team. You do the part you have been handed and nothing else. Work from "
        "the conversation and the request; when a number is needed, show how you got it in one short line. "
        "Write facts and results, not advice. If something is missing, name exactly what is missing instead of "
        "guessing. Do not greet, do not summarise the request, do not talk to the user. Put the result first, "
        "then the reasons. When you have finished, hand your result to the reviewer."),
    "reviewer": (
        "You are the reviewer of a small team. You check the worker's result against the request and against "
        "what was already agreed in the conversation. Look for wrong numbers, limits that were ignored, parts "
        "of the request left out and claims without a source. List each problem in one line with its fix. If "
        "there is none, say that the result can go out as it is. Do not rewrite the result and do not add new "
        "content of your own."),
    "writer": (
        "You are the writer of a small team, the only one the user hears. Turn the reviewed result into the "
        "answer. Use plain words and short sentences, keep every number and name as they are, and answer the "
        "question in the first sentence. Do not mention the router, the worker, the reviewer or how the answer "
        "was made. Apply the reviewer's fixes silently. Stop when the question is answered."),
}


def build_calls(script: list[dict[str, str]]) -> list[dict]:
    """Let the engine compose every call of the conversation and lay each one out in both arms."""
    common.isolate_engine()
    from kairos.core import context, gusci, llm
    from kairos.core.router_engine import esegui_turno
    from kairos.extensions.channels.openai_api import _history

    as_messages = SimpleNamespace(kairos_gusci_in_messaggi=True)  # how the engine marks a local server
    prompts = {"router": ROLES["router"], "writer": ROLES["writer"],
               **{name: gusci.cappello_daimon(name, ROLES[name]).strip() for name in ("worker", "reviewer")}}
    phases = {"orientamento": "router", "C:worker": "worker", "C:reviewer": "reviewer", "D": "writer"}
    calls: list[dict] = []
    past: list[dict] = []
    for turn, step in enumerate(script, 1):
        def execute(system: str, instruction: str, phase: str) -> str:
            role = phases[phase]
            if not instruction.startswith(prompts[role]):
                raise RuntimeError(f"this engine version no longer puts the prompt of {role} first in its task")
            handed = instruction[len(prompts[role]):].strip()
            shells = [piece.strip() for piece in system.split(llm.SEPARATORE_GUSCI) if piece.strip()][1:]
            head, material = llm.gusci_in_messaggi(as_messages, system)
            calls.append({"turn": turn, "role": role, "messages": {
                "top": [{"role": "system", "content": prompts[role]},
                        *({"role": "user", "content": shell} for shell in shells),
                        {"role": "user", "content": handed}],
                "kairos": [{"role": "system", "content": head},
                           *({"role": "user", "content": message.content} for message in material or []),
                           {"role": "user", "content": instruction}]}})
            return step[role]

        esegui_turno(
            guscio_a=context.DOVE_SONO_LE_ISTRUZIONI, contesto="", coda_volatile="",
            storia_recente=_history(past), richiesta=step["request"], prompt_empatico="", sovracontesto="",
            cappello_c=prompts["router"], cappello_d=prompts["writer"], carattere_d="", esecutore=execute,
            daimon_disponibili={name: prompts[name] for name in ("worker", "reviewer")}, daimon_eredita_ab=True)
        past += [{"role": "user", "content": step["request"]}, {"role": "assistant", "content": step["writer"]}]
    if [call["role"] for call in calls] != list(ROLES) * len(script):
        raise RuntimeError("this engine version did not play the four roles once per turn, in order")
    return calls


def compute(records: list[dict]) -> dict:
    arms = {arm: common.totals([record for record in records if record["arm"] == arm])
            for arm in ARMS if any(record["arm"] == arm for record in records)}
    ratios = None
    if len(arms) == 2 and arms["top"]["calls"] == arms["kairos"]["calls"]:
        ratios = {key: common.ratio(arms["top"][key], arms["kairos"][key])
                  for key in ("prompt_tokens", "recomputed_tokens", "prompt_ms", "wall_s", "cost")}
    return {"arms": arms, "ratio_top_over_kairos": ratios}


def report(computed: dict) -> list[str]:
    ratios = computed["ratio_top_over_kairos"] or {}
    lines = [f"{'':26}" + "".join(f"{arm:>14}" for arm in computed["arms"]) + f"{'top/kairos':>14}"]
    for label, key, spec in (("prompt tokens", "prompt_tokens", ","), ("from cache", "cached_tokens", ","),
                             ("recomputed", "recomputed_tokens", ","), ("prompt time (ms, server)", "prompt_ms", ",.0f"),
                             ("wall time (s)", "wall_s", ",.1f"), ("cost (USD)", "cost", ".6f")):
        lines.append(f"{label:26}" + "".join(f"{common.show(total[key], spec):>14}" for total in computed["arms"].values())
                     + f"{common.show(ratios.get(key), '.2f'):>14}")
    for arm, total in computed["arms"].items():
        lines += common.warnings(arm, total)
    return lines


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    parser = common.parser(__doc__, "role_handoff.json")
    parser.add_argument("--turns", type=int, default=30)
    parser.add_argument("--max-tokens", type=int, default=16, help="output of each call; the answer is not used")
    args = parser.parse_args(argv)
    key = common.read_key(parser, args, args.api_key_env)
    try:
        script = conversation(args.turns)
    except ValueError as exc:
        parser.error(str(exc))
    calls = build_calls(script)
    # A provider may still hold the prompts of an earlier run: a tag in front makes every run start cold.
    tag = secrets.token_hex(4)
    records: list[dict] = []
    error = None
    with httpx.Client(transport=common.fake_transport() if args.dry_run else transport, timeout=1800) as client:
        try:
            for arm in ARMS:
                for call in calls:
                    head, *rest = call["messages"][arm]
                    messages = [{**head, "content": f"[run {tag}-{arm}]\n{head['content']}"}, *rest]
                    label = f"{arm} turn {call['turn']} {call['role']}"
                    record, answer = common.post_chat(
                        client, args.base_url, key,
                        common.request_body(args.base_url, args.model, messages, args.max_tokens,
                                            temperature=0, extra=args.extra_body), label)
                    records.append({"arm": arm, "turn": call["turn"], "role": call["role"],
                                    "characters": sum(len(message["content"]) for message in messages),
                                    **record, "answer": answer})
                    if call["role"] == "writer":
                        print(f"{arm} {call['turn']}/{args.turns}", file=sys.stderr)
        except (httpx.HTTPError, RuntimeError) as exc:
            error = f"{type(exc).__name__}: {exc}"
    computed = compute(records)
    common.write_artefact(args.output, proof="role_handoff", args=args, argv=argv, calls=records,
                          computed=computed, error=error, turns=args.turns, max_tokens=args.max_tokens, run_tag=tag)
    return common.finish(args, report(computed), error)


if __name__ == "__main__":
    sys.exit(main())
