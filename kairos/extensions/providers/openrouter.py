"""
Provider OpenRouter — modelli via openrouter.ai (OpenAI-compatible).
Prefix model_id: "openrouter:<model>", es. "openrouter:google/gemini-2.5-flash".
"""

from __future__ import annotations

from typing import Any

from agno.models.message import Message
from agno.models.openrouter import OpenRouter

from kairos import config
from kairos.core import llm
from kairos.core.registries import ProviderSpec, register_provider

# Chi dietro OpenRouter cachea solo se glielo chiedi. OpenAI e DeepSeek lo fanno
# da soli: per loro il messaggio resta una stringa, come prima.
_CACHE_SU_RICHIESTA = ("anthropic/", "google/")


class OpenRouterGusci(OpenRouter):
    """OpenRouter che chiede la cache sui gusci ai modelli che la vogliono chiesta.

    Il `cache_control` va nei blocchi del messaggio di system, come nel banco
    del 16/09: −73% su Sonnet, −49% su Gemini.
    """

    def _format_message(self, message: Message, compress_tool_results: bool = False) -> dict[str, Any]:
        formato = super()._format_message(message, compress_tool_results)
        contenuto = formato.get("content")
        if (message.role == "system" and isinstance(contenuto, str) and contenuto
                and self.id.startswith(_CACHE_SU_RICHIESTA)):
            formato["content"] = llm.blocchi_con_cache(contenuto)
        return formato


def _api_key() -> str:
    from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco

    return _cliduco.chiave("openrouter")


def _build_model(model_name: str) -> OpenRouterGusci:
    # max_tokens=4000 (non 16000): OpenRouter rifiuta a priori con 402
    # "requires more credits, or fewer max_tokens" se il credito residuo non
    # copre il tetto richiesto — non è credito finito, è il tetto troppo alto.
    # Chi serve più spazio passa già max_tokens esplicito per chiamata.
    # timeout=180: margine per batch lunghi (compiler), senza bloccare per sempre.
    return OpenRouterGusci(
        id=model_name,
        api_key=_api_key(),
        base_url=config.OPENROUTER_API_BASE,
        max_tokens=4000,
        timeout=180.0,
    )


register_provider(ProviderSpec(
    prefix="openrouter",
    build_model=_build_model,
    supports_vision=True,
    supports_tools=True,
))
