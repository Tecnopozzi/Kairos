"""
Provider Ollama — modelli locali SULLA VPS (CPU), endpoint :11434.
model_id senza prefix (bare) → questo provider. Es. "llama-guard3:1b".

Usato per la guardia di sicurezza locale-VPS (sempre su, gratis, privata) e per
ogni modellino locale che gira sulla macchina stessa. Diverso da `localrouter`
(= server locale di casa via tunnel, che può cadere).
"""

from __future__ import annotations

from agno.models.openai.like import OpenAILike
from openai import DefaultHttpxClient

from kairos import config
from kairos.core.registries import ProviderSpec, register_provider
from kairos.extensions.providers.api_http import client_api


def _build_model(model_name: str) -> OpenAILike:
    return OpenAILike(
        id=model_name,
        api_key="ollama",                      # dummy: ollama ignora la chiave
        base_url=config.OLLAMA_HOST + "/v1",
        # temperature=0: qui girano guardia/classificatori, mai generazione
        # creativa — un modellino piccolo con sampling libero dà verdetti
        # diversi sullo STESSO input (visto: stessa newsletter SAFE 8/8 volte
        # ma UNSAFE un'ora prima). Un gate di sicurezza deve essere deterministico.
        temperature=0.0,
        http_client=client_api(client_class=DefaultHttpxClient),
    )


register_provider(ProviderSpec(
    prefix="ollama",
    build_model=_build_model,
    supports_vision=False,
    supports_tools=False,
))
