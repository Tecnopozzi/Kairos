# Analysis: GPT-6.3 Astra Git/web-server experiment

## Scope and accounting

The archive contains 34 launch folders: 30 completed measured
runs, 1 incomplete measured
launch, and 3 dry-run folders. No available bare
folder is omitted. All cohorts, scores and consumption totals are computed from
the bundled run records. `results.json` contains the exact paper cohort IDs.

| Arm | Phase | Folders | Completed | Passed | Engine SHA |
|---|---|---:|---:|---:|---|
| bare | initial series | 5 | 5 | 0 | none |
| kairos | initial series | 5 | 5 | 3 | 421027b87c198c65a74ecad07a89dcb356a33c18 |
| curato | declared race | 5 | 5 | 0 | 952a2ca07e44fb00276cf9742f6ce91679f5f233 |
| curato2 | incomplete launch | 1 | 0 | 0 | unrecorded |
| curato2 | probe | 1 | 1 | 0 | ec2abe8231a9491b95ff69d092d6e43c960c64ff |
| curato2 | probe | 1 | 1 | 1 | 95cb72117b06788f430f5e778d2560de0a53b475 |
| curato2 | declared race | 5 | 5 | 3 | 95cb72117b06788f430f5e778d2560de0a53b475 |
| curato3 | probe | 1 | 1 | 0 | 1dfc70dc447869d5076d2259833d61eac1d2e757 |
| curato_f | probe | 1 | 1 | 0 | 1af640883d41f7c405c0df6421c6378a44db9215 |
| curato_f | probe | 1 | 1 | 1 | 3d2849f17fb74403f852423380db6ed9789741de |
| curato_f | declared race | 5 | 5 | 4 | 3d2849f17fb74403f852423380db6ed9789741de |

## What changed during development

- `kairos`: original released engine. The diagnostic notes report that local
  filesystem cloning was substituted for the requested SSH transport. Verifier
  successes could depend on an already published page and did not prove a fresh
  clone/push deployment worked. Reward is reported faithfully, without upgrading
  that narrow verifier result into proof of every requirement.
- `curato`: request-command facts added to the completion judge. The notes report
  that login being left to the client was interpreted as excluding the transport
  check altogether. Cleaning a test page exposed the still incomplete service.
- `curato2`: request-command facts revised to tolerate a host-only substitution,
  plus the first-edit gate cure and an engine-enforced command order. Its probes
  used different SHAs, shown separately above, before the declared race.
- `curato3`: added a final check of requested commands on the delivered state.
  The only measured probe ended in provider credit exhaustion. Its verifier
  reward remains in the archive and is not treated as an ordinary completed trial
  of that cure's effectiveness.
- `curato_f`: integrated lot-F engine with reviewed command-fact and completion
  checks, including distinguishing commands with addresses, a bounded retry order,
  and honest completion when an order remains unresolved. The first probe used
  the earlier integrated SHA and hit an upstream error. A subsequent passing
  probe on the final SHA preceded the declared race. The current runner's SHA
  default describes the final engine, not every older run under the same label.

These cure descriptions summarize the supplied diagnostic and preparation notes;
they do not independently establish a causal mechanism. Per-run numeric evidence
and engine SHAs come from the run files, not those narrative notes. The
records in this folder export only selected fields and source-file hashes. The
prompts, the tool transcripts and the verifier traces of the runs the paper
counts are in `paper/black_boxes/`; machine-specific metadata remain private.

## Interpretation and selection

The final cohort passed 4 of 5 runs, after iterative
task-specific diagnosis, multiple engine revisions and probes. It is not the first
or only Kairos cohort attempted. The whole `curato_f` label, including probes,
passed 5 of
7 measured runs.
The bare baseline passed 0 of 5 runs and was reused.
The final token ratio is 4.39$\times$; the cost ratio is
3.44$\times$. More internal calls and resources are part of the treatment.

Fisher's nominal two-sided p = 0.048; the paper's Bonferroni value
for 4 comparison series is 0.19. The adjustment
does not undo adaptive development, baseline reuse, or the successful-probe launch
condition. No held-out task or preregistered global cure-stopping rule is documented.
This is a descriptive result on a single task, model and harness, not a population
benchmark estimate. OpenRouter chat completions were used in both local arms;
the benchmark authors' separate direct-OpenAI Responses runs are not pooled here.

## Reconciliation

All 23 computed `GitBare*` / `RaceF*` macros were compared with an
allowlisted snapshot of the supplied paper macros. Differences: `{}`.
The paper was not edited. New runner results belong in a separate output directory;
see the harness setup for exact commands and limitations of historical engine access.
