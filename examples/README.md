# Clients in front of the engine

Ready configurations for clients that talk to `kairos-engine` through its
OpenAI-compatible endpoint. Each folder has a short README and a config file.

| Client | Folder | Status (23/12/2026) |
|---|---|---|
| curl | [curl/](curl/) | Run against the engine with the stub backend. |
| OpenAI Python SDK | [openai-sdk/](openai-sdk/) | Run against the engine with the stub backend. |
| Aider 0.86.2 | [aider/](aider/) | Config checked against Aider's docs; one message run against the engine with the stub backend. |
| Pi 1.11.0 | [pi/](pi/) | Config validated against Pi's JSON schema; one prompt run against the engine with the stub backend. |
| Continue CLI (`cn`) 1.5.47 | [continue/](continue/) | Config checked against Continue's docs; one prompt run with `cn` against the engine with the stub backend. The VS Code extension reads the same file; not run. |
| opencode 1.19.6 | [opencode/](opencode/) | Config validated against opencode's JSON schema. **Refused by the engine at this version**: see its README. |

"Run against the engine with the stub backend" means the client, the engine
and the wiring between them work. None of these was run against a real
model: the stub answers every request with a fixed text, so the engine's
planning and tool loop were exercised only up to that fixed answer.

All examples use the defaults from the [main README](../README.md): the engine
on `http://127.0.0.1:9201/v1`, the key in `KAIROS_OPENAI_API_KEY`, and the
model id `localrouter:my-model`. Replace `my-model` with an id that
`/v1/models` returns, verbatim.

## Try it without a model: the stub backend

[`_stub/stub_backend.py`](_stub/stub_backend.py) is a fake OpenAI-compatible
model server (standard library only). It lists one model, `stub-model`, and
answers every chat completion with `stub reply (N chars received)`. Use it to
check a client configuration before you point the engine at a real model.

```sh
# terminal 1: the fake model server
uv run python examples/_stub/stub_backend.py --port 8080

# terminal 2: the engine in front of it
export KAIROS_OPENAI_API_KEY=demo-key-0123456789
export LOCALROUTER_API_BASE=http://127.0.0.1:8080/v1
export LOCALROUTER_API_KEY=unused
export KAIROS_PROJECT_DIR=/tmp/kairos-stub   # keeps the stub run away from your real data
uv run kairos-engine

# terminal 3: any example, with MODEL=localrouter:stub-model
KAIROS_OPENAI_API_KEY=demo-key-0123456789 MODEL=localrouter:stub-model sh examples/curl/chat.sh
```

On Windows (PowerShell), the same three terminals:

```powershell
# terminal 1
uv run python examples/_stub/stub_backend.py --port 8080

# terminal 2
$env:KAIROS_OPENAI_API_KEY = "demo-key-0123456789"
$env:LOCALROUTER_API_BASE = "http://127.0.0.1:8080/v1"
$env:LOCALROUTER_API_KEY = "unused"
$env:KAIROS_PROJECT_DIR = "$env:TEMP\kairos-stub"
uv run kairos-engine

# terminal 3: the OpenAI SDK example runs on any OS
$env:KAIROS_OPENAI_API_KEY = "demo-key-0123456789"
$env:MODEL = "localrouter:stub-model"
uv run python examples/openai-sdk/chat.py
```

The other READMEs write `export NAME=value`; in PowerShell that is
`$env:NAME = "value"`.

A request without `tools` makes one call to the stub. A request with `tools`
goes through the full engine and makes several before the engine answers
with the stub's text.
