# The paper: sources, data and scripts

Everything needed to rebuild the paper and every number, table and figure in it.

| Folder | Content |
|---|---|
| `latex/unico/`, `latex/unico_it/` | the paper, in English and in Italian (the original) |
| `latex/shared/` | `numeri.tex`: every number, one macro each, with its source in the comment above it; bibliography |
| `latex/scripts/build_numeri.py` | computes `numeri.tex` from the data |
| `latex/dati/` | frozen data tables; `SNAPSHOT.json` says when and from what each was taken |
| `latex/figs/` | one script and one PDF per figure |
| `sources/` | the other files the numbers are read from, under their path in the project's private repository |
| `aider/` | the Aider Polyglot race of 19 November: both arms call by call, and its harness |
| `black_boxes/` | the full recordings of the two frontier tasks |

## Rebuild

```sh
cd paper/latex
python3 -m venv /tmp/paper && /tmp/paper/bin/pip install -r requirements.txt
PYTHON=/tmp/paper/bin/python ./build.sh
```

`python scripts/build_numeri.py --check` only tells whether `numeri.tex` is what the data give.

## What you can check, and how far down

- **Framework handoff**: from the server's own counters of every call (`sources/docs/dati/framework_handoff/`). To measure again:
  `examples/framework_handoff/`.
- **Frontier tasks**: from every call to the model (`black_boxes/`).
- **Aider Polyglot, 19 November**: from the result file of each of the 225 exercises, both arms (`latex/dati/aider_pod_1911/`), and from every
  call to the model (`aider/`; `python aider/conta.py`).
- **SWE-rebench, running race**: from one row per attempt (`latex/dati/swe_attempts.csv`); the recordings are private.
- **Numbers read from a report** (`\secondary` in `numeri.tex`): the report is in `sources/`. Of internal notes only
  the lines that hold the number are published; `[...]` marks the rest.

In `sources/`, the name of the test server and the paths of the machine were replaced; no number was touched.
Files in Italian are left as they were written.
