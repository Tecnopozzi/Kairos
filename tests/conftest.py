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
