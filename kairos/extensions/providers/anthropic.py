"""
Provider Anthropic — Claude diretto.
Prefix model_id: "anthropic:<model>", es. "anthropic:claude-sonnet-4.6".
"""

from __future__ import annotations

from typing import Any

from anthropic import Anthropic, DefaultHttpxClient
from agno.models.anthropic import Claude

from kairos import config
from kairos.core import llm
from kairos.core.registries import ProviderSpec, register_provider
from kairos.extensions.providers.api_http import client_api


class ClaudeGusci(Claude):
    """Claude che chiede la cache sui gusci.

    Anthropic non cachea se non glielo chiedi: senza `cache_control` il Guscio A
    si ripaga intero a ogni chiamata (−73% misurato chiedendolo, 16/09). Sta qui e non nei chiamanti perche'
    tutte le strade (llm, motore a gusci, daimon) passano da questo modello.
    """

    def get_client(self) -> Anthropic:
        """Hand our client to the SDK: agno only accepts `httpx.Client`, anthropic>=1.17 wants `httpx2.Client`.

        With agno's check the observed client was silently discarded: no usage and no black box.
        """
        if self.client and not self.client.is_closed():
            return self.client
        self.client = Anthropic(**self._get_client_params(), http_client=self.http_client)
        return self.client

    def _build_system(self, system_message: str) -> list[dict[str, Any]]:
        # Blocchi gia' dichiarati (`llm._marca_i_gusci`): valgono quelli.
        if not system_message or self.system_prompt_blocks:
            return super()._build_system(system_message)
        return llm.blocchi_con_cache(system_message)


def _api_key() -> str:
    from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco

    return _cliduco.chiave("anthropic")


def _build_model(model_name: str) -> Claude:
    return ClaudeGusci(id=model_name, api_key=_api_key(), http_client=client_api(client_class=DefaultHttpxClient))


register_provider(ProviderSpec(
    prefix="anthropic",
    build_model=_build_model,
    supports_vision=True,
    supports_tools=True,
))
