"""
Provider Google — Gemini via API Google diretta (endpoint OpenAI-compatible)
=================================================================
Usa l'endpoint OpenAI-compatible di Google (generativelanguage .../openai)
con le GOOGLE_API_KEY (pool in rotazione). Niente google-genai: passiamo da
OpenAILike come per LocalRouter.

Prefix model_id: "google:<model>", es. "google:gemini-2.5-flash".
"""

from __future__ import annotations

from agno.models.openai.like import OpenAILike

from kairos import config
from kairos.core.registries import ProviderSpec, register_provider

_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


def _build_model(model_name: str) -> OpenAILike:
    from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco

    return OpenAILike(
        id=model_name, api_key=_cliduco.chiave("google"), base_url=_BASE_URL,
    )


register_provider(ProviderSpec(
    prefix="google",
    build_model=_build_model,
    supports_vision=True,
    supports_tools=True,
))
