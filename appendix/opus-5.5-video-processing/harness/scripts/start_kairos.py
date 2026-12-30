#!/usr/bin/env python3
"""Start Kairos OpenAI channel like gara_kairos/run_one.sh, for this experiment (Pi client).

Kairos 0.1.0 openai_api.served_models() only lists LocalRouter ids. This launcher
injects the experiment OpenRouter model id into that catalogue in-process (no
worktree edit) so the harness can request openrouter:anthropic/claude-opus-5.5.
"""
from __future__ import annotations

import os
import sys


def main() -> None:
    model = os.environ.get("PROTEIN_KAIROS_MODEL", "openrouter:anthropic/claude-opus-5.5")
    os.environ.setdefault("KAIROS_OPENAI_CLIENT_STEP_LIMIT", "0")  # Pi: no turn limit

    # Keep LocalRouter YAML unused for this cloud-model arm (same idea as run_one).
    from pathlib import Path

    unused = Path(os.environ["KAIROS_DB_PATH"]).with_name("unused-routers.yaml")
    unused.write_text("localrouter: {}\n", encoding="utf-8")
    os.environ["KAIROS_LOCALROUTERS_YAML"] = str(unused)

    import json
    from pathlib import Path

    from kairos.extensions.channels import openai_api
    from kairos.extensions.channels.openai_api import OpenAIChannel

    def _served() -> list[str]:
        return [model]

    openai_api.served_models = _served  # type: ignore[assignment]

    # Debug aid for the experiment: log the first rejected request body (no secrets).
    reject_log = Path(os.environ.get("KAIROS_DATA_DIR", ".")) / "logs" / "openai_reject.jsonl"
    reject_log.parent.mkdir(parents=True, exist_ok=True)
    _orig_validate = openai_api._validate

    # Every harness -> Kairos request body as received (the client side of the black box).
    requests_log = reject_log.with_name("openai_requests.jsonl")

    def _validate_logged(body):  # type: ignore[no-untyped-def]
        with requests_log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(body, ensure_ascii=False, default=str) + "\n")
        err = _orig_validate(body)
        if err:
            safe = dict(body) if isinstance(body, dict) else {"_non_dict": repr(body)}
            with reject_log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"error": err, "body": safe}, ensure_ascii=False, default=str) + "\n")
        return err

    openai_api._validate = _validate_logged  # type: ignore[assignment]
    OpenAIChannel().start(None)


if __name__ == "__main__":
    main()
