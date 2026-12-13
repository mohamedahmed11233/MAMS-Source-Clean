from django.conf import settings
from django.db import connections
from redis import Redis


def dependency_status():
    """Return bounded, sanitized health checks without infrastructure details."""
    checks = {}
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "unavailable"
    try:
        with Redis.from_url(
            settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2
        ) as client:
            checks["redis"] = "ok" if client.ping() else "unavailable"
    except Exception:
        checks["redis"] = "unavailable"
    return checks
