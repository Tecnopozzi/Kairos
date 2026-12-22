"""Blind tests for the Gnothi self-analysis digest, written from the spec only.

Spec: deterministic digest of the black box (one entry per step, every line
citable as ``[step N]``, prompts replaced by a short reference, long outputs
kept as head and tail); at most ``MAX_CHIAMATE`` (5) model calls whatever the
trace size, with the omission of middle steps stated in the digest; a second
entry into the final phase keeps the first report; feature off by default.
Everything goes through the hook registered on ``before_delivery``.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from kairos import config
from kairos.core import llm
from kairos.extensions.hooks import gnothi_autoanalisi as gnothi
from kairos.extensions.observability import traccia_gusci

STEPS = 3000
PROMPT_MARK = "PROMPTLEAK"
STEP_MARK = re.compile(r"TRC(\d+)X")
STEP_REF = re.compile(r"\[(?:step|passo) (\d+)\]")
OMISSION = re.compile(r"omit|omiss|omess|skipp|saltat", re.IGNORECASE)


def _line(n: int) -> dict[str, Any]:
    """One synthetic black-box line in the real format; step n = JSONL line n."""
    base = {"quando": "2026-12-22T10:00:00.000+00:00", "turno_id": "1",
            "fase": "C:dedalo", "ciclo_n": None, "run_id": "cieco"}
    kind = n % 3
    if kind == 0:
        prompt = f"{PROMPT_MARK} shell A instructions for call {n}. " * 150
        return {**base, "url": "https://example.invalid/v1/chat/completions", "ms": 1200.0,
                "richiesta": {"model": "qwen", "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": f"{PROMPT_MARK} task text repeated {n}"}]},
                "risposta": {"choices": [{"finish_reason": "stop", "message": {
                    "role": "assistant", "content": f"TRC{n}X model answer"}}]},
                "segnalibro": False}
    if kind == 1:
        output = "\n".join(f"TRC{n}X output line {i} " + "x" * 40 for i in range(120))
        return {**base, "tipo": "dedalo_esecuzione", "comando": ["pytest", "-q"],
                "exit_code": 1, "output": output, "stdout": output, "stderr": ""}
    return {**base, "tipo": "guardia", "nome": "router.guard", "dettaglio": f"TRC{n}X guard fired"}


def _write_box(path: Path, first: int, last: int) -> None:
    with path.open("a", encoding="utf-8") as f:
        for n in range(first, last + 1):
            f.write(json.dumps(_line(n), ensure_ascii=False) + "\n")


class _FakeModel:
    """Counts calls and records every string the model receives."""

    def __init__(self, answer: str = "No demonstrated failure. [step 1]") -> None:
        self.calls: list[str] = []
        self.answer = answer

    def __call__(self, *args: Any, **kwargs: Any) -> str:
        self.calls.append("\n".join(str(v) for v in (*args, *kwargs.values()) if isinstance(v, str)))
        if len(self.calls) > 500:  # the old paginated reader would make thousands
            raise RuntimeError("too many model calls")
        return self.answer


@pytest.fixture
def hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    box = tmp_path / "20261222-100000-1-1.scatola.jsonl"
    fake = _FakeModel()
    monkeypatch.setattr(config, "AUTOANALISI_MODELLO", "fake-gnothi")
    monkeypatch.setattr(config, "CONTESTO_TOKEN", 32768)
    monkeypatch.setattr(traccia_gusci, "scatola_del_turno", lambda: box)
    for name in ("complete_one", "complete_role", "complete_on_server"):
        monkeypatch.setattr(llm, name, fake, raising=False)
    from kairos.extensions.daimones.core.hodegos import hodegos
    monkeypatch.setattr(hodegos, "catalogo", lambda *a, **k: [])
    return box, fake


def _reports(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.name.startswith("autoanalisi") and p.suffix == ".md")


def test_max_chiamate_is_five() -> None:
    assert gnothi.MAX_CHIAMATE == 5


def test_huge_trace_capped_calls_no_prompts_every_line_cited(hook) -> None:
    box, fake = hook
    _write_box(box, 1, STEPS)
    gnothi.analizza({}, None)

    assert fake.calls, "the hook never called the model"
    assert len(fake.calls) <= 5, f"{len(fake.calls)} model calls for {STEPS} steps"
    received = "\n".join(fake.calls)
    assert PROMPT_MARK not in received, "prompt text from the trace reached the model"

    seen: set[int] = set()
    for line in received.splitlines():
        marks = {int(m) for m in STEP_MARK.findall(line)}
        if not marks:
            continue
        refs = {int(r) for r in STEP_REF.findall(line)}
        assert refs, f"digest line without [step N]: {line[:160]!r}"
        assert marks <= refs, f"line cites {refs} but carries step {marks}: {line[:160]!r}"
        seen |= marks
    assert seen, "no trace step reached the model"
    if len(seen) < STEPS:
        assert OMISSION.search(received), "middle steps omitted without saying so"
    assert _reports(box.parent), "no report written"


def test_second_entry_keeps_first_report(hook) -> None:
    box, fake = hook
    _write_box(box, 1, 12)
    fake.answer = "FIRST-ANALYSIS [step 3]"
    gnothi.analizza({}, None)
    first = _reports(box.parent)
    assert len(first) == 1
    first_text = first[0].read_text(encoding="utf-8")
    assert "FIRST-ANALYSIS" in first_text

    _write_box(box, 13, 30)
    fake.answer = "SECOND-ANALYSIS [step 20]"
    gnothi.analizza({}, None)
    both = _reports(box.parent)
    assert len(both) == 2, f"expected two reports, got {[p.name for p in both]}"
    assert first[0].read_text(encoding="utf-8") == first_text, "first report overwritten"
    assert any("SECOND-ANALYSIS" in p.read_text(encoding="utf-8") for p in both if p != first[0])


def test_off_by_default_no_model_calls(tmp_path: Path) -> None:
    box = tmp_path / "20261222-100000-1-1.scatola.jsonl"
    _write_box(box, 1, 30)
    code = f"""
from kairos.core import llm
from kairos.extensions.observability import traccia_gusci
from kairos.extensions.hooks import gnothi_autoanalisi as g
from pathlib import Path
calls = []
for name in ("complete_one", "complete_role", "complete_on_server"):
    setattr(llm, name, lambda *a, **k: calls.append(1) or "x")
traccia_gusci.scatola_del_turno = lambda: Path({str(box)!r})
g.analizza({{}}, None)
print("CALLS", len(calls), "REPORTS", len(list(Path({str(tmp_path)!r}).glob("autoanalisi*"))))
"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("KAIROS_AUTOANALISI")}
    env["KAIROS_PROJECT_DIR"] = str(tmp_path)  # no .env: code defaults only
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                         text=True, timeout=300, cwd=tmp_path)
    assert out.returncode == 0, out.stderr[-2000:]
    assert "CALLS 0 REPORTS 0" in out.stdout
