"""Fatti letterali dal log dei test dentro una richiesta.

Nel giro di correzione la richiesta porta l'uscita vera dei test (messaggi attesi e
ricevuti, test che passavano). Dedalo ne vede solo una vista (testa e coda) e il
Demiurgo la parafrasa: il blocco qui sotto rimette in coda al compito le righe vere,
estratte dal codice, per ogni test fallito, piu' i nomi dei test che passavano.
"""

from __future__ import annotations

import re

INTESTAZIONE = "Test facts from the real run (literal):"

MAX_RIGHE_PER_TEST = 8
MAX_TEST_FALLITI = 12
MAX_RIGHE_TOTALI = 60
MAX_PASSATI = 40
_LARGHEZZA = 200

_PERCENTUALE = r"(?:\s+\[\s*\d+%\])?\s*$"
_PASSATO = (
    re.compile(r"^(?P<n>\S.*?)\s+PASSED" + _PERCENTUALE),
    re.compile(r"^\s*[✓✔√]\s*(?P<n>.+?)(?:\s+\(\d+\s*m?s\))?\s*$"),
    re.compile(r"^\s*--- PASS: (?P<n>\S+)"),
    re.compile(r"^test (?P<n>\S+) \.\.\. ok\s*$"),
)
_FALLITO = (
    re.compile(r"^test (?P<n>\S+) \.\.\. FAILED\s*$"),
    re.compile(r"^---- (?P<n>\S+) stdout ----\s*$"),
    re.compile(r"^FAILED (?P<n>\S+?)(?: - (?P<m>.*))?\s*$"),
    re.compile(r"^(?P<n>\S.*?)\s+FAILED" + _PERCENTUALE),
    re.compile(r"^\s*[✕✗×]\s*(?P<n>.+?)(?:\s+\(\d+\s*m?s\))?\s*$"),
    re.compile(r"^\s*--- FAIL: (?P<n>\S+)"),
    re.compile(r"^_{2,} (?P<n>\S.*?) _{2,}\s*$"),
    re.compile(r"^\s*● (?P<n>(?!Console\b).+?)\s*$"),
)
_FATTO = re.compile(
    r"(?i)(\bexpect(?:ed|ing)?\b|\breceived\b|\bbut was\b|\bactual\b|!=|\bAssertion\w*|"
    r"\bassert\b|\bgot\b.*\bwant\b|^\s*(?:left|right):)"
)
_DIFF_INTESTAZIONE = re.compile(r"^\s*[-+]\s*(?:Expected|Received)\b", re.IGNORECASE)
_DIFF_RIGA = re.compile(r"^\s*[-+]\s")
_STACK = re.compile(
    r"^\s*(?:at |\.\.\. \d+ more|File \")|Throwable that failed|^\s*\S+Exception: |"
    r"^\s*[\w.$]+(?:Error|Exception):\s*$"
)


def _prima(pattern: tuple[re.Pattern[str], ...], riga: str) -> re.Match[str] | None:
    for p in pattern:
        if m := p.match(riga):
            return m
    return None


def _taglia(riga: str) -> str:
    riga = riga.strip()
    return riga if len(riga) <= _LARGHEZZA else riga[:_LARGHEZZA] + "..."


def fatti_dai_test(testo: str) -> str:
    """Il blocco di fatti (test falliti con righe attese/ricevute, test passati) o ''."""
    fallite: dict[str, list[str]] = {}
    passati: list[str] = []
    corrente: list[str] | None = None
    segui = diff = 0
    for riga in (testo or "").splitlines():
        if m := _prima(_PASSATO, riga):
            nome = _taglia(m.group("n"))
            if nome not in passati:
                passati.append(nome)
            corrente, segui, diff = None, 0, 0
            continue
        if m := _prima(_FALLITO, riga):
            nome = _taglia(m.group("n"))
            if nome.startswith(">") or nome.upper().startswith("BUILD"):
                corrente = None
                continue
            corrente = fallite.setdefault(nome, [])
            if m.groupdict().get("m"):
                corrente.append(_taglia(m.group("m")))
            segui = diff = 0
            continue
        if corrente is None or len(corrente) >= MAX_RIGHE_PER_TEST or _STACK.search(riga):
            continue
        if not riga.strip():
            segui = diff = 0
            continue
        # Il traceback mostra anche gli argomenti dell'asserzione: un errore
        # di tipo puo' omettere il valore atteso dal messaggio finale.
        if riga.lstrip().startswith(">"):
            segui = MAX_RIGHE_PER_TEST - 1
        elif _FATTO.search(riga) or _DIFF_INTESTAZIONE.match(riga):
            segui = 2 if riga.rstrip().endswith(":") else 0
            diff = 6 if _DIFF_INTESTAZIONE.match(riga) else 0
        elif diff and _DIFF_RIGA.match(riga):
            diff -= 1
        elif segui:
            segui -= 1
        else:
            continue
        if _taglia(riga) not in corrente:
            corrente.append(_taglia(riga))
    righe: list[str] = []
    for nome, fatti in list(fallite.items())[:MAX_TEST_FALLITI]:
        if fatti and len(righe) < MAX_RIGHE_TOTALI:
            righe.append(f"FAILED {nome}")
            righe.extend(f"  {r}" for r in fatti)
    if not righe:
        return ""
    ancora_rossi = set(fallite)
    ok = [n for n in passati if n not in ancora_rossi][:MAX_PASSATI]
    if ok:
        righe.append("PASSING in that run: " + "; ".join(ok))
    return INTESTAZIONE + "\n" + "\n".join(righe[:MAX_RIGHE_TOTALI + 1])
