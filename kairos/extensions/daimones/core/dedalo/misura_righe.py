"""Line recorder for a Python verification run, copied into the project and run by its interpreter.

Usage: ``python misura_righe.py <out.json> <targets.json> -- (-m module | -c code | script) [args...]``.
Stdlib only and old-syntax only: it runs inside the task's interpreter, whatever its version.
For each target file it writes the executable lines (from the file's own code objects, compiled by the
same interpreter) and the lines executed during the run. A run whose tracer was replaced by someone
else (e.g. pytest-cov on Python < 3.12) is written as ``complete: false`` and must not be trusted.
"""

import dis
import json
import os
import runpy
import sys
import threading


def _executable(path):
    """Line numbers that own bytecode in the file's code objects, nested ones included."""
    try:
        with open(path, "rb") as handle:
            code = compile(handle.read(), path, "exec")
    except (OSError, SyntaxError, ValueError):
        return []
    lines, stack = set(), [code]
    while stack:
        current = stack.pop()
        lines.update(line for _, line in dis.findlinestarts(current) if line)
        stack.extend(c for c in current.co_consts if hasattr(c, "co_code"))
    return sorted(lines)


def main(argv):
    out, targets_file, rest = argv[0], argv[1], argv[3:]
    with open(targets_file, encoding="utf-8") as handle:
        targets = {os.path.realpath(t): t for t in json.load(handle)}
    known = {}
    executed = {t: set() for t in targets.values()}

    def target_of(filename):
        if filename not in known:
            known[filename] = targets.get(os.path.realpath(filename)) if filename else None
        return known[filename]

    monitoring = getattr(sys, "monitoring", None)
    tool = None
    complete = [True]
    if monitoring is not None:
        for candidate in (4, 3, 2, 5):
            if monitoring.get_tool(candidate) is None:
                tool = candidate
                break
    if tool is not None:
        monitoring.use_tool_id(tool, "kairos-new-lines")

        def on_start(code, _offset):
            name = target_of(code.co_filename)
            if name is None:
                return monitoring.DISABLE
            executed[name].add(code.co_firstlineno)
            return monitoring.DISABLE

        def on_line(code, line):
            name = target_of(code.co_filename)
            if name is not None:
                executed[name].add(line)
            return monitoring.DISABLE

        monitoring.register_callback(tool, monitoring.events.PY_START, on_start)
        monitoring.register_callback(tool, monitoring.events.LINE, on_line)
        monitoring.set_events(tool, monitoring.events.PY_START | monitoring.events.LINE)
    else:
        def local(frame, event, _arg):
            if event == "line":
                executed[known[frame.f_code.co_filename]].add(frame.f_lineno)
            return local

        def tracer(frame, event, _arg):
            name = target_of(frame.f_code.co_filename)
            if name is None:
                return None
            executed[name].add(frame.f_code.co_firstlineno)
            return local

        threading.settrace(tracer)
        sys.settrace(tracer)

    sys.argv = list(rest[1:]) if rest[0] in ("-m", "-c") else list(rest)
    try:
        if rest[0] == "-m":
            sys.argv[0] = rest[1]
            sys.path[0] = os.getcwd()
            runpy.run_module(rest[1], run_name="__main__", alter_sys=True)
        elif rest[0] == "-c":
            sys.argv[0] = "-c"
            sys.path[0] = ""
            exec(compile(rest[1], "<string>", "exec"), {"__name__": "__main__"})
        else:
            sys.path[0] = os.path.dirname(os.path.abspath(rest[0]))
            runpy.run_path(rest[0], run_name="__main__")
    finally:
        if tool is not None:
            monitoring.set_events(tool, 0)
            monitoring.free_tool_id(tool)
        else:
            complete[0] = sys.gettrace() is tracer
            sys.settrace(None)
            threading.settrace(None)
        data = {"complete": complete[0], "files": {
            name: {"executable": _executable(path), "executed": sorted(executed[name])}
            for path, name in targets.items()
        }}
        try:
            with open(out, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
        except OSError:
            pass


if __name__ == "__main__":
    main(sys.argv[1:])
