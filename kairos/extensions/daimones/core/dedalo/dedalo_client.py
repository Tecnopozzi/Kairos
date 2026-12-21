"""Dedalo's client-workspace profile: explicit tools and client-reported evidence only."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any

from kairos.core import context, ingresso, llm
from kairos.core.daimon import ResumableToolLoop, TETTO_RISULTATO_NUDO
from kairos.extensions.observability import inferenze

_READER = {'type': 'function', 'function': {
    'name': 'read_request',
    'description': 'Read exact pages from a large request or a raw client result in this turn. No filesystem access.',
    'parameters': {'type': 'object', 'properties': {
        'document': {'type': 'string'}, 'start': {'type': 'integer', 'minimum': 0},
        'characters': {'type': 'integer', 'minimum': 1, 'maximum': 4000}},
        'required': ['document'], 'additionalProperties': False}}}


def input_view(text: str, document: str, reader: str = 'read_request', *, limit: int | None = None) -> str:
    if (limit is None and not ingresso.voluminoso(text)) or (limit is not None and len(text) <= limit):
        return text
    portion = 2000 if limit is None else min(2000, max(0, (limit - 512) // 12))
    return json.dumps({'document': document, 'characters': len(text),
        'notice': f'Truncated view; original recoverable with {reader}(document={document!r}, start=0, characters=4000)',
        'head': text[:portion], 'tail': text[-portion:] if portion else ''}, ensure_ascii=False)


def client_catalog(tools: list[dict]):
    return context.explicit_tool_catalog(tools, [_READER])


@dataclass
class ClientWork:
    loop: ResumableToolLoop
    documents: dict[str, str] = field(default_factory=dict)
    pages: int = 0

    @classmethod
    def create(cls, model: str, material: str, request: str, instructions: str,
               preparation: str, catalog: list[dict], choice: Any, internal: dict[str, str]) -> 'ClientWork':
        from agno.models.message import Message

        reader = next(iter(internal))
        task = '\n\n'.join((
            'You are DEDALO, the craftsman. Work on the client workspace using the explicit catalog. '
            'Client tools execute only in the client. Their outputs are reported by the client, '
            'never locally verified facts. Do not infer capabilities from tool names. '
            'No local filesystem, implicit tools, automatic tests, rollback or lateral handoffs. '
            'Call tools for actions; prose is not execution. Ask a question or return the result when done.',
            '<client_instructions>\n' + instructions + '\n</client_instructions>',
            '<preparation>\n' + preparation + '\n</preparation>',
            '<request>\n' + input_view(request, 'corrente', reader) + '\n</request>',
            f'Internal reader model name: {reader}. All other tools originate in the client.'))
        # Use the same shell conversion as the ordinary engine, then freeze these bytes.
        transport = llm.build_model(model)
        system, shells = llm.gusci_in_messaggi(transport, material)
        messages = [Message(role='system', content=system), *(shells or []), Message(role='user', content=task)]
        return cls(ResumableToolLoop([m.model_dump(exclude_none=True) for m in messages],
            catalog, internal, tool_choice=choice), {'corrente': request})

    def read(self, name: str, args: dict) -> str:
        if name != 'read_request':
            raise RuntimeError('Internal tool is not allowed')
        self.pages += 1
        if self.pages > 64:
            raise RuntimeError('Turn input page quota reached')
        document = args['document']
        if document not in self.documents:
            return json.dumps({'error': 'Document is not available in this turn'})
        text = self.documents[document]
        start = args.get('start', 0)
        end = min(len(text), start + min(args.get('characters', 4000), 4000, max(1, (TETTO_RISULTATO_NUDO - 512) // 6)))
        return json.dumps({'document': document, 'start': start, 'fine': end,
                           'totale': len(text), 'testo': text[start:end]}, ensure_ascii=False)

    def advance(self, model: str, result: str | None, max_tokens: int, *, requested_calls: list[dict] | None = None):
        if result is not None:
            call = self.loop.pending
            document = call['id']
            self.documents[document] = result
            reader = next(iter(self.loop.internal))
            provenance = '[reported by the client; not locally verified]\n'
            result = provenance + input_view(result, document, reader, limit=TETTO_RISULTATO_NUDO - len(provenance))
        output = self.loop.advance(model, self.read, result=result, max_tokens=max_tokens,
                                   judge=self.judge, requested_calls=requested_calls)
        if isinstance(output, str):
            for alias in self.loop.internal:
                if alias != self.loop.internal[alias]:
                    output = output.replace(alias, '[internal reader]')
            if not any(h['strumento'].startswith('client:') for h in self.loop.spent['history']):
                output = '[No client tool result: no client-side action has executed.]\n' + output
            output = '[External evidence is reported by the client; not locally verified.]\n' + output
        return output

    def judge(self, messages: list[dict], tools: list[dict]):
        """Use Ciclope's judgment in the worker's tail, without name/output heuristics."""
        from agno.models.message import Message
        from kairos.core.ciclo import Verdetto, USCITE
        from kairos.extensions.daimones.core.ciclope.ciclope import _SYSTEM_IN_CODA
        from kairos.extensions.tools.json_llm import json_object
        from kairos.extensions.daimones.core.hodegos.hodegos_catene import exclusive_model

        model = llm.con_pensiero(llm.build_model(exclusive_model()), False)
        model = llm._preserve_finish_reason(model)
        # The pending call has not executed: judge the completed prefix only.
        prefix = copy.deepcopy(messages)
        prompt = _SYSTEM_IN_CODA + '\nAll external evidence is reported by the client, never certified locally.'
        if not prefix or prefix[-1]['role'] != 'tool':
            raise RuntimeError('No completed tool result for the judge')
        prefix[-1]['content'] += '\n\n' + prompt
        with inferenze.etichetta('ciclope'), llm.gpu_slot(model):
            reply = model.invoke(messages=[Message(**m) for m in prefix],
                assistant_message=Message(role='assistant'), tools=tools, tool_choice='none')
        verdict = json_object(reply.content or '', 'ciclope client tools')
        if verdict.get('outcome') not in USCITE or reply.tool_calls:
            raise RuntimeError('Invalid tool-loop judgment')
        return Verdetto(verdict['outcome'], verdict.get('reason', ''))
