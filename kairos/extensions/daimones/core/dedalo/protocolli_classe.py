"""Protocols a class already implements, when Dedalo adds or changes a special method in it.

09/12, SWE race: Dedalo added a special method to a class that already implemented another
protocol. Its own check exercised the new method alone and compared fields; it never passed the
object the new method returned through the protocol the class already had, and that combination
was broken. The signal is in the code, not in the request: the same class already defines other
special methods, and the objects the changed method returns must work with them too.
Pure functions over Python source; the caller reads the files.
"""

from __future__ import annotations

import ast

# How to exercise a protocol on an object {y} ({x} = the original object).
_EXPRESSIONS = {
    "__getnewargs__": "pickle.loads(pickle.dumps({y}))",
    "__getnewargs_ex__": "pickle.loads(pickle.dumps({y}))",
    "__reduce__": "pickle.loads(pickle.dumps({y}))",
    "__reduce_ex__": "pickle.loads(pickle.dumps({y}))",
    "__getstate__": "pickle.loads(pickle.dumps({y}))",
    "__setstate__": "pickle.loads(pickle.dumps({y}))",
    "__copy__": "copy.copy({y})",
    "__deepcopy__": "copy.deepcopy({y})",
    "__eq__": "{y} == {x}",
    "__ne__": "{y} != {x}",
    "__hash__": "hash({y})",
    "__repr__": "repr({y})",
    "__str__": "str({y})",
    "__len__": "len({y})",
    "__iter__": "list({y})",
    "__bool__": "bool({y})",
    "__lt__": "{y} < {x}",
    "__invert__": "~{y}",
    "__and__": "{y} & {x}",
    "__or__": "{y} | {x}",
}
# Construction is exercised by every check already.
_IGNORED = {"__init__", "__new__", "__init_subclass__", "__class_getitem__", "__post_init__"}
_MAX_LISTED = 6
_REBUILDS = {n for n, e in _EXPRESSIONS.items() if "pickle" in e or "copy" in e}


def _expr(name: str, obj: str = "y") -> str:
    return _EXPRESSIONS[name].format(y=obj, x="x")


def _is_special(name: str) -> bool:
    return len(name) > 4 and name.startswith("__") and name.endswith("__")


def _methods_by_class(source: str) -> dict[str, dict[str, str]] | None:
    """{class: {method: normalised form}}; None when the source does not parse."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    classes: dict[str, dict[str, str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            classes[node.name] = {
                f.name: ast.dump(f)
                for f in node.body
                if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
    return classes


def _one_per_operation(names: list[str]) -> list[str]:
    """The pickle hooks are one check, not four."""
    seen: dict[str, str] = {}
    for n in names:
        seen.setdefault(_EXPRESSIONS.get(n, n), n)
    return list(seen.values())


def protocols_note(before: str, after: str) -> str:
    """Note for Dedalo, or "" when no special method was added/changed in a class that
    already implemented other ones.

    Args:
        before: file source at turn start ("" for a new file).
        after: file source after the write.
    """
    old = _methods_by_class(before) if before else None
    new = _methods_by_class(after)
    if not old or not new:
        return ""
    lines: list[str] = []
    example = ""
    for cls, methods in new.items():
        previous = old.get(cls)
        if not previous:
            continue
        changed = [
            n for n, form in methods.items()
            if _is_special(n) and n not in _IGNORED and previous.get(n) != form
        ]
        if not changed:
            continue
        others = _one_per_operation([
            n for n in previous
            if _is_special(n) and n not in _IGNORED and n not in changed and n in methods
        ])
        # Protocols that rebuild the object read all its internal state: they go first.
        others = sorted(others, key=lambda n: n not in _REBUILDS)[:_MAX_LISTED]
        if not others:
            continue
        listed = [f"`{n}` → `{_expr(n)}`" if n in _EXPRESSIONS else f"`{n}`" for n in others]
        lines.append(
            f"- class `{cls}`: you changed {', '.join(f'`{n}`' for n in changed)}; "
            f"it already implements {', '.join(listed)}."
        )
        if not example and changed[0] in _EXPRESSIONS:
            other = next((n for n in others if n in _EXPRESSIONS), None)
            if other:
                then = _expr(other) if "{x}" in _EXPRESSIONS[other] else f"{_expr(other)} == x"
                example = f" Example: `y = {_expr(changed[0], 'x')}`, then `{then}`."
    if not lines:
        return ""
    return (
        "\n\nCLASS PROTOCOLS: the special methods you changed live in classes that already "
        "implement other protocols, and callers use them on the same objects:\n"
        + "\n".join(lines)
        + "\nIn your check, take the object your changed method produces (y) and pass it through "
        "each of those protocols in the same script, comparing with the original (x)."
        + example
    )
