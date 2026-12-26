# AGENTS.md: guide for a coding agent reviewing this repository

Kairos engine is an OpenAI-compatible HTTP server between a coding client and
a model. It adds planning, step checking and completion checks to each request
with `tools`; the tools themselves run on the client, not in the engine.
It is Python 3.12+, built on Agno (`agno==2.6.19`), package `kairos-engine`, import `kairos`.

You are probably here to answer "is this real, and does the code contain
benchmark solutions?". [README.md](README.md) is the user-facing description;
this page is for verifying the code.

The commands below were run on Linux (Ubuntu 24.04, Python 3.12, uv) on
24/12/2026, from the repository root, except where a line says otherwise.
None was run on Windows for this page.

## Where things are

| Path | What it is |
|---|---|
| `kairos/engine_cli.py` | The `kairos-engine` command (`main`). |
| `kairos/extensions/channels/openai_api.py` | The HTTP routes `/v1/models` and `/v1/chat/completions`, request validation, direct answers. |
| `kairos/extensions/channels/openai_engine.py` | The full engine for requests with `tools`: background turn, tool loop, continuations. |
| `kairos/extensions/channels/openai_tools.py` | Validation of the client's tool definitions and messages. |
| `kairos/core/` | The stable core: shell stack (`router_engine.py`, `gusci.py`, `context.py`), model calls (`llm.py`), completion checks (`verifica_completamento.py`, `fatti_test.py`), registries, extension discovery, DB. |
| `kairos/extensions/daimones/core/` | Internal roles (daimons): `demiurgo` (planner, completion judge), `dedalo` (worker), `ciclope` (step checker), `hodegos` (model routing), `cliduco` (credentials), `guardiano` (web content). |
| `kairos/extensions/providers/` | Model providers: `localrouter` (any OpenAI-compatible server), `openai`, `openrouter`, `anthropic`, `google`, `groq`, `ollama`. |
| `kairos/extensions/observability/` | Black boxes, traces, production log. |
| `kairos/config.py` | Settings and their defaults; the single source of truth for configuration. |
| `tests/` | Unit and contract tests (`*_unit.py`); `*cieco*` / `*blind*` files are tests written by a separate agent from the case description only. |
| `tools/check_imports.py` | Checks that every internal import resolves. |
| `tools/check_task_names.py` | Looks for benchmark task ids and `language/exercise` paths (what it covers and what it does not: see below). |
| `docs/` | [ARCHITECTURE.md](docs/ARCHITECTURE.md) (shells and roles, each rule with the code behind it), [USING_AS_ENDPOINT.md](docs/USING_AS_ENDPOINT.md) (endpoint reference and limits). |
| `examples/` | Client configs (Aider, opencode, Pi, Continue, curl, OpenAI SDK) and a stub model server. |
| `appendix/` | Measured experiments, with per-run records. Each appendix names its own benchmark task on purpose. |

Many internal names are Italian (`gusci` = shells, `turno` = turn,
`verifica` = check, `giudice` = judge).

## Install, test, run

The same commands work in a POSIX shell and in PowerShell:

```sh
uv sync --frozen --all-extras
uv run --all-extras python tools/check_imports.py
uv run --all-extras pytest -o addopts="" -q tests/test_engine_unit.py
uv run --all-extras pytest -o addopts="" -q tests/test_shell_shape_unit.py
```

Results on 24/12/2026: `Internal imports checked: 953; unresolved: 0`;
`6 passed`; `18 passed`. The first test file checks that every extension loads
and that every module comes from this repository; the second checks the order
of the prompt shells.

Run test files one at a time, choosing the ones for the module you are looking
at. Do not run the whole suite on a small machine (8 GB of RAM or less): leave
it to the CI. `.github/workflows/engine.yml` runs the import check and
`pytest -o addopts="" -q tests` on Ubuntu and Windows. The whole suite was not
run for this page: read the current result of each system in the Actions tab.
Windows-specific behaviour is covered by `tests/test_windows_*_unit.py`.

To run the engine without a model, use the stub backend from `examples/`
(POSIX shell; the PowerShell form is in [examples/README.md](examples/README.md)):

```sh
uv run python examples/_stub/stub_backend.py --port 8080 &
KAIROS_OPENAI_API_KEY=demo-key-0123456789 LOCALROUTER_API_BASE=http://127.0.0.1:8080/v1 \
LOCALROUTER_API_KEY=unused KAIROS_PROJECT_DIR=/tmp/kairos-stub uv run kairos-engine &
# wait until the engine listens on 127.0.0.1:9201, then:
KAIROS_OPENAI_API_KEY=demo-key-0123456789 MODEL=localrouter:stub-model sh examples/curl/chat.sh
```

The engine answers with the stub's fixed text (`stub reply (N chars received)`).
With a real model, set `LOCALROUTER_API_BASE` to its server instead
([README.md](README.md#configure)).

## Checking that no benchmark solutions are in the code

The engine was measured on public benchmarks (Aider Polyglot, SWE-bench style
tasks, Terminal-Bench). The question is whether the code recognises those
tasks or carries their answers. No script can prove the absence of a solution:
steps 1 and 2 look for names, step 3 is reading.

1. **Task ids and exercise paths.** `tools/check_task_names.py` searches every
   text file and every path (skipping `.git`, `.venv*`, `__pycache__`),
   case-insensitive:
   - always: any SWE-bench style instance id (`owner__repo-NUMBER`);
   - with `--polyglot DIR`: every Aider Polyglot exercise written as
     `language/exercise`, read from a clone of the benchmark;
   - with `--ids FILE`: every id in FILE (one per line), whole and short
     (`repo-NUMBER`).

   ```sh
   git clone --depth 1 https://github.com/Aider-AI/polyglot-benchmark.git ../polyglot-benchmark
   uv run python tools/check_task_names.py --polyglot ../polyglot-benchmark
   uv run --no-project --with datasets python -c "from datasets import load_dataset; print(*load_dataset('princeton-nlp/SWE-bench_Verified', split='test')['instance_id'], sep='\n')" > ../ids.txt
   uv run python tools/check_task_names.py --ids ../ids.txt
   ```

   Results on 24/12/2026: `225 task names checked, plus the instance-id
   pattern; found: 0` and `1000 task names checked, plus the instance-id
   pattern; found: 0` (500 ids, whole and short). Exit status 1 and one
   `file:line: name` per hit otherwise. The tool's own test is
   `tests/test_check_task_names_unit.py`.
   Windows PowerShell 5.1 writes UTF-16 with `>`, which the tool cannot read:
   use PowerShell 7 or Git Bash to create `ids.txt`.

2. **Bare exercise names.** The tool does not look for an exercise name
   without its language folder, and such names do occur. Print the ones with
   a hyphen or underscore (POSIX shell):

   ```sh
   P=$(for d in ../polyglot-benchmark/*/exercises/practice/*-*; do basename "$d"; done | sort -u | sed 's/-/[-_]/g' | paste -sd '|')
   git grep -nE "$P" -- kairos
   ```

   Result on 24/12/2026: 14 lines, all in comments or docstrings that record
   which past run led to a rule. One-word names (`wordy`, `zipper`, ...) also
   occur in comments; search them one by one, since many are ordinary words.
   A pass over the syntax tree of every `.py` file under `kairos/` on the same
   day found no hyphenated or distinctive exercise name in an identifier or in
   a string that is not a docstring. A name in a condition, a prompt or a
   lookup table would be a defect: report it.

3. **Answer-shaped code.** Read the places that decide a task is done:
   `kairos/core/verifica_completamento.py`, `kairos/core/fatti_test.py`,
   `kairos/extensions/daimones/core/demiurgo/demiurgo_giudice.py`,
   `kairos/extensions/daimones/core/ciclope/`. They should work on what the
   client's tools returned (exit status, test output, diffs), never on a
   task's name. Then read the texts given to the worker model:
   `kairos/extensions/daimones/core/dedalo/` and
   `kairos/extensions/daimones/core/demiurgo/biblioteca_dedalo.yaml` (used
   only with `KAIROS_DEMIURGO_SCRIVE_PROMPT=1`, off by default). They should
   hold working rules, never the solution of a task.

Terminal-Bench task names are not covered by the tool unless you list them in
a file for `--ids`. `appendix/` names the task it measures (`video-processing`),
and `README.md` and this page link to it: those hits are expected.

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
  startup. No `if`/`elif` on capability names inside the core.
- `kairos/config.py` is the single source of truth for settings: it imports no
  other `kairos` module, and everyone imports from it. No hard-coded paths,
  keys or hosts elsewhere. Some switches are still read from the environment
  outside it (`git grep -n "os.environ" -- kairos ":!kairos/config.py"` lists
  them): do not add more.
- Code that ends up in a prompt (`router_engine.py`, `gusci.py`,
  `context.py`, `llm.py`, role prompts under `kairos/extensions/daimones/`)
  follows the shell rules: read "The rules in one table" in
  [ARCHITECTURE.md](docs/ARCHITECTURE.md) first, and run
  `tests/test_shell_shape_unit.py` after. In short: the assistant's identity
  ("you are Kairos"), tone and voice exist only in D, never in A, B or C; A is
  identical for every call and caller; B holds facts about the person, no
  instructions; material grows only at the bottom.
- JSON written by a model is read with `json_object` from
  `kairos/extensions/tools/json_llm.py`, never with a direct `json.loads`:
  models often wrap it in a code fence. `json.loads` is fine for data that a
  program wrote.
- A number or a status is never taken from the model's prose. The code reads it
  from the source: an exit status from the process or the client's structured
  result (`kairos/core/verifica_completamento.py:execution_record`), test
  results from the literal log (`kairos/core/fatti_test.py:fatti_dai_test`).
- A fix must be valid for any user and any task. Never add code, prompt text or
  a lookup that exists for one benchmark task or one model.
- Run `uv run python tools/check_imports.py` after moving or renaming a module.
- Keep Linux and Windows working: the CI runs both.
