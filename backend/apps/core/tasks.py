from celery import shared_task


@shared_task
def ping():
    """Infrastructure smoke task; no media or business operations."""
    return {"status": "ok", "service": "mams-worker"}
