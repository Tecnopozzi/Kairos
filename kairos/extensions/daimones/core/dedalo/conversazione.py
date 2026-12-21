"""Fresh Dedalo keeps its conversation in cache (switch KAIROS_DEDALO_CONVERSAZIONE, on by default).

09/12 (C14): a fresh Dedalo used to start from the Demiurgo's prompt alone, so llama.cpp re-read the whole
prompt (cache_n=0 on every restart in the race black boxes). With the switch on, a later Dedalo of the same
turn receives the previous Dedalo conversation unchanged (same messages, same order: the prefix stays
in the KV cache) and only the new planner instructions appended at the end, in one delimited block.

10/12 (C16): the block repeats nothing the conversation already holds. Out go the paragraphs already
sent, the previous answer as the engine quotes it (the assistant messages are above), the engine recaps
written for a fresh Dedalo (commands already run, files already read) and the diffs (the writes are
above; the block names the files). What is left takes a fixed short form: what is wrong now, what to do
next, files concerned.

10/12 (C17): a conversation that does not fit whole, or a block with nothing in it, restarts fresh.
Stubbing the oldest outputs to make room lost the cache and the content it was meant to keep (`adatta`).
"""
from __future__ import annotations

import json
import math
import re
from types import SimpleNamespace
from typing import Any

from kairos import config
from kairos.core import client_tools, gusci

CHIAVE = "conversazione:dedalo"
APERTURA = "NEW INSTRUCTIONS FROM THE PLANNER (they replace earlier instructions where they differ)"
CHIUSURA = "END OF NEW INSTRUCTIONS"
SBAGLIATO = "What is wrong now:"
PROSSIMO = "What to do next:"
FILE = "Files concerned:"
# A body shorter than this is too generic to prove the paragraph was already read.
_CORTO = 80
# The previous answer is the model's own prose: a shorter quote of it is still a quote.
_CORTO_RISPOSTA = 20
_DIFF_FILE = re.compile(r"^diff --git a/(\S+) b/", re.MULTILINE)
_RIGA_DIFF = re.compile(r"^(?:[+\-@ \\]|index |new file mode|deleted file mode|similarity index|rename )")


def attivo() -> bool:
    return not client_tools.protected() or bool(getattr(config, "DEDALO_CONVERSAZIONE", False))


def registra_riepilogo(testo: str) -> None:
    """The engine wrote this recap for a fresh Dedalo: a continuing conversation already holds it."""
    prosecuzioni = gusci.PROSECUZIONI.get()
    if testo and prosecuzioni is not None:
        prosecuzioni.setdefault(gusci.CHIAVE_RIEPILOGHI, []).append(testo)


def _campo(messaggio: Any, nome: str) -> Any:
    return messaggio.get(nome) if isinstance(messaggio, dict) else getattr(messaggio, nome, None)


def _testo(messaggio: Any) -> str:
    contenuto = _campo(messaggio, "content")
    testo = contenuto if isinstance(contenuto, str) else json.dumps(contenuto, ensure_ascii=False, default=str)
    chiamate = _campo(messaggio, "tool_calls")
    if chiamate:
        testo += "\n" + json.dumps(chiamate, ensure_ascii=False, default=str)
    return testo or ""


def _gia_visto(paragrafo: str, visto: str, risposte: str) -> bool:
    """True when the paragraph (or its body after a header line) is already in the conversation."""
    pulito = paragrafo.strip()
    if pulito in visto or pulito in risposte:
        return True
    _intestazione, _, corpo = pulito.partition("\n")
    corpo = corpo.strip()
    return (len(corpo) >= _CORTO and corpo in visto) or (len(corpo) >= _CORTO_RISPOSTA and corpo in risposte)


def _e_diff(paragrafo: str) -> bool:
    righe = [r for r in paragrafo.splitlines() if r.strip()]
    return bool(_DIFF_FILE.search(paragrafo)) or (bool(righe) and all(_RIGA_DIFF.match(r) for r in righe))


def nuove_istruzioni(messaggi_prima: list[Any], sistema: str, compito: str) -> str:
    """The user message appended to the previous conversation: only what it does not already hold."""
    visto = "\n".join(_testo(m) for m in messaggi_prima)
    # The engine quotes the previous answer as its assistant messages joined together.
    risposte = "".join(str(_campo(m, "content") or "") for m in messaggi_prima if _campo(m, "role") == "assistant")
    prosecuzioni = gusci.PROSECUZIONI.get() or {}
    for riepilogo in prosecuzioni.get(gusci.CHIAVE_RIEPILOGHI, []):
        compito = (compito or "").replace(riepilogo, "")
    primo_sistema = next((_testo(m) for m in messaggi_prima if _campo(m, "role") == "system"), "")
    nuovi_sistema = [] if (sistema or "").strip() == primo_sistema.strip() else [
        p.strip() for p in (sistema or "").split("\n\n") if p.strip() and not _gia_visto(p, visto, risposte)
    ]
    file: list[str] = []
    fatti: list[str] = []
    for p in (compito or "").split("\n\n"):
        if not p.strip() or _gia_visto(p, visto, risposte):
            continue
        if _e_diff(p):
            file += [f for f in _DIFF_FILE.findall(p) if f not in file]
            continue
        fatti.append(p.strip())
    # The planner's new prompt is what to do; without one, the task's last paragraph is.
    prossimo = nuovi_sistema or fatti[-1:]
    if nuovi_sistema:
        # What the new prompt already quotes is not repeated.
        fatti = [p for p in fatti if not _gia_visto(p, "\n\n".join(nuovi_sistema), "")]
    else:
        fatti = fatti[:-1]
    parti = [APERTURA]
    if fatti:
        parti.append("\n\n".join([SBAGLIATO, *fatti]))
    if prossimo:
        parti.append("\n\n".join([PROSSIMO, *prossimo]))
    if file:
        parti.append(f"{FILE} {', '.join(file)}")
    return "\n\n".join([*parti, CHIUSURA])


def _byte_richiesta(messaggi: list[Any], blocco: str) -> int:
    """Size of the resumed messages as the window guard measures them: JSON body, UTF-8 bytes.

    Counting characters of the text missed the JSON escaping of code (newlines, quotes) and the
    tool-call envelopes: race replays r000062-71 sent up to 149k bytes for 125k characters of text.
    """
    corpo = [{"role": _campo(m, "role"), "content": _campo(m, "content"), "tool_calls": _campo(m, "tool_calls")}
             for m in messaggi]
    corpo.append({"role": "user", "content": blocco})
    return len(json.dumps(corpo, ensure_ascii=False, default=str).encode("utf-8"))


def _prompt_token(messaggi: list[Any], blocco: str) -> int:
    """Prompt tokens of the resumed request: measured where the server counted them.

    The last assistant message with a recorded ``input_tokens`` gives the real prompt of that call;
    its reply (``output_tokens``) and what follows it are estimated. Without a measure the whole
    the estimate reset Dedalo at 77k-103k real
    tokens on a 131,072 window.
    """
    for i in range(len(messaggi) - 1, -1, -1):
        metriche = _campo(messaggi[i], "metrics")
        if isinstance(metriche, dict):
            metriche = SimpleNamespace(**metriche)
        misurati = int(getattr(metriche, "input_tokens", 0) or 0)
        if _campo(messaggi[i], "role") == "assistant" and misurati > 0:
            misurati += int(getattr(metriche, "output_tokens", 0) or 0)
            return misurati + math.ceil(_byte_richiesta(messaggi[i + 1:], blocco) / config.CARATTERI_PER_TOKEN)
    return math.ceil(_byte_richiesta(messaggi, blocco) / config.CARATTERI_PER_TOKEN)


def _risposta_token() -> int | None:
    """Reply room to reserve: the client's max_tokens, else the one on the last request sent to the model.

    Same reading as ``daimon.finestra_corsa``; without either the caller falls back to MAX_TOKENS_DEDALO.
    """
    bridge = client_tools.active()
    if bridge is not None and bridge.reply_tokens:
        return bridge.reply_tokens
    richiesta = gusci.ULTIMA_RICHIESTA_HTTP.get()
    if richiesta is None:
        return None
    try:
        corpo = json.loads(richiesta.content or b"{}")
    except (TypeError, ValueError):
        return None
    valore = corpo.get("max_completion_tokens") or corpo.get("max_tokens") if isinstance(corpo, dict) else None
    return valore if isinstance(valore, int) and not isinstance(valore, bool) and valore > 0 else None


def _spazio(messaggi: list[Any], blocco: str) -> int:
    """Working room left, reserving the reply that will be asked (else the engine's own cap)."""
    return config.finestra_daimon(
        nudo=True, prompt_token=_prompt_token(messaggi, blocco), risposta_token=_risposta_token(),
    )


def fits_whole(messaggi_prima: list[Any], blocco: str) -> bool:
    """True if the resumed messages plus the new block leave room for one reply and one result.

    with a client executing the tools, resumed
    conversations had no bound; the Demiurgo's grew by a whole check per verification until
    the transport refused the request (estimate 140,203 over 131,072).
    """
    return _spazio(messaggi_prima, blocco) > 0


def adatta(messaggi_prima: list[Any], blocco: str) -> list[Any] | None:
    """The conversation to continue with the new block, or None for a fresh restart.

    Only a conversation that fits whole continues. Shortening it is worse than a fresh restart:
    dropping old outputs moves the first changed byte near the start, so the prefix cache is lost,
    and the model reads again what was dropped (race boxes r000052-54: cache_n=0 on every shortened
    restart, most calls of the next Dedalo spent re-reading). A block with no instruction in it gives
    the continuing Dedalo nothing new to do: the fresh restart carries the planner's whole brief.
    C20: a conversation that fits but leaves the continuing Dedalo less than half a fresh one's room
    restarts fresh too: the window guard would stop it within a few calls (r000062-71: 12 resumes
    stopped at their first call with «context window full»).
    """
    if blocco.strip() == f"{APERTURA}\n\n{CHIUSURA}":
        return None
    if not client_tools.protected():
        return list(messaggi_prima) if fits_whole(messaggi_prima, blocco) else None
    return (list(messaggi_prima) if _spazio(messaggi_prima, blocco) >= config.DEDALO_CONVERSAZIONE_SPAZIO_MINIMO
            else None)
