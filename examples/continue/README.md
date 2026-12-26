# Continue

[`config.yaml`](config.yaml) adds the engine as a chat, edit and apply model.
Copy it to `~/.continue/config.yaml` (Windows:
`%USERPROFILE%\.continue\config.yaml`), or merge its `models` entry into your
file, and replace `my-model`. Put the key in `~/.continue/.env`:

```text
KAIROS_OPENAI_API_KEY=choose-a-long-secret
```

- `provider: openai` with `apiBase` is Continue's way to reach any
  OpenAI-compatible server
  ([Continue docs](https://docs.continue.dev/customize/model-providers/top-level/openai)).
- `capabilities: [tool_use]` turns on Agent mode for a model id Continue does
  not know ([config reference](https://docs.continue.dev/reference)).
- Leave out the `autocomplete` role: the engine is slow by design (it plans
  and checks), and autocomplete wants answers in milliseconds.

## Verified

Fields checked against the Continue docs above.

Run on 23/12/2026 with the Continue CLI (`cn` 1.5.47, Node 22) against the
engine in front of the [stub backend](../README.md), key read from
`~/.continue/.env`:

```sh
cn --config ~/.continue/config.yaml -p "Say hello"
```

```text
stub reply (3946 chars received)
```

The VS Code and JetBrains extensions read the same file; they were not run.
Config verified, not run against a model.
