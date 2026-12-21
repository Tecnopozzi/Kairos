"""Verifica AST degli import interni, inclusi quelli lazy e relativi."""
from __future__ import annotations
import ast
import importlib.util
from pathlib import Path
import sys


def check(root: Path) -> tuple[int, list[str]]:
    count = 0
    errors = []
    for path in sorted((root / 'kairos').rglob('*.py')):
        module = '.'.join(path.relative_to(root).with_suffix('').parts)
        package = module if path.name == '__init__.py' else module.rpartition('.')[0]
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            names = []
            if isinstance(node, ast.Import):
                names = [entry.name for entry in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ''
                if node.level:
                    base = importlib.util.resolve_name('.' * node.level + base, package)
                base_path = root.joinpath(*base.split('.'))
                if base.startswith('kairos') and base_path.is_dir():
                    names = [base + '.' + entry.name for entry in node.names]
                else:
                    names = [base]
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and node.func.attr == 'import_module' and node.args
                  and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                names = [node.args[0].value]
            for name in names:
                if not name.startswith('kairos.'):
                    continue
                count += 1
                target = root.joinpath(*name.split('.'))
                if not target.is_dir() and not target.with_suffix('.py').is_file():
                    errors.append(f'{path.relative_to(root)}:{node.lineno}: {name}')
    return count, errors


if __name__ == '__main__':
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    count, errors = check(root)
    print(f'Import interni controllati: {count}; fuori confine: {len(errors)}')
    for error in errors:
        print(error)
    raise SystemExit(bool(errors))
