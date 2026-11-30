"""`destroy` — terminate the tenant's machine and leave nothing behind.

The machine is found by its hostname, which is the slug we set at provision.
The command refuses to guess when two machines answer to one name, and treats
"already gone" as success: the first support instruction is "run it again".

The tenant's inference key goes with the machine: after the machine is gone the
key is revoked at the provider (its id resolved from the list call by the label
and first characters HQ holds), so the old machine cannot spend.

This module is the command's surface; `offboard.py` is the path it runs — the
bundle check, the grant check, the DNS record, the machine, the key, the row
and the backup's retention date, in that order, each one a line of the plan.
"""

from __future__ import annotations

from argparse import ArgumentParser

from . import offboard
from .core import Context, Report

NAME = "destroy"
HELP = "Offboard a tenant: terminate its machine, delete its DNS record, and delete or keep the backup."
EXAMPLE = "odilectl destroy odl-7f3a2c --export ~/odl-7f3a2c.tar.gz --backup-choice purge --apply"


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
             "A3 backup is the copy (--copy-is-backup)",
    )
    parser.add_argument(
        "--copy-is-backup",
        action="store_true",
        help="with --skip-export: the A3 backup is the copy of the tenant's data, so "
             "the plan's export line says that instead of 'never held data' (ODL-964)",
    )
    parser.add_argument(
        "--backup-choice",
        choices=("purge", "keep7"),
        default="keep7",
        help="what the encrypted backup does: `purge` deletes it in this same run "
             "(ODL-935's exit, subaccount_deleted_at recorded); `keep7` leaves it alone "
             "and writes purge_after = now + 7 days for the daily timer (default)",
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
        "--wait",
        type=float,
        metavar="SECONDS",
        help=f"how long to wait for the machine to leave the account (default: {offboard.DEFAULT_WAIT:g})",
    )
    parser.add_argument(
        "--db",
        metavar="PATH",
        help="tenant state database (default: the config's state_db)",
    )


def run(ctx: Context, args) -> Report:
    return offboard.execute(ctx, args, name=NAME)
