import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.django_db(transaction=True)
def test_existing_accounts_survive_role_migration():
    previous = [("users", "0001_initial")]
    current = [("users", "0003_existing_superuser_roles")]
    executor = MigrationExecutor(connection)
    executor.migrate(previous)
    try:
        old_user = executor.loader.project_state(previous).apps.get_model("users", "User")
        first = old_user.objects.create(
            username="existing-root",
            is_superuser=True,
            is_staff=True,
            password="preserved-hash",
            email="root@example.test",
        )
        second = old_user.objects.create(
            username="existing-staff", is_staff=True, password="other-preserved-hash"
        )
        executor = MigrationExecutor(connection)
        executor.migrate(current)
        user = executor.loader.project_state(current).apps.get_model("users", "User")
        upgraded = user.objects.get(pk=first.pk)
        assert upgraded.role == "administrator" and upgraded.is_staff
        assert upgraded.password == "preserved-hash" and upgraded.email == "root@example.test"
        regular = user.objects.get(pk=second.pk)
        assert regular.role == "viewer" and not regular.is_staff
        assert regular.password == "other-preserved-hash"
    finally:
        MigrationExecutor(connection).migrate(current)
