#!/usr/bin/env python3
"""Canned OpenAI-compatible upstream for dry runs (no paid provider calls).

Adapted from the Opus kit for Pi dry runs: runs one read-only command, then
ends with a text answer (Pi has no submit command); answers SSE when the request asks for stream."""
from __future__ import annotations

import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

# Pi has no submit command: a run ends when the model answers with text and no tool call.
# Read-only on purpose: Kairos 0.1.0 refuses a source-file write before a reproduction check, so a
# canned write would never reach the client; this one proves the Kairos -> Pi tool bridge.
_WRITE_CMD = "ls -la /app && python --version"
_WRITE_MARK = "ls -la /app"
_DONE_TEXT = "Dry-run: listing done, work complete."

_lock = threading.Lock()
_call_n = 0


def _base(model: str) -> dict[str, Any]:
    return {
        "id": f"gen-dry-{uuid.uuid4().hex[:16]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "provider": "fake-upstream",
        "usage": {
            "prompt_tokens": 12,
            "completion_tokens": 8,
            "total_tokens": 20,
            "prompt_tokens_details": {"cached_tokens": 0},
            "completion_tokens_details": {"reasoning_tokens": 0},
        },
    }


def _text_response(text: str, *, model: str) -> dict[str, Any]:
    out = _base(model)
    out["choices"] = [
        {
            "index": 0,
            "message": {"role": "assistant", "content": text},
            "finish_reason": "stop",
        }
    ]
    return out


def _tool_name(tools: list[Any]) -> str:
    names = [((t.get("function") or {}).get("name") or t.get("name")) for t in tools if isinstance(t, dict)]
    if "bash" in names:
        return "bash"
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        if tool.get("type") == "function":
            name = (tool.get("function") or {}).get("name")
            if name:
                return str(name)
        name = tool.get("name")
        if name:
            return str(name)
    return "bash"


def _tool_response(command: str, *, model: str, tool_name: str) -> dict[str, Any]:
    out = _base(model)
    # Prefer OpenAI tools style; some Kairos paths expect the function name from the catalog.
    args: dict[str, Any]
    if tool_name == "bash":
        args = {"command": command}
    else:
        # Generic fallback: put the shell command in the most common argument keys.
        args = {"command": command, "code": command, "input": command}
    out["choices"] = [
        {
            "index": 0,
            "message": {
                "role": "assistant",
                "content": "Dry-run canned action.",
                "tool_calls": [
                    {
                        "id": f"call_{uuid.uuid4().hex[:12]}",
                        "type": "function",
                        "function": {
                            "name": tool_name,
                            "arguments": json.dumps(args),
                        },
                    }
                ],
            },
            "finish_reason": "tool_calls",
        }
    ]
    # Synthetic opaque item: proves transport replay without a real model call.
    out["choices"][0]["message"]["reasoning_details"] = [
        {"type": "reasoning.encrypted", "id": "rs_dry", "data": "opaque-dry-test",
         "format": "openai-responses-v1", "index": 0}
    ]
    return out


def _write_phase_done(messages: list[Any]) -> bool:
    """True after a real client write, or after the engine stops retrying the write."""
    saw_write = False
    for index, message in enumerate(messages):
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        call_id = ""
        matched = False
        for tc in message.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            args = str((tc.get("function") or {}).get("arguments") or "")
            if _WRITE_MARK in args:
                matched = True
                call_id = str(tc.get("id") or "")
                break
        if not matched:
            continue
        saw_write = True
        for follow in messages[index + 1 :]:
            if not isinstance(follow, dict) or follow.get("role") != "tool":
                continue
            if call_id and follow.get("tool_call_id") not in (None, call_id):
                continue
            result = str(follow.get("content") or "")
            # Client executed the write.
            if result and not result.startswith("NOT EXECUTED") and not result.startswith("Error:"):
                if not result.startswith("run stopped"):
                    return True
            # Engine gave up after repeated refusals — advance to submit for dry-run.
            if result.startswith("run stopped"):
                return True
            break
    # Fallback: any tool result mentioning the engine stop after write attempts.
    if saw_write:
        for message in messages:
            if isinstance(message, dict) and message.get("role") == "tool":
                if str(message.get("content") or "").startswith("run stopped"):
                    return True
    return False


_craft_calls = 0
# With KAIROS_PROFILO=cloud the engine retries refused writes longer and restarts Dedalo
# with a fresh history, so the history-based check never fires: submit after a few writes.
_MAX_WRITE_ATTEMPTS = 6


def _next_command(body: dict[str, Any]) -> str | None:
    global _craft_calls
    messages = body.get("messages") or []
    with _lock:
        _craft_calls += 1
        attempts = _craft_calls
    if attempts > _MAX_WRITE_ATTEMPTS or _write_phase_done(messages):
        return None
    return _WRITE_CMD


def _message_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "\n".join(parts)
    return ""


def _joined_text(body: dict[str, Any]) -> str:
    return "\n".join(_message_text(m) for m in (body.get("messages") or []) if isinstance(m, dict))


def _user_blob(body: dict[str, Any]) -> str:
    parts = []
    for message in body.get("messages") or []:
        if isinstance(message, dict) and message.get("role") == "user":
            parts.append(_message_text(message))
    return "\n".join(parts)


def _is_craftsman_turn(body: dict[str, Any]) -> bool:
    """Dedalo (or forced bash) must receive real tool_calls, not orientation text."""
    if _forced_tool_name(body):
        return True
    user = _user_blob(body)
    return (
        "NOW you are «dedalo»" in user
        or "NOW you are «Dedalo»" in user
        or "Execute the commission using bash" in user
        or "using bash from the first step" in user
    )


def _is_orientation_turn(body: dict[str, Any]) -> bool:
    """Router/planner turns list bash but refuse workspace actions."""
    if _is_craftsman_turn(body):
        return False
    user = _user_blob(body)
    return (
        "NOW decide how to carry out" in user
        or "NOW you are «demiurgo»" in user
        or "hand executable work to the craftsman" in user
    )


def _text_for_meta(body: dict[str, Any]) -> str:
    """Canned text for Kairos meta calls (tool_choice=none / no tools / orientation)."""
    blob = _joined_text(body)
    user = _user_blob(body)
    # openai_engine._TERMINAL_DECISION: identify submit command from client catalog.
    if "Identify the client's command that submits completed work" in blob:
        return json.dumps({"none": True})
    if "Return WORK:" in blob or "Do not execute tools or delegate" in blob:
        return "WORK: List /app with bash, then report completion."
    # Router / demiurgo: HANDOFF to Dedalo (bash is listed but NOT EXECUTED here).
    if _is_orientation_turn(body):
        return "HANDOFF dedalo: List /app with bash, then stop."
    if "NOW you are Kairos talking to the user" in user:
        return _DONE_TEXT
    return "Dry-run: text-only acknowledgement."


def _forced_tool_name(body: dict[str, Any]) -> str | None:
    choice = body.get("tool_choice")
    if isinstance(choice, dict) and choice.get("type") == "function":
        name = (choice.get("function") or {}).get("name")
        return str(name) if name else None
    return None


def _wants_tool_calls(body: dict[str, Any]) -> bool:
    tools = body.get("tools") or []
    if not tools:
        return False
    choice = body.get("tool_choice", "auto")
    if choice == "none":
        return False
    if _is_craftsman_turn(body):
        return True
    if _is_orientation_turn(body):
        return False
    if isinstance(choice, dict) and choice.get("type") == "function":
        return True
    return True


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        return

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def _send(self, code: int, body: dict[str, Any] | list[Any]) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_chat(self, body: dict[str, Any], out: dict[str, Any]) -> None:
        """JSON, or the same completion as SSE chunks when the client asked for stream (Pi always does)."""
        if not body.get("stream"):
            self._send(200, out)
            return
        choice = out["choices"][0]
        msg = dict(choice["message"])
        if msg.get("tool_calls"):
            msg["tool_calls"] = [dict(tc, index=i) for i, tc in enumerate(msg["tool_calls"])]
        head = {k: out[k] for k in ("id", "created", "model", "provider")}
        chunks = [
            dict(head, object="chat.completion.chunk", choices=[{"index": 0, "delta": msg, "finish_reason": None}]),
            dict(head, object="chat.completion.chunk", choices=[{"index": 0, "delta": {}, "finish_reason": choice["finish_reason"]}]),
            dict(head, object="chat.completion.chunk", choices=[], usage=out["usage"]),
        ]
        data = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        raw = data.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path.endswith("/models"):
            self._send(
                200,
                {
                    "object": "list",
                    "data": [
                        {
                            "id": "openai/gpt-6.3-astra",
                            "object": "model",
                            "created": 0,
                            "owned_by": "fake",
                        },
                        {
                            "id": "openrouter:openai/gpt-6.3-astra",
                            "object": "model",
                            "created": 0,
                            "owned_by": "fake",
                        },
                    ],
                },
            )
            return
        if "/generation" in path:
            self._send(
                200,
                {
                    "data": {
                        "id": "gen-dry",
                        "native_tokens_prompt": 12,
                        "native_tokens_completion": 8,
                        "native_tokens_cached": 0,
                        "native_tokens_reasoning": 0,
                        "native_tokens_cache_write": 0,
                        "cache_discount": 0,
                        "total_cost": 0.0,
                        "provider_name": "fake-upstream",
                        "model": "fake",
                    }
                },
            )
            return
        self._send(404, {"error": {"message": f"unknown path {path}"}})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if not path.endswith("/chat/completions"):
            self._send(404, {"error": {"message": f"unknown path {path}"}})
            return
        body = self._read_json()
        model = str(body.get("model") or "fake")
        global _call_n
        with _lock:
            _call_n += 1
        # Kairos meta/orientation: never invent tool_calls (tool_choice=none or no workspace).
        if not _wants_tool_calls(body):
            self._send_chat(body, _text_response(_text_for_meta(body), model=model))
            return
        tools = body.get("tools") or []
        forced = _forced_tool_name(body)
        # Forced closing tool → submit command; otherwise write-then-submit sequence.
        if forced:
            command, tool_name = "ls /app", forced
        else:
            command, tool_name = _next_command(body), _tool_name(tools)
        if command is None:
            self._send_chat(body, _text_response(_DONE_TEXT, model=model))
            return
        self._send_chat(body, _tool_response(command, model=model, tool_name=tool_name))


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--ready-file", default="")
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    if args.ready_file:
        with open(args.ready_file, "w", encoding="utf-8") as fh:
            fh.write(f"{args.host}:{args.port}\n")
    server.serve_forever()


if __name__ == "__main__":
    main()
