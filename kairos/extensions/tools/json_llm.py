"""JSON dalle risposte dei modelli — l'unico posto dove si legge.

Un modello che deve rispondere in JSON spesso lo avvolge in un blocco di codice
markdown (```json … ```), e `json.loads()` da solo ci si rompe. Da qui la regola
di progetto (`AGENTS.md`): il JSON delle risposte LLM si legge SEMPRE di qui,
mai con `json.loads()` diretto.

⚠️ Perche' sta in `tools/` e non dentro il notturno. Nasce nel compiler della
wiki, e per anni chi ne aveva bisogno importava quello: `indaga`,
`documenti_fatti` e il digest. Quando il notturno e' diventato un daimon
(08/09/2026) quella dipendenza voleva dire che tre moduli condivisi importavano
un daimon per una funzione di undici righe.
"""

from __future__ import annotations

import json
import re
from typing import Any

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)
_BLOCCO = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.I | re.S)


def json_object(raw: str, phase: str) -> dict[str, Any]:
    """L'oggetto JSON contenuto in `raw`, anche dentro un blocco di codice.

    `phase` finisce nel messaggio d'errore e serve a capire QUALE chiamata ha
    prodotto la risposta illeggibile: senza, un `ValueError` in un log notturno
    non dice da dove viene.

    Solleva `ValueError` se il testo non e' JSON o se non e' un oggetto.
    """
    text = _FENCE.sub("", raw.strip())
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        # Sciame 17/10: «Ecco il risultato:\n```json {...}```» — una frase prima del blocco faceva fallire tutto.
        # Si prova il blocco recintato ovunque stia, poi il tratto fra la prima { e l'ultima }.
        blocco = _BLOCCO.search(raw or "")
        candidato = blocco.group(1) if blocco else (raw or "")[(raw or "").find("{"):(raw or "").rfind("}") + 1]
        try:
            value = json.loads(candidato)
        except (json.JSONDecodeError, TypeError):
            raise ValueError(f"{phase}: output LLM non parseable") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{phase}: atteso un oggetto JSON")
    return value
