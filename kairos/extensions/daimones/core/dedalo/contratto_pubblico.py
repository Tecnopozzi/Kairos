"""Sonde di importazione e compilazione dai contratti pubblici già osservati."""

from __future__ import annotations

import ast
import json
import re


_ID = r"[A-Za-z_][A-Za-z_0-9]*"
_CPP = rf"{_ID}(?:::{_ID})*"


def _tipi_rust(sorgente: str) -> dict[str, list[str]]:
    """Percorsi dei tipi pubblici in moduli inline; alias e macro restano al compilatore."""
    # Stringhe e commenti non sono dichiarazioni. Non deduciamo tipi da macro.
    pulito = re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"', " ", sorgente, flags=re.S)
    token = re.findall(rf"{_ID}|[{{}};()]", pulito)
    moduli: list[str | None] = []
    tipi: dict[str, list[str]] = {}
    for i, t in enumerate(token):
        if t == "{":
            modulo = token[i - 1] if i >= 3 and token[i - 3:i - 1] == ["pub", "mod"] else None
            moduli.append(modulo)
        elif t == "}":
            if moduli:
                moduli.pop()
        elif t in {"struct", "enum", "type"} and i and token[i - 1] == "pub" and i + 1 < len(token):
            nome = token[i + 1]
            # Un tipo dentro un corpo o modulo privato non ha un percorso pubblico deducibile.
            if all(m is not None for m in moduli):
                tipi.setdefault(nome, []).append("::".join([*moduli, nome]))
    return tipi


def sonde(sorgenti: dict[str, str], materiale: str, crate: str) -> list[tuple[str, str]]:
    """Crea consumatori minimi da import, nomi qualificati e diagnostici reali.

    Non esegue frammenti arbitrari del materiale né ricostruisce test nascosti.
    Una sonda verde prova solo il riferimento verificato, mai l'intero contratto.
    """
    prove: list[tuple[str, str]] = []
    importazioni = re.findall(
        rf"ImportError: cannot import name ['\"]({_ID})['\"] from ['\"]({_ID}(?:\.{_ID})*)['\"]",
        materiale,
    )
    alias = rf"{_ID}(?:[ \t]+as[ \t]+{_ID})?"
    for modulo, nomi in re.findall(
        rf"\bfrom[ \t]+({_ID}(?:\.{_ID})*)[ \t]+import[ \t]+({alias}(?:[ \t]*,[ \t]*{alias})*)",
        materiale,
    ):
        try:
            dichiarazione = ast.parse(f"from {modulo} import {nomi}").body[0]
        except SyntaxError:
            continue
        importazioni.extend((n.name, modulo) for n in dichiarazione.names)
    for nome, modulo in dict.fromkeys(importazioni):
        percorso = modulo.replace(".", "/")
        if percorso + ".py" in sorgenti or percorso + "/__init__.py" in sorgenti:
            prove.append(("python", f"from {modulo} import {nome}"))

    header = [n for n in sorgenti if n.endswith((".h", ".hpp", ".hh"))]
    if header:
        riferimenti = [f"{spazio}::{nome}" for nome, spazio in re.findall(
            rf"['‘]({_ID})['’] is not a member of ['‘]({_CPP})['’]", materiale)]
        riferimenti += re.findall(rf"['‘]({_ID}(?:::{_ID})+)['’] has not been declared", materiale)
        conversioni = re.findall(
            rf"conversion from ['‘]({_CPP})['’] to non-scalar type ['‘]({_CPP})['’] requested", materiale)
        righe = [f"using {nome};" for nome in dict.fromkeys(riferimenti)]
        righe += [f"static_assert(std::is_convertible<{da}, {a}>::value, \"public conversion\");"
                  for da, a in dict.fromkeys(conversioni)]
        if righe:
            include = "\n".join(f"#include {json.dumps(n)}" for n in header)
            prove.append(("cpp", include + "\n#include <type_traits>\n#include <string>\nint main() {\n"
                          + "\n".join(righe) + "\n}\n"))

    if crate and any(n.endswith(".rs") for n in sorgenti):
        tipi: dict[str, list[str]] = {}
        for n, testo in sorgenti.items():
            if n == "src/lib.rs":
                tipi = _tipi_rust(testo)
        righe = []
        # Solo import del crate di consegna, non di dipendenze o moduli esterni.
        for imp in re.findall(rf"\b(use\s+{re.escape(crate)}::[\w:]+;)", materiale):
            righe.append(imp)
        metodi = re.findall(rf"no method named `({_ID})` found for (?:struct|enum) `({_ID})`", materiale)
        campi = re.findall(rf"(?:field `({_ID})` of struct `({_ID})` is private|no field `({_ID})` on type `({_ID})`)", materiale)
        corpi = []
        for metodo, tipo in dict.fromkeys(metodi):
            if len(tipi.get(tipo, [])) == 1:
                chiamate = []
                # Se il diagnostico mostra una chiamata autonoma con letterali,
                # il compilatore può provarne anche argomenti e tipi, senza inventarli.
                for espressione in re.findall(
                    rf"(?m)^\s*\d+\s*\|\s*let\s+{_ID}\s*=\s*({tipo}::[^;\n]+);", materiale,
                ):
                    senza_stringhe = re.sub(r'"(?:\\.|[^"\\])*"', "", espressione)
                    senza_membri = re.sub(rf"(?:::|\.)\s*{_ID}", "", senza_stringhe)
                    if (set(re.findall(_ID, senza_membri)) <= {tipo, "true", "false"}
                            and re.search(rf"(?:::|\.){metodo}\s*\(", espressione)):
                        espressione = espressione.replace(f"{tipo}::", f"{crate}::{tipi[tipo][0]}::", 1)
                        chiamate.append(f"let _ = {espressione};")
                # La chiamata prova anche l'esistenza del metodo e permette di
                # inferire i generici; un riferimento nudo li lascerebbe ignoti.
                corpi.extend(chiamate or [f"let _ = {crate}::{tipi[tipo][0]}::{metodo};"])
        for campo, tipo, altro_campo, altro_tipo in dict.fromkeys(campi):
            campo, tipo = campo or altro_campo, tipo or altro_tipo
            if len(tipi.get(tipo, [])) == 1:
                righe.append(f"fn campo_{len(righe)}(x: {crate}::{tipi[tipo][0]}) {{ let _ = x.{campo}; }}")
        if righe or corpi:
            prove.append(("rust", "\n".join(dict.fromkeys(righe)) + "\nfn main() {\n"
                          + "\n".join(corpi) + "\n}\n"))
    return prove
