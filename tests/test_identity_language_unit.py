"""Remembered names use request-localized templates without model calls."""
from __future__ import annotations

import pytest

from kairos.core import llm
from kairos.core.router_engine import esegui_turno


@pytest.mark.parametrize("tail", [None, ""])
@pytest.mark.parametrize("reply", ["unknown", "localized"])
@pytest.mark.parametrize("name", [
    "Ada", "Marco De Luca", "Luca Di Marco", "Anna Della Valle",
    "Maria La Rosa", "Gianni Del Piero", "Rose",
])
@pytest.mark.parametrize("question,lang,template", [
    ("Come mi chiamo?", "en", "Ti chiami {name}."),
    ("What is my name?", "it", "Your name is {name}."),
])
def test_remembered_name_uses_request_language(monkeypatch, tail, reply, name, question, lang, template):
    calls = []

    def translate(*args, **kwargs):
        # Count before any failure: the translation wrapper catches exceptions.
        calls.append((args, kwargs))
        return "Unexpected translation.", "fake"

    monkeypatch.setattr(llm, "complete_role", translate)
    expected = template.format(name=name)
    answer = esegui_turno(
        guscio_a="A", contesto=f"## Memory:\n- mi chiamo {name}",
        richiesta=question, prompt_empatico="D", sovracontesto="",
        coda_volatile=tail, lang=lang,
        esecutore=lambda *_: expected if reply == "localized" else "Unknown.",
    )
    assert answer == expected
    assert calls == []


def test_identity_catalog_is_bundled_and_overridable(monkeypatch, tmp_path):
    from kairos import config
    from kairos.core.messaggi import __ as msg

    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    assert msg("router.identita_ricordata", "it", name="Rose") == "Ti chiami Rose."
    assert msg("router.identita_ricordata", "en", name="Rose") == "Your name is Rose."
    assert msg("router.identita_ricordata", "xx", name="Rose") == "Your name is Rose."
    local = config.DATA_DIR / "interfaccia"
    local.mkdir(parents=True)
    (local / "it.yaml").write_text(
        'messages:\n  router:\n    identita_ricordata: "Name: {name}"\n', encoding="utf-8",
    )
    assert msg("router.identita_ricordata", "it", name="Rose") == "Name: Rose"
