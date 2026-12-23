"""Blind test: the production call log (KAIROS_REGISTRO) is on by default."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = r"""
import sys
from kairos import config
from kairos.extensions.observability import registro, traccia_gusci, inferenze
traccia_gusci.identita_turno = lambda: ("run1", "scope_test", "turn1")
inferenze.corrente = lambda: ("phase", 1)
registro.registra({"tipo": "chiamata", "chiamata_id": 1, "richiesta": {"messages": []}})
registro.svuota()
registro.chiudi()
written = any(p.name == "registro.sqlite" or p.suffix == ".json" for p in __import__("pathlib").Path(config.REGISTRO_ROOT).rglob("*"))
print(f"REGISTRO={config.REGISTRO} WRITTEN={written}")
"""


def _run(tmp_path: Path, value: str | None) -> str:
    env = {k: v for k, v in os.environ.items() if k != "KAIROS_REGISTRO"}
    if value is not None:
        env["KAIROS_REGISTRO"] = value
    env["KAIROS_REGISTRO_ROOT"] = str(tmp_path / "registro")
    out = subprocess.run([sys.executable, "-c", _SCRIPT], env=env, capture_output=True,
                         text=True, timeout=120, cwd=Path(__file__).resolve().parents[1])
    assert out.returncode == 0, out.stderr[-2000:]
    return out.stdout.strip().splitlines()[-1]


@pytest.mark.parametrize("value,expected", [
    (None, "REGISTRO=True WRITTEN=True"),
    ("1", "REGISTRO=True WRITTEN=True"),
    ("0", "REGISTRO=False WRITTEN=False"),
])
def test_registro_env(tmp_path, value, expected):
    assert _run(tmp_path, value) == expected
