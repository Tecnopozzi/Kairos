"""Lines added by the turn's patch that no verification ever executed (Python projects only).

shortcut: Python only. Other languages keep the previous behaviour (no line measurement), because each
needs its own toolchain coverage. Other limits, all on the side of saying nothing: new untracked files,
test files, runs with pytest-xdist workers, and interpreter options before ``-m``/``-c``/script are not
measured. Code executed only in a subprocess spawned by the tests is not seen, so those lines are reported.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

_RUNNER = Path(__file__).with_name("misura_righe.py")
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)
_XDIST = re.compile(r"^(?:-n\S*|--numprocesses(?:=.*)?|--dist(?:=.*)?)$")
_TEST_DIRS = {"test", "tests", "testing"}
CAP = 10


def _is_test(relative: str) -> bool:
    from kairos.extensions.observability import dedalo_esecuzioni

    parts = relative.split("/")
    return (dedalo_esecuzioni.e_file_di_test(relative) or parts[-1] == "conftest.py"
            or any(p in _TEST_DIRS for p in parts[:-1]))


def added_lines(project: Path, head: str) -> dict[str, list[int]]:
    """Added lines of tracked non-test ``.py`` files, working tree against ``head``."""
    try:
        diff = subprocess.run(
            ["git", "-c", "safe.directory=*", "-c", "core.quotepath=off", "diff", "-U0", "--no-color",
             "--no-ext-diff", "--diff-filter=AM", head, "--", "*.py"],
            cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if diff.returncode != 0:
        return {}
    added: dict[str, list[int]] = {}
    for block in re.split(r"(?m)^diff --git ", diff.stdout)[1:]:
        name = re.search(r"(?m)^\+\+\+ b/(.+)$", block)
        if not name or _is_test(name.group(1)):
            continue
        lines = [n for m in _HUNK.finditer(block)
                 for n in range(int(m.group(1)), int(m.group(1)) + int(m.group(2) or 1))]
        if lines:
            added[name.group(1)] = lines
    return added


def _measurable(args: list[str]) -> bool:
    if not args or any(_XDIST.match(a) for a in args):
        return False
    return args[0] in ("-m", "-c") and len(args) > 1 or not args[0].startswith("-")


def wrap(cmd: list[str], project: Path, head: str) -> tuple[list[str], Path | None, dict[str, list[int]]]:
    """``cmd`` run through the line recorder, when it is a measurable Python run on a patched project.

    The recorder and its files live in ``.git/``: outside the tree fingerprint, and inside the mount
    when the command runs in the task container at the same path.
    """
    if not Path(cmd[0].replace("\\", "/")).name.startswith("python") or not _measurable(cmd[1:]):
        return cmd, None, {}
    added = added_lines(project, head)
    if not added:
        return cmd, None, {}
    folder = project / ".git" / "kairos_righe"
    try:
        folder.mkdir(exist_ok=True)
        runner = folder / _RUNNER.name
        shutil.copyfile(_RUNNER, runner)
        stem = uuid.uuid4().hex
        targets, out = folder / f"{stem}.targets.json", folder / f"{stem}.json"
        targets.write_text(json.dumps([str(project.resolve() / f) for f in added]), encoding="utf-8")
    except OSError:
        return cmd, None, {}
    return [cmd[0], str(runner), str(out), str(targets), "--", *cmd[1:]], out, added


def read(out: Path, project: Path) -> dict[str, Any] | None:
    """Recorder output keyed by project-relative path; ``None`` if missing, unreadable or incomplete."""
    try:
        data = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    finally:
        for leftover in (out, out.with_name(out.stem + ".targets.json")):
            leftover.unlink(missing_ok=True)
    if not isinstance(data, dict) or data.get("complete") is not True:
        return None
    root = project.resolve()
    return {Path(k).resolve().relative_to(root).as_posix(): v for k, v in data.get("files", {}).items()}


def never_executed(events: list[dict[str, Any]], project: Path, fingerprint: str | None) -> list[str]:
    """``file:line`` of added executable lines that no measured run on the current bytes executed."""
    root = project.resolve()
    measured = [e for e in events if e.get("righe_eseguite") and e.get("nuove_righe") and fingerprint
                and (Path(e["gabbia"]) / e["cwd"]).resolve() == root
                and e.get("impronta") == e.get("impronta_dopo") == fingerprint]
    if not measured:
        return []
    missing = []
    for name, added in measured[-1]["nuove_righe"].items():
        executable: set[int] = set()
        executed: set[int] = set()
        for event in measured:
            lines = event["righe_eseguite"].get(name) or {}
            executable.update(lines.get("executable", ()))
            executed.update(lines.get("executed", ()))
        missing += [f"{name}:{n}" for n in added if n in executable and n not in executed]
    return missing


def note(missing: list[str]) -> str:
    """The fact for the model: positions only, capped."""
    more = f" (+{len(missing) - CAP} more)" if len(missing) > CAP else ""
    return "new lines never executed by any verification: " + ", ".join(missing[:CAP]) + more


def note_after_run(events: list[dict[str, Any]], new: list[dict[str, Any]]) -> str:
    """Appended to a passing measured run's output when added lines are still never executed."""
    from kairos.core import guardia_uscita
    from kairos.extensions.observability import dedalo_esecuzioni

    run = next((e for e in reversed(new) if e.get("righe_eseguite") and e.get("exit_code") == 0), None)
    if run is None:
        return ""
    project = Path(run["gabbia"]) / run["cwd"]
    missing = never_executed(events, project, dedalo_esecuzioni.impronta_albero(project))
    if not missing:
        return ""
    guardia_uscita.scatto("dedalo.righe_nuove_non_eseguite", len(missing))
    return "\n\n" + note(missing)
