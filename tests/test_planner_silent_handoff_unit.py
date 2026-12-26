"""A planner that calls a client tool without writing anything hands off once, on the real path.

router_turno -> run_guscio -> Agno run the production code, and so does the planner's own handle:
only the provider transport and the phases after the planner are scripted.
"""
from __future__ import annotations

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from agno.models.openai.like import OpenAILike
from openai.types.chat import ChatCompletion

from kairos import config
from kairos.core import (chat_session, client_tools, context, daimon, guardia_uscita, gusci, kairos_agent,
                         llm, registries, router_engine, router_turno)
from kairos.core.schemas import DaimonSpec, InboundMessage, Result, UserContext
from kairos.extensions.daimones.core.demiurgo import demiurgo
from kairos.extensions.observability import dedalo_esecuzioni

REQUEST = "Fix the rounding boundary in ledger.py."
FIRST = "grep -n boundary ledger.py"
OTHER = "cat unrelated.txt"  # what the model asks when it is called once more than needed
TERMINAL = {"type": "function", "function": {
    "name": "terminal", "description": "Run a command.",
    "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
}}


def _reply(text: str = "", command: str = "") -> dict:
    message: dict = {"role": "assistant", "content": text}
    if command:
        message["tool_calls"] = [{"id": "call", "type": "function", "function": {
            "name": "terminal", "arguments": json.dumps({"command": command})}}]
    return message


@pytest.fixture
def run_turn(monkeypatch):
    """Run one turn with the planner's scripted replies; return what each side received."""
    saved = registries._capture_state()
    registries._reset_all()
    registries.register_daimon(demiurgo.SPEC)
    registries.register_daimon(DaimonSpec(
        name="dedalo", nickname="Dedalo", description="Writes code.", match_patterns=(),
        tools=("write_project",), strumenti_che_scrivono=("write_project",), tramite="demiurgo",
        system_prompt="Fix code.", handle=lambda task, _ctx: Result(task.id, "ok", "done"),
    ))
    for key, value in {"GUSCI_NUOVI": True, "DEMIURGO_CORREGGE_DEDALO": False, "DEMIURGO_SCRIVE_PROMPT": False,
                       "DEDALO_PRIMA_STESURA": False, "DEDALO_FRESCO_PRIMA": False, "TEMPO_TURNO_S": 0}.items():
        monkeypatch.setattr(config, key, value)
    monkeypatch.setattr(chat_session, "format_context", lambda *a, **k: "")
    monkeypatch.setattr(chat_session, "append_turn", lambda *a, **k: None)
    monkeypatch.setattr(dedalo_esecuzioni, "restore_broken_build", lambda: [])
    real_turn = router_engine.esegui_turno

    def run(*replies: dict, oriented: bool = False) -> SimpleNamespace:
        seen = SimpleNamespace(calls=[], worker=[], executed=[])
        script = list(replies)

        def create(**kwargs):
            seen.calls.append(deepcopy(kwargs["messages"]))
            assert len(seen.calls) <= 8, "the planner is called without end"
            message = script.pop(0) if script else _reply(command=OTHER)
            return ChatCompletion(
                id=f"c{len(seen.calls)}", created=0, model="scripted", object="chat.completion",
                choices=[{"index": 0, "message": message,
                          "finish_reason": "tool_calls" if message.get("tool_calls") else "stop"}])

        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

        class Scripted(OpenAILike):
            def get_client(self):
                return client

        def build(*_args, **_kwargs):
            return Scripted(id="scripted", api_key="unit", base_url="http://offline.invalid", max_retries=0)

        monkeypatch.setattr(kairos_agent, "_build_model", build)
        monkeypatch.setattr(daimon, "_build_model", build)

        def turn(**kwargs):
            real_executor = kwargs["esecutore"]

            def executor(system, instruction, phase):
                if phase == "orientamento":
                    return f"HANDOFF demiurgo: {REQUEST}"
                if phase == "C:dedalo":
                    # A handoff still parked here would replace the worker's own result.
                    assert client_tools.active().pending_handoff == ""
                    seen.worker.append(f"{system}\n{instruction}")
                    return "SUMMARY: ledger.py fixed."
                if phase == "C:demiurgo" and not seen.worker:
                    return real_executor(system, instruction, phase)
                return "OUTCOME: DONE" if phase == "C:demiurgo" else "The boundary is fixed."

            return real_turn(
                guscio_a=context.guscio_a(), contesto="B", coda_volatile="NOW", richiesta=REQUEST,
                prompt_empatico="D", sovracontesto="", cappello_c="C", cappello_d="D", esecutore=executor,
                daimon_eredita_ab=True, daimon_iniziali=() if oriented else ("demiurgo",),
                daimon_disponibili={"dedalo": "Fix code.", "demiurgo": "Plan."})

        monkeypatch.setattr(router_turno, "esegui_turno", turn)
        bridge = client_tools.ClientBridge(tools=[TERMINAL])
        monkeypatch.setattr(bridge, "call", lambda name, args, **_k: seen.executed.append(args) or "ran")
        token = client_tools.BRIDGE.set(bridge)
        try:
            guardia_uscita.inizia(REQUEST)
            router_turno.esegui(
                UserContext(user_id="u", memory_scope="scope-u", system_prompt=context.guscio_a()),
                InboundMessage(user_id="u", text=REQUEST, channel="test"), history="", registra_turno=False)
        finally:
            client_tools.BRIDGE.reset(token)
        return seen

    llm.azzera_inferenza_degenere()
    yield run
    monkeypatch.undo()
    registries._restore_state(saved)


def _task_in_system(messages: list[dict]) -> bool:
    return any(m["role"] in ("system", "developer") and demiurgo._INSTRUCTIONS in str(m["content"])
               for m in messages)


def test_silent_tool_call_hands_off_without_a_second_planner_call(run_turn) -> None:
    seen = run_turn(_reply(command=FIRST))
    assert len(seen.calls) == 1
    assert not any(map(_task_in_system, seen.calls))
    assert seen.worker and FIRST in seen.worker[0]
    assert OTHER not in "".join(seen.worker)
    # The engine's own read-only probes do reach the client; the planner's command does not.
    assert not any(command in str(seen.executed) for command in (FIRST, OTHER))


def test_tool_call_with_prose_keeps_command_and_prose(run_turn) -> None:
    seen = run_turn(_reply("The boundary uses the wrong operator.", FIRST))
    assert len(seen.calls) == 1
    assert FIRST in seen.worker[0] and "The boundary uses the wrong operator." in seen.worker[0]


def test_empty_reply_without_handoff_still_reaches_the_planner_handle(run_turn) -> None:
    seen = run_turn(_reply(), _reply("HANDOFF dedalo: Correct the boundary."))
    assert len(seen.calls) == 2
    assert _task_in_system(seen.calls[1])
    assert "Correct the boundary." in seen.worker[0]


@pytest.mark.parametrize("first", ["INSTRUCTIONS: plan", "I will look at the project."],
                         ids=["sized-instructions", "format-reminder"])
@pytest.mark.parametrize("prose", ["", "The boundary uses the wrong operator."], ids=["silent", "prose"])
def test_handoff_from_a_follow_up_call_of_the_same_phase_is_taken(run_turn, first, prose) -> None:
    seen = run_turn(_reply(first), _reply(prose, FIRST))
    assert len(seen.calls) == 2
    assert not any(map(_task_in_system, seen.calls))
    assert FIRST in seen.worker[0] and prose in seen.worker[0]


def test_step_glued_to_the_instructions_marker_travels_with_the_tool_handoff(run_turn) -> None:
    seen = run_turn(_reply("INSTRUCTIONS: plan HANDOFF dedalo: Correct the half-cent rounding."),
                    _reply(command=FIRST))
    assert len(seen.calls) == 2
    assert FIRST in seen.worker[0] and "Correct the half-cent rounding." in seen.worker[0]


@pytest.mark.parametrize("prose", ["", "The boundary uses the wrong operator."], ids=["silent", "prose"])
def test_after_orientation_the_worker_gets_the_request_word_for_word(run_turn, prose) -> None:
    """The planner that only relays the oriented request hands over the user's words (R8), so
    neither its tool call nor its reading reaches the worker; the planner still runs once."""
    seen = run_turn(_reply(prose, FIRST), oriented=True)
    assert len(seen.calls) == 1
    assert not any(map(_task_in_system, seen.calls))
    assert REQUEST in seen.worker[0]
    assert "HANDOFF dedalo: the user's request, word for word." in seen.worker[0]
    assert FIRST not in seen.worker[0] and OTHER not in "".join(seen.worker)
    assert not prose or prose not in seen.worker[0]


def test_handoff_does_not_reappear_in_the_next_turn(run_turn) -> None:
    run_turn(_reply(command=FIRST))
    seen = run_turn(_reply(command="ls src"))
    assert "ls src" in seen.worker[0]
    assert FIRST not in "".join(seen.worker)


@pytest.mark.parametrize("handoff_on", [1, 2], ids=["truncated-phase", "reasoning-retry"])
def test_handoff_is_taken_around_the_reasoning_retry(run_turn, monkeypatch, handoff_on) -> None:
    """A phase whose reasoning was cut is asked again only while it has left no handoff."""
    bridge = client_tools.ClientBridge(tools=[TERMINAL])
    monkeypatch.setattr(bridge, "call", lambda *_a, **_k: "ran")
    monkeypatch.setattr(config, "RIPROVA_RAGIONAMENTO_TRONCATO", True)
    planner, worker = [], []

    def executor(system, instruction, phase):
        if phase == "C:dedalo":
            assert bridge.pending_handoff == ""
            worker.append(f"{system}\n{instruction}")
            return "SUMMARY: ledger.py fixed."
        if phase != "C:demiurgo" or worker:
            return "OUTCOME: DONE" if phase == "C:demiurgo" else "The boundary is fixed."
        planner.append(instruction)
        if len(planner) == 1:
            gusci.PENSIERO_TRONCATO.get()["tetto"] = 100
        if len(planner) == handoff_on:
            bridge.pending_handoff = f"HANDOFF dedalo: Continue the original task with {FIRST}"
        return ""

    token = client_tools.BRIDGE.set(bridge)
    try:
        router_engine.esegui_turno(
            guscio_a="A", contesto="B", richiesta=REQUEST, prompt_empatico="D", sovracontesto="",
            esecutore=executor, daimon_iniziali=("demiurgo",),
            daimon_disponibili={"dedalo": "Fix code.", "demiurgo": "Plan."})
    finally:
        client_tools.BRIDGE.reset(token)
    assert len(planner) == handoff_on
    assert FIRST in worker[0]
