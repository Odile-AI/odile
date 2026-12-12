#!/usr/bin/python3
"""Lexicon lint — the four retired terms fail `make check`.

`BRAND.md` §Lexicon bans "instance" and reserves its nouns, and §Brand review
(ODL-1046) adds the four retired terms this lint enforces: "log in" as a
control label or in the product's voice, "instance", "click" and "repeat the
password". A retired term in copy is a finding. The allow-list is five entries
(see `ALLOWED`): the deck's three `docs/CLAIMS.md` sentences, which stay
verbatim, and two protocol lines in the installer's machine record, which
ODL-1055 renames.

What is read:

  * `web/*.html`, `templates/*.html`, `templates/*.txt`,
    `templates/emails/*.txt` — the pages and messages a visitor or owner
    reads. In HTML, `<style>`, `<script>` and HTML comments are blanked first
    (line numbers preserved), so a CSS or JS comment cannot red the gate.
  * the non-docstring string constants of `app.py`,
    `installer/first_visit.py` and `verify/verify.py` — an `ast` walk.
    Docstrings and comments are excluded on purpose: they say "instance" and
    they are not copy.

Out of the scan, each with its reason: `templates/tenant-agents.md` (keeps the
deck's word, "can log in"), `README.md` (the repo front page),
`templates/emails/support.md` (the reply template, outside the lint by
`BRAND.md` §Email) and `templates/webapp-brand.js` (a script).

Matching mode: each term is a case-insensitive word-boundary noun, so
`instance_id`, `previous_instance` and `isinstance(` are not the retired noun.
An allow-list entry covers a hit when the entry's own words — whitespace
normalised — occur in the text and the hit falls inside that occurrence.

Usage:
    ./tools/lexicon_lint.py [--root .] [paths ...]

Exit codes: 0 clean, 1 findings.
"""

from __future__ import annotations

import argparse
import ast
import bisect
import re
import sys
from pathlib import Path
from typing import NamedTuple

SURFACE_GLOBS = (
    "web/*.html",
    "templates/*.html",
    "templates/*.txt",
    "templates/emails/*.txt",
)
PYTHON_SURFACE = ("app.py", "installer/first_visit.py", "verify/verify.py")
DEFAULT_PATHS = SURFACE_GLOBS + PYTHON_SURFACE

# The retired terms, exactly as the card names them: a term is matched as a
# whole word (or phrase), case-insensitively, with its inflections. `_` and a
# letter are both word characters, so `instance_id` and `isinstance(` are not
# the noun.
TERMS = (
    ("log in", re.compile(r"\blog(?:s|ged|ging)?\s+in\b", re.IGNORECASE)),
    ("instance", re.compile(r"\binstances?\b", re.IGNORECASE)),
    ("click", re.compile(r"\bclick(?:s|ed|ing)?\b", re.IGNORECASE)),
    ("repeat the password", re.compile(r"\brepeat\s+the\s+password\b", re.IGNORECASE)),
)


class Allowance(NamedTuple):
    """One allow-listed sentence and the reason it is not a finding."""

    term: str
    text: str
    source: str
    reason: str


# The whole allow-list, and it is exactly five entries. The first three are
# docs/CLAIMS.md's own rows (lines 53, 81 and 382) quoted verbatim on the FAQ,
# the privacy notice, the terms and the /verify pages. The access sentence is
# allow-listed by prefix: the pages also carry its shortened form, "No one at
# Odile can log in unless you grant it." The last two are the installer's
# machine-record protocol lines, which the lexicon renames in ODL-1055.
ALLOWED = (
    Allowance(
        "log in",
        "No one at Odile can log in unless you grant it",
        "docs/CLAIMS.md:53",
        "the deck's access sentence, quoted verbatim on six pages; prefix "
        "match, because the shortened form is the same row",
    ),
    Allowance(
        "log in",
        "This is Odile's tenant machine: one shared workspace on our measured "
        "AMD SEV-SNP machine. Odile holds this machine's boot key and can log in.",
        "docs/CLAIMS.md:81",
        "the deck's tenant-machine row, verbatim",
    ),
    Allowance(
        "log in",
        "Can Odile log in to my machine?",
        "docs/CLAIMS.md:382",
        "the deck's FAQ heading, verbatim",
    ),
    Allowance(
        "instance",
        "Instance: {instance_id}",
        "installer/first_visit.py:734",
        "protocol identifier: the recovery file's field label, in the machine "
        "record `RECOVERY_TEXT`, parsed back by `RECOVERY_INSTANCE_RE` "
        "(installer/odile_install.py:1203); the rename is ODL-1055",
    ),
    Allowance(
        "instance",
        "restore: this machine is not a rebuild (the seed names no previous instance)",
        "installer/first_visit.py:1171",
        "protocol line: the `restore` unit's message, byte-copied at "
        "installer/odile_install.py:5511; the rename is ODL-1055",
    ),
)

STYLE_RE = re.compile(r"<style\b.*?</style\s*>", re.DOTALL | re.IGNORECASE)
SCRIPT_RE = re.compile(r"<script\b.*?</script\s*>", re.DOTALL | re.IGNORECASE)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)

TEXT_SUFFIXES = {".html", ".htm", ".txt", ".md"}


def blank_preserving_lines(match: re.Match[str]) -> str:
    """Replace a cut with spaces, keeping every newline so line numbers hold."""
    return re.sub(r"[^\n]", " ", match.group(0))


def html_text(text: str) -> str:
    """One page's copy: `<style>`, `<script>` and HTML comments blanked."""
    for pattern in (STYLE_RE, SCRIPT_RE, HTML_COMMENT_RE):
        text = pattern.sub(blank_preserving_lines, text)
    return text


def normalise(text: str) -> tuple[str, list[int]]:
    """Collapse whitespace runs to one space and map each char to its offset.

    The offsets are strictly increasing, so a hit's original offset maps back
    to the comparison space and can be tested against an allowed sentence.
    """
    chars: list[str] = []
    offsets: list[int] = []
    pending_space = False
    for index, char in enumerate(text):
        if char.isspace():
            pending_space = bool(chars)
            continue
        if pending_space:
            # Map the collapsed run to its last whitespace char, so `offsets`
            # stays strictly increasing and a hit's offset maps back exactly.
            chars.append(" ")
            offsets.append(index - 1)
            pending_space = False
        chars.append(char)
        offsets.append(index)
    return "".join(chars), offsets


def covering_entry(text: str, start: int, term: str,
                   entries: tuple[Allowance, ...] = ALLOWED) -> Allowance | None:
    """The allow-list entry a hit falls inside, or None when it is a finding."""
    flat, offsets = normalise(text)
    flat_start = bisect.bisect_left(offsets, start)
    if flat_start >= len(offsets) or offsets[flat_start] != start:
        return None
    for entry in entries:
        if entry.term != term:
            continue
        needle, _ = normalise(entry.text)
        at = flat.find(needle)
        while at >= 0:
            if at <= flat_start < at + len(needle):
                return entry
            at = flat.find(needle, at + 1)
    return None


def text_units(text: str):
    """(term, unit text, offset in unit, line number) for one text surface."""
    for term, pattern in TERMS:
        for match in pattern.finditer(text):
            yield term, text, match.start(), text.count("\n", 0, match.start()) + 1


def docstring_nodes(tree: ast.AST) -> set[int]:
    """The `id()` of every docstring constant: module, class and function."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                 ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", [])
        if not body:
            continue
        first = body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
                and isinstance(first.value.value, str):
            found.add(id(first.value))
    return found


def python_units(text: str) -> list[tuple[str, str, int, int]]:
    """(term, unit text, offset in unit, line number) for a module's strings."""
    tree = ast.parse(text)
    docstrings = docstring_nodes(tree)
    units: list[tuple[str, str, int, int]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in docstrings:
            continue
        value = node.value
        for term, pattern in TERMS:
            for match in pattern.finditer(value):
                line = node.lineno + value.count("\n", 0, match.start())
                units.append((term, value, match.start(), line))
    return units


def units_for(name: str, text: str, *, python: bool):
    """One surface's units; an unparsable module yields one finding unit."""
    if not python:
        return text_units(text)
    try:
        return python_units(text)
    except SyntaxError as exc:
        return [("unparsable", f"{name}:{exc.lineno or 0}: unparsable python", 0, 0)]


def findings_for(name: str, text: str, *, python: bool,
                 entries: tuple[Allowance, ...] = ALLOWED) -> list[str]:
    """Every hit no allow-list entry covers, as `file:line: term`."""
    units = units_for(name, text, python=python)
    findings: list[str] = []
    for term, unit, offset, line in units:
        if term == "unparsable":
            findings.append(unit)
            continue
        if covering_entry(unit, offset, term, entries) is None:
            findings.append(f"{name}:{line}: retired term {term!r}")
    return findings


def covered_for(name: str, text: str, *, python: bool,
                entries: tuple[Allowance, ...] = ALLOWED):
    """(term, line, entry) for every hit an allow-list entry covers."""
    units = units_for(name, text, python=python)
    covered: list[tuple[str, int, Allowance]] = []
    for term, unit, offset, line in units:
        if term == "unparsable":
            continue
        entry = covering_entry(unit, offset, term, entries)
        if entry is not None:
            covered.append((term, line, entry))
    return covered


def collect(root: Path, paths: tuple[str, ...]) -> tuple[list[Path], list[str]]:
    """Resolve the requested paths to files; name the ones that do not exist."""
    files: list[Path] = []
    missing: list[str] = []
    for raw in paths:
        if any(char in raw for char in "*?["):
            files.extend(path for path in sorted(root.glob(raw)) if path.is_file())
            continue
        path = root / raw
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            files.extend(
                candidate for candidate in sorted(path.rglob("*"))
                if candidate.is_file() and candidate.suffix.lower() in TEXT_SUFFIXES
            )
        else:
            missing.append(raw)
    return files, missing


def surface_text(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    return html_text(text) if path.suffix in (".html", ".htm") else text


def scan_tree(root: Path, entries: tuple[Allowance, ...] = ALLOWED,
              paths: tuple[str, ...] = DEFAULT_PATHS):
    """(findings, covered) over the requested surface of one tree.

    `covered` is (file, term, line, entry): every hit an allow-list entry
    suppressed, so a test can prove the list names every such site.
    """
    findings: list[str] = []
    covered: list[tuple[str, str, int, Allowance]] = []
    files, missing = collect(root, paths)
    findings.extend(f"{raw}: missing" for raw in missing)
    scanned = 0
    for path in dict.fromkeys(files):
        scanned += 1
        name = path.relative_to(root).as_posix() if root in path.parents else path.name
        text = surface_text(path)
        python = path.suffix == ".py"
        findings.extend(findings_for(name, text, python=python, entries=entries))
        covered.extend((name, term, line, entry)
                       for term, line, entry in covered_for(
                           name, text, python=python, entries=entries))
    return findings, covered, scanned


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument("paths", nargs="*", help="files or directories to scan")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    paths = tuple(args.paths) if args.paths else DEFAULT_PATHS
    findings, _covered, scanned = scan_tree(root, paths=paths)

    if findings:
        print("lexicon lint: FAIL", file=sys.stderr)
        for finding in findings:
            print(f"  {finding}", file=sys.stderr)
        print(f"  {len(findings)} finding(s) across {scanned} file(s)", file=sys.stderr)
        return 1

    print(f"lexicon lint: OK ({scanned} file(s), 0 findings, "
          f"{len(TERMS)} retired terms, {len(ALLOWED)} allowed sentences)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
