# OpenAI Python SDK

[`chat.py`](chat.py) lists the models, asks for one answer and one streamed
answer. The `openai` package is already installed with the engine.

```sh
KAIROS_OPENAI_API_KEY=choose-a-long-secret MODEL=localrouter:my-model uv run python examples/openai-sdk/chat.py
```

`KAIROS_BASE_URL` overrides the default `http://127.0.0.1:9201/v1`. The
client timeout is one hour: with tools the engine may think for minutes
before answering.

## Verified

Run on 23/12/2026 with `openai` 2.54.0 against the engine in front of the
[stub backend](../README.md) (`MODEL=localrouter:stub-model`), exit status 0:

```text
models: ['localrouter:stub-model']
answer: stub reply (137 chars received)
stream: stub reply (137 chars received)
```
