#!/usr/bin/python3
"""One recovery code, two doors: the repository key is derived from the code.

The code the machine mints at the first sign-in is the one secret the owner
keeps. It resets the sign-in at HQ and on the machine, and — since the model
Savio decided on 8 December 2026 — it also opens the backup. The repository
password is not a second secret and is not the code itself:

    P = base32(HMAC-SHA256(key="odile-recovery-v1", msg=normalise(code)))

Why HMAC and not the code itself (option B, rejected): the machine keeps its
repository key on disk, at ``/etc/odile/recovery.txt`` (0600) and in the
first-visit state, and root can read it. If the repository password were the
code, root — or a support grant — would learn the account-reset code from the
file. HMAC is one-way, so the machine learns the backup key and nothing about
the code; HQ keeps only the code's scrypt hash, so it cannot compute P either.
The label is domain separation: this derivation is versioned and must never
collide with another use of the code.

Why a fast KDF and not scrypt/PBKDF2: the code carries about 100 bits
(20 characters from a 32-character alphabet), so there is nothing for a slow
KDF to stretch; restic already runs scrypt over the password on every call, and
the page needs the derivation inside one request. The slow KDF would buy no
security and cost every nightly run.

This module is the single source of the derivation. `scripts/backup.py` and
`installer/first_visit.py` (and its embedded copy in the installer) must call
it, never re-implement it; `tests/test_recovery_key.py` pins the derivation
vector, the normalisation and the page's own code constants to this file.

    P = derive_repo_password("K7QM-3XPA-9RWD-2FHN-5TCB")
    #   "7HLHLTONO7VDNPAXNSDJDSO3RV5AYMH65GB64UWNAUZV5RHDCXNA"
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re

# The KDF's label. Changing it re-derives every repository key, so a change is
# a rekey of every tenant, not an edit: bump it only with a versioned migration.
KDF_LABEL = b"odile-recovery-v1"

# The code's own alphabet, repeated here because this module is installed on
# its own (the first-visit page imports it); `tests/test_recovery_key.py`
# pins the two copies equal. No I, O, 0 or 1: a code read off a screen and
# typed on a phone is unambiguous. Five groups of four is ~100 bits.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_GROUPS = 5
CODE_GROUP_LEN = 4
CODE_LENGTH = CODE_GROUPS * CODE_GROUP_LEN
CODE_RE = re.compile(r"^[A-HJ-NP-Z2-9]{%d}$" % CODE_LENGTH)


def normalise_code(raw: str) -> str:
    """Uppercase, letters and digits only; a pasted code with spaces works."""
    return re.sub(r"[^A-Z2-9]", "", raw.upper())


def looks_like_code(raw: str) -> bool:
    """True when the text normalises to a well-formed code.

    The rebuild page takes one field and accepts either the code or the whole
    recovery file; this predicate is how it tells them apart without guessing
    from length alone.
    """
    return bool(CODE_RE.match(normalise_code(raw)))


def derive_repo_password(code: str) -> str:
    """The repository password the code opens: 52 characters of base32.

    256 bits of HMAC output, so the result is a restic password of the same
    strength as any 32-byte random one. Deterministic for the life of the
    label: the same code must derive the same key years later, on another
    machine, or a rebuild cannot open the repository. A code that is not
    20 characters of the alphabet is refused here, before any restic call.
    """
    normalised = normalise_code(code)
    if not CODE_RE.match(normalised):
        raise ValueError(
            "the recovery code is %d characters; a code is %d"
            % (len(normalised), CODE_LENGTH)
        )
    digest = hmac.new(KDF_LABEL, normalised.encode("ascii"), hashlib.sha256).digest()
    return base64.b32encode(digest).decode("ascii").rstrip("=")
