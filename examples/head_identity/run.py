"""Check on the installed engine that the head of the prompt never changes. No model is called.

1. The engine's own layout tests (tests/test_shell_shape_unit.py).
2. Three turns of three different clients through the running engine, with a scripted model:
   the layout rules on the traces, and the head as it left the engine, byte by byte.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ElementTree
from itertools import pairwise
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import client_turn  # noqa: E402
import common  # noqa: E402
import trace_rules  # noqa: E402
from engine_process import Engine, Recorder  # noqa: E402

LAYOUT_TESTS = common.ENGINE_DIR / "tests" / "test_shell_shape_unit.py"
TURNS = ({}, {"request": "Which product has the most units in total? Use read_file on north.csv, south.csv "
                         "and harbour.csv."},
         {"tools": client_turn.DELIVERY_TOOLS, "instructions": client_turn.DELIVERY_INSTRUCTIONS})


def layout_tests(path: Path = LAYOUT_TESTS) -> dict:
    """Run the layout tests with pytest and list each one with its outcome."""
    with tempfile.TemporaryDirectory(prefix="kairos-proof-", ignore_cleanup_errors=True) as folder:
        report = Path(folder) / "report.xml"
        done = subprocess.run(
            [sys.executable, "-m", "pytest", "-o", "addopts=", "-q", str(path), f"--junitxml={report}"],
            cwd=common.ENGINE_DIR, capture_output=True, text=True,
            env={**{name: value for name, value in os.environ.items() if not name.startswith("KAIROS_")},
                 "KAIROS_USO": "modello", "KAIROS_PROJECT_DIR": folder, "KAIROS_DATA_DIR": folder})
        if not report.exists():
            return {"passed": False, "tests": [], "output": (done.stdout + done.stderr)[-1500:]}
        tests = [{"name": case.get("name"),
                  "outcome": next((child.tag for child in case if child.tag in ("failure", "error", "skipped")), "passed")}
                 for case in ElementTree.parse(report).iter("testcase")]
    return {"passed": done.returncode == 0 and bool(tests), "tests": tests,
            "output": "" if done.returncode == 0 else done.stdout[-1500:]}


def heads_sent(turns: list[list[dict]], start: str, separate: dict[str, str]) -> dict:
    """The system message and tool list of every request, byte by byte; tools are compared within a turn.

    `start` is how the engine's head begins. `separate` maps the fixed prompt of each call that is
    meant to leave without the head to its name. Any other call without it is a failure.
    """
    systems, lengths = set(), set()
    tools: list[set[str]] = []
    count = number = 0
    without = []
    for turn, calls in enumerate(turns, 1):
        tools.append(set())
        for call in calls:
            number += 1
            first = call["messages"][0] if call["messages"] else {}
            text = str(first.get("content") or "")
            if first.get("role") == "system" and text.startswith(start):
                count += 1
                lengths.add(len(text))
                systems.add(hashlib.sha256(text.encode()).hexdigest())
                tools[-1].add(hashlib.sha256(json.dumps(call["tools"], ensure_ascii=False).encode()).hexdigest())
                continue
            name = next((name for prompt, name in separate.items()
                         if any(prompt in str(message.get("content")) for message in call["messages"])), None)
            without.append({"call": number, "turn": turn, "name": name, "tools": len(call["tools"]),
                            "starts_with": " ".join(text.split())[:60]})
    return {"passed": count > 1 and len(systems) == 1 and all(len(kinds) == 1 for kinds in tools)
            and all(call["name"] for call in without),
            "calls_with_the_head": count, "calls_without_it": without, "system_sha256": sorted(systems),
            "tools_sha256": [sorted(kinds) for kinds in tools], "characters": sorted(lengths)}


def main(argv: list[str] | None = None) -> int:
    parser = common.parser(__doc__, "head_identity.json", model_required=False)
    args = parser.parse_args(argv)
    # Accepted so that every proof takes the same options; nothing here calls a model.
    args.model, args.base_url, args.api_key_env, args.dry_run = None, "", "", False
    common.isolate_engine()
    from kairos.core import context
    from kairos.extensions.channels.openai_engine import _TERMINAL_DECISION
    from kairos.extensions.daimones.core.demiurgo.demiurgo_giudice import PROMPT

    # The judge's field list grows when nothing was written: the line closing it is the fixed one.
    separate = {PROMPT.split("\n\n")[0].splitlines()[-1]: "judge of finished work",
                _TERMINAL_DECISION: "choice of the delivery command"}
    tests = layout_tests()
    error, rules, sent, calls = None, None, None, []
    ends = [0]
    with Recorder("http://scripted.invalid/v1", "scripted",
                  transport=common.fake_transport(client_turn.scripted_model)) as recorder:
        try:
            with Engine(recorder.url, "scripted") as engine:
                for turn in TURNS:
                    client_turn.play(engine.url, engine.key, engine.model, **turn)
                    ends.append(len(recorder.calls))
                rules = trace_rules.check([trace_rules.read_trace(path)
                                           for path in sorted(engine.traces.rglob("*.jsonl"))])
            sent = heads_sent([recorder.calls[first:last] for first, last in pairwise(ends)],
                              context.DOVE_SONO_LE_ISTRUZIONI, separate)
        except Exception as exc:  # the report must say which part could not run
            error = f"{type(exc).__name__}: {exc}"
        calls = [{"status": call["status"], "messages": len(call["messages"]), "tools": len(call["tools"])}
                 for call in recorder.calls]
    computed = {"passed": bool(tests["passed"] and rules and rules["passed"] and sent and sent["passed"] and not error),
                "layout_tests": tests, "trace_rules": rules, "head_as_sent": sent}
    common.write_artefact(args.output, proof="head_identity", args=args, argv=argv, calls=calls, computed=computed,
                          error=error, model_called=False)

    lines = [f"Layout tests of the engine: {'pass' if tests['passed'] else 'FAIL'}"]
    lines += [f"  {'pass' if test['outcome'] == 'passed' else test['outcome']:13} {test['name']}" for test in tests["tests"]]
    lines += [tests["output"]] if tests["output"] else []
    lines += trace_rules.report(rules) if rules else ["Trace rules: NOT RUN"]
    if sent:
        lines.append(f"Head as sent to the model server: {'pass' if sent['passed'] else 'FAIL'}")
        lines.append(f"  {sent['calls_with_the_head']} calls carry it, with {len(sent['system_sha256'])} version(s) of the "
                     f"system message and at most {max(map(len, sent['tools_sha256']))} of the tool list per turn; "
                     f"{len(sent['calls_without_it'])} do not:")
        lines += [f"    turn {call['turn']}, call {call['call']}: "
                  + (call["name"] or f"FAIL, not a known separate call: «{call['starts_with']}»")
                  + f" ({call['tools']} tools)" for call in sent["calls_without_it"]]
        if len(sent["characters"]) > 1:
            lines.append(f"  The system message has lengths {sent['characters']}.")
    lines.append(f"RESULT: {'pass' if computed['passed'] else 'FAIL'}")
    return common.finish(args, lines, error) or (0 if computed["passed"] else 1)


if __name__ == "__main__":
    sys.exit(main())
