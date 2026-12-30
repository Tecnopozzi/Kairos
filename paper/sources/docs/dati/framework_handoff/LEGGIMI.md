# Framework handoff proof, RTX 5060 Ti, 28/12/2026

Raw output of `motore/examples/framework_handoff/run.py replay` (engine commit in `sha`, 020f50e8b),
qwen3.6-35b-a3b on llama.cpp (llama-swap entry `qwen3.6-35b-a3b-ctx128k`, 131072 context), `--history final`.
- `measurement-final-10.json`, `measurement-final-40.json`: third of three identical runs (materiale/claude2_2312/M273/20261228T154344).
Recomputed tokens of a call = usage.prompt_tokens - usage.prompt_tokens_details.cached_tokens.
- `measurement-native-{10,40}.json`: same proof with `--history native` (requests recorded 29/12 with `run.py record --history native`), same commit 020f50e8b, same server and model, 29/12/2026 (materiale/claude2_2312/M281_nativa/20261229T004507).
- `one-cache-10.json`: computed, not measured. Same 10-exchange requests on a server that keeps one prompt, from the server model of `motore/examples/framework_handoff/server_model.py`; written by `materiale/paper_rilascio/latex/scripts/handoff_one_cache.py`.
- `measurement-native-u5-t5.json`: `--history native --users 5 --turns 5`, users interleaved, commit 8daca0b3b (branch misure/framework-turni-2812), same server and model, 29/12/2026 (materiale/claude2_2312/M290_utenti/20261229T095629).
- `prediction-native-u5-t5.json`: computed, not measured. The same requests on the server model with a cache of 8192 MiB, written before the run. Two cases per arm: the generated reply matches the scripted one, or not.
- One user, 5 exchanges, native history: exchanges 1-5 of `measurement-native-10.json`.
- `measurement-final-u5-t5.json`: the same five-user proof with equal history (`--history final --users 5 --turns 5`), same commit 8daca0b3b, server and model, 30/12/2026 (materiale/claude2_2312/M290_utenti_final/20261230T014129); prediction written at 01:24 UTC, run started at 01:41 UTC. The server does not enforce LangGraph's `max_completion_tokens`: two of its router replies ran to 24,236 and 21,815 tokens, and the next router call of each lost its cache (about 3,000 of LangGraph's 86,101 recomputed tokens).
