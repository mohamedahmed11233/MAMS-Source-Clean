import logging
from datetime import timedelta
from zoneinfo import ZoneInfo

from celery import shared_task
from django.utils import timezone

from apps.security.barrier import media_barrier

from .automation import capture_links, generate, reminders
from .models import RecurringSchedule

logger = logging.getLogger(__name__)


@shared_task(ignore_result=True, soft_time_limit=240, time_limit=300)
@media_barrier()
def automation_tick():
    now = timezone.now()
    for schedule in (
        RecurringSchedule.objects.filter(enabled=True, project__status="active")
        .select_related("created_by")
        .iterator()
    ):
        try:
            day = now.astimezone(ZoneInfo(schedule.timezone)).date()
            generate(schedule_id=schedule.pk, start=day, end=day + timedelta(days=45))
        except Exception:
            logger.warning("A schedule could not be processed; operator review required.")
    return {"notifications": reminders(now), "capture_suggestions": capture_links(now)}
