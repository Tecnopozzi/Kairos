"""A question keeps the bytes it was sent with when its exchange becomes a history shell (R10).

Everything goes through the real endpoint; the prompts are the ones the model server received.
"""
from __future__ import annotations

import json

import pytest
from test_context_window_unit import server  # noqa: F401  (fixture)

from kairos.core import guardia_uscita, llm
from kairos.extensions.channels import openai_api

QUESTIONS = ['Why does "x\\n" fail?\n\n```py\nprint("è")\n```', "  And in the garden?  ", "Last one?"]


def _bytes(prompt: list[dict]) -> str:
    return "".join(f"<{m['role']}>{m['content']}" for m in prompt)


@pytest.fixture
def prompts(server):  # noqa: F811
    messages: list[dict] = []
    for question in QUESTIONS:
        messages.append({"role": "user", "content": question})
        answer = server.ask(messages)["choices"][0]["message"]["content"]
        messages.append({"role": "assistant", "content": answer})
    assert len(server.prompts) == len(QUESTIONS)
    return server.prompts


def test_the_next_prompt_repeats_everything_up_to_the_end_of_the_question(prompts):
    for question, before, after in zip(QUESTIONS, prompts, prompts[1:]):
        sent = _bytes(before)
        upto = sent.index(question.strip()) + len(question.strip())
        assert _bytes(after).startswith(sent[:upto])


def test_the_request_is_literal_and_the_task_is_last(prompts):
    for question, prompt in zip(QUESTIONS, prompts):
        assert prompt[-2]["content"] == f"{llm.ETICHETTA_MATERIALE}\n{question.strip()}"
        assert openai_api._TASK in prompt[-1]["content"]
        assert not any(openai_api._TASK in m["content"] for m in prompt[:-1])


def test_one_shell_per_exchange_and_closed_shells_never_move(prompts):
    for number, (before, after) in enumerate(zip(prompts, prompts[1:]), 1):
        assert len(after) == len(before) + 1  # one exchange, one message
        assert after[:number] == before[:number]


def test_a_history_rebuilt_from_the_client_has_the_same_bytes(prompts, server):  # noqa: F811
    messages = []
    for question in QUESTIONS[:-1]:
        messages += [{"role": "user", "content": question}, {"role": "assistant", "content": "An answer."}]
    server.ask([*messages, {"role": "user", "content": QUESTIONS[-1]}])
    assert _bytes(server.prompts[-1]) == _bytes(prompts[len(QUESTIONS) - 1])


@pytest.mark.parametrize("message", [
    {"role": "assistant", "content": "I speak first"},
    {"role": "user", "content": "   "},
    {"role": "user", "content": "hello", "name": "ann"},
    {"role": "user", "content": f"split{llm.SEPARATORE_GUSCI}me"},
    # The line break that follows a shell, or precedes it, completes the separator.
    {"role": "user", "content": f"ends with{llm.SEPARATORE_GUSCI.rstrip()}"},
    {"role": "user", "content": f"{llm.SEPARATORE_GUSCI.lstrip()}starts with"},
])
def test_what_a_literal_question_cannot_carry_stays_json(message):
    block = openai_api._history([message, {"role": "assistant", "content": "ok"}])
    assert llm.SEPARATORE_GUSCI not in f"\n{block}\n"
    assert json.loads(block) == [message, {"role": "assistant", "content": "ok"}]


def test_facts_are_sent_when_a_worker_exists_and_not_when_none_can(prompts):
    from kairos.core.router_engine import esegui_turno

    assert not any("Verified facts" in _bytes(prompt) for prompt in prompts)
    seen: list[str] = []
    esegui_turno(guscio_a="A", contesto="B", storia_recente="", coda_volatile="", richiesta="hello",
                 prompt_empatico="D", sovracontesto="", salta_orientamento=True,
                 esecutore=lambda system, _task, _name: seen.append(system) or "Hello.",
                 daimon_disponibili={"one": "PROMPT"}, daimon_eredita_ab=True)
    assert seen[-1].endswith(guardia_uscita.blocco()) and "Tools called: NONE" in seen[-1]
