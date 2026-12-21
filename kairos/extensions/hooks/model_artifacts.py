"""
Model artifacts — rete di sicurezza sugli artefatti dei modelli
=================================================================
I modelli gpt-oss (formato harmony) a volte leakano i token di canale NEL
content: `<|channel|>thought ... <|message|>` o varianti storpiate
(`<|channel>thought <channel|>...`) — visti in produzione 2026-07-12 quando
il fallback cloud risponde al posto del cavallo locale. Stesso per i tool
call testuali (`<|tool_call>call:nome(...)<tool_call|>`): il modello emette
il protocollo come testo invece di usare quello nativo. Questo hook li
rimuove PRIMA che arrivino all'utente. Osservatore puro: testo già pulito
resta identico.
"""

from __future__ import annotations

import ast
import json
import logging
import re
import uuid
from typing import Any

from kairos.core.registries import register_hook
from kairos.core.schemas import OutboundMessage, UserContext

logger = logging.getLogger("kairos.model_artifacts")

_TOKENI = (
    r"channel|message|start|end|return|analysis|final|assistant|"
    r"tool_call|tool_response|tool"
)
# token harmony / tool, anche storpiati: <|channel|>, <channel|>, <|tool_call>, ...
_HARMONY_TOKEN = re.compile(
    rf"<\|?/?(?:{_TOKENI})\|?>",
    re.IGNORECASE)
# etichetta di canale rimasta attaccata al token (es. '<|channel|>thought')
_CHANNEL_LABEL = re.compile(
    r"(<\|?channel\|?>)\s*(?:thought|analysis|final|commentary)\b\s*",
    re.IGNORECASE)
# ragionamento interno completo, solo con entrambi i confini del protocollo
_INTERNAL_CHANNEL_BLOCK = re.compile(
    r"^\s*<\|?/?channel\|?>\s*(?:thought|analysis|commentary)\b"
    r".*?<\|?/?(?:message|final)\|?>",
    re.IGNORECASE | re.DOTALL)
# blocco tool_call con invocazione: via tutto, non solo i marcatori
_TOOL_CALL_BLOCK = re.compile(
    r"<\|?/?tool_call\|?>"
    r"(.*?)"
    r"<\|?/?tool_call\|?>",
    re.IGNORECASE | re.DOTALL)
_TOOL_INVOCATION = re.compile(
    r"^\s*(?:call:\s*)?[A-Za-z_][\w.-]*\s*\(.*\)\s*$",
    re.DOTALL)


def _rimuovi_blocchi_tool(testo: str) -> str:
    """Rimuove i blocchi tool_call il cui contenuto è una invocazione."""

    def _sostituisci(m: re.Match[str]) -> str:
        return "" if _TOOL_INVOCATION.match(m.group(1)) else m.group(0)

    return _TOOL_CALL_BLOCK.sub(_sostituisci, testo)


def ripulisci(testo: str) -> str:
    """Toglie artefatti harmony/tool dal testo. Testo pulito resta identico."""
    if not testo:
        return testo
    if "<" not in testo or ">" not in testo:
        return testo
    clean = _rimuovi_blocchi_tool(testo)
    clean = _INTERNAL_CHANNEL_BLOCK.sub("", clean)
    clean = _CHANNEL_LABEL.sub(r"\1", clean)
    clean = _HARMONY_TOKEN.sub("", clean).strip()
    return clean


def _strip(outbound: OutboundMessage, ctx: UserContext) -> OutboundMessage:
    text = outbound.text or ""
    clean = ripulisci(text)
    if clean == text:
        return outbound
    return OutboundMessage(text=clean, audio=outbound.audio, meta=outbound.meta)


# priorità bassa = gira presto, prima degli altri transform (i marker veri
# tipo [GENERA_FILE] vengono processati dai loro hook su testo già pulito)
register_hook("transform_output", _strip, priority=5)


# ── Marcatore nudo rimasto in mano a nessuno ────────────────────────────────
# Visto il 10/08 sul banco reale: alla domanda «E quella prima?» l'utente si è
# preso come TUTTA la risposta `[recupera_discorso]` — il nome di un tool di L1
# scritto come testo invece di essere chiamato. `ripulisci` non lo prendeva:
# guarda gli artefatti in `<...>`, questo è in `[...]`.
# Gira per ULTIMO di proposito: se un hook riconosce il marcatore (i marker veri
# come [GENERA_FILE] hanno il loro), a questo punto l'ha già consumato. Quel che
# resta è protocollo sfuggito, e all'utente non ci deve arrivare.
# Una riga sola fatta di `[marcatore]` si toglie anche in mezzo al testo. La
# forma `<parola>` solo se e' TUTTA la risposta: in mezzo al testo e' un tag
# HTML (`<html>`, `<body>`), e toglierlo rompeva il codice (review 25/09, n.5).
_MARCATORE_NUDO = re.compile(
    r"^[ \t]*\[([a-z][a-z0-9_]{2,40})\][ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
_MARCATORE_NUDO_INTERO = re.compile(r"^\s*[\[<]([a-z][a-z0-9_]{2,40})[\]>]\s*$", re.IGNORECASE)


def textual_tool_calls(text: str, tools: list[dict]) -> list[dict[str, Any]]:
    """Recover declared calls using the artifact vocabulary; reject unusable protocol.

    Only literal arguments are accepted. A bare value can fill a single declared
    string property; schema validation remains the executor's responsibility.
    Never execute expressions or consult the global tool registry.
    """
    from kairos.extensions.tools.json_llm import json_object

    definitions = {t['function']['name']: t['function'] for t in tools}
    header = re.compile(r'(?<![\w.-])(?P<prefix>call\s*:\s*)?'
                        r'(?P<name>[A-Za-z_][\w.-]*(?::[A-Za-z_][\w.-]*)*)\s*(?P<open>[{(])', re.I)
    candidates = []
    end = 0
    for match in header.finditer(text):
        if match.start() < end:
            continue
        name = match['name'].split(':')[-1]
        if name not in definitions and not match['prefix']:
            continue
        stack, quote, escaped = [], '', False
        start = match.end() - 1
        for pos in range(start, len(text)):
            char = text[pos]
            if quote:
                if escaped:
                    escaped = False
                elif char == '\\':
                    escaped = True
                elif char == quote:
                    quote = ''
            elif char in '\"\'':
                quote = char
            elif char in '{([':
                stack.append(char)
            elif char in '})]':
                if not stack or '{(['['})]'.index(char)] != stack.pop():
                    raise RuntimeError('Malformed textual tool call')
                if not stack:
                    end = pos + 1
                    break
        else:
            raise RuntimeError('Incomplete textual tool call')
        candidates.append((match.start(), end, name, text[start:end]))
    # Reuse the output guards' marker forms, without counting a brace call twice.
    for pattern in (_MARCATORE_CON_ARGOMENTI, _MARCATORE_DUE_PUNTI, _MARCATORE_NUDO,
                    _MARCATORE_NUDO_INTERO):
        for match in pattern.finditer(text):
            name = match.groupdict().get('nome') or match[1]
            if any(a <= match.start() < b or match.start() <= a < match.end()
                   for a, b, _, _ in candidates):
                continue
            if name not in definitions:
                raise RuntimeError('Unavailable textual tool marker')
            token = match[0].strip()
            body = token[1:-1].strip()[len(name):].lstrip(' :')
            candidates.append((match.start(), match.end(), name, body))
    calls = []
    for _, _, name, body in sorted(candidates):
        if name not in definitions:
            raise RuntimeError('Unavailable textual tool call')
        try:
            properties = definitions[name].get('parameters', {}).get('properties', {})
            if body.startswith('{'):
                try:
                    args = json_object(body, 'textual tool call')
                except ValueError:
                    quoted = re.sub(r'([,{]\s*)([A-Za-z_]\w*)\s*:', r'\1"\2":', body)
                    try:
                        args = json_object(quoted, 'textual tool call')
                    except ValueError:
                        try:
                            args = ast.literal_eval(quoted)
                            if not isinstance(args, dict):
                                raise ValueError('Expected an argument object')
                        except (ValueError, SyntaxError):
                            raw = body[1:-1].strip()
                            if (len(properties) != 1 or next(iter(properties.values())).get('type') != 'string'
                                    or any(c in raw for c in '{}[],\"\'')
                                    or (':' in raw and not re.match(r'^[A-Za-z]:[\\/]', raw))):
                                raise ValueError('Ambiguous bare tool argument')
                            args = {next(iter(properties)): raw}
            else:
                expression = ast.parse('f' + (body if body.startswith('(') else '(' + body + ')'), mode='eval').body
                if not isinstance(expression, ast.Call) or any(k.arg is None for k in expression.keywords):
                    raise ValueError('Expected literal keyword arguments')
                args = {k.arg: ast.literal_eval(k.value) for k in expression.keywords}
                if len(args) != len(expression.keywords):
                    raise ValueError('Duplicate tool arguments')
                if expression.args:
                    if args or len(expression.args) != 1 or len(properties) != 1:
                        raise ValueError('Ambiguous positional tool arguments')
                    args = {next(iter(properties)): ast.literal_eval(expression.args[0])}
            calls.append({'id': 'text_' + uuid.uuid4().hex, 'type': 'function',
                          'function': {'name': name, 'arguments': json.dumps(args, ensure_ascii=False)}})
        except (ValueError, SyntaxError, TypeError) as exc:
            raise RuntimeError('Unusable textual tool arguments') from exc
    if not calls and (re.search(r'\bcall\s*:', text, re.I) or re.search(r'<\|?/?tool_call\|?>', text, re.I)):
        raise RuntimeError('Unusable textual tool protocol')
    return calls

# Tool call scritte come TESTO nella forma `call:nome{...}`, anche una in fila
# all'altra. Viste il 12/08 sul banco dei tempi col motore a gusci:
#   call:document_find{query: "gas"}call:document_find{query: "luce"}
# arrivava all'utente come se fosse la risposta. `ripulisci` non le prendeva:
# guarda i marcatori in <...>, e `_TOOL_INVOCATION` vuole le parentesi tonde.
# ⚠️ Il prefisso `call:` e' OPZIONALE dal 03/09: misurato sul banco dei dati
# catastali, il modello ha consegnato all'utente
#   cerca_conversazioni{testo:<|"|>particella<|"|>}
# cioe' il NOME NUDO piu' le graffe, coi delimitatori del chat template
# dentro. Senza `call:` la regex non lo prendeva. Il nome deve combaciare con
# uno strumento REGISTRATO, o «bagno{80x120}» diventerebbe protocollo.
_CALL_TESTUALE = re.compile(
    r"(?:call\s*:\s*)?(?P<nome>[A-Za-z_][\w.-]*)\s*\{[^{}]*\}",
    re.IGNORECASE,
)
_MARCATORE_CON_ARGOMENTI = re.compile(
    r"[\[<](?P<nome>[a-z][a-z0-9_]{2,40})\s+"
    r"(?=[^\]\n>]*=)[^\]\n>]*[\]>]",
    re.IGNORECASE,
)

# Stessa cosa ma con i DUE PUNTI invece dell'`=`, ed eventualmente su più righe:
#   [daimon_archiviatore: {richiesta: "L'utente ha detto 'Fatto'"}]
# Visto il 18/08 quando la rete di riserva delle briciole rifà il turno senza
# strumenti: il modello detta la chiamata invece di farla, e senza `=` il regex
# sopra non la prendeva. A priorita' 900 i marcatori VERI sono gia' stati
# consumati dai loro hook (25-50), quindi quel che resta e' protocollo sfuggito.
_MARCATORE_DUE_PUNTI = re.compile(
    r"[\[<](?P<nome>[a-z][a-z0-9_]{2,40})\s*:\s*[^\]>]*[\]>]",
    re.IGNORECASE | re.DOTALL,
)

# Etichetta di piu' parole TUTTE MAIUSCOLE, sempre coi due punti:
#   [VERIFICATO CON GOOGLE: Marco Ferrante "..." libro]
# Collaudo 26/09 (c5_g3): apriva la risposta, e il regex sopra non la prendeva
# perche' il nome non ammette spazi. Solo maiuscole, di proposito: «[vedi sotto:
# ...]» scritto da una persona resta testo.
_ETICHETTA_MAIUSCOLA = re.compile(
    r"\[(?P<nome>[A-Z][A-Z_]{2,}(?:\s+[A-Z_]+){1,4})\s*:[^\]\n]*\]"
)

_NON_HO_CAPITO = "Scusa, non ho afferrato a cosa ti riferisci: me lo ridici?"


def _nomi_l1(ctx: UserContext) -> set[str]:
    """Nomi degli strumenti che L1 puo' chiamare, presi dagli hook `l1_tools`.

    Non stanno nel registry dei `ToolSpec`: sono callable passati ad Agno, e
    `cerca_conversazioni` — quello visto uscire il 03/09 — e' uno di quelli.

    ⚠️ Serve il `ctx` VERO: gli hook lo dereferenziano (scope, access) e con
    `None` falliscono tutti in silenzio, lasciando la lista vuota e la guardia
    cieca. Si chiama solo quando c'e' gia' un `nome{...}` da giudicare, cosi'
    il costo resta sui casi rari.
    """
    from kairos.core import registries

    try:
        return {
            getattr(f, "__name__", "")
            for f in (registries.run_hooks("l1_tools", [], ctx) or [])
        } - {""}
    except Exception:            # un hook rotto non deve zittire la guardia
        return set()


def _marcatore_orfano(outbound: OutboundMessage, ctx: UserContext) -> OutboundMessage:
    testo = outbound.text or ""

    def _togli_marcatore(m: re.Match[str]) -> str:
        nome = m.group("nome")
        if nome.lower() in ("archivia", "spesa"):
            return m.group(0)
        logger.warning("tool scritto come testo dal modello: %s", nome)
        return ""

    senza_marker = _MARCATORE_CON_ARGOMENTI.sub(_togli_marcatore, testo)
    senza_marker = _MARCATORE_DUE_PUNTI.sub(_togli_marcatore, senza_marker)
    senza_marker = _ETICHETTA_MAIUSCOLA.sub(_togli_marcatore, senza_marker)
    def _togli_call(m: re.Match[str]) -> str:
        """Toglie `nome{...}` solo se `nome` e' uno strumento REGISTRATO.

        ⚠️ Senza questo controllo la regex mangerebbe qualunque testo con le
        graffe — «bagno{80x120}», una formula, un frammento di codice. Il
        prefisso `call:` invece basta da solo: nessuno lo scrive per caso.
        """
        if m.group(0).lower().lstrip().startswith("call"):
            return ""
        from kairos.core import registries

        nome = (m.group("nome") or "").lower()
        noti = {t.name.lower() for t in registries.get_tools_for_access("admin")}
        noti |= {n.lower() for n in _nomi_l1(ctx)}
        if nome not in noti:
            return m.group(0)
        logger.warning("tool scritto come testo dal modello: %s", nome)
        return ""

    senza_call = _CALL_TESTUALE.sub(_togli_call, senza_marker).strip()
    senza_nudi = "" if _MARCATORE_NUDO_INTERO.match(senza_call) else (
        _MARCATORE_NUDO.sub("", senza_call).strip())
    if senza_nudi != testo.strip():
        # Se toglierle non lascia niente, il modello non ha risposto: ha solo
        # dettato il protocollo. Meglio dirlo che consegnare una riga vuota.
        outbound.text = senza_nudi or _NON_HO_CAPITO
        return outbound
    return outbound


register_hook("transform_output", _marcatore_orfano, priority=900)


# ── I marcatori del motore a gusci non arrivano MAI all'utente ─────────────
# Il Guscio C delega e si coordina scrivendo RIGHE: `PASSO A <daimon>:`,
# `RIASSUNTO:`, `ALTRO DISCORSO:`, `CHIEDO:`, `DISCORSO:`, `RIPESCA:`. Il motore
# le consuma. Quando non ci riesce — forma storta, percorso di ripresa, marcatore
# emesso dove non era atteso — la riga esce e l'utente si prende il protocollo.
#
# Misurato tre volte in tre giorni, e chiuso tre volte in tre punti diversi:
# nella ripresa (02/09), sulla forma `PASSO AL` (02/09, 21 turni persi in
# produzione), e di nuovo in un turno normale il 03/09 (`ALTRO DISCORSO: numero
# di particella` consegnato all'utente). Chiuderlo caso per caso non basta:
# questa e' la rete finale, e sta a valle di tutto.
#
# ⚠️ Toglie SOLO righe intere che iniziano col marcatore: una frase che contiene
# «passo all'archiviatore» in mezzo al discorso e' italiano, non protocollo.
# ⚠️ Se dopo la pulizia non resta niente, l'utente non deve ricevere il vuoto:
# si degrada sulla frase onesta, come fa `_marcatore_orfano`.
_RIGHE_DI_PROTOCOLLO = re.compile(
    r"^\s*(?:"
    r"PASSO\s+A\s+(?:RISPONDERE\s+IO|NESSUNO)\b[^:\n]*$"
    r"|PASSO\s+(?:ALL['’]|ALLE|ALLA|AGLI|AL|AI|A)\s*(?:[^:\n]+)?:"
    r"|RIASSUNTO:"
    r"|ALTRO\s+DISCORSO:"
    r"|CHIEDO:"
    r"|DISCORSO\b[^:\n]*:"
    r"|RIPESCA:"
    r"|(?-i:HANDOFF)(?:\s+TO)?\s+[^:\n]+:"
    r"|(?-i:SUMMARY|ASK|THREAD|NEW\s+THREAD|OTHER\s+THREAD|RECALL):"
    r"|(?-i:OUTCOME|SIGNAL|HYPOTHESIS|DEDALO_TASK|ANSWER|GOAL|WHEN\s+DONE|INSTRUCTIONS):"
    # 17/10 (arena, GAIA 20): il contributo di un daimon senza strumenti arrivava all'utente cosi' com'era,
    # «[navigatore] [nessuno strumento usato: il lavoro descritto qui NON e' stato fatto]»
    r"|\[[\w\-]+\]\s*\[(?:nessuno\s+strumento|no\s+tool)"
    r").*$",
    re.IGNORECASE | re.MULTILINE,
)

# Narrazione di servizio, indipendente dal nome del daimon: solo una riga
# autonoma fra quadre. Citazioni, link e blocchi di codice restano contenuto.
_NARRAZIONE_L1 = re.compile(
    r"(?P<codice>^ {0,3}(?P<recinto>`{3,}|~{3,})[^\n]*\n"
    r"(?s:.*?)(?:^ {0,3}(?P=recinto)[ \t]*$|\Z))"
    r"|^ {0,3}\[(?:chiamo|consulto|interrogo)\s+[^\]\n]+\][ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)


def _senza_righe_di_protocollo(outbound: OutboundMessage, ctx: UserContext) -> OutboundMessage:
    """Rete finale: nessuna riga di protocollo del motore raggiunge l'utente."""
    testo = outbound.text or ""
    if not testo:
        return outbound
    pulito = _NARRAZIONE_L1.sub(
        lambda m: m.group("codice") or "", testo,
    )
    pulito = _RIGHE_DI_PROTOCOLLO.sub("", pulito).strip()
    if pulito == testo.strip():
        return outbound
    logger.warning("riga di protocollo intercettata in uscita: %r", testo[:120])
    outbound.text = pulito or (_LAVORO_NON_FATTO if ("[nessuno strumento" in testo or "[no tool" in testo) else _NON_HO_CAPITO)
    return outbound


_LAVORO_NON_FATTO = 'I could not do it: the required tool did not produce a result.'


# priorita' 950: dopo `_marcatore_orfano` (900) e dopo qualunque hook che
# consuma un marcatore vero. Quel che resta qui e' protocollo sfuggito.
register_hook("transform_output", _senza_righe_di_protocollo, priority=950)
