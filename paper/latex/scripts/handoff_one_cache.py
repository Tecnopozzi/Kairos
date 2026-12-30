"""Framework handoff on a server that keeps ONE prompt: computed with the server model, not measured.

The server model (examples/framework_handoff/server_model.py) is first checked
against the measured 10-exchange runs at the cache size of the real server (8192 MiB), then run with no RAM cache: only
the prompt in the active slot is kept. CPU only, about ten seconds. Writes sources/docs/dati/framework_handoff/one-cache-10.json.

    cd examples/framework_handoff
    UV_FROZEN=1 uv run python ../../paper/latex/scripts/handoff_one_cache.py

The requests are those of M281 (native) and M254 (final); `run.py record --history native --turns 10` writes them again.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2] / "sources"
DATA = REPO / "docs/dati/framework_handoff"
REQUESTS = {"native": "materiale/claude2_2312/M281_nativa/req/requests-native-10.json",
            "final": "materiale/claude2_2312/M254_prove/requests-final.json"}
REAL_CACHE_MIB = 8192


def main() -> int:
    sys.path.insert(0, str(Path.cwd()))
    import server_model as sm
    tokenizer = sm.PromptTokenizer()
    out: dict[str, dict] = {}
    for history, source in REQUESTS.items():
        raw = (REPO / source).read_bytes()
        capture = json.loads(raw)
        measured = json.loads((DATA / f"measurement-{history}-10.json").read_text(encoding="utf-8"))
        check = sm.validate(capture, measured, tokenizer, sm.ByteServer(tokenizer, REAL_CACHE_MIB))
        one = sm.simulate(capture, 1, tokenizer, cache_mib=0)
        out[history] = {"requests": source, "requests_sha256": hashlib.sha256(raw).hexdigest(),
                        "model_check": {"cache_mib": REAL_CACHE_MIB, **check},
                        "recomputed_tokens": {arm: row["recomputed_tokens"] for arm, row in one["arms"].items()}}
        print(history, json.dumps(out[history], indent=1))
    result = {"computed": True, "measured": False, "exchanges": 10, "prompts_kept": 1, "histories": out}
    (DATA / "one-cache-10.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
