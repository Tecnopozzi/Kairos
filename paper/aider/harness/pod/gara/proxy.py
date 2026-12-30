"""Proxy di misura davanti a llama-server: una riga JSONL per ogni chiamata a /v1/chat/completions.

Uso: proxy.py --porta 8082 --upstream http://127.0.0.1:8080 --log chiamate.jsonl [--forza]
--forza (braccio nudo, come ua_proxy.py delle gare nude): temperatura 0, max_tokens <= 8192,
pensiero spento. Senza, la richiesta passa intatta (Kairos decide da sé).
"""
from __future__ import annotations

import argparse
import http.client
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

MAX_TOKEN_FORZATI = 8192


def forza(corpo: dict) -> dict:
    """Corpo della richiesta con le impostazioni delle gare nude."""
    corpo = dict(corpo)
    corpo["temperature"] = 0
    corpo["max_tokens"] = min(int(corpo.get("max_tokens") or MAX_TOKEN_FORZATI), MAX_TOKEN_FORZATI)
    kw = dict(corpo.get("chat_template_kwargs") or {})
    kw["enable_thinking"] = False
    corpo["chat_template_kwargs"] = kw
    return corpo


def estrai_conteggi(raw: bytes) -> dict:
    """Token e cache dalla risposta di llama-server, JSON intero o flusso SSE (ultimo pezzo che li porta)."""
    testo = raw.decode("utf-8", "replace")
    pezzi: list[dict] = []
    if testo.lstrip().startswith("data:"):
        for riga in testo.splitlines():
            if riga.startswith("data:") and riga[5:].strip() not in ("", "[DONE]"):
                try:
                    pezzi.append(json.loads(riga[5:]))
                except ValueError:
                    pass
    else:
        try:
            pezzi.append(json.loads(testo))
        except ValueError:
            pass
    timings: dict = {}
    usage: dict = {}
    finish = None
    for p in pezzi:
        timings = p.get("timings") or timings
        usage = p.get("usage") or usage
        for c in p.get("choices") or []:
            finish = c.get("finish_reason") or finish
    cache = int(timings.get("cache_n") or 0)
    rifatti = int(timings.get("prompt_n") or 0)
    gen = int(timings.get("predicted_n") or usage.get("completion_tokens") or 0)
    prompt = int(usage.get("prompt_tokens") or 0) or cache + rifatti
    return {"prompt": prompt, "cache": cache, "generati": gen, "finish": finish}


class Proxy(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, upstream: str, log: Path, forzato: bool, slot: int | None = None):
        super().__init__(addr, Gestore)
        self.slot = slot  # 19/11: un Kairos per slot, la sua cache non la tocca nessun altro
        u = urlsplit(upstream)
        self.up_host, self.up_porta = u.hostname, u.port or 80
        self.log, self.forzato, self.lock = log, forzato, threading.Lock()

    def scrivi(self, riga: dict) -> None:
        with self.lock, self.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(riga) + "\n")


class Gestore(BaseHTTPRequestHandler):
    def log_message(self, *a) -> None:
        pass

    def _su(self, percorso: str, corpo: dict) -> dict:
        srv: Proxy = self.server  # type: ignore[assignment]
        conn = http.client.HTTPConnection(srv.up_host, srv.up_porta, timeout=600)
        try:
            conn.request("POST", percorso, body=json.dumps(corpo), headers={"Content-Type": "application/json"})
            r = conn.getresponse()
            dati = r.read()
            if r.status >= 400:
                raise ValueError(f"{percorso}: {r.status} {dati[:200]!r}")
            return json.loads(dati or b"{}")
        finally:
            conn.close()

    def _kv(self) -> None:
        """19/11: i due comandi di cache del LocalRouter di casa (server.py /v1/kv/*), sopra llama-server.

        prefisso: renderizza il template, tronca alla fine esatta di `fino_a`, scalda la KV con n_predict 0.
        slot: salva o ripristina lo slot 0 (llama-server con --slot-save-path).
        """
        n = int(self.headers.get("Content-Length") or 0)
        try:
            j = json.loads(self.rfile.read(n) or b"{}")
            if self.path.split("?")[0].endswith("/kv/prefisso"):
                r = self._su("/apply-template", {"messages": j["messages"], "tools": j.get("tools") or [],
                                                 "add_generation_prompt": True})
                prompt = r.get("prompt") or r.get("content") or ""
                fine = prompt.rfind(j["fino_a"])
                if fine < 0:
                    raise ValueError("fino_a non compare nel prompt renderizzato")
                prefisso = prompt[: fine + len(j["fino_a"])]
                corpo = {"prompt": prefisso, "n_predict": 0, "cache_prompt": True}
                if self.server.slot is not None:
                    corpo["id_slot"] = self.server.slot
                up = self._su("/completion", corpo)
                esito = {"ok": True, "caratteri": len(prefisso), "upstream": up}
            else:
                slot = self.server.slot or 0
                nome = j["nome"] if self.server.slot is None else f"s{slot}_{j['nome']}"
                up = self._su(f"/slots/{slot}?action={j['azione']}", {"filename": nome})
                esito = {"ok": True, "azione": j["azione"], "nome": j["nome"], "upstream": up}
            stato, corpo = 200, json.dumps(esito).encode()
        except (ValueError, KeyError, OSError, http.client.HTTPException) as e:
            stato, corpo = 502, json.dumps({"detail": str(e)}).encode()
        self.send_response(stato)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _passa(self) -> None:
        if self.command == "POST" and "/kv/" in self.path:
            return self._kv()
        srv: Proxy = self.server  # type: ignore[assignment]
        n = int(self.headers.get("Content-Length") or 0)
        corpo = self.rfile.read(n) if n else b""
        chat = self.path.split("?")[0].endswith("/chat/completions") and self.command == "POST"
        flusso = False
        if chat:
            try:
                j = json.loads(corpo)
                flusso = bool(j.get("stream"))
                if srv.forzato:
                    j = forza(j)
                if srv.slot is not None:
                    j["id_slot"] = srv.slot
                corpo = json.dumps(j).encode()
            except ValueError:
                pass
        t0 = time.time()
        conn = http.client.HTTPConnection(srv.up_host, srv.up_porta, timeout=3600)
        stato, acc = 502, b""
        try:
            h = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "content-length", "connection")}
            conn.request(self.command, self.path, body=corpo or None, headers={**h, "Content-Length": str(len(corpo))})
            r = conn.getresponse()
            stato = r.status
            self.send_response(stato)
            self.send_header("Content-Type", r.getheader("Content-Type", "application/json"))
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                pezzo = r.read1(65536)
                if not pezzo:
                    break
                acc += pezzo if chat else b""
                self.wfile.write(pezzo)
                self.wfile.flush()
        except (OSError, http.client.HTTPException):
            if stato == 502:
                try:
                    self.send_error(502)
                except OSError:
                    pass
        finally:
            conn.close()
            if chat:
                srv.scrivi({"t0": t0, "t1": time.time(), "secondi": round(time.time() - t0, 3),
                            "stato": stato, "stream": flusso, **estrai_conteggi(acc)})

    do_GET = do_POST = do_OPTIONS = _passa


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, required=True)
    ap.add_argument("--upstream", default="http://127.0.0.1:8080")
    ap.add_argument("--log", type=Path, required=True)
    ap.add_argument("--forza", action="store_true")
    ap.add_argument("--slot", type=int, help="fissa ogni chiamata e la fotografia a questo slot di llama-server")
    a = ap.parse_args()
    a.log.parent.mkdir(parents=True, exist_ok=True)
    Proxy(("127.0.0.1", a.porta), a.upstream, a.log, a.forza, a.slot).serve_forever()


if __name__ == "__main__":
    main()
