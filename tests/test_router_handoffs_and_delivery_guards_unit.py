"""Unit tests for the remaining router_engine defects of the 24/12 review."""
from __future__ import annotations

import importlib
import subprocess
from pathlib import Path

import pytest

from kairos.core import guardia_uscita, router_engine as re_
from kairos.core.schemas import UserContext

BASE = "def f(x):\n    return x * 2\n"
WRONG = "def f(x):\n    return -1\n"


def _dedalo():
    return importlib.import_module("kairos.extensions.daimones.core.dedalo.dedalo")


@pytest.fixture
def cage(tmp_path, monkeypatch):
    root = tmp_path / "cage"
    for name in ("mine", "other"):
        p = root / name
        p.mkdir(parents=True)
        (p / "solution.py").write_text(BASE, encoding="utf-8")
        for args in (["init", "-q"], ["add", "-A"],
                     ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"]):
            subprocess.run(["git", *args], cwd=p, check=True)
    monkeypatch.delenv("KAIROS_DEDALO_DESTINAZIONE", raising=False)
    monkeypatch.setattr(_dedalo(), "DEDALO_ROOT", root)
    guardia_uscita.inizia("Fix the program")
    return root


def _write(project: str, content: str, file: str = "solution.py") -> None:
    tools = {t.__name__: t for t in _dedalo()._tools(UserContext(user_id="dedalo"))}
    tools["execute_task"](project, file=file, contenuto=content)


def _head(p: Path) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=p, capture_output=True, text=True, check=True).stdout


def test_v2_restore_leaves_other_turns_projects_alone(cage):
    _write("mine", "def f(x):\n    return x + x\n")
    head = _head(cage / "other")
    (cage / "other" / "draft.py").write_text("x = 1\n", encoding="utf-8")
    snapshot = re_._strade_v2_snapshot()
    assert set(snapshot) == {"mine"}
    assert _head(cage / "other") == head  # not even checkpointed
    (cage / "other" / "solution.py").write_text("changed by another user\n", encoding="utf-8")
    _write("mine", WRONG)
    re_._strade_v2_ripristina(snapshot)
    assert (cage / "mine" / "solution.py").read_text(encoding="utf-8") == "def f(x):\n    return x + x\n"
    assert (cage / "other" / "solution.py").read_text(encoding="utf-8") == "changed by another user\n"
    assert (cage / "other" / "draft.py").exists()


def test_v2_restore_covers_a_project_first_written_by_the_strategy(cage):
    snapshot = re_._strade_v2_snapshot()
    assert snapshot == {}
    _write("mine", WRONG)
    re_._strade_v2_ripristina(snapshot)
    assert (cage / "mine" / "solution.py").read_text(encoding="utf-8") == BASE


def test_v2_restore_keeps_a_project_created_by_the_strategy(cage):
    snapshot = re_._strade_v2_snapshot()
    (cage / "new").mkdir()
    _write("new", "x = 1\n", "a.py")
    _write("new", "y = 1\n", "b.py")
    assert "new" in _dedalo().teste_di_inizio_turno()
    re_._strade_v2_ripristina(snapshot)
    assert (cage / "new" / "a.py").exists() and (cage / "new" / "b.py").exists()


def test_truncated_block_is_requeued_with_its_fence_closed():
    notes = "```python\ndef f(x):\n    y = x\n    return y"
    assert re_._dropped_deliverable(notes, "Done.")[0]
    assert re_._missing_deliverable(notes, "Done.") == notes + "\n```"


def test_truncated_block_after_a_closed_one_and_already_delivered():
    closed, cut = "```\na = 1\nb = 2\n```", "```\nc = 3\nd = 4"
    assert re_._missing_deliverable(f"{closed}\n{cut}", "Done.") == f"{closed}\n{cut}\n```"
    assert re_._missing_deliverable(f"{closed}\n{cut}", f"Here:\n{cut}\n```") == closed
    assert re_._missing_deliverable(f"{closed}\n```", closed) == ""


def test_clean_surrender_verifies_each_unmeasured_project_once(cage, monkeypatch):
    from kairos.extensions.observability import dedalo_esecuzioni

    _write("mine", WRONG)
    guardia_uscita.registra_fermata("dedalo")
    calls: list[list[str]] = []
    monkeypatch.setattr(re_.client_tools, "protected", lambda: True)
    monkeypatch.setattr(dedalo_esecuzioni, "verdetto_non_fatto", lambda: None)
    monkeypatch.setattr(dedalo_esecuzioni, "migliore_versione", lambda turno, p: None)
    monkeypatch.setattr(dedalo_esecuzioni, "verifica_progetti",
                        lambda turno, ps: calls.append(ps) or (False, "1 failed"))
    assert re_._resa_pulita() == []
    assert calls == [[str(cage / "mine")]] * 2  # the whole turn, then the network check
    assert (cage / "mine" / "solution.py").read_text(encoding="utf-8") == WRONG
