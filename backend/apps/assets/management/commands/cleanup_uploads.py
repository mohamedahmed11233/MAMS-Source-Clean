from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.assets.models import UploadSession
from apps.assets.storage import MediaStore


class Command(BaseCommand):
    help = "Cancel expired incomplete sessions and remove only their temporary staging bytes."

    def handle(self, *args, **options):
        store = MediaStore()
        count = 0
        for pk in UploadSession.objects.filter(
            state="receiving", expires_at__lte=timezone.now()
        ).values_list("pk", flat=True):
            with transaction.atomic():
                session = UploadSession.objects.select_for_update().get(pk=pk)
                if session.state != "receiving" or session.expires_at > timezone.now():
                    continue
                session.state = "cancelled"
                session.save(update_fields=["state", "updated_at"])
            store.remove_staging(session.staging_key)
            count += 1
        self.stdout.write(f"Cancelled {count} expired staging sessions. No originals were deleted.")
