"""Check the prompt-layout rules on the traces the engine writes (KAIROS_TRACCIA_GUSCI=1).

A trace holds one line per model call with the shells of its prompt: A (fixed head), B (who is
writing), B1 (past exchanges), RICHIESTA (the request), C (results so far). The task comes after them.

    uv run python examples/head_identity/trace_rules.py TRACE.jsonl [...]
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

RULES = {
    "R1": "the assistant's identity and voice are only in the final task, never in shells A, B, B1 or C",
    "R2": "shell B holds facts about who is writing, no instructions",
    "R3": "shell A is byte-identical in every call",
    "R4": "every call that carries shell A declares the same tools",
    "R5": "shell A and the request never change during a turn",
    "R7": "shell C holds results, not the prompts of the roles that produced them",
    "R10": "past exchanges do not change during a turn",
}
IDENTITY = re.compile(r"\bKairos\b|Current tone \(knobs\)|Your profile for this person")
INSTRUCTION_IN_B = re.compile(r"^\s*(?:You are |Answer |Speak |Use a tone)", re.MULTILINE)
ROLE_PROMPT = re.compile(r"You cannot operate outside these boundaries|^Your tools: |^NOW you are «", re.MULTILINE)


def read_trace(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [event for event in map(json.loads, filter(str.strip, lines)) if event.get("tipo") == "chiamata"]


def _without_paths(text: str) -> str:
    """A folder called Kairos is not an identity."""
    return " ".join(word for word in text.split() if "/" not in word and "\\" not in word)


def check(turns: list[list[dict]]) -> dict:
    """Apply every rule to the calls of one or more turns. Calls without shell A are counted, not judged."""
    violations: list[dict] = []
    checked = dict.fromkeys(RULES, 0)
    heads: set[str] = set()
    outside: list[str] = []

    def rule(name: str, holds: bool, where: str) -> None:
        checked[name] += 1
        if not holds:
            violations.append({"rule": name, "where": where})

    for number, calls in enumerate(turns, 1):
        before: dict[str, str] = {}
        tools: set[str] = set()
        for position, call in enumerate(calls, 1):
            shells = {shell["nome"]: shell["testo"] for shell in call.get("gusci") or []}
            where = f"turn {number}, call {position} ({call.get('fase') or '?'})"
            if "A" not in shells:
                outside.append(where)
                continue
            for name, text in shells.items():
                if name in ("A", "B", "B1") or name.startswith("C"):
                    rule("R1", not IDENTITY.search(_without_paths(text)), f"{where}, shell {name}")
                if name.startswith("C"):
                    rule("R7", not ROLE_PROMPT.search(text), f"{where}, shell {name}")
            rule("R2", not INSTRUCTION_IN_B.search(shells.get("B", "")), where)
            heads.add(hashlib.sha256(shells["A"].encode()).hexdigest())
            rule("R3", len(heads) == 1, where)
            tools.add(call.get("testa_firma") or "")
            rule("R4", len(tools) == 1, where)
            for name in ("A", "RICHIESTA"):
                if name in before:
                    rule("R5", shells.get(name) == before[name], f"{where}, shell {name}")
            # A turn may reload its history once, together with B; with B unchanged it must not move.
            if before and shells.get("B") == before.get("B"):
                rule("R10", shells.get("B1") == before.get("B1"), where)
            before = shells
    return {"rules": {name: {"meaning": meaning, "checks": checked[name],
                             "violations": [v["where"] for v in violations if v["rule"] == name]}
                      for name, meaning in RULES.items()},
            "turns": len(turns), "calls": sum(map(len, turns)), "calls_without_shell_a": outside,
            "head_sha256": sorted(heads), "passed": not violations and bool(heads)}


def report(result: dict) -> list[str]:
    lines = [f"Trace rules on {result['turns']} turns, {result['calls']} calls:"]
    for name, rule in result["rules"].items():
        state = "FAIL" if rule["violations"] else "pass" if rule["checks"] else "not exercised"
        lines.append(f"  {state:13} {name:4}{rule['meaning']} ({rule['checks']} checks)")
        lines += [f"                    {where}" for where in rule["violations"][:5]]
    if result["calls_without_shell_a"]:
        lines.append(f"  {len(result['calls_without_shell_a'])} calls have no shell A and are outside these rules: "
                     + "; ".join(result["calls_without_shell_a"]) + ".")
    if not result["head_sha256"]:
        lines.append("  FAIL: no call carried shell A, so nothing was checked.")
    return lines


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    outcome = check([read_trace(Path(name)) for name in sys.argv[1:]])
    print("\n".join(report(outcome)))
    sys.exit(0 if outcome["passed"] else 1)
