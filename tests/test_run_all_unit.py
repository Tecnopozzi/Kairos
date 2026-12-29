"""examples/run_all.py: one artefact per chosen proof, nothing overwritten, failures reported."""
import json
from importlib.metadata import version
from types import SimpleNamespace

import pytest

from example_modules import load

suite = load("run_all.py")
COMMON = {"proof", "kairos_version", "git_sha", "git_tree", "git_dirty", "model", "server_host", "date_utc",
          "command", "dry_run", "error", "totals", "calls"}


def test_dry_run_of_every_proof_writes_the_shared_artefact(tmp_path, capfd):
    assert suite.main(["--model", "m", "--dry-run", "--results", str(tmp_path)]) == 0
    [folder] = tmp_path.iterdir()
    assert folder.name.endswith("_" + version("kairos-engine"))
    artefacts = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in folder.iterdir()}
    assert set(artefacts) == set(suite.PROOFS)
    for name, artefact in artefacts.items():
        assert COMMON <= set(artefact) and artefact["proof"] == name and artefact["error"] is None
        assert artefact["command"].startswith("examples/")
    assert "FAILED" not in capfd.readouterr().out


def test_a_second_run_does_not_overwrite_the_first(tmp_path):
    first, second = suite.results_folder(tmp_path), suite.results_folder(tmp_path)
    assert second.name == first.name + "_2"


def test_a_failing_proof_is_reported_and_the_others_still_run(tmp_path, monkeypatch, capfd):
    codes = iter([1, 0])
    monkeypatch.setattr(suite, "subprocess", SimpleNamespace(run=lambda line: SimpleNamespace(returncode=next(codes))))
    assert suite.main(["--model", "m", "--proofs", "role_handoff,adherence", "--results", str(tmp_path)]) == 1
    out = capfd.readouterr().out
    assert "role_handoff            FAILED (exit code 1)" in out and "adherence               completed" in out


def test_long_chat_needs_a_running_engine(tmp_path):
    with pytest.raises(SystemExit):
        suite.main(["--model", "m", "--kairos-url", "http://127.0.0.1:9/v1", "--results", str(tmp_path)])
    assert not list(tmp_path.iterdir())
