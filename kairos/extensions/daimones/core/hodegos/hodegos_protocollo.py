"""Riprende una risposta di sola parola interrotta da strumenti vietati (R14)."""
from __future__ import annotations

import logging
from contextvars import ContextVar
from typing import Any

from agno.models.message import Message

from kairos.core import client_tools, gusci
from kairos.core.context import STOP_RIFIUTI_RIPETUTI, STRUMENTO_VIETATO

logger = logging.getLogger('kairos.hodegos')

# Diagnosi dell'ultima chiamata anche nella cascata senza CTX_TURNO.
ERRORE_STRUMENTI: ContextVar[str] = ContextVar('errore_strumenti_chiamata', default='')


def _errore(causa: str) -> RuntimeError:
    """Conserva una causa senza contenuti del modello, limitata al turno corrente."""
    testo = f'strumenti vietati: {causa}'
    ERRORE_STRUMENTI.set(testo)
    ctx = gusci.CTX_TURNO.get()
    if ctx is not None:
        ctx.extra['errore_protocollo_strumenti'] = testo
    return RuntimeError(f'{testo}: unavailable')


def rispondi_a_strumenti_vietati(agent: Any, result: Any, **kwargs: Any) -> Any:
    """Conserva i rifiuti Agno, completa solo le risposte mancanti e riprova una volta."""
    from kairos.core.llm import prosegui_agno

    # Il proprietario e' gia' deciso dal rifiuto: prima di C il controllo
    # torna subito al motore, come prima del recupero della D finale.
    if gusci.D_PRIMA_DI_C.get() and gusci.RIMANDI.get():
        return result

    corsa = list(getattr(result, 'messages', None) or [])
    indice = len(corsa) - 1
    while indice >= 0 and corsa[indice].role == 'tool':
        indice -= 1
    ultimo = corsa[indice] if indice >= 0 else None
    if ultimo is None or ultimo.role != 'assistant' or not ultimo.tool_calls:
        raise _errore('recupero impossibile, manca la chiamata assistant')
    chiamate = ultimo.tool_calls
    ids = [c.get('id') for c in chiamate]
    risposte = [m.tool_call_id for m in corsa[indice + 1:]]
    if (not all(ids) or len(set(ids)) != len(ids)
            or len(set(risposte)) != len(risposte)
            or any(r not in ids for r in risposte)):
        raise _errore('recupero impossibile, identificativi tool incoerenti')
    if client_tools.active() is not None and any(
        m.role == 'tool' and m.stop_after_tool_call
        and str(m.content).endswith(STOP_RIFIUTI_RIPETUTI) for m in corsa[indice + 1:]
    ):
        # The bridge refusal guard is exhausted: a free resume would reopen the
        # same loop. Only the schema-constrained resume can still give the answer
        # (5060, 11/12: D ended in refusal twice).
        from dataclasses import replace

        seguito = _prosegui_vincolata(prosegui_agno, agent, corsa, **kwargs)
        if _risposta_utile(seguito):
            return seguito
        return replace(result, content='', model_provider_data={
            **(result.model_provider_data or {}), 'finish_reason': 'refusal',
        })
    logger.warning('strumenti richiesti con tool_choice=none, riprendo dopo il rifiuto')
    for chiamata in chiamate:
        if chiamata['id'] not in risposte:
            corsa.append(Message(role='tool', tool_call_id=chiamata['id'], content=STRUMENTO_VIETATO))
    seguito = _prosegui_vincolata(prosegui_agno, agent, corsa, **kwargs)
    if 'error' in str(getattr(seguito, 'status', '')).lower():
        raise RuntimeError('ripresa Agno in errore: unavailable')
    provider_data = getattr(seguito, 'model_provider_data', None) or {}
    messaggi = getattr(seguito, 'messages', None) or []
    ultimo_assistant = next((m for m in reversed(messaggi) if m.role == 'assistant'), None)
    if (provider_data.get('finish_reason') == 'tool_calls'
            or (ultimo_assistant is not None and ultimo_assistant.tool_calls)):
        raise _errore('the model still requests forbidden tools after recovery')
    return seguito


# LM Studio ignores tool_choice="none" but enforces response_format (probe on the
# 5060, 11/12): the resume after forbidden tools is constrained to a bare answer.
_SCHEMA_RISPOSTA = {
    'type': 'object',
    'properties': {'answer': {'type': 'string'}},
    'required': ['answer'],
    'additionalProperties': False,
}


def _prosegui_vincolata(prosegui: Any, agent: Any, corsa: list[Any], **kwargs: Any) -> Any:
    """The single resume, constrained to the answer schema; the answer is unwrapped.

    A provider that ignores the schema answers in plain text, kept as it is.
    """
    from dataclasses import replace

    from kairos.extensions.daimones.core.hodegos import hodegos
    from kairos.extensions.tools.json_llm import json_object

    segno = hodegos.RESPONSE_SCHEMA.set(_SCHEMA_RISPOSTA)
    try:
        seguito = prosegui(agent, corsa, **kwargs)
    finally:
        hodegos.RESPONSE_SCHEMA.reset(segno)
    testo = getattr(seguito, 'content', None)
    if not isinstance(testo, str) or not testo.strip():
        return seguito
    try:
        risposta = json_object(testo, 'risposta_vincolata').get('answer')
    except (ValueError, AttributeError):
        return seguito
    return replace(seguito, content=risposta) if isinstance(risposta, str) else seguito


def _risposta_utile(seguito: Any) -> bool:
    """A resume that ended without errors or tool calls and with some text."""
    if 'error' in str(getattr(seguito, 'status', '')).lower():
        return False
    ultimo = next((m for m in reversed(getattr(seguito, 'messages', None) or []) if m.role == 'assistant'), None)
    return not (ultimo is not None and ultimo.tool_calls) and bool((getattr(seguito, 'content', None) or '').strip())
