"""A fake OpenAI-compatible model server, for trying the engine without a model.

It lists one model (`stub-model`) and answers every chat completion with a
fixed text that reports the length of the last user message. It is not a model: use it only
to check that a client, the engine and the wiring between them work.

Its `usage` is an imitation too: prompt tokens are the request's characters / 4, and
`cached_tokens` is the prefix shared with the previous request / 4, like a prefix cache.

    python examples/_stub/stub_backend.py            # listens on 127.0.0.1:8080
    python examples/_stub/stub_backend.py --port 9000
    python examples/_stub/stub_backend.py --reply-chars 1600   # long code-like answers
    python examples/_stub/stub_backend.py --fail-after 3       # HTTP 500 from the 4th chat call on
    python examples/_stub/stub_backend.py --empty              # empty content, finish_reason "length"

Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "stub-model"
REPLY_CHARS = 0      # 0 = the short fixed reply
FAIL_AFTER = 0       # 0 = never fail
EMPTY = False
_calls = 0
_last_prompts = {}
_lock = threading.Lock()


def _usage(body: dict, text: str) -> dict:
    prompt = json.dumps(body.get("messages", []), ensure_ascii=False)
    nonce = re.search(r"\[conversation ([a-f0-9]+)\]", prompt)
    key = nonce.group(1) if nonce else "default"
    with _lock:
        shared = len(os.path.commonprefix([prompt, _last_prompts.get(key, "")]))
        _last_prompts[key] = prompt
    completion = max(1, len(text) // 4)
    return {"prompt_tokens": len(prompt) // 4, "completion_tokens": completion,
            "total_tokens": len(prompt) // 4 + completion,
            "prompt_tokens_details": {"cached_tokens": shared // 4}}


def _reply_text(body: dict) -> str:
    last = next((m for m in reversed(body.get("messages", [])) if m.get("role") == "user"), {})
    content = last.get("content", "")
    if isinstance(content, list):
        content = " ".join(part.get("text", "") for part in content if isinstance(part, dict))
    text = f"stub reply ({len(str(content))} chars received)"
    if REPLY_CHARS:
        # Code-like filler: quotes and newlines, which grow when a client re-serialises the history.
        filler = 'def f(x):\n    return "value: %s" % x  # it\'s\n'
        text = (text + "\n" + filler * (REPLY_CHARS // len(filler) + 1))[:REPLY_CHARS]
    return text


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path.rstrip("/") in ("/v1/models", "/models"):
            self._send(200, {"object": "list", "data": [
                {"id": MODEL, "object": "model", "created": 0, "owned_by": "stub"}]})
        else:
            self._send(404, {"error": {"message": "not found"}})

    def do_POST(self) -> None:
        if self.path.rstrip("/") not in ("/v1/chat/completions", "/chat/completions"):
            self._send(404, {"error": {"message": "not found"}})
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        global _calls
        with _lock:
            _calls += 1
            failing = FAIL_AFTER and _calls > FAIL_AFTER
        if failing:
            self._send(500, {"error": {"message": "stub: injected failure"}})
            return
        text = "" if EMPTY else _reply_text(body)
        finish = "length" if EMPTY else "stop"
        created = int(time.time())
        usage = _usage(body, text)
        if not body.get("stream"):
            self._send(200, {"id": "stub-1", "object": "chat.completion", "created": created,
                             "model": body.get("model", MODEL), "usage": usage,
                             "choices": [{"index": 0, "finish_reason": finish,
                                          "message": {"role": "assistant", "content": text}}]})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        chunks = [{"delta": {"role": "assistant", "content": text}, "finish_reason": None},
                  {"delta": {}, "finish_reason": finish}]
        for choice in chunks:
            event = {"id": "stub-1", "object": "chat.completion.chunk", "created": created,
                     "model": body.get("model", MODEL), "choices": [{"index": 0, **choice}]}
            self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
        if (body.get("stream_options") or {}).get("include_usage"):
            event = {"id": "stub-1", "object": "chat.completion.chunk", "created": created,
                     "model": body.get("model", MODEL), "choices": [], "usage": usage}
            self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--reply-chars", type=int, default=0, help="answer length (code-like text)")
    parser.add_argument("--fail-after", type=int, default=0, help="HTTP 500 after this many chat calls")
    parser.add_argument("--empty", action="store_true", help="empty answers, finish_reason length")
    args = parser.parse_args()
    REPLY_CHARS, FAIL_AFTER, EMPTY = args.reply_chars, args.fail_after, args.empty
    print(f"stub backend on http://{args.host}:{args.port}/v1 (model: {MODEL})", flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
