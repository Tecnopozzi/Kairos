"""Check that no benchmark task name appears anywhere in this repository.

Three checks, all literal and case-insensitive, over every text file (paths
included), skipping `.git`, `.venv*` and `__pycache__`:

1. Always: no SWE-bench style instance id (`owner__repo-NUMBER`), built-in
   task markers or private home-directory paths.
2. `--polyglot DIR`: no Aider Polyglot exercise as `language/exercise`
   (DIR is a clone of https://github.com/Aider-AI/polyglot-benchmark).
3. `--ids FILE`: no task id listed in FILE (one per line, e.g. SWE-bench
   instance ids), neither whole (`owner__repo-NUMBER`) nor short (`repo-NUMBER`).

    uv run python tools/check_task_names.py --polyglot ../polyglot-benchmark --ids ids.txt

Exit status 0 when nothing is found, 1 otherwise.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

# Construct literals so the scanner can check its own source and tests as well.
DEFAULT_NAMES = {
    "-".join(("conan", "19735")), "_".join(("space", "age")), "zip" + "per",
    *("go-" + name for name in ("hexadecimal", "octal", "ledger", "markdown")),
    "swe" + " race",
}
PRIVATE_HOME = re.compile(r"/" r"home/", re.I)

INSTANCE_ID = re.compile(r'(?<![\w.-])[\w.-]+__([\w.-]+-\d+)(?!\d)')


def polyglot_names(root: Path) -> set[str]:
    return {f'{p.parts[-4]}/{p.name}'.casefold() for p in root.glob('*/exercises/practice/*') if p.is_dir()}


def id_names(path: Path) -> set[str]:
    names = set()
    for line in path.read_text(encoding='utf-8').split():
        names.add(line.casefold())
        match = INSTANCE_ID.fullmatch(line)
        if match:
            names.add(match[1].casefold())
    return names


def files(root: Path):
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root).parts
        if (path.is_file() and not path.is_symlink() and '__pycache__' not in rel and '.git' not in rel
                and not any(part.startswith('.venv') for part in rel)):
            data = path.read_bytes()
            if b'\x00' not in data:
                yield path, '/'.join(rel), data.decode('utf-8', errors='replace')


def check(root: Path, names: set[str] | None = None) -> list[str]:
    names = DEFAULT_NAMES | (names or set())
    patterns = [INSTANCE_ID, PRIVATE_HOME]
    if names:
        patterns.append(re.compile(r'(?<![\w-])(?:' + '|'.join(
            map(re.escape, sorted(names, key=len, reverse=True))) + r')(?![\w-])', re.I))
    found = []
    for path, rel, text in files(root):
        for number, line in enumerate([rel, *text.splitlines()]):
            for pattern in patterns:
                match = pattern.search(line)
                if match:
                    found.append(f'{rel}:{number or "path"}: {match[0]}')
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('root', nargs='?', type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument('--polyglot', type=Path, help='clone of Aider-AI/polyglot-benchmark')
    parser.add_argument('--ids', type=Path, action='append', default=[], help='file with one task id per line')
    args = parser.parse_args()
    names = DEFAULT_NAMES | (polyglot_names(args.polyglot) if args.polyglot else set())
    if args.polyglot and not polyglot_names(args.polyglot):
        parser.error(f'no exercises found under {args.polyglot}/*/exercises/practice/')
    for path in args.ids:
        names |= id_names(path)
    found = check(args.root, names)
    for line in found:
        print(line)
    print(f'{len(names)} task names checked, plus the instance-id pattern; found: {len(found)}')
    return 1 if found else 0


if __name__ == '__main__':
    raise SystemExit(main())
