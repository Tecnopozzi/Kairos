"""Prompt dei daimon composti dai manifest registrati."""

from __future__ import annotations

import logging
from dataclasses import replace
import re

from kairos import config
from kairos.core import client_tools, registries
from kairos.core.schemas import DaimonSpec

logger = logging.getLogger("kairos.daimon_roster")

_DOMINIO_MAX = 70


def _ordinati() -> list[DaimonSpec]:
    specs = registries.all_daimones()
    if not client_tools.protected():
        specs = [replace(spec, description=spec.description_libera) if spec.description_libera else spec
                 for spec in specs]
    return sorted(specs, key=lambda spec: spec.name)


def _visibili(scope: str | None = None) -> list[DaimonSpec]:
    return [
        spec for spec in _ordinati()
        if registries.proprietario_daimon(spec.name) in (None, scope)
    ]


def _delegabili(access: str = "admin", scope: str | None = None) -> list[DaimonSpec]:
    # Senza match_patterns = fallback: prende ciò che resta, non è uno
    # specialista da proporre in delega. Chi registra un daimon senza pattern
    # non lo vedrà in roster()/descrizioni().
    #
    # ⛔ E non si annuncia un daimon a chi non può usarlo: `min_access="admin"`
    # sparisce dal roster di tutti gli altri. Il default di `access` è "admin"
    # perché chi non passa nulla è il codice interno, che deve vedere tutto.
    return [spec for spec in _visibili(scope)
            if spec.match_patterns
            and (access == "admin" or spec.min_access != "admin")]


def dominio_di(testo: str, scope: str | None = None) -> str:
    """Il daimon che rivendica questo testo, "" se nessuno.

    Serve a chi nel core deve sapere «questa domanda riguarda i dati SUOI?»
    senza sapere di che dati si tratta. La risposta sta già nei manifest: i
    `match_patterns` di un daimon SONO il vocabolario del suo dominio.

    Nasce l'11/08 da una domanda dell'admin — *se l'utente fosse un ragazzino dei
    videogiochi o una signora della cucina, Kairos sarebbe pronto?* — e dalla
    risposta trovata leggendo il core: no, perché `pipeline` e
    `budget_pensiero` avevano dentro un elenco di parole di dominio. Con un daimon della cucina registrato,
    «quante uova mi restano» diventa dominio senza toccare una riga di `core/`;
    con quelle liste, non lo sarebbe mai diventato.
    """
    from kairos.core.ingresso import testo_per_intercettazione

    # Solo la testa: «agorà» nel sorgente di un file non rivendica il daimon Agorà.
    testo = testo_per_intercettazione(testo)
    for spec in _visibili(scope):
        if not spec.match_patterns:
            continue
        for pattern in spec.match_patterns:
            if re.search(pattern, testo, re.IGNORECASE):
                return spec.name
    return ""


def roster(access: str = "admin") -> str:
    """Elenca gli specialisti disponibili a chi guarda, in ordine stabile."""
    righe = ["Available specialists:"]
    righe.extend(
        f"- {spec.model_name or spec.name} ({spec.nickname}): {spec.description}"
        for spec in _delegabili(access)
    )
    return "\n".join(righe)


def roster_completo() -> str:
    """Elenco universale per A: tutti i daimon e il loro accesso minimo."""
    etichette = {
        "bambino": "for everyone",
        "standard": "for standard users",
        "admin": "administrator only",
    }
    righe = ["Available specialists:"]
    righe.extend(
        f"- {spec.model_name or spec.name} ({spec.nickname}; {etichette[spec.min_access]}): "
        f"{spec.description}"
        for spec in _delegabili("admin")
    )
    return "\n".join(righe)


def roster_privati(scope: str, access: str = "admin") -> str:
    """Righe dei soli daimon posseduti dallo scope, destinate al Guscio B."""
    etichette = {
        "bambino": "for everyone",
        "standard": "for standard users",
        "admin": "administrator only",
    }
    specs = [
        spec for spec in _delegabili(access, scope)
        if registries.proprietario_daimon(spec.name) == scope
    ]
    if not specs:
        return ""
    righe = ["Other available specialists (yours only):"]
    righe.extend(
        f"- {spec.model_name or spec.name} ({spec.nickname}; {etichette[spec.min_access]}): "
        f"{spec.description}"
        for spec in specs
    )
    return "\n".join(righe)


def _politica_specs(specs: list[DaimonSpec], prefisso: str = "") -> str:
    """Rende le righe di politica per una selezione già ordinata di daimon."""
    righe: list[str] = []
    for spec in specs:
        sue = spec.politica
        if isinstance(sue, str):
            # `politica="una riga"` invece di `("una riga",)`: la virgola mancante
            # nella tupla da un elemento. Senza questo il for itera sui CARATTERI
            # e riempie il guscio che DECIDE di righe da un carattere — in
            # silenzio, senza errori e senza test rossi.
            logger.warning(
                "daimon '%s': politica e' una stringa, non una tupla (manca la "
                "virgola?); la tratto come una riga sola", spec.name)
            sue = (sue,)
        for riga in sue:
            nome = f"{prefisso}{spec.model_name or spec.name}"
            try:
                reso = riga.format(daimon=nome)
                if "{" in riga and nome not in reso:
                    # `{daimon[0]}` non solleva: rende la prima lettera del nome.
                    # Se la riga ha un segnaposto ma il nome non e' nel
                    # risultato, il segnaposto era sbagliato in modo silenzioso.
                    raise ValueError(f"placeholder that does not produce the name: {riga!r}")
                righe.append(reso)
            except Exception:
                # `except Exception` e non l'elenco: `{daimon.nome}` da'
                # AttributeError e `{daimon[x]}` da' TypeError, che l'elenco
                # (KeyError, IndexError, ValueError) lasciava passare — proprio
                # il crash che questo try esiste per impedire. La difesa qui e'
                # «una riga rotta si salta», non «so elencare le eccezioni di
                # str.format».
                # Un daimon malfatto non abbatte il motore. `politica()` gira a
                # OGNI turno: una riga con `{nome}` invece di `{daimon}`, o una
                # graffa letterale, sollevava KeyError e faceva cadere il turno
                # intero. I daimon dell'utente li scrive il dedalo — un modello
                # piccolo — e nascono a runtime, senza passare dai test.
                logger.warning(
                    "daimon '%s': riga di politica con segnaposto non valido, "
                    "ignorata: %.80s", spec.name, riga)
    return "\n".join(f"- {riga}" for riga in righe)


def politica(prefisso: str = "", access: str = "admin") -> str:
    """Le righe che i daimon dettano al Guscio C, impilate in ordine stabile.

    E' il punto d'innesto di `DaimonSpec.politica`: il core non sa quali daimon
    esistano ne' cosa rivendichino: chiede, impila, e passa al guscio. Un daimon
    nuovo (anche costruito dall'utente col dedalo) porta le sue regole di
    instradamento senza che nessuno tocchi `core/`.

    `prefisso` dice come si chiama un daimon nel ramo che chiede: nel Guscio C
    e' il nome nudo del roster (`archiviatore`), nel ramo agente i daimon sono tool
    e si chiamano `daimon_archiviatore`. Le righe nel manifest usano `{daimon}` e
    non sanno di quale dei due si tratta.

    L'ordine e' quello alfabetico di `_ordinati()`, non quello di caricamento:
    il Guscio C e' un prefisso caldo e un ordine ballerino azzererebbe la
    KV-cache a ogni avvio.

    ponytail: nessun tetto sul numero di righe. Misurato il 05/09: **~118 token
    per daimon** da tre righe, crescita lineare — a 30 daimon il Guscio C passa
    da 3.773 a 12.705 caratteri (3,4x), di cui l'84% materiale dei daimon.

    ⛔ **Il tetto NON si alza filtrando con `dominio_di`.** Provato sui 14
    messaggi del banco del router: 4 giusti su 8, e 10 volte non rivendica
    nulla. Fallisce **per omissione** proprio sui casi centrali («quanto ho
    speso dal dentista», «quanto ho sul conto», «archiviami questa»), quindi un
    filtro taglierebbe le righe che servivano a decidere. E quando decide puo'
    sbagliare («che programma c'e' in tv» → dedalo), perche' i `match_patterns`
    sono trigger precisi, non vocabolari di dominio, e le collisioni le vince
    l'ordine alfabetico.

    La strada buona e' un **tetto statico**: UNA riga di politica per daimon qui,
    le altre nel prompt del daimon (le vede solo chi lavora). A 30 daimon: 7.145
    caratteri invece di 12.705, prefisso identico a ogni turno, nessun rischio di
    instradamento.
    """
    # `_delegabili()` e non `_ordinati()`: un daimon senza match_patterns non
    # compare nel roster ne' fra i tool, quindi la sua politica direbbe di
    # passare la palla a una facolta' che il modello non ha davanti.
    return _politica_specs(_delegabili(access), prefisso)


def politica_privati(
    scope: str, prefisso: str = "", access: str = "admin",
) -> str:
    """Righe di politica dei soli daimon posseduti dallo scope."""
    specs = [
        spec for spec in _delegabili(access, scope)
        if registries.proprietario_daimon(spec.name) == scope
    ]
    return _politica_specs(specs, prefisso)


def _dominio(description: str) -> str:
    """Prima frase della description, tagliata senza spezzare parole."""
    frase = description.split(".", 1)[0].strip()
    if ":" in frase:
        frase = frase.split(":", 1)[0].strip()
    if " (" in frase:
        frase = frase.split(" (", 1)[0].strip()
    if len(frase) > _DOMINIO_MAX:
        taglio = frase[:_DOMINIO_MAX].rsplit(" ", 1)[0]
        frase = taglio or frase[:_DOMINIO_MAX]
    if frase:
        frase = frase[0].lower() + frase[1:]
    return frase


def _esclusive(collega: DaimonSpec, mio: DaimonSpec) -> tuple[str, ...]:
    miei = set(mio.services) | set(mio.tools)
    out: list[str] = []
    visti: set[str] = set()
    for x in (*collega.services, *collega.tools):
        if x in miei or x in visti:
            continue
        visti.add(x)
        out.append(x)
    return tuple(out)


def prompt_lavoro(nome: str, scope: str | None = None, lang: str = "it") -> str:
    """Compone istruzioni e confini di lavoro di un daimon."""
    spec = registries.get_daimon(nome)
    lingua = config.nome_lingua_inglese(lang)
    if not client_tools.protected():
        # Free policy: the workspace tools are the only powers; the caged capability list would contradict them.
        strumenti = " and ".join(client_tools.execution_tool_names())
        righe = [
            (spec.system_prompt_libero or spec.system_prompt).replace("{lingua_utente}", lingua)
            .replace("{strumenti_esecuzione}", strumenti),
            "",
            f"Your workspace tools: {strumenti}",
        ]
    else:
        righe = [
            spec.system_prompt.replace("{lingua_utente}", lingua),
            "",
            f"What you can do: {', '.join(c.name for c in spec.capabilities)}",
        ]
    if spec.tools and client_tools.protected():
        righe.append(f"Your tools: {', '.join(spec.tools)}")
    if spec.services:
        righe.append(f"Services with credentials: {', '.join(spec.services)}")
    if spec.tables:
        righe.append(f"Your tables: {', '.join(spec.tables)}")
    if spec.workspace and client_tools.protected():
        righe.append(f"Your workspace: data/daimones/{spec.name}/")

    righe.extend([
        "",
        "You cannot operate outside these boundaries. If something belonging to another",
        "specialist is needed, hand it over:",
    ])
    for collega in _visibili(scope):
        if collega.name == nome:
            continue
        dominio = _dominio(collega.description)
        escl = _esclusive(collega, spec)
        if escl:
            righe.append(f"- {collega.model_name or collega.name}: {dominio} ({', '.join(escl)})")
        else:
            righe.append(f"- {collega.model_name or collega.name}: {dominio}")
    return "\n".join(righe)


def descrizioni(access: str = "admin", scope: str | None = None, lang: str = "it") -> dict[str, str]:
    """I prompt di lavoro dei daimon che possono lavorare per chi chiede."""
    return {
        spec.name: prompt_lavoro(spec.name, scope, lang)
        for spec in _delegabili(access, scope)
    }
