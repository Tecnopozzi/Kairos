"""Self-analysis never sends project secrets from the black box to the analysis model."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from kairos import config
from kairos.core import llm
from kairos.extensions.hooks import gnothi_autoanalisi as gnothi
from kairos.extensions.observability import traccia_gusci

GH = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
AWS = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
NETRC = "Netrc-Pass-9f8e7d"
LOWER = "lowercase-secret-4242"
DIFF = "diff-secret-7777"
ASK = "request-secret-5555"
SECRETS = (GH, AWS, NETRC, LOWER, DIFF, ASK)


def _box(folder: Path) -> Path:
    output = (f"cat ~/.netrc\nmachine github.com login me password {NETRC}\n"
              f"AWS_SECRET_ACCESS_KEY={AWS}\nremote: https://x/{GH}\n")
    rows = [
        {"tipo": "chiesto", "testo": f"deploy with --token={ASK} please"},
        {"comando": ["bash", "-c", "env"], "exit_code": 0, "stdout": output, "stderr": ""},
        {"nome": "shell", "argomenti": {"command": "cat cfg"}, "risultato": f"db.password: {LOWER}"},
        {"tipo": "guardia", "dettaglio": output},
        {"richiesta": {"messages": [
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "function": {"name": "bash", "arguments": json.dumps({"command": "env"})}}]},
            {"role": "tool", "tool_call_id": "c1", "content": output}]},
         "risposta": {"choices": [{"finish_reason": "stop", "message": {"content": "done"}}]}},
    ]
    path = folder / "20990101-000000-1-1.scatola.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


@pytest.fixture
def prompts(monkeypatch, tmp_path):
    sent: list[str] = []

    def fake(model_id, prompt, system="", **kwargs):
        sent.append(system + prompt)
        return "Hypothesis: [step 1]."

    box = _box(tmp_path)
    monkeypatch.setattr(config, "AUTOANALISI_MODELLO", "localrouter:fake")
    monkeypatch.setattr(traccia_gusci, "scatola_del_turno", lambda: box)
    monkeypatch.setattr(gnothi, "_finestra", lambda model: 65536)
    monkeypatch.setattr(llm, "complete_one", fake)
    from kairos.core import guardia_uscita
    monkeypatch.setattr(guardia_uscita, "stato_estensioni",
                        lambda: {"delivery_diff": f"+API_KEY={DIFF}\n+print(1)\n"})
    gnothi.analizza(None, None)
    report = next(tmp_path.glob("autoanalisi_*.md")).read_text(encoding="utf-8")
    return sent, report


def test_no_secret_reaches_the_model(prompts):
    sent, _ = prompts
    assert sent
    for secret in SECRETS:
        assert not any(secret in p for p in sent), secret


def test_no_secret_in_the_report(prompts):
    _, report = prompts
    for secret in SECRETS:
        assert secret not in report, secret


def test_evidence_survives_masking(prompts):
    sent, _ = prompts
    assert "AWS_SECRET_ACCESS_KEY=" in sent[0] and "[step 2]" in sent[0]
