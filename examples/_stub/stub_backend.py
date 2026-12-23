"""A fake OpenAI-compatible model server, for trying the engine without a model.

It lists one model (`stub-model`) and answers every chat completion with a
fixed text that reports the length of the last user message. It is not a model: use it only
to check that a client, the engine and the wiring between them work.

    python examples/_stub/stub_backend.py            # listens on 127.0.0.1:8080
    python examples/_stub/stub_backend.py --port 9000

Standard library only.
"""
from __future__ import annotations

import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "stub-model"


def _reply_text(body: dict) -> str:
    last = next((m for m in reversed(body.get("messages", [])) if m.get("role") == "user"), {})
    content = last.get("content", "")
    if isinstance(content, list):
        content = " ".join(part.get("text", "") for part in content if isinstance(part, dict))
    return f"stub reply ({len(str(content))} chars received)"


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
        text = _reply_text(body)
        created = int(time.time())
        usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        if not body.get("stream"):
            self._send(200, {"id": "stub-1", "object": "chat.completion", "created": created,
                             "model": body.get("model", MODEL), "usage": usage,
                             "choices": [{"index": 0, "finish_reason": "stop",
                                          "message": {"role": "assistant", "content": text}}]})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        chunks = [{"delta": {"role": "assistant", "content": text}, "finish_reason": None},
                  {"delta": {}, "finish_reason": "stop"}]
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
    args = parser.parse_args()
    print(f"stub backend on http://{args.host}:{args.port}/v1 (model: {MODEL})", flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
