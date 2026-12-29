"""The closing step continues the last prompt of the turn whatever form the client gave its tool schemas."""
import json
from types import SimpleNamespace

import pytest

from kairos.core import client_tools, gusci, llm
from kairos.extensions.channels import openai_engine

PREFIX = [{"role": "system", "content": "HEAD"}, {"role": "user", "content": "material"},
          {"role": "user", "content": "task"}]


def _tool(name, **parameters):
    return {"type": "function", "function": {
        "name": name, "description": name, "parameters": {"type": "object", "properties": {}, **parameters}}}


def _closing_call(monkeypatch, client_catalog, wire_tools):
    """What `_close` hands to the model when the last request of the turn declared `wire_tools`."""
    sent = {}

    def invoke(*, messages, assistant_message, tools, tool_choice):
        sent.update(messages=[(m.role, m.content) for m in messages], tools=tools)
        return SimpleNamespace(content="done", tool_calls=[])

    monkeypatch.setattr(llm, "build_model", lambda _name: SimpleNamespace(id="local", invoke=invoke))
    for name in ("con_pensiero", "_preserve_finish_reason"):
        monkeypatch.setattr(llm, name, lambda model, *_: model)
    token = gusci.ULTIMA_RICHIESTA_HTTP.set(SimpleNamespace(
        content=json.dumps({"messages": PREFIX, "tools": wire_tools}).encode()))
    try:
        openai_engine._close({"model": "local"}, client_tools.ClientBridge(tools=client_catalog), "the request",
                             "the report")
    finally:
        gusci.ULTIMA_RICHIESTA_HTTP.reset(token)
    return sent


@pytest.mark.parametrize("catalog", [
    [_tool("ask", required=[]), _tool("look", required=[])], [_tool("ask"), _tool("look")], [_tool("look"), _tool("ask")]])
def test_the_closing_resends_the_head_and_the_tools_exactly_as_they_left(monkeypatch, catalog):
    # The engine sorts the catalog by name; Agno writes `required` even when the client left it out.
    wire = [_tool("ask", required=[]), _tool("look", required=[])]
    sent = _closing_call(monkeypatch, catalog, wire)
    assert sent["messages"][:3] == [(m["role"], m["content"]) for m in PREFIX]
    assert json.dumps(sent["tools"]) == json.dumps(wire)


@pytest.mark.parametrize("wire", [None, [], [_tool("other")], [_tool("look"), _tool("other")]])
def test_a_last_request_with_other_tools_is_not_continued(monkeypatch, wire):
    client_tool = _tool("look")
    sent = _closing_call(monkeypatch, [client_tool], wire)
    assert sent["messages"][0] == ("user", "the request") and sent["tools"] == [client_tool]
