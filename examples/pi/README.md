# Pi

[`models.json`](models.json) adds the engine as a provider named `kairos`.
Copy it to `~/.pi/agent/models.json` (or merge its `providers.kairos` entry
into your file), replace `my-model`, then:

```sh
export KAIROS_OPENAI_API_KEY=choose-a-long-secret
pi --model kairos/localrouter:my-model
```

Pi reads `$KAIROS_OPENAI_API_KEY` from the environment when it sends a request
([Pi docs: models](https://github.com/badlogic/pi-mono/blob/main/packages/coding-agent/docs/models.md)).

The `compat` block is required. Without it Pi sends a `store` field and the
engine answers `400 Unsupported parameter(s): store` (observed). The engine
also refuses `reasoning_effort`, so `supportsReasoningEffort` is off. The
other two keep the request plain: `system` instead of `developer` messages,
and `max_tokens` as the length field (the engine accepts both forms, but not
`max_tokens` and `max_completion_tokens` together).

## Verified

`models.json` validates against `https://pi.dev/schemas/models.schema.json`.

Run on 23/12/2026 with Pi 1.11.0 (Node 22) against the engine in front of the
[stub backend](../README.md). Pi sends its tools, so the request went through
the full engine:

```sh
KAIROS_OPENAI_API_KEY=demo-key-0123456789 pi --model kairos/localrouter:stub-model -p "Say hello"
```

```text
stub reply (5242 chars received)
```

Config verified, not run against a model.
