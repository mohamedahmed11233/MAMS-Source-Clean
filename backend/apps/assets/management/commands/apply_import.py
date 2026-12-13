from django.core.management.base import BaseCommand, CommandError

from apps.assets.import_plan import actor_for, apply_reviewed_plan


class Command(BaseCommand):
    help = "Apply a reviewed CSV from plan_import to private managed storage."

    def add_arguments(self, parser):
        parser.add_argument("--root", required=True)
        parser.add_argument("--plan", required=True)
        parser.add_argument("--actor", required=True)
        parser.add_argument("--out", required=True)
        parser.add_argument("--limit-rows", type=int)
        parser.add_argument("--create-missing-tags", action="store_true")

    def handle(self, *args, **options):
        limit = options["limit_rows"]
        if limit is not None and limit < 1:
            raise CommandError("--limit-rows must be positive.")
        try:
            totals = apply_reviewed_plan(
                alias=options["root"],
                plan=options["plan"],
                output=options["out"],
                actor=actor_for(options["actor"]),
                limit=limit,
                create_missing_tags=options["create_missing_tags"],
            )
        except (OSError, UnicodeError) as error:
            raise CommandError("Cannot read the source or write a new results CSV.") from error
        self.stdout.write(" ".join(f"{key}={value}" for key, value in totals.items()))
        if totals["partial"] or totals["failed"] or totals["rejected"]:
            raise CommandError("Some files or rows did not complete. Review the results CSV.")
