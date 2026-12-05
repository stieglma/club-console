"""Explicit offline recovery: deliver a temporary password to a private file."""

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from club_console_backend.accounts.bootstrap import operator_recover
from club_console_backend.accounts.models import User


class Command(BaseCommand):
    help = "Revoke sessions and write a temporary password to a private file"

    def add_arguments(self, parser):
        target = parser.add_mutually_exclusive_group(required=True)
        target.add_argument(
            "identity", nargs="?", help="Stable account UUID (not a mutable email/name)"
        )
        target.add_argument(
            "--bootstrap",
            action="store_true",
            help="Recover the designated bootstrap identity",
        )

        parser.add_argument(
            "--reset-authenticator",
            action="store_true",
            help="Also explicitly reset a lost authenticator and its recovery codes",
        )

    def handle(self, *args, **options):
        try:
            identity = (
                str(User.objects.get(is_bootstrap=True).identity)
                if options["bootstrap"]
                else options["identity"]
            )
            path = operator_recover(
                identity, reset_authenticator=options["reset_authenticator"]
            )
        except (User.DoesNotExist, ValidationError, ValueError) as error:
            raise CommandError("Account identity not found") from error
        self.stdout.write(f"Recovery temporary-password file: {path}")
