from django.db import migrations


def align_superusers(apps, schema_editor):
    user = apps.get_model("users", "User")
    user.objects.filter(is_superuser=True).update(role="administrator", is_staff=True)
    user.objects.filter(is_superuser=False).exclude(role="administrator").update(is_staff=False)


class Migration(migrations.Migration):
    dependencies = [("users", "0002_alter_user_managers_user_role_user_users_valid_role")]
    operations = [migrations.RunPython(align_superusers, migrations.RunPython.noop)]
