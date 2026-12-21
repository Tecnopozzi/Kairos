"""
Le briciole — il giudizio a caldo che da solo non dice nulla e sommato sì
=================================================================
Idea dell'admin (07/08): D non consuma solo il sovracontesto, lo **alimenta**. Ogni
turno lascia un giudizio minuscolo; sommati fanno il quadro che serve *prima* di
esprimersi.

**Perché a caldo e non la notte** (deciso l'08/08): *«la cosa che potevo dirti a
caldo te la dico un giorno dopo, non ha senso: o funziona col modello a caldo o
nulla. Magari all'inizio creiamo un po' di errori, ma fra non sapere dove andare
e sapere che di là è sbagliato, è già qualcosa»*. Un segnale rumoroso è
informazione; il vuoto no. Il notturno non correggerà le briciole passate —
correggerà **le istruzioni** con cui si producono.

**Perché una briciola sola non decide niente**: un messaggio brusco non
significa nulla, magari era in ascensore. Cinque bruschi in tre giorni, dopo
mesi che non capitava, significano qualcosa.

## Come non degrada la risposta

Due accorgimenti, decisi prima di scrivere:

- **si chiede DOPO**, in coda: se il modello dovesse giudicare *prima* di
  rispondere ci penserebbe, e la risposta ne risentirebbe. Giudicando dopo aver
  già scritto, la risposta è al sicuro perché è già lì;
- **elenco chiuso, due campi**: una briciola che diventa un'analisi è ciò che
  degraderebbe davvero. Trenta token, non trecento.

⚠️ **Etichette operative, non diagnosi.** Un assistente domestico che applica
categorie cliniche al padrone di casa fa una cosa che non deve fare. Qui si
descrive come è andato lo scambio, non come sta la persona.

⚠️ **Mai mostrate all'utente**: il marcatore si toglie sempre, anche se scritto
male, anche se il modello lo sbaglia. Il test lo verifica su forme storpiate.
"""

from __future__ import annotations

from kairos.core import registries as _components

import logging
import re
from datetime import datetime, timezone

from kairos.core import db
from kairos.core.registries import register_hook
from kairos.core.schemas import OutboundMessage, UserContext

logger = logging.getLogger("kairos.briciole")

_ENGLISH_TONES = {"neutral": "neutro", "brisk": "sbrigativo",
                  "relaxed": "disteso", "dissatisfied": "insoddisfatto"}

TONI = ("neutro", "sbrigativo", "disteso", "insoddisfatto")

_DDL = """
CREATE TABLE IF NOT EXISTS briciole (
    scope     TEXT NOT NULL,
    quando    TEXT NOT NULL,
    tono      TEXT NOT NULL,
    aggiunta  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_briciole_scope ON briciole(scope, quando);
"""
db.register_ddl(_DDL)

# Il marcatore che il modello scrive in fondo. Tollerante di proposito: se lo
# storpia va tolto lo stesso, o l'utente si vede la roba interna.
_MARCATORE = re.compile(
    r"\n*\s*[\[(<]{0,2}\s*(?:briciola|breadcrumb)\s*[:=]?\s*"
    r"(?P<tono>[a-zàèéìòù]+)\s*[,;|]?\s*"
    r"(?:(?:aggiunta|addition)\s*[:=]?\s*(?P<aggiunta>si|sì|yes|no|true|false|1|0))?"
    r"\s*[\])>]{0,2}\s*",
    re.IGNORECASE,
)


def stacca(testo: str) -> tuple[str, dict[str, object] | None]:
    """Separa la risposta dalla briciola. La risposta esce SEMPRE pulita."""
    for m in _MARCATORE.finditer(testo or ""):
        tono = m.group("tono").lower()
        tono = _ENGLISH_TONES.get(tono, tono)
        if tono in TONI:
            break
        # Finché il marcatore era ancorato in fondo, qualunque etichetta
        # storpiata si poteva raddrizzare a "neutro". Ora che si cerca ovunque
        # nel testo quella tolleranza mangia l'italiano: «aggiungi una briciola
        # di pane» diventava «aggiungi una / pane», con una briciola finta
        # registrata. Senza parentesi e con un tono fuori dall'elenco chiuso è
        # una parola come un'altra, non protocollo: si cerca il marcatore dopo.
        if m.group(0).strip().startswith(("[", "(", "<")):
            tono = "neutro"                 # marcatore vero, etichetta inattesa
            break
    else:
        return (testo or "").strip(), None
    agg = (m.group("aggiunta") or "").lower() in ("si", "sì", "yes", "true", "1")
    parti = (testo[:m.start()].strip(), testo[m.end():].strip())
    pulito = "\n".join(parte for parte in parti if parte)
    return pulito, {"tono": tono, "aggiunta": agg}


def registra(scope: str, briciola: dict[str, object]) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO briciole (scope, quando, tono, aggiunta) VALUES (?, ?, ?, ?)",
            (scope, datetime.now(timezone.utc).isoformat(timespec="seconds"),
             str(briciola["tono"]), int(bool(briciola["aggiunta"]))))


def quadro(scope: str, ultimi: int = 20) -> dict[str, int]:
    """Quante briciole per tono, sulle ultime N. È il quadro che serve *prima*
    di esprimersi: una non decide niente, venti sì."""
    with db.connect() as conn:
        righe = conn.execute(
            "SELECT tono FROM briciole WHERE scope = ? ORDER BY quando DESC LIMIT ?",
            (scope, ultimi)).fetchall()
    fuori: dict[str, int] = {}
    for r in righe:
        fuori[r["tono"]] = fuori.get(r["tono"], 0) + 1
    return fuori


# Se dopo aver tolto la briciola non resta NIENTE, il modello non ha risposto:
# ha scritto solo il giudizio. Visto l'11/08 mettendo nel contesto un permesso
# lungo («puoi aprire con una scusa…»): L1 tornava `[briciola: disteso,
# aggiunta: si]` e basta, e all'utente arrivava il vuoto.
#
# ⚠️ NON è un caso raro: **76 volte su 2.686 risposte** da agosto (2,8%), e si
# concentra sulle conferme secche — «Fatto», «ok perfetto» — dove il modello
# non ha niente da aggiungere e scrive solo il marcatore. Misurato il 18/08:
# «ok perfetto» falliva **6 giri su 6**. Vietarlo nel prompt aiuta poco (2/12).



def _rifai_il_turno(ctx: UserContext) -> str:
    fn = _components.component('_rifai_il_turno', None)
    return fn(ctx) if fn is not None else ""


def _insegna(scope: str, ctx: UserContext, briciola: dict) -> None:
    fn = _components.component('_insegna', None)
    return fn(scope, ctx, briciola) if fn is not None else None


def _hook(outbound: OutboundMessage, ctx: UserContext) -> OutboundMessage:
    """transform_output: l'ultimo filtro prima dell'utente. Toglie la briciola
    dal testo e la mette da parte."""
    try:
        pulito, briciola = stacca(outbound.text or "")
        if briciola is None:
            return outbound
        if not pulito:
            logger.warning("risposta composta dalla sola briciola: rifaccio il turno")
            try:
                pulito = _rifai_il_turno(ctx)
            except Exception as exc:          # una rete che cade non vale il turno
                logger.warning("turno non rifatto: %s", exc)
                pulito = ""
            if not pulito:
                logger.warning("turno perso anche al secondo tentativo")
                pulito = _components.component("empty_response", "The model returned no answer. Please retry.")
        scope = ctx.extra.get("session_key") or ctx.memory_scope
        outbound.text = pulito
        registra(scope, briciola)
        _insegna(scope, ctx, briciola)
    except Exception as exc:                 # una briciola persa non vale un turno
        logger.warning("briciola non registrata: %s", exc)
    return outbound


register_hook("transform_output", _hook)
