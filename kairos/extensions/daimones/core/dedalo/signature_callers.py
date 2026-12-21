"""Call sites that no longer match a function whose parameters Dedalo changed.

09/12, SWE race: Dedalo added keyword parameters to an internal function and to the call inside
the public function above it, which forwards its own `**kwargs` and never declared them. A caller
of the public function passing the new keyword got `TypeError: got multiple values for keyword
argument`. The signal is in the code: the parameters of a function changed, and the call sites in
the project (other files included) are not aligned with the new signature.
Pure functions over Python source; the caller reads the files.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

_MAX_LISTED = 8
_MAX_FILE_CHARS = 1_000_000


@dataclass(frozen=True)
class _Signature:
    positional: tuple[str, ...]    # positional-only + positional-or-keyword, in order
    keyword_only: tuple[str, ...]
    required: frozenset[str]
    var_args: bool
    var_kwargs: str | None         # name of the **kwargs parameter

    @property
    def names(self) -> list[str]:
        return [*self.positional, *self.keyword_only]


@dataclass(frozen=True)
class _Change:
    module: str                    # project path of the file that defines the function
    name: str
    is_method: bool
    old: _Signature
    new: _Signature

    @property
    def added(self) -> list[str]:
        return [n for n in self.new.names if n not in self.old.names]

    @property
    def removed(self) -> list[str]:
        return [n for n in self.old.names if n not in self.new.names]


def _signature(f: ast.FunctionDef | ast.AsyncFunctionDef, is_method: bool) -> _Signature:
    a = f.args
    positional = [x.arg for x in (*a.posonlyargs, *a.args)]
    pos_required = positional[: len(positional) - len(a.defaults)]
    kw_required = [x.arg for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is None]
    static = any(isinstance(d, ast.Name) and d.id == "staticmethod" for d in f.decorator_list)
    if is_method and not static and positional:
        positional, pos_required = positional[1:], pos_required[1:]   # self / cls
    return _Signature(
        positional=tuple(positional),
        keyword_only=tuple(x.arg for x in a.kwonlyargs),
        required=frozenset(pos_required + kw_required),
        var_args=a.vararg is not None,
        var_kwargs=a.kwarg.arg if a.kwarg else None,
    )


def _definitions(tree: ast.Module) -> dict[tuple[str, bool], _Signature]:
    """{(qualified name, is_method): signature} for top-level functions and class methods."""
    out: dict[tuple[str, bool], _Signature] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out[(node.name, False)] = _signature(node, False)
        elif isinstance(node, ast.ClassDef):
            for f in node.body:
                if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    out[(f"{node.name}.{f.name}", True)] = _signature(f, True)
    return out


def _parse(source: str) -> ast.Module | None:
    try:
        return ast.parse(source)
    except (SyntaxError, ValueError):
        return None


def signature_changes(module: str, before: str, after: str) -> list[_Change]:
    """Functions present before and after whose parameter names changed."""
    old_tree, new_tree = _parse(before) if before else None, _parse(after)
    if old_tree is None or new_tree is None:
        return []
    old, new = _definitions(old_tree), _definitions(new_tree)
    changes = []
    for key, sig in new.items():
        previous = old.get(key)
        if previous and previous.names != sig.names:
            name, is_method = key
            changes.append(_Change(module, name.rsplit(".", 1)[-1], is_method, previous, sig))
    return changes


def _module_dotted(path: str) -> str:
    return path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")


def _refers_to(call: ast.Call, change: _Change, path: str, tree_info: dict) -> bool:
    """Whether this call can reach the changed function (by name, without type inference)."""
    func = call.func
    if isinstance(func, ast.Attribute):
        return func.attr == change.name    # `obj.name(...)` / `module.name(...)`
    if not isinstance(func, ast.Name) or func.id != change.name or change.is_method:
        return False
    if path == change.module:
        return True
    if change.name in tree_info["top_level"]:
        return False    # shadowed by this module's own definition
    source = tree_info["imported_from"].get(change.name)
    if source is None:
        return False
    target = _module_dotted(change.module)
    package = target.rsplit(".", 1)[0]
    # `from pkg.mod import name`, `from .mod import name`, or re-exported by the package
    return any(t == source or t.endswith("." + source) for t in (target, package))


def _tree_info(tree: ast.Module) -> dict:
    top = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    imported: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                imported[alias.asname or alias.name] = (node.module or "").lstrip(".")
    return {"top_level": top, "imported_from": imported}


def _enclosing(tree: ast.Module) -> dict[int, ast.FunctionDef | ast.AsyncFunctionDef]:
    """id(call) -> innermost function that contains it."""
    out: dict[int, ast.FunctionDef | ast.AsyncFunctionDef] = {}

    def visit(node: ast.AST, current) -> None:
        for child in ast.iter_child_nodes(node):
            inner = child if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else current
            if isinstance(child, ast.Call) and current is not None:
                out[id(child)] = current
            visit(child, inner)

    visit(tree, None)
    return out


def _declares(f, name: str) -> bool:
    a = f.args
    return name in {x.arg for x in (*a.posonlyargs, *a.args, *a.kwonlyargs)}


def _problems(call: ast.Call, change: _Change, outer) -> list[str]:
    new = change.new
    keywords = {k.arg for k in call.keywords if k.arg}
    splat_kwargs = [k.value for k in call.keywords if k.arg is None]
    splat_args = any(isinstance(a, ast.Starred) for a in call.args)
    n_positional = sum(not isinstance(a, ast.Starred) for a in call.args)
    out = []
    for k in sorted(keywords & set(change.removed)):
        out.append(f"passes `{k}=`, which the new signature no longer has")
    if not new.var_args and not splat_args and n_positional > len(new.positional):
        out.append(f"passes {n_positional} positional arguments, the new signature takes "
                   f"{len(new.positional)}")
    if not splat_args and not splat_kwargs:
        given = keywords | set(new.positional[:n_positional])
        missing = [n for n in new.names if n in new.required and n not in given]
        if missing:
            out.append(f"misses required {', '.join(f'`{n}`' for n in missing)}")
    outer_kwargs = outer.args.kwarg.arg if outer is not None and outer.args.kwarg else None
    for k in change.added:
        if k in keywords and outer_kwargs and not _declares(outer, k) and any(
            isinstance(v, ast.Name) and v.id == outer_kwargs for v in splat_kwargs
        ):
            out.append(
                f"passes `{k}=` together with `**{outer_kwargs}`, and `{outer.name}` does not "
                f"declare `{k}`: a caller of `{outer.name}` that passes `{k}` gets "
                f"`TypeError: got multiple values for keyword argument '{k}'`"
            )
    return out


def callers_note(changed: dict[str, tuple[str, str]], project: dict[str, str]) -> str:
    """Note for Dedalo, or "" when no changed signature has a call site out of line with it.

    Args:
        changed: {project path: (source at turn start, source now)} for the .py files written
            ("" before = new file, ignored).
        project: {project path: source now} for every .py file of the project.
    """
    changes = [c for path, (b, a) in changed.items() for c in signature_changes(path, b, a)]
    if not changes:
        return ""
    lines: list[str] = []
    for path, source in sorted(project.items()):
        if len(source) > _MAX_FILE_CHARS or not any(c.name in source for c in changes):
            continue
        tree = _parse(source)
        if tree is None:
            continue
        info, enclosing = _tree_info(tree), _enclosing(tree)
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            for change in changes:
                if not _refers_to(call, change, path, info):
                    continue
                outer = enclosing.get(id(call))
                if outer is not None and outer.name == change.name and path == change.module:
                    continue    # recursion / a method calling its parent's version
                where = f"in `{outer.name}`" if outer is not None else "at module level"
                lines.extend(f"- {path}:{call.lineno} {where} calls `{change.name}`: {p}."
                             for p in _problems(call, change, outer))
    if not lines:
        return ""
    head = []
    for c in changes:
        parts = []
        if c.added:
            parts.append("added " + ", ".join(f"`{n}`" for n in c.added))
        if c.removed:
            parts.append("removed " + ", ".join(f"`{n}`" for n in c.removed))
        head.append(f"`{c.name}` ({c.module}): {'; '.join(parts)}")
    shown = sorted(set(lines), key=lines.index)
    more = len(shown) - _MAX_LISTED
    return (
        "\n\nCALLERS OF CHANGED SIGNATURES: you changed the parameters of "
        + "; ".join(head)
        + ". Call sites in the project that are not aligned with the new signature:\n"
        + "\n".join(shown[:_MAX_LISTED])
        + (f"\n- ... and {more} more." if more > 0 else "")
        + "\nA parameter that callers must be able to set has to be declared and passed on at "
        "every level of the call chain, up to the public function the user calls."
    )
