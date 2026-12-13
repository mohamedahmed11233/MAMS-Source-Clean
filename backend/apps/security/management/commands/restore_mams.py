from django.core.management.base import BaseCommand, CommandError

from apps.security.backup import restore_backup


class Command(BaseCommand):
    help = "Restore only into a new mams_restore_* database and isolated empty media directory."

    def add_arguments(self, parser):
        parser.add_argument("key")
        parser.add_argument("--database", required=True)
        parser.add_argument("--media-target", required=True)

    def handle(self, *args, **options):
        try:
            self.stdout.write(
                str(
                    restore_backup(
                        key=options["key"],
                        database=options["database"],
                        media_target=options["media_target"],
                    )
                )
            )
        except Exception:
            raise CommandError(
                "Restore failed or target was unsafe; no live database was replaced."
            ) from None
