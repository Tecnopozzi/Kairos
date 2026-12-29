# One real turn, call by call

**What it shows.** One user request makes the engine call the model many times. This
proof plays one such turn and prints, for each call, the prompt tokens the server
found in cache, the ones it had to process, and the messages that were new.

```sh
uv run python examples/turn_replay/run.py --model YOUR_MODEL_ID             # llama-server on :8080
uv run python examples/turn_replay/run.py --model x --dry-run               # no model
```

The request: read three small files and add up the units per product. The files live
in the script's memory and its only tools list and read them, so nothing the model
writes is ever executed.

Cost and time: below $0.02 on a cheap OpenRouter model, 2-10 minutes on a local GPU.
The number of calls depends on the model.

## How it is built

The script starts the installed engine on a free port with an empty data folder and
puts a small recorder between it and your model server. The recorder forwards each
request and keeps the server's own counters. The key stays in the recorder: the
engine never receives it. The model server must accept `chat_template_kwargs`, so use
a local server or OpenRouter, not api.openai.com.

## Reading it fairly

- `cached` and `new` are the server's counters. "messages new/all" compares the text
  with every earlier call of the turn, whatever the server remembered. When the text
  was already sent but the server processed it again, the cache had been lost.
- The script tells the engine that your model can call tools. A Kairos you start
  yourself (0.1.1) assumes it only for a few model names, and with any other local
  model it answers without doing the work.
- The answer is checked by code and may be wrong. The completion check of 0.1.1 is
  written for code changes: it can close this reading task as "NOT DONE" even when
  the files were read and added up. The counters are valid either way.
- If the engine never calls a tool, the script says so and reports a failure.
