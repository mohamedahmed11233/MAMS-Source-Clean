from django.core.management.base import BaseCommand

from apps.projects.tasks import automation_tick


class Command(BaseCommand):
    help = "Run one real scheduling/reminder/capture sweep (operator command, no broker needed)."

    def handle(self, *args, **options):
        self.stdout.write(str(automation_tick()))
