"""`destroy` — offboard the tenant: release the machine, delete DNS, keep the backup 30 days.

The machine is found by its hostname, which is the slug we set at provision.
The command refuses to guess when two machines answer to one name. The machine
is **not terminated**: it is a prepaid box, so the command runs the handover
step (`odilectl release`), clears it from the tenant's rows and records it in
`machine_pool` for the next tenant. The provider is asked for the machine's
facts only.

The tenant's inference key goes with the tenant: once the machine is released
the key is revoked at the provider (its id resolved from the list call by the
label and first characters HQ holds), so the old machine cannot spend.

This module is the command's surface; `offboard.py` is the path it runs — the
bundle check, the grant check, the DNS record, the key, the row, the release,
the recycle pool and the backup's retention date, in that order, each one a
line of the plan.
"""

from __future__ import annotations

from argparse import ArgumentParser

from . import offboard
from .core import Context, Report

NAME = "destroy"
HELP = ("Offboard a tenant: release its machine to the recycle pool, delete its DNS "
        "record, and keep the backup 30 days.")
EXAMPLE = "odilectl destroy odl-7f3a2c --export ~/odl-7f3a2c.tar.gz --backup-choice keep30 --apply"


def add_arguments(parser: ArgumentParser) -> None:
    parser.add_argument("slug", help="the tenant's slug (the provider hostname)")
    parser.add_argument(
        "--export",
        metavar="PATH",
        help="the bundle the user downloaded; verified and recorded before anything is destroyed",
    )
    parser.add_argument(
        "--skip-export",
        action="store_true",
        help="destroy without a bundle: a tenant that never held data, or one whose "
             "survey records a backup (--copy-is-backup)",
    )
    parser.add_argument(
        "--copy-is-backup",
        action="store_true",
        help="with --skip-export: the survey's recorded backup is the copy, so the "
             "plan's export line says that when one exists and names the no-backup "
             "state otherwise (ODL-964, ODL-1035)",
    )
    parser.add_argument(
        "--backup-choice",
        choices=offboard.BACKUP_CHOICES,
        default="keep30",
        help="what the encrypted backup does: `keep30` leaves it alone and writes "
             "purge_after = now + 30 days for the daily timer (ODL-982's one choice; "
             "the timer's own verb is `odilectl purge --due`)",
    )
    parser.add_argument(
        "--reason",
        metavar="TEXT",
        help="why the tenant is leaving; recorded on the destroyed row",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="destroy although the tenant reports a live support grant",
    )
    parser.add_argument(
        "--operator-tenant",
        action="store_true",
        help="destroy an operator-owned tenant (role != 'account'); refused without it (ODL-1112)",
    )
    parser.add_argument(
        "--db",
        metavar="PATH",
        help="tenant state database (default: the config's state_db)",
    )


def run(ctx: Context, args) -> Report:
    return offboard.execute(ctx, args, name=NAME)
