"""`invite` — a tenant row and a one-time claim link.

The slug is two readable words and a number, drawn from the embedded
wordlists: `quiet-otter-42`. It carries no part of the person's name. The row
itself (and the claim token's ledger) belongs to the tenant state card; until
it lands, the command plans the write and says so.
"""

from __future__ import annotations

import re
from argparse import ArgumentParser

from .core import Context, Report, plan
from .dns import new_slug
from .errors import NotWired, UsageError

NAME = "invite"
HELP = "Create a tenant row and a one-time claim link."
EXAMPLE = "odilectl invite ada@example.com --apply"

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def add_arguments(parser: ArgumentParser) -> None:
    parser.add_argument("email", help="the person's email address")
    parser.add_argument(
        "--ttl-hours",
        type=int,
        default=168,
        metavar="N",
        help="how long the claim link stays live (default: 168, one week)",
    )


def run(ctx: Context, args) -> Report:
    email = args.email.strip()
    if not _EMAIL.match(email):
        raise UsageError(f"invite: {args.email!r} is not an email address")
    if args.ttl_hours <= 0:
        raise UsageError("invite: --ttl-hours must be positive")
    # Plan-only draw: this command has no store handle, so it cannot consult
    # `state.slug_taken` and the named slug may be one a reslug retired. It
    # writes nothing (`--apply` raises NotWired below); whoever wires `--apply`
    # must open the store and draw with
    # `new_slug(lambda candidate: slug_taken(con, candidate))` as
    # `odilectl claim invite` (`claim._insert_tenant`) does.
    slug = new_slug()
    actions = [
        {"action": "tenant.create", "email": email, "slug": slug, "state": "invited"},
        {"action": "claim.issue", "slug": slug, "ttl_hours": args.ttl_hours},
    ]
    notes = [
        "the tenant row and the claim token land with ODL-212; the claim page with ODL-231",
    ]
    if ctx.mutate:
        raise NotWired("invite --apply needs the tenant state store", "ODL-212")
    return plan(NAME, ctx, actions, notes, email=email, slug=slug)
