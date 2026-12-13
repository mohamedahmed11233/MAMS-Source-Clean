from django.core.management.base import BaseCommand, CommandError

from apps.assets.importing import create_import, run_import
from apps.assets.media_serializers import ImportCreateSerializer
from apps.users.models import User


class Command(BaseCommand):
    help = "Index an allowlisted legacy root into private storage without altering source files."

    def add_arguments(self, parser):
        parser.add_argument("--root", required=True)
        parser.add_argument("--actor", required=True)
        parser.add_argument("--subdirectory", default="")
        parser.add_argument(
            "--public", action="store_true", help="Create ordinary rather than restricted assets."
        )
        parser.add_argument("--enqueue", action="store_true")

    def handle(self, *args, **options):
        actor = User.objects.filter(username=options["actor"], is_active=True).first()
        if not actor or actor.effective_role != "administrator":
            raise CommandError("An active Administrator account is required.")
        serializer = ImportCreateSerializer(
            data={
                "root_alias": options["root"],
                "subdirectory": options["subdirectory"],
                "is_sensitive": not options["public"],
            }
        )
        if not serializer.is_valid():
            raise CommandError("Import root or relative subdirectory is invalid.")
        job = create_import(actor=actor, data=serializer.validated_data, enqueue=options["enqueue"])
        if not options["enqueue"]:
            run_import(job.pk)
        job.refresh_from_db()
        self.stdout.write(
            f"Import {job.pk}: {job.state}; imported={job.imported}, "
            f"duplicates={job.duplicates}, errors={job.errors}, skipped={job.skipped}"
        )
        if job.state in ("failed", "queue_failed"):
            raise CommandError(
                "Import did not complete or could not be queued. Inspect its status."
            )
