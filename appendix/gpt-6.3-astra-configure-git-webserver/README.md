# Appendix: GPT-6.3 Astra on Terminal-Bench 2.1 `configure-git-webserver`

Generated from the bundled [run evidence](evidence/runs/) by
[`harness/scripts/build_public_report.py`](harness/scripts/build_public_report.py).
Model: `openai/gpt-6.3-astra`, via OpenRouter pinned to OpenAI, no fallback.
Pi harness and task settings are recorded per run. Bare sends directly to the model;
Kairos inserts the engine between Pi and that model. The official verifier runs
inside the same live container after Pi exits. Reward is taken from its reward file
and checked against its test result, independently of the assistant's claim.

The paper comparison is bare **0/5** versus final Kairos
**4/5**. These final runs used Kairos
`0.1.1` at `3d2849f17fb74403f852423380db6ed9789741de`.
All available bare runs are included; the paper counts this entire bare series.
The baseline was reused throughout development and was not replayed for each cure.

## Entire development sequence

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

The final declared race was played after every earlier measured run listed above.
Incomplete launches have no score; their absence of a verifier is not a failure score.
Dry runs are listed individually in results.json but excluded from this table and scores.
Every completed run, including failed probes and provider errors, remains visible.

## Selection and stopping rule

The [sanitized original chain scripts](evidence/protocols.json) document these rules.
The initial chain stopped at the first red Kairos run. A subsequent instruction
completed the original series without stopping on red. The `curato` race ran a
fixed loop without stopping on red. `curato2` had development probes before its
fixed race; its launch without summary is retained separately. `curato3` was a
single probe interrupted by provider credit exhaustion, with verifier reward retained.
The first `curato_f` probe ended in an upstream model error on an earlier engine
SHA. A later probe on the final SHA passed. Only then did the fixed final race run;
it continued through its red result. Log filenames and hashes in each evidence
record identify probe versus declared-race membership. Nothing was randomly held
out: this is a result after iterative development on this same task and baseline.
The available records show these operational rules, not a preregistered rule for
how many cures to try or when to end development. No such global stopping rule
was found in the supplied notes.

## Paper reconciliation

| Macro | Computed | Paper |
|---|---|---|
| `GitBareRuns` | `5` | `5` |
| `GitBarePassed` | `0` | `0` |
| `GitBareInput` | `95,682` | `95,682` |
| `GitBareOutput` | `3,039` | `3,039` |
| `GitBareUncached` | `11,476` | `11,476` |
| `GitBareShare` | `88.0\%` | `88.0\%` |
| `GitBareCost` | `\$0.270` | `\$0.270` |
| `GitBareCalls` | `12.4` | `12.4` |
| `GitBareTokens` | `493,609` | `493,609` |
| `RaceFRuns` | `5` | `5` |
| `RaceFPassed` | `4` | `4` |
| `RaceFInput` | `427,195` | `427,195` |
| `RaceFOutput` | `6,464` | `6,464` |
| `RaceFUncached` | `51,975` | `51,975` |
| `RaceFShare` | `87.8\%` | `87.8\%` |
| `RaceFCost` | `\$0.927` | `\$0.927` |
| `RaceFCalls` | `36.4` | `36.4` |
| `RaceFTokens` | `2,168,294` | `2,168,294` |
| `RaceFTokensRatio` | `4.39$\times$` | `4.39$\times$` |
| `RaceFUncachedRatio` | `4.53$\times$` | `4.53$\times$` |
| `RaceFCostRatio` | `3.44$\times$` | `3.44$\times$` |
| `RaceFFisher` | `0.048` | `0.048` |
| `RaceFBonferroni` | `0.19` | `0.19` |

Differences: {}.
Calls follow the paper's summary counter: all proxy requests, including model-list
requests. `chat_calls` separately counts chat-completion records. Cache share is
total cached input / total input; means divide totals by cohort size; uncached
input is input minus cache read. Cost is summed before rounding. Token ratios use
input plus output. Fisher is exact and two-sided; its multiplicity adjustment uses
the observed family of 4 comparison series, not the probes. Both are
descriptive after adaptive development, not confirmatory evidence of general benefit.

## Records and reproduction

- [bare_20261222T183514Z](runs/bare_20261222T183514Z.md)
- [kairos_20261222T183537Z](runs/kairos_20261222T183537Z.md)
- [bare_20261222T184111Z](runs/bare_20261222T184111Z.md)
- [kairos_20261222T184335Z](runs/kairos_20261222T184335Z.md)
- [bare_20261222T184836Z](runs/bare_20261222T184836Z.md)
- [kairos_20261222T185144Z](runs/kairos_20261222T185144Z.md)
- [bare_20261222T191624Z](runs/bare_20261222T191624Z.md)
- [kairos_20261222T191801Z](runs/kairos_20261222T191801Z.md)
- [kairos_20261222T192227Z](runs/kairos_20261222T192227Z.md)
- [bare_20261222T200312Z](runs/bare_20261222T200312Z.md)
- [bare_20261222T200455Z](runs/bare_20261222T200455Z.md)
- [kairos_20261222T200645Z](runs/kairos_20261222T200645Z.md)
- [curato_20261222T230538Z](runs/curato_20261222T230538Z.md)
- [curato_20261222T230928Z](runs/curato_20261222T230928Z.md)
- [curato_20261222T231254Z](runs/curato_20261222T231254Z.md)
- [curato_20261222T231622Z](runs/curato_20261222T231622Z.md)
- [curato_20261222T232029Z](runs/curato_20261222T232029Z.md)
- [curato2_20261223T023312Z](runs/curato2_20261223T023312Z.md)
- [curato2_20261223T023353Z](runs/curato2_20261223T023353Z.md)
- [curato2_20261223T023818Z](runs/curato2_20261223T023818Z.md)
- [curato2_20261223T024142Z](runs/curato2_20261223T024142Z.md)
- [curato2_20261223T024603Z](runs/curato2_20261223T024603Z.md)
- [curato2_20261223T024848Z](runs/curato2_20261223T024848Z.md)
- [curato2_20261223T025138Z](runs/curato2_20261223T025138Z.md)
- [curato2_20261223T025513Z](runs/curato2_20261223T025513Z.md)
- [curato3_20261223T030018Z](runs/curato3_20261223T030018Z.md)
- [curato_f_20261223T102836Z](runs/curato_f_20261223T102836Z.md)
- [curato_f_20261223T110743Z](runs/curato_f_20261223T110743Z.md)
- [curato_f_20261223T113400Z](runs/curato_f_20261223T113400Z.md)
- [curato_f_20261223T113756Z](runs/curato_f_20261223T113756Z.md)
- [curato_f_20261223T114135Z](runs/curato_f_20261223T114135Z.md)
- [curato_f_20261223T114459Z](runs/curato_f_20261223T114459Z.md)
- [curato_f_20261223T114713Z](runs/curato_f_20261223T114713Z.md)
- [curato_f_20261223T115022Z](runs/curato_f_20261223T115022Z.md)

Rebuild: `uv run --no-project python harness/scripts/build_public_report.py`.
Historical inputs are small allowlisted records, not raw conversation logs; original
file hashes support later private audit, not public reconstruction of removed text.
See [ANALYSIS.md](ANALYSIS.md) for interpretation and [harness/SETUP.md](harness/SETUP.md)
for running a new experiment. No new paid benchmark runs were made for this appendix.
