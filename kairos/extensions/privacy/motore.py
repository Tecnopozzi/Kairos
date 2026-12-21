"""Copia di trasporto Outis per le inferenze sync del motore Agno."""
from __future__ import annotations

from kairos.core import registries as _components
from kairos.core import placeholders as _placeholders

import copy
from contextvars import ContextVar
import inspect
import json
import re
from typing import Any, Callable

from pydantic import BaseModel

from kairos.core import db

_DDL = """
CREATE TABLE IF NOT EXISTS outis_mappa_scope (
    scope TEXT NOT NULL,
    segnaposto TEXT NOT NULL,
    valore TEXT NOT NULL,
    PRIMARY KEY(scope, segnaposto),
    UNIQUE(scope, valore)
);
"""
db.register_ddl(_DDL)
_TOKEN = re.compile(r"\[[A-Z_]+_\d+\]")


_MAPPA_SENZA_SCOPE: dict[str, str] = {}
# Il blocco effettivo resta visibile anche senza un contesto del motore.
BLOCCO_CLOUD: ContextVar[bool] = ContextVar('outis_blocco_chiamata', default=False)


class Trasporto:
    """Mappa locale al confine; con scope si conserva in SQLite fra turni/processi."""

    def __init__(self) -> None:
        from kairos.core import gusci, llm
        pii_locale = _components.component('pii_locale', _placeholders)

        if not pii_locale.disponibile():
            segno_blocco = BLOCCO_CLOUD.set(True)
            ctx = gusci.CTX_TURNO.get()
            if ctx is not None:
                ctx.extra['outis_cloud_bloccato'] = True
            # Anche messaggi senza testo devono fallire prima del provider;
            # il confine comune conserva l'avviso unico gia' esistente.
            try:
                llm.proteggi_testi_cloud('', '')
            except RuntimeError as exc:
                exc._kairos_blocco_cloud = True
                raise
            finally:
                BLOCCO_CLOUD.reset(segno_blocco)

        ctx = gusci.CTX_TURNO.get()
        self.scope = ctx.memory_scope if ctx is not None else ''
        # Senza scope la mappa vive nel processo, non nella chiamata: lo stesso segnaposto resta lo stesso
        # valore da un'inferenza all'altra (E5 17/11: il modello riscrive «[URL_4]» visto in una chiamata
        # precedente, la mappa della chiamata nuova non lo conosce e il segnaposto finisce nel codice).
        self.mappa: dict[str, str] = {} if self.scope else _MAPPA_SENZA_SCOPE

    def proteggi(self, testo: str) -> str:
        """Rizzo vede paragrafi, evitando che A nasconda i nomi nella memoria B.

        I separatori restano byte per byte identici: nessun riordino dei gusci.
        """
        return ''.join(
            pezzo if pezzo.isspace() else self._proteggi_pezzo(pezzo)
            for pezzo in re.split(r'(\n[ \t]*\n)', testo)
        )

    def _proteggi_pezzo(self, testo: str) -> str:
        """Rileva con lo scudo comune e stabilizza senza sostituzioni a cascata."""
        from kairos.core import llm

        protetto, _, trovati = llm.proteggi_testi_cloud(testo, '')
        if not self.scope:
            return self._stabilizza(testo, protetto, trovati)
        with db.connect() as conn:
            conn.execute(_DDL)
            conn.execute('BEGIN IMMEDIATE')
            self.mappa = dict(conn.execute(
                'SELECT segnaposto, valore FROM outis_mappa_scope WHERE scope = ?',
                (self.scope,),
            ).fetchall())
            risultato = self._stabilizza(testo, protetto, trovati)
            conn.executemany(
                'INSERT OR IGNORE INTO outis_mappa_scope(scope, segnaposto, valore) VALUES (?, ?, ?)',
                [(self.scope, k, v) for k, v in self.mappa.items()],
            )
        return risultato

    def _stabilizza(self, originale: str, protetto: str, trovati: dict[str, str]) -> str:
        per_valore = {v: k for k, v in self.mappa.items()}
        sostituzioni = {}
        riservati = set(_TOKEN.findall(originale)) | self.mappa.keys()
        for token, valore in trovati.items():
            stabile = per_valore.get(valore)
            if stabile is None:
                tag = token.rsplit('_', 1)[0]
                indice = 1
                while f'{tag}_{indice}]' in riservati:
                    indice += 1
                stabile = f'{tag}_{indice}]'
                self.mappa[stabile] = valore
                per_valore[valore] = stabile
                riservati.add(stabile)
            sostituzioni[token] = stabile
        return _TOKEN.sub(lambda m: sostituzioni.get(m[0], m[0]), protetto)

    def ripristina(self, testo: str) -> str:
        pii_locale = _components.component('pii_locale', _placeholders)

        return pii_locale.ripristina(testo, self.mappa)


def _contenuto(valore: Any, trasforma: Callable[[str], str]) -> Any:
    """Trasforma valori testuali senza cambiare chiavi o identificativi del protocollo."""
    if isinstance(valore, str):
        return trasforma(valore)
    if isinstance(valore, list):
        return [_contenuto(v, trasforma) for v in valore]
    if isinstance(valore, dict):
        return {k: _contenuto(v, trasforma) for k, v in valore.items()}
    if isinstance(valore, BaseModel):
        return valore.model_copy(update={
            k: _contenuto(getattr(valore, k), trasforma) for k in type(valore).model_fields
        })
    return valore


def _chiamate(chiamate: Any, trasforma: Callable[[str], str]) -> Any:
    """Gli argomenti restano JSON valido anche con virgolette nei dati originali."""
    risultato = copy.deepcopy(chiamate)
    for chiamata in risultato or []:
        funzione = chiamata.get('function', {})
        argomenti = funzione.get('arguments')
        if isinstance(argomenti, str):
            dati = json.loads(argomenti)
            nuovi = _contenuto(dati, trasforma)
            if nuovi != dati:
                funzione['arguments'] = json.dumps(nuovi, ensure_ascii=False)
        elif isinstance(argomenti, dict):
            funzione['arguments'] = _contenuto(argomenti, trasforma)
    return risultato


def invoca(originale: Callable, *args: Any, **kwargs: Any) -> Any:
    """Confine Outis: anonimizza in uscita, ripristina in entrata.

    Le chiavi le toglie Cliduco sul body HTTP (stesso trasporto, dopo questo
    passo). Qui solo PII.
    """
    trasporto = Trasporto()
    legati = inspect.signature(originale).bind(*args, **kwargs)
    messaggi = []
    for messaggio in legati.arguments['messages']:
        nuovo = messaggio.model_copy(deep=True)
        nuovo.content = _contenuto(nuovo.content, trasporto.proteggi)
        nuovo.tool_calls = _chiamate(nuovo.tool_calls, trasporto.proteggi)
        messaggi.append(nuovo)
    legati.arguments['messages'] = messaggi
    # Descrizioni, enum e default possono contenere dati; i nomi di funzione,
    # parametri, tipi e ID restano quelli necessari al dispatcher locale.
    if legati.arguments.get('tools'):
        def schema(voce: Any) -> Any:
            if isinstance(voce, list):
                return [schema(v) for v in voce]
            if isinstance(voce, dict):
                return {k: _contenuto(v, trasporto.proteggi)
                        if k in {'description', 'default', 'enum'} else schema(v)
                        for k, v in voce.items()}
            return voce
        legati.arguments['tools'] = schema(legati.arguments['tools'])
    risultato = originale(*legati.args, **legati.kwargs)
    # Agno riceve subito valori veri: esegue i tool in casa e conserva gli
    # originali nella storia. Alla prossima inferenza si protegge una nuova copia.
    risultato.content = _contenuto(risultato.content, trasporto.ripristina)
    risultato.parsed = _contenuto(risultato.parsed, trasporto.ripristina)
    risultato.tool_calls = _chiamate(risultato.tool_calls, trasporto.ripristina)
    if getattr(risultato, 'reasoning_content', None):
        risultato.reasoning_content = trasporto.ripristina(risultato.reasoning_content)
    return risultato


def installa_trasporto() -> None:
    """Un solo install del trasporto modelli: Outis (PII in ``invoca``) + Cliduco (chiavi sul filo).

    Ordine in uscita: Outis anonimizza i messaggi, poi Cliduco toglie le chiavi
    note dal body HTTP. In entrata: solo ripristino Outis. Idempotente.
    """
    from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco

    _cliduco.installa_filtro_log()
    _cliduco.installa_guardia_http()
