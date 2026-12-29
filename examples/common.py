"""Shared by every proof: the call to an OpenAI-compatible server, the counters and the artefact.

Nothing here estimates a number: totals are sums of what the servers returned.
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any, Callable

import httpx

ENGINE_DIR = Path(__file__).resolve().parents[1]


def isolate_engine() -> None:
    """Call before importing `kairos`: default settings and an empty data folder, not the caller's own."""
    if "kairos" in sys.modules:
        return
    folder = tempfile.mkdtemp(prefix="kairos-proof-")
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    for name in [name for name in os.environ if name.startswith("KAIROS_")]:
        del os.environ[name]
    os.environ |= {"KAIROS_USO": "modello", "KAIROS_PROJECT_DIR": folder, "KAIROS_DATA_DIR": folder}


# --- calls -----------------------------------------------------------------------------------

def request_body(base_url: str, model: str, messages: list[dict], max_tokens: int, *,
                 to_kairos: bool = False, temperature: float | None = None,
                 extra: dict | None = None) -> dict:
    """One chat completion with thinking off, in the dialect of the server behind `base_url`."""
    body: dict[str, Any] = {"model": model, "messages": messages}
    if temperature is not None:
        body["temperature"] = temperature
    host = httpx.URL(base_url).host
    if not to_kairos and host == "api.openai.com":  # rejects unknown fields, and max_tokens on new models
        body["max_completion_tokens"] = max_tokens
    else:
        body |= {"max_tokens": max_tokens, "chat_template_kwargs": {"enable_thinking": False}}
        if not to_kairos and host == "openrouter.ai":
            body["usage"] = {"include": True}
    return body | (extra or {})


def post_chat(client: httpx.Client, base_url: str, key: str, body: dict, label: str) -> tuple[dict, str]:
    """Send one call. Returns the record kept in the artefact (raw usage and timings) and the answer."""
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    start = time.perf_counter()
    response = client.post(base_url.rstrip("/") + "/chat/completions", headers=headers, json=body)
    wall = time.perf_counter() - start
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code != 200 or not data.get("choices"):
        raise RuntimeError(f"{label}: HTTP {response.status_code}: {response.text[:500]}")
    choice = data["choices"][0]
    return ({"model": data.get("model"), "wall_s": round(wall, 3), "finish_reason": choice.get("finish_reason"),
             "usage": data.get("usage"), "timings": data.get("timings")},
            (choice.get("message") or {}).get("content") or "")


# --- counters --------------------------------------------------------------------------------

def cached_tokens(record: dict) -> int | None:
    """Prompt tokens served from cache, or None when the server did not say."""
    timings, usage = record.get("timings") or {}, record.get("usage") or {}
    if timings.get("cache_n") is not None:
        return timings["cache_n"]
    return (usage.get("prompt_tokens_details") or {}).get("cached_tokens")


def recomputed_tokens(record: dict) -> int:
    """Prompt tokens the server had to process: its own `prompt_n`, else prompt minus cached."""
    timings, usage = record.get("timings") or {}, record.get("usage") or {}
    if timings.get("prompt_n") is not None:
        return timings["prompt_n"]
    return (usage.get("prompt_tokens") or 0) - (cached_tokens(record) or 0)


def totals(calls: list[dict]) -> dict:
    """Sums over calls. A total that some call cannot support is None, never a partial sum."""
    usages = [call.get("usage") or {} for call in calls]
    prompt_ms = [(call.get("timings") or {}).get("prompt_ms") for call in calls]
    costs = [usage.get("cost") for usage in usages]
    return {
        "calls": len(calls),
        "prompt_tokens": sum(usage.get("prompt_tokens") or 0 for usage in usages),
        "cached_tokens": sum(cached_tokens(call) or 0 for call in calls),
        "recomputed_tokens": sum(recomputed_tokens(call) for call in calls),
        "completion_tokens": sum(usage.get("completion_tokens") or 0 for usage in usages),
        "prompt_ms": round(sum(prompt_ms), 3) if calls and None not in prompt_ms else None,
        "wall_s": round(sum(call["wall_s"] for call in calls), 3),
        "cost": sum(costs) if calls and None not in costs else None,
        "calls_without_usage": sum("prompt_tokens" not in usage for usage in usages),
        "calls_without_cached_tokens": sum(cached_tokens(call) is None for call in calls),
    }


def ratio(numerator: float | None, denominator: float | None) -> float | None:
    return numerator / denominator if numerator is not None and denominator else None


def warnings(name: str, total: dict) -> list[str]:
    lines = []
    if total["calls_without_usage"]:
        lines.append(f"WARNING {name}: no usage in {total['calls_without_usage']} calls, counted as 0.")
    if total["calls_without_cached_tokens"]:
        lines.append(f"WARNING {name}: the server did not report cached tokens in "
                     f"{total['calls_without_cached_tokens']} calls, counted as 0 cached.")
    return lines


def show(value: float | None, spec: str = ",") -> str:
    return "n/a" if value is None else format(value, spec)


# --- artefact --------------------------------------------------------------------------------

def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", str(ENGINE_DIR), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def engine_version() -> dict:
    """Version of the installed engine and the commit of the checkout holding this script.

    `git_tree` identifies the content, so it is the same in any repository holding the same files.
    """
    try:
        version = metadata.version("kairos-engine")
    except metadata.PackageNotFoundError:
        version = None
    prefix = _git("rev-parse", "--show-prefix")
    changes = _git("status", "--porcelain", "--", ".")
    return {
        "kairos_version": version,
        "git_sha": _git("log", "-1", "--format=%H", "--", "."),
        "git_tree": None if prefix is None else _git("rev-parse", f"HEAD:{prefix.rstrip('/')}"),
        "git_dirty": None if changes is None else bool(changes),
    }


def server_host(url: str) -> str:
    """Host and port only: no path, no user, no key."""
    parsed = httpx.URL(url)
    return f"{parsed.host}:{parsed.port}" if parsed.port else parsed.host


def write_artefact(path: Path, *, proof: str, args: argparse.Namespace, argv: list[str] | None,
                   calls: list[dict], computed: dict, error: str | None = None, **details: Any) -> dict:
    """Write the one JSON format all proofs share and return it."""
    command = shlex.join(sys.argv if argv is None else [f"examples/{proof}", *argv])
    command = re.sub(r"//[^/@\s]+@", "//", command)
    for folder, short in ((f"{ENGINE_DIR}{os.sep}", ""), (str(Path.home()), "~")):  # artefacts get published
        command = command.replace(folder, short)
    artefact = {
        "proof": proof,
        **engine_version(),
        "model": args.model,
        "server_host": server_host(args.base_url) if args.base_url else None,
        "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": command,
        "dry_run": args.dry_run,
        "error": error,
        "totals": computed,
        **details,
        "calls": calls,
    }
    text = json.dumps(artefact, indent=2, ensure_ascii=False)
    for name in (args.api_key_env, getattr(args, "kairos_key_env", "")):
        key = os.environ.get(name, "") if name else ""
        if len(key) >= 8:
            text = text.replace(key, "[key removed]")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    return json.loads(text)


# --- command line ---------------------------------------------------------------------------

def parser(description: str | None, output: str, *, model_required: bool = True) -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=description)
    result.add_argument("--base-url", default="http://127.0.0.1:8080/v1", help="OpenAI-compatible model server")
    result.add_argument("--model", required=model_required, help="model id as the model server knows it")
    result.add_argument("--api-key-env", default="", help="NAME of the variable holding the model server key")
    result.add_argument("--extra-body", type=json.loads, default={}, metavar="JSON",
                        help="fields added to every request, e.g. to pin one provider")
    result.add_argument("--output", type=Path, default=Path(output))
    result.add_argument("--dry-run", action="store_true", help="fake answers and numbers, no model called")
    return result


def read_key(arg_parser: argparse.ArgumentParser, args: argparse.Namespace, name: str) -> str:
    if not name or args.dry_run:
        return ""
    if not os.environ.get(name):
        arg_parser.error(f"environment variable {name} is not set")
    return os.environ[name]


def finish(args: argparse.Namespace, lines: list[str], error: str | None) -> int:
    if args.dry_run:
        print("DRY RUN: every number below is invented.")
    print("\n".join(lines))
    print(f"Raw data: {args.output}")
    if error:
        print(f"STOPPED EARLY: {error}", file=sys.stderr)
    return 1 if error else 0


# --- dry run --------------------------------------------------------------------------------

def fake_transport(answer: Callable[[dict], str | dict] = lambda body: "fake answer") -> httpx.MockTransport:
    """A one-slot server that counts one token per word and reuses the common prefix of the last prompt."""
    slot: list[str] = []

    def reply(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"object": "list", "data": []})
        body = json.loads(request.content)
        words = [word for message in body["messages"]
                 for word in json.dumps(message, ensure_ascii=False).split()]
        cached = 0
        while cached < min(len(words) - 1, len(slot)) and words[cached] == slot[cached]:
            cached += 1
        slot[:] = words
        content = answer(body)
        message = content if isinstance(content, dict) else {"content": content}
        return httpx.Response(200, json={
            "id": "fake", "object": "chat.completion", "created": 0, "model": body["model"],
            "choices": [{"index": 0, "message": {"role": "assistant", **message},
                         "finish_reason": "tool_calls" if message.get("tool_calls") else "stop"}],
            "usage": {"prompt_tokens": len(words), "completion_tokens": 2, "total_tokens": len(words) + 2,
                      "prompt_tokens_details": {"cached_tokens": cached}},
            "timings": {"cache_n": cached, "prompt_n": len(words) - cached,
                        "prompt_ms": float(len(words) - cached), "predicted_n": 2, "predicted_ms": 2.0}})
    return httpx.MockTransport(reply)
