"""One-token call after an answer: the next turn's prefix enters the model server's cache while the user reads.

The turn that just closed is cached as «request, task at the bottom, generated answer»; the next turn sends
the same exchange as one clean history shell. This call sends head + history shells, the new one included,
so the server processes that shell before the user writes again. No shell changes: the next turn sends the
same bytes with or without it, and a server that holds another history just ignores it.
"""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

import httpx
from agno.models.message import Message

from kairos import config
from kairos.core import llm
from kairos.extensions.observability import inferenze

logger = logging.getLogger("kairos.openai_api")
PHASE = "next_turn_bookmark"
# The server leaves its checkpoint where the last message starts: a dot stands where the new request will go.
_PLACEHOLDER = "."


def wanted(call: dict[str, Any]) -> bool:
    """`auto` calls only a server that answers with llama.cpp `timings`: no paid API sends them."""
    return bool(call.get("timings")) if config.NEXT_TURN_BOOKMARK == "auto" else config.NEXT_TURN_BOOKMARK == "on"


@dataclass
class NextTurnBookmark:
    """The call of one closed turn: `start` never waits for it, `cancel` drops its connection."""

    request: httpx.Request  # the turn's last model request: address, headers, model and parameters
    model: Any
    head: str
    history: Callable[[], str]
    expected: list[dict[str, Any]]  # the conversation a next turn must continue to be charged for the call
    calls: list[dict[str, Any]] = field(default_factory=list)
    _cancelled: threading.Event = field(default_factory=threading.Event)
    _network: Any = None

    def start(self) -> None:
        threading.Thread(target=self._send, name="next-turn-bookmark", daemon=True).start()

    def cancel(self) -> None:
        """The server is needed by a user: close the socket, wait for nothing."""
        from kairos.extensions.providers.aion_stream import _spegni

        self._cancelled.set()
        _spegni(self._network)

    def _trace(self, event: str, info: dict[str, Any]) -> None:
        if event.endswith(("connect_tcp.complete", "start_tls.complete")):
            self._network = info["return_value"]
        if self._cancelled.is_set():
            raise ConnectionAbortedError("bookmark cancelled")

    def _body(self) -> bytes:
        head, shells = llm.gusci_in_messaggi(
            self.model, llm.SEPARATORE_GUSCI.join((self.head, self.history())))
        messages = [Message(role="system", content=head), *(shells or []),
                    Message(role="user", content=_PLACEHOLDER)]
        body = json.loads(self.request.content)
        body["messages"] = [self.model._format_message(message) for message in messages]
        body["max_completion_tokens" if "max_completion_tokens" in body else "max_tokens"] = 1
        body["stream"] = False
        body.pop("stream_options", None)
        return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    def _send(self) -> None:
        from kairos.extensions.providers.localrouter import _client_localrouter

        try:
            headers = httpx.Headers(self.request.headers)
            headers.pop("content-length", None)
            headers.pop("transfer-encoding", None)
            # A client of its own: a pooled connection could not be closed without touching the turns.
            with inferenze.etichetta(PHASE), inferenze.capture_usage() as usage, _client_localrouter() as client:
                client.send(httpx.Request(
                    self.request.method, self.request.url, headers=headers, content=self._body(),
                    extensions={**self.request.extensions, "kairos_segnalibro": True, "trace": self._trace}))
            self.calls.extend(usage["calls"])
        except Exception as exc:  # noqa: BLE001 - the answer is already out, the next turn works without this
            if not self._cancelled.is_set():
                logger.warning("next turn bookmark failed: %s", type(exc).__name__)
