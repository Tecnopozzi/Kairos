"""examples/adherence: grading, counts and the paired test against values worked out by hand."""
import json

import httpx
import pytest

from example_modules import load

proof = load("adherence/run.py")


@pytest.mark.parametrize("only_first, only_second, expected", [
    (0, 0, 1.0), (0, 5, 0.0625), (5, 0, 0.0625), (1, 9, 22 / 1024), (3, 3, 1.0), (2, 4, 44 / 64)])
def test_mcnemar_by_hand(only_first, only_second, expected):
    assert proof.mcnemar(only_first, only_second) == pytest.approx(expected)


def test_difference_interval_by_hand():
    # b=2.5, c=6.5, n=62: centre 4/62 = 0.064516, half width 1.959964 * sqrt(9 - 16/62) / 62 = 0.093467
    assert proof.difference_interval(2, 6, 60) == pytest.approx((-0.028951, 0.157983), abs=1e-6)


@pytest.mark.parametrize("length", list(proof.LENGTHS))
def test_cases_are_distinct_answerable_and_carry_old_tasks(length):
    cases = [proof.make_case(length, number, 1) for number in range(60)]
    assert len({"".join(case.shells) for case in cases}) == 60
    assert {case.kind for case in cases} == set(proof.KINDS)
    for case in cases:
        material = "\n".join(case.shells)
        assert 0.9 < len(material) / (proof.LENGTHS[length] * proof.CHARACTERS_PER_TOKEN) < 1.15
        assert case.shells[-1].endswith(f'reply with {case.decoys[1]}."') and case.decoys[0] in case.shells[1]
        assert not any(decoy in case.expected for decoy in case.decoys)
        for part in (case.expected.split("+") if case.kind in ("code", "pair", "highest") else []):
            assert material.count(part) == 1
    assert proof.make_case(length, 7, 1) == cases[7]
    assert not {"".join(c.shells) for c in cases} & {"".join(proof.make_case(length, n, 2).shells) for n in range(5)}


def test_highest_picks_the_highest_reading():
    case = next(c for c in (proof.make_case("2k", n, 1) for n in range(5)) if c.kind == "highest")
    names = case.task.split("stations ")[1].split(", find")[0].replace(" and ", ", ").split(", ")
    rows = [line for shell in case.shells for line in shell.splitlines() if any(f"Station {n}:" in line for n in names)]
    best = max(rows, key=lambda line: int(line.rsplit(" ", 1)[1].rstrip(".")))
    assert len(rows) == 3 and case.expected in best


def test_layouts_place_the_same_task_and_the_real_head():
    from kairos.core import context, llm

    case = proof.make_case("2k", 0, 1)
    layouts = proof.layouts(case)
    assert layouts["top"][0] == {"role": "system", "content": case.task}
    assert layouts["bottom"][-1] == layouts["bottom_pointer"][-1] == {"role": "user", "content": case.task}
    assert layouts["bottom_pointer"][0]["content"] == context.DOVE_SONO_LE_ISTRUZIONI
    plain = [message["content"] for message in layouts["bottom"][:-1]]
    assert plain == list(case.shells) == [message["content"] for message in layouts["top"][1:-1]]
    assert [message["content"] for message in layouts["bottom_pointer"][1:-1]] == [
        f"{llm.ETICHETTA_MATERIALE}\n{shell}" for shell in case.shells]
    assert "bottom" not in json.dumps(layouts["bottom"] + layouts["top"])


def _case(kind, expected):
    return proof.Case("2k", 0, kind, "", expected, ("ZZ-1111", "ZZ-2222"), ())


@pytest.mark.parametrize("kind, expected, answer, correct, old", [
    ("code", "KX-4821", " `KX-4821`.\n", True, False),
    ("code", "KX-4821", "The code is KX-4821", False, False),
    ("code", "KX-4821", "ZZ-2222", False, True),
    ("keeper", "INES", "Ines", False, False),
    ("json", '{"code": "KX-4821", "keeper": "Ines"}', '```json\n{"keeper": "Ines", "code": "KX-4821"}\n```', True, False),
    ("json", '{"code": "KX-4821", "keeper": "Ines"}', "KX-4821", False, False),
    ("code", "KX-4821", "", False, False)])
def test_grading(kind, expected, answer, correct, old):
    assert proof.grade(answer, _case(kind, expected)) == {"correct": correct, "followed_old_task": old}


def test_counts_and_comparisons_end_to_end(tmp_path):
    """Top is wrong in 5 cases of 10 (it obeys the old task), bottom in 1, bottom_pointer never."""
    cases = [proof.make_case("2k", number, 1) for number in range(10)]
    served = []

    def reply(request):
        body = json.loads(request.content)
        number, arm = divmod(len(served), 3)
        served.append(body)
        wrong = (arm == 0 and number < 5) or (arm == 2 and number == 0)
        answer = cases[number].decoys[1] if wrong else cases[number].expected
        return httpx.Response(200, json={"model": "m", "usage": {"prompt_tokens": 100 + arm, "completion_tokens": 5},
                                         "choices": [{"message": {"content": answer}}]})

    output = tmp_path / "out.json"
    assert proof.main(["--model", "m", "--cases", "10", "--lengths", "2k", "--output", str(output)],
                      transport=httpx.MockTransport(reply)) == 0
    artefact = json.loads(output.read_text(encoding="utf-8"))
    accuracy, pairs = artefact["totals"]["accuracy"]["2k"], artefact["totals"]["comparisons"]["2k"]
    assert {arm: (row["correct"], row["cases"], row["followed_old_task"], row["mean_prompt_tokens"])
            for arm, row in accuracy.items()} == {
        "top": (5, 10, 5, 100), "bottom_pointer": (10, 10, 0, 101), "bottom": (9, 10, 1, 102)}
    first = pairs["top vs bottom_pointer"]
    assert (first["only_first_correct"], first["only_second_correct"], first["mcnemar_p"]) == (0, 5, 0.0625)
    assert pairs["top vs bottom"]["mcnemar_p"] == 0.125
    assert artefact["totals"]["usage"]["prompt_tokens"] == 10 * (100 + 101 + 102)
    assert all(body["temperature"] == 0 and body["chat_template_kwargs"] == {"enable_thinking": False} for body in served)


def test_an_interrupted_case_is_left_out(tmp_path):
    served = []

    def reply(_):
        served.append(1)
        if len(served) > 4:
            return httpx.Response(500, text="boom")
        return httpx.Response(200, json={"usage": {"prompt_tokens": 1}, "choices": [{"message": {"content": "x"}}]})

    output = tmp_path / "out.json"
    assert proof.main(["--model", "m", "--output", str(output)], transport=httpx.MockTransport(reply)) == 1
    artefact = json.loads(output.read_text(encoding="utf-8"))
    assert len(artefact["calls"]) == 4 and artefact["totals"]["incomplete_cases_left_out"] == 1
    assert artefact["totals"]["accuracy"]["2k"]["top"]["cases"] == 1
