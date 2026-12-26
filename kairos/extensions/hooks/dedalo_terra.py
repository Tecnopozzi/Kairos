"""Guardia meccanica per i check locali inventati da Dedalo."""

from __future__ import annotations

from kairos.core import registries as _components

import ast
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from kairos import config
from kairos.core import registries

logger = logging.getLogger("kairos.dedalo_terra")

FATTO_ATTESI_NON_FONDATI = (
    "[engine] expected values not found in the request nor in the real test output: "
)

KEYWORDS = re.compile(
    r"\b(?:assert(?:_eq|_ne)?|expect|expected|want|input)\b|call\s*\(|solve\s*\(|Some\s*\(|HashMap|==",
    re.IGNORECASE,
)
STRING_RX = re.compile(r"(?P<q>'|\")(?P<body>(?:\\.|(?!\1).)*)(?P=q)", re.DOTALL)
ARRAY_CAMPO_RX = re.compile(
    r"(?i)\b(?:input|expected|want)\s*:\s*\[(?P<body>[^\]]+)\]"
)
ARRAY_RX = re.compile(r"\[(?P<body>[^\[\]]{1,300})\]")
NUMBER_RX = re.compile(r"(?:Some\s*\(\s*&?|assert_(?:eq|ne)!\s*\([^\n]*?,\s*)(\d+)")
CHECK_RX = re.compile(
    r"(?i)(?:^|[\s\"'=/])(?:[\w.-]*(?:check|test)[\w.-]*\.(?:py|js|ts|go|rs|rb|java|cpp|c|cs|php|sh)|check_test\.go)"
)
INLINE_CHECK_RX = re.compile(r"(?i)\b(?:node\s+-e|python3?\s+-c)\b.*\b(?:assert|expect|expected|want|==)")
MAIN_CHECK_RX = re.compile(r"(?s)__name__\s*==\s*['\"]__main__['\"].*\bassert\b")
NOISE_RX = re.compile(
    r"(?i)\b(?:t\.(?:Errorf|Fatalf)|(?:Errorf|Fatalf)|fmt\.Sprintf|printf|console\.log|print|println)\b"
)
EVIDENZA_RX = re.compile(
    r"(?i)(FAIL|FAILED|ERROR|AssertionError|TypeError|ReferenceError|SyntaxError|"
    r"expected|actual|got|want|left:|right:|at .*\.\w+:\d+:\d+|^\s*>+\s*\d+\s*\|)"
)
OUTPUT_EVIDENZA_RX = re.compile(
    r"(?i)(FAIL|FAILED|ERROR|AssertionError|TypeError|ReferenceError|SyntaxError|"
    r"left:|right:|at .*\.\w+:\d+:\d+|^\s*>+\s*\d+\s*\||"
    r"\b(?:_test\.go|\.spec\.\w+|test_\w+\.py|tests?/[^:\s]+|[^:\s]+\.\w+):\d+(?::\d+)?)"
)
SORGENTE_RX = re.compile(
    r"^\s*(?:func|def|class|package|import|const|let|var|if|for|switch|return|"
    r"type|interface|struct|\}|\{|\)|\])\b|^\s*(?:\}|//|#)"
)
FORMAT_TEMPLATE_RX = re.compile(r"%[+#\-0-9.]*[A-Za-z]")
# `assert cond, "messaggio"`: il messaggio e' diagnostica, non un valore atteso.
MESSAGGIO_ASSERT_RX = re.compile(
    r"^(\s*assert\b.*?),\s*[fF]?(?P<q>['\"])(?:\\.|(?!(?P=q)).)*(?P=q)\s*$"
)
MAX_VALORI_FATTO = 5
MAX_RIGHE_EVIDENZA = 5


@dataclass(frozen=True)
class LiteralAtteso:
    valore: str
    sorgente: str


def acceso() -> bool:
    return bool(getattr(config, "DEDALO_A_TERRA", True))


def normalizza(testo: str) -> str:
    try:
        if len(testo) >= 2 and testo[0] in "'\"" and testo[-1] == testo[0]:
            testo = ast.literal_eval(testo)
    except Exception:
        pass
    testo = str(testo).replace("\\n", "\n").replace("\\t", "\t")
    return re.sub(r"\s+", " ", testo).strip()


def testo_da_argomenti(argomenti: Any) -> str:
    data = argomenti if isinstance(argomenti, dict) else None
    blob = str(argomenti or "")
    if data is None:
        try:
            data = json.loads(blob)
        except Exception:
            try:
                data = ast.literal_eval(blob)
            except Exception:
                data = None
    if isinstance(data, dict):
        blob = "\n".join(str(data.get(k) or "") for k in ("comando", "contenuto", "file") if data.get(k))
    m = re.search(r"<<\s*'?(?:EOF|RUSTEOF)'?\n(.*?)(?:\n(?:EOF|RUSTEOF)\s*)?$", blob, re.DOTALL)
    return blob[:m.start(1)] + m.group(1) if m else blob


def sembra_check_locale(testo: str) -> bool:
    return bool(
        CHECK_RX.search(testo)
        or INLINE_CHECK_RX.search(testo)
        or MAIN_CHECK_RX.search(testo)
    )


def _literal_prodotti(testo: str) -> dict[str, int]:
    """Data passed into code or written in a fixture, not bare expectations."""
    # Tool name and check path may precede the source.
    righe = ["" if riga in {"execute_task", "run_command"}
             or re.fullmatch(r"[\w./-]+\.py", riga) or INLINE_CHECK_RX.search(riga) else riga
             for riga in testo.splitlines()]
    try:
        albero = ast.parse("\n".join(righe))
    except SyntaxError:
        return {}
    assegnati: dict[str, ast.AST] = {}
    prodotti: dict[str, int] = {}

    def produci(valori: set[str], riga: int) -> None:
        for valore in valori:
            prodotti.setdefault(valore, riga)

    def valori(nodo: ast.AST, visti: frozenset[str] = frozenset()) -> set[str]:
        if isinstance(nodo, ast.Name) and nodo.id in assegnati and nodo.id not in visti:
            return valori(assegnati[nodo.id], visti | {nodo.id})
        if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
            return {normalizza(nodo.value)}
        return {v for figlio in ast.iter_child_nodes(nodo) for v in valori(figlio, visti)}

    def visita(nodo: ast.AST) -> None:
        if isinstance(nodo, ast.Assert):
            # Arguments of the function under test are inputs even when
            # the call sits directly on the left of the comparison.
            visita(nodo.test.left if isinstance(nodo.test, ast.Compare) else nodo.test)
            return
        if isinstance(nodo, ast.Call):
            nome = getattr(nodo.func, "attr", getattr(nodo.func, "id", ""))
            # Assertion calls consume expectations; they do not produce fixtures.
            if nome.startswith("assert") or nome in {"expect", "print", "repr"}:
                return
            for arg in [*nodo.args, *(k.value for k in nodo.keywords)]:
                produci(valori(arg), nodo.lineno)
        if isinstance(nodo, ast.Assign):
            for target in nodo.targets:
                if isinstance(target, ast.Name):
                    assegnati[target.id] = nodo.value
                elif isinstance(target, (ast.Subscript, ast.Attribute)):
                    produci(valori(target) | valori(nodo.value), nodo.lineno)
        for figlio in ast.iter_child_nodes(nodo):
            visita(figlio)

    visita(albero)
    return prodotti


def estrai_literal_attesi(testo: str) -> list[LiteralAtteso]:
    valori: list[LiteralAtteso] = []
    righe = _righe_da_esaminare(testo)
    prodotti = _literal_prodotti("\n".join(righe))
    for numero, riga in enumerate(righe, 1):
        riga = re.sub(r"\b__name__\s*==\s*(['\"])__main__\1", "__name__ == ''", riga)
        riga = MESSAGGIO_ASSERT_RX.sub(r"\1", riga)
        # Il contenuto di un messaggio diagnostico non e' sintassi di check:
        # sono asserzioni e variabili fuori dai literal a dare quel significato.
        sintassi = STRING_RX.sub(
            lambda m: m.group(0) if re.match(r"\s*:", riga[m.end():]) else "",
            riga,
        )  # Le chiavi di un oggetto, anche tra virgolette, restano sintassi.
        if not KEYWORDS.search(sintassi):
            continue
        if NOISE_RX.search(riga):
            continue
        pulita = riga.strip()
        for match in ARRAY_CAMPO_RX.finditer(riga):
            pezzi = [
                normalizza(m.group(0))
                for m in STRING_RX.finditer(match.group("body"))
            ]
            if len(pezzi) >= 2 and not all(prodotti.get(p, numero + 1) <= numero for p in pezzi):
                valori.append(LiteralAtteso(" ".join(pezzi), pulita[:220]))
        for match in ARRAY_RX.finditer(riga):
            pezzi = [
                normalizza(m.group(0))
                for m in STRING_RX.finditer(match.group("body"))
            ]
            if len(pezzi) >= 2 and not all(prodotti.get(p, numero + 1) <= numero for p in pezzi):
                valori.append(LiteralAtteso(" ".join(pezzi), pulita[:220]))
        for match in STRING_RX.finditer(riga):
            raw = match.group(0)
            valore = normalizza(raw)
            if prodotti.get(valore, numero + 1) <= numero or FORMAT_TEMPLATE_RX.search(valore):
                continue
            if len(valore) > 1 and not re.search(r"\b(?:assert|require|import)\b", valore):
                valori.append(LiteralAtteso(valore, pulita[:220]))
            try:
                decoded = ast.literal_eval(raw)
            except Exception:
                decoded = ""
            if isinstance(decoded, str) and decoded.endswith("\n") and re.search(
                r"expected|want", riga, re.IGNORECASE
            ):
                valori.append(LiteralAtteso("FORMATO: literal expected termina con newline finale", pulita[:220]))
        for match in NUMBER_RX.finditer(riga):
            valori.append(LiteralAtteso(match.group(1), pulita[:220]))
    return _unici(valori)


def _righe_da_esaminare(testo: str) -> list[str]:
    righe: list[str] = []
    for riga in testo.splitlines():
        righe.append(riga)
        if INLINE_CHECK_RX.search(riga):
            for match in STRING_RX.finditer(riga):
                raw = match.group(0)
                try:
                    decoded = ast.literal_eval(raw)
                except Exception:
                    decoded = ""
                if isinstance(decoded, str) and re.search(
                    r"\b(?:assert|expect|expected|want|==)\b", decoded
                ):
                    righe.extend(decoded.splitlines())
    return righe


def _unici(valori: Iterable[LiteralAtteso]) -> list[LiteralAtteso]:
    visti: set[tuple[str, str]] = set()
    out: list[LiteralAtteso] = []
    for item in valori:
        chiave = (item.valore, item.sorgente)
        if chiave in visti:
            continue
        visti.add(chiave)
        out.append(item)
    return out


def supportato(valore: str, evidenza: str) -> bool:
    v = normalizza(valore)
    if not v:
        return True
    if v in normalizza(evidenza):
        return True
    pezzi = [p for p in v.split(" ") if p]
    if (
        len(pezzi) > 1
        and any(not re.fullmatch(r"\d|[A-Z]", p) for p in pezzi)
        and all(supportato(p, evidenza) for p in pezzi)
    ):
        return True
    if re.fullmatch(r"\d|[A-Z]", v):
        return True
    return False


def trova_non_fondati(testo_check: str, evidenza: str) -> list[str]:
    if not sembra_check_locale(testo_check):
        return []
    non_fondati: list[str] = []
    for item in estrai_literal_attesi(testo_check):
        if not supportato(item.valore, evidenza):
            non_fondati.append(item.valore)
    return _unici_stringhe(non_fondati)


def _unici_stringhe(valori: Iterable[str]) -> list[str]:
    visti: set[str] = set()
    out: list[str] = []
    for valore in valori:
        if valore in visti:
            continue
        visti.add(valore)
        out.append(valore)
    return out


def _riassumi_valori(valori: Iterable[str]) -> list[str]:
    return list(valori)[:MAX_VALORI_FATTO]


def _righe_evidenza_reale(evidenza: str) -> list[str]:
    righe: list[str] = []
    for riga in str(evidenza or "").splitlines():
        testo = riga.rstrip()
        if not OUTPUT_EVIDENZA_RX.search(testo):
            continue
        if _sembra_riga_sorgente(testo):
            continue
        if EVIDENZA_RX.search(testo):
            righe.append(testo.strip())
        if len(righe) >= MAX_RIGHE_EVIDENZA:
            break
    return _unici_stringhe(righe)


def _sembra_riga_sorgente(testo: str) -> bool:
    pulita = testo.strip()
    if not pulita:
        return False
    if SORGENTE_RX.search(pulita):
        return True
    if re.search(r"\b(?:panic|throw|return|:=|=>)\b", pulita):
        return True
    return False


def fatto_motore(valori: Iterable[str], evidenza: str = "") -> str:
    tutti = list(valori)
    scelti = _riassumi_valori(tutti)
    resto = max(0, len(tutti) - len(scelti))
    fatto = FATTO_ATTESI_NON_FONDATI + ", ".join(f"`{v}`" for v in scelti)
    if resto:
        fatto += f" (+{resto})"
    righe = _righe_evidenza_reale(evidenza)
    if righe:
        fatto += ". Real evidence: " + " | ".join(righe)
    return fatto


@dataclass(frozen=True)
class _Opzione:
    chiave: str
    descrizione: str


def verifica_fatto_con_decisore(
    *,
    richiesta: str,
    risultato_dedalo: str,
    valori_aperti: Iterable[str],
    decidi_fn: Callable[..., Any] | None = None,
) -> tuple[bool, str]:
    """Ritorna (fondato, dettaglio). Con N > 0.5 il FATTO non e' fondato."""
    valori = list(valori_aperti)
    stato = (
        "Request and real test output:\n"
        + richiesta.strip()
        + "\n\nLast Dedalo/Demiurgo evidence:\n"
        + risultato_dedalo.strip()[:6000]
        + "\n\nOpen unverified local-check values:\n"
        + ", ".join(valori)
    )
    try:
        if decidi_fn is None:
            decidi_fn = _components.component('decisori').decidi
        # An injected decider needs no optional component: same fields as decisori.Opzione.
        Opzione = getattr(_components.component('decisori', None), 'Opzione', _Opzione)
        decisione = decidi_fn(
            stato=stato,
            opzioni=[
                Opzione("Y", "the last step is supported only by the request and real test output"),
                Opzione("N", "the last step relies on local checks or expected values not in the real evidence"),
            ],
            istruzioni="Is the last step supported only by the request and the real test output?",
            calibrazione={"kind": "terra_b"},
        )
        prob_n = float((getattr(decisione, "probabilita", {}) or {}).get("N", 0.0))
        scelta = str(getattr(decisione, "scelta", ""))
        dettaglio = f"B={scelta} N={prob_n:.2f}"
        _log_scatola({"tipo": "dedalo_a_terra_b", "valori": valori, "decisione": dettaglio})
        return not (scelta == "N" or prob_n > 0.5), dettaglio
    except Exception as exc:
        logger.warning("dedalo grounded: decider B unavailable: %s", type(exc).__name__)
        _log_scatola({"tipo": "dedalo_a_terra_b", "valori": valori, "errore": type(exc).__name__})
        return False, "B non disponibile"


def _stato(payload: dict[str, Any]) -> dict[str, Any]:
    stato = payload.setdefault("stato", {})
    return stato.setdefault("dedalo_terra", {
        "aperti": set(),
        "annunciati": set(),
        "evidenza": "",
        "rifiuti": 0,
    })


def _hook_run(payload: dict[str, Any], _ctx: Any) -> dict[str, Any]:
    if payload.get("chi") != "dedalo" or not acceso():
        return payload
    stato = _stato(payload)
    evidenza = str(payload.get("materiale_utente") or "")
    if not contiene_uscita_reale(evidenza):
        stato["evidenza"] = ""
        return payload
    stato["evidenza"] = evidenza
    nuovi: list[str] = []
    aperti: set[str] = stato["aperti"]
    annunciati: set[str] = stato["annunciati"]
    strumenti = payload.get("strumenti") or []
    for strumento in strumenti:
        if bool(_strumento_valore(strumento, "errore", "tool_call_error")):
            continue
        testo = "\n".join((
            str(_strumento_valore(strumento, "nome", "tool_name") or ""),
            testo_da_argomenti(_strumento_valore(strumento, "argomenti", "tool_args")),
        ))
        for valore in trova_non_fondati(testo, evidenza):
            if valore not in aperti:
                aperti.add(valore)
                nuovi.append(valore)
    da_annunciare = [v for v in nuovi if v not in annunciati]
    if da_annunciare:
        annunciati.update(da_annunciare)
        if strumenti:
            ultimo = strumenti[-1]
            ultimo["risultato"] = _unisci(
                str(ultimo.get("risultato") or ""),
                fatto_motore(sorted(aperti), evidenza),
            )
        _log_scatola({
            "tipo": "dedalo_a_terra_a",
            "daimon": "dedalo",
            "valori": sorted(aperti),
            "nuovi": da_annunciare,
        })
    return payload


def contiene_uscita_reale(testo: str) -> bool:
    """L'uscita vera di un test che gira: da li' vengono i valori attesi.

    18/11: con un errore di compilazione il test non e' partito e non c'e' nessun
    valore atteso; i dati del check di Dedalo risultavano «inventati» e ogni strada veniva annullata.
    """
    from kairos.core.router_engine import _USCITA_DI_ERRORI, _errore_di_build_nella_richiesta

    return _USCITA_DI_ERRORI.search(testo or "") is not None and not _errore_di_build_nella_richiesta(testo)


def _hook_signal(payload: dict[str, Any], _ctx: Any) -> dict[str, Any]:
    if payload.get("chi") != "dedalo" or not acceso():
        return payload
    stato = _stato(payload)
    if not contiene_uscita_reale(str(stato.get("evidenza") or "")):
        return payload
    valori = sorted(stato.get("aperti") or [])
    if not valori:
        return payload
    scelti = _riassumi_valori(valori)
    resto = len(valori) - len(scelti)
    riga = "local checks unverified: " + ", ".join(scelti)
    if resto:
        riga += f" (+{resto})"
    payload.setdefault("righe", []).append(riga)
    payload.setdefault("righe", []).append(fatto_motore(valori, str(stato.get("evidenza") or "")))
    payload.setdefault("firma", []).append("local_checks_unverified:" + ",".join(valori))
    return payload


def _hook_fatto(payload: dict[str, Any], _ctx: Any) -> dict[str, Any]:
    valori = list(payload.get("valori") or [])
    if not valori or not acceso():
        return payload
    if not contiene_uscita_reale(str(payload.get("richiesta") or "")):
        return payload
    fondato, dettaglio = verifica_fatto_con_decisore(
        richiesta=str(payload.get("richiesta") or ""),
        risultato_dedalo=str(payload.get("segnale") or ""),
        valori_aperti=valori,
    )
    payload["fondato"] = fondato
    payload["dettaglio"] = dettaglio
    if not fondato:
        evidenza = str(payload.get("richiesta") or "") + "\n" + str(payload.get("segnale") or "")
        payload["fatto"] = fatto_motore(valori, evidenza)
        stato = payload.setdefault("stato", {}).setdefault("dedalo_terra", {})
        stato["rifiuti"] = int(stato.get("rifiuti") or 0) + 1
        if stato["rifiuti"] > 1:
            payload["stop"] = True
            _log_scatola({"tipo": "dedalo_a_terra_stop", "valori": valori, "decisione": dettaglio})
    return payload


def _strumento_valore(strumento: dict[str, Any], *nomi: str) -> Any:
    for nome in nomi:
        if nome in strumento:
            return strumento.get(nome)
    return None


def _unisci(prima: str, dopo: str) -> str:
    return "\n".join(p for p in (prima.strip(), dopo.strip()) if p)


def _log_scatola(payload: dict[str, Any]) -> None:
    if not getattr(config, "SCATOLA_NERA", False):
        return
    try:
        from kairos.extensions.observability import traccia_gusci

        traccia_gusci.registra_richiesta(payload, {"ok": True}, url="kairos:dedalo-a-terra", ms=0.0)
    except Exception:
        logger.debug("dedalo grounded: black box log not written", exc_info=True)


def registra_hooks() -> None:
    if not _hook_registrato("daimon_run_facts", _hook_run):
        registries.register_hook("daimon_run_facts", _hook_run, priority=100)
    if not _hook_registrato("daimon_signal_facts", _hook_signal):
        registries.register_hook("daimon_signal_facts", _hook_signal, priority=100)
    if not _hook_registrato("daimon_fatto_gate", _hook_fatto):
        registries.register_hook("daimon_fatto_gate", _hook_fatto, priority=100)


def _hook_registrato(punto: str, fn: Callable[..., Any]) -> bool:
    return any(entry.fn is fn for entry in registries._HOOKS.get(punto, ()))


registra_hooks()
