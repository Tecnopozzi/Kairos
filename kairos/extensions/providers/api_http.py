"""Scatola nera delle API native: corpo sul filo, senza header o segnalibri KV."""
import json
import time
from typing import Any

import httpx

from kairos import config


def _drop_malformed_usage(response: Any, body: Any) -> None:
    """Hide a malformed `usage` from the SDK and agno, which fail the whole call on it."""
    from kairos.extensions.observability import inferenze

    if not isinstance(body, dict) or inferenze.usage_is_sound(body.get('usage')):
        return
    inferenze.logger.warning('Malformed provider usage removed from the response: %.200r', body['usage'])
    clean = {key: value for key, value in body.items() if key != 'usage'}
    # httpx has no public way to replace a body from a response hook.
    response._content = json.dumps(clean).encode()


def _keep_conversation(request: Any, body: Any) -> None:
    """Keep the last exchange, so the Ciclope continues it instead of rebuilding the phase (R6b).

    Ids that are not OpenAI's (`toolu_…`) take the number Agno gives them on the next call
    (`reformat_tool_call_ids`): the messages of the request already carry theirs.
    """
    from kairos.core import gusci

    # Protected mode sends placeholders that are numbered per call: a continuation would mix them up.
    if config.livello_sicurezza() == 'protetto' or not request.url.path.endswith('/chat/completions'):
        return
    try:
        messages = json.loads(request.content)['messages']
        reply = body['choices'][0]['message']
        kept = {key: reply[key] for key in ('tool_calls', 'reasoning_details') if reply.get(key)}
        numbered = 0
        for message in messages:
            for call in message.get('tool_calls') or []:
                numbered += call['id'] == f'call_{numbered:035x}'
        calls = []
        for call in kept.get('tool_calls', []):
            if not call['id'].startswith('call_') or len(call['id']) > 40:
                call = {**call, 'id': f'call_{numbered:035x}'}
                numbered += 1
            calls.append(call)
        if calls:
            kept['tool_calls'] = calls
        gusci.ULTIMA_RICHIESTA_MODELLO.set(
            [*messages, {'role': 'assistant', 'content': reply.get('content') or '', **kept}])
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        pass  # A malformed reply is reported by the SDK, not by the transport.


def client_api(*, transport=None, client_class=httpx.Client) -> Any:
    """HTTP client observed in the scope of the turn.

    `client_class` must suit the SDK. An SDK's own `DefaultHttpxClient` keeps the timeout,
    redirects and pool limits that SDK uses without us; plain `httpx.Client` waits 180 s.
    """
    from kairos.extensions.observability import inferenze, traccia_gusci

    def prima(request):
        # Dopo Outis (PII in privacy.motore.invoca): Cliduco toglie chiavi dal body.
        from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco
        _cliduco.gancio_httpx(request)
        request.extensions['kairos_inizio'] = time.monotonic()

    def dopo(response):
        request = response.request
        if not request.url.path.endswith(('/chat/completions', '/messages')):
            return
        if response.has_redirect_location:  # A hop, not a model answer.
            return
        if not config.SCATOLA_NERA and not response.is_error:
            # Usage for the client always; a stream is left unread so the caller keeps streaming.
            if 'text/event-stream' not in response.headers.get('content-type', ''):
                response.read()
                try:
                    body = response.json()
                except ValueError:
                    return
                _keep_conversation(request, body)
                inferenze.record_response_usage(body)
                _drop_malformed_usage(response, body)
            return
        response.read()
        try:
            body = response.json()
        except ValueError:
            body = response.text
        identity = traccia_gusci.identita_turno()
        if response.is_error and identity:
            from kairos.extensions.observability import execution_trace
            error = body.get('error', {}) if isinstance(body, dict) else {}
            error = error if isinstance(error, dict) else {}
            code = error.get('code') or error.get('type') or 'errore_api'
            param = error.get('param') or ''
            summary = f'HTTP {response.status_code}: {code}'
            if param:
                summary += f' (param={param})'
            execution_trace.append_event(
                int(identity[2]), kind='error', actor=f'api:{request.url.host}',
                summary=summary,
                payload={'status': response.status_code, 'code': code, 'param': param},
            )
        traccia_gusci.registra_richiesta(
            json.loads(request.content), body,
            url=str(request.url.copy_with(query=None)),
            ms=(time.monotonic() - request.extensions['kairos_inizio']) * 1000,
            raw_richiesta=request.content,
        )

        if not response.is_error:
            _keep_conversation(request, body)
            _drop_malformed_usage(response, body)

    hooks = {'request': [prima], 'response': [dopo]}
    options: dict[str, Any] = {'timeout': 180} if client_class is httpx.Client else {}
    if transport is not None:
        options['transport'] = transport
    return client_class(event_hooks=hooks, **options)
