# Kairos engine

> **The paper:** *The Role's Instructions at the End of the System Prompt, as Anthropic Advises, Hide a Door. I Looked Inside. A New Way of Doing Inference?*,
> by Luca Iacopozzi. [English PDF](paper/unico.pdf) · [Italian PDF](paper/unico_it.pdf) (the original).
> Every number in it is a macro computed by a script from data in this repository.
> Archived on Zenodo: [doi:10.5281/zenodo.25800445](https://doi.org/10.5281/zenodo.25800445).

## Check the paper in five minutes

No GPU, no API key and no model are needed: Python 3.12 and the commands below, from the repository root.

| Claim in the paper | Command | Expected output |
|---|---|---|
| Aider Polyglot, 225 exercises, same local model: Kairos 139, bare model 103 (two tries, as on the public leaderboard); exact McNemar p = 0.0001 | `python3 paper/aider/conta.py` | the paper's counts next to the recomputed ones, ending in `0 counts differ from the paper` |
| Every number of the paper is what the data give | `cd paper/latex && python3 scripts/build_numeri.py --check` | `up to date` |
| Frontier tasks (GPT-6.3 Astra, Claude Opus 5.5 on Terminal-Bench 2.1): tokens, cost and outcome of every run, from every recorded model call | `cd paper/black_boxes && ./unpack.sh && python3 ../latex/scripts/riproduci/appendici.py` | `0 numbers differ from shared/numeri.json` |
| The whole paper rebuilds from the data, figures and both PDFs | `cd paper/latex && ./build.sh` (needs `tectonic`; see [paper/README.md](paper/README.md)) | `unico.pdf`, `unico_it.pdf` |

The raw material: [`paper/aider/`](paper/aider/README.md) holds both arms of the Aider race call by call, and its harness;
[`paper/black_boxes/`](paper/black_boxes/README.md) every model call of the frontier runs; `paper/latex/dati/` the frozen tables.
Not here: the SWE-rebench race, still running (one row per attempt is in `paper/latex/dati/swe_attempts.csv`).
Reviewing the engine's code, or checking that it holds no benchmark solutions: [AGENTS.md](AGENTS.md).

## What the engine is

Kairos engine is an OpenAI-compatible HTTP server that sits between a coding
client and a model. The client talks to it exactly as it would talk to the
OpenAI API; the engine forwards the work to a local or cloud model and adds
the steps that help a smaller model finish coding tasks: planning, checking
that tests really ran, and refusing to call a task done while it is still
red. Tools stay on the client side: when the model wants to run a command,
the engine returns a normal `tool_calls` answer and the client executes it.

Measured: Claude Opus 5.5 on the Terminal-Bench 2.1 task `video-processing`
passed 0 runs out of 5 on its own and 4 out of 5 inside Kairos (engine 0.1.1),
run by run in [the appendix](appendix/opus-5.5-video-processing/README.md).

- Package name: `kairos-engine`; Python import: `kairos`.
- Built on [Agno](https://docs.agno.com).
- Runs on Linux, macOS and Windows. Python 3.12 or later.
- License: Apache 2.0 (see `LICENSE`).

## Install

With [uv](https://docs.astral.sh/uv/):

```sh
git clone https://github.com/Tecnopozzi/Kairos.git
cd Kairos
uv sync --all-extras
```

With pip, in a virtual environment:

```sh
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install .
```

Both install the `kairos-engine` command.

## Configure

The engine reads environment variables. You can also put them in a `.env`
file inside the directory named by `KAIROS_PROJECT_DIR`; variables already
exported in your shell take precedence over the file. `.env.example` lists
the available settings.

The minimum is two things: a key that your clients will send, and the model
server the engine forwards to.

| Variable | Meaning |
|---|---|
| `KAIROS_OPENAI_API_KEY` | Required, at least 16 characters. Any secret string you choose; clients send it as `Authorization: Bearer <key>`. |
| `LOCALROUTER_API_BASE` | Base URL of an OpenAI-compatible model server (llama.cpp, vLLM, LM Studio, Ollama, a gateway). With or without a trailing `/v1`. |
| `LOCALROUTER_API_KEY` | Key for that server, if it needs one. Leave it unset or empty otherwise. |
| `KAIROS_OPENAI_HOST`, `KAIROS_OPENAI_PORT` | Listen address. Default `127.0.0.1:9201`. |
| `KAIROS_PROJECT_DIR` | Where the engine keeps `.env`, `config/` and its runtime data. Default: `~/.local/share/kairos` (`%LOCALAPPDATA%\kairos` on Windows). |
| `KAIROS_DATA_DIR` | Runtime data (SQLite DB, logs, traces). Default: `$KAIROS_PROJECT_DIR/data`. |
| `KAIROS_CONTESTO_TOKEN` | Context window to use, in tokens. By default the engine reads it from the model server (`context_length`, `max_model_len`, `/props` of llama-server, `/api/ps` of Ollama, `/api/v0/models` of LM Studio); set this if the server declares nothing or to use less than it declares. |
| `KAIROS_OPENAI_MAX_BODY_BYTES` | Largest request body accepted; larger ones get HTTP 413. Default 8 MiB. |
| `KAIROS_OPENAI_CACHE_MAX_BYTES` | Memory cap of the conversation cache; the oldest idle conversations are dropped first. Default 64 MiB. |
| `KAIROS_REGISTRO` | Production log of model calls under `$KAIROS_DATA_DIR/registro`: prompts and answers, with known keys and secret-looking values masked, kept `KAIROS_REGISTRO_ORE` hours (default 24). On by default; `0` turns it off. |

The production log is on by default and stores prompts, model replies and client tool outputs (including file contents), with secret masking; set `KAIROS_REGISTRO=0` to disable it.

What is stored by default: only the production log above (`KAIROS_REGISTRO=0`
turns it off). Full shell traces under `$KAIROS_DATA_DIR/tracce`, unmasked, are
off unless `KAIROS_TRACCIA_GUSCI=1`; chat turns of an `admin` user are traced
anyway unless `KAIROS_TRACCIA_GUSCI_ADMIN=0`. The completion judge's work-log
snapshots (`judge-work-*.json`, masked) are written only while a turn is traced,
and expire with the traces after `KAIROS_TRACCIA_GUSCI_GIORNI` days (default 7).
The black box (exact model requests, `KAIROS_SCATOLA_NERA=1`) needs tracing on
as well and is off by default.

Cloud providers are also supported: `openai`, `openrouter`, `anthropic`,
`google`, `groq` and `ollama`, configured with their usual variables
(`OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`, ...). By
default (`KAIROS_SICUREZZA=protetto`) the engine refuses to send a request to
a cloud model unless a PII filter is registered; set
`KAIROS_SICUREZZA=aperto` to allow cloud calls without one.

To serve a cloud model through the endpoint, declare its id: it is listed by
`/v1/models` beside the `localrouter:` catalog and requests to it go to that
provider. Use the flag (repeatable, or comma-separated) or the comma-separated
variable; both add up:

```sh
export OPENROUTER_API_KEY=... KAIROS_SICUREZZA=aperto
uv run kairos-engine --serve-model openrouter:vendor/model
# or: export KAIROS_SERVE_MODELS=openrouter:vendor/model,google:gemini-2.5-flash
```

An id is `<provider>:<model>` without spaces, with a registered cloud provider
(`openrouter`, `google`, `anthropic`, `openai`, `groq`). Local models
(`localrouter:`, `ollama:`) are not declared: they come from the catalog. The
command also stops at start when `KAIROS_SICUREZZA` would refuse every call to
a declared id (`blindato`, or `protetto` without a PII filter). Each case
prints a one-line message. Unset, the endpoint serves the `localrouter:`
catalog only.

## Model servers

Tested on 29/12/2026 with the same 0.5B GGUF model on each server, CPU only,
without `KAIROS_CONTESTO_TOKEN`:

| | llama-server b13793 | Ollama 0.40.26 | LM Studio (llmster 0.1.6-1) |
|---|---|---|---|
| Chat, stream, `/v1/models` | yes | yes | yes |
| Tool turn through the whole engine, 16,384-token window | yes | yes, since 0.1.5 | yes, since 0.1.5 |
| Context window read from the server | yes, `/props` | yes, `/api/ps`, since 0.1.5 | yes, `/api/v0/models`, since 0.1.5 |
| 5,780-token chat on a 4,096 window | trimmed by the engine to 3,176 | trimmed by the engine to 3,176 | trimmed by the engine to 3,176 |
| Prompt cache reported (`cached_tokens`) | yes | yes | no |

Ollama and LM Studio declare the window only of a model already in memory: before
the first chat the engine loads it with a one-token request. Their default windows
are small (4,096 and 8,192 here). A turn with tools did not fit in 8,192 tokens
on LM Studio or llama-server, nor in 4,096 on Ollama: the engine stops with
`contesto insufficiente` in its log. Give them at least 16,384
(`OLLAMA_CONTEXT_LENGTH=16384 ollama serve`, `lms load MODEL -c 16384`).

A server that declares no window is taken as 65,536 tokens, and the engine log says
so at startup: set `KAIROS_CONTESTO_TOKEN` to the real one.
The full engine was developed and raced on llama-server.

## Start

```sh
export KAIROS_OPENAI_API_KEY=choose-a-long-secret
export LOCALROUTER_API_BASE=http://127.0.0.1:8080/v1
uv run kairos-engine           # or just `kairos-engine` after pip install
```

On PowerShell use `$env:KAIROS_OPENAI_API_KEY="choose-a-long-secret"` and the
same form for the other variables. The server needs no bash or POSIX
service to listen.

If the key is missing, the command stops with a one-line message telling
you which variable to set.

## First call

List the models. The engine asks your model server for its catalog and
prefixes each id with `localrouter:`:

```sh
curl -H "Authorization: Bearer choose-a-long-secret" http://127.0.0.1:9201/v1/models
```

Use one of the returned `id` values verbatim as `model` (for example
`localrouter:qwen3-coder-30b`; a shortened id gives `404 model_not_found`):

```sh
curl -H "Authorization: Bearer choose-a-long-secret" -H 'Content-Type: application/json' \
  http://127.0.0.1:9201/v1/chat/completions \
  -d '{"model":"localrouter:qwen3-coder-30b","messages":[{"role":"user","content":"Hello"}]}'
```

Any OpenAI-compatible client works the same way: point its base URL to
`http://127.0.0.1:9201/v1` and use the key above.

## Model-only mode

The engine runs only as a model service (`KAIROS_USO=modello`, the default):
a text-in, text-out endpoint with no persona, no personal memory, no chat
channels, no scheduled jobs. Each request is handled on its own; the
conversation is kept in memory only to continue tool calls.

Requests that carry `tools` go through the full engine
(`KAIROS_OPENAI_MOTORE=intero`, the default): the engine plans, lets the
model call the client's tools and checks the result before answering.
Requests without tools get a direct answer.

The `usage` of an answer is the sum of what the provider reported for every
model call behind it, with the provider's `cost` when each call has one. Send
`"usage": {"calls": true}` to also get the list of those calls.

The client's tools often use `bash`, `printf` or `mv`; those need a POSIX
shell on the **client** machine. The engine itself does not depend on the
client's shell.

## Terms you may meet in logs and traces

- **Shells** (`gusci`): the prompt is built in fixed layers that the model
  server can cache; a shell is one such layer.
- **Daimon**: an internal helper with one job (planning, model routing,
  key handling, writing code, watching progress).
- **Black box**: a per-conversation trace of every model call, written under
  `KAIROS_TRACCE_ROOT` (default `$KAIROS_DATA_DIR/tracce`).
- **Self-analysis** (optional, off by default): set
  `KAIROS_AUTOANALISI_MODELLO` to a model id and, before each answer, that
  code first condenses the black box (one line per step, cited as `[step N]`,
  prompts reduced to hash and length, plus requirements vs. last diff and the
  results after the last write); the model reads that digest in at most 5
  calls and writes `autoanalisi_<start>-<turn>.md` next to it with hypotheses
  about what went wrong (later analyses in the same conversation get `-2.md`,
  `-3.md`). It is a debugging aid: it adds latency and never changes the
  answer. Use a strong model.

## Documentation

- [Architecture](docs/ARCHITECTURE.md): the shell engine and the internal roles, with the code behind each rule.
- [Using as an endpoint](docs/USING_AS_ENDPOINT.md): start, configure and call the OpenAI-compatible endpoint, with its limits.

## Experiments

- [GPT-6.3 Astra on Terminal-Bench 2.1 `configure-git-webserver`](appendix/gpt-6.3-astra-configure-git-webserver/README.md): all development runs, probes, engine versions and the final paper comparison, with a reproducible harness.

- [Try it yourself](examples/README.md): five proofs you can run with your own model or key, one command for all.
- [Opus 5.5 on Terminal-Bench 2.1 `video-processing`](appendix/opus-5.5-video-processing/README.md): the same model, bare and inside Kairos, measured run by run.

## Development

```sh
uv run --all-extras python tools/check_imports.py
uv run --all-extras pytest -o addopts="" -q tests
```

The CI runs the same two commands on Ubuntu and Windows.
