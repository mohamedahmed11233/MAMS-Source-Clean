from django.core.management.base import BaseCommand, CommandError

from apps.security.backup import create_backup, prune_backups


class Command(BaseCommand):
    help = "Create a verified database/media snapshot in the configured private backup root."

    def add_arguments(self, parser):
        parser.add_argument("--prune", action="store_true")

    def handle(self, *args, **options):
        try:
            run = create_backup()
            self.stdout.write(f"Verified backup {run.key}")
            if options["prune"]:
                self.stdout.write(f"Expired managed snapshots: {prune_backups()}")
        except Exception:
            raise CommandError(
                "Backup failed; inspect configured destination and PostgreSQL tools."
            ) from None
