#!/usr/bin/env bash
# Unpack every black box (about 0.3 GB) where the scripts of paper/latex/scripts/riproduci/ look for them.
set -euo pipefail
cd "$(dirname "$0")"
to=../sources/materiale/rilascio_appendici
mkdir -p "$to"
for f in */*.tar.zst; do zstd -dcq --long=27 "$f" | tar -xf - -C "$to"; done
echo "$(ls -d "$to"/*/runs/* | wc -l) runs in $to"
