"""Run every proof, or a chosen subset, and collect one artefact per proof.

Each proof runs in its own process, exactly as if you had typed its command.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

HERE = Path(__file__).resolve().parent
PROOFS = {
    "head_identity": "head_identity/run.py",
    "head_fixed_vs_changing": "head_fixed_vs_changing/run.py",
    "role_handoff": "role_handoff/run.py",
    "turn_replay": "turn_replay/run.py",
    "conversation_replay": "conversation_replay/run.py",
    "long_chat_cache": "long_chat_cache/bench.py",
    "adherence": "adherence/run.py",
    "try_it": "try_it/try_it.py",
    "framework_handoff": "framework_handoff/run.py",
}


def results_folder(root: Path) -> Path:
    """`<date>_<kairos-version>`, with a counter when that run already exists: nothing is overwritten."""
    name = f"{datetime.now(timezone.utc):%Y-%m-%d}_{common.engine_version()['kairos_version'] or 'unknown'}"
    folder, number = root / name, 1
    while folder.exists():
        number += 1
        folder = root / f"{name}_{number}"
    folder.mkdir(parents=True)
    return folder


def command(proof: str, args: argparse.Namespace, output: Path) -> list[str]:
    if proof == "try_it":
        return [sys.executable, str(HERE / PROOFS[proof]), "--out", str(output.with_suffix(".jsonl")),
                "--model", args.model, *(["--dry-run"] if args.dry_run else [])]
    line = [sys.executable, str(HERE / PROOFS[proof]), "--output", str(output)]
    if proof == "framework_handoff":
        line = [sys.executable, str(HERE / PROOFS[proof]), "replay", "--input", str(args.handoff_input),
                "--output", str(output)]
    if proof == "head_identity":  # it calls no model
        return line
    line += ["--base-url", args.base_url, "--model", args.model]
    line += ["--api-key-env", args.api_key_env] if args.api_key_env else []
    # Il replay conserva il corpo catturato: cambia soltanto il modello.
    line += ["--extra-body", args.extra_body] if args.extra_body and proof != "framework_handoff" else []
    line += ["--dry-run"] if args.dry_run else []
    if proof == "long_chat_cache":
        line += ["--kairos-url", args.kairos_url, "--kairos-key-env", args.kairos_key_env]
    return line


def kairos_answers(url: str) -> bool:
    try:
        httpx.get(url.rstrip("/") + "/models", timeout=5)
        return True
    except httpx.HTTPError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proofs", default=",".join(PROOFS), help="comma-separated subset of " + ", ".join(PROOFS))
    parser.add_argument("--base-url", default="http://127.0.0.1:8080/v1", help="OpenAI-compatible model server")
    parser.add_argument("--model", required=True, help="model id as the model server knows it")
    parser.add_argument("--api-key-env", default="", help="NAME of the variable holding the model server key")
    parser.add_argument("--kairos-url", default="http://127.0.0.1:9201/v1", help="a running engine, for long_chat_cache")
    parser.add_argument("--kairos-key-env", default="KAIROS_OPENAI_API_KEY")
    parser.add_argument("--extra-body", default="", metavar="JSON", help="fields added to every request to the model")
    parser.add_argument("--handoff-input", type=Path, default=HERE / "framework_handoff" / "requests.json",
                        help="framework_handoff capture to replay; record --users in its own environment first")
    parser.add_argument("--results", type=Path, default=Path("results"))
    parser.add_argument("--dry-run", action="store_true", help="fake answers and numbers, no model called")
    args = parser.parse_args(argv)
    chosen = list(dict.fromkeys(args.proofs.split(",")))
    if unknown := set(chosen) - set(PROOFS):
        parser.error("unknown proofs: " + ", ".join(sorted(unknown)))
    if "long_chat_cache" in chosen and not args.dry_run and not kairos_answers(args.kairos_url):
        parser.error(f"long_chat_cache needs a running engine and none answers at {args.kairos_url}: "
                     "start it, or choose the other proofs with --proofs")

    folder = results_folder(args.results)
    outcomes = {}
    for proof in chosen:
        print(f"\n=== {proof} ===", flush=True)
        outcomes[proof] = subprocess.run(command(proof, args, folder / f"{proof}.json")).returncode
    print(f"\nArtefacts in {folder}")
    for proof, code in outcomes.items():
        print(f"  {proof:24}{'completed' if code == 0 else f'FAILED (exit code {code})'}")
    return 1 if any(outcomes.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
