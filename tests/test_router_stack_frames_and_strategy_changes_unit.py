"""Turn-loop fixes of 24/12: omitted-frame count and Ciclope path change without a boundary."""
from __future__ import annotations

from kairos import config
from kairos.core import ciclo
from kairos.core.router_engine import _senza_frame_ripetuti, esegui_turno


def _errors(block: list[str], times: int) -> str:
    righe = ["Traceback (most recent call last):"]
    for k in range(times):
        righe += [r.replace("ADDR", hex(0x1000 + k)) for r in block]
    righe.append("RecursionError: maximum recursion depth exceeded")
    return "\n".join(righe)


def test_omitted_count_is_in_lines_for_multi_line_blocks() -> None:
    for block in (["  frame at ADDR"], ["  File x at ADDR", "    call()"],
                  ["  File x at ADDR", "    call()", "    more()"]):
        out = _senza_frame_ripetuti(_errors(block, 20))
        assert f"[... {18 * len(block)} more identical lines omitted]" in out
        kept = out.count(block[1] if len(block) > 1 else "  frame at")
        assert kept == 2


def test_path_change_without_boundary_keeps_the_running_daimon(monkeypatch) -> None:
    monkeypatch.setattr(config, "CICLOPE_OGNI_DAIMON", 1, raising=False)
    monkeypatch.setattr(config, "DEMIURGO_CORREGGE_DEDALO", False, raising=False)
    called: list[str] = []

    def esecutore(_system: str, _istruzione: str, nome: str) -> str:
        called.append(nome)
        return "SUMMARY: ok"

    giudizi = iter([ciclo.Verdetto(ciclo.CAMBIA_STRADA, "wrong path")])
    esegui_turno(
        guscio_a="A", contesto="B", richiesta="R", prompt_empatico="D", sovracontesto="S",
        esecutore=esecutore, daimon_disponibili={"a": "PROMPT-A", "b": "PROMPT-B", "c": "PROMPT-C"},
        daimon_iniziali=("a", "b", "c"),
        giudica_ciclo=lambda _p, _r: (called.append("JUDGE"), next(giudizi, ciclo.Verdetto(ciclo.AVANZA, "")))[1],
    )

    assert [n for n in called if n.startswith("C:")] == ["C:a", "C:b", "C:c"], called
