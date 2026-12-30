# Framework handoff cache proof
Real frameworks build HTTP requests against scripted loopback replies; `record --history native` (default) keeps the existing setup, `record --history final` keeps closed request/final exchanges ([mechanisms and quotes](HISTORY.md)).
`uv run --frozen python run.py record --history final --output requests-final.json`; omit `--history final` for native requests.
Real-server `replay --input requests.json --base-url URL --model MODEL --output measurement.json` measures reported prompt/cache tokens and prompt time; replay changes only model ID, with fixed scripted histories, and does not measure answer quality.
`uv run --frozen python server_model.py simulate --input requests.json --copies 8` is a **simulation model**, not a measurement: CPU Qwen tokenizer, cold per arm, N whole prompts including the active slot; N=1 means no prompt RAM (see [limits](HISTORY.md)).
`uv run --frozen python run.py replay --input requests-final.json --model fake --dry-run --output dry-final.json` tests transport with invented counters.
`record --users U` gives every user a separate conversation (same roles, other content from the first user message on); `replay` and `server_model.py simulate` then play turn t of user 1, user 2, ..., user U before turn t+1, on one server, with totals per arm and per user. `--copies N` is the total for all users. LangGraph draws tool-call UUIDs and its tool order at random in every process: `PYTHONHASHSEED=0` fixes the order, the UUIDs do not enter the rendered prompt.
`server_model.py simulate --cache-mib 8192` limits the kept prompts by size, as llama.cpp does with `--cache-ram` (default 8192): each one weighs its state plus up to 32 checkpoints of about 63 MiB (Qwen3.6-35B-A3B), so 8 GiB hold few of them. It is written from build b12676 and checked against a real run with evictions; `--scripted` gives the other bound, where the server's 16 generated tokens repeat the script.

## Framework configuration

- OpenAI Agents SDK runs on Chat Completions, not on the Responses API, which since GPT-6.2 appends the instructions on the server side.
- Agno has the sharing of the conversation among the members switched on; it is off by default.
- LangGraph and Agno make 280 calls at 40 exchanges, the others 160, because of the extra coordinator.
- The head of Kairos here is minimal, about 83 tokens without tools: with the real head Kairos would re-read more from the cache at every call, but it would not recompute more.

Run the unit test files one at a time in this folder:
`uv run --frozen pytest -o addopts="" -q test_framework_handoff_unit.py`, then
`uv run --frozen pytest -o addopts="" -q test_server_model_unit.py`.
The two regressions against external measured runs require directories named by
`KAIROS_HANDOFF_M248` and `KAIROS_HANDOFF_M281`; they are skipped when unset.
M248 needs `requests.json` and `measurement.json`; M281 needs
`requests-native-10.json` and `measurement-native-10.json`. Those measurements
are not bundled. The remaining tests use the bundled capture or local fixtures.
