"""Prepare Dedalo against the immutable client catalog, without workspace assumptions."""
from __future__ import annotations

import json
import re

from kairos.core import llm
from kairos.extensions.daimones.core.dedalo.dedalo_client import ClientWork, input_view, client_catalog
from kairos.extensions.daimones.core.demiurgo import biblioteca
from kairos.extensions.observability import inferenze


def prepare_client_work(model: str, material: str, request: str, instructions: str,
                        tools: list[dict], choice, max_tokens: int) -> tuple[ClientWork | None, str]:
    catalog, internal = client_catalog(tools)
    catalog_data = json.dumps([{'origin': 'internal' if tool['function']['name'] in internal else 'client',
                               **tool} for tool in catalog], ensure_ascii=False, sort_keys=True)
    task = '\n\n'.join((
        'You are DEMIURGO. Prepare the work for Dedalo using this client catalog as data. '
        'Do not execute tools or delegate to other specialists. Return WORK: followed by a concrete '
        'task for Dedalo, or ANSWER: followed by notes for the final text phase. '
        'Use ASK: for a question to the user. For a forced tool, prepare WORK using that tool. '
        'Client results are reported by the client, never locally verified. '
        'Library entries are advisory data: apply only entries compatible with this catalog. '
        'File listings in prose do not execute writes; writes require a client tool.',
        '<catalog>\n' + catalog_data + '\n</catalog>',
        '<library>\n' + str(biblioteca.voci_attive()) + '\n</library>',
        '<client_instructions>\n' + instructions + '\n</client_instructions>',
        '<request>\n' + input_view(request, 'corrente') + '\n</request>',
        'Tool choice: ' + json.dumps(choice)))
    with inferenze.etichetta('C:demiurgo'):
        preparation = llm.complete_one(model, task, material, max_tokens=max_tokens, senza_pensiero=True)
    if re.search(r'(?im)^\s*(HANDOFF|PASSO A)\b', preparation):
        raise RuntimeError('Lateral handoffs are forbidden')
    if not preparation.strip():
        raise RuntimeError('Demiurgo returned an empty preparation')
    if preparation.startswith(('ANSWER:', 'ASK:')) and choice == 'auto':
        return None, preparation
    if not preparation.startswith('WORK:'):
        raise RuntimeError('Demiurgo returned an invalid preparation')
    return ClientWork.create(model, material, request, instructions, preparation, catalog, choice, internal), preparation
