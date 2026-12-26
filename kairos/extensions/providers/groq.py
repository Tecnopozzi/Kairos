"""
Provider Groq — modelli via GroqCloud (OpenAI-compatible).
Prefix model_id: "groq:<model>", es. "groq:openai/gpt-oss-20b".
"""

from __future__ import annotations

from agno.models.openai.like import OpenAILike
from openai import DefaultHttpxClient

from kairos import config
from kairos.core.registries import ProviderSpec, register_provider
from kairos.extensions.providers.api_http import client_api


def _api_key() -> str:
    from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco

    return _cliduco.chiave("groq")


def _build_model(model_name: str) -> OpenAILike:
    return OpenAILike(
        id=model_name,
        api_key=_api_key(),
        base_url=config.GROQ_API_BASE,
        http_client=client_api(client_class=DefaultHttpxClient),
    )


register_provider(ProviderSpec(
    prefix="groq",
    build_model=_build_model,
    supports_vision=False,
    supports_tools=True,
))
