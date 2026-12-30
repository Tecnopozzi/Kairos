# Try it: one prompt, bare and through Kairos

**Experimental cloud paths.** Only local stub runs have been checked. No real
provider or Windows run is claimed. This does not reproduce the SWE results.

[`try_it.py`](try_it.py) sends your coding request to one model twice: directly
(`bare`), then through a temporary `kairos-engine` (`kairos`). It saves each
answer before printing it, then reports provider usage, failed calls, API paths
and the effective request parameters. A real run spends your API credit.

```sh
pip install kairos-engine                 # from this checkout: uv sync
export OPENROUTER_API_KEY=...
python examples/try_it/try_it.py --model vendor/model
# Free wiring check, no key, loopback only:
python examples/try_it/try_it.py --dry-run
```

In this repository run Python with `uv run`. PowerShell:
`$env:OPENROUTER_API_KEY = "..."`, then the same command.

Options: `--provider openrouter|openai` (default: first configured key),
`--model` (provider's id, without the engine prefix), `--prompt`,
`--max-tokens` (positive, default 2000), `--pin-provider NAME` (OpenRouter:
same upstream, no fallback), `--price IN,CACHED,WRITE,OUT` ($/million tokens),
`--out FILE` (default `try_it.answers.jsonl`; refuses an existing file).
With OpenAI direct use `OPENAI_API_KEY`. For Anthropic and Google models use
OpenRouter (`anthropic/...`, `google/...`); direct Anthropic was removed
because its native and compatibility APIs have different caching semantics.

## What the comparison means

Both arms use **Chat Completions against the same provider URL** through a
loopback meter. The meter makes reasoning and sampling equivalent: it removes
engine-specific `reasoning`, `reasoning_effort`, `thinking`, template and
sampling settings from **both** arms, leaving provider defaults, and applies
the same output cap. Mandatory reasoning remains enabled in both. The table
prints effective parameters and API paths so this can be inspected. This
policy intentionally overrides the engine's normal `senza_pensiero` behavior.
No fixed temperature or seed is promised; some reasoning models reject them.

The user request is the same; the provider prompts are different. The engine
adds shells and serializes history. Random per-arm system tags reduce reuse
from earlier runs; stable engine shells and shared provider caches can remain
warm. Bare always runs first here: **one sample is not a cache benchmark**.
Use [`long_chat_cache`](../long_chat_cache/README.md) for alternating rounds.

Answers and lengths may differ; total token ratios mix layout, reasoning,
verbosity and reuse. This script makes no quality or savings claim. No tools,
planning or coding harness are used. The existing measured experiment is in
[`appendix/opus-5.5-video-processing`](../../appendix/opus-5.5-video-processing/README.md);
these scripts do not reproduce it.

## Counts, prices and failures

| Field | Meaning |
|---|---|
| `prompt` | Provider `prompt_tokens`, including cached input |
| `cached` | `prompt_tokens_details.cached_tokens` |
| `cache_write` | `prompt_tokens_details.cache_write_tokens` |
| `completion` | Provider output tokens, including reasoning |
| `reasoning` | `completion_tokens_details.reasoning_tokens`; a subset, never add it again |
| `cost` | Provider-reported `usage.cost` (OpenRouter); otherwise `n/a` |
| `cost_listed` | Input/read/write/output tokens at the four supplied/listed rates |

`n/a` means missing, never zero. For listed cost only, an unreported cache
read/write count is conservatively priced as ordinary input: **the result can
understate an unreported cache-write premium**. `cost_listed` is an estimate,
not a bill. Cache writes can cost more than ordinary input and a single call
may write a cache it never reads. There is no guaranteed saving.
OpenRouter rates are read from its public `/models` API at runtime with the
retrieval date printed; unknown/unreachable prices remain unknown. No stale
built-in prices. Other providers need `--price`. Network/HTTP failures remain
visible and the example SDK clients do not retry; engine/provider retries can
still occur and are metered separately. Empty/no-choice answers and finish
reasons print explicitly. Engine-level normalization may hide a provider's
`length` finish reason in the final answer; inspect long-chat counts accordingly.

Answers persist in UTF-8 before console output, with encoding replacement on
restricted consoles. An engine startup failure prints the last 3000 log
characters before its temporary directory is cleaned up. A failed second arm
leaves the first answer in `--out`. The script starts and stops only its own
child processes. OS/console behavior on Windows remains unverified.

## Isolation and safety

The child receives a minimal environment, the selected provider key, explicit
endpoint settings and a temporary project directory. The meter sets the same
selected key on both outbound arms, overriding any key the engine might load
from its keyring. It never logs that key or request headers. The engine log and
SQLite are temporary; **saved answers are local files and may contain your
prompt or personal data**. Review them before sharing.

Internal names remain Italian: `X-Kairos-Conversazione` is the conversation id;
`KAIROS_USO=modello` means model service. `KAIROS_SICUREZZA=aperto` disables the
engine's refusal to send cloud prompts without a PII masking filter. **Your
unmasked prompt goes to the chosen provider.** It does not install a filter.
`KAIROS_PROFILO=cloud` selects cloud context budgets. Parent `KAIROS_*` settings
and unrelated API keys are not inherited.

## Validation and release checklist

Linux, 23 December 2026: stub CLI start, fresh `create_app()` and `start()`,
OpenAI/local URL wiring, empty answers, startup diagnostics, price arithmetic
and budget rejection are exercised by
[`test_examples_try_it_unit.py`](../../tests/test_examples_try_it_unit.py).
Tests block external sockets/DNS, including Python child processes. Stub token
counts are invented and prove wiring only. Cloud APIs and Windows are
**experimental**, pending explicitly authorized real runs.

Before publishing: run these examples from the **published wheel/tag**, not
just this checkout, against each advertised provider and on Windows. The cloud
startup fix is included by merge `21580e9b5` (includes `1b2a7f5d2`); redundant
`9bf05e036` was reverted by `08568f39f`. Neither proves a wheel already published
contains those changes.
