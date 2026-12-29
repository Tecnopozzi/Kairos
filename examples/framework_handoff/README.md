# Framework handoff cache proof
Real frameworks build HTTP requests against scripted loopback replies; `record --history native` (default) keeps the existing setup, `record --history final` keeps closed request/final exchanges ([mechanisms and quotes](HISTORY.md)).
`uv run --frozen python run.py record --history final --output requests-final.json`; omit `--history final` for native requests.
Real-server `replay --input requests.json --base-url URL --model MODEL --output measurement.json` measures reported prompt/cache tokens and prompt time; replay changes only model ID, with fixed scripted histories, and does not measure answer quality.
`uv run --frozen python server_model.py simulate --input requests.json --copies 8` is a **simulation model**, not a measurement: CPU Qwen tokenizer, cold per arm, N whole prompts including the active slot; N=1 means no prompt RAM (see [limits](HISTORY.md)).
`uv run --frozen python run.py replay --input requests-final.json --model fake --dry-run --output dry-final.json` tests transport with invented counters; targeted tests: `uv run --frozen pytest -o addopts="" -q test_framework_handoff_unit.py test_server_model_unit.py`.
