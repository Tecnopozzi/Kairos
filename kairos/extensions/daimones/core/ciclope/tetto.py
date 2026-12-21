"""Controlli puri sulle lunghezze: segnali di perdita, mai decisioni sul lavoro."""
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from kairos import config


def controlla_turno(
    chiamate: Sequence[Mapping[str, Any]], uscite: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Segnala finish length, tagli dichiarati e uguaglianza a limiti effettivi.

    I limiti arrivano dalla richiesta inviata o dal punto che taglia l'uscita,
    nella stessa unità della misura. Uguaglianza significa sospetto, non prova
    che il contenuto mancante fosse utile. I segnalibri intenzionali si escludono.
    """
    segnali = []
    for tipo, voci in (("chiamata", chiamate), ("uscita", uscite)):
        for indice, voce in enumerate(voci):
            if voce.get('segnalibro'):
                continue
            motivo = ''
            unita = 'token' if tipo == 'chiamata' else 'caratteri'
            valore = voce.get('predicted_n') if tipo == 'chiamata' else voce.get('caratteri')
            if tipo == 'chiamata' and voce.get('finish') == 'length':
                motivo = 'finish_length'
            elif tipo == 'uscita' and voce.get('troncata'):
                motivo = 'taglio_esplicito'
            else:
                misure = [('token', valore, [voce.get('max_tokens')])] if tipo == 'chiamata' else [
                    ('caratteri', voce.get('caratteri'), voce.get('tetti_caratteri', [])),
                    ('righe', voce.get('righe'), voce.get('tetti_righe', [])),
                ]
                for unita, valore, limiti in misure:
                    if isinstance(valore, int) and valore > 0 and valore in limiti:
                        motivo = 'tetto_noto'
                        break
            if motivo:
                segnali.append(dict(tipo=tipo, indice=indice, esito='troncata', motivo=motivo,
                    unita=unita, valore=valore,
                    **{k: voce[k] for k in ('modello', 'fase', 'strumento') if k in voce}))
    return segnali


def trova_tetti(osservazioni: Sequence[Mapping[str, Any]], *, scope: str) -> list[dict[str, Any]]:
    """Trova accumuli al massimo per modello/fase o strumento, nello stesso scope.

    Il massimo ripetuto è un candidato statistico; non dimostra un taglio.
    Turni distinti impediscono a una sola corsa ripetitiva di fare statistica.
    Non mescola token, caratteri e righe; nessuna lettura di log o DB.
    """
    gruppi = defaultdict(list)
    if not scope:
        return []
    for r in osservazioni:
        if r.get('scope') != scope or r.get('segnalibro'):
            continue
        for misura in ('predicted_n', 'caratteri', 'righe'):
            valore = r.get(misura)
            if isinstance(valore, int) and valore > 0:
                chiave = (r.get('modello', ''), r.get('fase', ''), r.get('strumento', ''), misura)
                gruppi[chiave].append((valore, r.get('turno')))
    risultati = []
    for (modello, fase, strumento, misura), valori in sorted(gruppi.items()):
        hist = Counter(v for v, _ in valori)
        massimo = max(hist)
        quanti = hist[massimo]
        turni = {t for v, t in valori if v == massimo and t is not None}
        if (len(valori) >= config.CICLOPE_TETTO_MIN_CAMPIONI
                and quanti >= config.CICLOPE_TETTO_MIN_OCCORRENZE
                and quanti / len(valori) >= config.CICLOPE_TETTO_QUOTA
                and len(turni) >= config.CICLOPE_TETTO_MIN_TURNI):
            risultati.append(dict(modello=modello, fase=fase, strumento=strumento,
                misura=misura, valore=massimo, occorrenze=quanti, totale=len(valori),
                quota=quanti / len(valori), turni=len(turni), sopra=0, esito='tetto_sospetto'))
    return risultati
