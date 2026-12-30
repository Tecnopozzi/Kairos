#!/usr/bin/env python3
"""OpenAI-compatible logging proxy: passthrough + SQLite/JSONL, OpenRouter generation fetch."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

import httpx

# Never log or persist the API key.
_SENSITIVE_HEADERS = {"authorization", "x-api-key", "api-key"}


def _scrub_headers(headers: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in headers.items():
        if key.lower() in _SENSITIVE_HEADERS:
            out[key] = "<redacted>"
        else:
            out[key] = value
    return out


class Store:
    def __init__(self, db_path: str, jsonl_path: str) -> None:
        self.db_path = db_path
        self.jsonl_path = jsonl_path
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts_start REAL NOT NULL,
                    ts_end REAL NOT NULL,
                    duration_ms REAL NOT NULL,
                    method TEXT NOT NULL,
                    path TEXT NOT NULL,
                    http_status INTEGER,
                    request_json TEXT,
                    response_json TEXT,
                    usage_json TEXT,
                    generation_id TEXT,
                    native_tokens_prompt INTEGER,
                    native_tokens_completion INTEGER,
                    native_tokens_cached INTEGER,
                    native_tokens_cache_write INTEGER,
                    total_cost REAL,
                    provider TEXT,
                    error TEXT
                )
                """
            )
            conn.commit()

    def insert(self, row: dict[str, Any]) -> int:
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO calls (
                        ts_start, ts_end, duration_ms, method, path, http_status,
                        request_json, response_json, usage_json, generation_id,
                        native_tokens_prompt, native_tokens_completion,
                        native_tokens_cached, native_tokens_cache_write,
                        total_cost, provider, error
                    ) VALUES (
                        :ts_start, :ts_end, :duration_ms, :method, :path, :http_status,
                        :request_json, :response_json, :usage_json, :generation_id,
                        :native_tokens_prompt, :native_tokens_completion,
                        :native_tokens_cached, :native_tokens_cache_write,
                        :total_cost, :provider, :error
                    )
                    """,
                    row,
                )
                conn.commit()
                call_id = int(cur.lastrowid)
            with open(self.jsonl_path, "a", encoding="utf-8") as fh:
                payload = dict(row)
                payload["id"] = call_id
                fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
            return call_id

    def update_generation(self, call_id: int, gen: dict[str, Any]) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE calls SET
                        native_tokens_prompt=:native_tokens_prompt,
                        native_tokens_completion=:native_tokens_completion,
                        native_tokens_cached=:native_tokens_cached,
                        native_tokens_cache_write=:native_tokens_cache_write,
                        total_cost=:total_cost,
                        provider=COALESCE(:provider, provider)
                    WHERE id=:id
                    """,
                    {"id": call_id, **gen},
                )
                conn.commit()


def _force_usage_include(body: dict[str, Any]) -> dict[str, Any]:
    usage = body.get("usage")
    if isinstance(usage, dict):
        usage = dict(usage)
        usage["include"] = True
        body["usage"] = usage
    else:
        body["usage"] = {"include": True}
    return body


# The public run (g-harness-evals opus-stop-gate-52) called the Anthropic API directly: pin OpenRouter
# to the anthropic endpoint, no provider fallback.
_PROVIDER_ROUTING = {"order": ["anthropic"], "allow_fallbacks": False}


# Opus 5.5 "pure": no model fallback on refusals (the public run had 0 refused requests on this task,
# telemetry.jsonl rows 50/102). A refusal is recorded and returned to the client as is.
FALLBACK_MODEL: str | None = None


def _is_refusal(response_json: Any) -> bool:
    """Anthropic safety-classifier refusal as OpenRouter surfaces it (finish_reason content_filter / refusal)."""
    try:
        choice = response_json["choices"][0]
    except (TypeError, KeyError, IndexError):
        return False
    return choice.get("finish_reason") == "content_filter" or choice.get("native_finish_reason") == "refusal"


def _pin_transport(body: dict[str, Any]) -> dict[str, Any]:
    """Same transport fields on every upstream chat call, both arms: provider pin + one effort field."""
    body["provider"] = dict(_PROVIDER_ROUTING)
    # Kairos sends top-level reasoning_effort (OpenRouter documents it only up to xhigh); bare sends
    # reasoning.effort. Same documented field on both arms.
    effort = body.pop("reasoning_effort", None)
    if effort is not None:
        body.setdefault("reasoning", {}).setdefault("effort", effort)
    return body


def _restore_tool_args(body: dict[str, Any], seen: dict[str, str]) -> bool:
    """Put back the exact arguments string the server sent for each replayed tool call.

    Pi parses tool-call arguments and re-serializes them (JSON.stringify, no spaces); Kairos 0.1.0
    compares the replayed history byte for byte and answers 400 continuation_conflict. Only strings
    that decode to the same JSON value are replaced, so the content never changes.
    """
    changed = False
    for message in body.get("messages") or []:
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        for tc in message.get("tool_calls") or []:
            fn = tc.get("function") if isinstance(tc, dict) else None
            original = seen.get(tc.get("id", "")) if fn else None
            if original is None or fn.get("arguments") == original:
                continue
            try:
                same = json.loads(fn.get("arguments") or "null") == json.loads(original or "null")
            except json.JSONDecodeError:
                same = False
            if same:
                fn["arguments"] = original
                changed = True
    return changed


def _extract_generation_id(response_json: Any, headers: httpx.Headers) -> str | None:
    for key in ("x-openrouter-generation-id", "x-generation-id"):
        if key in headers:
            return headers[key]
    if isinstance(response_json, dict):
        gid = response_json.get("id")
        if isinstance(gid, str) and gid:
            return gid
    return None


def _reassemble_sse(raw: bytes) -> dict[str, Any]:
    """Rebuild a chat.completion object from SSE chat.completion.chunk lines."""
    text = raw.decode("utf-8", errors="replace")
    content_parts: list[str] = []
    tool_acc: dict[int, dict[str, Any]] = {}
    usage: dict[str, Any] | None = None
    finish_reason = None
    model = None
    resp_id = None
    for line in text.splitlines():
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError:
            continue
        if not isinstance(chunk, dict):
            continue
        if chunk.get("id"):
            resp_id = chunk["id"]
        if chunk.get("model"):
            model = chunk["model"]
        if isinstance(chunk.get("usage"), dict):
            usage = chunk["usage"]
        for choice in chunk.get("choices") or []:
            finish_reason = choice.get("finish_reason") or finish_reason
            delta = choice.get("delta") or {}
            if isinstance(delta.get("content"), str):
                content_parts.append(delta["content"])
            for tc in delta.get("tool_calls") or []:
                idx = int(tc.get("index") or 0)
                slot = tool_acc.setdefault(
                    idx,
                    {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                )
                if tc.get("id"):
                    slot["id"] = tc["id"]
                if tc.get("type"):
                    slot["type"] = tc["type"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    slot["function"]["name"] = fn["name"]
                if fn.get("arguments"):
                    slot["function"]["arguments"] += fn["arguments"]
    message: dict[str, Any] = {"role": "assistant", "content": "".join(content_parts) or None}
    if tool_acc:
        message["tool_calls"] = [tool_acc[i] for i in sorted(tool_acc)]
    out: dict[str, Any] = {
        "id": resp_id or f"chatcmpl-reassembled-{uuid.uuid4().hex[:12]}",
        "object": "chat.completion",
        "model": model,
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
    }
    if usage is not None:
        out["usage"] = usage
    return out


class ProxyState:
    def __init__(self, upstream: str, store: Store, api_key: str, fetch_generation: bool,
                 client_hop: bool = False) -> None:
        self.upstream = upstream.rstrip("/")
        # client_hop: harness -> Kairos relay. Body forwarded untouched (no provider pin, no usage field),
        # except tool-call arguments restored byte for byte (see _restore_tool_args).
        self.client_hop = client_hop
        self.tool_args: dict[str, str] = {}
        self.store = store
        self.api_key = api_key
        self.fetch_generation = fetch_generation
        self.client = httpx.Client(timeout=httpx.Timeout(600.0, connect=30.0))
        self.pending_generations: list[tuple[int, str]] = []
        self._gen_lock = threading.Lock()

    def remember_generation(self, call_id: int, gid: str) -> None:
        with self._gen_lock:
            self.pending_generations.append((call_id, gid))


def make_handler(state: ProxyState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
            return

        def _read_body(self) -> bytes:
            length = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(length) if length else b""

        def _forward(self, method: str) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            # Normalize so both /v1/... and /... work against OpenRouter-style bases.
            if not path.startswith("/"):
                path = "/" + path
            # Clients send /v1/chat/completions; upstream base already ends with /v1 (OpenRouter: .../api/v1).
            if state.upstream.endswith("/v1") and (path == "/v1" or path.startswith("/v1/")):
                path = path[3:]
            upstream_url = state.upstream + path
            if parsed.query:
                upstream_url += "?" + parsed.query

            raw_body = self._read_body() if method in {"POST", "PUT", "PATCH"} else b""
            request_json: Any = None
            forward_body = raw_body
            if raw_body:
                try:
                    request_json = json.loads(raw_body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    request_json = {"_raw": raw_body.decode("utf-8", errors="replace")}
                else:
                    if isinstance(request_json, dict) and path.rstrip("/").endswith(
                        "chat/completions"
                    ):
                        if state.client_hop:
                            if _restore_tool_args(request_json, state.tool_args):
                                forward_body = json.dumps(request_json).encode("utf-8")
                        else:
                            request_json = _pin_transport(_force_usage_include(dict(request_json)))
                            forward_body = json.dumps(request_json).encode("utf-8")

            headers = {
                key: value
                for key, value in self.headers.items()
                if key.lower() not in {"host", "content-length", "connection", "authorization", "x-api-key"}
            }
            # The agent container only holds a dummy token: the OpenRouter key never leaves the host.
            if state.client_hop:
                if self.headers.get("Authorization"):
                    headers["Authorization"] = self.headers["Authorization"]
            elif state.api_key:
                headers["Authorization"] = f"Bearer {state.api_key}"
            if forward_body and "content-type" not in {k.lower() for k in headers}:
                headers["Content-Type"] = "application/json"

            # Optional model fallback on refusal (protein_opus_2112 used it; off here, FALLBACK_MODEL None).
            req_j, fwd = request_json, forward_body
            if isinstance(req_j, dict) and req_j.get("stream") and method == "POST":
                self._stream(method, upstream_url, path, headers, req_j, fwd)
                return
            for _hop in range(2):
                ts_start = time.time()
                error = None
                status = 0
                response_json: Any = None
                usage_json = None
                generation_id = None
                served_by = None
                response_bytes = b""
                try:
                    upstream = state.client.request(
                        method, upstream_url, content=fwd or None, headers=headers
                    )
                    status = upstream.status_code
                    response_bytes = upstream.content
                    ctype = upstream.headers.get("content-type", "")
                    if "text/event-stream" in ctype:
                        response_json = _reassemble_sse(response_bytes)
                        # Return reassembled JSON to clients that did not ask for stream,
                        # but if the client asked for stream, pass SSE through.
                        want_stream = isinstance(req_j, dict) and bool(
                            req_j.get("stream")
                        )
                        if want_stream:
                            out_body = response_bytes
                            out_ctype = ctype
                        else:
                            out_body = json.dumps(response_json).encode("utf-8")
                            out_ctype = "application/json"
                    else:
                        try:
                            response_json = json.loads(response_bytes.decode("utf-8") or "null")
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            response_json = {
                                "_raw": response_bytes.decode("utf-8", errors="replace")
                            }
                        out_body = response_bytes
                        out_ctype = ctype or "application/json"
                    if isinstance(response_json, dict):
                        usage = response_json.get("usage")
                        if isinstance(usage, dict):
                            usage_json = json.dumps(usage)
                        generation_id = _extract_generation_id(response_json, upstream.headers)
                        if isinstance(response_json.get("provider"), str):
                            served_by = response_json["provider"]
                except Exception as exc:  # noqa: BLE001
                    error = f"{type(exc).__name__}: {exc}"
                    status = 502
                    response_json = {"error": {"message": error, "type": "proxy_error"}}
                    out_body = json.dumps(response_json).encode("utf-8")
                    out_ctype = "application/json"

                ts_end = time.time()
                row = {
                    "ts_start": ts_start,
                    "ts_end": ts_end,
                    "duration_ms": (ts_end - ts_start) * 1000.0,
                    "method": method,
                    "path": path,
                    "http_status": status,
                    "request_json": json.dumps(
                        {
                            "headers": _scrub_headers(dict(self.headers)),
                            "body": req_j,
                        },
                        ensure_ascii=False,
                    ),
                    "response_json": json.dumps(response_json, ensure_ascii=False),
                    "usage_json": usage_json,
                    "generation_id": generation_id,
                    "native_tokens_prompt": None,
                    "native_tokens_completion": None,
                    "native_tokens_cached": None,
                    "native_tokens_cache_write": None,
                    "total_cost": None,
                    "provider": served_by,
                    "error": error,
                }
                call_id = state.store.insert(row)
                if generation_id:
                    state.remember_generation(call_id, generation_id)
                if not (FALLBACK_MODEL and _hop == 0 and _is_refusal(response_json) and isinstance(req_j, dict)
                        and req_j.get("model") == "anthropic/claude-opus-5.5"):
                    break
                req_j = dict(req_j, model=FALLBACK_MODEL)
                fwd = json.dumps(req_j).encode("utf-8")

            self.send_response(status if status else 502)
            self.send_header("Content-Type", out_ctype)
            self.send_header("Content-Length", str(len(out_body)))
            self.end_headers()
            self.wfile.write(out_body)

        def _stream(self, method: str, url: str, path: str, headers: dict[str, str],
                    req_j: dict[str, Any], fwd: bytes) -> None:
            """Pass SSE through chunk by chunk (Pi has a 300 s HTTP idle timeout), log the reassembled reply."""
            ts_start = time.time()
            error = None
            status = 502
            raw = bytearray()
            up_headers = httpx.Headers()
            try:
                with state.client.stream(method, url, content=fwd, headers=headers) as upstream:
                    status = upstream.status_code
                    up_headers = upstream.headers
                    self.send_response(status)
                    self.send_header("Content-Type", upstream.headers.get("content-type", "text/event-stream"))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    for chunk in upstream.iter_raw():
                        raw.extend(chunk)
                        self.wfile.write(chunk)
                        self.wfile.flush()
            except Exception as exc:  # noqa: BLE001
                error = f"{type(exc).__name__}: {exc}"
            self.close_connection = True
            if b"data:" in raw:
                response_json: Any = _reassemble_sse(bytes(raw))
            else:
                try:
                    response_json = json.loads(bytes(raw).decode("utf-8") or "null")
                except (UnicodeDecodeError, json.JSONDecodeError):
                    response_json = {"_raw": bytes(raw).decode("utf-8", errors="replace"), "error": error}
            usage_json = generation_id = served_by = None
            if isinstance(response_json, dict):
                if isinstance(response_json.get("usage"), dict):
                    usage_json = json.dumps(response_json["usage"])
                generation_id = _extract_generation_id(response_json, up_headers)
                if isinstance(response_json.get("provider"), str):
                    served_by = response_json["provider"]
                for choice in response_json.get("choices") or []:
                    for tc in (choice.get("message") or {}).get("tool_calls") or []:
                        if tc.get("id"):
                            state.tool_args[tc["id"]] = (tc.get("function") or {}).get("arguments") or ""
            ts_end = time.time()
            call_id = state.store.insert({
                "ts_start": ts_start, "ts_end": ts_end, "duration_ms": (ts_end - ts_start) * 1000.0,
                "method": method, "path": path, "http_status": status,
                "request_json": json.dumps({"headers": _scrub_headers(dict(self.headers)), "body": req_j},
                                           ensure_ascii=False),
                "response_json": json.dumps(response_json, ensure_ascii=False), "usage_json": usage_json,
                "generation_id": generation_id, "native_tokens_prompt": None, "native_tokens_completion": None,
                "native_tokens_cached": None, "native_tokens_cache_write": None, "total_cost": None,
                "provider": served_by, "error": error,
            })
            if generation_id and not state.client_hop:
                state.remember_generation(call_id, generation_id)

        def do_GET(self) -> None:  # noqa: N802
            self._forward("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._forward("POST")

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.end_headers()

    return Handler


def fetch_generations(state: ProxyState) -> None:
    """After the run: GET /generation?id=... for every recorded id (real OpenRouter or fake)."""
    if not state.fetch_generation:
        return
    key = state.api_key
    base = state.upstream.rstrip("/")
    # Prefer OpenRouter native endpoint when upstream is the real API; otherwise hit upstream.
    openrouter = os.environ.get("OPENROUTER_NATIVE_BASE", "https://openrouter.ai/api/v1").rstrip(
        "/"
    )
    with state._gen_lock:
        pending = list(state.pending_generations)
    for call_id, gid in pending:
        urls = [
            f"{openrouter}/generation?id={gid}",
            f"{base}/generation?id={gid}",
        ]
        data = None
        for url in urls:
            try:
                headers = {"Authorization": f"Bearer {key}"} if key else {}
                resp = state.client.get(url, headers=headers)
                if resp.status_code >= 400:
                    continue
                payload = resp.json()
                data = payload.get("data", payload) if isinstance(payload, dict) else None
                if isinstance(data, dict):
                    break
            except Exception:  # noqa: BLE001
                continue
        if not isinstance(data, dict):
            continue
        cached = data.get("native_tokens_cached")
        if cached is None:
            cached = data.get("native_tokens_prompt_cached")
        cache_write = data.get("native_tokens_cache_write")
        if cache_write is None:
            cache_write = data.get("native_tokens_prompt_cache_write")
        state.store.update_generation(
            call_id,
            {
                "native_tokens_prompt": data.get("native_tokens_prompt"),
                "native_tokens_completion": data.get("native_tokens_completion"),
                "native_tokens_cached": cached,
                "native_tokens_cache_write": cache_write,
                "total_cost": data.get("total_cost"),
                "provider": data.get("provider_name") or data.get("provider"),
            },
        )


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--upstream", required=True, help="Upstream base, e.g. http://127.0.0.1:9xxx/v1")
    parser.add_argument("--db", required=True)
    parser.add_argument("--jsonl", required=True)
    parser.add_argument("--ready-file", default="")
    parser.add_argument("--pid-file", default="")
    parser.add_argument(
        "--fetch-generation",
        action="store_true",
        help="Unused at serve time; generations are fetched by --finalize",
    )
    parser.add_argument("--client-hop", action="store_true",
                        help="Relay harness -> Kairos: no provider pin, restore tool-call arguments")
    parser.add_argument(
        "--finalize",
        action="store_true",
        help="Fetch generation metadata for ids already in the DB and exit",
    )
    args = parser.parse_args()

    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    store = Store(args.db, args.jsonl)
    state = ProxyState(args.upstream, store, api_key, fetch_generation=True, client_hop=args.client_hop)

    if args.finalize:
        # Rebuild pending list from DB.
        with store._connect() as conn:
            rows = conn.execute(
                "SELECT id, generation_id FROM calls WHERE generation_id IS NOT NULL"
            ).fetchall()
        for row in rows:
            state.remember_generation(int(row["id"]), str(row["generation_id"]))
        fetch_generations(state)
        return

    handler = make_handler(state)
    server = ThreadingHTTPServer((args.host, args.port), handler)
    if args.pid_file:
        with open(args.pid_file, "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))
    if args.ready_file:
        with open(args.ready_file, "w", encoding="utf-8") as fh:
            fh.write(f"{args.host}:{args.port}\n")
    try:
        server.serve_forever()
    finally:
        state.client.close()


if __name__ == "__main__":
    main()
