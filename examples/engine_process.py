"""Run the installed engine on its own port, with a recorder between it and the model server.

The engine is started the way anyone starts it. The recorder keeps every request it
sends to the model and the counters the model server returns.
"""
from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx


class Recorder:
    """HTTP proxy: forwards each model call and appends one record to `calls`."""

    def __init__(self, base_url: str, model: str, key: str = "", *, extra: dict | None = None,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.base_url, self.model, self.extra = base_url.rstrip("/"), model, extra or {}
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.client = httpx.Client(transport=transport, timeout=1800)
        self.calls: list[dict] = []
        self.lock = threading.Lock()  # one model call at a time: `calls` is the real order
        recorder = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: object) -> None:
                pass

            def answer(self, status: int, content: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def do_GET(self) -> None:
                if self.path.endswith("/models"):
                    self.answer(200, json.dumps({"object": "list", "data": [recorder.catalogue()]}).encode())
                else:
                    self.answer(200, b'{"status": "ok"}')

            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path.endswith("/chat/completions"):
                    self.answer(*recorder.forward(json.loads(body)))
                else:
                    self.answer(404, b'{"error": {"message": "not available through the recorder"}}')

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"

    def __enter__(self) -> Recorder:
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.client.close()

    def catalogue(self) -> dict:
        """The server's own entry for the model (it may declare the context size), else just the id."""
        try:
            data = self.client.get(self.base_url + "/models", headers=self.headers, timeout=30).json()["data"]
            return next(entry for entry in data if entry.get("id") == self.model)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, StopIteration):
            return {"id": self.model, "object": "model"}

    def forward(self, body: dict) -> tuple[int, bytes]:
        with self.lock:
            start = time.perf_counter()
            try:
                response = self.client.post(self.base_url + "/chat/completions", headers=self.headers,
                                            json=body | self.extra)
                status, content = response.status_code, response.content
            except httpx.HTTPError as exc:
                status, content = 502, json.dumps({"error": {"message": f"{type(exc).__name__}: {exc}"}}).encode()
            wall = time.perf_counter() - start
            try:
                data = json.loads(content)
            except ValueError:
                data = {}
            data = data if isinstance(data, dict) else {}
            choice = (data.get("choices") or [{}])[0]
            self.calls.append({
                "status": status, "wall_s": round(wall, 3), "model": data.get("model"),
                "finish_reason": choice.get("finish_reason"), "usage": data.get("usage"),
                "timings": data.get("timings"), "error": data.get("error"),
                "messages": body.get("messages") or [], "tools": body.get("tools") or [],
                "answer": choice.get("message")})
            return status, content


class Engine:
    """`kairos-engine` in a child process, in an empty data folder, pointed at `model_url`."""

    def __init__(self, model_url: str, model: str, **settings: str) -> None:
        self.key = secrets.token_hex(16)
        self.folder = tempfile.TemporaryDirectory(prefix="kairos-proof-", ignore_cleanup_errors=True)
        root = Path(self.folder.name)
        self.traces, self.log = root / "traces", root / "engine.out"
        (root / "data").mkdir()
        self.model = f"localrouter:{model}"
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}/v1"
        # The caller's own Kairos and provider settings must not leak in.
        clean = {name: value for name, value in os.environ.items()
                 if not name.startswith(("KAIROS_", "LOCALROUTER_")) and not name.endswith("_API_KEY")}
        self.env = clean | {
            "KAIROS_USO": "modello", "KAIROS_PROJECT_DIR": str(root), "KAIROS_DATA_DIR": str(root / "data"),
            "KAIROS_DB_PATH": str(root / "data" / "engine.db"), "KAIROS_LOG_FILE": str(root / "data" / "engine.log"),
            "KAIROS_OPENAI_API_KEY": self.key, "KAIROS_OPENAI_HOST": "127.0.0.1", "KAIROS_OPENAI_PORT": str(port),
            "KAIROS_TRACCIA_GUSCI": "1", "KAIROS_TRACCE_ROOT": str(self.traces),
            "LOCALROUTER_API_BASE": model_url, "LOCALROUTER_API_KEY": "recorder", **settings}

    def __enter__(self) -> Engine:
        with self.log.open("wb") as out:
            self.child = subprocess.Popen([sys.executable, "-m", "kairos.engine_cli"], env=self.env,
                                          cwd=self.folder.name, stdout=out, stderr=subprocess.STDOUT)
        try:
            for _ in range(600):
                if self.child.poll() is not None:
                    raise RuntimeError(f"the engine did not start: {self.output()}")
                try:
                    httpx.get(self.url + "/models", timeout=2)  # 401 without the key: it is listening
                    return self
                except httpx.HTTPError:
                    time.sleep(0.1)
            raise RuntimeError(f"the engine did not answer within a minute: {self.output()}")
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_: object) -> None:
        self.child.terminate()
        try:
            self.child.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.child.kill()
            self.child.wait()
        self.folder.cleanup()

    def output(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")[-2000:]
