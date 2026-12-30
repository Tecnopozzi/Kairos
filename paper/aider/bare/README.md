# The bare model

One folder per exercise, `<language>/<exercise>/`:

| File | Content |
|---|---|
| `chat.md` | Aider's history of the chat: request, answers, test errors sent back |
| `results.json` | Aider's result file: `tests_outcomes` has one entry per try |
| `solution/` | the code as the model left it |

`server_calls.jsonl` has one line per call, 1,023 in all, with the server's counters: `prompt` (whole input), `cache` (part read from the
cache), `generati` (output tokens), `finish`. It has no text. 536 of these calls are the exchanges in the chats; the other 487 are
not in them. They are most likely the summaries of long chats that Aider asks for on its own; their text was not recorded.

The race ran on 19 November 2026 from 13:20 to 16:48 UTC. Aider's own summary of it: 225 cases, `pass_rate_1` 20.0, `pass_rate_2` 45.8.
