#!/bin/sh
# List the engine's models, then send one chat completion and one streamed one.
# Usage: KAIROS_OPENAI_API_KEY=... MODEL=localrouter:my-model sh chat.sh
set -eu
BASE="${KAIROS_BASE_URL:-http://127.0.0.1:9201/v1}"
KEY="${KAIROS_OPENAI_API_KEY:?set KAIROS_OPENAI_API_KEY to the engine key}"
MODEL="${MODEL:?set MODEL to an id from /v1/models, e.g. localrouter:my-model}"

curl -sS -H "Authorization: Bearer $KEY" "$BASE/models"
echo
curl -sS -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  "$BASE/chat/completions" \
  -d "{\"model\":\"$MODEL\",\"messages\":[{\"role\":\"user\",\"content\":\"Hello\"}]}"
echo
curl -sSN -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  "$BASE/chat/completions" \
  -d "{\"model\":\"$MODEL\",\"stream\":true,\"messages\":[{\"role\":\"user\",\"content\":\"Hello\"}]}"
