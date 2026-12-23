"""Blind test: safety cap on corrective restarts in the free (endpoint) policy.

Written from the case description only. In the free policy, with neither a
client step budget nor a turn deadline, a judge that never accepts used to keep
the worker -> judge -> worker loop going forever. Expected now: the worker runs
exactly cap + 1 rounds (first round plus cap restarts), then the turn ends by
itself with an answer saying the work could not be confirmed complete. A turn
deadline or a client step budget, when given, decides instead of the cap.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from kairos import config
from kairos.core import client_tools
from kairos.core.router_engine import esegui_turno

# As in production: the real Dedalo is loaded before the turn.
import kairos.extensions.daimones.core.dedalo.dedalo  # noqa: E402,F401
from tests.test_d3_cieco_unit import (  # noqa: F401  (fixture reused by name)
    _con_analisi,
    _registra_dedalo,
    clean_registries,
)

CAP_ENV = "KAIROS_DEDALO_RESTART_CAP"
# Hard bound so a missing cap turns into a red test instead of a hang.
SAFETY_ROUNDS = 40
NOT_DONE_VERDICT = (
    "OUTCOME: NOT DONE\n"
    "SIGNAL: pytest exit_code=1 on test_app.py::test_value\n"
    "HYPOTHESIS: the function returns the wrong value\n"
    "DEDALO_TASK: fix app.py and rerun pytest"
)
UNREADABLE_VERDICT = "I had a look at the files and the situation is what it is."
FINAL_D_TEXT = "Here is the outcome of the work."
NOT_CONFIRMED = re.compile(
    r"not\b[^.\n]{0,40}\bconfirm|unconfirmed|could not\b[^.\n]{0,30}\bconfirm"
    r"|cannot\b[^.\n]{0,30}\bconfirm|not\b[^.\n]{0,20}\bcomplete\b|incomplete|unverified"
    r"|non\b[^.\n]{0,40}\bconfermat",
    re.IGNORECASE,
)


class Runaway(AssertionError):
    """Raised by the fake model when the loop goes past the safety bound."""


@pytest.fixture(autouse=True)
def _free_policy(monkeypatch):
    """Free policy, no caller limits, corrective loop on: the case's starting point."""
    for name, value in (
        ("DEDALO_PRIMA_STESURA", False),
        ("DEDALO_FRESCO_PRIMA", False),
        ("DEDALO_SANDBOX", False),
        ("TEMPO_TURNO_S", 0.0),
        ("DEMIURGO_CORREGGE_DEDALO", True),
        ("DEMIURGO_SCRIVE_PROMPT", False),
    ):
        monkeypatch.setattr(config, name, value, raising=False)


def _set_cap(monkeypatch, cap: int) -> None:
    monkeypatch.setenv(CAP_ENV, str(cap))
    monkeypatch.setattr(config, "DEDALO_RESTART_CAP", cap, raising=False)


def _fake_bridge(monkeypatch, remaining_steps: int | None) -> client_tools.ClientBridge:
    """A client that executes every tool call at once and answers «ok»."""
    bridge = client_tools.ClientBridge(tools=[{
        "type": "function", "function": {
            "name": "bash", "description": "Run a shell command.",
            "parameters": {"type": "object", "properties": {"command": {"type": "string"}},
                           "required": ["command"]},
        },
    }])
    bridge.remaining_steps = remaining_steps

    def call(name, arguments, *, heartbeat=False, observation=False, review_completion=False):
        if not (heartbeat or observation):
            bridge.completed_calls += 1
        # Each round's output differs, so every round brings new evidence to the judge.
        return f"exit_code=1\nFAILED test_app.py::test_value (call {bridge.completed_calls})"

    monkeypatch.setattr(bridge, "call", call)
    return bridge


class _Turn:
    """Fake model: the worker always reports work, the judge never accepts."""

    def __init__(self, verdict: str, accept_after: int | None = None) -> None:
        self.verdict = verdict
        self.accept_after = accept_after
        self.phases: list[str] = []

    @property
    def worker_rounds(self) -> int:
        """Worker rounds = runs of worker calls separated by judge calls."""
        rounds, previous = 0, ""
        for phase in self.phases:
            if phase == "C:dedalo" and previous != "C:dedalo":
                rounds += 1
            if phase in ("C:dedalo", "C:demiurgo"):
                previous = phase
        return rounds

    def model(self, _system: str, _instruction: str, name: str) -> str:
        self.phases.append(name)
        if self.worker_rounds > SAFETY_ROUNDS:
            raise Runaway(f"corrective loop never stopped: {self.worker_rounds} rounds")
        if name == "orientamento":
            return "HANDOFF dedalo: fix the program"
        if name == "C:dedalo":
            bridge = client_tools.active()
            if bridge is not None:
                bridge.call("bash", {"command": f"python -m pytest -q -k value_{self.worker_rounds}"})
            return "SUMMARY: changed app.py and ran pytest"
        if name == "C:demiurgo":
            if self.accept_after is not None and self.worker_rounds >= self.accept_after:
                return "OUTCOME: DONE\nSIGNAL: pytest exit_code=0\nHYPOTHESIS: fixed"
            return self.verdict
        if name == "D":
            return FINAL_D_TEXT
        raise AssertionError(name)

    def run(self) -> str:
        return esegui_turno(
            guscio_a="A", contesto="B", coda_volatile="ORA",
            richiesta="Fix the code in app.py so that pytest passes.",
            prompt_empatico="D", sovracontesto="", cappello_c="C", cappello_d="D",
            esecutore=_con_analisi(self.model),
            daimon_disponibili={"dedalo": "CAPPELLO-DEDALO", "demiurgo": "CAPPELLO-DEMIURGO"},
            daimon_eredita_ab=True,
        )


def _run(monkeypatch, turn: _Turn, mode: str, remaining_steps: int | None = None) -> str:
    if mode == "local":
        return turn.run()
    token = client_tools.BRIDGE.set(_fake_bridge(monkeypatch, remaining_steps))
    try:
        return turn.run()
    finally:
        client_tools.BRIDGE.reset(token)


def _run_capped(monkeypatch, turn: _Turn, mode: str) -> str:
    """Run the turn; a runaway (also wrapped by the engine) fails the test clearly."""
    try:
        return _run(monkeypatch, turn, mode)
    except Exception as exc:  # the engine wraps model errors in TurnoInterrotto
        cause = exc
        while cause is not None and not isinstance(cause, Runaway):
            cause = cause.__cause__
        if cause is not None:
            pytest.fail(f"no cap: {cause} (phases tail {turn.phases[-6:]})")
        raise


MODES = ["local", "client"]
VERDICTS = [pytest.param(NOT_DONE_VERDICT, id="not_done"),
            pytest.param(UNREADABLE_VERDICT, id="unreadable")]


@pytest.mark.parametrize("verdict", VERDICTS)
def test_local_shell_loop_ends_after_exactly_cap_plus_one_rounds(monkeypatch, clean_registries, verdict):
    """Kairos's own machine, no cage, no caller limits: first round + cap restarts, then stop."""
    _registra_dedalo(clean_registries)
    _set_cap(monkeypatch, 3)
    turn = _Turn(verdict)

    answer = _run_capped(monkeypatch, turn, "local")

    assert turn.worker_rounds == 3 + 1, turn.phases
    assert isinstance(answer, str) and answer.strip()


@pytest.mark.parametrize("verdict", VERDICTS)
def test_client_loop_never_goes_past_cap(monkeypatch, clean_registries, verdict):
    """Client-executed tools, no step budget, no deadline: never more than cap + 1 rounds."""
    _registra_dedalo(clean_registries)
    _set_cap(monkeypatch, 1)
    turn = _Turn(verdict)

    answer = _run_capped(monkeypatch, turn, "client")

    assert 1 <= turn.worker_rounds <= 1 + 1, turn.phases
    assert isinstance(answer, str) and answer.strip()


@pytest.mark.parametrize("mode", MODES)
def test_final_answer_says_work_not_confirmed_complete(monkeypatch, clean_registries, mode):
    _registra_dedalo(clean_registries)
    _set_cap(monkeypatch, 2)
    turn = _Turn(NOT_DONE_VERDICT)

    answer = _run_capped(monkeypatch, turn, mode)

    assert NOT_CONFIRMED.search(answer), answer
    assert not answer.strip().startswith("OUTCOME: DONE")
    assert answer.strip() != FINAL_D_TEXT


def test_default_cap_is_ten_when_env_unset(monkeypatch, clean_registries):
    _registra_dedalo(clean_registries)
    monkeypatch.delenv(CAP_ENV, raising=False)
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k != CAP_ENV}
    shown = subprocess.run(
        [sys.executable, "-c", "from kairos import config; print(config.DEDALO_RESTART_CAP)"],
        cwd=root, env=env, capture_output=True, text=True, timeout=120,
    )
    assert shown.stdout.strip() == "10", shown.stdout + shown.stderr
    monkeypatch.setattr(config, "DEDALO_RESTART_CAP", 10, raising=False)
    turn = _Turn(NOT_DONE_VERDICT)

    _run_capped(monkeypatch, turn, "local")

    assert turn.worker_rounds == 10 + 1, turn.phases


def test_env_value_reaches_config(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    shown = subprocess.run(
        [sys.executable, "-c", "from kairos import config; print(config.DEDALO_RESTART_CAP)"],
        cwd=root, env={**os.environ, CAP_ENV: "4"}, capture_output=True, text=True, timeout=120,
    )
    assert shown.stdout.strip() == "4", shown.stdout + shown.stderr


@pytest.mark.parametrize("mode", MODES)
def test_judge_done_before_cap_ends_turn_as_usual(monkeypatch, clean_registries, mode):
    _registra_dedalo(clean_registries)
    _set_cap(monkeypatch, 5)
    turn = _Turn(NOT_DONE_VERDICT, accept_after=2)

    answer = _run(monkeypatch, turn, mode)

    assert turn.worker_rounds == 2, turn.phases
    assert "D" in turn.phases
    assert FINAL_D_TEXT in answer


@pytest.mark.parametrize("mode", MODES)
def test_turn_deadline_decides_not_the_cap(monkeypatch, clean_registries, mode):
    """With a long deadline the loop outlives the cap (1): the judge accepts at round 3."""
    _registra_dedalo(clean_registries)
    _set_cap(monkeypatch, 1)
    monkeypatch.setattr(config, "TEMPO_TURNO_S", 3600.0, raising=False)
    turn = _Turn(NOT_DONE_VERDICT, accept_after=3)

    _run(monkeypatch, turn, mode)

    assert turn.worker_rounds == 3, turn.phases


def test_client_step_budget_decides_not_the_cap(monkeypatch, clean_registries):
    """A client step budget with steps left keeps the loop going past the cap (1)."""
    _registra_dedalo(clean_registries)
    _set_cap(monkeypatch, 1)
    turn = _Turn(NOT_DONE_VERDICT, accept_after=4)

    _run(monkeypatch, turn, "client", remaining_steps=1000)

    assert turn.worker_rounds == 4, turn.phases
