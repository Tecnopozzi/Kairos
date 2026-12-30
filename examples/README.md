# Try it yourself

Each folder is one proof. It runs on the Kairos version you have installed, with
your model and your key, and writes the raw data next to the totals.

| Proof | Question | Calls a model |
|---|---|---|
| [head_identity](head_identity/README.md) | Is the head of the prompt the same in every call? | no |
| [head_fixed_vs_changing](head_fixed_vs_changing/README.md) | What does one changing line cost at the top of the prompt, and at the bottom? | yes |
| [role_handoff](role_handoff/README.md) | How many tokens are processed again when roles take turns? | yes |
| [turn_replay](turn_replay/README.md) | In one real turn, which part of each prompt is new? | yes |
| [conversation_replay](conversation_replay/README.md) | How much of a recorded conversation comes from the cache, bare and behind Kairos? | yes |
| [long_chat_cache](long_chat_cache/README.md) | What does a long chat cost, bare and behind Kairos? | yes |
| [adherence](adherence/README.md) | Is an instruction at the bottom followed as well as one at the top? | yes |
| [try_it](try_it/README.md) | What does one coding prompt return bare and through a temporary engine? | yes |
| [framework_handoff](framework_handoff/README.md) | What do real framework handoffs and interleaved users cost in prompt reuse? | yes (replay); no (record/simulation) |

## Run them all

From the root of the engine repository, after `uv sync --all-extras`:

```sh
uv run python examples/run_all.py --model any --dry-run     # no model: checks that everything works
uv run python examples/run_all.py --model YOUR_MODEL_ID \
  --base-url http://127.0.0.1:8080/v1 --kairos-url http://127.0.0.1:9201/v1
```

`--proofs role_handoff,adherence` runs a subset. Only `long_chat_cache` needs a
Kairos you started yourself ([how](long_chat_cache/README.md#run-it)); the others
use the installed engine directly.

`try_it` starts its own engine. Outside dry-run it uses the first configured
`OPENROUTER_API_KEY` or `OPENAI_API_KEY` and that provider's model id; it does
not use the suite's `--base-url`, `--api-key-env` or `--extra-body`. Run it
separately for its provider, pricing and pinning options. It saves answers as
`try_it.jsonl`, one record per arm, rather than the shared measurement schema.

`framework_handoff` replays the bundled single-user capture. For fresh captures,
install its separately locked dependencies with
`uv sync --frozen --project examples/framework_handoff`, then run
`uv run --frozen --project examples/framework_handoff python examples/framework_handoff/run.py record --users 2 --turns 2 --output results/handoff-users.json`.
Pass that file to the suite with `--handoff-input results/handoff-users.json`.
Replay uses the suite's model URL and key, preserves captured bodies and ignores
`--extra-body`; record and `server_model.py simulate`
use no remote model. See its README for cache simulation and history modes.

A local server with one slot and room for the longest prompts:

```sh
llama-server -m MODEL.gguf --port 8080 -np 1 -c 40960
```

A hosted API (the variable holds the key, the command only names it):

```sh
export OPENROUTER_API_KEY=...
uv run python examples/run_all.py --model google/gemini-2.5-flash-lite \
  --base-url https://openrouter.ai/api/v1 --api-key-env OPENROUTER_API_KEY \
  --extra-body '{"provider": {"order": ["google-ai-studio"], "allow_fallbacks": false}}'
```

For the other proofs, `--extra-body` is added to every request. Pinning one provider matters: a cache
lives with one provider, and a request sent elsewhere finds nothing. Choose a
model that does not think by default; the scripts ask for thinking off, and some
cloud models ignore it. The model must accept several user messages in a row.

## Expected cost and time

Estimates, not measurements. Tokens are characters divided by four; prices are the
OpenRouter list prices of 26 December 2026 for `google/gemini-2.5-flash-lite`
($0.10 per million input tokens, $0.01 cached, $0.40 output); the cost is the
upper bound, with no cache at all. GPU time assumes 600 prompt tokens and 30
output tokens per second, what we saw with a 35B mixture-of-experts model on a
consumer GPU; a small model that fits entirely in 12-16 GB is several times faster.

| Proof | Prompt tokens sent | OpenRouter | Local GPU |
|---|---|---|---|
| head_identity | none | $0 | under a minute, no GPU |
| head_fixed_vs_changing | 0.18 million | $0.02 | 6 minutes |
| role_handoff | 0.8 million | $0.08 | 15 minutes |
| turn_replay | 20,000-150,000 | below $0.02 | 2-10 minutes |
| conversation_replay | 0.12 million | $0.02 | 6 minutes |
| long_chat_cache | 0.56 million | $0.07 | 15-20 minutes |
| adherence | 7 million | $0.75 | 3 hours 20 minutes |

## Artefact

Every proof writes one JSON file (`try_it` writes JSONL answers). `run_all.py` puts them in
`results/<date>_<kairos-version>/` and never overwrites an earlier run.

| Field | Content |
|---|---|
| `kairos_version` | version of the installed `kairos-engine` |
| `git_sha`, `git_tree`, `git_dirty` | last commit of the engine folder, hash of its content, and whether it had local changes |
| `model`, `server_host`, `date_utc`, `command` | what ran, where, when, with which command line |
| `calls` | one record per model call: `usage` and `timings` exactly as the server returned them |
| `totals` | sums computed from `calls` |
| `error` | why the run stopped early, or null |

Nothing is estimated in the artefact. Processed prompt tokens are the server's
`timings.prompt_n` when it sends it (llama-server), otherwise prompt tokens minus
cached tokens. If a server does not report cached tokens the run says so. Keys are
never written. In `long_chat_cache` the version is that of the package on the
machine running the script: run it where your Kairos runs.

## Clients in front of the engine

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

### Try it without a model: the stub backend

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
