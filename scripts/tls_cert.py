#!/usr/bin/python3
"""The certificate fingerprint a browser shows, read from Caddy's own store.

v3.13 moves the certificate pin off the recovery file and onto the account
page (``docs/architecture/ADR-backup.md`` §5, §8.1).  The fingerprint is
reported by the machine on its signed heartbeat, and both heartbeat producers
(``scripts/backup.py heartbeat`` and ``scripts/heartbeat.py collect``) import
this module rather than carrying a copy of the digest rule.

The digest is over the **leaf** certificate's DER — the value
``openssl x509 -fingerprint -sha256`` prints and the one a browser shows in
the certificate viewer.  Two rules make that true on a real store:

* ``leaf_der`` slices the **first** PEM block before asking
  ``ssl.PEM_cert_to_DER_cert``.  certmagic writes the leaf and its issuer
  blocks into one ``.crt``; the whole-file call takes everything between the
  first BEGIN header and the last END footer, which either returns the
  concatenated DER of the chain — a digest no browser shows — or raises.
* ``certificate_sha256`` takes the **newest** file when more than one issuer
  directory holds the host, so a renewal is not shadowed by an older copy.

Standard library only, no network, no self-connect: the value comes from the
store Caddy already wrote, never from a TLS handshake this program makes.

    /usr/bin/python3 -m unittest tests.test_heartbeat -v
"""

from __future__ import annotations

import hashlib
import re
import ssl
from pathlib import Path
from typing import Sequence

# Caddy stores a leaf certificate at <root>/<issuer>/<host>/<host>.crt. These
# are the two roots a tenant image has (the unit user, and a root-run Caddy).
DEFAULT_STORES = (
    "/var/lib/caddy/.local/share/caddy/certificates",
    "/root/.local/share/caddy/certificates",
)

# A store file may hold the issuer chain behind the leaf; only the first block
# may enter the digest.
PEM_LEAF_RE = re.compile(
    r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", re.S)


def leaf_der(pem: str) -> bytes | None:
    """DER of the first certificate in a PEM bundle, or None.

    ``ssl.PEM_cert_to_DER_cert`` takes everything between the *first* BEGIN
    header and the *last* END footer. On a store file that carries the issuer
    chain it either returns the concatenated DER of every block — a digest no
    browser shows — or raises, depending on the base64 padding. Slice the first
    block out first.
    """
    match = PEM_LEAF_RE.search(pem)
    if match is None:
        return None
    try:
        der = ssl.PEM_cert_to_DER_cert(match.group(0) + "\n")
    except (ValueError, ssl.SSLError):
        return None
    return der or None


def certificate_sha256(host: str, stores: Sequence[Path | str] = DEFAULT_STORES) -> str | None:
    """SHA-256 of the leaf certificate Caddy holds for `host`, or None.

    A store this process cannot read contributes nothing; a host with no file
    anywhere returns None, and the caller omits the fact rather than sending a
    placeholder.
    """
    if not host:
        return None
    newest: tuple[float, bytes] | None = None
    for root in stores:
        try:
            paths = list(Path(root).glob("*/%s/%s.crt" % (host, host)))
        except OSError:
            continue
        for path in paths:
            try:
                info = path.stat()
                pem = path.read_text(encoding="utf-8")
                der = leaf_der(pem)
            except (OSError, ValueError):
                continue
            if not der:
                continue
            if newest is None or info.st_mtime > newest[0]:
                newest = (info.st_mtime, der)
    return "sha256:" + hashlib.sha256(newest[1]).hexdigest() if newest else None
