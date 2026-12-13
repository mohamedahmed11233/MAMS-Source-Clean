from django.core.management.base import BaseCommand, CommandError

from apps.assets.import_plan import actor_for, generate_plan, read_mapping


class Command(BaseCommand):
    help = "Create a reviewable CSV for an approved import root."

    def add_arguments(self, parser):
        parser.add_argument("--root", required=True)
        parser.add_argument("--actor", required=True)
        parser.add_argument("--subpath", default="")
        parser.add_argument("--out", required=True)
        parser.add_argument("--mapping")
        parser.add_argument("--hash", action="store_true")

    def handle(self, *args, **options):
        try:
            totals = generate_plan(
                alias=options["root"],
                subpath=options["subpath"],
                output=options["out"],
                actor=actor_for(options["actor"]),
                rules=read_mapping(options["mapping"]),
                hashed=options["hash"],
            )
        except (OSError, UnicodeError) as error:
            raise CommandError("Cannot read the source or write a new plan CSV.") from error
        self.stdout.write(" ".join(f"{key}={value}" for key, value in totals.items()))
        self.stdout.write("Copy estimate excludes generated previews and derivatives.")
