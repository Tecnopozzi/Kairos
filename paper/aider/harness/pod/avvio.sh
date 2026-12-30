#!/bin/bash
# Avvio del pod: per ogni modello llama-server e due gare Aider Polyglot (nudo e Kairos), watchdog.
# Lo lancia pod.py come comando del pod (l'archivio avvio.sh + gara/ arriva in AVVIO_B64):
# quando questo script esce il container si ferma e la GPU smette di costare.
# Nessun segreto nei log: niente `set -x`, il token di GitHub passa da GIT_CONFIG_*.
set -uo pipefail

: "${GARA_ID:?}" "${RAMO:?}"
VOL=${VOL:-/runpod-volume}
LAV=${LAVORO:-/workspace}
QUI=$(cd "$(dirname "$0")" && pwd)
G=$QUI/gara
OUT=$VOL/gara/$GARA_ID
MAX_ORE=${MAX_ORE:-14}
GRACE_MIN=${GRACE_MIN:-30}
IN_FILA=${IN_FILA:-0}
CTX_SLOT=${CTX_SLOT:-65536}
MODELLI=${MODELLI:-moe,denso}   # ordine di esecuzione; per ogni modello nudo e Kairos in parallelo
# 17/11: quali gare girano (modello:gara) e se i modelli girano insieme (due llama-server sulla stessa GPU).
GARE=${GARE:-moe:nudo,moe:kairos,denso:nudo}
INSIEME=${INSIEME:-1}
# Gara principale del paper: niente rete (il nudo non ce l'ha). Vedi KAIROS_RETE_IN_GARA nel motore.
export KAIROS_RETE_IN_GARA=${KAIROS_RETE_IN_GARA:-spenta}
# moe  = lo stesso GGUF della 5060 (SHA 9c964e65...): i numeri si confrontano con quelli di casa
# denso = qwen3.8 27B Q8_0 (29,05 GB); alternativa piu' veloce: Qwen3.8-27B-UD-Q6_K.gguf (21,98 GB)
CFG_moe="qwen3.6-35b-a3b unsloth/Qwen3.6-35B-A3B-GGUF ${MOE_FILE:-Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf} 8080 8081 8082"
CFG_denso="qwen3.8-27b unsloth/Qwen3.8-27B-GGUF ${DENSO_FILE:-Qwen3.8-27B-Q8_0.gguf} 8090 8091 8092"
KAIROS_URL=${KAIROS_URL:?git address of the engine: in the race, the private repository}
# Commit che porta tools/telegram_finto.py e tools/banco_dei_banchi (il ramo di Kairos non li ha:
# esegui_test.sh li copia dal worktree wt-gara-nudoverde, che sta a 79e0d7f8).
TOOLS_SHA=${TOOLS_SHA:-79e0d7f848294ee13f3e2f734e0d863cc3dba3ad}
PROVA_N=${PROVA_N:-0}
PROVA_LINGUE=${PROVA_LINGUE:-}
PARALLEL=2; [ "$IN_FILA" = 1 ] && PARALLEL=1
# 19/11: piu' Kairos insieme sullo stesso llama-server, uno per slot (proxy --slot), esercizi mescolati e divisi.
KAIROS_PARALLELI=${KAIROS_PARALLELI:-1}
SEME=${SEME:-1911}

mkdir -p "$OUT" "$LAV"
exec > >(tee -a "$OUT/avvio.log") 2>&1
echo "[avvio $(date -u +%FT%TZ)] gara=$GARA_ID ramo=$RAMO max_ore=$MAX_ORE in_fila=$IN_FILA"
# 20/11: un riavvio con lo stesso --gara-id somma la durata; il giro precedente finisce all'ultima riga di potenza.csv
if [ -f "$OUT/INIZIO" ] && [ -s "$OUT/potenza.csv" ]; then
  echo "$(cat "$OUT/INIZIO") $(date -d "$(tail -n 1 "$OUT/potenza.csv" | cut -c1-19 | tr / -)" +%s)" >> "$OUT/GIRI"
fi
INIZIO=$(date +%s)
SCADE=$(awk -v i="$INIZIO" -v h="$MAX_ORE" 'BEGIN{printf "%d", i + h * 3600}')  # MAX_ORE puo' essere decimale
echo "$INIZIO" > "$OUT/INIZIO"
# Energia (paper, E7): potenza della GPU ogni 500 ms per tutta la vita del pod. Con nudo e Kairos in parallelo
# la GPU e' condivisa: l'energia si attribuisce poi per gara col tempo di GPU dei timings di llama-server.
if command -v nvidia-smi >/dev/null; then
  nvidia-smi --query-gpu=timestamp,power.draw,utilization.gpu,memory.used --format=csv,noheader,nounits -lms 500 \
    >> "$OUT/potenza.csv" 2>/dev/null &
  echo "[energia] registro potenza pid $! (orario del container: $(date +%Z))"
fi

stato() { echo "$1" > "$OUT/STATO"; echo "[stato] $1"; }
# 19/11: pagina di stato per il VPS (porta HTTP del proxy RunPod), accesa per prima cosa. Solo STATO e
# avvio.log: niente prompt ne' chiamate (riservati). Il 19/11 il pod e' rimasto 19 min muto senza ssh.
mkdir -p /opt/stato && ln -sf "$OUT/STATO" /opt/stato/STATO && ln -sf "$OUT/avvio.log" /opt/stato/avvio.log
(cd /opt/stato && exec python3 -m http.server "${PORTA_STATO:-8000}" >/dev/null 2>&1) &
stato AVVIO
chiudi() {  # a gare finite (o tetto ore): attende lo scarico dal VPS, poi esce e il pod si ferma
  stato "${1:-FINITO}"
  local limite=$(( $(date +%s) + GRACE_MIN * 60 ))
  while [ ! -e "$OUT/SCARICATO" ] && [ "$(date +%s)" -lt "$limite" ]; do sleep 10; done
  echo "[chiusura] $( [ -e "$OUT/SCARICATO" ] && echo scaricato || echo "grace di ${GRACE_MIN} min finita" ): resto fermo"
  # 21/11: uscire faceva RIPARTIRE il container (politica di riavvio di RunPod) e la gara ricominciava un giro,
  # spendendo e riscrivendo log. A gare finite il contenitore resta acceso e fermo: lo spegne la guardia dal VPS
  # (o il suo tetto di spesa).
  exec sleep infinity
}

APT="timeout 300 apt-get -o Acquire::ForceIPv4=true -o Acquire::http::Timeout=30"  # mai piu' appesi all'avvio
command -v rsync >/dev/null || { $APT update -qq && $APT install -y -qq rsync; } >/dev/null 2>&1
copia() { if command -v rsync >/dev/null; then rsync -a "$1/" "$2/"; else mkdir -p "$2" && cp -au "$1/." "$2/"; fi; }

# --- ssh per lo scarico (il VPS entra con la sua chiave) -------------------------------------------------
if [ -n "${PUBLIC_KEY:-}" ] && [ "${SALTA_SSH:-0}" != 1 ]; then
  ( export DEBIAN_FRONTEND=noninteractive
    command -v sshd >/dev/null || { $APT update -qq && $APT install -y -qq openssh-server; }
    mkdir -p /run/sshd /root/.ssh && echo "$PUBLIC_KEY" > /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys
    /usr/sbin/sshd && echo "[ssh] sshd su" ) || echo "[ssh] NON PARTE: lo scarico andra' fatto col volume"
fi

# --- Aider (nudo) ----------------------------------------------------------------------------------------
AIDER=${AIDER_DIR:-$LAV/aider}
AIDER_SHA=${AIDER_SHA:-5dc9490bb35f9729ef2c95d00a19ccd30c26339c}
POLY_SHA=${POLY_SHA:-7e0611e}
if [ -z "${AIDER_SISTEMA:-}" ] && [ ! -d "$AIDER/.git" ]; then
  mkdir -p "$AIDER" && git -C "$AIDER" init -q && git -C "$AIDER" remote add origin https://github.com/Aider-AI/aider.git
  git -C "$AIDER" fetch -q --depth 1 origin "$AIDER_SHA" && git -C "$AIDER" checkout -q FETCH_HEAD
  git -C "$AIDER" apply "$G/aider_bench.patch" || { echo "[aider] patch non applicabile"; chiudi ERRORE_AIDER; }
fi
if [ -z "${AIDER_SISTEMA:-}" ] && [ ! -d "$LAV/aider-venv" ]; then
  uv venv -q --python 3.11 "$LAV/aider-venv"
  VIRTUAL_ENV=$LAV/aider-venv uv pip install -q -r "$G/requisiti_aider.txt" \
    && VIRTUAL_ENV=$LAV/aider-venv uv pip install -q --no-deps -e "$AIDER" \
    || { echo "[aider] installazione fallita"; rm -rf "$LAV/aider-venv"; chiudi ERRORE_AIDER; }
fi
BENCH=$LAV/bench; mkdir -p "$BENCH"
if [ ! -d "$BENCH/polyglot-benchmark" ]; then
  git clone -q https://github.com/Aider-AI/polyglot-benchmark "$BENCH/polyglot-benchmark" \
    && git -C "$BENCH/polyglot-benchmark" checkout -q "$POLY_SHA"
fi
POLY=$BENCH/polyglot-benchmark
# i comandi di test di Aider e del banco Kairos puntano a /aider/benchmark/{npm,cpp}-test.sh
[ -e /aider ] || ln -s "$AIDER" /aider || echo "[avviso] /aider non creabile (serve root)"
[ -d /npm-install/node_modules ] || echo "[avviso] /npm-install assente: i test JS non partono"
# --- Kairos ----------------------------------------------------------------------------------------------
K=$LAV/kairos
if [ -n "${GITHUB_TOKEN_POD:-}" ]; then
  export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="http.https://github.com/.extraheader" \
    GIT_CONFIG_VALUE_0="Authorization: Basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN_POD" | base64 -w0)"
fi
if [ ! -d "$K/.git" ]; then
  git clone -q --depth 1 -b "$RAMO" "$KAIROS_URL" "$K" || { echo "[kairos] clone fallito"; chiudi ERRORE_CLONE; }
fi
if [ ! -e "$K/tools/telegram_finto.py" ]; then
  git -C "$K" fetch -q --depth 1 origin "$TOOLS_SHA" \
    && git -C "$K" checkout -q FETCH_HEAD -- tools/telegram_finto.py tools/banco_dei_banchi \
    || { echo "[kairos] tools non recuperabili da $TOOLS_SHA"; chiudi ERRORE_CLONE; }
fi
git -C "$K" rev-parse HEAD > "$OUT/kairos_commit.txt" 2>/dev/null
KPY=${KAIROS_PY:-$K/.venv/bin/python}
[ -n "${KAIROS_PY:-}" ] || (cd "$K" && uv sync -q --all-extras) || { echo "[kairos] uv sync fallito"; chiudi ERRORE_KAIROS; }
# 20/11: come a casa, Dedalo deve trovare pytest (nel venv di Kairos) e jest sul PATH, o i suoi controlli non girano
"$KPY" -c "import pytest" 2>/dev/null || (cd "$K" && uv pip install -q --python "$KPY" pytest)
ln -sf /npm-install/node_modules/.bin/jest /usr/local/bin/jest 2>/dev/null
ln -sf "$(dirname "$KPY")/pytest" /usr/local/bin/pytest 2>/dev/null

# 20/11: git con un'identita' (senza, i checkpoint di Dedalo non si committavano e le gabbie restavano senza HEAD)
git config --global user.email >/dev/null 2>&1 || { git config --global user.email kairos@pod.local; git config --global user.name "Kairos pod"; }

# 20/11: Gradle scaldato prima delle gare (distribuzione e demone): il primo test Java andava in timeout (180 s)
J=$(ls -d "$POLY"/java/exercises/practice/*/ 2>/dev/null | head -1)
[ -n "$J" ] && (cd "$J" && timeout 600 ./gradlew --version >/dev/null 2>&1 && echo "[java] Gradle pronto") || echo "[java] Gradle non scaldato"

# --- elenco esercizi -------------------------------------------------------------------------------------
ELENCO=$LAV/esercizi.lista
grep -E "^(${PROVA_LINGUE:-.*})/" "$G/esercizi.lista" > "$ELENCO"
[ "$PROVA_N" -gt 0 ] && head -n "$PROVA_N" "$ELENCO" > "$ELENCO.n" && mv "$ELENCO.n" "$ELENCO"
# ordine mescolato col seme: se il tetto taglia, quelli fatti sono un campione a caso, non i primi linguaggi
# 19/11 sera: `shuf --random-source=<(yes ...)` lasciava i linguaggi raggruppati; mescolamento vero col seme
python3 -c 'import random,sys; r=open(sys.argv[1]).read().split(); random.Random(int(sys.argv[2])).shuffle(r); print("\n".join(r))' \
  "$ELENCO" "$SEME" > "$ELENCO.mescolato"
echo "[gare] $(wc -l < "$ELENCO") esercizi per gara, modelli: $MODELLI, Kairos paralleli: $KAIROS_PARALLELI"

copia_nudo() {  # $1 = modello: la cartella Aider del nudo sul volume
  local d; d=$(ls -d "$BENCH"/*--nudo_"$1" 2>/dev/null | head -1)
  [ -n "$d" ] && copia "$d" "$OUT/$1/nudo" 2>/dev/null
  return 0
}
sincronizza() {  # una gara interrotta non perde niente: tutto sul volume a ogni giro
  copia_nudo "$1"
  copia "$LAV/kairos_out_$1" "$OUT/$1/kairos" 2>/dev/null
  return 0
}

scarica_modello() {  # $1 = file, $2 = repo: sul volume, cosi' un secondo pod non lo riscarica
  local f=$1 r=$2
  M_PATH=${MODELLO_PATH:-$VOL/modelli/$f}
  [ -s "$M_PATH" ] && return 0
  mkdir -p "$(dirname "$M_PATH")"
  local url=https://huggingface.co/$r/resolve/main/$f atteso
  atteso=$(curl -sIL "$url" | tr -d '\r' | awk 'tolower($1)=="content-length:"{n=$2} END{print n}')
  echo "[modello] scarico $url ($atteso byte)"
  for i in 1 2 3 4 5; do curl -fL -C - --retry 3 -o "$M_PATH.part" "$url" && break; sleep 10; done
  [ "$(stat -c %s "$M_PATH.part" 2>/dev/null)" = "$atteso" ] || { echo "[modello] DIMENSIONE SBAGLIATA"; return 1; }
  mv "$M_PATH.part" "$M_PATH"
}

gara_nudo() {  # $1 = modello (alias in $ALIAS)
  cd "$AIDER" || return 1
  [ -z "${AIDER_SISTEMA:-}" ] && export PATH=$LAV/aider-venv/bin:$PATH
  export AIDER_DOCKER=1 AIDER_BENCHMARK_DIR=$BENCH PYTHONPATH=$AIDER \
    OPENAI_API_KEY=pod OPENAI_API_BASE=http://127.0.0.1:$P_NUDO/v1
  local kw=""; [ "$PROVA_N" -gt 0 ] && kw="--keywords $(cut -d/ -f2 "$ELENCO" | paste -sd,)"
  ${AIDER_PY:-python} benchmark/benchmark.py "nudo_$1" --cont --model "openai/$ALIAS" --edit-format whole --threads 1 --tries 2 \
    --exercises-dir polyglot-benchmark --read-model-settings "$LAV/model-settings.yml" $kw
}

sgombra_gabbia() {  # $1 = modello: fuori dalla gabbia i progetti degli esercizi chiusi (file con lo stesso nome = ambigui)
  local KO=$LAV/kairos_out_$1 g b
  mkdir -p "$LAV/gabbie_finite"
  while true; do
    for g in "$KO"/_gabbia/*-kairos_out_"$1"; do
      [ -d "$g" ] || continue
      b=$(basename "$g" -kairos_out_"$1")
      [ -f "$KO/${b%%-*}/exercises/practice/${b#*-}/.aider.results.json" ] && mv "$g" "$LAV/gabbie_finite/"
    done
    sleep 60
  done
}

gara_kairos() {  # $1 = modello, $2 = numero del Kairos (0..KAIROS_PARALLELI-1)
  local KO=$LAV/kairos_out_$1 w=${2:-0}
  cd "$K" || return 1
  [ -z "${AIDER_SISTEMA:-}" ] && export PATH=$LAV/aider-venv/bin:$PATH
  export KAIROS_LOCALROUTERS_YAML=$LAV/localrouters_pod_$1_w$w.yaml KAIROS_SCATOLA_NERA=1 KAIROS_TRACCIA_GUSCI=1 \
    KAIROS_TRACCE_DIR=$KO/tracce_w$w KAIROS_TRACCE_ROOT=$KO/tracce_w$w \
    KAIROS_SCATOLE_DB=$KO/scatole_w$w.sqlite KAIROS_RUN_ID=$GARA_ID-$1-w$w KAIROS_TAVILY_SPENTO=1 \
    KAIROS_DEDALO_COMPILATORI_IN_CONTAINER=0 HOME=${HOME:-/root} \
    KAIROS_LOCALE_TIMEOUT_S=${KAIROS_LOCALE_TIMEOUT_S:-900}  # 20/11: 170 s di casa troppo pochi con piu' Kairos o col denso
  # Flag del motore delle gare di casa (pod.py FLAG_GARA): parole KEY=VAL, nessun valore con spazi.
  [ -n "${KAIROS_GARA_FLAG:-}" ] && export $KAIROS_GARA_FLAG && echo "[kairos] flag: $KAIROS_GARA_FLAG"
  mkdir -p "$KAIROS_TRACCE_DIR"
  [ -e /opt/bench-aider/aider ] || { mkdir -p /opt/bench-aider && ln -s "$AIDER" /opt/bench-aider/aider; }
  while read -r e; do
    local lang=${e%%/*} nome=${e#*/}
    [ -f "$KO/$lang/exercises/practice/$nome/.aider.results.json" ] && continue
    [ "$(date +%s)" -ge "$SCADE" ] && return 0
    echo "[kairos:$1:w$w] $e $(date +%T)"
    timeout 3600 "$KPY" tools/banco_aider_kairos.py --tentativi 2 --no-docker \
      --esercizi "$POLY" --modello-catene "localrouter:$ALIAS" \
      --solo "$lang/exercises/practice/$nome" --uscita "$KO" > "$KO/log_${lang}_${nome}.txt" 2>&1 < /dev/null
    # ^ 19/11 sera: senza </dev/null i test (Gradle) si mangiavano la lista degli esercizi e il Kairos si fermava
    echo "[kairos:$1:w$w] $e rc=$? $(grep -oE '^\[test\] \S+: (VERDE|ROSSO|GUASTO)' "$KO/log_${lang}_${nome}.txt" | tail -1)"
  done < <(awk -v k="$KAIROS_PARALLELI" -v w="$w" 'NR % k == w' "$ELENCO.mescolato")
}

progresso() {  # $1 = modello: conteggi per la pagina di stato (niente contenuti)
  python3 - "$BENCH" "$1" "$OUT/$1" > "/opt/stato/progresso_$1.txt" 2>/dev/null <<'PY'
import glob, json, sys, time
bench, m, cartella = sys.argv[1:]
nudo = [json.load(open(f)).get("tests_outcomes") or [] for f in glob.glob(f"{bench}/*--nudo_{m}/*/exercises/practice/*/.aider.results.json")]
k = [r for f in glob.glob(f"{cartella}/gara_kairos*.log") for r in open(f, errors="replace") if " rc=" in r]
print(time.strftime("%FT%TZ", time.gmtime()))
print(f"nudo:   {len(nudo)} fatti, {sum(1 for t in nudo if True in t)} verdi")
print(f"kairos: {len(k)} fatti, {sum(1 for r in k if 'VERDE' in r)} verdi")
PY
}

riassumi() {  # $1 = modello
  mkdir -p "$OUT/$1"
  python3 "$G/riassunto.py" "$OUT/$1/nudo" "$OUT/$1/chiamate_nudo.jsonl" "$OUT/$1/riassunto_nudo.jsonl"
  cat "$OUT/$1"/chiamate_kairos_w*.jsonl > "$OUT/$1/chiamate_kairos.jsonl" 2>/dev/null
  python3 "$G/riassunto.py" "$OUT/$1/kairos" "$OUT/$1/chiamate_kairos.jsonl" "$OUT/$1/riassunto_kairos.jsonl"
}

# Un modello: llama-server, due proxy, due gare (insieme, o in fila con --in-fila), sorveglianza del tetto.
# Ritorna 0 = finito, 3 = tetto ore (il chiamante chiude), 1 = modello non partito (si passa al prossimo).
gira_modello() {
  local M=$1 cfg; cfg=CFG_$M; cfg=${!cfg:-}
  [ -n "$cfg" ] || { echo "[modello] $M sconosciuto (moe, denso)"; return 1; }
  read -r ALIAS REPO FILE P_LLAMA P_KAIROS P_NUDO <<< "$cfg"
  local FA_NUDO=0 FA_KAIROS=0 NP
  [[ ",$GARE," == *",$M:nudo,"* ]] && FA_NUDO=1
  [[ ",$GARE," == *",$M:kairos,"* ]] && FA_KAIROS=1
  [ $((FA_NUDO + FA_KAIROS)) = 0 ] && { echo "[modello] $M: nessuna gara in GARE=$GARE"; return 0; }
  NP=$((FA_NUDO + FA_KAIROS * KAIROS_PARALLELI)); [ "$IN_FILA" = 1 ] && NP=1
  mkdir -p "$LAV/slots_$M"
  mkdir -p "$OUT/$M/nudo" "$OUT/$M/kairos" "$LAV/kairos_out_$M"
  stato "MODELLO $M"
  scarica_modello "$FILE" "$REPO" || return 1
  echo "[modello] $M: $M_PATH $(stat -c %s "$M_PATH") byte"
  local LLAMA=${LLAMA_BIN:-$(command -v llama-server || echo /app/llama-server)}
  # 19/11: le librerie di llama.cpp (libllama-server-impl.so...) stanno accanto al binario, in /app
  export LD_LIBRARY_PATH=$(dirname "$LLAMA")${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
  "$LLAMA" -m "$M_PATH" --alias "$ALIAS" --host 127.0.0.1 --port "$P_LLAMA" \
    -c $((CTX_SLOT * NP)) --parallel $NP -ngl 99 -ctk q8_0 -ctv q8_0 -fa on --jinja \
    --checkpoint-min-step 0 --slot-save-path "$LAV/slots_$M" --reasoning-format deepseek \
    > "$LAV/llama_$M.log" 2>&1 &
  local LP=$! i
  for i in $(seq 1 180); do
    curl -sf "http://127.0.0.1:$P_LLAMA/health" >/dev/null && break
    kill -0 $LP 2>/dev/null || break
    sleep 5
  done
  if ! curl -sf "http://127.0.0.1:$P_LLAMA/health" >/dev/null; then
    tail -20 "$LAV/llama_$M.log"; kill $LP 2>/dev/null; return 1
  fi
  echo "[llama] $M su ($NP slot x $CTX_SLOT), gare: nudo=$FA_NUDO kairos=$FA_KAIROS"
  # 19/11: le opzioni del server sono quelle della 5060 (llama-swap: --jinja, pensiero deciso dal client).
  # Un proxy per Kairos, fisso sul suo slot: la cache di un Kairos non la tocca nessun altro. Il nudo ha l'ultimo slot.
  local PK=() w SLOT_NUDO=() ; [ "$NP" -gt 1 ] && SLOT_NUDO=(--slot $((NP - 1)))
  for w in $(seq 0 $((FA_KAIROS * KAIROS_PARALLELI - 1))); do
    local SLOT_K=(); [ "$NP" -gt 1 ] && SLOT_K=(--slot "$w")
    python3 "$G/proxy.py" --porta $((P_LLAMA + 30 + w)) --upstream "http://127.0.0.1:$P_LLAMA" \
      --log "$OUT/$M/chiamate_kairos_w$w.jsonl" "${SLOT_K[@]}" &
    PK+=($!)
    printf 'pod:\n  base: http://127.0.0.1:%s\n  key: pod\n' $((P_LLAMA + 30 + w)) > "$LAV/localrouters_pod_${M}_w$w.yaml"
  done
  python3 "$G/proxy.py" --porta "$P_NUDO" --upstream "http://127.0.0.1:$P_LLAMA" --log "$OUT/$M/chiamate_nudo.jsonl" --forza "${SLOT_NUDO[@]}" &
  local PN=$!
  sleep 1
  cat > "$LAV/model-settings.yml" <<YML
- name: openai/$ALIAS
  edit_format: whole
  weak_model_name: openai/$ALIAS
  use_temperature: false
  extra_params:
    extra_body:
      chat_template_kwargs:
        enable_thinking: false
    max_tokens: 32768
    timeout: 600
YML
  copia "$OUT/$M/kairos" "$LAV/kairos_out_$M" 2>/dev/null
  # 20/11: dal giro precedente si riprendono solo gli esercizi chiusi; gabbia ed esercizi interrotti ripartirebbero sporchi
  rm -rf "$LAV/kairos_out_$M/_gabbia"
  for d in "$LAV/kairos_out_$M"/*/exercises/practice/*/; do [ -f "$d.aider.results.json" ] || rm -rf "$d"; done
  if [ -n "$(ls -A "$OUT/$M/nudo" 2>/dev/null)" ] && [ -z "$(ls -d "$BENCH"/*--nudo_"$M" 2>/dev/null)" ]; then
    copia "$OUT/$M/nudo" "$BENCH/$(date +%F-%H-%M-%S)--nudo_$M"
  fi
  stato "GARE $M"
  local PIDS=()
  if [ "$IN_FILA" = 1 ]; then
    ( [ $FA_NUDO = 1 ] && gara_nudo "$M"; [ $FA_KAIROS = 1 ] && gara_kairos "$M" 0 ) > "$OUT/$M/gare.log" 2>&1 &
    PIDS+=($!)
  else
    [ $FA_NUDO = 1 ] && { gara_nudo "$M" > "$OUT/$M/gara_nudo.log" 2>&1 & PIDS+=($!); }
    if [ $FA_KAIROS = 1 ]; then
      sgombra_gabbia "$M" > "$OUT/$M/sgombra.log" 2>&1 & local SG=$!
      for w in $(seq 0 $((KAIROS_PARALLELI - 1))); do gara_kairos "$M" "$w" > "$OUT/$M/gara_kairos_w$w.log" 2>&1 & PIDS+=($!); done
    fi
  fi
  local rc=0 ultima=0 p vivo=1
  while [ $vivo = 1 ]; do
    vivo=0; for p in "${PIDS[@]}"; do kill -0 "$p" 2>/dev/null && vivo=1; done
    [ $vivo = 0 ] && break
    sleep 15
    if [ "$(date +%s)" -ge "$SCADE" ]; then
      echo "[tetto] $MAX_ORE ore: fermo le gare"
      for p in "${PIDS[@]}"; do pkill -TERM -P "$p" 2>/dev/null; kill -TERM "$p" 2>/dev/null; done
      sleep 5; pkill -f benchmark.py; pkill -f banco_aider_kairos.py
      rc=3; break
    fi
    if [ $(( $(date +%s) - ultima )) -ge 120 ]; then sincronizza "$M"; progresso "$M"; ultima=$(date +%s); fi
  done
  sincronizza "$M"; progresso "$M"; riassumi "$M"
  kill "${PK[@]}" $PN $LP ${SG:-} 2>/dev/null; wait $LP 2>/dev/null
  return $rc
}

ERRORI=""
if [ "$INSIEME" = 1 ]; then
  # Tutti i modelli insieme sulla stessa GPU (17/11): un llama-server per modello, porte diverse.
  declare -A PIDM=()
  for M in ${MODELLI//,/ }; do gira_modello "$M" > "$OUT/modello_$M.log" 2>&1 & PIDM[$M]=$!; done
  TETTO=0
  for M in "${!PIDM[@]}"; do
    wait "${PIDM[$M]}"; rc=$?
    [ $rc = 3 ] && TETTO=1
    [ $rc != 0 ] && [ $rc != 3 ] && ERRORI="$ERRORI $M" && echo "$M" >> "$OUT/errori.txt"
  done
  [ $TETTO = 1 ] && chiudi TETTO_ORE
else
  for M in ${MODELLI//,/ }; do
    gira_modello "$M"; rc=$?
    [ $rc = 3 ] && chiudi TETTO_ORE
    [ $rc != 0 ] && ERRORI="$ERRORI $M" && echo "$M" >> "$OUT/errori.txt"
    [ "$(date +%s)" -ge "$SCADE" ] && chiudi TETTO_ORE
  done
fi
[ -n "$ERRORI" ] && chiudi "ERRORE_MODELLI:$ERRORI"
chiudi FINITO
