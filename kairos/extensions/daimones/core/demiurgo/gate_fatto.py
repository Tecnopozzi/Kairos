"""Gate meccanici sul FATTO del Demiurgo: esempi letterali, stub-API e errori T2.

Il controllo degli esempi e' sempre attivo; stub-API ed errori T2 restano dietro
``config.DEMIURGO_GATE_FATTO``. Un rifiuto torna a Dedalo come fatto meccanico.
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

# Metodi/funzioni dichiarati nello stub (C++/Python/Go/Java, regex conservative).
_RE_METODO_CPP = re.compile(
    r"(?m)^\s+(?:(?:public|protected|private)\s*:)?\s*"
    r"(?:(?:virtual|static|inline|explicit|constexpr|consteval|friend)\s+)*"
    r"(?:[\w:~]+\s+)+(\w+)\s*\([^;{]*\)\s*(?:const\s*)?(?:override\s*)?;",
)
_RE_FUNZIONE_CPP = re.compile(
    r"(?m)^(?!#|//)(template\s*<[^>]+>\s*)?(?:inline\s+|static\s+|constexpr\s+)*"
    r"(?:[\w:~<>*&]+)\s+(\w+)\s*\([^;{]*\)\s*;",
)
_RE_CLASSE = re.compile(
    r"(?m)^(class|struct|enum(?:\s+class)?)\s+(\w+)\b",
)
_RE_DEF_PY = re.compile(
    r"(?m)^(async\s+)?def\s+(\w+)\s*\(|^class\s+(\w+)\s*[:\(]",
)
_RE_DEF_GO = re.compile(
    r"(?m)^func\s+(?:\([^)]+\)\s*)?(\w+)\s*\(",
)
_RE_DEF_JAVA = re.compile(
    r"(?m)^\s+(?:public|protected|private)\s+(?:static\s+)?(?:[\w.<>,\[\]?]+\s+)+(\w+)\s*\(",
)

_RE_CHECK_NAME = re.compile(r"(?i)(?:^|/)((?:check[^/]*|_check)\.\w+)$")
_RE_HEADER = re.compile(r"(?i)\.(h|hpp|hh|hxx)$")
_RE_THROWS = re.compile(
    r"REQUIRE_THROWS_AS\s*\(\s*[^,]+,\s*((?:std::)?(?:\w+_error|runtime_error|"
    r"logic_error|invalid_argument|out_of_range|overflow_error|underflow_error|"
    r"system_error|exception))\s*\)",
)
_RE_NOT_MEMBER = re.compile(
    r"'(\w+)'\s+is\s+not\s+a\s+member|has\s+no\s+member\s+named\s+'(\w+)'",
    re.IGNORECASE,
)
_RE_NOT_DECLARED = re.compile(
    r"'(\w+)'\s+(?:was\s+not\s+declared|has\s+not\s+been\s+declared)",
    re.IGNORECASE,
)
_RE_FIRMA_CPP = re.compile(
    r"(?m)^\s*(?:(?:virtual|static|inline|explicit|constexpr)\s+)*"
    r"([\w:~<>*&]+(?:\s+[\w:~<>*&]+)*)\s+(\w+)\s*\(([^;{]*)\)\s*(?:const\s*)?;",
)

# Identificatori troppo corti / rumore tipico negli errori del compilatore.
_RUMORE_SIMBOLO = frozenset({
    "std", "int", "long", "char", "bool", "void", "auto", "this", "true", "false",
    "string", "vector", "map", "set", "optional", "pair", "size_t", "uint",
})

# Soglia copertura stub→check: sotto, NON FATTO. Misurata sulle 40 scatole
# FATTO (vedi ANALISI_CURSOR_GATE.md): non ferma veri se i forti esistono.
_SOGLIA_COPERTURA = 0.25


def _scalare_esempio(testo: str) -> str | None:
    """Conserva il testo letterale; non interpreta strutture o espressioni."""
    try:
        valore = ast.literal_eval(testo)
    except (SyntaxError, ValueError):
        return testo
    if isinstance(valore, str):
        return valore
    if type(valore) in {int, float}:
        if isinstance(valore, float) and valore.is_integer():
            return str(int(valore))
        return str(valore)
    return None


def esempi_letterali(richiesta: str) -> list[str]:
    """Scalari marcati in coppie input/output esplicite, senza deduzioni dalla prosa."""
    senza_valori = re.sub(r"`[^`]*`", lambda m: " " * len(m.group()), richiesta)
    etichette = list(re.finditer(r"\b(inputs?|ingress[oi]|outputs?|uscit[ae])\b", senza_valori, re.I))
    richiesti: list[str] = []
    # Una freccia fra due scalari espliciti e' un contratto, senza dedurre dalla prosa.
    for ingresso, uscita in re.findall(
        r"\b(?:input|ingresso)\s*:?\s*([+-]?\d+(?:\.\d+)?)\s*(?:->|→)\s*"
        r"(?:output|uscita)\s*:?\s*([+-]?\d+(?:\.\d+)?)\b", richiesta, re.I,
    ):
        richiesti.extend((ingresso, uscita))
    for prima, dopo in zip(etichette, etichette[1:]):
        if prima.group().casefold() not in {"input", "inputs", "ingresso", "ingressi"}:
            continue
        if dopo.group().casefold() not in {"output", "outputs", "uscita", "uscite"}:
            continue
        ingressi = richiesta[prima.end():dopo.start()]
        # Non unisce campi appartenenti a sezioni diverse della richiesta.
        if re.search(r"(?m)^\s*#", ingressi):
            continue
        uscite = richiesta[dopo.end():]
        # Un'uscita testuale esplicita deve seguire subito l'etichetta.
        uscita = re.match(r"\s*:?[ \t\n]*`([^`]+)`", uscite)
        valori = re.findall(r"(?<!`)`([^`]+)`(?!`)", ingressi)
        if uscita and valori:
            scalari = [_scalare_esempio(v) for v in [*valori, uscita.group(1)]]
            if all(v is not None for v in scalari):
                richiesti.extend(v for v in scalari if v is not None)
    return list(dict.fromkeys(richiesti))


def gate_esempi_letterali(richiesta: str, check: str) -> str | None:
    """Rifiuta l'omissione di ingressi/uscite espliciti nel check locale.

    Condizione necessaria, non certificazione semantica: la presenza dei letterali
    non dimostra che siano stati confrontati o eseguiti. La prosa senza una coppia
    input/output esplicita non viene interpretata, ne' convertita in un oracolo.
    """
    if not check.strip():
        return None
    richiesti = esempi_letterali(richiesta)
    if not richiesti:
        return None
    # Le stringhe nei commenti non sono dati della verifica. La precedenza delle
    # stringhe nel lexer conserva anche URL e marcatori di commento nei valori.
    token = re.finditer(
        r'R"(?P<delim>[^ ()\\\t\n]{0,16})\((?P<cpp>.*?)\)(?P=delim)"|'
        r'r(?P<hash>\#*)"(?P<rust>.*?)"(?P=hash)|'
        r'`(?P<grezza>[^`]*)`|'
        r'''(?P<stringa>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|'''
        r'//[^\n]*|/\*.*?\*/|\#[^\n]*|'
        r'(?P<numero>(?<![\w.])[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w.]))',
        check, re.S,
    )
    presenti: set[str] = set()
    for t in token:
        for grezza in (t.group('cpp'), t.group('rust'), t.group('grezza')):
            if grezza is not None:
                presenti.add(grezza)
        if t.group("stringa"):
            try:
                valore = ast.literal_eval(t.group("stringa"))
            except (SyntaxError, ValueError):
                continue
            if isinstance(valore, str):
                presenti.add(valore)
        elif t.group("numero"):
            valore = _scalare_esempio(t.group("numero"))
            if valore is not None:
                presenti.add(valore)
    mancanti = list(dict.fromkeys(v for v in richiesti if v not in presenti))
    if mancanti:
        return "local check omits explicit input/output examples: " + ", ".join(repr(v) for v in mancanti[:8])
    return None


def simboli_pubblici_stub(testo: str) -> set[str]:
    """Nomi pubblici dichiarati in un file stub (case-sensitive)."""
    nomi: set[str] = set()
    for m in _RE_CLASSE.finditer(testo or ""):
        nomi.add(m.group(2))
    for m in _RE_METODO_CPP.finditer(testo or ""):
        nomi.add(m.group(1))
    for m in _RE_FUNZIONE_CPP.finditer(testo or ""):
        nomi.add(m.group(2))
    for m in _RE_DEF_PY.finditer(testo or ""):
        nomi.add(m.group(2) or m.group(3))
    for m in _RE_DEF_GO.finditer(testo or ""):
        nomi.add(m.group(1))
    for m in _RE_DEF_JAVA.finditer(testo or ""):
        nomi.add(m.group(1))
    return {
        n for n in nomi
        if n and len(n) >= 2 and n not in _RUMORE_SIMBOLO
        and n not in {"if", "for", "while", "return", "namespace", "using"}
    }


def _classi_stub(testo: str) -> set[str]:
    return {m.group(2) for m in _RE_CLASSE.finditer(testo or "")}


def simboli_forti(simboli: set[str], *, classi: set[str] | None = None) -> set[str]:
    """Metodi/funzioni da esercitare: esclude nomi di classe (troppo facili da 'toccare')."""
    escludi = set(classi or ())
    return {n for n in simboli if len(n) >= 3 and n not in escludi}


def simboli_nel_check(check: str) -> set[str]:
    """Identificatori richiamati/citati nel check casalingo."""
    return {
        n for n in re.findall(r"\b([A-Za-z_]\w{2,})\b", check or "")
        if n not in _RUMORE_SIMBOLO
    }


def requisiti_da_richiesta(richiesta: str) -> tuple[set[str], set[str]]:
    """Simboli e tipi di eccezione citati dagli errori/test nella RICHIESTA."""
    membri: set[str] = set()
    for a, b in _RE_NOT_MEMBER.findall(richiesta or ""):
        membri.add(a or b)
    for m in _RE_NOT_DECLARED.finditer(richiesta or ""):
        membri.add(m.group(1))
    membri = {n for n in membri if len(n) >= 3 and n not in _RUMORE_SIMBOLO}
    throws = set(_RE_THROWS.findall(richiesta or ""))
    return membri, throws


def firme_per_nome(testo: str) -> dict[str, set[str]]:
    """nome → insiemi di firme normalizzate (tipo ritorno + parametri grezzi)."""
    out: dict[str, set[str]] = {}
    for m in _RE_FIRMA_CPP.finditer(testo or ""):
        tipo, nome, args = m.group(1), m.group(2), m.group(3)
        if nome in _RUMORE_SIMBOLO or len(nome) < 2:
            continue
        firma = re.sub(r"\s+", " ", f"{tipo.strip()} ({args.strip()})").strip()
        out.setdefault(nome, set()).add(firma)
    return out


def gate_stub_api(
    stub_files: dict[str, str],
    check: str,
    consegnati: dict[str, str] | None = None,
) -> str | None:
    """None se ok; altrimenti motivo preciso (simbolo mancante / firma in contrasto)."""
    stub_blob = "\n".join(stub_files.values())
    classi = _classi_stub(stub_blob)
    forti = simboli_forti(simboli_pubblici_stub(stub_blob), classi=classi)
    if forti and check.strip():
        usati = simboli_nel_check(check)
        coperti = forti & usati
        if len(coperti) / len(forti) < _SOGLIA_COPERTURA:
            mancanti = sorted(forti - usati)
            return (
                "check does not call the public symbols of the stub "
                f"(missing: {', '.join(mancanti[:8])})"
            )
    # Casing: chiamata `.Foo(` / `::Foo(` / `Foo(` che matcha uno stub solo
    # ignorando il case → deve coincidere byte per byte (no rumore nei TEST_CASE).
    if forti and check.strip():
        lower_stub = {n.casefold(): n for n in forti}
        for m in re.finditer(
            r"(?:\.|::|(?<![\w]))([A-Za-z_]\w*)\s*\(", check,
        ):
            u = m.group(1)
            vero = lower_stub.get(u.casefold())
            if vero is not None and u != vero:
                return f"wrong casing in the check: '{u}' instead of '{vero}' (stub)"
    # Firme consegnate vs stub: stesso nome, tipi incompatibili.
    if consegnati and stub_files:
        stub_firme: dict[str, set[str]] = {}
        for testo in stub_files.values():
            for nome, firme in firme_per_nome(testo).items():
                stub_firme.setdefault(nome, set()).update(firme)
        cons_firme: dict[str, set[str]] = {}
        for testo in consegnati.values():
            for nome, firme in firme_per_nome(testo).items():
                cons_firme.setdefault(nome, set()).update(firme)
        for nome, firme_s in stub_firme.items():
            firme_c = cons_firme.get(nome)
            if not firme_c:
                continue
            if firme_s.isdisjoint(firme_c):
                return (
                    f"delivered signature contradicts the stub for '{nome}': "
                    f"stub={sorted(firme_s)[0]}; delivered={sorted(firme_c)[0]}"
                )
    return None


def gate_errori_t2(
    richiesta: str,
    check: str,
    consegnati: dict[str, str] | None = None,
) -> str | None:
    """Allinea check/header ai REQUIRE_THROWS_AS e ai 'foo' is not a member."""
    membri, throws = requisiti_da_richiesta(richiesta)
    if not membri and not throws:
        return None
    headers = "\n".join((consegnati or {}).values())
    # I member mancanti vanno dichiarati nell'header (l'errore parla della classe);
    # senza header consegnato si guarda il check.
    sede_membri = headers if headers.strip() else (check or "")
    for simb in sorted(membri):
        if not re.search(rf"\b{re.escape(simb)}\b", sede_membri):
            dove = "header" if headers.strip() else "check"
            return (
                f"the REQUEST cites '{simb}' (compiler error) but the delivered {dove} "
                "does not declare it"
            )
    # I tipi di eccezione devono comparire nel check (dove si esercita il throw).
    sede_throws = check or ""
    if not sede_throws.strip():
        sede_throws = headers
    for tipo in sorted(throws):
        coda = tipo.split("::")[-1]
        if not (
            re.search(rf"\b{re.escape(tipo)}\b", sede_throws)
            or re.search(rf"\b{re.escape(coda)}\b", sede_throws)
        ):
            return (
                f"the REQUEST requires REQUIRE_THROWS_AS(..., {tipo}) but the check "
                "does not use that exception type"
            )
    return None


def _git_show(progetto: Path, commit: str, rel: str) -> str | None:
    proc = subprocess.run(
        ["git", "show", f"{commit}:{rel}"],
        cwd=progetto,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout


def _commit_radice(progetto: Path) -> str | None:
    proc = subprocess.run(
        ["git", "rev-list", "--max-parents=0", "HEAD"],
        cwd=progetto,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    return proc.stdout.splitlines()[0].strip()


def _e_file_stub(rel: str) -> bool:
    """Solo sorgenti del progetto: niente Catch2/test framework."""
    parti = Path(rel).parts
    if any(p.startswith(".") for p in parti):
        return False
    if any(p.lower() in {"test", "tests", "vendor", "third_party", "external"} for p in parti):
        return False
    nome = Path(rel).name.lower()
    if nome in {"catch.hpp", "catch.h", "doctest.h", "gtest.h"}:
        return False
    if "test" in nome and "check" not in nome:
        return False
    return bool(
        _RE_HEADER.search(rel)
        or rel.endswith((".py", ".go", ".java", ".rs", ".js", ".ts"))
    )


def stub_da_progetto(progetto: Path) -> dict[str, str]:
    """Header/stub al commit radice (stato iniziale della gabbia)."""
    if not (progetto / ".git").exists():
        return {}
    commit = _commit_radice(progetto)
    if not commit:
        return {}
    out: dict[str, str] = {}
    for path in progetto.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(progetto).as_posix()
        if not _e_file_stub(rel):
            continue
        testo = _git_show(progetto, commit, rel)
        if testo is not None:
            out[rel] = testo
    return out


def check_da_progetto(progetto: Path, *, tutti: bool = False) -> str:
    """Corpo dell'ultimo check locale, o di tutti per accertare un'omissione."""
    candidati: list[Path] = []
    for path in progetto.rglob("*"):
        if not path.is_file():
            continue
        nome = path.name
        if "check" in nome.lower() and path.suffix.lower() in {
            ".cpp", ".cc", ".cxx", ".c", ".py", ".go", ".java", ".js", ".ts", ".rs",
        }:
            if not tutti and (nome.endswith("_test.cpp") or nome.endswith("_test.go")):
                continue
            candidati.append(path)
    if not candidati:
        return ""
    candidati.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    scelti = candidati if tutti else candidati[:1]
    return "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in scelti)


def headers_consegnati(progetto: Path) -> dict[str, str]:
    """Header attuali (post-Dedalo) per il confronto firme."""
    out: dict[str, str] = {}
    for path in progetto.rglob("*"):
        if not path.is_file() or not _RE_HEADER.search(path.name):
            continue
        rel = path.relative_to(progetto).as_posix()
        if any(p.startswith(".") for p in Path(rel).parts):
            continue
        out[rel] = path.read_text(encoding="utf-8", errors="replace")
    return out


def progetti_da_segnale(segnale: str) -> list[Path]:
    """Percorsi progetto dalla riga «files changed: …» del SEGNALE."""
    for riga in (segnale or "").splitlines():
        if not riga.casefold().startswith("files changed:"):
            continue
        resto = riga.split(":", 1)[1].strip()
        if resto.casefold() in {"none", "not verified", ""}:
            return []
        out: list[Path] = []
        for pezzo in resto.split(","):
            p = Path(pezzo.strip()).expanduser()
            if p.is_dir():
                out.append(p.resolve())
            elif p.is_file():
                out.append(p.parent.resolve())
        return out
    return []


def valuta_gate_fatto(
    richiesta: str,
    *,
    segnale: str = "",
    progetto: Path | None = None,
    stub_files: dict[str, str] | None = None,
    check: str | None = None,
    consegnati: dict[str, str] | None = None,
    controlla_api: bool = True,
) -> str | None:
    """Controlla gli esempi e, se richiesto, stub/API. Primo rifiuto, o None."""
    if not controlla_api and not esempi_letterali(richiesta):
        return None
    progetti = [progetto] if progetto is not None else progetti_da_segnale(segnale)
    stub = stub_files
    chk = check
    cons = consegnati
    if progetti and (stub is None or chk is None or cons is None):
        p = progetti[0]
        if stub is None and controlla_api:
            stub = stub_da_progetto(p)
        if chk is None and controlla_api:
            chk = check_da_progetto(p)
        if cons is None and controlla_api:
            cons = headers_consegnati(p)
    stub = stub or {}
    chk = chk or ""
    cons = cons or {}
    check_esempi = check or ""
    if check is None and esempi_letterali(richiesta):
        check_esempi = "\n".join(check_da_progetto(p, tutti=True) for p in progetti)
    motivo = gate_esempi_letterali(richiesta, check_esempi)
    if motivo or not controlla_api:
        return motivo
    motivo = gate_stub_api(stub, chk, cons)
    if motivo:
        return motivo
    return gate_errori_t2(richiesta, chk, cons)


def integra_segnale_esempi(richiesta: str, segnale: str, firma: str) -> tuple[str, str]:
    """L'omissione e' un fatto del turno e la sua correzione e' un segnale nuovo."""
    motivo = valuta_gate_fatto(richiesta, segnale=segnale, controlla_api=False)
    if motivo:
        return segnale + "\n" + motivo, firma + "\n" + motivo
    return segnale, firma
