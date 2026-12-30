#!/usr/bin/env bash
# Numbers -> figures -> PDFs -> checks, from the files of this folder only. Needs Python 3.12, `pip install -r requirements.txt`,
# tar with zstd, poppler (pdffonts, pdftotext) and tectonic (https://tectonic-typesetting.github.io).
set -euo pipefail
cd "$(dirname "$0")"
py() { "${PYTHON:-python3}" "$@"; }
py scripts/build_numeri.py
for f in figs/*.py; do [ "$f" = figs/style.py ] || py "$f"; done
# tectonic warns "consistency ... main.bbl" and "rerun seems needed" on every document with a bibliography; the PDF is right.
for p in unico unico_it; do
  (cd "$p" && "${TECTONIC:-tectonic}" --keep-logs --chatter minimal main.tex 2>&1 |
    { grep -vE 'consistency problem when checking if main.bbl|TeX rerun seems needed' || true; })
done
py scripts/check_papers.py "$@"
