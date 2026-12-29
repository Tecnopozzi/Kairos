# Try it yourself: one long chat, bare model vs Kairos

`bench.py` plays the same 40 user prompts (`prompts.json`) one after the other,
first against a model called directly, then against the same model behind
Kairos. The chat changes topic and comes back to earlier ones. Each arm keeps
its own answers as history. The output is a table (input tokens, cached tokens,
share cached, output tokens, cost, ratio kairos/bare) and one JSON file in the
[format all proofs share](../README.md#artefact), with the raw `usage`, wall time
and answer of every turn.

## Run it

You need Python 3.12 (the script and `../common.py` alone run on 3.10 with `httpx`), `uv`, and
the engine repository. Run everything from its root.

**1. Start Kairos** in one terminal, pointed at the model server, which must
already be running:

```sh
export KAIROS_OPENAI_API_KEY=choose-a-secret
export LOCALROUTER_API_BASE=http://127.0.0.1:8080/v1   # OpenRouter: https://openrouter.ai/api/v1
export LOCALROUTER_API_KEY=none                        # OpenRouter: your key.
KAIROS_USO=modello uv run kairos-engine
```

Kairos reads the context size from the model server: `context_length` or
`max_model_len` in `/v1/models`, `n_ctx` in the `/props` of llama-server. This
chat fits in 32,768 tokens and is then sent whole, as in the bare arm. If your
server declares nothing, set `KAIROS_CONTESTO_TOKEN` to the size it runs with.
When a chat no longer fits, Kairos drops its oldest exchanges in blocks, so the
cache restarts once per block and not at every turn.

**2. Run the benchmark** in another terminal.

Local server (llama.cpp, vLLM, LM Studio...):

```sh
export KAIROS_OPENAI_API_KEY=choose-a-secret
uv run python examples/long_chat_cache/bench.py \
  --base-url http://127.0.0.1:8080/v1 --model YOUR_MODEL_ID
```

OpenRouter:

```sh
export KAIROS_OPENAI_API_KEY=choose-a-secret
export OPENROUTER_API_KEY=...
uv run python examples/long_chat_cache/bench.py \
  --base-url https://openrouter.ai/api/v1 --api-key-env OPENROUTER_API_KEY \
  --model openai/gpt-4.1-nano
```

Useful options: `--arm bare|kairos|both`, `--turns N`, `--max-tokens N`,
`--output FILE`, and `--dry-run` (invented answers and numbers, no network).

`--pause SECONDS` waits between an answer and the next request, as a user who reads
does. On llama.cpp Kairos uses that time for a one-token call that prepares the next
turn; without a pause the next request cuts it short. The table adds these calls to
the Kairos totals, and one line says how many tokens they processed while nobody waited.
The call after the last answer has no next turn to report it and is not counted.

Choose a model that does not think by default. The script asks for thinking off
with `chat_template_kwargs`, which local servers follow and cloud ones may
ignore; a model that spends all its output thinking returns an empty answer and
the run stops.

## Who counts the tokens

- **bare**: the provider, one `usage` object per model call, stored as returned.
- **kairos**: the provider too. Kairos may call the model more than once in a
  turn; its `usage` is the sum, and because the script asks for
  `"usage": {"calls": true}` it also lists every call with the provider's own
  `usage` object. The `model calls` row counts them.
- **cost**: only what the provider returns (OpenRouter does), summed over the
  same calls. If one call has no price the total is `n/a`, never a partial sum.
- A missing `cached_tokens` counts as 0 and prints a warning, in both arms.

Nothing is estimated. If a call fails the script stops, keeps the raw data and
gives no ratio unless both arms played the same number of turns.

## What the call after an answer saves, without a model

```sh
uv run python examples/long_chat_cache/next_turn.py
```

It plays this chat through the engine against a fake server, with and without that
call, and counts the prompts offline for one and four server slots. `waiting` is what
the server processes while the user waits, `after` what it processes after the answer.
The tokens are words and punctuation signs: read the ratios, not the counts.

## Reading the result fairly

- The prompts carry no tools, so Kairos answers directly: this measures the
  prompt it builds, not planning or checking.
- Kairos sets its own sampling parameters and the bare arm uses the server's
  defaults, so answers and their lengths differ between arms and between runs.
- Providers keep caches for minutes. Wait, or restart a local server, before
  repeating a run.
- Anthropic models cache only when a request marks what to cache. Neither arm
  does, so expect 0 cached tokens there.

## Expected cost

Both arms, 40 turns, 300 output tokens per answer, at the OpenRouter list prices
of 26 December 2026:

| Model | Price per million: input / cached / output | Caching works | No cache at all |
|---|---|---|---|
| `google/gemini-2.5-flash-lite` | $0.10 / $0.01 / $0.40 | $0.02 | $0.07 |
| `mistralai/mistral-small-2603` | $0.15 / $0.015 / $0.60 | $0.03 | $0.10 |
| `openai/gpt-4.1-nano` | $0.10 / $0.03 / $0.40 | $0.03 | $0.07 |

This is an estimate, not a measurement: the sizes (about 560,000 input and
24,000 output tokens) come from playing the chat through both arms with a fake
model server that always answers with 300 tokens. Extra calls made by Kairos
would add to it.

On a local 12-16 GB GPU expect 15-20 minutes: almost all of it is writing the
24,000 output tokens (estimate at 30 tokens per second).
