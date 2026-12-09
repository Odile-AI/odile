#!/usr/bin/python3
"""Re-cut the signed release after the installer's sources change.

The installer, the manifest that names it, and the release document that names
both are a chain of hashes, and three of them are signed. Editing anything the
installer embeds — a script it pins, the wrapper, the meter it carries — breaks
that chain in a way no test can paper over: the pair ships a signature that does
not match its own bytes.

This script re-derives the chain from the tree and re-signs it with the HQ key:

    /usr/bin/python3 tools/recut_release.py            # cut and sign
    /usr/bin/python3 tools/recut_release.py --check     # verify only

It writes four files, four signatures, and one field:

    installer/odile_install.py.sig      over the installer
    release/odile_install.py            a byte copy of the installer
    release/odile_install.py.sig
    release/manifest.json               installer_sha256, audit_sha256,
                                        backup_sha256 and plugins.hermes-mini
                                        re-derived from the installer
    release/manifest.json.sig
    release/release.json                manifest sha256, artefact size + sha256
    release/release.json.sig
    odile-verify.pin                    `provision_release` = release.json's
                                        `release`, and
                                        `provision_release_sha256` = that
                                        document's SHA-256; every other byte
                                        untouched

The last line is the reason a cut exists as one command. `release/release.json`
is the one source of truth for the release a build bakes: the sealed image
derives its measured line's `bb.release=` from it, and the pool's recycle
passes the pin's `provision_release` into that line and refuses a build whose
release differs (`odilectl/recycle.build_pair`). A cut that moved the document
and not the pin left the two disagreeing for two dozen releases, and every
drawn machine refused to build (2026-12-09). The cut now writes the pin from
the document, and `--check` fails when they disagree, so `make check` sees a
tree cut by hand.

The id is written *with* the document's hash because the id does not move on a
re-cut: `release/release.json` said `2026.12.07-2` before and after the 19:53Z
installer re-cut on 8 December and after the 03:25Z manifest merge on 9
December, with a different installer and manifest each time. An equality on the
id alone would pass while the build baked other bytes.

The attestation fields beside it are a different thing and are only ever
additive: `releases` is keyed by the Servury image release a tenant may still
be booting, and `--print-pin` merges a refreshed demo record into this same
file. The writer here touches `provision_release` alone.

It does **not** touch deploy/image/tenant-image.pin: that pin is produced by the
image build (deploy/image/uki.sh) from built artefacts, so re-deriving it needs
the bench, not this script. `--check` reports whether the pin's hook_sha256 still
matches the hook in the tree, so a stale pin is named rather than shipped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
KEY = pathlib.Path("/root/.odile/installer-signing.pem")
PIN = ROOT / "deploy" / "image" / "tenant-image.pin"
HOOK = ROOT / "spike" / "sealed-unlock" / "initramfs" / "bb-sealed-unlock"
RELEASE_DOCUMENT = pathlib.Path("release") / "release.json"
RELEASE_PIN = pathlib.Path("odile-verify.pin")

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
# The release-id shape is one rule with one definition (`odilectl.state`), so a
# cut cannot write a pin the control plane would refuse to order from.
from odilectl.state import RELEASE_ID_RE  # noqa: E402


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def release_document(root: pathlib.Path) -> dict:
    """The tree's own name for the release it bakes, or `ValueError`."""
    try:
        document = json.loads((pathlib.Path(root) / RELEASE_DOCUMENT).read_text(encoding="utf-8"))
    except OSError as error:
        raise ValueError(f"no {RELEASE_DOCUMENT} in {root}: {error.strerror}") from None
    except ValueError as error:
        raise ValueError(f"{pathlib.Path(root) / RELEASE_DOCUMENT} is not JSON: {error}") from None
    if not isinstance(document, dict):
        raise ValueError(f"{pathlib.Path(root) / RELEASE_DOCUMENT} is not a JSON object")
    return document


def release_document_sha256(root: pathlib.Path) -> str:
    """The bytes the pin's identity names: `release/release.json` as cut."""
    path = pathlib.Path(root) / RELEASE_DOCUMENT
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as error:
        raise ValueError(f"no {RELEASE_DOCUMENT} in {root}: {error.strerror}") from None


def pin_drift(root: pathlib.Path = ROOT,
              pin_path: pathlib.Path | None = None) -> str | None:
    """`None` when the pin names the release the tree bakes; else the sentence.

    Two comparisons, because the release id alone is not an identity: a re-cut
    moves the bytes and keeps the id (`release/release.json` said
    `2026.12.07-2` before and after the 19:53Z installer re-cut on 8 December
    and after the 03:25Z manifest merge on 9 December, with a different
    installer and manifest each time). So the pin carries the document's SHA-256
    beside the id, and a tree whose document moved without the cut's write is a
    drift — as is a pin that predates the field.

    Used by `--check` and by the repository's own test, so a hand cut reds
    `make check` instead of stopping the next pool draw at build time.
    """
    root = pathlib.Path(root)
    path = pathlib.Path(pin_path) if pin_path else root / RELEASE_PIN
    try:
        baked = release_document(root).get("release")
        baked_sha = release_document_sha256(root)
    except ValueError as error:
        return f"{error}; the pin at {path} cannot be checked against it"
    if not isinstance(baked, str) or not baked.strip():
        return f"{RELEASE_DOCUMENT} in {root} has no release key"
    try:
        pin = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        return f"no pin at {path}: {error.strerror}"
    except ValueError as error:
        return f"the pin at {path} is not JSON: {error}"
    if not isinstance(pin, dict):
        return f"the pin at {path} is not a JSON object"
    named = pin.get("provision_release")
    if not isinstance(named, str) or not named.strip():
        return (
            f"the pin at {path} has no provision_release; the build bakes "
            f"{baked} and the pin must name it (run tools/recut_release.py)"
        )
    if named.strip() != baked.strip():
        return (
            f"the pin at {path} names provision_release {named.strip()!r}, but "
            f"{RELEASE_DOCUMENT} bakes {baked.strip()!r}; a drawn build would refuse "
            f"(run tools/recut_release.py)"
        )
    recorded_sha = pin.get("provision_release_sha256")
    if not isinstance(recorded_sha, str) or not recorded_sha.strip():
        return (
            f"the pin at {path} has no provision_release_sha256; the release id "
            f"does not move on a re-cut, so the pin must name the document's bytes "
            f"(run tools/recut_release.py)"
        )
    if recorded_sha.strip() != baked_sha:
        return (
            f"the pin at {path} names provision_release_sha256 "
            f"{recorded_sha.strip()!r}, but {RELEASE_DOCUMENT} hashes to "
            f"{baked_sha!r} under the same release id {baked.strip()!r}: the tree "
            f"was re-cut without writing the pin (run tools/recut_release.py)"
        )
    return None


def write_provision_release(root: pathlib.Path = ROOT,
                             pin_path: pathlib.Path | None = None) -> str:
    """Make the pin name the release the tree bakes; nothing else moves.

    The one field a cut owns in this file. The `releases` map is additive and
    `--print-pin` refreshes the demo record beside it, so the write re-serialises
    the document exactly as `odile-verify --print-pin` does and leaves every
    other value — and its order — alone: the pin's bytes outside this one field
    are the pin's history.
    """
    root = pathlib.Path(root)
    path = pathlib.Path(pin_path) if pin_path else root / RELEASE_PIN
    baked = release_document(root).get("release")
    if not isinstance(baked, str) or not RELEASE_ID_RE.match(baked.strip()):
        raise ValueError(f"{RELEASE_DOCUMENT} in {root} names {baked!r}, not a release id")
    baked = baked.strip()
    baked_sha = release_document_sha256(root)
    try:
        pin = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ValueError(f"no pin at {path}: {error.strerror}") from None
    except ValueError as error:
        raise ValueError(f"the pin at {path} is not JSON: {error}") from None
    if not isinstance(pin, dict):
        raise ValueError(f"the pin at {path} is not a JSON object")
    if (pin.get("provision_release") == baked
            and pin.get("provision_release_sha256") == baked_sha):
        return baked
    pin["provision_release"] = baked
    # The id survives a re-cut; the bytes are the identity. Written beside it so
    # a build can name the exact document it baked (the CoS measured three
    # different 2026.12.07-2 builds on 7-9 December).
    pin["provision_release_sha256"] = baked_sha
    path.write_text(json.dumps(pin, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return baked


def sign(path: pathlib.Path, key: pathlib.Path) -> None:
    subprocess.run([sys.executable, str(ROOT / "scripts" / "manifest.py"), "sign",
                    "--manifest", str(path), "--key", str(key)], check=True,
                   stdout=subprocess.DEVNULL)


def verify(path: pathlib.Path) -> str:
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / "manifest.py"),
                             "verify", "--manifest", str(path)],
                            capture_output=True, text=True)
    output = (result.stdout or "") + (result.stderr or "")
    for line in output.splitlines():
        if line.startswith("signature: OK"):
            return line
    return "FAILED: " + output.strip().splitlines()[-1] if output.strip() else "FAILED"


def installer_manifest(path: pathlib.Path) -> dict:
    """The installer's own `--manifest` record, read from its bytes."""
    result = subprocess.run([sys.executable, str(path), "--manifest"],
                            capture_output=True, text=True)
    if result.returncode != 0:
        return {}
    try:
        return json.loads(result.stdout)
    except ValueError:
        return {}


def check() -> int:
    manifest = json.loads((ROOT / "release" / "manifest.json").read_text())
    release = json.loads((ROOT / "release" / "release.json").read_text())
    installer = ROOT / "release" / "odile_install.py"
    ok = True

    def same(label: str, left: str, right: str) -> None:
        nonlocal ok
        if left == right:
            print(f"  ok    {label} {left[:16]}…")
        else:
            print(f"  FAIL  {label} {left[:16]}… != {right[:16]}…")
            ok = False

    same("installer", sha256(installer), manifest["installer_sha256"])
    same("installer", sha256(installer), release["artifacts"]["installer"]["sha256"])
    same("installer size", str(installer.stat().st_size), str(release["artifacts"]["installer"]["size"]))
    same("manifest", sha256(ROOT / "release" / "manifest.json"), release["manifest"]["sha256"])
    same("installer copy", sha256(ROOT / "installer" / "odile_install.py"), sha256(installer))
    # The pin names the release the build bakes. One field, one comparison:
    # `pin_drift` is the same function the repository's test calls, so a tree
    # cut by hand reds `make check` and this check names the same sentence.
    drift = pin_drift(ROOT)
    if drift is None:
        print(f"  ok    pin provision_release {release['release']} "
              f"(document {release_document_sha256(ROOT)[:16]}…)")
    else:
        print(f"  FAIL  {drift}")
        ok = False
    # The programs the installer embeds are the ones the release manifest names
    # (the handoff audit, t_87943990; the tenant backup, t_e0475dba). A row that
    # disagrees with the installer this document names is the mismatch the row
    # exists to catch; a document cut before the row existed is reported, not
    # failed.
    shipped = installer_manifest(installer)
    for label, field in (("audit", "audit_sha256"), ("backup", "backup_sha256")):
        pin = shipped.get(field)
        recorded = manifest.get(field)
        if pin and recorded:
            same(label, recorded, pin)
        elif pin:
            print(f"  warn  {label} (the manifest predates the row; the installer pins {pin[:16]}…)")
    # ADR-010 §3's pin row: `plugins.hermes-mini` is what a user compares after
    # `sha256sum -r` over the installed tree, so it must name the tree this
    # installer ships. The face fix 18a91eb8 re-embedded the plugin and
    # re-signed the manifest but left the row behind, and a converged install
    # then reported drift against the signed document (ODL-1030 round 2).
    plugin_pin = shipped.get("mobile_plugin_sha256")
    plugin_recorded = (manifest.get("plugins") or {}).get("hermes-mini")
    if plugin_pin and plugin_recorded:
        same("plugin hermes-mini", plugin_recorded, plugin_pin)
    elif plugin_pin:
        print(f"  warn  plugin hermes-mini (the manifest predates the row; "
              f"the installer pins {plugin_pin[:16]}…)")
    for name in ("installer/odile_install.py", "release/odile_install.py",
                 "release/manifest.json", "release/release.json"):
        line = verify(ROOT / name)
        print(f"  {'ok   ' if line.startswith('signature: OK') else 'FAIL '} signature {name}: {line[:60]}")
        ok = ok and line.startswith("signature: OK")

    if PIN.exists() and HOOK.exists():
        pin = json.loads(PIN.read_text())
        same("pin hook_sha256", sha256(HOOK), pin.get("hook_sha256", ""))
    return 0 if ok else 1


def cut(key: pathlib.Path) -> int:
    installer = ROOT / "installer" / "odile_install.py"
    release_installer = ROOT / "release" / "odile_install.py"
    release_installer.write_bytes(installer.read_bytes())
    installer_hash = sha256(release_installer)

    manifest_path = ROOT / "release" / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["installer_sha256"] = installer_hash
    # A re-cut after a program the installer embeds moved must move its row
    # too, or the release would name a program the installer it ships does not
    # write: the handoff audit `/verify` quotes (t_87943990) and the tenant
    # backup program (t_e0475dba).
    shipped = installer_manifest(release_installer)
    for field in ("audit_sha256", "backup_sha256"):
        pin = shipped.get(field)
        if pin:
            manifest[field] = pin
    # ADR-010 §3's pin row moves with the tree it names, for the same reason:
    # a re-embed that re-signed the manifest but left `plugins.hermes-mini`
    # behind made a converged install report drift (ODL-1030 round 2).
    plugin_pin = shipped.get("mobile_plugin_sha256")
    if plugin_pin:
        manifest.setdefault("plugins", {})["hermes-mini"] = plugin_pin
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    manifest_hash = sha256(manifest_path)

    release_path = ROOT / "release" / "release.json"
    release = json.loads(release_path.read_text())
    release["manifest"]["sha256"] = manifest_hash
    release["artifacts"]["installer"]["sha256"] = installer_hash
    release["artifacts"]["installer"]["size"] = release_installer.stat().st_size
    release_path.write_text(json.dumps(release, indent=2, sort_keys=True) + "\n")
    # The pin follows the document in the same cut: the sealed image derives
    # its measured `bb.release=` from release.json and the recycle passes the
    # pin's value into that line, so a cut that moved one and not the other
    # left every drawn machine refusing to build (2026-12-09).
    named = write_provision_release(ROOT)

    for target in (release_installer, manifest_path, release_path, installer):
        sign(target, key)
        print(f"signed {target.relative_to(ROOT)}")
    print(f"installer {installer_hash}")
    print(f"manifest  {manifest_hash}")
    print(f"pin       provision_release {named}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Re-cut and re-sign the release pair.")
    parser.add_argument("--check", action="store_true", help="verify only, change nothing")
    parser.add_argument("--key", default=str(KEY))
    args = parser.parse_args(argv)
    if args.check:
        return check()
    if not pathlib.Path(args.key).exists():
        print(f"recut: no key at {args.key}", file=sys.stderr)
        return 2
    code = cut(pathlib.Path(args.key))
    print("--- verify ---")
    return code or check()


if __name__ == "__main__":
    sys.exit(main())
