# Kairos engine architecture: the shell engine

This page explains how the engine builds the prompt for every model call, and
which internal roles take part in a turn. Every claim names the code that
implements it, as `file:function`. Paths are relative to the repository root
(`kairos/...`). When a claim refers to a nested function, the outer function
comes first (`esegui_turno` > `verifica_con_demiurgo`).

## Why shells

A model server keeps a cache of the prompt it already computed (the KV cache
on a local server, prompt caching on a cloud API). The cache is positional: it
is reused only up to the first byte that differs from the previous request.
Change something at the top and the whole prompt is computed again. Change
something at the bottom and only the new part is computed.

So the engine builds every prompt as an ordered stack of **shells**, from the
most stable to the most volatile. Each call of a turn reuses the shells above
it and adds new material only at the bottom. The task of whoever acts now is
always the last thing the model reads.

The stack lives in `kairos/core/router_engine.py:Turno`. It grows with
`Turno.accoda`, replaces shell B with `Turno.sostituisci_b`, and replaces the
working material of a phase with its result through `Turno.pota`.

## The stack

```
A          system     same for every caller and every call: tools, faculties, shared rules
B          user*      who is writing (name, access level, own memory)
B1, B2, …  user*      conversation history, one exchange per shell, oldest first
ORA        user*      the date and the current thread (the volatile tail)
RICHIESTA  user*      the new message, verbatim (large inputs: a view plus a reader tool)
C0, C1, …  user*      only the RESULTS of the internal roles, one per shell, appended in order
task       user       the prompt of whoever acts now plus its instruction; last, then gone
work       assistant/tool  the tool loop of the role acting now; grows after its task
D          (task)     the final answer phase; the only place that speaks to the user
```

`*` On a local model each shell after A travels as its own `user` message,
prefixed with a fixed label (`kairos/core/llm.py:ETICHETTA_MATERIALE`,
`[MATERIAL — not a request: the task is at the bottom]`). The label is fixed,
so it never breaks the cache. See `kairos/core/llm.py:gusci_in_messaggi`.

The engine assembles the stack in `kairos/core/router_engine.py:esegui_turno`:
it appends `B`, `B1`, `ORA` (when there is a volatile tail) and `RICHIESTA`
(through `kairos/core/ingresso.py:riduci`), then `C` as a prunable shell. The
shells are separated by `kairos/core/llm.py:SEPARATORE_GUSCI`.

### Shell A: universal material

A is identical in every call and for every caller. It holds the tool list,
the shared rules and the roster of internal faculties. It holds no user data,
no time and no turn data. One differing token would cool the cache for
everyone.

- Built by `kairos/core/context.py:guscio_a`. It lists **all** tools at the
  admin access level so that A is the same for every caller. Access control
  happens at run time in `kairos/core/registries.py:execute_tool`.
- The decision and relay rules in A come from
  `kairos/core/gusci.py:regole_stabili`.
- On a local server, `kairos/core/llm.py:segnalibro_di_a` sends a one-token
  request at the start of a turn so that the server keeps a cache checkpoint
  right after A (switch: `KAIROS_SEGNALIBRO_A`, on by default).
- After an answer to a request without tools, `kairos/extensions/channels/openai_bookmark.py`
  sends the head and all history shells, the exchange just closed included, with one output token.
  The server cached that exchange as «request, task, generated answer»; the next turn sends it as a
  clean shell, and this call processes that shell while the user reads. No shell changes. Any new
  request closes the call's connection, and it is not sent while another turn waits (switch:
  `KAIROS_NEXT_TURN_BOOKMARK`).

### The tool header

The tool schemas sit before the system message in most chat templates. If
they change, nothing is reused. So the tool header is the same in every call
of a turn: a phase limits what it may **execute**, never what it **lists**.
See `kairos/core/context.py:strumenti_di_testa`. Exceptions exist for special
phases that run with a bare head (`kairos/core/gusci.py:TESTA_NUDA`), such as
the independent completion judge described below.

### Shell B: who is writing

B is material about the person: name, access level, own memory and the
current thread. It contains no behaviour instructions ("answer…", "you
are…", tone).

- In the model-only endpoint B is a neutral identity, `## Who is writing` plus
  the client name: `kairos/core/context.py:guscio_b_utente`.
- Person instructions are not appended to B when the voice lives in D
  (`KAIROS_CARATTERE_IN_D`, on by default):
  `kairos/core/context.py:with_person_instructions`.
- B is replaced, not appended, when the conversation moves to another thread:
  `kairos/core/router_engine.py:Turno.sostituisci_b`.

### Shells B1…Bn: history

The history is split into shells of one exchange each. Between calls of the
same turn, and between turns, these shells stay byte-identical; the next turn
appends one at the end. When the history exceeds its budget
(`KAIROS_FILONE_BUDGET_TOKEN`, default 6000), the oldest exchanges leave **in
one block**, not one by one, so the cache breaks rarely:
`kairos/core/chat_session.py:_taglia_a_budget`.

In the OpenAI endpoint, each client exchange becomes one shell:
`kairos/extensions/channels/openai_api.py:_history`. The shell opens with the
question verbatim, the same bytes it had in RICHIESTA, and the answer follows as
JSON (`_exchange_shell`). A prompt therefore repeats the previous one up to the
end of the previous question. The answer is computed again once: it was
generated after the task, and the task does not stay in the material.

### ORA: the volatile tail

ORA carries the date and the current thread name. The clock time (hours and
minutes) goes only to D. A minute that changes inside the prompt would change search queries and
answers at temperature 0. See `kairos/core/router_turno.py:_esegui` (the
`coda_volatile` and `ora_d` values) and
`kairos/core/chat_session.py:adesso_per_il_prompt`.

### RICHIESTA: the new message

The new message goes in its own shell, verbatim, as the last material before
the task. Above a size threshold (24,000 bytes, or the measured room of the
context window) the shell holds two literal portions with offsets and a
reference to the `read_request` tool, and the original stays intact for the
turn. See `kairos/core/ingresso.py:riduci` and
`kairos/core/ingresso.py:leggi_richiesta`.

### Shells C: results only

Each internal role that works on the request leaves one result in C. Its
prompt and its tool loop do not stay in the material after its step: they are
replaced by the result (`kairos/core/router_engine.py:Turno.pota`). Each
result is delimited by `kairos/core/ciclo.py:MARCATORE_RISULTATO`
(`=== CYCLE RESULT n ===`).

A result produced without any tool call is labelled
`kairos/core/ciclo.py:ETICHETTA_SENZA_STRUMENTI` ("the work described here was
NOT done"). Work that was only described does not count as work done.

When D reads C, code already written to files is replaced by a short note
(path and size): `kairos/core/router_engine.py:_c_per_d`.

### The task: last, then gone

The task is the prompt of whoever acts now plus its instruction. It exists
only in its own call and is the last thing the model reads. It is composed by
`kairos/core/router_engine.py:_compito` and sent as the final user message by
`kairos/core/llm.py:_run_agno`.

A role that works inside a phase without going through the engine (the
step checker, the file writer) takes the phase material as it is and puts its
own prompt at the bottom: `kairos/core/gusci.py:chiamata_in_fondo`. With
`istruzioni_dopo=True`, a judge reads its own instructions last, so it does not
continue the work it is judging.

Each role's task opens with its own identity, never the assistant's:
`kairos/core/gusci.py:cappello_daimon` ("NOW you are «name»").

### The work: grows only at the bottom

While a role works, its tool calls and results grow after its task. Task and
work together form the role's shell: cached while it works, removed together
when it finishes, leaving only the result in C.

Inside a role's work the engine never inserts a new `user` message. When it
must say something mid-work (the step checker, the continuation of a
truncated answer), it does so as the answer to the pending tool call, or by
sending back the conversation ending with the model's own message. On common
local chat templates a trailing user message after tool calls forces the
server to recompute almost the whole conversation. See
`kairos/core/llm.py:_run_agno` (the `prompt_nel_tool` branch) and
`kairos/core/llm.py:prosegui_agno`.

When a worker's conversation exceeds the window, the task stays whole and only
the most recent steps of the work are kept. Older steps are replaced by one
line that states their number and shows the marker `EARLIER_WORK`. A reply
made of that marker alone loads one block of older steps at the bottom. See
`kairos/core/lavoro_precedente.py`.

### Shell D: the only voice

D is the phase that writes the answer. The assistant's identity and voice
exist **only** in D: no other shell says "you are Kairos". D reads every C
result, already cached; there is no extra "summary" call.

- D's hat: `kairos/core/gusci.py:cappello_d`.
- The caller's voice instructions: `kairos/core/context.py:voce_di_kairos`.
  In the OpenAI endpoint this is the client's system prompt or the default
  "Give a clear, factual answer."
- The language of the answer is detected by code and stated in the last line
  of the task: `kairos/core/router_engine.py:_istruzione_finale`.
- D's material (facts of the turn, warnings such as "WORK NOT CONFIRMED")
  goes after the stable hat, at the bottom: `kairos/core/router_engine.py:esegui_turno`
  (final block before `esegui_d`).

## Cloud providers

The same stack works on cloud APIs. Providers that cache only on request
receive the shells as separate cache blocks:

- Anthropic system blocks, at most four breakpoints:
  `kairos/core/llm.py:_marca_i_gusci`.
- `cache_control` blocks for OpenAI-compatible routes that need them:
  `kairos/core/llm.py:blocchi_con_cache`.

Providers that cache automatically receive the shells joined into one string.

## A turn, step by step

1. **Orientation (phase C).** A reader looks at the request with the short hat
   `kairos/core/gusci.py:cappello_c` and the turn instruction
   `kairos/core/router_engine.py:_istruzione_orientamento`. It never talks to
   the user. It either hands the work to a specialist with
   `HANDOFF <name>: <what>` or raises its hand with `ANSWER: <notes>`. D writes
   the answer in both cases.
2. **Specialists (phase C).** Each specialist runs with its own hat and task at
   the bottom, does its work with tools, and leaves one result in C. Relay
   markers (`HANDOFF`, `SUMMARY`, `ASK`, `RECALL`, `OTHER THREAD`) are defined
   in `kairos/core/gusci.py:regole_stabili` and parsed by the engine.
3. **Instructions by size.** A role can ask for a longer instruction block with
   the text marker `INSTRUCTIONS: <size>`. The engine calls it again in the
   same phase with the block appended at the bottom. The parser decides the
   size, not the model: `kairos/core/router_engine.py:_ISTRUZIONI_A_TAGLIA`.
4. **Answer (phase D).** D reads all results and writes the answer:
   `kairos/core/router_engine.py:esegui_turno` > `esegui_d`.

The bridge that runs real specialists with their tools is
`kairos/core/router_turno.py:_esegui`.

## Internal roles

Internal helpers are called *daimons*. Each lives in its own folder under
`kairos/extensions/daimones/core/` and can be removed without breaking the
turn.

| Role | Name | What it does | Code |
|---|---|---|---|
| Planner | Demiurgo | Reads the whole request and hands executable work to the worker. Checks the worker's result against real signals and writes the next task when the work is not done. | `kairos/extensions/daimones/core/demiurgo/demiurgo.py:handle`, `kairos/extensions/daimones/core/demiurgo/demiurgo_client.py:prepare_client_work` |
| Worker | Dedalo | Writes and fixes code with tools. In the OpenAI endpoint its tools are the client's tools. | `kairos/extensions/daimones/core/dedalo/dedalo.py:handle`, `kairos/extensions/daimones/core/dedalo/dedalo_client.py` |
| Step checker | Ciclope | Watches the worker's steps and says whether it is making progress. Can deliver a concrete course order. Does not decide completion. | `kairos/extensions/daimones/core/ciclope/ciclope.py:giudica`, `kairos/extensions/daimones/core/ciclope/ciclope_guard.py:observe` |
| Completion judge | (Demiurgo's judge) | A short, independent call that compares the request with the source diff and recorded facts and returns DONE or NOT DONE. | `kairos/extensions/daimones/core/demiurgo/demiurgo_giudice.py` |

Other daimons serve infrastructure: Hodegos routes model calls
(`kairos/extensions/daimones/core/hodegos/`), Cliduco keeps credentials out of
prompts and logs (`.../cliduco/`), Guardiano screens web content (`.../guardiano/`).

### Planner and worker: the correction cycle

1. The worker runs one complete cycle (writes, runs checks if it can) and
   leaves its result in C.
2. The planner returns. Its task sits at the bottom, under everything already
   cached. It compares the work with the request on real signals: files
   written, command output and exit codes, tests when they exist.
3. If the work is done, the turn moves on. If not, the planner writes the task
   of the next worker cycle, aimed at the part that failed.
4. The cycle stops when a cycle brings no new signal, or when the step or time
   budget ends.

Code: `kairos/core/router_engine.py:esegui_turno` (the block guarded by
`config.DEMIURGO_CORREGGE_DEDALO`, on by default via
`KAIROS_DEMIURGO_CORREGGE_DEDALO`), the verification step
`esegui_turno` > `verifica_con_demiurgo`, the verdict parser
`kairos/core/router_engine.py:_leggi_verdetto_dedalo`, and the repeated-signal
stop (`router.dedalo_stop_segnale_ripetuto`). Mechanical gates on a DONE
verdict live in `kairos/extensions/daimones/core/demiurgo/gate_fatto.py`.

A worker that continues its previous conversation receives one fixed-form
block of new instructions at the bottom instead of a fresh restart
(`KAIROS_DEDALO_CONVERSAZIONE`, on by default):
`kairos/extensions/daimones/core/dedalo/conversazione.py`.

When a channel continuation gives a new task to Dedalo, previously read client
files are refreshed in one client command before that task reaches the worker
(`kairos/core/daimon.py:letture_per_dedalo_nuovo`,
`kairos/core/client_reads.py:refresh`). Successful literal reader calls provide
the paths, including `cd directory && reader`; subsequent commands are never
classified to infer whether their old contents remain valid. The engine does
not open those paths on its own host. The refreshed block precedes the task's
instructions and leaves the stable shells intact.

The probe runs inline through POSIX sh (including Git Bash), PowerShell or
cmd.exe, with a client-side Python interpreter. Missing or unreadable files,
oversized files and failed or incomplete probe replies produce explicit
unavailable entries. Each file has an independently delimited JSON record;
client prompts and merged diagnostics outside the markers are ignored, and a
truncated later record does not invalidate complete earlier records. The probe
counts serialized ASCII JSON bytes within 60 KiB, leaving room below a 64 KiB
client output cap, and preserves file line endings. Historical contents are
never a fallback. The existing
read window cap, recent-first selection and content deduplication still apply.
The channel counts the probe against the client step budget; it contributes
no worker action or completion evidence. No probe runs without recognized
previous reads or when fewer than eight client steps remain. Budget notices
wait for a worker command instead of holding an engine probe. Relative paths
are omitted if directory changes leave their absolute identity ambiguous;
a required relative `cwd` makes the refresh explicitly unavailable. Recursive
grep roots are not treated as files. Refresh still reads whole UTF-8 files:
reader slices, other encodings and arbitrary compound readers are not recovered.
Native Windows shell tests in
`tests/test_delivery_resume_unit.py` require a Windows runner; POSIX tests also
exercise the interpreter-unavailable and truncated-output paths.

### Step checker

The step checker runs **inside** the worker's tool loop, appended at the
bottom of the worker's work, without removing anything. The worker's prefix
stays intact, so the next worker call reuses the cache.

- It wakes every 10 tool calls (`ciclope_guard.py:PERIOD`), on a deterministic
  signal (`kairos/extensions/daimones/core/ciclope/ciclope_guard.py:wake_signal`),
  on new evidence, or while a course order is pending.
- It is called from the worker's tool loop:
  `kairos/core/daimon.py:_esegui_libero` and `kairos/core/daimon.py:_con_tetto`.
- Its answer reaches the worker as the result of the pending tool call
  (see the rule on user messages above).
- A course order lists what to stop and what to try. Later steps are marked
  executed or ignored: `ciclope_guard.py:accept_order`,
  `ciclope_guard.py:check_order`.
- It may propose "looks done", but the planner decides completion
  (`kairos/core/verifica_completamento.py` module docstring: "the Ciclope
  proposes, the Demiurgo decides").

### Completion judge

When the worker uses client tools, completion is checked by a short,
independent judge with a bare head. Its material is the request shell plus
one evidence shell (source diff, recorded facts, the worker's last claims),
each block wrapped in a tag derived from a hash of its content. Its task and
its four-field output schema (`OUTCOME`, `SIGNAL`, `HYPOTHESIS`,
`DEDALO_TASK`) come last.

Code: `kairos/extensions/daimones/core/demiurgo/demiurgo_giudice.py:request_shells`,
`demiurgo_giudice.py:request_prompt`, `demiurgo_giudice.py:recorded_facts`,
`demiurgo_giudice.py:decision`; called from
`kairos/core/router_engine.py:esegui_turno` > `verifica_con_demiurgo`. A
repeated identical evidence set reuses the previous verdict without a new
call.

## The rules in one table

| Rule | Code |
|---|---|
| The assistant exists only in D. | `kairos/core/gusci.py:cappello_d`, `kairos/core/gusci.py:cappello_daimon` |
| Whoever reads the request never talks to the user. | `kairos/core/router_engine.py:_istruzione_orientamento` |
| No behaviour prompt in B. | `kairos/core/context.py:guscio_b_utente`, `kairos/core/context.py:with_person_instructions` |
| A is identical for every call and caller. | `kairos/core/context.py:guscio_a`, `kairos/core/context.py:con_guscio_a` |
| The tool header is identical in every call of a turn. | `kairos/core/context.py:strumenti_di_testa` |
| Material grows only at the bottom; B is replaced on a thread change. | `kairos/core/router_engine.py:Turno` |
| The acting role's task is at the bottom. | `kairos/core/router_engine.py:_compito`, `kairos/core/gusci.py:chiamata_in_fondo` |
| Only the result stays in C. | `kairos/core/router_engine.py:Turno.pota` |
| Work described without tools is not work done. | `kairos/core/ciclo.py:ETICHETTA_SENZA_STRUMENTI` |
| No new user message in the middle of a role's work. | `kairos/core/llm.py:_run_agno`, `kairos/core/llm.py:prosegui_agno` |
| History is cut in blocks, not one exchange at a time. | `kairos/core/chat_session.py:_taglia_a_budget` |
| Large requests: a view plus a reader, original intact. | `kairos/core/ingresso.py:riduci`, `kairos/core/ingresso.py:leggi_richiesta` |
| Instructions by size, with a text marker, never a tool. | `kairos/core/router_engine.py:_ISTRUZIONI_A_TAGLIA` |
| A fact the code knows is never asked to the model. | e.g. `kairos/core/verifica_completamento.py:execution_record` (exit status from the process, never from prose) |

## Options that change the shape

| Variable | Default | Effect |
|---|---|---|
| `KAIROS_GUSCI_NUOVI` | `1` | Shell engine on (one message per shell on local models). |
| `KAIROS_CARATTERE_IN_D` | `1` | Voice and person instructions only in D's task. |
| `KAIROS_SEGNALIBRO_A` | `1` | One-token request at turn start to keep a cache checkpoint after A (local only). |
| `KAIROS_NEXT_TURN_BOOKMARK` | `auto` | One-token request after each answer that puts the next turn's prefix in the server's cache. `auto`: only when the server's replies carry llama.cpp `timings`. `1`: every `localrouter:` server, paid gateways included. `0`: never. Other providers never get it. |
| `KAIROS_SEGNALIBRO_FINE_PROMPT` | `0` | One-token request before each local generation to place a checkpoint at the end of the prompt. Off by default: on a measured local run the cache already covered about 90% of the prompt, while the extra requests doubled the tokens sent. See `kairos/config.py` and `kairos/extensions/providers/localrouter.py`. |
| `KAIROS_DEMIURGO_CORREGGE_DEDALO` | `1` | Planner checks each worker cycle and writes the next task. |
| `KAIROS_DEMIURGO_SCRIVE_PROMPT` | `0` | Planner writes a fresh worker prompt with a bare head and a chosen tool subset. |
| `KAIROS_DEDALO_CONVERSAZIONE` | `1` | A worker restart continues the previous conversation with one appended block. |
| `KAIROS_D_SENZA_STRUMENTI` | `0` | D runs without the tool header (saves tokens, breaks the shared prefix). |
| `KAIROS_FILONE_BUDGET_TOKEN` | `6000` | History budget before the oldest block is cut. |

## Seeing it

Set `KAIROS_TRACCIA_GUSCI=1` to write a per-call trace of the shells under
`KAIROS_TRACCE_ROOT` (default `$KAIROS_DATA_DIR/tracce`). Traces contain full
prompts: keep them private. See `kairos/extensions/observability/traccia_gusci.py`.
