"""Registrazione di richieste reali e replay misurato, senza generazione nella storia."""
from __future__ import annotations

import argparse
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata, util
import json
import os
from pathlib import Path
import socket
import sys
from threading import Thread

import httpx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import common
from scripted_chat import conversation, interleaved

spec = util.spec_from_file_location("role_proof", HERE.parent / "role_handoff" / "run.py")
role_proof = util.module_from_spec(spec)
spec.loader.exec_module(role_proof)
PACKAGES = ("openai-agents", "langgraph", "langgraph-supervisor", "langchain-openai", "agno", "autogen-agentchat", "autogen-ext", "openai", "kairos-engine")


class Proxy:
    """HTTP locale: salva il corpo esatto, risponde da copione o contatori finti."""

    def __init__(self, replies=(), *, measure=None):
        self.replies = deque(replies)
        self.measure = measure
        self.bodies = []
        self.paths = []

    def __enter__(self):
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                owner.bodies.append(body)
                owner.paths.append(self.path)
                if self.path != "/v1/chat/completions" or (owner.measure is None and not owner.replies):
                    status, data = 500, {"error": "unexpected endpoint or exhausted script"}
                else:
                    status = 200
                    data = {"id": f"capture-{len(owner.bodies)}", "object": "chat.completion", "created": 0,
                            "model": body["model"], "choices": [{"index": 0, "finish_reason": "stop",
                            "message": {"role": "assistant", "content": "fake measurement"}}]}
                    if owner.measure:
                        data.update(owner.measure(body))
                    else:
                        message = owner.replies.popleft()
                        data["choices"][0].update(message={"role": "assistant", **message},
                            finish_reason="tool_calls" if message.get("tool_calls") else "stop")
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.thread = Thread(target=self.server.serve_forever)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


@contextmanager
def local_only():
    """Durante record nega connessioni diverse dal proxy loopback, anche telemetria."""
    original = socket.socket.connect
    original_resolve = socket.getaddrinfo

    def connect(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ("127.0.0.1", "::1"):
            raise RuntimeError(f"record forbids external network: {address[0]}")
        return original(sock, address)

    def resolve(host, *args, **kwargs):
        if host not in (None, "127.0.0.1", "::1", "localhost"):
            raise RuntimeError(f"record forbids external DNS: {host}")
        return original_resolve(host, *args, **kwargs)

    socket.socket.connect = connect
    socket.getaddrinfo = resolve
    try:
        yield
    finally:
        socket.socket.connect = original
        socket.getaddrinfo = original_resolve


def tool_answer(content, name, arguments, number):
    return {"content": content, "tool_calls": [{"id": f"handoff-{number}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)}}]}


def scripted_replies(arm, script):
    replies, labels = [], []
    for turn, step in enumerate(script, 1):
        if arm == "autogen":
            for role in role_proof.ROLES:
                replies.append({"content": step[role]})
                labels.append((turn, role))
        elif arm == "openai_agents":
            for index, role in enumerate(role_proof.ROLES):
                if role != "writer":
                    target = list(role_proof.ROLES)[index + 1]
                    answer = tool_answer(step[role], f"transfer_to_{target}", {}, len(replies))
                else:
                    answer = {"content": step[role]}
                replies.append(answer)
                labels.append((turn, role))
        else:
            for index, role in enumerate(("worker", "reviewer", "writer")):
                name = f"transfer_to_{role}" if arm == "langgraph" else "delegate_task_to_member"
                args = {} if arm == "langgraph" else {"member_id": role, "task": step["request"]}
                replies.extend([tool_answer(step["router"] if index == 0 else "", name, args, len(replies)),
                                {"content": step[role]}])
                labels.extend([(turn, "router"), (turn, role)])
            replies.append({"content": step["writer"]})
            labels.append((turn, "router"))
    return replies, labels


def record_openai(url, script, *, history_mode="native"):
    from agents import Agent, ModelSettings, OpenAIChatCompletionsModel, Runner, set_tracing_disabled
    from openai import AsyncOpenAI
    import asyncio

    set_tracing_disabled(True)

    async def play():
        async with AsyncOpenAI(base_url=url, api_key="local-record", max_retries=0,
                               http_client=httpx.AsyncClient(trust_env=False)) as client:
            model = OpenAIChatCompletionsModel(model="capture", openai_client=client)
            agents = {name: Agent(name=name, instructions=prompt, model=model,
                       model_settings=ModelSettings(temperature=0, max_tokens=16, parallel_tool_calls=False,
                           extra_body={"chat_template_kwargs": {"enable_thinking": False}}))
                      for name, prompt in role_proof.ROLES.items()}
            for before, after in zip(agents.values(), list(agents.values())[1:]):
                before.handoffs = [after]
            history = []
            for step in script:
                result = await Runner.run(agents["router"], [*history, {"role": "user", "content": step["request"]}],
                                          max_turns=8)
                assert result.final_output == step["writer"]
                # Runner accetta una lista di input scelta dal chiamante (HISTORY.md).
                if history_mode == "final":
                    history += [{"role": "user", "content": step["request"]},
                                {"role": "assistant", "content": result.final_output}]
                else:
                    history = result.to_input_list()
    asyncio.run(play())


def record_langgraph(url, script, *, history_mode="native"):
    from langchain_openai import ChatOpenAI
    from langgraph.prebuilt import create_react_agent
    from langgraph_supervisor import create_supervisor

    model = ChatOpenAI(model="capture", base_url=url, api_key="local-record", max_retries=0,
                       temperature=0, max_tokens=16, use_responses_api=False,
                       http_client=httpx.Client(trust_env=False),
                       extra_body={"chat_template_kwargs": {"enable_thinking": False}})
    agents = [create_react_agent(model, [], prompt=role_proof.ROLES[name], name=name)
              for name in ("worker", "reviewer", "writer")]
    graph = create_supervisor(agents, model=model, prompt=role_proof.ROLES["router"],
                              output_mode="last_message" if history_mode == "final" else "full_history").compile()
    history = []
    for step in script:
        result = graph.invoke({"messages": [*history, {"role": "user", "content": step["request"]}]},
                              {"recursion_limit": 40})
        assert result["messages"][-1].content == step["writer"]
        if history_mode == "final":
            history += [{"role": "user", "content": step["request"]},
                        {"role": "assistant", "content": result["messages"][-1].content}]
        else:
            history = result["messages"]


def record_agno(url, script, *, history_mode="native"):
    from agno.agent import Agent
    from agno.models.message import Message
    from agno.models.openai.like import OpenAILike  # Agno class for OpenAI-compatible servers: sends role system, not developer
    from agno.team import Team

    def model():
        return OpenAILike(id="capture", base_url=url, api_key="local-record", temperature=0, max_tokens=16,
                          extra_body={"chat_template_kwargs": {"enable_thinking": False}})

    members = [Agent(id=name, name=name, instructions=role_proof.ROLES[name], model=model(), telemetry=False)
               for name in ("worker", "reviewer", "writer")]
    team = Team(name="router", mode="coordinate", members=members, model=model(),
                instructions=role_proof.ROLES["router"], telemetry=False,
                share_member_interactions=True, determine_input_for_members=False)
    # La storia comune e' fornita come input; Agno aggiunge autonomamente deleghe e risultati.
    history = []
    for step in script:
        team.additional_input = [Message(**item) for item in history]
        for member in members:
            member.additional_input = [Message(**item) for item in history]
        response = team.run(step["request"], stream=False)
        # Agno concatena anche il testo del coordinatore emesso insieme alle tool call.
        assert response.messages[-1].content == step["writer"]
        history.extend([{"role": "user", "content": step["request"]},
                        {"role": "assistant", "content": step["writer"]}])


def record_autogen(url, script, *, history_mode="native"):
    from autogen_agentchat.agents import AssistantAgent
    from autogen_agentchat.teams import RoundRobinGroupChat
    from autogen_agentchat.messages import TextMessage
    from autogen_ext.models.openai import OpenAIChatCompletionClient
    import asyncio

    async def play():
        client = OpenAIChatCompletionClient(
            model="capture", base_url=url, api_key="local-record", max_retries=0,
            model_info={"vision": False, "function_calling": False, "json_output": False,
                        "family": "unknown", "structured_output": False},
            temperature=0, max_tokens=16, http_client=httpx.AsyncClient(trust_env=False),
            extra_body={"chat_template_kwargs": {"enable_thinking": False}})
        try:
            agents = [AssistantAgent(name=name, system_message=prompt, model_client=client)
                      for name, prompt in role_proof.ROLES.items()]
            # Quattro interventi per richiesta; la squadra conserva la storia tra run.
            team = RoundRobinGroupChat(agents, max_turns=4)
            history = []
            for step in script:
                task = step["request"]
                if history_mode == "final":
                    # reset() azzera anche i contesti degli agenti; run accetta TextMessage[].
                    if history:
                        await team.reset()
                    task = [*history, TextMessage(source="user", content=step["request"])]
                result = await team.run(task=task)
                assert result.messages[-1].content == step["writer"]
                history += [TextMessage(source="user", content=step["request"]),
                            result.messages[-1]]
        finally:
            await client.close()
    asyncio.run(play())


def record_user(script, history_mode):
    """Every call of one conversation, by arm."""
    arms = {}
    with local_only():
        for arm, driver in (("openai_agents", record_openai), ("langgraph", record_langgraph),
                            ("agno", record_agno), ("autogen", record_autogen)):
            replies, labels = scripted_replies(arm, script)
            with Proxy(replies) as proxy:
                driver(proxy.url, script, history_mode=history_mode)
                if proxy.replies or len(proxy.bodies) != len(labels):
                    raise RuntimeError(f"{arm}: script/request count mismatch")
                arms[arm] = [{"turn": turn, "role": role, "body": body}
                             for (turn, role), body in zip(labels, proxy.bodies)]
            print(f"record {arm}: {len(arms[arm])} calls", flush=True)
        arms["kairos"] = [{"turn": call["turn"], "role": call["role"], "body": common.request_body(
            "http://127.0.0.1/v1", "capture", call["messages"]["kairos"], 16, temperature=0)}
            for call in role_proof.build_calls(script)]
        # Il controllo singolo usa gli stessi gusci, senza orientamento o daimon.
        from kairos.core import context, llm
        from kairos.extensions.channels.openai_api import _history
        from types import SimpleNamespace
        history = []
        arms["plain_bare"], arms["plain_kairos"] = [], []
        for turn, step in enumerate(script, 1):
            system = context.DOVE_SONO_LE_ISTRUZIONI
            if history:
                system += llm.SEPARATORE_GUSCI + _history(history)
            system += llm.SEPARATORE_GUSCI + step["request"]
            head, material = llm.gusci_in_messaggi(SimpleNamespace(kairos_gusci_in_messaggi=True), system)
            messages = {
                "plain_bare": [{"role": "system", "content": role_proof.ROLES["writer"]},
                               *history, {"role": "user", "content": step["request"]}],
                "plain_kairos": [{"role": "system", "content": head},
                    *({"role": "user", "content": item.content} for item in material or []),
                    {"role": "user", "content": role_proof.ROLES["writer"]}]}
            for arm, batch in messages.items():
                arms[arm].append({"turn": turn, "role": "writer", "body": common.request_body(
                    "http://127.0.0.1/v1", "capture", batch, 16, temperature=0)})
            history += [{"role": "user", "content": step["request"]}, {"role": "assistant", "content": step["writer"]}]
    return arms


def record(history_mode="native", turns=10, users=1):
    os.environ["AGNO_TELEMETRY"] = "false"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    if users < 1:
        raise ValueError("--users must be at least 1")
    scripts = [conversation(turns, user) for user in range(1, users + 1)]
    capture = {"proof": "framework_handoff_record", "history": history_mode, "versions": {p: metadata.version(p) for p in PACKAGES},
               "engine": common.engine_version(), "turns": turns}
    if users == 1:  # the file of a single user keeps its original shape; a call without "user" belongs to user 1
        return {**capture, "script": scripts[0], "arms": record_user(scripts[0], history_mode)}
    arms = {}
    for user, script in enumerate(scripts, 1):
        for arm, calls in record_user(script, history_mode).items():
            arms.setdefault(arm, []).extend({"user": user, **call} for call in calls)
    return {**capture, "users": users, "scripts": scripts, "arms": arms}


def compute(records, *, complete=True):
    arms = {arm: common.totals([row for row in records if row["arm"] == arm])
            for arm in dict.fromkeys(row["arm"] for row in records)}

    def measured(arm):
        total = arms.get(arm, {})
        if not complete or not total or total["calls_without_usage"] or total["calls_without_cached_tokens"]:
            return None
        return total["recomputed_tokens"]

    for name, total in arms.items():
        total["ratio_recomputed_over_kairos"] = common.ratio(measured(name), measured("kairos"))
        rows = [row for row in records if row["arm"] == name]
        total["users"] = {user: common.totals([row for row in rows if row.get("user", 1) == user])
                          for user in sorted({row.get("user", 1) for row in rows})}
    return {"arms": arms, "ratio_plain_bare_over_plain_kairos": common.ratio(
        measured("plain_bare"), measured("plain_kairos"))}


def replay(capture, base_url, model, *, dry_run=False, key=""):
    records, error = [], None
    with httpx.Client(timeout=1800, trust_env=False) as client:
        try:
            for arm, calls in capture["arms"].items():
                for call in interleaved(calls):
                    # Unica sostituzione: identificatore del modello richiesto dall'operatore.
                    body = {**call["body"], "model": model}
                    row, answer = common.post_chat(client, base_url, key, body, arm)
                    records.append({"arm": arm, "user": call.get("user", 1), "turn": call["turn"], "role": call["role"],
                                    **row, "answer": answer})
                print(f"replay {arm}: {len(calls)} calls", flush=True)
        except (httpx.HTTPError, RuntimeError) as exc:
            error = f"{type(exc).__name__}: {exc}"
    return {"proof": "framework_handoff", **common.engine_version(), "versions": capture["versions"],
            "date_utc": datetime.now(timezone.utc).isoformat(), "model": model,
            "server_host": common.server_host(base_url), "dry_run": dry_run, "error": error,
            "users": capture.get("users", 1),
            "totals": compute(records, complete=error is None), "calls": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    rec = sub.add_parser("record")
    rec.add_argument("--history", choices=("native", "final"), default="native")
    rec.add_argument("--output", type=Path, default=Path("requests.json"))
    rec.add_argument("--turns", type=int, default=10, help="scambi del copione fisso (1-40)")
    rec.add_argument("--users", type=int, default=1, help="separate conversations, replayed interleaved turn by turn")
    rep = sub.add_parser("replay")
    rep.add_argument("--input", type=Path, default=Path("requests.json"))
    rep.add_argument("--output", type=Path, default=Path("measurement.json"))
    rep.add_argument("--base-url")
    rep.add_argument("--model", required=True)
    rep.add_argument("--api-key-env", default="")
    rep.add_argument("--dry-run", action="store_true", help="solo server HTTP finto locale, contatori inventati")
    args = parser.parse_args()
    if args.command == "record":
        result = record(args.history, args.turns, args.users)
    else:
        capture = json.loads(args.input.read_text())
        if args.dry_run:
            transport = common.fake_transport()
            with httpx.Client(transport=transport) as client:
                def measure(body):
                    return client.post("http://fake/v1/chat/completions", json=body).json()
                with Proxy(measure=measure) as server:
                    result = replay(capture, server.url, args.model, dry_run=True)
        else:
            if not args.base_url:
                parser.error("replay requires --base-url (or --dry-run)")
            key = os.environ[args.api_key_env] if args.api_key_env else ""
            result = replay(capture, args.base_url, args.model, key=key)
        result["input"] = str(args.input)
        result["command"] = " ".join(sys.argv)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(f"{'DRY RUN — invented counters. ' if result.get('dry_run') else ''}Saved {args.output}")
    return int(bool(result.get("error")))


if __name__ == "__main__":
    raise SystemExit(main())
