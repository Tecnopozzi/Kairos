# Using the engine as an OpenAI-compatible endpoint

The engine can sit behind any agent or harness that speaks the OpenAI Chat
Completions API. The client keeps its tools. When the model wants to run a
tool, the engine returns a normal `tool_calls` answer; the client runs the
tool and sends the result back. Between those round trips the engine plans,
checks the work and refuses to call it done while it is unverified (see
[ARCHITECTURE.md](ARCHITECTURE.md)).

Code: `kairos/engine_cli.py:main` (the `kairos-engine` command) and
`kairos/extensions/channels/openai_api.py:create_app` (the HTTP routes).

## 1. Start

You need a model server that speaks the OpenAI API (llama.cpp server, vLLM,
LM Studio, Ollama, a gateway) and its base URL.

```sh
export KAIROS_OPENAI_API_KEY=choose-a-long-secret        # clients send this as Bearer token
export LOCALROUTER_API_BASE=http://127.0.0.1:8080/v1 # your model server
export LOCALROUTER_API_KEY=unused                    # optional: only if your model server requires a key
uv run kairos-engine
```

The server listens on `127.0.0.1:9201` by default.

Without `KAIROS_OPENAI_API_KEY` the command stops at once:

```text
kairos-engine: set KAIROS_OPENAI_API_KEY to the key clients must send as Bearer token
```

The command refuses to start unless `KAIROS_USO=modello` (the default). It
does not run extension discovery at start; the full engine loads its
extensions on the first request that carries tools
(`kairos/extensions/channels/openai_engine.py:_ensure_extensions`).

## 2. Check it

List the models. The engine reads your server's `/v1/models` and prefixes each
id with `localrouter:`:

```sh
curl -H "Authorization: Bearer choose-a-long-secret" http://127.0.0.1:9201/v1/models
```

```json
{"object":"list","data":[{"id":"localrouter:my-model","object":"model","created":0,"owned_by":"localrouter"}]}
```

Send a request with the full id:

```sh
curl -H "Authorization: Bearer choose-a-long-secret" -H 'Content-Type: application/json' \
  http://127.0.0.1:9201/v1/chat/completions \
  -d '{"model":"localrouter:my-model","messages":[{"role":"user","content":"Hello"}]}'
```

A short id (`my-model`) returns `404 model_not_found`.

## 3. Point your client at it

Use `http://127.0.0.1:9201/v1` as the base URL and the key above. For example,
with the OpenAI Python SDK:

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:9201/v1", api_key="choose-a-long-secret")
reply = client.chat.completions.create(
    model="localrouter:my-model",
    messages=[{"role": "user", "content": "Hello"}],
)
print(reply.choices[0].message.content)
```

## Environment variables

The engine reads the environment, then a `.env` file in `KAIROS_PROJECT_DIR`.
Exported variables win over the file (`kairos/config.py`).

### Endpoint

| Variable | Default | Meaning |
|---|---|---|
| `KAIROS_OPENAI_API_KEY` | none (required, at least 16 characters) | Secret that clients send as `Authorization: Bearer <key>`. |
| `KAIROS_OPENAI_HOST` | `127.0.0.1` | Listen address. |
| `KAIROS_OPENAI_PORT` | `9201` | Listen port. |
| `KAIROS_USO` | `modello` | Must stay `modello`: the endpoint is a model service only. |
| `KAIROS_OPENAI_MOTORE` | `intero` | Requests with tools: `intero` runs the full engine; `profilo` runs a shorter planner, worker, answer profile. |
| `KAIROS_OPENAI_SENZA_STRUMENTI` | empty | Requests without tools: empty gives a direct answer; `dedalo` runs the full engine on the files an Aider request carries. It runs code on the server: read "Aider without tools" first. |
| `KAIROS_OPENAI_CLIENT_STEP_LIMIT` | `0` | The client's own cap on round trips, if it has one. `0` means unknown. The engine uses it to plan and to warn the worker when steps run out. |
| `KAIROS_TEMPO_TURNO_S` | `0` | Time budget of one turn, in seconds. `0` keeps the built-in cycle limits. |
| `KAIROS_OPENAI_QUEUE_CAP` | `32` | Requests waiting for the same model before the engine answers `429 queue_full`. |
| `KAIROS_OPENAI_CONVERSATION_CACHE_SIZE` | `256` | Conversations kept in memory when the client sends `X-Kairos-Conversazione`. |
| `KAIROS_SERVE_MODELS` | empty | Extra cloud model ids to serve beside the `localrouter:` catalog, comma-separated (for example `openrouter:vendor/model`). `kairos-engine --serve-model ID` (repeatable) adds to them. See "Serving a cloud model". |

### Model server

| Variable | Default | Meaning |
|---|---|---|
| `LOCALROUTER_API_BASE` | none | Base URL of an OpenAI-compatible server, with or without `/v1`. |
| `LOCALROUTER_API_KEY` | empty | Key for that server. Leave unset or empty if the server requires none. |
| `KAIROS_LOCALROUTERS_YAML` | `$KAIROS_PROJECT_DIR/config/localrouters.yaml` | A pool of servers, instead of the two variables above. Format below. |

Pool file format (`kairos/config.py:localrouter_servers`):

```yaml
gpu1:
  base: http://127.0.0.1:8080
  key: unused
  max_tokens: 8000     # optional: output cap for this server
gpu2:
  base: http://10.0.0.2:8080
  key: unused
```

The first server is the default. `/v1/models` lists the models of every
server in the pool.

### Data and logs

| Variable | Default | Meaning |
|---|---|---|
| `KAIROS_PROJECT_DIR` | `~/.local/share/kairos` (`%LOCALAPPDATA%\kairos` on Windows) | Holds `.env`, `config/` and runtime data. |
| `KAIROS_DATA_DIR` | `$KAIROS_PROJECT_DIR/data` | SQLite DB, logs, traces. |
| `KAIROS_DB_PATH` | `$KAIROS_DATA_DIR/kairos.db` | Engine database. |
| `KAIROS_TRACCIA_GUSCI` | `0` | `1` writes a full per-call trace (every prompt, every answer). |
| `KAIROS_TRACCE_ROOT` | `$KAIROS_DATA_DIR/tracce` | Where traces go. |
| `KAIROS_REGISTRO` | `1` | Production log on; `0` turns it off (see below). |
| `KAIROS_REGISTRO_ROOT` | `$KAIROS_DATA_DIR/registro` | Where the production log goes (see below). |
| `KAIROS_REGISTRO_ORE` | `24` | Hours the production log is kept. |

### Safety

| Variable | Default | Meaning |
|---|---|---|
| `KAIROS_SICUREZZA` | `protetto` | `protetto` refuses cloud calls unless a PII filter is registered. `aperto` allows them. `blindato` is the strictest level. |

## Model profiles

Two kinds of profile exist.

**Engine profile** (`KAIROS_PROFILO`, `kairos/config.py:_PROFILI`). It sets
the thresholds that depend on the model's context window.

| Value | For | Main effect |
|---|---|---|
| `locale` (default) | a local server | Budgets scale with `KAIROS_CONTESTO_TOKEN` (default 65536). |
| `cloud` | a large cloud window | Fixed larger budgets (for example 32000 output tokens for the worker). |

Any single threshold can be set directly with `KAIROS_<NAME>`, for example
`KAIROS_MAX_TOKENS_DEDALO=32000` or `KAIROS_CONTESTO_TOKEN=131072`. The
variable wins over the profile (`kairos/config.py:_soglia`).

Set `KAIROS_CONTESTO_TOKEN` to the real window of your model. Too small a
value leaves the worker no room to work.

**Per-model profile** (`KAIROS_PROFILI_MODELLI_YAML`, default
`$KAIROS_PROJECT_DIR/config/profili_modelli.yaml`). It sets sampling and
reasoning for one model or a glob of models. Allowed fields: `temperature`,
`top_p`, `top_k`, `min_p`, `enable_thinking`, `reasoning_effort`, `max_tokens`.
A malformed file stops the start with an error that names the file and the
entry (`kairos/config.py:carica_profili_modelli`).

```yaml
"localrouter:my-model":
  temperature: 0.6
  enable_thinking: false
"openrouter:*":
  reasoning_effort: high
  max_tokens: 64000
```

Precedence, strongest first (`kairos/extensions/daimones/core/hodegos/hodegos.py`):
per-call caps set by the engine, then `KAIROS_TEMPERATURA` and
`KAIROS_CAMPIONAMENTO_LOCALE`, then the per-model profile, then built-in
defaults.

## What a request may contain

The endpoint validates every request (`kairos/extensions/channels/openai_api.py:_validate`).

Accepted fields: `model`, `messages`, `stream`, `stream_options`
(`include_usage` only), `max_tokens` or `max_completion_tokens` (not both),
`tools`, `tool_choice`, `parallel_tool_calls` (only `false`),
`chat_template_kwargs` (`enable_thinking` only), `seed`, `temperature`,
`top_p`, `top_k`, `min_p`.

Any other field returns `400 unsupported_request` and names the field:

```json
{"error":{"message":"Unsupported parameter(s): n","type":"invalid_request_error","code":"unsupported_request"}}
```

Other rules:

- Messages are text only. The last message must have role `user` or `tool`.
- `tool_choice` may be `auto`, `none` or a named function that is in `tools`.
- Sampling fields reach every internal call of the request.
- The `model` you name is the only model used for that request, internal calls
  included (`kairos/extensions/daimones/core/hodegos/hodegos_catene.py:exclusive_model`).

## How a request is handled

| Request | Path |
|---|---|
| No `tools`, or `tool_choice: "none"` | A direct answer: history and request go into the shells, the client's system messages go into the final task (`openai_api.py:_run_turn`). |
| With `tools`, `KAIROS_OPENAI_MOTORE=intero` | The full engine runs in a background thread: orientation, planner, worker, step checker, completion judge, answer (`openai_engine.py:advance`, `openai_engine.py:_engine`). |
| With `tools`, `KAIROS_OPENAI_MOTORE=profilo` | Planner, worker, answer (`openai_api.py:_run_tool_turn`). |

With `KAIROS_OPENAI_SENZA_STRUMENTI=dedalo`, a request without tools that carries Aider's files takes the
full engine instead of the direct answer (`openai_aider.py:run`).

With tools, the client's `system` and `developer` messages are wrapped in
`<client_instructions>` and placed with the first user message
(`openai_engine.py:request_text`).

### The tool loop

1. The engine answers with `finish_reason: "tool_calls"` and **one** call.
2. The client runs it and sends the whole conversation back, ending with the
   `tool` message.
3. The engine resumes the paused turn and returns the next call, or the final
   answer with `finish_reason: "stop"`.

The paused turn lives in memory only. The engine checks that each
continuation matches: same key, same model, same tool catalog, same history,
the pending call id. A mismatch returns `409 continuation_conflict` (or `400`
when the history changed). A replay of an already answered result returns
the same response.

If the client answers a call with a `user` message instead of a tool result,
the engine treats it as "not executed" plus that feedback.

### Aider without tools

Aider sends no `tools`: it puts the files in the chat and wants them back
rewritten. With `KAIROS_OPENAI_SENZA_STRUMENTI=dedalo` the engine
(`kairos/extensions/channels/openai_aider.py`):

1. writes the files of the chat into a new folder under `KAIROS_DEDALO_ROOT`
   (default `~/.kairos-gabbia`);
2. runs the full engine there, with the worker's own file and command tools;
3. answers with the text plus every changed file, whole, in Aider's format;
4. deletes the folder.

**It runs code on the server.** The worker compiles and runs what the model
writes, with the rights of the engine's user. The folder limits where the
worker writes files, not what a program it starts can do. Turn it on only on a
machine and for clients you trust.

Limits:

- Only Aider's `whole` edit format. A request in another format, or with no
  file in the chat, gets the direct answer.
- The worker sees only the files of the chat: not the tests, the build files
  or Aider's read-only files (those stay in the conversation as text).
- A new file comes back only when the request names its path. Files cannot be
  deleted: Aider's format has no way to say it.
- Aider's own system prompt and the request's sampling fields are not used.
- One such request at a time per server; the others wait.
- A compiler missing on the server runs in the Docker image named by
  `KAIROS_DEDALO_IMMAGINE_COMPILATORI`, if there is one.

### Keeping the history cache

Send the same `X-Kairos-Conversazione: <any id>` header on every request of a
conversation. The engine then keeps the rendered history shells between
requests, so the prefix stays byte-identical and the model server's cache
keeps working.

### Long answers

The engine may think for minutes before it answers.

- Non-streaming: after 10 seconds the response starts with spaces, one every
  10 seconds, then the JSON. JSON allows leading whitespace. The HTTP status
  is already `200` at that point, so a later error arrives in the body.
- Streaming (`"stream": true`): the engine sends `: keepalive` comments every
  10 seconds, then the whole content (or the tool call) in one chunk.

A client that disconnects stops the turn.

## Responses and errors

| Status | Code | Cause |
|---|---|---|
| 401 | `invalid_api_key` | Wrong or missing Bearer key. |
| 503 | `api_key_not_configured` | The server has no `KAIROS_OPENAI_API_KEY`. |
| 503 | `service_unavailable` | The model catalog is empty or unreachable. |
| 404 | `model_not_found` | The model id is not in `/v1/models`. |
| 400 | `unsupported_request` | A field or value outside the accepted list. |
| 404 / 410 | `continuation_not_found` | Tool result for an unknown or expired call. |
| 409 | `continuation_conflict` | The continuation does not match the paused turn. |
| 413 | `result_too_large` | A tool result exceeds the retained-state limit. |
| 429 | `queue_full`, `pending_capacity` | Too many waiting requests or paused turns. |
| 500 | `engine_failure` | The engine could not finish. The body carries `kairos.story`, the list of steps it ran. |

Usage is reported per response in `usage`, with
`prompt_tokens_details.cached_tokens` and
`completion_tokens_details.reasoning_tokens` (0 when the provider does not send
them). A malformed provider usage counts as zero and is logged. The one-token call made after an answer
(`KAIROS_NEXT_TURN_BOOKMARK`) is not in the totals, which clients read as context size: with
`"usage": {"calls": true}` the next turn of the same conversation lists it first, as phase
`next_turn_bookmark`, once, even if other conversations ran in between (the engine keeps the last 128
unread ones). A call that was cut short is not listed. In a tool loop each response reports
the tokens spent since the previous response (`openai_engine.py:_usage`).

## The production log

By default (`KAIROS_REGISTRO=0` turns it off) every model call and trace event
of a request is written to a per-request SQLite log, with secrets masked before writing
(`kairos/extensions/observability/registro.py:registra`, `registro.py:maschera`).

- Path: `$KAIROS_REGISTRO_ROOT/<sha256 of the scope>/registro.sqlite`. Each
  request has its own scope (`openai:<random id>`).
- Rows older than `KAIROS_REGISTRO_ORE` hours are deleted.
- The full per-call trace (`KAIROS_TRACCIA_GUSCI=1`) is separate and keeps
  everything, unmasked prompts included. Keep it private.

## Limits

- **One tool call per response.** `parallel_tool_calls: true` returns `400`.
- **Text only.** No images or audio in messages.
- **State in RAM.** A paused turn waits at most 15 minutes for each tool
  result, then expires. At most 128 paused turns and 64 MiB of retained state.
  A restart loses every paused turn.
- **Declared models only.** `/v1/models` and the model check use the
  `localrouter:` catalog plus the ids declared with `KAIROS_SERVE_MODELS` or
  `--serve-model`. Any other id gets `404 model_not_found`, even if its API key
  is set.
- **Catalog cache.** The catalog is cached for 5 minutes, failures included.
  Start the model server before the engine, or wait 5 minutes after it comes up.
- **Client shell.** Client tools often call `bash`, `printf` or `mv`. Those
  need a POSIX shell on the client machine. The engine itself does not.

## Serving a cloud model

Declare the cloud id and the engine serves it like a catalog model
(`kairos/extensions/channels/openai_api.py:served_models`):

```sh
export KAIROS_OPENAI_API_KEY=choose-a-long-secret
export OPENROUTER_API_KEY=...            # the provider's usual key variable
export KAIROS_SICUREZZA=aperto           # cloud calls without a PII filter
export KAIROS_PROFILO=cloud KAIROS_CONTESTO_TOKEN=1050000   # the model's window
uv run kairos-engine --serve-model openrouter:vendor/model
```

`--serve-model` is repeatable and takes comma-separated ids;
`KAIROS_SERVE_MODELS=a,b` does the same from the environment, and the two add
up. The prefix picks the provider (`config.resolve_model_provider`), which must
be a registered cloud provider: `openrouter`, `google`, `anthropic`, `openai`
or `groq`. Local ids (`localrouter:`, `ollama:`) cannot be declared; they are
served from the LocalRouter catalog. The command stops at start, with one line
on stderr and exit code 1, when:

- an id is empty (`a,,b`, a trailing comma, `--serve-model ''`), has no
  registered cloud prefix, an empty model, a space, or the name `kairos`:

  ```text
  kairos-engine: cannot serve 'gpt-x': a served model id is <provider>:<model> without spaces, e.g. openrouter:vendor/model, with provider one of anthropic, google, groq, openai, openrouter (LocalRouter models come from its catalog)
  ```

- `KAIROS_SICUREZZA` would refuse every call: `blindato`, or `protetto` (the
  default) with no PII filter installed:

  ```text
  kairos-engine: KAIROS_SICUREZZA=protetto needs a PII filter and none is installed, so every call to openrouter:vendor/model would fail: set KAIROS_SICUREZZA=aperto
  ```

`create_app()` runs the same check, so a launcher of your own gets it too.
With declared ids the engine loads its extensions at start, to know the
registered providers; without them it still loads them on the first request.

`/v1/models` lists the declared ids with `owned_by` set to their provider.
When the LocalRouter catalog cannot be read, the declared ids stay listed and
served, a request for a `localrouter:` id gets `503 service_unavailable` as
before, and an undeclared cloud id gets `404 model_not_found` (the catalog never
holds cloud ids); with no declared id `/v1/models` returns `503`.

## A real launch

The Terminal-Bench appendix ([appendix/opus-5.5-video-processing](../appendix/opus-5.5-video-processing/README.md))
ran the engine for a cloud model with these settings:

```sh
export KAIROS_USO=modello KAIROS_OPENAI_MOTORE=intero
export KAIROS_SICUREZZA=aperto           # cloud model, no PII filter
export KAIROS_TRACCIA_GUSCI=1            # keep the per-call trace
export KAIROS_PROFILO=cloud
export KAIROS_CONTESTO_TOKEN=1000000     # the model's window
export KAIROS_MAX_TOKENS_DEDALO=128000
export KAIROS_OPENAI_CLIENT_STEP_LIMIT=0 # the client has no turn cap
export KAIROS_TEMPO_TURNO_S=3600         # the agent timeout
export KAIROS_OPENAI_HOST=127.0.0.1 KAIROS_OPENAI_PORT=9201
export KAIROS_DATA_DIR=./run/engine-data KAIROS_DB_PATH=./run/endpoint.sqlite
export KAIROS_TRACCE_ROOT=./run/traces
export KAIROS_PROFILI_MODELLI_YAML=./config/profili_modelli.yaml
export KAIROS_OPENAI_API_KEY=$(python -c 'import secrets; print(secrets.token_hex(24))')
export OPENROUTER_API_KEY=...            # your provider key
uv run kairos-engine --serve-model openrouter:anthropic/claude-opus-5.5   # the run used a launcher that patched served_models; the flag does the same
```

with this per-model profile:

```yaml
"openrouter:anthropic/claude-opus-5.5":
  reasoning_effort: high
  max_tokens: 128000
```
