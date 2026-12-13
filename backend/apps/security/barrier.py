from contextlib import contextmanager

from django.db import connection

LOCK_KEY = 514319220


@contextmanager
def media_barrier(exclusive=False):
    name = "pg_advisory_lock" if exclusive else "pg_advisory_lock_shared"
    release = "pg_advisory_unlock" if exclusive else "pg_advisory_unlock_shared"
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {name}(%s)", [LOCK_KEY])
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT {release}(%s)", [LOCK_KEY])
