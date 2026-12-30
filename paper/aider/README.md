# Aider Polyglot, 19-21 November 2026: both arms, call by call

The same model (`qwen3.6-35b-a3b`, 3-bit GGUF) on the 225 exercises of the Aider polyglot benchmark, two tries each, on one rented A100:
once on its own through Aider, once inside Kairos.

| Folder | Content | Size |
|---|---|---|
| [`bare/`](bare/) | the model on its own: chat, result and final code of every exercise | 23 MB |
| [`kairos/`](kairos/) | the model inside Kairos: every call to the model, one archive per exercise | 24 MB |
| [`harness/`](harness/) | the scripts that ran both arms | 0.2 MB |
| `conta.py` | recounts the race from these files | |

```sh
python conta.py            # needs Python 3.11+ and zstd; a few seconds
```

| | Bare model | Kairos |
|---|---|---|
| Passed within two tries | 103 of 225 | 139 of 225 |
| Passed at the first try | 45 | 71 |
| Input tokens | 2.8 million (Aider's counter), 4.1 million (server's counter) | 186.7 million, 86% from the cache |

## What to know before using these numbers

- **31 exercises of the Kairos arm were played twice.** It was the first time I ran a race on a rented GPU. After ten hours I saw
  too many failures: the machine I had prepared was faulty (git without an identity, pytest and jest missing, finished projects left
  in the workspace). It was a fault of the setup, mine, not of the model or the engine. I stopped the race, repaired the machine
  without touching Kairos's code (the engine commit is the same before and after), and played again the 31 failed exercises the
  fault had touched: 8 passed. The bare arm had no replay. The black boxes of the first runs are published next to the others, in
  `kairos/set_aside/`; `conta.py` also prints the counts with their first outcome.
- **The two arms did not go through the same program.** The bare model ran in Aider's own benchmark. Kairos was called directly by
  `harness/tools/banco_aider_kairos.py`, which gives it the same exercises, instructions and test commands, and the test errors after a failed first try.
- **Settings.** Bare model: temperature 0, thinking off, at most 8,192 output tokens per answer (reached 8 times). Kairos: thinking off, at most
  8,000 output tokens per answer, temperature 0 except in 985 of its 22,295 calls, where the engine raised it to 0.7.
- **Two counters for the bare model.** The server saw 1,023 calls; Aider's counter covers the 536 written in its chats. The others are most likely the
  summaries of long chats that Aider asks the model for on its own; their text was not recorded. Against the server's counter,
  the one the paper uses, Kairos sent 45.6 times the input of the bare model; against Aider's counter, 65.6 times.
- **Engine.** Kairos ran at commit `184ca8fa35c6a97a84555bd9e9ff0d1e234c5369` of the private repository, before the first public release.

The exercises come from Exercism through [Aider-AI/polyglot-benchmark](https://github.com/Aider-AI/polyglot-benchmark). These files contain
benchmark material and solutions: keep them out of training data.
