"""Recycle a pooled machine into a tenant's own pair, and prove it answers.

ADR-009 §5. `pool.acquire` hands a run one paid machine; this module is what
makes that machine serve a *person*: compose the per-machine line from the
provider's facts (never from the previous tenant's text), build and publish the
sealed pair with Servury's real `snpreport` baked in, trim the panel fence to
this one id and put it back byte-for-byte, recycle through the panel, and wait
for the machine's own `/verify`.

Three rules shape the module:

* **A refusal before the first write.** The network facts, the release stamp and
  the `snpreport` hash are all read before anything is built; a missing fact is
  a `RecycleError` whose step names the phase, and the caller returns the
  machine to the pool.
* **The fence is restored in a `finally`.** The panel's destructive verb reads
  `/root/.odile/servury_uki_server_id` strictly (exactly one id), so the file is
  widened out to this machine and restored from a 0600 sidecar even when the
  panel fails. A run killed inside the window leaves a `.trimmed` marker whose
  pid the next entry sees dead and repairs from `.resting`.
* **Every seam is a module global.** `RUN`, `PROVIDER_GET`, `VERIFY_FETCH` and
  `SLEEP` are the only places this module touches the world, so the tests drive
  the whole order against a temp database with no network and no child process.

The line is one physical line. A newline in it would change the measurement the
guest makes, so `compose_line` joins exactly these tokens, in this order, and
nothing else.
"""

from __future__ import annotations

import base64
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import dns, pool

# The release binary Servury ships inside blackbox-images-2026.11.1. The bench
# stand-in derives its keys from the command line; on a real SNP guest its boot
# report reads `status: report_failed`, /verify never answers, and the first
# measured recycle reproduced exactly that (ADR-009 §2). Absent or different is
# a refusal, never a silent fallback.
SNPRREPORT_SHA256 = "1e2a6c0782bebf471a6973a2bf1f0eee5fac86005a5ee56c5b8939ef40cacc77"
SNPRREPORT_PIN_SHOWN = "1e2a6c07…"

DEFAULT_CHROOT = "/var/tmp/bb/chroot"
DEFAULT_SOURCE = "/var/tmp/bb/src/blackbox-images"
DEFAULT_FENCE = Path("/root/.odile/servury_uki_server_id")
# The release-keyed rootfs cache (ODL-1129): a disk-backed tree that outlives
# one recycle, beside the worker's build scratch under /var/lib/odile/recycle
# (the claim and bench units bind it at /var/tmp/odile-build and allow writes
# there). Never under the per-run build dir or /tmp's tmpfs.
DEFAULT_ROOTFS_CACHE = Path("/var/lib/odile/recycle/rootfs-cache")

# Measured 2026-12-31 on the bench (`fleet-rowan-45`): the guest booted at
# 04:12:12Z, `/verify` answered 200 at 04:27:31Z (990 s after the wait began),
# and the installer ran 14m 49s to `tenant: provisioned` at 04:28:48Z. The old
# 900 s bound raised at 04:26:05Z, 78 s before the installer ended; 1800 s
# (30 min) outlives the measured boot and leaves the installer room. It bounds
# a stalled boot, not the whole recycle (which already contains the 420 s panel
# wait).
VERIFY_TIMEOUT_SECONDS = 1800.0
VERIFY_INTERVAL_SECONDS = 15.0

RELEASES_BASE = "https://odile.fyi/releases"

_TOKEN_RE = re.compile(r"odile\.token=[^\s)]+")


class RecycleError(Exception):
    """A refusal that names its phase, so the caller can log and release."""

    def __init__(self, step: str, reason: str, *, no_certificate: bool = False) -> None:
        # A tool's stderr can echo the measured line, and this reason travels
        # into the caller's log, the pool row and the failure alert: mask the
        # token here, once, rather than trusting every sink to do it.
        self.step = step
        self.reason = redact(reason)
        # ODL-1128: a `/verify` wait that ended without any HTTP answer never
        # saw a certificate for the hostname (the measured 2026-12-31 failure
        # was a TLS handshake alert while Let's Encrypt refused a sixth
        # certificate). The caller turns this flag into the account's reason;
        # the reason sentence itself stays stable for the existing wait tests.
        self.no_certificate = bool(no_certificate)
        super().__init__(f"{step}: {self.reason}")


@dataclass
class Pair:
    """The built tenant artefacts and the digest each URL is named after."""

    root: Path
    disk: Path
    uki: Path
    disk_sha: str
    uki_sha: str


@dataclass
class RecycleResult:
    """What one successful recycle produced, for the caller's record."""

    server_id: str
    slug: str
    pair: Pair
    urls: dict
    panel_seconds: float
    verify_seconds: float


# ------------------------------------------------------------------ the seams


def RUN(argv, env=None):
    """Run one build/publish/panel command; nonzero is a refusal.

    The default is the whole subprocess surface of this module. Tests replace
    it with a recorder, which is why the argv is built as strings here. `env`
    is the per-run build environment (`TMPDIR`, `ODILE_SEALED_ROOTFS`); the
    panel calls pass none and inherit the unit's.
    """
    try:
        result = subprocess.run(
            [str(item) for item in argv],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
    except OSError as error:
        raise RecycleError(
            "build", f"cannot run {Path(str(argv[0])).name}: {error}"
        ) from None
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "").strip().splitlines()
        detail = tail[-1][:200] if tail else "no output"
        raise RecycleError(
            "build",
            f"{Path(str(argv[0])).name} exited {result.returncode}: {detail}",
        )
    return result


def network_facts(data: dict) -> dict:
    """The provider's network facts, out of the API's `data` object.

    `providers/servury.boot_image()` answers the API's `data`:
    `{"boot_image": {"network": {...}, "image": {...}}, "server": {...}}`.
    Reading `data["network"]` found nothing on the draw path's first live use,
    and every drawn machine was refused with `line: no network facts: ipv4 is
    missing` (measured 2026-12-09T04:22:04Z). The nested object wins when both
    shapes are present; the flat one stays for the seams that hand this
    function a bare network object.
    """
    nested = data.get("boot_image")
    if isinstance(nested, dict):
        network = nested.get("network")
        if isinstance(network, dict) and network:
            return network
    flat = data.get("network")
    return flat if isinstance(flat, dict) else {}


def PROVIDER_GET(config, action, server_id):
    """The provider's `data` object for one action; the network facts live in it.

    Only `data["boot_image"]["network"]` (or a flat `data["network"]`) is read
    downstream: `data["boot_image"]["image"]` holds the previous tenant's
    `image.cmdline`, and logging it would leak their line. The adapter is built
    through the provider package, so the vendor's name and URL stay in the one
    file that knows them (the boundary test's rule).
    """
    from .providers import build

    provider = build(config)
    reader = getattr(provider, "boot_image", None)
    if reader is None:
        raise RecycleError("line", f"{provider.name} has no boot-image call")
    try:
        answer = reader(server_id)
    except Exception as error:  # the adapter raises its own ProviderError
        raise RecycleError(
            "line", f"{action} for {server_id} failed: {str(error)[:200]}"
        ) from None
    if not isinstance(answer, dict):
        raise RecycleError("line", f"{action} for {server_id} returned no object")
    return answer


def VERIFY_FETCH(url):
    """GET one /verify URL and return its HTTP status; transport errors raise.

    `urlopen` raises `HTTPError` for every non-2xx answer, so that error is
    caught here and its code returned: a 503 from an installer that has not
    finished yet is an HTTP answer (the TLS handshake succeeded, the hostname
    has its certificate), distinct from a certificate or transport failure,
    which stays an exception (`URLError`, `ssl.SSLError`, timeout).
    """
    try:
        with urllib.request.urlopen(url, timeout=10) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code


def SLEEP(seconds):
    time.sleep(seconds)


def redact(text: str) -> str:
    """Mask every `odile.token=` value; the token is the machine's key."""
    return _TOKEN_RE.sub("odile.token=<redacted>", text)


# ------------------------------------------------------------------ the fence


def _boot_id() -> str:
    """The current boot's id; a marker from another boot's pid is stale."""
    try:
        return (
            Path("/proc/sys/kernel/random/boot_id")
            .read_text(encoding="utf-8")
            .strip()
        )
    except OSError:
        return "unknown"


def _write_private(path: Path, data: bytes) -> None:
    """Write `data` 0600 with no symlink and no pre-existing target."""
    descriptor = os.open(
        str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
    )
    try:
        os.write(descriptor, data)
    finally:
        os.close(descriptor)


def write_secret(path: Path, text: str) -> Path:
    """The one writer of a secret file: 0600, O_EXCL, O_NOFOLLOW.

    `O_EXCL` refuses a planted target and `O_NOFOLLOW` refuses a planted link;
    the caller has already made a 0700 directory, so the file is the only copy.
    """
    _write_private(Path(path), text.encode("utf-8"))
    return Path(path)


class Fence:
    """Trim the panel's one-id allow-list to this machine, then put it back.

    The panel's destructive verb refuses a list of two, so the file must name
    exactly the machine being recycled. The resting bytes go to a 0600 sidecar
    beside it, a marker names the pid that owns the window, and `restore`
    replaces the file once and verifies the bytes, the mode and the owner.

    All three files sit directly in `/root/.odile`, which is what the unit's
    `ReadWritePaths` names: the sidecars do not exist at unit start, and a path
    that does not exist there is a 226/NAMESPACE failure.
    """

    def __init__(self, path: Path = DEFAULT_FENCE) -> None:
        self.path = Path(path)
        self.resting = Path(str(self.path) + ".resting")
        self.trimmed = Path(str(self.path) + ".trimmed")

    def _marker(self) -> dict:
        try:
            payload = json.loads(self.trimmed.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _stale(self) -> bool:
        """True when the marker's owner is gone, so its window can be repaired."""
        marker = self._marker()
        pid = marker.get("pid")
        if not isinstance(pid, int):
            return True
        boot = marker.get("boot")
        if boot and boot != _boot_id():
            return True  # a pid from another boot may now name an unrelated process
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False  # alive, just not ours
        return False

    def recover(self) -> None:
        """Repair a window killed mid-recycle before doing anything else.

        Without this a trimmed fence survives as exactly one id, and
        `tools/uki_cycle.py`'s default target silently becomes the pooled
        machine.
        """
        if not self.trimmed.exists():
            return
        if not self._stale():
            raise RecycleError("fence", f"held by live pid {self._marker().get('pid')}")
        if self.resting.is_file():
            self._restore_from_sidecar()
        else:
            # `widen` writes the resting copy before the marker, so a marker
            # without one means the sidecar was lost by hand: refusing is safer
            # than leaving the fence trimmed to one machine forever.
            raise RecycleError(
                "fence", f"trimmed marker without a resting copy at {self.resting}"
            )

    def widen(self, server_id: str) -> None:
        """Copy the resting bytes aside and replace the fence with one id."""
        # Every entry repairs a window killed mid-recycle first, or this widen
        # would overwrite the only copy of the resting bytes.
        self.recover()
        resting = self.path.read_bytes()
        mode = self.path.stat().st_mode & 0o777
        owner = self.path.stat().st_uid
        digest = hashlib.sha256(resting).hexdigest()

        self.resting.unlink(missing_ok=True)
        _write_private(self.resting, resting)
        marker = {
            "pid": os.getpid(),
            "boot": _boot_id(),
            "sha256": digest,
            "mode": mode,
            "uid": owner,
            "server_id": str(server_id),
        }
        self.trimmed.unlink(missing_ok=True)
        _write_private(
            self.trimmed,
            (json.dumps(marker, sort_keys=True) + "\n").encode("utf-8"),
        )

        # One os.replace, so a reader never sees a half-written allow-list.
        staged = Path(str(self.path) + ".new")
        staged.unlink(missing_ok=True)
        _write_private(staged, f"{server_id}\n".encode("utf-8"))
        os.replace(staged, self.path)

    def _restore_from_sidecar(self) -> dict:
        resting = self.resting.read_bytes()
        digest = hashlib.sha256(resting).hexdigest()
        marker = self._marker()
        os.replace(self.resting, self.path)
        os.chmod(self.path, 0o600)
        if os.geteuid() == 0:
            os.chown(self.path, 0, 0)
        restored = self.path.stat()
        actual = hashlib.sha256(self.path.read_bytes()).hexdigest()
        mode = restored.st_mode & 0o777
        expected_uid = marker.get("uid")
        match = (
            actual == digest
            and mode == 0o600
            and (expected_uid is None or restored.st_uid == expected_uid)
        )
        self.trimmed.unlink(missing_ok=True)
        self.resting.unlink(missing_ok=True)
        Path(str(self.path) + ".new").unlink(missing_ok=True)
        return {"match": match, "mode": mode, "sha256": actual}

    def restore(self) -> dict:
        """Put the resting bytes back in one replace and verify the result."""
        if not self.resting.is_file():
            raise RecycleError("fence", f"no resting copy at {self.resting}")
        result = self._restore_from_sidecar()
        if not result["match"]:
            raise RecycleError(
                "fence",
                f"restored fence sha256 {result['sha256']} mode {result['mode']:o}"
                " does not reproduce the resting bytes",
            )
        return result


# -------------------------------------------------------------- the boot line


def _first_line(public_key: str) -> str:
    for line in (public_key or "").splitlines():
        if line.strip():
            return line.strip()
    return ""


def _key_fields(public_key: str) -> list[str]:
    fields = _first_line(public_key).split()
    if len(fields) < 2:
        raise RecycleError("line", "the public key is not '<type> <key>'")
    return fields


def _key_b64(public_key: str) -> str:
    """`base64(type + key)`; the comment is dropped, so no email is published."""
    fields = _key_fields(public_key)
    return base64.b64encode(" ".join(fields[:2]).encode("utf-8")).decode("ascii")


def _fingerprint(public_key: str) -> str:
    return hashlib.sha256(_first_line(public_key).encode("utf-8")).hexdigest()[:12]


def _suggested(network: dict, slug: str) -> tuple[str, str]:
    """The provider's `ip=` token with the hostname field replaced by the slug.

    The provider writes `ip=<addr>::<gw>:<mask>:<host>:<iface>:<proto>`; every
    field but the hostname is kept byte-for-byte because the guest's own
    network setup reads them. Returns the token and its netmask field.
    """
    suggested = str(network.get("suggested_cmdline") or "")
    token = next(
        (item for item in suggested.split() if item.startswith("ip=")), ""
    )
    if not token:
        raise RecycleError(
            "line", "no ip= token in the provider's suggested command line"
        )
    fields = token[len("ip="):].split(":")
    if len(fields) < 5:
        raise RecycleError("line", f"ip= token {token!r} has no hostname field")
    fields[4] = str(slug)
    return "ip=" + ":".join(fields), (fields[3] if len(fields) > 3 else "")


def _prefix_from_netmask(mask: str) -> str:
    try:
        return str(ipaddress.IPv4Network(f"0.0.0.0/{mask}").prefixlen)
    except ValueError:
        raise RecycleError("line", f"netmask {mask!r} is not an IPv4 netmask") from None


def compose_line(network, *, slug, server_id, public_key, release, token,
                 seed_url, public_url) -> str:
    """One physical line: the boot line this machine's disk expects.

    Refuses before any write when a fact the guest needs is missing; a machine
    recycled with a half line boots to no network and never answers /verify.
    """
    ipv4 = str(network.get("ipv4") or "").strip()
    gateway4 = str(network.get("gateway4") or "").strip()
    gateway6 = str(network.get("gateway6") or "").strip()
    ipv6 = str(network.get("ipv6") or "").strip()
    if not ipv4:
        raise RecycleError("line", "no network facts: ipv4 is missing")
    if not gateway4:
        raise RecycleError("line", "no network facts: gateway4 is missing")
    if not gateway6:
        raise RecycleError("line", "no network facts: gateway6 is missing")

    ip_token, netmask = _suggested(network, slug)
    if "/" not in ipv4:
        # The provider sometimes hands the address bare; the netmask in the
        # suggested line is the authority for the prefix then.
        if not netmask:
            raise RecycleError("line", f"ipv4 {ipv4!r} has no prefix and no netmask")
        ipv4 = f"{ipv4}/{_prefix_from_netmask(netmask)}"
    if ipv6 and "/" not in ipv6:
        ipv6 = f"{ipv6}/64"

    nameservers = network.get("nameservers") or []
    if isinstance(nameservers, str):
        nameservers = [item for item in nameservers.split(",") if item]
    dns_list = ",".join(str(item).strip() for item in nameservers if str(item).strip())

    parts = [
        "root=/dev/mapper/root_crypt",
        "ro",
        "console=tty0",
        "console=ttyS0,115200",
        "consoleblank=0",
        "systemd.show_status=1",
        ip_token,
        f"bb.release={release}",
        f"bb.host={slug}",
        f"bb.iid={server_id}",
        f"bb.ip4={ipv4}",
        f"bb.gw4={gateway4}",
        f"bb.ip6={ipv6}",
        f"bb.gw6={gateway6}",
        f"bb.dns={dns_list}",
        f"bb.key={_key_b64(public_key)}",
        f"seal_id={os.urandom(8).hex()}",
        f"odile.token={token}",
        f"odile.seed_url={seed_url}",
        f"odile.public_url={public_url}",
    ]
    line = " ".join(parts)
    if "\n" in line or "\r" in line:
        raise RecycleError("line", "the composed line spans more than one line")
    return line


# ---------------------------------------------------------------- the build


def _build_root(config) -> Path:
    """The checkout to build from: the config key, else this package's own.

    A reviewed head built elsewhere sets `pool_recycle_root`; otherwise the
    running package's checkout is the root, so `/opt/odile` on the host and the
    release directory behind `/opt/odile-test/current` on the bench need no key.
    """
    configured = config.get("pool_recycle_root")
    if configured:
        return Path(configured).expanduser()
    import odilectl

    return Path(odilectl.__file__).resolve().parents[1]


def _release_stamp(root: Path) -> str:
    """The release the build root claims; the line and the disk both bake it."""
    path = root / "release" / "release.json"
    if not path.is_file():
        raise RecycleError("build", f"no {path} in the build root {root}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise RecycleError("build", f"{path} is not readable JSON") from None
    stated = payload.get("release") if isinstance(payload, dict) else None
    if not stated:
        raise RecycleError("build", f"{path} has no release key")
    return str(stated)


def build_root_release(config) -> tuple[Path, str]:
    """`(build root, the release that root bakes)`, from `release/release.json`.

    The one source of truth for the release a build bakes: `sealed-image.sh`
    reads its measured `bb.release=` from this same document, so the line the
    recycle composes carries it. The pin's `provision_release` mirrors it —
    `tools/recut_release.py` writes it at every cut and `make check` fails on
    a tree where the two differ — so a caller that was handed the pin's value
    compares it with this one before anything is built.
    """
    root = _build_root(config)
    return root, _release_stamp(root)


def release_document_sha256(root: Path) -> str:
    """The bytes a release id names: `release/release.json` as the cut wrote it."""
    path = Path(root) / "release" / "release.json"
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        raise RecycleError("build", f"no {path} in the build root {root}") from None


def pinned_document_sha256(config, release: str | None = None) -> str | None:
    """The pin's `provision_release_sha256`, when the pin speaks about `release`.

    The release id alone is not an identity: `release/release.json` said
    `2026.12.07-2` before and after the 19:53Z installer re-cut on 8 December
    and after the 03:25Z manifest merge on 9 December, with a different
    installer and manifest each time. The cut writes the document's hash beside
    the id; a pin cut before the field existed carries none, and then the id
    check stands alone (as it did).

    `release` is the id the caller is building. A pin that names another id
    belongs to another tree (a reviewed head built beside the running package),
    and its hash says nothing about this document — the id equality has already
    spoken. A pin with no `provision_release` at all is the same case.
    """
    from .provision import DEFAULT_PIN

    path = Path(config.path_value("release_pin", DEFAULT_PIN) or DEFAULT_PIN).expanduser()
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(document, dict):
        return None
    if release is not None:
        named = document.get("provision_release")
        if not isinstance(named, str) or named.strip() != release:
            return None
    value = document.get("provision_release_sha256")
    return value.strip() if isinstance(value, str) and value.strip() else None


def unpinned_boot_release(config, release: str) -> str | None:
    """One warning line when the pin has no `releases` entry for `release`.

    A UKI built from `release/release.json` bakes `bb.release=<release>` into
    the measured line (`deploy/image/sealed-image.sh`), so a tenant built at a
    release the pin does not carry fails `odile-verify --expect` at the
    `release` row — `release not pinned: <release>` — until its entry is added
    (`docs/runbooks/verify.md` §The tenant release pin). The first machine at a
    new release has to exist to be measured, so this warns once at build time
    rather than refusing the build. Returns None when the pin names `release`.
    """
    from .provision import DEFAULT_PIN

    path = Path(config.path_value("release_pin", DEFAULT_PIN) or DEFAULT_PIN).expanduser()
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        reason = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
        return (
            f"warning: cannot read odile-verify.pin at {path} for release {release}: "
            f"{reason}; the releases entry cannot be checked — a tenant built at "
            f"{release} fails odile-verify with 'release not pinned: {release}' "
            "until the pin is readable and the entry is added "
            "(docs/runbooks/verify.md §The tenant release pin)"
        )
    releases = document.get("releases") if isinstance(document, dict) else None
    if not isinstance(releases, dict) or release not in releases:
        return (
            f"warning: release {release} is not pinned in odile-verify.pin's "
            f"releases — a tenant built at this release fails odile-verify with "
            f"'release not pinned: {release}' until its releases entry is added "
            "(docs/runbooks/verify.md §The tenant release pin)"
        )
    return None


def require_baked_release(config, release: str,
                          release_sha256: str | None = None) -> tuple[Path, str]:
    """Refuse a build whose release the root does not bake, naming both.

    Called by `build_pair` before the first build step and available to a
    caller that wants the refusal earlier (a dry run names the same numbers). A
    drifted pin is not a fallback: building the root's release while the tenant
    row records the pin's would make the two disagree on the machine, which is
    exactly what the equality exists to stop.

    Two equalities, not one: the id the line carries, and — when the pin names
    it — the SHA-256 of the release document the build root bakes. A re-cut
    moves the second and keeps the first.
    """
    root, stated = build_root_release(config)
    if stated != release:
        raise RecycleError(
            "build",
            f"the build root {root} bakes release {stated}, not {release}; "
            "the pin's provision_release and release/release.json have drifted "
            "(run tools/recut_release.py)",
        )
    if release_sha256 is not None:
        baked_sha = release_document_sha256(root)
        if release_sha256 != baked_sha:
            raise RecycleError(
                "build",
                f"the pin names release document {release_sha256!r}, but "
                f"{root}/release/release.json hashes to {baked_sha!r} under the "
                f"same release id {stated}: the tree was re-cut without writing "
                "the pin (run tools/recut_release.py)",
            )
    return root, stated


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """sha256 of a file in chunks: the 8 GB disk never enters memory."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def rootfs_cache_dir(config, env=None) -> Path:
    """The rootfs cache directory: config, then env, then the disk-backed default."""
    configured = config.get("rootfs_cache")
    if configured:
        return Path(str(configured)).expanduser()
    environ = env if env is not None else os.environ
    from_env = environ.get("ODILE_ROOTFS_CACHE")
    if from_env:
        return Path(str(from_env)).expanduser()
    return DEFAULT_ROOTFS_CACHE


def _snpreport() -> Path:
    """The real chip-derived binary, pinned to the release's hash."""
    chroot = Path(os.environ.get("ODILE_BLACKBOX_CHROOT") or DEFAULT_CHROOT)
    path = chroot / "usr/local/lib/bb/snpreport"
    if not path.is_file():
        raise RecycleError("build", f"no real snpreport at {path}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != SNPRREPORT_SHA256:
        raise RecycleError(
            "build", f"snpreport sha256 {digest} is not {SNPRREPORT_PIN_SHOWN}"
        )
    return path


def _argv(*parts) -> list[str]:
    return [str(part) for part in parts]


def _step_run(argv, step: str, env=None):
    """RUN, with the phase that owns it stamped on any refusal."""
    try:
        return RUN(argv, env=env)
    except RecycleError as error:
        if error.step == step:
            raise
        raise RecycleError(step, error.reason) from None


def build_pair(config, *, line, release, out, env=None,
               release_sha256: str | None = None) -> Pair:
    """Build the sealed disk and UKI for this machine's line, and hash them."""
    root, _stated = require_baked_release(config, release, release_sha256)
    chroot = Path(os.environ.get("ODILE_BLACKBOX_CHROOT") or DEFAULT_CHROOT)
    source = Path(os.environ.get("ODILE_BLACKBOX_SOURCE") or DEFAULT_SOURCE)
    snp = _snpreport()
    cache = rootfs_cache_dir(config, env)

    out = Path(out)
    _step_run(
        _argv(
            root / "deploy/image/sealed-initrd.sh", "--out", out,
            "--chroot", chroot, "--source", source, "--snpreport", snp, "--force",
        ),
        "build",
        env=env,
    )
    _step_run(
        _argv(
            root / "deploy/image/sealed-image.sh", "--out", out, "--production",
            "--cmdline-file", line, "--force",
            "--rootfs-cache", cache,
        ),
        "build",
        env=env,
    )
    _step_run(
        _argv(
            root / "deploy/image/uki.sh", "--in", out, "--sign",
            "--pin", out / "tenant-image.pin",
        ),
        "build",
        env=env,
    )

    disk = out / "odile-tenant-sealed.raw"
    uki = out / "odile-tenant.efi"
    for path in (disk, uki):
        if not path.is_file():
            raise RecycleError("build", f"{path} was not built")
    return Pair(
        root=root,
        disk=disk,
        uki=uki,
        disk_sha=_sha256_file(disk),
        uki_sha=_sha256_file(uki),
    )


def publish(pair: Pair, *, env=None) -> dict:
    """Put the pair where the provider can fetch it; the URL names its digest."""
    _step_run(
        _argv(
            pair.root / "deploy/caddy/deploy_releases.py",
            "--publish-disk",
            pair.disk,
        ),
        "publish",
        env=env,
    )
    _step_run(_argv(pair.root / "tools/publish_uki.py", "--uki", pair.uki),
              "publish", env=env)
    return {
        "disk_url": f"{RELEASES_BASE}/disks/{pair.disk_sha[:16]}.raw",
        "uki_url": f"{RELEASES_BASE}/uki/{pair.uki_sha[:16]}.efi",
    }


# --------------------------------------------------------------- the order


def _take_lock():
    """`flock(LOCK_EX|LOCK_NB)` on the pool's lock; None means a run is live."""
    try:
        descriptor = os.open(str(pool.LOCK_PATH), os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        return None
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(descriptor)
        return None
    return descriptor


def _unlock(descriptor) -> None:
    if descriptor is None:
        return
    try:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


def _scratch() -> Path:
    """The unit's disk-backed scratch; the pair is 9.5 GB, never a tmpfs."""
    configured = os.environ.get("TMPDIR")
    if configured and Path(configured).is_dir():
        return Path(configured)
    return Path("/var/tmp")


def ensure_dns(config, *, slug: str, ipv4: str) -> None:
    """Write the tenant's A record before the wait; the wait depends on it."""
    try:
        token_path = config.path_value("dns_token_file", dns.DEFAULT_TOKEN_FILE)
        token = Path(str(token_path)).read_text(encoding="utf-8").strip()
        zone = dns.validate_zone(config.get("dns_zone") or dns.DEFAULT_ZONE)
        client = dns.CloudflareDNS(token, zone, zone_id=config.get("dns_zone_id"))
        client.ensure(
            dns.record_name(slug, dns.tenant_zone(config)),
            ipv4,
            dns.PROVISION_TTL,
            apply=True,
        )
    except RecycleError:
        raise
    except Exception as error:  # a token, the API and the record all raise their own
        raise RecycleError("verify", f"dns: {str(error)[:200]}") from None


def _bare(address) -> str:
    return str(address or "").split("/", 1)[0]


def _wait_verify(slug: str, zone: str) -> float:
    """Poll the machine's own proof until 200 or the bound.

    A fresh tenant's `/verify` answers 503 until the installer writes
    `/etc/odile/provisioned.json` after `ensure_repo_key` and
    `ensure_backup_repo` (ODL-1123), so a 200 here means the installer ended
    and not merely that Caddy has a certificate.

    A timeout that never saw an HTTP status never had a certificate for the
    hostname (ODL-1128: the file's `no_certificate` flag), distinct from a
    503 from a page that does have one. An `HTTPError` is itself an HTTP
    answer: its code counts, so a 503 is never mistaken for a missing cert.
    """
    url = f"https://{slug}.{zone}/verify"
    started = time.monotonic()
    deadline = started + VERIFY_TIMEOUT_SECONDS
    saw_http_answer = False
    while True:
        try:
            status = VERIFY_FETCH(url)
        except urllib.error.HTTPError as error:
            status = error.code
        except Exception:
            status = None
        if status is not None:
            saw_http_answer = True
        if status == 200:
            return time.monotonic() - started
        if time.monotonic() >= deadline:
            raise RecycleError(
                "verify",
                f"{url} did not answer 200 within {VERIFY_TIMEOUT_SECONDS:.0f}s",
                no_certificate=not saw_http_answer,
            )
        SLEEP(VERIFY_INTERVAL_SECONDS)


def _panel_argv(root: Path, *, server_id: str, key_path, line_path,
                urls: dict, pair: Pair) -> list[str]:
    """The one panel call that does the three writes (runbook recycle.md §2.2)."""
    return _argv(
        root / "tools/servury_panel.py", "--recycle", "--server", server_id,
        "--os", "debian13", "--want-snp", "--want-fde", "--want-measured",
        "--ssh-key-file", key_path,
        "--boot-url", urls["uki_url"], "--boot-sha256", pair.uki_sha,
        "--cmdline-file", line_path,
        "--disk-url", urls["disk_url"], "--disk-sha256", pair.disk_sha,
        "--format", "raw", "--apply", "--confirm", "--wait", "420",
        "--interval", "10",
    )


def _console_argv(root: Path, server_id: str) -> list[str]:
    """The panel arms the serial log and never disarms it; this is the disarm."""
    return _argv(
        root / "tools/servury_panel.py", "--console", "--server", server_id,
        "--action", "off", "--apply",
    )


def recycle(config, *, lease, public_key, token, release, out=print,
            release_sha256: str | None = None) -> RecycleResult:
    """Recycle one leased machine into `lease.slug`'s pair, and prove it answers.

    The whole order of ADR-009 §5, with the lease renewed at every phase so its
    deadline bounds a stalled step rather than the run. Any refusal releases the
    machine back to the pool and logs one line; only a fence conflict leaves the
    failure count alone, because the lock is ours, not the machine's.
    """
    slug = lease.slug
    server_id = lease.server_id
    state_db = config.path_value("state_db") or "/var/lib/odile/waitlist.db"
    connection = sqlite3.connect(str(state_db), timeout=5.0)
    connection.row_factory = sqlite3.Row
    descriptor = None
    build_dir = None
    line_path = None
    key_path = None
    panel_seconds = 0.0
    previous_umask = None
    try:
        try:
            pool.ensure(connection)
            descriptor = _take_lock()
            if descriptor is None:
                # The fence is ours: no failure count on the machine, but the
                # row must not stay held by a run that never starts.
                pool.release(connection, lease, reason="fence held", failed=False)
                raise RecycleError("fence", "held")

            lease = pool.touch(connection, lease, now=None)
            data = PROVIDER_GET(config, "boot-image", server_id)
            # Only the network half: `boot_image.image.cmdline` is the last
            # tenant's line and must never reach a log (ADR-009 §5 step 1).
            network = network_facts(data)
            zone = dns.tenant_zone(config)
            seed_url = config.get("seed_url") or f"https://{zone}/seed"
            public_url = f"https://{slug}.{zone}"
            line = compose_line(
                network,
                slug=slug,
                server_id=server_id,
                public_key=public_key,
                release=release,
                token=token,
                seed_url=seed_url,
                public_url=public_url,
            )
            # ODL-1129: the A record is written at draw, before the minutes the
            # build takes — not after the panel, minutes before the guest boots
            # and asks for its certificate. One call, at the top.
            ensure_dns(
                config,
                slug=slug,
                ipv4=lease.ipv4 or _bare(network.get("ipv4")),
            )
            out(
                redact(
                    "recycle %s: line composed (bb.iid=%s, bb.key=%s, odile.token=%s)"
                    % (slug, server_id, _fingerprint(public_key), token)
                )
            )

            build_dir = Path(tempfile.mkdtemp(dir=_scratch(), prefix="odile-recycle-"))
            os.chmod(build_dir, 0o700)
            # The pair is built into a private 0700 `mktemp -d` on the
            # disk-backed scratch, with TMPDIR and ODILE_SEALED_ROOTFS pointing
            # at it: today's tools write `boot/cmdline` and `seal.txt` 0644 into
            # a 0755 tree, which this run must not inherit (ADR-009 §5 step 3).
            sealed = build_dir / "sealed-rootfs"
            sealed.mkdir(mode=0o700)
            env = dict(
                os.environ,
                TMPDIR=str(build_dir),
                ODILE_SEALED_ROOTFS=str(sealed),
            )
            previous_umask = os.umask(0o077)
            line_path = write_secret(build_dir / "line.txt", line)
            key_path = write_secret(
                build_dir / f"{slug}.pub", _first_line(public_key) + "\n"
            )

            lease = pool.touch(connection, lease, now=None)
            # The document the pin named: a caller that read the pin passes its
            # hash; one that did not (the claim path) gets it read here, so no
            # path builds bytes the pin never saw.
            pinned_sha = (release_sha256 if release_sha256 is not None
                          else pinned_document_sha256(config, release))
            pair = build_pair(config, line=line_path, release=release,
                              release_sha256=pinned_sha, out=build_dir, env=env)
            warning = unpinned_boot_release(config, release)
            if warning is not None:
                out(warning)
            out(
                redact(
                    f"recycle {slug}: snpreport {SNPRREPORT_PIN_SHOWN}"
                    " (servury-release-chip-derived)"
                )
            )

            lease = pool.touch(connection, lease, now=None)
            urls = publish(pair, env=env)
            out(
                redact(
                    "recycle %s: pair disk %s… uki %s… published"
                    % (slug, pair.disk_sha[:16], pair.uki_sha[:16])
                )
            )

            # `wiping` before the POST: the reaper treats it like `reserved`, so
            # a killed run's lease still expires back to `available`.
            pool.touch(connection, lease, now=None)
            connection.execute(
                "UPDATE machine_pool SET state = 'wiping'"
                " WHERE server_id = ? AND state = 'reserved'",
                (server_id,),
            )
            connection.commit()

            fence = Fence()
            fence.recover()
            fence.widen(server_id)
            started = time.monotonic()
            try:
                _step_run(
                    _panel_argv(
                        pair.root,
                        server_id=server_id,
                        key_path=key_path,
                        line_path=line_path,
                        urls=urls,
                        pair=pair,
                    ),
                    "panel",
                )
                panel_seconds = time.monotonic() - started
            finally:
                try:
                    restored = fence.restore()
                    out(
                        redact(
                            "recycle %s: fence trimmed %s, restored sha256"
                            " match=%s mode %o"
                            % (slug, server_id, restored["match"], restored["mode"])
                        )
                    )
                finally:
                    # The panel arms the serial log and never disarms it; a
                    # failure here is a note, not a failed recycle.
                    try:
                        _step_run(_console_argv(pair.root, server_id), "console")
                    except Exception as error:
                        out(
                            redact(
                                "recycle %s: console disarm failed: %s"
                                % (slug, error)
                            )
                        )

            lease = pool.touch(connection, lease, now=None)
            verify_seconds = _wait_verify(slug, zone)
            out(
                redact(
                    "recycle %s: panel recycle complete in %ds; /verify 200 after %ds"
                    % (slug, round(panel_seconds), round(verify_seconds))
                )
            )
            return RecycleResult(
                server_id=server_id,
                slug=slug,
                pair=pair,
                urls=urls,
                panel_seconds=panel_seconds,
                verify_seconds=verify_seconds,
            )
        except RecycleError as error:
            found = pool.row(connection, server_id)
            if found and found.get("state") in ("reserved", "wiping"):
                pool.release(
                    connection,
                    lease,
                    reason=f"{error.step}: {error.reason}",
                    failed=(error.step != "fence"),
                    now=None,
                )
            out(
                redact(
                    "recycle %s: FAILED at %s: %s; machine %s back in the pool"
                    % (slug, error.step, error.reason, server_id)
                )
            )
            raise
        except Exception as error:
            # An OS or library failure outside a seam (a write, a temp dir) is
            # still a failed recycle: release the machine and name the phase.
            reason = str(error).strip()[:200] or error.__class__.__name__
            found = pool.row(connection, server_id)
            if found and found.get("state") in ("reserved", "wiping"):
                pool.release(connection, lease, reason=f"build: {reason}",
                             failed=True, now=None)
            out(redact(
                "recycle %s: FAILED at build: %s; machine %s back in the pool"
                % (slug, reason, server_id)
            ))
            raise RecycleError("build", reason) from None
    finally:
        if previous_umask is not None:
            os.umask(previous_umask)
        for path in (line_path, key_path):
            if path is not None:
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
        if build_dir is not None:
            shutil.rmtree(build_dir, ignore_errors=True)
        _unlock(descriptor)
        connection.close()
