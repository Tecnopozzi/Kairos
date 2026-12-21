"""Scatola nera delle API native: corpo sul filo, senza header o segnalibri KV."""
import json
import time
from typing import Any

import httpx

from kairos import config


def client_api(*, transport=None, client_class=httpx.Client) -> Any:
    """Osserva HTTP nello scope del turno usando la classe compatibile con l'SDK."""
    from kairos.extensions.observability import traccia_gusci

    def prima(request):
        # Dopo Outis (PII in privacy.motore.invoca): Cliduco toglie chiavi dal body.
        from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco
        _cliduco.gancio_httpx(request)
        request.extensions['kairos_inizio'] = time.monotonic()

    def dopo(response):
        request = response.request
        if not request.url.path.endswith(('/chat/completions', '/messages')):
            return
        if not config.SCATOLA_NERA and not response.is_error:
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

    hooks = {'request': [prima], 'response': [dopo]}
    return client_class(timeout=180, transport=transport, event_hooks=hooks)
