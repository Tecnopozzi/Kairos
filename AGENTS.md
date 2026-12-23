# AGENTS.md: guide for a coding agent reviewing this repository

You are probably here to answer "is this real, and does the code contain
benchmark solutions?". This page tells you where things are, how to run the
engine and its tests, and how to check for task names yourself. Read
[README.md](README.md) first: it is the user-facing description and this page
stays consistent with it.

Every command below was run on Linux (Ubuntu 24.04, Python 3.12, uv) on
23/12/2026, from the repository root.

## Where things are

| Path | What it is |
|---|---|
| `kairos/engine_cli.py` | The `kairos-engine` command (`main`). |
| `kairos/extensions/channels/openai_api.py` | The HTTP routes `/v1/models` and `/v1/chat/completions`, request validation, direct answers. |
| `kairos/extensions/channels/openai_engine.py` | The full engine for requests with `tools`: background turn, tool loop, continuations. |
| `kairos/extensions/channels/openai_tools.py` | Validation of the client's tool definitions and messages. |
| `kairos/core/` | The stable core: shell stack (`router_engine.py`, `gusci.py`, `context.py`), model calls (`llm.py`), completion checks (`verifica_completamento.py`, `fatti_test.py`), DB, config loading. |
| `kairos/extensions/daimones/core/` | Internal roles (daimons): `demiurgo` (planner, completion judge), `dedalo` (worker), `ciclope` (step checker), `hodegos` (model routing), `cliduco` (credentials), `guardiano` (web content). |
| `kairos/extensions/providers/` | Model providers: `localrouter` (any OpenAI-compatible server), `openai`, `openrouter`, `anthropic`, `google`, `groq`, `ollama`. |
| `kairos/extensions/observability/` | Black boxes, traces, production log. |
| `kairos/config.py` | Every setting and its default; the single source of truth for configuration. |
| `tests/` | Unit and contract tests (`*_unit.py`); `*cieco*` / `*blind*` files are tests written by a separate agent from the case description only. |
| `tools/check_imports.py` | Checks that every internal import resolves. |
| `tools/check_task_names.py` | Checks that no benchmark task name appears in the repository (see below). |
| `docs/` | [ARCHITECTURE.md](docs/ARCHITECTURE.md) (shells and roles, each rule with the code behind it), [USING_AS_ENDPOINT.md](docs/USING_AS_ENDPOINT.md) (endpoint reference and limits). |
| `examples/` | Client configs (Aider, opencode, Pi, Continue, curl, OpenAI SDK) and a stub model server. |
| `appendix/` | Measured experiments, with per-run records. Each appendix names its own benchmark task on purpose. |

Many internal names are Italian (`gusci` = shells, `turno` = turn,
`verifica` = check, `giudice` = judge).

## Install, test, run

```sh
uv sync --frozen --all-extras
uv run --all-extras python tools/check_imports.py
uv run --all-extras pytest -o addopts="" -q tests
```

Result of the import check on 23/12/2026: `Internal imports checked: 936;
unresolved: 0`. The tests need no model, no network and no key. The CI
(`.github/workflows/engine.yml`) runs the import check and the tests on
Ubuntu and Windows.

To run the engine without a model, use the stub backend from `examples/`
(POSIX shell; the PowerShell form is in [examples/README.md](examples/README.md)):

```sh
uv run python examples/_stub/stub_backend.py --port 8080 &
KAIROS_OPENAI_API_KEY=demo-key LOCALROUTER_API_BASE=http://127.0.0.1:8080/v1 \
LOCALROUTER_API_KEY=unused KAIROS_PROJECT_DIR=/tmp/kairos-stub uv run kairos-engine &
KAIROS_OPENAI_API_KEY=demo-key MODEL=localrouter:stub-model sh examples/curl/chat.sh
```

The engine answers with the stub's fixed text (`stub reply (N chars received)`).
With a real model, set `LOCALROUTER_API_BASE` to its server instead
([README.md](README.md#configure)).

## Checking that no benchmark solutions are in the code

The engine was measured on public benchmarks (Aider Polyglot, SWE-bench style
tasks, Terminal-Bench). A reviewer's question is whether the code recognises
those tasks or carries their answers. Two checks you can run:

1. **No task names.** `tools/check_task_names.py` searches every text file and
   every path (skipping `.git`, `.venv*`, `__pycache__`), case-insensitive:
   - always: any SWE-bench style instance id (`owner__repo-NUMBER`);
   - with `--polyglot DIR`: every Aider Polyglot exercise as
     `language/exercise`, read from a clone of the benchmark;
   - with `--ids FILE`: every id in FILE (one per line), whole and short
     (`repo-NUMBER`). Use it with the instance ids of any SWE-bench dataset.

   ```sh
   git clone --depth 1 https://github.com/Aider-AI/polyglot-benchmark.git ../polyglot-benchmark
   uv run python tools/check_task_names.py --polyglot ../polyglot-benchmark
   ```

   Result on 23/12/2026: `225 task names checked, plus the instance-id pattern; found: 0`.
   Exit status 1 and one `file:line: name` per hit otherwise.

2. **No answer-shaped code.** Read the places where the engine decides that a
   task is done: `kairos/core/verifica_completamento.py`,
   `kairos/core/fatti_test.py`, `kairos/extensions/daimones/core/demiurgo/demiurgo_giudice.py`,
   `kairos/extensions/daimones/core/ciclope/`. They work on what the client's
   tools actually returned (exit status, test output, diffs), never on the
   task's name.

Hits under `appendix/` are expected if you pass the name of the task an
appendix measures (for example Terminal-Bench `video-processing`): that is the
report, not the engine. So are the lines of `README.md` and this page that
link to that appendix.

## The shell model (gusci) in ten lines

1. A model server caches the prompt up to the first byte that changes.
2. So every prompt is a stack of layers ("shells"), most stable first.
3. A: tools and shared rules, identical for every call and caller.
4. B: who is writing. B1…Bn: history, one exchange per shell.
5. RICHIESTA: the new message, verbatim.
6. C0, C1, …: only the results of internal roles, appended in order.
7. Task: the prompt of whoever acts now, always last, then removed.
8. Work: that role's tool loop, growing at the bottom.
9. D: the final answer, the only place that speaks to the user.
10. Code: `kairos/core/router_engine.py:Turno`; the full table is in [ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Public API vs internal

Public, kept stable, documented in [USING_AS_ENDPOINT.md](docs/USING_AS_ENDPOINT.md):

- the `kairos-engine` command and the environment variables listed in
  [README.md](README.md) and USING_AS_ENDPOINT.md;
- `GET /v1/models` and `POST /v1/chat/completions` (OpenAI Chat Completions,
  with the accepted fields, error codes and limits listed there);
- the optional `X-Kairos-Conversazione` request header (keeps the history
  cache between requests of one conversation).

Internal, may change without notice: every Python module under `kairos/`,
daimon names and prompts, the trace and black-box formats, the SQLite schema,
the `KAIROS_*` thresholds not listed in the two documents above. Do not build
on them.

## Rules if you change code

- Run Python through `uv run`, from the repository root, so the project's own
  environment is used.
- Run only the tests of the modules you touched while you work:
  `uv run pytest -o addopts="" -q tests/test_<name>_unit.py`. The full suite
  is for the end, or for the CI.
- New logic gets a `tests/test_<name>_unit.py`. Do not remove or disable
  existing tests to make a build pass.
- `kairos/core/` is small and stable. A new capability (tool, channel,
  provider, hook) is a new module under `kairos/extensions/` that calls the
  matching `register_*()` from `kairos/core/registries.py` at import time;
  `kairos/core/discovery.py:discover_extensions` imports every extension at
  startup. No `if`/`elif` on names inside the core.
- Settings and their defaults live in `kairos/config.py` only; no hard-coded
  paths, keys or hosts elsewhere.
- Code that ends up in a prompt (`router_engine.py`, `gusci.py`,
  `context.py`, `llm.py`, role prompts under `kairos/extensions/daimones/`)
  follows the shell rules: read "The rules in one table" in
  [ARCHITECTURE.md](docs/ARCHITECTURE.md) before changing it. In short: never
  put volatile text above a stable shell, and only shell D speaks to the user.
- Run `uv run python tools/check_imports.py` after moving or renaming a module.
- Keep Linux and Windows working: the CI runs both.
