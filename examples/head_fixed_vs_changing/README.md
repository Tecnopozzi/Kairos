# The same conversation, with a head that stays or changes

**What it shows.** A 30-turn conversation is sent twice. Every request carries one line
with the current time, different at every turn. The two arms differ only in where that
line stands:

- `changing`: at the very top of the prompt;
- `fixed`: at the very bottom, after everything that does not change.

A server reuses a prompt only up to the first difference. With the line at the top,
nothing after it can be reused.

```sh
uv run python examples/head_fixed_vs_changing/run.py --model YOUR_MODEL_ID   # llama-server on :8080
uv run python examples/head_fixed_vs_changing/run.py --model x --dry-run     # no model
```

Output: prompt tokens processed again, prompt time and cost per arm, and their ratio.

## How it is built

- The installed engine composes the 30 prompts. The script then adds the line, at the
  top or at the bottom: both arms have the same characters, turn by turn.
- The answers of the conversation are scripted. The model writes 16 tokens per call,
  kept in the artefact but not used.
- The clock is invented (97 seconds between requests), so every run sends the same lines.
- A random tag, the same for the whole arm, keeps an earlier run from warming this one.

## Reading it fairly

- This measures where a changing line stands, not Kairos against another program. Any
  program that keeps its head fixed gets the same saving.
- It is the worst case for `changing`: the line changes at every request. A date changes
  once a day and costs one full read a day: try `--change-every 10`.
- The two token totals can differ by a few tokens, because a tokenizer may cut the same
  text differently in another place. The table shows both.
- The ratio grows with the length of the conversation. Quote it with the number of turns.
