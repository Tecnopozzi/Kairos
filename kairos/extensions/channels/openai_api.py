"""Dedicated OpenAI-compatible channel with RAM-only tool continuations and no personal memory."""
from __future__ import annotations

import asyncio
import copy
from contextvars import Context
import hashlib
import hmac
import json
import logging
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from kairos import config
from kairos.core import annullo, gusci, ingresso, llm, perimetro
from kairos.core.registries import register_channel
from kairos.core.router_engine import (
    Turno, ResumableTurn, advance_resumable_turn, _peso_json, esegui_turno, misure_tetto, storia_nel_tetto)
from kairos.core.daimon import ToolPause
from kairos.extensions.channels import openai_aider, openai_bookmark, openai_engine
from kairos.extensions.channels.openai_tools import canonical, validate_tools, normalize_messages, retained_bytes
from kairos.core.schemas import UserContext
from kairos.extensions.daimones.core.hodegos import hodegos_catene
from kairos.extensions.observability import inferenze, traccia_gusci

logger = logging.getLogger("kairos.openai_api")
KEEPALIVE_SECONDS = 10.0
_POLL_SECONDS = 0.05
PAUSE_TTL_SECONDS = 15 * 60
MAX_PENDING_TURNS = 128
MAX_RETAINED_BYTES = 64 * 1024 * 1024
_UNLISTED_CAP = 128  # one-token calls kept for a next turn that has not arrived
_now = time.monotonic
_SYSTEM = "Text conversation. The current task follows the supplied material."
_TASK = "Answer the user's request using the conversation. Return only the answer."


def served_models() -> list[str]:
    """The LocalRouter catalog cache (no model is loaded) plus the declared KAIROS_SERVE_MODELS ids."""
    from kairos.extensions.daimones.core.hodegos import hodegos

    return sorted({f"localrouter:{model.id}" for server in config.localrouter_servers()
                   for model in hodegos.catalogo("localrouter", server=server)
                   if model.id.casefold() != "kairos"} | set(config.OPENAI_SERVE_MODELS))


def check_served_models(ids: tuple[str, ...] | list[str]) -> None:
    """Raise ValueError when a declared id cannot be routed, or when every call to it would be refused."""
    if not ids:
        return
    from kairos.core import placeholders, registries
    from kairos.extensions.channels.openai_engine import _ensure_extensions

    _ensure_extensions()  # providers register during discovery, which the endpoint otherwise runs lazily
    # Local models are served from the LocalRouter catalog: only cloud providers are declared.
    cloud = sorted(set(registries.provider_prefixes()) - llm._PROVIDER_LOCALI)
    bad = []
    for mid in ids:
        prefix, name = config.resolve_model_provider(mid)
        if (any(c.isspace() for c in mid) or prefix not in cloud or not mid.startswith(prefix + ':')
                or not name or name.rsplit(':', 1)[-1].casefold() == 'kairos'):
            bad.append(mid)
    if bad:
        raise ValueError(f"cannot serve {', '.join(map(repr, bad))}: a served model id is "
                         f"<provider>:<model> without spaces, e.g. openrouter:vendor/model, with provider one of "
                         f"{', '.join(cloud)} (LocalRouter models come from its catalog)")
    level = config.livello_sicurezza()
    if level == 'blindato':
        raise ValueError('KAIROS_SICUREZZA=blindato refuses every cloud model: set KAIROS_SICUREZZA=aperto '
                         'to serve ' + ', '.join(ids))
    if level == 'protetto' and not registries.component('pii_locale', placeholders).disponibile():
        raise ValueError('KAIROS_SICUREZZA=protetto needs a PII filter and none is installed, so every call to '
                         + ', '.join(ids) + ' would fail: set KAIROS_SICUREZZA=aperto')


def _error(message: str, code: str, status: int, *, story: list | None = None) -> JSONResponse:
    body: dict[str, Any] = {"error": {"message": message,
        "type": "server_error" if status >= 500 else "invalid_request_error", "code": code}}
    if story is not None:
        body["kairos"] = {"story": story, "partial": not bool(story)}
    return JSONResponse(body, status_code=status)


def _engine_error(exc: EngineFailure) -> JSONResponse:
    # Trace events can carry raw backend errors and internal names: the client gets only their shape.
    story = [{k: e[k] for k in ('tipo', 'fase', 'finish_reason') if k in e} for e in exc.story]
    return _error(str(exc), 'engine_failure', 500, story=story)


def _exchange_shell(exchange: list[dict[str, Any]]) -> str:
    """A closed exchange that starts with the bytes its question had as the request shell.

    The model server already holds those bytes, so the next turn recomputes from the answer on.
    The question stays JSON when plain text would lose something or split the shell.
    """
    question = exchange[0]
    text = question['content']
    if (question.keys() != {'role', 'content'} or question['role'] != 'user' or not isinstance(text, str)
            # The line breaks around a shell complete a marker that sits at either end of the text.
            or not text.strip() or llm.SEPARATORE_GUSCI in f'\n{text}\n'):
        return json.dumps(exchange, ensure_ascii=False)
    rest = exchange[1:]
    return text + ('\n' + json.dumps(rest, ensure_ascii=False) if rest else '')


def _history(messages: list[dict[str, Any]]) -> str:
    """One exchange per shell; preserve already rendered shells on the append path."""
    blocks: list[str] = []
    exchange: list[dict[str, Any]] = []
    for message in messages:
        if message['role'] in {'system', 'developer'}:
            continue
        if message['role'] == 'user' and exchange:
            blocks.append(_exchange_shell(exchange))
            exchange = []
        exchange.append(message)
    if exchange:
        blocks.append(_exchange_shell(exchange))
    return llm.SEPARATORE_GUSCI.join(blocks)


@dataclass
class Conversation:
    messages: list[dict[str, Any]] = field(default_factory=list)
    history: str = ""
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    users: int = 0
    paused: bool = False
    terminal_contract: dict[str, Any] = field(default_factory=dict)


@dataclass
class Turn:
    body: dict[str, Any]
    scope: str = field(default_factory=lambda: 'openai:' + uuid.uuid4().hex)
    cancelled: threading.Event = field(default_factory=threading.Event)

    execution: ResumableTurn | None = None
    resume_result: str | None = None
    story: list = field(default_factory=list)
    bookmark: openai_bookmark.NextTurnBookmark | None = None

    def stop(self) -> None:
        self.cancelled.set()
        annullo.ferma(self.scope)


def _from_upstream(exc: BaseException) -> bool:
    import anthropic
    import httpx
    import openai
    from agno.exceptions import ModelProviderError
    from kairos.core.router_engine import TurnoInterrotto
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, (llm.ProviderError, ModelProviderError, httpx.HTTPError, openai.APIError, anthropic.APIError)):
            return True
        # TurnoInterrotto carries the executor's exception; a re-raise keeps the original in the chain.
        exc = exc.causa if isinstance(exc, TurnoInterrotto) else (exc.__cause__ or exc.__context__)
    return False


def _engine_written(exc: BaseException) -> bool:
    from kairos.core.router_engine import TurnoInterrotto
    while isinstance(exc, TurnoInterrotto):
        exc = exc.causa
    return type(exc) is RuntimeError


class EngineFailure(Exception):
    def __init__(self, error: str | BaseException, story: list[dict[str, Any]]) -> None:
        if isinstance(error, BaseException):
            if _from_upstream(error):
                # Backend text can carry hosts, paths and keys: it stays in the log.
                logger.error('Upstream model error: %s', error)
                error = 'Upstream model error'
            elif _engine_written(error):
                # The engine and the core raise bare RuntimeError with their own fixed words for the client.
                # shortcut: a library raising bare RuntimeError with host detail would pass, upgrade to a marker class.
                error = str(error) or type(error).__name__
            else:
                # Any other exception (OSError, KeyError, ...) can carry host paths: the detail stays in the log.
                logger.error('Engine failure: %s', error, exc_info=error)
                error = 'Internal engine error'
        super().__init__(error)
        self.story = story


def _run_turn(turn: Turn, conversation: Conversation) -> tuple[Any, dict[str, Any]]:
    """Enter the engine directly: no pipeline, hooks, wiki, sessions or learning."""
    if turn.execution is not None or (turn.body.get("tools") and turn.body.get("tool_choice", "auto") != "none"):
        if config.OPENAI_MOTORE == 'intero':
            messages = turn.body['messages']
            history = (conversation.history if messages[:-1] == conversation.messages
                       else _history([m for m in messages[:-1] if m['role'] != 'tool' and not m.get('tool_calls')]))
            return openai_engine.advance(turn, history, EngineFailure,
                                         terminal_cache=conversation.terminal_contract)
        return _run_tool_turn(turn, conversation)
    body = turn.body
    messages = body['messages']
    if (config.OPENAI_SENZA_STRUMENTI == 'dedalo' and not body.get('tools')
            and (aider := openai_aider.parse(messages)) is not None):
        return openai_aider.run(turn, aider, _history, EngineFailure)
    history = (conversation.history if messages[:-1] == conversation.messages
               else _history(messages[:-1]))
    ctx = UserContext(user_id=turn.scope, channel='openai_api', memory_scope='', lang='',
                      extra={'memory_read_only': True, 'session_key': turn.scope},
                      perimetro=perimetro.Perimetro(domini=frozenset(), canale='openai_api'))
    llm.reset_no_model_signal()
    seed_token = llm.REQUEST_SEED.set(body.get('seed'))
    selected = hodegos_catene.REQUEST_MODEL.set(body['model'])
    context_token = gusci.CTX_TURNO.set(ctx)
    story: list[dict[str, Any]] = []
    limit = body.get('max_completion_tokens', body.get('max_tokens', 4096))
    try:
        with annullo.turno(turn.scope), perimetro.ambito(ctx.perimetro), \
                traccia_gusci.capture_story() as story, inferenze.capture_usage() as usage:
            def check_cancelled() -> None:
                if turn.cancelled.is_set():
                    raise annullo.TurnoAnnullato()
                annullo.controlla()

            sent: tuple[Any, Any] | None = None

            def execute(system: str, instruction: str, phase: str) -> str:
                nonlocal sent
                check_cancelled()
                if phase != 'D':
                    raise RuntimeError(f'Unsupported text-only engine phase: {phase}')
                # Explicit model selection also protects direct calls and translation retries.
                with inferenze.etichetta(phase):
                    answer = llm.complete_one(body['model'], instruction, system,
                        max_tokens=limit,
                        senza_pensiero=True)
                if openai_bookmark.wanted((usage['calls'] or [{}])[-1]):
                    # Set by the LocalRouter transport only: a cloud provider leaves nothing to repeat.
                    sent = (gusci.ULTIMA_RICHIESTA_HTTP.get(), gusci.ULTIMO_MODELLO_LOCALE.get())
                check_cancelled()
                if not answer.strip():
                    raise RuntimeError('Engine returned an empty answer')
                return answer

            check_cancelled()
            from kairos.extensions.daimones.core.hodegos import hodegos

            ceiling = hodegos.tetto_storia(body['model'])
            # Nothing follows the answer: reserve only what the HTTP guard adds to the body, plus
            # 512 tokens for the turn's facts and the JSON fields. A large max_tokens is a ceiling,
            # not a promise (the guard answers for the fit): it takes only what lies above the
            # fixed history ceiling.
            reserve = (None if ceiling is None else
                       min(limit + config.margine_contesto(ceiling) + 512,
                           max(ceiling - config.ROUTER_TETTO_TOKEN, 0) + config.ROUTER_RISERVA_TOKEN))
            extra = '\n\n'.join(m['content'] for m in messages if m['role'] in {'system', 'developer'})
            answer = esegui_turno(tetto_token=ceiling, riserva_token=reserve, guscio_a=_SYSTEM, contesto='', storia_recente=history,
                richiesta=messages[-1]['content'], prompt_empatico='', sovracontesto='',
                esecutore=execute, daimon_disponibili={}, salta_orientamento=True,
                coda_volatile='', cappello_c='', cappello_d='', carattere_d='',
                istruzione_finale=_TASK, compito_d_extra=extra, lang='en')
            check_cancelled()
            if not isinstance(answer, str) or not answer.strip():
                raise RuntimeError('Engine returned an empty answer')
            from kairos.extensions.hooks.model_artifacts import textual_tool_calls
            if textual_tool_calls(answer, body.get('tools') or []):
                raise RuntimeError('Textual tool call while tools are disabled')
            fatal = [event for event in story if event.get('nome') in {
                'router.d_senza_testo_ripiego_riassunto', 'router.orientamento_vuoto_ripiego'}]
            if fatal or llm.no_model_available():
                raise RuntimeError('Engine could not complete the turn')
            conversation.messages = messages + [{'role': 'assistant', 'content': answer}]
            block = _history([messages[-1], conversation.messages[-1]])
            conversation.history = llm.SEPARATORE_GUSCI.join(filter(None, (history, block)))
            if sent is not None and None not in sent:
                closed, limits = conversation.history, misure_tetto(ceiling, reserve)
                # The cut leaves room for the new question, unknown here: the last one stands for its size.
                fixed = f"{_SYSTEM}\n\n{ingresso.riduci(messages[-1]['content'])}"
                turn.bookmark = openai_bookmark.NextTurnBookmark(
                    *sent, _SYSTEM, lambda: storia_nel_tetto(
                        closed, fixed, _TASK + extra, limits, _peso_json(_SYSTEM), messages[-1]['content']),
                    conversation.messages)
            return answer, dict(usage)
    except Exception as exc:
        if turn.cancelled.is_set() or isinstance(exc, annullo.TurnoAnnullato):
            raise annullo.TurnoAnnullato() from exc
        raise EngineFailure(exc, story) from exc
    finally:
        gusci.CTX_TURNO.reset(context_token)
        hodegos_catene.REQUEST_MODEL.reset(selected)
        llm.REQUEST_SEED.reset(seed_token)


def _run_tool_turn(turn: Turn, conversation: Conversation) -> tuple[Any, dict]:
    """Rebind execution context per HTTP segment; retain data, never a provider client."""
    from kairos.extensions.daimones.core.demiurgo.demiurgo_client import prepare_client_work
    from kairos.extensions.daimones.core.dedalo.dedalo_client import input_view, ClientWork, client_catalog

    body = turn.body
    messages = body['messages']
    ctx = UserContext(user_id=turn.scope, channel='openai_api', memory_scope='', lang='',
        extra={'memory_read_only': True, 'session_key': turn.scope},
        perimetro=perimetro.Perimetro(domini=frozenset(), canale='openai_api'))
    seed_token = llm.REQUEST_SEED.set(body.get('seed'))
    selected = hodegos_catene.REQUEST_MODEL.set(body['model'])
    token = gusci.CTX_TURNO.set(ctx)
    limit = body.get('max_completion_tokens', body.get('max_tokens', 4096))
    limit_token = gusci.MAX_TOKENS_FASE.set(limit)
    instructions = '\n\n'.join(m['content'] for m in messages if m['role'] in {'system', 'developer'})
    llm.reset_no_model_signal()
    traccia_gusci.inizia_turno(turn.scope, 1)
    try:
        with annullo.turno(turn.scope), perimetro.ambito(ctx.perimetro), \
                traccia_gusci.capture_story() as story, inferenze.capture_usage() as usage:
            try:
                if turn.execution is None:
                    shells = Turno(_SYSTEM, llm.SEPARATORE_GUSCI)
                    history = conversation.history if messages[:-1] == conversation.messages else _history(messages[:-1])
                    if history:
                        shells.accoda('B1', history)
                    shells.accoda('RICHIESTA', input_view(messages[-1]['content'], 'corrente'))
                    turn.execution = ResumableTurn(shells)
                def prepare(shells):
                    worker, notes = prepare_client_work(body['model'], shells.prompt(), messages[-1]['content'],
                        instructions, body['tools'], body.get('tool_choice', 'auto'), limit)
                    if worker is None:
                        shells.accoda('C0', notes)
                    return worker
                def work(worker, result):
                    return worker.advance(body['model'], result, limit)
                def finish(shells):
                    from kairos.extensions.hooks.model_artifacts import textual_tool_calls

                    with inferenze.etichetta('D'):
                        answer = llm.complete_one(body['model'], _TASK + '\n\n' + instructions,
                            shells.prompt(), max_tokens=limit, senza_pensiero=True)
                    if not answer.strip():
                        raise RuntimeError('Engine returned an empty answer')
                    calls = textual_tool_calls(answer, body['tools'])
                    if calls:
                        if turn.execution.work is None:
                            catalog, internal = client_catalog(body['tools'])
                            turn.execution.work = ClientWork.create(body['model'], shells.prompt(),
                                messages[-1]['content'], instructions, 'Process the proposed client call.',
                                catalog, body.get('tool_choice', 'auto'), internal)
                        return turn.execution.work.advance(body['model'], None, limit, requested_calls=calls)
                    return answer
                if turn.cancelled.is_set():
                    raise annullo.TurnoAnnullato()
                output = advance_resumable_turn(turn.execution, prepare=prepare, work=work,
                    finish=finish, result=turn.resume_result, active_budget=config.TEMPO_TURNO_S)
                annullo.controlla()
                return output, dict(usage)
            finally:
                turn.story.extend(story)
    except Exception as exc:
        if isinstance(exc, annullo.TurnoAnnullato) or turn.cancelled.is_set():
            raise annullo.TurnoAnnullato() from exc
        raise EngineFailure(exc, turn.story) from exc
    finally:
        traccia_gusci.fine_turno()
        gusci.MAX_TOKENS_FASE.reset(limit_token)
        gusci.CTX_TURNO.reset(token)
        hodegos_catene.REQUEST_MODEL.reset(selected)
        llm.REQUEST_SEED.reset(seed_token)


@dataclass
class PausedTurn:
    turn: Turn
    identity: str
    conversation: Conversation
    header: str | None
    expected: list[dict]
    expires: float = float('inf')
    pending_id: str = ''
    receipts: dict = field(default_factory=dict)
    failures: dict = field(default_factory=dict)
    response_bases: dict = field(default_factory=dict)
    size: int = 0
    busy: bool = False


class ProtocolFailure(Exception):
    def __init__(self, message: str, code: str, status: int):
        super().__init__(message)
        self.code, self.status = code, status


def _validate(body: Any) -> str | None:
    if not isinstance(body, dict):
        return 'Expected a JSON object'
    allowed = {'model', 'messages', 'stream', 'stream_options', 'max_tokens', 'max_completion_tokens',
               'tools', 'tool_choice', 'parallel_tool_calls', 'chat_template_kwargs', 'seed', 'usage',
               *openai_engine.SAMPLING_FIELDS}
    if set(body) - allowed:
        return 'Unsupported parameter(s): ' + ', '.join(sorted(set(body) - allowed))
    # Sampling reaches the daimons' calls of the whole engine; the dedicated profile does not use it.
    for key in ('temperature', 'top_p', 'min_p'):
        if key in body and (type(body[key]) not in (int, float) or body[key] < 0):
            return f'{key} must be a non-negative number'
    if 'top_k' in body and (type(body['top_k']) is not int or body['top_k'] < 0):
        return 'top_k must be a non-negative integer'
    if 'seed' in body and type(body['seed']) is not int:
        return 'seed must be an integer'
    template = body.get('chat_template_kwargs', {})
    if (not isinstance(template, dict) or set(template) - {'enable_thinking'}
            or not isinstance(template.get('enable_thinking', False), bool)):
        return 'Only chat_template_kwargs.enable_thinking (boolean) is supported'
    if not isinstance(body.get('model'), str):
        return 'model must be a string'
    messages = normalize_messages(body.get('messages'))
    if messages is None:
        return 'Only text messages and sequential assistant/tool messages are supported'
    body['messages'] = messages
    if messages[-1]['role'] not in {'user', 'tool'}:
        return 'The last message must have role user or tool'
    invalid = validate_tools(body.get('tools', []))
    if invalid:
        return invalid
    if body.get('parallel_tool_calls', False) is not False:
        return 'parallel_tool_calls:true is unsupported in slice 1'
    choice = body.get('tool_choice', 'auto')
    if isinstance(choice, str):
        if choice not in {'auto', 'none'}:
            return 'Only tool_choice auto, none or a named function is supported'
    elif (not isinstance(choice, dict) or set(choice) != {'type', 'function'}
          or choice.get('type') != 'function' or not isinstance(choice.get('function'), dict)
          or set(choice['function']) != {'name'}
          or not isinstance(choice['function']['name'], str)
          or choice['function']['name'] not in {t['function']['name'] for t in body.get('tools', [])}):
        return 'Invalid or unavailable forced tool'
    if not isinstance(body.get('stream', False), bool):
        return 'stream must be a boolean'
    options = body.get('stream_options', {})
    if (not isinstance(options, dict) or set(options) - {'include_usage'}
            or not isinstance(options.get('include_usage', False), bool)):
        return 'Only stream_options.include_usage is supported'
    accounting = body.get('usage', {})
    if (not isinstance(accounting, dict) or set(accounting) - {'include', 'calls'}
            or not all(isinstance(value, bool) for value in accounting.values())):
        return 'Only usage.include and usage.calls (booleans) are supported'
    for key in ('max_tokens', 'max_completion_tokens'):
        if key in body and (type(body[key]) is not int or body[key] < 1):
            return f'{key} must be a positive integer'
    if 'max_tokens' in body and 'max_completion_tokens' in body:
        return 'Provide only one token limit'
    return None


def create_app() -> FastAPI:
    """Build only /v1 routes; no UI, scheduler or personal-channel lifespan.

    Raises:
        ValueError: a declared KAIROS_SERVE_MODELS id is invalid, or the security mode refuses it.
    """
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    if config.USO != 'modello':
        return app
    check_served_models(config.OPENAI_SERVE_MODELS)
    conversations: OrderedDict[tuple[str, str], Conversation] = OrderedDict()
    model_locks: dict[str, asyncio.Lock] = {}
    pending: dict[str, int] = {}
    tasks: set[asyncio.Task] = set()
    records: OrderedDict[str, PausedTurn] = OrderedDict()
    call_index: dict[str, PausedTurn] = {}
    expired: OrderedDict[tuple[str, str], float] = OrderedDict()
    bookmark: openai_bookmark.NextTurnBookmark | None = None  # the last one sent, running or done
    # The calls no turn has listed yet, one entry per conversation that may continue: chats alternate.
    unlisted: OrderedDict[tuple[str | None, str], list[dict[str, Any]]] = OrderedDict()

    def conversation_key(header: str | None, messages: list) -> tuple[str | None, str]:
        return header, hashlib.sha256(canonical(messages).encode('utf-8')).hexdigest()

    def cleanup() -> None:
        now = _now()
        for scope, record in list(records.items()):
            if record.busy or record.expires > now:
                continue
            for call_id in [key for key, value in call_index.items() if value is record]:
                call_index.pop(call_id)
                expired[(record.identity, call_id)] = now + PAUSE_TTL_SECONDS
            record.conversation.paused = False
            records.pop(scope)
            if isinstance(record.turn.execution, openai_engine.EngineExecution):
                # The client stopped answering: release the parked engine thread.
                record.turn.stop()
                record.turn.execution.stop()
        for key, deadline in list(expired.items()):
            if deadline <= now:
                expired.pop(key)
        while len(expired) > 1024:
            expired.popitem(last=False)

    def memory_used() -> int:
        return sum(record.size for record in records.values())

    def trim_conversations() -> None:
        sizes = {key: retained_bytes(c.messages, c.history) for key, c in conversations.items()}
        total = sum(sizes.values())
        for key, conversation in list(conversations.items()):
            if (len(conversations) <= config.OPENAI_CONVERSATION_CACHE_SIZE
                    and total <= config.OPENAI_CACHE_MAX_BYTES):
                break
            if not conversation.users and not conversation.paused and not conversation.lock.locked():
                conversations.pop(key)
                total -= sizes[key]


    def authorize(request: Request) -> JSONResponse | None:
        key = config.OPENAI_API_KEY_INBOUND
        if not key:
            return _error('Configure KAIROS_OPENAI_API_KEY', 'api_key_not_configured', 503)
        if not hmac.compare_digest(request.headers.get('authorization', '').encode(), ('Bearer ' + key).encode()):
            return _error('Invalid API key', 'invalid_api_key', 401)
        return None

    async def catalogue() -> list[str] | None:
        """Served ids, or None when the LocalRouter catalog is unavailable (declared ids do not count)."""
        try:
            ids = await asyncio.get_running_loop().run_in_executor(config.SHARED_POOL, served_models)
        except Exception:
            return None
        return ids if set(ids) - set(config.OPENAI_SERVE_MODELS) else None

    def continues_held_turn(body: dict[str, Any], identity: str) -> bool:
        """Whether the request answers a call of a turn this process holds, for the same key and model.

        Its model was in the catalog when the turn began: reading the catalog again could only lose
        the work. The continuation checks still decide whether the answer is accepted.
        """
        messages = body['messages']
        if messages[-1]['role'] == 'tool':
            call_id = messages[-1]['tool_call_id']
        elif len(messages) >= 2 and messages[-2].get('tool_calls'):
            call_id = messages[-2]['tool_calls'][0]['id']  # user feedback in place of the tool result
        else:
            return False
        held = call_index.get(call_id)
        return held is not None and held.identity == identity and held.turn.body['model'] == body['model']

    def unavailable() -> JSONResponse:
        return _error('LocalRouter catalog is unavailable', 'service_unavailable', 503)

    @app.get('/v1/models')
    async def models(request: Request) -> Any:
        denied = authorize(request)
        if denied is not None:
            return denied
        ids = await catalogue() or sorted(config.OPENAI_SERVE_MODELS)
        if not ids:
            return unavailable()
        return {'object': 'list', 'data': [{'id': mid, 'object': 'model', 'created': 0,
            'owned_by': mid.split(':', 1)[0]} for mid in ids if mid.rsplit(':', 1)[-1].casefold() != 'kairos']}

    @app.post('/v1/chat/completions')
    async def completions(request: Request) -> Response:
        nonlocal bookmark
        denied = authorize(request)
        if denied is not None:
            return denied
        if bookmark is not None:
            bookmark.cancel()  # before the body is even read: a user's turn never waits for it
        limit = config.OPENAI_MAX_BODY_BYTES
        declared = request.headers.get('content-length', '')
        if declared.isdigit() and int(declared) > limit:
            return _error('Request body too large', 'request_too_large', 413)
        raw = bytearray()
        # Chunked bodies carry no Content-Length: count what actually arrives.
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > limit:
                return _error('Request body too large', 'request_too_large', 413)
        # Deep nesting exhausts the parser's or the validators' recursion: a client error, not a 500.
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeDecodeError, RecursionError):
            return _error('Invalid JSON', 'invalid_request', 400)
        try:
            canonical(body)
        except (ValueError, TypeError, RecursionError):
            return _error('Invalid JSON values', 'invalid_request', 400)
        try:
            invalid = _validate(body)
        except RecursionError:
            return _error('Request nested too deeply', 'invalid_request', 400)
        if invalid:
            return _error(invalid, 'unsupported_request', 400)
        model = body['model']
        identity = hashlib.sha256(request.headers['authorization'].encode()).hexdigest()
        if model not in config.OPENAI_SERVE_MODELS and not continues_held_turn(body, identity):
            ids = await catalogue()
            # The catalog holds only localrouter: ids: an undeclared cloud id is unknown, not unavailable.
            if ids is None and model.startswith('localrouter:'):
                return unavailable()
            ids = ids or []
            if model.rsplit(':', 1)[-1].casefold() == 'kairos' or model not in ids:
                return _error(f'Model {model!r} was not found', 'model_not_found', 404)
        cleanup()
        conversation_id = request.headers.get('x-kairos-conversazione')
        messages = body['messages']



        if (len(messages) >= 2 and messages[-1]['role'] == 'user'
                and messages[-2].get('tool_calls')):
            rejected_id = messages[-2]['tool_calls'][0]['id']
            rejected = call_index.get(rejected_id)
            if rejected is not None and rejected.identity == identity:
                if messages[:-1] != rejected.expected and rejected_id == rejected.pending_id:
                    return _error('Continuation history changed', 'continuation_conflict', 400)
                messages = messages[:-1] + [{'role': 'tool', 'tool_call_id': rejected_id,
                    'content': 'NOT EXECUTED: the client returned feedback instead of a tool result.\n'
                               + messages[-1]['content']}]
        resume = messages[-1]['role'] == 'tool'
        request_digest = hashlib.sha256(canonical(messages).encode('utf-8')).hexdigest() if resume else ''
        record = None
        call_id = ''
        if resume:
            call_id = messages[-1]['tool_call_id']
            record = call_index.get(call_id)
            if record is None or record.identity != identity:
                status = 410 if (identity, call_id) in expired else 404
                return _error('Tool continuation expired or was not found', 'continuation_not_found', status)
            if conversation_id and conversation_id != record.header:
                return _error('Conversation header changed', 'continuation_conflict', 409)
            if model != record.turn.body['model'] or canonical(body.get('tools', [])) != canonical(record.turn.body.get('tools', [])):
                return _error('Model or tool catalog changed', 'continuation_conflict', 409)
            receipt = record.receipts.get(call_id) or record.failures.get(call_id)
            if receipt is not None:
                if request_digest != receipt[0]:
                    return _error('Conflicting replay', 'continuation_conflict', 409)
            elif call_id != record.pending_id:
                return _error('Call is not pending', 'continuation_conflict', 409)
            elif messages[:-1] != record.expected:
                return _error('Continuation history changed', 'continuation_conflict', 400)
            if receipt is None and memory_used() + retained_bytes(messages[-1]['content'], messages) > MAX_RETAINED_BYTES:
                return _error('Tool result exceeds retained state limit', 'result_too_large', 413)
            turn, conversation = record.turn, record.conversation
        else:
            # A new user message never reconstructs an interrupted worker from its wire history.
            if any(m.get('tool_call_id') in call_index and
                   call_index[m['tool_call_id']].identity == identity and
                   call_index[m['tool_call_id']].turn.execution.phase != 'closed'
                   for m in messages if m['role'] == 'tool'):
                return _error('A tool turn is still pending', 'continuation_conflict', 409)
            if conversation_id and config.OPENAI_CONVERSATION_CACHE_SIZE > 0:
                key = (identity, conversation_id)
                conversation = conversations.setdefault(key, Conversation())
                conversations.move_to_end(key)
            else:
                conversation = Conversation()
            if conversation.paused:
                return _error('Conversation is waiting for a tool result', 'continuation_conflict', 409)
            turn = Turn(body)
            if body.get('tools') and body.get('tool_choice', 'auto') != 'none':
                count = sum(r.turn.execution is None or r.turn.execution.phase != 'closed' for r in records.values())
                size = retained_bytes(turn)
                # Closed receipts may be discarded under pressure, pending workers never are.
                for scope, old in list(records.items()):
                    if len(records) < MAX_PENDING_TURNS and memory_used() + size <= MAX_RETAINED_BYTES:
                        break
                    if old.turn.execution is not None and old.turn.execution.phase == 'closed' and not old.busy:
                        records.pop(scope)
                        for old_id in [k for k, v in call_index.items() if v is old]:
                            call_index.pop(old_id)
                if count >= MAX_PENDING_TURNS or memory_used() + size > MAX_RETAINED_BYTES:
                    return _error('Pending turn capacity reached', 'pending_capacity', 429)
                record = PausedTurn(turn, identity, conversation, conversation_id, messages, size=size)
                records[turn.scope] = record
                conversation.paused = True
        if pending.get(model, 0) >= config.OPENAI_QUEUE_CAP + 1:
            if record is not None and not resume:
                records.pop(turn.scope, None)
                conversation.paused = False
            return _error('Model queue is full', 'queue_full', 429)
        if bookmark is not None:
            bookmark.cancel()  # again: one can have started while this body was arriving
        # The call after the previous answer, when this turn continues that conversation.
        before = conversation_key(conversation_id, messages[:-1])
        pending[model] = pending.get(model, 0) + 1
        conversation.users += 1
        trim_conversations()
        response_id = 'chatcmpl-' + uuid.uuid4().hex
        created = int(time.time())
        base = {'id': response_id, 'created': created, 'model': model}
        if record is not None and resume:
            base = record.response_bases.setdefault(call_id, base)

        async def run() -> dict:
            snapshot = None
            try:
                async with model_locks.setdefault(model, asyncio.Lock()), conversation.lock:
                    if record is not None:
                        if resume:
                            failure = record.failures.get(call_id)
                            if failure is not None:
                                if request_digest != failure[0]:
                                    raise ProtocolFailure('Conflicting replay', 'continuation_conflict', 409)
                                raise EngineFailure(failure[1], failure[2])
                            receipt = record.receipts.get(call_id)
                            if receipt is not None:
                                if request_digest != receipt[0]:
                                    raise ProtocolFailure('Conflicting replay', 'continuation_conflict', 409)
                                return receipt[1]
                            if record.expires <= _now():
                                raise ProtocolFailure('Tool continuation expired', 'continuation_expired', 410)
                            if call_id != record.pending_id or messages[:-1] != record.expected:
                                raise ProtocolFailure('Continuation changed', 'continuation_conflict', 400)
                            snapshot = (copy.deepcopy(turn.execution), list(turn.story),
                                        record.expected, record.pending_id, dict(record.receipts), record.size,
                                        conversation.messages, conversation.history)
                            turn.resume_result = messages[-1]['content']
                        record.busy = True
                    elif conversation.paused:
                        raise ProtocolFailure('Conversation is waiting for a tool', 'continuation_conflict', 409)
                    if turn.cancelled.is_set():
                        raise annullo.TurnoAnnullato()
                    answer, usage = await asyncio.get_running_loop().run_in_executor(
                        config.SHARED_POOL, Context().run, _run_turn, turn, conversation)
                    if isinstance(answer, ToolPause):
                        if record is None:
                            raise RuntimeError('Tool pause without a retained turn')
                        wire_id = 'call_' + uuid.uuid4().hex
                        message = {'role': 'assistant', 'content': None, 'tool_calls': [{
                            'id': wire_id, 'type': 'function', 'function': answer.call['function']}]}
                        record.expected = body['messages'] + [message]
                        record.pending_id = wire_id
                        # The whole engine lives as long as the client keeps answering: the TTL
                        # bounds the wait for each result, never the turn.
                        if record.expires == float('inf') or isinstance(
                                turn.execution, openai_engine.EngineExecution):
                            record.expires = _now() + PAUSE_TTL_SECONDS
                        call_index[wire_id] = record
                        finish_reason = 'tool_calls'
                    else:
                        message = {'role': 'assistant', 'content': answer}
                        finish_reason = 'stop'
                        if record is not None:
                            conversation.messages = body['messages'] + [message]
                            conversation.history = _history(conversation.messages)
                            conversation.paused = False
                    if before in unlisted:
                        # Listed where it was useful, outside the totals: clients read those as context size.
                        usage = {**usage, 'calls': [*unlisted[before], *usage.get('calls', [])]}
                    if not body.get('usage', {}).get('calls'):
                        usage = {key: value for key, value in usage.items() if key != 'calls'}
                    response = {**base, 'object': 'chat.completion', 'choices': [
                        {'index': 0, 'message': message, 'finish_reason': finish_reason}], 'usage': usage}
                    if record is not None:
                        if resume:
                            record.receipts[call_id] = (request_digest, response)
                        record.size = retained_bytes(record.turn, record.expected, record.receipts, record.failures, record.response_bases,
                                                     conversation.messages, conversation.history)
                        if memory_used() > MAX_RETAINED_BYTES:
                            if snapshot is not None:
                                if record.pending_id != snapshot[3]:
                                    call_index.pop(record.pending_id, None)
                                (turn.execution, turn.story, record.expected, record.pending_id,
                                 record.receipts, record.size, conversation.messages, conversation.history) = snapshot
                                conversation.paused = True
                            else:
                                call_index.pop(record.pending_id, None)
                                record.pending_id = ''
                            raise ProtocolFailure('Retained state capacity reached', 'pending_capacity', 429)
                    if record is not None and not record.pending_id:
                        records.pop(turn.scope, None)
                    unlisted.pop(before, None)  # once: a turn asked again does not repeat it
                    return response
            except EngineFailure as exc:
                if record is not None and resume and call_id not in record.failures:
                    record.failures[call_id] = (request_digest, str(exc), exc.story)
                    turn.execution.phase = 'closed'
                    conversation.paused = False
                    record.size = retained_bytes(record.turn, record.expected, record.receipts, record.failures, record.response_bases,
                                                     conversation.messages, conversation.history)
                elif record is not None and not resume:
                    records.pop(turn.scope, None)
                    conversation.paused = False
                raise
            except (ProtocolFailure, annullo.TurnoAnnullato):
                if record is not None and not record.receipts and not record.pending_id:
                    records.pop(turn.scope, None)
                    conversation.paused = False
                raise
            finally:
                if record is not None:
                    record.busy = False
                pending[model] -= 1
                conversation.users -= 1
                trim_conversations()

        task = asyncio.create_task(run())
        tasks.add(task)
        def finished(done: asyncio.Task) -> None:
            nonlocal bookmark
            tasks.discard(done)
            # A disconnected client has no response consumer.
            if done.cancelled() or done.exception() is not None or turn.bookmark is None:
                return
            if not any(pending.values()):  # no turn of any model is waiting for the server
                bookmark = turn.bookmark
                key = conversation_key(conversation_id, bookmark.expected)
                unlisted[key] = bookmark.calls  # filled by the call's thread when it completes
                unlisted.move_to_end(key)
                while len(unlisted) > _UNLISTED_CAP:
                    unlisted.popitem(last=False)
                bookmark.start()
        task.add_done_callback(finished)
        if not body.get('stream', False):
            def outcome() -> JSONResponse:
                try:
                    return JSONResponse(task.result())
                except ProtocolFailure as exc:
                    return _error(str(exc), exc.code, exc.status)
                except EngineFailure as exc:
                    return _engine_error(exc)

            try:
                deadline = time.monotonic() + KEEPALIVE_SECONDS
                while not task.done() and time.monotonic() < deadline:
                    if await request.is_disconnected():
                        turn.stop()
                        raise annullo.TurnoAnnullato()
                    await asyncio.wait({task}, timeout=_POLL_SECONDS)
                if task.done():
                    return outcome()
            except annullo.TurnoAnnullato:
                return Response(status_code=499)
            except BaseException:
                turn.stop()
                raise

            async def padded():
                # A long engine step keeps a non-streaming client's read alive: JSON admits leading
                # whitespace. The status is already 200, so a later error travels in the body.
                try:
                    yield b' '
                    while not task.done():
                        if await request.is_disconnected():
                            return
                        await asyncio.wait({task}, timeout=KEEPALIVE_SECONDS)
                        if not task.done():
                            yield b' '
                    if task.cancelled():
                        return
                    if isinstance(task.exception(), annullo.TurnoAnnullato):
                        return
                    yield outcome().body
                finally:
                    if not task.done():
                        turn.stop()
            return StreamingResponse(padded(), media_type='application/json')
        async def events():
            def chunk(delta: dict, finish: str | None = None) -> str:
                return 'data: ' + json.dumps({**base, 'object': 'chat.completion.chunk',
                    'choices': [{'index': 0, 'delta': delta, 'finish_reason': finish}]}) + '\n\n'
            try:
                yield chunk({'role': 'assistant'})
                deadline = time.monotonic() + KEEPALIVE_SECONDS
                while not task.done():
                    if await request.is_disconnected():
                        return
                    await asyncio.wait({task}, timeout=min(_POLL_SECONDS, max(0, deadline - time.monotonic())))
                    if time.monotonic() >= deadline and not task.done():
                        yield ': keepalive\n\n'
                        deadline = time.monotonic() + KEEPALIVE_SECONDS
                response = task.result()
                base.update({k: response[k] for k in ('id', 'created', 'model')})
                choice = response['choices'][0]
                message = choice['message']
                if choice['finish_reason'] == 'tool_calls':
                    yield chunk({'tool_calls': [{'index': 0, **message['tool_calls'][0]}]})
                else:
                    yield chunk({'content': message['content']})
                yield chunk({}, choice['finish_reason'])
                usage = response['usage']
                if body.get('stream_options', {}).get('include_usage'):
                    yield 'data: ' + json.dumps({**base, 'object': 'chat.completion.chunk',
                                               'choices': [], 'usage': usage}) + '\n\n'
                yield 'data: [DONE]\n\n'
            except ProtocolFailure as exc:
                yield 'data: ' + _error(str(exc), exc.code, exc.status).body.decode() + '\n\n'
            except EngineFailure as exc:
                yield 'data: ' + _engine_error(exc).body.decode() + '\n\n'
            except annullo.TurnoAnnullato:
                return
            finally:
                if not task.done():
                    turn.stop()
        return StreamingResponse(events(), media_type='text/event-stream',
                                 headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})
    return app


MIN_INBOUND_KEY_LENGTH = 16


def check_inbound_key(key: str) -> str:
    """Return why the inbound API key cannot protect the endpoint, or '' when it can."""
    if not key:
        return 'set KAIROS_OPENAI_API_KEY to the key clients must send as Bearer token'
    if len(key) < MIN_INBOUND_KEY_LENGTH:
        return f'KAIROS_OPENAI_API_KEY must be at least {MIN_INBOUND_KEY_LENGTH} characters long'
    return ''


class OpenAIChannel:
    name = 'openai_api'

    def start(self, pipeline: Any) -> None:
        if config.USO != 'modello':
            raise RuntimeError('OpenAI API requires KAIROS_USO=modello')
        problem = check_inbound_key(config.OPENAI_API_KEY_INBOUND)
        if problem:
            raise RuntimeError(problem)
        import uvicorn
        from kairos.core import db
        from kairos.core.logging_setup import setup_logging

        setup_logging()
        db.init_db()
        from kairos.extensions.daimones.core.hodegos import hodegos
        # Read now, aside: a server that declares no context window is reported at startup, not mid-chat.
        threading.Thread(target=hodegos.catalogo, args=("localrouter",), daemon=True).start()
        # No discovery/bootstrap: imports register only the components used by this engine path.
        uvicorn.run(create_app(), host=config.OPENAI_HOST, port=config.OPENAI_PORT)

    def push(self, raw_channel_id: str, outbound: Any) -> None:
        raise RuntimeError('The model API does not support unsolicited messages')


register_channel('openai_api', OpenAIChannel)

if __name__ == '__main__':
    OpenAIChannel().start(None)
