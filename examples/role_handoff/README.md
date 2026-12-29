# Four roles, one conversation

**What it shows.** A router, a worker, a reviewer and a writer take turns on the
same conversation for 30 turns. Every model call is sent in two layouts:

- `top`, the usual one: the system prompt of the acting role, then the conversation;
- `kairos`: a fixed head, then the conversation, then the prompt of the acting role,
  which disappears when that role has finished.

A server reuses only the part of a prompt that begins exactly like an earlier one.
With the role on top, every change of role changes the first line.

```sh
uv run python examples/role_handoff/run.py --model YOUR_MODEL_ID            # llama-server on :8080
uv run python examples/role_handoff/run.py --model x --dry-run              # no model
```

Output: tokens processed again, prompt time and cost per layout, and their ratio.
Cost and time: about $0.08 on a cheap OpenRouter model, 15 minutes on a local GPU
([how we estimate](../README.md#expected-cost-and-time)).

## How it is built

- The engine itself composes the 120 calls (`esegui_turno`), so the `kairos` layout
  is the one of your installed version. The `top` layout reorders the same pieces.
- `kairos` sends about 10% more characters: its head and the label the engine puts
  on each piece of material.
- The answers of the roles are scripted, so both layouts carry the same text. The
  model writes 16 tokens per call, kept in the artefact but not used.
- What changes at every turn stays at the bottom in `top` too, so that layout can
  reuse everything a fixed role prompt allows.
- A random tag at the start of each layout keeps an earlier run from warming this one.

## Reading it fairly

The result depends on how many prompts the server remembers. One slot remembers
the last one, which is the hard case for `top`. A hosted API may keep one prompt per
role, and then `top` does much better: on these 120 prompts, counting common prefixes
without a model, `top` processes 8.1 times the tokens of `kairos` with one or two prompts
remembered, and 1.4 times with four or more. Recent llama-server versions also keep old
prompts in main memory; start it with `--cache-ram 0` to measure the slot alone, and
say which one you measured.
