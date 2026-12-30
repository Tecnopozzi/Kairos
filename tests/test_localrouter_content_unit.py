from __future__ import annotations

import httpx
import pytest
from agno.models.message import Message

from kairos.extensions.providers.localrouter import _OpenAILikeMisurato


def _reply(content: str | None, **extra):
    message = {"role": "assistant", "content": content, **extra}
    body = {
        "id": "reply-1", "object": "chat.completion", "created": 0, "model": "example",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
    }
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body))) as client:
        model = _OpenAILikeMisurato(id="example", api_key="test", base_url="http://provider.test/v1",
                                   http_client=client, max_retries=0)
        result = model.invoke(messages=[Message(role="user", content="Review the change.")],
                              assistant_message=Message(role="assistant"))
    assert model._ultima_grezza.choices[0].message.content == content
    assert result.role == "assistant"
    assert result.response_usage.input_tokens == 10
    assert result.provider_data["id"] == "reply-1"
    return result


@pytest.mark.parametrize("content", [
    "OUTCOME: DONE\nThe literal `</think>` is preserved.",
    "OUTCOME: DONE\nThe pair `<think>sample</think>` is text.",
    "OUTCOME: DONE\nTwo markers: `</think>` and `</think>`.",
])
@pytest.mark.parametrize("extra,reasoning", [
    ({}, None),
    ({"reasoning_content": "Separate reasoning."}, "Separate reasoning."),
    ({"reasoning": "Alternative reasoning."}, "Alternative reasoning."),
    ({"reasoning_content": "", "reasoning": "Ignored."}, ""),
])
def test_quoted_thinking_markers_keep_verdict_and_reasoning(content, extra, reasoning):
    result = _reply(content, **extra)
    assert result.content == content
    assert result.reasoning_content == reasoning


@pytest.mark.parametrize("prefix", ["", " \n"])
def test_leading_thinking_block_is_still_extracted(prefix):
    result = _reply(prefix + "<think>Check the evidence.</think>\nOUTCOME: DONE")
    assert result.content == "OUTCOME: DONE"
    assert result.reasoning_content == "Check the evidence."


def test_leading_block_keeps_server_reasoning_precedence():
    result = _reply("<think>Inline reasoning.</think>\nOUTCOME: DONE",
                    reasoning_content="Separate reasoning.")
    assert result.content == "OUTCOME: DONE"
    assert result.reasoning_content == "Separate reasoning."


@pytest.mark.parametrize("content", [None, "", "OUTCOME: DONE", "<think>Unfinished reasoning."])
def test_other_content_keeps_existing_behavior(content):
    result = _reply(content)
    assert result.content == content
    assert result.reasoning_content is None
