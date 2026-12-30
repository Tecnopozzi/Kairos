# Astra harness setup

Run these commands from this `harness/` directory on Linux x86_64 with Bash,
Docker, curl, tar (xz support), Git, and uv (Python 3.12+). Allow at least 6 GB
free on `/` plus space for the task image. Docker must be accessible to your
user. The runner creates a dedicated bridge and runs one task container at a time.

The inputs below are downloaded separately; they are not shipped in the engine.
Pins come from the original runner and its checked-out upstream sources:
[Terminal-Bench 2.1](https://github.com/harbor-framework/terminal-bench-2-1/tree/d49e28f1e4ddd13d289e85a5f312a66750951932)
and [g-harness-evals](https://github.com/garrytan/g-harness-evals/tree/e53f6c9b16138a3d54558141f8ac36222a541400).
The latter's `scripts/frontier-harbor/pin.json` selects Pi 1.5.0;
`harnesses/pi/package-lock.json` pins its dependencies. Harbor 0.24.0's
`harbor/agents/installed/pi.py` installs that npm package with Node 22;
the original local harness used Node 22.24.0 and mounted the runtime read-only.

```bash
uv sync --frozen
mkdir -p fonti pi_runtime/node pi_runtime/pi
git clone --filter=blob:none --no-checkout \
  https://github.com/harbor-framework/terminal-bench-2-1.git fonti/terminal-bench-2-1
git -C fonti/terminal-bench-2-1 sparse-checkout set tasks/configure-git-webserver
git -C fonti/terminal-bench-2-1 checkout d49e28f1e4ddd13d289e85a5f312a66750951932

git clone --filter=blob:none --no-checkout \
  https://github.com/garrytan/g-harness-evals.git fonti/g-harness-evals
git -C fonti/g-harness-evals sparse-checkout set harnesses/pi
git -C fonti/g-harness-evals checkout e53f6c9b16138a3d54558141f8ac36222a541400
cp fonti/g-harness-evals/harnesses/pi/package{,-lock}.json pi_runtime/pi/

# Official Node distribution; verify before extracting.
curl -fL https://nodejs.org/dist/v22.24.0/node-v22.24.0-linux-x64.tar.xz \
  -o pi_runtime/node-v22.24.0-linux-x64.tar.xz
curl -fL https://nodejs.org/dist/v22.24.0/SHASUMS256.txt -o pi_runtime/SHASUMS256.txt
(cd pi_runtime && grep ' node-v22.24.0-linux-x64.tar.xz$' SHASUMS256.txt | sha256sum -c -)
tar -xJf pi_runtime/node-v22.24.0-linux-x64.tar.xz --strip-components=1 -C pi_runtime/node
PATH="$PWD/pi_runtime/node/bin:$PATH" npm ci --ignore-scripts --prefix pi_runtime/pi
pi_runtime/node/bin/node pi_runtime/pi/node_modules/.bin/pi --version  # must print 1.5.0
docker pull alexgshaw/configure-git-webserver@sha256:9e48389b917fd4650dda1f64406bd7198bbf20dc1c6b0e5c4d81a3c16369f88c

# Install the public engine three levels above this directory.
(cd ../../.. && uv sync --frozen --all-extras)
GITWEB_DRY_RUN=1 ./run.sh kairos
```

The dry run uses a canned upstream without an API key; it checks the plumbing,
not the benchmark score. It still runs Docker, Pi, the engine and the verifier.
`KAIROS_ENGINE_DIR` defaults to the engine root (`../../..` from this directory);
set it to an absolute path to test another engine checkout with its own `.venv`.
Unset `UV_PROJECT_ENVIRONMENT` unless intentionally selecting another engine venv.

For paid runs, pass `PROTEIN_ENV_FILE=/absolute/path/to/credentials.env` containing
`OPENROUTER_API_KEY=...` (or `OPEN_ROUTER_KEY=...`). Its default is `.env` beside
`run.sh`; an exported `OPENROUTER_API_KEY` takes precedence. Without a key a paid
run stops with a one-line error. Then run `./run.sh bare` or `./run.sh kairos`.
Outputs go to `runs/`. Each new run writes `summary.json`; these new results remain separate from the historical appendix.
The report builder regenerates the bundled historical appendix from its sanitized evidence;
`--source DIR --out DIR` imports a complete historical archive with its cohort logs.
The report builder also accepts `--paper FILE` to compare against the original paper macros.

Historical final arm: Kairos 0.1.1 at `3d2849f17fb74403f852423380db6ed9789741de`.
Use `KAIROS_ENGINE_DIR=/absolute/path/to/historical/engine GITWEB_DRY_RUN=1 ./run.sh curato_f`
for the pinned arm (remove the dry-run flag only for an intentional paid run).
The other historical cure labels also enforce their SHA; the ordinary `kairos` label
records whichever checkout is supplied. Old private SHAs may not exist in the public
repository: a current-engine run is a new experiment, not an exact historical replay.
Task limits: one CPU, 2048 MB, agent/verifier timeout 900 seconds. Model:
`openai/gpt-6.3-astra`, high thinking, output cap 128000, context 1050000.
OpenRouter routing is pinned to OpenAI without fallback in `proxy/logging_proxy.py`.
No benchmark source, runtime binaries, credentials, or raw conversations are bundled.
