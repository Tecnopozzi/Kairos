# A recorded conversation, sent again

**What it shows.** 74 messages (37 exchanges) recorded in September 2026 are sent again,
turn by turn, to the bare model and to the same model behind the running engine. The
result is the share of prompt tokens the server took from its cache, and how many it
had to process, in each arm.

```sh
uv run python examples/conversation_replay/run.py --model YOUR_MODEL_ID     # llama-server on :8080
uv run python examples/conversation_replay/run.py --model x --dry-run       # no model
```

## How it is built

- The history of each turn holds the recorded answers, never the new ones: both arms get
  the same conversation in every run. The new answers are kept in the artefact but not used.
- The script starts the installed engine by itself. Both arms pass through the same
  recorder, which forces the same settings on every call (temperature 0, no thinking, same
  output limit) and keeps the server's own counters, one record per model call. The server
  must accept those fields: a local server or OpenRouter, not api.openai.com.
- A random tag in the first message keeps an earlier run from warming this one. The
  engine's fixed head comes before it: if the server still holds that head, the report says so.

## The conversation

It is in Italian. The user was **not a person**: another language model played an elderly
man writing to his assistant. The answers come from an earlier version of Kairos.
Names of people and places are replaced; the rest is as recorded, repetitions included.
The log had 75 entries: one was a night job, not a message, and is left out.
`conversation.json` holds the source's fingerprint.

## Reading it fairly

- **The share from cache is not a saving over the bare model.** A bare chat only ever
  appends, so its share is high too. Compare the `recomputed` row as well: Kairos sends
  more text (its head, a label on each piece, its task), and all of it is counted.
- No tools are offered, so the engine answers directly. Planning and checking are not
  exercised: [turn_replay](../turn_replay/README.md) shows those.
- The recorded answers replace the generated ones, so neither arm can reuse the tokens
  the model has just written. In a live chat the bare model can:
  [long_chat_cache](../long_chat_cache/README.md) measures that case.
- The messages are short. With long answers the fixed cost of Kairos weighs less.
