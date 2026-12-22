"""Self-analysis reads a code-built digest: bounded calls, citable steps, no prompt copies."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kairos import config
from kairos.core import llm
from kairos.extensions.hooks import gnothi_autoanalisi as gnothi
from kairos.extensions.observability import traccia_gusci

SECRET_PROMPT = "SYSTEM-PROMPT-COPY-MARKER"
LATE_RESULT = "LATE-TEST-RESULT-MARKER"
CAP = 5


def _box(folder: Path, steps: int) -> Path:
    """A large black box: full model requests interleaved with client tool results."""
    rows = []
    messages = [{"role": "system", "content": SECRET_PROMPT + " instructions " * 1500}]
    for n in range(steps):
        call_id = f"call_{n}"
        messages = messages + [
            {"role": "assistant", "content": "",
             "tool_calls": [{"id": call_id, "type": "function",
                             "function": {"name": "bash", "arguments": json.dumps({"command": f"pytest -q t{n}.py"})}}]},
            {"role": "tool", "tool_call_id": call_id,
             "content": ("x" * 4000) + (f" {LATE_RESULT} 1 passed" if n == steps - 1 else " 1 failed")},
        ]
        rows.append({"turno_id": 1, "fase": "C:worker", "richiesta": {"model": "m", "messages": messages[-40:]},
                     "risposta": {"choices": [{"finish_reason": "tool_calls", "message": {"content": "next"}}]}})
        rows.append({"tipo": "guardia", "fase": "?", "nome": "engine.guard", "dettaglio": f"check {n}"})
    path = folder / "20990101-000000-1-1.scatola.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


@pytest.fixture
def run(monkeypatch, tmp_path):
    prompts: list[str] = []
    answers = iter(f"Hypothesis {i}: [step 1]." for i in range(10_000))

    def fake(model_id, prompt, system="", **kwargs):
        size = len(json.dumps({"system": system, "prompt": prompt}, ensure_ascii=False).encode())
        assert size + kwargs["max_tokens"] + 2048 < 65536
        prompts.append(prompt)
        return next(answers)

    box = _box(tmp_path, 300)
    monkeypatch.setattr(config, "AUTOANALISI_MODELLO", "localrouter:fake")
    monkeypatch.setattr(traccia_gusci, "scatola_del_turno", lambda: box)
    monkeypatch.setattr(gnothi, "_finestra", lambda model: 65536)
    monkeypatch.setattr(llm, "complete_one", fake)
    return box, prompts


def test_large_box_costs_at_most_the_cap(run):
    box, prompts = run
    assert box.stat().st_size > 3_000_000
    gnothi.analizza(None, None)
    assert 1 <= len(prompts) <= CAP
    assert len(list(box.parent.glob("autoanalisi_*.md"))) == 1


def test_digest_lines_carry_step_numbers(run):
    box, prompts = run
    gnothi.analizza(None, None)
    lines = [line for prompt in prompts for line in prompt.split("Trace digest:\n", 1)[-1].splitlines()]
    assert lines and all(re.match(r"\[steps? \d+", line) for line in lines)
    # The last step and the comparison both point at citable steps.
    assert any(line.startswith(f"[step {2 * 300 - 1}] ") for line in lines)
    assert re.search(r"\[step \d+\] \"pytest -q t299\.py\"", prompts[-1])


def test_prompts_are_references_not_copies(run):
    box, prompts = run
    gnothi.analizza(None, None)
    joined = "\n".join(prompts)
    assert SECRET_PROMPT not in joined
    assert re.search(r"<prompt sha256:[0-9a-f]{12} \d+ chars>", joined)
    assert LATE_RESULT in joined


def test_second_entry_keeps_the_first_report(run):
    box, prompts = run
    gnothi.analizza(None, None)
    first = {p: p.read_text(encoding="utf-8") for p in box.parent.glob("autoanalisi_*.md")}
    gnothi.analizza(None, None)
    reports = sorted(box.parent.glob("autoanalisi_*.md"))
    assert len(first) == 1 and len(reports) == 2
    for path, text in first.items():
        assert path.read_text(encoding="utf-8") == text
