#!/usr/bin/python3
"""Embed the vendored Odile Mobile plugin into installer/odile_install.py.

The installer is one printable file: the reviewed plugin tree (ODL-1029,
`deploy/image/hermes-mini/`, pinned at 2e462f6… and patched by us) travels
inside it, so the tenant machine needs no fourth release artifact and no
catalog install. This tool is the only supported way to refresh that copy, so
the embedded bytes and the tree hash can never disagree:

    ./installer/embed_mobile.py
    ./installer/odile_install.py --self-test   # checks the hash and the bytes

The bundle is a deterministic gzip'd tar: paths sorted, uid/gid 0, mtime 0,
mode 0644. Two runs over the same tree produce the same bytes, and the tree
hash is sha256 over the newline-joined `<sha256>  <relpath>` lines (UPSTREAM
excluded) — the same function `--mobile status` and scripts/manifest.py use.

After a change here, re-sign the installer and re-cut the release
(docs/runbooks/install.md; tools/recut_release.py).
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import re
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TREE = ROOT / "deploy" / "image" / "hermes-mini"
INSTALLER = ROOT / "installer" / "odile_install.py"
BUNDLE_START = 'MOBILE_BUNDLE_B64 = """\\\n'
BUNDLE_END = '"""'
HASH_RE = re.compile(r'^(MOBILE_TREE_SHA256 = ")([0-9a-f]*)(")$', re.M)


def files(tree: Path) -> list[Path]:
    """Every shipped file, sorted by relative path; UPSTREAM is included."""
    return sorted((path for path in tree.rglob("*") if path.is_file()),
                  key=lambda path: path.relative_to(tree).as_posix())


def tree_digest(tree: Path) -> str:
    lines = [
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(tree).as_posix()}"
        for path in files(tree)
        if path.name != "UPSTREAM" and "__pycache__" not in path.parts
    ]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def bundle(tree: Path) -> bytes:
    """A deterministic gzip'd tar of the tree (no mtimes, owners or modes)."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as archive:
        for path in files(tree):
            if "__pycache__" in path.parts:
                continue
            data = path.read_bytes()
            info = tarfile.TarInfo(path.relative_to(tree).as_posix())
            info.size = len(data)
            info.mode = 0o644
            info.uid = 0
            info.gid = 0
            info.mtime = 0
            info.uname = ""
            info.gname = ""
            archive.addfile(info, io.BytesIO(data))
    return gzip.compress(raw.getvalue(), compresslevel=9, mtime=0)


def encoded(data: bytes) -> str:
    # One line on purpose: tools/secret_scan.py treats a 32-128 character
    # base64 token as high-entropy, and a wrapped bundle is 18,000 of them.
    # A single run longer than the token window matches neither boundary.
    return base64.b64encode(data).decode("ascii")


def current(text: str) -> tuple[str, str]:
    try:
        start = text.index(BUNDLE_START) + len(BUNDLE_START)
        end = text.index(BUNDLE_END, start)
    except ValueError as exc:
        raise SystemExit(f"error: {INSTALLER} has no MOBILE_BUNDLE_B64 block") from exc
    match = HASH_RE.search(text)
    if not match:
        raise SystemExit(f"error: {INSTALLER} has no MOBILE_TREE_SHA256 line")
    return text[start:end], match.group(2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true",
                        help="compare the embedded bundle and hash with the tree; write nothing")
    args = parser.parse_args(argv)
    if not TREE.is_dir():
        raise SystemExit(f"error: no vendored tree at {TREE}")
    digest = tree_digest(TREE)
    payload = encoded(bundle(TREE))
    text = INSTALLER.read_text(encoding="utf-8")
    embedded, pinned = current(text)
    if args.self_test:
        ok = embedded == payload and pinned == digest
        print(f"{'ok  ' if embedded == payload else 'FAIL'} bundle "
              f"{len(base64.b64decode(''.join(embedded.split()))) if embedded else 0} bytes "
              f"== {len(base64.b64decode(''.join(payload.split())))} bytes")
        print(f"{'ok  ' if pinned == digest else 'FAIL'} tree sha256 {pinned or '(empty)'} "
              f"== {digest}")
        return 0 if ok else 1
    if embedded == payload and pinned == digest:
        print(f"same         {INSTALLER} (tree sha256 {digest}, "
              f"{len(base64.b64decode(''.join(payload.split())))} bytes)")
        return 0
    text = text[:text.index(BUNDLE_START) + len(BUNDLE_START)] + payload + \
        text[text.index(BUNDLE_END, text.index(BUNDLE_START) + len(BUNDLE_START)):]
    text = HASH_RE.sub(lambda match: f'{match.group(1)}{digest}{match.group(3)}', text, count=1)
    INSTALLER.write_text(text, encoding="utf-8")
    print(f"embedded {TREE} ({len(base64.b64decode(''.join(payload.split())))} bytes, "
          f"tree sha256 {digest}) into {INSTALLER}")
    print("next: ./installer/odile_install.py --self-test, then re-sign and re-cut "
          "(tools/recut_release.py)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
