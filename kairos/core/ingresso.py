"""Viste limitate dell'ingresso; l'originale vive solo nel contesto del turno."""

from __future__ import annotations

from kairos.core.model_tools import model_tool

import copy
import json
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from typing import Any, Callable, Iterator

from kairos.core import gusci

SOGLIA_BYTE = 24_000
PAGINA_CARATTERI = 4_000
# Corsia diretta e match_patterns dei daimon: solo la testa. Un mandato con
# sorgente incollato porta «ricordami»/«agorà» nel corpo — non e' un comando.
# I comandi veri («ricordami alle 18…», «agora conferma X») stanno in testa e sono corti.
TESTA_COMANDO_CARATTERI = 400
_ARCHIVIO: ContextVar[tuple["Documento", ...]] = ContextVar("ingresso_originale", default=())
_TURNO: ContextVar[object | None] = ContextVar("ingresso_turno", default=None)
_LIMITI: ContextVar[dict[str, Any]] = ContextVar("ingresso_limiti", default={})
_GESTITA: ContextVar[object | None] = ContextVar("ingresso_lettura_gestita", default=None)
_CAPIENZA: ContextVar[Callable[[], int] | None] = ContextVar("ingresso_capienza", default=None)


def _spazio(argomenti: dict[str, Any], uscita: int | None = None) -> int | None:
    """Byte disponibili con il conto prudente del trasporto, senza soglia minima."""
    from kairos import config

    contesto = argomenti.get("input_context_tokens")
    if not contesto:
        return None
    riserva = argomenti.get("riserva_token")
    if riserva is None:
        riserva = config.ROUTER_RISERVA_TOKEN
    if uscita is None:
        uscita = max(8_000, config.MAX_TOKENS_DEDALO)
    if config.PROFILO == "locale":
        contesto = min(contesto, config.CONTESTO_TOKEN)
        return max(0, int((contesto - config.MARGINE_CONTESTO_TOKEN - uscita - riserva)
                          * config.CARATTERI_PER_TOKEN))
    return max(0, contesto - 2048 - uscita - riserva)


def _scope(ctx: Any = None) -> tuple[str, str] | None:
    ctx = ctx if ctx is not None else gusci.CTX_TURNO.get()
    return (ctx.memory_scope, str(ctx.extra.get("session_key") or "")) if ctx else None


@dataclass(frozen=True)
class Documento:
    """Testo immutabile e coordinate in caratteri Python, comprese CR e LF."""

    nome: str
    testo: str
    scope: tuple[str, str] | None

    def riferimento(self) -> str:
        return (
            f"[Original request: {self.nome}; {len(self.testo)} characters. "
            f"Read exact ranges with read_request(document='{self.nome}', "
            "start=0, characters=4000); search selects a literal match at or after start.]"
        )

    def vista(self) -> str:
        meta = PAGINA_CARATTERI // 2
        # Le porzioni sono dati JSON: un fence aperto nella prima non può
        # inglobare il riferimento o diventare il fence della seconda.
        return json.dumps({
            "originale": self.riferimento(),
            "porzioni": [
                {"inizio": 0, "fine": meta, "testo": self.testo[:meta]},
                {"inizio": len(self.testo) - meta, "fine": len(self.testo), "testo": self.testo[-meta:]},
            ],
        }, ensure_ascii=False)


def voluminoso(testo: str | None) -> bool:
    """Il limite in byte copre anche testo senza spazi e alfabeti multibyte."""
    return len((testo or "").encode("utf-8")) > SOGLIA_BYTE


def testo_per_intercettazione(testo: str | None) -> str:
    """Porzione su cui scattano regex di comando e match_patterns dei daimon.

    Messaggio corto: intero. Messaggio lungo: solo i primi
    ``TESTA_COMANDO_CARATTERI`` — le parole-chiave nel corpo (sorgente
    incollato, JSON) non attivano promemoria/memoria/Agorà.
    """
    return (testo or "")[:TESTA_COMANDO_CARATTERI]


def turn_threshold(argomenti: dict[str, Any]) -> int:
    """Stable UTF-8 budget: same ratio and margin as the HTTP guard.

    After material, tool schemas, output and work reserve, the verbatim copy in
    the autonomous task is counted too. The floor stays at 24 KB.
    JSON bytes include escapes (CR/LF, quotes, backslashes).
    """
    contesto = argomenti.get("input_context_tokens")
    if not contesto:
        return SOGLIA_BYTE
    richieste = {"richiesta", "richiesta_precedente"}
    documenti = [argomenti.get(k) or "" for k in richieste]
    lunghi = [s for s in documenti if voluminoso(s)]
    if not lunghi:
        return SOGLIA_BYTE

    def byte_json(testo: str) -> int:
        return len(json.dumps(testo, ensure_ascii=False).encode("utf-8"))

    fisso = sum(byte_json(v) for k, v in argomenti.items()
                if isinstance(v, str) and k not in richieste)
    fisso += sum(byte_json(s) * 2 for s in documenti if not voluminoso(s))
    fisso += max((byte_json(s) for s in
                  (argomenti.get("daimon_disponibili") or {}).values()), default=0)
    ctx = gusci.CTX_TURNO.get()
    if ctx is not None:
        from kairos.core import context, llm

        fisso += len(json.dumps(
            llm._tools_openai(context.strumenti_di_testa(ctx)), ensure_ascii=False,
        ).encode("utf-8"))
    spazio = _spazio(argomenti)
    return max(SOGLIA_BYTE, (spazio - fisso) // (2 * len(lunghi)))


def del_turno(funzione: Callable[..., str]) -> Callable[..., str]:
    """Isola e rilascia gli originali anche su errore, pausa e turni annidati."""
    @wraps(funzione)
    def esegui(**kwargs: Any) -> str:
        soglia = turn_threshold(kwargs)
        documenti = tuple(
            Documento(nome, testo, _scope())
            for nome, testo in (
                ("corrente", kwargs.get("richiesta") or ""),
                ("precedente", kwargs.get("richiesta_precedente") or ""),
            ) if voluminoso(testo) and len(json.dumps(testo, ensure_ascii=False).encode("utf-8")) > soglia
        )
        segno = _ARCHIVIO.set(documenti)
        segno_turno = _TURNO.set(object())
        segno_limiti = _LIMITI.set(kwargs)
        try:
            return funzione(**kwargs)
        finally:
            _LIMITI.reset(segno_limiti)
            _TURNO.reset(segno_turno)
            _ARCHIVIO.reset(segno)
    return esegui


def attivo(ctx: Any = None) -> bool:
    """Indica se la fase può leggere originali appartenenti al suo turno."""
    return any(d.scope == _scope(ctx) == _scope() for d in _ARCHIVIO.get())


def riduci(testo: str, *, riferimenti: bool = False) -> str:
    """Sostituisce solo copie esatte degli originali, senza interpretarne il contenuto."""
    for doc in sorted(_ARCHIVIO.get(), key=lambda d: len(d.testo), reverse=True):
        if doc.scope != _scope():
            continue
        sostituto = doc.riferimento() if riferimenti else doc.vista()
        testo = testo.replace(doc.testo, sostituto)
        pulito = doc.testo.strip()
        if pulito != doc.testo and voluminoso(pulito):
            testo = testo.replace(pulito, sostituto)
    return testo


@model_tool('read_request', 'Read a literal portion of the current request. Zero-based offsets; search matches literal text.', {'documento': 'document', 'inizio': 'start', 'caratteri': 'characters', 'cerca': 'search'})
def leggi_richiesta(
    documento: str = "corrente", inizio: int = 0,
    caratteri: int = PAGINA_CARATTERI, cerca: str = "",
) -> str:
    """Legge una porzione letterale della richiesta del turno. Offset da zero; cerca trova testo letterale."""
    doc = next((d for d in _ARCHIVIO.get() if d.nome == documento and d.scope == _scope()), None)
    if doc is None:
        return json.dumps({"error": "Request not available in this turn"})
    if inizio < 0 or caratteri < 1 or inizio > len(doc.testo):
        return json.dumps({"error": "Invalid range"})
    if cerca:
        posizione = doc.testo.find(cerca, inizio)
        if posizione < 0:
            return json.dumps({"trovato": False, "totale": len(doc.testo)})
        inizio = posizione
    fine = min(len(doc.testo), inizio + min(caratteri, PAGINA_CARATTERI))
    return json.dumps({
        "documento": documento, "inizio": inizio, "fine": fine, "totale": len(doc.testo),
        "testo": doc.testo[inizio:fine],
    }, ensure_ascii=False)


def lettore(ctx: Any) -> Callable[..., str]:
    """Lettore del turno; misura la pagina, mai la somma delle letture passate."""
    turno = _TURNO.get()
    spazio = _spazio(_LIMITI.get())
    if spazio is None:
        quota = None
    else:
        # Prima della run conosciamo materiale e viste. Durante la run il
        # gestore misura invece i messaggi veri, inclusi schemi e lavoro.
        fisso = sum(len(json.dumps(riduci(v), ensure_ascii=False).encode("utf-8"))
                    for v in _LIMITI.get().values() if isinstance(v, str))
        quota = max(0, spazio - fisso)

    @wraps(leggi_richiesta)
    def leggi(*args: Any, **kwargs: Any) -> str:
        if turno is None or turno is not _TURNO.get() or not attivo(ctx):
            return json.dumps({"error": "Request not available in this turn"})
        risultato = leggi_richiesta(*args, **kwargs)
        capienza = _CAPIENZA.get() if _GESTITA.get() is turno else None
        if capienza is not None:
            dati = json.loads(risultato)
            if dati.get("testo"):
                # Il risultato diventa una stringa JSON nel corpo HTTP: si
                # contano anche il secondo escape e gli altri tool del batch.
                massimo = capienza()
                if massimo < 0:  # Il batch viene consegnato a passaggi completi.
                    return risultato
                testo = dati["testo"]
                basso, alto = 1, len(testo)
                while basso < alto:
                    meta = (basso + alto + 1) // 2
                    dati.update(testo=testo[:meta], fine=dati["inizio"] + meta)
                    costo = len(json.dumps(json.dumps(dati, ensure_ascii=False), ensure_ascii=False).encode("utf-8"))
                    if costo <= massimo:
                        basso = meta
                    else:
                        alto = meta - 1
                dati.update(testo=testo[:basso], fine=dati["inizio"] + basso)
                risultato = json.dumps(dati, ensure_ascii=False)
        costo = len(risultato.encode("utf-8"))
        # Fuori da una run non conosciamo la cronologia mantenuta dal caller:
        # pagine gia' restituite non sono prova di una finestra piena.
        if quota is not None and costo > quota and _GESTITA.get() is not turno:
            from agno.exceptions import StopAgentRun

            raise StopAgentRun("Request reading window full: this portion does not fit beside the turn material.")
        return risultato

    return leggi


@contextmanager
def gestisci_letture(agent: Any, fase: str = "") -> Iterator[None]:
    """Fa scorrere il solo lavoro prima dell'inferenza, mai verso D per quota.

    I batch paralleli mantengono le pagine intere; la pagina singola si adatta.
    Prima della generazione
    successiva il motore archivia passaggi completi che non entrano, come
    per le prosecuzioni di Dedalo. Gli offset restano quelli del tool-loop;
    nessuno strumento viene rieseguito per far scorrere la finestra.
    """
    if not attivo():
        yield
        return
    from kairos import config
    from kairos.core.lavoro_precedente import LavoroPrecedente

    originale = agent.model
    invoca = getattr(originale, "invoke", None)
    if not callable(invoca):
        yield
        return
    if getattr(agent, "tool_choice", None) == "none":
        def solo_testo(*args: Any, **kwargs: Any) -> Any:
            risposta = invoca(*args, **kwargs)
            if getattr(risposta, "tool_calls", None):
                raise RuntimeError("Request reading tools forbidden in this phase; task incomplete.")
            return risposta

        agent.model = copy.copy(originale)
        agent.model.invoke = solo_testo
        try:
            yield
        finally:
            agent.model = originale
        return
    prosecuzioni = gusci.PROSECUZIONI.get()
    archivio = (prosecuzioni.setdefault(f"lettura_precedente:{fase}", LavoroPrecedente())
                if prosecuzioni is not None else LavoroPrecedente())
    limiti = dict(_LIMITI.get())
    # Stesso ripiego della guardia HTTP quando mancano metadati locali.
    if not limiti.get("input_context_tokens") and config.PROFILO == "locale":
        limiti["input_context_tokens"] = config.CONTESTO_TOKEN
    uscita = gusci.MAX_TOKENS_FASE.get() or getattr(originale, "max_tokens", None) or 8000
    spazio = _spazio(limiti, uscita)

    inferenze = 0
    risultati_visti: set[str] = set()
    senza_progresso = 0

    def invoke(*args: Any, **kwargs: Any) -> Any:
        messages = args[0] if args else kwargs["messages"]
        in_recupero = False

        def chiama() -> Any:
            nonlocal inferenze, senza_progresso
            risultati = {str(m.content) for m in messages if m.role == "tool"}
            nuovi = risultati - risultati_visti
            risultati_visti.update(risultati)
            senza_progresso = 0 if nuovi or in_recupero else senza_progresso + 1
            if inferenze >= 256 or senza_progresso > 3:
                raise RuntimeError("Request reading inference limit reached (256 total or 3 without new results); task incomplete.")
            corpo = {"model": getattr(originale, "id", ""), "max_tokens": uscita,
                     "messages": [m.to_dict() for m in messages], "tools": kwargs.get("tools")}
            peso = len(json.dumps(corpo, ensure_ascii=False, default=str).encode("utf-8"))
            # Sul cloud senza metadati resta una finestra di lavoro prudente,
            # oltre al materiale fisso; non un limite all'intera lettura.
            budget = spazio if spazio is not None else (
                archivio.peso([m for m in messages if m.role not in ("assistant", "tool")]) + SOGLIA_BYTE
            )
            extra = peso - archivio.peso(messages)

            def capienza() -> int:
                protetti = [m for m in messages if m.role not in ("assistant", "tool")]
                indice = next((i for i in range(len(messages) - 1, -1, -1)
                               if messages[i].role == "assistant"), len(messages))
                gruppo = messages[indice:]
                chiamate = len(gruppo[0].tool_calls or []) if gruppo else 1
                if chiamate > 1:
                    return -1
                mancanti = max(1, chiamate - sum(m.role == "tool" for m in gruppo))
                return max(0, (budget - extra - archivio.peso(protetti)
                               - archivio.peso(gruppo) - 1024) // mancanti)

            _CAPIENZA.set(capienza)
            if peso > budget:
                causa = RuntimeError("context_overflow: request reading window full")
                prima = len(archivio.omessi)
                if not archivio.taglia(messages, causa, budget_byte=max(0, budget - extra)):
                    raise causa
                if in_recupero:
                    # Recupera dal piu' recente al piu' vecchio: i passi appena
                    # esclusi non devono rimettersi davanti alla pagina richiesta.
                    archivio.omessi = archivio.omessi[prima:] + archivio.omessi[:prima]
            inferenze += 1
            return invoca(*args, **kwargs)

        # Un batch parallelo eccedente viene consegnato in coppie complete.
        # Ogni risultato arriva a un'inferenza prima di poter essere archiviato.
        # Le richieste intermedie non tornano ad Agno: prima si consegna tutto
        # il batch gia' eseguito, poi Agno gestisce l'ultima risposta.
        indice = next((i for i in range(len(messages) - 1, -1, -1)
                       if messages[i].role == "assistant"), len(messages))
        gruppo = messages[indice:]
        chiamate = gruppo[0].tool_calls if gruppo else None
        risultati = {m.tool_call_id: m for m in gruppo[1:] if m.role == "tool"}
        if (chiamate and len(chiamate) > 1
                and all(c.get("id") in risultati for c in chiamate)):
            # Lascia interi i batch che entrano: stesso prefisso e una sola inferenza.
            corpo = {"model": getattr(originale, "id", ""), "max_tokens": uscita,
                     "messages": [m.to_dict() for m in messages], "tools": kwargs.get("tools")}
            budget = spazio if spazio is not None else (
                archivio.peso([m for m in messages if m.role not in ("assistant", "tool")]) + SOGLIA_BYTE
            )
            if len(json.dumps(corpo, ensure_ascii=False, default=str).encode("utf-8")) > budget:
                del messages[indice:]
                for chiamata in chiamate:
                    assistant = gruppo[0].model_copy(deep=True)
                    assistant.tool_calls = [chiamata]
                    messages.extend([assistant, risultati[chiamata["id"]]])
                    risposta = chiama()
                    if chiamata is not chiamate[-1] and risposta.content:
                        from agno.models.message import Message

                        messages.append(Message(role="assistant", content=risposta.content,
                                                reasoning_content=risposta.reasoning_content))
            else:
                risposta = chiama()
        else:
            risposta = chiama()
        pagine = len(archivio.omessi)
        while (pagine and not getattr(risposta, "tool_calls", None)
               and archivio.recupera(messages, str(risposta.content or ""))):
            pagine -= 1
            in_recupero = True
            risposta = chiama()
        return risposta

    agent.model = copy.copy(originale)
    agent.model.invoke = invoke
    segno = _GESTITA.set(_TURNO.get())
    segno_capienza = _CAPIENZA.set(None)
    try:
        yield
    finally:
        _CAPIENZA.reset(segno_capienza)
        _GESTITA.reset(segno)
        agent.model = originale
