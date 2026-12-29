"""Play one real turn through the engine and show, call by call, what was new in the prompt.

The script starts the installed engine by itself, with a recorder between it and the model
server. The token counters are the server's own; the text comparison tells which messages of
a prompt no earlier call of the turn had already sent.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "head_identity"))
import client_turn  # noqa: E402
import common  # noqa: E402
import trace_rules  # noqa: E402
from engine_process import Engine, Recorder  # noqa: E402

PHASES = {"segnalibro_a": "head warm-up", "terminal_contract": "client contract", "orientamento": "router",
          "C:demiurgo": "planner", "C:dedalo": "worker", "D": "writer", "chiusura": "closing", "ciclope": "watcher"}


def phases(traces: Path, calls: int) -> list[str | None]:
    """The engine's own name for each model call, when its trace lists exactly these calls."""
    names = [event.get("fase") for path in sorted(traces.rglob("*.jsonl"))
             for event in map(json.loads, filter(str.strip, path.read_text(encoding="utf-8").splitlines()))
             if event.get("tipo") == "inferenza"]
    if len(names) != calls:
        return [None] * calls
    return [PHASES.get(name, name) for name in names]


def describe(calls: list[dict]) -> list[dict]:
    """Replace the prompts with what changed: messages already sent as a prefix, and the new ones."""
    sent: list[tuple[str, list[str]]] = []
    records = []
    for call in calls:
        tools = json.dumps(call["tools"], ensure_ascii=False)
        texts = [json.dumps(message, ensure_ascii=False, sort_keys=True) for message in call["messages"]]
        shared = 0
        for earlier_tools, earlier in sent:
            if earlier_tools != tools:  # the tool list comes before the messages: nothing after it is shared
                continue
            same = 0
            while same < min(len(texts), len(earlier)) and texts[same] == earlier[same]:
                same += 1
            shared = max(shared, same)
        sent.append((tools, texts))
        records.append({
            **{key: value for key, value in call.items() if key not in ("messages", "tools", "answer")},
            "tools_declared": len(call["tools"]), "messages": len(texts), "messages_already_sent": shared,
            "new_messages": [{"role": message["role"], "characters": len(str(message.get("content") or "")),
                              "starts_with": str(message.get("content") or "")[:120]}
                             for message in call["messages"][shared:]]})
    return records


def report(records: list[dict], computed: dict) -> list[str]:
    lines = [f"{'call':>4}  {'phase':16}{'prompt':>9}{'cached':>9}{'new':>9}{'ms':>9}  messages new/all"]
    for number, record in enumerate(records, 1):
        usage, timings = record["usage"] or {}, record["timings"] or {}
        lines.append(f"{number:>4}  {record['phase'] or '?':16}{common.show(usage.get('prompt_tokens')):>9}"
                     f"{common.show(common.cached_tokens(record)):>9}{common.recomputed_tokens(record):>9,}"
                     f"{common.show(timings.get('prompt_ms'), ',.0f'):>9}  "
                     f"{len(record['new_messages'])}/{record['messages']}")
        for message in record["new_messages"][-3:]:
            start = message["starts_with"].replace("[MATERIAL — not a request: the task is at the bottom]", "[material]")
            lines.append(f"{'':8}+ {message['role']}, {message['characters']:,} characters: "
                         f"{' '.join(start.split())[:70]}")
    turn = computed["turn"]
    lines += ["", f"Whole turn: {turn['calls']} calls, {turn['prompt_tokens']:,} prompt tokens, "
                  f"{turn['cached_tokens']:,} from cache, {turn['recomputed_tokens']:,} processed "
                  f"({common.show(computed['share_recomputed'], '.1%')}).",
              f"Answer checked by code: {'right' if computed['answer_correct'] else 'WRONG'}. "
              f"Files read by the client: {computed['files_read']}.",
              f"Layout rules on this trace: {'pass' if computed['layout_rules_passed'] else 'FAIL'}."]
    return lines + common.warnings("turn", turn)


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    parser = common.parser(__doc__, "turn_replay.json")
    parser.add_argument("--context-tokens", type=int, default=32768, help="context size of the model server")
    args = parser.parse_args(argv)
    key = common.read_key(parser, args, args.api_key_env)
    if args.dry_run:
        transport = common.fake_transport(client_turn.scripted_model)
    error, turn, rules = None, {"answer": "", "rounds": []}, None
    names: list[str | None] = []
    with Recorder(args.base_url, args.model, key, extra=args.extra_body, transport=transport) as recorder:
        try:
            with Engine(recorder.url, args.model, KAIROS_ROUTER_TETTO_TOKEN=str(args.context_tokens)) as engine:
                try:
                    turn = client_turn.play(engine.url, engine.key, engine.model)
                finally:
                    names = phases(engine.traces, len(recorder.calls))
                    rules = trace_rules.check([trace_rules.read_trace(path)
                                               for path in sorted(engine.traces.rglob("*.jsonl"))])
        except (httpx.HTTPError, RuntimeError) as exc:
            error = f"{type(exc).__name__}: {exc}"
        calls = list(recorder.calls)
    failed = [call for call in calls if call["status"] != 200]
    if failed:
        error = error or f"{len(failed)} model calls failed, first: {str(failed[0]['error'])[:300]}"
    records = [{"phase": name, **record}
               for name, record in zip(names or [None] * len(calls), describe(calls), strict=True)]
    total = common.totals(records)
    files_read = sum(call["name"] == "read_file" for step in turn["rounds"] for call in step["tool_calls"])
    computed = {"turn": total, "share_recomputed": common.ratio(total["recomputed_tokens"], total["prompt_tokens"]),
                "answer_correct": client_turn.totals_reported(turn["answer"]), "files_read": files_read,
                "layout_rules_passed": bool(rules and rules["passed"])}
    if not error and not files_read:
        error = "the engine answered without calling any tool: this is not a multi-call turn"
    common.write_artefact(args.output, proof="turn_replay", args=args, argv=argv, calls=records, computed=computed,
                          error=error, request=client_turn.REQUEST, answer=turn["answer"], client_rounds=turn["rounds"],
                          layout_rules=rules, context_tokens=args.context_tokens)
    return common.finish(args, report(records, computed), error)


if __name__ == "__main__":
    sys.exit(main())
