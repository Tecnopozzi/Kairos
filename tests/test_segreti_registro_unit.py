"""Credentials read by the client never reach the black box, the logs or the API errors in clear."""
from __future__ import annotations

import json
import logging

import pytest

from kairos import config

VALUE = "opaqueVALUE1234567890"


@pytest.mark.parametrize("text", [
    f"[default]\naws_access_key_id = AKIAIOSFODNN7EXAMPLE\naws_secret_access_key = {VALUE}\n",
    f"aws_session_token={VALUE}",
    f"machine example.com login luca password {VALUE}",
    f"machine example.com\n  login luca\n  password {VALUE}\n",
    f'1: {{"auths": {{"ghcr.io": {{"auth": "{VALUE}"}}}}}}',
    f"db.password: {VALUE}",
    f"Api-Key = {VALUE}",
])
@pytest.mark.parametrize("layer", ["cliduco", "registro"])
def test_client_read_credentials_are_redacted(text, layer):
    from kairos.extensions.daimones.core.cliduco import cliduco
    from kairos.extensions.observability import registro

    redact = cliduco.oscura if layer == "cliduco" else registro.maschera
    assert VALUE not in redact(text)


def test_docker_config_parsed_as_json_hides_auth():
    from kairos.extensions.observability import registro

    text = json.dumps({"auths": {"ghcr.io": {"auth": VALUE}}, "credsStore": "desktop"})
    masked = registro.maschera(text)
    assert VALUE not in masked and "desktop" in masked


@pytest.mark.parametrize("text", ["cache_key=abc", "max_tokens: 100", "author: Luca", "the password reset page"])
def test_ordinary_names_stay_visible(text):
    from kairos.extensions.daimones.core.cliduco import cliduco

    assert cliduco.oscura(text) == text


def test_configured_inbound_key_is_redacted_from_model_bodies(monkeypatch):
    from kairos.extensions.daimones.core.cliduco import cliduco

    key = "inbound-key-" + VALUE
    monkeypatch.setattr(config, "OPENAI_API_KEY_INBOUND", key)
    cliduco._ricorda_chiavi_configurate()
    try:
        body, changed = cliduco.proteggi_corpo(json.dumps({"messages": [{"content": f"key is {key}"}]}).encode())
        assert changed and key.encode() not in body
    finally:
        cliduco.dimentica_valori_noti()


def test_non_provider_exception_text_stays_in_the_log(caplog):
    from kairos.extensions.channels.openai_api import EngineFailure

    with caplog.at_level(logging.ERROR, logger="kairos.openai_api"):
        failure = EngineFailure(FileNotFoundError(2, "No such file", "/srv/private/secret/path.txt"), [])
    assert str(failure) == "Internal engine error"
    assert "/srv/private/secret/path.txt" in caplog.text


@pytest.mark.parametrize("key,ok", [("", False), ("a", False), ("x" * 15, False), ("x" * 16, True)])
def test_inbound_key_minimum_length(key, ok):
    from kairos.extensions.channels.openai_api import check_inbound_key

    assert (check_inbound_key(key) == "") is ok


def test_channel_refuses_short_key_at_startup(monkeypatch):
    from kairos.extensions.channels.openai_api import OpenAIChannel

    monkeypatch.setattr(config, "USO", "modello")
    monkeypatch.setattr(config, "OPENAI_API_KEY_INBOUND", "a")
    with pytest.raises(RuntimeError, match="at least 16 characters"):
        OpenAIChannel().start(None)
