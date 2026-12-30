"""Fixture condivise dei test del motore."""
from __future__ import annotations

import pytest

from kairos.core import guardia_uscita


@pytest.fixture(autouse=True)
def _reset_turn_facts():
    """Azzera il turno dopo ogni test: `inizia()` senza reset trapela nei file dopo."""
    token = guardia_uscita._correnti.set(None)
    yield
    guardia_uscita._correnti.reset(token)


@pytest.fixture(autouse=True)
def _no_kept_conversation():
    """Providers keep the last exchange for the Ciclope; only a turn clears it, a test does not run one."""
    from kairos.core import gusci

    kept = (gusci.ULTIMA_CHIAMATA_DAIMON, gusci.ULTIMA_RICHIESTA_MODELLO, gusci.ULTIMO_MODELLO_LOCALE)
    tokens = [variable.set(None) for variable in kept]
    yield
    for variable, token in zip(kept, tokens):
        variable.reset(token)
