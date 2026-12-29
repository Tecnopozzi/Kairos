# Is the head of the prompt always the same?

**What it shows.** Everything a server can reuse starts at the first token, so one
changed character in the head costs the whole prompt. This proof checks your
installed engine. It calls no model, costs nothing and takes less than a minute.

```sh
uv run python examples/head_identity/run.py
```

It prints pass or fail for each of these:

1. **Layout tests**: the engine's own `tests/test_shell_shape_unit.py`, one by one.
2. **Trace rules**: the engine starts for real and serves three turns of three
   clients, with a scripted model. The third client ends its session with a command.
   Each rule is applied to every call it logged.
3. **Head as sent**: the system message and the tool list of every request that left
   the engine, compared by hash: every byte counts, white space included. The tool list
   is the client's, so it is compared within each turn. Every call without the head is
   listed by name; one that is not a known separate call is a failure.

## Calls that leave without the head

With the default settings, in a turn with tools:

| Call | When | Tools | In this proof |
|---|---|---|---|
| Choice of the delivery command | Once per conversation, before anything else, if exactly one text parameter of the client's tools takes a command | the client's | yes |
| Judge of finished work | After the worker says it is done; it reads only the request, the changes, the recorded facts and the worker's last claims | none | yes |
| Translation of the answer | Only if the final answer is still in the wrong language after a second try | none | no |
| Closing | Only in the two cases below | the client's | no: it would fail |

The closing call normally continues the last prompt of the turn, head included. It
cannot in two cases, and then sends the request, the report and its task with no head:

- the model is served by a cloud provider: only the local transport keeps the last prompt;
- the last call before it declared no tools, for example the judge.

This is a known limit of the engine, not a choice.

What it costs is cache. The choice of the delivery command comes before the first call
of the conversation, so there is nothing of that conversation to lose. After any of the
others, a server that holds a single prompt may read the worker's prompt again. Two
slots (`llama-server -np 2`, with twice the `-c`) can keep both.

Outside such a turn:

- A request without tools, or with `tool_choice: "none"`, is one text call with a short
  system message of its own.
- `KAIROS_DEMIURGO_SCRIVE_PROMPT=1` (off by default) gives the planner that writes the
  worker's prompt, and that worker, their own system message instead of the head.
- `KAIROS_AUTOANALISI_MODELLO` (empty by default) adds a separate analysis of the trace.

To check traces of your own engine (start it with `KAIROS_TRACCIA_GUSCI=1`):

```sh
uv run python examples/head_identity/trace_rules.py PATH/TO/TRACE.jsonl
```
