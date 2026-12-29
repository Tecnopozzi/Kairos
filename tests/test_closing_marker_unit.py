"""A closing reply nobody can read never ends the session."""
from types import SimpleNamespace

import pytest

from kairos.core import client_tools, llm, verifica_completamento
from kairos.extensions.channels import openai_engine
from kairos.extensions.hooks.model_artifacts import textual_tool_calls

TOOL = {"type": "function", "function": {"name": "bash_terminal", "parameters": {
    "type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}}
# The recorded closing reply, letter for letter: a native call the server could not parse.
RECORDED = ('bash_terminal\n<arg_key>command</arg>\n<arg key="placeholder">cd /testbed && git diff</arg>\n'
            '</function>\n</tool_call>')


@pytest.mark.parametrize("text", ['[missing_tool query="first"]', 'Running the search:\n[missing_tool query="first"]'])
def test_a_call_to_a_missing_tool_is_refused_alone_or_after_prose(text):
    with pytest.raises(RuntimeError):
        textual_tool_calls(text, [TOOL])


def _close(monkeypatch, replies):
    """Run the real `_close` on scripted model replies; return the prompts sent and the commands delivered."""
    prompts, delivered = [], []

    def invoke(*, messages, **_):
        prompts.append(messages[-1].content)
        return SimpleNamespace(content=replies[len(prompts) - 1], tool_calls=[])

    def call(_name, arguments, closing=False):
        delivered.append((arguments["command"], closing))
        return "(exit 0)"

    monkeypatch.setattr(llm, "build_model", lambda _name: SimpleNamespace(id="local", invoke=invoke))
    for name in ("con_pensiero", "_preserve_finish_reason"):
        monkeypatch.setattr(llm, name, lambda model, *_: model)
    monkeypatch.setattr(openai_engine, "_terminal_contract", lambda *a, **k: ("bash_terminal", "command", "submit"))
    # The check on the reproduction comes before the closing call and has its own tests.
    monkeypatch.setattr(verifica_completamento, "richiamo_riproduzione", lambda _state: "")
    bridge = client_tools.ClientBridge(tools=[TOOL])
    monkeypatch.setattr(bridge, "call", call)
    assert openai_engine._close({"model": "local"}, bridge, "the request", "the report") is None
    return prompts, delivered


@pytest.mark.parametrize("unreadable", [
    RECORDED, "<tool_call>", "bash_terminal(command='submit",
    'The page now renders <div class="note"> around the text.',
    'Running the search:\n[missing_tool query="first"]',
])
def test_an_unreadable_closing_reply_is_retried(monkeypatch, unreadable):
    prompts, delivered = _close(monkeypatch, [unreadable, '[bash_terminal command="submit now"]'])
    assert len(prompts) == 2 and prompts[1].startswith("<invalid_closure>")
    assert delivered == [("submit now", True)]


def test_two_unreadable_closing_replies_still_deliver_the_work(monkeypatch):
    prompts, delivered = _close(monkeypatch, [RECORDED, RECORDED])
    assert len(prompts) == 2 and delivered == [("submit", True)]
