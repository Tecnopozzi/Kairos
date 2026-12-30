"""The history ceiling follows the model's window and a trimmed prompt keeps its prefix (M166, defect 2).

Everything goes through the real endpoint, against a model server on a local port.
"""
from __future__ import annotations

import json
import threading
from types import SimpleNamespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from kairos import config
from kairos.core import router_engine
from kairos.core.llm import SEPARATORE_GUSCI
from kairos.extensions.channels import openai_api
from kairos.extensions.daimones.core.hodegos import hodegos
from kairos.extensions.providers import localrouter

MODEL = "vendor/any-model"
CUT = router_engine._STORIA_TAGLIATA.strip()


class ModelServer:
    """OpenAI-compatible server that keeps the prompts it receives."""

    def __init__(self) -> None:
        self.entry: dict = {}
        self.others: list[dict] = []
        self.props: dict | None = None
        self.native: dict[str, tuple[dict, dict]] = {}  # path: body before and after the model is loaded
        self.loaded = False
        self.usage: list[dict] = []
        self.prompts: list[list[dict]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: object) -> None:
                pass

            def send(self, status: int, body: dict) -> None:
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                if self.path == "/v1/models":
                    self.send(200, {"data": [{"id": MODEL, **outer.entry}, *outer.others]})
                elif self.path == "/props" and outer.props is not None:
                    self.send(200, outer.props)
                elif self.path in outer.native:
                    self.send(200, outer.native[self.path][outer.loaded])
                else:
                    self.send(404, {"error": "no"})

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.prompts.append(body["messages"])
                outer.loaded = True
                usage = (outer.usage.pop(0) if outer.usage
                         else {"prompt_tokens": 10, "completion_tokens": 2})
                if usage == "drop":  # the connection dies without a reply
                    self.close_connection = True
                    return
                if isinstance(usage, tuple):  # (status, raw body) instead of a normal reply
                    status, raw = usage
                    self.send_response(status)
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                self.send(200, {"model": MODEL, "usage": usage, "choices": [{
                    "index": 0, "finish_reason": "stop",
                    "message": {"role": "assistant", "content": "An answer."}}]})

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def server(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    model = ModelServer()
    monkeypatch.setattr(config, "LOCALROUTERS_YAML", tmp_path / "none.yaml")
    monkeypatch.setattr(config, "LOCALROUTER_API_BASE", f"http://127.0.0.1:{model.http.server_port}")
    monkeypatch.setattr(config, "LOCALROUTER_API_KEY", "none")
    monkeypatch.setattr(config, "OPENAI_API_KEY_INBOUND", "unit-key")
    monkeypatch.setattr(config, "SEGNALIBRO_FINE_PROMPT", False)
    monkeypatch.setattr(config, "ROUTER_TETTO_IMPOSTATO", False)
    monkeypatch.setattr(config, "CONTESTO_CONFIGURATO", 0)
    hodegos.invalida_catalogo()
    with TestClient(openai_api.create_app()) as client:
        def ask(messages, **fields):
            reply = client.post("/v1/chat/completions", headers={"Authorization": "Bearer unit-key"},
                                json={"model": f"localrouter:{MODEL}", "messages": messages,
                                      "max_tokens": 200, **fields})
            assert reply.status_code == 200, reply.text
            return reply.json()

        model.ask = ask
        yield model
    model.http.shutdown()
    model.http.server_close()
    hodegos.invalida_catalogo()


def _chat(turns: int, size: int = 2000, letter: str = "x") -> list[dict]:
    messages = []
    for n in range(turns):
        messages += [{"role": "user", "content": f"question {n} "},
                     {"role": "assistant", "content": f"answer {n} " + letter * size}]
    return messages


def _text(prompt: list[dict]) -> str:
    return "\n".join(m["content"] for m in prompt)


@pytest.mark.parametrize("entry, props", [
    ({"context_length": 131072}, None),
    ({"max_model_len": 131072}, None),
    ({"meta": {"n_ctx": 131072, "n_ctx_train": 262144}}, None),
    ({"meta": {"n_ctx_train": 262144}}, {"default_generation_settings": {"n_ctx": 131072}}),
])
def test_a_chat_that_fits_the_served_window_is_sent_whole(server, entry, props):
    server.entry, server.props = entry, props
    server.ask([*_chat(100), {"role": "user", "content": "and now?"}])  # about 200,000 characters
    prompt = _text(server.prompts[-1])
    assert "question 0 " in prompt and "question 99 " in prompt and CUT not in prompt


@pytest.mark.parametrize("letter", ["x", "я", "漢", '"'])
def test_a_small_served_window_is_respected(server, letter):
    """The prompt must pass the guard that refuses what does not fit, whatever the alphabet."""
    server.entry = {"context_length": 16384}
    server.ask([*_chat(60, letter=letter), {"role": "user", "content": "and now?"}])
    prompt = server.prompts[-1]
    assert CUT in _text(prompt) and "question 59 " in _text(prompt) and "question 0 " not in _text(prompt)
    assert len(json.dumps(prompt, ensure_ascii=False).encode()) / config.CARATTERI_PER_TOKEN < 16384


def test_many_short_exchanges_fit_too(server):
    """Each exchange is a message with its own label: hundreds of them weigh more than their text."""
    server.entry = {"context_length": 16384}
    server.ask([*_chat(600, size=1), {"role": "user", "content": "and now?"}])
    assert "question 599 " in _text(server.prompts[-1])


# Bodies recorded on 29/12/2026 (Ollama 0.40.26, LM Studio llmster 0.1.6-1), trimmed to one model.
_LM_ROW = {"id": MODEL, "object": "model", "type": "llm", "compatibility_type": "gguf",
           "state": "not-loaded", "max_context_length": 32768, "capabilities": ["tool_use"]}
_LM_ERROR = {"error": "Unexpected endpoint or method. (GET /props)"}  # sent with status 200
OLLAMA = {"/api/ps": ({"models": []}, {"models": [
    {"name": MODEL, "model": MODEL, "size": 579663297, "size_vram": 0, "context_length": 4096}]}),
    "/api/tags": ({"models": [{"name": MODEL, "details": {"context_length": 32768}}]},) * 2}
LM_STUDIO = {"/api/v0/models": ({"object": "list", "data": [_LM_ROW]}, {"object": "list", "data": [
    {**_LM_ROW, "state": "loaded", "loaded_context_length": 4096}]}),
    "/props": (_LM_ERROR, _LM_ERROR), "/api/ps": (_LM_ERROR, _LM_ERROR)}


@pytest.mark.parametrize("native", [OLLAMA, LM_STUDIO], ids=["ollama", "lm_studio"])
@pytest.mark.parametrize("loaded", [False, True], ids=["not_loaded", "loaded"])
@pytest.mark.parametrize("fixed", [False, True], ids=["history", "guard_alone"])
def test_the_first_long_chat_fits_a_window_known_only_once_loaded(server, monkeypatch, native, loaded, fixed):
    """`fixed`: the operator set the history ceiling, so only the HTTP guard reads the window."""
    monkeypatch.setattr(config, "ROUTER_TETTO_IMPOSTATO", fixed)
    server.native, server.loaded = native, loaded
    if fixed:
        request = httpx.Request("POST", config.LOCALROUTER_API_BASE + "/v1/chat/completions", json={})
        assert localrouter._TrasportoSegnalibro(httpx.HTTPTransport())._contesto_modello(request, MODEL) == 4096
        return
    server.ask([*_chat(20, size=1000), {"role": "user", "content": "and now?"}])
    prompt = server.prompts[-1]
    assert CUT in _text(prompt) and "and now?" in _text(prompt)
    assert len(json.dumps(prompt, ensure_ascii=False).encode()) / config.CARATTERI_PER_TOKEN < 4096
    assert len(server.prompts) == (1 if loaded else 2)  # one load, then the chat


def test_listing_the_models_loads_none(server, caplog):
    server.native = OLLAMA
    assert [m.id for m in hodegos.catalogo("localrouter")] == [MODEL]
    assert server.prompts == [] and "KAIROS_CONTESTO_TOKEN" not in caplog.text


def test_a_model_the_server_does_not_list_is_not_loaded(server):
    server.native = OLLAMA
    request = httpx.Request("POST", config.LOCALROUTER_API_BASE + "/v1/chat/completions", json={})
    assert localrouter._TrasportoSegnalibro(httpx.HTTPTransport())._contesto_modello(request, "other") is None
    assert server.prompts == []


@pytest.mark.parametrize("native, configured, warnings", [
    ({}, 0, 1), ({}, 16384, 0), (OLLAMA, 0, 0),
    ({"/api/ps": ({"models": [{"name": MODEL}]},) * 2}, 0, 1),  # loaded, but no window in the body
])
def test_a_server_without_a_window_is_reported_once(server, monkeypatch, caplog, native, configured, warnings):
    monkeypatch.setattr(config, "CONTESTO_CONFIGURATO", configured)
    monkeypatch.setattr(hodegos, "_warned_servers", set())
    server.native, server.loaded = native, True
    for _ in range(2):
        hodegos.catalogo("localrouter", force=True)
    assert caplog.text.count("KAIROS_CONTESTO_TOKEN") == warnings


def test_the_engine_reads_the_catalog_at_startup(server, monkeypatch, caplog):
    import uvicorn
    from kairos.core import db, logging_setup

    monkeypatch.setattr(hodegos, "_warned_servers", set())
    monkeypatch.setattr(config, "USO", "modello")
    monkeypatch.setattr(config, "OPENAI_API_KEY_INBOUND", "a-long-enough-unit-key")
    monkeypatch.setattr(db, "init_db", lambda: None)
    monkeypatch.setattr(logging_setup, "setup_logging", lambda: None)
    monkeypatch.setattr(uvicorn, "run", lambda *_a, **_k: [
        t.join(20) for t in threading.enumerate() if getattr(t, "_target", None) is hodegos.catalogo])
    openai_api.OpenAIChannel().start(None)
    assert "KAIROS_CONTESTO_TOKEN" in caplog.text


def test_the_training_size_is_not_the_window():
    assert hodegos.finestra_servita({"meta": {"n_ctx_train": 262144}}) == 0


def test_configured_window_caps_the_served_one(server, monkeypatch):
    server.entry = {"context_length": 131072}
    model_id = f"localrouter:{MODEL}"
    assert hodegos.tetto_storia(model_id) == 131072
    assert hodegos.tetto_storia(model_id, lavoro=True) == 65536
    monkeypatch.setattr(config, "CONTESTO_CONFIGURATO", 40960)
    assert hodegos.tetto_storia(model_id) == 40960
    monkeypatch.setattr(config, "ROUTER_TETTO_IMPOSTATO", True)
    assert hodegos.tetto_storia(model_id) is None


def test_an_undeclared_window_keeps_the_prudent_ceiling(server):
    assert hodegos.tetto_storia(f"localrouter:{MODEL}") is None


def test_when_trimming_is_needed_the_prefix_stays_put(server):
    """More than forty turns past the ceiling: the prompt restarts a few times, not at every turn."""
    # The HTTP guard keeps 4096 tokens free here: 19456 leaves the history the room of a 16k window.
    server.entry = {"context_length": 19456}
    messages, starts = [], []
    for n in range(60):
        # Requests of very different length must not move the cut back and forth.
        messages.append({"role": "user", "content": f"question {n} " + "y" * (3000 if n % 3 else 10)})
        server.ask(messages)
        messages.append({"role": "assistant", "content": f"answer {n} " + "x" * 1000})
        prompt = _text(server.prompts[-1])
        starts.append(prompt[prompt.index(CUT):][:200] if CUT in prompt else "")
    trimmed = [s for s in starts if s]
    cuts = sum(a != b for a, b in zip(starts, starts[1:]))
    assert len(trimmed) > 40
    assert 3 <= cuts <= len(trimmed) // 3, cuts
    assert len(set(starts)) == cuts + 1  # it never goes back to an earlier cut
    # Between two cuts each prompt repeats the previous one up to its last exchange.
    for before, after, a, b in zip(server.prompts, server.prompts[1:], starts, starts[1:]):
        if a == b:
            assert after[:len(before) - 3] == before[:-3]  # all but request, facts of the turn and task


def test_pages_do_not_depend_on_the_room_left():
    history = SEPARATORE_GUSCI.join(f"{n:03}" + "x" * 997 for n in range(40))
    starts = {router_engine._limita_storia(history, room, 8000).split("\n")[1][:3]
              for room in range(20000, 30000, 100)}
    assert len(starts) == 2


def test_guard_reads_the_same_window_as_the_history(server):
    server.entry, server.props = {}, {"default_generation_settings": {"n_ctx": 40960}}
    transport = localrouter._TrasportoSegnalibro(httpx.HTTPTransport())
    request = httpx.Request("POST", config.LOCALROUTER_API_BASE + "/v1/chat/completions", json={})
    assert transport._contesto_modello(request, MODEL) == 40960
    assert hodegos.tetto_storia(f"localrouter:{MODEL}") == 40960


def test_a_turn_with_tools_gets_half_of_the_served_window(server, monkeypatch):
    from kairos.core import router_turno
    from kairos.core.schemas import InboundMessage, UserContext
    from kairos.extensions.daimones.core.hodegos import hodegos_catene

    server.entry = {"context_length": 131072}
    seen = {}

    def record(**arguments):
        seen.update(arguments)
        return "done"

    monkeypatch.setattr(router_turno, "esegui_turno", record)
    selected = hodegos_catene.REQUEST_MODEL.set(f"localrouter:{MODEL}")
    try:
        router_turno.esegui(
            UserContext(user_id="unit", access="admin", memory_scope="unit", channel="openai_api",
                        extra={"memory_read_only": True, "session_key": "unit"}),
            InboundMessage(user_id="unit", text="hello", channel="openai_api"),
            history="", registra_turno=False, applica_hook=False)
    finally:
        hodegos_catene.REQUEST_MODEL.reset(selected)
    assert seen["tetto_token"] == 65536


@pytest.mark.parametrize("window, limit", [(32768, 32000), (131072, 131072), (8192, 8192)])
def test_a_large_max_tokens_does_not_take_the_chat_away(server, window, limit):
    server.entry = {"context_length": window}
    server.ask([*_chat(6, size=500), {"role": "user", "content": "and now?"}], max_tokens=limit)
    prompt = _text(server.prompts[-1])
    assert all(f"answer {n} " in prompt for n in range(6)) and CUT not in prompt


def test_a_large_max_tokens_leaves_what_the_fixed_ceiling_held(server):
    """About 50,000 characters: the fixed ceiling held them, half of this window would not."""
    server.entry = {"context_length": 32768}
    server.ask([*_chat(20, size=2500), {"role": "user", "content": "and now?"}], max_tokens=32000)
    prompt = _text(server.prompts[-1])
    assert "question 0 " in prompt and CUT not in prompt


# The guard keeps 4096 tokens free on these windows: 11776, 15616 and 19456 leave a turn the room
# that 8k, 12k and 16k have when only a sixteenth is kept.
def _engine_turn(monkeypatch, history: str, request: str, *, head: int = 3000, **options) -> tuple[str, int]:
    """One turn of the real router; returns the history it kept and the room it had."""
    seen: list[tuple[str, int]] = []
    real = router_engine._limita_storia

    def spy(story, room, pagina=0):
        seen.append((real(story, room, pagina), room))
        return seen[-1][0]

    monkeypatch.setattr(router_engine, "_limita_storia", spy)
    router_engine.esegui_turno(
        guscio_a="A" * head, contesto="B", storia_recente=history, richiesta=request, prompt_empatico="D",
        sovracontesto="", esecutore=lambda *_: "ok", daimon_disponibili={}, **options)
    monkeypatch.setattr(router_engine, "_limita_storia", real)
    return seen[-1]


@pytest.mark.parametrize("window", [11776, 15616, 19456])
def test_a_turn_with_tools_on_a_small_window_keeps_the_chat(server, monkeypatch, window):
    server.entry = {"context_length": window}
    story = SEPARATORE_GUSCI.join(f"ex{n} " + "x" * 500 for n in range(6))
    ceiling = hodegos.tetto_storia(f"localrouter:{MODEL}", lavoro=True)
    assert ceiling == window  # half of it would hold less than the fixed ceiling did
    kept, _ = _engine_turn(monkeypatch, story, "R" * 200, tetto_token=ceiling)
    assert kept == story


def _tool_turn_history(monkeypatch, window: int, added: int, exchanges: int = 6, size: int = 500) -> list[int]:
    """Exchanges left by the real router when the first one already holds the long request."""
    request = "R" * (added + 200)
    story = SEPARATORE_GUSCI.join(
        f"ex{n} " + (request if n == 0 else "next") + " " + "x" * size for n in range(exchanges))
    kept, _ = _engine_turn(monkeypatch, story, request, head=5475, tetto_token=window)
    return [int(part.split()[0][2:]) for part in kept.replace(router_engine._STORIA_TAGLIATA, "")
            .split(SEPARATORE_GUSCI) if part.startswith("ex")]


@pytest.mark.parametrize("window, added, least", [
    (11776, 1500, 2), (11776, 2000, 2), (11776, 2200, 2), (11776, 2600, 2), (11776, 3000, 1),
    (15616, 4600, 5), (15616, 5400, 5), (15616, 5600, 5), (15616, 6000, 4), (19456, 8000, 5),
])
def test_a_long_request_on_a_small_window_keeps_the_last_exchanges(monkeypatch, window, added, least):
    """The default reserve is meant for a large window: here it took the room of the whole chat."""
    kept = _tool_turn_history(monkeypatch, window, added)
    assert len(kept) >= least and kept == list(range(6 - len(kept), 6))  # whole and the most recent


@pytest.mark.parametrize("window, added", [(11776, 4200), (15616, 8000)])
def test_the_history_leaves_the_room_the_turn_needs(monkeypatch, window, added):
    """A request that fills the window alone: no exchange may push the turn over it."""
    assert _tool_turn_history(monkeypatch, window, added, size=1500) == []


@pytest.mark.parametrize("window, size", [(11776, 4500), (15616, 9000)])
def test_the_last_exchange_stays_whole_when_the_window_holds_it(monkeypatch, window, size):
    """Larger than the history's share, but the request is short: there is room."""
    story = SEPARATORE_GUSCI.join(["ex0 " + "x" * 500, "ex1 " + "x" * size + " END"])
    kept, _ = _engine_turn(monkeypatch, story, "short", head=5475, tetto_token=window)
    assert "ex1 " in kept and kept.endswith("END")


@pytest.mark.parametrize("window", [16384, 32768])
def test_history_and_three_copies_of_the_request_pass_the_guard(monkeypatch, window):
    """The guard counts the body, its own margin and at least 512 tokens of answer."""
    limit = (window - config.margine_contesto(window) - 512) * config.CARATTERI_PER_TOKEN
    story = SEPARATORE_GUSCI.join(f"ex{n} " + "x" * 200 for n in range(200))
    longest = int((limit - 5475) / 3)
    for size in range(longest // 2, min(longest, 23_900), 400):
        kept, _ = _engine_turn(monkeypatch, story, "R" * size, head=5475, tetto_token=window)
        weight = sum(router_engine._peso_json(part) + router_engine._PESO_GUSCIO
                     for part in kept.split(SEPARATORE_GUSCI) if "ex" in part)
        assert 5475 + 3 * size + weight <= limit, size


def test_a_tight_turn_loses_exchanges_one_by_one(monkeypatch):
    """Little room for this request: a whole page must not leave when one exchange is enough."""
    story = SEPARATORE_GUSCI.join(f"ex{n} " + "x" * 900 for n in range(30))
    counts = []
    for size in range(5000, 10000, 100):
        kept, _ = _engine_turn(monkeypatch, story, "R" * size, head=5475, tetto_token=16384)
        counts.append(kept.count("ex"))
    small = [n for n in counts if n <= 6]
    assert set(small) >= {2, 3, 4, 5, 6}


def test_a_declared_reserve_is_kept_free(monkeypatch):
    story = SEPARATORE_GUSCI.join(f"ex{n} " + "x" * 200 for n in range(200))
    for size in range(4000, 9000, 500):
        _, room = _engine_turn(monkeypatch, story, "R" * size, tetto_token=16384, riserva_token=8000)
        assert room <= max(0, (16384 - 8000) * config.CARATTERI_PER_TOKEN - 3000 - 2 * size), size


def test_a_history_that_cannot_stay_leaves_its_mark():
    assert CUT in router_engine._limita_storia(f"a{SEPARATORE_GUSCI}b" * 100, 0)


@pytest.mark.parametrize("size, window", [
    (4000, 19456), (8000, 19456), (12000, 19456), (2000, 11776), (3000, 11776), (4000, 15616), (6000, 15616)])
def test_the_cut_never_goes_back_on_the_full_router(monkeypatch, size, window):
    history: list[str] = []
    starts = []
    for n in range(80):
        request = f"req{n} " + ("y" * size if n % 3 == 0 else "short")
        kept, _ = _engine_turn(monkeypatch, SEPARATORE_GUSCI.join(history) or "none", request, tetto_token=window)
        shown = [int(part.split()[0][2:]) for part in kept.replace(router_engine._STORIA_TAGLIATA, "")
                 .split(SEPARATORE_GUSCI) if part.startswith("ex")]
        starts.append(shown[0] if shown else len(history))
        history.append(f"ex{n} {request} -> " + "a" * 300)
    assert starts == sorted(starts) and starts[-1] > 40


def test_the_open_page_loses_its_older_exchanges_one_by_one():
    story = SEPARATORE_GUSCI.join(f"ex{n} " + "x" * 1000 for n in range(10))
    kept = router_engine._limita_storia(story, 4000, pagina=10**9)
    assert [part[-1004:][:3] for part in kept.split(SEPARATORE_GUSCI)] == ["ex7", "ex8", "ex9"]


def test_the_last_exchange_alone_keeps_its_tail():
    kept = router_engine._limita_storia("old" + SEPARATORE_GUSCI + "y" * 5000 + "THE END", 1000)
    assert kept.endswith("THE END") and CUT in kept and len(kept.encode()) <= 1000


def test_on_the_cloud_a_measured_window_is_counted_in_bytes(monkeypatch):
    story = SEPARATORE_GUSCI.join(["x"] * 3)
    local = _engine_turn(monkeypatch, story, "R", tetto_token=100_000)[1]
    monkeypatch.setattr(config, "PROFILO", "cloud")
    cloud = _engine_turn(monkeypatch, story, "R", tetto_token=100_000)[1]
    assert local > 2 * cloud


def test_the_window_rule(monkeypatch):
    monkeypatch.setattr(config, "CONTESTO_CONFIGURATO", 0)
    assert config.finestra_contesto(None) == config.CONTESTO_TOKEN  # a silent server, local profile
    monkeypatch.setattr(config, "PROFILO", "cloud")
    assert config.finestra_contesto(None) is None and config.finestra_contesto(5000) == 5000


def test_props_speaks_only_for_a_server_with_one_model(server):
    server.others = [{"id": "another"}]
    server.props = {"default_generation_settings": {"n_ctx": 40960}}
    transport = localrouter._TrasportoSegnalibro(httpx.HTTPTransport())
    request = httpx.Request("POST", config.LOCALROUTER_API_BASE + "/v1/chat/completions", json={})
    assert transport._contesto_modello(request, MODEL) is None
    assert hodegos.tetto_storia(f"localrouter:{MODEL}") is None


def test_only_the_local_servers_set_the_history_ceiling(server, monkeypatch):
    monkeypatch.setattr(config, "CONTESTO_CONFIGURATO", 40960)
    assert hodegos.tetto_storia(f"openrouter:{MODEL}") is None


def test_the_smallest_window_of_the_pool_rules(server, monkeypatch):
    pool = [SimpleNamespace(model_id=f"localrouter:{MODEL}", raw={"context_length": window})
            for window in (131072, 16384)]
    monkeypatch.setattr(hodegos, "catalogo", lambda *_a, **_k: pool)
    assert hodegos.tetto_storia(f"localrouter:{MODEL}") == 16384


def test_the_other_readers_of_the_window_follow_the_served_one(server, monkeypatch):
    from kairos.core import ingresso

    server.entry = {"context_length": 131072}
    pool = [SimpleNamespace(model_id=f"localrouter:{MODEL}", raw=server.entry)]
    monkeypatch.setattr(hodegos, "catalogo", lambda *_a, **_k: pool)
    monkeypatch.setattr(hodegos, "catena", lambda *_a, **_k: [f"localrouter:{MODEL}"])
    assert hodegos.input_context(["chat"]) == 131072
    assert ingresso._spazio({"input_context_tokens": 131072}) > config.CONTESTO_TOKEN * config.CARATTERI_PER_TOKEN
