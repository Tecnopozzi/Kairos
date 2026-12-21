"""Confine di esecuzione del turno: intersezione, rifiuto e consenso umano."""
from __future__ import annotations

import json
import logging
import re
import secrets
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from functools import wraps
from typing import TYPE_CHECKING, Any, Iterator

from kairos import config
from kairos.core import db

if TYPE_CHECKING:
    from kairos.core.schemas import DaimonSpec, InboundMessage, Task, UserContext

logger = logging.getLogger("kairos.perimetro")
TIPO = "sicurezza.fuori_perimetro"


@dataclass(frozen=True)
class Perimetro:
    """None ammette tutto; insieme vuoto ammette solo facoltà senza etichette."""

    domini: frozenset[str] | None = None
    modo: str = "blocca"
    canale: str = ""
    turno: str = ""
    automatico: bool = False


_CORRENTE: ContextVar[Perimetro | None] = ContextVar("perimetro", default=None)


def corrente() -> Perimetro:
    """I contesti costruiti dentro un lavoro ereditano il suo tetto."""
    return _CORRENTE.get() or Perimetro()


def interseca(a: Perimetro, b: Perimetro) -> Perimetro:
    """Un figlio non può allargare domini o rendere confermabile un blocco."""
    domini = b.domini if a.domini is None else a.domini if b.domini is None else a.domini & b.domini
    return replace(b, domini=domini, modo="blocca" if "blocca" in (a.modo, b.modo) else "conferma",
                   canale=a.canale or b.canale, turno=a.turno or b.turno, automatico=a.automatico or b.automatico)


@contextmanager
def ambito(p: Perimetro) -> Iterator[Perimetro]:
    """Lega il tetto anche alle chiamate interne e lo ripristina sempre."""
    padre = _CORRENTE.get()
    p = interseca(padre, p) if padre is not None else p
    segno = _CORRENTE.set(p)
    try:
        yield p
    finally:
        _CORRENTE.reset(segno)


def da_ingresso(inbound: InboundMessage) -> Perimetro:
    """La route è metadato del server, mai testo o JSON scelto dal modello."""
    canale = inbound.channel
    if inbound.meta.get("route"):
        canale += ":" + str(inbound.meta["route"])
    dichiarati = config.perimetri_canali()
    voce = dichiarati.get(canale, dichiarati.get(inbound.channel))
    p = Perimetro(
        domini=frozenset(voce["domini"]) if voce is not None else None,
        modo=voce.get("modo", "blocca") if voce is not None else "blocca",
        canale=canale, turno=secrets.token_hex(16), automatico=inbound.source != "user",
    )
    if p.automatico:
        p = replace(p, modo="blocca")
    padre = _CORRENTE.get()
    if padre is not None:
        p = replace(p, modo="blocca", automatico=True)
    return interseca(padre, p) if padre is not None else p


def per_contesto(inbound: InboundMessage) -> Perimetro:
    """Il contesto della pipeline usa il confine già validato all'ingresso."""
    return _CORRENTE.get() or da_ingresso(inbound)


def serializza(p: Perimetro) -> dict[str, Any]:
    """Fotografia JSON per il lavoro differito, senza dipendere dal thread."""
    return {**asdict(p), "domini": sorted(p.domini) if p.domini is not None else None}


def da_dati(dati: dict[str, Any]) -> Perimetro:
    """Un lavoro differito non può chiedere conferme o allargare il tetto."""
    return Perimetro(**{**dati, "domini": frozenset(dati["domini"]) if dati["domini"] is not None else None,
                        "modo": "blocca", "automatico": True})


db.register_ddl("""
CREATE TABLE IF NOT EXISTS sicurezza_perimetro (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo TEXT NOT NULL, turno TEXT NOT NULL, canale TEXT NOT NULL,
    scope TEXT NOT NULL, bersaglio TEXT NOT NULL, dati TEXT NOT NULL,
    creato REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS perimetro_conferme (
    codice TEXT PRIMARY KEY, utente TEXT NOT NULL, sessione TEXT NOT NULL,
    canale TEXT NOT NULL, dati TEXT NOT NULL, scade REAL NOT NULL,
    consumata INTEGER NOT NULL DEFAULT 0
);
""")


def proteggi_daimon(spec: DaimonSpec) -> DaimonSpec:
    """Il manifest espone gestori protetti anche fuori dal resolver del turno."""
    @wraps(spec.handle)
    def handle(task: Task, ctx: UserContext) -> Any:
        with ambito(ctx.perimetro):
            rifiuto = controlla(ctx, spec.domini, f"daimon:{spec.name}")
            if rifiuto is not None:
                raise PermissionError(rifiuto["error"])
            return spec.handle(task, ctx)

    def proteggi_tool(tool: Any, ctx: UserContext, confine: Perimetro) -> Any:
        @wraps(tool)
        def chiamata(*args: Any, **kwargs: Any) -> Any:
            with ambito(confine):
                rifiuto = controlla(ctx, spec.domini, f"tool:{tool.__name__}")
                if rifiuto is not None:
                    return str(rifiuto)
                return tool(*args, **kwargs)
        return chiamata

    def build_tools(task: Task, ctx: UserContext) -> list[Any]:
        with ambito(ctx.perimetro) as confine:
            return [proteggi_tool(tool, ctx, confine) for tool in spec.build_tools(task, ctx)]

    return replace(spec, handle=handle, build_tools=build_tools if spec.build_tools else None)


def controlla(ctx: UserContext, domini: tuple[str, ...], bersaglio: str) -> dict[str, Any] | None:
    """Restituisce il FATTO del rifiuto, prima di qualunque effetto del gestore."""
    padre = _CORRENTE.get()
    p = interseca(padre, ctx.perimetro) if padre is not None else ctx.perimetro
    if not domini or p.domini is None or set(domini) <= p.domini:
        return None
    dati = {"turno": p.turno or ctx.extra.setdefault("perimetro_turno", secrets.token_hex(16)),
            "canale": p.canale or ctx.channel, "bersaglio": bersaglio,
            "domini_ammessi": sorted(p.domini), "domini_tentati": sorted(domini), "modo": p.modo}
    evento = {"kind": TIPO, "actor": bersaglio, "summary": "Esecuzione fuori perimetro impedita", "payload": dati}
    ctx.extra.setdefault("trace_events", []).append(evento)
    from kairos.extensions.observability import registro

    registro.registra({"tipo": TIPO, **dati})
    try:
        with db.connect() as conn:
            conn.execute("INSERT INTO sicurezza_perimetro(tipo,turno,canale,scope,bersaglio,dati,creato) VALUES (?,?,?,?,?,?,?)",
                         (TIPO, dati["turno"], dati["canale"], ctx.memory_scope, bersaglio, json.dumps(dati), time.time()))
    except Exception:
        # L'assenza del registro non concede mai l'esecuzione.
        logger.exception("Allarme perimetro non persistito: %s", dati)
    r = {"error": f"FACT: {TIPO}: {bersaglio} not executed", "code": TIPO, **dati}
    if p.modo == "conferma" and not p.automatico and ctx.access == "admin":
        codice = secrets.token_hex(16)
        richiesta = ctx.extra.get("perimetro_ingresso")
        if richiesta is None:
            richiesta = {"user_id": ctx.raw_channel_id or ctx.user_id, "text": ctx.extra.get("request_text", ""),
                         "channel": ctx.channel, "meta": {"route": p.canale.partition(":")[2]}}
        with db.connect() as conn:
            conn.execute("INSERT INTO perimetro_conferme(codice,utente,sessione,canale,dati,scade) VALUES (?,?,?,?,?,?)",
                         (codice, ctx.user_id, ctx.extra.get("session_key") or ctx.memory_scope, p.canale,
                          json.dumps({"perimetro": serializza(p), "domini": sorted(domini), "inbound": richiesta}),
                          time.time() + config.PERIMETRO_CONFERMA_TTL))
        r["conferma"] = "perimetro conferma " + codice
        ctx.extra["perimetro_domanda"] = (
            f"L'azione {bersaglio} richiede i domini {', '.join(domini)}. Non è stata eseguita. "
            f"Per autorizzare questa richiesta scrivi: {r['conferma']}"
        )
    return r


def conferma(ctx: UserContext, inbound: InboundMessage) -> InboundMessage | None:
    """Consuma codice o risposta esplicita al turno seguente, nello stesso contesto umano."""
    from kairos.core.schemas import InboundMessage

    if (inbound.source != "user" or ctx.access != "admin" or ctx.perimetro.modo != "conferma"
            or ctx.perimetro.automatico):
        return None
    comando = inbound.text.startswith("perimetro conferma ")
    codice = inbound.text.removeprefix("perimetro conferma ").strip() if comando else None
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        vincolo = ("codice=? AND " if comando else "")
        parametri = ((codice,) if comando else ()) + (
            ctx.user_id, ctx.extra.get("session_key") or ctx.memory_scope, ctx.perimetro.canale)
        riga = conn.execute(
            "SELECT * FROM perimetro_conferme WHERE " + vincolo +
            "utente=? AND sessione=? AND canale=? ORDER BY rowid DESC LIMIT 1", parametri).fetchone()
        if riga is None or riga["consumata"] or riga["scade"] <= time.time():
            return None
        dati = json.loads(riga["dati"])
        if dati["perimetro"]["domini"] != serializza(ctx.perimetro)["domini"]:
            return None
        if not comando:
            if (dati.get("risposta_letta") or dati["perimetro"]["turno"] == ctx.perimetro.turno):
                return None
            # Anche una risposta estranea chiude la finestra naturale; il codice resta valido.
            dati["risposta_letta"] = True
            conn.execute("UPDATE perimetro_conferme SET dati=? WHERE codice=?",
                         (json.dumps(dati), riga["codice"]))
            testo = inbound.text.strip().lower().rstrip(".! ")
            if re.match(r"^(?:no\b|annulla\b|non confermo\b)", testo):
                conn.execute("UPDATE perimetro_conferme SET consumata=1 WHERE codice=?", (riga["codice"],))
                ctx.extra["perimetro_annullata"] = True
                ctx.extra["perimetro_domanda"] = "Richiesta annullata."
                return None
            if re.search(r"\b(?:non|no|ma|però|forse|solo|se|purché)\b", testo):
                return None
            if not re.fullmatch(
                r"(?:s[iì](?:[,!\s]+(?:confermo|autorizzo))?|confermo|autorizzo)"
                r"(?: (?:la richiesta|l'azione)(?: di [\wàèéìòù ]+)?)?", testo):
                return None
        conn.execute("UPDATE perimetro_conferme SET consumata=1 WHERE codice=?", (riga["codice"],))
    p = replace(ctx.perimetro, domini=ctx.perimetro.domini | frozenset(dati["domini"]))
    # Unico ampliamento: consenso umano consumato, sul contesto nuovo prima dei ganci.
    object.__setattr__(ctx, "perimetro", p)
    if _CORRENTE.get() is not None:
        _CORRENTE.set(p)
    return InboundMessage(**dati["inbound"])
