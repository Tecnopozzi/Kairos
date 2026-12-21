"""Segnaposto di trasporto; il riconoscitore personale e' un componente opzionale."""
import re
_RX = re.compile(r"\[\s*([A-Za-z_]+)\s*_\s*(\d+)\s*\]")

def disponibile() -> bool:
    return False


def ripristina(testo: str, mappa: dict[str, str]) -> str:
    normalized = {k.upper(): v for k, v in mappa.items()}
    return _RX.sub(lambda m: normalized.get(f"[{m[1].upper()}_{m[2]}]", m[0]), testo)


def rifiuto_segnaposto(*testi: str) -> str:
    labels = {"PERSON", "EMAIL", "PHONE", "ADDRESS", "URL", "SECRET", "TOKEN", "ORGANIZATION", "LOCATION"}
    tokens = list(dict.fromkeys(m[0] for text in testi for m in _RX.finditer(text) if m[1].upper() in labels))
    return "Operation suspended: unresolved privacy placeholders: " + ", ".join(tokens) if tokens else ""
