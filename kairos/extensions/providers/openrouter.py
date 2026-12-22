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

    def _format_all_messages(self, messages: list[Message], compress_tool_results: bool = False) -> list[dict[str, Any]]:
        """Also marks the tail, so the growing history is read from cache on the next call.

        Anthropic keeps at most four breakpoints: the system keeps three, the last message gets the fourth.
        Without it only the system (a few thousand tokens) was cached, and an agent loop of 70k tokens
        paid full price on every step (22/12: 7.80 $ against 0.41 $ for the same model alone).
        """
        formati = super()._format_all_messages(messages, compress_tool_results)
        if not formati or not self.id.startswith(_CACHE_SU_RICHIESTA):
            return formati
        segni = 0
        for formato in formati:
            for blocco in formato.get("content") if isinstance(formato.get("content"), list) else []:
                if isinstance(blocco, dict) and "cache_control" in blocco:
                    segni += 1
                    if segni > 3:
                        del blocco["cache_control"]
        ultimo = formati[-1]
        contenuto = ultimo.get("content")
        if isinstance(contenuto, str) and contenuto:
            ultimo["content"] = [{"type": "text", "text": contenuto, "cache_control": {"type": "ephemeral"}}]
        elif isinstance(contenuto, list) and contenuto and isinstance(contenuto[-1], dict):
            contenuto[-1]["cache_control"] = {"type": "ephemeral"}
        return formati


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
