# Is the last instruction followed as well as the first?

**What it shows.** Kairos puts the task at the bottom of the prompt. That saves work
only if the model still obeys it. Three layouts carry the same task and material:

- `top`: the task is the system prompt;
- `bottom_pointer`: the engine's fixed head says the task is at the bottom, and the
  task comes last;
- `bottom`: the task comes last and nothing announces it.

```sh
uv run python examples/adherence/run.py --model YOUR_MODEL_ID               # llama-server on :8080
uv run python examples/adherence/run.py --model YOUR_MODEL_ID --lengths 2k,8k   # a quarter of the tokens
uv run python examples/adherence/run.py --model x --dry-run                 # no model
```

60 distinct cases for each of three lengths (about 2,000, 8,000 and 30,000 tokens)
in three layouts: 540 calls at temperature 0. Cost and time: about $0.75 on a cheap
OpenRouter model, up to 3 hours 20 minutes on a local GPU.

## How it is built

- Each case is a generated log with twelve stations. The task asks for a code, a name
  in capitals, two codes joined, the highest of three readings, or a JSON object.
- The material holds two old tasks from earlier cycles, one of them on its last line.
  "old task" in the output counts the replies that obeyed one of them.
- Code decides what is right: the whole reply must be the expected one. Quotes, code
  fences and a final dot are forgiven.
- The head and the labels of `bottom_pointer` are taken from the installed engine.
- `--seed` changes all the cases. The artefact keeps task, reply and prompt hash.

## Reading it fairly

The layouts are compared case by case with the exact McNemar test, which looks only at
the cases where one is right and the other wrong. A high p does not prove they are
equal: read the 95% interval of the difference printed next to it. With 60 cases that
interval is about 3 points wide on each side at best. If all layouts are right almost
always, the cases are too easy for your model to tell them apart.
