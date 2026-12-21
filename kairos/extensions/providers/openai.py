"""
Provider OpenAI — modelli OpenAI diretti.
Prefix model_id: "openai:<model>", es. "openai:gpt-5-mini".
"""

from __future__ import annotations

from agno.models.openai import OpenAIChat

from kairos import config
from kairos.core.registries import ProviderSpec, register_provider
from kairos.extensions.providers.api_http import client_api


class OpenAIChatTokens(OpenAIChat):
    """Traduce il tetto comune del motore nel parametro corrente di OpenAI."""

    def get_request_params(self, *args, **kwargs):
        params = super().get_request_params(*args, **kwargs)
        limit = params.pop("max_tokens", None)
        if limit is not None and "max_completion_tokens" not in params:
            params["max_completion_tokens"] = limit
        return params


def _api_key() -> str:
    from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco

    return _cliduco.chiave("openai")


def _build_model(model_name: str) -> OpenAIChat:
    return OpenAIChatTokens(
        id=model_name,
        api_key=_api_key(),
        http_client=client_api(),
    )


register_provider(ProviderSpec(
    prefix="openai",
    build_model=_build_model,
    supports_vision=True,
    supports_tools=True,
))
