"""Viste brevi di comandi/argomenti nei riepiloghi, mai nei dati da eseguire."""

import re


def limita_argomenti(testo: str) -> str:
    """Conserva 500 caratteri e dichiara il resto; registro ed esiti restano ai chiamanti."""
    # La stessa vista puo' attraversare sia la storia del wrapper sia il Ciclope.
    if len(testo) <= 500 or re.fullmatch(r" … \[\d{1,20} command characters omitted\]", testo[500:]):
        return testo
    return testo[:500] + f" … [{len(testo) - 500} command characters omitted]"
