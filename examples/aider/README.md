# Aider

[`.aider.conf.yml`](.aider.conf.yml) points Aider at the engine. Copy it into
the git repository you work on (or to `~/.aider.conf.yml`), replace
`my-model`, and give Aider the engine key:

```sh
export OPENAI_API_KEY="$KAIROS_OPENAI_API_KEY"
aider
```

- The `openai/` prefix tells Aider (through LiteLLM) to use the OpenAI
  protocol; the rest is the engine's model id, verbatim
  ([Aider docs](https://aider.chat/docs/llms/openai-compat.html)).
- Aider sends no `tools`: its requests take the engine's direct-answer path,
  not the full tool loop (see [Using as an endpoint](../../docs/USING_AS_ENDPOINT.md)).
- To run the full engine on Aider's files, start the engine with
  `KAIROS_OPENAI_SENZA_STRUMENTI=dedalo` and use Aider's `whole` edit format
  (`--edit-format whole`). Off by default, because it runs code on the engine's
  machine: read [Aider without tools](../../docs/USING_AS_ENDPOINT.md#aider-without-tools) first.
- The engine accepts the request fields Aider sends (checked below). Any other
  field gets `400 unsupported_request`; if you add `extra_params` in a model
  settings file, keep to the fields that page lists.

## Verified

Keys checked against Aider's
[sample `.aider.conf.yml`](https://github.com/Aider-AI/aider/blob/main/aider/website/assets/sample.aider.conf.yml)
(`model`, `openai-api-base`, `show-model-warnings`, `timeout`).

Run on 23/12/2026 with Aider 0.86.2 against the engine in front of the
[stub backend](../README.md), in an empty git repository:

```sh
OPENAI_API_KEY=demo-key-0123456789 aider --yes-always --no-check-update --analytics-disable --message "Say hello"
```

```text
Model: openai/localrouter:stub-model with whole edit format
stub reply (1328 chars received)
Tokens: 593 sent, 8 received.
```

Config verified, not run against a model.
