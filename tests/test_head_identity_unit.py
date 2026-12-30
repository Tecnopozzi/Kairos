"""examples/head_identity: every rule turns red on the trace that breaks it, and the installed engine passes."""
import copy
import json

import pytest

from example_modules import load

proof = load("head_identity/run.py")
rules = proof.trace_rules


def _call(phase, results="", **shells):
    parts = {"A": "HEAD", "B": "## Who is writing\nClient.", "B1": "old exchange", "RICHIESTA": "do it", **shells}
    if results:
        parts["C"] = results
    return {"tipo": "chiamata", "fase": phase, "testa_firma": "tools-1",
            "gusci": [{"nome": name, "testo": text} for name, text in parts.items()]}


GOOD = [_call("orientamento"), _call("C:worker", "log"), _call("D", "log\n[worker] three rows"),
        {"tipo": "chiamata", "fase": "closing", "gusci": None}]


def _broken(position, **changes):
    calls = copy.deepcopy(GOOD)
    calls[position] = {**_call("D", "log"), **changes} if "testa_firma" in changes else _call("D", **changes)
    return calls


def test_a_good_trace_passes_and_every_rule_is_exercised():
    result = rules.check([GOOD, GOOD])
    assert result["passed"] and all(rule["checks"] for rule in result["rules"].values())
    assert (result["calls"], len(result["calls_without_shell_a"]), len(result["head_sha256"])) == (8, 2, 1)
    # Three calls with a head per turn; two of them hold results.
    assert result["rules"]["R3"]["checks"] == 6 and result["rules"]["R7"]["checks"] == 4


@pytest.mark.parametrize("rule, calls", [
    ("R1", _broken(2, results="[worker] I am Kairos")),
    ("R1", _broken(2, B="Current tone (knobs): dry")),
    ("R2", _broken(1, B="You are helpful")),
    ("R3", _broken(1, A="HEAD changed")),
    ("R4", _broken(1, testa_firma="tools-2")),
    ("R5", _broken(2, RICHIESTA="do something else")),
    ("R7", _broken(2, results="NOW you are «worker».")),
    ("R10", _broken(2, B1="another past")),
])
def test_each_rule_catches_its_violation(rule, calls):
    result = rules.check([calls])
    assert result["rules"][rule]["violations"] and not result["passed"]


def test_a_head_that_changes_between_turns_is_caught():
    other = [_call("orientamento", A="HEAD for another client")]
    assert rules.check([GOOD, other])["rules"]["R3"]["violations"] == ["turn 2, call 1 (orientamento)"]


def test_a_trace_without_heads_does_not_pass():
    assert not rules.check([[GOOD[-1]]])["passed"] and not rules.check([])["passed"]


def test_a_folder_name_is_not_an_identity():
    assert rules.check([[_call("D", "[worker] wrote /srv/users/me/Kairos/a.py")]])["passed"]


def _sent(system, tools, task="x"):
    head = [{"role": "system", "content": system}] if system else []
    return {"messages": [*head, {"role": "user", "content": task}], "tools": tools}


def _heads(*turns):
    return proof.heads_sent([list(turn) for turn in turns], "HEAD", {"You judge": "judge", "Choose the command": "choice"})


@pytest.mark.parametrize("system, tools, passed", [
    ("HEAD", ["a"], True), ("HEAD\n", ["a"], False), ("HEAD2", ["a"], False), ("HEAD", ["a", "b"], False)])
def test_heads_as_sent(system, tools, passed):
    result = _heads([_sent("HEAD", ["a"]), _sent(system, tools), _sent("", [], "evidence. You judge")])
    assert result["passed"] is passed
    assert (result["calls_with_the_head"], len(result["calls_without_it"])) == (2, 1)


def test_the_tool_list_belongs_to_the_client_and_is_compared_within_its_turn():
    first, second = _sent("HEAD", ["a"]), _sent("HEAD", ["b"])
    assert _heads([first, first], [second, second])["passed"] and not _heads([first, second])["passed"]


def test_every_call_without_the_head_is_named_even_when_it_has_a_system_message_of_its_own():
    head = _sent("HEAD", ["a"])
    result = _heads([_sent("Choose the command", ["a"]), head, _sent("", [], "You judge")], [head])
    assert result["passed"]
    assert [(call["turn"], call["call"], call["name"], call["tools"]) for call in result["calls_without_it"]] == [
        (1, 1, "choice", 1), (1, 3, "judge", 0)]


@pytest.mark.parametrize("stray", [_sent("", ["a"]), _sent("", []), _sent("Head", ["a"]), _sent("Another prompt", [])])
def test_an_unknown_call_without_the_head_is_shown_and_fails(stray):
    head = _sent("HEAD", ["a"])
    result = _heads([head, stray, head])
    assert not result["passed"]
    assert [(call["call"], call["name"]) for call in result["calls_without_it"]] == [(2, None)]
    assert result["calls_without_it"][0]["starts_with"] == stray["messages"][0]["content"]


def test_a_red_or_missing_layout_test_is_reported(tmp_path):
    red = tmp_path / "test_red.py"
    red.write_text("def test_ok(): pass\ndef test_no(): assert False\n", encoding="utf-8")
    result = proof.layout_tests(red)
    assert not result["passed"]
    assert [test["outcome"] for test in result["tests"]] == ["passed", "failure"]
    assert not proof.layout_tests(tmp_path / "absent.py")["passed"]


def test_the_installed_engine_passes(tmp_path, capsys):
    output = tmp_path / "out.json"
    assert proof.main(["--output", str(output)]) == 0
    artefact = json.loads(output.read_text(encoding="utf-8"))
    computed = artefact["totals"]
    assert computed["passed"] and artefact["model_called"] is False
    assert computed["trace_rules"]["turns"] == 3 and computed["head_as_sent"]["calls_with_the_head"] >= 6
    assert all(test["outcome"] == "passed" for test in computed["layout_tests"]["tests"])
    without = computed["head_as_sent"]["calls_without_it"]
    assert {call["name"] for call in without} == {"judge of finished work", "choice of the delivery command"}
    printed = capsys.readouterr().out
    assert "RESULT: pass" in printed and all(f"call {call['call']}: {call['name']}" in printed for call in without)
