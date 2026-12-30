#!/usr/bin/env bash
# One-shot arm runner for TB2.1 configure-git-webserver with Pi 1.5.0: ./run.sh bare|kairos
# Dry run (no paid calls, canned upstream): GITWEB_DRY_RUN=1 ./run.sh bare
# Public reference: g-harness-evals@e53f6c9, 2026-12-gpt-6.3-astra-scoreboard, astra-pi.
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "$0")" && pwd)
ARM=${1:-}
case "$ARM" in bare|kairos|curato|curato2|curato3|curato_f) ;; *)
  echo "Usage: GITWEB_DRY_RUN=1 $0 bare|kairos|curato|curato2|curato3|curato_f" >&2
  exit 2
esac

FREE=$(df -PBG / | awk 'NR==2 {gsub(/G/,"",$4); print $4}')
MIN_FREE=${GITWEB_MIN_FREE_G:-6}  # lower only for dry runs: a real run needs the 6G
if (( FREE < MIN_FREE )); then
  echo "STOP: / has ${FREE}G free (< ${MIN_FREE}G)" >&2
  exit 3
fi
mkdir -p "$ROOT/runs"
exec 9>"$ROOT/runs/.runner.lock"
flock -n 9 || { echo "STOP: another gitweb run holds the kit lock" >&2; exit 4; }

DRY=${GITWEB_DRY_RUN:-0}
[[ "$DRY" == "0" || "$DRY" == "1" ]] || { echo "GITWEB_DRY_RUN must be 0 or 1" >&2; exit 2; }
TS=$(date -u +%Y%m%dT%H%M%SZ)
RUN_DIR="$ROOT/runs/${ARM}_${TS}"
mkdir -p -- "$RUN_DIR"/{proxy,verifier,agent,logs}
TASK_DIR="$ROOT/fonti/terminal-bench-2-1/tasks/configure-git-webserver"
[[ -f "$TASK_DIR/instruction.md" ]] || { echo "missing task; see SETUP.md" >&2; exit 5; }
TASK_TEXT=$(cat -- "$TASK_DIR/instruction.md")
# Task image at the pin (scripts/frontier-harbor/pin.json task_selection.tasks.configure-git-webserver.image_digest).
IMAGE=alexgshaw/configure-git-webserver@sha256:9e48389b917fd4650dda1f64406bd7198bbf20dc1c6b0e5c4d81a3c16369f88c
# Public astra-pi trials.jsonl:174,226,278 infra confirms task limits 1 CPU / 2048 MB.
CPUS=${GITWEB_CPUS:-1}
MEMORY_MB=${GITWEB_MEMORY_MB:-2048}
AGENT_TIMEOUT=${GITWEB_AGENT_TIMEOUT:-900}     # task.toml [agent] timeout_sec
VERIFIER_TIMEOUT=900                          # task.toml [verifier] timeout_sec
PY="$ROOT/.venv/bin/python"
PI_RUNTIME="$ROOT/pi_runtime"
[[ -x "$PY" ]] || { echo "missing venv; run uv sync in $ROOT" >&2; exit 5; }
[[ -x "$PI_RUNTIME/pi/node_modules/.bin/pi" && -x "$PI_RUNTIME/node/bin/node" ]] || { echo "missing $PI_RUNTIME" >&2; exit 5; }
PI_VER=$("$PI_RUNTIME/node/bin/node" "$PI_RUNTIME/pi/node_modules/.bin/pi" --version)
[[ "$PI_VER" == "1.5.0" ]] || { echo "STOP: pi --version is $PI_VER, want 1.5.0" >&2; exit 5; }

# OpenRouter key: standard OPENROUTER_API_KEY from the environment; else read from an env file (never printed).
ENV_FILE=${PROTEIN_ENV_FILE:-$ROOT/.env}
if [[ "$DRY" == "1" ]]; then
  OPENROUTER_API_KEY="dry-run-no-key"
elif [[ -z "${OPENROUTER_API_KEY:-}" ]]; then
  OPENROUTER_API_KEY=$("$PY" - "$ENV_FILE" <<'PY'
import sys
from pathlib import Path
path = Path(sys.argv[1])
vals = {}
if path.is_file():
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        vals[k.strip()] = v.strip().strip('"').strip("'")
print(vals.get("OPENROUTER_API_KEY") or vals.get("OPEN_ROUTER_KEY") or "")
PY
)
fi
if [[ "$DRY" != "1" && -z "$OPENROUTER_API_KEY" ]]; then
  echo "STOP: OPENROUTER_API_KEY/OPEN_ROUTER_KEY missing in $ENV_FILE" >&2
  exit 6
fi
[[ -n "$OPENROUTER_API_KEY" ]] || OPENROUTER_API_KEY="dry-run-no-key"
export OPENROUTER_API_KEY

pick_port() {
  "$PY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()'
}
wait_port() {  # host port
  for _ in $(seq 1 150); do
    "$PY" -c 'import socket,sys; socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=0.2).close()' "$1" "$2" 2>/dev/null && return 0
    sleep 0.2
  done
  return 1
}

FAKE_PID=""; PROXY_PID=""; KAIROS_PID=""; SAMPLER_PID=""; CLIENT_PID=""
AGENT="gitweb-agent-$$"
CONTAINER_STARTED=0
cleanup() {
  set +e
  [[ -n "$SAMPLER_PID" ]] && kill "$SAMPLER_PID" 2>/dev/null
  [[ "$CONTAINER_STARTED" == "1" ]] && docker rm -f "$AGENT" >/dev/null 2>&1
  [[ -n "$CLIENT_PID" ]] && kill "$CLIENT_PID" 2>/dev/null
  [[ -n "$KAIROS_PID" ]] && kill "$KAIROS_PID" 2>/dev/null
  [[ -n "$PROXY_PID" ]] && kill "$PROXY_PID" 2>/dev/null
  [[ -n "$FAKE_PID" ]] && kill "$FAKE_PID" 2>/dev/null
  wait 2>/dev/null
}
trap cleanup EXIT

# Pi runs inside the task container (Harbor installed agent): it reaches the host through the bridge gateway.
# Use a dedicated bridge (also needed for --add-host).
NET=gitweb-tb21-net
docker network inspect "$NET" >/dev/null 2>&1 || docker network create --driver bridge "$NET" >/dev/null
GW=$(docker network inspect "$NET" --format '{{(index .IPAM.Config 0).Gateway}}')

if [[ "$DRY" == "1" ]]; then
  FAKE_PORT=$(pick_port)
  "$PY" "$ROOT/proxy/fake_upstream.py" --host 127.0.0.1 --port "$FAKE_PORT" \
    --ready-file "$RUN_DIR/logs/fake.ready" >"$RUN_DIR/logs/fake.log" 2>&1 &
  FAKE_PID=$!
  wait_port 127.0.0.1 "$FAKE_PORT"
  UPSTREAM="http://127.0.0.1:${FAKE_PORT}/v1"
else
  UPSTREAM="https://openrouter.ai/api/v1"
fi

PROXY_PORT=$(pick_port)
"$PY" "$ROOT/proxy/logging_proxy.py" --host "$GW" --port "$PROXY_PORT" \
  --upstream "$UPSTREAM" \
  --db "$RUN_DIR/proxy/calls.sqlite" \
  --jsonl "$RUN_DIR/proxy/calls.jsonl" \
  --pid-file "$RUN_DIR/logs/proxy.pid" \
  --ready-file "$RUN_DIR/logs/proxy.ready" >"$RUN_DIR/logs/proxy.log" 2>&1 &
PROXY_PID=$!
wait_port "$GW" "$PROXY_PORT" || { echo "proxy failed; see $RUN_DIR/logs/proxy.log" >&2; exit 8; }
PROXY_BASE="http://${GW}:${PROXY_PORT}/v1"

PI_ENDPOINT_KEY="dummy-not-a-key"   # the proxy swaps in the OpenRouter key on the host
if [[ "$ARM" == "bare" ]]; then
  MODEL="openai/gpt-6.3-astra"
  PI_BASE="$PROXY_BASE"
else
  MODEL="openrouter:openai/gpt-6.3-astra"
  KAIROS_PORT=$(pick_port)
  ENGINE_DIR=${KAIROS_ENGINE_DIR:-$(cd -- "$ROOT/../../.." && pwd)}
  # Historical arms require an explicit engine checkout; ordinary kairos runs use the current engine.
  WANT_SHA=""
  case "$ARM" in
    curato) WANT_SHA=952a2ca07e44fb00276cf9742f6ce91679f5f233 ;;
    curato2) WANT_SHA=95cb72117b06788f430f5e778d2560de0a53b475 ;;
    curato3) WANT_SHA=1dfc70dc447869d5076d2259833d61eac1d2e757 ;;
    curato_f) WANT_SHA=3d2849f17fb74403f852423380db6ed9789741de ;;
  esac
  ENGINE_PY=${UV_PROJECT_ENVIRONMENT:-$ENGINE_DIR/.venv}/bin/python
  [[ -x "$ENGINE_PY" ]] || { echo "Kairos engine venv missing: $ENGINE_PY" >&2; exit 7; }
  ENGINE_SHA=$(git -C "$ENGINE_DIR" rev-parse HEAD)
  ENGINE_VERSION=$("$ENGINE_PY" -c 'import importlib.metadata; print(importlib.metadata.version("kairos-engine"))')
  [[ -z "$WANT_SHA" || ( "$ENGINE_SHA" == "$WANT_SHA" && "$ENGINE_VERSION" == "0.1.1" ) ]] || { echo "STOP: engine must be Kairos 0.1.1 at $WANT_SHA" >&2; exit 7; }
  export KAIROS_USO=modello KAIROS_SICUREZZA=aperto KAIROS_OPENAI_MOTORE=intero KAIROS_TRACCIA_GUSCI=1
  export KAIROS_TEMPO_TURNO_S=${KAIROS_TEMPO_TURNO_S:-$AGENT_TIMEOUT}
  export KAIROS_OPENAI_HOST=127.0.0.1 KAIROS_OPENAI_PORT="$KAIROS_PORT"
  export KAIROS_DB_PATH="$RUN_DIR/endpoint.sqlite" KAIROS_DATA_DIR="$RUN_DIR/engine-data"
  export KAIROS_LOG_FILE="$RUN_DIR/endpoint-engine.log" KAIROS_TRACCE_ROOT="$RUN_DIR/traces"
  export KAIROS_PROJECT_DIR="$ENGINE_DIR"
  # Public settings through Kairos' own profile (no package edit): effort high, max_tokens 128000.
  export KAIROS_PROFILI_MODELLI_YAML="$ROOT/config/kairos_profili_modelli.yaml"
  export KAIROS_PROFILO=cloud
  export KAIROS_MAX_TOKENS_DEDALO=128000
  export KAIROS_REASONING_RETRY_STEPS=increase_cap  # no effort downgrade on truncated replies (as protein)
  export KAIROS_CONTESTO_TOKEN=1050000              # GPT-6.3 Astra context; at 65536 Dedalo gets 0 room
  export KAIROS_OPENAI_CLIENT_STEP_LIMIT=0          # Pi has no turn limit (public: no max_turns)
  export PROTEIN_KAIROS_MODEL="$MODEL"
  export OPENROUTER_API_BASE="$PROXY_BASE"
  export KAIROS_OPENAI_API_KEY
  KAIROS_OPENAI_API_KEY=$("$PY" -c 'import secrets; print(secrets.token_hex(24))')
  PI_ENDPOINT_KEY="$KAIROS_OPENAI_API_KEY"
  mkdir -p -- "$RUN_DIR/engine-data"
  (
    cd -- "$ENGINE_DIR"
    UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$ENGINE_DIR/.venv}" \
      uv run --no-sync "$ROOT/scripts/start_kairos.py"
  ) >"$RUN_DIR/endpoint.log" 2>&1 &
  KAIROS_PID=$!
  wait_port 127.0.0.1 "$KAIROS_PORT" && kill -0 "$KAIROS_PID" 2>/dev/null \
    || { echo "Kairos endpoint failed; see $RUN_DIR/endpoint.log" >&2; exit 8; }
  # Pi -> client-hop relay -> Kairos: logs the harness side of the black box and restores the
  # tool-call argument strings Pi re-serializes (Kairos 0.1.0 checks the replayed history byte for byte).
  CLIENT_PORT=$(pick_port)
  mkdir -p -- "$RUN_DIR/proxy_client"
  "$PY" "$ROOT/proxy/logging_proxy.py" --client-hop --host "$GW" --port "$CLIENT_PORT" \
    --upstream "http://127.0.0.1:${KAIROS_PORT}/v1" \
    --db "$RUN_DIR/proxy_client/calls.sqlite" --jsonl "$RUN_DIR/proxy_client/calls.jsonl" \
    >"$RUN_DIR/logs/proxy_client.log" 2>&1 &
  CLIENT_PID=$!
  wait_port "$GW" "$CLIENT_PORT" || { echo "client relay failed" >&2; exit 8; }
  PI_BASE="http://${GW}:${CLIENT_PORT}/v1"
fi

# Pi models.json (Harbor's custom provider "harbor-endpoint", model_api openai-completions).
sed -e "s|\${BASE_URL}|$PI_BASE|" -e "s|\${MODEL}|$MODEL|" "$ROOT/config/pi_models.$ARM.json" >"$RUN_DIR/models.json"

ADD_HOSTS=()
while IFS= read -r host || [[ -n "$host" ]]; do
  host=$(echo "${host%%#*}" | tr -d '[:space:]')
  [[ -n "$host" ]] && ADD_HOSTS+=(--add-host "${host}:127.0.0.1")
done <"$ROOT/config/blocked_hosts.txt"

docker run -d --name "$AGENT" --network "$NET" --cpus "$CPUS" --memory "${MEMORY_MB}m" \
  "${ADD_HOSTS[@]}" -v "$PI_RUNTIME:/opt/pi-runtime:ro" -w /app "$IMAGE" sleep infinity >/dev/null
CONTAINER_STARTED=1
docker inspect "$AGENT" >"$RUN_DIR/container_inspect.json"

# Harbor Pi.install: ensure_system_dependencies(curl) via apt, Node 22, Pi 1.5.0 (here mounted read-only).
docker exec "$AGENT" sh -c 'command -v curl >/dev/null || (apt-get update && apt-get install -y curl)' \
  >"$RUN_DIR/logs/setup.log" 2>&1
docker exec "$AGENT" mkdir -p /tmp/harbor-pi-agent /logs/agent/pi/sessions /logs/verifier
docker cp "$RUN_DIR/models.json" "$AGENT:/tmp/harbor-pi-agent/models.json"

(
  echo "ts|mem|mem_perc|cpu" >"$RUN_DIR/docker_stats.csv"
  while true; do
    line=$(docker stats --no-stream --format '{{.MemUsage}}|{{.MemPerc}}|{{.CPUPerc}}' "$AGENT" 2>/dev/null) || break
    echo "$(date -Iseconds)|$line" >>"$RUN_DIR/docker_stats.csv"
    sleep 5
  done
) &
SAMPLER_PID=$!

START_ISO=$(date -u +%Y-%m-%dT%H:%M:%SZ)
# Harbor Pi.run (0.24.0) + FrontierPi.build_cli_flags ("--" before the instruction), thinking high.
# The timeout runs inside the container so it kills Pi itself, not only the docker client.
set +e
docker exec -w /app \
  -e PATH=/opt/pi-runtime/node/bin:/opt/pi-runtime/pi/node_modules/.bin:/usr/local/bin:/usr/bin:/bin \
  -e PI_CODING_AGENT_DIR=/tmp/harbor-pi-agent -e PI_ENDPOINT_KEY="$PI_ENDPOINT_KEY" \
  -e INSTR="$TASK_TEXT" -e MODEL="$MODEL" -e AGENT_TIMEOUT="$AGENT_TIMEOUT" "$AGENT" \
  bash -c 'set -o pipefail; timeout --kill-after=30 "$AGENT_TIMEOUT" pi --print --mode json \
    --session-dir /logs/agent/pi/sessions --provider harbor-endpoint --model "$MODEL" --thinking high \
    -- "$INSTR" 2>&1 </dev/null | grep -v "\"type\":\"message_update\"" | stdbuf -oL tee /logs/agent/pi.txt' \
  >"$RUN_DIR/logs/pi.stdout" 2>"$RUN_DIR/logs/pi.stderr"
AGENT_EC=$?
set -e
END_ISO=$(date -u +%Y-%m-%dT%H:%M:%SZ)
docker cp "$AGENT:/logs/agent/." "$RUN_DIR/agent/" 2>/dev/null || true
# Export agent working files after exit; services stay alive for the verifier.
mkdir -p "$RUN_DIR/app_after"
docker exec "$AGENT" tar -C /app -cf - . | tar -C "$RUN_DIR/app_after" -xf -

kill "$SAMPLER_PID" 2>/dev/null || true; wait "$SAMPLER_PID" 2>/dev/null || true; SAMPLER_PID=""
PEAK=$(awk -F'|' 'NR>1 {print $2}' "$RUN_DIR/docker_stats.csv" | sort -h | tail -1)

# Official verifier, as Harbor runs it: tests/ copied to /tests in the agent container, test.sh from /app.
docker cp "$TASK_DIR/tests/." "$AGENT:/tests/"
set +e
docker exec -w /app "$AGENT" timeout "$VERIFIER_TIMEOUT" bash /tests/test.sh \
  >"$RUN_DIR/verifier/stdout.txt" 2>"$RUN_DIR/verifier/stderr.txt"
VERIFY_EC=$?
set -e
docker cp "$AGENT:/logs/verifier/." "$RUN_DIR/verifier/" 2>/dev/null || true
[[ -f "$RUN_DIR/verifier/reward.txt" ]] || echo 0 >"$RUN_DIR/verifier/reward.txt"
docker rm -f "$AGENT" >/dev/null 2>&1 && CONTAINER_STARTED=0

OPENROUTER_NATIVE_BASE=${OPENROUTER_NATIVE_BASE:-https://openrouter.ai/api/v1}
[[ "$DRY" == "1" ]] && OPENROUTER_NATIVE_BASE="http://127.0.0.1:${FAKE_PORT}/v1"
export OPENROUTER_NATIVE_BASE
"$PY" "$ROOT/proxy/logging_proxy.py" --finalize --host 127.0.0.1 --port 0 --upstream "$UPSTREAM" \
  --db "$RUN_DIR/proxy/calls.sqlite" --jsonl "$RUN_DIR/proxy/calls.jsonl" \
  >"$RUN_DIR/logs/finalize.log" 2>&1 || true

META_ARGS=("$RUN_DIR/run_meta.json")
if [[ "$ARM" != "bare" ]]; then
  META_ARGS+=("$ENGINE_DIR" "$ENGINE_SHA" "$ENGINE_VERSION")
fi
"$PY" - "${META_ARGS[@]}" <<PY
import json, os, sys
meta = {
  "arm": "$ARM", "model": "$MODEL", "start": "$START_ISO", "end": "$END_ISO",
  "agent_exit": $AGENT_EC, "verify_exit": $VERIFY_EC, "dry_run": "$DRY" == "1",
  "harness": "pi $PI_VER", "image": "$IMAGE", "cpus": "$CPUS", "memory_mb": "$MEMORY_MB",
  "agent_timeout_s": $AGENT_TIMEOUT, "verifier_timeout_s": $VERIFIER_TIMEOUT,
  "task": "configure-git-webserver", "kairos_registro": os.environ.get("KAIROS_REGISTRO"), "docker_stats_peak": "$PEAK", "proxy_base": "$PROXY_BASE",
  "upstream": "$UPSTREAM",
}
if len(sys.argv) == 5:
  meta["engine_dir"] = sys.argv[2]
  meta["engine_sha"] = sys.argv[3]
  meta["engine_version"] = sys.argv[4]
open(sys.argv[1], "w").write(json.dumps(meta, indent=2) + "\n")
PY

"$PY" "$ROOT/scripts/summarize.py" "$RUN_DIR" >"$RUN_DIR/logs/summary_print.json"
cat "$RUN_DIR/summary.json"
echo "RUN_DIR=$RUN_DIR"
echo "AGENT_EC=$AGENT_EC VERIFY_EC=$VERIFY_EC REWARD=$(cat "$RUN_DIR/verifier/reward.txt")"
df -h / | tail -1
