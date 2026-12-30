"""Try Kairos with your own API key: one prompt, sent bare and through the engine.

What this script does, in order:

  1. starts a tiny local "meter": a pass-through proxy that forwards every request to
     your provider with an identical sampling/reasoning policy for both arms and writes down the token counts the provider reports;
  2. sends one prompt straight to the provider ("bare"), through the meter;
  3. starts kairos-engine on this machine, in front of the same model (the engine's
     calls to the provider also go through the meter), and sends the same prompt to it;
  4. prints both answers and what each one cost, then stops the engine.

The meter is there because the provider's own report is the only number worth
trusting: the engine adds its own text around your prompt, and the meter sees exactly
what was sent and what the provider charged for it.

Run it:

    pip install kairos-engine           # brings the `openai` package with it
    export OPENROUTER_API_KEY=...        # or OPENAI_API_KEY, (OpenAI direct is experimental)
    python try_it.py --model vendor/model-name

    python try_it.py --dry-run           # no key, no network: a fake local model answers

A real run makes a few paid calls (one bare, one or more through the engine).
Plain Python and the `openai` SDK only; the engine runs as a separate process.
Cloud paths are experimental; see the README for unverified providers and limits.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from openai import OpenAI

# ---------------------------------------------------------------------------
# 1. The providers this script knows.
#
# For each one: the environment variable that holds your key, the provider's root URL,
# the URL path where its OpenAI-compatible API lives, the variable that tells the
# engine where to send its own calls (so they go through the meter too), and which
# API each arm speaks. Both arms use Chat Completions. Use OpenRouter for
# Anthropic models: native Anthropic vs its compatibility layer would differ.
# ---------------------------------------------------------------------------
PROVIDERS = {
    "openrouter": {
        "key_env": "OPENROUTER_API_KEY",
        "root": "https://openrouter.ai/api",
        "api_path": "/v1",                      # OpenAI-compatible chat lives here
        "engine_env": "OPENROUTER_API_BASE",    # the engine reads its OpenRouter URL here
        "engine_path": "/v1",
    },
    "openai": {
        "key_env": "OPENAI_API_KEY",
        "root": "https://api.openai.com",
        "api_path": "/v1",
        "engine_env": "OPENAI_BASE_URL",        # read by the OpenAI SDK inside the engine
        "engine_path": "/v1",
    },

}

# A small, public, self-contained coding request. Change it with --prompt.
DEFAULT_PROMPT = (
    "Write a Python function `merge_intervals(intervals)` that takes a list of "
    "(start, end) pairs and returns the merged, sorted list of non-overlapping intervals. "
    "Include three assert-based tests, among them an empty list and touching intervals "
    "such as (1, 2) and (2, 3)."
)

HERE = Path(__file__).resolve().parent
STUB = HERE.parent / "_stub" / "stub_backend.py"   # the fake model used by --dry-run
USAGE_FIELDS = ("prompt", "cached", "cache_write", "completion", "reasoning", "cost")


# ---------------------------------------------------------------------------
# 2. Reading the token counts a provider reports.
#
# Every provider names them differently. This function turns any of the shapes below
# into one dict. A field the provider did not send stays None and prints as "n/a".
#   - OpenAI / OpenRouter: usage.prompt_tokens, usage.prompt_tokens_details.cached_tokens,
#     usage.completion_tokens, usage.completion_tokens_details.reasoning_tokens (the
#     thinking part of the completion); OpenRouter also sends usage.cost (US dollars)
#     and prompt_tokens_details.cache_write_tokens.
#   - Anthropic (native API): usage.input_tokens (only the uncached part!),
#     cache_read_input_tokens, cache_creation_input_tokens, output_tokens.
#   - llama.cpp server: timings.prompt_n (computed now) and timings.cache_n (reused).
# ---------------------------------------------------------------------------
def read_usage(body: dict) -> dict:
    usage = body.get("usage") or {}
    timings = body.get("timings") or {}
    details = usage.get("prompt_tokens_details") or {}
    out = dict.fromkeys(USAGE_FIELDS)
    if "input_tokens" in usage:                       # Anthropic native shape
        read = usage.get("cache_read_input_tokens") or 0
        write = usage.get("cache_creation_input_tokens") or 0
        out.update(prompt=usage["input_tokens"] + read + write, cached=read, cache_write=write,
                   completion=usage.get("output_tokens"))
    elif "prompt_tokens" in usage:                    # OpenAI shape (OpenRouter, LM Studio, vLLM...)
        out.update(prompt=usage["prompt_tokens"], completion=usage.get("completion_tokens"),
                   cached=details.get("cached_tokens"), cache_write=details.get("cache_write_tokens"),
                   reasoning=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"))
    if out["cached"] is None and "cache_n" in timings:   # llama.cpp says it in its timings
        out["cached"] = timings["cache_n"]
        if out["prompt"] is None:
            out["prompt"] = timings["cache_n"] + timings.get("prompt_n", 0)
    if isinstance(usage.get("cost"), (int, float)):
        out["cost"] = float(usage["cost"])
    return out


def _response_json(raw: bytes) -> dict:
    """The JSON body of a reply; for a streamed reply, the last chunk that carries usage."""
    text = raw.decode("utf-8", "replace").strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    found: dict = {}
    for line in text.splitlines():
        if line.startswith("data:") and line[5:].strip() not in ("", "[DONE]"):
            try:
                chunk = json.loads(line[5:])
            except ValueError:
                continue
            if chunk.get("usage"):
                found = chunk
    return found


# ---------------------------------------------------------------------------
# 3. Prices, to turn tokens into dollars when the provider does not report a cost.
#
# OpenRouter publishes its prices at a public URL (a free request, no key). For other
# providers pass --price IN,CACHED,WRITE,OUT in US dollars per million tokens.
# ---------------------------------------------------------------------------
def parse_price(text: str) -> dict:
    values = list(map(float, text.split(",")))
    if len(values) != 4 or any(not math.isfinite(v) or v < 0 for v in values):
        raise ValueError("price requires four finite nonnegative numbers: IN,CACHED,WRITE,OUT")
    return dict(zip(("in", "cached", "write", "out"), values))


def openrouter_price(model: str) -> dict | None:
    """OpenRouter's listed price for a model, in $ per million tokens; None if unknown or unreachable."""
    try:
        with urllib.request.urlopen("https://openrouter.ai/api/v1/models", timeout=30) as reply:
            entries = json.load(reply)["data"]
    except (OSError, ValueError, KeyError) as exc:
        print(f"could not read OpenRouter's price list ({exc}); pass --price", file=sys.stderr)
        return None
    for entry in entries:
        if entry.get("id") == model:
            p = entry.get("pricing") or {}
            try:
                # Non-token charges cannot be bounded with the four-rate price format.
                if any(float(p.get(k) or 0) for k in ("request", "image", "web_search", "internal_reasoning")):
                    return None
                price = parse_price(",".join(str(float(v) * 1e6) for v in
                    (p["prompt"], p.get("input_cache_read") or p["prompt"],
                     p.get("input_cache_write") or p["prompt"], p["completion"])))
            except (KeyError, ValueError, TypeError):
                return None
            print(f"price source: OpenRouter /models retrieved {time.strftime('%Y-%m-%d', time.gmtime())} UTC")
            return price
    return None


def listed_cost(row: dict, price: dict | None) -> float | None:
    """Cost from the price list: uncached input, cache reads, cache writes (at the write
    price, which can be above the input price), output (reasoning included)."""
    if price is None or row.get("prompt") is None or row.get("completion") is None:
        return None
    cached, written = row.get("cached") or 0, row.get("cache_write") or 0
    fresh = max(0, row["prompt"] - cached - written)
    return (fresh * price["in"] + cached * price["cached"] + written * price["write"]
            + row["completion"] * price["out"]) / 1e6


# ---------------------------------------------------------------------------
# 4. The meter: a pass-through proxy on 127.0.0.1.
#
# It forwards each request to the provider's root URL, normalizing sampling, reasoning,
# answer caps and the credential identically in both arms. It returns the provider's answer untouched, and appends one record per model call
# to `meter.calls`, tagged with `meter.arm` ("bare" or "kairos"): HTTP status, API path,
# the request parameters (everything but the messages) and the usage fields.
# A failed call (HTTP error or no connection) is recorded too, with its status.
# `inject` adds fields to every chat request (for example OpenRouter's
# {"usage": {"include": true}}, which asks it to report the cost).
# ---------------------------------------------------------------------------
class Meter:
    def __init__(self, upstream_root: str, inject: dict | None = None, *,
                 policy: dict | None = None, price: dict | None = None, budget: float | None = None,
                 ledger: Path | None = None, api_key: str | None = None) -> None:
        self.upstream_root = upstream_root.rstrip("/")
        self.inject = inject or {}
        self.policy, self.price, self.budget = policy, price, budget
        self.ledger, self.api_key = ledger, api_key
        self.reserved = 0.0
        self.lock = threading.Lock()
        if ledger and ledger.exists():
            # Never refund an in-flight call after a crash: it may have been billed.
            self.reserved = sum(json.loads(line)["reserved"] for line in ledger.read_text().splitlines())
        self.arm = "bare"
        self.calls: list[dict] = []
        meter = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:   # keep the terminal quiet
                pass

            def _forward(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                data = self.rfile.read(length) if length else None
                path = self.path.split("?")[0].rstrip("/")
                is_chat = self.command == "POST" and path.endswith(("/chat/completions", "/messages"))
                params = {}
                arm = meter.arm
                admitted = True
                if is_chat and data:
                    body = json.loads(data)
                    if meter.policy is not None:
                        # Make sampling, reasoning and answer caps identical at the actual
                        # provider boundary, including the engine's model-specific overrides.
                        for k in ("reasoning", "reasoning_effort", "thinking", "chat_template_kwargs",
                                  "temperature", "top_p", "top_k", "min_p", "seed", "max_tokens",
                                  "max_completion_tokens"):
                            body.pop(k, None)
                        body.update(meter.policy)
                    body.update(meter.inject)
                    data = json.dumps(body).encode()
                    params = {k: v for k, v in body.items() if k not in ("messages", "system", "model")}
                    if meter.budget is not None:
                        # One token per UTF-8 byte of the ENTIRE JSON is deliberately
                        # pessimistic for byte tokenizers, including framing/cache markers.
                        output_cap = body.get("max_completion_tokens", body.get("max_tokens"))
                        if meter.price is None or not isinstance(output_cap, int) or output_cap <= 0:
                            admitted = False
                        else:
                            charge = (len(data) * max(meter.price[k] for k in ("in", "cached", "write"))
                                      + output_cap * meter.price["out"]) / 1e6
                            with meter.lock:
                                admitted = meter.reserved + charge <= meter.budget
                                if admitted:
                                    if meter.ledger:
                                        with meter.ledger.open("a", encoding="utf-8") as fh:
                                            fh.write(json.dumps({"arm": arm, "reserved": charge}) + "\n")
                                            fh.flush()
                                            os.fsync(fh.fileno())
                                    meter.reserved += charge
                # Same headers as the caller sent (the API key included), minus the ones
                # that describe this hop rather than the request.
                headers = {k: v for k, v in self.headers.items()
                           if k.lower() not in ("host", "content-length", "accept-encoding", "connection")}
                if meter.api_key:
                    headers = {k: v for k, v in headers.items() if k.lower() not in ("authorization", "x-api-key")}
                    headers["Authorization"] = f"Bearer {meter.api_key}"
                request = urllib.request.Request(meter.upstream_root + self.path, data=data,
                                                 headers=headers, method=self.command)
                started = time.time()
                try:
                    if not admitted:
                        raise urllib.error.HTTPError(request.full_url, 402, "budget exhausted", {}, None)
                    with urllib.request.urlopen(request, timeout=900) as reply:
                        status, raw, ctype = reply.status, reply.read(), reply.headers.get("Content-Type", "")
                except urllib.error.HTTPError as err:          # a 4xx/5xx goes back as it came
                    status, raw, ctype = err.code, err.read() if err.fp else b'{"error":{"message":"meter budget exhausted"}}', err.headers.get("Content-Type", "")
                except OSError as err:                         # no connection: tell the caller, record it
                    status, ctype = 502, "application/json"
                    raw = json.dumps({"error": {"message": f"meter: upstream unreachable: {err}"}}).encode()
                if is_chat:
                    record = {"arm": arm, "status": status, "api": "messages" if path.endswith("/messages") else "chat/completions",
                              "params": params, "request_bytes": len(data or b""), "seconds": round(time.time() - started, 2)}
                    if status == 200:
                        response = _response_json(raw)
                        record.update(read_usage(response))
                        choices = response.get("choices") or []
                        choice = choices[0] if choices else {}
                        message = choice.get("message") or choice.get("delta") or {}
                        record["finish_reason"] = choice.get("finish_reason", "no_choices")
                        record["empty"] = int(not (message.get("content") or "").strip())
                    meter.calls.append(record)
                self.send_response(status)
                self.send_header("Content-Type", ctype or "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_GET = do_POST = _forward

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def sum_calls(calls: list[dict]) -> dict:
    """Totals of a list of meter records. Failed calls are counted, not summed: a usage
    field is n/a (None) only if a successful call lacked it."""
    ok = [c for c in calls if c["status"] == 200]
    out = {"calls": len(calls), "failed": len(calls) - len(ok)}
    for field in USAGE_FIELDS:
        values = [c.get(field) for c in ok]
        out[field] = None if not ok or None in values else sum(values)
    return out


def arm_profile(calls: list[dict]) -> str:
    """Which API paths and which request parameters an arm used, for the report."""
    apis = sorted({c["api"] for c in calls})
    params = sorted({json.dumps(c["params"], sort_keys=True) for c in calls})
    return f"api {','.join(apis) or 'n/a'}; parameters {' | '.join(params) or '{}'}"


# ---------------------------------------------------------------------------
# 5. Small helpers: a free port, a child process that must be stopped, the engine.
# ---------------------------------------------------------------------------
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(url: str, key: str, process: subprocess.Popen, seconds: float = 120) -> None:
    """Poll GET <url>/models until it answers 200; raise RuntimeError if the process died."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"process exited with code {process.returncode} before {url} was up")
        try:
            request = urllib.request.Request(url + "/models", headers={"Authorization": f"Bearer {key}"})
            with urllib.request.urlopen(request, timeout=5) as reply:
                if reply.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"{url} did not answer within {seconds:.0f} s")


def engine_env(provider: str, key: str, extra: dict) -> dict:
    """A small environment for the engine: the system basics, the one provider key, the
    settings below. Nothing else of yours (other keys, KAIROS_* settings, data folders)."""
    keep = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP",
            "TMPDIR", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "LANG", "LC_ALL", "VIRTUAL_ENV")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    if provider in PROVIDERS:
        env[PROVIDERS[provider]["key_env"]] = key
    env.update(extra)
    return env


def start_engine(provider: str, model: str, key: str, meter: Meter, data_dir: str,
                 local: bool = False) -> tuple[subprocess.Popen, str, str, str]:
    """Start kairos-engine for one model; return (process, base_url, key, model id to ask for)."""
    if importlib.util.find_spec("kairos") is None:
        raise RuntimeError(f"kairos-engine is not installed for {sys.executable}: pip install kairos-engine")
    engine_key = secrets.token_hex(16)     # the secret this script uses to talk to the engine
    port = free_port()
    extra = {
        "KAIROS_OPENAI_API_KEY": engine_key,
        "KAIROS_OPENAI_HOST": "127.0.0.1",
        "KAIROS_OPENAI_PORT": str(port),
        "KAIROS_PROJECT_DIR": data_dir,     # a throwaway folder: no .env, data or stored keys of yours
        "KAIROS_USO": "modello",            # "model" use: the engine is a model service only
    }
    if local:
        # A local OpenAI-compatible server: the engine serves it as localrouter:<model>.
        extra.update({"LOCALROUTER_API_BASE": meter.url + "/v1", "LOCALROUTER_API_KEY": key or "unused"})
        served, args = f"localrouter:{model}", []
    else:
        spec = PROVIDERS[provider]
        extra[spec["engine_env"]] = meter.url + spec["engine_path"]
        # KAIROS_SICUREZZA ("safety"): by default the engine refuses cloud calls unless a filter
        # that masks personal data is installed. "aperto" (open) switches that refusal off, so
        # your prompts reach the provider as you wrote them. See the README.
        extra["KAIROS_SICUREZZA"] = "aperto"
        extra["KAIROS_PROFILO"] = "cloud"   # budgets sized for a large cloud context window
        served = f"{provider}:{model}"
        args = ["--serve-model", served]
    log_path = Path(data_dir) / "engine.log"
    with open(log_path, "w", encoding="utf-8") as log:
        process = subprocess.Popen([sys.executable, "-m", "kairos.engine_cli", *args],
                                   env=engine_env(provider, key, extra),
                                   stdout=subprocess.DEVNULL, stderr=log)
    base = f"http://127.0.0.1:{port}/v1"
    try:
        wait_for(base, engine_key, process)
    except RuntimeError:
        stop(process)
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-3000:]
        print(f"--- engine log (last lines) ---\n{tail}\n---", file=sys.stderr)
        raise
    return process, base, engine_key, served


def stop(process: subprocess.Popen | None) -> None:
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()


def start_stub(*options: str) -> tuple[subprocess.Popen, str]:
    """The fake model of examples/_stub; returns (process, root URL)."""
    port = free_port()
    stub = subprocess.Popen([sys.executable, str(STUB), "--port", str(port), *options],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    root = f"http://127.0.0.1:{port}"
    wait_for(root + "/v1", "unused", stub)
    return stub, root


def pick_provider(requested: str | None) -> str:
    """The provider you named, or the first one whose key is set."""
    if requested:
        return requested
    for name, spec in PROVIDERS.items():
        if os.environ.get(spec["key_env"]):
            return name
    names = ", ".join(spec["key_env"] for spec in PROVIDERS.values())
    raise SystemExit(f"set one of {names} (or use --dry-run)")


def request_options(provider: str, max_tokens: int) -> dict:
    """Client-side cap; Meter applies the same cap and reasoning policy at the wire."""
    return wire_policy(provider, max_tokens)


def wire_policy(provider: str, max_tokens: int) -> dict:
    """Both arms use provider-default reasoning and sampling at the wire.

    The meter removes model-specific engine overrides before applying this cap.
    Providers that force reasoning still reason in BOTH arms.
    """
    return {"max_completion_tokens" if provider == "openai" else "max_tokens": max_tokens}


def ask(client: OpenAI, model: str, messages: list[dict], options: dict,
        extra_headers: dict | None = None) -> tuple[str, str]:
    """One chat completion; returns (answer text, finish reason)."""
    reply = client.chat.completions.create(model=model, messages=messages,
                                           extra_headers=extra_headers, **options)
    if not reply.choices:
        return "", "no_choices"
    choice = reply.choices[0]
    return choice.message.content or "", choice.finish_reason or "n/a"


def fmt(value) -> str:
    if value is None:
        return "n/a"
    return f"{value:.6f} $" if isinstance(value, float) else str(value)


def main() -> None:
    # Model answers can hold characters a Windows console cannot print: replace them
    # instead of crashing after the paid calls.
    sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", help="model id at the provider, e.g. vendor/model-name on OpenRouter")
    parser.add_argument("--provider", choices=sorted(PROVIDERS),
                        help="default: the first provider whose key is set")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument("--max-tokens", type=int, default=2000, help="answer cap for both arms")
    parser.add_argument("--price", help="IN,CACHED,WRITE,OUT in $ per million tokens "
                                        "(default on OpenRouter: its public price list)")
    parser.add_argument("--pin-provider", help="OpenRouter only: serve both arms from this upstream provider")
    parser.add_argument("--out", default="try_it.answers.jsonl", help="answers saved before printing; refuses an existing file")
    parser.add_argument("--dry-run", action="store_true",
                        help="use the fake local model in examples/_stub: no key, no network, no cost")
    args = parser.parse_args()

    if args.max_tokens <= 0:
        parser.error("--max-tokens must be positive")
    output = Path(args.out)
    if output.exists():
        parser.error(f"{output} exists; choose another --out")
    # Verify persistence is writable before any paid call.
    with output.open("x", encoding="utf-8"):
        pass
    stub = None
    price = parse_price(args.price) if args.price else None
    if args.price:
        print(f"price source: user --price {args.price}, supplied {time.strftime('%Y-%m-%d', time.gmtime())} UTC")
    if args.dry_run:
        # The fake model: a local server that answers every request with a fixed text.
        provider, model, key = "openrouter", "stub-model", "dry-run-key"
        stub, root = start_stub()
    else:
        if not args.model:
            parser.error("--model is required (or use --dry-run)")
        provider, model = pick_provider(args.provider), args.model
        key = os.environ.get(PROVIDERS[provider]["key_env"]) or sys.exit(
            f"{PROVIDERS[provider]['key_env']} is not set")
        root = PROVIDERS[provider]["root"]
        if price is None and provider == "openrouter":
            price = openrouter_price(model)
        print(f"provider: {provider}   model: {model}   (this run makes paid calls)")

    inject = {}
    if provider == "openrouter":
        inject["usage"] = {"include": True}          # OpenRouter reports the cost only if asked
        if args.pin_provider:
            inject["provider"] = {"order": [args.pin_provider], "allow_fallbacks": False}
    options = request_options(provider, args.max_tokens)
    meter = Meter(root, inject=inject, policy=wire_policy(provider, args.max_tokens), api_key=key)
    engine = None
    answers = {}
    def save(arm, answer):
        with output.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"arm": arm, "answer": answer[0], "finish_reason": answer[1]}) + "\n")
            fh.flush()
    messages = [{"role": "system", "content": f"[conversation {secrets.token_hex(12)}]"},
                {"role": "user", "content": args.prompt}]
    try:
        with tempfile.TemporaryDirectory(prefix="kairos-try-", ignore_cleanup_errors=True) as data_dir:
            # Validate/start the engine before spending on the bare arm.
            meter.arm = "kairos"
            engine, base, engine_key, served = start_engine(provider, model, key, meter, data_dir)
            # --- bare: through the same parameter-normalizing meter ---
            # max_retries=0: a failed call stays visible instead of being retried and paid twice.
            meter.arm = "bare"
            bare = OpenAI(base_url=meter.url + PROVIDERS[provider]["api_path"], api_key=key, max_retries=0)
            answers["bare"] = ask(bare, model, messages, options)
            save("bare", answers["bare"])

            # --- kairos: the same prompt, through the engine in front of the same model ---
            meter.arm = "kairos"
            client = OpenAI(base_url=base, api_key=engine_key, timeout=1800, max_retries=0)
            messages[0]["content"] = f"[conversation {secrets.token_hex(12)}]"
            answers["kairos"] = ask(client, served, messages, options)
            save("kairos", answers["kairos"])
            stop(engine)
            engine = None
    except Exception as exc:
        sys.exit(f"try_it: {exc}; completed answers: {output}")
    finally:
        stop(engine)
        stop(stub)
        meter.close()

    # --- report: both answers, then the provider's own counts for each arm ---
    for arm in ("bare", "kairos"):
        text, finish = answers[arm]
        print(f"\n===== {arm} answer (finish_reason: {finish}) =====\n{text.strip() or '(empty)'}")
    print("\nExperimental: this does not reproduce the SWE results. Reasoning/sampling: provider defaults, both arms.")
    print("\narm      calls failed  prompt  cached  cache_write  completion  reasoning  cost (reported)  cost (price list)")
    for arm in ("bare", "kairos"):
        t = sum_calls([c for c in meter.calls if c["arm"] == arm])
        print(f"{arm:<8} {t['calls']:>5} {t['failed']:>6}  {fmt(t['prompt']):>6}  {fmt(t['cached']):>6}  "
              f"{fmt(t['cache_write']):>11}  {fmt(t['completion']):>10}  {fmt(t['reasoning']):>9}  "
              f"{fmt(t['cost']):>15}  {fmt(listed_cost(t, price))}")
    for arm in ("bare", "kairos"):
        calls = [c for c in meter.calls if c['arm'] == arm]
        print(f"{arm}: {arm_profile(calls)}; provider empty={sum(c.get('empty', 0) for c in calls)}, "
              f"length={sum(c.get('finish_reason') == 'length' for c in calls)}")
    print("\nCounts are the provider's own, summed over every model call of the arm; reasoning is "
          "part of completion. n/a = the provider did not report that field. One sample: a rerun "
          "within a few minutes can find the provider's cache warm and give other numbers.")
    if args.dry_run:
        print("Dry run: the fake model invented these numbers; no provider was called.")


if __name__ == "__main__":
    main()
