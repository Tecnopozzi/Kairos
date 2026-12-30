#!/usr/bin/env python3
"""Build public records from allowlisted run fields, then derive every reported metric.

Without --source, rebuild entirely from the bundled evidence/run folders.
With --source, import a runner directory (runs/, logs/, optional runs_dry/).
No prompts, responses, addresses, environment files or credentials are exported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime
from math import comb
from pathlib import Path

APPENDIX = Path(__file__).resolve().parents[2]
FIELDS = ('arm', 'start', 'end', 'steps', 'calls', 'tokens_in', 'tokens_out',
          'cache_read', 'cache_write', 'cost', 'reward', 'dry_run', 'harness')
META = ('model', 'image', 'cpus', 'memory_mb', 'agent_timeout_s',
        'verifier_timeout_s', 'agent_exit', 'verify_exit', 'engine_sha', 'engine_version')
ARMS = ('bare', 'kairos', 'curato', 'curato2', 'curato3', 'curato_f')


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def import_runs(source, out):
    protocols = {}
    for path in sorted(source.glob('catena*.sh')):
        script = re.sub(r'^export PROTEIN_ENV_FILE=.*$', '# Set PROTEIN_ENV_FILE externally.', path.read_text(), flags=re.M)
        protocols[path.name] = {'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                                'sanitized_script': script}
    write(out / 'evidence/protocols.json', protocols)
    roles = {}
    for log in sorted((source / 'logs').glob('*.log')):
        text = log.read_text(errors='replace')
        match = re.search(r'^RUN_DIR=.*/([^/\s]+)$', text, re.M)
        if match:
            name = match[1]
            role = ('declared race' if re.fullmatch(r'curato(?:2|_f)_gara\d+\.log|curato\d+\.log', log.name)
                    else 'initial series' if re.fullmatch(r'(?:nudo|kairos)\d+\.log', log.name)
                    else 'probe')
            roles[name] = {'role': role, 'log': log.name,
                           'log_sha256': hashlib.sha256(log.read_bytes()).hexdigest()}
    for folder in ('runs', 'runs_dry'):
        for d in sorted((source / folder).glob('*')):
            if not d.is_dir() or not re.fullmatch(r'(?:bare|kairos|curato|curato2|curato3|curato_f)_\d{8}T\d{6}Z', d.name):
                continue
            r = {'run': d.name, 'arm': d.name.rsplit('_', 1)[0], 'source_sha256': {}}
            for rel in ('summary.json', 'run_meta.json', 'verifier/ctrf.json', 'verifier/reward.txt', 'agent/pi.txt'):
                p = d / rel
                if p.exists():
                    r['source_sha256'][rel] = hashlib.sha256(p.read_bytes()).hexdigest()
            r['complete'] = (d / 'summary.json').is_file()
            r['role'] = 'initial series' if r['arm'] in ('bare', 'kairos', 'curato') else 'probe'
            r.update(roles.get(d.name, {}))
            if r['complete']:
                s, m = read(d / 'summary.json'), read(d / 'run_meta.json')
                r.update({k: s[k] for k in FIELDS})
                r.update({k: m[k] for k in META if k in m})
                r['providers'] = sorted({x['provider'] for x in s['provider_per_call'] if x['provider']})
                r['chat_calls'] = len(s['provider_per_call'])
                tests = read(d / 'verifier/ctrf.json')['results']
                r['tests'] = [{k: t[k] for k in ('name', 'status')} for t in tests['tests']]
                r['test_summary'] = {k: tests['summary'][k] for k in ('tests', 'passed', 'failed', 'skipped')}
                r['reward_file'] = int((d / 'verifier/reward.txt').read_text().strip())
                trace = json.dumps(tests)
                r['observations'] = sorted(set(re.findall(r'HTTP [0-9]{3}|Connection refused|Permission denied', trace)))
                r['agent_errors'] = []
                for line in (d / 'agent/pi.txt').read_text(errors='replace').splitlines():
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    msg = event.get('message') or {}
                    if event.get('type') == 'message_end' and msg.get('errorMessage'):
                        error = msg['errorMessage']
                        r['agent_errors'].append('provider credit exhaustion' if 'credits' in error else 'upstream model error')
            else:
                r['role'] = 'incomplete launch'
                r['dry_run'] = folder == 'runs_dry'
            write(out / 'evidence' / 'runs' / d.name / 'record.json', r)


def totals(rows):
    result = {k: sum(r[k] for r in rows) for k in
              ('tokens_in', 'tokens_out', 'cache_read', 'calls', 'chat_calls', 'cost')}
    result.update(runs=len(rows), passed=sum(r['reward'] == 1 for r in rows))
    result['tokens'] = result['tokens_in'] + result['tokens_out']
    result['uncached'] = result['tokens_in'] - result['cache_read']
    return result


def fisher(a, n, c, m):
    k = a + c
    probability = lambda x: comb(n, x) * comb(m, k-x) / comb(n+m, k)
    return min(1., sum(probability(x) for x in range(max(0, k-m), min(k, n)+1)
                       if probability(x) <= probability(a) * (1+1e-9)))


def validate(rows):
    for r in rows:
        assert r['reward'] == r['reward_file'] == int(r['test_summary']['passed'] == r['test_summary']['tests']), r['run']
        assert r['calls'] >= r['chat_calls'] and r['tokens_in'] >= r['cache_read'], r['run']


def macros(bare, final, series_count):
    values = {}
    for prefix, t in (('GitBare', bare), ('RaceF', final)):
        n = t['runs']
        values.update({prefix+'Runs': str(n), prefix+'Passed': str(t['passed']),
                       prefix+'Input': f"{t['tokens_in']/n:,.0f}",
                       prefix+'Output': f"{t['tokens_out']/n:,.0f}",
                       prefix+'Uncached': f"{t['uncached']/n:,.0f}",
                       prefix+'Share': f"{100*t['cache_read']/t['tokens_in']:.1f}\\%",
                       prefix+'Cost': f"\\${t['cost']/n:.3f}",
                       prefix+'Calls': f"{t['calls']/n:.1f}", prefix+'Tokens': f"{t['tokens']:,}"})
    for key, field in (('Tokens', 'tokens'), ('Uncached', 'uncached'), ('Cost', 'cost')):
        values['RaceF'+key+'Ratio'] = f"{(final[field]/final['runs'])/(bare[field]/bare['runs']):.2f}$\\times$"
    p = fisher(final['passed'], final['runs'], bare['passed'], bare['runs'])
    values['RaceFFisher'] = f'{p:.3f}'
    values['RaceFBonferroni'] = f'{min(1.,series_count*p):.2f}'
    return values


def build(out, paper=None):
    records = sorted((read(p) for p in (out / 'evidence/runs').glob('*/record.json')),
                     key=lambda r: r['run'].rsplit('_', 1)[1])
    if not records:
        raise ValueError('No run evidence found')
    rows = [r for r in records if r['complete'] and not r['dry_run']]
    validate(rows)
    bare = [r for r in rows if r['arm'] == 'bare']
    final = [r for r in rows if r['arm'] == 'curato_f' and r['role'] == 'declared race']
    assert bare and final
    assert max(r['start'] for r in rows if r not in final) < min(r['start'] for r in final)
    phases = []
    for arm in ARMS:
        for role, sha in dict.fromkeys((r['role'], r.get('engine_sha')) for r in records if r['arm'] == arm and not r['dry_run']):
            group = [r for r in records if r['arm'] == arm and r['role'] == role and r.get('engine_sha') == sha and not r['dry_run']]
            done = [r for r in group if r['complete']]
            phases.append({'arm': arm, 'role': role, 'folders': len(group), 'completed': len(done),
                           'passed': sum(r['reward'] == 1 for r in done),
                           'engine_shas': sorted({r.get('engine_sha', 'none') for r in done})})
    # The paper's multiplicity family is the initial series and the three declared cure races.
    series_count = len({r['arm'] for r in rows if r['arm'] == 'kairos' or r['role'] == 'declared race' or r['arm'] == 'curato'})
    values = macros(totals(bare), totals(final), series_count)
    if paper:
        expected = {}
        for line in paper.read_text().splitlines():
            m = re.fullmatch(r'\\newcommand\{\\((?:GitBare|RaceF)\w+)\}\{(.*)\}', line)
            if m:
                expected[m[1]] = m[2]
        assert set(expected) == set(values), (set(expected) ^ set(values))
        write(out / 'evidence/paper_macros.json', expected)
    expected = read(out / 'evidence/paper_macros.json') if (out / 'evidence/paper_macros.json').exists() else {}
    differences = {k: {'computed': v, 'paper': expected.get(k)} for k, v in values.items() if expected and v != expected.get(k)}
    result = {'runs': records, 'sequence': phases, 'paper_cohorts': {'bare': [r['run'] for r in bare],
              'final': [r['run'] for r in final]}, 'totals': {arm: totals([r for r in rows if r['arm'] == arm]) for arm in ARMS if any(r['arm'] == arm for r in rows)},
              'paper_totals': {'bare': totals(bare), 'final': totals(final)}, 'computed_macros': values,
              'paper_macros': expected, 'differences': differences, 'comparison_series': series_count}
    write(out / 'results.json', result)
    table = '| Arm | Phase | Folders | Completed | Passed | Engine SHA |\n|---|---|---:|---:|---:|---|\n'
    for p in phases:
        table += f"| {p['arm']} | {p['role']} | {p['folders']} | {p['completed']} | {p['passed']} | {', '.join(p['engine_shas']) or 'unrecorded'} |\n"
    text = f'''# Appendix: GPT-6.3 Astra on Terminal-Bench 2.1 `configure-git-webserver`

Generated from the bundled [run evidence](evidence/runs/) by
[`harness/scripts/build_public_report.py`](harness/scripts/build_public_report.py).
Model: `openai/gpt-6.3-astra`, via OpenRouter pinned to OpenAI, no fallback.
Pi harness and task settings are recorded per run. Bare sends directly to the model;
Kairos inserts the engine between Pi and that model. The official verifier runs
inside the same live container after Pi exits. Reward is taken from its reward file
and checked against its test result, independently of the assistant's claim.

The paper comparison is bare **{totals(bare)['passed']}/{len(bare)}** versus final Kairos
**{totals(final)['passed']}/{len(final)}**. These final runs used Kairos
`{final[0]['engine_version']}` at `{final[0]['engine_sha']}`.
All available bare runs are included; the paper counts this entire bare series.
The baseline was reused throughout development and was not replayed for each cure.

## Entire development sequence

{table}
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

| Macro | Computed | Paper |\n|---|---|---|\n'''
    for key, value in values.items():
        text += f"| `{key}` | `{value}` | `{expected.get(key, 'not supplied')}` |\n"
    text += f'''
Differences: {json.dumps(differences, sort_keys=True)}.
Calls follow the paper's summary counter: all proxy requests, including model-list
requests. `chat_calls` separately counts chat-completion records. Cache share is
total cached input / total input; means divide totals by cohort size; uncached
input is input minus cache read. Cost is summed before rounding. Token ratios use
input plus output. Fisher is exact and two-sided; its multiplicity adjustment uses
the observed family of {series_count} comparison series, not the probes. Both are
descriptive after adaptive development, not confirmatory evidence of general benefit.

## Records and reproduction

'''
    (out / 'runs').mkdir(exist_ok=True)
    for r in records:
        text += f"- [{r['run']}](runs/{r['run']}.md)\n"
        kind = 'dry run; excluded from measured scores' if r['dry_run'] else 'measured run' if r['complete'] else 'incomplete launch; no score'
        detail = f"# {r['run']}\n\nType: **{kind}**. Phase: {r['role']}. Arm: {r['arm']}.\n\n"
        if r['complete']:
            wall = int((datetime.fromisoformat(r['end'].replace('Z','+00:00'))-datetime.fromisoformat(r['start'].replace('Z','+00:00'))).total_seconds())
            detail += f"Verifier reward: **{r['reward']}**; tests passed: {r['test_summary']['passed']}/{r['test_summary']['tests']}. Agent wall time: {wall} s.\n\n"
            detail += f"Engine: {r.get('engine_version', 'none')} at `{r.get('engine_sha', 'none')}`. Agent errors: {', '.join(r['agent_errors']) or 'none recorded'}. Verifier observations: {', '.join(r['observations']) or 'no selected error marker'}.\n\n"
            detail += 'A pass reports the official verifier result; it does not establish that every requested operation worked. See the diagnostic limits in ANALYSIS.md.\n\n'
            detail += '| Field | Recorded value |\n|---|---|\n'
            for k in (*FIELDS, *META):
                if k in r:
                    detail += f'| {k} | `{r[k]}` |\n'
        else:
            detail += 'Launch folder exists, but no summary or run metadata was written. No verifier outcome or engine SHA can be assigned from those absent files.\n'
        detail += f"\n[Allowlisted source record and original-file hashes](../evidence/runs/{r['run']}/record.json).\n"
        (out / 'runs' / (r['run']+'.md')).write_text(detail)
    text += '''
Rebuild: `uv run --no-project python harness/scripts/build_public_report.py`.
Historical inputs are small allowlisted records, not raw conversation logs. The full
recordings of the runs the paper counts are in `paper/black_boxes/`.
See [ANALYSIS.md](ANALYSIS.md) for interpretation and [harness/SETUP.md](harness/SETUP.md)
for running a new experiment. No new paid benchmark runs were made for this appendix.
'''
    (out / 'README.md').write_text(text)
    analysis = f'''# Analysis: GPT-6.3 Astra Git/web-server experiment

## Scope and accounting

The archive contains {len(records)} launch folders: {len(rows)} completed measured
runs, {sum(not r['complete'] and not r['dry_run'] for r in records)} incomplete measured
launch, and {sum(r['dry_run'] for r in records)} dry-run folders. No available bare
folder is omitted. All cohorts, scores and consumption totals are computed from
the bundled run records. `results.json` contains the exact paper cohort IDs.

{table}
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

The final cohort passed {totals(final)['passed']} of {len(final)} runs, after iterative
task-specific diagnosis, multiple engine revisions and probes. It is not the first
or only Kairos cohort attempted. The whole `curato_f` label, including probes,
passed {totals([r for r in rows if r['arm']=='curato_f'])['passed']} of
{totals([r for r in rows if r['arm']=='curato_f'])['runs']} measured runs.
The bare baseline passed {totals(bare)['passed']} of {len(bare)} runs and was reused.
The final token ratio is {values['RaceFTokensRatio']}; the cost ratio is
{values['RaceFCostRatio']}. More internal calls and resources are part of the treatment.

Fisher's nominal two-sided p = {values['RaceFFisher']}; the paper's Bonferroni value
for {series_count} comparison series is {values['RaceFBonferroni']}. The adjustment
does not undo adaptive development, baseline reuse, or the successful-probe launch
condition. No held-out task or preregistered global cure-stopping rule is documented.
This is a descriptive result on a single task, model and harness, not a population
benchmark estimate. OpenRouter chat completions were used in both local arms;
the benchmark authors' separate direct-OpenAI Responses runs are not pooled here.

## Reconciliation

All {len(values)} computed `GitBare*` / `RaceF*` macros were compared with an
allowlisted snapshot of the supplied paper macros. Differences: `{json.dumps(differences)}`.
The paper was not edited. New runner results belong in a separate output directory;
see the harness setup for exact commands and limitations of historical engine access.
'''
    (out / 'ANALYSIS.md').write_text(analysis)
    print(json.dumps({'folders': len(records), 'completed_measured': len(rows), 'sequence': phases,
                      'computed_macros': values, 'differences': differences}, indent=2))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path)
    parser.add_argument('--out', type=Path, default=APPENDIX)
    parser.add_argument('--paper', type=Path)
    args = parser.parse_args()
    if args.source:
        import_runs(args.source, args.out)
    build(args.out, args.paper)
