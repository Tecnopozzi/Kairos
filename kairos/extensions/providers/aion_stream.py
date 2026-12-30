"""Streaming locale di sfondo: chiude il socket e scarta il parziale al turno utente.

Anche percorso anti-loop (`risposta_antiloop`): stream:true, rilevatore sui
token in arrivo, chiusura connessione al primo scatto. Dietro
`KAIROS_ANTILOOP_STREAM` (spento di default).
"""
from __future__ import annotations

import json
import socket
import threading
import time
from typing import Any

import httpx

from kairos.core import precedenza


def _spegni(rete: Any) -> None:
    """shutdown sblocca anche una read ferma (Windows e POSIX); poi close libera."""
    if rete is not None:
        sock = rete.get_extra_info("socket")
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        rete.close()


def _accumula_delta(
    messaggio: dict[str, Any],
    chiamate: dict[int, dict[str, Any]],
    delta: dict[str, Any],
) -> None:
    for chiave, valore in delta.items():
        if chiave == "tool_calls":
            for pezzo in valore:
                call = chiamate.setdefault(
                    pezzo["index"],
                    {"type": "function", "function": {"name": "", "arguments": ""}},
                )
                for k in ("id", "type"):
                    if pezzo.get(k):
                        call[k] = pezzo[k]
                for k, v in pezzo.get("function", {}).items():
                    call["function"][k] = call["function"].get(k, "") + (v or "")
        elif isinstance(valore, str):
            messaggio[chiave] = messaggio.get(chiave, "") + valore


def _argomenti_accumulati(chiamate: dict[int, dict[str, Any]]) -> str:
    pezzi = []
    for i in sorted(chiamate):
        args = (chiamate[i].get("function") or {}).get("arguments") or ""
        if args:
            pezzi.append(args.replace("\\n", "\n"))
    return "\n".join(pezzi)


def risposta_interrompibile(trasporto: httpx.BaseTransport, richiesta: httpx.Request) -> httpx.Response:
    """SSE sul filo, risposta intera al chiamante sync; mai pubblicare un parziale."""
    iniziato = time.time()
    precedenza.controlla()
    corpo = json.loads(richiesta.content)
    corpo["stream"] = True
    corpo["stream_options"] = {"include_usage": True}
    headers = httpx.Headers(richiesta.headers)
    headers.pop("content-length", None)
    headers.pop("transfer-encoding", None)
    fine, interrotto = threading.Event(), threading.Event()
    risorse: dict[str, Any] = {}
    precedente_trace = richiesta.extensions.get("trace")
    # Soffitto Windows/POSIX: DNS e handshake prima del socket esposto da HTTPcore
    # restano soggetti ai timeout; non si interrompono con questo watcher.

    def trace(evento: str, info: dict[str, Any]) -> None:
        if evento.endswith(("connect_tcp.complete", "start_tls.complete")):
            risorse["rete"] = info["return_value"]
            if interrotto.is_set():
                _spegni(risorse["rete"])
                raise precedenza.SfondoRimandato()
        if precedente_trace is not None:
            precedente_trace(evento, info)

    effettiva = httpx.Request(
        richiesta.method, richiesta.url, headers=headers,
        content=json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
        extensions={**richiesta.extensions, "trace": trace},
    )

    def sorveglia() -> None:
        while not fine.wait(0.05):
            try:
                attivo = precedenza.utente_attivo(da=iniziato)
            except Exception:
                # Senza segnale leggibile lo sfondo cede, non occupa la GPU.
                attivo = True
            if attivo:
                interrotto.set()
                _spegni(risorse.get("rete"))
                risposta = risorse.get("risposta")
                if risposta is not None:
                    risposta.close()
                return

    watcher = threading.Thread(target=sorveglia, name="aion-cede", daemon=True)
    watcher.start()
    risposta = None
    try:
        risposta = trasporto.handle_request(effettiva)
        risorse["risposta"] = risposta
        risorse["rete"] = risposta.extensions.get("network_stream", risorse.get("rete"))
        if interrotto.is_set():
            raise precedenza.SfondoRimandato()
        if risposta.status_code >= 400:
            risposta.read()
            return risposta
        if "text/event-stream" not in risposta.headers.get("content-type", ""):
            raise RuntimeError("LocalRouter non ha aperto lo streaming richiesto")
        risultato: dict[str, Any] = {}
        messaggio: dict[str, Any] = {"role": "assistant", "content": ""}
        chiamate: dict[int, dict[str, Any]] = {}
        motivo = None
        completo = False
        for riga in risposta.iter_lines():
            if interrotto.is_set():
                raise precedenza.SfondoRimandato()
            if not riga.startswith("data:"):
                continue
            data = riga[5:].strip()
            if data == "[DONE]":
                completo = True
                break
            chunk = json.loads(data)
            risultato.update({k: v for k, v in chunk.items() if k != "choices"})
            for scelta in chunk.get("choices", []):
                if scelta.get("index", 0) != 0:
                    raise RuntimeError("stream locale: piu' di una scelta")
                motivo = scelta.get("finish_reason") or motivo
                _accumula_delta(messaggio, chiamate, scelta.get("delta", {}))
        if interrotto.is_set() or precedenza.utente_attivo(da=iniziato):
            raise precedenza.SfondoRimandato()
        if not completo or motivo is None:
            raise RuntimeError("stream locale incompleto: parziale scartato")
        if chiamate:
            messaggio["tool_calls"] = [chiamate[i] for i in sorted(chiamate)]
        risultato.update(object="chat.completion", choices=[{
            "index": 0, "message": messaggio, "finish_reason": motivo,
        }])
        return httpx.Response(200, json=risultato, extensions={"kairos_richiesta_effettiva": effettiva})
    except Exception:
        if interrotto.is_set():
            raise precedenza.SfondoRimandato() from None
        raise
    finally:
        fine.set()
        watcher.join()
        if risposta is not None:
            risposta.close()


def risposta_antiloop(trasporto: httpx.BaseTransport, richiesta: httpx.Request) -> httpx.Response:
    """SSE con rilevatore: al primo scatto chiude il socket e restituisce il parziale.

    Dietro `config.ANTILOOP_STREAM` (default spento). Serve prima la prova che
    local model server smetta di generare quando il client chiude la connessione.
    """
    from kairos.core.llm import MOTIVO_RIPETIZIONE, risposta_ripete

    corpo = json.loads(richiesta.content or b"{}")
    corpo["stream"] = True
    corpo["stream_options"] = {"include_usage": True}
    headers = httpx.Headers(richiesta.headers)
    headers.pop("content-length", None)
    headers.pop("transfer-encoding", None)
    effettiva = httpx.Request(
        richiesta.method, richiesta.url, headers=headers,
        content=json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
        extensions=dict(richiesta.extensions),
    )
    risposta = trasporto.handle_request(effettiva)
    if risposta.status_code >= 400:
        risposta.read()
        return risposta
    if "text/event-stream" not in risposta.headers.get("content-type", ""):
        # Server non ha aperto lo stream: lascia la risposta intera.
        return risposta
    risultato: dict[str, Any] = {}
    messaggio: dict[str, Any] = {"role": "assistant", "content": ""}
    chiamate: dict[int, dict[str, Any]] = {}
    motivo = None
    interrotto_loop = False
    try:
        for riga in risposta.iter_lines():
            if not riga.startswith("data:"):
                continue
            data = riga[5:].strip()
            if data == "[DONE]":
                break
            chunk = json.loads(data)
            risultato.update({k: v for k, v in chunk.items() if k != "choices"})
            for scelta in chunk.get("choices", []):
                if scelta.get("index", 0) != 0:
                    raise RuntimeError("stream antiloop: piu' di una scelta")
                motivo = scelta.get("finish_reason") or motivo
                _accumula_delta(messaggio, chiamate, scelta.get("delta", {}))
            if risposta_ripete(
                messaggio.get("content") or "",
                reasoning=messaggio.get("reasoning_content") or messaggio.get("reasoning") or "",
                argomenti=_argomenti_accumulati(chiamate),
            ):
                interrotto_loop = True
                motivo = "length"
                _spegni(risposta.extensions.get("network_stream"))
                break
    finally:
        risposta.close()
    if chiamate:
        messaggio["tool_calls"] = [chiamate[i] for i in sorted(chiamate)]
    if interrotto_loop:
        messaggio.setdefault("content", "")
        risultato["kairos_ripetizione"] = True
        risultato["kairos_motivo_fermata"] = MOTIVO_RIPETIZIONE
    risultato.update(object="chat.completion", choices=[{
        "index": 0,
        "message": messaggio,
        "finish_reason": motivo or "length",
    }])
    return httpx.Response(200, json=risultato, extensions={"kairos_richiesta_effettiva": effettiva})
