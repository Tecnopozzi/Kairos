"""Mechanical gate of the paper. Exit 1 on any error.

    python paper/latex/scripts/check_papers.py            # draft
    python paper/latex/scripts/check_papers.py --final    # release: placeholders are errors too
    python paper/latex/scripts/check_papers.py --shared   # numbers used by more than one paper

It does not judge claims: that is the job of the zero-context audit and of the Critico (a hostile reviewer).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

LATEX = Path(__file__).resolve().parents[1]
PAPERS = ("unico", "unico_it")
# Arguments that may hold digits: names, keys, files, lengths, design constants.
NOT_PROSE = re.compile(r"\\(?:label|ref|eqref|pageref|cite[a-z]*|input|includegraphics|bibliography|url|href|texttt|design|quotednum|missingnumber|parbox|"
                       r"documentclass|usepackage|cmidrule|vspace|hspace|setlength|begin\{tabular\}|plan|figplan|todo)"
                       r"(?:\[[^\]]*\]|\([^)]*\))*(?:\{(?:[^{}]|\{[^{}]*\})*\})?")
MONTH = ("(?:January|February|March|April|May|June|July|August|September|October|November|December"
         "|gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre)")
DATE = re.compile(rf"\b\d{{1,2}}°?(?:--\d{{1,2}})?\s+{MONTH}(?:\s+\d{{4}})?\b|\b{MONTH}\s+\d{{4}}\b")


def strip_comments(tex: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", tex)


def sources(paper: Path) -> dict[Path, str]:
    return {f: strip_comments(f.read_text()) for f in sorted(paper.rglob("*.tex"))}


def typed_numbers(tex: str) -> list[tuple[int, str]]:
    """Numerals typed in the text instead of coming from numeri.tex."""
    blank = lambda m: re.sub(r"[^\n]", " ", m.group())
    tex = DATE.sub(blank, NOT_PROSE.sub(blank, tex))
    return [(tex.count("\n", 0, m.start()) + 1, m.group()) for m in re.finditer(r"(?<![A-Za-z\\])\d[\d.,]*", tex)]


def macros(tex: str) -> set[str]:
    return set(re.findall(r"\\([A-Za-z]+)", tex))


def check_paper(paper: Path, numbers: dict[str, dict], final: bool) -> list[str]:
    bad = []
    keys = set(re.findall(r"@\w+\{([^,]+),", (LATEX / "shared/refs.bib").read_text()))
    texts = sources(paper)
    if "\\input{../shared/preamble}" not in texts[paper / "main.tex"]:
        bad.append(f"{paper.name}/main.tex does not load the shared preamble")
    for f, tex in texts.items():
        where = f.relative_to(paper.parent)
        bad += [f"{where}:{n}: typed number {v!r}: use a macro of numeri.tex, or \\design{{}} for a design constant" for n, v in typed_numbers(tex)]
        for name in re.findall(r"\\(?:re)?newcommand\*?\{?\\([A-Za-z]+)", tex):
            if name in numbers:
                bad.append(f"{where}: \\{name} redefined: numbers live only in numeri.tex")
        for group in re.findall(r"\\cite[a-z]*(?:\[[^\]]*\])*\{([^}]*)\}", tex):
            bad += [f"{where}: citation {k.strip()!r} is not in shared/refs.bib" for k in group.split(",") if k.strip() not in keys]
        for fig in re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]*)\}", tex):
            stem = Path(fig).stem
            if not (LATEX / f"figs/{stem}.py").exists() or not (LATEX / f"figs/{stem}.pdf").exists():
                bad.append(f"{where}: figure {fig} needs figs/{stem}.py and figs/{stem}.pdf")
        for m in re.finditer(r"[\"“”]", tex):
            bad.append(f"{where}:{tex.count(chr(10), 0, m.start()) + 1}: straight or Unicode quote: use ``...''")
        if final and macros(tex) & {"plan", "figplan", "todo", "missingnumber"}:
            bad.append(f"{where}: placeholders left")
    if final and "finalpapertrue" not in texts[paper / "main.tex"]:
        bad.append(f"{paper.name}/main.tex: \\finalpapertrue is not set")
    return bad


def undefined(paper: Path) -> list[str]:
    """Undefined references and citations in main.log. The gate does not compile, so the log may be stale."""
    text = re.sub(r"(?m)^(.{79})\n", r"\1", (paper / "main.log").read_text(errors="replace"))  # TeX wraps at 79 columns
    found = re.findall(r"(?:Citation|Reference) `[^']+'.*?undefined(?: on input line \d+)?", text)
    return [f"{paper.name}: {m} (from the existing main.log, which may be stale: run build.sh)" for m in found]


def check_build(paper: Path, final: bool) -> list[str]:
    """What only the compiled paper shows."""
    pdf, log = paper / "main.pdf", paper / "main.log"
    if not pdf.exists() or not log.exists():
        return [f"{paper.name}: not compiled (run build.sh)", *(undefined(paper) if log.exists() else [])]
    inputs = [*paper.rglob("*.tex"), *(LATEX / "shared").glob("*.[tb]*"), *(LATEX / "figs").glob("*.pdf")]
    bad = [f"{paper.name}: main.pdf is older than {f.name}" for f in inputs if f.stat().st_mtime > pdf.stat().st_mtime]
    text = log.read_text(errors="replace")
    bad += undefined(paper)
    bad += [f"{paper.name}: {m}" for m in re.findall(r"multiply.defined labels", text)]
    bad += [f"{paper.name}: overfull line, {pt} pt" for pt in re.findall(r"Overfull \\hbox \(([\d.]+)pt", text) if float(pt) > 20]
    fonts = subprocess.run(["pdffonts", str(pdf)], capture_output=True, text=True, check=True).stdout.splitlines()[2:]
    bad += [f"{paper.name}: font not embedded: {line.split()[0]}" for line in fonts if line.split()[-5] != "yes"]
    words = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    if "??" in words:
        bad.append(f"{paper.name}: '??' in the PDF")
    if final and "[VERIFY]" in words:
        bad.append(f"{paper.name}: a cited entry still carries [VERIFY]")
    return bad


def check_figures() -> list[str]:
    """Each figure script must give back the committed PDF, byte for byte (same matplotlib)."""
    bad = []
    with tempfile.TemporaryDirectory() as tmp:
        for script in sorted((LATEX / "figs").glob("*.py")):
            if script.stem == "style":
                continue
            r = subprocess.run([sys.executable, str(script), tmp], capture_output=True, text=True)
            old, new = script.with_suffix(".pdf"), Path(tmp) / f"{script.stem}.pdf"
            if r.returncode:
                bad.append(f"figs/{script.name} fails: {r.stderr.strip().splitlines()[-1]}")
            elif not old.exists() or old.read_bytes() != new.read_bytes():
                bad.append(f"figs/{script.stem}.pdf is not what {script.name} produces today")
    return bad


def shared(numbers: dict[str, dict]) -> str:
    """Where the same number appears in several papers, to compare the sentences around it."""
    use: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for p in PAPERS:
        for f, tex in sources(LATEX / p).items():
            for i, line in enumerate(tex.splitlines(), 1):
                for name in macros(line) & numbers.keys():
                    use[name][p].append(f"{f.relative_to(LATEX)}:{i}: {line.strip()}")
    out = []
    for name, where in sorted(use.items()):
        if len(where) > 1:
            out += [f"\\{name} = {numbers[name]['tex']}  ({numbers[name]['what']})", *(f"    {s}" for v in where.values() for s in v)]
    return "\n".join(out) or "no number is used by more than one paper"


def main(argv: list[str]) -> int:
    numbers = {n["name"]: n for n in json.loads((LATEX / "shared/numeri.json").read_text())}
    if "--shared" in argv:
        print(shared(numbers))
        return 0
    final = "--final" in argv
    bad = []
    r = subprocess.run([sys.executable, str(LATEX / "scripts/build_numeri.py"), "--check"], capture_output=True, text=True)
    if r.returncode:
        bad.append("numbers: " + (r.stdout + r.stderr).strip().splitlines()[-1])
    bad += check_figures()
    for p in PAPERS:
        bad += check_paper(LATEX / p, numbers, final) + check_build(LATEX / p, final)
    # The release checks also run on a draft, so a pass never hides what --final would refuse.
    left = [] if final else [b for p in PAPERS for b in check_paper(LATEX / p, numbers, True) + check_build(LATEX / p, True)
                             if b not in bad]
    print("\n".join(bad) if bad else "all draft checks passed")
    if left:
        print(f"release leftovers, errors with --final ({len(left)}):\n" + "\n".join(left))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
